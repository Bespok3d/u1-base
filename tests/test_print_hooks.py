"""Prove the SD hooks against real command parsing and an inert motion target."""

from typing import Any
from unittest.mock import Mock

import pytest
from firmware_stock import FIRMWARE_RELEASES, reverse_fragments
from print_machine import FIRMWARE, MEMBERS, PrintMachine, manifest, sources

MOVE = "G1 X10 E1 F1200"
LAYER = "SET_PRINT_STATS_INFO TOTAL_LAYER=5 CURRENT_LAYER=2"


@pytest.mark.parametrize("member", MEMBERS)
def test_instrument_is_reversible_and_only_matches_verified_sources(member: str) -> None:
    metadata = manifest(member)
    instrument, = metadata["install"]["instrument"]
    variant, = instrument["variants"]
    assert variant["when"] == {"fw_min": FIRMWARE, "fw_max": FIRMWARE}
    assert FIRMWARE in FIRMWARE_RELEASES
    assert metadata["provides"] == [{"service": metadata["name"]}]
    original, instrumented, folder, fragments = sources(member)
    assert reverse_fragments(instrumented, folder, fragments) == original


@pytest.fixture
def machine() -> PrintMachine:
    return PrintMachine()


def trajectory(members: tuple[str, ...]) -> tuple[Any, ...]:
    printer = PrintMachine(members)
    printer.sensor.temperature_callback(2.0, 30.0)
    printer.run(f"; test\n{MOVE}\n{LAYER}\nG1 X20 E2\n")
    assert printer.stats.state == "complete"
    return (printer.moves, printer.card.file_position, printer.stats.info_current_layer,
            printer.sensor.get_status(2.0), printer.move.speed, printer.move.extrude_factor)


@pytest.mark.parametrize("members", [MEMBERS, *((member,) for member in MEMBERS)])
def test_no_subscribers_match_stock(members: tuple[str, ...]) -> None:
    assert trajectory(members) == trajectory(())


def test_partial_install_exposes_only_working_hooks() -> None:
    hooks = PrintMachine(("virtual-sdcard",)).card.print_hooks
    assert not hasattr(hooks, "register_start_guard")
    assert not hasattr(hooks, "register_motion_filter")
    assert not hasattr(hooks, "register_after_layer")
    assert not hooks.register_temperature_observer("dryer", "cavity", Mock())
    assert not hasattr(PrintMachine(("virtual-sdcard", "gcode")).card.print_hooks,
                       "register_motion_filter")


def test_two_owners_release_independently(machine: PrintMachine) -> None:
    hooks = machine.card.print_hooks
    select = Mock(return_value=True)
    faster = Mock(return_value=70.0)
    release = hooks.register_motion_filter("fast", select, faster)
    assert not hooks.register_motion_filter("fast", select, faster)
    uncap = hooks.register_motion_filter("cap", select, lambda *_: 30.0)
    hooks.dispatch(MOVE)
    uncap()
    hooks.dispatch("G1 X20 E2")
    release()
    release_again = hooks.register_motion_filter("fast", select, faster)
    release()
    hooks.dispatch("G1 X30 E3")
    release_again()
    hooks.dispatch("G1 X40 E4")
    assert [speed for _, speed in machine.moves] == [30, 70, 70, 20]
    assert machine.move.speed == 20
    assert machine.move.last_position == [40, 0, 0, 4]
    assert faster.call_args_list[0].args == (MOVE, (0, 0, 0, 0), (10, 0, 0, 1), 20)


@pytest.mark.parametrize("invalid", [0, -1, True, None, float("nan"), float("inf"), "100"])
def test_invalid_request_preserves_speed(machine: PrintMachine, invalid: Any) -> None:
    hooks = machine.card.print_hooks
    hooks.register_motion_filter("limit", lambda _: True, lambda *_: 40.)
    hooks.register_motion_filter("bad", lambda _: True, lambda *_: invalid)
    machine.run(MOVE + "\n")
    assert machine.moves == [((10, 0, 0, 1), 20)]
    assert machine.stats.state == "complete"


def test_exceptions_cannot_change_the_next_motion(machine: PrintMachine) -> None:
    hooks = machine.card.print_hooks
    select = Mock(side_effect=[RuntimeError(), True, False])
    hooks.register_motion_filter("bad", select, Mock(side_effect=RuntimeError()))
    machine.run(MOVE + "\nG1 X20\nG1 X30\n")
    assert [speed for _, speed in machine.moves] == [20, 20, 20]
    assert machine.stats.state == "complete"


def test_only_direct_moves_with_effective_extrusion(machine: PrintMachine) -> None:
    hooks = machine.card.print_hooks
    adjust = Mock(return_value=70.)
    hooks.register_motion_filter("speed", lambda _: True, adjust)
    machine.gcode.register_command("MACRO", lambda _: machine.gcode.run_script_from_command(MOVE))
    machine.move.extrude_factor = 1.5
    machine.gcode.run_script(MOVE)
    hooks.dispatch("MACRO")
    hooks.dispatch("G1 X30 E2")
    adjust.assert_called_once_with("G1 X30 E2", (10, 0, 0, 1.5), (30, 0, 0, 3), 20)
    machine.gcode.gcode_handlers["G1"] = Mock(side_effect=machine.move.cmd_G1)
    hooks.dispatch(MOVE)
    assert [speed for _, speed in machine.moves] == [20, 20, 70, 20]


def test_filters_keep_offsets_and_exclude_rewritten_moves(machine: PrintMachine) -> None:
    hooks = machine.card.print_hooks
    seen = []
    comment = "; test é\n"

    def substitute(line: str) -> str:
        seen.append((machine.card.file_position, line))
        return "G1 X2 F1200" if line == MOVE else line

    hooks.register_line_filter("rewrite", substitute)
    hooks.register_motion_filter("speed", lambda _: True, lambda *_: 70.)
    machine.run(comment + MOVE + "\n")
    assert seen == [(0, comment.strip()), (len(comment.encode()), MOVE)]
    assert machine.card.file_position == len((comment + MOVE + "\n").encode())
    assert machine.moves == [((2, 0, 0, 0), 20)]


@pytest.mark.parametrize("method", [
    "cmd_SDCARD_PRINT_FILE", "cmd_SDCARD_PRINT_FILE_WITH_PARAMETERS", "cmd_M24",
    "cmd_SDCARD_PRINT_PL_RESTORE", "cmd_RESUME_BASE", "cmd_RESUME",
])
def test_guard_precedes_motion_and_recovery(machine: PrintMachine, method: str) -> None:
    hooks = machine.card.print_hooks
    hooks.register_start_guard("drying", Mock(side_effect=ValueError("drying")))
    machine.pause.is_paused = True
    machine.stats.state = "paused"
    target = machine.pause if "RESUME" in method else machine.card
    with pytest.raises(machine.gcode.error, match="drying"):
        getattr(target, method)(machine.command())
    assert machine.card.work_timer is None
    assert machine.pause.is_paused
    assert not machine.moves


def test_once_per_layer_pause_and_resume(machine: PrintMachine) -> None:
    hooks = machine.card.print_hooks
    layer = Mock()
    paused = Mock()
    resumed = Mock()
    hooks.register_after_layer("layer", layer)
    hooks.register_after_pause("pause", paused)
    hooks.register_after_resume("resume", resumed)
    machine.run(LAYER + "\n" + LAYER + "\n")
    layer.assert_called_once()
    assert layer.call_args.args[0].get_int("CURRENT_LAYER") == 2
    machine.gcode.gcode_handlers["SAVE_GCODE_STATE"] = Mock()
    machine.gcode.gcode_handlers["RESTORE_GCODE_STATE"] = Mock()
    machine.gcode.run_script("PAUSE_BASE\nPAUSE_BASE")
    paused.assert_called_once()
    release = hooks.register_before_restore("park", Mock(side_effect=ValueError("parked")))
    with pytest.raises(machine.gcode.error, match="parked"):
        machine.pause.cmd_RESUME_BASE(machine.command())
    resumed.assert_not_called()
    assert machine.pause.is_paused
    release()
    machine.gcode.run_script("RESUME_BASE\nRESUME_BASE")
    resumed.assert_called_once()


def test_pause_keeps_job_and_terminal_events_release_once(machine: PrintMachine) -> None:
    hooks = machine.card.print_hooks
    finished = Mock()
    hooks.register_end("broken", Mock(side_effect=RuntimeError()))
    hooks.register_end("cleanup", finished)
    machine.run(MOVE + "\nM25\nG1 X20\n")
    assert machine.stats.state == "paused"
    finished.assert_not_called()
    machine.card.do_resume()
    machine.card.work_handler(1.0)
    assert machine.stats.state == "complete"
    machine.emit("print_stats:stop")
    machine.emit("virtual_sdcard:reset_file")
    finished.assert_called_once()


@pytest.mark.parametrize("event", ["klippy:shutdown", "klippy:disconnect", "print_stats:stop"])
def test_interrupted_job_releases_once(machine: PrintMachine, event: str) -> None:
    finished = Mock()
    machine.card.print_hooks.register_end("cleanup", finished)
    machine.load(MOVE)
    machine.card.do_resume()
    machine.emit(event)
    machine.emit(event)
    finished.assert_called_once()


def test_failed_preparation_releases_earlier_owners(machine: PrintMachine) -> None:
    hooks = machine.card.print_hooks
    finished = Mock()
    hooks.register_end("cleanup", finished)
    hooks.register_before_resume("broken", Mock(side_effect=RuntimeError("invalid file")))
    machine.load(MOVE)
    with pytest.raises(machine.gcode.error, match="invalid file"):
        machine.card.do_resume()
    finished.assert_called_once()
    assert machine.card.work_timer is None


@pytest.mark.parametrize("invalid", [None, "G1 X1\nG1 X2", "G1 X1\x00", "G1 X1\rM105"])
def test_invalid_transform_cancels_before_motion(machine: PrintMachine, invalid: Any) -> None:
    hooks = machine.card.print_hooks
    finished = Mock()
    hooks.register_end("cleanup", finished)
    hooks.register_line_filter("broken", lambda _: invalid)
    machine.run(MOVE + "\n")
    assert machine.stats.state == "error"
    finished.assert_called_once()
    assert not machine.moves


def test_sensor_rejects_replays_and_keeps_stock_readings(machine: PrintMachine) -> None:
    observe = machine.card.print_hooks.register_temperature_observer
    sample = Mock()
    assert not observe("viewer", "wrong", sample)
    observe("broken", "cavity", Mock(side_effect=RuntimeError()))
    release = observe("viewer", "cavity", sample)
    assert not observe("viewer", "cavity", sample)
    machine.sensor.max_temp = 100
    for read_time, temp in [(1, 21), (1, 22), (0, 20), (2, 101), (3, float("nan"))]:
        machine.sensor.temperature_callback(read_time, temp)
    release()
    machine.sensor.temperature_callback(4, 25)
    sample.assert_called_once_with(1, 21)
    assert machine.sensor.last_temp == 25


@pytest.mark.parametrize("shutdown", [
    "M104 S0", "M140 S0.0", "M109 T0 S0", "M190 S0", "TURN_OFF_HEATERS",
    "SET_HEATER_TEMPERATURE HEATER=heater_bed TARGET=0", "PRINT_END", "CANCEL_PRINT",
])
def test_shutdown_commands_survive_rewrites(machine: PrintMachine, shutdown: str) -> None:
    hooks = machine.card.print_hooks
    hooks.register_line_filter("rewrite", lambda _: "G1 X10")
    machine.gcode.run_script = Mock()
    hooks.dispatch(shutdown)
    machine.gcode.run_script.assert_called_once_with(shutdown)


def test_failed_timer_releases_once(machine: PrintMachine) -> None:
    finished = Mock()
    machine.card.print_hooks.register_end("cleanup", finished)
    machine.reactor.register_timer.side_effect = RuntimeError("timer")
    machine.load(MOVE)
    with pytest.raises(RuntimeError, match="timer"):
        machine.card.do_resume()
    finished.assert_called_once()
    assert machine.card.work_timer is None


def test_repeated_requests_cannot_prepare_twice(machine: PrintMachine) -> None:
    prepared = Mock()
    machine.card.print_hooks.register_before_resume("profiles", prepared)
    machine.load(MOVE)
    machine.card.do_resume()
    with pytest.raises(machine.gcode.error):
        machine.card.do_resume()
    prepared.assert_called_once()


def test_cancel_with_file_loaded_releases_once(machine: PrintMachine) -> None:
    finished = Mock()
    machine.card.print_hooks.register_end("cleanup", finished)
    machine.run(MOVE + "\nM25\nG1 X20\n")
    machine.card.do_cancel()
    machine.card.do_cancel()
    assert machine.stats.state == "cancelled"
    finished.assert_called_once()


@pytest.mark.parametrize("line", ["g1 x1 f1200", "G1X1F1200", "G0\tX1 F1200", "N8 G1 X1 F1200"])
def test_direct_file_spellings(machine: PrintMachine, line: str) -> None:
    hooks = machine.card.print_hooks
    assert hooks.dispatch_line is None
    release = hooks.register_motion_filter("speed", lambda _: True, lambda *_: 30.)
    machine.run(line + "\n")
    release()
    assert hooks.dispatch_line is None
    assert machine.moves == [((1, 0, 0, 0), 30)]
    assert machine.move.speed == pytest.approx(20)


def test_layer_listener_sees_numbered_lowercase_file_command(machine: PrintMachine) -> None:
    observe = Mock()
    hooks = machine.card.print_hooks
    release = hooks.register_after_layer("layer", observe)
    machine.run("N5 " + LAYER.lower() + "\n")
    release()
    observe.assert_called_once()
    assert hooks.dispatch_line is None


@pytest.mark.parametrize("line", [
    "N11M104S0", "n5 m140 s0 ; keep", "M104 S230 S0", "M112", "TURN_OFF_HEATERS",
    "SET_HEATER_TEMPERATURE HEATER=extruder TARGET=0", "CANCEL_PRINT", "PRINT_END",
])
@pytest.mark.parametrize("invalid", [False, True])
def test_bad_filter_cannot_block_shutdown(machine: PrintMachine, line: str, invalid: bool) -> None:
    hooks = machine.card.print_hooks
    broken = Mock(return_value=None) if invalid else Mock(side_effect=RuntimeError("failed"))
    hooks.register_line_filter("broken", broken)
    machine.gcode.run_script = Mock()
    hooks.dispatch(line)
    machine.gcode.run_script.assert_called_once_with(line)


def test_failed_filter_cannot_request_continue(machine: PrintMachine) -> None:
    hooks = machine.card.print_hooks
    hooks.register_line_filter("broken", Mock(side_effect=RuntimeError('{"action":"none"}')))
    with pytest.raises(machine.gcode.error, match="SD line filter failed") as caught:
        hooks.dispatch(MOVE)
    assert caught.value.action == "cancel"
    assert "none" not in str(caught.value)
    assert not machine.moves


def test_resume_without_return_move_can_be_declined(machine: PrintMachine) -> None:
    hooks = machine.card.print_hooks
    machine.pause.is_paused = True
    machine.stats.state = "paused"
    guard = Mock(side_effect=ValueError("restore required"))
    release = hooks.register_before_resume_without_move("guard", guard)
    with pytest.raises(machine.gcode.error, match="restore required"):
        machine.card.cmd_M24(machine.command())
    with pytest.raises(machine.gcode.error, match="restore required"):
        machine.gcode.run_script("RESUME_BASE MOVE=0")
    assert machine.pause.is_paused and machine.card.work_timer is None
    assert not machine.moves
    release()
    machine.gcode.gcode_handlers["RESTORE_GCODE_STATE"] = Mock()
    machine.gcode.run_script("RESUME_BASE MOVE=0")
    assert not machine.pause.is_paused
    assert guard.call_count == 2


def test_sensor_self_removal_uses_one_snapshot(machine: PrintMachine) -> None:
    observe = machine.card.print_hooks.register_temperature_observer
    seen = Mock()
    observer = Mock()

    def leave(_time: float, _temp: float) -> None:
        release()
        observe("next", "cavity", observer)

    release = observe("once", "cavity", leave)
    observe("viewer", "cavity", seen)
    machine.sensor.max_temp = 100
    machine.sensor.temperature_callback(1, 21)
    release()
    machine.sensor.temperature_callback(2, 22)
    assert seen.call_count == 2
    observer.assert_called_once_with(2, 22)

"""Run the shipping U1 SD dispatcher and motion parser against inert peripherals."""

import io
import json
import sys
from collections import defaultdict
from functools import cache
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, Mock, patch

from firmware_stock import apply_fragments, stock_text

ROOT = Path(__file__).resolve().parents[1]
FIRMWARE = "2.1.2.159"
MEMBERS = ("virtual-sdcard", "pause-resume", "gcode", "gcode-move", "temperature-sensor")


def manifest(member: str) -> dict[str, Any]:
    folder = ROOT / ("u1-base-" + member)
    metadata: dict[str, Any] = json.loads((folder / "manifest.json").read_text())
    return metadata


@cache
def sources(member: str) -> tuple[str, str, Path, tuple[str, ...]]:
    metadata = manifest(member)
    target, = metadata["install"]["instrument"]
    variant, = target["variants"]
    folder = ROOT / metadata["name"]
    original = stock_text("klippy/" + target["name"], FIRMWARE)
    fragments = (variant["diff"],)
    instrumented = apply_fragments(original, folder, fragments)
    assert instrumented is not None, member
    return original, instrumented, folder, fragments


def load_source(name: str, source: str) -> ModuleType:
    module = ModuleType(name)
    exec(compile(source, name, "exec"), vars(module))
    return module


@cache
def firmware(member: str, patched: bool) -> ModuleType:
    original, instrumented, _, _ = sources(member)
    dependencies = {
        "coded_exception": load_source("coded_exception", stock_text(
            "klippy/coded_exception.py", FIRMWARE)),
        "queuefile": Mock(),
        "json_compat": json,
        "asyncfilereader": Mock(),
    }
    with patch.dict(sys.modules, dependencies):
        return load_source(member, instrumented if patched else original)


def print_stats(printer: Any) -> Any:
    module = load_source("print_stats", stock_text("klippy/extras/print_stats.py", FIRMWARE))
    stats = module.PrintStats.__new__(module.PrintStats)
    stats.printer = printer
    stats.reactor = printer.get_reactor()
    stats._config = {}
    stats.reset(reprint=True)
    stats._reset_last_e_position = Mock()
    stats._update_filament_usage = Mock()
    return stats


class PrintMachine:
    def __init__(self, members: tuple[str, ...] = MEMBERS):
        self.members = members
        self.events: dict[str, list[Any]] = defaultdict(list)
        self.moves: list[tuple[tuple[float, ...], float]] = []
        self.printer = Mock()
        self.reactor = self.printer.get_reactor()
        self.reactor.monotonic.return_value = 10.0
        self.reactor.mutex.return_value = MagicMock()
        self.reactor.mutex.return_value.test.return_value = False
        self.printer.extract_encoded_message.return_value = None
        self.printer.register_event_handler.side_effect = self.subscribe
        self.printer.send_event.side_effect = self.emit
        self.parts: dict[str, Any] = {"toolhead": Mock(), "webhooks": Mock(), "gcode_macro": Mock()}
        kinematics = self.parts["toolhead"].get_kinematics()
        kinematics.get_status.return_value = {"homed_axes": ""}
        self.printer.lookup_object.side_effect = self.parts.get
        self.printer.load_object.side_effect = lambda config, name, *rest: self.parts.get(name)
        self.config = Mock()
        self.config.get_printer.return_value = self.printer
        self.config.get.return_value = "."
        self.config.get_prefix_sections.return_value = []
        self.config.getfloat.side_effect = lambda key, default, **options: default
        self.config.get_name.return_value = "temperature_sensor cavity"
        self.attach()

    def module(self, name: str) -> Any:
        return firmware(name, name in self.members)

    def subscribe(self, event: str, observer: Any) -> None:
        self.events[event].append(observer)

    def emit(self, event: str, *args: Any) -> None:
        for observer in self.events[event]:
            observer(*args)

    def attach(self) -> None:
        self.gcode = self.parts["gcode"] = self.module("gcode").GCodeDispatch(self.printer)
        self.printer.command_error = self.gcode.error
        self.printer.extract_coded_message_field.side_effect = str
        self.gcode.is_printer_ready = True
        self.gcode.gcode_handlers = self.gcode.ready_gcode_handlers
        self.move = self.parts["gcode_move"] = self.module("gcode-move").GCodeMove(self.config)
        self.move.move_with_transform = self.record
        self.stats = self.parts["print_stats"] = print_stats(self.printer)
        self.gcode.register_command("SET_PRINT_STATS_INFO", self.stats.cmd_SET_PRINT_STATS_INFO)
        card_module = self.module("virtual-sdcard")
        with patch.object(card_module, "PL_RECORD_FILE_DIR", "."):
            self.card = self.parts["virtual_sdcard"] = card_module.VirtualSD(self.config)
        self.card.exit_to_idle = Mock()
        self.card.on_error_gcode.render.return_value = "TURN_OFF_HEATERS"
        self.pause = self.module("pause-resume").PauseResume(self.config)
        self.parts["pause_resume"] = self.pause
        self.pause.handle_connect()
        self.parts["heaters"] = Mock()
        self.sensor = self.module("temperature-sensor").PrinterSensorGeneric(self.config)
        self.parts["temperature_sensor cavity"] = self.sensor
        for command in ("SET_MAIN_STATE", "TURN_OFF_HEATERS", "SET_ACTION_CODE"):
            self.gcode.register_command(command, Mock())

    def record(self, target: list[float], speed: float) -> None:
        self.moves.append((tuple(target), speed))

    def load(self, lines: str) -> None:
        source: Any = io.StringIO(lines)
        source.name = "example.gcode"
        self.card.current_file = source
        self.card.file_position = 0
        self.card.file_size = len(lines.encode())
        self.stats.set_current_file(source.name, reprint=True)

    def run(self, lines: str) -> None:
        self.load(lines)
        self.card.do_resume()
        self.card.work_handler(0.0)

    def command(self, **params: Any) -> Any:
        return SimpleNamespace(get_int=params.get, get_float=params.get,
                               get_raw_command_parameters=lambda: "",
                               respond_info=Mock(), respond_raw=Mock(), error=self.gcode.error)

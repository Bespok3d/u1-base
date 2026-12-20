"""Every fragment fits exactly the firmware releases the plugin's variant table claims, and the
source it produces still starts, still holds every door open, and still takes the stock path when
no plugin has registered. The source is what a printer runs and the strictness is what a printer
applies, both of them from `firmware_stock`."""

import sys
import threading
import time
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from firmware_stock import (
    FIRMWARE_RELEASES,
    apply_fragments,
    firmware_order,
    fitting_releases,
    stock_text,
)

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
PATCH_DIR = PLUGIN_ROOT / "files" / "patches"
KLIPPER_PATH = "klippy/extras/fm175xx_reader.py"

# Snapmaker rewrote this driver in 1.4.0 and every firmware up to 2.1.0 took the same fragment, so
# that one is named as everything between the firmware before the rewrite and the 2.1.0 floor.
FIRMWARE_BEFORE_THE_REWRITE = "1.3.0.168"

# 2.1.0 added a fail-fast first scan to the driver. The flag it sets in `__init__` sits among the
# lines the door registries are added beside, so 2.1.0 and every later firmware take their own
# fragment. This is the floor the variant table names for it.
FIRST_SCAN_FAIL_FAST_FLOOR = "2.1.0"
FIRMWARE_WITH_FIRST_SCAN_FAIL_FAST = {
    release
    for release in FIRMWARE_RELEASES
    if firmware_order(release, FIRST_SCAN_FAIL_FAST_FLOOR) >= 0
}

FRAGMENT_FITS = {
    "fm175xx_reader-v1.3.patch": {FIRMWARE_BEFORE_THE_REWRITE},
    "fm175xx_reader-v1.4.246.patch": set(FIRMWARE_RELEASES)
    - {FIRMWARE_BEFORE_THE_REWRITE}
    - FIRMWARE_WITH_FIRST_SCAN_FAIL_FAST,
    "fm175xx_reader-v2.1.patch": FIRMWARE_WITH_FIRST_SCAN_FAIL_FAST,
}

DOORS = (
    "def register_card_type_handler(self, sak, handler):",
    "def register_card_handler(self, claim, reader_fn):",
    "def read_nfc_type2_pages(self, start_page, count):",
    "def read_mifare_classic(self, key_type, sector, key, uid, blocks):",
    "def mifare_authenticate(self, key_type, sector, key, uid):",
    "def reactivate_card(self):",
    "def selected_card_uid(self):",
    "def selected_card_sak(self):",
    "def selected_card_atqa(self):",
    "def register_card_session_hook(self, owner, session_hook):",
    "def unregister_card_session_hook(self, owner):",
    "def request_quiet_card_read(\n"
    "        self, owner, channel, on_result, on_klipper_thread=False, fail_fast=False\n"
    "    ):",
    "def card_read_pending(self, channel):",
    "def cancel_quiet_card_read(self, owner, channel):",
    "def quiet_card_read_active(self, channel):",
    "def write_nfc_type2_pages(self, start_page, data, allow_protected_pages=False):",
)

CARD_CHANNEL = 2
MIFARE_CLASSIC_SAK = 0x08
PLUGIN_HANDLED_SAK = 0x00
CARD_UID = [0xDE, 0xAD, 0xBE, 0xEF]

FITTING_PAIRS = [
    (fragment, release)
    for fragment, releases in sorted(FRAGMENT_FITS.items())
    for release in sorted(releases)
]


def patched_source(fragment: str, release: str) -> str:
    patched = apply_fragments(stock_text(KLIPPER_PATH, release), PATCH_DIR, (fragment,))
    assert patched is not None, f"{fragment} does not fit firmware {release}"
    return patched


@pytest.mark.parametrize("fragment", sorted(FRAGMENT_FITS))
def test_fragment_fits_the_releases_the_variant_table_claims(fragment: str) -> None:
    assert fitting_releases(KLIPPER_PATH, PATCH_DIR, (fragment,)) == FRAGMENT_FITS[fragment]


def test_every_firmware_a_printer_runs_is_covered_by_some_fragment() -> None:
    """A firmware no fragment fits is a printer this package is refused on."""
    covered = {release for releases in FRAGMENT_FITS.values() for release in releases}
    assert set(FIRMWARE_RELEASES) - covered == set()


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_patched_source_still_starts(fragment: str, release: str) -> None:
    compile(patched_source(fragment, release), KLIPPER_PATH, "exec")


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_patched_source_carries_every_door(fragment: str, release: str) -> None:
    patched = patched_source(fragment, release)
    assert [door for door in DOORS if door not in patched] == []


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_card_claim_runs_only_once_a_plugin_registered(fragment: str, release: str) -> None:
    patched = patched_source(fragment, release)
    assert patched.index("if self._card_claim_handlers:") < patched.index(
        "claim = self._dispatch_card_claim("
    )


@pytest.mark.parametrize("fragment", sorted(FRAGMENT_FITS))
def test_fragment_has_no_carriage_returns(fragment: str) -> None:
    assert "\r" not in (PATCH_DIR / fragment).read_text()


class StopSignal:
    """Stands in for the reader's stop event: never sleeps, and stops the loop once it is set."""

    def __init__(self) -> None:
        self.stopped = False
        self.waits_left: int | None = None

    def set(self) -> None:
        self.stopped = True

    def is_set(self) -> bool:
        return self.stopped

    def wait(self, timeout: float) -> bool:
        if self.waits_left is not None:
            self.waits_left -= 1
            if self.waits_left <= 0:
                self.stopped = True
        return self.stopped

    def give_up_after(self, waits: int) -> None:
        """Ends a loop that would otherwise wait forever for something that never comes."""
        self.waits_left = waits


class KlipperThread:
    """Stands in for Klipper's reactor: what the reader hands over waits here until Klipper's own
    thread runs it."""

    def __init__(self) -> None:
        self.waiting: list[Callable[[float], None]] = []

    def register_async_callback(self, callback: Callable[[float], None]) -> None:
        self.waiting.append(callback)

    def run_what_is_waiting(self) -> None:
        for callback in self.waiting:
            callback(0.0)
        self.waiting = []


class MifareReadFailure:
    """What the stock Mifare Classic read returns when the card cannot be read."""

    err_code = 1
    out_param = None


class MifareReadSuccess:
    """What the stock Mifare Classic read returns when the card is read."""

    err_code = 0
    out_param = [0] * 1024


class ReaderWithOneCard:
    """The patched reader, loaded without the printer's hardware, with one activated card of a
    given SAK waiting on `CARD_CHANNEL`. The reader loop is the real one; only the calls that talk
    to the chip are replaced. Firmware before 1.4.0 stops its loop on a shutdown flag and the later
    ones on a stop event, so both are set up. `reports` collects what the loop tells Klipper about
    the card, as (channel, result), and `operations` what kind of report each one was (a read or a
    clear)."""

    MANGLED = "_FM175XXReader__"

    def __init__(self, patched: str, monkeypatch: pytest.MonkeyPatch, card_sak: int) -> None:
        monkeypatch.setattr(time, "sleep", lambda _seconds: None)
        for hardware_module in ("spidev", "gpiod"):
            monkeypatch.setitem(sys.modules, hardware_module, types.ModuleType(hardware_module))
        namespace: dict[str, Any] = {}
        exec(compile(patched, KLIPPER_PATH, "exec"), namespace)  # noqa: S102
        self.driver_module = namespace
        self.card_sak = card_sak
        self.stop_signal = StopSignal()
        self.picc = namespace["Fm175xxPiccMetaData"]()
        self.reports: list[tuple[int, int]] = []
        self.operations: list[int] = []
        self.chip_steps: list[Any] = []
        self.klipper_thread = KlipperThread()
        self.ok = namespace["FM175XX_OK"]
        self.field_on = namespace["FM175XX_CW_ENABLE"]
        self.activate_error = namespace["FM175XX_CARD_ACTIVATE_ERR"]
        self.cleared = namespace["FM175XX_CARD_INFO_CLEAR"]
        # Absent from stock source, which a test also runs here to compare against.
        self.cancelled = namespace.get("FM175XX_QUIET_CARD_READ_CANCELLED")
        self.reader: Any = object.__new__(namespace["FM175XXReader"])
        self._attach_chip_stand_ins(namespace["FM175XX_SELF_TEST_STAGE_STOP"])
        self.self_test_doing = namespace["FM175XX_SELF_TEST_STAGE_DOING"]
        self.self_test_ready = namespace["FM175XX_SELF_TEST_STAGE_READY"]
        self._attach_rf_tuning_defaults(namespace)

    def _attach_chip_stand_ins(self, idle_self_test_stage: int) -> None:
        for name, value in {
            "stop_event": self.stop_signal,
            "need_to_shutdown": False,
            "picc_a": self.picc,
            "self_test_stage": idle_self_test_stage,
            "card_info_read_flag": 1 << CARD_CHANNEL,
            "card_info_clear_flag": 0,
            "card_info_deal_cb": self._report_card,
            "reader_a_activate": self._activate_the_card,
            "reader_a_m1_read_all_data": self._read_the_mifare_card,
            "select_fm175xx_obj": lambda _: None,
            "select_channel": lambda _: None,
            "hard_reset": lambda: None,
            "register_read": lambda _: 0,
            "reader_a_init": lambda: None,
            "reader_a_halt": lambda: None,
            "set_carrier_wave": self._switch_the_field,
            "reactor": self.klipper_thread,
        }.items():
            setattr(self.reader, self.MANGLED + name, value)
        self.reader._first_scan_fail_fast = False
        self.reader._hkdf_create_key = lambda *_: b""
        self.reader._card_type_handlers = {}
        self.reader._card_claim_handlers = []
        self.reader._card_session_hooks = {}
        self.reader._quiet_card_reads = {}
        self.reader._quiet_card_reads_in_pass = {}
        self.reader._quiet_card_reads_lock = threading.Lock()

    def _attach_rf_tuning_defaults(self, namespace: dict[str, Any]) -> None:
        """Firmware 2.2.0 tunes the RF front end per channel and reads the current channel's tuning
        on every read. These are the values its own `__init__` starts with; earlier firmware has
        none and never reads them."""
        self.reader._current_channel_rf_power = "max"
        self.reader._current_channel_rf_rx_gain = namespace.get("FM175XX_RF_RX_GAIN_DEFAULT")
        self.reader._current_channel_rf_rx_min_level = namespace.get(
            "FM175XX_RF_RX_MIN_LEVEL_DEFAULT"
        )

    def _activate_the_card(self) -> int:
        self.chip_steps.append("activate")
        self.picc.SAK[0] = self.card_sak
        self.picc.UID[0:4] = CARD_UID
        return int(self.ok)

    def _switch_the_field(self, mode: int) -> None:
        self.chip_steps.append("field on" if mode == self.field_on else "field off")

    def _read_the_mifare_card(self, *_arguments: Any) -> MifareReadFailure:
        self.chip_steps.append("stock read")
        return MifareReadFailure()

    def activations(self) -> int:
        return self.chip_steps.count("activate")

    def _report_card(self, channel: int, op: int, result: int, card_type: int, data: Any) -> None:
        self.reports.append((channel, result))
        self.operations.append(op)
        self.stop_after_this_pass()

    def stop_after_this_pass(self) -> None:
        self.stop_signal.set()
        setattr(self.reader, self.MANGLED + "need_to_shutdown", True)

    def keep_running_after_reports(self) -> None:
        """Klipper's report no longer ends the loop: a test that waits for a later answer says when
        to stop."""

        def report_and_keep_going(
            channel: int, op: int, result: int, card_type: int, data: Any
        ) -> None:
            self.reports.append((channel, result))
            self.operations.append(op)

        setattr(self.reader, self.MANGLED + "card_info_deal_cb", report_and_keep_going)

    def start_a_filament_self_test(self, channel: int) -> None:
        """What `FILAMENT_DT` asks of the reader: one read of `channel`, reported to nobody."""
        setattr(self.reader, self.MANGLED + "self_test_channel", channel)
        setattr(self.reader, self.MANGLED + "self_test_times", 1)
        setattr(self.reader, self.MANGLED + "self_test_success_cnt", 0)
        setattr(self.reader, self.MANGLED + "self_test_stage", self.self_test_ready)

    def with_an_empty_holder(self, activation_error: str = "FM175XX_CARD_WAKEUP_ERR") -> None:
        """No card answers on the channel: every activation fails with `activation_error`."""
        failure = int(self.driver_module[activation_error])

        def activate_nothing() -> int:
            self.chip_steps.append("activate")
            return failure

        setattr(self.reader, self.MANGLED + "reader_a_activate", activate_nothing)

    def with_no_read_pending(self) -> None:
        setattr(self.reader, self.MANGLED + "card_info_read_flag", 0)

    def run_loop(self) -> None:
        getattr(self.reader, self.MANGLED + "bg_thread")()


def a_handler_that_notes_itself(
    order: list[Any], ok: int
) -> Callable[[Any], tuple[int, list[int], int]]:
    def handler(_reader: Any) -> tuple[int, list[int], int]:
        order.append("handler")
        return 0, [], ok

    return handler


def a_hook_that_notes_itself(
    order: list[Any], note: str | None = None
) -> Callable[[Any, int], None]:
    def session_hook(_reader: Any, channel: int) -> None:
        order.append(note if note else ("hook", channel))

    return session_hook


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_card_session_hook_runs_before_the_card_type_handler_with_its_channel(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = ReaderWithOneCard(patched_source(fragment, release), monkeypatch, PLUGIN_HANDLED_SAK)
    order: list[Any] = []
    card.reader.register_card_type_handler(
        PLUGIN_HANDLED_SAK, a_handler_that_notes_itself(order, card.ok)
    )
    card.reader.register_card_session_hook("spoolkid", a_hook_that_notes_itself(order))
    card.run_loop()
    assert order == [("hook", CARD_CHANNEL), "handler"]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_card_session_hook_runs_before_the_card_claim_with_its_channel(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = ReaderWithOneCard(patched_source(fragment, release), monkeypatch, MIFARE_CLASSIC_SAK)
    order: list[Any] = []

    def decline_the_card(_reader: Any) -> bool:
        order.append("claim")
        return False

    card.reader.register_card_handler(decline_the_card, lambda _reader: None)
    card.reader.register_card_session_hook("spoolkid", a_hook_that_notes_itself(order))
    card.run_loop()
    assert order == [("hook", CARD_CHANNEL), "claim"]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_a_raising_session_hook_does_not_stop_the_handler(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = ReaderWithOneCard(patched_source(fragment, release), monkeypatch, PLUGIN_HANDLED_SAK)
    order: list[Any] = []

    def hook_that_fails(_reader: Any, _channel: int) -> None:
        raise RuntimeError("hook went wrong")

    card.reader.register_card_session_hook("broken", hook_that_fails)
    card.reader.register_card_session_hook(
        "working", a_hook_that_notes_itself(order, "working hook")
    )
    card.reader.register_card_type_handler(
        PLUGIN_HANDLED_SAK, a_handler_that_notes_itself(order, card.ok)
    )
    card.run_loop()
    assert order == ["working hook", "handler"]
    assert card.reports == [(CARD_CHANNEL, card.ok)]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_registering_an_owner_twice_keeps_one_hook(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = ReaderWithOneCard(patched_source(fragment, release), monkeypatch, PLUGIN_HANDLED_SAK)
    order: list[Any] = []
    card.reader.register_card_session_hook("spoolkid", a_hook_that_notes_itself(order, "first"))
    card.reader.register_card_session_hook("spoolkid", a_hook_that_notes_itself(order, "second"))
    card.reader.register_card_type_handler(
        PLUGIN_HANDLED_SAK, a_handler_that_notes_itself([], card.ok)
    )
    card.run_loop()
    assert order == ["second"]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_unregistering_an_unknown_owner_is_harmless(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = ReaderWithOneCard(patched_source(fragment, release), monkeypatch, PLUGIN_HANDLED_SAK)
    order: list[Any] = []
    card.reader.register_card_session_hook("spoolkid", a_hook_that_notes_itself(order, "hook"))
    card.reader.unregister_card_session_hook("nobody")
    card.reader.register_card_type_handler(
        PLUGIN_HANDLED_SAK, a_handler_that_notes_itself([], card.ok)
    )
    card.run_loop()
    assert order == ["hook"]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_an_unregistered_owner_no_longer_runs(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = ReaderWithOneCard(patched_source(fragment, release), monkeypatch, PLUGIN_HANDLED_SAK)
    order: list[Any] = []
    card.reader.register_card_session_hook("spoolkid", a_hook_that_notes_itself(order, "hook"))
    card.reader.unregister_card_session_hook("spoolkid")
    card.reader.register_card_type_handler(
        PLUGIN_HANDLED_SAK, a_handler_that_notes_itself([], card.ok)
    )
    card.run_loop()
    assert order == []


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_with_no_session_hook_a_card_handler_runs_as_stock(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = ReaderWithOneCard(patched_source(fragment, release), monkeypatch, PLUGIN_HANDLED_SAK)
    order: list[Any] = []
    card.reader.register_card_type_handler(
        PLUGIN_HANDLED_SAK, a_handler_that_notes_itself(order, card.ok)
    )
    card.run_loop()
    assert order == ["handler"]
    assert card.reports == [(CARD_CHANNEL, card.ok)]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_the_session_hook_registry_starts_empty(fragment: str, release: str) -> None:
    assert "self._card_session_hooks = {}" in patched_source(fragment, release)


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_session_hook_runs_on_each_read_attempt_of_a_card_whose_handler_is_not_ok(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = ReaderWithOneCard(patched_source(fragment, release), monkeypatch, PLUGIN_HANDLED_SAK)
    hook_calls: list[Any] = []
    handler_calls: list[Any] = []

    def handler_that_is_not_ok(_reader: Any) -> tuple[int, list[int], int]:
        handler_calls.append("handler")
        if len(handler_calls) >= 3:
            card.stop_signal.set()
        return 0, [], card.ok + 1

    card.reader.register_card_type_handler(PLUGIN_HANDLED_SAK, handler_that_is_not_ok)
    card.reader.register_card_session_hook("spoolkid", a_hook_that_notes_itself(hook_calls))
    card.run_loop()
    assert len(hook_calls) == len(handler_calls)
    assert len(hook_calls) > 1


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_session_hook_runs_before_the_stock_read_of_a_card_it_succeeds_on(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = ReaderWithOneCard(patched_source(fragment, release), monkeypatch, MIFARE_CLASSIC_SAK)

    def read_the_card(*_arguments: Any) -> MifareReadSuccess:
        card.stop_after_this_pass()
        return MifareReadSuccess()

    setattr(card.reader, card.MANGLED + "reader_a_m1_read_all_data", read_the_card)
    card.reader.register_card_session_hook("spoolkid", a_hook_that_notes_itself(card.chip_steps))
    card.run_loop()
    hook_step = card.chip_steps.index(("hook", CARD_CHANNEL))
    assert card.chip_steps[hook_step + 1 :][:3] == ["field off", "field on", "activate"]
    assert card.reports == [(CARD_CHANNEL, card.ok)]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_session_hook_runs_for_a_card_no_plugin_handler_wants(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A hook no longer depends on another plugin holding the card's SAK or a claim."""
    card = ReaderWithOneCard(patched_source(fragment, release), monkeypatch, PLUGIN_HANDLED_SAK)
    order: list[Any] = []

    def note_and_stop(_reader: Any, channel: int) -> None:
        order.append(("hook", channel))
        card.stop_after_this_pass()

    card.reader.register_card_session_hook("spoolkid", note_and_stop)
    card.reader.register_card_session_hook(
        "spoolkid_steps", a_hook_that_notes_itself(card.chip_steps)
    )
    card.run_loop()
    hook_step = card.chip_steps.index(("hook", CARD_CHANNEL))
    assert card.chip_steps[hook_step + 1 :][:3] == ["field off", "field on", "activate"]
    # once per read attempt, and firmware 1.3 makes more attempts before it looks at the stop
    assert order
    assert set(order) == {("hook", CARD_CHANNEL)}


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_with_no_session_hook_the_card_is_activated_once_per_attempt_as_stock(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    card.run_loop()
    assert card.chip_steps == ["field on", "activate", "field off"]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_after_the_session_hooks_the_card_is_selected_again_before_it_is_read(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whatever a hook did to the card, the read that follows finds it freshly selected: the field
    goes off so the card falls back to idle, and the card is activated again."""
    card = ReaderWithOneCard(patched_source(fragment, release), monkeypatch, PLUGIN_HANDLED_SAK)
    card.reader.register_card_session_hook("spoolkid", a_hook_that_notes_itself(card.chip_steps))
    card.reader.register_card_type_handler(
        PLUGIN_HANDLED_SAK, a_handler_that_notes_itself(card.chip_steps, card.ok)
    )
    card.run_loop()
    assert card.chip_steps == [
        "field on",
        "activate",
        ("hook", CARD_CHANNEL),
        "field off",
        "field on",
        "activate",
        "handler",
        "field off",
    ]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_a_card_that_does_not_come_back_after_the_hooks_is_never_read(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = ReaderWithOneCard(patched_source(fragment, release), monkeypatch, MIFARE_CLASSIC_SAK)
    activations_seen: list[str] = []

    def activate_once_only() -> int:
        activations_seen.append("activate")
        card.chip_steps.append("activate")
        if len(activations_seen) > 1:
            card.stop_after_this_pass()
            return int(card.activate_error)
        card.picc.SAK[0] = card.card_sak
        return int(card.ok)

    setattr(card.reader, card.MANGLED + "reader_a_activate", activate_once_only)
    card.reader.register_card_session_hook("spoolkid", a_hook_that_notes_itself([]))
    card.run_loop()
    assert "stock read" not in card.chip_steps
    assert card.reports == [(CARD_CHANNEL, card.activate_error)]


def an_owner_that_notes_the_answer(
    card: ReaderWithOneCard, answers: list[tuple[int, int]]
) -> Callable[[int, int, int, Any], None]:
    def on_result(channel: int, card_op_result: int, _card_type: int, _card_data: Any) -> None:
        answers.append((channel, card_op_result))
        card.stop_after_this_pass()

    return on_result


def an_owner_that_only_notes_the_answer(
    answers: list[tuple[int, int]],
) -> Callable[[int, int, int, Any], None]:
    def on_result(channel: int, card_op_result: int, _card_type: int, _card_data: Any) -> None:
        answers.append((channel, card_op_result))

    return on_result


def a_card_with_a_plugin_handler(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> ReaderWithOneCard:
    card = ReaderWithOneCard(patched_source(fragment, release), monkeypatch, PLUGIN_HANDLED_SAK)
    card.reader.register_card_type_handler(
        PLUGIN_HANDLED_SAK, a_handler_that_notes_itself([], card.ok)
    )
    return card


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_the_quiet_card_read_registry_starts_empty(fragment: str, release: str) -> None:
    assert "self._quiet_card_reads = {}" in patched_source(fragment, release)


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_a_quiet_card_read_answers_its_owner_and_never_klipper(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    card.with_no_read_pending()
    answers: list[tuple[int, int]] = []
    asked = card.reader.request_quiet_card_read(
        "spool_tags", CARD_CHANNEL, an_owner_that_notes_the_answer(card, answers)
    )
    card.run_loop()
    assert asked is True
    assert answers == [(CARD_CHANNEL, card.ok)]
    assert card.reports == []
    assert card.reader.card_read_pending(CARD_CHANNEL) is False


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_a_real_read_request_takes_over_a_quiet_one(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    card.with_no_read_pending()
    answers: list[tuple[int, int]] = []
    card.reader.request_quiet_card_read(
        "spool_tags", CARD_CHANNEL, an_owner_that_only_notes_the_answer(answers)
    )
    card.reader.request_read_card_info(CARD_CHANNEL)
    card.run_loop()
    assert answers == [(CARD_CHANNEL, card.cancelled)]
    assert card.reports == [(CARD_CHANNEL, card.ok)]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_a_quiet_card_read_is_refused_while_a_read_is_pending(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    answers: list[tuple[int, int]] = []
    assert card.reader.card_read_pending(CARD_CHANNEL) is True
    asked = card.reader.request_quiet_card_read(
        "spool_tags", CARD_CHANNEL, an_owner_that_notes_the_answer(card, answers)
    )
    card.run_loop()
    assert asked is False
    assert answers == []
    assert card.reports == [(CARD_CHANNEL, card.ok)]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_a_quiet_card_read_during_the_filament_self_test_still_answers_its_owner(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    card.with_no_read_pending()
    setattr(card.reader, card.MANGLED + "self_test_stage", card.self_test_doing)
    # the FILAMENT_DT self-test pass reports to nobody, so end the loop when the card is put down
    setattr(card.reader, card.MANGLED + "reader_a_halt", card.stop_after_this_pass)
    answers: list[tuple[int, int]] = []
    asked = card.reader.request_quiet_card_read(
        "spool_tags", CARD_CHANNEL, an_owner_that_notes_the_answer(card, answers)
    )
    card.run_loop()
    assert asked is True
    assert answers == [(CARD_CHANNEL, card.ok)]
    assert card.reader.card_read_pending(CARD_CHANNEL) is False


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_an_owner_that_raises_on_its_answer_still_keeps_it_from_klipper(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    card.with_no_read_pending()

    def owner_that_fails(_channel: int, _result: int, _card_type: int, _card_data: Any) -> None:
        card.stop_after_this_pass()
        raise RuntimeError("owner went wrong")

    card.reader.request_quiet_card_read("broken", CARD_CHANNEL, owner_that_fails)
    card.run_loop()
    assert card.reports == []
    assert card.reader.card_read_pending(CARD_CHANNEL) is False


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_a_quiet_read_asked_for_once_klipper_s_card_is_read_waits_for_the_next_pass(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A read that succeeds drops its read bit before the card is put down and the answer goes out.
    A quiet read asked for in that window must not take Klipper's answer: Klipper still gets its
    read, and the quiet owner gets a read of its own on the next pass."""
    card = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    card.keep_running_after_reports()
    answers: list[tuple[int, int]] = []
    asked: list[bool] = []

    def put_down_and_ask_quietly() -> None:
        if not asked:
            asked.append(
                card.reader.request_quiet_card_read(
                    "spool_tags", CARD_CHANNEL, an_owner_that_notes_the_answer(card, answers)
                )
            )

    setattr(card.reader, card.MANGLED + "reader_a_halt", put_down_and_ask_quietly)
    card.stop_signal.give_up_after(50)
    card.run_loop()
    assert asked == [True]
    assert card.reports == [(CARD_CHANNEL, card.ok)]
    assert answers == [(CARD_CHANNEL, card.ok)]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_a_real_read_asked_for_during_a_quiet_pass_gets_the_answer(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    card.with_no_read_pending()
    answers: list[tuple[int, int]] = []
    card.reader.request_quiet_card_read(
        "spool_tags", CARD_CHANNEL, an_owner_that_only_notes_the_answer(answers)
    )

    def put_down_and_ask_for_a_real_read() -> None:
        card.reader.request_read_card_info(CARD_CHANNEL)

    setattr(card.reader, card.MANGLED + "reader_a_halt", put_down_and_ask_for_a_real_read)
    card.stop_signal.give_up_after(50)
    card.run_loop()
    assert answers == [(CARD_CHANNEL, card.cancelled)]
    assert card.reports[0] == (CARD_CHANNEL, card.ok)


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_a_pending_clear_survives_a_quiet_read(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    card.with_no_read_pending()
    card.reader.request_clear_card_info(CARD_CHANNEL)
    answers: list[tuple[int, int]] = []
    # the pending clear has dropped the read bit, so a quiet read is taken
    asked = card.reader.request_quiet_card_read(
        "spool_tags", CARD_CHANNEL, an_owner_that_only_notes_the_answer(answers)
    )
    card.stop_signal.give_up_after(50)
    card.run_loop()
    assert asked is True
    assert answers == [(CARD_CHANNEL, card.ok)]
    assert card.operations == [card.cleared]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_a_clear_drops_a_queued_quiet_read_and_tells_its_owner(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    card.with_no_read_pending()
    answers: list[tuple[int, int]] = []
    card.reader.request_quiet_card_read(
        "spool_tags", CARD_CHANNEL, an_owner_that_only_notes_the_answer(answers)
    )
    card.reader.request_clear_card_info(CARD_CHANNEL)
    assert answers == [(CARD_CHANNEL, card.cancelled)]
    card.stop_signal.give_up_after(50)
    card.run_loop()
    assert answers == [(CARD_CHANNEL, card.cancelled)]
    assert card.operations == [card.cleared]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_the_filament_self_test_drops_other_channels_quiet_reads_and_tells_their_owners(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """FILAMENT_DT sets the read mask to its own channel alone, which drops every other channel's
    read bit. A quiet read waiting on one of those channels would never run, and a later self test
    of that channel would hand its result to the stale owner."""
    other_channel = 0
    card = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    card.with_no_read_pending()
    answers: list[tuple[int, int]] = []
    card.reader.request_quiet_card_read(
        "spool_tags", other_channel, an_owner_that_only_notes_the_answer(answers)
    )
    card.start_a_filament_self_test(CARD_CHANNEL)
    setattr(card.reader, card.MANGLED + "reader_a_halt", card.stop_after_this_pass)
    card.run_loop()
    assert answers == [(other_channel, card.cancelled)]
    assert card.reader._quiet_card_reads == {}


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_cancelling_a_waiting_quiet_read_answers_its_owner_once_and_never_klipper(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    card.with_no_read_pending()
    answers: list[tuple[int, int]] = []
    card.reader.request_quiet_card_read(
        "spool_tags", CARD_CHANNEL, an_owner_that_only_notes_the_answer(answers)
    )
    cancelled = card.reader.cancel_quiet_card_read("spool_tags", CARD_CHANNEL)
    # a quiet pass reports to Klipper never, so end the loop when the card is put down
    setattr(card.reader, card.MANGLED + "reader_a_halt", card.stop_after_this_pass)
    card.run_loop()
    assert cancelled is True
    assert answers == [(CARD_CHANNEL, card.cancelled)]
    assert card.reports == []
    assert card.reader.card_read_pending(CARD_CHANNEL) is False


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_cancelling_a_quiet_read_under_way_answers_once_and_never_klipper(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    card.with_no_read_pending()
    answers: list[tuple[int, int]] = []
    cancelled: list[bool] = []

    def cancel_from_the_hook(reader: Any, channel: int) -> None:
        cancelled.append(reader.cancel_quiet_card_read("spool_tags", channel))

    card.reader.register_card_session_hook("spool_tags", cancel_from_the_hook)
    card.reader.request_quiet_card_read(
        "spool_tags", CARD_CHANNEL, an_owner_that_only_notes_the_answer(answers)
    )
    # a quiet pass reports to Klipper never, so end the loop when the card is put down
    setattr(card.reader, card.MANGLED + "reader_a_halt", card.stop_after_this_pass)
    card.run_loop()
    assert cancelled[0] is True
    assert answers == [(CARD_CHANNEL, card.cancelled)]
    assert card.reports == []


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_an_owner_cannot_cancel_another_owner_s_quiet_read(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    card.with_no_read_pending()
    answers: list[tuple[int, int]] = []
    card.reader.request_quiet_card_read(
        "spool_tags", CARD_CHANNEL, an_owner_that_notes_the_answer(card, answers)
    )
    cancelled = card.reader.cancel_quiet_card_read("spoolkid", CARD_CHANNEL)
    card.run_loop()
    assert cancelled is False
    assert answers == [(CARD_CHANNEL, card.ok)]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_cancelling_with_no_quiet_read_is_harmless(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    assert card.reader.cancel_quiet_card_read("spool_tags", CARD_CHANNEL) is False
    card.run_loop()
    assert card.reports == [(CARD_CHANNEL, card.ok)]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_cancelling_after_the_answer_changes_nothing(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    card.with_no_read_pending()
    answers: list[tuple[int, int]] = []
    card.reader.request_quiet_card_read(
        "spool_tags", CARD_CHANNEL, an_owner_that_notes_the_answer(card, answers)
    )
    card.run_loop()
    assert card.reader.cancel_quiet_card_read("spool_tags", CARD_CHANNEL) is False
    assert answers == [(CARD_CHANNEL, card.ok)]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_hooks_can_tell_a_quiet_read_from_klipper_s(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen_as_quiet: list[bool] = []

    def note_whether_quiet(reader: Any, channel: int) -> None:
        seen_as_quiet.append(reader.quiet_card_read_active(channel))

    klipper_s_read = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    klipper_s_read.reader.register_card_session_hook("spool_tags", note_whether_quiet)
    klipper_s_read.run_loop()

    quiet_read = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    quiet_read.with_no_read_pending()
    quiet_read.reader.register_card_session_hook("spool_tags", note_whether_quiet)
    quiet_read.reader.request_quiet_card_read(
        "spool_tags", CARD_CHANNEL, an_owner_that_notes_the_answer(quiet_read, [])
    )
    quiet_read.run_loop()

    assert seen_as_quiet == [False, True]
    assert quiet_read.reader.quiet_card_read_active(CARD_CHANNEL) is False


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_a_quiet_read_asked_on_klipper_s_thread_is_answered_there(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    card.with_no_read_pending()
    answers: list[tuple[int, int]] = []
    card.reader.request_quiet_card_read(
        "spool_tags",
        CARD_CHANNEL,
        an_owner_that_only_notes_the_answer(answers),
        on_klipper_thread=True,
    )
    # a quiet pass reports to Klipper never, so end the loop when the card is put down
    setattr(card.reader, card.MANGLED + "reader_a_halt", card.stop_after_this_pass)
    card.run_loop()
    assert answers == []
    assert card.reports == []
    card.klipper_thread.run_what_is_waiting()
    assert answers == [(CARD_CHANNEL, card.ok)]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_a_cancellation_on_klipper_s_thread_is_answered_there_too(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    card.with_no_read_pending()
    answers: list[tuple[int, int]] = []
    card.reader.request_quiet_card_read(
        "spool_tags",
        CARD_CHANNEL,
        an_owner_that_only_notes_the_answer(answers),
        on_klipper_thread=True,
    )
    card.reader.request_read_card_info(CARD_CHANNEL)
    assert answers == []
    card.klipper_thread.run_what_is_waiting()
    assert answers == [(CARD_CHANNEL, card.cancelled)]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_after_a_hook_that_raises_the_card_is_still_selected_again(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = ReaderWithOneCard(patched_source(fragment, release), monkeypatch, PLUGIN_HANDLED_SAK)

    def hook_that_fails(_reader: Any, _channel: int) -> None:
        card.chip_steps.append("broken hook")
        raise RuntimeError("hook went wrong")

    card.reader.register_card_session_hook("broken", hook_that_fails)
    card.reader.register_card_type_handler(
        PLUGIN_HANDLED_SAK, a_handler_that_notes_itself(card.chip_steps, card.ok)
    )
    card.run_loop()
    after_the_hook = card.chip_steps[card.chip_steps.index("broken hook") + 1 :]
    assert after_the_hook[:4] == ["field off", "field on", "activate", "handler"]
    assert card.reports == [(CARD_CHANNEL, card.ok)]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_cancelling_from_inside_the_answer_does_not_answer_twice(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The answer and a cancel can meet: the one that comes second changes nothing."""
    card = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    card.with_no_read_pending()
    answers: list[tuple[int, int]] = []
    cancelled: list[bool] = []

    def owner_that_cancels_on_its_answer(
        channel: int, card_op_result: int, _card_type: int, _card_data: Any
    ) -> None:
        answers.append((channel, card_op_result))
        cancelled.append(card.reader.cancel_quiet_card_read("spool_tags", channel))
        card.stop_after_this_pass()

    card.reader.request_quiet_card_read(
        "spool_tags", CARD_CHANNEL, owner_that_cancels_on_its_answer
    )
    card.run_loop()
    assert answers == [(CARD_CHANNEL, card.ok)]
    assert cancelled == [False]
    assert card.reports == []


NTAG213_CAPABILITY_CONTAINER = [0xE1, 0x10, 0x12, 0x00]
NTAG213_LAST_USER_PAGE = 39
NTAG213_PAGE_COUNT = 45
NTAG213_PASSWORD_PAGE = 43
TYPE2_READ = 0x30
TYPE2_WRITE = 0xA2
TYPE2_ACK = 0x0A
TYPE2_NAK = 0x00
SPOOL_RECORD = [0x03, 0x10, 0xD1, 0x01, 0x0C, 0x55, 0x04, 0x65]


class Ntag213:
    """An NTAG213 on the reader, answering READ and WRITE the way the reader chip hands them back:
    a READ returns four pages and wraps at the end of memory, a WRITE answers with a 4-bit ACK, and
    the password page always reads as zeros. `commands` keeps every command the tag was sent."""

    def __init__(self, capability_container: list[int]) -> None:
        self.memory = [0] * (NTAG213_PAGE_COUNT * 4)
        self.memory[12:16] = capability_container
        self.commands: list[list[int]] = []
        self.refused_page: int | None = None
        self.page_that_keeps_old_bytes: int | None = None

    def command_exe(self, cmd: Any) -> types.SimpleNamespace:
        sent = list(cmd.send_buff[0 : cmd.bytes_to_send])
        self.commands.append(sent)
        if sent[0] == TYPE2_READ:
            return self._answer(self._read_four_pages(sent[1]))
        return self._answer([self._write_page(sent[1], sent[2:6])])

    def writes(self) -> list[int]:
        return [command[1] for command in self.commands if command[0] == TYPE2_WRITE]

    def page(self, page: int) -> list[int]:
        return self.memory[page * 4 : page * 4 + 4]

    def _read_four_pages(self, first_page: int) -> list[int]:
        pages = [(first_page + offset) % NTAG213_PAGE_COUNT for offset in range(4)]
        return [byte for page in pages for byte in self._page_as_read(page)]

    def _page_as_read(self, page: int) -> list[int]:
        if page == NTAG213_PASSWORD_PAGE:
            return [0, 0, 0, 0]
        return self.page(page)

    def _write_page(self, page: int, page_bytes: list[int]) -> int:
        if page == self.refused_page:
            return TYPE2_NAK
        if page != self.page_that_keeps_old_bytes:
            self.memory[page * 4 : page * 4 + 4] = page_bytes
        return TYPE2_ACK

    @staticmethod
    def _answer(reply: list[int]) -> types.SimpleNamespace:
        received = types.SimpleNamespace(recv_buff=reply, bytes_recved=len(reply))
        return types.SimpleNamespace(err_code=0, out_param=received)


def a_reader_holding(
    tag: Ntag213, fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> ReaderWithOneCard:
    card = ReaderWithOneCard(patched_source(fragment, release), monkeypatch, PLUGIN_HANDLED_SAK)
    setattr(card.reader, card.MANGLED + "command_exe", tag.command_exe)
    return card


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_writing_user_pages_writes_and_checks_each_one(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    tag = Ntag213(NTAG213_CAPABILITY_CONTAINER)
    card = a_reader_holding(tag, fragment, release, monkeypatch)
    result = card.reader.write_nfc_type2_pages(4, SPOOL_RECORD)
    assert result == (card.ok, 2)
    assert tag.page(4) + tag.page(5) == SPOOL_RECORD
    assert [command[:2] for command in tag.commands[1:]] == [
        [TYPE2_WRITE, 4],
        [TYPE2_READ, 4],
        [TYPE2_WRITE, 5],
        [TYPE2_READ, 5],
    ]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_the_last_user_page_is_written(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    tag = Ntag213(NTAG213_CAPABILITY_CONTAINER)
    card = a_reader_holding(tag, fragment, release, monkeypatch)
    result = card.reader.write_nfc_type2_pages(NTAG213_LAST_USER_PAGE, [1, 2, 3, 4])
    assert result == (card.ok, 1)
    assert tag.page(NTAG213_LAST_USER_PAGE) == [1, 2, 3, 4]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
@pytest.mark.parametrize(
    ("start_page", "page_count"),
    [(0, 1), (2, 1), (3, 1), (NTAG213_LAST_USER_PAGE + 1, 1), (NTAG213_LAST_USER_PAGE - 1, 3)],
)
def test_a_page_outside_user_memory_is_refused_and_nothing_is_written(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch, start_page: int, page_count: int
) -> None:
    tag = Ntag213(NTAG213_CAPABILITY_CONTAINER)
    card = a_reader_holding(tag, fragment, release, monkeypatch)
    result = card.reader.write_nfc_type2_pages(start_page, [0x5A] * (page_count * 4))
    assert result == (card.driver_module["FM175XX_TYPE2_PAGE_PROTECTED"], 0)
    assert tag.writes() == []


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_a_protected_page_asked_for_is_written_without_a_read_back(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The password page never reads back what was written, so a protected page is trusted to
    its ACK alone."""
    tag = Ntag213(NTAG213_CAPABILITY_CONTAINER)
    card = a_reader_holding(tag, fragment, release, monkeypatch)
    result = card.reader.write_nfc_type2_pages(
        NTAG213_PASSWORD_PAGE, [0x12, 0x34, 0x56, 0x78], allow_protected_pages=True
    )
    assert result == (card.ok, 1)
    assert tag.page(NTAG213_PASSWORD_PAGE) == [0x12, 0x34, 0x56, 0x78]
    assert tag.commands[-1][:2] == [TYPE2_WRITE, NTAG213_PASSWORD_PAGE]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_a_blank_tag_has_no_user_memory_until_its_capability_container_is_written(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    tag = Ntag213([0, 0, 0, 0])
    card = a_reader_holding(tag, fragment, release, monkeypatch)
    refused = card.reader.write_nfc_type2_pages(4, SPOOL_RECORD)
    container = card.reader.write_nfc_type2_pages(
        3, NTAG213_CAPABILITY_CONTAINER, allow_protected_pages=True
    )
    written = card.reader.write_nfc_type2_pages(4, SPOOL_RECORD)
    assert refused == (card.driver_module["FM175XX_TYPE2_PAGE_PROTECTED"], 0)
    assert container == (card.ok, 1)
    assert written == (card.ok, 2)


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_a_page_the_tag_refuses_stops_the_write_and_says_how_far_it_got(
    fragment: str,
    release: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    tag = Ntag213(NTAG213_CAPABILITY_CONTAINER)
    tag.refused_page = 5
    card = a_reader_holding(tag, fragment, release, monkeypatch)
    result = card.reader.write_nfc_type2_pages(4, SPOOL_RECORD + [9, 9, 9, 9])
    assert result == (card.driver_module["FM175XX_CARD_WRITE_ERR"], 1)
    assert tag.writes() == [4, 5]
    assert "type 2 page 5" in caplog.text


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_a_page_that_does_not_read_back_as_written_is_a_failed_write(
    fragment: str,
    release: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    tag = Ntag213(NTAG213_CAPABILITY_CONTAINER)
    tag.page_that_keeps_old_bytes = 5
    card = a_reader_holding(tag, fragment, release, monkeypatch)
    result = card.reader.write_nfc_type2_pages(4, SPOOL_RECORD + [9, 9, 9, 9])
    assert result == (card.driver_module["FM175XX_CARD_WRITE_ERR"], 1)
    assert tag.writes() == [4, 5]
    assert "type 2 page 5" in caplog.text


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
@pytest.mark.parametrize(
    "data", [[], [1, 2, 3], [1, 2, 3, 256], [1, 2, 3, -1], "text"]
)
def test_data_that_is_not_whole_pages_of_bytes_is_refused_before_the_tag_is_touched(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch, data: Any
) -> None:
    tag = Ntag213(NTAG213_CAPABILITY_CONTAINER)
    card = a_reader_holding(tag, fragment, release, monkeypatch)
    result = card.reader.write_nfc_type2_pages(4, data)
    assert result == (card.driver_module["FM175XX_PARAM_ERR"], 0)
    assert tag.commands == []


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_a_tag_that_cannot_be_read_is_never_written(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    tag = Ntag213(NTAG213_CAPABILITY_CONTAINER)
    card = a_reader_holding(tag, fragment, release, monkeypatch)

    def no_answer(_cmd: Any) -> types.SimpleNamespace:
        received = types.SimpleNamespace(recv_buff=[], bytes_recved=0)
        timed_out = card.driver_module["FM175XX_CARD_TIMER_ERR"]
        return types.SimpleNamespace(err_code=timed_out, out_param=received)

    setattr(card.reader, card.MANGLED + "command_exe", no_answer)
    result = card.reader.write_nfc_type2_pages(4, SPOOL_RECORD)
    assert result == (card.driver_module["FM175XX_CARD_READ_ERR"], 0)


QUIET_READ_NO_CARD_TRIES = 3
FEWEST_STOCK_TRIES_ON_AN_EMPTY_HOLDER = 6 * 8


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_a_fail_fast_quiet_read_gives_up_on_an_empty_holder_after_three_tries(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = ReaderWithOneCard(patched_source(fragment, release), monkeypatch, PLUGIN_HANDLED_SAK)
    card.with_an_empty_holder()
    card.with_no_read_pending()
    answers: list[tuple[int, int]] = []
    card.reader.request_quiet_card_read(
        "spool_tags", CARD_CHANNEL, an_owner_that_notes_the_answer(card, answers), fail_fast=True
    )
    card.run_loop()
    assert card.activations() == QUIET_READ_NO_CARD_TRIES
    assert answers == [(CARD_CHANNEL, card.activate_error)]
    assert card.reports == []


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_a_quiet_read_without_fail_fast_keeps_every_retry(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = ReaderWithOneCard(patched_source(fragment, release), monkeypatch, PLUGIN_HANDLED_SAK)
    card.with_an_empty_holder()
    card.with_no_read_pending()
    answers: list[tuple[int, int]] = []
    card.reader.request_quiet_card_read(
        "spool_tags", CARD_CHANNEL, an_owner_that_notes_the_answer(card, answers)
    )
    card.run_loop()
    assert card.activations() >= FEWEST_STOCK_TRIES_ON_AN_EMPTY_HOLDER
    assert answers == [(CARD_CHANNEL, card.activate_error)]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_klipper_s_read_that_takes_over_a_fail_fast_quiet_read_keeps_every_retry(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = ReaderWithOneCard(patched_source(fragment, release), monkeypatch, PLUGIN_HANDLED_SAK)
    card.with_an_empty_holder()
    card.with_no_read_pending()
    answers: list[tuple[int, int]] = []
    card.reader.request_quiet_card_read(
        "spool_tags", CARD_CHANNEL, an_owner_that_only_notes_the_answer(answers), fail_fast=True
    )
    card.reader.request_read_card_info(CARD_CHANNEL)
    card.run_loop()
    assert card.activations() >= FEWEST_STOCK_TRIES_ON_AN_EMPTY_HOLDER
    assert answers == [(CARD_CHANNEL, card.cancelled)]
    assert card.reports == [(CARD_CHANNEL, card.activate_error)]


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_a_fail_fast_quiet_read_only_gives_up_when_nothing_answers(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A collision means cards are there, so it is retried in full like stock."""
    card = ReaderWithOneCard(patched_source(fragment, release), monkeypatch, PLUGIN_HANDLED_SAK)
    card.with_an_empty_holder("FM175XX_CARD_COLL_ERR")
    card.with_no_read_pending()
    answers: list[tuple[int, int]] = []
    card.reader.request_quiet_card_read(
        "spool_tags", CARD_CHANNEL, an_owner_that_notes_the_answer(card, answers), fail_fast=True
    )
    card.run_loop()
    assert card.activations() >= FEWEST_STOCK_TRIES_ON_AN_EMPTY_HOLDER


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_a_fail_fast_quiet_read_of_a_card_reads_it(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = a_card_with_a_plugin_handler(fragment, release, monkeypatch)
    card.with_no_read_pending()
    answers: list[tuple[int, int]] = []
    card.reader.request_quiet_card_read(
        "spool_tags", CARD_CHANNEL, an_owner_that_notes_the_answer(card, answers), fail_fast=True
    )
    card.run_loop()
    assert answers == [(CARD_CHANNEL, card.ok)]
    assert card.activations() == 1


def wake_ups_on_an_empty_holder(source: str, monkeypatch: pytest.MonkeyPatch) -> int:
    """How many times Klipper's own read of an empty holder tries to wake a card."""
    holder = ReaderWithOneCard(source, monkeypatch, PLUGIN_HANDLED_SAK)
    holder.with_an_empty_holder()
    holder.run_loop()
    return holder.activations()


@pytest.mark.parametrize(("fragment", "release"), FITTING_PAIRS)
def test_with_nothing_registered_an_empty_holder_is_retried_exactly_as_stock(
    fragment: str, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    stock = wake_ups_on_an_empty_holder(stock_text(KLIPPER_PATH, release), monkeypatch)
    patched = wake_ups_on_an_empty_holder(patched_source(fragment, release), monkeypatch)
    assert patched == stock
    assert stock >= FEWEST_STOCK_TRIES_ON_AN_EMPTY_HOLDER

"""Every fragment fits every firmware release the plugin's variant table claims, applied in the
order the manifest lists them, and the shapers the patched source builds are upstream Klipper's
own. The source is what a printer runs and the strictness is what a printer applies, both of them
from `firmware_stock`."""

from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest
from firmware_stock import (
    FIRMWARE_RELEASES,
    apply_fragments,
    fitting_releases,
    reverse_fragments,
    stock_text,
)

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
PATCH_DIR = PLUGIN_ROOT / "files" / "patches"
KLIPPER_PATH = "klippy/extras/shaper_defs.py"

FRAGMENT_ORDER = (
    "01_shaper_defs_ei.patch",
    "02_shaper_defs_3hump_comma.patch",
)

SHAPER_FREQUENCY_HZ = 50.0
DAMPING_RATIO = 0.1
# Mainline Klipper's own output for a 50 Hz shaper at damping 0.1, taken from its shaper_defs.py
# at the upstream commits these fragments carry. Pulse amplitudes first, pulse times second.
MAINLINE_SHAPERS = {
    "get_ei_shaper": (
        [0.35488138, 0.45299809, 0.19212053],
        [0.0, 0.010144802972942825, 0.02010075630518424],
    ),
    "get_2hump_ei_shaper": (
        [0.2586675, 0.3601195, 0.27290311, 0.10882055],
        [0.0, 0.010318112, 0.020164124, 0.029778526],
    ),
    "get_3hump_ei_shaper": (
        [0.2208542, 0.2772112, 0.25969944, 0.167055, 0.0751792],
        [0.0, 0.010810038, 0.02056102, 0.03011798, 0.039658542],
    ),
}


def patched_source(release: str) -> str:
    patched = apply_fragments(stock_text(KLIPPER_PATH, release), PATCH_DIR, FRAGMENT_ORDER)
    assert patched is not None, f"the fragment chain does not fit firmware {release}"
    return patched


def loaded_shaper_defs(release: str) -> ModuleType:
    shaper_defs = ModuleType("shaper_defs")
    exec(compile(patched_source(release), KLIPPER_PATH, "exec"), shaper_defs.__dict__)  # noqa: S102
    return shaper_defs


def test_the_chain_fits_every_firmware_a_printer_runs() -> None:
    """A firmware the chain does not fit is a printer this package is refused on. There is one
    chain here and it covers every firmware, so there is no variant table to disagree with."""
    assert fitting_releases(KLIPPER_PATH, PATCH_DIR, FRAGMENT_ORDER) == set(FIRMWARE_RELEASES)


@pytest.mark.parametrize("release", sorted(FIRMWARE_RELEASES))
def test_uninstall_gives_back_the_stock_source(release: str) -> None:
    stock = stock_text(KLIPPER_PATH, release)
    assert reverse_fragments(patched_source(release), PATCH_DIR, FRAGMENT_ORDER) == stock


@pytest.mark.parametrize("release", sorted(FIRMWARE_RELEASES))
@pytest.mark.parametrize("shaper_builder", sorted(MAINLINE_SHAPERS))
def test_patched_shapers_are_mainline_klippers(release: str, shaper_builder: str) -> None:
    build_shaper: Callable[[float, float], tuple[list[float], list[float]]] = getattr(
        loaded_shaper_defs(release), shaper_builder
    )
    amplitudes, times = build_shaper(SHAPER_FREQUENCY_HZ, DAMPING_RATIO)
    mainline_amplitudes, mainline_times = MAINLINE_SHAPERS[shaper_builder]
    assert amplitudes == pytest.approx(mainline_amplitudes)
    assert times == pytest.approx(mainline_times)


@pytest.mark.parametrize("fragment", FRAGMENT_ORDER)
def test_fragment_has_no_carriage_returns(fragment: str) -> None:
    assert "\r" not in (PATCH_DIR / fragment).read_text()

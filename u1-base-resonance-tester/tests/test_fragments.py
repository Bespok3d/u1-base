"""Every fragment chain fits exactly the firmware releases the plugin's variant table claims,
applied in the order the manifest lists them, and the source it produces still starts and carries
every behaviour this plugin moved out of the klipper-motion plugin. The source is what a printer
runs and the strictness is what a printer applies, both of them from `firmware_stock`."""

from pathlib import Path

import pytest
from firmware_stock import FIRMWARE_RELEASES, apply_fragments, fitting_releases, stock_text

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
PATCH_DIR = PLUGIN_ROOT / "files" / "patches"
KLIPPER_PATH = "klippy/extras/resonance_tester.py"

# Snapmaker reworked accelerometer lookup in 2.1: it now tries a chip by its own name first, which
# is the half of the chip fix the older chain carries, and the check it added moved the lines one
# sweeping hunk sits on. So 2.1 takes a chain of its own and every firmware before it the old one.
FIRMWARE_WITH_ITS_OWN_CHIP_LOOKUP = "2.1.0.157"

CHAIN_BEFORE_2_1 = (
    "01_resonance_chip_fix.patch",
    "04a_resonance_sweeping.patch",
    "06_resonance_snapmaker_fix.patch",
)
CHAIN_FROM_2_1 = (
    "01_resonance_chip_fix-v2.1.patch",
    "04a_resonance_sweeping-v2.1.patch",
    "06_resonance_snapmaker_fix.patch",
)

CHAIN_FITS: dict[tuple[str, ...], set[str]] = {
    CHAIN_BEFORE_2_1: set(FIRMWARE_RELEASES) - {FIRMWARE_WITH_ITS_OWN_CHIP_LOOKUP},
    CHAIN_FROM_2_1: {FIRMWARE_WITH_ITS_OWN_CHIP_LOOKUP},
}

MOVED_BEHAVIOURS = {
    "the acceleration per hertz can be set from the command": (
        'self.test_accel_per_hz = gcmd.get_float("ACCEL_PER_HZ",'
    ),
    "the sweeping vibrations test exists": "class VibrationPulseTestGenerator:",
    "the sweep uses the configured frequency range": (
        "freq_start = self.generator.vibration_generator.min_freq"
    ),
}

# Where choosing an accelerometer other than the stock one comes from: the older chain's own lookup,
# or, from 2.1, Snapmaker's.
ANY_ACCELEROMETER_LOOKUP: dict[tuple[str, ...], str] = {
    CHAIN_BEFORE_2_1: "chip = self.printer.lookup_object(chip_name.strip())",
    CHAIN_FROM_2_1: "lookup_names = [chip_name]",
}

FITTING_PAIRS = [
    (chain, release) for chain, releases in CHAIN_FITS.items() for release in sorted(releases)
]

EVERY_FRAGMENT = sorted({fragment for chain in CHAIN_FITS for fragment in chain})


def patched_source(chain: tuple[str, ...], release: str) -> str:
    patched = apply_fragments(stock_text(KLIPPER_PATH, release), PATCH_DIR, chain)
    assert patched is not None, f"the fragment chain {chain} does not fit firmware {release}"
    return patched


@pytest.mark.parametrize("chain", list(CHAIN_FITS))
def test_chain_fits_the_releases_the_variant_table_claims(chain: tuple[str, ...]) -> None:
    assert fitting_releases(KLIPPER_PATH, PATCH_DIR, chain) == CHAIN_FITS[chain]


@pytest.mark.parametrize(("chain", "release"), FITTING_PAIRS)
def test_patched_source_still_starts(chain: tuple[str, ...], release: str) -> None:
    compile(patched_source(chain, release), KLIPPER_PATH, "exec")


@pytest.mark.parametrize(("chain", "release"), FITTING_PAIRS)
def test_patched_source_carries_every_moved_behaviour(chain: tuple[str, ...], release: str) -> None:
    patched = patched_source(chain, release)
    assert [marker for marker in MOVED_BEHAVIOURS.values() if marker not in patched] == []


@pytest.mark.parametrize(("chain", "release"), FITTING_PAIRS)
def test_patched_source_lets_any_accelerometer_be_chosen(
    chain: tuple[str, ...], release: str
) -> None:
    assert ANY_ACCELEROMETER_LOOKUP[chain] in patched_source(chain, release)


@pytest.mark.parametrize("release", sorted(FIRMWARE_RELEASES))
def test_stock_source_carries_none_of_them(release: str) -> None:
    stock = stock_text(KLIPPER_PATH, release)
    assert [marker for marker in MOVED_BEHAVIOURS.values() if marker in stock] == []


@pytest.mark.parametrize("release", sorted(CHAIN_FITS[CHAIN_BEFORE_2_1]))
def test_firmware_before_2_1_cannot_choose_any_accelerometer_alone(release: str) -> None:
    """The reason the older chain carries the chip lookup."""
    assert ANY_ACCELEROMETER_LOOKUP[CHAIN_BEFORE_2_1] not in stock_text(KLIPPER_PATH, release)


def test_firmware_2_1_already_lets_any_accelerometer_be_chosen() -> None:
    """The reason the 2.1 chain leaves the chip lookup out."""
    assert ANY_ACCELEROMETER_LOOKUP[CHAIN_FROM_2_1] in stock_text(
        KLIPPER_PATH, FIRMWARE_WITH_ITS_OWN_CHIP_LOOKUP
    )


@pytest.mark.parametrize("fragment", EVERY_FRAGMENT)
def test_fragment_has_no_carriage_returns(fragment: str) -> None:
    assert "\r" not in (PATCH_DIR / fragment).read_text()

"""Every fragment chain fits exactly the firmware releases the plugin's variant table gives it,
applied in the order the manifest lists the fragments, and the source it produces still starts and
carries every behaviour this plugin moved out of the klipper-motion plugin. The source is what a
printer runs and the strictness is what a printer applies, both of them from `firmware_stock`."""

from pathlib import Path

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
KLIPPER_PATH = "klippy/toolhead.py"

# 2.2.0 added a corner speed limit for Z moves inside calc_junction, so 2.2.0 and every later
# firmware take their own chain. This is the floor the variant table names.
Z_JUNCTION_LIMIT_FLOOR = "2.2.0"
FIRMWARE_WITH_Z_JUNCTION_LIMIT = frozenset(
    release
    for release in FIRMWARE_RELEASES
    if firmware_order(release, Z_JUNCTION_LIMIT_FLOOR) >= 0
)
FIRMWARE_WITHOUT_Z_JUNCTION_LIMIT = frozenset(FIRMWARE_RELEASES) - FIRMWARE_WITH_Z_JUNCTION_LIMIT

CHAIN_WITHOUT_Z_JUNCTION_LIMIT = (
    "02_toolhead_centripetal.patch",
    "03_toolhead_junction.patch",
    "04c_toolhead_junction_v2.patch",
    "05_toolhead_lookahead.patch",
)
CHAIN_WITH_Z_JUNCTION_LIMIT = (
    "02_toolhead_centripetal-v2.2.patch",
    "03_toolhead_junction-v2.2.patch",
    "04c_toolhead_junction_v2.patch",
    "05_toolhead_lookahead.patch",
)
CHAIN_FITS: dict[tuple[str, ...], frozenset[str]] = {
    CHAIN_WITHOUT_Z_JUNCTION_LIMIT: FIRMWARE_WITHOUT_Z_JUNCTION_LIMIT,
    CHAIN_WITH_Z_JUNCTION_LIMIT: FIRMWARE_WITH_Z_JUNCTION_LIMIT,
}
ALL_FRAGMENTS = sorted({fragment for chain in CHAIN_FITS for fragment in chain})

# Snapmaker's Z corner limit lowers self.max_start_v2, and the smoothed speed must be taken from
# that lowered value, or a Z move enters its corner faster than Snapmaker allows.
Z_JUNCTION_LIMIT_KEPT = (
    "self.max_start_v2 = min(self.max_start_v2, self.z_dv2)",
    "self.max_smoothed_v2 = min(\n            self.max_start_v2, prev_move.max_smoothed_v2",
)

MOVED_BEHAVIOURS = {
    "centripetal force is computed from delta_v2": "quarter_tan_theta_d2",
    "the newer junction speed maths is in": "one_minus_sin_theta_d2",
    "a move can hold the next junction speed down": "def limit_next_junction_speed(self, speed):",
    "the planner flushes sooner": "LOOKAHEAD_FLUSH_TIME = 0.150",
}


def chain_for(release: str) -> tuple[str, ...]:
    return next(chain for chain, releases in CHAIN_FITS.items() if release in releases)


def patched_source(release: str) -> str:
    patched = apply_fragments(stock_text(KLIPPER_PATH, release), PATCH_DIR, chain_for(release))
    assert patched is not None, f"the fragment chain does not fit firmware {release}"
    return patched


@pytest.mark.parametrize("chain", sorted(CHAIN_FITS))
def test_each_chain_fits_the_releases_the_variant_table_gives_it(chain: tuple[str, ...]) -> None:
    assert fitting_releases(KLIPPER_PATH, PATCH_DIR, chain) == CHAIN_FITS[chain]


def test_every_firmware_a_printer_runs_is_covered_by_some_chain() -> None:
    """A firmware no chain fits is a printer this package is refused on."""
    covered = {release for releases in CHAIN_FITS.values() for release in releases}
    assert set(FIRMWARE_RELEASES) - covered == set()


@pytest.mark.parametrize("release", sorted(FIRMWARE_RELEASES))
def test_patched_source_still_starts(release: str) -> None:
    compile(patched_source(release), KLIPPER_PATH, "exec")


@pytest.mark.parametrize("release", sorted(FIRMWARE_RELEASES))
def test_patched_source_carries_every_moved_behaviour(release: str) -> None:
    patched = patched_source(release)
    assert [marker for marker in MOVED_BEHAVIOURS.values() if marker not in patched] == []


@pytest.mark.parametrize("release", sorted(FIRMWARE_RELEASES))
def test_stock_source_carries_none_of_them(release: str) -> None:
    stock = stock_text(KLIPPER_PATH, release)
    assert [marker for marker in MOVED_BEHAVIOURS.values() if marker in stock] == []


@pytest.mark.parametrize("release", sorted(FIRMWARE_WITH_Z_JUNCTION_LIMIT))
def test_from_2_2_the_plugin_keeps_snapmakers_z_corner_limit(release: str) -> None:
    patched = patched_source(release)
    assert [marker for marker in Z_JUNCTION_LIMIT_KEPT if marker not in patched] == []


@pytest.mark.parametrize("fragment", ALL_FRAGMENTS)
def test_fragment_has_no_carriage_returns(fragment: str) -> None:
    assert "\r" not in (PATCH_DIR / fragment).read_text()

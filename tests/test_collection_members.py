"""The collection must never let in a member too old for the firmware it says it fits.

A member that gained its own fragment for a newer firmware only fits that firmware from the release
that carried the fragment. If the collection's floor for that member sits below that release, a
printer on the newer firmware can be handed the older member, which refuses to install, and every
plugin that needs it goes down with it.
"""

import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
COLLECTION_MANIFEST = REPO_ROOT / "u1-base" / "manifest.json"
FLOOR_PREFIX = ">="

# For each member: the newest firmware it has its own fragment for, and its first release carrying
# that fragment. Read off each member's changelog.
FIRST_RELEASE_FITTING_NEWEST_FIRMWARE = {
    "u1-base-print-task-config": ("1.5.0", "0.1.0"),
    "u1-base-fm175xx-reader": ("2.1.0", "0.1.1"),
    "u1-base-filament-detect": ("2.1.0", "0.1.1"),
    "u1-base-resonance-tester": ("2.1.0", "0.1.1"),
    "u1-base-toolhead": ("2.2.0", "0.1.1"),
    "u1-base-shaper-calibrate": ("1.3.0", "0.1.0"),
}


def version_parts(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def member_floors() -> dict[str, str]:
    collection = json.loads(COLLECTION_MANIFEST.read_text())
    return {member["id"]: member["version"] for member in collection["members"]}


def newest_firmware_variant(package: str) -> str:
    manifest = json.loads((REPO_ROOT / package / "manifest.json").read_text())
    firmware_floors: list[str] = [
        variant["when"]["fw_min"]
        for entry in manifest["install"]["instrument"]
        for variant in entry.get("variants", [])
        if "fw_min" in variant.get("when", {})
    ]
    return max(firmware_floors, key=version_parts)


def test_every_member_has_its_first_fitting_release_recorded() -> None:
    assert set(member_floors()) == set(FIRST_RELEASE_FITTING_NEWEST_FIRMWARE)


@pytest.mark.parametrize("package", sorted(FIRST_RELEASE_FITTING_NEWEST_FIRMWARE))
def test_the_recorded_firmware_is_the_newest_the_member_has_a_fragment_for(package: str) -> None:
    recorded_firmware, _ = FIRST_RELEASE_FITTING_NEWEST_FIRMWARE[package]
    assert newest_firmware_variant(package) == recorded_firmware


@pytest.mark.parametrize("package", sorted(FIRST_RELEASE_FITTING_NEWEST_FIRMWARE))
def test_the_collection_floor_lets_in_no_member_older_than_its_first_fitting_release(
    package: str,
) -> None:
    _, first_fitting_release = FIRST_RELEASE_FITTING_NEWEST_FIRMWARE[package]
    floor = member_floors()[package]
    assert floor.startswith(FLOOR_PREFIX)
    assert version_parts(floor.removeprefix(FLOOR_PREFIX)) >= version_parts(first_fitting_release)

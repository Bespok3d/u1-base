# U1 Base: shaper definitions

Updates the U1's EI, 2HUMP_EI and 3HUMP_EI input shapers to the newer Klipper definitions, which
cancel vibration better.

> **Version-sensitive.** This patches Klipper source files on the printer. It ships one fragment per
> upstream change and the daemon applies them in order.

## What it patches

`klippy/extras/shaper_defs.py`, where every input shaper is defined.

## What it changes

| Change | What you get |
| --- | --- |
| New EI shapers | EI, 2HUMP_EI and 3HUMP_EI use the newer, numerically tuned Klipper definitions, the same numbers mainline Klipper uses |
| 3HUMP_EI fix | Carries upstream's fix for a missing comma in the 3HUMP_EI table, so that shaper is built right |

ZV, MZV and ZVD are not changed.

## Using it

Install the plugin you actually want; it asks for this one. Klipper restarts and the newer code is
in. Run input shaper calibration again: a shaper saved before was chosen with the old definitions.

## Notes

- Patches `/home/lava/klipper/klippy/extras/shaper_defs.py`; reverted on uninstall and re-applied
  after an OTA firmware update.
- Snapmaker U1. Fits every firmware from 1.3.0 to 2.2.0.

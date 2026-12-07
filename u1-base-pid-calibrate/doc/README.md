# U1 Base: PID calibrate

Updates the U1's heater PID calibration to the newer Klipper maths, so the PID values it finds are
better tuned.

> **Version-sensitive.** This patches Klipper source files on the printer. It ships one fragment per
> upstream change and the daemon applies them in order.

## What it patches

`klippy/extras/pid_calibrate.py`, the object behind `PID_CALIBRATE`.

## What it changes

| Change | What you get |
| --- | --- |
| Heater gain formula | Uses the corrected Klipper formula, which counts the heater's real power swing. The old one gave values that were too aggressive |
| Smaller test swing | The test swings the temperature 2.5 degrees around the target instead of 5, so the result sits closer to how the heater really behaves |

## Using it

Install the plugin you actually want; it asks for this one. Klipper restarts and the newer code is
in. Run `PID_CALIBRATE` again for each heater: the values saved before were found with the old maths.

## Notes

- Patches `/home/lava/klipper/klippy/extras/pid_calibrate.py`; reverted on uninstall and re-applied
  after an OTA firmware update.
- The second change's context lines were rebased onto Snapmaker's file. The change itself is
  upstream's.
- Snapmaker U1. Fits every firmware from 1.3.0 to 2.2.0.

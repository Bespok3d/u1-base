# U1 Base Layer

The doors other Bespok3d plugins knock on, plus newer Klipper motion and calibration code. The
first three plugins below only open doors and change nothing you can see on their own. The other
three change how the printer moves and how input shaper calibration measures, as soon as they are
installed.

## What it installs

| Plugin | What it does |
| --- | --- |
| U1 Base: print task config | Lets a plugin hold off the start-of-print pressure advance reset, and change a preference to be changed mid print |
| U1 Base: RFID reader | Lets a plugin claim and read a card the stock reader does not understand |
| U1 Base: filament detect | Lets a plugin read a spool tag the stock firmware does not know, and fill in the filament details |
| U1 Base: resonance tester | Changes input shaper calibration so it measures what the printer really does |
| U1 Base: toolhead | Changes how the printer moves, so fast moves stay accurate and a little quieter |
| U1 Base: shaper calibrate | Changes input shaper calibration so low frequency noise no longer skews it |

All six install together with a single service restart.

Every door in the first three is a registration set, not a switch: several plugins can hold the same
door open at once, and it closes only when the last one lets go. That is the point of the base
layer. Two plugins that want the same behaviour no longer take it away from each other.

## Read this before you install

- **These plugins replace Klipper program files on the printer.** Uninstalling puts the originals
  back, and they re-apply themselves after a firmware update.
- **Install this because a plugin you want asks for it.** With nothing registered against the doors,
  the doors change nothing. U1 Base: toolhead does change how the printer moves, and U1 Base:
  resonance tester and U1 Base: shaper calibrate change input shaper calibration.
- **Snapmaker U1 only.** Fits every firmware from 1.3.0 to 2.2.0.

## After installing

Nothing to configure.

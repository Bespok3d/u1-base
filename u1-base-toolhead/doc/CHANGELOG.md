# Changelog

## 0.1.2 - 2026-12-12

- The licence note in the patch now carries the date proven by the project's history. What it
  does on the printer is unchanged.

## 0.1.1 - 2026-12-07

- Installs on Snapmaker firmware 2.2. That firmware changed the lines two of the motion fixes sit
  on, so they failed to apply and the plugin, and the resonance tester that needs it, were left out.
  Firmware 2.2 now gets its own copy of those two fixes. Snapmaker's new Z corner speed limit in 2.2
  keeps working.

## 0.1.0 - 2026-08-24

- First release. Carries the four motion fragments that the `klipper-motion` plugin used to apply to
  `klippy/toolhead.py`, unchanged.

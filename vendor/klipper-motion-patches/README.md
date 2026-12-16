# Klipper motion patches

A separate work, aggregated with this repository. Not covered by this repository's licence.

| | |
| --- | --- |
| Upstream | <https://github.com/Klipper3d/klipper> |
| Copyright | Kevin O'Connor and the Klipper contributors |
| Also from | the Snapmaker U1 Extended Firmware overlay `11-patch-klipper`, <https://github.com/paxx12/SnapmakerU1-Extended-Firmware> |
| Licence text retrieved | 2026-07-28 |
| Licence | GPL-3.0-only, in [LICENSE](LICENSE) |

## What it is

Eight patches that the three motion plugins of the U1 Base Layer apply to the Klipper source on
the printer. What they carry is upstream Klipper: commits by Kevin O'Connor, MRX8024 and Dmitry
Butyugin, plus one Snapmaker specific fixup written by paxx12 for the overlay named above.

Four other patches, applied by the PID calibrate and shaper definitions plugins, carry upstream
Klipper commits taken from Klipper itself rather than from the overlay. They are covered under
"Upstream PID and input shaper patches" below.

## Where the files are

The patches ship to the printer, so they live at their package path rather than in this directory:

```text
u1-base-resonance-tester/files/patches/
u1-base-toolhead/files/patches/
u1-base-shaper-calibrate/files/patches/
```

The eight motion patches were carried here unchanged on 2026-08-24 from the `klipper-motion` plugin
in the `u1-motion-tweaks` repository, which used to apply them itself. The four PID and input shaper
patches live in:

```text
u1-base-pid-calibrate/files/patches/
u1-base-shaper-defs/files/patches/
```

The package payload root is fixed at `<plugin>/files`, so a patch stored under `vendor/` would not
reach the printer. This directory carries the licence text and this provenance note.

## Modification notice

GPLv3 section 5(a) requires a modified work to carry prominent notices stating that it was modified
and the date. Five of the eight patches ship byte for byte as they came from the overlay. The other
three, `04a_resonance_sweeping.patch`, `04b_shaper_calibrate.patch` and
`04c_toolhead_junction_v2.patch`, are the overlay's single `04_16b4b6b30.patch` split by the Bespok3d
project into one file per patched file, so the daemon can apply and roll them back individually. The
split was made on or before 2026-05-31: the earliest commit that holds the split files is `564519f`
("some smaller plugins", 2026-05-31) in the Bespok3d history repository. Each of the three keeps the
original `From`, author and `Subject` header of Dmitry Butyugin's upstream commit, and the hunks
inside them are unchanged.

Four more files are rebases of these patches onto newer Snapmaker firmware, made by the Bespok3d
project. Each keeps the original header and adds a dated note after it saying what was changed:
`01_resonance_chip_fix-v2.1.patch` and `04a_resonance_sweeping-v2.1.patch` for firmware 2.1.0, and
`02_toolhead_centripetal-v2.2.patch` and `03_toolhead_junction-v2.2.patch` for firmware 2.2.0.

## Upstream PID and input shaper patches

These four carry upstream Klipper commits taken from Klipper itself, not from the overlay. Each
keeps the `From`, author, date and `Subject` header of its upstream commit.

| Patch | Upstream commit | Author |
| --- | --- | --- |
| `u1-base-pid-calibrate/files/patches/01_pid_calibrate_gain.patch` | `e761a2c7` "pid_calibrate: Fix Ku formula" | Timofey Titovets |
| `u1-base-pid-calibrate/files/patches/02_pid_calibrate_swing.patch` | `3ce421ba` "pid_calibrate: Reduce hysteresis 5 -> 2.5" | Timofey Titovets |
| `u1-base-shaper-defs/files/patches/01_shaper_defs_ei.patch` | `5da026a3` "input_shaper: Updated definitions of *EI input shapers" | Dmitry Butyugin |
| `u1-base-shaper-defs/files/patches/02_shaper_defs_3hump_comma.patch` | `0d1445a7` "shaper_defs: Fix missing comma in 3-HUMP EI shaper matrix (#7235)" | iamthecage |

The changed lines in all four are upstream's. `02_shaper_defs_3hump_comma.patch` ships as upstream
made it. The other three were modified by the Bespok3d project on or before 2026-12-07, the date of
the commit that first holds them (`82e5dc9` in this u1-base repository), and each carries a dated
note saying so: `01_pid_calibrate_gain.patch` and `01_shaper_defs_ei.patch` leave out upstream's
`docs/Config_Changes.md` change, and `02_pid_calibrate_swing.patch` has its context lines rebased
onto Snapmaker's `pid_calibrate.py`.

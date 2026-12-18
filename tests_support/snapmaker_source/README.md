# Snapmaker's own Klipper source, one directory per firmware

Every patch in this repo is a diff against a Snapmaker source file, and a diff only means something
against the exact bytes the printer holds. So the proof that a patch fits is run against Snapmaker's
own file, for every firmware a U1 can be running, and those files are kept here rather than fetched:
the gate needs no network and no second checkout, and a firmware Snapmaker later stops serving stays
proved.

One directory per firmware, named by the build number the printer reports. Inside it, the eight files
the base layer takes over, at the paths Klipper puts them:

```text
1.5.0.344/klippy/toolhead.py
1.5.0.344/klippy/extras/{filament_detect,fm175xx_reader,pid_calibrate,print_task_config,resonance_tester,shaper_calibrate,shaper_defs}.py
```

Adding a firmware here is all it takes to widen the proof: the tests read whatever directories are
present.

## Additional print hook fixtures

For 2.1.2.159 the test runner also reads gcode.py, coded_exception.py and the extras
virtual_sdcard.py, gcode_move.py, pause_resume.py, print_stats.py and temperature_sensor.py.
All seven were copied from home/lava/klipper/klippy in the official image named below.
The exception and print statistics helpers are test inputs only. The image SHA256 is
9c50d511014937a07c0e9778fccfe36fbd3ad8c33f07877fa23b3227d75ca566.
Other builds have no matching variant for these proposed owners.

## Where each one came from

| Firmware | Taken from |
| --- | --- |
| 1.3.0.168 | Snapmaker's own firmware download, linked from their release notes |
| 1.4.0.246 | Snapmaker's own firmware download, linked from their release notes |
| 1.4.1.6 | Snapmaker's own firmware download, linked from their release notes |
| 1.5.0.344 | Snapmaker's own firmware download, linked from their release notes |
| 1.5.1.2 | Snapmaker's own firmware download, linked from their release notes |
| 1.5.2.13 | Snapmaker's own firmware download, linked from their release notes |
| 1.6.0.267 | read off a U1 running it, because Snapmaker's release notes list the 1.6.0 page but serve no download for it yet |
| 2.0.0.205 | extracted from Snapmaker's own upgrade image `U1_2.0.0.205_20260914173503_upgrade.bin`, which the maintainer had kept: the root filesystem inside it read with a squashfs reader. `fm175xx_reader.py` and `filament_detect.py` already ship with CRLF line endings in this build |
| 2.1.0.157 | read off a U1 running it (the 2.1.0 beta, `2.1.0.157_20261028045538`), copied from the read-only firmware layer `/overlay`, because Snapmaker serves no download for the beta. `fm175xx_reader.py` and `filament_detect.py` ship with CRLF line endings in this build; they are kept byte for byte, and `firmware_stock` strips the CRs the way the printer does |
| 2.1.2.159 | extracted from Snapmaker's own upgrade image `U1_2.1.2.159_20261110113009_upgrade.bin`, linked from their release notes, the root filesystem inside it read with a squashfs reader. Its eight files are byte-identical to 2.1.0.157, CRLF endings included |
| 2.2.0.261 | extracted from Snapmaker's upgrade image `U1_2.2.0.261_20261203131818_upgrade.bin` (private beta, given by the maintainer), the root filesystem inside it read with a squashfs reader |

Snapmaker's GitHub mirrors (`Snapmaker/u1-klipper`, `Snapmaker/u1-moonraker`) would be the obvious
source, but they are published late and skip releases, so they cannot be what the proof stands on.
The firmware download is what a printer actually installs, which makes it the honest source.

## Adding the next firmware

When Snapmaker publishes one:

```sh
python3 tools/harvest_snapmaker_source.py
```

It reads their release notes, downloads any firmware image that is not already cached, opens the root
filesystem inside it, and writes the eight files here. It needs network and `unsquashfs`
(`brew install squashfs`, `apt-get install squashfs-tools`). It names every release the release notes
list but do not serve a download for yet, so a firmware that is announced before its image is up is
reported rather than passed over.

A firmware their download page does not serve, and that only exists on a printer, is copied off that
printer instead and this table says so.

`pid_calibrate.py` and `shaper_defs.py` were added later than the other six, for every firmware
above: from Snapmaker's firmware downloads where the table says so, and for 1.6.0.267, 2.1.0.157 and
2.2.0.261 from the same images or printer copies the row names. They are byte-identical on all eleven.

# U1 Base: virtual SD card

Lets plugins check file starts, filter print lines and release job state.

Target is klippy/extras/virtual_sdcard.py on U1 firmware 2.1.2.159.

The printer exposes virtual_sdcard.print_hooks. Start checks run before file preparation,
before power loss restoration and again at the file timer boundary. Checks must be idempotent.
A registered job survives a pause. Stop, reset, failed start, shutdown and disconnect release it.
A failed filter cannot suppress a heater shutdown. M24 checks a resume without a return move.
A line filter sees the original file offset and comments. The file cursor and recovery records
keep the source line. A rewrite cannot pass on direct motion eligibility.

See the [registration contract](../../PRINT-HOOKS.md) and [cross-member tests](../../tests/test_print_hooks.py). No feature is enabled without a subscriber.

# U1 Base: SD command source

Identifies a single direct file command for motion and layer subscribers.

Target is klippy/gcode.py on U1 firmware 2.1.2.159.

The SD caller uses run_sd_line for a single unchanged line under the stock mutex. Only the captured original
G0 or G1 handler can receive motion requests. The marker belongs to that command object.
Nested scripts use the existing dispatch path. Layer observers are called after
SET_PRINT_STATS_INFO has returned successfully.

See the [registration contract](../../PRINT-HOOKS.md) and [cross-member tests](../../tests/test_print_hooks.py). No feature is enabled without a subscriber.

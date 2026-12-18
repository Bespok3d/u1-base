# U1 Base: single move speed

Lets registered plugins request speed for one direct SD move.

Target is klippy/extras/gcode_move.py on U1 firmware 2.1.2.159.

Only marked commands capture immutable start and end XYZE coordinates. This happens after the
previous move and after stock extrusion and speed factors for the current move. All interested
owners see the original speed. The lowest valid request wins. An exception, nonpositive value
or nonfinite value keeps the requested stock speed. The modal feed and motion planner are unchanged.

See the [registration contract](../../PRINT-HOOKS.md) and [cross-member tests](../../tests/test_print_hooks.py). No feature is enabled without a subscriber.

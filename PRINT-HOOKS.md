# Print hooks for Snapmaker U1

As a plugin author I want a reliable boundary around a print job and each file move so I
can apply a policy to one job and release it when the job ends.

This local proposal targets the dev branch. The five owners need maintainer approval.
All use the experiment channel and match only firmware **2.1.2.159**. The default Collection
is unchanged. No service is assumed to exist in the public index yet.

| Proposed service | Sole target under klippy | Responsibility |
| --- | --- | --- |
| u1-base-virtual-sdcard | extras/virtual_sdcard.py | Job scope, registration, SD line filters and cleanup |
| u1-base-pause-resume | extras/pause_resume.py | Pre-restore checks and successful pause transitions |
| u1-base-gcode | gcode.py | Direct SD command provenance and completed layer command |
| u1-base-gcode-move | extras/gcode_move.py | Effective XYZE and one requested speed |
| u1-base-temperature-sensor | extras/temperature_sensor.py | Fresh, in-range samples per sensor |

## Registration

At klippy:ready look up virtual_sdcard.print_hooks and check api_version == 1.
Check every method you need first. The first argument is a nonempty owner name, unique per hook.
Registration returns a release function or False. Release is idempotent and an old handle
cannot remove a later registration. Roll back earlier registrations if any required door is
missing or declined. Changes during a notification apply to the next dispatch.
Handlers run in registration order. Never wait for a camera, a network service or a worker.

| Method after the owner argument | Callback contract |
| --- | --- |
| register_start_guard(check) | check() may raise to block preparation, recovery or a resume. Requires pause-resume. |
| register_before_restore(check) | check() validates a paused file before motion. Also consulted on M24. Requires pause-resume. |
| register_before_resume_without_move(check) | check() can decline M24 and RESUME_BASE MOVE=0 before either skips the return move. Requires both updated SD and pause services. |
| register_before_resume(prepare) | prepare() sees current_file and file_position before a timer is scheduled. Includes initial start. |
| register_end(release) | release() clears job state on stop, cancellation, reset, failed start or disconnect. Pauses retain it. |
| register_line_filter(transform) | transform(line) returns one string. A malformed result or exception cancels through the normal SD error path. A shutdown or heater-off command always keeps its original line. |
| register_motion_filter(interested, adjust) | interested(line) selects candidates. adjust(line, origin, target, speed) returns mm/s. Requires gcode and gcode-move. |
| register_after_layer(observe) | observe(gcmd) sees a completed SD layer marker once per layer transition. Requires gcode. |
| register_after_pause(observe), register_after_resume(observe) | observe() runs after a successful state change. Requires pause-resume. |
| register_temperature_observer(sensor, observe) | observe(read_time, temp) receives a sensor timestamp and degrees Celsius. Requires temperature-sensor. |

Checks must be idempotent. A nested resume can cross several preconditions. Raise a Klipper
command error to refuse progress. An observer failure is logged and isolated. An end callback
is for bounded cleanup. Listen to print_stats:stop for the outcome and queue any slow follow-up.

## File and motion policy

Line filters see comments and the stock byte position. Return the input unchanged for unhandled
commands. The SD reader keeps the original cursor, line counter and recovery input. Heating-off
commands must pass through unchanged. Never insert commands or turn off printer protections.
Recovery at a nonzero offset must keep the machine's restored state.

A speed request applies only to a single unchanged direct G0 or G1 file command with the
original handler. The normal parser, mutex and transforms stay in charge. Macros, console
commands, arcs and rewritten lines carry no motion marker. There is no global pending move.
The speed callback sees immutable XYZE tuples including the effective extrusion and the
original speed in mm/s. The lowest request wins. A callback error or invalid speed falls
back to the stock speed. The next move uses the modal feed from the file. Global changes
still use M220 and M221. Existing pressure reset controls belong to u1-base-print-task-config.

The SD loop reads a cached dispatch pointer. With no file subscribers it follows the stock path.
The first motion subscriber reuses one tuple of selected callbacks. The original handler check
still runs inside the parser. Compact and numbered commands use the same path as spaced G-code.
Sensor callback lists are rebuilt on registration and release only.

## Verification

Run `npm ci` and `bash scripts/check.sh`. The [shared tests](tests/test_print_hooks.py)
apply and reverse each fragment at printer strictness. They execute the firmware's SD loop,
G-code parser, movement calculations, pause commands, print stats and sensor callback.
The reactor, equipment, peripheral services and final motion sink are test doubles.
The [fixture inventory](tests_support/snapmaker_source/README.md) records the source image.
A physical U1 test, review of the proposed owners and approval of the service names are pending.
Widen a firmware range only with matching source and a passing proof.

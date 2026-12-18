# U1 Base: pause and resume

Lets plugins check a restore before motion and observe successful pause changes.

Target is klippy/extras/pause_resume.py on U1 firmware 2.1.2.159.

Checks run before INNER_RESUME and the direct RESUME_BASE restore. Notifications follow the actual
change of is_paused in the base commands. MOVE=0 runs the same extra check as M24. Duplicate requests have no effect. Consumers also require
u1-base-virtual-sdcard. Both patches tolerate the other being absent.

See the [registration contract](../../PRINT-HOOKS.md) and [cross-member tests](../../tests/test_print_hooks.py). No feature is enabled without a subscriber.

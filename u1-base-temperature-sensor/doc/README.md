# U1 Base: temperature samples

Reports fresh temperature samples from a selected sensor to subscribers.

Target is klippy/extras/temperature_sensor.py on U1 firmware 2.1.2.159.

Register on the temperature_sensor instance for the requested sensor. Observers receive
(read_time, temperature) on an in-range sample with increasing sensor time. They must return
immediately. A cached status read never refreshes the sample clock. An observer failure leaves
both the stock callback and other subscribers intact. Registrations take effect on the next sample.

See the [registration contract](../../PRINT-HOOKS.md) and [cross-member tests](../../tests/test_print_hooks.py). No feature is enabled without a subscriber.

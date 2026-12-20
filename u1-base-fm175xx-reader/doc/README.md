# U1 Base: RFID reader

Opens the U1's RFID reader to other plugins. On its own it changes nothing: with no plugin
registered, the reader behaves exactly as it does today.

> **Version-sensitive.** This patches Klipper source files on the printer. It ships one fragment per
> firmware generation and the daemon picks the one that matches yours.

## What it patches

`klippy/extras/fm175xx_reader.py`, the driver for the FM175xx reader behind each filament channel.

## The doors it opens

| Door | What a plugin does with it |
| --- | --- |
| `register_card_type_handler(sak, handler)` | Handles a card the stock firmware recognises but does not read |
| `register_card_handler(claim, reader_fn)` | Claims a card the stock read failed on, and reads it instead |
| `register_card_session_hook(owner, session_hook)` | Runs on every card the reader activates, before anything reads it, and is told the channel; several plugins can hold it at once |
| `unregister_card_session_hook(owner)` | Lets that plugin's hook go; the others keep theirs |
| `request_quiet_card_read(owner, channel, on_result, on_klipper_thread=False, fail_fast=False)` | Reads one channel for that plugin alone: the answer goes to `on_result`, never to Klipper |
| `cancel_quiet_card_read(owner, channel)` | Lets that plugin's quiet read go; its owner is answered at once |
| `quiet_card_read_active(channel)` | Tells a hook or handler that the read it runs in is a quiet one |
| `card_read_pending(channel)` | Says whether a read of that channel is asked for or under way |
| `read_nfc_type2_pages(start_page, count)` | Reads NTAG pages through the printer's own reader |
| `write_nfc_type2_pages(start_page, data, allow_protected_pages=False)` | Writes NTAG pages and checks each one; user memory only, unless asked |
| `read_mifare_classic(key_type, sector, key, uid, blocks)` | Reads MIFARE Classic blocks |
| `mifare_authenticate(key_type, sector, key, uid)` | Authenticates a MIFARE Classic sector |
| `transceive(send_bytes, recv_max, ...)` | Sends a raw command to the card |
| `reactivate_card()` | Re-selects the card after a failed exchange |
| `selected_card_uid()`, `selected_card_sak()`, `selected_card_atqa()` | Reads what the reader found |

`session_hook(reader, channel)` runs in the reader thread on every card the reader activates, right
after the card is selected and before anything reads it: the stock MIFARE Classic read, a card type
handler or a claim. It runs whatever the card is and whether or not another plugin wants it, so one
plugin's hook never depends on another plugin being installed. It is once per read attempt, not once
per card: the reader retries a card it could not read, and the hook runs again on each attempt, so
make the hook idempotent across attempts. When a hook is called the card is selected, so it can talk
to it straight away. Whatever the hooks do to the card, the reader puts it back before the read goes
on: it turns the field off so the card falls back to idle, then selects it again. A card that does not
come back is reported as an activation error and is not read on that attempt. The reader thread is not
the Klipper reactor thread: a hook must not touch gcode or reactor objects directly, and must not block
for long. A hook that raises is logged and skipped; the read still goes on. Registering the same owner
again replaces that owner's hook. With no hook registered, nothing of this runs and the card is
activated once per attempt, as on stock.

`request_quiet_card_read(owner, channel, on_result)` lets a plugin look at the card on a channel
without the printer acting on what it finds. The read runs exactly as a normal one does (the session
hooks and card handlers included), but its answer goes to `on_result(channel, card_op_result,
card_type, card_data)` instead of Klipper's card info callback, so the printer neither blanks that
channel's filament when there is no card nor takes up the card when there is one. It returns `False`
and asks for nothing while a read of that channel is pending. A pass of the reader takes the quiet
read when it starts on that channel: one asked for while the channel is already being read waits for
the next pass, so it never takes the answer to Klipper's own read. A quiet read never touches a clear
that is waiting to go out: if a spool was pulled, Klipper still gets the clear, on the pass after.

`on_result` is called exactly once for every quiet read that was accepted. When the read was dropped
before it answered, `card_op_result` is `FM175XX_QUIET_CARD_READ_CANCELLED` (-100) and the card type
and data are empty. That happens when a real `request_read_card_info` on the same channel takes over
(the read then goes to Klipper as normal), when `request_clear_card_info` drops the channel's read
while the quiet read is still waiting, when the `FILAMENT_DT` self test starts on another channel, and
when its owner calls `cancel_quiet_card_read`. An answer runs in the reader thread, under the same
rules as a session hook; a cancellation runs in the thread that dropped the read (Klipper's own, for
a takeover or a clear; the reader thread, for the self test). Pass
`on_klipper_thread=True` and every answer, a cancellation included, runs on Klipper's own thread
instead, through the reactor, so the owner can use gcode and Klipper's objects in it directly. One
that raises is logged, and its answer still never reaches Klipper. `card_read_pending(channel)` is
read-only and is what a plugin checks before it asks.

`cancel_quiet_card_read(owner, channel)` answers that owner's quiet read on the channel with
`FM175XX_QUIET_CARD_READ_CANCELLED` and returns `True`. The answer runs in the thread that called
it (the reader thread, when a hook calls it), or on Klipper's thread later for a read asked for with
`on_klipper_thread=True`. The read itself still runs, if
it was waiting or under way, but quietly: its answer goes to nobody and never to Klipper, and
`card_read_pending` says when the channel is free again. It returns `False` and changes nothing when
that owner has no quiet read there, or it has already been answered.

`quiet_card_read_active(channel)` is read-only and is `True` while the read running on that channel is
a quiet one. A session hook with side effects of its own (one that reports a tag somewhere directly)
checks it to keep a quiet read quiet. Card handlers and claims are not told the channel, so a plugin
that needs this in its handler notes the channel in its session hook, which runs first.

With `fail_fast=True` a quiet read gives up on an empty holder after
`FM175XX_QUIET_READ_NO_CARD_TRIES` (3) wake-ups that nothing answers, and its owner hears
`FM175XX_CARD_ACTIVATE_ERR` at once instead of after the full stock retries, which take several
seconds. Only a holder where nothing answers is given up early: any other activation error means a
card is there, and it is retried in full. It applies to that one quiet read alone, on every firmware:
the printer's own reads keep every retry, and a real read that takes over the channel does too.
Firmware 2.1 and newer have a fail-fast of their own, `enable_first_scan_fail_fast()`, which stock
turns on once at startup for the next scan of every channel; this door does not touch it.

`write_nfc_type2_pages(start_page, data)` writes `data`, whole 4-byte pages, from `start_page` on,
to the card that is selected, so call it where `read_nfc_type2_pages` is called: in a session hook or
a card handler, in the reader thread. It returns `(result, pages_written)`. Before it writes anything it
reads the tag's capability container, and when any page falls outside the user memory that container
names (the UID, lock and capability container pages 0 to 3, and the config, password and lock pages
after the user memory) it writes nothing and returns `FM175XX_TYPE2_PAGE_PROTECTED`. A blank tag whose
capability container is all zeros has no user memory yet, so its first write is the capability
container itself. With `allow_protected_pages=True` those pages are written too. Every user page is
read back after it is written, and a page the tag refuses or that does not read back as written stops
the write with `FM175XX_CARD_WRITE_ERR` and is logged; `pages_written` says how many pages went before it. A
protected page is trusted to the tag's ACK alone, because the password pages always read as zeros
and the lock and capability container bits only ever add to what is there. Data that is not whole
pages of bytes is refused with `FM175XX_PARAM_ERR` before the tag is touched.

The claim door is a list of handlers, not a switch. Several plugins can offer to claim a card at
once, and with none registered the reader takes the stock path unchanged.

## Using it

Install the plugin you actually want; it asks for this one. Klipper restarts and the doors are
there. Nothing to configure.

## Notes

- Patches `/home/lava/klipper/klippy/extras/fm175xx_reader.py`; reverted on uninstall and re-applied
  after an OTA firmware update.
- Snapmaker U1. Fits every firmware from 1.3.0 to 2.2.0.
- See `ATTRIBUTIONS.md`: part of this patch comes from the Extended Firmware overlay.

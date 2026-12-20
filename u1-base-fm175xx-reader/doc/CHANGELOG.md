# Changelog

## 0.4.0 - 2026-12-20

- Opens a write door: `write_nfc_type2_pages(start_page, data, allow_protected_pages=False)` beside
  `read_nfc_type2_pages`, so a plugin that writes NTAG tags no longer builds WRITE commands itself
  through `transceive`. It reads every user page back after writing it and returns
  `(result, pages_written)`, so a caller always knows how far a failed write got.
- The write door is guarded: a page outside the user memory the tag's capability container names (the
  UID, lock and capability container pages, and the config and password pages after the user memory)
  is written only with `allow_protected_pages=True`. A request that touches one without it writes
  nothing and returns `FM175XX_TYPE2_PAGE_PROTECTED`.
- `request_quiet_card_read` takes `fail_fast=True`: that quiet read gives up on an empty holder after
  3 wake-ups nothing answers, so its owner hears about an empty holder in a fraction of a second
  instead of after the full retries. It works on every firmware from 1.3 on, and touches neither the
  printer's own reads nor the stock fail-fast that firmware 2.1 and newer turn on at startup.
- Adds to every fragment and changes none of the existing doors. With no plugin calling them, the
  reader behaves exactly as before.

## 0.3.0 - 2026-12-18

- Opens a card session hook door: `register_card_session_hook(owner, session_hook)` and
  `unregister_card_session_hook(owner)`. A plugin that wants to act on the card on the reader, such as
  one that works on a mounted spool's tag, needs to run in the reader thread and to know which
  channel it is on, without replacing another plugin's handler. The card type door
  holds one handler per SAK and another plugin may own that slot, the claim door only fires after a
  failed MIFARE Classic read, and neither says which channel the card is on. The hook is called as
  `session_hook(reader, channel)` on every card the reader activates, before anything reads it, once
  per read attempt, and several plugins can hold it at once.
- Opens a quiet card read door: `request_quiet_card_read(owner, channel, on_result)` reads one channel
  for a plugin and hands the answer to `on_result` instead of Klipper, so a plugin can look at a
  spool's tag (to see whether it is blank, say, before writing it) without the printer blanking or
  taking up that channel. A real read asked for on the same channel takes over and goes to Klipper as
  normal. `on_result` is called exactly once for every accepted quiet read: with the answer, or with
  `FM175XX_QUIET_CARD_READ_CANCELLED` when a real read took over, a clear dropped it, the
  `FILAMENT_DT` self test started on another channel, or its owner cancelled it.
- A quiet read is taken when the reader's pass over that channel starts. One asked for while the
  channel is already being read waits for the next pass, so it can never take the answer to the
  printer's own read, and it leaves a clear that is waiting to go out alone: a pulled spool is still
  cleared.
- Opens `card_read_pending(channel)`, a read-only check of whether a read of a channel is asked for or
  under way, so a plugin can wait for the printer's own read instead of reaching for the driver's
  private flags.
- Adds to every fragment and changes none of the existing doors. With no plugin registered and no
  quiet read asked for, the reader behaves exactly as before and every read goes to Klipper.
- The card session hook no longer waits for another plugin to hold a claim or the card's SAK. After
  the hooks, the reader turns the
  field off and selects the card again, so nothing a hook did to the card reaches the read that
  follows. With no hook registered, the reader does exactly what it did before.
- Opens `cancel_quiet_card_read(owner, channel)`: a plugin lets its own quiet read go and is answered
  at once with `FM175XX_QUIET_CARD_READ_CANCELLED`; the read still runs, quietly.
- Opens `quiet_card_read_active(channel)`, so a hook or handler knows the read it runs in is quiet.
- `request_quiet_card_read` takes `on_klipper_thread=True` to have every answer delivered on Klipper's
  own thread, so a plugin need not hand it over itself. Without it, answers come as before.
- 0.2.0 (the session hook alone) was never released; it is folded in here.

## 0.1.2 - 2026-12-12

- The page now says what was already true: it fits every Snapmaker firmware from 1.3.0 to 2.2.0,
  including 2.1.2 and the 2.2 beta. It used to stop at the 2.1.0 beta. Nothing changes on the printer.

## 0.1.1 - 2026-10-29

- Fits Snapmaker firmware 2.1.0. That firmware added a fail-fast first scan to the reader driver,
  which moved the lines this plugin's doors sit beside, so 0.1.0 refused to install on it ("Hunk 2
  FAILED") and every RFID plugin that needs the doors went down with it. A printer on 2.1.0 or newer
  now takes its own fragment; the doors it opens are the same, and with no plugin registered the
  reader still behaves exactly as stock, including the new first scan.
- Proved against the 2.1.0 beta (build 157), copied off a U1 running it, and against 2.0.0
  (build 205), extracted from Snapmaker's upgrade image.

## 0.1.0 - 2026-08-22

- First release. Opens the doors described in `README.md`. With no plugin registered against them,
  the printer behaves exactly as it did before.

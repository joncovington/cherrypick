# cherrypick-calendars: reference

The full text behind the condensed sections in CLAUDE.md, under the same headings. The rules there are the same; this adds the mechanics.

## The experiment design

One plan, N books: every book's positions for a week come from the SAME entry plan — identical
strikes, mids and modelled costs — so any divergence is exit policy and nothing else.

- **`control`**: sell every leg in the Friday exit window. No stops, targets or weekend hold.
- **`path`** (permissive superset, MEIC's `open` precedent): never closes; shorts run to Friday
  settlement, longs ride the weekend and sell on their Monday expiration morning. Its job is the
  recorded per-tick mark path (`dc_marks`) everything else derives from.
- **Past `advised:<experiment name>` rows** (the advisor's paper books, to 2026-10-12) are history:
  each keeps its own arm, never pools into the book it shadowed, and reads its base arm's config
  (`engine.base_book`, the last segment) without its frozen `advice_params`. A config's leftover
  `advice` block is ignored.

**`control` and `path` differ in short AND long handling at once — a deliberate exemption** from
the one-variable rule. Single-variable questions are answered by the read-side grid. Do not "fix" it
with intermediate books.

**The exit grid is derived read-side, not run as books.** `exit_policies.py` replays profit targets
(10/20/30% of debit), stops (25/50/100%), the short-strike-touch side close, exit timings (Thursday
close, Friday noon, Friday close) and both long dispositions over `path`'s recorded marks, tick by
tick at recorded prices through the live cost stack.

**Validated against reality every run.** `validate_against_control` re-derives `control` from its
own marks and must match its real recorded net **to the cent**; `expiry-longs-mon` likewise against
`path`. The Friday regime's `friday:control` and `friday:path` are validated the same way, and
`friday:path` weeks feed the table under their own `dc_7_*` tag (`PATH_ARMS`, `VALIDATED_ARMS` —
an arm joins only by being named there). A derivation that cannot reproduce the books beside it has no business ranking policies.
The tolerance is $0.01 (rounding).

**A Friday-entry regime** (`friday_entry`; the example ships it `enabled: false`) —
[docs/friday-entry-arm.md](friday-entry-arm.md) (`dc_7_10` vs this `dc_4_7`). It is NOT a fourth
book: it prices its own snapshot and strikes at 15:50-16:00 on the Friday before (`friday_entry`
block, `clock.friday_entry_plan`), books `friday:control` and `friday:path` (`engine.FRIDAY_PREFIX`;
`base_book` reads the last segment, so they manage, settle and dispose as their bases), and is
skipped while the week's Monday-regime exits are still pending. Read it with these in mind:
- **`dc_paired_debits`** (the Monday-moment price of the Friday strikes, the low-variance
  Friday-vs-Monday read) holds rows only from 2026-10-19; earlier weeks cannot be backfilled, because
  the cache keeps no Monday-morning history. The 15-paired-weeks bar in the regime doc counts from there.
- **The regime's arrival (first entry 2026-09-04) was never journaled as a break**, though the regime
  doc says it should be: a reader comparing the module's weeks across that date must know which regime
  they are reading.

## Two settlement styles, one set of numbers

`settlement_style` per underlying: **`cash`** (SPX, XSP) is European intrinsic at the bell;
**`physical`** (SPY) is American delivery — an ITM short hands over 100 shares per contract, held
until the next session's disposal, so a Friday short carries stock across the **weekend**. A symbol
declared as neither is refused at entry (`unknown_settlement`). Adding a style is a code change, not
a config edit; `cash_settled_symbols` is the pre-SPY spelling and still reads.

**Delivered shares are booked at the settlement spot, not the strike.** For a short put at K,
credit E, settlement spot S_f, disposal S_m:

| | |
|---|---|
| option leg | `E − (K − S_f)` — the existing intrinsic accounting, untouched |
| share leg | `S_m − S_f` — long shares, basis S_f |
| total | `E − K + S_m` — the true cash flow: take E, buy at K, sell at S_m |

Basing shares at K would double-count. Physical is cash **plus** a share leg; cash is the case where
the share term is zero — so one settlement path, derivation and validation serve both.
`tests/test_engine.py` asserts it against raw cash flow for both sides. A week does **not** close
while shares are outstanding (`finalize_if_done` treats them as an open leg), and an undisposed
share position makes an expiry policy `derivable: False`, never zero.

**Ex-dividend weeks are excluded, not modelled.** SPY's ex-dates land on the short-expiry Friday, and an
ITM short call is really assigned at the close *before* the ex-date, a session before this module books
anything; an ex-div week is a different trade from the one under test, and the third-Friday rule fails on
the issuer's own dates while aggregators disagree by a day. Entry refuses the whole week when a declared
ex-date falls in `[entry_session, back_expiration]` — the full span, because Friday-delivered shares
ride the weekend. Dates live in config's `dividends` block, declared from the issuer's schedule and
**refreshed annually by hand**: they cannot be computed and cannot be fetched (no network on a loop
path). A week past `declared_through` refuses too (`dividend_calendar_lapsed`) — a missing table and
"no dividend" must never look alike.
**The skips bias the sample deliberately**: ~four weeks a year, exactly the quarterly-expiration
weeks, so the policy table covers ordinary weeks only.

**Weighed and left unmodelled: other assignment drivers** (interest-carry exercise of deep-ITM
puts, random assignment). The P&L transfer is the abandoned extrinsic (pennies, in our favour); a
same-strike calendar's deep-ITM short is hedged by an equally-ITM long; and the timing error runs
conservative (a Thursday assignment would dispose Friday with no weekend hold, while the model books
one).

**`capital` is not the whole risk story for `path`.** `cherrypick.core.ledgers` reports `dc_week`
capital as `entry_debit × 100 × quantity` — right for `control` and every policy exiting before the
bell, but delivered shares' weekend move is not bounded by the debit. Read a `path` or `expiry-*`
drawdown as including it.

## Layout

| file | role |
|---|---|
| `src/cherrypick/calendars/clock.py` | ET clock + week anchors, holiday shifts, structure tags. Pure. |
| `src/cherrypick/calendars/engine.py` | EM targeting, strike **intersection**, structure math, settlement decomposition, fee stack. Pure. |
| `src/cherrypick/calendars/provider.py` | snapshots from the stream cache, read-only, refuses rather than guesses. |
| `src/cherrypick/calendars/management.py` | per-book verdicts + execution gate + the params choke point. Pure. |
| `src/cherrypick/calendars/book.py` | decisions → ledger rows: entries, closes, settlement, share disposal. |
| `src/cherrypick/calendars/paper_loop.py` | mark, manage, enter on the entry day, settle at the bell. |
| `src/cherrypick/calendars/exit_policies.py` | the read-side derivation and its validation — the module's point. |
| `src/cherrypick/calendars/analytics.py` | the one read-only query layer. |
| `src/cherrypick/calendars/db.py` | schema, additive migrations, stale-writer guard, writers. |
| `src/cherrypick/calendars/stream_request.py` | declares symbols, open legs and the two expirations. |
| `src/cherrypick/calendars/cli.py` | `status` / `headline` / `policies` / `validate` / `record-break`. |

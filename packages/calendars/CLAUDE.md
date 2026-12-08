# cherrypick-calendars

**Retired 2026-11-21; off by default.** Research item 38, the module's own rule at real quotes, failed
every arm. Both books and the Friday entry are off in the example config; positions opened
before the switch run to their own exits. To reinstate: set `modules.calendars.enabled` to true in the
suite config and `enabled` to true on the book or books you want in `calendars.json` (and
`friday_entry.enabled` for the Friday regime), then restart `calendars-paper`.

This module's old word `book` is the root's `arm`; the column is still `dc_positions.book`.

Weekly SPY double calendars, a paper-only forward exit-parameter experiment (posture: root file).
Every Monday (Tuesday after a Monday holiday) at 10:00 ET: a put calendar at the expected-move-down
strike and a call calendar at the expected-move-up strike, shorts expiring that Friday, longs the
following Monday. Entry is deliberately unconditional; the one question is **which exit rule makes
this structure worth anything, net of costs?** The underlying is SPY, chosen for buying power (a
calendar's requirement is its debit, and SPY is a tenth of SPX's notional for the same structure). XSP is
the same tenth but its median option spread is 26% of mid against a `max_leg_spread_pct` of 0.25, so the
median leg would fail the execution gate; SPY's median is 3%. What SPY costs is the settlement model
(physical delivery, below). Suite-wide context: the root [documentation index](../../docs/README.md).

## Measurement boundaries (never pool across these)

- **2026-08-15:** the underlying changed from SPX to SPY. Rows before it are SPX.
- **2026-09-17:** advice tags settle; `advised:control` / `advised:friday:control` before it still
  resolve by name.
- **2026-10-12:** `validate_against_control` tolerance tightened from $0.50 to $0.01. The old tolerance
  hid a $0.49 bias on every `path` week (the long disposal's cost was missing from the recorded-close
  fallback), so `expiry-longs-mon` in the policy table is $0.44-0.49 a week lower than before. This
  corrected a wrong number, not a measurement. The same day the exit grid began to cover `friday:path`
  and the Friday arms were validated; the Friday weeks before it were neither in the table nor validated.
- **2026-10-15:** `time_exit` left the advice bounds. The read side already replays every time exit over
  every week's real marks, so a forward advised arm on it buys nothing the replay does not. The
  parameter stays for an arm to set.
- **Exit-gate absolute spread floor** (`exit_gate_absolute_spread_floor`, journaled): see honesty rule 8.

## The experiment design

- **One plan, N books**: every book's positions come from the same entry plan, so divergence is exit
  policy alone. `control` sells in the Friday window; `path` never closes and records the mark path.
  Past `advised:` rows are history and never pool.
- **`control` and `path` differing in two ways is a deliberate exemption.** Do not "fix" it with
  intermediate books; single-variable questions are the read-side grid (`exit_policies.py`).
- **The derivation must reproduce the real books to the cent** (`validate_against_control`, tolerance
  $0.01), or it has no business ranking policies. An arm joins only by being named in `PATH_ARMS` /
  `VALIDATED_ARMS`.
- The Friday-entry regime is not a book; its arrival (2026-09-04) was never journaled as a break, so
  know which regime a week was under.
Full text: [docs/reference.md](docs/reference.md), same heading.

## Two settlement styles, one set of numbers

- `settlement_style` per underlying: `cash` (SPX, XSP) or `physical` (SPY); anything else is refused
  (`unknown_settlement`). A new style is a code change.
- **Delivered shares are booked at the settlement spot, not the strike** (basing at K double-counts);
  a week does not close while shares are outstanding, and an undisposed share position makes a policy
  `derivable: False`, never zero.
- **Ex-dividend weeks are excluded, not modelled**; dates are declared by hand, and a week past
  `declared_through` refuses (`dividend_calendar_lapsed`). The skipped weeks bias the sample on purpose.
- `capital` does not bound `path`'s weekend share risk; read its drawdowns as including it.
Full text: [docs/reference.md](docs/reference.md), same heading.

## The honesty rules

1. **Net of the modelled fee and slippage stack** — per-symbol index exchange fee (SPX
   $0.60/contract; SPY none), the $5-per-ITM-symbol settlement/assignment event, SEC and FINRA
   pass-throughs on share disposal, and the suite's slippage model.
2. **Exit rules are declared up front, never tuned mid-experiment**; a removed rule keeps its
   negative result on the record.
3. **A hole in the mark path is `derivable: False`, never zero.**
4. **Structure tags never pool.** A Tuesday-entry `dc_3_6` or holiday `dc_4_8` is a different trade
   from `dc_4_7`; every read surface groups by tag.
5. **Changing the tick cadence is a journaled measurement break** — it bounds replay precision.
6. **A refused mark is still a row** (`dc_marks.usable = 0` with the refusal; `dc_snapshots` is the
   feed ledger).
7. **The policy table travels with its validation.** No surface shows the ranking without it.
8. **A spread is judged in money as well as percent, per leg.** The exit gate refuses a leg only when
   wide on BOTH `max_leg_spread_pct` and `max_leg_spread_abs`: a near-worthless short at
   `0.00/0.01` is a one-cent buyback and a 200% ratio. curve exempts the short leg from this at
   ENTRY (its premium is the whole credit); on exit every leg is closing and a penny is a penny.
   Journaled `exit_gate_absolute_spread_floor`; earlier weeks report under `pre_break` in `validate`,
   not as mismatches.

## Data source and liveness

4DTE/7DTE chains come from the `expirations` request field, computed from the calendar (the next
entry's Friday and following Monday, plus any expiration still held), so the request changes only at
an ET date boundary — never mid-session. The provider refuses rather than guesses. On a third-Friday
week the OCC-root filter admits only the PM-settled weekly; if none is listed the week is skipped and
journaled (`not_weekly_listed`), never traded on the AM monthly.

**Liveness is published, not inferred.** The loop touches `state/calendars.heartbeat` at the **top
of every tick, before any gate**, and the supervisor measures silence against it. **Never make this
loop's log carry reliability meaning again**: every log line is event-driven, so a week holding no
position writes nothing and a healthy quiet loop looks wedged; supervising on it restarts the loop and
loses ticks, which would punch holes in the mark path.

## Live-trading prerequisites

Skipping ex-div weeks is a paper simplification only. Any live path MUST first have (a)
**post-assignment management** — detecting surprise/early assignment and a defined disposal/repair
procedure, since live assignment cannot be excluded by skipping weeks — and (b) a **calculated
ex-div decision** priced as expected assignment cost against the week's edge, never a default.
Prerequisites, not enhancements. The config has no live gate: the suite's surfaces show this module
as "no live path" because it is not in the orchestrator's `config.LIVE_PATH_MODULES`.

## Layout

Pure modules: `clock.py`, `engine.py`, `management.py`. `provider.py` refuses rather than guesses;
`exit_policies.py` (the derivation and its validation) is the module's point; `analytics.py` is the one
read-only query layer. The file-by-file table is in [docs/reference.md](docs/reference.md).

## Commands

Commands to run the package, its tests and its lint are in [README.md](README.md#commands).

Config: `config.example.json` → `config.json` (git-ignored) or `~/.cherrypick/config/calendars.json`;
the example is the design document — read its `_note` keys first.

## Guardrails and couplings

- **Paper only; no live path**, no order code (see prerequisites above).
- **Deterministic decision path**: `engine.py` and `management.py` are pure over pre-fetched
  snapshots — a policy table is only worth its reproducibility.
- **Orchestrator couplings — don't change silently:** the paper DB path
  (`~/.cherrypick/data/calendars/paper_trades.db`, also load-bearing for review) and its `dc_week` schema, read through `cherrypick.core.ledgers` (coverage enforced by the
  orchestrator's schema-coverage test).
- **The console's `/calendars` page must not re-implement `exit_policies` or `clock.week_plan`**; it
  calls `cli.py`'s `policies` and `status` as a subprocess. A second derivation could drift exactly
  where the validation cannot see; a second holiday calendar could disagree with the one traded.
  **Keep `cli.py`'s JSON shape stable**, or the page degrades to an error banner.
- Scratch work in `.tmp/`. Tests isolate by an **autouse** temp-home fixture (`tests/conftest.py`),
  never opt-in.

## Status

Complete and tested end to end. The policy table is empty until completed weeks exist and
underpowered until many do. A Monday with no fresh option quotes in the cache takes no position
(`no_fresh_quotes`, journaled `week_skipped_entry_window_exhausted`): correct behaviour on a stale cache,
and worth watching on entry Mondays.

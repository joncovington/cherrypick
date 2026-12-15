# cherrypick-weeklyput

⚠️ **EXPERIMENTAL.** Item 57's unhedged arm in paper: on each weekly expiry that is not a standard
monthly, sell the put nearest 10 delta on SPX (SPXW), SPY, QQQ and IWM seven calendar days before
the expiry, and hold it to the expiry's posted close. No hedge, no stop, no exit. **Paper-only,
credential-free, no live path** (posture: root file). Ledger:
`~/.cherrypick/data/weeklyput/paper_trades.db`. Declared for paper as item 69
(`research/edge-hypotheses-plan.md`). The same experiment also exists as the `weekly-put` group in
`packages/automations` (shipped off); its record is separate and never pooled with this module's, and
this module runs beside it until item 69 has its cycles.

A second arm, `spread-long3`, sells the same put and buys the put nearest 3 delta below it at the
same close: item 78's `long3`, which **failed** its backtest on every bar. It runs in paper as item
112, a record with no tested edge.

## Why it exists

Item 46 passed one cell of forty, the equity-index 10-delta put at 7 days on the monthly expiries,
hedged. Item 57 read the same trade on the weekly expiries item 46 never saw: the hedged arm failed
and the **unhedged** arm passed every check (Holm across the two arms, both time-halves, 1.5x costs,
3 of 4 names). Its pass branch is a paper arm, and this is that arm. Its figures stay local
(`~/.cherrypick/data/backtest/results/research/item57/`), as every licensed result does.

## The rule (item 57's, unchanged)

- **Expiries** (`clock.py`): a week's Friday, or the Thursday when the Friday is a holiday; never a
  standard monthly (third Friday, or the session before it); never a weekly whose 7-day trade shares
  a session with a monthly's. `test_clock.py::test_calendar_matches_item57` checks every week
  2016-03 to 2026-10 against the study's own calendar.
- **Entry session:** the first session on or after the expiry minus 7 calendar days.
- **Leg** (`engine.py`): the put whose Black delta, on the parity forward at zero rate, is nearest
  0.10, among puts with a positive bid and an implied vol, up to 5% in the money. The 8- and
  12-delta neighbours are recorded, never traded.
- **Money:** one contract a name, sold at mid; slippage `core.fees`' fraction of the spread as its
  own column; trading fees `core.fees.ic_open_fee` for one sold leg; settled at intrinsic, with the
  cash-settlement charge on SPX and, on an ETF, the assignment and the delivered shares sold at the
  same close. `test_engine.py::test_matches_item57_unhedged_trade` checks pick, credit, costs and
  net against item 57's `trade_pair` to the cent.
- **Measured:** net in bp of the entry forward notional (100 x F); per cycle, the equal-weight mean
  over the names that traded it (`analytics.cycles`).

## The spread arm (item 78's `long3`, item 112)

- **Arms are config.** An arm block may carry `long_delta` (a delta strictly between 0 and the
  short's 0.10; anything else is a config error `cli check` names) and `names` (a list that may only
  narrow the configured names). `spread-long3` is `long_delta` 0.03 on SPY, QQQ and IWM. SPX is left
  out: its spread is tens of points wide, so one contract risks several thousand dollars. It ships
  off in `config.example.json`.
- **The short leg is the unhedged arm's put, unchanged.** The long leg (`engine.pick_long`) is the
  priced put strictly below the short whose delta is nearest `long_delta`. Two refusals, each retried
  on the next window tick: `long_not_bracketed` (no quoted put below the short on one side of the
  target, because the band may stop short of it; the 1.5% to 12% band holds a 3-delta 7-day put up
  to an implied vol of about 45%) and `no_credit` (the long mid at or over the short's).
- **Money:** the credit is the two mids' difference; slippage on both legs; the opening fee for two
  legs with one sold; at the posted close the short leg's intrinsic less the long's, and each
  in-the-money leg's settlement charge (an upper bound on an ETF when both are, item 78's
  convention). `capital` is the width x 100 x quantity less the credit.
  `test_spread_matches_item78.py` checks pick, credit, payoff, costs, net and capital against item
  78's own `spread_trade` to the cent, so this package's CI job installs `packages/backtest`.
- **Measured:** net over `capital` per cycle (`cycle_net_on_capital`), item 78's measure, read by
  item 112's forward check (`net_pnl` per `capital`, judged on paper alone). `core.ledgers` reads a
  spread's stored capital and the naked put's strike x 100.
- **Marks** need both legs: a spread with either leg's quote stale or unusable is a refused mark.

## What paper adds, and says

1. **The entry is a close-of-session fill, not an end-of-day quote.** The window opens 15 minutes
   before the close (15:45; on an early close it is not used: see below) and stays open 10. A name not entered by its
   end is `missed` for that cycle; **nothing fills after the window** (guard mutant
   `weeklyput-no-fill-after-window`). Item 69's `scripts/weeklyput_item69.py track` reads the gap
   against item 57's replay of the same trades.

   **A half day is not traded.** When the entry session is an NYSE early close each name of the cycle
   is `missed` with `half_day_no_entries` from the first tick, and the entry is not made up on another
   session, which would be a different rule from item 57's. The window is never used, so `run_status`
   says so (`half_day` true, `decision_window` and `entry_today` null, `entry_refused` the reason) and
   the stream request asks for nothing of that cycle, neither the warm chain the session before nor
   the puts on the day. `clock.decision_window` itself still gives 12:45 to 12:55. `--force` skips
   the window and never this refusal: a forced run on a half day also refuses `half_day_no_entries`.
   The refusal is a declared boundary (key `half_day_no_entries` in `measurement_breaks`, dated
   2026-12-04, the first entry session after #1491): entries before it may include a half day's
   entry, as the four puts of 2026-11-27 do, and entries from then on never do.
2. **A 10-delta that is not bracketed is refused** (`delta_not_bracketed`). The study's chains held
   every strike; the stream cache holds what was subscribed. The nearest quoted put is a different
   trade when the window stops short of the true 10-delta strike.
3. **The settlement print is the posted close** (`stream_summary`: the next session's
   `prev_day_close`, or the session's own `day_close` once it is over), never the last trade, which
   for an ETF runs after the bell. So a Friday expiry usually settles on Monday morning. A close
   still missing two sessions on is logged for `--settle --date --symbol --price`.
4. **Early assignment is measured, never modelled.** An in-the-money ETF put whose time value falls
   under `assignment_extrinsic` is flagged (`assignment_exposed_at`); the paper result books the
   put to expiry regardless, so the ETF names stay an upper bound, as item 57 said.
5. **No share is carried past the expiry session.** An assigned ETF put is booked as shares sold at
   the same close, the study's convention; a real assignment would carry the weekend gap.
6. **A refused mark is still a row**, and so is a missed cycle (`weeklyput_entries`).

## The money layout

A position is one short put, or on a spread arm one short put and the put bought below it. Signed
cash flow, whole-position dollars:
`entry_value` (the credit, +) + `exit_value` (minus the intrinsic paid, or 0) = `gross_pnl`;
`gross_pnl` − `fees` − `settlement` − `slippage` = `net_pnl`. `exit_reason` is `expired`,
`settled` (SPX in the money) or `assigned` (an ETF in the money). `net_bp` is net over `notional`.

## Stream needs (`stream_request.py`)

The four names as underlyings, Quote-only, `nearest_window` false; the cycle's expiry only from the
session before its entry session through the entry session; on the entry session alone, the listed
puts `put_band` below spot (1.5% to 12%), named one by one, because a per-symbol `window_hints`
would widen every SPX window in the suite; every open leg, a spread's long put included, through a
ledger `leg_source` (`db.OPEN_LEGS_SQL`). About 300
extra subscriptions on an entry session and a handful the rest of the week.

## Layout

`clock.py` (the calendar and the window, pure), `engine.py` (forward, pick, sale, settlement,
pure), `provider.py` (read-only cache views), `db.py` (ledger), `paper_loop.py` (the tick),
`stream_request.py`, `analytics.py` (cycles and the forward read), `armwords.py` (each arm's settings in
words for the console's Compare › settings), `cli.py` (status, positions, cycles, summary, marks,
calendar, arm-settings).

## Commands

Commands to run the package, its tests and its lint are in [README.md](README.md#commands).

`paper_loop --force` acts outside the window, for testing only. It never overrides the half-day refusal.

## Boundaries

Measurement-affecting changes (the window, the band, the names, the delta, the settlement print,
which arms exist) go to a declared boundary with a `measurement_breaks` row. The rule is item 57's
(and the spread arm's, item 78's): a change to it is a different trade from the one judged, and
needs its own item. An arm's first position writes its own boundary, `arm_added:<arm>` dated the
session it first entered, with its `long_delta` and names (`paper_loop.record_arm_boundaries`, every tick of an entry session): a new arm's
record is never pooled with another's.

**An arm whose block does not read is refused alone** (`sound_arms`): a bad `names` or `long_delta`
journals `config_error` for that arm each session and the other arms enter as ever. `cli check` names
the same error ahead of the session.

The console's weeklyput readers are tested against `console/server/test/fixtures/weeklyput-ledger-schema.sql`,
generated from `db.connect` and pinned by `tests/test_console_schema_fixture.py` (regenerate with
`REGEN_CONSOLE_FIXTURE=1` after a schema change).

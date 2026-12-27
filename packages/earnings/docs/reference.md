# earnings reference

The earnings CLAUDE.md points here.

## Tool Reference

All operations via `python -m cherrypick.earnings.tt <command>` (broker), `python -m
cherrypick.earnings.scanner <command>` (engine), `python -m cherrypick.earnings.strategies.<name>
<command>` (strategy). JSON to stdout.

`--profile` is the flag's historic spelling: it selects an arm (the whole `strat_test` family, or one `strat_test:<strategy>` arm). The ledger column is `arm`.

| Command | Purpose |
|---|---|
| `python -m cherrypick.earnings.scanner get_calendar --date MM/DD/YYYY` | Tickers with earnings on this date |
| `python -m cherrypick.earnings.scanner get_iv_rv --symbol X` | IV/RV ratio from DoltHub |
| `python -m cherrypick.earnings.scanner get_winrate --symbol X [--lookback_quarters N]` | Historical winrate backtest |
| `python -m cherrypick.earnings.strategies.<name> get_candidates --date MM/DD/YYYY` | Full accept/reject scan with reasons, ranked candidates, selected (after cap/correlation) |
| `python -m cherrypick.earnings.strategies.<name> get_order --symbol X --earnings_date DATE --earnings_timing "..."` | Build a concrete order (strikes, legs, credit/debit) |
| `python -m cherrypick.earnings.tt secrets_status` / `secrets_set` | Check/store OAuth credentials |
| `python -m cherrypick.earnings.tt get_connection_status` | Verify OAuth session |
| `python -m cherrypick.earnings.tt get_quote --symbol X` | Live underlying price |
| `python -m cherrypick.earnings.tt get_option_chain --symbol X --expiration DATE --include_greeks --include_quotes --include_oi --include_volume` | Live chain for re-verification |
| `python -m cherrypick.earnings.tt get_market_metrics --symbol X` | Market cap for liquidity gates |
| `python -m cherrypick.earnings.tt get_account_info` | Buying power, NLV (read only); sizing uses `available_capital_paper_mode`, never a real balance |
| `python -m cherrypick.earnings.db get_open_positions` / `save_trade` / `save_close` / `get_open_legs` / `save_leg_close` / `log_scan` / `save_entry_review` / `get_entry_reviews` | Persistence (the historic ledger of orders placed before v0.12.0, written by nothing now) |
| `python -m cherrypick.earnings.db_paper` (same, plus `get_pnl_summary`) | Persistence (paper) |
| `python -m cherrypick.earnings.rank_strategies get_ranked_symbols --date MM/DD/YYYY` | All strategies × all symbols, each symbol's best, ranked; audit trail to `scan_log`. |
| `python -m cherrypick.earnings.symbol_watch refresh [--days 10]` | Manual/backfill forward-preview scan (the loop's `forward_scan` normally does this). Next `--days` **trading** days, pre-filtered to tastytrade's "Liquid Symbols" + "High Options Volume" + "tasty Earnings" watchlists (`tt.py get_watch_universe`); writes a metric vector and a recommended/near_miss/fail `tier` (`classify_tier`) to `symbol_watch.json`. Tier thresholds are the **loosest bar any live strategy applies**, read from their config (`_tier_thresholds`) — never a parallel ladder; `_TIER_DEFAULTS` only fills undeclared criteria. Perishable criteria (`_PERISHABLE_TIER_CRITERIA`: IV/RV, term structure, expected move, OI) can reach only `near_miss`, never `fail`; only price, winrate and average volume disqualify this early. **Display ranking only** — never a decision or an order, never run from the entry/exit loop. |
| `python -m cherrypick.earnings.paper_loop once` | **One managed-loop tick** (what the supervisor fires every 60s): phase from the clock, marks every open position, acts on what the gates allow, records `loop_iterations`. Single-writer lock (`core.looplock`: a live holder is never stolen however long it runs, a dead one is reclaimed at once); a tick that cannot get it exits OK with `status: busy` (the entry scan legitimately holds it ~25 min). The manual `strat_test_harness` takes the same lock and refuses with `busy` rather than run beside the loop. |
| `python -m cherrypick.earnings.paper_loop status` | Phase, last iteration, open count, lock state. No broker. |
| `python -m cherrypick.earnings.paper_loop check` | Would a tick stop on the config? Runs the tick's own config steps and writes nothing. |
| `python -m cherrypick.earnings.paper_loop backfill-hold-days [--apply]` | Derive `hold_days` for closed rows that predate the column. **Dry by default.** |
| `python -m cherrypick.earnings.paper_loop record-break --key K [--date D] [--old X] [--new Y] [--note N]` | Record a `measurement_breaks` row: never pool across that date. |
| `python -m cherrypick.earnings.paper_loop settle-expired [--apply]` | Settle open positions whose legs already expired, at intrinsic against the expiration day's close (`front_expiry` for a calendar whose back month is listed). **Dry by default**; deliberately human-run — every one lands in the measurement. For backlogs; the loop settles by itself. |
| `python -m cherrypick.earnings.strat_test_harness run_entries --date MM/DD/YYYY` | **Strategy-testing only** (`docs/strategy-testing-plan.md`): a paper trade for **every** strategy clearing the screen on **every** viable symbol, into the strat_test books (`arm='strat_test:<strategy>'` per `strat_test_portfolio`) — forced sampling, since single-best selection would starve most strategies. Always paper. |
| `python -m cherrypick.earnings.strat_test_harness run_closes` | Close every open strat_test position via `scanner.compute_generic_exit_debit`, cost-adjusted by `costs.py`. |
| `python -m cherrypick.earnings.screen_report [--mode live\|paper] [--profile X] [--strategy X] [--since YYYY-MM-DD] [--limit N] [--what-if REASON=THRESHOLD] [--cost-gate F] [--json]` | Why the screen rejected what it did (CLI over `screen_metrics.py`; reads `scan_log` only — safe mid-session). Funnel; reasons with a **sole-blocker** column (only sole blocks are rescuable by a threshold change); distance to the bar; co-firing gates; `_unverified` rejections as coverage gaps. **Cost-to-risk** per strategy with `--cost-gate` (default 0.05/0.10/0.15) — record-only, derived from `entry_cost`/`exit_cost`/`capital_at_risk`, the one counterfactual that may report P&L (those trades were taken). `--what-if` reports **counts and symbols only, never P&L**. Rows are classified first (`screen_metrics.classify`: four incompatible `scan_log` vocabularies) and exclusions are printed, never silent. `--json` is what the console's screening tab reads (`breakdown` is its counts: what opened, why the rest did not, and how far each sole block sat from its limit) — one derivation, two renderers; the console must not re-derive it. |
| `python -m cherrypick.earnings.entry_replay --screen "winrate=off,iv_rv_ratio=near_miss"` | Read-side replay of a proposed entry screen over `entry_reviews` joined to outcomes (`docs/screening-criteria.md`, "Replaying a screen"). `measured` carries P&L; `counterfactual` never does. |
| `python -m cherrypick.earnings.exit_replay missed-targets --strategy iron_condor` | Read-only: the strat_test trades that crossed their profit target and closed otherwise, each first crossing classed, with every loser's executable peak banded by measurement-break interval (`docs/10-exits.md`, "Execution gates"). |
| `python -m cherrypick.earnings.exit_replay derive --strategy iron_fly --policy protect-half` | Read-only replay of a named exit policy over a strat_test book's executable marks: recorded vs derived net by measurement-break interval, with the control re-derived as a validation (`docs/10-exits.md`, "Replaying an exit rule"). |
| `python -m cherrypick.earnings.entry_hypotheses [--strategy iron_condor]` | Read-only scoring of the declared entry hypotheses over the strat_test books: design and forward rows kept, skipped or unscored, a verdict once 70 forward events are in, and a front-expiry cross-tab (`docs/measurement-boundaries.md`). |
| `python -m cherrypick.earnings.changes [--db PATH]` | Read-only: every filtered and exit arm against its control in one shape, from the two reads below: each closed pair, the pairs the rule changed and the rest added up apart, the interval, both of the verdict's tests so far, and its status. The console's changes tab draws it. |
| `python -m cherrypick.earnings.exit_arm [--strategy iron_condor\|expected_move_butterfly] [--db PATH]` | Read-only paired read of an exit arm (`exit:protect-breakeven:iron_condor`, the default, or `exit:hold-3:expected_move_butterfly`) against its control from 2026-12-21: each control trade paired or undetermined, unpaired arm rows, the exit's effect (pairs it closed on its own exit reason) and execution drift (every other pair) apart, an event-resampled interval, and a verdict once 70 control events are in (`docs/measurement-boundaries.md`). |
| `python -m cherrypick.earnings.filtered_arm [--strategy iron_fly]` | Read-only paired read of the filtered arm against its control from 2026-12-21: each control trade kept, skipped or undetermined, unpaired arm rows, the skip effect and pair drift apart, an event-resampled interval, and a verdict once 70 control events are in (`docs/measurement-boundaries.md`). |
| `python -m cherrypick.earnings.cli arm-settings [--config PATH] [--session YYYY-MM-DD]` | Each registered strategy's settings in words, as an arm (`strat_test:<strategy>`), for the console's Compare › settings (`armwords.py`): resolved as the harness resolves them, and running, off or retired on the session (default today in Eastern). Reads the config only. |
| `python -m cherrypick.earnings.strategy_report [--mode live\|paper] [--profile X] [--strategy X] [--since YYYY-MM-DD]` | Per-strategy report: count vs 30/100 targets, win rate, profit factor, net expectancy, Sharpe, max drawdown, IV crush, regime coverage. `--mode` (default `paper`) picks the DB and the header says which; `--profile` defaults to the strat_test family (paper) / `default` (live). `--json [--since D] [--include-flagged]` prints the **verdict model** (`verdict.py`) the console's Earnings › performance tab renders and must not re-derive: per control arm net, net ÷ capital at risk and expectancy with a fixed-seed 90% bootstrap **clustered by event** (symbol + open session — a trade count is not significance), cost drag, net by exit reason, worst-three-event concentration, stops that were green first, covariate terciles. Only strat_test books are read: any other book, a past advised twin among them, is history and is neither pooled nor paired. Rows a dated `FLAG_RULES` entry marks as recording a defect are excluded unless asked for, and all are listed so the history can mark them. |

## Trade-analysis report

`python -m cherrypick.earnings.trade_report [--write] [--db PATH]` builds the trade-analysis report
(`cherrypick.core.tradereport`) from the paper ledger, opened read-only. Without `--write` it prints
the document; with it, it writes `trade_report-paper.json` in the data home. The orchestrator runs it
at `paper.trade_report_at` (16:50 ET, trading days).

- **Scopes:** one per arm the paper loop runs (controls, the filtered arm, the exit arms), never
  pooled; a past `advised:` twin has none. Each reads trades entered on or after 2026-11-06, the last
  boundary that changed a control's entry or exit.
- **Credit:** a credit structure's floor counterfactual holds a loss to 1× its entry credit
  (`entry_credit` × 100); a debit arm reads that tile and loss ÷ credit as n/r.
- **Bands:** IV ÷ RV (0.75, 1.0, 1.3), move dispersion (0.10, 0.20), implied ÷ average actual move
  (0.9), capital at risk (500, 1500, 2500), expected-move method, report timing (from
  `entry_reviews`; an assumed time is its own bucket) and Ending (the arm's own exit reasons). A
  bucket inside a declared entry hypothesis reads forward-test. Under 50 trades the bands and
  candidates are withheld.

## Config Options

Authoritative list: `config.example.json`; explanations: `docs/03-configuration.md`.

| Option | Purpose |
|---|---|
| `available_capital_paper_mode` | Simulated NLV for paper's `max_risk_per_trade_pct` cap — never the real broker balance. Size it to the capital you want the paper book to represent, or the cap rejects every order. |
| `max_concurrent_earnings_positions` | Account-wide cap on overnight positions |
| `entry_window_start` / `entry_window_end` | Entry window, e.g. `15:30` / `15:55` ET |
| `close_window_start` | Close window start, e.g. `09:45` ET next morning |
| `correlation_block_list` | Sector/date groupings not to open together |
| `winrate_lookback_quarters` | Quarters for `compute_winrate()` **and** the move-dispersion gate in `atm_calendar`/`double_calendar` — not a winrate-only knob. 12 in the shipped config. Thin names return a smaller `sample_size`, never an error. |
| `min_combined_open_interest` | Front-month chain-wide OI floor |
| `max_bid_ask_spread_pct` | Max ATM spread width (liquidity gate) |
| `require_weekly_options` | Hard-reject names without genuine weekly cadence |
| `min_market_cap` / `near_miss_min_market_cap` | Market cap floor via REST |
| `min_combined_option_volume` / `near_miss_min_combined_option_volume` | Daily contract volume floor |
| `symbol_screen` | Per-criterion strictness for `avg_volume`, `winrate`, `iv_rv_ratio`, `market_cap`, `combined_option_volume`: `"pass"`, `"near_miss"` or `"off"`; plus `move_tail` (`"off"`/`"veto"`, default off, record-only). Hard filters always apply. |
| `move_tail_multiple` | Multiple of a name's mean historical move that counts as a blowout for `move_tail_veto`; rejects only when `symbol_screen.move_tail` is `"veto"`. Default `2.0`. |
| `strat_test_portfolio` | `"per_strategy"` (default, `arm='strat_test:<strategy>'`) or `"combined"` (`strat_test`). `docs/strat-test-portfolios.md`. |
| `max_contracts_per_leg` | Hard per-leg ceiling for `sizing.py`'s code-enforced cap. |
| `tastytrade_costs` | Fee schedule for paper cost-adjusted P&L (`costs.py`): $1/contract open, $0 close, $10/leg cap, pass-throughs, and a slippage haircut off bid-ask. Re-verify the fee schedule periodically. |

Strategy-specific options: `docs/05-strategies.md` and `config.example.json`.

## How this runs now

- **Unattended paper (automated).** The orchestrator runs `cherrypick/earnings/paper_loop.py` as a
  **60-second supervisor tick** (`self_healing` job); this module has no scheduler of its own. Each
  tick derives its phase from the clock: forward scan ~06:30, mark-only through the opening spread
  window, mark/decide/act 09:40–15:40, the forced-sampling entry scan once at 15:35
  (`entry_scan_at`), EOD 16:00–16:30, nothing off-session. These are a normal 16:00 close; on a
  13:00 early-close day every exit clock is the same offset from that day's close and **no entry
  scan runs** (`session_clock.py`). It opens the strat_test books (every
  strategy clearing the screen on every viable name; per-strategy by default via
  `strat_test_portfolio`), always paper-only into `paper_trades.db`. No per-iteration agent.
- **Two trails, different questions.** `state/earnings_entry.last.json` / `earnings_exit.last.json` are LATESTs — "is it alive" only.
  `logs/earnings_paper.log` is the run trail: one JSON line per completed forward-scan/entry/exit
  phase (`append_run_log`) with the full per-symbol result. **Every phase must log, the forward scan
  included** — its `symbols` count is what separates "found nothing" from "screened, none cleared".
  Best-effort: a session that cannot write its log still trades.
- **Positions are MANAGED, not force-closed next morning** (a boundary, see the list above).
  A winner short of target is carried up to three *trading* sessions; a loser closes on the first
  morning (post-earnings drift continues). **Nothing but the expiry close and the pin guard acts on
  the entry session** (`sessions_held == 0`): the report has not happened, and a fresh mark is just
  the spread. The expiry close is at 15:20, and a short at assignment risk (a call under a coming
  dividend, or 3%+ in the money with no time value) closes as `assignment_risk` (docs/10-exits.md).
  Quotes come from the stream cache first, the broker only for unsubscribed legs and to confirm a close.
- **Expired positions are SETTLED, not traded out.** An expired leg is refused as a mark (`provider`)
  and resolved at intrinsic against the expiration day's close from local `stocks.ohlcv`
  (`settlement.py`), **ahead of every gate** -- settlement is bookkeeping, not an order. Otherwise a
  zero-bid expired contract loops on `spread_too_wide` forever. Details: `docs/10-exits.md`.
- **Screening is split across the day.** `forward_scan` (~06:30) computes the slow half (calendar and
  Dolt metrics, next 10 trading days), **bounded per symbol and per pass** (`bounded.py`, as the entry
  scan) and naming what it skipped — it holds the single-writer lock, so a hung query would block the
  entry scan. Its snapshot feeds the console's Earnings › screening tab and PRE-FILTERS the entry scan on
  stable criteria only (winrate, average volume, market cap) against the loosest floor, so **no
  morning reading ever decides an entry**. It also ORDERS the entry universe but never bounds it
  (`symbol_watch.covered_symbols` → `assume_amc_for`): Dolt's `when` is ~47% NULL, so a blank report
  time on the scan date is read as after-the-close and flagged `timing_assumed`; the set only decides
  which rows finish FIRST if `entry_scan_budget_seconds` binds. It must never gate admission: a gate
  on a snapshot that comes back empty silently drops most of a night's calendar. Why AMC,
  never BMO: `docs/screening-criteria.md` Layer 0.
- **The entry scan runs tradable names first.** `run_entries` splits the calendar
  with `universe.refusal` before screening: names the liquidity verdict calls tradable go first, in
  the calendar's own order, then refused names, which are screened only with the budget left and
  then recorded as before (screen rows, then the `not_tradable` execution drop; never opened). A
  refused name the budget never reached is the ordinary `entry_scan_budget_exceeded` outcome. A
  missing or stale verdict refuses everything, so the order is unchanged. Retired strategies run no
  screen at all and leave no row.
- **This module drives that scan itself.** There is no orchestrator `symbol-watch` job (a second run
  of the same scan); don't add one. `symbol_watch.py refresh`, `run_entries` and `run_closes` are
  manual/backfill verbs.
- **No agent session.** There is no per-iteration agent and no `/earnings-start`; the supervisor's
  `earnings-paper` job above is the whole loop. `rank_strategies.py` (best strategy per symbol, run
  by hand through `/paper-trading-start`) is a standalone analysis tool that records to the paper
  ledger and places nothing.

## The live path

`python -m cherrypick.earnings.live_loop` with `--status`, `--arm --confirm YES`, `--disarm` or
`--once`. It trades iron condors, one contract each, and it ships off, in dry-run and with its limits
unset ([the `live` block](03-configuration.md#live)). **It sends no order whatever `live.dry_run`
says:** each order goes to the broker's dry run and the answer into the journal.

- **Which condors.** The paper arm `filtered:iron_condor` picks. At `select_at` the tick reads that
  arm's entries of the day from the paper ledger, read-only and once, and drops any whose filter could
  not be scored or whose report time was assumed. The limits then take the rest,
  highest paper score first. A twin that lands later is journaled and not entered. A day the paper scan did not run enters nothing.
- **The gates.** `live.enabled`, `live.gate0_confirmed`, `modules.earnings.enabled` and a designated
  account block everything, and no broker is read while one is unmet. The arm record, the four limits,
  the kill block, the halt flag and a half day block new entries only. `--status` lists each one.
- **The arm** needs a literal `YES`. It lasts one day and ends at `disarm_at`, unless
  `live.arm_persists` is true when it is given: then it stands every trading day, with no entries from
  `disarm_at` to the next session, until `--disarm`. A standing arm also ends when the live switch, its
  attestation or `modules.earnings.enabled` is off at a tick (switch it back on before the next
  session's first tick and the arm still stands; use `--disarm` to end it at once), when `arm_persists` goes back to false (at the
  next day's first tick), and when `live.dry_run` goes false, because the `YES` was given for a dry run.
  A bad limit or the halt flag stops entries and leaves it standing. `--status` shows `arm_persists`,
  `standing`, `standing_reason` and `armed_since`. `--arm` refuses while the
  halt flag is up, while the live switch, its attestation or `modules.earnings.enabled` is unmet, and
  while the suite config has no `live` block for earnings,
  since nothing would tend the arm.
- **The job** is the supervisor's `earnings-live`, from the `live` block of `modules.earnings` in the
  suite config. It ticks once a minute while armed, and unarmed on trading days from the open to 30
  minutes past `disarm_at`, because an open position is managed without the arm. Flat and unarmed, or
  with the live switch off, a tick ends without a broker call. A config from before the block existed
  needs it copied from `packages/orchestrator/config.example.json`.
- **The watchdog** reads `--status`. It is critical when a held position's job goes quiet, when a gate
  that stops management is off (`manage_blockers`), when the broker cannot be reached, when a position
  is open past its expiration, and for each critical the loop recorded today. A condor held overnight
  raises nothing. **It does not watch a module that is off:** with `modules.earnings.enabled` false, or the
  `dolt` capability off, there is no job and no alert, so close a held position before switching either
  off.
- **A tick** checks the gates, sweeps the broker for working orders of its own (client id `ern.`) it has no
  record of, compares its open positions with the broker's, works exits, then selects and enters. A
  sweep that cannot be read, or finds an order it does not know, stops every order of that tick.
  Positions that cannot be read stop entries; one that does not agree also holds its own close. It never
  touches another module's order and never adopts a position.
- **Exits** are the paper loop's (`management.evaluate`), with the same patience for a wide spread.
- **The account** is the shared one. Earnings takes no designation of its own.
- **The ledger** is `live_trades.db`, in the paper ledger's schema plus the orders, fills, selections
  and decisions of the live path. No paper surface reads it. While it exists, the module's stream
  request also asks for the legs of its open positions.

## Orchestrator & shared core

- **`cherrypick.core` is an installed dependency** (`packages/core`): `fees` (via `costs.py`),
  `auth`, `broker`, `db`, `dxfeed`, `profiles`. **No `sys.path` bootstrap for core exists anywhere in
  this package — do not reintroduce one**; if the import fails, `pip install -e packages/core` (or
  `scripts/dev-install.*`). Add a symbol's fee by extending `cherrypick.core.fees`, never hardcode.
- **Runtime data lives in the cherrypick data home, resolved only by `cherrypick/earnings/paths.py`**
  — never rebuild a `data/…` path relative to the package. Ledgers `paper_trades.db` (paper) and the
  historic `earnings_trades.db` (orders placed before v0.12.0; nothing writes it) under
  `~/.cherrypick/data/earnings` or `$EARNINGS_DATA_DIR` (tests);
  `db.py`, `db_paper.py`, `strategy_metrics.py` derive from it. `symbol_watch.json` (plain JSON) via
  `paths.data_path`; the console resolves the same path independently and must never import this
  package. Logs: `paths.logs_dir()` (`~/.cherrypick/logs/earnings`, `$EARNINGS_LOGS_DIR`, or
  `$CHERRYPICK_HOME/logs/earnings`). Config: `paths.config_path()` (`~/.cherrypick/config/earnings.json`,
  else in-repo `config/config.json`, else the shipped `config/config.example.json`). The Dolt databases share the
  directory without collision. The module writes no EOD report; `packages/review` builds them.
- **The orchestrator boundary is strict.** It drives this module by subprocess for unattended
  **paper** collection and reads the paper ledger for cross-module reporting. It **never edits this
  module's code or config and never places, cancels, adjusts or closes an order**. Its one config
  action is onboarding (`cherrypick connect`), delegating to this module's credential tool for
  keyring service `earningsagent` — configuration only. The paper loop's broker session is read-only:
  quotes and chains, no orders.
- **Two couplings — don't change silently:** (1) the paper DB path (the orchestrator's `paper_db`
  points at it) and its `trades` schema, read through the `"earnings"` adapter by `report`/`calibrate`;
  (2) the `earningsagent` keyring service (`connect`).

## Database

`earnings_trades.db` and `paper_trades.db` (same schema, wholly separate), in the data home;
`live_trades.db` is the live path's own (`live_db.py`, above). All
access through `db.py` / `db_paper.py`, which apply idempotent `ALTER TABLE ADD COLUMN` migrations
(`_MIGRATIONS`) on every connection.

- `trades` — one row per position, keyed on broker order ID. `legs_json` holds the actual legs
  verbatim (read by the generic close). `closed_at` stays NULL until every leg closes. `arm` (default
  `'default'`; `strat_test` / `strat_test:<strategy>`). `quantity`/`capital_at_risk` from
  `sizing.compute_position_size`. `entry_cost`/`exit_cost` from `costs.py`, kept **out of** `pnl`
  (`pnl` stays gross; net is computed in `strategy_metrics.py`). `entry_context`: entry-time market
  conditions for regime slicing. `entry_iv`/`exit_iv`: average live IV across the Sell-to-Open legs,
  for `strategy_metrics.iv_crush()`. Lifecycle fields: `status` (`open`/`closed`/`stranded`, written
  in the same statement as `closed_at`), `exit_reason`, `hold_days` (TRADING sessions), excursions,
  `advice_params` (history only). Quotes for the slippage study (NULL before 2026-11-05, never backfilled):
  each `legs_json` leg carries `entry_bid`/`entry_ask` (+ source and age), and `exit_legs_json` holds
  the quote each traded-out leg was closed from.
- `trade_legs` — per-leg rows, only for strategies passing `legs` (`double_calendar` today).
- `scan_log` — append-only, one row per candidate per scan **per stage**: `prefilter`, `screen`, or
  `execution` (`outcome` `opened`/`dropped` with the build/sizing/risk/quote failure) — so the
  calendar → prefilter → screen → execution funnel reads from this table alone. `reject_details`
  carries each reason's measured value and threshold (`explain_reject_reasons()`), pinned to the
  level `symbol_screen` enforced that night. **Readers must tolerate unknown reason names** (the
  vocabulary has drifted); `tests/test_reject_explanations.py` fails if a live gate emits an unmapped
  reason. `strategy = "_ranked"` is reserved for cross-strategy summary rows, `"_prefilter"` for
  morning skips.
- `entry_reviews` — one row per (scan_date, symbol, arm), upserted: the richest criteria dict
  (`scanner.richest_criteria`) plus the decision, recorded whether traded or not
  (`docs/screening-criteria.md`, "Recorded-only metrics"). `timing_assumed` is NULL on rows predating
  it — **deliberately not backfilled** (a 0 would assert every old row's timing was calendar-sourced).
  The term-structure inputs (`front_iv`, `back_iv`, `front_dte`, `back_dte`, both expiration dates)
  are NULL before 2026-11-05 likewise; the gate measures the ratio, not the per-day slope.
  Columns cover the always-screened signals (price, volume, winrate/sample, IV/RV and source, term
  structure, market cap, expected move, combined OI and volume, ATM spread) and the research metrics
  (`net_combo_spread_pct`, historical-move stats and `implied_vs_avg_actual`, `move_tail_veto`,
  `iv_rank`/`iv_percentile`, `composite_score`); `criteria_json` holds the full dict. Written by
  both `rank_strategies.py` and `strat_test_harness.py` via `scanner.build_entry_review_spec()`; read
  by the orchestrator's per-symbol trade-notify and the console's read-only earnings page.
- **Lifecycle tables** (paper): `position_marks` (every tick INCLUDING refused ones,
  `usable = 0` with a `refusal` — a stalled feed and a quiet market must not look alike);
  `management_events` (every verdict, including gate-held ones with `executed = 0` and the `gate`;
  `arm` NULL before 2026-09-01, never backfilled); `loop_iterations` (one per tick,
  so quiet and dead differ); `open_leg_symbols` (the flat set the streamer subscribes via
  `leg_sources`); `measurement_breaks`.

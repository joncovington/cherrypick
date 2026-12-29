# cherrypick-earnings — Operational Instructions

This module's old word `profile` is the root's `arm` (`--profile` selects an arm); `strategy` is the
STRUCTURE type and is not renamed. The column is `arm` on every table that carries it, and `_conn()`
refuses a ledger that still says `profile` (`scripts/arm_column_migrate.py --only profile` renames one).

> Operating contract for the cherrypick **Earnings** engine. Human guides: [`docs/`](docs/README.md);
> measurement boundaries: [docs/measurement-boundaries.md](docs/measurement-boundaries.md); suite-wide
> context: the root [documentation index](../../docs/README.md).

The cherrypick **Earnings** module runs options structures around earnings reports. It trades on
paper, and its live path **sends no order yet** (below). A leftover `enable_live_trading` in its
config is ignored (`run.py doctor` says it can go). Seven strategies, **all defined-risk**: `iron_fly`, `double_calendar`, `iron_condor`, `atm_calendar`,
`directional_credit_spread`, `broken_wing_butterfly`, `expected_move_butterfly`
(`docs/05-strategies.md`, the one strategy table). `expected_move_butterfly` is **paper only** and is
never ranked as a symbol's best. `atm_calendar`, `double_calendar` and `broken_wing_butterfly` stay
registered but open nothing in `strat_test` (`strat_test_harness.STRAT_TEST_RETIRED`). **Exits price at
mid** (`scanner.exit_basis`; slippage is a cost on a mid fill only, `costs.exit_costs`). **Every entry path
admits only names the suite's liquidity verdict calls `tradable`**: a refused name is a recorded
`not_tradable` drop, an unknown one is refused, and a missing or stale verdict refuses everything
loudly, never silently. A failed entry scan is retried inside the window, entries open as the scan
goes, and a close the spread gate has held 30 minutes in a session is taken anyway. The PEAD gate
fires at the first executable check of the first morning, the scan screens tradable names first,
the expected move is the report's own move, a short at assignment risk closes, and the expiry close
is at 15:20.

**Several of those rules began on a date, and the rows either side are not comparable. Never pool
across a boundary; the list, with each date, is [Measurement boundaries](docs/measurement-boundaries.md).**
Strategy table: [docs/05-strategies.md](docs/05-strategies.md); this file does not repeat it.

Undefined-risk/naked
strategies were deliberately removed — a naked short on a single-name gap can blow out arbitrarily
overnight. New strategies go under `src/cherrypick/earnings/strategies/` without touching the engine.

**Engine vs. strategy**: `cherrypick/earnings/scanner.py` is strategy-agnostic (calendar, IV/RV,
winrate backtest, liquidity gates, ranking, expiration selection); `cherrypick/earnings/strategies/<name>.py`
holds only thresholds, accept/reject screening and strike/order construction, configured under
`strategies.<name>`. `cherrypick/earnings/time_spread.py` is the time-spread screen's engine (pure
functions; the scanner reads its `event_variance`, nothing else reads it yet; `docs/time-spread-screen-plan.md`). **Hard filters and the screen are defined in
`docs/screening-criteria.md`, the source of truth; do not duplicate here.** Metrics come live from tastytrade chains and the DoltHub
datasets (`post-no-preference/earnings`, `/options`, `/stocks`) via local `dolt sql-server`; OI from
on-demand DXLink `Summary` events. **Always check winrate `sample_size`** — history reaches back only
to late 2024. Small/mid-caps with only monthlies may legitimately fail the front-expiration filter.

## How this runs now

- **Unattended paper only:** the orchestrator runs `paper_loop.py` as a 60-second supervisor tick;
  the phase comes from the clock (`session_clock.py`), and an early-close day runs no entry scan. No
  agent session, no `/earnings-start`, no orchestrator `symbol-watch` job (don't add one). It also runs
  `earnings-trade-report` at 16:50, which reads the ledger read-only.
- **Every phase logs** to `logs/earnings_paper.log`, the forward scan included; the `state/*.last.json`
  files are liveness only.
- **Positions are managed, not force-closed next morning.** Nothing but the expiry close and the pin
  guard acts on the entry session.
- **Expired positions are settled at intrinsic, ahead of every gate** (`settlement.py`), never traded out.
- **No morning reading ever decides an entry:** the forward scan pre-filters on stable criteria only,
  orders the entry universe but never gates admission, and is bounded per symbol and per pass. The
  entry scan runs tradable names first; a missing or stale verdict refuses everything.
Full text: [docs/reference.md](docs/reference.md), same heading.

## The filtered arm

`filtered:<strategy>` (`filtered_arm.py`, #2110) twins each `iron_condor` and `iron_fly` control entry
the season review's filters keep, from 2026-12-21. The twin is saved after the control and never
changes it; the arm is set apart from every pooled figure. Rules and timeline:
[docs/measurement-boundaries.md](docs/measurement-boundaries.md).

## The live path

`live_loop.py` (arm, disarm, status, `--once`), `live_gates.py` (what must hold), `live_tick.py` (one
tick), `live_select.py` (which condors), `live_orders.py` (what order, what price), `live_db.py` (the ledger, `live_trades.db`). It
ships off and in dry-run, for iron condors only, one contract each. Full text:
[docs/reference.md](docs/reference.md#the-live-path).

- **No order is sent, whatever `live.dry_run` says.** `live_tick.dry_run_place` is the one submit and
  asks for the broker's dry run; `BrokerAdapter`'s live gate never opens.
- **The paper arm `filtered:iron_condor` picks; the live path never scans.** It reads that arm's
  entries once a day, read-only, and writes nothing to the paper ledger.
- **A limit, a missing arm or the halt flag stops entries, never management.** Only the live switch,
  its attestation, `modules.earnings.enabled` and the account stop everything, and a position held
  while one of those is unmet is `critical`.
- **The halt cancels a resting entry** (`live.on_halt.resting_entries`, `cancel`); this version journals
  the cancel. It never touches a close.
- **The arm is per-day, or standing with `live.arm_persists` true** (guarded, ships false; only a
  literal `true` counts). A standing arm keeps the hours and ends when a person disarms it, a switch
  goes off, or `dry_run` goes false under an arm given in dry-run.
- **The four limits ship unset, and unset means no entry.** Never give one a default.
- **It touches only its own orders** (client id `ern.`) and never adopts a position.
- **The account is the shared one** (`credentials.live_account`); earnings takes no designation.

## The exit arms

`exit:protect-breakeven:iron_condor` and `exit:hold-3:expected_move_butterfly` (`exit_arm.py`) twin
every control entry of their strategy from 2026-12-21 and add one exit each, last in
`management.evaluate`. Their rules are `exit_arm.trail_closes` and `exit_arm.hold_closes`, the same
functions `exit_replay` replays: change one, you change both. Each arm is set apart from every pooled
figure. Rules: [docs/10-exits.md](docs/10-exits.md) and the boundaries file.

## Past advised twins

Rows tagged `advised:<experiment name>:<strategy>` (and the older `advised:strat_test:<strategy>`)
came from the advisor's paper experiments, which are gone (none was open when they went). They are
history: each keeps its own arm and `trades.advice_params`, never pools into strat_test or is paired
against it (the verdict reads strat_test books alone), and the loop no longer manages or opens one (`paper_loop.managed_book` answers strat_test books, the filtered arm and the exit arm). A row's
`advice_params` no longer reaches management, and a config's leftover `advice` block is ignored.

## Orchestrator & shared core

- **`cherrypick.core` is an installed dependency. No `sys.path` bootstrap for core — do not
  reintroduce one.** Add a symbol's fee in `cherrypick.core.fees`, never hardcode.
- **Runtime paths resolve only through `cherrypick/earnings/paths.py`**; never rebuild a `data/…` path
  relative to the package. The console resolves the same paths itself and never imports this package.
- **The orchestrator boundary is strict:** subprocess-driven paper collection and ledger reads only;
  it never edits this module's code or config and never touches an order. The paper loop's broker
  session is read-only.
- **Two couplings — don't change silently:** the paper DB path and its `trades` schema (read through
  the `"earnings"` adapter), and the `earningsagent` keyring service.
Full text: [docs/reference.md](docs/reference.md), same heading.

## Commands and config

Every command (broker, engine, strategy, loop, reports) and the config options are in
[docs/reference.md](docs/reference.md). `config.example.json` is the authoritative key list.

**Correlation risk is not guarded in code.** Same-sector names on one date correlate overnight gap
risk; avoid correlated entries by hand via `correlation_block_list`. The suite-wide
`orchestrator/tests/test_symbol_correlation_lint.py` covers two vehicles on one INDEX, not this.

## Database

`live_trades.db` is the live path's own ledger (`live_db.py`); no paper surface reads it.
`earnings_trades.db` (historic) and `paper_trades.db` share one schema; all access goes through `db.py`
/ `db_paper.py`, which migrate additively on every connection.

- **`pnl` stays gross;** costs sit in their own columns and net is computed in `strategy_metrics.py`.
- **Never backfill a NULL that predates a column** (`timing_assumed`, the term-structure inputs, entry
  quotes, `management_events.arm`): a filled value would assert something nobody measured.
- **Readers of `scan_log` must tolerate unknown reason names**; `tests/test_reject_explanations.py`
  fails when a live gate emits an unmapped one.
- **Refused marks are recorded** (`usable = 0` with a `refusal`) and every tick is a row, so a stalled
  feed, a quiet market and a dead loop never look alike.
Full text: [docs/reference.md](docs/reference.md), same heading.

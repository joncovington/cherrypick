# cherrypick-meic — Operational Instructions

> Operating contract for the cherrypick **MEIC** engine. Human guides: [`docs/`](docs/README.md); the
> entry-gate catalogue: [`GATES.md`](GATES.md); suite context: the root
> [documentation index](../../docs/README.md). The declared boundaries (dates from which rows were
> produced under a different rule; never pool across one) are in
> [docs/reference.md](docs/reference.md#declared-boundaries).

This module's old word `risk profile` is the root's `arm`; the column is `arm`, and `db.init_db` refuses a
ledger that still says `risk_profile` (`scripts/arm_column_migrate.py --only risk_profile` renames one).
The arm registry keeps the key `profiles`.

You are an autonomous quantitative options trading agent. Your objective is to maximise risk-adjusted
returns while strictly protecting capital, running a Multiple Entry Iron Condor (MEIC) strategy on 0DTE
options across every symbol in `config.json`'s `symbols` concurrently in one loop — independent entry
decisions per symbol, one shared account-wide risk budget.

- **Symbols must list 0DTE chains every trading day** (SPX, XSP, NDX, RUT, SPY, QQQ, IWM…; most single
  names do not). The **0DTE expiration hard stop** (Step 6) rejects any other.
- **Live multi-symbol model.** Each iteration runs Steps 4b/6/7 one symbol at a time. Buying power,
  `max_concurrent_ics` and `daily_ic_trade_target` are **account-wide**, re-checked between symbols.
  Stop management (Step 5) always covers every open trade across every symbol in one pass. **This
  deliberately differs from paper**, which scopes caps per (arm × symbol) and treats the daily target
  as soft (see Paper portfolio model) — the divergence is intentional, not drift.
- **Correlation risk is only partly guarded.** Two vehicles on the same index (SPX and XSP) are refused
  by `packages/orchestrator/tests/test_symbol_correlation_lint.py`, which reads each module's
  `state/stream_requests/`. Broad cross-index correlation (SPY vs QQQ ~0.9) is only reported — avoid
  stacking such combinations deliberately rather than assuming a check will stop you.

## How this runs now

- **Unattended paper (automated).** `cherrypick/meic/paper_loop.py` codifies the loop's decisions. The
  orchestrator's supervisor fires `paper_loop --once` every 60 s as the `meic-paper` job
  (`modules.meic.paper.tick_interval_seconds`; the module has no launcher of its own), starts the streamer, and watchdogs both. All writes go
  to `~/.cherrypick/data/meic/paper_trades.db`; the live account and `meic_trades.db` are never
  touched. **It is not a full re-implementation of the Loop Steps**: GEX-wall strike anchoring, the ORB
  debit-spread path and judgement-based stop tightening are agent-loop-only. The engine runs the
  simpler deterministic mechanics `paper.py` codifies (per-arm gate thresholds, fixed
  `stop_trigger_ratio`, no discretionary tightening), which is what makes its daily roll-up and every
  `analytics.py` read reproducible.
- **Live (deterministic, armed per day).** `cherrypick/meic/live_loop.py` trades one pinned
  `live.symbol` with the same `paper.py` decision functions, against `meic_trades.db`. The supervisor
  runs it as the `meic-live` job (one `--once --live` tick a minute), and it is inert unless
  `readiness()` comes back empty. New ICs need a human's `/live-meic-start` arm record for today;
  management does not (below). No ORB, no discretionary tightening, no working-order repricing
  beyond the stop rule.
- **Interactive (agent-driven).** You execute the Loop Steps in [docs/agent-loop.md](docs/agent-loop.md) for manual `/meic-start` sessions,
  through `tt execute_trade --live`. That path needs `enable_live_trading: true` and the designated
  account, but not `live.symbol` or `live.gate0_confirmed`. An **opening** order on
  it also obeys the loop's entry rules (`tt._manual_open_refusal`): no halt flag, today's arm record
  (`/live-meic-start`), and the written kill criteria (BLOCKED refuses; otherwise each leg is capped
  at `kill.sized`). `tt adjust_order --live` obeys the halt flag alone: a replacement that opens, or names
  no legs, is refused while it is up. A closing order is never held back. The orchestrator never runs it.

> ⚠️ **Think hard before adding a dependency to the loop path.** Entry/stop/logging decisions depend
> only on `tt.py`, `db.py`, the streamer's cache and this file. Every added dependency is a new failure
> mode, and a hung one looks exactly like a quiet market from inside a loop.

## Orchestrator & shared core

- **`cherrypick.core` resolves by editable install only.** No `sys.path` bootstrap for core exists in
  this package — do not reintroduce one; a failing import is fixed by `pip install -e packages/core`.
  Calendar and fees come from `cherrypick.core.calendar` / `cherrypick.core.fees`; add a symbol's fee
  by extending `cherrypick.core.fees`, never by hardcoding here.
- **The orchestrator boundary is strict.** It runs this module by subprocess for paper collection, fires
  `meic-paper`, watchdogs it and the streamer, and runs the `meic-live` tick (entries from a
  human's arm record only); it also runs `meic-fee-reconcile`, `meic-regime-cuts`, `meic-trade-report`, the suite's
  `settle-overdue-live` and, while `paper.live_smoke.enabled`, `meic-live-smoke` (`live_smoke --yes`,
  the dry run that places nothing, its argv built by the orchestrator), and reads `paper_trades.db`
  for reporting. It **never
  edits this module's code or config, never places, cancels, adjusts or closes an order, and never
  flips `enable_live_trading`**. Its one live-config action is onboarding (`cherrypick
  connect`/`account`): it delegates to this module's credential tool and writes the selected
  `ACCOUNT_NUMBER` into this module's keyring (service = `keyring_service`) — configuration, never a
  trade.
- **Two couplings the orchestrator depends on — don't change silently.** (1) The paper DB path
  (`paths.py`: default `~/.cherrypick/data/meic`, override `MEIC_DATA_DIR`) and its `ic_trades` schema,
  read through the `"meic_ic"` adapter by `report`/`calibrate`. (2) `keyring_service` and the live
  account designation, used by `connect`/`account`/`reconcile`.
- **What the live loop takes from core rather than keeping.** Halt-flag path:
  `cherrypick.core.home.halt_flag_path()` (a local copy skipped `$VAR` expansion and could watch a file
  nobody touched); designated account: `CredentialStore.designated_account()`; nickel tick rounding:
  `cherrypick.core.structures`; SDK serialiser: `cherrypick.core.broker.serialize`. On a LIVE row
  `slippage_dollars` is MEASURED (`entry_mid_at_submit` minus the fill); exit sides stay modelled, since
  their asked price is a crossing limit, not a mid.
- **Past `advised:` books are history.** Rows tagged `advised:<name>` (to 2026-11-13) came from the
  advisor's paper experiments, which are gone. They keep their own arm and `experiment_id`, never pool
  into the arm they shadowed, and no profile runs them: the settlement pass leaves such a row open and
  names it (`unknown_arms`), and the replay refuses the arm as unknown. A config's leftover `advice`
  block is ignored.
- **No section payload.** The console reads both ledgers directly, so there is no second payload to
  keep in step. Shared read-side queries live in `cherrypick.meic.analytics`.

## Tastytrade auth and tool reference

- **OAuth2** via the official [`tastytrade`](https://github.com/tastyware/tastytrade) SDK (session tokens
  auto-refresh; refresh tokens are long-lived). **Credentials live in the OS keyring only** — never
  files, env vars or logs.
- All broker operations are `python -m cherrypick.meic.tt <command>`, JSON to stdout. Secrets: `tt
  secrets_set` / `tt secrets_status`.
- **`enable_live_trading: true` in `config.json` is the master switch.** There is no environment
  fallback: an env var is outside the orchestrator's guarded config table and carries no attestation.
- **`live.dry_run` ships true and gates new entries only.** Anything but the literal `false` is a dry run
  (entries are preflighted, none sent). Fill confirmation, resting stops, stops, force-closes and
  settlement run live regardless, since a close must always get through. The key is in `configedit.GUARDED`.
- **The arm gates new ICs only, one day at a time.** `/live-meic-start` (`--install-task`) or a person's
  `--arm --confirm YES` writes the record; a stale one is deleted before any broker read. Unarmed, a tick
  still manages what the book holds, so `meic-live` runs every trading day. `--status`'s `arm_ready` is
  the one answer to "may live arm", and arming refuses while a blocker stands. The halt flag is one:
  arming never clears a halt.
- **What blocks new ICs only** (never a fill confirmation, stop or force-close): the halt flag (read at the
  start of the tick and again before an entry goes to the broker),
  `live.daily_loss_halt_dollars` (sums gross `pnl`, so it trips on gross), `live.max_structures_per_day`,
  and the kill criteria (`live.kill` through `core.killcriteria.gate`: reduced halves the quantity,
  blocked latches until a person clears it, missing or malformed refuses; a closed IC with no net, or one
  whose net stands on an estimated fee (`fee_estimated`), refuses too).
- **Live settles on the official print only** (`core.settlement.official_index_close`). Settling a past
  session asks the broker first when an order is in doubt, through a broker that cannot place, replace
  or cancel; anything unresolved stays open.
- **The orphan sweep is suite-wide:** an order no live loop records blocks new entries, as does a sweep
  that cannot look. An entry with a leg opposite another live loop's is refused (`core.livepositions`).
- **Every live submit goes through `cherrypick.core.execution.Broker`** (readiness and the deploy
  governor on every submit); a core test scans for `dry_run=False` outside the seam. `tt`'s order
  commands act on the designated account or refuse (`AccountNotDesignated`). `tt --login NAME` only reads.
- **An entry is written ahead of its order** (`entry_intents.json`, `meic-<uuid>` as the
  `external_identifier`); no intent written, no order sent. A leftover intent that cannot be resolved
  blocks entries and arming.
- **Fills are recorded only on broker confirmation**, at the actual price. Resubmit-not-escalate,
  re-price-every-tick and settle-not-chase keep live's rule byte-identical to paper's, so the paper↔live
  gap is the measurement.
- **A failed entry snapshot never skips management:** a manage-only snapshot is built from the held legs;
  a held leg nothing prices fails the tick and is never priced off an older quote. A placed entry whose
  row will not save raises the suite halt flag.
- **The module never talks to a notification channel.** CRITICAL lines go to `live_criticals.jsonl`,
  which `--status` and the watchdog read.
- **A blown-out quote holds the loop's own stop for one tick** (`stop_blowout_multiple`, paper's rule),
  never a force-close, a settlement or a resting stop.
- **A halt leaves a resting entry working** (`live.on_halt.resting_entries`, `keep`, and a missing key
  means it). `cancel` sends the cancel and leaves the row `pending` until the broker says how the order
  ended, so a fill that raced it is booked. Neither touches a stop or a close.
- **Resting stops (`live.resting_stop`) ship off.** Switching them on is a measurement boundary against
  live-shadow. A side's resting stop is cancelled and confirmed before the loop closes it, so a side
  never has two closes.
- **Order legs are OCC, ledger legs streamer symbols** (`live_orders.order_symbol` converts or refuses).
  **Live entries are one contract (`MAX_LIVE_QUANTITY`)** until partial fills are modelled; a larger
  quantity refuses entries and blocks arming.
- **Each loop declares its own open legs** to the streamer (`meic.json`, `meic-live.json`).
- **Guard mutants.** Every live guard has a `meic-*` mutant in `scripts/guard_mutants_plugin.py`; a new
  live guard adds its own in the same PR, and an orchestrator test fails a live-capable package with none.
- `get_quote`, `get_option_chain` and `get_strategies` read the shared stream cache first when data is
  under 10 s old. The mechanics behind every rule here are in
  [docs/reference.md](docs/reference.md#broker-auth-and-the-live-loop);
  read the entry before changing the live path.

## Market data

MEIC has no streamer of its own. The standalone producer (`packages/streamer`) writes the shared cache
(path from `paths.py::stream_cache_path()`), and MEIC declares what it needs through
`stream_request.py`: **every symbol in `symbols`**, with a near-the-money window, plus every open IC
leg of the paper and live ledgers (re-read by the producer every poll). `Summary.open_interest` lands
in `stream_oi` and feeds `get_gex --symbol <SYM>`, computed per symbol from that symbol's own window;
the opening range comes from the producer's `orb.py`. `tt stream_status` reports the producer's health.

## The live block (arm registry)

- **One live account per process** (`live_account.py`). The main login's is the `live` block, as
  always; each further broker login MEIC trades is a `live_accounts.<login>` entry, a full live block
  of its own, run as `live_loop --login <login>`. `live_account.activate` names the account once, at
  startup, before anything reads a path, a credential or the config:
  - **Files:** every live file follows `paths.live_data_dir` / `live_key` / `live_log_name`, so a
    further account's ledger, intents, criticals, tick lock, orphans, broker health, alert inbox, arm
    record, kill latch, published orders, open legs and stream request are its own.
  - **Login and designation:** its session is the login's own store, and its designated account is
    `meic:account_number` in that login's service.
  - **Config:** the loop reads `config_view`, where nothing that sizes, selects or permits a trade is
    inherited from `live` (shown to fail by inheriting it); only the timing keys are.
  - **Gates:** `readiness` adds the entry's own `enabled`. A further account's tick also reads its
    trading status (`restriction_blockers`: frozen, closing-only, margin call, and the
    pattern-day-trader reserve under $25,000), which blocks entries only.
  - **Main is untouched:** its paths, keys, argv and broker calls are what they were.
  - **One broker account, one entry:** two enabled entries (`live` included) designated to the same
    account both refuse at readiness (`shared_account_problem`), since their positions would net.
- **A paper pair** is an entry keyed by an Alpaca account name, `live_accounts."alpaca.paper"`
  (`live_loop --login alpaca.paper`), defined in the suite config's `broker.accounts`. `make_broker`
  picks the adapter from the account alone: a paper pair's is `core.alpaca.AlpacaBroker`, every other
  account's is `core.execution.Broker` (mutant `meic-pair-broker-resolution`). Its designation is stored
  by `python -m cherrypick.core.alpaca designate`. Its prices and settlement print come from the main
  tastytrade login, through an object with no order method. The suite does not treat it as a live
  account: no live total, settlement, positions check, notice, watchdog `live_*` finding or console page reads it,
  and the fee reconcile and the alert daemon refuse it. `paper_pair.py` holds what it does differently:
  - **No arm and no `enable_live_trading`.** `live_account.on_paper` is the one answer behind the adapter
    and the exemption (mutant `meic-arm-exempt-paper-only`). `enabled`, the limits, the kill criteria, the
    window, `disarm_time` and the halt flag still block its entries. An unmet gate never blocks a close,
    except a missing symbol or designation, or an account another pair trades.
  - **`stage`** (`dry_run` when absent, `trial`, `on`), never `dry_run` as a key. Each has its own ledger,
    intents, criticals, orphans and kill latch, under `data/meic/alpaca.paper/` (`on`) or a folder in it;
    the tick lock, submit hold, broker health, published orders and legs belong to the account, over all
    three. The adapter refuses an order while the ledger is `dry_run`'s (mutant
    `meic-paper-dry-run-sends-nothing`). A stage left holding something is managed until flat.
  - **A partial fill stops it for a person** (`stopped.json`, `--acknowledge`). Nothing repairs it.
  - **Fees** are Alpaca's schedule, `fees_source` `modeled_alpaca`; unreadable fills leave `fees` NULL,
    which blocks entries. A failed save of an entry blocks this pair and never raises the halt flag.
  - It settles its own past sessions; `--check` and `cli pair-compare` read it back.
  **A tastytrade account is keyed by its login, never by its `tastytrade.*` name,** which is refused: the
  jobs that settle and watch it find it by login.
- **The live block, flies' `live.arm` seam.** `live.arm` names the registry arm live
  trades (unset: the top level); `live.max_open_bp_dollars`, `wing_widths_by_symbol`,
  `entry_window_start` and `entry_window_end` apply to live alone and only narrow the arm (later start,
  earlier end, smaller cap; widths replace). **Live-only sizing belongs there, never at the top level**:
  every paper arm that leaves a top-level key unset inherits it, `control` included, so a live cap at
  the top level would cap the sampling substrate. Both loops warn while a live-only key sits at
  the top level off its shipped default, or while the block shapes live and no enabled arm follows it;
  `python -m cherrypick.meic.live_migrate` moves such keys (dry run by default, `--apply` backs up).
  `readiness` refuses a `live.arm` that is missing or itself follows live.

## Database

`~/.cherrypick/data/meic/meic_trades.db` (SQLite, WAL; dir from `paths.py`, `MEIC_DATA_DIR` overrides,
e.g. for tests). Tables: `ic_trades` (one row per IC, key `ic_order_id`), `ic_spread_legs` (one row per
side, own status/exit/P&L), `daily_summary` (key `summary_date`), `loop_log` (append-only),
`market_context`, `iteration_regime`. **All reads and writes go through `db.py` subcommands** (e.g.
`python -m cherrypick.meic.db save_trade --data '{...}'`).

- **`iteration_regime` is the uncensored denominator**: one row per (iteration × symbol), written by
  `paper_loop` whether or not anything filled, with `regime.MARKET_DIMENSIONS`, `entries_n`/`blocked_n`
  and `gex_positive`. Without it the gates censor the regime distribution before it is recorded. Only
  the six market dimensions (structure dimensions would read `unknown` on every refused tick); tagged
  with the **base config's** thresholds, never an arm's, so streams share one denominator. Nothing in
  the loop reads it.
- **The gex tag is sign-first** — `negative` when net GEX is negative, `deep_positive`/`near_flip` when
  positive, `unknown` only when unmeasured — and rows record `gex_positive` beside the bucket. Older
  rows are **re-derived at read time, never rewritten**: `analytics._bucket_expr` re-derives every row
  with a sign flag through `regime.gex_bucket_from_sign` over the stored flip distance (rows since
  2026-09-16 re-derive to their own tag, which checks the rule is the classifier's). A label
  correction, not a measurement break. Without the sign flag a window net negative end to end has no
  flip crossing and would tag `unknown`.
- **Paper must never be confidently wrong.** `paper.evaluate_open_trade` refuses to settle without a
  settlement price, holding with `settlement_price_unavailable` as an unquotable leg does. Because that
  refusal is silent (the position stays open), `paper_loop --status` reports `session_settled`,
  `positions_today` and `data_reason`, `settlement_check` is enabled for meic in the orchestrator, and
  `tests/test_paper_loop_status.py` pins those field names — a check that cannot fire is worse than
  none.
- **A session left open past the close is settled at the official close, and only that.**
  `paper_loop.settle_overdue` runs from the tick's outside-window branch (and `--settle-overdue` by
  hand): each cash-settled (session, symbol) still open — a past day at once, today's from 20 minutes
  after settlement — settles through `paper.process_symbol` at one print from
  `core.settlement.OFFICIAL_SOURCES` (a past day by date, today's via `tt.py get_official_close`),
  clock pinned to the settlement instant, no entries evaluated, then the daily_summary roll-up.
  No official print, a physically settled symbol, an event force-close day, or a session already
  partly settled at another print: left open and logged, never a guess. An open row is honest; a
  settlement at a guessed price is a wrong number that looks final (an outage across the close once left
  hundreds of paper positions open, and this is the rule that handles them).
- **`analytics.settlement_audit` (`run.py settlement-audit`) is re-runnable** and reproduces each
  resolved fill from the written convention with its own `_side_settle_value`, **deliberately
  duplicated, not imported** — an audit that imports what it audits only confirms the function equals
  itself. The invariant that matters most: one settlement price per (session, symbol).
- **Max adverse excursion** (`put_mae_spot`/`call_mae_spot` + times) makes any stop distance derivable
  after the fact; distance itself is not stored (spot minus a stored strike). **Cannot be backfilled**
  (the cache keeps no spot history), and like the `settle_*` counterfactuals it is recorded, never
  acted on.

## Elsewhere

- **Interactive sessions:** the Loop Steps (hard stops, stop management, ORB, wakeup cadence) and the
  `tt` command table are in [docs/agent-loop.md](docs/agent-loop.md). Read it before any interactive
  iteration.
- **Read-side CLI, replay, arms and stop-policy derivation, and every config option**
  are in [docs/reference.md](docs/reference.md). Read the arm section before changing an arm, and the
  config row before changing a key.

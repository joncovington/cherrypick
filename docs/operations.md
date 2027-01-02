# Operations — startup, supervision, and the daily checklist

How the suite runs day to day: what is installed, what starts when, what "healthy" looks like at
09:00 ET, and which warnings are noise. Each table cites its source so it can be re-verified rather
than trusted; `tools/check_docs.py` checks the job and port tables against the code.

## The model, in one paragraph

**There is no daily startup.** `python run.py install` (from `packages/orchestrator`; the root
installer `install.cmd`/`install.sh` runs it as its last step) is a one-time act: it registers **one** OS scheduled task and starts the long-running daemons, and from then on the
**supervisor** fires every job all day (each job still self-gates on trading hours — an out-of-hours
tick is a clean no-op). `install` is idempotent and safe to re-run at any time (it re-anchors at the
current checkout's paths, restarts nothing that is healthy, and deletes any legacy per-job scheduled
tasks). Daily "startup" is therefore **verification**, not launching — the checklist below.

## Inventory — the anchor task and the supervisor's jobs

The OS scheduler holds exactly ONE cherrypick entry — a
Windows scheduled task, or on macOS and Linux a tagged line in the user's crontab (that backend is
newer and less proven on a real host than the Windows one):

| Task | Trigger | Runs | Purpose |
|---|---|---|---|
| `cherrypick-supervisor` | every **2 min** | `pythonw <orch>/run.py ensure-supervisor` | Probe: is the supervisor daemon alive (fresh `state/supervisor.last.json` + live PID)? Start it detached if not; after 3 consecutive failed probes, raise one CRITICAL (`supervisor.down`) — the alerting floor of last resort. |

The interpreter in that line is whichever Python ran `install` — the root installer's `.venv`, for a
normal install — and every job below runs under it.

Everything below is a **supervisor job**, derived from `~/.cherrypick/config.json` on every daemon
pass (`orchestrator/jobspec.py::derive_jobs` — the job table is a projection of config, no separate
registration step) and recorded per-run in `state/supervisor-jobs.json`. Cadences are ET wall-clock,
DST-correct, and not bound by the OS scheduler's 1-minute floor. A job whose module or feature is
switched off, or needs a capability the machine lacks (`dolt` for earnings and technicals, `claude` for
the narratives), is still derived but **disabled, with the reason** — which `status`
shows and which is healthy. "Default" means what `config.example.json` ships.

**Supervision and notification**

| Job | Schedule (ET) | Runs | Default | Notes |
|---|---|---|---|---|
| `watchdog` | every **10 min** | `run.py watchdog` | on | overlap-guarded by the supervisor |
| `streamer-health` | every **60 s**, 09:00–16:00, trading days | `run.py streamer-health` | on | replaces `cherrypick-preopen` with whole-session coverage — a silent streamer is caught within ~5 min all day |
| `preopen-check` | daily **08:30**, trading days | `run.py preopen-check` | on | one token refresh per broker login (`watchdog.login_check`); a refused login is CRITICAL under `auth.<login>` an hour before the open |
| `trade-notify` | every **30 s** | `run.py notify-trades` | on | fills reach the trade channels in ~30 s — which are `["log"]` until you add a push channel |
| `console` | **resident** | the console's own `run.py` | on | the read surface on 5070; restarted on death and on a stale `state/console.heartbeat` |
| `status-digest` | every **60 min**, 10:00–16:10, trading days | `run.py notify-status` | off | hourly suite-status card to Discord (`status_digest.enabled`); a webhook push, so its own job and never a watchdog-tick call |
| `status-digest-close` | daily **16:35**, trading days | `run.py notify-status --close` | off | the day's CLOSE card after the 0DTE books settle and the 16:30 review-provisional build |
| `flies-payoff-post` | every **10 min**, 16:25–19:00, trading days | `scripts/flies_payoff_post.py --mode live --mode paper` | off | the settled flies payoff chart to Discord, once per ledger per session; captured from the console, so it needs the console up |
| `flies-payoff-intraday` | every **60 min**, 10:01–15:30, trading days | `scripts/flies_payoff_post.py --intraday --mode live --mode paper` | off | the same chart while the book is open, captioned INTRADAY with each arm's open flies, net cash and worst case at expiry; once per ledger per ET hour, standing down once a ledger settles (`flies_payoff_post.intraday.enabled`) |
| `guard-mutants` | daily **08:50**, trading days — **skips when nothing changed** | `scripts/guard_mutants.py --if-changed` | on | re-runs each guard's test clean (must pass) and under a mutant that breaks it in memory (must fail on an assertion); a guard that can no longer fail is a WARNING, pushed to the notify channels only by this scheduled run (a run by hand reports on its own stderr). Runs only when the checkout differs from the last passing run. Writes `state/guard-mutants.last.json` (a whole-table run; a partial `--only` run writes nothing) |

**Module loops**

| Job | Schedule (ET) | Runs | Default | Notes |
|---|---|---|---|---|
| `meic-paper` | every **60 s** | `-m cherrypick.meic.paper_loop --once` | on | cadence is `modules.meic.paper.tick_interval_seconds` |
| `meic-regime-cuts` | daily **16:40**, trading days | `-m cherrypick.meic.regime_cuts --write` | on | the nightly regime-cuts artifact the console reads |
| `meic-trade-report` | daily **16:50**, trading days (`modules.meic.paper.trade_report_at`) | `-m cherrypick.meic.trade_report --write --both` | on | the trade-analysis report, paper and live each to its own file; a mode with no ledger is skipped |
| `meic-fee-reconcile` | daily **09:25**, trading days (`modules.meic.paper.fee_reconcile_at`) | `-m cherrypick.meic.fee_reconcile --apply` | on | replaces the modeled fees and settlement fees of settled live condors with the broker's; runs whether or not anyone armed. Until it does, a settled live condor carries the fee schedule's figure, marked est. fee |
| `meic-live-smoke` | daily **09:45** (`modules.meic.paper.live_smoke.at`, 09:35 to before 12:45), trading days | `-m cherrypick.meic.live_smoke --symbol S [--wing_width W] [--deploy_limit_pct P] --yes` | **off** (`live_smoke.enabled`; no job without the block) | the dry-run broker smoke, unattended: a real 0DTE condor scan and `execute_trade` without `--live` against the designated account, placing nothing. The orchestrator builds the command from the block's four values. A failure retries once 15 minutes later, then is a `jobs.failed` notice quoting the smoke's reason; catch-up ends at 12:45 so a half day's close is never run into. Nobody checks the broker UI after it |
| `flies-paper` | **resident** `--interval 15`, 09:30–16:00, trading days | `-m cherrypick.flies.paper_loop --interval 15` | off (retired 2026-10-19; derived only while `modules.flies.enabled`) | supervised for death and for 120 s of log silence. 15 s ticks are a journaled measurement break (completion rates are not comparable across 2026-08-09) |
| `flies-paper-offsession` | every 60 s **outside** 09:30–16:00 | `…flies.paper_loop --once` | off (retired 2026-10-19; derived only while `modules.flies.enabled`) | keeps 16:20 settlement, retry-until-settled and the hourly idle heartbeat |
| `flies-regime-cuts` | daily **16:40**, trading days | `-m cherrypick.flies.cli regime-cuts --write` | off (retired 2026-10-19; derived only while `modules.flies.enabled`) | as MEIC's |
| `flies-fee-reconcile` | daily **09:15**, trading days | `-m cherrypick.flies.fee_reconcile --symbol SPX` | off (retired 2026-10-19; derived only while `modules.flies.enabled`) | reconciles recorded fees against the schedule |
| `flies-live` | every 60 s — **enabled only while the arm record is valid for today** | `-m cherrypick.flies.live_loop --once --live` | off (retired; derived only while `modules.flies.enabled`, and enabled only when armed) | armed by `/live-flies-start` (or the loop's `--arm --confirm YES`) writing `state/flies-live-arm.json` (fresh YES each day); self-disarms by deleting the record at `live.disarm_time` (17:00 ET) or on a stale date; the watchdog backstops with the halt flag if the record survives |
| `bwb-paper` | every **60 s** | `-m cherrypick.bwb.paper_loop --once` | off (retired 2026-11-08; derived only while `modules.bwb.enabled`) | the daily ladder: one entry a session, every open position marked each tick |
| `bwb-fee-reconcile` | daily **09:20**, trading days | `-m cherrypick.bwb.fee_reconcile --symbol SPX` | off (retired 2026-11-08; derived only while `modules.bwb.enabled`) | as flies' |
| `bwb-live` | every 60 s — **enabled only while the arm record is valid for today** | `-m cherrypick.bwb.live_loop --once --live` | off (retired; derived only while `modules.bwb.enabled`, and enabled only when armed) | armed by `/live-bwb-start` (or the loop's `--arm --confirm YES`) writing `state/bwb-live-arm.json`; the same self-disarm and watchdog backstop as flies, through `cherrypick.core.live`. Each tick confirms fills, walks resting orders, settles on an official print when due, and makes one entry attempt in the window |
| `earnings-paper` | every **60 s** | `-m cherrypick.earnings.paper_loop once` | on with `dolt` | the managed loop: the phase comes from the clock (forward scan ~06:30, marking from the open, management in the execution window, the forced-sampling entry scan from 15:35, the EOD write) |
| `earnings-trade-report` | daily **16:50**, trading days (`modules.earnings.paper.trade_report_at`) | `-m cherrypick.earnings.trade_report --write` | on | the trade-analysis report, one scope per paper arm entered from 2026-11-06; no ledger is skipped |
| `earnings-dolt` | every **5 min** | `run.py ensure-dolt` | on with `dolt` | keep-alive: starts `dolt sql-server` only when 3306 is down and `dolt-server` is not held |
| `earnings-dolt-pull` | daily **05:30** | `scripts/refresh_dolt_data.py` | on with `dolt` | pulls the `earnings`/`options`/`stocks` clones up to date |
| `calendars-paper` | **resident** `--interval 30`, 09:30–16:00, trading days | `-m cherrypick.calendars.paper_loop --interval 30` | **off** (retired 2026-11-21; derived only while `modules.calendars.enabled`) | weekly SPY double calendars: entry self-gates to the entry day (Monday, or Tuesday after a Monday holiday) and every open leg is marked each tick — the exit study's substrate, so a cadence change is a journaled measurement break |
| `calendars-paper-offsession` | every 60 s **outside** 09:30–16:00 | `…calendars.paper_loop --once` | **off** (retired 2026-11-21; derived only while `modules.calendars.enabled`) | owns the 16:20 settlement of expiring legs: cash for SPX-style underlyings, **physical** for SPY (an ITM short delivers shares, held to the next session's disposal), retry-until-settled off a staleness-gated spot read |
| `pmcc-paper` | every **60 s** | `-m cherrypick.pmcc.paper_loop --once` | **off** (retired 2026-11-08) | enters whenever the (symbol, book) slot is free, marks every open leg (the assignment-exposure telemetry reads that path), holds to the short's expiry, and settles expiring legs (an ITM short delivers shares covered the next session) |
| `curve-paper` | every **60 s** | `-m cherrypick.curve.paper_loop --once` | **off** (retired 2026-11-01) | VXX call credit spreads; records the daily VIX/VIX3M regime classification every session, traded or not |
| `contango-paper` | every **60 s** | `-m cherrypick.contango.paper_loop --once` | **off** (retired 2026-11-21; derived only while `modules.contango.enabled`) | the SVXY/SHV switch: one decision per arm ten minutes before the close |
| `automations-paper` | every **60 s** | `-m cherrypick.automations.paper_loop --once` | **off** (experimental) | research item 75's eight arms in paper: settles at the expiry's posted close, records the minute's spot, manages open positions (touch, profit target, minutes before expiry), and decides each arm inside its own entry window; every decision is a journal row and a line of the replay record |
| `ladder-paper` | every **60 s** on trading days | `-m cherrypick.ladder.paper_loop --once` | **off** (experimental) | the share dip ladder in paper: sells each lot whose target the bid reached, buys a lot where the ask reached a level, inside 08:15 to 20:00 ET (the loop gates its own hours); every decision is a journal row |
| `weeklyput-paper` | every **60 s** | `-m cherrypick.weeklyput.paper_loop --once` | **off** (experimental) | item 57's unhedged index put: sells the 10-delta put in the last quarter hour seven days before each non-monthly weekly expiry; settles it at the expiry's posted close, often the next morning |
| `meic-live` | every 60 s — **armed: all day; unarmed: trading days 09:30 to the disarm cutoff, to manage what the book holds** | `-m cherrypick.meic.live_loop --once --live` | manage-only (unarmed) | armed by `/live-meic-start` (or the loop's `--arm --confirm YES`) writing `state/meic-live-arm.json`; the arm gates new ICs only. Unarmed, a tick with a flat book ends without a broker call, and one holding an IC confirms fills, stops and settles it. The same self-disarm at `live.disarm_time` (17:00 ET) and watchdog backstop as flies, through `cherrypick.core.live` |
| `earnings-live` | every 60 s — **armed: until the cutoff; unarmed: trading days 09:30 to the cutoff, to manage what the book holds** | `-m cherrypick.earnings.live_loop --once` | manage-only (unarmed), and nothing at all while its own `live.enabled` is false, as shipped | armed by the loop's `--arm --confirm YES` writing `state/earnings-live-arm.json`; the arm gates new entries only. With the guarded `live.arm_persists` true the record stands every trading day until `--disarm`, and the job then runs from 08:00 ET. It sends no order: each goes to the broker's dry run and into the journal. Flat and unarmed, a tick ends without a broker call. The cutoff is `live.disarm_time` (16:00 ET) plus `live.disarm_grace_minutes` (30), with the same watchdog backstop as MEIC, except that a standing arm is kept and only a tick stuck past the cutoff halts. The watchdog also says when a held condor goes unticked, has a gate off that stops its management, or is still open past its expiration |
| `ladder-live` | every 60 s — **enabled only while the arm record is valid**: a per-day arm until the cutoff, a standing arm every trading day from 08:00 ET to the cutoff | `-m cherrypick.ladder.live_loop --once` | **off** (derived only while `modules.ladder.enabled`; ships in dry-run) | armed by `/live-ladder-start` (or the loop's `--arm --confirm YES`) writing `state/ladder-live-arm.json`. With the guarded `live.arm_persists` true the record stands every trading day until `--disarm`. The cutoff is `live.disarm_time` (20:00 ET) plus `live.disarm_grace_minutes` (30); the watchdog halts a tick still running past it. While `live.dry_run` is true it places nothing |

The flies, bwb, pmcc and curve jobs above are derived only while that module is switched back on
(`modules.<name>.enabled`); with the module off they do not appear in `status` at all, and a retired
live module refuses to arm. Your own scheduled reports are the `external-<id>` jobs below.

**Reports, data and the AI**

| Job | Schedule (ET) | Runs | Default | Notes |
|---|---|---|---|---|
| `review-provisional` | daily **16:30**, trading days | `run.py review --provisional` | on | see below |
| `review-final` | daily **10:15**, trading days | `run.py review --final` | on | finalises the prior session and re-runs reconciliation, rebuilding any final set a ledger correction left disagreeing |
| `review-narrative` | daily **10:45**, trading days | `scripts/eod_narrative.py` | off, needs `claude` | the agent-written note, beside the facts, never inside them |
| `market-files` | daily **07:45**, trading days (the retry before the pack; the evening fetch is a step of `evening-data`) | `scripts/fetch_market_files.py fetch` | on | the files the morning pack reads, OCC's option volume included |
| `morning-data` | daily at its first step (**05:30**), every day; each step keeps its own trading-day gate; catches up for its longest step (720 min); retried from the failed step, twice | `run.py pipeline morning-data` | on with `dolt` (a step that is off is skipped) | the morning's fetches and landings in order: the Dolt pull, index bars, the SEC and Damodaran fetches, then `technicals-land`, `-history`, `-fundamentals`, `fundamentals-land` (a failure of these stops the run), then the readers of the store: `technicals-report`, `-stage-lists`, `-stage-watchlists`, `fundamentals-valuation`, `technicals-screeners`, `-board`, `-skate`, `-adjust-check`, `-land-check`. See [Pipelines](#pipelines) |
| `evening-data` | daily at its first step (**18:35**, or **18:00** with `market_report.universe` on); steps on trading days; catches up for its longest step (720 min); retried from the failed step, twice | `run.py pipeline evening-data` | on | with `market_report.universe` on, the stock universe's rebuild (`universe-daily`) and, with `market_report.universe_watchlist` on too, its broker watchlist (`universe-watchlist`), both `scripts/build_stock_universe.py`; the security list's inputs (`technicals-dollar-volume`, `-sectors`, `-earnings-times`, the evening `market-files` fetch), then `technicals-securities`, `-iv-rank` (a failure of these, or of the calendar, stops the run), `-liquidity`, `earnings-moves` (`scripts/fetch_earnings_moves.py`), the `technicals-earnings-calendar` first pass, `report-earnings-strikes`, `technicals-earnings-history` (each calendar name's past reports, `scripts/fetch_earnings_history.py`), and the fetches the next morning reads: `technicals-dividends`, `-yahoo-adjusted`, `-revisions`. See [Pipelines](#pipelines) |
| `fetch-headlines` | daily **08:45**, trading days | `scripts/fetch_headlines.py` | on | |
| `futures-contracts` | daily **08:45**, trading days | `scripts/refresh_futures_contracts.py` | on | |
| `morning-factpack` | daily **08:30**, trading days | `run.py morning` | on | the overview's fact pack and GREEN/YELLOW/RED phase |
| `morning-narrative` | daily **09:00**, trading days | `scripts/morning_narrative.py` | off, needs `claude` | |
| `vol-curve-bars` | daily **16:30**, trading days | `scripts/fetch_vol_curve_bars.py` | on | 5m and 1h bars of the VIX term structure and SPX, kept in `~/.cherrypick/data/market-files/vol_curve_bars.db`; the feed itself keeps only months |
| `profile-bars` | daily **17:15**, trading days | `scripts/fetch_profile_bars.py` | on | 1-minute bars of SPX, SPY, NDX, QQQ, /ES and /NQ (extended hours, with volume; a future from the futures map's active month, never overwritten across a roll), kept in `~/.cherrypick/data/market-files/profile_bars.db` for Market Profile; the feed itself gives only its newest 8,000 bars, about six days of a future |
| `gold-bars` | daily **20:15**, trading days | `scripts/fetch_gold_bars.py` | on | 1-hour and daily bars of /GC (the futures map's active month, recorded from its first run, never overwritten across a roll), the continuous /GC:XCEC (the history, unadjusted at rolls), GLD, and the active and next dated GC contracts under their own names (`--backfill-contracts` once fills every contract since 2016), extended hours included, kept in `~/.cherrypick/data/market-files/gold_bars.db` for the engulf work; the feed keeps hourly bars for about 9.5 months |
| `symbol-events` | daily **08:50** | `python -m cherrypick.core.symbolevents write --all` | on | each stored symbol's earnings (the local Dolt calendar) and ex-dividend dates (the technicals store), with the ranges each is complete for, into `~/.cherrypick/data/market-files/calendar/symbol_events.json`, which the automations' `Earnings` and `ExDividend` labels read; `--no-dolt` where nothing reads Dolt, and earnings then read as unknown |
| *(a step of `watchdog`)* config check | each watchdog tick, any day and hour; the module runs only on a change to a file it reads and once a new day | `-m cherrypick.<module>.cli check` (earnings: `-m cherrypick.earnings.paper_loop check`; `paper.config_check_argv`) | with automations, meic, earnings, weeklyput and ladder | loads the config as the paper loop does and runs its config steps, writing nothing (no ledger, no stream request, no log line); a config the loop would refuse or stop on is a `<module>.config` WARN naming the file and the reason, ahead of the open instead of at the first tick. For automations that includes its own refusals; for the others, a file that is not JSON or a block of the wrong type. The Config page and every other save of `automations.json` run the same check on the candidate text and refuse it |
| `automations-events` | daily **08:40** | `packages/backtest/scripts/event_history_item75.py` | with the automations module | the CPI and Sentiment dates the automations' event rules read, folded from the calendar files `market-files` fetched into `~/.cherrypick/data/public/item75/events.json`. CPI is covered no further than its listed releases are complete (the later of the build day and 21 days past the last one); Sentiment through the build day. Local files only |
| `automations-replay` | trading days **17:30** | `python -m cherrypick.automations.cli replay-day` | with the automations module | the session's recorded paper decision ticks run again through the backtest's decision path, on the snapshots paper kept; each decision or fill that differs is listed on stdout and the job exits 1, which the watchdog reports as a failed job. Files only |
| `excursions-meic` | trading days **18:30** | `python -m cherrypick.core.excursions price --schema meic_ic --db <paper> [--db <live>]` | with the meic module | each closed MEIC condor the store lacks, priced from the quote history into `~/.cherrypick/data/excursions/store.db`, which the performance tab's MAE/MFE card reads; MEIC's paper ledger and its `live_db`, both read-only. The first run prices every condor (about 4 minutes); later runs, only those closed since, those whose ledger values changed, and the refusals a filled recording gap could still price (a session before the quote history is never tried again). A missing ledger is skipped |
| `attribution-meic` | trading days **18:45** | `python -m cherrypick.core.attribution price --schema meic_ic --budget-seconds 900 --db <live> --db <paper>` | with the meic module | each closed MEIC condor the store lacks, split into theta, vega, delta, gamma, vanna + charm and a residual along its recorded quote path, into `~/.cherrypick/data/attribution/store.db`, which the console reads; MEIC's `live_db` (first) and its paper ledger, both read-only, and the quote history, read-only. Each run stops at its time budget (900 s) and the next takes up what is left (the newest sessions first, then the refusals tried again longest ago), so the first backfill (about 19,500 condors at 0.15 to 0.3 s each, plus the 23,000 condors from before the quote history, refused at once and never tried again) takes three to seven nights and never holds the evening; later runs price only the condors closed since, those whose ledger values changed, and the refusals a filled recording gap could still price. To run a chunk by hand: `python -m cherrypick.core.attribution price --db <paper> --budget-seconds 3000`. A missing ledger is skipped |
| `sources-inventory` | daily **09:00** | `python -m cherrypick.core.sources inventory` | on | each declared data store's span per symbol, read-only, into `~/.cherrypick/state/sources_inventory.json`, which the Backtest page's sources tab and the coverage question read; Dolt only where the suite reads it (`--no-dolt` otherwise). A store not on this machine is `absent`, not a failure; it fails only when a store that is here cannot be read |
| `report-edition` / `-retry`, `report-charts` | daily 07:00 / 08:15, 17:15, trading days | `scripts/fetch_vendor_edition.py` | off | `market_report.collector`; needs both vendor keys set |
| `external-<id>` (one per `external_reports` entry) | daily at the entry's `at_et` (default trading days only), 240 min catch-up | `run.py external-run <id>`, which runs the entry's own script under `~/.cherrypick` | none until listed | `external_reports` in config.json ([guide](guide/external-reports.md)); a refused entry (script outside the home, bad id or time) is listed off with the reason; the report lands in `data/external/<id>.json` |
| `universe-measure` | daily **11:00** and **14:00**, trading days | `scripts/build_stock_universe.py measure` | off | `market_report.universe`; the evening rebuild and the watchlist are steps of `evening-data` |
| `reconcile` | daily **16:30** | `run.py reconcile --scheduled` | off | worth turning on once anything trades live |
| `manage-eval` | daily **10:00** (`manage.at`) and at each `manage.also_at` time, trading days | `run.py manage` | off (`manage.enabled`) | the read-only snapshot of the real account and its evaluation, for Live → positions and Live → portfolio; posts the trades needing action |
| `manage-eval-sunday` | Sundays **18:15** (`manage.sunday_at`), after the futures open | `run.py manage` | follows `manage.enabled` (`sunday_at: null` turns it off alone) | the same run once a week, so Monday's list is read the night before; equity and option quotes are still Friday's |
| `manage-marks` | every **60 s** within 09:36-16:10 (`manage.marks.start`/`end`), trading days | `run.py manage-marks` | follows `manage.enabled` (`manage.marks.enabled` turns it off alone) | between the full runs: the day's stored snapshot moved to the stream cache's quotes and evaluated again, no post. With `manage.on_change` (on) it takes a full snapshot instead after a settled fill or when the broker's held legs differ from the snapshot's (read every 5 minutes, read-only), never within 2 minutes of the last one; otherwise no broker call. Stands down until the day's first snapshot is stored |
| `manage-time-spreads` | daily **10:30** (`manage.time_spreads.at`), trading days | `run.py time-spreads` | follows `manage.enabled` (`manage.time_spreads.enabled` turns it off alone) | the read-only time-spread scan, then one full manage snapshot so Live → portfolio sizes the calendars and diagonals |
| `backtest-fetch` | daily **18:45** (`backtest.fetch_at`), trading days | `-m cherrypick.backtest fetch` | off (`backtest.fetch`) | the licensed vendor's recent sessions into the backtest store; holds the vendor account's one session while it runs |
| `backtest-inventory` | every **10 min** (`backtest.inventory_interval_minutes`) | `-m cherrypick.backtest inventory` | follows `backtest.fetch` (`backtest.inventory` overrides) | counts each vendor store that changed, for the Backtest page's Data tab; local files only. The console's read never counts (a cold count outlasts its 30 s), so a changed store shows "count pending" until this runs |
| `research-queue-local`, `research-queue-local-2` | every **300 s** (`research_queue.interval_seconds`) | `run.py queue-run --lane local` | on (`research_queue.enabled`) | the queue's local lane, one job per slot (`research_queue.local_slots`, 2): each runs ready `script` rows one after another, so two run at once, beside whatever the vendor lane runs; the queue's lock keeps two jobs off one row, and a row waits while another that declares the same output runs; a chain's `after` order holds across the lanes |
| `research-queue-vendor` | every **300 s** (`research_queue.interval_seconds`) | `run.py queue-run --lane vendor` | on (`research_queue.enabled`) | the queue's vendor lane: runs ready research tasks (rows added with `run.py queue-add`) one after another, each to its end, until none is ready: allow-listed kinds only (`fetch-chains`, `fetch-intraday-chains`, `fetch-addon-weeklies`, `fetch-flow`, `fetch-oi`, a committed `scripts/` file); a ThetaData task waits for a free session and keeps clear of 18:30-20:30 ET on trading days (around `backtest.fetch_at`), stopping there and resuming after; notifies on finish; a failure is on the watchdog's `research.queue` finding |
| `fullset-refresh` | **06:00** ET, trading days (`research_queue.fullset_refresh.at`) | `run.py fullset-refresh` | on with the queue (`research_queue.fullset_refresh.enabled`) | keeps the full set current: plans it through the last finished session and queues its chain and each addition's at priority 10, quietly (a failed or held row is on the watchdog's list). Queues nothing while new work may not use the vendor, before a set exists, or while a full-set row is at work. It adds queue rows only. |
| `library-requeue` | every **60 min** (`research_queue.library_requeue.interval_minutes`) | `run.py library-requeue` | on with the queue (`research_queue.library_requeue.enabled`) | screens again each library candidate the screen refused because our data did not cover it, once the screen script's `coverage` reads it covered: retries that failed row, same name and priority. A row that failed for any other reason is never retried. It adds queue rows only. |
| `research-auto-queue` | every **5 min** (`research_queue.auto_queue.interval_minutes`) | `run.py queue-auto` | on with the queue (`research_queue.auto_queue.enabled`) | queues the chain of each declared study, from item 117 on, whose card is whole and whose script is committed on main in this checkout and has never been queued (a cancelled chain stays cancelled), and queues again the chain of a declared study whose script declares `REREAD_DAYS` once its last read is that many days old and said only `no verdict`; one it cannot queue joins the watchdog's list of research tasks that need someone, with why, and a checkout off main is said there once. It adds queue rows only. |
| `research-retests` | monthly, day `research_queue.forward_retests.day` at `.at` (05:00) | `run.py retests --forward --apply` | **off** (`research_queue.forward_retests.enabled`) | queues the chain of each passed register row that declares `retest_forward`, over the sessions since it was declared; each run queues vendor fetches |
| `live-positions` | every **300 s**, 09:31–16:10, trading days | `run.py live-positions` | on | broker positions against the live ledgers; asks the broker only while a live module is armed or holds a leg |
| `reminders` | every **900 s** (`reminders.interval_seconds`) | `run.py remind-run` | on (`reminders.enabled`) | pushes each due dated reminder whose conditions are unmet and closes the met ones; see [orchestrator-cli.md](orchestrator-cli.md#reminders-orchestratorreminderspy) |
| `account-alerts` | resident, trading days **09:00–18:00**, armed or not | `-m cherrypick.core.live.account_alerts --keyring-service <svc>` | on (a live module configured) | the designated account's order events: the alert stream in 30 s slices, a REST read of today's orders after each; read-only, records into `data/live/account_alerts.db` |
| `live-fill-alerts` | resident, the same hours as `account-alerts`, a pass every **15 s** (`live_fill_alerts.interval_seconds`) | `run.py live-fill-alerts --loop` | on | one LIVE notice per order and kind: placed, filled, ended unfilled; ahead of the ledger's own confirmation |
| `settle-overdue-live` | **hourly** | `run.py settle-overdue-live` | on | settles a past live session at that session's official close, through each module's own `live_loop --settle-overdue` |
| `report-session-alert` | every **10 min**, every day | the market-report collector script with `session-alert` | on with `market_report.collector` | offline: reads the collector's own state file and, while an expired session has a fetch waiting, repeats the warning once an hour (the script keeps the hour); every day, since an outage that starts Friday evening is still one on Saturday |
| `power-watch` | every **60 s**, every day | `run.py power-watch` | on | warns on every channel while the machine runs on battery |
| `broker-status` | every **60 s** (300 s outside 08:00–20:30 on trading days) | `run.py broker-status` | on | when the streamer is alerting or a live loop cannot reach the broker, reads that broker's public status page (`broker_status.brokers`, at most every 5 min) and says whether the outage is theirs; no request otherwise |
| `suite-backup` | daily **01:30** | `run.py backup` | on | one zip at `backup.dest`; `doctor` warns past 36 h |
| `config-backup` | every `config_backup.interval_minutes` (15) | `run.py config-backup` | **off** (opt in) | commits the config files the home repo's allow-list tracks and pushes to its remote; `doctor` warns when on but not set up or failing |
| `log-archive` | monthly, day 1 @ **03:30** | `run.py archive` | on | catchup 7 days (idempotent, finished months only) |
| `technicals-income-lists` | daily **15:10**, trading days | `-m cherrypick.technicals income-lists` | on (no `dolt` needed; off with `market_report.income`) | our own short-put, covered-call, credit-spread, jade lizard and debit-spread lists for the Screeners page (credit and debit spreads need the history store) |
| `manage-exit-plans` | every **5 min** from `income_lists_at` to 18:55, trading days | `run.py exit-plans` | follows `technicals-income-lists` | the exit plan of every trade in those lists, made by `packages/manage` when the lists are newer than the plans, and nothing otherwise. Lists built later than that need `run.py exit-plans` by hand. No broker call |
| `technicals-board` | a step of `morning-data`, every day | `-m cherrypick.technicals board` | on (off with `technicals.board` or without `technicals-land`) | reads only the technicals store, the sector maps and the revisions table; writes `board/<session>.json` |
| `technicals-stage-watchlists` | a step of `morning-data`, after `technicals-stage-lists`, trading days (`technicals.stage_watchlists_at`, 06:40) | `scripts/sync_stage_watchlists.py --apply --built-today` | **off** (`technicals.stage_watchlists`) | mirrors the stage lists to the broker's cherrypick watchlists: a write to the account, never an order, and only lists it made. Writes nothing if that morning's build failed |
| `technicals-adjust-check` | a step of `morning-data`, trading days | `-m cherrypick.technicals check-adjust` | on (off with `technicals.adjust_check`) | our adjusted closes against the file the evening fetch wrote; exits 65 on an unexplained step (a split, spin-off or dividend one side lacks), which the watchdog reports as a failed job and no retry repeats that day, and 1 when it could not check (Yahoo's file is stale) |
| `technicals-land-check` | a step of `morning-data`, every day | `-m cherrypick.technicals check-landed` | on (off with `technicals.index_bars` or without `technicals-land`) | exits 65 when a cash index's newest bar (SPX) is behind the store's, which the watchdog reports as a failed job; the steps before it have already run. Runs again when the index bars arrive late. A stock left behind is named in the landing's report and in this command's output, and fails nothing |
| `technicals-liquidity` | a step of `evening-data`, trading days | `-m cherrypick.technicals liquidity` | on with technicals | judges every stored and listed screener name liquid or not from local data (the IV-rank file and the candle file's dollar volume); the broker-spending scripts skip by these verdicts and the listed views hide by them |
| `technicals-yahoo-adjusted` | a step of `evening-data`, trading days | `scripts/fetch_yahoo_adjusted.py` | on (off with `technicals.adjust_check`) | a year of adjusted closes per name from Yahoo's public chart endpoint (no credential, one paced request per name) for the morning check to compare |
| `technicals-revisions` | a step of `evening-data`, trading days | `scripts/fetch_analyst_revisions.py` | on (off with `technicals.revisions`) | Yahoo's per-firm analyst history (no credential, one paced request per name) into the append-only table `revisions.py` reads |
| `report-income-chains` | daily **14:45**, trading days | `scripts/fetch_screener_greeks.py income` | on (`market_report.income`) | every tradable name's cycle-monthly chain and the covered call's 30-45 day monthly, for our income lists and manage's candidates |
| `report-income-refresh` | each time in `market_report.income_refresh_at`, trading days | `run.py income-refresh` | off (no times set) | the same chains read again during the day and the income lists built from them, in `intraday` folders for the Screeners page alone. A read that is not whole leaves the last list. The watchdog warns (`screeners.refresh`) once a day when two refreshes in a row brought nothing, and not for one |

Research and screener collectors (the other `technicals-*` jobs, `report-screener-*`,
`report-skate-quotes`, `report-earnings-strikes`, `pmcc-earnings-refresh`,
`flies-intraday-agent`) are derived the same way; `run.py status` lists them with their schedules.
The ones fed only by the vendor -- `report-screener-greeks` / `-late` and `technicals-screeners` --
are off with `market_report.collector`, as the collector is.
`report-screener-measure` and `report-skate-quotes` are off with `market_report.screener_greeks`.

A job that runs several times a day is one row: `manage-eval`, `report-screener-measure`,
`report-income-refresh`, `report-skate-quotes` and `universe-measure` list every time in their
schedule (System page and `run.py status`). Each time catches up on its own, and only until the next
time: a run missed while the machine slept is not made up once the next one has begun, and the
newer run is the one that fires. The page shows the last run as `fired MM-DD@HH:MM`.

Missed-fire policy after sleep/hibernate: interval jobs fire once immediately and resume cadence
(never a burst); daily/monthly jobs fire inside their catchup window, else record `missed` and skip.
A due daily or monthly job is held, still due and its retries unspent, while what it needs is not
there yet: a job that reaches the network waits until DNS resolves, and one that reads the local Dolt
server (`jobspec.needs_dolt`: the scripts that open a MySQL connection and the technicals verbs that
read Dolt) waits until the server takes a connection, the Dolt keep-alive being asked to run at once
rather than at its next turn. Its registry row shows `waiting: network` or `waiting: dolt`. The hold
ends with the catch-up window, which then records `missed`. Nothing waits for a `dolt-server` that is
held (stopped on purpose): its readers fail at once.
A job that was off for the whole window (new to the table, or switched on in config after it closed)
skips the occurrence without recording `missed`: it never had it to run. The supervisor keeps when each
job came on and went off (`enabled_since`, `off_since`) in its registry row. With the registry
unreadable at start it treats no job as new, and a switch it first sees after a gap (asleep, or the
supervisor down) is not dated, so in both cases a real miss is still reported.

**End-of-day reporting is two ordinary supervisor jobs**: `review-provisional`
(16:30 ET) and `review-final` (10:15 the next morning), trading days only. They run the review
package through `run.py review`, which reads every module's ledger read-only and writes only into
`~/.cherrypick/data/review`. The provisional pass captures the 0DTE modules complete with earnings
still carrying overnight; the final pass closes that session out once earnings has settled, and
re-runs reconciliation. Failures are WARNING, never CRITICAL — a bad pass costs a report, not a
trade.

**The AI advisor** has no scheduled job. It runs on demand from an automation's Builder page
(Suggest variants), which queues two research-queue rows: `scripts/advisor_variants.py` asks the
model named by `advisor.deep_model` for up to five variants of that saved automation, with no tools,
from a sealed brief that holds no figure; the backtest's `variant_replay.py` then replays and judges
them. It needs the `claude` capability. A failed model call leaves the replay held, never run.
Nothing here can reach a live account or change a saved automation.

## Inventory — daemons (not tasks)

Two classes of long-running process, both launched detached-and-headless by `install` and thereafter
policed by the watchdog:

| Daemon | What | Supervision | Contract |
|---|---|---|---|
| **streamer** (`packages/streamer`, top-level `streamer` config block) | The suite's single producer: writes `~/.cherrypick/data/marketdata/stream_cache.db`, streaming the **union** of every `state/stream_requests/<module>.json` | Session-gated **09:15–16:00 ET**; restarted on *silence*, not just death (`stale_restart_seconds: 240` — a live-but-quiet socket is a stall). With `overnight_symbols` set it is also kept up in extended hours (Sunday 20:00 to Friday 20:00 ET; post-market ends 17:00 after an early close; not the night before a holiday), restarted only when every listed symbol's quote is silent past `overnight_stale_seconds` (900) | `status_argv`/`start_argv`/`stop_argv` = `run.py --status` / `run.py` / `run.py --stop`. **`run.py uninstall` deliberately leaves it running** (`cli.py`); `run.py stop --all` stops it |
| **services** (top-level `services` block) — `gex-recorder`, on by default | The GEX spot-trail recorder: samples every symbol's spot ~15 s so the trail has no gaps whether or not anyone is looking at it, and records the GEX and market-regime history | Every watchdog tick (not session-gated) | Same argv contract; `status_argv` must print `{"running": bool}`. `uninstall` **stops** services (they are the orchestrator's own daemons) |

**Both are also recycled when their config changes.** A daemon reads config once, at launch, so
an edit afterwards reaches the file and never the process — and no liveness check can see it, because
nothing is wrong with the process. Every start (`install`, `run.py restart`, and the watchdog's own
when a daemon is down or stalled) stamps the launch time, which the console shows as the start time, and
a hash of each service's effective config — its own config file *and* its `services[]` entry — into
`state/service-<id>.launch.json`, and every watchdog tick compares. A moved hash means stop-then-start
so the process re-reads; the stamp only advances if the restart actually succeeded, so a failed
recycle is retried rather than forgotten. Recycling is gated on `auto_restart`: a service the
orchestrator may not restart is only reported as stale, never touched. A service with no stamp yet
(started by hand, or predating this) is **adopted, not restarted** — with nothing to compare against,
staleness is unknowable, and the first tick simply records what it is running so the *next* change is
caught. Set `config_name` on a service whose config file is named for neither its checkout directory
nor its id.

The streamer gets the same treatment, with two differences that follow from its restart path. The
recycle is reached **only from the healthy branch**, so the stall path always wins — a silent streamer
is restarted for silence, and that restart stamps the new config anyway. And it honours the same
`settling` window the stall path uses: a streamer restarted seconds ago has not resubscribed yet, and
recycling it again is how a restart loop starts. Producers stamp under their watchdog finding label
(`streamer`, `<module>.streamer`), so during a cutover the standalone producer and a module's own
streamer keep separate stamps instead of recycling each other every tick.

Every module that consumes the stream declares its needs in `~/.cherrypick/state/stream_requests/`:
flies and gex regenerate their files on every run, and MEIC writes its own
(`meic/src/cherrypick/meic/stream_request.py` — symbols plus a `leg_sources` query against the paper
ledger, so open positions' option legs stay subscribed after spot walks the ATM window away).

## Inventory — ports

All loopback-only. Each port's source of truth is the code or config named in its row — this table
restates them, so treat a disagreement as a bug in the table (`tools/check_docs.py` checks both
directions).

| Port | Surface |
|---|---|
| 5070 | **Console** — the suite's one web surface (it places no order) (`packages/console/server/src/config.ts`, overridable via `config/console.json`). Kept up by the supervisor as an always-on resident job |
| 8804 | **Settings editor** — `run.py settings` (`settings_serve.py`); the suite's only config-writing surface, foreground-only and never scheduled |
| 3306 | Dolt SQL server (earnings data; the `earnings-dolt` supervisor job keeps it alive) |

Two servers, one read and one write: the console reads, the settings editor writes.

## Pipelines

The morning and evening data runs are two jobs, `morning-data` and `evening-data`, each running its
steps one after another as their own subprocesses, each with its own command
(`run.py pipeline <name>`). A step starts only after the one before it has ended, and never before its
own configured time (`technicals.land_at` and the other `*_at` keys still say when), so an early step
that runs long delays the later ones instead of leaving them to read yesterday's file.

- **A failed step stops the run**, the steps after it recorded as not run, unless it is *independent*:
  then the failure is recorded and the run carries on. A step is independent when nothing later reads
  what it writes, or when it is a fetch that keeps the file it already had on failure and the step after
  it reads that file (the Dolt pull, the broker, Yahoo, SEC
  and Damodaran fetches). The landings and the evening's security list, IV ranks and earnings
  calendar are not independent. Which is which is `jobspec.PIPELINES`.
- **A step that is off in config, or whose trading-day gate fails today, is skipped, not failed.**
  A pipeline with every step off is listed off.
- **A step that reads the local Dolt server waits for it** and asks the Dolt keep-alive to run at
  once; its state reads `waiting` "for the Dolt server" meanwhile. Each run has one 20-minute
  allowance for these waits, and what one step spends comes off the next. Once it is spent, the later
  Dolt steps run at once, without waiting or asking the keep-alive, so a server that never comes fails
  those steps, not the whole run, and delays a run by 20 minutes at most. A retry is a new run with its
  own allowance, so with the server down all day the two retries can add 40 minutes more. The other
  steps never wait for Dolt.
- **Each pipeline starts at its first step's time and catches up for its longest step.** A failed run
  is retried twice inside that window, from the step that failed: steps that were `ok` that day are
  not run again, unless they read something that has just been fetched. `run.py pipeline <name>
  --fresh` runs everything again.
- **A step runs again when what it reads arrives late.** When a fetch fails and then succeeds on a
  retry, the steps that read it have usually run already, on the old file. They run again, and so do
  the steps that read those, once each and in order; the reason in their state names the fetch. Which
  step reads which is `jobspec.STEP_READS`. Two of them write broker watchlists
  (`technicals-stage-watchlists`, `universe-watchlist`): a rerun makes the write they make every day.
- **The evening `market-files` fetch is also tried again inside the run**, every 20 minutes between the
  later steps until 20:15, because the SPX risk reversal it reads is gone after that and the run's own
  retry comes only when the last step has ended.
- **A step's exit code can say why it failed**, for the steps listed in `jobspec.EXIT_CODES_READ`: see
  [What an exit code says](#what-an-exit-code-says).
- **The results**: `run.py status` shows each pipeline's per-step status, exit code and seconds in its
  row; `~/.cherrypick/state/pipeline.<name>.json` also keeps the stderr tail of a failed step. The job's
  `last_error` (shown on the System page) names the pipeline and the step, and so does the
  `jobs.failed` warning: `morning-data step technicals-land (exit 2: ...)`.
- **Left as jobs of their own** because nothing in the chain reads them or they read nothing from it:
  `universe-measure`, `backtest-fetch`, the vendor collector's jobs,
  `technicals-income-lists`, `report-income-chains`, `report-income-refresh`, `vol-curve-bars`, `profile-bars`, `gold-bars`,
  `sources-inventory` and `symbol-events` (so they run with every data job off), `automations-events`,
  `pmcc-earnings-refresh`, the
  morning `market-files` retry and the late `technicals-earnings-calendar` pass.

## What an exit code says

A job or pipeline step listed in `jobspec.EXIT_CODES_READ` says with its exit code why it ended, and the
supervisor and the pipeline act on it. For every other job a nonzero code is a plain failure, whatever
the number; only 78 is read from all of them. The codes are in `cherrypick.core.exitcodes`. Listed today:
`morning-data`, `evening-data`, and these fetches and checks:

| Job or step | Says |
|---|---|
| `market-files` | 81 when all that is missing is an SPX risk reversal whose window has closed; 75 when the rest of what is missing could not be reached; 80 when something else failed |
| `technicals-index-bars`, `fundamentals-sec`, `technicals-stage-watchlists` | 75 when the broker or SEC could not be reached |
| `technicals-yahoo-adjusted` | 75 when Yahoo refuses (403, 429) or five names in a row cannot be reached; 80 when some names failed, naming them |
| `technicals-adjust-check` | 65 when our adjusted closes and Yahoo's disagree |
| `technicals-land-check` | 65 when a cash index's bars (SPX) end before the rest of the store |
| `report-screener-measure`, `report-income-chains`, `report-skate-quotes` | 81 when the run came outside the measuring window (10:00 ET to half an hour before the close), so a run set for the afternoon of an early close is lost |

"Could not be reached" is a failed connection, a 429 or any 5xx; a 403 or 404 is an answer, and a plain
failure unless the table says otherwise.

| Code | Shown as | What happens |
|---|---|---|
| 0 | done | nothing |
| 1, or a number not in this table | failed | retried as the job's retries allow |
| 2 | usage | a warning, no retry |
| 65 | data disagrees | a warning, no retry that day |
| 69 | not posted yet | tried every 10 minutes until its catch-up window ends; no retry is used up |
| 75 | source down | the same as 69 |
| 78 | login refused | the job is held until the login is re-entered |
| 80 | partial | retried as a failure is, for what is missing |
| 81 | lost | its time is over: recorded once, never retried, no warning |

- **Inside a pipeline** a step that waits (69, 75) is tried every 20 minutes between the later steps if it
  is independent, and again by each later run that day. A step that ended 2 or 65 is not run again that day
  unless something it reads was fetched again, or with `--fresh`. 78 from a step is a failed step: it
  does not hold the pipeline.
- **`market-files` waits only until 20:15**, when the risk reversal is gone. After that a source that is still
  down is a plain failure, and the run's two retries fetch the rest.
- **The pipeline's own code** is 1 while a failed step can be retried, else 75 while one waits for its
  source, else 65 when what failed will not be tried again that day, else 0.
- **A wait that runs out is a warning**, `jobs.failed`, naming the class after the code: `(exit 75,
  source down: ...)`.
- **Lost data** is a row in `~/.cherrypick/state/data-gaps.json` (job, part, day, what it said), one per
  part and day, under the day the data was for. `run.py status` shows the last 14 days under `data_gaps`. A
  lost part is recorded even when the run ends on another code, because something beside it is only down.
- **`market-files` sends its own warnings**: a source that stays down once a day, a lost reading once for
  its session, and again on the next try when a warning could not be sent.
- **A job made of parts** prints one stderr line beside its code, `outcome: {...}`, naming each part that
  is not done and what is missing. A pipeline step's is kept in the pipeline's state file.

## Dependency order and the clock

The one **hard pre-open deadline**: the streamer must be alive **before 09:30**, because
`streamer/src/cherrypick/streamer/orb.py` accumulates the opening range strictly inside **09:30–09:35 ET** and silently
persists nothing if it wasn't running through that window. Everything else self-gates or degrades.

Order: keyring credentials + stream-request files (standing) → **streamer alive by ~09:20** →
self-gating loops (fire all day; act when in-session) → earnings management in the morning, entry scan
from 15:35 → watchdog supervising from 09:15.

Time constants, each with its source:

| When (ET) | What | Source |
|---|---|---|
| 09:15 | `NEAR_OPEN` — watchdog begins streamer/freshness supervision | `orchestrator/timeutil.py` |
| 09:30 | `MARKET_OPEN` | `orchestrator/timeutil.py` |
| 09:30–09:35 | ORB window — streamer must be up throughout | `streamer/src/cherrypick/streamer/orb.py` |
| 09:30–16:05 | MEIC loop acts (the +5 min runs the 16:00 settlement pass) | `meic/src/cherrypick/meic/paper_loop.py` |
| 10:00–14:30 | MEIC paper IC entries (`entry_window_start/_end`; 10:00 is the intended start; there is no 09:30 paper override) | `~/.cherrypick/config/meic.json` |
| 09:30–16:00 | flies loop RTH; hard `no_entry_before: 10:00`; settle 16:20 | `flies/src/cherrypick/flies/paper_loop.py`, flies config |
| 08:30 | morning fact pack (`morning-factpack`) | `morning.factpack_at` |
| 15:35 | earnings forced-sampling entry scan starts (`entry_scan_at`); the watchdog's entry SLA (`entry_time` 15:45 + `entry_sla_grace_minutes` 35) goes CRITICAL if no entry ran by 16:20 | earnings config + orchestrator config + watchdog |
| 16:00 | `MARKET_CLOSE`; cash-settled MEIC positions settle | `orchestrator/timeutil.py` |
| 16:30 | suite review, provisional pass (0DTE complete; earnings still overnight) | `review.provisional_at` |
| 10:15 (next day) | suite review, final pass for the prior session + reconciliation | `review.final_at` |

## The 09:00 ET checklist

Five commands; what "good" looks like is quoted from real runs.

1. **`python run.py doctor`** (from `packages/orchestrator`) — expect `Result: ALL GREEN`. Read the
   `clock/tz` line (`trading_day=True` on a session day) and `onboarding` (each module's credential
   source + masked account). A failing state names its finding — e.g. before install it shows
   `not installed (run: cherrypick install)` per module and a dead streamer.
2. **`python run.py status`** — the `supervisor` block shows `running: true` with a small
   `heartbeat_age_seconds`, the `anchor` task exists, and every enabled job has a recent
   `last_start` (interval jobs) or a future `next_run`. This is the check `doctor` makes too
   (`supervisor` / `supervisor.anchor` / per-job rows); a job `disabled` with a reason naming a
   config opt-out is healthy. `state/supervisor.last.json` older than ~90 s means the daemon is
   down — `run.py ensure-supervisor` starts it (the anchor task does the same within 2 min).
3. **`python packages/streamer/run.py --status`** — require **both** `"running": true **and** a small
   `oldest_event_age_s`** during market hours. Liveness alone is insufficient — the whole lesson of
   a 34-hour stall is a socket that is connected and silent. Caveat: right after a restart the status row can still show the *previous* run's `connected_since` /
   `last_event_at` until the new connection populates, so read it a minute after any restart.
4. **Dolt** (only with the `dolt` capability): reachable on 3306 *and serving* `earnings`, `options`,
   `stocks` — `doctor` checks the databases, not just the port (a server rooted at the wrong data dir
   answers happily and serves nothing). Without the capability, earnings and technicals are disabled
   and this step does not apply.
5. **`~/.cherrypick/state/watchdog.last.json`** — recent (≤ interval) with `"overall": "OK"`.

## Stopping and restarting one thing

By name, never by PID: `python packages/orchestrator/run.py ps` lists every job and daemon;
`restart <name>`, `stop <name>` and `start <name>` act on one
([orchestrator-cli.md](orchestrator-cli.md)). The supervisor stops the old process and confirms it
gone before starting another, so a restart never leaves two running; a stopped name is **held**
(`state/holds.json`) until `start` or the next `install`. None of these raise an alert or count as a
failure. Two things still warn on purpose: a held live loop during the session, and any hold left
over 12 hours. The watchdog also reports two running copies of any job (CRITICAL for a live loop),
whoever started them.

A job or streamer whose broker login is refused (`invalid_grant`, after a password or token reset) is
**held** instead of restarted, with one notice per login. Re-enter the login with
`cherrypick auth-rotate --login <login>`: it proves the new values with a token refresh before saving
them, then restarts the residents and streamer on that login, held ones included
(`python -m cherrypick.core.auth setup --login <login>` then `restart <name>` each held name does the
same by hand, unverified). `doctor` lists them under `auth.<login>`. The 08:30 `preopen-check` finds a
refused login before any job does.

## Turning it all off

`python run.py uninstall` deletes the anchor task first (so nothing can restart the daemon), stops the
supervisor, removes any legacy per-job tasks and stops the orchestrator's own `services`. It
**deliberately leaves the streamer, the console and the Dolt server running** — its output lists them
under "Left running by design". A **full stop** is `uninstall` followed by `python run.py stop --all`
(the streamer, the console and any job child still recorded; refused while the supervisor or its anchor
could start things again), then the Dolt server on 3306 if the process there is `dolt`. The root
`uninstall.cmd` / `uninstall.ps1` / `uninstall.sh` do exactly that, and the `/uninstall` slash command
does it and verifies. Recorded data, configuration and the keyring login are untouched; the installer
(or `run.py install`) brings everything back.

## Normal vs. real warnings

Expected — do not chase:

- `review-provisional` / `review-final` showing as not-yet-run before their times: by design — they
  are daily jobs, trading days only, and skip weekends entirely.
- Freshness "not checked" and streamer WARNs **outside** 09:15–16:00 ET: supervision is
  session-gated; an overnight streamer with `stale_warning: true` and a huge event age is idle, not
  broken. The exception is `streamer.overnight_symbols`: its overnight findings judge those symbols'
  quotes and are real.
- **The pre-open stale WARN, ~09:15–09:32** — *confirmed in `watchdog.log`*:
  freshness checking goes live at 09:15 but the paper loops first write after 09:30, so a tick landing
  ~09:24 raises "MEIC/Flies paper data is stale — no paper write in ~1039 min," which self-recovers on
  the first post-09:30 tick. Noise, unless it persists past ~09:35.
- Flies iterations refused with `no_fresh_quotes` in bursts: the provider refusing to price on stale
  data is the design working; a barren stretch reads from `fly_snapshots`, not silence.

Real — act:

- A streamer stale WARN **during** market hours that repeats across ticks (auto-restart should clear
  one; repeated restarts mean the feed or auth is broken — check `logs/streamer/streamer.log`; the
  signature `Missing credentials: client_secret, refresh_token` means a keyring
  service-chain gap).
- `earnings entry SLA` CRITICAL after 16:20: the day's entries did not run.
- `watchdog.last.json` older than ~20 min: the watchdog job is not firing — check
  `state/supervisor.last.json` first (a dead supervisor stops every job at once; the anchor task +
  `ensure-supervisor` should revive it within ~2 min, and escalate `supervisor.down` if they can't).

## Known gaps (documented, deliberately not fixed)

Each open gap below is tracked as an issue — the entry here is the operator-facing description, the issue carries the anchors and the suggested direction. A gap with no issue is either fixed (struck through, with what it actually was) or has not been verified recently enough to file.

- **Underlyings bind at streamer start.** ([#62](https://github.com/joncovington/cherrypick/issues/62)) The per-module stream-request writers keep the files
  current, but a *new* underlying only reaches the wire on one streamer restart
  (`streamer/src/cherrypick/streamer/daemon.py`). A symbols change = one restart, stated here so it isn't rediscovered.
- **MEIC's gates fail open when the streamer is down** — *visible*
  ([#63](https://github.com/joncovington/cherrypick/issues/63)). The paper loop does not crash: GEX, ATR
  and intraday-range return unavailable and their gates silently deactivate (`meic/GATES.md`;
  `meic/src/cherrypick/meic/tt.py`). It keeps trading with safety gates off, and the ATR gate needs **5
  complete prior sessions** of `stream_summary`, so a multi-day outage disarms it for a further week
  after the streamer is healthy again. **The fail-open behaviour is deliberate** — blocking
  every entry on a missing feed would be its own outage. It is not invisible:
  `python -m cherrypick.meic.gate_health` reports which gates are armed, which have
  stood down and why, and how many sessions ATR is still missing. Read-only and file-only.
  **Remaining:** it is a command, not a console page, so it still has to be asked.

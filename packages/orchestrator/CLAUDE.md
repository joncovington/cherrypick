# CLAUDE.md

Guidance for Claude Code when working in the orchestrator package.

## What this is

The **orchestrator** drives the module packages and the standalone streamer (`../streamer`) **in
place**, by subprocess with paths from config, for unattended **paper** data collection, with a
watchdog and notifications so a walk-away user is told (or at least has it logged) whenever something
stalls. It never edits a module's internals and **never places live trades** — its live-config
actions are onboarding (`connect`/`account`, below) and choosing the arm MEIC's live loop runs (`livearm.py`, below). It does run a module's OWN live loop as a job while
a human has armed that module for the day, and a few live safeguards (see *Paper ↔ live isolation*).

Suite-wide human docs start at the root [documentation index](../../docs/README.md).

## Commands

Commands to run the package, its tests and its lint are in [README.md](README.md#commands).

Every other verb (`ps`/`restart`/`stop`/`start`, `service`, `dolt-*`, the live safeguards,
`notify-*`, `sent`, `capabilities`) is in [docs/orchestrator-cli.md](../../docs/orchestrator-cli.md).

Config: copy `config.example.json` → `config.json` (machine-local). Module paths resolve **relative to
the config file's directory**. Document a new key in `config.example.json`.

## Architecture

**src-layout PEP 420 namespace.** `src/cherrypick/` has no root `__init__.py`, so it composes with
`cherrypick.core` under one namespace. `run.py` puts `src/` on `sys.path` and calls `cherrypick.cli:main`.
`cherrypick.core` is an installed editable dependency; there is no `sys.path` bootstrap for it and none
may be reintroduced — `doctor` fails loudly (`cherrypick.core: not installed`).

**Write side — the supervisor.** The daemon (`orchestrator/supervisor.py`), kept alive by the one OS
anchor task `cherrypick-supervisor` → `ensure-supervisor`, derives every job from config each pass
(`orchestrator/jobspec.py`: pure ET/DST-correct schedule math, per-job windows/catchup, tested with
fake clocks) and spawns short-lived headless ticks, recording per-job state in
`state/supervisor-jobs.json` and its heartbeat in `state/supervisor.last.json` (atomic writes). It is
stdlib + local files only — no broker, network or AI.

**A daily job that runs several times is one job with `JobSpec.times_et`** (`manage-eval`,
`report-screener-measure`, `report-skate-quotes`, `universe-measure`, and `market-files` and
`technicals-earnings-calendar` before the pipelines take one of their times); `at_et` is the first time, so a reader of `at_et` still sees the day's
first run. The slot that matters at `now` is the latest time already passed, and `last_fire_day` holds
`YYYY-MM-DD@HH:MM` for it. A slot's catch-up (`slot_catchup_minutes`, one per time, else
`catchup_minutes`) ends at the earlier of its own limit and the next slot, so a missed slot is stamped
missed but never run late once a later slot has begun. A failed run's retries are counted per slot.
An occurrence the job was off for, from its time to the close of its catch-up (`enabled_since` and
`off_since`, kept by `Supervisor._track_switch`), is skipped without the `missed` stamp, so adding a
job in the evening raises no `jobs.missed`. Only a switch the supervisor can date counts: a new row
when the registry was read at start and the pass follows the last closely or is the process's first
(a restart bringing in new code), an off-to-on only when the previous pass was moments ago (not
after sleep or downtime), never a failed derivation; `off_since` only on going off from on. Anything
else reads as a miss.
Jobs that differ in argv, gate or trigger stay separate jobs. A bare-date stamp from before a job had
several times covers the slots that had begun when it last started, so the first pass after a restart
does not run the day again.

**The morning and evening data runs are two pipelines** (`morning-data`, `evening-data`;
`jobspec.PIPELINES`, `orchestrator/pipeline.py`, `run.py pipeline <name>`), each ONE supervisor job
whose steps run in order, every step its own subprocess with the argv, gate and switch of the job it
replaced (`JobSpec.steps`, built by `fold_pipelines` from the ordinary job specs, so a step that is off
in config stays listed off and is skipped; `derive_jobs(pipelines=False)` returns the plain jobs, which
`bootstrap` runs once). A step never starts before the one ahead of it has ended or before its own `*_at`
time. A failed step stops the run (the rest recorded `not_run`) unless its `independent` flag is set:
nothing later reads what it writes, or it is a fetch that keeps its last good file on failure and the
next step reads that, as before. A step off in config or gated out by `trading_days_only` is `skipped`,
not failed. The pipeline starts at its first enabled step's time, catches up for its longest step's
catch-up, and is retried from the failed step (`RETRY_ON_FAILURE`; a same-day run after a failure
resumes, `--fresh` does not). Results: `state/pipeline.<name>.json` (status, exit code, seconds, stderr
tail), the compact form in the registry row's `steps` (`supervisor._record_exit`), a `last_error` whose
last line is `pipeline <name>: step <id> failed (exit N)`, and the `jobs.failed` finding, which names
the step (`watchdog._failed_pipeline_step`). `market-files` and `technicals-earnings-calendar` run twice
a day: their evening and first-pass times join the pipeline, the morning retry and the late pass stay
jobs of their own. Which member is independent is a judgement made in `PIPELINES`; changing it, or a
member's place, changes what a failure leaves unrun. The pipeline waits in its own process for a later
step's time, so it is a long-lived child (the evening one ends after the 20:15 revisions fetch).

**A job fed only by the vendor follows `market_report.collector`** (`cherrypick.core.vendor`, the
switch every vendor reader shares): the collector itself, the two greeks runs over the vendor's list
rows, and `technicals-screeners`. With it off they are disabled with that reason rather
than left to no-op every night. A job that only *partly* reads a vendor file keeps running and drops
that part itself: `technicals-stage-lists` (its score against the vendor's watchlists),
`technicals-securities` (the comparison with the vendor's list) and `report-screener-measure`,
which quotes the vendor's list rows only while the collector is on and the earnings spreads always.

**A child's stderr goes to `logs/jobs/<job-id>.stderr.log`** (a file, never a pipe: a child that
outlives a supervisor restart keeps writing). On a failed exit the supervisor masks the run's last
lines through `core.redact` and puts them in `supervisor.log` and the registry as `last_error`, which
`status` shows and the churn and live-loop findings quote.

**Stops and restarts go by name, and the supervisor does the killing** (`orchestrator/proc.py`,
`ps`/`restart`/`stop`/`start`). Nobody looks up a PID:

- **Identity is PID plus creation time** (`pid_started_at` in the registry, `supervisor.same_process`).
  A recorded PID that is alive but younger than the record is a different process — never adopted,
  never killed.
- **Restart**: the command writes `state/restart-requested.<job>.json` with its own id; the supervisor
  stops the tree, waits until the child is confirmed gone, and only then launches. A child that will
  not exit is left running and reported (`last_restart.result`) — never a second copy beside it. The
  exit is logged as requested: no failure, no backoff, no churn count, and `last_exit_requested` rides
  `supersnap.job_run_info` so the live-loop check does not read its code as a failed tick. A request
  older than 10 minutes is ignored, so it cannot excuse a later crash.
- **An early run is a different request and never stops anything** (`request_run`,
  `state/run-requested.<job>.json`): an idle, enabled interval job runs at the next pass;
  a running one is left alone and the request spent. `live-fill-alerts` asks it for the owning
  `<module>-live` when a known order fills or ends, so the loop confirms in seconds. Older than two
  minutes, it is dropped.
- **A `*-live` job never climbs the crash ladder**: its backoff cap is its own tick interval, so a
  failing live tick comes back every tick. The ladder's 10-minute cap would leave a stopped live side
  unmanaged after quotes return.
- **Holds** (`orchestrator/holds.py`, `state/holds.json`): a held name is stopped and never started,
  by the supervisor or the watchdog's auto-restart, and its findings go OK. Two exceptions, on
  purpose: a held LIVE loop is still a WARN in session, and any hold over 12 hours is a WARN.
  `install` clears every hold.
- **Duplicates**: the watchdog reads the OS process list and reports two instances of one job's
  command line (WARN; CRITICAL for a `--live` argv). A launcher and its child are one instance.

Do not add a path that kills a supervised child by PID from outside the supervisor; it is the one
process that knows whether the old one is gone.

The registry is a picture of what the supervisor is **currently** driving, which gives three states to
watch:

- **Retired jobs are pruned** (`_prune_retired`), because a frozen `enabled: true` row is
  indistinguishable from a job that silently stopped firing. Two rows are **kept**: one whose child is
  still alive (or the overlap guard loses it), and one whose derivation *failed* this pass (dropping it
  would erase the evidence).
- **Jobs added to `jobspec` do not exist until the daemon restarts** (it imports `jobspec` once) — no
  row at all, so everything reads healthy. `supersnap.jobs_missing_from_registry` detects it (returns
  None for "cannot tell", never an empty list); watchdog and doctor render it as WARN, remedy a
  human restart.
- **A job whose derivation failed** is invisible to both checks above. `supersnap.jobs_failing_derivation`
  reads `derive_errors` FROM THE REGISTRY rather than re-deriving, so it reports what the running
  daemon actually hit.
- **Optional Windows-service mode** (`run.py service prepare|status|uninstall`, `winservice.py`,
  `service.enabled`, default off). WinSW wraps `run.py supervise` as a service that runs as the user
  and starts at boot with nobody logged on. `prepare` writes the files and PRINTS the elevated steps;
  nothing here elevates on its own. The anchor stays: WinSW restarts a supervisor that exits,
  `ensure-supervisor` ends a hung one, and in service mode the anchor never spawns its own. Restart
  the service's supervisor with `supervise --restart`. `doctor` and `install` report Windows Update's
  active hours against the suite's day (`winupdate.py`).
- **Under the Windows service, daemon stop/start/restart go through the supervisor** (`daemonreq`).
  The streamer and services run in session 0, where the desktop cannot stop them (a direct
  stop fails with Access is denied). The CLI queues a
  request in `state/daemon_requests/`; each pass runs it as a `--direct` child with the supervisor's
  rights, and the child files the result the CLI waits on. Only restart/stop/start of a configured
  daemon is ever run. A restart whose stop fails releases its hold.
- **The Dolt sql-server is the managed daemon `dolt-server`** (`proc.DOLT_DAEMON`, `run.py
  dolt-server-status|start|stop`), so status/stop/restart reach it like the streamer; `ensure-dolt`
  leaves it down while held. Stop ends only the process listening on the Dolt port, and only if it
  is dolt. **Never run a bare `dolt` command in `data/earnings` from the desktop** while the service
  runs the server: dolt 2.4 reads `.dolt/sql-server.info`, gets Access Denied checking the PID, takes
  the server for dead and deletes the file, then opens the clone read-only. Use `run.py dolt-sql <db> --query "..."`, which connects by address.
  A fixed-time job that reads it is held (`waiting: dolt`) until it takes a connection, and the
  keep-alive is asked to run at once (`Supervisor._dolt_ok`); a pipeline waits before each such step
  instead (`pipeline._wait_for_dolt`), out of one 20-minute allowance per run (a retry gets its
  own); once it is spent, later Dolt steps run at once without asking the keep-alive. What reads it
  is `jobspec.DOLT_SCRIPTS` and
  `DOLT_TECHNICALS_VERBS`; a test holds the scripts to every `scripts/` file that imports a MySQL
  driver or calls a Dolt connect helper (`_dolt_connect`, `land._connect`), so a new reader there must
  join the set. A script reading Dolt only through some other package function is not seen.

**The watchdog** (`orchestrator/watchdog.py`, a 10-minute job) checks each module's paper pipeline (job
present, data fresh in-session, streamer alive, earnings SLA met), the supervisor/anchor, and the
console's resident-job state (its only signal, since the console writes no trade data), logs findings
and pushes alerts through `notify/notifier.py`, with a dedup / re-notify / recovery state machine
(`_process_notifications`, state in `state/watchdog_state.json`). A finding that lists incidents
(`members`: `jobs.failed`, `jobs.missed`, one id per job and stamp; `research.queue`, one per failed
or held research-queue row) is re-posted only when a new incident joins, never on the
`renotify_minutes` clock, and posts one all-clear when the list empties.

**Config loads** (`_check_config_loads`, finding `<module>.config`). A module that declares
`paper.config_check_argv` is asked whether its loop would refuse or stop on its config, which the loop
itself learns only inside the session. automations, meic, earnings, weeklyput and ladder have one by
default (`cli check`; earnings `paper_loop check`); the retired calendars and contango have none. The
command loads the config as the loop does and runs the loop's own config steps, writing nothing
(`paper_loop --status` opens the ledger and rewrites the stream request, so it cannot serve; the four
besides automations go through `core.configcheck`), and answers `{ok}` or `{ok: false, error, path}`,
with `reads` naming any other file it rests on (MEIC's arm registry). Only automations' loader refuses
by design; for the others the check catches what would stop a tick (a file that is not JSON, a block of
the wrong type), not a misspelt key, which their loaders let fall through to a default. The watchdog
runs it on any day at any hour, once for each change to one of those files' mtimes and once a new day (a
group `start` or a dated budget change can begin to apply later), caching the answer in
`state/config_check.json`, so a quiet tick is a few file stats. A refusal is a WARN naming the file and
the module's message, never a restart; a check that cannot run says nothing, and keeps watching the
files the last answer named. `"config_check_argv": []` turns it off.

**Recording coverage** (`_check_recording_coverage`). Once per finished session (15
minutes after the calendar's close), the watchdog runs the gex recorder's `run.py coverage --session
D` by subprocess and caches the verdict in `state/recording_coverage.json`. Each series with a gap
is a `members` entry, so a session's gaps notify once. The recorder's heartbeat cannot see this: the spot trail and quotes can stop while the process and
its GEX series run on, and the quote history lost cannot be fetched again.

**Store freshness** (`_check_store_freshness`, #1769). At most once an hour the watchdog runs the
backtest's `read freshness` by subprocess and caches the verdict in `state/store_freshness.json`; each
store a new study reads that is more than a session behind is a `members` entry (the store alone).
A read that fails keeps the last verdict, so its stores do not read as cleared, and is its own
warning (`backtest.freshness.read`). Nothing is said while `research_queue.fullset_refresh` is off or
new work may not use the vendor (`backtestgate.backtest_feature_keyless`: the keyring is never read on
the tick). When the `fullset-refresh` job found no vendor key it left `no_key`, the date, in
`state/fullset-refresh.json`; the finding reads that file (never the keyring) and says the refresh cannot fetch
for want of the key. `doctor` reads the cache, never the subprocess, and shows nothing of a verdict three hours
old.

**Profile bars** (`_check_profile_bars`). Three hours after the `profile-bars` job's time (its retries
done), the watchdog reads `data/market-files/profile_bars.db` read-only for the latest trading
session: each of `PROFILE_BARS_SYMBOLS` (pinned to the script's SYMBOLS by a test) must hold the
session's regular-hours minutes (the calendar's close, so a half-day expects fewer), less a 3-minute
allowance. Each short symbol is a `members` entry; a missing store warns. The deadline is the broker's:
it keeps only its newest 8,000 minutes, about six days of a future. Off when the job is off.

**Read side.** `report.py` (`run(session=…)` scopes to one settlement day) and `calibrate.py`, over the
ledger readers in **`cherrypick.core.ledgers`**. Read-only and file-only. The console is the one page
that composes it; this package serves nothing of its own. `logrotate.py` (`archive`, the monthly
`log-archive` supervisor job) zips finished months into `logs/archive/<YYYY-MM>/<scope>.zip`,
idempotent, never touching the current month or an active `.log`, off the reliability path.
`backup.py` (the `suite-backup` job) keeps ONE zip of the suite's own data, rewritten nightly: live
ledgers copy through SQLite's online backup API and are quick_checked, a night with a problem lands as
`.failed.zip` and never replaces the good one, `restore` refuses the live home, and `doctor` warns past
36h. Only `.dolt/` is skipped, never its parent: `data/earnings` holds ledgers beside one. The one
exception to "restore refuses the live home" is `restore_over_home`, which only `upgrade --rollback`
calls, with the suite stopped.

**`upgrade`** (`orchestrator/upgrade.py`, the root `upgrade.*` wrappers) moves an install to a newer
release and back, and is the one orchestrator command that stops the whole suite and changes the code
on disk. Its refusals are the load-bearing part: a live loop armed today, an open live leg or pending
order, or a live book it cannot read refuses and no flag overrides it; `--force-window` waives the
quiet window (derived from the job table by `quiet_window`, never written down) and nothing else.
Everything outside goes through `Ports`, so the tests run the flow on fakes. A ZIP install unzips into
a NEW sibling folder, never over the old; a rollback restores the pre-upgrade backup because ledgers
migrate forward and old code must not read new data. Data migrations live in `orchestrator/migrations/`
(its docstring: prefer a compatibility shim or a doctor warning to a migration) and must match the
release manifest (`release/manifest.json`, read by the release workflow and by `upgrade`). The step
list and flags are in [docs/orchestrator-cli.md](../../docs/orchestrator-cli.md) and
[docs/guide/upgrading.md](../../docs/guide/upgrading.md).

**This package holds no AI and no review or advisor logic; it only schedules and queues them.**
- The position evaluation is `packages/manage`: job `manage-eval` (10:00 ET, trading days, OFF until
  `manage.enabled`), which also runs at each `manage.also_at` time, and `manage-eval-sunday` (Sundays at
  `manage.sunday_at`, 18:15 ET, after the futures open; its own job, gated by `JobSpec.weekdays`), run `run.py manage`, whose one job here is the snapshot (`managesnap.py`: the
  `positions` read with the account's margin-or-cash kind, each underlying's market metrics with the
  broker's beta, SPY's metrics whether held or not, and each underlying's trade history, all
  read-only). The rules and verdicts are manage's; the evaluation runs by subprocess. Between the full
  runs, `manage-marks` (every 60 s, 09:36-16:10 ET) reads the stream cache's quotes for what the day's
  stored snapshot holds and hands them to manage's `remark`: no broker call. Its first minute of the
  day, and a minute when the account changed, it takes a full snapshot instead (`managerefresh.py`,
  `manage.on_change`): a fill the `account-alerts` inbox heard since the snapshot began, once no newer
  one has arrived for `settle_seconds` (a roll's legs are one run), or a difference between the
  broker's held legs (account and symbol, signed quantity) and the stored snapshot's, which catches an
  assignment, exercise or transfer that arrives as no order. The legs are read through `positions`,
  read-only, at most every `positions_check_seconds`, and never while a fill is settling; a failed
  read or no snapshot for today is "cannot tell", not a difference. No such run starts within
  `min_gap_seconds` of the stored snapshot's start; the request stays, so it runs once the gap has
  passed, and a fill that lands while a snapshot is being read gets one more run after it (the
  snapshot records `started_at`). Every full run records its `reason` in `manage.last.json`. With
  `on_change` on, a run posts only when the trades needing action differ from the last post's, the
  day's first run always posts, `notify_every_minutes` is the floor between posts, and the post
  names the reason (`managepost.signature`, `post_due_on_change`). Off, a fill waits 30 s and the
  post follows the timer. Until 10:00 the evaluation is `early` and the list is not posted. Its other
  post, like the
  full run's, is a needs-a-look name not yet posted that session (`managealert.py`, `manage.attention_notify`).
  `manage-time-spreads` (10:30 ET, on with manage, `manage.time_spreads`) runs `run.py time-spreads`:
  the read-only scan script `scripts/fetch_time_spreads.py`, then one full snapshot so the portfolio
  page sizes its calendars and diagonals (no tested edge).
- The end-of-day review is `packages/review`: jobs `review-provisional` (16:30 ET) and `review-final`
  (10:15 next morning), trading days only, invoke `python -m cherrypick.review`
  (`cfgmod.review_settings`; on by default, opt out with `"review": {"enabled": false}`).
- The advisor schedules nothing. Its one setting, `advisor.deep_model`, is the model a batch of
  variants asks (`variantqueue.py`, `cfgmod.advisor_settings`); the paper-experiment loop's other
  `advisor.*` keys are ignored where an older config carries them.
- The review's script is a job like any other — spawned, never imported, never on the watchdog tick.

**The trade notifier's sources.** `trade_notifier.run` reads each enabled module's paper ledger
(`paper.notify_trades`) and, separately, its live ledger (`live.notify_trades` with `live_db`), under
the state key `<name>:live`, every live event through `_LiveNotifier` (LIVE title and body, the desktop
toast). A live ledger runs its schema's paper adapter unless `_LIVE_SCHEMAS` names one that adds to it:
the ladder's reads the live journal as well (`alert`, `split` and `positions` rows and the breaker and
invalid-limits `blocked` rows, filtered in SQL), each row once by id, seeded on first sight and for a
state written before the alarms existed. `live-fill-alerts` announces the orders themselves.

**Per-schema dispatch.** Each paper DB's schema is selected by `paper.trade_schema` (`meic_ic`,
`earnings`, `fly_book`, …). The canonical set is `schemas.SCHEMAS`, and `tests/test_schema_registry.py`
enforces that every surface registry (`report.py` readers and `_OPEN_READERS`, `reconcile.py`,
`trade_notifier.py`, `eval_activity.py`) accounts for every schema — a reader or an explicit
not-applicable declaration (`eval_activity.NOT_APPLICABLE`). Add a schema to `SCHEMAS` and extend each
surface. `calibrate.py` reads through `report.py`'s registry and must never grow its own.
`_OPEN_READERS` covers positions carried past the close (only the report uses them; 0DTE modules
return an empty overnight view by design).

**An eval-activity liveness signal must stop when the LOOP stops, not when ENTERING stops.** Feed
ledgers go quiet once a module finishes entering, so a reader keyed to them reports "stopped" daily and
cannot tell a dead loop apart. Fold in `<module>_loop_iterations` through `_loop_ticks` /
`_with_loop_liveness` (never a fourth ad-hoc solution); it degrades to the feed ledger on a checkout
that predates the table.

**SLA heartbeat paths derive from the module name** (`config.sla_state_files`), never a literal
filename; override with `paper.sla_state_prefix`.

## Invariants (do not violate — the reasons are load-bearing)

- **A session gate reads the day's own close** (`timeutil.session_close`, from `core.calendar`: 13:00 on an
  NYSE early close, 16:00 otherwise, 16:00 when the calendar cannot be read). `is_session_window`,
  `is_market_hours`, the watchdog's paper and live settlement checks (the close plus the module's grace)
  and the live-positions check's after-close cut all use it, so a half day's `in_session` ends at 13:00
  and an unsettled book is flagged from 13:30. The job table's own windows (a loop's `window_end`, a
  daily job's time) are fixed by the table, not the day, so `upgrade`'s quiet window, derived from them,
  is the same on every trading day. A module that settles at a fixed time (MEIC's
  `expiration_settlement_time`, 16:00) holds nothing to settle on a half day, since no module enters on one; one
  that did would read as overdue from 13:30. `MARKET_CLOSE` is only the fallback and `upgrade`'s settle-band
  anchor (`test_timeutil.py`, `test_watchdog_live.py`, `test_watchdog_settle_and_stall.py`,
  `test_livepositions.py`; each was shown to fail on the fixed constant).
- **A reminder reads an allow-list and acts on nothing** (`reminders.py`). Its conditions
  are `KINDS` (config's module switch, a module's own `--status` field), never a command, and a
  reminder only tells a person: it never changes config itself (`test_reminders.py`; each guard was
  shown to fail).
- **A research-queue row never names a command** (`researchqueue.py`). The supervisor is a
  service with the broker credentials in reach, so a row is an allow-listed kind (`KINDS`) whose argv
  the kind builds: a resumable backtest fetch, or a `scripts/` file git knows, with string arguments
  and no shell. Widening `KINDS` is a reviewed code change, never a config or a row. A ThetaData task
  keeps clear of `backtest-fetch`'s window and of a held session (`test_researchqueue.py`; both
  guards were shown to fail).
- **The reliability path is deterministic and local.** The watchdog → notify path uses only the stdlib
  and the OS shell — no MCP, HTTP client or AI — so the thing that watches for a stall cannot stall the
  same way. Any network-touching notifier gets its own scheduled job, never a call from the watchdog
  tick, every request wrapped, an outage degrading to "no notifications". Best-effort side calls on
  the tick (e.g. `trade_notifier.run`) sit inside `try/except`. Nothing EOD-shaped touches the tick.
- **Read surfaces read files, never the broker**, and this package serves **no HTTP read surface**
  (the console is the one). `liveops.py` is the live gate surface: each module's `enable_live_trading`
  (home config first, then in-repo), whether it has a live path at all (`config.LIVE_PATH_MODULES`,
  held to the packages with a `live_loop.py` by a test; it labels, it never decides a gate), its designated live account (masked, via keyring), and the suite
  **halt flag**, `state/halt-live.flag`, whose *presence* is the signal (path defined by
  `cherrypick.core.home.halt_flag_path()`, which the live loops poll; `liveops.halt_flag_path()`
  mirrors it). It writes **exactly one thing: the halt flag**, via `set_halt` (create to halt, in one
  call; delete to clear, only with `confirm` the typed `RESUME LIVE`, checked there so the settings
  tool and the console's bridge are both held to it), so a stop is reachable from a surface a human is looking at; the console's halt toggle
  routes through it. It never writes `enable_live_trading`, a module's config or code, or an order.
  **The halt stops new live risk only**: every live loop refuses new entries (and bwb
  add-ons) while it is up, and still confirms fills, manages working orders, stops and closes, and
  settles. Stopping the whole tick would leave open positions unmanaged.
  The broker-touching live-ops view was deliberately never ported to the console; `reconcile` answers
  that half.
- **Paper ↔ live isolation.** The orchestrator never places, cancels or sizes an order and never
  flips `enable_live_trading`. It does run a module's OWN live loop as the `<module>-live` job (and
  the companions its arm record names) only while a human's per-day arm record is valid
  (`core.live`, `jobspec`). The exception is `MANAGES_WHILE_DISARMED` (meic): that job
  also runs unarmed on trading days from the open to the disarm cutoff, because its tick manages
  what the book holds and refuses only new entries without the arm; with a flat book it ends
  without a broker call. The watchdog watches it for freshness while the book holds positions, and
  `live_unmanaged` is CRITICAL when positions are held and a live gate (the master switch) is
  unmet. Its live safeguards are read-only at the broker (`live-positions`,
  `live-fill-alerts`); the one that writes a live ledger, `settle-overdue-live`, does it through the
  module's own `live_loop --settle-overdue` at the official close and announces every write. Anything
  advisory (`calibrate`, the drawdown alert) never mutates a config or switches live risk. Live P&L is
  only through the separate `report.live_run` (`report --live`) over a module's `live_db`; a test
  asserts `calibrate` references neither `live_run` nor `live_db`.
- **The real broker account is read only by named, read-only paths with masked accounts, never from
  the watchdog tick.** `reconcile` enumerates **every** account on **every** broker login
  (`broker.logins`, an extra login through `tt --login`) and flags any positions/BP a paper-only suite
  shouldn't have. Each account has a role: `live` (designated, main login only), `managed` (on a login
  flagged `manage`) or `paper-only`; only a paper-only account's positions are DRIFT. A login that
  cannot be read is one erroring entry, never the whole check; `reconcile.schedule.enabled` makes it a daily job
  (`reconcile --scheduled`) that notifies on any non-FLAT verdict. `positions.py` is
  **never scheduled**, reuses `reconcile`'s
  account enumeration, writes nothing (the stream cache included), marks from the stream cache first
  and the feed only for undeclared symbols. It must never regress on two things: a **stale** cached
  quote is withheld, not priced, and a leg **neither source can price** is reported and excluded,
  never counted as zero. The others, each scheduled: `live-positions` (designated live accounts
  against the live ledgers, its verdict in `state/live_positions.last.json` for the watchdog to read),
  `managesnap.py` (the `manage-eval` snapshot, and the `positions` read `manage-marks` makes every few
  minutes to compare held legs), and the
  `account-alerts` resident job (`cherrypick.core.live.account_alerts`: the designated
  account's order stream plus a REST read of today's orders, through every trading session, so a
  resting stop's fill after the disarm or a manual order is heard; it records, never acts, and gets
  a seam with its live gate shut), and `meic-live-smoke` (MEIC's dry-run smoke each trading morning,
  off unless `modules.meic.paper.live_smoke.enabled`; the reason is that a person asked for the order
  path to be checked daily. `jobspec.live_smoke_job` builds its argv from the fixed module, four
  checked values and `--yes`, never a config argv, and the smoke has no `--live` path). A new one
  needs an equally explicit reason.
- **The settings surface (`settings`, port 8804) is the suite's only mutating HTTP surface.**
  Loopback-only; every route checks the `Host` header (DNS rebinding); every POST needs a per-session
  CSRF token and `application/json` (no CORS headers are sent). Config writes (`configedit.py`) splice
  by byte offset so `_note`/`_header` and key order survive, are backed up to `state/config-backups/`
  first, and **refuse any change, in either direction, to a guarded live-trading pointer**.
  **`configedit.GUARDED` is the list** — do not re-enumerate it here or in a module file.
  `tests/test_guarded_live_pointers.py` DISCOVERS every module's `config.example.json` and fails if a
  declared live gate is not refused. Guarded fields render read-only with a pointer to their CLI path,
  so this surface can never arm or de-risk live trading. A secret in a POST body goes straight through
  `secretsops.py` to `CredentialStore.set_secret` / `notify.secrets.set_webhook` and is dropped —
  never logged, written or echoed; GET responses carry only status booleans and masked accounts.
  `account_number` is shown, never written or deleted here: the live account is chosen against the
  broker's own list by `account` (below), so `secretsops` refuses both as `guarded`. It
  places no order and runs only when a human starts it in the foreground (`--organize` is its only
  other job).
- **`configcli.py`** is the same two modules for non-Python callers (the console): one JSON request on
  stdin, one response on stdout. Dispatch only — every guarantee above is inherited, `secretsops` is
  deliberately NOT wired in, and a refusal is data (`ok: false` plus a `code`) on exit 0 so a caller
  can tell "the config said no" from "the bridge is broken". Keep new ops thin. On the orchestrator
  target a `save` edit is held to `configedit.EDITABLE`, the fields the Config page offers (`*` one
  segment; `test_config_guards_1501.py` holds it to `fieldMeta.ts`), and to the shapes those fields take
  (a scalar or a list of strings): any other pointer or shape is refused `guarded`, so the supervisor's
  argv, paths and job switches are hand edits. The settings tool's own editor is not held to the list.
  Two rules bind every write path, the settings tool included, because they sit in `configedit`'s
  `apply_field_edit` and `apply_raw_save`: `GUARDED` (MEIC's stop ratio, delta targets and
  `live.resting_stop` among it, paper-shared keys or not), and switching `modules.meic.enabled` off
  (`module_switch_refusal`, old document against new, so any spelling of the change), refused
  (`not_flat`, or `status_unreadable`) unless every MEIC live account, the main one and each other
  login's, is flat and settled by `livearm.not_flat`: the switch removes the live jobs that manage a held
  book. Only MEIC has that check; the ladder's status does not say whether it holds lots. A third rule
  binds the automations target (`module_load_refusal`): the candidate text goes to the module's
  `cli check --stdin` first, and a config its loop would refuse is refused `invalid` with the module's
  message, before the backup and the write, so the Config page, the settings tool and the Groups,
  Builder and retire saves cannot leave a file the loop will not start on (a save that fixes one passes,
  since the candidate is what is checked; a module that cannot be asked refuses `unavailable`). On
  `meic-risk`, the profile each MEIC live loop trades (`live.arm`, `live_accounts.<login>.arm`) is
  guarded whole but its `enabled`, which live does not read. A `save` edit at a
  pointer the file does not have is refused (`not_found`), with one exception: a single top-level key
  the target's shipped example has and the person's older copy lacks is added at the end
  (`configedit.splice_or_add`, e.g. manage's `trades`, which `intent_set` adds on a first answer). A key the example does not have, and any key inside an absent block, stay refused
  (`tests/test_configcli.py`, each limit shown to fail). `intent_set` (`intentedit.py`) is a trade's
  intent answered on the position: `trades.<key>.intent` in manage.json and no other byte, the key a stable
  trade ID (`wheel` or `no_wheel`) or a call's long contract (`pmcc` or `diagonal`) checked by shape (a
  provisional ID, a put contract and anything path-like refuse), a contract already held under another
  spelling reused, the result proven to parse to exactly the intended document before one `apply_raw_save`,
  and the replaced value returned so the page can undo (`tests/test_intentedit.py`, each guard shown to
  fail). It is advice config: no module is asked, nothing is journaled, no order or live gate is reachable.
  `automation_draft` and `automation_save` (`automationedit.py`) are the Builder's: the automations module's `cli draft`
  by subprocess (its own check; this package never imports it), then the one entry that check
  returned, refused unless it is off, replaced or added (`configedit.insert_key`) at
  `/automations/<name>` and written through `apply_raw_save`. `automation_groups`,
  `automation_groups_check` and `automation_groups_save` (`groupedit.py`) are the console's Groups
  tab: the module's `cli groups-view` and `cli groups-check` by subprocess, then the `groups` block the
  check returned (replaced, or added at the document root, pointer `""`), each moved automation's
  `group`, and each switched automation's `enabled` and the `start` the check gave it (each key set,
  added to its entry, or a new entry), all in one `apply_raw_save`; a switch carrying any other key is
  refused. `automation_retire` (`retireedit.py`) is an automation's page retiring or reinstating it:
  the module's `cli retire-check`, then only that automation's `retired` (the date, or false) and
  `enabled` (false either way: reinstating never switches one on), each set, added to its entry, or a
  new entry, in one `apply_raw_save`; an entry with any other key, `enabled` true, or the other way
  round is refused. `automation_reference` (`referenceedit.py`) is the Builder's pin of one of an
  automation's own Builder runs as its backtest reference: the module's `cli reference-check`, then
  `backtest read automation-runs` to confirm the run exists (unpinning skips it), then the
  `references` block the check returned (replaced, or added at the document root), nothing else.
  `automation_today`
  (`automationedit.today`) is the Builder's "Today, live", and `automation_payoff`
  (`automationedit.payoff`) its shape and chain example, and `automation_strategy` (`automationedit.strategy`,
  the strategy's name and settings only) its strategy selector, and `automation_entry`
  (`automationedit.entry`, the preset's name and settings and each filter's name and settings only) its
  entry presets: the module's `cli builder-today`, `cli builder-strategy`, `cli builder-entry` or
  `cli builder-payoff` with the name and an unsaved edit (or the strategy, or the preset and filters, and
  their settings) on stdin, nothing else; none writes. `run.py automations-legs-convert` (`automationedit.convert_legs`, not a
  configcli op) rewrites the older leg spelling: the module's `cli legs-convert` names the automations and
  proves none loads differently, and this writes only each one's `legs`, in one save, dry run unless
  `--apply`. `automation_backtest` and
  `automation_runs` (`automationrun.py`) are the Builder's backtest: the module's `cli builder` read
  gives the automation's suggestion (window, source; refused unless `possible`, or the request names
  one of its `windows` by key, whose dates and store the run then takes; a key it does not offer is
  refused), then one
  `researchqueue.add` of a `script` row, study `builder`, step `<name>-<YYMMDDHHMM>`, running
  `automation_backtest.py run` into the result `builder-<name>-<stamp>.json`; one live row per
  automation. Two switches, each true or false and off unless sent: `one_contract` adds
  `--one-contract` and `go_on` adds `--go-on` (past the driver's pre-flight). `automation_reference`
  refuses to pin a run the backtest lists as `one_contract`. The explore-runs list reads those rows and `backtest read automation-runs`;
  `automation_run` reads one run's card (`backtest read automation-run`, the run named exactly
  `builder-<name>-<10 digits>`). `automation_ideas`, `automation_idea_searches`, `automation_idea_search`,
  `automation_idea_declare` and `automation_idea_holdout` (`ideaqueue.py`) are the Builder's idea
  search: `backtest ideas plan` names the run and the split, then one `script` row, study `ideas`, step
  `<name>-<YYMMDDHHMM>`, runs `idea_search.py run` with both in its command; one live row per
  automation. Declare and the held-out test are `backtest ideas declare|holdout`, by name, search and
  idea; neither writes a config. Declare needs the mechanism the person typed and then writes the
  drafted row into the register (`declarerow.finish`, `hypotheses.add_declared`): the next free item
  number over the register and both plans, a card in fixed sentences, a `retest_note`, and the
  result's back-pointer (`hypotheses.BACK`, one entry per tool) in place of a plan section and a chain. A repeat Declare
  the backtest refuses with its stored draft writes the row the register lacks; one it holds is
  refused with its item number. The same holds for the grid's, the variants' and the library's
  Declare, and each result read carries `items`, the register number of each item declared from it. `automation_grid`, `automation_grids`,
  `automation_grid_result`, `automation_grid_declare` and `automation_grid_holdout` (`gridqueue.py`)
  are its settings grid, the same shape: `backtest grid plan` (the idea search's plan), then one
  `script` row, study `grid`, running `exit_grid.py run`; Declare and the held-out test are `backtest
  grid declare|holdout` by name, grid and setting. `automation_variants`, `automation_variant_batches`,
  `automation_variant_batch`, `automation_variant_declare` and `automation_variant_holdout`
  (`variantqueue.py`, #1548) are the advisor's variants, the same shape again with two rows: refused
  without the `claude` capability, `backtest ideas plan` names the run and split, then one `script`
  row, study `variants`, step `<name>-<YYMMDDHHMM>-ask`, runs `scripts/advisor_variants.py` (the model's
  call, the advisor's `deep_model` on argv), and a second, step `<name>-<YYMMDDHHMM>`, `after` it, runs
  `variant_replay.py run` with the brief and batch named by path (`core.advisorfiles`, the advisor's
  own names). The two are queued whole or not at all (`studychain.queue_rows`), and a failed call holds the
  replay, which the next request cancels rather than counting it live. One live batch per automation
  (and one stamp a minute); Declare and the held-out test are `backtest variants
  declare|holdout` by name, batch and variant. `library_queue` (`libraryqueue.py`, #1729) is the
  library screen of one scout batch, by its stamp: one `script` row per candidate, study `library`, step
  `<stamp>-<candidate id>`, running `library_screen.py screen`, which finds the window, plans and
  replays when the queue reaches it. It reads the batch only to name the candidates and asks no module
  on the request path; a candidate whose row is already live is skipped by the queue's own refusal,
  and one already screened finishes at once, so queuing a batch again retries only those with no result. It
  saves no automation and writes no config. `library_results` and `library_declare` (#1733) ask
  the backtest's own `library results|declare` by subprocess, a result's name and a point checked by
  shape first; the backtest decides whether a point may be declared, and the drafted row is written
  into the register with the scout's mechanism. A run may also wait `after` an addition to the full set
  (`fullset/add-...` only); it then queues without `possible` and without a source, the driver
  choosing by coverage once the data is in. `fullset_plan` and `fullset_add` (`fullsetadd.py`) add an
  underlying to the full set: the backtest script's `add SYM --dry-run` sizes it, `add` refuses
  unless `backtestgate.backtest_feature` is available and over `CAP_SESSIONS` (300) sessions, then
  the script records it and writes its request files, and its `ADD_CHAIN` (read with its
  placeholders filled, `studychain.read_chain(script, name, subs)`) is queued whole in study
  `fullset` at `PRIORITY` 11, with the named automation's run after its last row. The queue's
  `fetch-sessions` takes the `added` store tag with an added underlying's symbol only. The
  `fullset-refresh` job (`fullsetrefresh.py`) queues the set's chain again each trading morning
  through the last finished session, in study `fullset-refresh` at `PRIORITY` 10, never while a
  `fullset` row is at work; its finished rows are quiet (`researchqueue.QUIET_STUDIES`), and its `done` rows older than
  `RETAIN_DAYS` (14) are pruned each run, keeping each name's newest `done` row
  (`researchqueue.prune_done`). The bridge's `features` op
  (`capabilities.py`) is the console's only answer to "what is on": `capabilities`, `modules`
  (switch plus capabilities), `services`, `features` (`backtest` and `backtest_results` fail closed:
  new vendor work, and showing the vendor's results until the purge date) and `live`, each module's live master
  switch read as `liveops` reads it. An unreadable switch is omitted, never `false`, so the console
  fails open.
- **Choosing the live arm (`livearm.py`) is the one exception to the guarded pointers, for `/live/arm`
  alone.** `configedit.GUARDED` refuses `/live/arm` in both directions in the general save, and still
  does. `configcli`'s `set_live_arm` (and the read-only `live_arm_options`) is its own door: the typed
  phrase `CHANGE ARM`, checked here; an arm that is in the machine's registry, is not a follower or a
  twin and has a plain paper twin (`shadow_of`), since live is read per arm and an arm with no twin is
  measured against nothing; only when the module's own `live_loop --status` says flat and settled (not
  armed today, no position, no working order, settled, nothing overdue, held or orphaned, no entry
  sent and unreconciled, ledger readable; a status it cannot read refuses, and so does a config that
  changed while it was read); journaled first through `core.live.record_event` as
  `live_arm_change_attempted`, a journal that cannot be written stopping it, then `live_arm_changed`
  only once the write landed (`live_arm_change_failed` when it did not); and only that key changes (the new text must parse to the
  old document with that one value moved, or nothing is written). It takes effect at the next arming and
  arms nothing. MEIC's main login only: another login's arm sits under the guarded `/live_accounts`,
  and the ladder's status does not say whether it holds lots. `tests/test_livearm.py` shows each refusal
  leaves the file byte-identical, and the only-that-key check was shown to fire. Widening it (another
  module, login or pointer) is a reviewed change, never a flag.
- **Onboarding (`connect`/`account`) is the other live-config action.** `orchestrator/connect.py` and
  `accounts.py` run the module's *own* hidden-input credential tool (the orchestrator never sees
  `client_secret`/`refresh_token`) and **select the live account**, writing `ACCOUNT_NUMBER` to the
  module's keyring via `cherrypick.core.auth.CredentialStore` (service from `keyring_service`). It
  never places/cancels/closes/adjusts an order, flips `enable_live_trading`, runs a live engine, or
  edits a module's code or config. Account writes are human-confirmed; only the keyring write sees the
  full number. **`account --set` and `--clear` refuse, in `accounts.py`, so every caller gets it
  (console onboarding and `connect` too), while a live loop the designation reaches is armed today or
  holds a position or working order.** No override. A module's own designation is judged by that
  module's `live_loop --status`; a login's by `--status --login`; the suite-wide one by every live
  module that inherits it (one with no designation of its own). "Armed" is the arm record or the
  status's own armed field, and "holds" is its open positions (the ladder's `open_lots`) and working
  orders, an unresolved broker submission or an orphaned order. MEIC's main account manages its book
  unarmed, so armed alone is not the test. A status that cannot be read, or that does not say what the
  book holds, refuses: unknown is not flat. The one exception is a retired module (switched off in the
  suite config and its own live switch known off): armed or holding still refuses, but a status of its
  that cannot be read or does not say is a `warnings` entry on the result. A module with no keyring
  service counts as inheriting. flies' older arm-record location is not read here; its status's
  `armed_for` covers it. The refusal names the module and the reason, the account masked, and
  `account` exits 1 on any `ok: false` it prints.
- **A resident job's liveness is PUBLISHED by the job, never inferred from its log.** `silence_file`
  is a heartbeat the job writes each tick (`cfgmod.resident_heartbeat_path` → `state/<name>.heartbeat`,
  convention owned by `cherrypick.core.home.heartbeat_path`). **Never point a `silence_file` at a log**
  (a quiet loop looks silent and gets restarted over and over). A job with no heartbeat degrades
  **safely**: `_resident_silent` returns False, it is not silence-supervised, and the watchdog reports
  the gap — restarting on "I can't tell" is the failure being fixed.
- **A WINDOWED resident that exits 0 is believed, not restarted.** `module_stopped` marks it idle until
  its window reopens (cleared in the `not want` branch). Scoped three ways: **windowed only** (the
  console has no window, so its clean exit still takes the backoff ladder); **settled only** (an exit
  0 immediately after start is `_EXIT_TOO_SOON` and takes the ladder); **a dead adopted orphan is a
  failure** (`_EXIT_UNKNOWN`). A module that exits 0 wrongly stays down for its window, so
  `watchdog._check_resident_health` reporting it is not optional.
- **Ambiguity is reported, never remediated — restart is the most expensive remedy.** An unjudgeable
  child is left running. `watchdog._check_resident_health` (mirrored in `doctor`) reports restart
  **churn** (`starts_in_window`, because a clean-exit storm resets `consecutive_failures`), a module
  that **stopped itself** mid-window, and a resident **publishing no heartbeat** — states no
  paper-freshness check can see, since a restart loop keeps the DB fresh.
- **Port reclaim.** A resident job declaring a `port` (today only `console`, from
  `cfgmod.console_serve_port()`) may, after `_PORT_RECLAIM_AFTER_FAILURES` (8) consecutive failed
  spawns, ask the OS who holds the port and, if that PID is alive and not one the supervisor knows
  (`_known_pids`: live handles plus every `running_pid`), kill its tree and reset the ladder. Gated on
  the failure count so it never fires on a normal restart race or a brief dev server. Opt out with
  `console.reclaim_stuck_port: false`.
- **Streamer supervision is its own job, never a faster watchdog.** `streamer-health`
  (`watchdog.run_streamer_health`, 60s, 09:00–16:00 ET trading days) exists because a producer dead
  at the open loses the opening range for good (and a restart still needs a 240s settle). Tighter watching means a tighter cadence on THIS job,
  never a faster full tick. It **reuses** `_check_streamer_health` (never a copy), writes **no
  heartbeat** (the full tick owns that), and stops at the door on a non-trading day. `run_preopen`
  stays a deprecated alias.
- **The watchdog's only trading-adjacent action is benign remediation**, gated on `auto_restart`; it
  never places, cancels or closes an order:
  - restart the **streamer** (top-level `streamer` block, gated on `streamer.session_start`, default 09:15 ET,
    which moves this check alone) on death, on *silence*, and
    on a base window **serving a chain dated before the session** (`stale_chains`) — fresh ages can
    hide an expired chain;
  - restart a dead managed **service** (top-level `services`: daemons `install` starts and `uninstall`
    stops, via `status_argv`/`start_argv`, single-instance guarded, located by `path`/`repo`);
  - recycle (stop, then start — a plain start loses to the wedged pid's lock) a service that says
    `stalled: true` in its status payload. A service publishing no stall signal is left alone:
    running means healthy;
  - recycle on **stale config** (`servicecfg.py`): `install` stamps a hash of each service's effective
    config (its config file plus its `services[]` entry); a moved hash recycles, stamping only a
    successful restart, *adopting* a service with no prior stamp. For the streamer, only from its
    healthy branch and never inside `settling`; producers stamp under their finding label;
  - recycle a producer whose **subscription grew** (the union of stream requests, read through
    `cherrypick.core.streamrequests` like the streamer itself): **growth only**, never a hash, since a
    shrink is harmless. A new symbol recycles on sight; a **hint-only widening waits out
    `servicecfg.HINT_RECYCLE_COOLDOWN_S`** from the last launch (a decaying hint would otherwise restart the
    producer every few minutes), and the reason says it is holding off.
- **Every spawned process is headless.** Daemons and services start through the detached no-window
  launcher (`watchdog._start_streamer`: `pythonw` + `DETACHED|NO_WINDOW|NEW_GROUP`); every other
  `subprocess.run`/`Popen` passes `creationflags=CREATE_NO_WINDOW` (`orchestrator/util.py`, 0
  off-Windows). `-WindowStyle Hidden` alone is not enough. Enforced by `tests/test_headless.py`; its one
  exemption is `connect.py`, whose credential entry is interactive by design.
- **Opt-in AI/dev tooling is local-only and off every runtime path.** `graphify`/`agentmemory`
  artifacts (`graphify-out/`, `.claude/`) are gitignored; the one tracked exception is
  `.claude/commands/`. Slash commands are never a runtime dependency.

## Guardrails beyond the root file

- **Scratch work lives in a gitignored `.tmp/`** (or the job temp dir) and is deleted when finished.
  Layout: `src/`, `tests/`, `docs/`, `config/` — nothing in the repo root.
- **Credentials in the OS keyring only** — broker tokens in the modules, notification secrets here
  (Slack/Discord webhook URLs; Telegram stores a bot token and a chat ID — two entries, never a
  `telegram_webhook` URL, and `notify.secrets.PUSH_CHANNELS` is the tuple every push-channel
  enumeration reads);
  never files, env vars or logs.
- **Paper mode never calls `execute_trade`** (even a dry-run performs a real margin check). The one
  scheduled dry run is `meic-live-smoke`, the opt-in broker smoke above, which is not paper; module
  live-order tools are gated behind `enable_live_trading: true`. Earnings is **defined-risk only**.
- **Correlation risk is only PARTLY guarded.** `tests/test_symbol_correlation_lint.py` refuses two
  vehicles on the SAME index (SPX + XSP), reading `state/stream_requests/`, except a pair one module
  holds on purpose (`DELIBERATE_PAIRS`, each with its reason in the test: weeklyput's SPX + SPY, item
  57's group as judged, and automations' SPX + SPY, the SPY form being what the IRA can trade).
  Cross-index correlation (~0.9 SPY/QQQ; pmcc's leveraged ETFs) and earnings' same-sector names are
  reported, not failed — the latter stay a hand-kept `correlation_block_list`. Do not read the lint
  as covering more.
- MEIC's full entry-gate catalogue is `../meic/GATES.md`.

## Gotchas

- **The launcher is `run.py`, not `cherrypick.py`** — a root `cherrypick.py` would shadow the
  namespace package. Scheduled tasks invoke `run.py`; renaming it breaks them until `install` re-runs.
- **Everything runtime lives under `~/.cherrypick`** (relocatable with `$CHERRYPICK_HOME`), resolved
  by `cherrypick.core.home`: `config.json`, `state/`, `logs/`. `ROOT` is only the source anchor for
  relative module paths. `load_config` falls back to a legacy in-repo `config.json` until migrated. The
  notifier computes the logs home independently, staying free of a config import.
- **One anchor task; everything else is the supervisor.** The OS scheduler holds exactly one entry
  (`cherrypick-supervisor`, every 2 min → `ensure-supervisor`). `orchestrator/tasks.py` (`schtasks`,
  tagged crontab on POSIX) manages that anchor, deletes legacy tasks (`legacy_task_names`), and is the
  dual-read fallback. Cadence questions are config + `jobspec.py` questions — never a new scheduled
  task. The cron backend's execution on a real POSIX host is still unvalidated.

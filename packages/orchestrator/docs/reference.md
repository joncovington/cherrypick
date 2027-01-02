# cherrypick-orchestrator: architecture

**src-layout PEP 420 namespace.** `src/cherrypick/` has no root `__init__.py`, so it composes with
`cherrypick.core` under one namespace. `run.py` puts `src/` on `sys.path` and calls `cherrypick.cli:main`.
`cherrypick.core` is an installed editable dependency; there is no `sys.path` bootstrap for it and none
may be reintroduced — `doctor` fails loudly (`cherrypick.core: not installed`).

**Write side — the supervisor.** The daemon (`orchestrator/supervisor.py`), kept alive by the one OS
anchor task `cherrypick-supervisor` → `ensure-supervisor`, derives every job from config
(`orchestrator/jobspec.py`: pure ET/DST-correct schedule math, per-job windows/catchup, tested with
fake clocks) and spawns short-lived headless ticks, recording per-job state in
`state/supervisor-jobs.json` and its heartbeat in `state/supervisor.last.json` (atomic writes). It is
stdlib + local files only — no broker, network or AI.

**A pass, about once a second, redoes only what changed.** The job table is built again when the suite
config, an enabled module's own config or an arm record changes, and on each new minute (an arm's cutoff
falls on one); anything else read from disk, such as a ledger that now holds a trade, may show up to a
minute late. A table in which a job failed to derive is never kept. The registry is written as soon as
anything in it changes, else every 30 seconds (`REGISTRY_REFRESH_SECONDS`), so an old `written_at` within
that is normal; the heartbeat keeps its own 5 seconds. Run and restart requests are found by one listing
of the state folder each pass. A new input to `derive_jobs` that must act within a second belongs in
`Supervisor._table_key` (`test_supervisor_quiet_pass.py`; each guard was shown to fail).

**A daily job that runs several times is one job with `JobSpec.times_et`** (`manage-eval`,
`report-screener-measure`, `report-income-refresh`, `report-skate-quotes`, `universe-measure`, and `market-files` and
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
resumes, `--fresh` does not). That retry comes after the last step, so an independent step whose data is
gone by then is also tried again between later steps, every 20 minutes until its time in
`RETRY_IN_RUN_BEFORE` (`market-files`, 20:15: the SPX risk reversal). When a step succeeds on either
retry, the steps that read it (`STEP_READS`) run again even if they were `ok`, and then their readers;
one still owed is saved as `not_run`, so a killed run does not lose it. A new member that reads an
earlier step's output needs its entry there. Results: `state/pipeline.<name>.json` (status, exit code, seconds, stderr
tail), the compact form in the registry row's `steps` (`supervisor._record_exit`), a `last_error` whose
last line is `pipeline <name>: step <id> failed (exit N)`, and the `jobs.failed` finding, which names
the step (`watchdog._failed_pipeline_step`). `market-files` and `technicals-earnings-calendar` run twice
a day: their evening and first-pass times join the pipeline, the morning retry and the late pass stay
jobs of their own. Which member is independent is a judgement made in `PIPELINES`; changing it, or a
member's place, changes what a failure leaves unrun. The pipeline waits in its own process for a later
step's time, so it is a long-lived child (the evening one ends after the 20:15 revisions fetch).

**Exit codes are read only from the ids in `jobspec.EXIT_CODES_READ`** (`core.exitcodes` holds the
numbers and their words; the table of what each does is in
[operations.md](../../../docs/operations.md#what-an-exit-code-says)). `Supervisor._record_exit` also serves
residents and live loops, whose 2 and 3 mean other things, so an id joins only with the change that makes its
script exit with the codes, and only if it is a fixed-time job or step with a catch-up window: that window
is what ends a wait (`jobspec.may_try_again`, which also keeps a wait inside its own day). The supervisor
settles 81, 69 and 75 in `_record_read_exit` and lets the rest fall through to the failure rules; the
pipeline decides in `_try_again` and answers with `_exit_code`. The registry row carries the word as
`last_exit_class` after a nonzero exit and a pipeline step as `class`; read the word, never the number. `datagaps.record`
writes `state/data-gaps.json` from both processes, under a lock file. 78 from a step does not hold the
pipeline.

**A job fed only by the vendor follows `market_report.collector`** (`cherrypick.core.vendor`, the
switch every vendor reader shares): the collector itself, the two greeks runs over the vendor's list
rows, and `technicals-screeners`. With it off they are disabled with that reason rather
than left to no-op every night. A job that only *partly* reads a vendor file keeps running and drops
that part itself: `technicals-stage-lists` (its score against the vendor's watchlists),
`technicals-securities` (the comparison with the vendor's list) and `report-screener-measure`,
which quotes the vendor's list rows only while the collector is on and the earnings spreads always.

**A child's stderr goes to `logs/jobs/<job-id>.stderr.log`** (a file, never a pipe: a child that
outlives a supervisor restart keeps writing), and its stdout too when the job sets `keep_stdout`
(otherwise stdout is discarded). On a failed exit the supervisor masks the run's last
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
- **Auth holds** (`orchestrator/authhold.py`): a job that exits 78 (`core.auth.EXIT_AUTH_DEAD`, the
  broker refused its login), or a streamer whose `--status` reads `auth_dead`, is held with
  `reason: "auth"` and its `login` instead of restarted. The first hold for a login sends one
  CRITICAL notice (`auth.<login>`) naming `python -m cherrypick.core.auth setup --login <login>`;
  `doctor` shows one FAIL per login. `restart <name>` releases an auth hold (a `stop` hold still
  needs `start`); a login still refused is held and announced again on the next exit. The `--live`
  ticks never exit 78: they keep their cadence so open positions stay managed.
- **Pre-open login check and rotation** (`orchestrator/authops.py`): `preopen-check` runs
  `core.auth check` per login and reports under the hold's key, `auth.<login>`. `auth-rotate` runs
  `core.auth rotate` with the terminal inherited, so no value reaches this process, and on a saved,
  verified pair restarts the login's enabled residents (`authhold.login_of`) and streamer
  (`login_of_streamer`), never an interval or daily job, skipping a non-auth hold and naming, not
  restarting, an arm record's companion.
- **Duplicates**: the watchdog reads the OS process list and reports two instances of one job's
  command line (WARN; CRITICAL for a `--live` argv). A launcher and its child are one instance.
  `doctor` (`orchestrator/procscan.py`, not under `--fast`) adds two copies of a streamer (FAIL) and
  any job or streamer process nothing accounts for (WARN): accounted is a registry PID with the same
  creation time, a streamer's `--status` PID, the supervisor, doctor itself, or a descendant of one.
  Command lines it cannot read are a WARN, never OK.
- **A streamer that cannot connect** raises `<label>.reconnects` (WARN) once its `--status`
  `consecutive_failures` reaches `streamer.reconnect_alert_failures` (default 5); the text says when
  the broker is serving an error page.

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
- **On Linux the same command makes a systemd user service** (`systemdservice.py`). `servicemode` is the one
  answer to "is this machine in service mode", for the anchor, `install`, `uninstall`, `doctor` and
  `upgrade`. The unit sets `KillMode=process`, so stopping the supervisor never ends its jobs; without it
  systemd would end a live tick with every supervisor restart. The supervisor tells systemd it is alive
  after each pass (`Notify`), and 300 s of silence restarts it. Lingering (`loginctl enable-linger`) is
  required, and `doctor` warns without it. `uninstall` turns the boot start off and `install` turns it on.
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

**Broker status** (`orchestrator/brokerstatus.py`, job `broker-status`). A dead login, a dropped network
and a broker outage look alike from here, so when one is suspected this job asks that broker's public
status page. `broker_status.brokers` lists the brokers; core holds the known pages and the one reader
(`core.broker.statuspage`). Suspected means a live ledger's `live_broker_health.json` is failing with an
error under 30 minutes old (its `broker` says whose, tastytrade when unset), or, for tastytrade, the
watchdog's state holds a streamer alert (`streamer`, `streamer.reconnects`, or a named login's).
Otherwise it makes no request. It notifies when a page reports a problem, when it changes and when it
clears, and leaves `state/broker_status.json`. The watchdog's tick stays off the network:
`_add_broker_status` adds that file's reading, if under 30 minutes old, to its streamer and
`live_broker` alerts. A page that cannot be read changes nothing and is never "all clear". Nothing
restarts, holds, arms or trades on it.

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
order, or a live book it cannot read refuses and no flag overrides it. A standing arm (ladder or earnings, `live.arm_persists`) refuses only inside its trading window, a trading day from 08:00 ET to its disarm time plus grace; outside it the record survives the upgrade and is kept. A further account's arm (`<module>.<login>`) is judged the same way. A per-day arm refuses at any hour. `--force-window` waives the
quiet window (derived from the job table by `quiet_window`, never written down) and nothing else.
Everything outside goes through `Ports`, so the tests run the flow on fakes. A ZIP install unzips into
a NEW sibling folder, never over the old; a rollback restores the pre-upgrade backup because ledgers
migrate forward and old code must not read new data. Data migrations live in `orchestrator/migrations/`
(its docstring: prefer a compatibility shim or a doctor warning to a migration) and must match the
release manifest (`release/manifest.json`, read by the release workflow and by `upgrade`). The step
list and flags are in [docs/orchestrator-cli.md](../../../docs/orchestrator-cli.md) and
[docs/guide/upgrading.md](../../../docs/guide/upgrading.md).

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
- The advisor schedules nothing. Its settings (`cfgmod.advisor_settings`) are two model names,
  `advisor.deep_model`, the model a batch of variants asks (`variantqueue.py`), and
  `advisor.scout_model`, the scout's (`scripts/advisor_scout.py`), which falls back to `deep_model`
  when unset, and the scout's `advisor.structures`: per strategy, the Builder settings and size each
  structure a signal published on shares becomes is built with (None when unset or not an object).
  The paper-experiment loop's other `advisor.*` keys are ignored where an older config carries them.
- The review's script is a job like any other — spawned, never imported, never on the watchdog tick.

**The trade notifier's sources.** `trade_notifier.run` reads each enabled module's paper ledger
(`paper.notify_trades`) and, separately, its live ledger (`live.notify_trades` with `live_db`), under
the state key `<name>:live`, every live event through `_LiveNotifier` (LIVE title and body, the desktop
toast). A live ledger runs its schema's paper adapter unless `_LIVE_SCHEMAS` names one that adds to it:
the ladder's reads the live journal as well (`alert`, `split` and `positions` rows and the breaker and
invalid-limits `blocked` rows, filtered in SQL), each row once by id, seeded on first sight and for a
state written before the alarms existed. Each further real ladder account (`live_accounts.<login>`) is
read the same way from its own ledger, under `<name>.<login>:live`, titled `LIVE (<login>)`. Once announced
it stays while its ledger exists, so the last sale of an account that is off is not missed. MEIC's further
accounts have no such notices. `live-fill-alerts` announces the orders themselves.

**`live-fill-alerts` is one resident process** (`livefills.keep_reading`). It returns only when its window
closes or it is switched off, because the supervisor takes a clean exit inside the window as done for the
day. A failed pass is tried again, five in a row end the process so the supervisor's backoff applies, and a
change to its own code on disk makes it ask for a restart (`request_restart`) while it carries on.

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

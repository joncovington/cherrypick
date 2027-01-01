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

Config: copy `config.example.json` → `config.json` (machine-local). Module paths resolve relative to
the orchestrator checkout, or to `$CHERRYPICK_HOME` when set. Document a new key in `config.example.json`.

## Architecture

The architecture (the namespace layout, the supervisor and its jobs, the data pipelines, child logs, stops and restarts, holds, duplicates and retired jobs) is in [docs/reference.md](docs/reference.md). Read it before changing the supervisor; the invariants above outrank it.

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
  routes through it. No arm route clears the flag (`core.live.arm` refuses while it is up), and `set_halt`
  is the only code that deletes it: `tests/test_halt_flag_deletion.py` scans every package for another.
  It never writes `enable_live_trading`, a module's config or code, or an order.
  **The halt stops new live risk only**: every live loop refuses new entries (and bwb
  add-ons) while it is up, and still confirms fills, manages working orders, stops and closes, and
  settles. Stopping the whole tick would leave open positions unmanaged.
  The broker-touching live-ops view was deliberately never ported to the console; `reconcile` answers
  that half.
- **Paper ↔ live isolation.** The orchestrator never places, cancels or sizes an order and never
  flips `enable_live_trading`. It does run a module's OWN live loop as the `<module>-live` job (and
  the companions its arm record names) only while a human's per-day arm record is valid
  (`core.live`, `jobspec`), or, for a module in `ARM_PERSISTS` (earnings, ladder), while its arm record is
  stamped `persists`: then the job runs every trading day from 08:00 to the disarm cutoff until a
  person disarms. The module decides whether its record stands; the watchdog ends a standing arm
  whose module is switched off, or whose further account (`<module>.<login>`) has no live job left (off and
  flat, or no longer listed; never on a config it cannot read), never removes one for its date or the hour, and halts only on its
  tick stuck 5 minutes past the cutoff. A module's paper pair (`cfgmod.paper_pairs`, MEIC's or the ladder's
  `alpaca.paper`) runs as `<module>-live.<account name>` on trading days from the open (the ladder's from
  08:00, `PAIR_WINDOW_START`) to the cutoff with no arm record,
  because its orders are simulated: the job carries no `live` tag, no watchdog `live_*` check, no
  companion and no fee reconcile, and `cfgmod.live_accounts` never lists it. A real account's
  loop runs unarmed only under `MANAGES_WHILE_DISARMED` (meic, earnings): that job
  also runs unarmed on trading days from the open to the disarm cutoff, because its tick manages
  what the book holds and refuses only new entries without the arm; with a flat book it ends
  without a broker call. The watchdog watches it for freshness while the book holds positions, and
  `live_unmanaged` is CRITICAL when positions are held and a live gate (the master switch) is
  unmet; a status with `manage_blockers` (earnings) is judged on those alone, because its other gates
  stop entries only. A status with `holds_overnight` is never `live_settle_overdue`: a condor open past
  the close is its normal state, and `live_overdue` is one open past its expiration. Its live safeguards are read-only at the broker (`live-positions`,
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
  (`automationedit.today`) is the Builder's "Would it enter now?", and `automation_payoff`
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
  and one already screened finishes at once, so queuing a batch again retries only those with no result.
  With `candidate` it queues one adapted copy instead (`c4a1`, written by the screen script's `adapt`),
  step `<stamp>-c4a1`, and refuses any other id. It saves no automation and writes no config. The review
  and the requeue below read scout candidates' own steps only (`CANDIDATE_STEP`), never a copy's. `library_uncovered` (`run.py library-uncovered`) lists each
  candidate whose newest row failed with the screen's coverage refusal (`NOT_COVERED_WORDS`, held to the
  script by test) and no later run resolved or retries, as the script's `coverage` verb reads it now:
  each uncovered need with its fixes, and a full-set addition with `fullset_plan`'s estimate. It queues
  no fetch. The `library-requeue` job (`run.py library-requeue`, hourly, on with the queue) retries the
  failed row of each one now covered (`researchqueue.retry`), and never a row that failed for another
  reason. `library_rescreen` (`run.py library-rescreen`, run by hand, a dry run unless `--apply`) queues
  one `screen --rescreen` row, step `<stamp>-<id>w`, for each library result that has no re-screen and
  that the script's `rescreens` verb reads as eligible (no point of it had enough trades to be read, and
  the stores now hold a longer window); the script decides, and refuses again when the row runs. The `research-auto-queue` job (`run.py queue-auto`, every 5 minutes, on with the queue;
  `studyautoqueue.py`) queues the chain of each declared study whose script is committed. `library_results` and `library_declare` (#1733) ask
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
  module that inherits it (one with no designation of its own, and every `SHARED_ACCOUNT_MODULES` one
  whatever old number its service holds; read an account with `accounts.designated_number`, which
  knows the rule). "Armed" is the arm record or the
  status's own armed field, and "holds" is its open positions (the ladder's `open_lots`) and working
  orders, an unresolved broker submission or an orphaned order. MEIC's main account and earnings manage their books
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
  heartbeat** (the full tick owns that), and stops at the door on a non-trading day.
- **The watchdog's only trading-adjacent action is benign remediation**, gated on `auto_restart`; it
  never places, cancels or closes an order:
  - restart the **streamer** (top-level `streamer` block, gated on `streamer.session_start`, default 09:15 ET,
    which moves this check alone) on death, on *silence*, and
    on a base window **serving a chain dated before the session** (`stale_chains`) — fresh ages can
    hide an expired chain; and, for main's `streamer.overnight_symbols` only, in extended hours
    (`timeutil.in_extended_hours`) on the full tick: start it when down, restart it when every listed
    symbol's quote is silent past `overnight_stale_seconds`, judging no session signal;
  - restart a dead managed **service** (top-level `services`: daemons `install` starts and `uninstall`
    stops, via `status_argv`/`start_argv`, single-instance guarded, located by `path`/`repo`). A daemon's
    status is asked twice (`_read_daemon_status`) before it is called unknown, and the finding says why;
    an unknown status restarts nothing;
  - recycle (stop, then start — a plain start loses to the wedged pid's lock) a service that says
    `stalled: true` in its status payload. A service publishing no stall signal is left alone:
    running means healthy;
  - recycle on **stale config** (`servicecfg.py`): every start, the watchdog's own included
    (`_start_and_stamp`), stamps its time and a hash of the service's effective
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
  Layout: `src/`, `tests/`, `docs/`, `tools/` — nothing else in the repo root but `run.py`, `config.example.json` and the project files.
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

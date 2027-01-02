# Configuration & storage

Where settings live, how paths resolve, and what each part of the suite reads and writes.

## The managed home

All runtime state lives under one per-user home, resolved by `cherrypick.core.home` and relocatable
wholesale with **`$CHERRYPICK_HOME`**. Nothing runtime lands in a source checkout.

```
~/.cherrypick/
  config.json                     # orchestrator config (modules, jobs, notify, capabilities, …)
  config/meic.json                # MEIC engine config (home-first; else in-repo config.json)
  config/meic.risk.json           # MEIC's arm registry (else $MEIC_RISK_CONFIG / the shipped example)
  config/earnings.json            # Earnings engine config
  config/flies.json               # Flies engine config
  config/bwb.json                 # BWB engine config
  config/calendars.json           # Calendars engine config (retired)
  config/pmcc.json                # PMCC engine config (retired)
  config/curve.json               # Curve engine config (retired)
  config/contango.json            # Contango engine config (retired)
  config/weeklyput.json           # Weeklyput engine config (experimental)
  config/automations.json            # Automations arms, symbols and loop knobs (experimental)
  config/ladder.json              # Ladder funds, lot size, caps and arms (experimental)
  config/manage.json              # manage's ruleset and portfolio bands
  config/backtest.json            # backtest store and runs (the vendor key lives in the keyring)
  config/gex.json                 # GEX engine config
  config/streamer.json            # standalone streamer config
  config/console.json             # console UI config
  data/marketdata/stream_cache.db # the canonical shared DXLink stream cache (quotes/greeks/OI) —
                                  #   written ONLY by the standalone streamer, read by every module
  data/marketdata/<login>/stream_cache.db  # a further login's own producer (`streamer.instances`),
                                  #   written only by it; manage reads that login's accounts from it
  config/streamer.<login>.json    # that producer's config (optional; else main's tuning, no symbols)
  data/meic/paper_trades.db       # MEIC paper ledger (ic_trades)   ← orchestrator reads this
  data/meic/meic_trades.db        # MEIC live ledger (read only by `report --live`)
  data/earnings/paper_trades.db   # Earnings paper ledger (trades)  ← orchestrator reads this
  data/earnings/earnings_trades.db# Earnings' orders from before v0.12.0 (nothing writes it)
  data/earnings/live_trades.db    # Earnings live-path ledger (dry runs and the arm's journal; sends no order yet)
  data/earnings/{earnings,options,stocks}/  # the optional Dolt clones (the `dolt` capability)
  data/flies/paper_trades.db      # Flies paper ledger (fly_positions / fly_books)
  data/flies/live_trades.db       # Flies live ledger (the live pilot writes here; armed per day)
  data/bwb/paper_trades.db        # BWB paper ledger (bwb_positions)
  data/bwb/live_trades.db         # BWB live ledger (same schema as its paper file; armed per day; never read by a paper surface)
  data/calendars/paper_trades.db  # Calendars paper ledger (dc_positions / dc_legs / dc_marks)
  data/pmcc/paper_trades.db       # PMCC paper ledger (pmcc_positions / pmcc_legs / pmcc_marks)
  data/curve/paper_trades.db      # Curve paper ledger (curve_positions)
  data/contango/paper_trades.db   # Contango paper ledger (contango_positions / contango_sessions)
  data/weeklyput/paper_trades.db  # Weeklyput paper ledger (weeklyput_positions / weeklyput_entries)
  data/automations/paper_trades.db   # Automations paper ledger (automations_positions / automations_legs / automations_entries)
  data/automations/replay/           # Automations replay record: one JSON line per decision tick, with its snapshot
  data/ladder/paper_trades.db     # Ladder paper ledger (ladder_positions: one row per lot)
  data/ladder/live_trades.db      # Ladder live ledger (the live path writes here; dry-run until `live.dry_run` is false)
  data/excursions/store.db        # MEIC condors priced along their quote path (the performance tab's MAE/MFE card)
  data/attribution/store.db       # MEIC condors split into theta, vega, delta, gamma and a residual (the arm page's attribution)
  data/manage/                    # eval-<day>.json evaluations of the real account; entry-plans.json, each hand order's exit plan, and whether it was made at entry; exit-orders.json, what was done with each closing order on a hand trade
  data/backtest/                  # the licensed vendor store (the backup skips it) and its results (backed up); both purgeable
  data/console/                   # the console's own store
  data/gex/gex_history.db         # GEX spot trail + regime history + the suite-level market-regime
                                  #   series (market_regime_history / daily_closes; read via
                                  #   cherrypick.core.regime — see packages/gex/CLAUDE.md)
  data/technicals/eod.db          # technicals' end-of-day store (bars, splits, dividends, IV)
  data/fundamentals/              # packages/fundamentals' store; valuation/<session>.json is the fair-value file the Screeners tab reads
  data/market-files/              # fetched public files: the event calendar, Treasury CSVs, OCC volume, VIX-curve bars
  data/market-report/             # the market report's universe, liquidity verdicts, dollar volume and screener inputs
  data/marketregime/              # the market-regime classification, one record a session
  data/time-spreads/              # <day>.json, the time-spread scanner's daily reading (manage reads it)
  data/research/                  # scratch stores the research-queue studies build (item<N>/ folders; purgeable)
  data/live/                      # the live-account alerts' order-event inbox (account-alerts, live-fill-alerts)
  data/outbound/                  # a record of every message posted to a push channel, kept as long as a post can be questioned
  data/overview/                  # morning-<day>.json fact packs + renders + notes
  data/external/                  # <id>.json reports your own scripts write (docs/guide/external-reports.md); the console reads them
  state/external_posts.json       # the last as_of each external report posted to Discord, so one is posted once
  state/pipeline.<name>.json      # the last run of an ordered data run (`morning-data`, `evening-data`): each step's status, exit code, seconds and, for a failure, its stderr tail
  state/data-gaps.json           # data whose time to be fetched is over: one row per job, part and day, kept for good
  data/advisor/variants/          # the advisor's variant briefs and batches (write-once)
  logs/                           # suite logs
  data/review/                    # eod-<day>.json fact sets + renders + notes
  logs/meic/  logs/earnings/  logs/flies/  logs/gex/  logs/streamer/   # per-module logs + EOD reports
  logs/archive/<YYYY-MM>/         # monthly zipped reports + rotated logs (one zip per scope)
  state/                          # watchdog state + heartbeats + halt-live.flag (when set)
  state/stream_requests/          # per-module streamer subscription requests (each module writes its own)
  state/config-backups/           # the previous version of a config, kept before every write
```

## Config model

One config file per package, all machine-local and gitignored (only the `config.example.json`
templates, and manage's `rules.default.json`, are tracked). The orchestrator's is the only one that
describes other packages; the rest
configure their own engine and nothing else:

| Config | Owned by | Sets |
|---|---|---|
| `~/.cherrypick/config.json` | Orchestrator | `capabilities` (`claude`, `dolt` — see below); which modules are enabled + their `path` and `live_db`; the per-module `paper` block (`paper_db`, `trade_schema`, tick argv and cadence, entry/exit times) and `calibration`; the top-level `streamer` (the standalone producer), `services` (background daemons like the gex recorder) and `console`; `watchdog`, `eval_activity`, `trade_notify`, `status_digest`, `flies_payoff_post`, `notify`; `review`, `morning` (the overview), `technicals`, `market_report`; `data_epoch`, `log_archive`, `backup`, `config_backup`; `advisor`, `reconcile`; timezone. |
| `~/.cherrypick/config/meic.json` | MEIC | `symbols`, delta/VIX bands, wing widths, credit floors, entry/exit windows, stop policy, regime thresholds, cash-settled set, deploy-limit pct, and the `live` block for the live loop (armed per day via `/live-meic-start`; `live.symbol`, `live.arm`, its caps and breakers). |
| `~/.cherrypick/config/meic.risk.json` | MEIC | The arm registry (`active_profile`, `profiles`). Read from `$MEIC_RISK_CONFIG` if set, else this file, else the shipped control-only `packages/meic/config.risk.example.json`; a machine's arms are its own configuration, never the repo's. |
| `~/.cherrypick/config/earnings.json` | Earnings | `available_capital_paper_mode`, position caps, entry/close windows, correlation block list, liquidity gates, per-strategy tuning, named profiles, and the `live` block for the live path (ships off, in dry-run, with its limits unset; it sends no order yet). |
| `~/.cherrypick/config/flies.json` | Flies | `symbols`, wing/increment scaling, entry gates and floors, the experiment `arms`, and the `live` block for the narrow live pilot (armed per day via `/live-flies-start`, one arm / one symbol, sized by the `live.max_open_margin_dollars` cap, self-disarming at `live.disarm_time`). |
| `~/.cherrypick/config/bwb.json` | BWB | The ladder's structure and strikes, the books and their add-on triggers, the opt-in call-wall book, and the `live` block for the narrow live path (armed per day via `/live-bwb-start`). |
| `~/.cherrypick/config/calendars.json` | Calendars | Symbols (`SPY`), OCC roots, settlement style per symbol, the declared ex-dividend calendar, books. Retired; the module is off in the orchestrator config by default. |
| `~/.cherrypick/config/pmcc.json` | PMCC | Symbols, the long/short delta and DTE windows, the declared ex-dividend spans, books. Retired; off by default. |
| `~/.cherrypick/config/curve.json` | Curve | The VXX spread construction, the VIX/VIX3M regime thresholds, books. Retired; off by default. |
| `~/.cherrypick/config/contango.json` | Contango | The arms and their two thresholds, the decision time. Retired; off by default. |
| `~/.cherrypick/config/weeklyput.json` | Weeklyput | The names, the entry window, the put band, the marking cadence. EXPERIMENTAL; off by default. |
| `~/.cherrypick/config/automations.json` | Automations | The arms (the shipped eight with your changes over them, or new ones), each underlying's OCC root and stream window, the loop's knobs. EXPERIMENTAL; off by default. |
| `~/.cherrypick/config/ladder.json` | Ladder | The funds, lot size and caps, the drop and gain (an arm may set its own for a fund and list the funds it buys, in paper), the hours, the arms (`chain`, `once`, `decay`, `session`, `close-reset`, `live-shadow`) and the `live` block (guarded gates, the arm, `dry_run`, `arm_persists`; armed via `/live-ladder-start`). EXPERIMENTAL; off by default. |
| `~/.cherrypick/config/manage.json` | Manage | Your changes to the rules each trade is judged by and the portfolio bands; read by `run.py manage`. Keep only what you change: every other value comes from the shipped `packages/manage/src/cherrypick/manage/rules.default.json`. |
| `~/.cherrypick/config/backtest.json` | Backtest | The vendor store and the runs; the vendor key lives in the keyring (`python -m cherrypick.backtest key set`), never here. |
| `~/.cherrypick/config/gex.json` | GEX | `symbols`, the shared stream-cache source path, serve host/port, history DB path. |
| *(orchestrator `morning`, `technicals` blocks)* | Overview, Technicals | Neither has a config file of its own: the orchestrator's `morning` block schedules the overview's fact pack (and its optional narrative), and `technicals` schedules the end-of-day landing and report. Technicals reads the Dolt clones the earnings module's `paper.dolt_service` serves. |
| `~/.cherrypick/config/streamer.json` | Streamer | Broker session settings and the stream-cache path it writes; the symbol set is not configured here — it is the union of every module's `state/stream_requests/` file. |
| `~/.cherrypick/config/console.json` | Console | `serve.port` (the console binds `127.0.0.1` only; default 5070), and `update_check` (default on; `false` stops the six-hourly request to GitHub for the latest release that the status bar's version chip shows), `tape.speed_px_per_second` (how fast the ticker tape scrolls; default 65, from 10 to 300, anything else means the default, no restart needed), and `live_arming` (default **off**; only a literal `true` shows the arm switches on the Live page's today tab and answers their routes, see [going-live.md](guide/going-live.md#from-the-console-the-live-pages-switches)). No credential of its own — it reads the shared suite entry and never writes one. Every key is optional; `packages/console/config.example.json` lists them with their defaults. |

**Resolution rules:**
- A module `path` in the orchestrator config is resolved **relative to the config file's directory** /
  the source anchor (e.g. `../meic`) — never hardcode absolute paths.
- A module's config is resolved **home-first** by its `paths.py` (`~/.cherrypick/config/<engine>.json`),
  falling back to the in-repo `config.json` until an explicit `migrate-home`.
- A module without a home config runs from its shipped `config.example.json`; each example ships only the arms
  its package's README names (`control` alone for most; the exceptions are listed in
  [strategy-engines.md](strategy-engines.md)). Manage always runs from its shipped `rules.default.json`,
  with the home file's changes merged over it.
- Env overrides (mainly for tests / a machine escape hatch): `CHERRYPICK_HOME` relocates everything;
  `MEIC_DATA_DIR` / `EARNINGS_DATA_DIR` and `MEIC_LOGS_DIR` / `EARNINGS_LOGS_DIR` relocate a single
  module's data/logs; `MEIC_DB_PATH` points db.py at a specific DB (used by the paper engine);
  `MEIC_RISK_CONFIG` points MEIC at an arm registry.

### Capabilities

Two optional dependencies gate features, recorded in `config.json` as
`"capabilities": {"claude": …, "dolt": …}`. Only a literal `true` counts; an absent key is `false`.

| Capability | Present when | Gates |
|---|---|---|
| `dolt` | The `dolt` binary runs **and** the `earnings`, `options` and `stocks` clones exist in the directory the earnings Dolt server serves (`modules.earnings.paper.dolt_service.data_dir`, default `~/.cherrypick/data/earnings`). | The earnings module; the technicals jobs. |
| `claude` | `claude --version` runs (the Claude Code CLI). | The advisor's variants; the end-of-day and morning narratives. |

A module or feature runs only when its own switch is on **and** every capability it needs is recorded
true; otherwise its jobs are derived disabled with the reason, and the console hides it. Detection
never switches anything on. `run.py capabilities` prints the resolved view, `--detect --write` probes
and records (the installer runs it), and `--cap name=true|false` records one by hand; `doctor` warns
when the record and the machine disagree.

### Notifications

**Push channels are off by default.** The template's `notify.channels`, `notify.trade_channels`
and `status_digest.channels` are all `["log"]`, and so are the code fallbacks.
Desktop, Slack, Discord and Telegram are opt-in: add the channel to the list, and for Slack or Discord
store the webhook with `run.py secrets-set --channel slack|discord` — for Telegram, store the bot token
and chat ID with `run.py secrets-set --channel telegram` (prompted separately, never a URL). The `log`
channel is always kept as the floor. The console's on-screen trade toasts are always on and need no
setting.

### Orchestrator scheduling knobs

The OS scheduler holds **exactly one** cherrypick entry
(`cherrypick-supervisor`). Everything below is a **supervisor job**, re-derived from this config on
every supervisor pass by `orchestrator/jobspec.py` — so changing a cadence is a config edit that takes
effect on the next pass, with no `install` step and no scheduled task to register. The job ids are what
`cherrypick status` lists.

"Default" below means what `config.example.json` ships; your own `config.json` may differ.

| Block / source | Enabled by default | Supervisor job |
|---|---|---|
| `watchdog` | on | `watchdog` |
| `streamer` | on (in-session liveness probe) | `streamer-health` |
| `trade_notify` | on | `trade-notify` |
| module `paper`, `tick_interval_seconds` ≥ 60 | on | `<module>-paper` (short-lived tick) |
| module `paper`, `tick_interval_seconds` < 60 | on | `<module>-paper` (the module's own resident `--interval` loop, in-session only, restarted on death and on `silence_seconds` of log silence) plus `<module>-paper-offsession` (60 s ticks outside the session, so settlement and retries keep their shape) |
| module `paper` (kind `cherrypick_scheduled`) | legacy shape, entry 15:45 / exit 09:45 ET | `<module>-entry`, `<module>-exit` |
| module `paper` (kind `self_healing`) | on, every `tick_interval_seconds` | `<module>-paper` (earnings uses this) |
| `paper.dolt_service` | on with the `dolt` capability | `<module>-dolt` (keep-alive), plus `earnings-dolt-pull` (05:30 ET, refreshes the clones) |
| module `live` | **off** until armed | `<module>-live` |
| module `paper.regime_cuts_at` | on (MEIC; flies is retired) | `<module>-regime-cuts` 16:40 ET |
| module `paper.trade_report_at` | on (MEIC, earnings) | `<module>-trade-report` 16:50 ET: the trade-analysis report, one file a mode (earnings: paper only) |
| `console` | **on** | `console` (resident) |
| `review` | **on** | `review-provisional` 16:30 ET, `review-final` 10:15 next morning, trading days only; `review-narrative` **off** (needs `claude`) |
| `morning` | **on** | `morning-factpack` 08:30 ET, the market files (`market-files`, `fetch-headlines`, and `earnings-moves`, a step of `evening-data`); `morning-narrative` **off** (needs `claude`) |
| `technicals` | on in config; the jobs reading the Dolt clones need `dolt` (not the earnings module), and `technicals-dollar-volume`, `-securities`, `-liquidity` and `-iv-rank` need only the block's switch | `technicals-land`, `technicals-report`, `technicals-dividends`, `technicals-index-bars`, `technicals-iv-rank`, `technicals-dollar-volume` |
| `external_reports` | **empty** (a list of entries: `id`, `script`, `at_et`, `trading_days_only`, `post`, `enabled`, and for a script that does its own work `args`, `timeout_minutes`, `writes_report`, `retries`, `retry_delay_minutes`) | one `external-<id>` job per entry, at its `at_et`; a script outside the suite home is refused (the job is listed off, with the reason). See [the guide](guide/external-reports.md). |
| `market_report` | **off** (`collector`, `universe`) | `report-edition`, `report-edition-retry`, `report-charts`, `universe-measure`; `universe-daily` and `universe-watchlist` are steps of `evening-data` |
| `advisor` | `deep_model`: the model Suggest variants asks (a name or an exact id); `scout_model`: the scout's, falling back to `deep_model` when unset. Both need `claude`. `structures`: per strategy (`vertical`, `butterfly`), the Builder settings and `size` each structure a signal published on shares becomes is built with; unset, such candidates are refused. Its other old keys, and a module's old `advice` block, are ignored | none (variants run on demand from the research queue) |
| `status_digest` | **off** | `status-digest` (hourly), `status-digest-close` 16:35 ET |
| `flies_payoff_post` | **off**; its `intraday` block is off separately | `flies-payoff-post`, `flies-payoff-intraday` (hourly, 10:01–15:30 ET) |
| `backup` | **on**, daily 01:30 | `suite-backup` |
| `config_backup` | **off** (opt in; `run.py config-backup --init --enable`, the installer, or the Config page) | `config-backup` |
| `log_archive` | **on**, day 1 @ 03:30 | `log-archive` (monthly) |
| `reconcile.schedule` | **off** by default, daily 16:30 when enabled — worth turning on once any module trades live, since it diffs the live ledger against the broker | `reconcile` |
| `manage` | **off** (`enabled`), daily at `at` (10:00 ET), at each `also_at` time, and Sundays at `sunday_at` (18:15 ET, after the futures open; null for off); the minute re-mark (`marks`) follows it, and `on_change` (on) makes a fill or a change in held positions start an extra evaluation and posts follow the list, not the clock | `manage-eval`, `manage-eval-sunday`, `manage-marks` |
| `backtest` | **off** (`fetch`), daily at `fetch_at` (18:45 ET); the store count follows `fetch` unless `inventory` is set | `backtest-fetch`, `backtest-inventory` |
| `live_positions` | **on** | `live-positions` |
| `account_alerts` | **on** whenever a module other than earnings has a live loop and a keyring service (earnings trades the suite-wide account, watched only when `account_alerts.module` names it); trading days 09:00–18:00, armed or not | `account-alerts` |
| `broker.logins` | one entry per extra broker login; each with `alerts` (default on) gets its own order-event service | `account-alerts.<name>` |
| `live_fill_alerts` | **on**, while `account_alerts` runs | `live-fill-alerts` |
| `live_settle_overdue` | **on**, hourly | `settle-overdue-live` |
| `power_watch` | **on** | `power-watch` |
| `broker_status` | **on** | `broker-status` |
| `research_queue` | **on**, every 300 s | `research-queue-vendor`, `research-queue-local` (one per `local_slots`), `research-auto-queue` (every 5 min), `library-requeue` (hourly), `fullset-refresh` (06:00 ET, trading days); `research-retests` (monthly) **off** |
| `reminders` | **on**, every 900 s | `reminders` |
| module `paper.fee_reconcile_at` | on (MEIC; flies and bwb are retired) | `<module>-fee-reconcile` 09:25 ET |
| MEIC's closed condors | on with the meic module | `excursions-meic` 18:30 ET, `attribution-meic` 18:45 ET |
| `technicals.stage_watchlists`, `technicals.earnings_history` | stage watchlists **off**; earnings history on | `technicals-stage-watchlists` (06:40 ET step of `morning-data`), `technicals-earnings-history` (19:20 ET step of `evening-data`) |

Cadences are deliberately not restated here — each job's interval is the value of its own config key
(`watchdog.interval_minutes`, `trade_notify.interval_seconds`, a module's `paper.tick_interval_seconds`,
and so on), and a table that repeats them is a second place for them to go stale. Read the current
values from `packages/orchestrator/config.example.json`, which annotates every one. The complete
verified job inventory with commands is in [operations.md](operations.md).

## Databases & schemas

Each module keeps **separate paper and live SQLite databases** (same schema, wholly separate files) so
paper and live data are never queryable through one connection.

**MEIC — `ic_trades`** (one row per iron condor, PK `ic_order_id`): trade_date, entry/exit times, symbol,
put/call strikes, wing_width, put/call/net credit, quantity, greeks at entry (put/call/long deltas),
underlying price at entry, IV rank, session/skew/price-action signals, stop state, exit_reason, pnl, fees,
arm. Companion tables: `ic_spread_legs` (per-side exits), `daily_summary`, `loop_log`, and
`market_context` (per-day VIX/VIX1D/per-symbol snapshot for the analysis report).

**Earnings — `trades`** (one row per position, PK order ID): strategy, symbol, expiration, legs_json,
entry_credit/exit_debit, pnl (**kept gross** — costs live separately), opened_at/closed_at, profile,
quantity, capital_at_risk (defined max loss), entry_cost/exit_cost, entry_context JSON
(iv_rv/skew/winrate), entry_iv/exit_iv (→ IV crush). Companion tables: `trade_legs`, `scan_log`,
`daily_summary`, `market_context`.

> **Two couplings the orchestrator depends on — don't change silently:** each module's **paper DB path**
> + **schema** (read through the `meic_ic` / `earnings` adapter), and its **keyring service** + account
> designation (used by `connect`/`account`/`reconcile`; earnings uses the shared account and takes none of its own). Renaming a DB or altering a schema
> breaks cross-module `report`/`calibrate`.

## The settings surface

`cherrypick settings` (loopback `:8804`, see [guardrails-and-modes.md](guardrails-and-modes.md) for the
security posture) is a local web editor for every config file above, plus a keyring secrets manager. It
is the suite's one config-writing *engine* outside `init`'s never-clobbers scaffold, so its write paths
are conservative by design:

- **Field edits never re-serialize the file.** Every config here documents itself in its own data
  (`_note`/`_comment` strings, `*_header` section markers, a deliberate key order) — a normal
  load→`json.dumps`→save round trip would silently erase all of it. Instead, editing one value locates
  its exact byte span by JSON pointer and splices in the new JSON encoding, so a one-field edit is a
  one-line diff and everything else in the file is untouched. A "Raw" tab is available for edits the
  form view doesn't expose; it writes the client's text verbatim after validation.
- **Every write is backed up first.** A timestamped copy of the previous file goes to
  `state/config-backups/<target>.<timestamp>.json` before the new version replaces it (atomic
  tmp-then-`os.replace`).
- **Guarded fields are read-only, in both directions.** `enable_live_trading` (meic),
  flies' and bwb's `live.enabled` and `live.gate0_confirmed` (a human attestation string), bwb's
  `live.arm`, floor, caps and breakers, the ladder's `live.enabled`, `live.gate0_confirmed`, `live.dry_run`, `live.arm_persists` and `live.on_halt`, its default `entry`, `target`, drop, gain and `min_shares` and the whole block of any arm a live account names, earnings' whole `live` block, MEIC's `live.symbol`, `live.gate0_confirmed`, `live.arm`, `live.on_halt`, caps
  and breakers, and every live loss/deploy-limit field cannot be changed from this surface — arming or
  de-risking live trading stays on its existing deliberate path (`/live-meic-start`,
  `/live-flies-start`, `/live-bwb-start`, `/live-ladder-start`, hand-editing the live gates with the plan doc open). The UI shows each locked field with a pointer to where it's actually changed; a direct API
  call to the same pointer is refused server-side too.
- **`--organize [target] [--apply]`** reorders a live config's top-level keys to match its
  `config.example.json`'s section order — inserting the example's `*_header` markers, appending any
  keys the example doesn't know about at the end, and changing no value. Dry-run by default; the applied
  write goes through the same backup/atomic path as any other save. This is what brought every shipped
  config (and this repo's `config.example.json` files) into the section layout above.

### The console's Config page

The console's Config page is a second **front-end** to that same engine, not a second engine. It
reaches it as a subprocess (`python -m cherrypick.orchestrator.configcli` — one JSON request on
stdin, one JSON response on stdout), so every property above holds there unchanged: the guarded
fields are refused identically, each save is one backup and one atomic write, and a file that moved
under the page comes back as a conflict rather than a clobber. The console holds no splicing or
guard logic of its own, deliberately — a second copy of a live-safety rule is one that can drift.

Two things are different, both about scope rather than mechanism. The page offers an **allow-list**
of fields rather than the whole document — the settings that change between sessions (experiment
arms and risk profiles, module enablement and symbols, entry windows and cadences, alert routing),
because the rest are decided once and a page that offers everything equally makes the rare edit as
easy to reach as the routine one. And it surfaces the **suite halt flag** as its headline control,
with asymmetric friction: setting it is one click, clearing it takes a typed `RESUME LIVE`
confirmation. Clearing it arms nothing on its own — every per-module gate still applies, and MEIC,
flies, bwb and the ladder still need their arm records. Setting it blocks new entries on every live loop;
fills already sent are still confirmed, and open positions are still managed and settled.

### The Builder's save

The console's Builder page edits one automation at a time through the same engine (configcli
`automation_save`). The orchestrator first asks the automations module to check the edit (`cli
draft`, by subprocess), so a save is refused for exactly the problems that would stop the paper loop.
It then writes only the entry that check returned at `/automations/<name>`, replaced in place or added
as the block's last entry, with one backup and one atomic write. The entry is always saved **off**:
turning an automation on stays a hand edit or its group's switch. Its register label stays as a study
recorded it.

## Report & log files

Deterministic per-session outputs (see [reporting-and-dashboard.md](reporting-and-dashboard.md)):
`data/review/eod-<day>.json` and its renders. Rotating `.log` files use size-based rotation (`*.log.N`); the
monthly `archive` task zips finished-month reports + rotated logs into `logs/archive/<YYYY-MM>/`.

## Credentials

Every secret lives in the **OS keyring** (Windows Credential Manager/DPAPI, macOS Keychain, Linux Secret
Service) — never in files, env vars, or logs. The broker OAuth tokens are one shared entry,
`cherrypick-broker`, which the installer and `connect` write; a module's own `keyring_service` is an
optional per-module override layered over it. A second (or third) tastytrade login keeps its tokens
under its own service, `cherrypick-broker.<name>`, with no fallback to the main login's; `connect
--login <name>` writes it and adds `<name>` to `broker.logins` in `config.json`, which holds names
only. Reconcile, positions, the manage snapshot and the order alerts read every listed login;
a module trades another login only through its own live account (meic's or ladder's
`live_accounts.<name>`); every other order path stays on the main login. The nightly `suite-backup` holds none of these: a
keyring entry, every login's included, is re-entered by hand after a restore on a new machine (`connect`,
`connect --login <name>`). Slack/Discord webhooks and Telegram's bot token and chat ID live under the orchestrator's
`cherrypick-notify` service (`secrets-set`). See [guardrails-and-modes.md](guardrails-and-modes.md).


# Architecture

How the cherrypick suite is put together — the pieces, how they talk, and the boundaries that keep the
automation safe.

<a href="images/suite-map-light.png">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/suite-map-dark.png">
  <img alt="Map of the suite: the supervisor starts the paper loops and the watchdog; the streamer writes the stream cache the loops read; loops write ledgers that the review and the console show; scheduled real orders leave only from a module's live loop, behind its gates" src="images/suite-map-light.png">
</picture>
</a>

## The monorepo

One workspace holds the whole trading-tool suite as separate packages under `packages/`:

| Package | Role |
|---|---|
| `packages/core` | The shared **`cherrypick.core`** library — calendar, fees, profiles, GEX math, the streaming engine, auth, broker, db, viz, home resolution. Every other package installs it as an editable dependency; see below. |
| `packages/orchestrator` | The **orchestrator** (`cherrypick`): supervisor, watchdog, notifications, onboarding, and the file-side read commands (report / calibrate / EOD reports / archive). Drives the modules **by subprocess**, never by import. |
| `packages/meic` | The **MEIC** 0DTE multiple-entry iron-condor engine. |
| `packages/earnings` | The **Earnings** defined-risk earnings-play engine. |
| `packages/gex` | The **GEX** (gamma-exposure) engine and spot-trail recorder, built on the shared GEX math. It computes and records; the console renders it. |
| `packages/flies` | **Retired 2026-10-19, off by default.** The **Flies** 0DTE net-credit butterfly ("profit forest") paper engine — deliberately built so a negative result is usable (floors measured after fees, arm-based experiments). |
| `packages/calendars` | **Retired 2026-11-21, off by default.** The **Calendars** weekly SPY double-calendar paper engine (SPX before 2026-08-15) — a forward exit-parameter experiment: control and path books over shared entry fills, a per-tick mark path, and a read-side exit-policy replay validated against the real books. Paper-only, credential-free; its 4DTE/7DTE chains come from the streamer's `expirations` request field. |
| `packages/pmcc` | **Retired 2026-11-08, off by default.** The **PMCC** deep-ITM call paper engine on XSP, QQQ, GLD, IWM, SLV, SMH and five single stocks: `shield`/`shield_hold` hold a ~1-year long against a weekly short (the 21-DTE `control` retired 2026-10-06). Paper-only, credential-free; its deep strikes come from the streamer's `expirations` **and `window_hints`** request fields, and early assignment is measured (exposure telemetry), never modelled. |
| `packages/curve` | **Retired 2026-11-01, off by default.** The **Curve** VXX call-credit-spread paper engine harvesting the VIX term-structure roll yield, gated by a daily VIX/VIX3M regime read. Four books (`hook` retired from 2026-10-15) differ only in entry gate, exit rule or short delta; the daily regime classification is recorded every session, RTH-gated and basis-stamped. Paper-only, credential-free. |
| `packages/contango` | **Retired 2026-11-21, off by default.** The VIX/VIX3M switch held in shares: SVXY while the ratio says contango, SHV (T-bills) otherwise, one decision per arm ten minutes before the close. Arms differ only in their two thresholds. A position is one holding stint; the daily NAV (`contango_sessions`) is the judged series. Fund distributions come from the local technicals store. Credential-free and network-free. |
| `packages/weeklyput` | ⚠️ **EXPERIMENTAL, paper-only, off by default.** Research item 57's passing arm: the index put nearest 10 delta (SPX, SPY, QQQ, IWM) sold in the last minutes of the session seven days before each non-monthly weekly expiry, held to the expiry's posted close, unhedged. A position is one short put; `weeklyput_entries` records every cycle a name entered or missed. Credential-free and network-free. |
| `packages/automations` | ⚠️ **EXPERIMENTAL, paper-only, off by default.** A rules engine and paper loop for short-dated option arms: an arm is configuration (underlying, expiry rule, legs and their strike rules, entry trigger, weekdays, event skips, filter gates, exits, size) and `engine.decide` is the one deterministic decision the backtest and the paper loop both call. Research item 75 declares the eight arms it ships. Credential-free and network-free. |
| `packages/ladder` | ⚠️ **EXPERIMENTAL, off by default.** A share dip ladder on leveraged index funds: a lot bought 7% under the previous close (or, for `chain`, under the last lot), each lot sold on its own at +4% (or item 27's `decay` target). A position is one lot; each arm keeps its own book. Its arms are `chain`, `once`, `decay`, `session`, `close-reset` (paper only) and `live-shadow` (paper's twin of the live loop; the last two off in the example). Paper fills are resting limits tested against one quote a minute, with no credential and no network. A live path (gates, a daily arm, or one that stands until disarmed when `live.arm_persists` is set, and an order path) ships in dry-run and off. Enable with `modules.ladder.enabled` after copying `packages/ladder/config.example.json` to `~/.cherrypick/config/ladder.json`. |
| `packages/bwb` | **Retired 2026-11-08, off by default.** The **BWB** daily-laddered SPX put broken-wing-butterfly paper engine — one net-credit BWB per session at the expected move, ~7 DTE, held to expiry. Four books share the identical base structure and differ only in the reversal add-on trigger; a cohort-keyed trigger-tick path is recorded for read-side replay. Plus an opt-in call-side book at the GEX call wall. Paper by default, credential-free on that path; since 2026-09-18 a narrow live path (one arm, per-day armed, the daily ladder under a worst-case cap, no closing orders) writes a separate live ledger. |
| `packages/overview` | The **Overview** pre-open morning fact pack — index/vol/sector readings from the stream cache, gamma flip and walls from the suite's own GEX history, and a mechanical GREEN/YELLOW/RED phase from five declared gates. Missing data can never produce RED and always blocks GREEN. Credential-free, network-free, read-only. |
| `packages/fundamentals` | **Company fundamentals and the fair-value file**: SEC filings (point in time), Dolt's annual statements and revenue consensus, Damodaran's ERP and coverage-to-rating table, into its own store; the daily fair-value file the Screeners tab and the income lists read. Credential-free and network-free (scripts fetch); reads technicals for prices. A description, never a selector. |
| `packages/technicals` | The market report's **end-of-day store and technical engines**: raw daily bars, splits, dividends and IV history from the local Dolt clones for the universe candidates, rotation ETFs and benchmarks, with adjusted bars computed from raw on read (matched to the vendor's own to the cent). Credential-free, network-free; writes only its own store. Needs the `dolt` capability. |
| `packages/review` | The cross-module **end-of-day review**: one versioned, deterministic fact set per session over every module's ledger, read through `cherrypick.core.ledgers`, plus its renders. Written only to its own store (`~/.cherrypick/data/review/`); no credentials, no network, no AI — the narrative is written beside it by `scripts/eod_narrative.py`. |
| `packages/manage` | The daily **position-management evaluation** of the real account: a pure function of a broker snapshot (taken read-only by the orchestrator's `manage` verb) and a configurable ruleset, giving each trade an action, the rule behind it, its evidence grade and the closing order at mid. Advice only — no order path, no credentials, no network; written only to `~/.cherrypick/data/manage/` and read on the console's Live → positions and Live → portfolio tabs. |
| `packages/advisor` | The **deterministic half of the AI advisor's variants**: the sealed brief a model proposes up to five variants of one saved automation from (no figure from any run), and the admission of its reply into a write-once batch. Contains no AI — the model is invoked by `scripts/advisor_variants.py`, queued from Backtest › library's Hand-built tab, with the `claude` capability — and the backtest replays and judges each batch. |
| `packages/backtest` | **Backtests over licensed vendor history** (ThetaData Options): the suite's own rules replayed over years of quotes. Vendor data and results stay under `~/.cherrypick` (the licence forbids redistribution and requires a purge after termination; the backup skips the marked store). The fetch is its one network path and the keyring its one secret; runs read only the local store. No AI, no broker. |
| `packages/streamer` | The **standalone streamer** — the suite's single market-data producer, writing the canonical shared stream cache that every module reads; modules declare their symbols via `state/stream_requests/`. |
| `packages/console` | The reactive **console** UI (Node + TypeScript, React SPA on `127.0.0.1:5070`): every module's read models plus the research and screening surfaces in one app. The supervisor keeps it running as an always-on resident job. It reads every other package's data and writes only its Config page, its Builder and Groups saves and, with `live_arming` on, the Live page's arm switch, each through the orchestrator, with its own store. It reads the shared suite credential and never writes credentials; it probes the token's scope at boot, so a read-only token disables its write-oriented functions. No order-placement code paths. |

Each package has its own `CLAUDE.md` with build commands, tech-stack reference, and invariants.
`packages/console` is the one non-Python package; the rest share the src-layout described below,
except `packages/core`, which keeps `cherrypick/core/` at its package root.

## Shared library: `cherrypick.core` (an in-repo package)

Common logic — `cherrypick.core.calendar`, `.fees`, `.profiles`, `.gex`, `.streamer`, `.auth`, `.broker`,
`.db`, `.viz`, `.home` — lives in **`packages/core`**, a sibling package in this same monorepo,
consumed by every other package as a normal editable-installed dependency. This is why:

- A fresh clone needs one install step before anything else: `pip install -e packages/core`. The root
  installers (`install.cmd`/`install.ps1`/`install.sh`, for users) and `scripts/dev-install.ps1`/`.sh`
  (for developers) both do that first, then every other package. Skip it and every
  `import cherrypick.core…` fails.
- Every package declares `cherrypick-core` as a plain named dependency in its `pyproject.toml`. It is
  **not** on PyPI (`Private :: Do Not Upload`) — pip only ever resolves the name from what's already
  installed, so `packages/core` must be installed first.
- There is no `sys.path` bootstrap for core anywhere in the suite — none should be reintroduced. The
  orchestrator's `doctor` fails loudly (`cherrypick.core: not installed`) if the install step was
  skipped, rather than surfacing as a confusing traceback deep in a detached subprocess.

The shared core is what lets the orchestrator's `report`/`calibrate` and a module's own engine agree on
fees, calendar dates, and profile attribution without copy-pasting logic.

## src-layout & the import namespace

**Every package shares one import root.** A module lives at `packages/<pkg>/src/cherrypick/<pkg>/<mod>.py`
and imports as `cherrypick.<pkg>.<mod>` — `cherrypick.meic.tt`, `cherrypick.flies.engine`,
`cherrypick.earnings.scanner`, and so on, alongside `cherrypick.core.*` and `cherrypick.orchestrator.*`.

`src/cherrypick/` has **no `__init__.py`** in any package. That is what makes it a PEP 420 namespace, so
every Python distribution (every package but the console) compose under one `cherrypick.*` root
instead of colliding. One level deeper,
`src/cherrypick/<pkg>/__init__.py` **does** exist — that is an ordinary package.

One shared import root means two packages can be imported into one process without their module names
colliding. Subprocess isolation is still the rule (crash isolation, independent lifecycle, paper↔live
fencing), but it is a decision, not something the layout forces.

The practical consequence is how everything is invoked: **`-m cherrypick.<pkg>.<mod>`**, never a file
path. `-m` is location-independent, so moving a file never strands a registered task. The orchestrator's config argv follows the
same form (`["-m", "cherrypick.meic.paper_loop", "--once"]`).

> **Gotcha:** the launcher is `run.py`, **not** `cherrypick.py`. A root module named `cherrypick.py`
> would shadow the `src/cherrypick` namespace package (a regular module outranks a PEP 420 namespace on
> `sys.path`). Scheduled tasks invoke `run.py`.

## Two halves, one config

Everything hangs off one config file per package. The orchestrator's `config.json`
(`orchestrator/config.py`) splits into two halves:

- **Write side — the reliability guarantee.** The **supervisor daemon** (`orchestrator/supervisor.py`,
  kept alive by the single `cherrypick-supervisor` OS task) derives every
  recurring job from config each pass (`orchestrator/jobspec.py`, ET/DST-correct) and spawns them as
  short-lived headless ticks; `orchestrator/watchdog.py` runs as its 10-minute job, checks each
  module's paper pipeline (job present, data fresh in-session, streamer alive, earnings SLA met) plus
  the supervisor and its anchor, logs findings, and pushes alerts through `notify/notifier.py`. It has
  a dedup / re-notify / recovery state machine (`state/watchdog_state.json`). This whole path uses
  **only the stdlib + the OS shell + local files** — no network, no AI — so it has no new failure
  mode. (A 34-hour silent stall from an external streamer dependency is why that rule is
  load-bearing.)
- **Read side — look whenever you want.** `report.py` (cross-module paper P&L), `calibrate.py` (per-profile
  promotion advisor) and `logrotate.py` (monthly archive), over the shared per-schema ledger readers in
  `cherrypick.core.ledgers`. End-of-day reporting lives in **`packages/review`** —
  one versioned fact set per session across every module, which every surface renders rather than
  re-deriving. The page that composes them is the console.
  These are **read-only and file-only** — they read paper DBs (SQLite read-only), watchdog state, logs,
  and report files; never the broker. See [reporting-and-dashboard.md](reporting-and-dashboard.md).

## How the orchestrator drives modules

The orchestrator runs each module **in place, by subprocess**, using paths from config — it never edits
a module's code or config, and never imports its engine. The boundary is strict: its own commands only
invoke **paper** engines and paper DBs, it **never places, cancels, adjusts, or closes an order**, never
flips a module's live-trading flag, and never writes an arm record. The one live process it launches is a
module's own live loop (`<module>-live`: meic, ladder, and the retired flies and bwb) while a human-written arm record for that
day is valid; the module's loop places the orders, under the module's own gates. Its one live-adjacent
*configuration* action is onboarding (`connect`/`account`), which delegates to the module's own
credential tool — see [guardrails-and-modes.md](guardrails-and-modes.md).

### Per-schema dispatch

Each module's paper DB has a different schema, selected by `paper.trade_schema` in the orchestrator config:

| `trade_schema` | Module | Table | Closed-trade rule |
|---|---|---|---|
| `meic_ic` | MEIC | `ic_trades` | `exit_time` set; net = `pnl − fees`; tag = `arm`. |
| `earnings` | Earnings | `trades` | `closed_at` set; net = `pnl − entry_cost − exit_cost`; tag = `profile`. |
| `fly_book` | Flies | `fly_positions` | settled rows; net after the modelled fee stack; tag = experiment *arm* (not a risk profile). |
| `dc_week` | Calendars | `dc_positions` | status `closed`; net = `gross_pnl − fees` (fees is the total modelled cost); tag = book. |
| `pmcc` (alias `pmcc_99`) | PMCC | `pmcc_positions` | status `closed`; net = `gross_pnl − fees`; tag = book. |
| `curve_vx` | Curve | `curve_positions` | status `closed`; net = `gross_pnl − fees`; tag = book. |
| `contango_etf` | Contango | `contango_positions` (one row per holding stint) | status `closed`; net = `net_pnl` as stored (`gross_pnl − fees − slippage`; fills at mid, slippage its own column); capital = shares × entry mid; tag = arm. |
| `weeklyput_put` | Weeklyput | `weeklyput_positions` (one row per short put) | status `closed`; net = `net_pnl` as stored (`gross_pnl − fees − settlement − slippage`, each its own column; fills at mid); capital = strike × 100 × quantity (cash-secured); session = the expiry; tag = arm; exit = `exit_reason` (expired / settled / assigned). |
| `automations_trade` | Automations | `automations_positions` (one row per structure, any arm) | status `closed`; net = `net_pnl` as stored (`gross_pnl − fees − settlement − slippage`, each its own column; fills at mid, slippage at the suite's model); capital = the structure's maximum loss at the mid; session = the day the trade ended (the expiry for a held position); tag = arm; exit = `exit_reason` (touch / profit_target / time / settlement). |
| `ladder_lot` | Ladder | `ladder_positions` (one row per share lot, any arm) | status `closed`; net = `net_pnl` as stored (`gross_pnl − fees − settlement − slippage`, each its own column; fills are resting limits, so slippage and settlement are zero and fees are the sale's pass-throughs); capital = the lot's purchase (no defined maximum loss, so no R multiple); session = the sale's; tag = arm; exit = `exit_reason` (target_gain / target_breakeven / target_floor). |
| `bwb_132` | BWB | `bwb_positions` | status `closed`; net = `gross_pnl − fees`; tag = book. |

The per-schema net and risk rules for every row live in one place, `cherrypick.core.ledgers`.

The canonical schema set lives in `schemas.SCHEMAS`, and coverage is enforced by a test
(`tests/test_schema_registry.py`), not prose: every surface registry (`report.py`, `reconcile.py`,
`trade_notifier.py`, `eval_activity.py`) must account for every schema — with a reader or an explicit
not-applicable declaration. **Add a schema by adding it to `schemas.SCHEMAS` and extending each
surface**; a schema wired into some surfaces but not others fails CI instead of vanishing silently.

## The managed home (`~/.cherrypick`)

All runtime state lives under a single per-user home, resolved by `cherrypick.core.home` and relocatable
wholesale with `$CHERRYPICK_HOME`:

```
~/.cherrypick/
  config.json              # orchestrator config, including the `capabilities` block
  config/<module>.json     # per-module configs (meic.json, flies.json, earnings.json, …)
  config/meic.risk.json    # MEIC's arm registry, when the machine has arms beyond control
  data/<module>/           # paper + live SQLite DBs, streamer cache
  logs/                    # suite logs
  logs/<module>/           # per-module logs
  data/review/             # eod-<day>.json fact sets + their renders
  logs/archive/<YYYY-MM>/  # monthly zipped reports + rotated logs
  state/                   # watchdog state, heartbeats
```

Nothing runtime lands in a source checkout. A relative module `path` in config (e.g. `../meic`) is
resolved against the config file's directory / the source anchor, not the home. See
[configuration-and-storage.md](configuration-and-storage.md).

## Optional dev/AI tooling (off every runtime path)

`graphify` and `agentmemory` are local authoring aids; their artifacts (`graphify-out/`, most of
`.claude/`) are gitignored and are never a runtime dependency. The one tracked exception is
`.claude/commands/` — checked-in slash commands are shared dev conveniences (e.g. `/console`).
**No AI is invoked from any suite package.** The EOD narrative is generated outside them, by a
scheduled agent reading `packages/review`'s fact set, and the AI advisor's model call lives in
`scripts/advisor_variants.py` behind the same fence — `packages/advisor` holds only its
deterministic half (the sealed brief and the admission of the reply into a batch of variants, which
the backtest replays and judges). No package holds an AI key; the one package that reaches the network is
`packages/backtest`, whose vendor fetch is its only network path — see
[reporting-and-dashboard.md](reporting-and-dashboard.md) and
[guardrails-and-modes.md](guardrails-and-modes.md).

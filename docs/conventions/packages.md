# Packages: what each one may do

Moved from the root CLAUDE.md. Each entry keeps the package's posture: live or paper, credentials,
what it may write. The package's own CLAUDE.md holds the detail.

- **packages/orchestrator** — watchdog, OS scheduler, notifications, and the read side (report /
  reconcile / calibrate / review). Drives modules **by subprocess**, never by import. One scheduled job
  writes to the broker account, and never an order: `technicals-stage-watchlists` (off by default,
  `technicals.stage_watchlists`) replaces the `cherrypick ...` stage watchlists that
  `scripts/sync_stage_watchlists.py` created, on every login in `broker.logins`, and no other list.
  `preopen-check` (daily, 08:30 ET) makes one token refresh per login through a `core.auth check`
  child and reads no account. `auth-rotate` writes the keyring only inside the `core.auth rotate`
  child, after the new values refresh a token.
- **packages/meic** — MEIC 0DTE multiple-entry iron-condor trading module. Paper by default; its live
  loop is armed per day by `/live-meic-start` or, from a terminal, `live_loop --arm --confirm YES`
  (the supervisor's `meic-live` job while that day's arm
  record is valid, self-disarming at 17:00) and sized from the config's `live` block, which may name
  one arm (`live.arm`). A paper pair (`live_accounts."alpaca.paper"`; none ships) runs the same loop
  against Alpaca's paper address with no arm record, as the job `meic-live.alpaca.paper`: simulated
  orders only, and no live total, alert or page reads it.
- **packages/earnings** — earnings-play trading module (defined-risk strategies). Paper by
  default; the supervisor's `earnings-paper` job runs it (no agent session). Its live path
  (`live_loop.py`) takes one contract of each iron condor picked from the paper arm
  `filtered:iron_condor`. It ships off and in dry-run, and **it sends no order whatever
  `live.dry_run` says**: it asks the broker for a dry run of each order and journals the answer in
  its own ledger, `live_trades.db`. The gate is `live.enabled` with `live.gate0_confirmed`, an arm
  (per-day, or standing until disarmed when the guarded `live.arm_persists` is true), a designated account (the shared one only) and four limits with no default. The supervisor's
  `earnings-live` job runs it, unarmed too on trading days, since the arm gates new entries only;
  `--arm` refuses while the suite config has no `live` block for it. A leftover
  `enable_live_trading` in its config is ignored and `run.py doctor` flags it. `earnings_trades.db`
  is the history of the orders placed before v0.12.0.
- **packages/gex** — the live GEX engine and spot-trail recorder; it computes and records, the console
  renders.
- **packages/streamer** — the **single** producer of the shared stream cache every module reads.
  Modules declare symbols via `state/stream_requests/`; nothing else may write that cache. Beside the
  cache it writes only its pid file, stop file and `streamer.last_exit.json` (a refused login, exit 78).
- **packages/flies** — 0DTE net-credit butterflies. **Retired 2026-10-19; off by default; may be
  reinstated** (`modules.flies.enabled` and the `control` arm's `enabled`). Was paper by default, with a
  narrow, per-day-armed live pilot (one arm, one symbol, a worst-case buying-power cap) whose arm
  commands refuse while the module is off. Floors are
  measured after fees, and a book-level floor always carries the price band over which it holds.
- **packages/calendars** — weekly SPY double calendars. **Retired 2026-11-21; off by default; may be
  reinstated** (`modules.calendars.enabled`, the arms' `enabled` and `friday_entry.enabled`) after
  research item 38 failed every arm at real quotes: both arms and the Friday entry ship
  off, nothing new opens, and the positions already open run to their own exits; the module goes off
  once flat. Was **paper-only, credential-free**, a pure
  stream-cache consumer (chains via the streamer's `expirations` field). An exit-parameter experiment:
  `control` closes at Friday's bell, `path` holds to expiry recording a mark path, and a read-side
  replay (`exit_policies.py`) is validated to the cent against the real books every run. Holiday weeks
  are distinct structures, never pooled; both European cash and American physical settlement are
  modelled, and a symbol declared as neither is refused at entry; ex-dividend weeks are skipped. No
  live path.
- **packages/pmcc** — **Retired 2026-11-08; off by default; may be reinstated** (the owner switched
  entries off with `defaults.wind_down`, #974, which also closes what is open; the module goes off
  once flat; reinstating means `modules.pmcc.enabled`, the shield arms' `enabled` and `wind_down`
  false). PMCC deep-ITM calls with a short call against them, on XSP, QQQ, GLD, IWM, SLV,
  SMH and the stocks AMZN, TSLA, AMD, NVDA and PLTR (one a market day, 2026-10-12 to 10-19);
  **paper-only, credential-free**, the calendars posture (chains via `expirations`/`window_hints`,
  year-long dates from the streamer's listing). The base trade is `shield`/
  `shield_hold` (a ~1-year long held while a weekly short rolls against it, closed-only readers seeing
  them late), with `shield_guard` from 2026-10-26 (rolls an assignment-exposed in-the-money short); `control` (a 21-DTE long re-bought each cycle) is retired and runs
  off. A short spanning an earnings announcement is refused, as one spanning
  an ex-date is. **Early assignment
  is measured, never modelled**: ex-dividend spans refused, near-zero-extrinsic marks flagged
  assignment-exposed, so the paper result is an explicit upper bound. No live path yet.
- **packages/curve** — VXX call-credit spreads gated by a daily VIX/VIX3M regime read. **Retired
  2026-11-01; off by default; may be reinstated** (`modules.curve.enabled` and the arms' `enabled`)
  after research item 37 failed every arm after costs: every arm ships off, nothing new
  opens, and the open spreads ran to their 2026-11-20 expiry. Was **paper-only,
  credential-free**. Books `control`, `noflip` (byte-identical to control until a flip fires),
  `hook` (retired from 2026-10-15) and (from 2026-10-06) `near`, a 0.40-delta short, differ in entry gate, exit rule or short
  delta; $2-wide from 2026-10-06, its credit floor net of entry costs against max loss. The daily classification is recorded every session,
  traded or not. Early assignment and VXX reverse splits are measured, never modelled (an upper
  bound). `regime-history` is a signal-separation benchmark, never suite P&L. No live path.
- **packages/contango** — the same VIX/VIX3M signal held in shares: SVXY in contango, SHV
  (T-bills) otherwise, one decision ten minutes before the close. **Retired 2026-11-21; off by
  default; may be reinstated** (`modules.contango.enabled` and the arms' `enabled`) after research
  item 39 failed every arm: both arms ship off and no decision is taken. Was **paper-only, credential-free**,
  a stream-cache consumer with fund distributions read from the local technicals store. Arms
  `control` (out at 0.97) and `flipexit` (out at 1.0) differ only in thresholds. Nothing fills
  after the decision window. Validated against `scripts/contango_replay.py`, which runs the loop's
  own rule. Trade schema `contango_etf`; off by default in the example. No live path.
- **packages/weeklyput** — ⚠️ EXPERIMENTAL. Research item 57's passing arm in paper: the put
  nearest 10 delta on SPX (SPXW), SPY, QQQ and IWM, sold in the last minutes of the session seven
  days before each weekly expiry that is not a standard monthly, held to the expiry's posted close,
  unhedged. **Paper-only, credential-free**, a stream-cache consumer; declared as item 69, which
  reads paper against item 57's replay. A second arm, `spread-long3` (off in the example), adds the
  3-delta put below it on SPY, QQQ and IWM: item 78's failed spread, in paper as item 112, still paper
  only. Settles only on a posted close (`stream_summary`), never a
  last trade. Early assignment of the ETF puts is measured, never modelled (an upper bound). Off by
  default in the example. No live path.
- **packages/automations** — ⚠️ EXPERIMENTAL. A rules engine for short-dated option arms, declared as
  research item 75 (eight SPX and GLD arms from a third-party portfolio; the four item 75 failed ship
  off: `iron-fly-1000`, `iron-fly-1dte-1330`, `gld-call-spread-20d`, `orb-put-spread`). An arm is configuration;
  `engine.decide` is one pure decision over a `Snapshot`, called by the backtest driver
  (`packages/backtest/scripts/ensemble_item75.py`) and by its paper loop, which takes any arm
  `arms.load_arms` returns. **Paper-only, credential-free, no live path**: a position is a row in
  `~/.cherrypick/data/automations/paper_trades.db` (trade schema `automations_trade`), never an order; it reads
  the stream cache and never writes it, and writes a local replay record of every decision tick. The
  paper loop writes the ledger; the one other writer is `cli close`, a person's request that the loop
  close a paper position at its next priced tick (`close_requested_at`). Off by
  default in the example, as is its `weekly-put` group (weeklyput's experiment as seven automations, the
  same paper-only posture). 
- **packages/ladder** — ⚠️ EXPERIMENTAL. The share dip ladder in paper on leveraged index funds
  (TQQQ first): a lot bought 7% down, each lot sold on its own at +4%, no stop. Arms `chain`,
  `once` (item 26, which failed), `decay` (item 27's passing target), `session`, `close-reset` (paper only) and `live-shadow` (paper's twin of the live loop; both off in the example). **Paper is credential-free**,
  a stream-cache consumer: fills are resting limits tested against one quote a
  minute, the reference close is a posted close (`stream_summary`), never a last trade. Paper writes
  only its own ledger (trade schema `ladder_lot`) and its stream request. Off by default in the example: the
  orchestrator runs it as `ladder-paper` once `modules.ladder.enabled` is set. **Live: an order path
  that ships in dry-run and off (#1337).** Its `live` block ships off (`live.enabled`,
  `live.gate0_confirmed`, both guarded) and in dry-run (`live.dry_run` true, guarded), with no
  `live.task_name`. `live_loop --arm --confirm YES` and `--install-task` write the arm record, and
  `--disarm` marks it to end, which the tick does once it has cancelled the resting buys: per-day, or standing every trading day until a person disarms it when the guarded
  `live.arm_persists` is true (switching off `live.enabled`, the attestation or the module, or `dry_run` going false on an arm given in dry-run,
  ends a standing arm; with one of those live switches off the tick still cancels the resting buys, and places nothing). An arm
  covers only the symbols listed when it was given: one added later buys nothing until the account is armed again. `--status` reads the gates, and `--once` runs one tick through the ladder's own broker
  adapter (designated account only): it reads the broker (orders, fills, fees and the account's
  positions, which it compares with its own ledger's shares and never adopts), reconciles a separate live ledger
  (`~/.cherrypick/data/ladder/live_trades.db`), and while armed plans orders for the live arm. In
  dry-run it journals what it would send and sends nothing. Real orders need `live.dry_run: false`
  and every gate, re-checked on each placement. Its live lots and alarms are announced by the
  orchestrator's trade notifier, never by the package; its orders by `live-fill-alerts`. Only `ldr.` client ids are its own: it never touches
  another module's or a hand order. The console shows it under the ladder page's Paper/Live selector and on the suite-wide Live
  page, read from `--status` and `live_trades.db`; its one write is the arm switch behind `live_arming` (below), and it never halts or places from there. Reads the keyring for the designated account and the broker
  session; the account is shown masked. A paper pair (`live_accounts."alpaca.paper"`; none ships) runs the
  same planner and tick against Alpaca's paper address with no arm record, as the job
  `ladder-live.alpaca.paper`: simulated orders only, its own ledgers, the real arm record never touched,
  and no live total, alert or page reads it. A second real account (`live_accounts.<login>`; none ships)
  runs the same tick on another broker login, behind its own gates and its own arm, as the job
  `ladder-live.<login>`. It has its own symbols and its own caps and spends only its own cash: no
  cap spans accounts, and `--status` and `cli check` only say what two accounts share. In every account the
  caps are checked as buys fill: with no room for one more lot, all its resting buys are cancelled until a sale. The orchestrator and manage read its
  ledger, arm record and orders under `ladder.<login>`. The console shows it as its own card on the Live page and under
  `?login=<login>` on the ladder's live tabs. Only the Live page's total over every loop takes in both accounts.
- **packages/bwb** — **Retired 2026-11-08; off by default; may be reinstated** (the owner switched
  entries off; the module goes off once flat; reinstating means `modules.bwb.enabled` and the arms'
  `enabled`). Daily-laddered SPX put broken-wing butterflies, ~7 DTE, held to expiry; was paper by
  default and credential-free. Four arms (`control`, `delta`, `bounce`, `flip`) differ only in whether/when a reversal-triggered put credit
  spread add-on fires; trigger latches persist on the position row. **A narrow live path exists** in
  the flies posture: one arm, armed per day by `/live-bwb-start` or `live_loop --arm --confirm YES` (both refuse while the module is off), a worst-case margin cap, a
  cost-derived credit floor, and a mark-drawdown breaker that blocks entries only. Every fill is the
  broker's word; settlement lands on an official print or not at all. Paper arms are untouched by it.
- **packages/overview** — the pre-open market overview: one deterministic fact pack per session with a
  GREEN/YELLOW/RED phase from five declared gates — **missing data can never produce RED and always
  blocks GREEN**. Credential-free, network-free, read-only. The narrative is written outside the
  package by `scripts/morning_narrative.py`.
- **packages/technicals** — the market report's end-of-day store and technical engines
  (`packages/technicals/docs/reference.md`), from the LOCAL Dolt clones (pulled by `scripts/refresh_dolt_data.py`).
  Credential-free and network-free; adjusted bars are computed on read and match the vendor's to the
  cent; engines are fitted against the vendor and scored out of sample. Level SELECTION is not yet
  reproduced, and the docs say so.
- **packages/fundamentals** — company fundamentals and the fair-value file (moved out of technicals
  on 2026-10-29): each company's SEC filings (point in time by filing date), Dolt's annual statements
  and revenue consensus, and Damodaran's public ERP and coverage-to-rating table, into its own store;
  the daily fair-value file the Screeners tab and the technicals income lists read. Credential-free
  and network-free (two scripts fetch); **reads technicals for prices** (automations also declares
  technicals, for its indicator functions), and technicals reads it back by file only. A description, never a selector:
  tested 2018-26 with no edge.
- **packages/console** — the reactive web UI (Node + TypeScript, React SPA on 127.0.0.1:5070), the
  suite's **one** web surface. **Holds no path that touches an order.** Kept alive by the supervisor
  (restarted on death and on a stale `state/console.heartbeat`). Read-only over every other package
  (own store `~/.cherrypick/data/console/`); reads the shared credential, never writes one. The one
  bounded exception is the **Config page**: the live-trading halt toggle, the arm each live loop runs (its own orchestrator operation, MEIC only, typed phrase, flat and settled) and a short allow-list of
  settings, applied through the orchestrator's config editor as a subprocess, so the guarded
  live-trading fields stay unreachable. The Builder and Backtest › library's Hand-built tab add four
  more, each through the orchestrator: the Builder saves one automation (always off), and the tab, where
  a saved automation is tested, has the other three: queueing its explore backtest, adding an underlying to the
  full set (its vendor fetches queued, capped per click, only while the licence allows new work),
  and pinning one of an automation's Builder runs as its backtest reference (the `references` block
  alone, which nothing the automation trades reads). Its backtest runs only where our data covers it
  (our own stores first, the vendor's only while the licence allows new work, its result then
  licensed), and adding an underlying is up to 300 sessions a click, with that automation's run after
  the fetches. The Hand-built tab also queues, on the research queue through the orchestrator, one idea
  search of one saved automation's newest long run, its settings grid (one replay of that run's
  automation and each exit and width setting beside it) and its advisor variants (one batch of a
  model's proposed changes and its replay, queued together, needing the `claude` capability); each
  has a Declare (one surviving row drafted into its result, then written into the register on this
  machine with the mechanism the person typed) and one held-out test per declared item, logged there.
  The library's scout tabs add two, through the orchestrator: Declare on one library setting (its
  row drafted into its result and written into the register; the backtest refuses a signal entry its random-entry placebo has
  not answered yes for, and a signal with filters until its filtered control has too) and saving one library setting as a new automation, always off, under a name
  not yet taken (the automation the library tested, never one the page sends). Neither is offered on a
  licensed result while licensed results are withheld.
  The Automations › Groups tab adds one more: the automation groups (switch, start, allocation, cap,
  shares, the group's limits on what its members hold together, membership) and each automation's own switch and start, written after the automations
  module's check; a switch turned on starts today while its entry is still more than the stream lead
  away, else the next trading day (the module sets it), a start set by hand is no earlier than that, and
  once a group has run a budget change, its limits included, is dated from the next session not yet open. An automation's page adds the last: retiring
  or reinstating it (`retired` and `enabled` false), after the module's check. Paper only.
  **One live exception, off by default:** with `live_arming` true in `config/console.json`, the Live
  page's today tab has an arm switch on each live loop's card: MEIC and the ladder, each further login of
  either, and earnings. One whose module, live switch or login is off is locked with the reason; flies and bwb
  have none. Switching on shows the
  module's own readiness and `DISCLAIMER.md`, then needs a typed `YES` that the server checks again
  against a one-use token for what was shown; it then runs the module's `live_loop --arm --confirm YES`
  (with `--login` for a further login) in the background. Switching off runs `live_loop --disarm`. The console writes no arm record itself,
  never clears the halt flag (arming is refused while it is up) and places no order.
- **packages/review** — the cross-module end-of-day review: one versioned fact set per session, read
  via `cherrypick.core.ledgers` (the single home for per-schema net/risk rules), written only to its own
  store. No credentials, no network, no AI — the narrative is written outside by a scheduled agent.
- **packages/manage** — the daily position-management evaluation of the REAL account: a pure function
  of a broker snapshot (taken read-only by the orchestrator's `manage` verb) and a configurable ruleset,
  giving each trade an action, the rule behind it and its evidence grade, and reading the account as one
  book (beta-weighted delta and theta against bands, an XSP hedge sized when delta leaves its band,
  income candidates sized to the account). **Advice only** — no order path, no credentials, no
  network; read on the console's Live → positions and Live → portfolio tabs. Off until
  `manage.enabled`. The snapshot also carries a read-only copy of every live loop's ledger positions and
  order ids, from which manage keeps the real account's trade records (`trade-records.json`, in its own
  home) for return on risk, and the exit plan of each order placed by hand, once, as it stood at entry
  (`entry-plans.json`, where a trade already open can be added by hand and is marked so), and what was done with each closing order on a hand trade, from the broker's order
  history the snapshot carries (`exit-orders.json`). It also writes an exit plan for every trade in the day's income lists
  (`exit-plans-<session>.json`, from the technicals file the orchestrator hands it), judged by the same
  code as an opened trade.
- **packages/advisor** — the deterministic half of the AI advisor: variants of one saved automation,
  and the scout's candidate automations found on the web. Each is a brief built by whitelist (no run
  figure reaches the model, and the scout's brief holds no suite data at all) and the admission of the
  model's reply into a write-once batch. **It contains no AI**, opens no socket and holds no key: the
  model is invoked by `scripts/advisor_variants.py` (no tools) and `scripts/advisor_scout.py` (web
  search and web fetch; its verifier call web fetch only), outside every package. It imports only core, writes only under
  `data/advisor/variants/` and `data/advisor/scout/`, reaches no broker, writes no config, has no
  output toward any loop and tests nothing itself: the backtest replays and judges each batch.
- **packages/backtest** — the suite's own rules replayed over **licensed vendor history** (ThetaData).
  **The licence outranks everything:** vendor data and every result derived from it stay under
  `~/.cherrypick` and never enter this public repo, a PR, an issue or a published artifact; the data
  must stay purgeable (a marked directory the backup skips). The network is reached by the fetch only,
  the key lives in the keyring only, and a run is a pure function of the local store. A study result's
  long run (by year and by VIX band, with its tail beside SPY's) also reads two public local files, by file and read-only: SPY's daily closes
  from the technicals stock history and the Cboe VIX file. The VIX pass also reads the gex recorder's
  `gex_history.db`, read-only through `cherrypick.core`, to copy its VIX rows into a vendor store's session
  the vendor left without one. No AI, no broker. The
  library screen's trial ledger, plans and adapted copies (`data/library/trials.db`,
  `data/library/plans/`, `data/library/adapted/`) hold hashes, names and, for a copy, its automation,
  never a figure; its results over our own recording sit beside them, with their trades, each with
  its placebo files and its reasons sidecar (`library-<stamp>-<id>.reasons.json`); a candidate's
  re-screen on its long window is a second result beside the first (`library-<stamp>-<id>w`), queued by
  the orchestrator's hand-run `library-rescreen`. Reading the library writes there too: one summary per
  result, in a `summaries` folder beside it (a licensed result's under `results/`, purged with it). The suite's trial
  ledger (`data/ledger/trials.db`) holds each trial's hash, window, tool and name the same way, never a
  figure, and a purge leaves it. One
  write outside its own folders: a Builder run of a signal-entered automation that traded queues its random-entry
  placebo step (`automation_backtest.py run --queue-placebo`), one row on the research queue, and a
  second for its filtered control when a traded arm's signal keeps filters, once its result is written.

`cherrypick.core` is **`packages/core`**, an editable dependency of every package. A user installs with
the root `install.cmd`/`install.ps1`/`install.sh` (a `.venv`, every package, the console, the
supervisor); a developer runs `scripts/dev-install.ps1`/`.sh` (editable, with `[dev]` extras), or
`pip install -e packages/core` first by hand. Core is a library; the runtime stores it writes are
`data/excursions/store.db` (MEIC's priced excursions), written only by `python -m
cherrypick.core.excursions price`, which the orchestrator's `excursions-meic` job runs nightly, and
`data/attribution/store.db` (MEIC's Greek P&L attribution per condor), written only by `python -m
cherrypick.core.attribution price`, which the `attribution-meic` job runs nightly in a time budget
(a first backfill takes several nights; each run resumes). Both read the ledgers and the quote
history read-only and place nothing; a store is the only thing either writes.

Core holds the two adapters a live order can go through, and runs neither: `cherrypick.core.execution`
over `core.broker` (tastytrade), and `cherrypick.core.alpaca` (Alpaca's paper address only, no real
money). Only a paper pair of MEIC or the ladder can use the second. Its command line reads the paper account, and writes only the key and
the designated account number, to the keyring service `cherrypick-alpaca`.

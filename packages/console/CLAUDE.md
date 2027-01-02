# console (unified web UI)

The suite's one web surface: one app over every module's read models — the Live page, the eleven
trading modules (MEIC, earnings, calendars, contango, weeklyput, ladder, automations, and the retired flies, bwb, PMCC, curve, calendars and contango, which ship off by default), GEX,
Charts, Screeners, Compare, Backtest and System — plus the reports. Every module
remains a producer this package reads; it touches none of their code. The dashboards it replaced
survive only at the `pre-console-only` tag, so **no path here touches an order** —
`dry-run-only.test.ts` pins `postOrderDryRun` to the scope probe alone and scans every reader.
[docs/not-covered.md](docs/not-covered.md) lists what the console does not cover.

**The supervisor keeps this running** as an always-on resident job (`console` in
`state/supervisor-jobs.json`), with no clock window or trading-day gate — a read surface only open in
RTH cannot read the session that just ended. Two things are easy to break:

- **The heartbeat is load-bearing.** `services/heartbeat.ts` rewrites `state/console.heartbeat` every
  ~15s and the supervisor restarts the process when it goes stale — the only way a *wedged* event loop
  gets caught. Never make it conditional, and never move it before `app.listen` (a heartbeat written
  before a failed bind reports a console that never came up).
- **`run.py` is a launcher, so node is the supervisor's grandchild.** Anything that stops the console
  must kill the process **tree**; killing only the tracked PID leaves node holding :5070 and every
  supervised restart dies on `EADDRINUSE`.

Unlike the rest of the suite this package is **Node + TypeScript**:

- `shared/` — types shared by server and web (`@console/shared`). The barrel is **browser-safe**:
  the SPA imports it and Vite's dev server loads every module it names, so a Node builtin there
  breaks pages in dev only. Node-only helpers (`paths.ts`) are the `@console/shared/paths` subpath;
  `web/test/sharedBarrelBrowserSafe.test.ts` walks the barrel and fails on a builtin.
- `server/` — Fastify, binds **127.0.0.1:5070** (loopback hard-coded; port via `serve.port` in
  `~/.cherrypick/config/console.json`). Serves the built SPA, `/api/*` and `/ws`.
- `web/` — React + Vite SPA.
- `desktop/` — Electron shell, a **window only**: it never starts the server, so it can never contend
  for the port. Home/port resolution lives in `shared/src/paths.ts` so shell and server cannot
  disagree, and no native module is loaded inside Electron (which keeps `electron-rebuild` out).
- `run.py` — thin launcher (`python run.py dashboard --serve`) so the supervisor never needs the Node
  toolchain. Spawns node with `CREATE_NO_WINDOW`, or every restart under `pythonw` pops a terminal.

## Commands

The one package with a Node toolchain — `pip`/`pytest`/`ruff` do not apply. From this directory:

Commands to run the package, its tests and its lint are in [README.md](README.md#commands).

**Confirming a change reached the page** (a front-end change is confirmed in a browser, not by tests
alone):

- **The running server is `server/dist/index.js`, not your source.** A source edit changes nothing
  until `pnpm build` AND a restart; otherwise you are watching the old build behave perfectly. A
  shared-type change also needs `pnpm --filter @console/shared build` first.
- **`pnpm ui-check` drives real Chrome** — clicks, expectations, screenshots, console errors;
  `--dump <file>` writes the rendered DOM. `--card <title text>` crops `--shot` to one grid card
  that has drawn its chart, and fails rather than falling back to the page.
  `--selector <css>` crops to any element instead (`.mf-slide` is one tab's content).
  `scripts/flies_payoff_post.py` captures the flies payoff card this way, and a person's own
  poster can capture the cards of the External reports page the same way (each section of a report is
  a card titled by its heading, at `/reports/external/<id>`), so changing a card's title text or
  dropping the glyph `--card` waits for breaks those posts. Prefer `--route` over `--click`: every slide is
  addressable, and on the frame `--click` cannot reach a tab (it skips anything inside a `<nav>`, and
  the rail is one).
- **Under Git Bash, prefix it with `MSYS_NO_PATHCONV=1`**, or `--route /flies` arrives as
  `C:/Program Files/Git/flies` and silently checks nothing.
- **For a reader or endpoint change:** capture the affected endpoints from the RUNNING build, then
  build, restart and re-capture. Every data field should be identical and only clock-derived ones
  (`now`, `ageSeconds`) should move. This is the only check that sees past the `withReadOnlyDb`
  fallback below.

## Data rules

- **One request to the internet: the release check** (`readers/version.ts`). GitHub's
  `releases/latest` for the suite's repo, at most every six hours, in the background (a page never
  waits on it), with a generic User-Agent and nothing of the user's. `update_check: false` in
  console.json turns it off. Every other reader stays local; a new outbound call needs the same
  off switch and a line here.
- **Read-only over every other package's data.** Module SQLite stores open with better-sqlite3
  `readonly: true`; JSON state is only read. The sole writable store is `~/.cherrypick/data/console/`.
  Handles are pooled per path and recycled on the file's stamp (`readers/db.ts`), so a module's write
  (a migration included) is seen on the next request; idle handles hold an open file, never an open
  read transaction, so they cannot starve WAL checkpointing.
- **manage's `eval-<session>.json` is read through `readers/evalDoc.ts`**, never with a private
  `readFileSync`: one parse per change (mtime and size), shared and deep-frozen, so a reader copies
  what it keeps and never edits it. A parse that fails is not cached.
- **A reader that states a total and its breakdown reads one snapshot** (`withReadSnapshot`). Each
  statement is otherwise its own transaction, so a total from one query and rows from another can
  straddle a module's write, and a summary's hero would stop equalling the sum of its arms
  mid-session. The snapshot lasts one synchronous read; the summary readers use it.
- **⚠️ `withReadOnlyDb` swallows EVERY throw into its fallback and the request still returns 200.**
  Deliberate (a store may be absent because the module never ran here), but **a broken reader is
  indistinguishable from an empty one**, and a green `vitest` run is not evidence a reader change
  works. It has hidden defects behind a healthy-looking page. So: after changing a reader, hit
  the endpoint on a rebuilt, restarted server and check the payload is populated, not merely 200; and
  where a reader can meet a store whose shape varies (older paper book, live book, fixture), ask
  `sqlite_master` which tables exist rather than naming one and relying on the catch.
  - **`readOnlyDb`** returns `{status: "ok" | "absent" | "failed"}` for a reader whose emptiness is
    meaningful. It is the single implementation and `withReadOnlyDb` a thin wrapper over it — never
    two copies of the pooling/stamping/eviction logic. Migrate per call site; no sweep. Migrated
    readers return their usual empty shape plus an optional `degraded: {reason}` (absent on healthy
    reads and on legitimately absent stores), so a consumer that ignores it is right unless there is a
    defect.
  - **A failed day resolve must narrow, never widen.** `null` from `latestTradeDate` means "latest
    day" and becomes NO date clause — right for an empty ledger, wrong for a throw, which would widen
    the answer to the whole era (289 rows beside a 34-position day). A thrown resolve scopes
    to a day that matches nothing: showing nothing is visibly wrong, showing the era looks plausible.
    The `sqlite_master` guard covers a missing table; this covers schema drift inside a present one.
  - **Reader throws are audible.** Each is recorded per store (path, message, count, last seen),
    logged once per distinct message (repeats counted, not re-logged — the SPA polls every few
    seconds), and surfaced in `/api/health`'s `readers` array; empty is healthy. An absent store is
    not recorded, or a fresh machine would warn about every uninstalled module. `/api/health`'s `ok`
    still means only "server is up", so a watchdog reading it does not fail on one bad column. None of
    this replaces the rebuild-and-capture recipe: a reader can return a structurally empty result
    without throwing.
- **The Config page is the one bounded write exception, and holds no write logic.** Every config edit
  and the halt toggle go through the orchestrator as a subprocess (`python -m
  cherrypick.orchestrator.configcli`, JSON in/out, via `services/configBridge.ts` — the same pattern
  and reason as `auth/suiteBridge.ts`). The guarded-pointer table, byte-span splicing that preserves
  `_note`/`_header` and key order, the timestamped backup and the atomic write all stay in
  `configedit.py`. **Never port any of that here** — a second copy of a live-safety rule is free to
  drift. A save of the automations config is checked there too: the candidate text goes to the
  automations module's `cli check --stdin`, and a config its paper loop would refuse comes back `invalid`
  with the module's message and writes nothing (the page shows the refusal like any other).
  - **The Live page's arm switch is the one write that is not paper, and it ships off.** `live_arming`
    must be a literal `true` in `config/console.json` (unreadable is off), checked on every route
    (`routes/liveArming.ts`), not only by hiding the switch. The loops with a switch are `meic`,
    `ladder`, `meic.<login>` and `ladder.<login>` for each login that module's own config names, and `earnings`; anything else, flies and bwb
    included, is refused before a process starts. A loop known to be off (module, live switch, a login
    not `enabled`) shows its switch locked with the reason; one whose config cannot be read stays usable,
    because the dialog asks the module itself. `--login` comes from the loop's id only.
    `services/liveArmingBridge.ts` is the one file that names the arm verbs: it reads the module's own
    `--status` fresh (never the memoised card readouts), and runs `live_loop --arm --confirm YES`, the
    person's command, never `--install-task`, which prompts for nothing because a slash command stands
    behind it. **No arming logic lives here**: the module decides readiness, refuses, and writes the
    arm record. Rules the route adds, each pinned by `live-arming.test.ts` (and shown to fail):
    the body's `confirm` is the literal `YES` (strict equality, no trimming or folding), the arm needs
    the one-use `dialogId` issued with a readout (spent before anything else is looked at, ten minutes
    at most), the loop must be ready and NOT halted when the confirm arrives (the module's own arm
    refuses under a halt too; the console refuses first, before a process starts), and the readout must hash the same as
    the one the person read (a new open order, a halt, lost readiness is a 409 with the fresh readout).
    **The console never clears the halt flag**: nothing in the arm route, bridge or attempts touches
    `halt-live.flag` or the config editor, and `live-arming-surface.test.ts` scans for it. An arm runs
    in the background (`services/liveArmAttempts.ts`, state in `data/console/live-arming.json`) so the
    person may leave the page: the module's command, then the slash command's own check (the loop reads
    armed today, and for MEIC the supervisor's `meic-live` job, or that login's, is enabled with a future `next_run`;
    the ladder's, on any login, waits for no job).
    A failure reports what a fresh status says, never an assumption: a record that is written but whose
    job never starts says the loop IS armed and nothing is ticking. A console that restarts mid-arm
    resolves the attempt from the status and never runs the command again. The journal records the
    module's own actors (`live-meic-start`, `live-loop-disarm`): neither CLI takes an actor argument.
    `dry-run-only.test.ts` still holds: no order SDK call exists here.
  - **The live tab is the one place `/live/arm` can change, through its own operation.** The general save
    still refuses it. `GET /api/config/live-arm` (`readers/liveArm.ts`) composes the orchestrator's
    `live_arm_options` (the arm MEIC's live loop runs, the arms with a paper twin, and why a change is
    refused right now) with files for the loops it cannot change (another login, the ladder: marked "edited by
    hand", with the reason); `POST /api/config/live-arm` sends `set_live_arm` (the typed `CHANGE ARM`, checked
    here and again in Python) and passes each refusal through with its own status (`not_flat` 409 with the
    blockers, `no_twin`/`unknown_arm` 422, `status_unreadable` 503, `journal_unwritable` 500). Everything is
    the orchestrator's (`livearm.py`): the twin requirement, flat and settled, the journal, only that key
    changing. This package writes no config, arms nothing and never judges flat itself;
    `server/test/config-live-arm.test.ts` and `web/test/configLiveArm.test.tsx` pin it (each guard was shown
    to fail). The ladder tabs stay read-only; the Live page's one write is the arm switch described above.
  - **A trade's intent is answered on the position, through its own narrow route** (`POST
    /api/config/intent`, configcli `intent_set`, `orchestrator.intentedit`), not the general save. The
    route sends a trade key and an intent (`wheel`, `no_wheel`, `pmcc`, `diagonal`, or null to clear) and
    nothing the body adds, checked by shape here (`INTENT_TRADE`: a stable trade ID, or a call's long
    contract; a provisional ID, a put contract and anything path-like are refused before the bridge). The
    orchestrator holds the rules: a trade ID takes `wheel` or `no_wheel` and a long contract `pmcc` or
    `diagonal`, the write is `trades.<key>.intent` and no other byte of the file, a contract held under
    another spelling is reused, and the reply carries the value it replaced so the page can Undo. Advice
    only: manage reads it on its next evaluation. It touches no order, no live gate and not the halt flag.
    `server/test/intent-set.test.ts` and the orchestrator's `tests/test_intentedit.py` pin it (each guard
    was shown to fail). Live › positions puts the question on the card (`IntentStrip`, beside the card, never
    inside its button) while manage's `intent_ask` is open: its options, the verdict under each, its
    suggestion and why, all manage's. A tap saves, the strip says the answer is read at the next
    evaluation, and Undo writes back the replaced value (none for a free label the route would refuse). A
    put whose ID is still provisional, answered on its name, gets no write there and points to Config.
    The opened trade's Intent tab (`IntentTab`) is the same question with each answer beside the verdict it
    would get, the answer held now (a held answer is not offered again) and the config key it is written
    to. It shares the strip's saved state (`intentAnswers`, keyed by the trade and the ask as manage last
    read it), so an answer given in one shows in the other and a stale one drops once manage re-evaluates.
    A trade manage does not ask has no such tab. `web/test/intentStrip.test.tsx` and
    `web/test/intentTab.test.tsx` pin them. Nothing else stages a trade's intent: the wheel tab's chip and
    its "no intent yet" lines only link to the position (`?trade=<ID>&tab=intent&acct=<account>` opens its
    Intent tab, read once and then dropped from the URL), and Config › Intents lists the trades with a link
    and a clear (the narrow save with null, which is how an entry a closed trade left is removed); a name's
    intent is still edited there, staged and saved as the whole `positions` object. A put with no stable ID
    whose name's intent is for another trade is linked nowhere: an answer on the name would replace that
    intent. `web/test/wheelIntents.test.tsx` pins it. Every control on the intent surfaces is 44px on a
    tablet or phone (`max-width: 820px` or a coarse pointer): a link inside a sentence keeps its line and
    gets the hit area from an `::after`, the answers stack at full width whenever the strip is under 520px
    wide (a container query, so a desktop card in a four-column grid stacks them too) or the page under
    560px, an unanswered strip is drawn in the warning amber and an answered one neutral, and the Intent
    tab's buttons line up whatever the verdict above them says. The table view's collapsed row carries an
    `intent?` marker while its trade has a question (`RowIntentChip`), since the strip lives in the opened
    row. It is one block in `styles.css`, and
    `web/test/intentTouchTargets.test.ts` pins what it covers: a new control on these surfaces belongs in it.
- **Attribution is bridged read-only.** `services/attributionBridge.ts` runs core's `attribution list` and `read`, never `price`, so the console cannot write the store or touch an order. MEIC only, paper and live; the page text is in [docs/pages.md](docs/pages.md).
- **Mirror a query, bridge a derivation.** A query can be checked against its source by reading both;
  a derivation with its own validation can only be checked by being the one that was validated. Where a
  module states read semantics but no callable surface for them, mirror them in TypeScript, name the
  module function each answers for, keep the module's rules (pmcc: `None` never means zero — a null
  renders as an em dash, never `$0.00`), and **pin the mirror with a test against the module itself**.
  The current mirrors and bridges, one per module, each with its pinning test, are listed in
  [docs/mirrors.md](docs/mirrors.md). Mirror tests skip cleanly and **visibly** when the ledger or
  Python is unavailable.
- **Paper/live isolation**: every trade payload carries `mode` from its source DB (`paper_trades.db`
  vs the live DB). Mode is never merged across sources or inferred client-side. **Every slide under
  a page's paper/live toggle follows it** — the shared performance slide included
  (`readers/performance.ts::LIVE_LEDGER`); a module with no live book refuses a live read rather
  than showing paper under a live badge.
- **A module's own evidence window is the default.** Reads default to the module's era/study window
  (MEIC's `CURRENT_ERA`, flies' era model); modules with no era column (earnings, suite report and
  review totals) bound to the suite `data_epoch` via `readers/db.ts::suiteEra`, the lever `calibrate`
  enforces. Earlier eras stay reachable through a visible scope control using the shared `"ALL"`
  convention; widening is a stated choice, never the default. Filtering to nothing is reported as a
  filtered-out result, not an empty page. pmcc scopes its arm comparison and weekly A/B to its own
  `CURRENT_ERA` with an era picker (`test/pmcc-era.test.ts` pins the copy to the
  module's), and its performance slide to the same era by the stamp on each row (`MODULE_ERA` in
  `readers/performance.ts`, through `core.metrics read --era`); history stays the full record, bounded
  by its date range. Calendars needs no bound until a second era exists.
- **An account is named with its broker login** (`readers/accountName.ts`): the masked number on the
  main login, `<login> ****1234` on another (`broker.logins`). Every page keys an account by that
  name, so a reader of manage's evaluation or marks never uses the bare masked number: two logins can
  share a last four. The console's own broker session stays the main login's. The rest of the suite's
  per-login state is read per login too:
  - **Quotes:** manage's live marks come from each account's own producer cache
    (`stream_instances`, `instanceCachePath`), never another login's.
  - **Hand trades:** the 0DTE hand view is one card per account.
  - **MEIC's live accounts** (`meicLiveAccounts`: ledger, arm record, `live_accounts` block,
    readiness via `--login`, job `meic-live.<login>`) are the `?login=` of Live → today and their own
    `meic.<login>` rows there.
  - **The ladder's live accounts** (`ladderLiveAccounts`: ledger, arm record, `live_accounts` entry, `--login` on
    every module read) are the `?login=` of the ladder's live tabs and their own `ladder.<login>` rows on Live →
    today. Every `/api/ladder/live*` route goes through `ofAccount`, which answers 404 to a login the ladder's config
    does not name: the main account's figures never stand under another's name. No ladder figure adds two accounts (Live →
    today's total over every loop takes in each, as it does MEIC's), and under `?acct=all` the tabs show the main one and say so. A paper pair is never listed.
  - **System page:** shows each live account's arm, each producer instance's daemon and log.
  - **Model a trade:** models against the account it was opened from.
- **Single source of broker auth.** The console reads THE suite credential (`production:client_secret`
  / `production:refresh_token` under the `cherrypick-broker` keyring service) through Python
  (`auth/suiteBridge.ts`), since Python-keyring targets aren't addressable from Node. **It never writes
  credentials** — the one setting path is `python -m cherrypick.core.auth setup`; the console CLI's
  `set` prints that pointer, `probe` re-validates. A read that
  fails (`auth/login.ts`) is tried again in the background until it gets an answer, and quotes already asked for start
  then; "no login stored" is an answer and is kept until a restart. Scope is detected per process by a dry-run probe, never persisted; a **read-only** refresh
  token gets a loud warning, a warning in the top bar, and every write-oriented function disables
  itself. **No order-placement code path exists here**, and it never touches any module's
  `enable_live_trading`.
- **Detail lives in [docs/reference.md](docs/reference.md):** the Builder's save, groups, backtest, idea-search, settings-grid and variant routes, the changes and costs tabs, the MEIC arm page, the retired advisor loop, the ladder's Live mode, the screen bridge, the preferences mirror and the market-data session. Read the entry before changing one; the rules here outrank it.

## Pages and tables

- **Before changing a page,** read its section in [docs/pages.md](docs/pages.md): the shell grid
  and rail, view modes, each module's tabs and slides, and the book-review surfaces.
- **A font size, weight, corner radius or gap is a step of the shared scales** (`--fs-*`,
  `--fw-strong`, `--r-*`, `--sp-*` in `styles.css`), and a color is a token. Text in the
  interactive blue or the cherry takes `--accent-text` or `--accent-live-text`: the fill colors are
  too dark to read as words. Green and red are a sign (a P&L, a call or put wall), never decoration. `web/test/scales.test.ts` and
  `web/test/tokensComplete.test.ts` fail on a stray in the stylesheet; nothing checks an inline `style`.
- **Before changing a trade or history table,** read [docs/tables.md](docs/tables.md). Money is
  derived on the server, never in a component. Each module on the trade table standard has a
  trade-standard test shown to fail. A server-paged table sorts on the server, never in the browser.

## Package guardrails

Package-specific: **loopback-only serving**; the console
**computes no verdicts** — it renders what the modules decided, and where it mirrors a module's queries
it says so and is checked against them.

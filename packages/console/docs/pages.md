# Pages

## Page index

A user-facing list of every page the rail can open. The source of truth is
`web/src/components/shell/navLinks.ts` (the rail) and `web/src/lightbox/navGroups.ts` (each page's
tabs); this index is checked against them by hand, so change the two files and this table together.
A page the suite has switched off is not shown (see *What is off is not shown* below).

**Suite pages** (the rail's top and bottom sections)

| Page | Route | Tabs | What it is |
|---|---|---|---|
| Live | `/live` | today, positions, portfolio, wheel, pmcc, flies | Real money first: what is open at the broker, the book as a whole, the wheel, and a tab for flies (only while its live switch is on or the loop still holds something). MEIC's live orders are on `today`. `/` redirects here. |
| Reports | `/reports` | morning, eod, external | The morning pack, the end-of-day review, and **External reports**: the tabs people add with a script of their own (`/reports/external/<id>`). |
| Charts | `/charts` | chart, setups | One chart for every symbol (live intraday candles with the recorded sessions' Market Profiles under them, or the technicals daily chart), and the setups the technicals package finds. |
| GEX | `/gex` | gex, iv skew | Dealer gamma by strike for the recorded day, and the IV skew. Reads the market; trades nothing. |
| GEX panel | `/gexpanel` | panel | Experimental, SPX only: a walls panel on the recorded data. |
| Screeners | `/screeners` | two groups, nine tabs. Screens: earnings, signal board, skate. Income lists: puts & calls, credit spreads, time spreads, jade lizards, debit spreads, fair value | The suite's own screens and income lists. The Dolt-backed tabs show a set-up card, not a blank, without Dolt. |
| Compare | `/compare` | scorecard, arms, calendar, portfolio, slices, studies, signals, settings | Every arm and automation scored, every arm side by side, research studies side by side window by window, signals studied on the underlying, and any runs' settings side by side. The scorecard is the orchestrator's `scorecard` (`/api/compare/scorecard`, `readers/scorecard.ts`), passed through. Left off the rail in the simple view. |
| Backtest | `/backtest` | studies, library, queue, sources, runs, data | Research studies and the queue. Fails closed: hidden unless the suite says the backtest feature is on (licensed data). Left off the rail in the simple view. |
| System | `/system` | health, supervisor, data, environment, logs | The suite's own health, read-only. Left off the rail in the simple view. |
| Help | `/help` | guides, faq | The user guide from the checkout's `docs/guide/`, and its FAQ. |
| Config | `/config` | live, arms, modules & symbols, timing & cadence, alerts, position rules, then prefs | The one place configuration is edited, through the orchestrator's config editor. Always lists every toggle. |

**Module pages** (the rail's Modules section, then the Experiments page)

| Module | Route | Tabs | Status |
|---|---|---|---|
| MEIC | `/meic` | today, arms, forest, attempts, positions, history, sessions, exits, regime cuts, performance, report, costs, changes, help | Active; live behind its own gate. |
| BWB | `/bwb` | today, positions, history, decisions, arms, entry vol, live vs paper, performance, analysis, help | Retired; ships off. |
| Earnings | `/earnings` | today, positions, history, decisions, screening, performance, costs, report, changes, help | Active; shows the paper record only. |
| Automations | `/automations` | today, builder, groups, positions, history, decisions, entries, vs backtest, performance, costs, changes, help (12 tabs) | Paper only. The automations are whatever the ledger names; the Builder writes them (a saved one is tested from Backtest › library's Hand-built tab, which its Test it link opens, and shows its readiness chips), and `groups` (every group, or one group by name in the title, staged in the save bar) switches, budgets and groups them; an automation's own page retires it. |
| Ladder | `/ladder` | today, open lots, history, arms, decisions, performance, costs, changes, help (9 tabs) | Experimental. Paper by default; the header's Paper/Live selector (`?mode=live`) swaps today, open lots, history, arms, decisions, performance, costs and changes for the live path's read, which only reads and ships in dry-run and off. Not a tested edge; the help tab lists the verdicts. |
| Experiments | `/experiments` | experiments | The comparison page for the paper-only experiments and the retired modules below. |
| PMCC | `/pmcc` | today, by arm, positions, tracker, history, decisions, arms, performance, costs, help | Retired; ships off. |
| Calendars | `/calendars` | today, plan, positions, history, decisions, arms, policies, performance, analysis, changes, help | Retired; ships off. |
| Curve | `/curve` | today, regime, positions, history, decisions, arms, performance, analysis, costs, help | Retired; ships off. |
| Contango | `/contango` | today, regime, positions, history, decisions, arms, performance, analysis, costs, changes, help | Retired; ships off. |
| Weekly put | `/weeklyput` | today, cycles, positions, history, decisions, performance, costs, changes, help (9 tabs) | Experimental; paper only. |
| Flies | `/flies` | session, summary, forest, timeline, positions, history, books, opening range, attempts, decisions, gates vs control, live vs paper, selector, regime cuts, intraday agent, completion, performance, analysis, costs, help | Retired; ships off. |

The simple view shows a shorter tab list per page (`ModuleNavDecl.simple`); the detail view shows all.
Keyboard: `g` plus the page's key for suite pages, a bare digit for the six modules on the rail,
`j`/`k` for tabs.

The sections below are the working notes for each page. Read the section for a page before changing it.

**Shell.** A grid, not a stack: the brand head and the top bar are row 1's two
halves (what is wrong with the suite, the session in words, the simple/detail view switch, clock; the top
bar is a size container, so under 1010px the session shortens to one word, the clock drops the date and two
problems show instead of three, and on a phone they take a row of their own and show one), the rail and the
content pane are row 2's, the status bar (the fixed futures, the scrolling tape and the suite version last)
is row 3.

The problem list (`shell/HeaderProblems.tsx`) draws only what is in error or warning, errors first: the
console API, its own DXLink session, a read-only credential, a paper loop gone quiet (past its
`freshness_minutes` while the market is open by the suite's calendar, the watchdog's rule), unknown module switches, the watchdog, a yellow or red morning, the stock universe and the flies alert daemon. A part that
is well, idle or loading has no reading and no count, so an empty left side is the good one. What does not
fit folds behind "+N more", which opens the whole list. The universe's problems (`readers/universeAge.ts`,
`/api/universe/age`, polled every five minutes) are there only when the nightly build or its watchlist sync
missed the night the liquidity verdict ran (four days at most), or the sync was refused or did not read back
as sent; a switch that is off is never judged.

The tape (`shell/TickerTape.tsx`, `/api/tape`, `readers/tape.ts`) lists what the streamer's request files ask
for now, options left out, never what the cache still holds, and prices it from the cache in one keyed read
every five seconds. A change is drawn only while the trade's own time (`event_at`) is within 15 minutes: an
index's stored change is reset to 0 overnight, which is not an unchanged market. The fixed futures
(`shell/FuturesTicker.tsx`) stay on the quote socket; under 1320px they drop the percent and color the price,
and under 1100px /GC and /ZB move into the tape. Which symbols are indexes, volatility, funds and sectors is
a list in the reader, so a new fund reads as a stock until it is named there. The speed is
`tape.speed_px_per_second` in console.json, read on every request; the page applies it as the animation's
playback rate, because changing an animation's length moves it to another place mid-lap. The tape stops on
hover, on keyboard focus and on its pause button, and under reduced motion it is one still lap that scrolls
by hand.

The version chip (`shell/VersionChip.tsx`, `/api/version`) is plain while this
checkout is at or past GitHub's latest release, and an amber link to the release notes, "vX · vY
available", once a newer one is out — the one place a release is announced. Past a minute the installed
version is served from memory while git is asked again, so it can trail an update by one poll. On a phone it shows only then.
The rail and its
brand head sit on the page's own near-black, with no rule beside the content; the open tab is a filled
row, and hairlines part the groups on the icon strip. A status chip is a dot and its words: gray while
that part is well, amber or red when it is not. **The rail is the one nav** (mounted in
the shell, on every page; collapsed to a 64px icon strip by default, its own
toggle at its foot — the top bar holds no menu and never opens one). Below 1000px the rail's
column stays the icon strip and an expanded rail opens over the content. The keyboard hints
(`g` + key for suite pages, a bare digit for modules, `j`/`k` for tabs) are in the rail's link
tooltips, built from `navLinks.ts` so a hint cannot outlive its shortcut, and `?` lists them all
(`components/shell/ShortcutList.tsx`, from the same lists).

**Search** (Ctrl+K anywhere, or Search in the top bar; `components/shell/Palette.tsx`, its rules in
`lib/palette.ts`) finds a page or tab the rail would show, an arm or automation (the scorecard's rows), a
study (the studies board) or a symbol (the live feed's and the daily charts'), and opens it. It goes
places and does nothing else. Before anything is typed it lists the last pages opened in this browser.

**Loading.** A first load draws gray blocks in the shape of what is coming (`components/CardWait.tsx`:
figures, a table, a chart, or a whole tab), never a line of text; a table with a fixed head keeps it over
blank rows (`SkeletonRows`). Pointing at a rail link for 80 ms, or tabbing to it, fetches that page's code
and the reads it made when last opened in this browser (`lib/hoverLoad.ts`, `lib/pageReads.ts`). An early
read is used once, by that page, within 10 s, and a write drops it. Live money, arming, the halt flag, the config
lock, System's reads and any read that names a date are never made early.

**Views.** One console pref (`viewMode`; absent means `detail`) switches every module between
`simple` and `detail`. Each module lists its simple tabs in its own vocabulary (`ModuleNavDecl.simple`
in `navGroups.ts`); detail shows every tab; a module that declares no list shows everything in both.
Simple view also leaves Compare, Backtest and System off the rail (`SIMPLE_HIDDEN_PAGES`,
`navLinks.ts`). A bare module URL lands on the view's first tab, a deep link to a tab outside the view still renders
(and the rail keeps it listed while you are on it), and `j`/`k` step through the view's tabs.
Within a page, a column, tile or card is left to detail by marking it `detailOnly` and filtering with
`useColumns` (`components/columns.tsx`); a table declares each column once, header and cell together
(`Column`, `HeadRow`/`headersOf`, `Cells`), so dropping one cannot misalign a row. The Live tables use
it; a column removed from both views is simply not declared.

**Page design tests.** A page or tab earns its place by answering one of four questions: would a
person open it, and for what; is it clear (a short card with a small set of figures beats a row with
too many columns); does it move the user toward their goals (premium income from short puts, covered
calls and credit spreads on the 28-63 DTE monthly, inside their delta and theta bands); or does it
show how an automated loop is working (entering, filling, stopping, earning against paper and
control, anything wrong today). A tab that answers none is developer detail and stays out of the
user's path. The rules that follow from them:

- **One today tab per module** (id `summary`; `/x/session` lands there). It opens with a status line
  saying whether the module is live or paper and, in words, its strategy's tested status
  (`web/src/lib/testedStatus.ts`): verdict words only, never a file path or a research item's number
  (`statusLine.test.tsx`). A module whose latest traded day is not today labels
  the window "last traded" (MEIC's read-window line says that day is the latest session), never as
  today, and a live summary with no row says live has not traded.
  Flow says when a later capture was refused and which checks it failed.
- **Warnings are chips, not caption lines.** A page or card puts its warnings at the top right of its head as `WarnChip`s (`components/WarnChip.tsx`, a card's `warnings` slot), each with a hover card holding the full text; amber is a caveat on a reading, red something that breaks a figure.
- **Wide tables keep a short row in both views.** A column marked `secondary` (`components/columns.tsx`)
  moves to the row's expanded line; money columns (entry, exit, gross, each cost, net) are never split
  (`docs/conventions/money-layout.md`), so a wide history is trimmed on its descriptive columns.
- **The same evidence is shown once.** A module's `arms` tab keeps what Compare does not show (each
  arm's guide, Contango's NAV comparison, Curve's flip divergence, BWB's fire counts).
- **Rail keys are fixed:** MEIC 1, BWB 2, Earnings 3, Experiments 4, Automations 5, Ladder 6 (an off module's digit does
  nothing); Config is `g o`; the Suite header is dropped when Config is all it would hold.
- **Income candidates stay on Live portfolio**, where they are sized to the user's delta and theta
  room, and are not ranked ("top three") because nothing about them has a tested edge.
- **No view of the user's short strikes against the GEX walls.** Walls exist only for the same-day
  SPX/XSP expiry, and the user's shorts are single names and ETFs at 20-60 DTE, so a same-day wall
  would mislead about a monthly strike. It would need a wall built for the monthly expiry to be shown
  to predict something first.

**Experiments page** (`/experiments`, `pages/Experiments/ExperimentsPage.tsx`): a card per paper-only
experiment (PMCC, Calendars, Curve, Contango, Weekly put) built from that module's own summary read:
the status line with the tested verdict and last traded day, all-time net, open now, and links to its
today, open, closed and performance tabs. The module pages stay whole and reachable; the rail opens
the chosen one out under Experiments while you are on it. Flies is a record card on the same page
with its paper and live all-time nets; its tabs stay because it may be reinstated.

**Help page** (`/help`): the user guide in the checkout's `docs/guide/`, so the guide always
matches the code it describes. Two tabs. `guides` holds every page at `/help/<slug>` (its own route in
`App.tsx`, since a slug is not a tab id): a table of contents grouped and ordered by
`docs/guide/README.md`, with a search over titles and headings; the page; "On this page"; and the
previous and next pages in index order. Prose keeps an 88ch line while a screenshot takes the
column's width, and a click opens the screenshot full size. "On this page" drops out below 1300px; below
900px (a tablet in portrait, a phone) the page is one column with the table of contents folded behind
a "Guides" toggle above it. `faq` (`/help/faq`) shows `faq.md` as collapsible rows, with a
filter, expand-all and deep links (`/help/faq#<question>`) that open the row. The server
(`readers/help.ts`) serves only slugs the index lists, and images from `docs/images/` by bare name
(PNG, JPEG, WebP; never SVG). Markdown is `react-markdown` + `remark-gfm`, pinned, with no raw-HTML
plugin, so a guide's HTML is shown as text. Headings carry GitHub's anchor ids, and a link to another
guide stays in the app while a link to any other repo file opens it on GitHub. `tools/check_guide.py`
(CI) keeps the index, links, anchors, images, the FAQ's shape and the quoted commands true.

**Guide links.** A card's ? box, a module's help tab, the Backtest licence flag and the Config page's
halt control end in "Read the guide →" (`components/GuideLink.tsx`), a link to the guide section that
explains the card. The address is a string literal at each call site, `<GuideLink to="/help/live#today" />`,
never built from parts, because `tools/check_guide.py` (rule 2) reads every `/help/<slug>#<anchor>`
literal in the web source and fails when that guide page or heading does not exist, so renaming a
heading breaks the build rather than the link. `web/test/guideLink.test.tsx` pins the rendered href and
that every use is a literal. Link only where a guide section really explains the card.

**System page** (`/system`): the suite's own health, read-only, from the files the suite writes
(supervisor registry and heartbeat, watchdog and its renotify memory, holds, pid files, stamps).
A tile's level is the suite's verdict (a watchdog finding, or the supervisor's own heartbeat rule),
never a second opinion. Two reads go beyond a file, both cached and read-only: `git` (what the
checkout holds; which processes predate their package's newest commit) and one `python -c`
(interpreter and package versions). No control path: restarts and holds stay with `run.py`.
The supervisor tab's jobs table opens on the jobs that need attention (a warn or critical level) and
says so when none does; running jobs and every job are on its filter. A last exit shows the suite's
word for it (`last_exit_class`; a pipeline's is its failed step's) instead of a bare code, with the code
on hover. The page reads the word, never the number: lost data is not a failure, and a source that is down
or has not posted is `waiting`, out of the attention list, until the job's window ends.
The data tab also asks `cherrypick.core` two things (`services/dataEvidenceBridge.ts`): quote-history
coverage (`python -m cherrypick.core.quotehistory coverage`, which reads only through
`core.quotehistory.session()`, so this package holds no SQL against `gex_quote_history`) and
`core.impliedvar check` for VIX9D and VIX, whose refusal (`not_bracketed`) is a reading, not a
failure (`spawnModuleCli`'s `okStatuses`).

**What is off is not shown.** Whether a module, GEX (the `gex-recorder` service),
the technicals cards or a narrative is on comes **only** from the orchestrator's `configcli` op
`features` (`services/featuresBridge.ts`, memoised 15 s and dropped on every config save or halt
toggle; `GET /api/features`; past the 15 s a page is drawn from the kept answer, for up to five minutes,
while a new one is read, and a licence gate always waits for the new one), never from reading the config here — `enabled` already folds in
capabilities like Dolt and Claude Code. Every web rule is in `lib/visibility.ts`; the desk
rows and the default log sources are filtered on the server with the same answer. **Fail open:**
loading, `{ok: false}` or an id the reply does not name all show the thing, with a warning in the top bar on
failure. A Live tab named for a module (flies) follows that module's live master switch,
which the same reply carries as `live`, but only once that loop is idle: it hides on an
explicit `false` AND a read Live Today payload reporting nothing for the loop (no open position,
working or held order, orphan, overdue settlement or attention item; `liveLoopsInUse`). A switch
turned off mid-session must not strand the one page showing what is still open, which Live Today
links to (#422). An unread Live Today keeps it shown, and the account-wide tabs never leave. A direct URL to an off page renders `ModuleOffCard` (why, and a link to Config), never a 404
and never the module. Config always lists every toggle. Calendars, pmcc, curve and contango carry
an `experimental` chip, listed once in `moduleOrder.ts`'s `EXPERIMENTAL_MODULES`. Flies, bwb, pmcc, curve, calendars and contango are retired and ship off, so a fresh install shows each as off until it is reinstated; Live → pmcc is the real account's view and stays.

- **The Dolt-backed Screeners tabs are shown off, not hidden** (the user's choice):
  earnings, signal board and skate (`SCREENERS_NEED_DOLT`). With `features.technicals`
  false the tab renders `pages/Screeners/NeedsDolt.tsx` in place of its content: Dolt not set up
  (`capabilities.dolt`) gets the install steps and the INSTALL link, the switch off points to Config.
  A tab that vanished, or showed an empty table, read as "no data today"; a fresh install was told it
  needed a vendor. Fail open like the rest: unknown renders the tab.
- **The one exception fails closed: what shows the vendor's licensed data** (`FAIL_CLOSED_SLIDES`,
  `isBacktestResultsOn` in `visibility.ts`). The Backtest page itself is always shown: its register
  rows, its queue and studies over our own data are not the vendor's. Its `runs` and `data` tabs and
  Compare's `slices` and `studies` show only results derived from licensed vendor history, whose licence forbids
  redistribution. They are shown only when the reply was read and says
  `features.backtest_results === true`. That is true from setup until the licence's purge date, so
  through the keeping and final-review weeks after its end. They are hidden while loading, on
  `{ok: false}` and when false. Hidden, such a tab leaves the rail and `j`/`k`, and its URL falls to
  the page's first tab once the answer is in; while it is still loading the frame draws nothing and
  keeps the URL (`holdsForFeatures`), so a deep link to an open tab is not lost. A panel that would show such figures elsewhere (a study tile's run, its run
  figures, a queue task's log) asks nothing and says "Withheld" (`lib/backtestResults.tsx`).
  - The server refuses those routes on its own (`featuresBridge.backtestResultsOn`), so the browser
    hiding them is never what keeps the data in.
  - `features.backtest` is a different question: may new work use the vendor (the licence running,
    the key in the keyring). Nothing on the page reads it yet; the builder will.
  - Each guard was shown to fail when flipped (`visibility.test.ts`, `routes.test.tsx`,
    `backtest-routes.test.ts`).

**Module frame.** Every page renders a left rail and a content pane inside the shell. The rail
starts collapsed to its toggle; open or shut is the `navExpanded` console preference. While the suite
halt flag is up the Live link carries a small red dot (named "live entries halted"), on the open rail and
on the collapsed icon strip; it reads `GET /api/config/lock` through the Config page's own query, so one
poll serves both.

**MEIC page, live mode.** Live results are read per arm and per symbol, never pooled. The ledger's `arm`
column is the account tag `live`, so the arm is the registry arm on the trade's filled entry attempt
(`registryArm`, `icArm` in `readers/db.ts`), and the arm list, the arm filter and every group-by read it
there. In live mode the arm and symbol selects open on the configured `live.arm` and `live.symbol`
(else the busiest), the "all arms" and "all symbols" options are gone, and a chip beside them states
the arm's trades and sessions, marked "few sessions" under 20. Paper keeps its arm column and its
all options.

**MEIC's pooled figures are the arms' own.** With no arm picked, every MEIC figure that adds arms
together (today's hero, gauges, legs, breakdowns, gate ledger and entries; the session tiles; the
trade log, positions and history; the sessions tab, the exits and fee drag) leaves out the set-apart arms
(`meicSetApartGroup` in `@console/shared`, `pooledScopeSql` in `readers/meic.ts`): the sampling arm `control` and the past advisor arms
`advised:<experiment>`, each trading hundreds of condors a session against the arms' handful. Today
names what it left out on a line under the hero (`setApart`, control and the advised arms each one
line), and the by-arm card keeps each on its own row, marked "set apart", footed to that line as the
other rows foot to the hero. The sessions tab says so on a chip. A picked arm, set apart or
not, reads alone. Reads that are one block per arm (the forest, the arms tab, attempts, costs) keep
every arm. Sessions are built from `ic_trades` under the page scope: `daily_summary` has no arm column.

The Overview's suite totals and curve (`services/report.ts`) count MEIC's arms alone, from the
review's `pooled` block, as the review's row does (split from the arm rows for sets before fact set
v11).

`registry.ts`'s `MODULE_FRAMES` and `navGroups.ts`'s `NAV_DECL` are full `Record`s over `ModuleId`, so
a page added to `moduleOrder.ts` without both does not compile.

- **The rail is static data (`lightbox/navGroups.ts`), not the manifest.** Manifests are `lazy()`, and
  `renderToString` (every test here) emits the Suspense fallback, so the rail and breadcrumb live
  outside the boundary — that is what lets `routes.test.tsx` assert which tab a URL resolves to.
  `ModuleFrame` compares the two tab lists at runtime and says so **on the page** on a mismatch.
- **A renamed tab keeps its old id as an alias**, resolved before the first-tab fallback
  (`/flies/exits` → `divergence`); a fall-through looks like a working link showing the wrong page.
- **The rail's order is a decision, pinned by `navLinks.test.ts`**: Live first, the
  market reads (Reports, Charts, GEX, Screeners) above the modules, the modules
  live-capable first (`TRADING_MODULE_ORDER`), then Research and the suite's own pages, Config last.
  Inside every module the tables group (positions, history) follows the today group.
- **A tab change is a handoff, not a remount.** The frame body stays mounted, the slide subtree is
  keyed with a 120ms settle, scroll resets explicitly, and `Shell` keys its outlet on the module
  segment, not the whole pathname (or every tab change refetches the module).
- **Motion means something changed, and each effect is written once** (`styles.css`, the `--t-*` steps).
  A border fades under the pointer (150 ms). The keyboard's focus ring is one global rule and appears at
  once; a page adds none of its own (`web/test/motion.test.ts`). The underline of a `TabStrip` slides to
  the picked tab (200 ms). A live value flashes for 650 ms, on the few figures that call `useTickFlash` or
  `useFlashOnChange`. A light goes round a card (`Beam`) only while its job runs now: the running tiles of
  the Backtest queue and studies. With reduced motion set, none of it moves, and a running tile has a plain
  blue edge.
- **Nothing opens an overlay; cards link to pages.** A card with a denser form sets `to`
  (`GridCard`/`StatTile`): title and ⤢ link there **carrying the current query string** (mode, date,
  arm, era). Dense tables are rail pages (flies' `tables` group), reloadable and shareable.
  `routes.test.tsx` requires every `to="/<page>/<tab>"` in the web source to resolve to a declared tab;
  `pnpm ui-check --route /flies/session --links` follows every card link in Chrome.
- **A card's tone comes only from the sign of a number or a flag a writer already set** — the
  no-verdicts rule applied to pixels. Since a chart draws absent/threw/empty alike as a flat zero,
  `StatTile` renders a null as an em dash with no tone and `Spark` refuses to draw under two points.
  (`thin` is used because the module stamps it; console-side thresholds like `dragPct > 30` are not.)
- **A chart in a grid cell measures itself** (`lib/useMeasure.ts`): hand-rolled SVGs are written at
  `width = 1150` and scaling is not reflowing. The fallback stays 1150 for SSR and first paint.
- **Animations are deferred, not removed**; frame components ship with none so that work starts
  neutral.
- **No ragged rows.** A tile row is 6 or 12 tiles through `components/performance/TileGrid.tsx`,
  whose columns follow the card's width and always divide the count; plain `.stats-grid` auto-fit
  leaves a half-empty last row. Cards of uneven height go in `.cards-pairs`, ordered so each pair
  matches, and a block that explains another card's number goes inside that card under a
  `.card-subhead`, not in a short card beside it.

**Reports** (`/reports`) holds the morning pack (`packages/overview`) and the EOD review
(`packages/review`) as tabs, and the reports a person's own scripts write (the External reports tab, below); each of the first two renders its own page component unchanged, so neither report gains
a second place its shape is decided. The tab is in the URL (`/reports/eod`) because reports get sent, and
`/morning` and `/review` redirect rather than 404.

- **The morning report is tabbed** (`?view=`, `pages/Morning/brief.ts`): Brief (the default), Risk,
  Tape, Charts, Options, Calendar, Note. Charts leaves the strip when technicals is off, Note when the
  narrative is; any other `view` reads as Brief. Each card is on one tab only. The session picker sits
  in the title row, and long tables (hot options, earnings) show their top rows with "show all".
- **Brief** (`pages/Morning/MorningBrief.tsx`) is the morning on one screen: the phase with the pack's
  own reason, each gate as a chip, the deployment score beside it as record-only; four tiles
  (pre-market, gamma, vol curve, expected move) that open their block in a lightbox (`?detail=`, the
  Backtest page's `CardLightbox`, stepping through the four); the profile levels and the next three
  calendar dates side by side; and the sector board as one strip. Its figures are the pack's; it only
  groups and orders them. It folds on its own width: tiles 4 → 2 → 1, sectors 11 → 6 → 4.
- **The EOD review is one summary table** (`pages/Review/summary.ts`): a row for each module that
  closed a trade, carried a position or could not be read; every other module shares the "No trades"
  line beneath it. A row opens to its arms, largest net first, three then "n more"; the first row
  starts open. **Needs attention** comes first, and each line naming a module with a row links to it
  (a provisional session names each module carrying positions). The era's totals sit last, folded to
  one line of nets until opened. There is no suite total, by design. Capital at risk leaves the table
  first as it narrows, then the note and the arms' bars, then return.
- **Market profile, prior session** (`ProfileLevelsCard`, fact version 6, `shapeProfile`): the pack's
  `profile` block as it states it, one row a symbol linking to that session's detail under its chart
  (`/charts/chart?symbol=…&tf=15m&day=…`); an unmeasured symbol shows its reason, a malformed untested-POC
  entry is dropped, and an older pack has no card.
- The Morning tab also shows `packages/technicals`' report (`data/technicals/report-<session>.json`,
  `readTechnicals` in `readers/overview.ts`, `pages/Morning/TechnicalsCards.tsx`). **It is the last
  report dated strictly before the pack's session** — a same-day report was written after that
  close and would show the morning what it could not have known. A test pins the `<` and was shown to
  fail at `<=`.
- Its leaders and scan matches link to the technicals chart, which is on the Charts page.

**External reports** (`/reports/external`, the third Reports tab; `pages/External/ExternalReportsPage.tsx`,
reader `readers/externalReports.ts`, route `GET /api/external-reports`, types `shared/types/externalReports.ts`)
draws whatever a person's own scripts wrote to `data/external/<id>.json` (`docs/guide/external-reports.md`),
with no source named in the code: the file says its own title and source.

- **The tabs follow the files.** An *overview* tab lists every report (title, source label, `as_of`, a
  fresh or stale badge, and each invalid file with its reason), each row linking to that report's own
  tab at `/reports/external/<id>`. A new file adds a tab and a removed one takes it away; there is no
  config. The strip is the page's own, not the rail's: the rail is static data (`navGroups.ts`) that
  `ModuleFrame` checks against each manifest's slide list, and a tab list that depends on the server's
  files cannot live there without breaking that check. The rail has the one `external` entry; the
  report tabs route through the same frame (`App.tsx`, `ModuleRoute`'s `forced` module and slide).
- **A report's tab** shows the title, a stale badge when `as_of` is older than `stale_after_hours`, the
  source and age, the one-line summary, and each section as its own grid card titled by its heading: a
  table section as a table (null cells are a dash, never 0), a text section as plain text. Every card
  carries a small glyph so `ui-check --card "<heading>"` can capture it.
- **Bars.** A table may carry `bars: [column index, ...]` (schema 1, optional): those numeric columns get
  an inline bar beside the number, scaled by the column's largest magnitude (`barScales` / `barPercent` in
  the page). A column with any negative value gets a zero line in the middle, negatives drawn to its left
  in `--neg` and positives in `--pos` (both defined in each theme); a null cell has no bar and a column of
  nothing to scale has none. The bar is `aria-hidden`: the number stays in the cell as text. Both
  validators refuse a bar on a column holding text or past the last column (shared cases). The Discord
  text card ignores the hint. A list of positions, not a per-column object, because tables are positional.
  A column object may instead carry `bar: {scale: [min, max], track, own_column}`: a fixed scale (a value is
  drawn against its own side's end, the zero line off the middle when the scale is lopsided), a grey track
  (`--track`) and a bar column of its own after the number. `show_source_foot: false` drops the card foot
  (a hidden svg then stays as the capture mark); the overview still shows source and `as_of`.
- **Presentation hints** (schema 1, all optional, `lib/externalFormat.ts` and the `Section` component).
  A column is a string or `{label, align, format, tone, width, stack}`; a cell a scalar or
  `{value, text, tone, suffix, marker}`; a row an array or `{cells, emphasis}`; a section may add
  `numbered`, `key` and `footnote`. Formats (`money`, `compact`, `int`, `percent`, `signed`, `decimal`)
  are pure functions checked against the `formats` table in `external_report_cases.json`, which the
  Python module (what the Discord card prints) is checked against too. `percent` takes the percent number
  itself (56 is 56%). Tones are theme tokens (`external-tone-*`: `--pos`, `--neg`, `--warn`,
  `--text-muted`, `--text`), so they read in light and dark. A stacked column draws one bar per row from
  an array of numbers, its segment labels as a legend in the header; segment colours are `--stack-1..6`,
  defined on `.external-card` from existing tokens (the console has no separate categorical palette). A
  segment that has any value is kept at least 3 px wide (`stackWidths`). Every figure stays in its cell
  as text and the bars are `aria-hidden` or carry the shares as a title. Rows are a step tighter than a
  full-page table, as the old flow tables were. Invalid hints make the file invalid with the place named.
- **An invalid file** gets a tab listing every reason and none of its content; a deep link to an id with
  no file reads "No such report" with a link back, not an error.
- **Validation** is the reader's: each file is judged against `packages/core/cherrypick/core/schemas/
  external_report.schema.json`, the same file `cherrypick.core.external_report` reads, by a small
  interpreter of the subset that file uses (`readers/externalReports.ts`). `external_report_cases.json`
  (in core's test fixtures) is run by both languages' tests so the two validators cannot drift. Files
  over 512 KiB are refused unparsed. The folder is `data/external/` (`config.paths.externalDir`).
  Read-only; the console never runs a script.

**Charts** (`/charts`, `lightbox/manifests/ChartsLightbox.tsx`) — two tabs: one chart for every
symbol, and the setups watchlist:

- `/charts/chart?symbol=/ES&tf=5m` (`pages/Chart/OneChartPage.tsx`; its rules, pure and tested, in
  `chartRoute.ts`, `web/test/chartRoute.test.ts`) is one chart. `symbol` is the profile store's
  spelling (a future with its slash, a cash symbol or stock as itself; `/ES` when absent), and `tf`
  picks the source, each view keeping its own reader and nothing merged across them: `1m|5m|15m` the
  intraday view, `1d` the daily view (both below). The header holds a symbol box (any name; the
  suggestions are the live symbols and every charted name), a chip per live symbol, and the four
  timeframes. A live symbol (`liveEntryFor`: the four cash symbols and the futures map's products)
  opens on 5m, any other on 1d (`resolveTimeframe`). A timeframe that cannot draw the symbol stays on
  the header, disabled, its reason the tooltip: intraday names what the feed carries; daily says the
  technicals feature is off, the symbol is a future, or the report job charts no such name
  (`dailyReason`). A symbol neither view can draw gets both reasons in place of the chart. The tab is
  never hidden; with technicals off it loses only 1d. `/charts/intraday?product=ES&period=15m`,
  `/charts/technicals?symbol=X`, `/charts/profile?symbol=X&sessions=N` (and the older
  `/reports/chart?symbol=X`) redirect here, product and period becoming symbol and tf, technicals
  becoming `tf=1d` (SPX when it named none), profile becoming `tf=15m` with its `sessions` as `days`,
  every other key carried (`movedChartUrl`). Every link to a chart in the console is built by
  `chartHref(symbol, tf, extra)`, the one place the URL is spelt; `web/test/chartLinks.test.ts` fails on
  a hand-built `/charts/...?` link anywhere but the redirects.

- The chart's **sessions panel** (`SessionsPanel` in `pages/Profile/ProfilePage.tsx`; its own keys
  `days=10&composite=5&measure=&day=`), under the intraday view for the symbols the `profile-bars` job
  records (`isProfileSymbol`: SPX, SPY, NDX, QQQ, /ES and /NQ), is the recorded sessions' Market
  Profiles side by side, oldest left (5, 10 or 20 days: further back than the candles over it, which
  load at most seven), a composite of the newest 5, 10 or 20 at the right with its POC and value
  area drawn faintly across every column, and a table of each session's POC, value area, value against
  the prior session (higher / lower / overlapping, by the value areas' outer edges, `valueRelation`),
  initial balance, range and, for a future, its contract. The bars are the `profile-bars` job's
  (`GET /api/charts/profile-bars`, `readers/profileBars.ts`: regular session only, minutes folded into
  5-minute bars, which keep every period's rows); the profiles are built in the browser by
  `lib/marketProfile` (docs/mirrors.md), on one row grid for every column (`rowSizeFor`, the symbol's fixed size). A session that holds only
  some periods (the oldest, cut mid-day by the feed's 8,000-bar cap; a half-day) is labelled with them
  (`partialPeriods`), not shown as a full day. Today, and any session the job has not recorded yet,
  comes from the symbol's live 15-minute candles (a future's contract from the futures map), marked
  "live" and joining the composite; live bars are used only after the newest recorded bar
  (`buildView`). A live bar on a weekend makes no session, nor, for a cash symbol, one on an NYSE
  holiday: the holidays are core's calendar (`GET /api/charts/market-holidays`,
  `services/marketHolidaysBridge.ts`, the ET year before, of and after today, memoised for a day), and
  a future keeps its holiday sessions, which it really trades. While the calendar loads, or if its
  bridge fails, the weekend rule alone applies. The intraday chart's profile overlay picks its sessions
  the same way. An empty store says the job has not run, and the live sessions are still drawn.
  - **Session detail** (`?day=YYYY-MM-DD`, `SessionDetail.tsx`): clicking a column or a table row
    opens that session full size below the chart (clicking it again closes it): every TPO letter, the
    first hour's letters and bracket in the accent colour, the POC row in amber, single prints and
    tails marked in the margin, the open and close, a hover per row with its letters' period times
    (`periodStart`) and volume, and the session's facts (value area, IB, extensions, poor or tailed
    extremes, volume POC). All read off the profile the column drew.
  - **Measure** (`?measure=time|volume`): volume redraws each column and the composite by volume at
    price, the volume POC in amber; the tinted value area stays the time-based one. Offered only when
    the symbol carries volume (never SPX or NDX); for those a note under the chart's header says why
    and names the symbols that have it.
  Chart only.

- The chart's **intraday view** (`tf=1m|5m|15m`, `IntradayView` in `pages/Intraday/IntradayPage.tsx`;
  its own keys `profile=on&sessions=5&hide=&show=`) is a live chart over the console's own DXLink
  session, extended hours included (`market/candles.ts`), for the futures and four cash symbols
  (`symbol=SPX|SPY|NDX|QQQ`, `CASH_INSTRUMENTS`, each its own DXLink symbol). A future's contract is the futures ticker's, from `state/futures_contracts.json`.
  - **Market Profile overlay** (`profile=on` by default; `pages/Intraday/profileOverlay.ts`): the
    newest sessions' TPO histograms behind the candles (value area brighter, POC amber; see
    Histograms below) and price lines for the newest session's POC, VAH/VAL, IBH/IBL and the prior
    session's pPOC/pVAH/pVAL, with a readout line above the chart. Every line is named on the price axis and in a legend under the chart
    (`LINE_LEGEND`); colour says the level (amber POC, accent value area, grey IB), the stroke whose
    it is (the prior session's dotted), and a test fails if a line loses its label or two kinds look
    alike. POC and the value area are always drawn; IBH/IBL, pPOC and pVAH/pVAL are buttons in the
    legend that show or hide their lines and axis labels, kept in `?hide=ib,ppoc,pva,npoc,on`; the composite lines are the one group off by default, shown by `?show=comp`
    (`OPTIONAL_LINES`). **nPOC** lines are untested POCs: for the symbols the `profile-bars` job
    records (SPX, SPY, NDX, QQQ, /ES, /NQ; `recordedProfileSymbol`), each of the last 20 recorded
    sessions' POC that no later bar, overnight included, has reached (`untestedPocs`, the mirror of
    `core.marketprofile.untested_pocs`), over the recorded bars (`/api/charts/profile-bars?hours=extended`)
    plus the live candles after the newest of them. The newest and prior sessions are left to their
    own POC lines. A level outside the visible price range is not autoscaled into view; the readout
    line lists every untested POC instead. **ONH / ON POC / ONL**, futures only: the overnight
    session's high, POC and low (18:00 the evening before to 09:30 ET, `overnightProfile`, the mirror
    of `core.marketprofile.overnight_profile`, from the live 15-minute series, which carries extended
    hours). The overnight shown is the one under way, or the one before the newest session
    (`overnightSession`: from 18:00 it is the next day's, a weekend reads Friday's), also in the
    readout. **cPOC / cVAH / cVAL** (off by default, `?show=comp`, both switched together;
    `compositeSessions`): the composite of the five newest recorded sessions, today excluded while it
    trades so the levels hold still through the day, from the recorded bars (`buildComposite`),
    amber and blue in sparse dots, also in the readout. What the chart is, how the profile is built and what each line means sit in
    the card's help box (the ? beside its title), not under the chart. An index's zero-volume bars
    are left blank rather than drawn along the bottom. Built from the 15-minute series (subscribed alongside whatever width is
    drawn; seven days of history, so the prior session is always held) through `lib/marketProfile.ts`,
    a mirror of `cherrypick.core.marketprofile` pinned to the shared fixture (docs/mirrors.md). The
    regular session 09:30–16:00 ET for every symbol; a future's overnight is left out. Rows are the
    symbol's fixed `rowSizeFor` (the sessions panel's and the morning pack's), or for another contract
    `defaultRowSize` of the oldest bar held, so they stay put while the series is open. SPX and NDX
    carry no volume, so theirs is time only. Chart only; no module reads it.
  - **Histograms** (`?sessions=1|5|10`, default 5, the newest included; `recentProfiles`): the
    newest session's rows grow leftward from the pane's right edge, its longest row 22% of the pane,
    so it stays in view at any scroll. Each older session's rows grow rightward from its first
    regular-session bar on the chart (`sessionAnchors`), all on one count scale so their widths
    compare, a full session's longest row spanning 60% of that session's width at the current zoom. The newest is the profile the lines read; older ones come
    from the recorded bars by the sessions panel's `buildView` where the store keeps the symbol, else
    from the live 15-minute series, and one on another row grid is left out. A session older than the
    drawn candles reach is not drawn (5m and 15m load 16 days, enough for ten sessions; 1m loads four days, capped near three
    days of futures bars), and
    the readout says how many of those asked are drawn and why fewer. Picking 5 or 10 frames the
    chart from the oldest session drawn to the newest bar (again while more of them arrive, never on
    a later bar); picking 1 returns to the opening view.
  What the feed does, as
  `scripts/probe_candles.py` measured it, and the rule each finding set (`server/test/candles.test.ts`,
  each case shown to fail):
  - `X{=1m}` comes back labelled `X{=m}`, so events are matched by the parsed period, never by the
    string subscribed.
  - History is one snapshot, newest first, between SNAPSHOT_BEGIN and SNAPSHOT_END. It is buffered
    and sent whole (`replace`), and so is a re-snapshot after the feed resubscribes.
  - The snapshot ends with a REMOVE sentinel that has no prices; no bar without a full positive OHLC
    is ever drawn.
  - The bar in progress is re-sent under its own time, so a live event replaces the bar at `t`.
  - Series are viewer-gated with a 30s linger, like quotes, and resubscribe from the newest bar held
    after a feed rebuild. The axis is ET (`etTickMark`). The library marks a new day on the first bar
    of each UTC day (a cash open, or 19:00/20:00 ET on a future); that tick carries its own ET
    weekday, date and time ("Fri 13 09:30"), never the UTC date, and ET midnight is the date alone.
    A view with no day change in it would have no date at all, so the status line names the span
    in view ("showing Thu Nov 12 18:00 – Fri Nov 13 16:55 ET", `visibleSpanLabel`), following
    scrolls and zooms.
- The chart's **daily view** (`tf=1d`, `TechnicalsView` in `pages/Morning/ChartPage.tsx`) draws
  `data/technicals/charts/<X>.json` (`readers/technicals.ts`). Offered only while the technicals feature
  is on. The symbol becomes a file name, so the
  reader accepts only ticker characters; a test sends `../` and was shown to fail with the pattern
  loosened.
  - Its arrows are ONE entry/exit setup family at a time (`?setup=`, `?side=long|short|both`,
    `packages/technicals/docs/setups.md`): entries, exits labelled with the reason, an open-position
    chip, and the lines the rule reads. Longs amber, shorts pale ("short" / "cover"), so a short's
    entry is never read as a long's exit.
    The rule text is the package's, never restated here. Where `volumeSource` is set (SPX: SPY) the
    page says so on every setup (`web/test/chartPage.test.tsx`, shown to fail when hidden).
    Levels are `?levels=ours|all|off`: our own swing levels (the default), those and our grid's high
    and low ("With grid"), or none; never the setup lines. Each is drawn from its own date and kept
    out of the autoscale. **Nothing of an outside source's is shown**: a frozen capture beside today's bars reads as
    current. A saved `?levels=vendor` link falls back to the default (`web/test/chartPage.test.tsx`). Entry and exit arrows are both amber: an arrow marks an event, and green
    or red would read as a gain or a loss.
- `/charts/setups` is the setups watchlist (`pages/Setups/SetupsPage.tsx`, `GET /api/technicals/setups`
  over `charts/setups-index.json`): recent entries and exits, or open positions, long and short,
  each symbol linking to its chart with the setup and side selected; nothing on it is vendor data. Shown only while the technicals feature is on. The page filters and sorts
  and splits a position into entry and exit lines; every value is the package's. "Move" is close to
  close and never called P&L, and nothing ranks a signal's quality. "Tested edge" swaps in the
  study's confirmed rule's rows (`tested`), which overlap the setup rows and are never shown with
  them. The page is cut to `optionsTradable` names by default whenever the file carries a label
  (`names=all` is the way out). With no label it cuts nothing, because an unknown flag would empty
  it.

**Screeners** (`/screeners`; `lightbox/manifests/ScreenersLightbox.tsx`) — nine tabs in two
groups, `screens` and `income lists`. Our own screens first: the earnings calendar, the signal
board and skate. Then the income lists: short puts, covered calls and credit spreads, one tab each. 
- **Jade lizards** (`JadeLizardTab.tsx`, `JadeTrade.tsx`, `jadeRows.ts`): technicals' `jade-lizards` list
  (`jadelizards.py`) through `readJadeLizardList` in `readers/incomeLists.ts`
  (`GET /api/screeners/own/jade-lizards[?day=]`), each row joined by put strike to manage's
  `screen_fit[sym].jade_lizard` for the evaluation's first account. One row per name, in that account's form
  (`readAs`); a name with no judgement reads cash-secured (as its put spread under that menu) and is marked `not sized`, and is never counted as
  fitting. What each test hides is counted once, under the first, with its switch beside it: no form fits the
  account (manage's form is not on the list, or its hold is over the free buying power; manage itself never
  checks a put spread against it), earnings before expiry, too thin, loses money above the calls, leveraged funds, and the least kept
  above (a slider, `?least=`). The form menu chooses what is counted; it hides nothing. The picked trade
  (`?pick=`, `?way=` for its other form) has the graph at expiry, both forms, the money and the order in
  words. Every dollar is the builder's `trade`, after the opening fee (list version 8); an older day shows the reader's figures before fees, no graph, and no word on what is lost above. With none left, `closest` names the one a
  single test hides: first one that loses above or keeps too little, then thin, earnings, and the account.
  Orders are by name, loss, buying power or expiry, never by credit or return. Not behind Dolt. **No tested
  edge**: item 140.
- **Debit spreads** (`DebitSpreadTab.tsx`, `DebitTrade.tsx`, `debitRows.ts`): technicals' `debit-spreads` list
  (`debitspreads.py`) through `readDebitSpreadList` (`GET /api/screeners/own/debit-spreads[?day=]`), beside
  manage's `debit_spread_budget` for the evaluation's first account, the account the jade lizards are sized
  to. Laid out as credit spreads. "Fit" is said only of spreads within that
  amount after the fee with no report before expiry, and not while a search or the fund switch hides some. A row carries every width; `lead` picks the widest that passes the leg bars
  and whose cost after the opening fee is within `dollars`, equal to it included. None fitting leads with the
  narrowest, `over budget`; no evaluation or an unknown amount leads with the narrowest, `not sized`, never
  hidden for cost and never said to fit. The amount is manage's and is not set on the page. What each test hides
  is counted once, under the first, with its switch beside it: cost (`?size=all`), earnings before expiry
  (`?earnings=all`; an unknown date stays, marked) and leveraged funds (`?leveraged=hide`). The picked spread
  (`?pick=`, `?width=` for another strike sold) has the graph at expiry, every width, the IV rank against the
  rule's with both volatilities, the money and the order in words. Every dollar is the builder's `trade`, after
  the opening fee (list version 9); an older day shows figures before fees and no graph. With none left the page
  lists every spread the switches hide with its cost against the amount and its reason, and links `lastFit`, the newest of
  the 30 earlier sessions where one fit that day's own amount with
  fees counted (a day before list version 9 is passed over, so there may be no link). Orders are by name, cost or expiry, never by what
  a spread can make. Behind `NeedsDolt`: the setups come from the history store. **No tested edge**: items 17
  and 172 failed.
- **Time spreads** (`TimeSpreadsTab.tsx`; manage's README, "Time spreads"): the day's
  calendars and diagonals on the names whose front week is priced rich to the back month, unsized,
  from `scripts/fetch_time_spreads.py`'s file through `readers/timeSpreads.ts`
  (`GET /api/screeners/time-spreads[?day=]`). Broker reads only, so no Dolt card. **No tested edge**: item 54
  failed, so the chip beside the title (`TimeHead`) stays in every state, and the rows are in name order, never
  by the front/back IV ratio, theta or the estimate. `timeRows.ts` holds the cuts, `TimeTrade.tsx` the picked trade.
  - **What is left, and why**: each spread is counted once, under the first reason that hides it: can lose more than
    the limit after the opening fee (`?risk=all` brings them back), too big for the account by manage's sizing
    (`?size=all`), then two that start off: loses if the share stays put (`?flat=hide`) and leveraged funds
    (`?leveraged=hide`). The limit is the reader's own (`maxLoss.time-spreads`, `?loss=`), from $300. One the
    account did not size is never hidden for size. `?structure=` and `?direction=` choose the list, so what they leave out
    is not counted as hidden.
  - **One row a name**, by its cheapest spread shown; `?pick=` is the name and `?spread=` a spread of that name, dropped
    when another name takes the row's place. The money is the row's `trade` (manage's `timespread_terms.py`); a day
    scanned before it existed shows figures before fees, says so and has no graph.
  - **A day with none** shows why each name has none, the names with the highest ratio, and the last
    day that had some. `history` counts the names with a spread on each of the 30 scans up to the day shown.
  Live, portfolio shows the same rows sized to the account
  (`TimeSpreadsCard.tsx`, manage's `book.time_spreads`), under the income card.
- **The income lists are OURS only**: no outside source is shown and there is no source toggle. All three tabs read `technicals income-lists`' file through
  `readers/incomeLists.ts` (`GET /api/screeners/own/:list[?day=]`); the reader and page decide nothing.
- **Refreshed through the day** (`readers/listRefresh.ts`, `RefreshChip` in `IncomeParts.tsx`): with no `?day=`, the four
  lists above built by `technicals income-lists --intraday` are shown while they are newer than every recorded day, and
  give way to that day's recorded list once it is there. `days` never holds a refreshed day; `refresh.day` names it, and
  the day stepper puts it in front. A `?day=` always reads a recorded list. Manage judges only recorded lists, so a
  refreshed one carries no fit, no cash needed, no amount for an account and no exit plan, even when that day has an
  evaluation. The times come from the supervisor's job registry. `refresh is late` is the watchdog's
  `screeners.refresh` warning for today, read from its last run and never judged here. On a day with no recorded list
  to come (an early close, or a day gone by whose list never arrived), or while the market calendar cannot be read, the
  chip reads `refreshed list`. No time already past is named as still to come.
- **The exit plan** (`ExitPlanBox.tsx`) is on the picked trade of every option list and of the time spreads: where to
  take the gain, where to cut the loss, the last day to hold it, and the most it can lose as a share of the account.
  Manage makes it (`exitplan.py`), by the code that judges the open trade. `readers/exitPlans.ts` reads
  `manage/exit-plans-<day>.json` by the trade's options and shows none made from another build of the list; a time
  spread carries its own. Nothing here works one out: a trade with no plan says so, an older scan's levels included.
  The box always says the exits limit losses and have no tested edge. A short put starts at `Premium only`;
  `Willing to own` drops the stop and is not saved.
- **Short puts and covered calls** (`OwnListTab.tsx`, `IncomeTrade.tsx`): our options-tradable universe, the
  strike nearest 16 delta (put on the cycle monthly, call on the monthly 30-45 days out), at the
  working price. **The rows are in name order and are never ranked by credit or yield**, and the "no
  tested edge" chip beside the title (`IncomeHead`) is never removed while the list shows: the rule is the least-bad
  cell of two studies that found no edge (`cherrypick.core.incomerules`). `?list=calls` picks the second list.
  - **What is left, and why**: each reason a name is hidden, its count and its switch. A name is counted once,
    under the first that hides it: too thin (`?trade=all` brings them back), earnings inside the trade
    (`?earnings=all`), does not fit the account (`?fit=all`, only when manage judged the session), leveraged funds
    (`?leveraged=hide`, off by default), smallest credit (`?premium=`, remembered per list, read after fees), then
    the name search (`?q=`). An unknown date, an unquoted option and an unchecked strike stay shown, marked, and
    an unchecked one is never counted as fitting. On a margin account the words say margin, not cash.
  - **The names**, beside the one picked (`?pick=SYM`, else the first). Cash needed is manage's `screen_fit` figure
    for the account, so it agrees with the fit. A chip every row would carry is said once in the card's head.
  - **The picked trade**: the row's `trade` from the file (version 6), one contract to expiry after the opening fee,
    drawn through the builder's own points and never worked out here. A list built before it shows the credit
    before fees, says so, and draws no loss. Fair value and the skate block sit only here. Copy copies the order
    without a price; the page sends nothing.
  - **Skate** (#994; `SkateLine.tsx`, `skateRows.skateLens`): the list's own session's run
    (`GET /api/screeners/skate?day=`), never another day's. A row gets a chip only when the band's pick passes every
    soft limit; the picked trade shows the strike, its rates and the run's own `soft.all` and `both_sides`, or why
    there is none. `?skate=by-expiry` picks the other band. It changes nothing about the list's rows, filters or
    order, and links to the Skate tab.
  - **Names that never made the list**: the builder's `dropped` counts in plain words.
- **Credit spreads** (`CreditSpreadTab.tsx`, `creditRows.ts`, `CreditTrade.tsx`, `readCreditSpreadList`): the
  chart setups' fresh entries as spreads, built by `technicals creditspreads.py`, in the puts & calls tab's three cards
  (`IncomeParts.tsx` holds what the two share). A long setup is a put spread, its mirror a call spread, on the 30-45
  day monthly (a later one is said once at the top when every row is on it). The short is nearest 0.40 delta and the
  pick is the widest long giving 30-40% of the width, before fees. **"No tested edge"** (item 17) stays in the header in
  every state. Rows are by name; no order is by credit or its share.
  - **What is left**: thin, earnings, no width paying the share, over the loss limit and leveraged funds, each setup
    counted once under the first. Thin and the limit judge the rule's pick, so a setup without one is never called
    either; brought back, it shows the closest width, marked. The side switch (`?side=`) and the rule menu
    (`?selection=`) choose the list, so what they leave out is not counted as hidden.
  - **The loss limit** is the most one contract can lose at expiry after its opening fee: `?loss=`, else the display
    preference `maxLoss.credit-spreads`, else the file's `rule.credit_spreads.max_loss` (its
    `rule.jade_lizards.max_loss` on an older file; no limit where it names neither). It filters this page and
    nothing else. `?narrow=show` reads a setup over it by the widest narrower spread that fits, is not thin and pays at
    least the rule's smallest share; such a row is marked, since it can pay more than the rule's largest.
  - **The picked spread** (`?pick=<symbol>-<side>`): the builder's `trade` for one contract, drawn at expiry, and every
    priced width once, the rule's own included. A width (`?width=<long strike>`) changes this card, not the list. The
    widths are measured from the 0.40 delta short, so a rule that sells another strike has none. A list built before
    version 7 shows its figures before fees, says so and draws no graph. Copy copies the order without a price; the
    page sends nothing.
  - A session built before the list, or without the history store, says so (`built` false), apart from a day with no
    setups and a day whose setups are all hidden. Behind `NeedsDolt` (`SCREENERS_NEED_DOLT`): the setups come from the
    history store.
- **Fair value on the income lists** (income-lists version 3; `fairText` in `OwnListTab.tsx`): the price against
  the session's DCF estimate from the fair-value file, on each spread card and in the picked trade. A `†` marks
  one the builder flagged; a name with none says why. **A model estimate, tested 2018–26 with no edge**, and it
  never orders a list.
- **Fair value** (`ValuationTab.tsx`, `ValuePick.tsx`, `ValueInputs.tsx`, `valueRows.ts`, `readers/valuation.ts`,
  `GET /api/screeners/valuation[?day=]`): the file `packages/fundamentals` writes each session
  (`cherrypick.core.valuation` on the annual statements). Every figure and verdict is the builder's. Names are
  grouped by its `reach` (`groupOf`), each counted once: below value reads "under the estimate", within history "it
  has done this before", beyond history "more than its best of five years", and a name with no value "no estimate".
  Each group has a show switch (`?hide=`, `?none=`); a search (`?q=`) looks in every group. `?view=pmcc` keeps PMCC's
  configured symbols (`readers/pmcc.ts`). **No order is by the gap** between price and estimate: least asked first
  (`ask`, the margin needed over the best year), most asked first, or A to Z, each within its group. A row shows
  the margin needed against the best year, and a flag only where it could change the answer (`NOTES` with a `chip`);
  the picked name (`?pick=`) lists them all. It has both needs against each reported year, the estimate's range and
  the price with no good or bad color, the forecast, and the sum to a value per share (`addUp`: one unit, rounded
  so the lines add up; leases, preferred shares and minority owners only where there are any). Each input and its
  source opens in a dialog (`?sc=`). Reasons for no estimate are put in words by `noEstimate`; an unknown one shows as
  written. A name the model never prices, such as a fund, has no share price in the file and reads n/r. **"No tested edge"** stays beside the title
  whatever the tab shows (tested 2018–26). Behind `NeedsDolt`.

  **The earnings tab** (`pages/Screeners/EarningsCalendarTab.tsx`,
  `readers/earningsCalendar.ts`, `GET /api/screeners/earnings[?day=]`) is the earnings calendar,
  laid out like the vendor's: grouped by day, with its columns and filters.
  - **Data:** the reader renames `technicals earnings-calendar`'s per-session file and decides
    nothing.
  - **Defaults:** strong reads, very liquid, optionable, US, the next 7 days, each with its escape.
  - **Windows:** they count from today (New York) on the newest calendar, and from the calendar's own
    session on an older one.
  - **Grouped rows keep their order**, so the table does not sort.
  - **Kind has its own column** (credit or debit, each a neutral chip), ahead of the spread, whose
    cells stay on one line each.
  - **One read, ours:** direction and strength are ours (Bearing), the tooltip naming the close they
    are as of; IV rank is the broker's. The vendor's values stay in the file and the reader never
    reads them, so nothing here shows or filters on them (a deliberate choice).
  - **A standing note** says the suggested spread has no edge in history. It is never removed while
    the column shows.
  - **The spread as read:** the reader joins the latest `screener-greeks/earnings-legs/` reading
    taken OF the calendar shown (`calendar_day`, as the income tabs match `list_date`).
    `fetch_screener_greeks.py measure` snaps the targets to listed strikes, quotes them at 11:30 and
    14:30 ET, and judges them by the income tabs' leg bars. The cell then shows the listed strikes,
    the price, its share of the width, the max loss, and liquid or thin. A "Liquid trade" filter
    (default on) hides a thin spread; an unread one stays, with its targets.
  - **The opened row's reaction chart** (`EarningsReaction.tsx`, `readers/earningsHistory.ts`,
    `GET /api/screeners/earnings-history/:symbol`) reads the name's
    `technicals/earnings-calendar/history/<SYM>.json`, written by the nightly
    `technicals-earnings-history` job. The stats strip sums the reports shown (the toggle below)
    that have a chain. Per past report: the
    expected move as a whisker (the full ATM straddle over the prior close, as the broker shows it),
    the reaction day's close as a bar, its high and low, and its open; the upcoming report's whisker is
    the row's full straddle (the row's expected move over 0.85). The last 12 reports show by default,
    with 8 and all one click away. A date only Yahoo had is marked `*`. With no file the chart says so.

  **The signal board tab** (`SignalBoardTab.tsx`, `readers/signalBoard.ts`,
  `GET /api/screeners/board[?day=]`) reads `technicals board`'s per-session file and decides nothing:
  bullish then bearish lists in the file's order (count, then symbol), each name's side tags only, a
  tie never listed. A minimum count (2 by default; 1 and 3 one click away), sector and symbol
  filters. Approximate methods carry "≈"; the note names what is not counted and that the board is
  not a tested signal.

  **The skate tab** (`SkateTab.tsx`, `skateRows.ts`, `readers/skate.ts`,
  `GET /api/screeners/skate[?day=]`; technicals' reference, "The skate screen") reads the newest scheduled run of
  `fetch_screener_greeks.py skate` (`market-report/screener-greeks/skate/<session>/<HHMM>.json`;
  a `*.trial.json` is never read) and decides nothing: rates, gap, yields, the hard and soft verdicts
  and each band's best expiry are `technicals.skate`'s. The reader keeps, per name-side and band,
  the file's best and the pick leg at that best's own expiry and strike (~0.3 MB of a ~4.5 MB run).
  - **Hard filters hide, soft thresholds mark.** A row is the band's pick on its best expiry, shown
    only when the leg's `hard` is true; `soft.all` is a pass/miss chip, and "passing only" is the
    one way it narrows. Default order is history minus implied, widest first.
  - **Both sides** is the file's own `both_sides` flag for the band (`technicals.skate.mark_both_sides`: the
    name's best call and best put both pass every soft threshold), shown as a chip on the name's cards. The tab
    reads it and never works it out from the sibling row (`skateTab.test.tsx` fails if it does); a run without
    the field (an older one) shows no chip.
  - **The band selector** (fixed / by expiry) drives the rows and the ranking; the other band's
    best strike and premium a day sit in a quieter column ("same" where both pick one strike).
  - **Stated, never empty:** no run, an unreadable run, an incomplete run and the run's `problem`
    each say so. The note says the gap is a history estimate until the forward record (step 4).
  - "vs spot" is the strike against the quote's spot, a display figure: the band is set on the
    band day's close, so a name that has moved can have its pick at or through the money, and those
    top the gap sort.
  - **The forward record** (`SkateRecord.tsx`, `readers/skateRecord.ts`,
    `GET /api/screeners/skate/record`) sits below the table and passes through
    `data/technicals/skate/record.json`. Its own route, not a field on the run payload: it is one
    file for the screen, not a session's. `decision_grade` and each band's `passes` are the file's,
    never worked out from the z scores (`skateRecord.test.tsx` fails if they are); a non-boolean
    `passes` is "no verdict stated". No pass tone before decision-grade, the test stated in words
    from the file's `test`, and a missing or unreadable file said plainly, never zeros. `record.db`'s
    rows are not read.
**The arms tab's risk columns** (#994; `pages/Compare/compareColumns.tsx::riskColumns` over
`GET /api/analysis` → `readers/analysis.ts::readArmsRisk`) — each arm's `core.analysis` reading beside
its paired comparison, under its own header ("risk, own window"): where it reads from (`read_from`:
its first entry, marked, where that comes after its window opens, else its era where its module's
breaks name one, else the suite window, with its sessions), peak risk (its header names the span,
"at once" or "in one session", where every arm shown shares one, else neither; each figure's title
gives its own), net over the
largest peak, drawdown over peak, the block-reordered 95th percentile, net without the top 10%, the
current session run and the slippage breakeven. Read from and peak risk sit in the row; the rest in
the open arm's line. The two reads stay separate: `core.compare`'s scope and the risk reading's window
differ wherever an arm's era break and its module's era are not the same, so the risk columns never
repeat a net, sessions or drawdown
beside the row's own. `pages/Compare/joinRisk.ts` finds an arm's row by its tag, which is the arm
alone (`core.analysis` groups by arm); no row, or more than one, is a dash, never a guess. A module whose risk read
fails is named in its section, and a failed risk read leaves the comparison standing. Fields are
PICKED from each module's reading (`riskRow`), never computed; each module read is the one its
analysis tab memoises. The analysis reads are ASYNC (`services/moduleCli.ts::spawnModuleCliAsync`,
the same parse as the sync spawner) and run all eight at once: a cold read costs the slowest module
(~3 s, MEIC), not their sum, and never holds the event loop; the paper read is prewarmed beside
`/api/compare` and served stale for up to an hour while it refreshes (a live one never is), and the method note says while it is still loading. A second request for a ledger being read
waits on the same subprocess. Every other bridge still spawns synchronously, holding the whole server
for its subprocess; a slow one should move to the async spawner too. In live mode the arms tab is the
live arms' risk alone (`pages/Compare/RiskTable.tsx`), since a live arm has no control to pair with;
off modules are hidden with their failures. `/compare/risk` redirects to `/compare/arms`.

**Compare's portfolio tab** (`/compare/portfolio`, `pages/Compare/PortfolioTab.tsx` over
`GET /api/portfolio` → `readers/portfolio.ts` → `python -m cherrypick.core.portfolio read`) — one
chosen arm per module held together, plus any backtest arms, a bridge.
- **Resolving arms:** each paper or live arm resolves to its module's ledger, schema and era as the
  calendar's do, so its nets are the calendar's cells. An arm the console cannot resolve is named
  beside core's own failures.
- **Backtest arms:** `GET /api/portfolio/backtests` lists what `backtest read portfolio-sources`
  finds: each Builder automation's runs (the picker offers the newest per automation) and each
  study result whose arms carry engine trades. A backtest arm's key is `bt:<source id>#<arm>`; the
  server resolves the id against that listing, so no path the listing did not name is read. A
  licensed source is listed and read only while the results gate (`backtest_results`) is open, and
  the reading then says it holds one. A backtest arm counts from its run's first session, and with
  one chosen the floor (the earliest session read) is the earliest chosen run's. Arms are labelled
  `<arm> (backtest)`.
- **The window:** the filter panel's window group: the suite window (the default, from the floor),
  while every chosen arm trades (core's `shared`), the last 20 sessions (weeks when weekly), or any
  from and to. It is kept in the page address (`?from=&to=&last=&compare=`) and passed to core, which
  resolves it; a chosen window wins over a backtest's earlier start. The picker card says the window
  and its sessions, marked thin under core's minimum.
- **By window:** "read it again over" its two halves or as long before it adds core's `compare`
  rows as one card above the others: sessions, effective arms, combined drawdown, what combining
  saves, combined net, the highest correlation among pairs with enough periods together, and the arms
  with no closes. A row with nothing to read says why. A half's or the earlier window's name reads
  every card over it.
- **Risk held at once:** core's `open_risk`: each session's peak of the max loss open across the
  chosen arms (a ledger record's `capital`, a backtest trade's `risk`), the median, 95th percentile
  and worst of those peaks, and the five worst sessions with each arm's part. Trades with no
  recorded max loss (flies' books; Builder runs from before `risk` was recorded) are named and the
  card says it is a floor. No account is passed, so the tiles are dollars only.
- **The picker:** its default (`control`, else a module's first arm its config still holds; an arm it
  no longer holds is offered marked `(history)`, never as the default) is a starting point, not a
  judgement. pmcc's `control` is retired, for one.
- **Labelling:** every figure shows its periods. Thin rows are dimmed and carry no tone, and
  equal-risk scale factors are shown per arm.

**The arm list** (`components/performance/ArmList.tsx`). Every arm under where it stands, from
the `standing` the performance and analysis reads both carry (`readers/armStatus.ts::standingsFor`), and
`GET /api/performance/:module/standings` gives alone to a page that only labels arms:
`trading`, `retired` (still configured, opens nothing new; earnings' date from its strategy report's
`retired`, automations' from each automation's `retired`, every other module's `enabled: false` with
no date) and `history` (the registry no longer names it, folded until shown). History outranks retired; an unreadable registry or report makes an arm trading, never hidden.
Each row gives sessions, trades, net, the deepest fall by session (`underwater.max`) and the worst
session, all from the reading. On pmcc's performance tab (`armLink` given, no arm picked) it stands
in for the per-arm cards and each row opens the arm's page (`/<module>/arm/<name>`, framed as
performance); pmcc has no analysis tab, and `/pmcc/analysis` reaches performance. pmcc's list is its current era's arms, the era its performance read is scoped to. On every other module's analysis tab it is the picker: a row
picks the arm shown below (`?an-arm=`), and the tab opens on the first arm still trading
(`openingArm`), never a history arm. At 768 the heads shorten and the name wraps after its last
colon; on a phone the figures sit under the name, with net beside it.

Weeklyput's performance tab lists its arms the same way (`WeeklyputArms`), between its cycle reading
and its per-cycle tiles, each row opening `/weeklyput/arm/<name>`; while the read has not answered,
or names no arm, the card says so. Its cumulative chart draws one line per arm, since two arms finish
cycles on the same expiry. It has no analysis tab either, and `/weeklyput/analysis` reaches
performance.

**An arm's page** (`components/armpage/ModuleArmPage.tsx`) puts the arm's standing under the path
back (`StandingLine`): its chip and what it means for the arm. Its record leads with a strip of five
(`ArmStrip`): closed net, open at its mark, the two together (marked net, before closing costs), the
deepest the two fell below their high, and its sessions (every session the loop ran, and how many had
a close). The marked figures come from one replay (`core.excursions.armmarked`), so they reconcile:
ladder prices each held lot at the fund's minute bid; automations prices each held structure at its
own recorded mark, at mid, the one its excursions read, and values each close as it lands. A
position never marked while held adds nothing until it closes, and the fall's note counts it; one
held now with no mark, or whose entry time cannot be read, leaves open and marked net as "—", never
a partial sum. `core.metrics read` names the strip each group gets (`strip`): `marked` where it marks
the arm, `by_session` for a module that holds nothing past the close (`core.ledgers.holds_overnight`;
MEIC and flies), where open reads none and the fall is closed, by session. A module that holds
positions and does not yet mark its arms whole gets neither and draws no strip: a fall by session
alone reads $0 for an arm that sank between closes. Under the strip the reading's tiles leave out its sample and net, which the strip carries.
Its cumulative chart stops an arm's line before the first session holding a trade with no recorded
net (`first_unscored` from `core.metrics read`, `firstUnscored` on the group), and a line under the
chart names the arm, that session and how many trades lack a net. The drawdown chart and the regime
card's running net stop before the same session, each with its own line saying so; the drawdown's
figures and the regime tiles still read every session. Its cumulative card draws the drawdown
under the running net, on the same dates (`UnderwaterCard`, `core.analysis.underwater` through
`core.metrics read`): the fall below the highest net so far per session, with the current, deepest
and typical (median episode) falls and the mean calendar days from a high to a new one over the falls
that recovered. An arm that never closed a session below its high gets a line saying so, not a chart
of a flat zero. An arm with a trade whose net is not recorded gets the chart only if it fell before
that session, never the "Never below" line, and always the line saying where the chart stops. Under it, "Which days made money?" lays the arm's sessions out as a calendar
(`SessionCalendar`, `core.analysis.session_calendar` through `core.metrics read`): a row a weekday, a
column a week from the arm's first entry, each cell the day's closed net and each week's net along the
bottom. A session the loop ran that closed nothing reads $0, a holiday reads closed, an early close
carries ½, and a day with no record of a run reads a dash. A session the loop made no pass in for over
half an hour of the regular session (`core.analysis.loop_gap`, from the loop log's `ran_at`: the host
down, the loop stopped) has a dashed edge, reads partial where it closed nothing and never $0, and
says the gap in its title. A module that keeps no loop log (MEIC; `loopLog` false) cannot tell a quiet
session from an unknown one, and the note under the calendar says so. In earnings, which holds positions
overnight, a cell also carries `● N held` where positions were open at that session's close
(`ledgers.held_by_session`: one read of each position's entry and exit, by the as-of rule of
`OPEN_AS_OF_READERS`), so a $0 day that was carrying
risk reads so; the note explains the mark once. It is display only: the metrics still count the sessions with a close.

On MEIC's sessions tab the net is split by short-call delta, wing width, weekday and entry hour in one
card. A bucket holding under 2% of its cut's
trades is too small to read beside the others (`foldThinBuckets` in `lib/power.tsx`): it has no row, and
a line under the table names it with its trades and sessions. A cut left with nothing to compare is one
line at the card's foot (`powerNote`). On MEIC's sessions, performance and attempts tabs the era's reads
wait until the page knows its era (`ready`), so each runs once and nothing is drawn, dropped and drawn
again; a card still waiting holds about its own height (`components/CardWait.tsx`).

The analysis slide's first section on the page is "the run", so it does not repeat the reading's
"the record".
An automation's own page carries its readiness chips at the top right of the line that names it
(`ReadinessFor`: a finished explore run of it as saved, a pinned reference, its skip labels covered
today), each a `WarnChip` whose card holds the detail; they wrap under the path on a narrow page.

An automation's own page (`pages/Automations/AutomationRecord.tsx`) takes the same three pieces from
the automations module's performance read: `StandingLine` under its path back, the arm strip
(`ArmStrip`, marked) leading "what it did", and the drawdown (`DrawdownCard`, the same
`UnderwaterCard`), a full-width card under the tiles. An automation that holds positions and closed
nothing in the read window has no group; its strip comes from the read's `held` block instead
(`heldGroup`): closed $0.00 ("nothing closed in this read"), its holdings at their marks and their deepest
fall. `held` is the live book, whatever start the read was bounded to, and core sends it only for a
read with no end date and no era scope, which is every read the console makes of automations. It
reads the current measurement era by session; the drawdown tile reads the automations line by trade,
so the two can differ. Neither shows until the performance read has the automation. Its drawdown
chart stops where its net stops being recorded, as on an arm's page.

**A modelled close is marked wherever it is counted** (`components/ModelledMark.tsx`, over
`MODELLED_KINDS` in `@console/shared`, core's four kinds in its order): a chip on a row naming each
kind it carries ("⚑ floor", "⚑ stand-in" for a near leg priced on a stand-in quote, "⚑ bounded" for a
far leg beyond the stored band, "⚑ last-spot" for a replay settlement on the last stored spot; the ⚑
alone on a phone), a flag on a card counting each kind (with a warning first in its ?), and a note in
words under a table holding a marked row, since a touch screen has no hover. Only a floor settlement
leaves a total: totals give the P&L without the floor closes beside the whole net, which stays the
figure, and count the other kinds with no figure (beside other kinds the note says "without the N at
a floor"; the history's totals chip counts the floor alone): the history footer (over the dates the URL names), the groups' "net,
all" (each group's row, and the group's own), the by-arm net and the group's
net P&L tile (`floorFoot`). Drawdowns (the count in a tile's foot too, `modelledFoot`), costs, the
premium card, the strip, drawdown by session and every analysis card give the flag and the count only. The strip and drawdown by session count from
their own current-era read (`modelled` on the metrics group), the analysis cards from the arm's
(`modeled`), the rest from the all-time automations line. The today tab and today's conditions card
mark them too (below and under the automation's page).
The paper-against-run reading counts them on both sides: an automation's "mean trade" tile keeps the
whole means and gives each side's mean without the floor closes, and how many it leaves out, in its
foot, with the flag; the vs backtest table chips a row whose paper or run has one and flags the card,
its warning in the ? rather than a note, and its mean columns stay the whole means.

**The slides fit the screen:** `.pf-layout` and `.pf-sec` are one `minmax(0, 1fr)` column, so
a card is never wider than the page at 768 or 390; a wide table scrolls inside its own card.

**The performance slide's shape cards** (`components/performance/PerformanceViews.tsx`, from
`GET /api/performance/:module`). Every figure comes from `core.metrics read`; the cards only draw it.
A paper reading, and the paper calendar's nets, are kept two minutes, then served stale for up to an hour while it refreshes, a failed
read never kept, and the tabs' default reads are prewarmed; `core.metrics`' live reading is never served
past the two minutes. The excursions and their nets are a read of their own
(`GET /api/performance/:module/excursions`), one row per closed position, with a memo of their own,
stale-served in both modes. The slide asks for them and draws them once its swings section is scrolled to
(`SwingsSection`); an arm's page asks with `?arm=`, which sends that arm's rows and the other arms as bare
points. The exit-reason tally is kept until the ledger is next written.
They show on an arm's page, or on a module's performance tab once one arm is picked. With none
picked, the tab says to pick one, except where it lists the arms (pmcc): each row opens a page.
- **Rolling · 20 sessions:** mean net per session and Sharpe per session over the last 20 sessions.
  The window restarts at each era start, so the chart has one line per era. An era under 20 sessions
  draws no line and says how far it has got ("18 of 20 sessions"). Caveat breaks
  (`partial_session`, `gex_surface`) are not restarts.
- **Cumulative net by regime:** the arm's running net over a ribbon of each session's market trend
  (`core.marketregime`'s uptrend / range / downtrend, from SPX daily bars before the session). A
  session with no label is drawn as unmeasured, never as a trend, and the tiles give net per session
  under each label. The regime describes the market; it gates nothing. The running net stops before
  the first session holding a trade with no recorded net and says so; the ribbon runs to the last
  session.
- **Session nets and the tail:** the session nets binned, with the sessions the CVaR averages
  shaded. Core gives the count and the cut, so the band is exactly the CVaR's tail ("6 of 67
  sessions"). Report-only. Under 20 sessions it says how many it has.
- **MAE/MFE:** every closed position's worst and best point from entry to close, for every module,
  through one verb (`services/excursionsBridge.ts` → `python -m cherrypick.core.excursions list`),
  over the metrics read's own window and tagged by the record's arm. Each position carries its basis.
  A position core cannot price (no usable mark, a structure it does not price, a session before the
  quote history) is counted under its reason and never drawn as a 0; an arm's page counts that arm's
  own. Ladder's lots are read from its minute snapshots at the fund's bid. MEIC's condors are priced
  from the quote history, minutes for a whole ledger, so core reads MEIC's from the store its
  nightly `excursions-meic` job writes (18:30 ET); a condor closed since that run is counted as not
  priced yet. On an arm's page the card still reads the whole tab: that arm's positions are drawn in
  colour, with their hover, over every other arm's in one faint layer (one path, not an element per
  position), and the median tiles say they are all arms'.
- **Worst open loss against net:** this card sits under the MAE/MFE card. Each position's MAE is plotted
  against its net from the same ledger. The two are joined in core (`core.metrics mae-net`, which reads the positions on stdin) on the position id, with core's
  MAE quarters. A position with no trade of that id is counted and said, never given a net.

**Compare's calendar tab** (`/compare/calendar`, `pages/Compare/CalendarTab.tsx` over
`GET /api/calendar` → `readers/pnlCalendar.ts`) — every arm's settled net per session as a Mon–Fri
month grid with a weekly total, filterable by module and arm, a day drilling to the arms that
traded it. The nets are `core.metrics`' own `session_nets_dated` (the performance tab's series, read
async through `readModuleMetricsAsync`, every module at once), over the SUITE window: a calendar says
what happened each day, not what an arm's evidence says, so it is not era-scoped and says so. The
component only adds days and weeks up. A week that straddles two months draws the neighbouring
month's days dimmed, so every row adds up to its total; a month's own total counts only its days.
An arm in a day's detail opens to its trades (`GET /api/calendar/trades` → `readPnlTrades` →
`python -m cherrypick.core.metrics trades`), fetched on click. That command shares `read`'s one
record read in core, so the rows sum to the cell. The table says "does not reconcile" if they
do not: on paper that can be a trade that closed since the calendar's kept reading, and it clears when
the calendar next refreshes; one that stays is not expected. The arms, calendar and portfolio tabs follow the page's paper/live toggle;
the arms tab's paired comparison is paper only, and in live it shows the live arms' risk alone. A trade with a position id opens to its excursion
(`GET /api/calendar/excursion` → `services/excursionBridge.ts` → `python -m cherrypick.core.excursions
read`), a bridge: best and worst with their times, the exit, the basis named (a gross path and a net
one are not the same line), and a "does not reconcile" chip if the leg-built endpoint ever misses
the recorded gross. The Performance MAE/MFE card reads the same pricer over every position
(`core.excursions list`), so the two always agree. Beneath the
excursion sits the position's trace (`pages/Compare/TradeTrace.tsx`, `GET /api/calendar/trace` →
`services/traceBridge.ts` → `python -m cherrypick.core.trace read`), also a bridge:
- **Entry attempts,** with how the fill was found (`linked` / `matched` / `review`).
- **Flies live:** its order trail.
- **Management runs,** each marked as done or considered and naming the gate that held it.

A part a module does not record says why. It is never an empty table.

**Compare** (`/compare`, `lightbox/manifests/CompareLightbox.tsx`, `pages/Compare/`) — every arm of
every module beside its control, over `GET /api/compare?scope=era|all` (`routes/compare.ts` →
`services/compareBridge.ts` → `python -m cherrypick.core.compare --json`). A bridge, not a mirror:
the intervals, paired differences, t bounds, sign tests and projections are `core.stats`'
(`server/test/compare-bridge.test.ts`, `web/test/comparePage.test.tsx`).

- Field names stay the bridge's snake_case, verbatim (`shared/src/types/compare.ts`). A schema other than
  1 is refused, never half-rendered; every failure is `{ok: false, error}`, never an empty table.
- An arm the module's config does not hold (a past advisor book, an arm deleted from the config) is
  history (`core.registry`): marked `history` beside its name, read on its own, with no control.
- Memoised on every module's paper ledger, each module's registry file (an arm added or deleted moves
  what is history) and the New York session (a break
  dated ahead binds from its own date). A bad `scope` is a 400 and never runs the bridge.
- **No verdicts.** Tone comes only from a number's sign; interval ends, the t bound, the sign-test p
  and the projections are never toned, and a test fails on any verdict-like class. A null is an em
  dash, never `$0.00`.
- **Size-normalised beside the dollars.** In dollars a session, a capped arm beside a large control
  reads as size: MEIC's capped books sit $22k–$31k behind a control taking ~270 entries a day against
  their ~6. So each arm also shows `net / entry` (entries per session beneath) and `net / $100 risk`
  (on the capital `core.ledgers` records per trade: max loss or buying power, as the module's ledger
  states it), and each pair shows `diff / entry` and `diff / $100 risk`. These are the bridge's
  `per_entry` / `per_100_risk` paired blocks, keyed and windowed as the dollar pair. A ledger with no
  recorded capital (flies) shows a dash there, never zero, and a partial record says how many trades
  carry one.

**Backtest** (`/backtest`, `lightbox/manifests/BacktestLightbox.tsx`,
`pages/Backtest/BacktestPage.tsx`) — the research register, the queue and `packages/backtest`'s
replays over licensed vendor history, the ONLY place those replays appear. The page is always shown;
its licensed pieces fail closed (above). `GET /api/backtest/overview` and
`/api/backtest/runs/:id` (`routes/backtest.ts` → `services/backtestBridge.ts` → `python -m
cherrypick.backtest read overview|run --id`, async, memoised 30 s; the overview, the full set's progress,
the studies board and the library's two reads are then served stale for up to an hour while they refresh
(`AsyncMemo`), a failed read never kept, and are prewarmed, while a Declare or a Save acts on a library read at most 30 s old) each 404 with the unknown-API body
unless the features answer says `backtest_results: true`; a run id is checked against the runner's shape
(`BACKTEST_RUN_ID` in `@console/shared`) and anything else is a 400 that spawns nothing. A bridge,
not a mirror: every check, the paired interval and `no_exposure` are the module's.
Tabs (`studies` first, and the landing tab, then `library`, `queue`, `sources`, `runs`, `data`;
an old `validation` link opens `data`, and `slices` is on Compare): `studies` (`pages/Backtest/StudiesTab.tsx`, `GET /api/backtest/studies` →
`services/studiesBridge.ts` → `python -m cherrypick.cli hypotheses-board`, open to every reader:
the register's words are public, and while the results gate is closed the orchestrator takes a
licensed result's notes and grid out itself and marks it `withheld`; a study's report, likewise open,
is refused by the orchestrator as withheld for a study with a licensed result): what we
tested and what we found. A mosaic (`pages/Backtest/StudyCards.tsx`): one tile per
hypothesis-register item, in progress / declared / finished / observations order, the study with a
task running now as a large tile first. A finished tile's big word is the register's status, with
"2 pass · 5 fail" when the newest result's arms disagree; an in-progress tile shows its step and one
segment per queue step; a declared one what it expects; each carries stale (a replay correction since
the result) and its window, read from the result, and provisional, read from the register's row (its
outcome says so: an earlier study read the data, or the holdout was small). Each also carries a blue `forward` (or
`replay + forward`) chip when its register row's `forward` block judges it, a muted `replaced → #N`
when another item replaced it, and a muted `replaces #M` on that successor (`StudyMarks`, from the
board's `judged_on`, `superseded_by` and `supersedes`); on a tile or row the text is on hover, and in
the lightbox each is a hover card (`WarnChip`) linking the other study. A tile whose newest result names a
runner run (a study script's own label is passed over) also draws that run in brief,
from one `GET /api/backtest/summaries?ids=` read for the board (`read summaries`): each arm's
running net as a thin line, the arm with the highest mean drawn over the rest, and that arm's
"$xx.xx / session" with "best of N" (control left out of both while it trades on another scale,
and never the arm named while another arm has a mean). The board's words never wait on it. Group
chips filter (`?group=`); **This week** (`?group=week`, `pages/Backtest/StudyWeek.tsx`,
`GET /api/backtest/studies/digest?since=` → `services/studyReportBridge.ts` → `cherrypick.cli
study-report --since`) shows the studies with a result or a finished step since Monday, newest
first, under their verdict counts and the ones that gave no reading; the counts are the
orchestrator's. A tile opens a lightbox (`?study=`, so back closes it; Esc,
← → and a swipe step through the tiles in layout order) with six tabs. **report** (
`pages/Backtest/StudyReport.tsx`, `GET /api/backtest/studies/:study/report` → `study-report
--study`, fetched on open): what the figures say, what to do next (each suggestion with the figure
that prompted it), the gates the study uses in plain words, every arm charted by window on the
measure picked (gain over baseline first, then gain where both entered, net per session, net per
trade, return on buying power, entries a session) with its t-statistic, and the arm table. Every
sentence and suggestion is the orchestrator's (`studyreport.py`, fixed rules, never a model); the
tab draws and prints. While the results gate is open and the study can be compared, the tab and the
lightbox's header link to Compare → `studies` with the study picked ("compare"). The slug and date are checked before anything spawns. **trades** (`pages/Backtest/StudyTradeReport.tsx`,
`GET /api/backtest/studies/:study/trade-report?arm=&window=` → `study-trade-report`, behind the
results gate before any spawn) is the study's trade-analysis report: one arm on one judged window, on
the verdict fill, built on demand from the study's rows and never saved, drawn with MEIC's
`TradeReportView`. Its scopes are chips; picking one asks for it. A refusal (no rows file, a yearly
rule, an observation, nets that are returns) or a withheld study shows its words, and a seen holdout
shows its design part only with a chip naming the cut. The others: overview (the decision, a
stale note, and the run's figures, fetched on open from the newest result file that names a run:
each arm's net per session, sessions, trades a session and verdict, and each arm's running net, legend
entries hiding a line so one wide arm cannot flatten the rest; control starts hidden, with a note, when
it trades more than ten times as often a session as the other arms' median, as MEIC's sampling arm
does, hundreds of condors a session against a one-condor rule), declaration (measure, expects, sample, pass test, why,
rivals, the plan section on GitHub), grid (the study's grid bars) and queue (each result file's
per-arm verdicts, run and write-up links, and the study's queue rows, each opening to its arguments,
result and log). Phones get two columns and a full-screen lightbox. A study may leave Markdown beside a result file (`results.json` -> `results.md`, its own
figures, written under the home and never committed); the lightbox's queue tab links to it, opening full width
on the tab (`?study=&notes=<result file>`), rendered as elements
by `lib/miniMarkdown.tsx`, never as HTML. A result file is shown by its name only. `?study=` opens its
lightbox. The other tabs point back (`pages/Backtest/studyIndex.ts`, one shared fetch): a
queue row carries its study's verdict as a chip linking to the board, the runs list has a `study`
column, a run report opens with an "in plain English" card (what ran, the study it answers and
that study's verdict and decision, control's net, each arm against control and where its interval
sits against zero, all the report's figures worded)), `data` (as cards, `pages/Backtest/DataCards.tsx`:
the licence (a line while it is active with no end date, its clock once it ends) and the stores'
totals side by side; then one tile per store, from the inventory (else the replay stores' fetch record), with what it holds, a bar of the
years its largest dated table covers, size, the largest table's rows and the sessions its fetch
refused, missing and "count pending" marked (the read never counts), a store the inventory calls
`empty` (a full-set additions store while nothing is added) marked empty and left out of the
missing count and filter, filters on `?stores=`. A
store (`?item=store:<file>`) opens a lightbox with what it holds, its tables, the code that rebuilds it and the sessions refused, with why), `runs` (as cards, `pages/Backtest/RunsCards.tsx`: one tile per replay, newest first and
the newest large, module chips on `?module=`; a tile names the study whose result file names the run
and that study's verdict, else says none does. A tile opens a lightbox on `?run=` with five tabs:
summary (the "in plain English" card, then each arm's net per session toned by sign, trades a session,
its interval against control drawn untoned around zero, and the study's per-arm verdict; when
control trades more than ten times as often as the arms, as MEIC's sampling arm does, a note says
so and that the study judges against its own base arm), equity (each arm's running net), health and
calendar (one arm at a time, the run cards' own checks and month grid), and settings. `?run=&full=1`
reads one report: each arm's summary, the pairing with control, trials, fill model, code commit, data
fingerprint, refused sessions, and the run cards, `pages/Backtest/RunCards.tsx`: per arm
a one-line settings strip (cadence, fill model, and the params that differ from
control, or "settings not recorded" for a run written before runs kept their spec), the health checks (
flagged ones on top, each a sentence against its bar), the
account, equity and drawdown, edge trend, deepest drawdowns, month-by-year grid, trades, premium
(fee drag, capture rate) and how trades ended, all the module's `cards.py`. `?capital=` (whole
dollars, `BACKTEST_CAPITAL`, else a 400 that spawns nothing) picks one account for every arm; absent,
each arm reads against its own peak session risk. The account changes percentages only, never a
dollar), `queue` (`pages/Backtest/QueueTab.tsx`,
`GET /api/backtest/queue` → `services/researchQueueBridge.ts` → `python -m cherrypick.cli queue-list`,
behind the same gate, with per-symbol counts on the queue's own rows only): the research tasks the supervisor runs, read-only. Each row's state and why a
queued row waits are the orchestrator's words, shown verbatim, and a file argument is shown by its name
only. What the queue is doing, not what a study found, as cards: the running task as a
large tile (its overall share done, time left, and a meter per phase from its progress file), runs
outside the queue still going beside it, each labelled by who started it ("Scheduled · <job>" for a
supervisor job, "Started by hand" for a person, "Outside the queue" for a progress file that predates
the record), then up next, numbered in the runner's order (ready first,
oldest first, split on the orchestrator's `waits`; the page works out no run order), each with the
orchestrator's reason for waiting verbatim, the first ready row marked as starting next and the rest
as in line; then re-runs whose changed verdict needs the owner's decision, however old, then each
job's newest row that failed or was stopped in the last 7 days and was not set aside, each with the
date and time (ET) it ended, then runs outside the queue in the last 30. A tile names its study by register title (its slug as a tag; "not in the register" only
once the board has loaded) and opens a lightbox (`?task=`, outside the queue `?task=hand:<file>`): overview
(queued, started, finished, the wait, the meters, the study with its verdict chip), arguments (a
file by its name only), result (exit, counts, input, store, output marked missing, log, each by
name) and the log's tail. A study's finished rows are on its card in the studies tab. The lightbox is
`pages/Backtest/CardLightbox.tsx`, shared by every Backtest tab. Rows are added on the command
line (`run.py queue-add`), never from here. `library` (`pages/Backtest/LibraryTab.tsx`,
`libraryView.ts`, `routes/library.ts`, #1733): every candidate the scout admitted and the library
screened, through `GET /api/backtest/library` → configcli `library_results` → `backtest library
results`. The read has 45 s at the config bridge and is asked again once when it
fails. A failed read is a red chip at the card's top right, "library read failed", with the server's
reason in its hover card (`LibraryCard`, `heldReason`): the last good board stays drawn under it with
its own "as of", and with no board yet the body says there is no read to show. The chip stays while
the page asks again and goes with the next good read. Each idea with its settings: structure, days to expiry and entry (read from the setting's
automation, the entry in the Builder's own words), trades, net after fees and slippage on the design
sessions only, the random-entry answer and the rank across every try. Tabs: worth a look (a setting
passed and is not declared), declared, screened out; an idea with a declared setting and another to
look at is on both. An adapted copy (`candidate.adapted`, a scout candidate with one named change,
written by the screen script's `adapt`) is an idea of its own: its title is its parent's with a chip
under it, "adapted from c4: monthly expiries only", its first setting reads the change rather than
"as published" (`settingLabel`), and its save name carries the change. Not covered (`LibraryUncovered.tsx`, `GET /api/backtest/library/uncovered` →
configcli `library_uncovered`) lists each candidate the screen refused because our data did not cover
it, as it stands now: each uncovered need in the Builder's words with its possible fixes (a full-set
addition with its request estimate, the nearest store, monthlies, no store), and "covered now: queued
again at the next requeue" for one the `library-requeue` job will retry. Store names and spans only,
never a figure; no button and no write. Filters and the sort are pure (`libraryView.ts`): an idea shows when any of its
settings matches, with the settings that do. A licensed result is withheld by the server while
`backtest_results` is not true: its rows and its place in the ranking never leave it, and only the
count does. The library's count of tries and each shown setting's deflated Sharpe still count every
try, a withheld one's included, so the deflation is never understated. Declare (`POST /api/backtest/library/declare`, configcli `library_declare`) writes the setting's
register row and shows its item number (a setting in its result and not yet in the register offers
Declare again); it passes the backtest's refusal on as worded, so a signal entry not yet beating a random entry time shows why;
Save as automation (`POST /api/backtest/library/save`) takes the automation from the library's own
read, never from the page, has the module check it, refuses a name already taken and saves it off
through `automation_save`. Neither is offered on a withheld result. A tick on each setting (up to six)
fills a bar that names them by idea and links them to Compare → `settings`. Wide screens read a table,
phones cards. Hand-built (`LibraryHandBuilt.tsx`, #1774) lists every saved automation that is
not retired, newest run first, from reads the console already makes: `GET
/api/automations/builder` (its rule is its blocks' keys, for the structure and entry words), `GET
/api/automations/groups/edit` (retired), `GET /api/backtest/queue` (a test queued, running or failed)
and `GET /api/automations/readiness` (a finished run). Its columns are automation (with a link to it in
the Builder), from ("builder", or the register item that names it and its verdict), symbol, structure, entry, last run and state; from and entry fold away on a tablet
and each row is a card on a phone. State is one chip: testing, N failed run, reference pinned, run with no
reference, or not run. A last run and a state are a kind, a status and a time, never a figure, so a
licensed run counts by its status alone; the queue read keeps its newest rows only. A failed or stopped
run nothing has retried, dismissed or resolved counts as failed (a batch whose model call failed too,
though its replay still waits), and puts a chip at the card's top right. A row opens its Test it panel in place: the window
picker and one contract, the four starts (Explore run, Find ideas, Try settings, Suggest variants, each
a `/api/automations/builder/*` route; this panel is the one place they are called from), Declare… and Promote to paper (never buttons that
work), the coverage line and the full-set offer, and one runs list merged from the four list reads,
newest first. A row is made from an unfinished or failed queue row or from a result the server sent,
never from a finished queue row, so a withheld licensed result has no row; trades and net after fees and
slippage are drawn for a finished explore run only. A finished explore run offers Open result and Use as
reference or Unpin (never at one contract), and an explore run the pre-flight stopped offers Run anyway.
Under the runs, three blocks (ideas, settings, variants) each show one result's first rows (the newest, or the one a finished search, grid or batch row of the
list opened with Open result) with
the row's own action (Declare, the one held-out test, its verdict) and open the whole result, or say why
there is none. Every result arrives through the Builder's gated reads, unchanged. The tab and the open
automation are in the address (`?tab=hand-built&automation=<name>`), kept in step by replace with every
other parameter left alone; a name the tab does not have opens the tab with no row open and a line saying it is retired or no longer saved. `sources` (`pages/Backtest/SourcesTab.tsx`, `GET /api/sources` and
`/api/sources/coverage` → `services/sourcesBridge.ts` → `python -m cherrypick.core.sources list|coverage`,
async, memoised 30 s, #1194): every data store the suite holds, ours and public, from the source
registry, grouped by kind: what it holds, its cadence, fields and expiries, how many symbols, its
span and its state from the last inventory (`read`, `absent`, `skipped`, `error`, `not read`, with
core's reason), and any data file no source declares. Always shown: our own data needs no licence.
The vendor's sources are listed only while `backtest_results` is true (the server leaves them out
and counts them in `withheld`). A form asks coverage (field, symbol, dates, optional cadence and
expiry) and shows core's answer: the source that covers, or each one's reason. Every value is
checked against core's lists before anything spawns (a 400 otherwise), and asking for the
vendor's sources (`licensed=1`) is a 403 unless `backtest` is true. Every tab opens with the licensed-data note. Run money is net of fees,
signed, whole-position dollars; fees are shown as a cost, already out of net, never subtracted again.
Detail view only (`SIMPLE_HIDDEN_PAGES`); shortcut `g b`.

**The arm picker** (flies, MEIC; the header's `ArmSelect`) narrows what a tab already read; it never
changes a read. A tab whose content is one block per arm follows it: session, forest, timeline,
attempts, decisions, positions, history, sessions, MEIC's today, and performance, analysis, costs and
regime cuts. A past advisor book stays with its arm (`lib/armTag.ts`: `<arm>@<experiment>` is that
arm). On performance and a shared arm page the cumulative chart draws the reference (`control`) beside the
picked arm (a MEIC arm's page has its own chart and rule, below), unless it trades on another scale (`chartReference`: more than ten times the other arms'
median trades a session, MEIC's control), when it is left off and the card says so; on regime cuts
the document-level chance baseline still counts the whole cut, and says so. A tab whose point is a
comparison across arms (gates vs control, live vs paper, selector, MEIC's by-arm card) or a
module-wide view (agent) deliberately ignores it. The picked arm is page state, kept across tabs
because the frame stays mounted; it is not in the URL.

**MEIC's `arms` tab** (`pages/Meic/MeicArms.tsx`, its figures in `lib/meicArms.ts`) puts every arm on
one page, from three reads other tabs already make: the forest and the attempts, under the page's
scope, and the performance read, which takes the mode only. **Every arm's book** draws a line an arm of
the payoff at expiry, the book as it stands while a condor is open and as entered after the close, with
the arms' realized net this session and how their condors ended (`endingSql`, the rule History filters by). The chart draws one symbol, the one the
arms hold most of (the read's `armSymbols`, control's condors aside); the figures count every symbol in scope (the forest read's `session`), and a chip says so on a day with
two. Before the close the net is what has been realized, mostly the stops' cost, and the card says "so
far". **Every arm** has a line for each arm: its net and condors this session, a strip of the last ten
market days (the same days for every arm, a dash where it closed nothing, each strip on its own scale;
pointing at a day gives its net, or the commonest refusal, from `/api/meic/attempts/days`),
and its record since the evidence window opens: sessions with a close, net, and the net divided by
those sessions. With a past session picked the strip and the record stop there. A condor with no fees
recorded makes a net `n/r`, and with more than one the strip's later days too, since the read dates only
the first. In live the record is the arm that took each close (the trade's
`live_arm`); a live close from before that column is grouped as `live`. Control and past advisor arms
(`meicSetApartGroup`) keep a line at the foot, in no sum and on no shared scale. An arm with no
entry says why under it, in the short words of `lib/meicReasons.ts`: its commonest recorded refusal.
**Entry checks** counts only the checks inside an arm's own entry times: how many filled, the refusals
grouped by kind of rule, and the one rule that refused most (`refusalDetails`) with its share of the
refusals; an entry that did not fill cleared every rule and is no refusal. A day when every one of those
checks had one reason says it once. A line opens the arm's page (`/meic/arm/<name>`, with the page's query), and
so does the arm picker, which here reads "open an arm"; in live the tab reads one arm, the picked one.
An old `?arm=` link goes to that arm's page with the rest of its query.
It sits after `today` and replaces `forest` in the simple view; `forest` and `attempts` stay as tabs.

**MEIC's `forest` tab** (`pages/Meic/MeicForest.tsx`, its figures in `lib/meicForest.ts`, the chart shared with
`arms` in `PayoffPlot.tsx`) draws one session's books at expiry, from the forest read. The arms are a list
beside the chart, best first with control and past advisor arms last (a menu on a narrow card), and take the
place of the header's arm picker; a live page keeps that picker, reads its one arm and has no list. It opens on
the page's arm, else the one with the most condors, control aside. **Every arm** adds up the arms but control
and past advisor arms. The list, the figures and the chart are the one symbol the read draws; a chip says so on
a day with two. While any condor is open a book is what is still held, and the large figure is what it pays if
the index settles where it is now, before fees: a condor with one side stopped counts there as its held side
plus what the stop booked, and what the closed ones made is its own line. An arm with nothing left open keeps
the book it entered and its net. After the close the rows run from the payoff held to the settle, through what
the stops and any early closes changed, fees and settlement fees, to the net, and add up to the cent. A
session with no settlement print starts at the figure before fees instead: an older one, or a day the loop
closed everything early, whose recorded price is the one it closed at. The condors are listed on
the chart's own prices, the ones alike on one line, a line of one opening its trade in `history`. **Where each book
pays** gives every arm's range, its room (the distance from the index to the nearest price where the book stops
paying), and its best and worst at expiry, all before fees.

**MEIC's `exits` tab** (`pages/Meic/MeicExitsTab.tsx`, its arithmetic in `lib/meicExits.ts`) reads one range
of the ledger, the whole era unless the address names another (`?range=`), from one read
(`/api/meic/exits`, `readMeicExits`). "How do the condors end?" gives each arm a bar of its closed condors by
ending (`endingSql`, the closed trades' own rule) with its net per condor, and is where the arm is picked: the
list keeps every arm, and the rest of the tab reads the one pressed. While that loads only the list stands,
so no figure is ever under another arm's name. The set-apart arms come last and are in no other figure until
one is pressed; past studies stay folded. In live the arm in the head card is the only one read.

**MEIC's `performance` tab** (`pages/Meic/MeicRecord.tsx`, its arithmetic in `lib/meicRecord.ts`) reads the
ledger, symbol, era and arm the page is on, every card alike. The server reads one set of rows for the
ledger, symbol and era and picks the arm out of it (`readMeicRecord`, `/api/meic/record`), so no card can miss
a filter another obeys. The arm list alone ignores the arm, since it is where one is picked. It leads with how
many arms are clearly making money: the whole 90% range of the net per condor above zero. The range is taken
between sessions and needs ten of them (`MIN_SESSIONS`, as `core.changes` does). Retired arms are in the "all
arms" sum but not in that count, and fold under the list; control and past studies are in neither. "Against
control" is the mean over shared sessions of the arm's net per condor less control's, inside the same symbol and
era, so it can differ from the reading on `changes`, which covers every symbol over the current measurement
era. Prices from entry to close and the SPX trend come from core (`/api/meic/record/market`), joined to the
same rows by order id and by day, so they wait on their own and never hold up the rest. A dashed line on the
chart is a measurement break that changed a rule for that arm or for every arm; an outage, the loop's speed and
an arm joining or leaving are not marked. In live the arm in the head card is the only one read.

**MEIC's `regime` tab** (`pages/Meic/MeicRegime.tsx`, its words and order in `lib/meicRegime.ts`) reads one
night's regime-cuts file, stepped with the page's own session; it is paper only in either mode, and in live
mode its arm pick stays on the tab. Readable means some cut of the arm's is not `underpowered`, the writer's
flag. With one such arm it leads with how many same-day comparisons stand out beside how many would by luck
(`multiplicity`, every arm in the file counted; the chip turns at one chance in twenty of as many), then one
arm's net per condor in each kind of market, then the pairs. A range is the writer's `netInterval` over the
cell's condors, and is colored only where `intervalExcludesZero`; the two-way grid colors by net per condor
alone and hatches a thin cell. All ranges share one scale, set by the widest one that is not `fragile`, so a
fragile one can run to the edge. Kinds are named low, normal and high rather than by their thresholds, which
are config; the values seen are in the hover. With no such arm it says how many sessions are left
(`sessionsNeeded`), about when (full market days ahead, and no date without the calendar), what restarted the
count, which markets have come up, and links to `lastReadable`, the newest earlier file with a readable arm.

"Did the stops pay?" sets what each stopped side paid (`*_stop_cost`) against what that side cost at the
settlement (`*_settle_value`, recorded for stopped sides too), before fees, both as whole-position cash. The
interval is taken between sessions, not between stops, since the stops of one session answer to one move
(`perStop`); under five sessions there is none, and while there is none or it holds zero a chip says there is
no reading yet. Left out and counted on a chip: a side stopped today, and one with no settlement on record or
on a condor closed before the bell, whose settle value is only of that moment. An arm set apart has its line
in the table and is in no total. Past 90 stops a bar of the chart averages a run of neighbors. "What happens
once a short is touched?" counts the sides whose short strike was reached by what became of them, the arms
that hold apart from the arms with a stop (one that stopped a side in the window, else by today's config),
and by the hour of the touch and of the stop. A stop opens its trade in the closed trades; the table's
`?ending=` opens that tab on one ending. What fees take is on the costs tab.

**MEIC's `attempts` tab** (`pages/Meic/MeicAttempts.tsx`, its figures in `lib/meicAttempts.ts`) reads one
session's entry checks. **Every check, by arm** has a lane for each arm from 9:30 to 4:00 ET: a tall mark is an
entry, a color is why a check was refused, a thin line is time outside its entry times or at a limit, and a
hatched stretch is three minutes or more in which no arm was checked. The lanes take the place of the header's
arm picker, with control and past advisor arms last; a live page keeps the picker and reads its one arm. While
the session is open a lane says what the arm's next entry waits on (the time its last refusal said was left, or
what holds it), and after the close its last entry. The arm picked is read below: its entries against the
checks inside its own entry times, its refusals by recorded reason, and its longest waits with the minutes
each reason held it. The counts are the server's over every row (`refusalDetails`); the timeline is thinned
and only draws. A check records why the last strike pair it tried failed, so a reason's count is how often it
had the last word. **Strikes held** draws the legs of each arm's open condors on one line of prices (one side
stopped keeps both sides; both stopped, neither), for one
symbol, with the strike rule the arm's config sets now (`overlap_scope`, resolved by `strikeRule` in
`readers/occupancy.ts`). MEIC does not record which strike refused an entry, so none is marked.
With no arm picked, **Where two arms agree** closes the tab (`MeicDivergenceCard.tsx`): each pair's share of
the session's checks that reached the same decision, the most alike first, and a chip counting the pairs at
80% or over, whose results say little about each other.

**MEIC's `positions` tab** (`pages/Meic/MeicPositions.tsx`, its figures in `lib/meicPositions.ts`, over
`GET /api/meic/open` → `readers/meicOpen.ts`) reads what one session holds now. A condor leaves it when it
ends; from there it is in `history`. Control and past advisor arms are left out of everything here, and a chip
says so. **If everything closed now** adds the open condors up: entry, buying back at the mid, fees to date,
net. The mark is the one the today tab and Live use (`readers/meicMark.ts`), so the three agree. Fees are those
charged so far; closing would add its own. **Buying power, by arm** has a lane for each arm from 9:30 to 4:00 ET:
the share of its limit in use, the limit a dashed line at the top, and a plain line while an arm with no limit
holds something. A condor counts its wing less its credit until it leaves the book, one side stopped or not; with both
sides stopped it stops counting at the second stop, as MEIC counts it. A session before 2026-12-28 reads as it was
counted, to the close. The limit is `max_open_bp_dollars` as MEIC merges it (`readers/meicArmConfig.ts`), for an arm and a
symbol together, from the config now even on a past session. After the close the lanes stay and read the most
that was open at once. **Every open condor** lists them nearest a short strike first, on one line of prices: its
short put to its short call with the index between, the nearest short of a side still held, how far that
condor's costlier side is to the cost that stops it (`none` for an arm that holds to settlement), and its money.
The stop figure is approximate: it reads the mid, and MEIC adds slippage or works a resting order. A row opens
to its two sides, its money by side and how it got in. A row of the buying power card narrows the list to its
arm. A live page keeps the header's arm picker and reads its one arm.

**A MEIC arm's page** (`pages/Meic/MeicArmPage.tsx`, its arithmetic in `lib/meicArmPage.ts`) answers how one arm is
doing and links to the tabs for the rest. It has no read of its own: each card reads what a tab reads, with this arm,
the symbol and the era picked, and every scoped read waits until the era is known. A link picks the arm before it opens
its tab. The forest draws one symbol, so its link also picks the arm's where it traded one that session.

- **Its record** steps from gross to fees to the net, with the net per condor, the share that made money, the deepest fall
  and the worst session. The chart is its net so far beside the arm its settings name (`_against`, else control, as on
  `changes`), from its own first session. `pairOf` leaves the other line out, with a chip saying why, when that arm
  sold over five times as many condors, has fees missing, or closed nothing in the span.
- **Is it working?** The changes read's own row: the question, the gap per condor with its 95% range, the sessions to a
  decision and the settings that differ. Under the sessions a reading needs there is no gap. Beside it, a calendar of
  the net by session: eight weeks at most, ending a week after its last trade. A day opens that session.
- **Against its backtest** (`/api/arm/reading`) says where the paper record stands on the stored run's paths. The verdict
  is the read's own `state`. It reads every symbol from the last change to how MEIC is measured, so with a symbol or
  another era picked a chip says it does not follow. A withheld run shows no figure. An arm that stopped has the card
  only when a run still matches.
- **What made and lost the money** (`/api/attribution`, `moneySteps`) runs from theta, vega, delta, gamma, vanna and
  charm and the residual, under plain names with the Greek ones in the card's help, through fills, fees and settlement
  to the net. When every condor of the record is priced, the ledger's own gross and fees are used and the last step is
  the record's net to the cent. Otherwise the row is named for the ones read, and a chip says how many. Slippage is inside
  fills. With settlement not recorded for one of them, settlement reads n/r and
  the fees hold it.
- **The last session** is always the newest one, whatever day is picked, and for a stopped arm the last it closed a
  condor in. **The next ten sessions** (`/api/ahead/meic`) goes by a gate's label, never its words (`aheadOf`). A stopped
  arm has no such card, nor has an arm only live trades.
- **Everything else about it** gives one figure for each of exits, regime cuts, report, costs, attempts and closed
  trades. Attempts counts every session it was checked in, and regime cuts read last night's file, whatever era is picked.

A failed changes or guide read is said on the page, since each decides which cards an arm has.

An arm that has not begun shows its question and settings, its backtest and the days ahead. One with no closed condor in
the pick says so; in live it offers the paper record. A live page has no comparison, backtest or regime line.
Made-up states: `tools/states/meic-arm-*.json`.

**Automations' `today` tab** (`pages/Automations/AutomationsDay.tsx`, the picked automation in
`AutomationDayPick.tsx`, over `GET /api/automations/day?date=` → `readers/automationsDay.ts` →
`python -m cherrypick.automations.cli day`) is one session as it happened. Every state, count, reason and
figure is the module's `day.read`; the page places them and adds nothing up. It brings its own header
(`SlideDef.head`): paper, experimental and a loop chip, amber only when the session is running and the loop is
not. `?date=` picks the session (none is today, or the latest the ledger holds), `?auto=` the automation and
`?trade=` the trade whose strikes are drawn; an automation the stepped-to day does not have falls back to the
first with a trade.

- **What did the day make?** Three figures that are never added: the open trades' move this session at the
  middle price, what closed or settled after every cost, and the estimate for what expired and is not booked.
  Nothing closed reads none, not zero. Under them, what the ones due did, as one bar. Chips carry a half day, a
  stretch with no prices, a settling trade whose own mark is older than its estimate's price, and the total
  without trades settled at a floor.
- **What did each automation do?** One list grouped by `decision.kind`: entered, already full
  (it or its group holds the most it may), its rules said no, no trade to place (no expiry, strike, price or
  size), no data, still to decide, and not due but still holding. The reason is a chip: the reading against the rule. The totals
  are the module's. Beside the list, the picked automation: its open trades' money, its underlying through the
  session against the strikes the picked trade sold (one too far to draw without flattening the day is named at
  the edge with an arrow), its open trades to pick from, and each trade's legs and rows. One that stayed out
  leads with its reading, on a 0 to 100 line where the reading has one, and lists every rule it checks. Where the
  card sits under the list (a tablet, a phone), pressing an automation or a group's heading brings the card and
  its graph into view; a heading picks its group's first. Below, who was not trading and why.
- **What happens next?** What is left of a running session, else the next one, in the order it happens: entries,
  the trades a dated rule closes or rolls, expiries and settlements. A target, a stop or an event can end a
  trade sooner and is not listed.
- **Modeled closes.** A trade closed by a modeled kind, or estimated with a far leg at its floor, carries the
  chip of each kind on its row and on the trade. The day's figures count them, and the floor's chip gives the
  realized net without them.

**Automations' `positions` tab** (`pages/Automations/AutomationsOpen.tsx`, its graphs in `OpenGraphs.tsx`, words and
places in `lib/automationsOpen.ts`, over `GET /api/automations/open` → `readers/automationsOpen.ts` →
`python -m cherrypick.automations.cli open`) is everything held now. Every figure is the module's `openread.read`.
`?auto=` narrows the list to one automation, `?order=` sorts it, `?trade=` is the trade picked; a trade the filter
leaves out falls back to the first in the list. The other cards always cover everything held.

- **What is open, and what is it worth now?** The net of everything open: what it has made since it opened less entry
  fees and entry slippage, at the middle price, before the unknown cost of closing. The rows beside it add up to it,
  and their "Since they opened" is the figure the today tab calls open, which counts that day's prices only. Chips
  carry the trades late to close or roll, the ones waiting to settle (in no figure), the ones with no price (out of
  the money, in what they can lose), the rolled ones, the ones whose price is well behind the newest (each says when
  it was priced), and when the prices are from, dated when that is not today.
- **Where is each price against its strikes?** One list, soonest to end first. Each row draws its strikes on a line
  shared by every trade on its symbol, with the price now and at entry, and says how far the nearest sold strike is.
  Beside it, the picked trade: its symbol's price against the strikes it sold and its net, on the same days, from the
  loop's own marks (a night, a mark without that figure and a missed stretch break the line); its legs; the rows to its net; and
  what would end it, a target and a stop as a move since it opened. On a tablet or a phone, picking a trade brings
  that card into view. Below, the most they can lose by automation.
- **When does each one end?** The most they can lose by the day each trade's dated rule closes or rolls it, or it
  expires. A rolled trade starts at its last roll, and says rolled rather than opened.
- Made-up states: `tools/states/automations-positions-*.json`.

**Automations' `history` tab** (`pages/Automations/AutomationsClosed.tsx`, words in `lib/automationsClosed.ts`, over
`GET /api/automations/closed` → `readers/automationsClosed.ts`) is every closed trade. The reader adds the ledger's own
rows and nothing else. `?from=`, `?to=`, `?auto=`, `?symbol=` and `?how=` (the stored exit reason, `none` for one that
recorded none) narrow every card at once; the lists of choices are the dates', whatever is picked. A trade counts on
the session it ended, a settled one on the day its settlement was booked, which a chip says. The recording changes sit
behind the measurement-integrity chip.

- **What did they add up to?** The net and the rows that reach it, the winners' and the losers' net, and how each trade
  ended with its count and net; pressing an ending picks it. A trade booked at a floor is a chip with the net without it.
  A cost any row never recorded makes that sum n/r, and a trade with no net is counted in a chip and in no figure.
- **Which days made it?** A bar per trading day from the first close to the last, an empty place where nothing closed.
- **How did each trade go?** The trades under the day they closed, whole days only, so a day's net is its rows'; Older
  asks for more. `?trade=` is the one opened in place, and the list runs back as far as it. Its graphs, legs, prices per
  share and the cycles of a rolled long are the module's (`GET /api/automations/trade?id=` →
  `python -m cherrypick.automations.cli trade`, `closedread.read`); its money is the ledger row's, and still shows when
  the module cannot answer. No price is recorded for each leg, so the two prices are the whole structure's.
- Made-up states: `tools/states/automations-history-*.json`.

**Automations' `decisions` tab** (`pages/Automations/AutomationsDecided.tsx`, words and places in
`lib/automationsDecided.ts`, over `GET /api/automations/decided`, `/decided/one` and `/decided/rule` →
`readers/automationsDecided.ts`) is what each automation decided on each session it was due. What a decision was, and
why, is the module's. `?from=`, `?to=`, `?auto=` and `?symbol=` narrow the page; `?outcome=` and `?why=` light up
squares and change no count. Sessions with no minute record are a chip.

- **What did they decide?** The entries out of the decisions, the outcomes as one bar, and the reasons by how often.
  Already full, no trade to place and no data are outcomes of their own, apart from a rule that said no. Today's that
  are still to decide are a chip and in no count; a trade a roll opened is not an entry.
- **Which days did each one trade?** A square per automation per session, 20 sessions at a time (10 on a phone). A dot
  is a trade that ended that day, a ring one that rolled. One square takes the Tab key and the arrows move between them.
  An automation with nothing in the sessions on view is counted under the grid.
- **Why did it do that?** `?pick=` and `?date=` are the square opened; without them, the latest session's with most to
  say. Each minute it tried (a run that read the same is one tile), every rule in order as it stood that session, and
  what it opened. Beside it, that day by the clock, with the trades that ended and their net. On a tablet or a phone a
  press brings the card into view.
- **How close did it come on other days?** The rule that decided the square, on each session. Left out where no number
  decided it. Passed is as the loop judged it that day; a chip says when its range was different on some of them.
- An automation's own page keeps its journal of decisions, with its exits, rolls and settlements (`DecisionsCard`).
- Made-up states: `tools/states/automations-decisions-*.json`.

**A summary slide is a module's own.** MEIC's summary slide is the pattern — one-read payload
computed server-side to the cent, presentation arithmetic only in the component, money in the
suite's one layout, tone from a number's sign — and each module's summary carries its own KPIs in
its own vocabulary: entry-time and weekday bands are MEIC's, capture and capital-at-risk mean
nothing to a legged flies book, cash deployed is contango's alone. There is deliberately no
central summary page: a shared one was tried under Reports and withdrawn — the modules' KPIs are not the same book, and a shared surface kept flattening
them to their common denominator or growing a registry of per-module exceptions.
What is module-local is the content, not the mechanism: the simple/detail view is shared, and
each module decides what its simple view lists.

**Earnings' today and performance tabs** (#1744) read one scope: every pooled figure is the 7
strategy arms' (`strat_test:<strategy>`), named on each tile ("7 arms"). The advised twins
(`advised:<experiment>:<strategy>`, `isAdvisedArm` in `shared/src/setApart.ts`, the rule MEIC's
advisor arms share, and its SQL twin `notAdvisedClause`) are set apart, as MEIC's are (#1738): never
added in, shown on a line of their own on today and on rows of their own on performance. The readers
split them once and hand the pages each side apart. The filtered arm (`filtered:<strategy>`, #2110: the season review's two
entry filters on the iron condor and iron fly) is set apart the same way, as its own group
(`isFilteredArm`), and so is the exit arm (`exit:<exit>:<strategy>`, `isExitArm`: a strategy's entries
again with one exit added, protect-breakeven on the condor and hold-3 on the expected move butterfly). `notEarningsSetApartClause` leaves out all three groups;
each has a line of its own on today and a row of its own on performance, chipped "set apart" and naming
what it changes. Review sets each group apart from earnings' return by the
same rule.

- **Today** (`pages/Earnings/EarningsToday.tsx` over `GET /api/earnings/today?range=&day=&era=`, one read for the
  whole tab, `readers/earningsToday.ts`; words and bar places in `web/src/lib/earningsToday.ts`). It sets
  `ownControls`: the head card holds the range, the day and the era, and the page's title row the loop's pill. With no
  `day` in the address it reads today, whatever today holds: a day with nothing closed says so and links to the last
  one that did. A trade belongs to the day it closed.
  - *Net and costs* adds up from entries to net off `readTrades`' own rows, slippage on its own line. A cost split
    missing on any row reads n/r there and stays in fees. The bar is each cost's share of a gross gain; on a loss
    there is no share, only what the costs added.
  - *Expected move against the real one* is one row a report (a name and its entry session), shown on the session the
    report was read in: the move saved at entry, against the change from the price the scan reviewed the name at
    (`entry_reviews.price`, the one the expected move is a percentage of) to the first price the loop saved in the next
    session. Either missing is n/r and out of the count.
  - *Held now* prices each trade at the loop's last usable mark, less the costs of entering and before the cost of
    closing. The line runs from the strategy's stop to its target in gross dollars, from the settings file alone; a
    setting it does not hold is n/r. The butterfly has no stop, so its line starts at the most it can lose. An exit
    the loop decided on and a gate held back is a chip. One trade with no price makes the sums n/r.
  - *What is coming* is the day's clock and the morning check's names that report after the close or before the next
    open. The check drops names too thin to trade before it saves its list, so "3 of 4 passed" counts those kept; the
    names refused are known only after the afternoon scan, when the card reads `scan_log` in its place, each name
    counted once by the reason it met most. On a closed day the names are the next session's.
  - *Net by week* is the era whatever day is picked, the set-apart arms listed and in none of its figures.
  - What is open and what is coming show only while the window holds today.
  - `EARNINGS_RULES` and `exitLimits` (`readers/earningsCommon.ts`) mirror the module's rules; `server/test/earnings-rules-mirror.test.ts` runs the
    module's own functions beside them.
  - Made-up states: `tools/states/earnings-today-busy.json`, `-quiet.json`, `-scanned.json`.
- **History** (`pages/Earnings/EarningsHistory.tsx` over `GET /api/earnings/closed`, one read for the tab, and `GET
  /api/earnings/trade/:id` for an opened trade; `readers/earningsClosed.ts`). `ownControls`, as today. The range
  (by the day a trade closed), strategy, name, reason and era narrow every card; all but the era are in the address,
  as is the opened trade (`?trade=`), whose page the read finds.
  - Which trades a total counts, the money sum and a report's move come from `readers/earningsCommon.ts`, which today
    reads too; `server/test/earnings-closed.test.ts` holds the two tabs' era to the same cents.
  - Totals are the strategy arms' alone. A set-apart trade is a row in its report, dimmed. Retired strategies and
    flagged trades are counted, with a chip each; Performance leaves flagged ones out. The paper ledger only.
  - A report is a name and its entry session, with the trades of it that closed in the range. Eight a page.
  - An opened trade draws its usable marks before costs, thinned to about 240 points that keep every stretch's
    extremes. Its stop and target come from the settings as they are now, and an ended trial has none drawn. A trade
    entered before `midFrom` was priced at the bid or ask, and says so. Leg
    prices are n/r on trades from before they were saved.
  - Made-up states: `tools/states/earnings-history-busy.json`, `-narrowed.json`, `-empty.json`.
- **Positions** (`pages/Earnings/EarningsPositions.tsx`, its words in `lib/earningsPositions.ts`, over
  `GET /api/earnings/positions?symbol=&strategy=`; `readers/earningsPositions.ts`). `ownControls`, and no date: open
  means now. The name and the strategy picked narrow every card. One trade is open at a time (`?trade=<id>`, the first
  by itself, `none` for none), read from `GET /api/earnings/position/:id`.
  - A held trade is the today tab's own (`heldTrade`), priced at the loop's last usable mark. "Close now" is the middle
    price, so no closing cost is in the net, and a chip says so. The path, the best and the worst are after entry costs;
    the bars between stop and target are gross, as the rules read it.
  - "Most they can lose" adds each trade's own worst case. A set-apart copy is in no sum: it stands beside the original
    on the same name, strategy and entry session.
  - "Held N of M min" is counted as `management.spread_patience_spent` counts it, and its end is dated only while the
    loop will still be checking that day. The dated ends are the clock rules only: a trade the session limit closes
    first, or on its expiration day, has no expiry line. The first morning's check is `owed` until a pass could act.
  - With nothing held: the last session's closes and the next session with entries.
  - Made-up states: `tools/states/earnings-positions-open.json`, `-idle.json`.
- **Decisions** (`pages/Earnings/EarningsDecisions.tsx`, its words in `lib/earningsDecisions.ts`, over
  `GET /api/earnings/decisions?span=&day=&symbol=&era=`; `readers/earningsDecisions.ts`). `ownControls`. It opens on
  today once the market has, else on the session before. One trade is opened step by step (`?trade=<id>`, the first by
  itself), read from `GET /api/earnings/decision/:id?day=`.
  - It reads the loop's own passes (`management_events`) and the mark each decided on. An exit is any pass that was not a
    hold; "held" is the minutes from each held pass to the next, over every session, and a gap over five minutes is a
    loop that was not running. A trade counts once, under whatever held it longest.
  - The change while waiting is the gross at the close less the gross at the first exit seen, before costs. The first
    price is a middle price that often could not be traded, so the cards call it no test of waiting.
  - The range narrows the first cards. The last three read every exit closed since `EXITS_FROM`, the session the exit
    rules last changed on, or since the era began if later; the name and the era narrow them too.
  - Set-apart arms are in no figure: rows of their own under each list. Checks that decided nothing are only counted.
  - A day with nothing judged says why: no trade open, trades entered that session alone, no usable price, or no check.
  - A wait on wide quotes is given an end only before the entry scan, which runs ahead of the checks.
  - Made-up states: `tools/states/earnings-decisions-busy.json`, `-quiet.json`.
- **Screening** (`pages/Earnings/EarningsScreening.tsx`, its words in `lib/earningsScreening.ts`). `ownControls`. Two
  reads: `GET /api/earnings/screening?day=&era=` (`readers/earningsScreening.ts`) for the morning scan and one session's
  reviews, and `GET /api/earnings/screen` for the module's own counts (`screen_metrics.breakdown`), which are slower, so
  only their cards wait on them. The era narrows the counts and the sessions to step through (`?day=`); the names
  reporting soon are always the latest morning's.
  - A name's state comes from the snapshot's `tier_misses`. "May still clear" is short only on readings that move during
    the day, and "not checked" has a reading missing. A snapshot saved without `tier_misses` shows the module's words.
  - Every count in the steps and the reasons is one name, one strategy, one night. Average volume, past
    reports, IV and listed options are checked first, mostly with no chain read, so they have no "only this" count
    and stay out of the near-miss total.
  - One session's names are each listed once: opened, or under what stopped them after passing, or under the check most
    strategies failed (`isFirstCheck` mirrors the module's).
  - Made-up states: `tools/states/earnings-screening-full.json`, `-empty.json`.
- **Changes** (`pages/Earnings/EarningsChanges.tsx` over `GET /api/earnings/changes`; `readers/earningsChanges.ts` ->
  `python -m cherrypick.earnings.changes`). `ownControls`, and no scope: each arm is counted from the session it
  started. The one pressed is in the address (`?change=<arm>`).
  - The pairs, the ranges and the verdicts are the module's. The console adds the changed pairs it does not list, the
    originals' net on them, and the strategy's exits from the settings.
  - A difference is over closed pairs, a trade a filter left out counting at $0. Pairs still open and trades with no
    copy are counted and left out of it. A filter's net on each $100 at risk is over every closed trade on each side. Before the needed reports a range is gray and neither test says yes or no.
  - Ended trials (`advised:` arms) have no paired read, so each shows its own net over the whole record.
  - Made-up states: `tools/states/earnings-changes-judged.json`, `-early.json`.
- **Performance** (`pages/Earnings/EarningsRecord.tsx`, `GET /api/earnings/record`, `readers/earningsRecord.ts`):
  is any strategy clearly making money after costs, how each got there, and whether that rests on a few reports.
  - The first card is the module's own verdict (`strategy_report --json`): net over the money at risk, with its 90%
    range. A range takes color, and is counted, only when all of it is on one side of zero. A chip counts those drawn from
    under 30 reports, and a strategy whose every trade is flagged is listed as not in the verdict.
  - The list keeps one fixed order: trading, retired, the total of both, then the set-apart arms, in no total.
    Ended trials stay folded, with no figure until opened. The one picked (`?on=`) drives the line and both report cards.
  - Flagged trades are left out of the verdict and the report cards and counted in the list and its line. The chip
    counts them everywhere (`?flagged=1`), and shows only while some trade is flagged.
  - The line is closed trades only, with a dashed line at each change to how trades are made or closed.
  - When the verdict cannot be read the ledger's cards still draw, and the report cards say why they cannot.
  - `/earnings/analysis` and `/earnings/strategies` reach it, and an old `?arm=` the arm's page.
  - Made-up states: `tools/states/earnings-performance-busy.json`, `-few.json`.
- **Costs** (`pages/Earnings/EarningsCosts.tsx`, `GET /api/earnings/costs`, `readers/earningsCosts.ts`): what fees,
  settlement fees and slippage took from the closed trades, by strategy, size of premium, exit and week.
  - Gross less each cost is the net on every line. The strategy picked (`?on=`) drives the first card and the last three;
    the two that compare strategies always show every one, with the picked one marked.
  - Trades entered before `EARNINGS_RULES.midFrom` closed at the worse side of each quote, so their exit slippage is
    inside gross and reads "in the price". Only later trades compare the way in with the way out.
  - A trade that never recorded its slippage apart keeps its costs on a "not split" line, in every total, and the net at
    twice the slippage then reads n/r.
  - Weeks and months go by the session a trade was entered. Set-apart arms are rows of their own, in no total.
  - Made-up states: `tools/states/earnings-costs-era.json`, `-all.json`.
- **Help** (`pages/Earnings/EarningsHelp.tsx`, `GET /api/earnings/guide`, `readers/earningsGuide.ts`): what the module
  tests, what was found, one made-up trade start to finish, and every rule it runs by.
  - Targets, stops, clock times and the screen's limits come from the running settings, with the module's default where
    the file leaves one out. A setting with neither reads n/r, as every setting does when the file cannot be read.
  - The screen card lists only the tests `symbol_screen` switches on. A chip says when a strategy has a closing rule or
    time of its own, which the cards do not show.
  - Each study's verdict is the local register's (`/api/backtest/studies`), paper's own record is the performance tab's
    ranges, and the set-apart tests are the changes tab's. None is written in the page.
  - The payoff drawing (`components/CondorPayoff.tsx`) is shared with MEIC's help tab.
  - Made-up states: `tools/states/earnings-help.json`, `earnings-help-unread.json`.
- **An arm's page** (`/earnings/arm/<name>`, `pages/Earnings/EarningsArmPage.tsx`, `GET /api/earnings/arm/:name`,
  `readers/earningsArm.ts`): how the arm is doing, whether that could be luck, and what no tab shows. Everything
  else about it is a link, to a tab with it picked where the tab can be. An arm's name on the other earnings tabs opens it.
  - The record, share and flagged trades are the performance tab's own read, and what it holds is the positions tab's.
  - Flagged trades are left out of the share, the worst reports and the entry readings until the chip is pressed
    (`?flagged=1`). The record, the calendar and the trades' swings count them, and say so.
  - The best and worst of a closed trade are what the loop stored, less what the trade cost to open: the scale an open
    trade's are on. A trade closed with neither saved is counted as not priced and drawn nowhere.
  - The entry readings are the module's own thirds, marked a clue and not a test. Near options against later ones is
    turned round, since the module's number falls as the near ones get dearer. One too thin to split is named on a line.
  - A set-apart arm's page is the comparison with the arm it copies instead, from the changes tab's read, with no verdict
    before 70 reports. With no pair closed it says so, and shows the rule under test.
  - An ended trial and a retired strategy speak in the past, and their calendars stop at their last close.
  - Made-up states: `tools/states/earnings-arm.json`, `earnings-arm-copy.json`, `earnings-arm-new.json`.

**MEIC's history tab** (`pages/Meic/MeicClosedTrades.tsx`) is the closed trades of one session or a date
range, in the plain look. Like today it sets `ownControls`: its head card, "Which trades are these?",
holds the ledger, the span (Day reads the header's session, with its arrows; This week, This month and 30
days end today; pick dates takes any two days, `?from=&to=`), the pickers and the integrity chip.

"What did they add up to?" is two cards on the head card's scope alone, whatever the table below is
narrowed to (`totals.closed`, `summariseClosed`, sent for the history view only). **What they made** runs
from the entry column's sum to the net, each line the sum of that column; where some rows never split
settlement out of their fees, the two are one line, so it still adds up. A half-stopped condor counts its
stopped side alone, as its gross does. **How they ended** counts each
ending with its net. An ending is one rule (`endingSql`), which the row's words, the counts and the
`?ending=` filter share, and it agrees with the row's `exitKind`: a side held to the close that finished
in the money is `settled`, whatever the other side did; else a stop is `stopped`; a close the loop forced
before the bell is `early`; a condor with a side still held is `part`; the rest `expired`. Pressing an
ending narrows the table to it. The largest win and loss clear the table's filters, sort it by net and
open there.

The table (`ClosedTradesTable`, state in `useClosedTable`) names each condor's arm, since several arms
often hold the same strikes. Costs are signed, so entry through settlement add up to the net as read;
slippage is a measure beside them, already in the fills. Price, quantity and IV rank start in the columns
menu (`hiddenAtFirst`). With a filter on, the footer says what the rows left add up to. As the card
narrows it drops slippage, then gives a trade two lines with its arm and ending under its strikes, then
keeps the time, the condor and the net; the net is never cut. An opened row (`MeicTradeDetail.tsx`) shows
how far the trade went, where its money came from (the attribution's parts to the gross, then the row's
own costs to its net) and how it got in, each saying so where nothing was recorded, with the full
attribution and the full record one press away. `?trade=<id>` opens one trade.

**MEIC's sessions tab** (`pages/Meic/MeicSessions.tsx`) is every session of the scope with a close, a line
each. One read (`/api/meic/sessions`, `readMeicSessions`) serves the lines over the rows the history tab
lists, so a session opened there adds up to its line here; the totals, the periods, the calendar and the
table are all sums of those lines (`lib/meicSessions.ts`) and cannot disagree. A session holding a condor
without fees has no net, and neither has any sum over it. Where a session never recorded settlement apart
from its fees, settlement reads n/r and the fees hold it, so gross less the costs is still the net. A session
is up, and a condor won, when its net is above zero; the average is over sessions with a close. Weeks start on
Monday and months on the 1st (ET), each cut to the era.
The calendar lays the lines over the marks the arms' calendars share (`scopedSessionDays`) and the market's own
holidays and early closes, through today: today is ringed, and reads open until something closes. With every
arm, a session only the set-apart arms closed on reads $0, and one no arm closed on reads a dash. It draws the
newest 26 weeks, a chip saying so when there are more, and turns on its side (a week a line) where the card is
too narrow for its weeks; a cell shows whole dollars where they fit and thousands where not. A cell opens that
day on the today tab, and a line of the table (every session, 20 a page) opens it on the history tab, in the
same ledger. The cuts by entry (weekday, hour, short-call delta, wing width, symbol) come from the deep read;
a cut or a group too thin to read (`powerNote`, `foldThinBuckets`) is left out and listed on a chip. The live
ledger adds the account's value, which no picker narrows.

**MEIC's today tab** (`pages/Meic/SummarySlide.tsx`, #1739) reads one window, in the plain look. Its
slide sets `ownControls`, so the frame's header keeps only the title, the ledger's badge and the loop
pill, and the head card, "Which session is this?", holds the rest: the ledger, the range, the session
(the arrows step it, the date between them picks one), the symbol, arm and era pickers every other MEIC
tab has in its header, and chips for a latest session that is not today, MEIC's tested status and the
measurement-integrity strip. It stands in every state, an error and an empty window included.

"How did it go?" is one card. On the left: the closed net with the condors won and, over several
sessions, the sessions up; net per condor on a line with its 95% interval; what is open, return on risk,
premium kept and fee drag. On the right a column that adds up to the cent: premium sold,
less stopped legs bought back and legs settled in the money, is the gross; less fees and settlement fees,
it is the net. The reader derives the first part (`exits`, `summariseExits`): a side held to the bell
costs its recorded settle value; a stopped side costs its stop, never also its settle value; and a
force-closed condor's settle value was never paid, so what closing it early cost is a line of its own,
**closed early**, shown only when there is one. A half-stopped condor counts its stopped side alone, as the
ledger's gross does, until the held side ends. An old row whose exits were never split by side is on that
line too. Slippage is a chip: it is already in the fills.

While any settled condor in the window never recorded its fees the reader returns the net null
(`feesMissing` says how many), and every figure read over it is n/r too: net per condor, the win rate,
fees, fee drag, premium kept and return on risk. By arm takes the same rule row by row, as do an
entry hour, a delta, wing or weekday bucket, the sessions won and lost and the pairs' fee bar. Every MEIC
reader builds a net through `readers/meicNet.ts` (`MEIC_NET`, NULL without fees, and the `FEES_MISSING`
count beside it), so the sessions tab and
the forest's realised figure read n/r the same way. So do the day and cumulative series: the
performance chart stops before the first day holding such a condor, and the net, the fees, the ratios and
the figures over the whole record read n/r; a day, week or month holding one has no bar; and the deep calendar's day and its week read n/r. Each card says where its
series stops and why.

While the window reaches today (all time does) and something is held, `partial_entry` included as the loop
counts it, the reader marks it as Live marks MEIC's book (`meicOpenMark`: entry credit plus the close at
the stream cache's mids, less fees to date), outside its memo so the mark moves with the quotes: the card
adds the mark and the marked net (closed plus open, before closing costs), and a chip gives the mark's
time. A condor with one side stopped is marked whole: what the stop paid, and the mids of the side still held.
Its stopped side is in the closed net too, so the marked net takes that part off once (`openMark.booked`). A held
condor it cannot mark (an entry filled in part, a held leg without a fresh quote, a past session's row, no fees)
makes both n/r, and a chip says how many. Held in a past window, it is
counted with its open risk and not marked.

"Which arms and hours made it?" puts by arm beside by entry time. By arm lists every arm even when one is
picked, on bars that share one scale around zero, the set-apart groups last with a chip in place of a bar
(its hover card gives the group's net and trades). Past eight rows it shows the ones that moved the net
most, whichever way, and control, with the rest a press away. By entry time draws each hour over or under
one zero line, per condor or in total. A week or longer adds "Which condors paid?": wing width, short-call
delta and weekday. "How did the legs end, and why were the rest refused?" gives each side's endings as one
bar, with the premium it sold and what it paid back, beside the refusals ranked by count. A leg the ledger
calls expired counts as settled in the money when it was held to the bell with a settle value; the pair
figures (both sides worthless, both stopped, the fee bar) are in that card's help. A window with nothing
closed or held keeps only the refusals, and by arm when the set-apart arms traded.

**A summary follows its page header.** MEIC's slide always took the page's scope and session; the
generic `/api/summary/:module` summaries take it the same way, so the header's arm /
symbol / era / date controls act on the summary tab. The manifest passes `scope`
(`{arm, symbol, era}`) and `day`/`onDay` into `ModuleSummary`, the route forwards `arm`/`symbol`/
`era` beside `date`/`range`/`mode`, and `SummaryQuery` carries them. Each reader applies them
through one shared `scopeTrades` post-fetch filter over its own `SummaryTrade[]` (so every module
narrows the same way); a single-symbol book with no `symbol` on its rows is not filtered on one it
never had. Era is read only by a reader with an era model (flies, via `eraClause`); a module whose
header has no scope control passes none and keeps its own `?day=` arrows. Scope narrows the whole
summary, the by-arm card included — deliberately unlike MEIC's comparison card, whose by-arm table
never narrows.

**A summary says how sure it is, and a win rate never stands alone** (`docs/trading-book-review-plan.md (tag archive/docs-2026-11)`
B2). `shapeOf` gives the hero's shape n, mean, sample sd, a Student's t 95% interval of net per trade
(t table under 30 trades, 1.96 from 30), t, the win rate's Wilson interval, and a skew flag both ways
(adjusted skewness ≤ −1 left, ≥ 1 right). The net card's per-trade face shows the worst trade, the
interval and t, an early-estimate note under 30 trades, and the skew note. The win-rate card always
carries net per trade beside the rate and takes its tone from net per trade's sign, never from the
rate passing 50% — an 85% premium seller that loses money reads red. Null where it cannot be said
(one trade has no sd; no spread has no interval). Overlap is flagged (`overlapOf`): when sessions
closed several trades, or (where a reader passes `entry`: bwb, curve) trades were held alongside another
in their arm, the per-trade face says the interval reads narrower than it is. A reader without an entry
session reports the same-session count only.
The per-trade face also states mean R (B3) with its interval, where the module passes `heroOf` a
risk: net over the defined max loss at entry -- bwb's worst case from its widths, curve's
`entry_max_loss`, earnings' `capital_at_risk`, calendars' debit. contango (a fund) and flies (no
per-trade risk) have none, and say nothing; pmcc's long cost is not its max loss, so it is left out.

**The scope is SQL too, not only the settled roll-up.** `scopeTrades` narrows the rows a reader
sums, but a reader also counts things straight from the ledger — an open-position count, the
session list behind the day arrows, pmcc's shorts/rolls/exposure activity. Those go through the
shared `scopeClauses` (or a subquery built from its `conditions`), or the page shows two scopes at
once and `ModuleSummary`'s `trades === 0 && open === 0` empty state stops firing, drawing a hero of
zeros. The day arrows step through the sessions the scoped trades actually have, so an arm-scoped
summary never lands on a day that arm did not trade. Two things to know reading a scoped flies
summary: the header's own date list comes from days that have any position, while the summary's
latest day is the latest that **settled**, so with no date picked the tab can sit a session off the
others; and the header's symbol filter only bites once the era is widened to ALL, because the
default SPX era already pins one symbol. bwb's rows carry no symbol, so it is never filtered on one.

**Live** (`/live`, `lightbox/manifests/LiveLightbox.tsx`, `pages/Live/`) — six tabs: `today` (where
`/live` lands), the account-wide `positions`, `portfolio`, `wheel` and `pmcc`, and `flies`, the one live loop with a page of its
own (hidden when that module's live switch is off and the loop is idle, see *What is off*). The
account-wide set is `LIVE_ACCOUNT_WIDE` in `lib/visibility.ts`, the one copy: those tabs are always shown and wear the
suite badge. When the evaluation holds more than one account, a select in their header picks the one they draw
(`?acct=`, which rides along between the tabs): the first, the main login's, by default, or `all accounts`. The simple view lists `today`, and the four account views (flies is retired and off by default). `/live/meic` and `/live/execution` land on `today`. `test/manifestSlides.test.ts` holds every manifest's tabs equal to its `navGroups.ts` declaration. The
`flies` tab is the pilot's day over `GET /api/live/flies` (`routes/live.ts` → `readers/fliesLive.ts`), composing existing readers
(`services/liveLock`, `readFliesLoopStatus`, `readFliesJournal`, `readFliesAnalytics`) plus settled
net per period, the intraday series and the broker account. Rules, stated on the page:

- **Period tiles are settled net only** — the core.ledgers flies rule (`gross_pnl - fees` over
  `status = 'settled'`, by `trade_date`), mirrored and pinned by
  `server/test/flies-live-reader.test.ts`; today reads zero until the bell, with the paper control's
  figure beside each tile.
- **A mark is a mid, not a fill.** The intraday curve and "now" tile are the loop's own
  `fly_live_marks`, summed per tick with peak-to-trough drawdown; an unpriced tick is a named gap,
  never interpolated.
- Market series are read-only from other stores: SPX from `gex_spot_history` (baselined on
  `prev_day_close`, else the first tick, and the payload says which), VIX/VIX3M from
  `market_regime_history` (`usable` rows only), clipped to regular hours. Buying power is the loop's
  own gate figure against `live.max_open_margin_dollars`, so page and gate cannot disagree.
- The broker account rides `services/brokerBridge`, a memoised subprocess over the orchestrator's
  `positions` verb (masking and mid-is-not-a-fill flags stay in Python), and is **non-blocking**:
  return what the memo holds and start a refresh; a synchronous spawn skeletons the page for 10–20s.
- `readOnlyDb`, not `withReadOnlyDb`, for the live ledger: "no live ledger here" and "the read threw"
  are different facts and the page shows which. No button here touches an order.
- **Before today's session opens, the page is the last session the pilot settled** (`sessionBasis`,
  `resolveLiveSession`), and says so. "Opened" is evidence, not a calendar — the rule
  `sessionPeakWorst` holds by: a `fly_snapshots` row at or past 09:30 ET in either ledger, or a live
  position dated today.
- **The flies order-alert daemon** (`services/alertDaemon.ts`, on `/api/system`), read off its own pid and
  status files, is ok, stale (alive but no heartbeat for three 30 s slices — the silent-websocket case), down
  (dead on an armed day) or off. Stale and down are warnings in the top bar's problem list; ok and off show
  nothing. Never an error: a dead daemon costs fill latency only.
- **Return on session peak risk** is settled net over the session's peak open worst case — the
  gate's own figure, so a day that recycles its budget can exceed 100%. Never call it "max risk":
  that reads as the buying-power cap, which is a limit, not a use. One implementation,
  `readers/fliesPeakRisk.ts`, serves the Live page, the flies session tile ("daily peak risk") and
  the flies performance slide (in place of return on capital traded, which flies cannot carry). The peak,
  in order (`peakSource`): `booked`, flies' own figure on the settled book (`fly_books.peak_risk`,
  actual fills, the one `core.analysis` reads, so this and the analysis slide agree); `recorded`,
  the live loop's `fly_live_marks.open_margin`, for a session not yet settled; `replayed` from the
  positions (`analytics/fliesPeakRisk.ts`) where neither exists. The tick record is not the settled
  figure: it can hold an entry's limit price before a better fill is reconciled, and an order
  working at that tick that never filled, so it sat above the booked peak on 7 of 21 live sessions
  (flies' `run.py backfill-peak-risk` names each). A replay prices a position in its final state
  at its recorded `floor_dollars`, never off its `fees`, which by then include settlement. Only
  finished sessions that carried risk count, with the numerator matched to them.
- `hasColumn` memoises by file name, so a test ledger is a temp file, never `:memory:` (every
  in-memory database shares one name, and a second would be answered with the first's schema).
- The performance block carries both flies study tabs for the configured `live.arm`, never
  recomputed: the **completion** slide (`readFliesPerformance` in live mode, rendered through
  `PerformanceTab.tsx`'s own exported cards) and the **performance** slide's calibration reading
  (`core.metrics` over `live_trades.db`, rendered by `MetricTiles`). Their two max drawdowns differ on
  purpose — daily against per trade — and the page labels which is which.

**MEIC's live read** (`GET /api/live/meic`, behind `pages/Live/MeicLivePage.tsx`'s hook and tables; the page itself has no tab, and Live Today's orders read it) →
`readers/meicLive.ts`) is MEIC's live loop from files alone: the arm record (armed =
dated today; past `live.disarm_time` is said), the halt flag, the orphan / hold / broker-health files
beside `meic_trades.db` (read as `core.execution` reads them: an unreadable hold file is held), open
ICs (`live_loop.overdue_settlement`'s status list; `pending` is a working order with no entry cash; a
side with a recorded close cost is closed) and resolved history (`stopped`/`expired`/`force_closed`)
through `meicTradeCash` and the MEIC history table's columns, less slippage (a live fill is the
broker's). Cancelled rows are in neither table. No curve or feed: the live loop writes no marks and
no `loop_log`, so there is no loop pill either. Pinned by `server/test/meic-live-reader.test.ts`.
**Live vs paper** (`pages/Live/MeicLiveGap.tsx` over `GET /api/live/meic/gap` →
`readers/meicLiveGap.ts`) follows the history: each live condor beside the paper arm `live-shadow`
(`follows_live`, so it trades what the `live` block trades) from the first live session on, until `live-shadow` retires (its `arm_retired` break in the paper ledger); from then each session is set against the twin (`shadow_of`, found in the machine registry by `meicTwins`) of the arm live ran that session, read from the live ledger's entry attempts (`mirrorRows`), and a session whose arm has no twin is listed (`unmirrored`) and shows its live condors with no paper side, never another arm's twin. Paired
per session with the same strikes first, then entry order. The gap is live net less paper net, + in
live's favour; paired totals are the sums of their rows, and paper condors on days live sat out are
counted on their own line. Pinned by `server/test/meic-live-gap.test.ts`. The **execution by week** card
(B10, below) is on no tab now. Its gap is against the same paper arm but over every session live was
working, so it also counts the entries live missed; each card says which sessions it counts.

**The ladder's `today` tab** (`pages/Ladder/LadderToday.tsx`, its lot rows and price chart in
`LadderParts.tsx`) shows one session of one ledger: paper (`GET /api/ladder/day?date=`) or live
(`GET /api/ladder/live/day?date=`), both through `services/ladderDayBridge.ts` from the module's `cli day`
(`day.py`). It brings its own header (`SlideDef.head`) in place of the frame's badge, loop pill and arm
picker: the Paper/Live switch, the day stepper (`?day=`, the latest session when absent; the date opens
`DayCalendar`, that arm's sessions), then chips. Live's chip reads "live, real money" only when the module's
status says `mode: live`, "live, practice run" in dry-run and "live, state unknown" when the status did not
answer, with the masked account beside it. "history test failed" always shows. Arms go by plain names
(`lib/ladderWords.ts`); one the console has no words for keeps its config name.

- **What did each arm do?** (paper) One row per arm, live's twin first: what it bought, lots sold and their
  net, and a chip for a step it reached and did not buy. Pressing a row picks the arm the cards below read
  (live's twin until one is picked). The arms share fills, so nothing adds them.
- **What happened, and is live ready?** (live) The lots bought and sold, what was paid, the net of the lots
  sold, how far the open lots moved, and a dialog of the session's orders (in dry-run, the ones it would
  have sent). Beside it, **Ready and armed**: the module's own status (`live_loop --status`), the shares at
  the broker against the ledger, the loop's last run, orders not confirmed and every check in a fold. That
  card is always about now, and says so on a past session. On a past session, or once today's arm is
  ended, a chip on the first card says how the session was armed, from the suite's arm journal: a standing arm
  covers every session until it is ended. A standing arm after `disarm_at` reads as armed
  with the session's buys over; a failed read is "Not known", never ready or not ready. Whatever stops buys
  is a chip on the card. Arming stays on the Live page: nothing here arms or disarms.
- **What is open, and what is it worth?** The lots held at the session's close at its last recorded bid,
  before fees; then sold net + open lots at the bid + the open lots' fees (buying and selling, by the fee
  schedule) = the total, which is the performance tab's total for that session (a live lot split since then
  aside: this tab reads it on today's terms). Each fund's
  lots share one price scale: paid, bid and sell price. The count and dollars read against the limits only
  on the latest session, since the config holds today's limits. A lot with no bid makes the open lots, their
  fees and the total n/r.
- **Where is the price, and where would it buy next?** Each fund's session by five minutes with the close
  before, its fills, the lots' sell prices (one too far above the session is named over the chart, not
  drawn) and the stretches with no quotes. Under it the next two buys, each with what keeps it from buying
  (a full limit "waits for a sale"; only on the latest session, since the config holds today's limits; a fund the arm
  only holds a lot of says it does not buy it) or, on
  live, whether it rests at the broker. Once the session is over
  and its close has posted they are the next session's. Live records no prices, so both ledgers read the
  paper loop's.
- **Did paper do the same?** (live) Live beside its paper twin, and whether they bought, sold and hold the
  same lots, by the module's `paper_twin.same`. Never added together.

Every dollar, step and count is the module's; the page works out only the distances in percent, which lot sells
next and whether every fund's first step waits on a full limit. A practice run is read from the session's own
record, never from what the config says now. Pinned by `server/test/ladder-day-bridge.test.ts` (the last
tests run the module's own `cli day`), `web/test/ladderToday.test.tsx` and `web/test/ladderDay.test.tsx`.

**The ladder's `history` tab** (`pages/Ladder/LadderSold.tsx`) shows every lot sold, by the day it sold, paper
(`GET /api/ladder/sold`) or live (`GET /api/ladder/live/sold`), through `services/ladderDayBridge.ts` from the
module's `cli sold`; the module computes every figure. `from`, `to` and `fund` are in the address. Paper reads
one arm, the one picked (shared with today and open lots), else live's paper twin: the net of its sold lots,
its open lots at the bid after fees, and the two together: during the session the total the today tab gives,
outside it at a newer overnight bid where there is one, which the card says with its time. A total with an
unpriced open lot in it is n/r. A range shows only the lots sold in it: open lots belong to no past week, so
there is no open side and no total. "All arms" (`?arms=all`) lists each pair of trades once with every arm that
made it and its own net, and adds nothing up, since the arms share fills. Then how many days lots took to sell
beside how old the open ones are, in calendar days. Each lot is a row with its costs in their own columns; a
press opens it on the bids recorded while it was held, the buy's dot pulsing and then the sale's (`GET /api/ladder/sold/lot`, `/live/sold/lot`, from
`cli sold-lot`), the prices it was bought and sold on, and its money. Live records no prices, so its bids are the
paper loop's, and it splits the fee into the buy's and the sale's and marks a lot still on the schedule's fee.
Pinned by `server/test/ladder-day-bridge.test.ts` and `web/test/ladderSold.test.tsx`.

**The ladder's `open lots` tab** (`pages/Ladder/LadderLots.tsx`) shows what is held now and the room left,
paper (`GET /api/ladder/held`) or live (`GET /api/ladder/live/held`), through
`services/ladderDayBridge.ts` from the module's `cli held`; the module computes every figure. Paper lists the
arms by what makes them buy, never added together, and reads one: the arm picked (shared with today),
else live's paper twin. Then the open lots at the bid: the worth, the cost and their difference before
fees, then the fee schedule's buying and selling fees and the net. A lot with no bid is n/r:
left out of the sums, counted and its cost named (the arms list reads n/r for the whole arm). Each fund's lots are drawn on one price scale: paid,
bid, still to rise, sell price, the lowest bid since bought and, on a falling target, the next lower price
and its day. The fund's heading gives the bid's time, and says "overnight bid" when it is one. The room
left is the arm's own limits: lots, each fund's lots where there are several, the dollar ceiling and, live
only, the loss limit, with the lots and resting buys the live planner counts: a lot waiting for a person, or another arm's, is
shown and set apart. Live records no prices, so its
marks and lows are the paper loop's. A live lot with no working sell says so, unless the loop is a dry run.
Pinned by `server/test/ladder-day-bridge.test.ts` and `web/test/ladderOpenLots.test.tsx`.

**The ladder's `arms` tab** (`pages/Ladder/LadderArmsTab.tsx`) shows how the arms differ, paper (`GET
/api/ladder/arms`) or live (`GET /api/ladder/live/arms`), through `services/ladderDayBridge.ts` from the module's
`cli arms`. That read puts together the today, open lots and history reads, so a figure here is the figure there.
Arms are listed by buy rule, never ranked and never added.

- **How do the arms differ?** (paper) One row per buy rule: the price it starts from, every level down to its cap,
  and which the lowest ask has reached since those levels started (the session, the close an `Every close` arm
  prices from, or the last lot bought). Arms fold into one row only when their rule, step and start agree. Each row
  draws one fund: one where the rule prices from a lot, else live's. Then the sell rules, fixed and falling, drawn
  against days held. Every percentage and day is the arm's own, from the read,
  and a fund it trades at a drop and gain of its own is named under the rule.
- **What does each hold, and what has it made?** (paper) Lots held of the places it has, net of sold lots, open lots at the
  bid, their fees and the total, which is the history tab's. A bar puts sold and open on either side of zero. An
  arm holding a lot with no bid has no total. An arm switched off stays while its lots are on record.
- **What is each waiting for?** (paper) Each fund's next buy and how far under the bid it is, or what stops it, and the nearest
  sale. Bids are as on the open lots tab, an overnight one named with its time. Once a session is over and its
  close has posted, the levels are the next session's; a loop that has not run lately (live unarmed) still
  shows the session ahead, from the closes the paper loop recorded.
- **Under Live**: the rule with each step's state, the limits and whether a person has armed it (from `live_loop
  --status`; a failed read is "not known"), what each lot sells at, and live beside its paper twin. The two are
  counted from the later of their first days, live's being its first order at the broker, by the day a lot
  sold, on the funds live buys, holds or sold over those days; sales before that are left out and named, and a lot
  still open counts whenever it was bought. With no arm following live's sizes the twin is `live.arm`'s own, and
  the card says its sizes differ. Nothing here arms or disarms.

Pinned by `packages/ladder/tests/test_arms.py`, `server/test/ladder-day-bridge.test.ts` and
`web/test/ladderArms.test.tsx`.

**The ladder's `decisions` tab** (`pages/Ladder/LadderDecisionsTab.tsx`, its words in `ladderDecisionWords.ts`) shows
whether a price reached a buy step with no lot bought, what the loop did, and whether it was watching all day, paper
(`GET /api/ladder/decisions?date=`) or live (`GET /api/ladder/live/decisions?date=`), through
`services/ladderDayBridge.ts` from the module's `cli decisions`. The header's stepper picks the session; a card that
says "since" runs from live's first order, or each arm's first session, to now.

- **A skipped buy** is a price that reached the next step with no lot bought there, once for each fund on each day,
  half days left out. Paper journals its own, with the limit. Live does not, so the module works live's out from its
  steps and orders and the prices the paper loop recorded, takes the reason from what live noted for that minute, and
  the card says so. Only full sessions in which a check could place an order count; the others are named. A
  rule whose steps move with each lot or close has none to work out, and reads "Not known"; a shown session that does
  not count reads "Not counted", with why. A step refused and later bought is not skipped.
- **Under Live**: the session's steps against its low, last close and bid, every skipped buy by reason, the log, the
  orders by how they ended (every order and refused cancel behind a link) and the alerts in the header.
- **Paper**: every arm at its step on each fund, each row picking the arm whose log is read (live's paper twin until
  one is), and each arm's skipped buys by the limit that stopped them, a card that adds nothing across arms (the day's own count is
  every arm's).
- **The log** leaves out the notes written every day whatever happened; "Every entry" has them.
- **The loop through the day**: the minutes checked in full, each missed stretch and why, and when each live order
  rested. Trouble that came and went is a count between two times, since live's journal keeps no more, and the minutes
  then read "at most". Paper counts a minute only when every fund had a fresh quote. A half day's hours end at 17:00, with its
  extended trading.

Pinned by `packages/ladder/tests/test_decisions.py`, `server/test/ladder-day-bridge.test.ts` and
`web/test/ladderDecisions.test.tsx`.

**The ladder's `performance` tab** (`pages/Ladder/LadderPerformanceTab.tsx` over `GET /api/ladder/performance[?since=]` and
`/api/ladder/live/performance` -> `services/ladderDayBridge.ts` -> `cli performance [--since] [--live]`,
`performance.py`) reads each arm with its open lots counted. Every dollar, place and fall is the module's.

- **Every arm, sold and open**: the arms by total, live's paper twin first and set apart, and the picked arm's path.
  The total is the history tab's own, to the cent. An arm takes a place only over days it ran in full: one that
  joined later, is switched off, never bought or has a lot with no price says so instead (owner's call). The path
  is the lots sold plus the open ones at each session's last bid; a session with no bid for an open lot is a gap.
  "Since" counts from a later day (an arm's first, or a rule change): the lots sold from it on, and every open lot.
- **Deepest fall and money tied up**: the furthest the total stood under the best it had reached, at each
  session's last price and now (owner's call), every arm drawn over the same days and dollars, and
  the deepest named, live's twin aside; what the lots open
  at each close cost, on average and at most; the oldest open lot and how many are past 18 days.
- **Live and its paper twin**: the arms tab's comparison, over the days both ran, with each side's deepest fall.
  It keeps those days whatever "since" says, and is the same card in both modes.

Under Live the tab is the live ledger as one book: its path, its deepest fall, and the money tied up against its
ceiling. The arm picked is the one the today, open lots, history and decisions tabs share. No win rate or Sharpe
ratio is shown: nothing is stopped out, so sold lots nearly always gain (owner's call). The session calendar still
reads `/api/performance/ladder`. Pinned by `packages/ladder/tests/test_performance.py`,
`server/test/ladder-day-bridge.test.ts` and `web/test/ladderPerformance.test.tsx`.

**The ladder's `costs` tab** (`pages/Ladder/LadderCostsTab.tsx` over `GET /api/ladder/costs` and `/api/ladder/live/costs`
-> `services/ladderDayBridge.ts` -> `cli costs [--live]`, `costs.py`) asks what fees took and whether paper fills like
live. Every dollar, share and gap is the module's.

- **Fees in each arm** (paper): each arm's money from gross to its total, sold and open, as the history tab has it, with
  the fees as a share of the gross. An arm whose sold lots made no gross has no share. Nothing is summed across arms.
- **The quote at each of the twin's fills** (paper): what live's paper twin paid and sold at, and how wide the quote was.
- **Fees on lots sold** (live): the same money for the live ledger, and its fees by who said them (the broker, or the
  fee schedule until the broker's record is read) and by side. A side is often under a cent, so the sales are the
  recorded fee less the buys: rows and columns add up (owner's call), and the sales carry each lot's rounding.
- **Live beside its paper twin, lot by lot** (live): lots matched by fund, day and step over the days both ran, how many
  fills were at the same price, and what the others were worth to live: its recorded cash less its shares at the twin's
  price (owner's call). A lot or a sale only one side has yet, and a lot live restated for a split, is shown and not compared.

Pinned by `packages/ladder/tests/test_costs.py`, `server/test/ladder-day-bridge.test.ts` and `web/test/ladderCosts.test.tsx`.

**The ladder's `changes` tab** (`pages/Ladder/LadderChangesTab.tsx` over `GET /api/ladder/changes` and
`/api/ladder/live/changes` -> `services/ladderDayBridge.ts` -> `cli changes [--live]`, `changes.py`) asks whether any arm
is ahead of the one it changes a rule of, and which rules changed. Every dollar, range and reading is the module's.

- **Every change under test** (paper): each running arm beside the arm it differs from by a rule, worked out from the two
  arms' rules. Both sides count only lots bought since the later of the two began (the day it joined, or its first lot), or since a rule change that restarts
  the count, sold and open, after fees (owner's call), to the last session that is over. Two arms that buy different funds are compared
  on the ones both buy, and the row says which. The gap per session has the
  suite's 95% range and is read from 10 sessions. A falling target no lot has reached reads "not used yet".
- **The picked change** (paper; the arm carries over from the other tabs): the two rules line by line, each fund at its
  own percentages and the funds each buys where they list them, and the average
  gap with its range as sessions add up. A session with no price for a held fund is carried into the next with one.
- **Rule changes** (paper and live): each day a rule or limit changed or an arm joined, from the loop's own record, and
  whether it restarts a count. No new lots on a half day restarts none (owner's call).
  Live's list starts at its first order: what was written down before is how it started.
- **Which lots made the gap?** (paper): the lots the picked arm and the other do not share, as they stood at the close the
  figures are as of, the biggest differences first. Two lots are one buy when both arms bought the fund on the
  same tick of the loop (owner's call). A sold lot is net, an open one is at the bid before fees; the gap on lots sold, on
  open lots and in the open lots' fees add up to the difference. The card lists five (six when there are only six) and a dialog lists every one.
- **Has each new rule done anything yet?** (paper): for a falling target the lots sold or waiting at breakeven, or the
  first day one can get there, and the same for its last step; for another way to buy, the lots that differ.
- **Is live money testing a change?** (live): always no, with the rule live trades, the rule its lots were bought by, its
  funds and its limits.

Pinned by `packages/ladder/tests/test_changes.py`, `server/test/ladder-day-bridge.test.ts` and `web/test/ladderChanges.test.tsx`.

**A ladder arm's page** (`/ladder/arm/<name>`, `pages/Ladder/LadderArmPage.tsx`, words in `ladderArmWords.ts`) is paper only,
with no Paper/Live switch, whatever side the console opens on. It adds no read: `cli arms` (which carries each arm's
open lots), `cli performance`, `cli changes`, `cli decisions` and `cli costs`, and live's performance on its twin's page
alone. Opening it picks its arm, so a ladder tab opened from there opens on it.

- **What is its rule?** The arm, the day to count from (its own first day at the earliest) and where it buys, when it
  sells and its room. The day picked reaches its record and its days to sell, and both carry it as a chip.
- **What has it made?** The performance tab's own figures: gross to total with every cost, the path and how far it
  stood below its best. `per_lot` (net of the lots sold over their number) and the arm's own `sessions` are the module's.
- **What does it hold?** Each fund as a ladder: a rung for every sale, the bid and the next buy, placed by the
  module's percent from the bid, every fund on one scale. Labels move apart; rungs never do. No buy is drawn while a
  limit stops it, and the line under the ladder says which. The paper loop sells only for an arm that is on, so a lot of
  one that is off has no rung, no sale price and a "not being sold" chip. A fund the ladder no longer buys keeps its
  sales, at the last bid its lots were marked at, labelled so.
- **Is its one change helping?** For an arm that changes a rule of another: the changes tab's reading, range and gap,
  and the lots behind it. An arm others are measured against lists them. Live's twin shows the performance tab's pair.
- **How long do its lots take, and what did it miss?** Days held, buys skipped by limit, and the rule changes that touched it. An arm
  that is off reads as not counted, never zero.
- **Where is the rest?** The other tabs with one figure each, over the arm's whole record; the buys in
  Decisions are one session's.

Pinned by `web/test/ladderArmPage.test.tsx`.

**Ladder help** (`pages/Ladder/LadderHelp.tsx`, words in `ladderHelpWords.ts`; `/api/ladder/guide` ->
`services/ladderDayBridge.ts` -> `cli guide`, `guide.py`) is the same in Paper and Live. It says what the rule does and what
its tests found, works one made-up week, gives the day's clock and how paper reads a fill, lists what can stop a live buy,
sets paper beside live, and links every tab by its question.

- **Settings are underlined** and read as the loops resolve them. One the arms do not share says each has its own; a part
  that does not read shows n/r with why in a chip, and the rest of the page stays.
- **Verdicts are the local register's** (`/api/backtest/studies`). The lead counts only the tests of the rule itself: a pass
  on a change to it (items 27, 96 and 135) never reads as an edge. The other ladder studies open in a dialog.
- **The week's money is the module's**, at the rule's own drop and gain and the default lot size whatever the settings say.
- **The stop list covers the settings and what a tick can meet.** The page test fails when the decisions tab has words
  for a reason not to buy that this list leaves out.

Pinned by `packages/ladder/tests/test_guide.py`, `server/test/ladder-day-bridge.test.ts` and `web/test/ladderHelp.test.tsx`.

**The ladder's Live mode** (the header's Paper/Live selector, `?mode=live`, as on MEIC, BWB and flies; paper
is the default, and `/ladder/live` redirects to `/ladder/summary?mode=live`) shows the live
path's readout and nothing else: `pages/Ladder/LadderLive.tsx` over
`GET /api/ladder/live` -> `readers/ladderLive.ts` and `GET /api/ladder/live/status` ->
`services/ladderLiveBridge.ts`. No control, no POST, no arm, disarm, halt or config: the one control the
frame gained is the selector, which changes what is shown and nothing else, and arming stays on the Live
page. The frame's badge (on an arm's own page, the one with no header of its own) is `LIVE` only when
the module's status says `live.dry_run` is exactly false, `DRY-RUN` otherwise and `MODE ?` when the status
cannot be read, whatever the selector says; paper wears `PAPER`. The loop pill (on the other tabs
paper says only when its loop should be running and is not) follows the selector (the
live loop's own last tick under Live). Eight tabs have a live read, and a card with no data is left out
rather than drawn empty:

- **today**: described above.
- **open lots**: described above.
- **arms**: described above.
- **history**: described above.
- **decisions**: described above.
- **performance**: described above.
- **costs**: described above.
- **changes**: described above.

Help is the same in either mode. The ledger is absent on a machine that never ran the live loop, and then the tabs say live
has not run on this machine; a ledger that cannot be read says that. Accounts pass a masking step
in the reader whatever the ledger holds. Pinned by `server/test/ladder-live-reader.test.ts`,
`ladder-live-bridge.test.ts` (the last test runs the module's own `--status`),
`ladder-live-no-write.test.ts` and `web/test/ladderLive.test.tsx`.

**The Live page's `today` tab** (`pages/Live/LiveTodayPage.tsx` over `GET /api/live/today` →
`readers/liveToday.ts`) opens `/live`. It is two summary cards, then the list of live loops with the picked loop's card beside it. The loops card
(the suite's net, its parts as rows that add up to it, what is open at mark, armed and the halt flag)
is the loops' report; with attention items it carries a `needs attention` chip, a button that opens their list in place, over the
cards below (`AttentionChip.tsx`): each item is the loop, the condition and the module's own sentence, in
the order the reader gave them, with a link that picks that loop, scrolls to its card and outlines it, or goes to the
loop's own page when the module is off and has no card. A loop's row and card carry its own count as a badge.
The broker positions card (`WhatToDo.tsx`) summarizes the position evaluation: counts of the trades it
says to act on, of held shorts expiring within a week and of reports before expiry (and the income
trades that fit, to Portfolio), each opening Live → positions; the first three to act on in manage's own
urgency order with its reason and net P&L, and "All N on Positions". It re-ranks nothing and says so
when the evaluation has not been read. **The list** (`LoopList`) has every module with a live path but the retired: name, what it trades, arm and
dry-run chips, attention count, net today. The pick is `?show=` (replaced, not pushed; `?loop=` is the
lightbox's), and with none the page opens on the first loop that needs attention, else the first armed, else
the first (`firstPick`), chosen once so a poll never swaps the card or an arm dialog open on it. **The card**
(`LoopCard`) has net today with the day's counts, open, worst case, mark, the loss breaker and the arm switch;
beside them the net's parts as rows, entries, working orders and the live switch (`loopFacts`). The list sits
above the card from tablet width down. **Live results are read per arm and per
symbol, never pooled** (a loop may run a different arm from day to day, and one figure over two arms
describes neither): each loop read carries `pairs` (`LiveTodayPair`, built by `pairsOf` in
`readers/liveToday.ts`): today's resolved rows grouped by (arm, symbol) in the loop's own money layout,
with each pair's open positions, rows with no recorded arm first. MEIC takes the arm from the trade's own
`ic_trades.live_arm`, written at entry, and where that is empty from the live ledger's filled entry attempt,
joined by order id (`registryArm` in `readers/meicLive.ts`): the ledger's own `arm` column is the constant
`live`, not the strategy arm, so a trade with neither (before attempts were journaled) has no recorded arm. The ladder takes it from its lots; flies and bwb report
none. The card shows one line per pair (`PairLines`; a single pair that is the arm and symbol the arm strip names is not repeated) and the detail a table (`PairTable`); a loop with no
pair shows neither. The pairs add back up to the loop's day, so the loop's net stays the day's figure and
the split loses nothing. A loop's card opens the shared lightbox
(`?loop=`): *orders*, the loop's positions today as chains from its own live read
(`pages/Live/LiveTodayOrders.tsx`: MEIC's `/api/live/meic` open rows and today's resolved rows; bwb's
live payload and its history for the session; the ladder's `/api/ladder/live`, each held lot with the
sell resting at the broker, then the lots sold today; entry, a stopped side or the add-on, then how it ended
or "now"; earnings' own journal for the day, from the loop's `journal`), and *detail*, every field the old table's detail view carried plus what on the loop needs
attention. A tripped breaker or a failed read gives the card a red border. The hand
trades are a card of their own beside the loops (never in the total) with their orders card below, shown
only for an account that has something to say (`handHasContent`: trades, a warning, or a view that could
not be read; an empty day has no section); a retired loop (module off, holding nothing) is not
listed. Beside the armed chip, MEIC's, the ladder's and earnings' rows and cards carry a **dry-run chip**, shown whether or not the loop
is armed: `dry run` (no entry is sent), `live` (cherry: entries are sent) or `unknown` when the loop's status could
not be read, which is never shown as dry run. It is the loop's own `--status` answer (MEIC's `dry_run`, per login; the
ladder's `mode`; earnings' `dry_run`, `services/earningsLiveBridge.ts`), read by the route through the same memoised bridges as the arm switch
(`dryRunOfMeic`, `dryRunOfLadder`), never derived from the config here; a status that omits `dry_run` is `unknown`.
The card's ? (`DryRunTip`) says in plain words what a dry run is, that a held position is still managed, that
`live.dry_run` changes by hand in the module's config and never from the console, and what the other states mean.
Flies and bwb have no such setting and no chip. The arm switch (`ArmSwitch.tsx`, only while `live_arming` is on) sits under the figures, above the card's foot, working on every enabled loop. The page takes the plain look (`.pf-plain` on its `.pf-layout`, `tag={null}` on its sections): no section tags, plain titles, filled chips, figures without boxes, a zero in gray. Header badge: `2 armed · HALTED`. It **composes** the
per-loop readers (`fliesLive`/`flies`, `readMeicLive`, `readBwb`/`readBwbHistory` in live mode,
`liveBooks`' bwb read for absent-vs-failed, `readLadderLive` for the ladder; `readEarningsToday` reads earnings' `live_trades.db` itself: fees are the entry and exit cost less the settlement part the exit cost holds, the worst case the capital at risk, the mark the loop's latest usable one less the entry cost, and it has no daily-loss breaker) and adds only each loop's own `daily_loss_tripped` and
flies' `overdue_settlement` queries, mirrored and named. Attention: orphaned orders, held
submissions, a tripped breaker, overdue settlement, failing broker contact, an unreadable ledger;
"no limit" is never shown as a clear breaker. The suite total sums **only today's realised net**
(resolved today, gross − fees − settlement, broker fills): any loop's failed read makes it n/r, and
the worst case and the mark are each loop's own measure, shown per loop, never added. **The ladder is a
loop here** (arm file `state/ladder-live-arm.json`, ledger `live_trades.db`, its card links to its `live`
tab) with three honest differences: shares have no stop, so in the worst case's place its card and
detail show **open cost** (what the open lots cost, which is what they can lose), its open count reads
lots and shares ("2 (14 sh)"), and its mark is labelled **unrealized**; its breaker is a drawdown on the
open lots' mark that stops new buys, not a daily-loss limit, so the card says "no limit" and the
module's own gates sit on its tab; and the live loop stores no quote, so its held lots are marked at the
paper loop's latest recorded bid for each fund (the module's `summary --live`, asked by the route only
where a live ledger exists and memoised 20 s), or outside the loop's hours at the fund's overnight bid
where the streamer has a fresh one, less each buy's fees, net to date as every loop's mark. Its basis
says "overnight bid" and names any fund still at the recorded one, and its time is the newest mark's. A
lot with no bid or fee makes the mark n/r, and the suite's open-at-mark total with it. While the ladder
is at an overnight bid the total still sums every loop and says so beside it ("ladder at the overnight
bid; meic at the close", owner's call).
After the session its arm has ended, the card says so from the suite's arm journal (`endedArm`:
"Armed today 02:11–20:00", self-disarmed or disarmed, never "Not armed today"), and it lists the lots
bought and sold and each buy a dry-run loop would have rested (`ladderDayLines`, the journal's `dry_run`
rows). Its card is left out while `modules.ladder.enabled` is off and it holds nothing. `/live/today`
is this tab now, not an alias for flies. Pinned by `server/test/live-today.test.ts` and
`live-today-ladder-day.test.ts`.
**The hand row** (`readers/liveHand.ts`, `pages/Live/HandToday.tsx`) sits under the loops:
today's 0DTE trades placed by hand on the names manage leaves to the loops, which no loop manages,
stops, force-closes or settles. It reads TODAY's manage evaluation's `zero_dte` block
(`manage/zerodte.py`) and splits, reconciles and sums nothing: a fill is a loop's when its order id is
one a loop has published for its orphan sweep, and a held leg today's fills cannot explain makes the
mark and net null rather than part-counted. Its net is stated beside the suite total (the tile's hover
and the open-at-mark rows) and **never added to it**; the card below lists each hand order and the legs still
held. Fills are as fresh as manage's last snapshot (every 30 minutes), marks as its last re-mark.
On the card, red is kept for what puts today's figures in doubt (a leg that does not reconcile, a fill
after the loops' last publish). manage's caveats, and the earlier session's expired legs the broker
still lists until it processes the expiry (`expired_held`), are muted: they appear every morning after
a 0DTE session, and red there would teach the eye to pass over red. Pinned by `server/test/live-hand.test.ts` and `web/test/liveTodayPage.test.tsx`.

**The Live page's `positions` and `portfolio` tabs** read packages/manage's evaluation
(`readers/manage.ts`); `/live/manage` lands on
`positions`. `positions` is a card per trade (`pages/Live/PositionCards.tsx`; action needed and
holding are one card each), titled by manage's stable trade ID (`XYZ-260401-1`, kept through
rolls; the dialog marks a provisional ID and any ID a join merged into it with chips whose hover cards say what each means): the trade's action, its P&L net of fees, capture (manage's gross figure, the one take-profit judges, so labelled before fees) and short DTE,
and its broker order chain down the card (open, rolls, then "now, close at mid" with what the chain
took in), from manage's own `chain`. A trade with no reconciled chain shows its opening alone and
wears an amber "no chain" chip (the dialog's says earlier rolls are not counted). The ladder's shares
are one card and row a name, `SOXL · ladder` (an opened row shows the lots' table straight under it, the
card's five columns on a tablet or phone), from manage's `ladder` block: a gray `ladder` chip in place
of a verdict, the lots' mark P&L at the bid before fees (so labelled; at the last session's closing bid, named with its time, when there is no bid) where a trade shows its net, the
next target and how far the bid is from it, and in place of the chain a table of the lots (cost, sell to
close limit, to target, mark P&L) whose total row adds them up, with the broker's share count against the
ladder's (amber when they differ, on the leftover shares' own row too). A minute re-mark of the cache's
mids never moves it: its figures are the evaluation's, which manage's minute re-mark moves. The evaluation's
closing order, proposed roll and "what it can still do" cards carry their basis as a chip at the
card head ("at mid", "modelled", "modelled at <date>") with the caveat in its hover card. Both sections take the plain look (`.pf-plain`): a trade's P&L carries its sign and color and its card's edge does not repeat it, a zero is gray, and `hold` and `ladder` chips are gray so that only a trade that needs something has a colored chip. With one account drawn its figures (`AccountTiles`) are in the evaluation card, whose foot links the ruleset and the pricing; with every account, each has a card of its own. Chips filter (all, needs action, rolled, and time
spreads: every trade manage shapes `calendar` or `diagonal`, `TIME_SPREAD_SHAPES`) and sort by
P&L net either way (`?show=`, `?pnl=asc`), a trade with no net last; a card opens the shared
lightbox (`?trade=`) with the whole chain, every leg, each order's fees and the chain's running total
(the sum of its own signed cash, nothing re-priced), and the evaluation's detail. The ruleset follows;
`portfolio` is
the account as one book. Both open with the same evaluation
header (its caveats qualify both) and the same account figures, in the header's card when one account is drawn and in a card each when several are. **The portfolio
tab is laid out by question** (`pages/Live/PortfolioLayout.tsx`): am I inside my limits (`LimitTiles`: a tile each for the
stress, the largest name, delta, theta and buying power, over or inside by manage's own flag, each scrolling to
its card, and one more while a limit the room card lists and no tile judges is past), what if it moves (the stress limit on a cash account, `bands.stress`: the loss against its cap, what is
left after each of the next two expiries, and the trades behind it, where one estimated or not priced keeps
its own row and the rest past six are summed; then the stress figures with break-even beside the small risk
graph with its legend under it, then the risk matrix, which turns on its side on a phone so every move
fits), which way am I leaning (one name's normal day against its line, `bands.name_day`, a warning only; the
trades that report before their short expires; a direction card, delta over a line that marks it against its band,
with what 1% is worth and, while delta is outside its band, the sized hedge's headline, with an ideas link; and
where the delta comes from), where did the P&L come from (`pnl_source`: positions and 0DTE for the week, the month
or three months, with dividends, deposits and the part not explained said apart, so the rows add up to the
net liq change; a month's bars beside it), am I paid enough (an income card, theta over the same line, then the
premium pace's target, and where the theta comes from), do I have room (buying power over its line, your limits in a
table of now against allowed with those past their limit first and the only ones in amber, a link counting those
with no limit set, and what expires when), and what could I
add (one card, a tab each for the income trades and the time spreads; while manage's `stress_hold` is set
it says new ideas are held, and each one where it would leave the stress; it opens on income, whose premium floor starts at $50 until one is set). Its sort, premium floor and ex-earnings switch sit behind a filter & sort button (``components/FilterSort.tsx``) that counts what is not at its default, with a line under the head saying what is on; the positions board's sort moved behind the same button (``?sort=`` in the URL). Sorts are on size, timing and fit, never credit or yield. Adding trades is rows; the positions board switches between cards and rows (``components/ViewSwitch.tsx``, two icons, remembered per card): a row is one line a trade drawn from the same figures as its card, and opens that card in place. Cards in a row share its height
and fold from two a row to one by the width the tab has (container queries). **What explains or
audits a card opens from it as a lightbox** (`pages/Live/PortfolioBox.tsx`, the Backtest page's
`CardLightbox`, wide; `?pf=<id>` in the URL, ← → step through them): the premium pace by month, the
bands over time (every strip or one, the stress among them), every trade in the stress, every name's normal day,
the P&L by name and by 0DTE day, every name's delta or theta, the check against the
broker's model (its link carries the gap), the delta ideas, the sized hedges, the full risk
graph, your limits and the ruleset, and each expiry's trades as position cards that open on the
positions tab. **The delta ideas** (`DeltaIdeasBody`, `?pf=deltaIdeas`) draw manage's
`portfolio.delta_ideas` in two tabs, add delta and cut delta, the one moving delta toward the band's
middle first (`deltaIdeasFirst`): the drivers with manage's reason line (a recognised PMCC's says it is
a stock substitute), the rolls summed under "together", each idea a trade card (`deltaIdeaModel`)
whose order lists the closing legs first with their BTC / STC tags, and a line for each roll manage
could not quote. A flag is an amber chip with its sentence on the card, except a PMCC roll's "width
holds", which is green. Every figure is manage's; the console ranks, prices and filters nothing. Each card's explanation (where its figures come from, how they are made, what was left out, the caps) sits behind a ? beside its title (`components/CardHelp.tsx`, the card's `help`): a small lightbox, a sheet on a phone. A caveat that must not be missed keeps an amber flag beside the ? (no tested edge on adding trades). **Warnings are chips at the top right of a card's head** (`components/WarnChip.tsx`, the card's `warnings`), each with a hover card holding the full text: it shows on hover and keyboard focus, a press pins it (a touch screen), and Escape, a second press or a press outside closes it. Amber is a caveat on a reading, red something that breaks a figure. Each portfolio guidance item is such a chip on the card whose figure it judges (`guidanceHome`: theta and break-even on income, delta on direction, concentration on where the delta comes from, buying power on room to act, a crowded expiry on what expires when, `portfolio.stress` on the stress limit, `portfolio.name_day` on one name, one normal day, `portfolio.earnings_exposure` on reports before it expires, and the rest, an unknown rule included, on if the market moves; a rule whose card is not drawn goes there too); two items of one rule share a chip. Its hover card holds the rule's evidence grade, its reason, its drivers and the ruleset's no-published-evidence caveat. "outside band" (on room to act, how many limits are outside) joins the warnings; inside its band, a card says so in the sentence under its figure and carries no chip. A name whose beta is in doubt has a ⚠ and a "beta check" chip on where the delta comes from. A missing history row and a book read in part are chips too. The matrix's ideas open from an ideas link at its foot as a lightbox (`?pf=ideas`), the no-published-evidence flag beside its title. The rest of the suite follows the same pattern as each page is next worked on. A trade not
held yet (a hedge, an income trade or a time spread that fits) is a position-style card
(`pages/Live/TradeCard.tsx`): legs as the order that would open it, the cash, the loss the per-trade
cap is applied to as its bar, and what it does to the book. The check against the
broker's model is manage's `broker_check`, our delta and theta beside the same sums on the broker's own
greeks with the gap, untoned because neither side is the right answer; legs expiring today are
manage's own `expiring` line beneath it, never in its totals. **Every band and every in/out flag is
the reading's `bands`**: the line (`BandLine`) draws manage's band and takes amber only from its `inside` flag,
never from where the marker sits (`web/test/managePortfolioCards.test.tsx` shows a marker inside its
band drawn as outside when the flag says so). Long and short delta carry no tone. An evaluation
written before the reading has `portfolio: null` and draws no cards. **Premium pace** (
`pages/Live/PremiumPace.tsx`, the income card's lightbox): manage's `premium` (theta against its target on the
theta band's scale, this week, six months of collected beside kept with a foot row that adds them up,
and what manage left out). It draws nothing for an evaluation written before it existed or for an
account that is not the broker tool's designated one. **Bands over time** (
`pages/Live/BandsHistory.tsx`, `GET /api/manage/bands` → `readManageBandsHistory`) is the "over time"
lightbox on the income, direction and room cards: every stored evaluation's delta, theta and buying-power reading against that session's
own band (the delta band moves with theta, the buying-power cap with the VIX on margin), amber from manage's
flag only; one point per session, its last run. Both tabs' header shows manage's
`pre_open` as a red line (a snapshot taken before 09:30 ET reads yesterday's close and leaves today's
expiring legs unpriced). The contribution cards sum the names past their five into one "others"
row, so the rows add up to the book; the lightbox lists every name. **Live marks** (`readers/manageLive.ts`,
`/api/manage/live`, `pages/Live/LiveMarks.tsx`) re-price the NEWEST evaluation's legs from the stream
cache every five seconds, on the positions, portfolio, wheel and pmcc tabs: per-trade live P&L and
capture on the evaluation's own basis, fees and capture denominator, an "at TP" / "at stop" chip
against the evaluation's own levels, each underlying's spot, each option leg's mid (`marks`, keyed by
the contract with its padding collapsed) and the book's streamed delta and theta. The tabs put them on
the page through `pages/Live/liveLegs.ts`, pure overlays that swap a mid or a spot for its live quote
and redo what manage derives from them by arithmetic its own way: a position card's headline P&L,
capture bar and "close at mid" (and its chain tab's rows, which still add up), with the evaluation's
net in the small print; the wheel's check on each short (spot, mid, extrinsic, mark at or under a
resting buy-to-close); a PMCC's spot and both legs' mid, intrinsic and extrinsic; and a "live now"
row for delta and theta on the portfolio's cards. Display only: no verdict is re-judged, `tested` and the levels
stay manage's, and no in/out-of-band flag is drawn for a live figure (that stays the evaluation's). A
trade or book figure with any quote over 120 s old reads the evaluation's, never part-marked. The feed sends
a quote only when the bid or ask changes, so an option leg's older quote still counts while its greeks are
under 120 s old and the quote is from today's session (`quietLegs`; the day P&L chip's card names each with
its quote's age). MEIC's condor marks (`meicMark.ts`) keep the plain 120 s rule. A past
session shows none. In the evaluation head's chips, each account's day P&L (each leg's mark less the broker's
previous close, which manage now carries per leg) and an estimated net liq (the evaluation's, moved
by the evaluated legs' marks; cash and the left-out 0DTE legs are the snapshot's) in a plain chip, with the
legs the stream is not carrying in a red one: either figure is a dash while one is, and with both dashed
the plain chip is left out. The head's other caveats (closing marks, trades without a live mark, a late,
stale or pre-open snapshot, an evaluation error, a default ruleset, a rule warning) are chips beside them. While manage's evaluation
is `early` (marks from 09:30-10:00 ET) the page says so and every action chip reads "held until
10:00", the action in its title (`VerdictsHeld`). The room card draws
buying power against its cap on a line (the cap is manage's: set by VIX on margin, a flat total on a cash account or IRA,
whose stock, spread and stress parts are rows of the room card's table). `ScenarioCards.tsx`
adds the expiry ladder with the earnings exposure, the risk graph and the risk matrix. Every figure is manage's repricing; the matrix states which IV
weighting manage used, and a card manage wrote no reading for is not drawn. The matrix has a horizon
toggle (now, +7, +21 days: manage's `horizons`; it opens on +7, or the first when there is no 7-day
horizon), a last row moving IV as history has (its cell titles
say how many windows and what VIX did; when manage has no history a "no history row" chip says why), and,
in a lightbox from its ideas link, manage's ideas for the matrix: header, subheader, explanation, and
what the change does to the worst cell, the two end columns and theta, green where better than now and red where worse. `IncomeCard.tsx` lists
manage's sized income trades in the package's own ranking (never re-sorted here), money in the suite's
layout. Risk is the figure the per-trade cap was applied to: a short put's stress loss, never its
strike. The card always says the prices are a day old and to re-quote before sending. Its "waiting
for room" list is manage's `waiting` list, drawn as rows that open trade cards, like the fits: each at its `if_room` size, with a chip colored by
manage's own `bp_level` (ok / over / far over, never graded here) and a theta-over chip; the too-big
list leaves out a row already shown as waiting. An "ex earnings buying power" checkbox swaps in
manage's `ex_earnings` list, the same candidates sized with the earnings trades' buying power freed;
the card never re-sizes a row itself. It is absent where manage wrote no such list, and disabled with
manage's reason where manage refused one. There is no earnings column: manage drops a trade with a
report inside it, so a known date is always after expiry. An unknown one is an `earnings unknown`
chip on the name.

**Which cycles, and how.** Live -> wheel's cycles are picked by state (`CYCLE_STATES`, `?state=`):
`active` by default (open, waiting and unreconciled: what is running), then open, waiting, complete and
all, each with manage's count, and an amber unreconciled choice only while one exists. Live -> pmcc
lists manage's PMCCs and its undecided candidates (`splitPmccs`: every position whose `recognition` is
not `diagonal`); a decided non-PMCC is a time spread, judged by the time-spread rules, so it is a
line in the box the head's `Not PMCCs` link opens (`notPmccBox`, named by manage's `structure`, calendar or
diagonal), which links to the positions board's time spreads, and the lightbox steps through the listed PMCCs only. Above them, after any PMCC that
needs action, a list (`pages/Live/IntentLook.tsx`, `DiagonalIntentLook`) has a line for each call diagonal manage still asks whether
it is a PMCC (`attention.intent`, one item per open `intent_ask`; the wheel's puts are on Live -> wheel),
with its legs, manage's suggestion and why, and a link to the trade's Intent tab on positions that
carries the account. It shows with or without a recognised PMCC and is left out when nothing is asked
(`web/test/intentLook.test.tsx`, `web/test/pmccCards.test.tsx`). A listed PMCC's lightbox `recognised` tab
has an intent row (`pages/Live/PmccIntent.tsx`): where manage still asks the PMCC's long (the ask under
`trades.<long contract>.intent` on a trade the PMCC holds, `askFor`) it offers the choice there, one tap with
manage's suggestion and evidence and the same save, Undo and saved state as the position's strip and Intent
tab; once answered it shows what is set and links to change it on positions (the account carried through
`PmccAccount`); with no ask it keeps the words and the key to copy by hand
(`web/test/pmccIntent.test.tsx`). Both tabs carry the
cards/rows switch (`view.wheel`, `view.pmcc`); a row (`CardRows`, in the trade rows' classes) opens its
full card in place. A section's controls, rows and one-line notes span its whole grid row.

**What the wheel holds only**. Live -> wheel shows the wheel and no other trade, even one on a wheel
name (a PMCC). Needs a look and expiring keep to the contracts a running cycle holds
(`wheelHolding`: each open or unreconciled cycle's `openOptions`; a complete cycle, or one flat and
waiting for a put, holds nothing), matched by contract symbol from manage's account-wide `attention`,
which the alert post still reads whole. The ledger arrives already kept to the wheel's own contracts (`ledger.scope`, named in its
header), with another trade's closed legs stated apart (`excluded.outsideWheel`). A waiting cycle's
card says when it went flat and that it holds nothing. An evaluation with no wheel view shows the
whole account as it did.

**Live -> wheel's needs a look** (`NeedsLookCard`, `pages/Live/AttentionCard.tsx`) heads the tab: one list,
a line a position (`lookLines`). First manage's
`attention` items worst first, each with its level and why, a meter of its distance against the alert
threshold (full at the strike or through it), spot and time value; then every leg expiring within the
ruleset's days (one line where a leg is both). The level is manage's, never worked out from the distance beside it
(`web/test/attentionCard.test.tsx`). A short put with no intent of its own (manage's
`wheel.intent_candidates`; a name's intent counts only for the trades it describes, so a name marked `pmcc`
for its diagonal does not answer for a put on the same name) carries a dashed `no intent` chip on its row,
and the puts no line shows get a `no intent yet` line of their own (`pages/Live/IntentChoice.tsx` says where each is answered). Neither asks the
question: each is a link to where it is answered, the trade's Intent tab on Live › positions (the verdict
under each answer, manage's suggestion and evidence, its note when the name's own intent is for another
trade, one-tap save; the link carries the account), or Config for a put whose ID is still provisional,
answered on its name. While the name's own intent is for another trade and the ID is still provisional, an
answer on the name would replace that intent, so it says it waits for a stable ID and links nowhere. Nothing on
this tab stages or saves an intent. Config › Position rules
(`pages/Config/IntentsCard.tsx`) lists every name's intent, which is edited there in the save bar (the
whole `positions` object of manage.json, every other entry kept), and every trade's intent, a PMCC's by its
long contract, each with a link to the position that changes it and a *clear* that removes the entry (through the
same narrow save, so an entry a closed trade left behind can go). Between them come the
cost-strike calls (`no call written`): manage's
`attention.cost_call` rows, one per cycle holding assigned shares with no call written, each with the call's
strike, expiry, bid, the bid as a share of the price, the whole-position credit and whose quote it is. A bid
at the ruleset's bar reads `bids 2.3%`, one under it `below`, and a missing quote `no quote` with why, never
`below`. Nothing is placed. On this tab a list with no line is left out, and so is a
section with nothing in it (`web/test/wheelIntents.test.tsx`).

**Live -> wheel's ledger** (`pages/Live/LedgerDesk.tsx`) sits above the cycles: manage's
`ledger` for the window in `?lw=` (1M, 3M, 6M, 1Y, YTD, ALL; ALL by default): the net and its fees, then puts,
calls, shares and dividends as rows, each month's net as a bar about zero beside them (its sources in the bar's
title; `monthLabel` adds the year once a history spans two), the 0DTE legs left out with their count and net, and a link per name with something closed
in the window. A link opens the name's closed spans and what it still holds (`?ledger=`), with a CSV
of the spans; the CSV under filter and sort is every name's. Every figure is manage's for the window shown, never
a sum worked out on the page (`web/test/ledgerDesk.test.tsx` gives a net its parts do not add to).

**The Live page's `wheel` tab** (`pages/Live/WheelCards.tsx`) is the third view of the
same evaluation: the account's `wheel` (packages/manage `wheel.py`), one
card per cycle. Like its siblings it never leaves the rail (there is no manage switch in the features
reply; the shared header says when no evaluation exists). The reader passes `wheel` and each trade's
`wheel` notes through with every null kept null; an evaluation written before the view has
`wheel: null` and the tab says so, and an account with no cycle states "no wheel running" with the
view's `error` when it has one. The choices above the cards count them by status (open, waiting for
a put, complete), and the cash-settled index names manage left out are a chip beside them. A card leads
with its net and a sentence placing the stock against the breakeven (`standWords`), over a line marking both and
the short's strike (`PriceLine`; amber is manage's tested flag), and its history, money and rules each open
from a link (`?wb=<name>-<start>`, with `:money` or `:rules` for those tabs). With several accounts shown, each one's
wheel is headed by its name. A card and its lightbox
show status ("waiting for a put" for a cycle flat at a loss with nothing held; an unreconciled cycle lists its problems and
gets **no wheel rule**, only "check it by hand"), days, the money in the suite's layout (signed cash,
fees a cost shown once, the bases and breakeven per share and labelled so), option and stock P&L
apart, realised and unrealised apart, `pnl_net`, the skate yield as a comparison figure, today's
check per open short, and the `wheel.*` rules fired on the trades in `trade_ids` with their roll
candidates and check-roll verdicts. **`basis_known: false` reads "unknown, shares predate the
history", never a number. "Tested", "at or under the buy-to-close" and "beyond the band" are
manage's flags**, never worked out from a price and a strike: `web/test/wheelCards.test.tsx` gives a
flag that disagrees with the arithmetic both ways and was shown to fail against a re-derived chip.
The shared pieces of the evaluation's tabs (action chip, detail card, rows, the per-share and fee
formats, the status, tested and check-roll chips, the band text) are in `manageParts.tsx`.

**PMCC's `by arm` tab** (`board`, `pages/Pmcc/PmccArmBoard.tsx`) is a column per arm
with an open position, the symbols it holds stacked as cards (long and short legs, rolls, net, and an
"exposed N" chip where the short's extrinsic fell under the assignment threshold on N marked ticks).
PMCC is read per symbol, never pooled, so an arm's head is a bar per symbol and its rule in a line,
never a total. A card opens the shared lightbox on its symbol (`?pos=`): a tab per open position on
the symbol, each its P&L since entry (zero at entry, then each priced week's close from the tracker;
an unpriced week is left off, never zero; dashed lines where a short closed early) and its chain off
the tracker (the long bought, every short sold and how it ended, then now), and an "all arms" tab with
every position's P&L on one chart. Reads `/api/pmcc` and the bridged tracker only. The `arms` tab
stays the closed-results comparison.

**The Live page's `pmcc` tab** (`pages/Live/PmccCards.tsx`) is the fourth view: the
account's `pmcc` (packages/manage `pmcc.py`), one card per name whose calls
have a PMCC's shape, recognised or not, in the wheel cards' columns wherever they mean the same thing.
A card leads with its net (the server's `pmccNet` in `readers/manage.ts`: the linked orders'
cash and fees with both legs at their marks, live only when both are quoted, unknown unless the orders
reconcile; a trade's own net misses a short that ended before its chain) and what being called away would lock in (`assignedWords`, manage's net figure), over the width check
as a line (`WidthLine`; amber is manage's failed or thin flag, never where the marker sits). One that needs
action takes the full width, its action a chip and the proposed roll (`ProposedRoll`) beside its figures. The
shorts sold, the long and width, and the rules each open from a link; so do the roll candidates on one that
needs action, and the recognition on that or an undecided one (`?pm=<key>`, with `:rolls`, `:long`, `:rules` or `:recognised` for those tabs). With several accounts shown, each
one's PMCCs are headed by its name and one with nothing to say is left out (`pmccHasContent`). A card's chips,
visible while collapsed, carry manage's action on a recognized one, else its `recognition`: `diagonal`, or
`not decided yet` (the delta at entry could not be solved yet, for example a long
bought today before its close is in). An undecided candidate is never called a diagonal; an
evaluation written before the field says only `not a PMCC`. The position card's `intent` row says
what intent is set and where (on this long, or on the name for every PMCC on it) and gives the
`trades` key that sets it on this PMCC alone (manage's `trades.<long contract>.intent`). Its `chain`
row says where the money runs from (this long only, or since the chain's first long through its
rolls, with any confirmed two-order roll). A possible two-order roll manage could not link puts a
`check the roll` note on the width check, with the `continues` line to add.
It is the **real account's** PMCCs, not the paper pmcc module's page. Its id is a trading-module id,
so `visibility.ts` lists the account-wide Live tabs (`LIVE_ACCOUNT_WIDE`) and shows them before the
live-switch rule runs: the paper module has no live gate, the features reply names it false, and the
tab would otherwise vanish (`visibility.test.ts`, shown to fail with the check removed). The reader
passes `pmcc` and each trade's `pmcc` note (or its `error`) through, nulls kept; an evaluation from
before the view has `pmcc: null` and says so, and an empty one says how a PMCC is recognised (a long
call entered at 0.70 delta or more, or `intent: "pmcc"`; an evaluation from before the field
also names its day limits). The width card says "passes, thin" where manage flags a passing cost over
three quarters of the width, with the cost's share beside it. The lightbox shows the long (delta at entry
with its source, "recorded N s after the fill" with the band the underlying's likely move puts on it
or "from the <date> close", or "delta at entry unknown" with manage's reason, today's delta, extrinsic share, days left, the roll
flag: amber "roll the long" only on a recognised PMCC, since manage raises that rule on no other; on
any other candidate a muted "no roll rule" with the thresholds crossed shown as information), the width check with the P&L if assigned gross and net of fees, the long's net cost after
premiums, the short's check (band or "band not in the snapshot", assignment exposure, N(d2),
earnings in its life), every short sold against the long, the skate yield as a comparison figure,
and the `pmcc.*` rules with the roll candidates and check-roll verdicts. Unrecognised: "its diagonal
rules stand". Unreconciled: its problems, no rule, and the net P&L if assigned `n/r`. **The width
check's pass and the assignment exposure are manage's flags**: `web/test/pmccCards.test.tsx` gives
each a flag that disagrees with the figures beside it, both ways, and was shown to fail against chips
re-derived from them.

**There is no Overview page**: `/` redirects to `/live`, whose `today` tab is
the every-loop summary. A yellow or red morning phase and a stale or down alert daemon are in the
top bar's problem list. `readers/liveBooks.ts` stays, because `liveToday`
reads bwb's ledger status through its `LIVE_BOOKS` specs and `live-books.test.ts` covers them.

**Flies intraday agent tab** (`/flies/agent`, `pages/Flies/AgentSlide.tsx` over
`GET /api/flies/agent[?session=]` → `readers/fliesAgent.ts`). It has no live view: a live read is
refused on the page (`web/test/fliesAgentSlide.test.tsx`), and the live shadow, scored by the
module, is the "live shadow" table in the Paper view, read off the same file.

- **Every verdict and every settled figure is the module's qualification file**
  (`data/flies/intraday_agent_qualification.json`, `cherrypick.flies.intraday_eval`, rewritten at
  each settlement and by `run.py agent-eval --write`): criteria, the paired bound, offered modes,
  each session's three arms, the settled tagged closes and the spend. A `pass: null` (the suite
  cannot score it yet) is shown as "not scored" and never unlocks.
  `server/test/flies-agent-reader.test.ts` runs the real writer and checks the reader carries its
  numbers unchanged; a fixture case is deliberately inconsistent so a re-derived list would fail.
- What the file cannot hold yet is read directly: the session's checks (the agent's jsonl, shaped,
  never summed except the session spend tile, on the server), the decision file under
  `read_decision`'s rule (session, expiry, admissible), and from the paper ledger the closes tagged
  on still-open positions and the trend gate's refusals.
- Check times are written as New York wall clock (`etWallClock`): the chart family's `minuteOf`
  reads characters 11-16, and a UTC ISO string there reads four or five hours out.
- A pack is served as the model saw it, `_` keys removed as `intraday_pack.for_model` removes them.
  A close is a tag priced at natural, never a fill, and the page says so.

**GEX** (`/gex`, two tabs: gex, with the recorded day as a sparkline, and iv
skew, with volume) computes its profile in TypeScript, mirroring `core.gex`: `analytics/gex.ts`'s `strikeGamma` (one gamma per strike, the OTM side's) and
`netWalls` (no wall without a strike on its own side of zero) are the core's `strike_gamma` and
`net_walls`, and `services/gexProfile.ts`'s `LEFTOVER_ROW_SECONDS` is `core.gex.LEFTOVER_ROW_SECONDS`.
Change each pair together or not at all. `wallAlternates` (`contestedWalls`: a runner-up whose net is
above `WALL_NEAR_TIE`, 80%, of the wall's) is display only; the recorded walls and the wall-clear arm's read are
unchanged by it.

**No streaming open interest** (both GEX pages): tastytrade offers no level 2 data, so open interest is
the broker's once-a-day count as of the open and never moves intraday. GEX by volume is the intraday
read and the default (the panel's walls open on `walls by volume`); `components/GexOiNote.tsx` holds the
one note both pages show, and the GEX card's help repeats it.

**GEX panel** (`/gexpanel`, experimental, SPX only) copies a third-party 0DTE walls panel
over the GEX page's own profile (`GET /api/gex/panel` → `services/gexPanel.ts`, which calls
`buildGexProfile` and adds the chain's straddles from `stream_quotes`), beside today's spot trail with
the levels drawn on it. Broker data only. Recomputed on every request (the page polls every 15 s), so
the moves follow each quote and the clock to expiry. The levels are defined in `analytics/gexPanel.ts`,
since the panel it copies defines none. Off-hours it
shows the **next session's** chain (`buildGexProfile(..., "next_session")`: today's before the open,
else the next weekday's, and only that date's expiration, never another module's later window),
chipped, with its greeks' time; the GEX page keeps the last session's. The last session's chain at its
close had every wall on the strikes beside spot and no move left. Without the next session's chain
(a holiday, or nothing streaming it) the last session's shows, as before.

- **Profile levels** (the chart's `profile levels` toggle, off by default; `pages/GexPanel/profileLevels.ts`):
  SPX's Market Profile levels beside the walls, the intraday chart's own (`sessionProfiles` over the
  live 15-minute candles with SPX's fixed row size, untested POCs from the recorded bars plus the live
  ones): today's POC while the session runs, the prior session's pPOC, pVAH and pVAL (outside the
  session the newest finished one, since the panel then shows the next session's chain), and nPOC
  lines. Both series are subscribed only while the toggle is on. Display only; nothing compares them.
- **Walls** are the common call and put walls: the three largest call-gamma strikes above spot and put-gamma strikes below
  it, with the side's volume over its OI. Ranking on net left a put-heavy chain with no call wall. A
  toggle weights the gamma by **open interest** (the broker's once-a-day count) or **the session's
  volume** (the GEX page's flow basis): a 0DTE chain trades many times its OI (an SPX chain's walls
  moved 17x to 560x). Net GEX is shown on both bases.
- **The 1-sigma move to expiry**, two ways: the straddle interpolated to spot between the strikes
  either side, over sqrt(2/pi) = 0.798 (an ATM straddle prices the mean absolute move), and spot x ATM
  IV x sqrt(time to the 16:00 expiry, 365-day year). Live quotes older than 120 s
  (`usable_quote`'s age) are not used; neither move is shown once the chain has expired, and the last
  30 minutes are chipped "late session". **The copied panel's 0.85 x straddle band is about 0.68
  sigma, not 1**; it is drawn, labelled so.
- **Magnet** (ours; there is no standard one): the most open interest inside the straddle's 1-sigma
  band (IV's when there is no straddle), with its share and the sign of its net gamma.
- **Max pain** is the strike paying the OI least at expiry, over every strike of the expiration the
  stream cache holds OI for on the newest OI's date (wider than the profile, which drops a leftover
  strike's OI with its frozen gamma); the put/call OI ratio is over the same. OI outside that coverage
  adds a straight line to every payout, so a max pain within two held strikes of either end is marked
  "(edge)". The whole chain's OI would take a Summary subscription per option, not wanted for this.
  **Zero gamma** is the GEX page's.
- **Flow**: the session's prints from gex's `gex_prints` (broker TimeAndSale, recorded when
  gex's `prints` block is on), each signed by the feed's aggressor side, else the quote at the print
  (between bid and ask: unsigned, never guessed). Spread legs, extended hours, cancelled and invalid
  prints are excluded and counted. A customer's net buy of either right leaves the dealer that much
  shorter: flow GEX = -gamma x net bought, added to the OI net. The rule is `core.gex.print_sign` /
  `signed_flow` / `flow_adjusted`; `analytics/gexFlow.ts` mirrors it in SQL (summed per strike in the
  database, never fetched), pinned by `gex-flow.test.ts` to core's hand-worked
  `tests/fixtures/gex_flow_cases.json`. Change both or neither. With no table or no prints the
  section says why.

Display only: nothing records, gates on or is tested against these levels, and the walls the recorder
and the wall-clear arm read are still `netWalls`. The recorder already keeps every input (quote history
with IV every ~15 s, the per-strike profile, spot), so any level can be rebuilt for a past minute. The
copied panel's order-flow rows are left out (no tape or depth feed). Shown while the GEX recorder is on,
as GEX is.

**MEIC report tab** — `pages/Meic/MeicReport.tsx`, its choices and words in `lib/meicReport.ts`, over
`GET /api/meic/report` (`readers/meicReport.ts`). It asks where the money of the condors picked went, what the
worst tenth of them shared, which groups did better or worse, and whether any group is worth testing. The rows
are the performance tab's own (`meicRecord.rowsKept`), so the ledger, symbol, era and arm reach every card and
the two tabs agree. The arm list alone ignores the arm, since it is where one is picked. An arm is read over the
whole era, with the rule changes inside its record on a chip.

- **Groups.** Seven splits by what was known at entry and one by how the condor ended, each adding up to the
  scope, with what was never recorded in a row of its own. The range and its ten sessions are `cutOf`'s. Under
  50 condors (`core.tradereport.MIN_TRADES`) nothing is split or suggested.
- **VIX** is the last close before the session, from the file `core.volindex` reads, in `MEIC_BANDS`.
  `VIX_BANDS` mirrors them and `server/test/meic-report.test.ts` holds the two together. The **SPX trend, prior days** is
  core's, from the daily bars before the session (`/api/meic/report/trend`), and loads after the rest: the cards
  that count it wait for it, and say so when it could not be read.
- **Worth testing** lists a group only when it was known before entry, has a range and is clear of zero. The
  count is out of the groups that could have been listed, and a tenth of them is what luck would give. How a
  condor ended is never suggested.
- **Standing** names the newest study on the split (`STUDIED`, ids only). Each verdict is read from the register
  through the studies board (`/api/meic/report/studies`), so none is written in the code. A split no study is
  matched to says "no study listed".
- **Rules and fills** are the nightly report's words (`/api/meic/report/rules` → `readTradeReport`, contract
  `cherrypick.core.tradereport`), which refuses a file of the other mode.

A loss opens in the closed trades (`?trade=<id>&sort=worst`), and every loss there with `?outcome=losses`.
Made-up states: `tools/states/meic-trade-report-paper.json` and `-live.json`.

**MEIC costs tab** — `pages/Meic/MeicCosts.tsx`, its sums and words in `lib/meicCosts.ts`, over
`GET /api/meic/cost-record` (`readers/meicCosts.ts`). It asks where the credit went, whether costs decide an arm's
result, which condors cost the most, whether paper charges what live pays, and how many sessions an arm got into. The
rows are the performance tab's own (`meicRecord.rowsKept`), so the ledger, symbol, era and arm reach every card. The
arm list and the card of arms alone ignore the arm.

- **Cost drag** is trading fees, settlement and slippage over the credit. Slippage is inside gross, so the steps from
  credit to net leave it out and the bars hatch it.
- **Not recorded is not zero.** A condor closed early never split its settlement from its fees: the whole stays in
  trading fees, its settlement reads `n/r`, and a chip counts them. A slippage of exactly 0 counts as a figure only
  beside the entry mid it was measured from, since the column defaults to 0. Shares and averages are taken over the
  condors that recorded every cost, and a chip says how many were left out.
- **Paper against live** reads one symbol (the one picked, else SPX) and condors opened from 2:00 on in both ledgers,
  and warns when either side has under 50. Live is one arm: the one picked, or on the paper page the one with the most condors.
  Live slippage is measured at entry and modeled on a stop or early close, so only its entry part tests paper's model.
- **Sessions with an entry** counts a session once, as entered on any fill, else under its last refusal. The attempts
  carry no era, so an era runs from its first condor to the next era's first.

Made-up state: `tools/states/meic-costs-paper.json`.

**MEIC changes tab** — `pages/Meic/MeicChanges.tsx`, its words and scales in `lib/meicChanges.ts`, over
`GET /api/meic/changes?count=since|all` (`readers/meicChanges.ts` → `python -m cherrypick.meic.cli changes`). It asks
whether any change is ready to decide, what the one pressed changes and whether it helped, which rule changes restarted
a count, and what was tried before. Paper only: the tab reads the paper record whatever mode the page is on. The symbol,
the era and the count reach every card, and every arm trading now is listed whether or not it has a session.

- **MEIC picks the pairing and the start, core reads it.** An arm is read against the one its registry entry names
  (`_against`), else control, and counted from the last rule change that touched either (`cherrypick.meic.changes`).
  The gap, its 95% range and the reading are `core.compare`'s and `core.changes`'. The console renames the fields only.
- **It can differ from other surfaces.** An arm's own page reads this same row. Compare and the scorecard read
  `core.changes`: always against control, from the latest change to the whole book or to the arm itself. The performance tab's range is 90%.
- **Settings** are the two arms' as they resolve now, in `armwords`' words. From three up the count is a warning, since
  the gap cannot say which one made it.
- **An arm with no condor yet** is pressed here only, since the page's own arm filter holds just the ledger's arms.

Made-up state: `tools/states/meic-changes.json`.

**MEIC help tab** (slide `guide`) — `pages/Meic/MeicHelp.tsx`, its fixed parts in `lib/meicGuide.ts`, over
`GET /api/meic/guide` (`readers/meicGuide.ts` → `python -m cherrypick.meic.cli arm-guide`). It says what a condor is,
what each paper arm sets, what the one pressed is testing, which tab answers what, what the words mean and why the arms
that stopped did. It holds no result and no figure from the ledger but dates. Paper only, and its header has no picker.

- **MEIC says what differs.** The arm each is read against and the settings unlike it are the changes tab's own
  (`cherrypick.meic.changes`). A gray cell is the same as that arm's; `N more` counts differences with no column.
- **An arm's question** is its registry entry's `_asks`, up to the first question mark; the rest says how it answers. An
  arm without one shows its `_summary`. Why an arm stopped is `_retired_note`, else `_disabled_note`.
- **The tab list, the words and the example condor are fixed text.** Every MEIC tab needs its question in `ANSWERS`:
  without one the page does not compile. The example's prices are made up and its payoff is worked out from them.
- The arms' read failing leaves the fixed parts up. An arm with no condor yet is pressed here only.

Made-up state: `tools/states/meic-help.json`.

**Earnings report tab** (slide `report`) — `pages/Earnings/EarningsTradeReport.tsx`, its words in `lib/earningsReport.ts`,
over `GET /api/earnings/trade-report?arm=` (`readers/earningsReport.ts` over `readTradeReport` with `EARNINGS_REPORT`).
Earnings writes one paper file nightly (`cherrypick.earnings.trade_report`), one scope an arm and none pooled; the route
takes no mode and never reads MEIC's file. The arm list picks the arm every card reads.

- **What is the module's and what is added here.** The headline figures, groups and leads are the file's. The reader adds
  the money column up from the file's own trades, and a total with a missing part is n/r. A debit arm has no entry or exit.
- **"not recorded"** is a split's trades with no such reading, or no net: their count and net are the arm's less the
  groups'. So every split makes the same trades and the same net.
- **Under `needed` trades** an arm has no groups and no leads: the card counts the trades it has, and the last section is
  left out. A group under `groupNeeds` is gray and is never a lead. "How it ended" is known only after, so it is never a lead.
- **A lead is never advice.** Its standing is the module's, and none is listed while a trade has no net.
- `SPLIT_NAMES` and `NEEDS` mirror the module ([mirrors.md](mirrors.md)).

Made-up states: `tools/states/earnings-trade-report.json` and `earnings-trade-report-few.json`.

**Regime-cuts slide** (flies: `components/RegimeCutsTab.tsx`; MEIC: `pages/Meic/MeicRegime.tsx`, above) over
`GET /api/<module>/regime-cuts[?session=YYYY-MM-DD]` (`routes/modules.ts` → `readers/regimeCuts.ts`).
The module writes the artifact nightly (contract: `cherrypick.core.regimecuts`); the reader derives
only the union of dimension keys for layout. Every number, the era and `thin` come off the file —
`server/test/regime-cuts.test.ts` uses a cell whose `sessions` and `thin` disagree on purpose.

- Absent (slide names the command), failed (malformed, or an unread `cut_version` — shown as a
  failure, not an empty day) and stale (ledger `MAX(trade_date)` newer than the artifact, via one
  `readOnlyDb`) are three payloads. Dated artifacts feed a session picker.
- Robustness stamps (`fragile`/`robustness`/`history` per cell, `paired` per dimension,
  `multiplicity` per document) are the writer's. **`fragile` is never defaulted to false** (missing =
  "not stamped"); paired rows dim at the writer's `paired_alpha`, never a console constant or the
  interval `alpha`. The fixture sets the two alphas apart so borrowing one for the other fails.
- Verify: after `pnpm --filter @console/shared build && pnpm build` and a restart,
  `MSYS_NO_PATHCONV=1 pnpm ui-check --route /flies/regime --expect "era since"`, and `/meic/regime`
  with `--expect "Which night"`.

**Analysis slide** (every trading module, under study after performance) — `components/analysis/AnalysisSlide.tsx`
over `GET /api/analysis/:module` (`routes/performance.ts` → `readers/analysis.ts` →
`services/analysisBridge.ts` → `python -m cherrypick.core.analysis read`). Per arm: session and trade
runs, drawdown episodes (high, low, new high; falling and recovering apart), the net without the top
1/5/10% of winners, the reshuffle stress test, and capital: observed peak risk with the net over it
("net / largest peak") and max drawdown over it, the peak labelled "at once" or "in one session" from
core's `span` (the rule is `core.analysis.capital.peak_risk`'s), and the declared allocation (`<home>/config/arm_capital.json`, read by core:
the bridge passes `--module`, never the file). Bridged, never mirrored.

- "net / largest peak" is the whole net over the single largest peak. It is never labelled "return on
  peak risk": that is the performance slide's Σ net / Σ session peaks, a per-day figure (live flies
  control: -6.2% there, -96% here, in one case). A test keeps the two names apart.
- Flies records each book's session peak at settlement (`fly_books.peak_risk`), which core reads.
- "Breakdowns" are core's bucket tables (`core.analysis.buckets`): P&L by weekday, entry hour,
  release day and month, one column set. A row under core's `min_sessions` is `thin`: dimmed, chip,
  and no tone, since a colour would read as a finding it cannot carry. A release day the calendar
  cannot vouch for is "unknown", never "none".
- Greek P&L attribution (`core.attribution`, `data/attribution/store.db`) is bridged by
  `services/attributionBridge.ts` through `list` and `read` only (it never passes `price` or a store
  path, so it cannot write the store; a test and a guard mutant hold that), from the ledger the
  header's mode names: the paper ledger, or MEIC's live one, where a close reads under the arm that
  took it (`live_arm`). A live close with no arm recorded reads under core's `live`, so it is in no
  recorded arm's figures, and its trade card says the arm is not recorded. Routes: `/api/attribution`
  (arm, era window and symbol, 120 s memo), which a MEIC arm's page reads, and `/api/attribution/trade`
  (one condor; steps load on click, only an attributed read is cached, 40 kept). A trade not priced yet
  is counted and never drawn as zero. Fees and settlement are signed cash; an unrecorded settlement
  reads "n/r", never 0; slippage is inside gross.
- A MEIC History row's "Full attribution" opens a trade card (`components/attribution/TradeAttribution.tsx`),
  and so does a MEIC trade in the Compare calendar drill: factor lines from entry to exit, no-quote stretches
  shaded, the stop marked, a quarter-hour table, and "all N steps". Other modules say "not read for
  this module". Automations'
  multi-day trades are not read yet.
- "Regime" (flies and MEIC only) is the module's NIGHTLY regime cut for that arm
  (`components/analysis/ArmRegime.tsx`, the regime tab's own payload via `useRegimeCuts`, one fetch
  shared by every card). It is a different window from the rest of the card (the arm's own era, as
  of the cut's session) and says so every time it draws; it shows single buckets only, passes the
  writer's thin/fragile stamps through without tone, and links to the full regime tab. It is passed
  into `ArmCard` as a prop, so the card holds no data hook. Every other module gets two regime
  breakdowns instead (`vix`, `term`: VIX and VIX/VIX3M at entry, joined by core). They are optional
  on `Breakdowns` and absent for flies and MEIC, so one table list serves both. An entry the
  recorder did not cover reads "unmeasured".
- "Worse fills" is core's slippage ladder: the net at 1/1.5/2/3× the slippage the module modelled,
  over the trades that record slippage. Where that is not all of them (flies before its slippage was recorded) it
  says so and starts from those trades' own net, never the arm's. An undeclared allocation reads "none declared" with dashes, never zero;
  a refused allocation file is a page-level chip with core's reason, and the rest still renders.

- It reads the performance slide's ledger per mode (`performance.ts::moduleLedgerPath`), suite epoch
  and stamped module era, and the bridge groups arms as `core.metrics`' does. A reply whose `version`
  is not `ANALYSIS_VERSION` is refused, not drawn.
- **Each arm is read over its own era** (`core.analysis.windows`): where the
  module's `measurement_breaks` name arms (flies, MEIC), its latest break, else the module's latest
  book-wide one, by `core.regimecuts`' own rule, so this and the regime cuts agree. Modules whose
  breaks name no arm read the suite window, and say why. The suite epoch is always the floor. Every
  arm card states its window (`WindowLine`). Where core says the arm's first entry set the read
  (`window.read_from_set_by`, from `windows.read_from`), the line leads with that entry and names the
  window as its bound. The performance slide still reads the suite window, so
  the two can differ, and the page says so: an arm can read positive over the suite window and
  negative over its own era.
- A withheld stress test (under 20 sessions) says why and shows dashes. A drawdown is shown as the
  loss it is; its tone comes from that sign. The reordered percentile can sit BELOW the recorded
  drawdown: that is a reading (the real order was among the worst), not a defect.
- Verify: `MSYS_NO_PATHCONV=1 pnpm ui-check --route /flies/analysis --expect "deepest drawdowns"`.

## Past advisor books

The advisor's experiment loop is retired. Each experiment wrote its own paper book, `advised:<experiment
name>` (earnings `advised:<name>:<strategy>`; older rows the legacy `advised:<base>`), and those rows stay
in the ledgers as history, read as any arm the config does not hold is (`core.registry`): Compare
marks it `history` and pairs it with nothing, the arm guide gives it the one summary every such arm
gets (`readers/experimentGuide.ts`, `HISTORY_SUMMARY`), earnings' per-strategy figures and its
verdict keep only the books its config names and pair nothing against them, and a module's `changes`
tab lists no row for it. Compare's portfolio picker, the flies forest and pmcc's arm comparison read the
same rule from the server (`readers/armStatus.ts` `isHistory`): the picker never defaults to a history
arm, the calendar leaves history arms out of its totals (saying how many sessions it left out) and
shows one only when it is the arm picked, the forest names a history arm as the twin of an identical
curve and never as its base, and pmcc lists its history arms on their own.

## Book-review read surfaces

**The book-review read surfaces.** The *execution by week* card (no tab mounts it now) (B10; `pages/Live/LiveExecution.tsx`) renders the orchestrator's
`execution --json` through `services/executionBridge.ts`: each live arm's week, fill rate, slippage
against the mid at submit, overrides, and the gap to its paper mirror. A closed trade with no recorded
net is out of its week's net and said beside the count (`unpriced`, "1 + 1 no net"), never counted as zero. Compare → `slices` (B5;
`/backtest/slices` redirects) reads the `technicals slices` JSON
under `data/technicals/slices/` (`readers/slices.ts`), behind the results gate because a report may
come from a licensed replay: the tab fails closed (`FAIL_CLOSED_SLIDES`, `visibility.ts`; off, unknown
or unread, it leaves the rail and its URL falls to Compare's first tab) and the server refuses
`/api/backtest/slices` on its own. Greyed cells stay greyed and the page
says a cell is never a gate. Both rename and render; every rule is the Python side's. An "In plain English" card heads each report: what the report is and what R means, the overall result against zero, one sentence a dimension (one group, too few groups with 30 trades, separated -- two groups' 95% intervals do not overlap -- or overlapping), the upshot, and how to use it. The reading is the reader's (`analysis`, `readDimension`); the card only words it. The weekday and event-day cuts show a Days column and "Random days as good" (`placebo.beaten_by`, the share of random sets of as many days that did at least as well), and the card adds that reading to a whole-day dimension's sentence, because a trade interval overstates days whose trades move together. Both columns appear only where the report carries them.

**Compare → `studies`** (`pages/Compare/StudiesTab.tsx` over `GET /api/compare/studies?s=&fill=` →
`services/studyCompareBridge.ts` → `cherrypick.cli study-compare`, the orchestrator's `studycompare.py`
over the backtest's `read study-compare`; the list of studies is prewarmed and served stale while it
refreshes, a comparison is read again after 30 s, and the results gate is asked on every request) sets up to six research studies side by side, window by
window. The picks ride in `?s=`, the fill in `?fill=` (model, the verdict's, or mid). The picker lists
every study; one without rows beside its result (`trades.jsonl`, written by a run since this tab
arrived) is listed with its reason and cannot be picked. Below it: a strip of the windows compared,
each judged or only read and by whom; each study's recorded verdict per arm with its reason, its
register status, and a provisional, stale or holdout-seen mark ("Everything else here is a reading,
never a verdict"); a table of every arm in each window plus the whole span, each cell the mean net per
trade on the fill read (labelled "at mid" on mid), capital t, delta t and the three bars; the readings
under it (`pages/Compare/StudiesDetail.tsx`); and the definitions. Under the table, each card marked a
reading and none showing VERDICT: three facts counted from the record and the table, each with its rule
(arms passed on their verdict, readings that clear every applicable bar, verdicts missed on Δ alone);
cumulative net per arm, each pick's baseline arm (hold, else its first) drawn to begin with and chips
adding any other arm (44 px on a tablet, a phone or a coarse pointer), and under the chips each study's
judged windows on a calendar-date strip with its own end dates (the chart spaces trading days evenly,
so the strip is not aligned to it); the derived paired differences per window (each arm against its study's baseline, and
the same arm across two picks, on the sessions both traded, with a t); when a picked study declares a
picked parent (`PARENT` in its script), the parent's trades split by that filter over its whole span,
kept against set aside with Welch's t; each arm in MEIC's VIX bands on the prior session's Cboe close;
by year; and each arm's whole span (trades, trades a year, net a year, p99 yearly drawdown, worst
trade, the tail figures the record's where the span is one judged part on the verdict's fill). Money is
labelled by fill. A seen holdout's study stops at its design part in every card, and a pair in a column reaching its
first split says so, as the table does. A study that recorded only the other fill says so in every card. A cell on a study's own judged window at its verdict fill is the recorded part, marked
VERDICT; any other figure is a reading by the study's own rule with no split and no coverage floor,
marked so; a cell with no figure says why in words (not replayed here, replayed for part of this
window, not read by its verdict, the fill not recorded, past a seen holdout's design part). Bars take
the Backtest page's verdict colours, never a P&L's. The tab fails closed like `slices`
(`FAIL_CLOSED_SLIDES`), and the route answers the unknown-route 404 before any spawn while the results
gate is not read as open, then checks each slug, the count and the fill. A three-study read runs each
study's tail bootstrap per window and each arm's whole span where it is a reading, in parallel, and
takes about ten seconds; the bridge memoises 30 s and allows
two minutes. Every figure and word is the Python side's; the tab draws.

An observation (the register status `observation`: a study declared and run, never judged) carries a
dashed "observation" mark where a verdict would stand, on its chip, its table group and its entry in the
verdict box, never "no verdict"; each add-a-study option ends with its register status, and one that
cannot be compared with "not comparable: why". Its verdict-box entry lists no arms: it says "no rule, so
no verdict", then either the studies it replays and that its figures fill those arms' "not replayed
here" cells, marked "via N", or that it is a structure no study judged, read on its declared reading
bars; its declared words on sessions already read follow. With no verdict among the picks the box
closes "No pick here carries a verdict: every figure on this page is a reading." The strip names who
read each window, observations included ("read by …"). A replay's arm the orchestrator placed under the
arm it replays shows there as a reading marked "via N", its title naming the replay; an observation
whose every arm moved has no table group of its own. Nothing of an observation shows VERDICT, even a
cell a reply calls one. With no recorded verdict among the picks, the two verdict tiles show "no
recorded verdict" and a dash in place of a count. An observation's lines and chip swatches are dashed
(one optional `dashed` flag on `TimeLineChart` and on `LineChart`, off by default); its replays of a
picked study's baseline arm are drawn to begin with; it has no row in the judged-window strip, and the
strip is left off when every pick is an observation. On paper, with both kinds picked, one sentence
under the verdicts names the observations: every figure of theirs is a reading. The picker's remove and
add controls and the fill switch are 44 px on a tablet, a phone or a coarse pointer, as the chart's
chips are. `tools/states/compare-studies-observations.json` is an invented scenario of all three
states (a replay with its replayed studies picked, the replay alone, observations only) on both fills,
for `ui-check --fixture`.

A Print button beside the source chip (`pages/Compare/StudiesPrint.tsx`) opens the browser's own
print of the page as it stands; the console writes no file, and a PDF is the browser's "Save as PDF".
The paper is landscape Letter, white. It opens with a title naming the picks and the fill, then the
picks, the verdicts, the windows and the counted facts; the table starts the second page and the chart
the next, drawn as an SVG twin of the lines on at the time with a legend; the short cards share pages,
no card or row is split, every card prints open, and Definitions come last. The rail, the top bar, the
status strip, the picker's controls and the chart's chips are left off. While the tab is mounted it
renders its own `@page` rule, so every printed page carries the licence line ("for the account
holder's own use on this machine, not to be shared", one constant shared with the line on screen), the
picks, the fill, the time printed in New York and "page n of N". The print rules are one `@media print`
block scoped to the tab (`:root:has(.study-compare)`), so every other page prints as it did.

**Compare → `signals`** (`pages/Compare/SignalsTab.tsx` over `GET /api/signals` and
`GET /api/signals/:name` → `services/signalStudyBridge.ts` → `python -m cherrypick.backtest read
signals | signal --name`) shows a signal studied on the underlying alone (`packages/backtest`'s
`signalstudy.py`). It has one card with a sentence per horizon, then tables of the firings against
the control per horizon, breach shares per distance, the figures by year, and every firing (collapsed).
The study in view is `?study=`. Every figure is the module's.

**The tab is open to every reader**, so a study over public daily bars or the recorder's minutes
outlives a vendor subscription. A study over the vendor's store is licensed, and the routes keep it in
on their own (`routes/signals.ts`, `backtestResultsOn`):
- Unless the feature says `backtest_results: true`, the list leaves it out and counts it in `withheld`.
- One read of it gets the unknown-route 404.

**Compare → `settings`** (`pages/Compare/SettingsTab.tsx`, `compareSettings.ts`, #1733) sets up to six
runs side by side, each setting in the Builder's own words (`Builder/specWords.ts`): trade (symbol,
legs, expiry), entry (when, days, skipped events), each filter and each exit by kind, size and each
limit. A value that differs from the first readable run's is marked, and only the differences show unless
"show them" is picked. Values are compared as worded, so the same rule however it is spelled reads the
same, and a setting one run leaves out reads "none". A run whose settings cannot be read shows a dash and is never marked; an empty weekday list reads "no day". The runs ride in the address (`?r=`, checked by
shape): `library:<result>:<point>` through the library's withholding read, `automation:<name>` through
the Builder's draft by name, and `run:<run>` through the run card's `spec`, the automation as that
explore run ran it, and `arm:<module>:<arm>` (#1798, the module checked against `ARM_SETTING_MODULES`,
MEIC, weeklyput, pmcc, ladder and earnings today; the arm's name may hold colons) through `GET /api/arms/settings/:module` →
`readers/armSettings.ts` → `python -m cherrypick.<module>.cli arm-settings`. The module words each
arm it offers itself (`core.armwords`, its own table): what the automation format can say (weekdays,
size) comes as that format and reads in the Builder's words, its symbol, legs, expiry and entry window
fill the automation's own rows, and the rest are rows of their own under the five sections and OTHER.
A setting a run has no such thing as reads "no such setting"; one an arm leaves to its module reads
"the default", or the module's own word where leaving it out means something ("none: a naked put"); a
setting an arm's structure never reads, "does not apply". earnings lists each registered strategy as
its arm (`strat_test:<strategy>`), by its own settings even when its trades share one book
(`strat_test_portfolio: combined`). pmcc lists each arm its loop runs and each its config declares, by
lifecycle: the held-long rules on a weekly arm and the weekly exit on a held-long one do not apply;
while `defaults.wind_down` is set every arm reads off and the module's note says so.
A setting the module reads once for every arm is marked module-wide and reads the module's value; an
arm that sets one anyway gets a row under OTHER saying its value is not read. "Which arm" offers each
arm the module lists: a running one by name, one declared but not running today marked "(off)" (it
can still be compared), and a retired one greyed with its reason. A note the module gives (that it is
winding down, say) shows above the rows. It reads settings only, never a figure, and writes nothing.

# cherrypick-console: data and write-path detail

Detail moved out of CLAUDE.md's Data rules. The rules there outrank it.

- **The Builder's save is the same path for one automation** (`/api/automations/builder/draft` and
  `/save`, configcli `automation_draft` / `automation_save`). The route sends a name and an
  automation and nothing else; the orchestrator runs the module's own check and writes the entry it
  returned, which is always off. The Builder never turns an automation on, and never writes its
  register label. A saved automation opens to read (`SavedView.tsx`); a change to one is a copy.
  The view is the address: none is the start page (`StartPage.tsx`), `?automation=` a saved one, `?copy=`
  and `?new=<strategy>` a draft. One unsaved draft is kept in memory (`draftKeep.ts`), never on disk.
- **Automations › Groups writes the groups and the switches by the same path**
  (`/api/automations/groups/edit`, `/check`, `/save`; configcli `automation_groups*`,
  `orchestrator.groupedit`). Two pages: every group, and one group (`?group=`, `_none` for the
  automations in none), whose title ends in the group's name; `?automation=` picks one in its list, and
  an address naming one that sits in another group leads there. Each change is staged
  (`groupDraft.ts`, pure) in the save bar and written only from it. The route sends the groups that will have members
  (each spec whole), the automations that move and the automations whose own switch flips (true or
  false), nothing else; the module (`cli groups-check`) loads the change as the paper loop would and
  returns the `groups` block, the moves and the switches with the start it gave each one switched on
  (the next session, so a paper record never begins mid-day), which are all the orchestrator
  writes. Each automation's state (`on`, `waiting`, `off_group`, `off_own`, `retired`) is the
  module's (`cli groups-view`, and the builder's list, which carries the same `state`); while anything is
  staged the page asks `cli groups-check`, each switch and the picked automation's answer follow its
  after-view, and the save bar lists who starts and who stops by it with the check's `cautions` as they
  are; the page derives no state. Figures stay as saved until a save. The add list leaves out a retired
  automation. Every on/off is the one sliding switch (`Toggle.tsx`); a retired automation's is locked
  (`LockedSwitch`). A group that has run shows its budget read-only until "Change the budget from" the next
  trading day: the module dates the change (`budget_changes`) and gives the suggested money
  (`budgets.suggested`). Its "Suggested amounts" box holds that and the backtest's
  (`/api/automations/groups/budget`,
  `readers/groupBudget.ts`), which passes through the backtest package's `read group-budget` over the
  pinned runs of the members not retired: a risk cap and shares, each with a Use button that only
  stages the value; until every member has a pinned run it names those without one, and a reading
  over a licensed run is withheld while licensed results are hidden. Paper only: nothing
  here places an order. One automation's own page
  (`/automations/automation/<name>`, framed as the groups tab) shows its rule, its switches' state,
  its record and its decisions, each filtered to its name from the module's own endpoints (in the
  automations ledger an arm is the automation's name), and writes one thing at its foot: retired
  (`RetiredSection.tsx`, `POST /api/automations/retire`, configcli `automation_retire`,
  `orchestrator.retireedit`), behind a confirm strip; the reason is "backtest failed" in words,
  never a research item's number. Its "Is it working?"
  (`/api/automations/automation/reading`, `readers/automationReading.ts`) passes through the
  backtest package's `read automation-reading` for the pinned run, with the forward rule's
  `min_obs` as the declared sample; the page only scales the figures onto a strip and a chart. The
  same read's `exits` and `ahead` are "What it did"'s exits table and the chart's road ahead
  (`AutomationDid.tsx`); its premium card is the automation's own line of the performance read. A
  licensed run's figures are withheld while `backtestResultsOn` is false. The `backtest` tab ("vs
  backtest", `/api/automations/readings`, `readers/automationReadings.ts`) is every pin's reading
  in one `read automation-readings`, cut to a row, withheld the same way; its chip
  (`ReadingChip`) sits on the automation picked in Groups too. Its
  readiness (`/api/automations/readiness`, `readers/automationReadiness.ts`, `Readiness.tsx`) is the
  automations package's `cli readiness` over the backtest package's `read automation-specs`: a finished
  explore run of it as saved, a pinned reference, and the calendar speaking today for the labels its
  skips read. Three chips (`ReadinessChips`) sit at the top right of its own page; the
  automation picked in Groups has one chip that says ready or counts what is not (`ReadinessCount`);
  and the save bar shows one amber chip, and
  in its details each starting automation's three, when a save would start one with something not ready
  (`StartsReadiness`, read from the check's `starts`). They warn and never hold a save: `saveReady` takes
  no readiness (`web/test/automationsGroups.test.tsx`). Its entries
  (`/api/automations/automation/entries`, `readers/automationEntries.ts`) are the automations
  package's `cli entries --name`, with the pinned run's `reasons` (from that reading, so withheld
  with it) passed as `--run-reasons` so the run is cut by the same steps; the `entries` tab
  (`/api/automations/entries`) is `cli entries` for every automation. Each group as a unit
  (`/api/automations/groups/read`, `readers/automationGroupsRead.ts`) is the package's `cli
  groups-read`, its lines put in the performance page's shape, each with its `fall` (the
  two curve points its worst fall runs between) and each group with what it holds `open` (its members'
  marks added here, null while one has no price). A save drops the cached read. Groups and the
  performance and costs pages' by-group rows read it. Each line carries `floorSettled`, `netPriced`
  and `modelled` (counts by kind: the ledger's `floor_settled`, `estimated` and `bounded` columns, or
  the package line's `modeled`; a line from before it, its floor count alone); history rows carry
  `modelled` and the history its own `floorSettled`/`netPriced`/`modelled` over the rows matched; the
  day read's exits carry `modelled` and its money `realisedModelled`, core's kind names kept; core's metrics group and analysis carry `modeled` (counts by kind, only where
  one is counted), passed through as the metrics group's `modelled`.
- **A module's `changes` tab reads `core.changes`** (`/api/changes/:module`, `readers/changes.ts`,
  the shared `components/changes/ChangesSlide.tsx`): every change under test with core's reading;
  MEIC's tab and its arm pages read their own (`/api/meic/changes`), and so do earnings' tab (`/api/earnings/changes`)
  and the ladder's with its arm pages (`/api/ladder/changes`);
  for automations the backtest's declared items go to core as `--declares`, a licensed one left out
  while `backtestResultsOn` is false.
- **A MEIC arm's page** (`/meic/arm/<name>`, framed as the arms tab and named in the title, `pages/Meic/MeicArmPage.tsx`)
  reads what MEIC's tabs read, with the arm, symbol and era picked, and nothing of its own; the rest
  of the arm is links that open a tab with it picked. The header's arm picker moves
  between arms' pages there. Calendars, contango, pmcc and weeklyput use the shared
  `components/armpage/ModuleArmPage.tsx` (`/<module>/arm/<name>`): changes slice, the performance
  slide narrowed to the arm with `reference` the arm its changes row is read against (none for a
  control), and analysis. Calendars' and contango's performance tabs pass
  `armCards={false}`. A ladder arm's page is its own (`pages/Ladder/LadderArmPage.tsx`, words in `ladderArmWords.ts`), under its arms tab, over the reads the ladder's tabs use and no other. Earnings' arm page is its own (`pages/Earnings/EarningsArmPage.tsx`), under its performance tab: `ModuleFrame`'s `leaf` puts the arm's name after the tab's in the title, and the tab's name links back. Its share and range are the module's `strategy_report --json` through `verdictBridge`. A MEIC arm's
  page also reads it against its backtest (`/api/arm/reading`, `readers/armReading.ts`,
  its `BacktestCard`): the backtest package's `read arm-reading`, passed
  through, its figures withheld while `backtestResultsOn` is false (the matching run still named).
  A MEIC arm's page and an automation's page show the sessions ahead (`/api/ahead/:module?arm=`,
  `readers/ahead.ts`; the automation's in `components/armpage/SessionsAhead.tsx`): the module's own `cli ahead`
  (`core.ahead`), passed through. An automation's page prints its words; MEIC's chips each day by the gate's label (`aheadOf`). An automation's page shows
  today's conditions (`TodayConditionsCard`) from `/api/automations/automation/conditions` (`readers/automationConditions.ts`,
  the automations package's `cli conditions`, put in the regime cuts' shape by
  `shapeRegimeCuts`; `pages/Automations/AutomationConditions.tsx` words each underlying's label).
  The document's `modeled` counts pass through as `modelled`, the card's flag (`TodayConditionsCard`'s
  `flag`).
- **Ladder and weeklyput are in `PERFORMANCE_MODULE_SCHEMA`, so the shared performance and analysis slides,
  Compare and the P&L calendar read them.**
- **The Builder's form reads the module's schema and "Would it enter now?"; neither writes.** The Builder
  is Automations' `builder` tab (`/builder` redirects there; `g u` is its tab chord,
  `navLinks.TAB_SHORTCUTS`). The form's choices are `cli builder-schema`
  (`/api/automations/builder/schema`, the engine's own tables), so the page spells no gate, strike
  rule or exit of its own, and its words are the schema's `words` (`words.py`): each section's line,
  the summary paragraph and Groups' block lines are the module's sentences with each slot filled
  (`sentence.tsx`, `specWords.ts`), and the page adds only the joins between sentences and the plain leg lines (`legWords.legLine`). A
  strategy's rows are the schema's `strategy_rows`. "Would it enter now?" is configcli
  `automation_today` (`/api/automations/builder/today`, a POST only because it may carry an
  unsaved edit): the module decides the automation now on a read-only snapshot and writes nothing. It
  returns each check with its label, what it read and what it needs, and as `rest` the rules it never
  reached; the page marks them and judges nothing.
  The money and the graph (`WhatItDoes.tsx`, `PayGraph.tsx`; the shape and chain example on an
  automation's own page, `TradeShape.tsx`) are configcli `automation_payoff` (`/api/automations/builder/payoff`, the same
  body): the module returns the generic shape from the rule (`sketch`: each leg's position and
  label, the curve in nominal units) and, where live quotes or our own last recorded session place
  the legs, the chain example with each row's offset from the money and the example's money; the
  page draws them and computes no strike, position, price or P&L. With a far leg both are at the
  near expiry with that leg's time value by the module's model (`modeled`): the shape's title, top
  and caption say so, the example names the modeled peak with each far leg's vol and days left, and
  a far leg's tag reads "· far". A leg's words and its ID
  (`legWords.ts`: L2 · Short Put ×2, the next ID) are the page's. A leg is written in the page's
  own keys, `action` (BTO, STO), `qty` and `side` (put, call), which the module checks; the form
  reads the older spelling too (`parts`: `side` as signed contracts, `right`) and writes any leg it
  edits back in the page's (`writtenLeg`). The module's editor and saves convert as well.
  The strategy cards (step 1 of `BuilderForm.tsx`, `StrategyTiles.tsx`; their small shapes are fixed
  drawings, not prices) are configcli
  `automation_strategy` (`/api/automations/builder/strategy`: a strategy's name and plain settings,
  checked by shape): the module builds the legs and the expiry (`strategies.py`) and the page writes
  them into the edit; the list and the settings are the schema's (`strategy`). It writes no config.
  A calendar or a diagonal also writes the far expiry, and the close before the near expiry where
  the automation has none (`withStrategy`); a one-expiry strategy leaves no far rule behind.
  Step 1 shows the far expiry under the near one (`FarExpiry`: its rules are the schema's
  `far_expiry`, a button adds it, removing it puts every leg back on near), and once there is one,
  each leg picks Near or Far in an expiry column (`has-expiry`).
  The entry preset rail (step 2) is configcli
  `automation_entry` (`/api/automations/builder/entry`: a preset's name and plain settings, and
  each stacked filter's name and plain settings, checked by shape): the module builds the `entry`
  and the filters' gates (`entrypresets.py`); the page sets the entry and adds the gates, and a
  second fill swaps out only the gates the last one added that still stand as added
  (`withFilterGates`). The lists and settings are the schema's (`entry_presets`). It writes no config.
- **A saved automation is tested from Backtest › library's Hand-built tab**
  (`pages/Backtest/LibraryHandBuilt.tsx`, #1774). The page that calls each
  `/api/automations/builder/*` route below for the backtest, the reference pin, the idea search, the
  settings grid, the variants and the full-set addition is that tab's Test it panel; the routes keep the
  Builder's name. The Builder itself calls only its draft, save, schema, payoff, strategy, entry and today routes, and
  links a saved automation that is not retired to its row there (`?tab=hand-built&automation=<name>`).
- **The Builder's backtest queues; it writes no config** (`/api/automations/builder/backtest`,
  configcli `automation_backtest`). The route sends the name, at most one window key, the
  module's own token for one of the suggestion's `windows` (checked by shape here, `WINDOW_KEY`),
  and `one_contract` and `go_on` each only when true (any value but a boolean is refused); dates and
  a store from the page are never sent. "one contract" beside Explore run is the first switch;
  "Run anyway" on a run the driver's pre-flight stopped is the second. The card shows the run's
  entries and warnings, its fills and closes and its sizing as the backtest read them. The orchestrator takes the window and the source
  from the automation's own backtest suggestion (our own stores first, the vendor's only while the
  licence allows new work, marked `licensed`), refuses a key the suggestion does not offer, where
  a run is not possible or one is already live, and adds one
  research-queue `script` row of the automation backtest driver. The run is an explore run: no
  trial, no verdict, no label moved. The explore-runs list (`/api/automations/builder/runs`,
  configcli `automation_runs`) shows its rows and results, each with what it
  changed; one run's card (`/api/automations/builder/run`, configcli `automation_run`) is read
  whole by the backtest package. A licensed result is shown only while `backtestResultsOn`
  (fail closed: one not plainly unlicensed is withheld and counted, and its card refused 403).
- **The Builder's reference pin writes the `references` block alone**
  (`/api/automations/builder/reference`, configcli `automation_reference`,
  `orchestrator.referenceedit`). The route sends the name and one of that automation's own
  Builder runs (`builder-<name>-<10 digits>`, checked by shape here), or null to unpin; the
  module checks the pin (`cli reference-check`), the backtest package confirms the run exists,
  and only the block is written. A pin changes nothing an automation trades. The explore-runs
  list offers **Unpin** on the pinned run and **Use as reference** on the others; the automation page
  sets paper against the pinned run.
- **The Builder's idea search queues, declares and tests; it writes no config**
  (`/api/automations/builder/ideas`, configcli `automation_ideas` and `automation_idea_searches`;
  `/idea-search`, `/idea-declare`, `/idea-holdout`). Find ideas sends the name alone; the run and the
  split are the backtest package's. Declare and the held-out test send the name, the search's id
  (`IDEA_SEARCH`) and one idea's id (`IDEA_ID`), checked by shape. Both read the search first, so a
  licensed search withheld by `backtestResultsOn` is never declared from or spent (403, fail
  closed). Declare also sends the mechanism the person typed (`mechanismOf`, at most 400
  characters); the backtest drafts the row into the search's result and the orchestrator writes it
  into the register. A read carries each declared item's register number (`items`).
- **The Builder's settings grid queues, declares and tests the same way; it writes no config**
  (`/api/automations/builder/grid` and `/grids`, configcli `automation_grid` and `automation_grids`;
  `/grid-result`, `/grid-declare`, `/grid-holdout`, `BuilderGrid.tsx`). Try settings sends the name
  alone. Declare and the held-out test send the name, the grid's id (`GRID`) and one setting's id
  (`SETTING_ID`), checked by shape, and read the grid first, so a withheld licensed grid is never
  declared from or spent. A grid's read serves its rows, never its trades.
- **The Builder's variants queue, declare and test the same way; they write no config**
  (`/api/automations/builder/variants` and `/variant-batches`, configcli `automation_variants` and
  `automation_variant_batches`; `/variant-batch`, `/variant-declare`, `/variant-holdout`,
  `BuilderVariants.tsx`, #1548). Suggest variants sends the name alone: the orchestrator queues the
  model's call and the replay after it, with the model's name from the advisor's config, and refuses
  without the `claude` capability (the button says so while the capability is known to be off).
  Declare and the held-out test send the name, the batch's id (`VARIANT_BATCH`) and one variant's id
  (`VARIANT_ID`, `v1`..), checked by shape, and read the batch first, so a withheld licensed batch is
  never declared from or spent. A batch's read serves each variant's name, change (worded by the backtest,
  `change_words`, which the page prints as it is) and the model's
  hypothesis with the grid's scores, its refusals and its ideas, never a trade or a variant's
  automation. The page says a held-out pass is a reason to paper-test, never a verdict.
- **Backtest › library declares and saves one setting off**
  (`/api/backtest/library/declare` and `/save`, configcli `library_declare` and `automation_save`
  with `create_only`). Both send the result's id (`LIBRARY_RESULT`) and one setting's id
  (`LIBRARY_POINT`), checked by shape, and read the library first, so a withheld licensed result is
  never declared from or saved (403, fail closed). Declare drafts a register row into the result and
  the orchestrator writes it into the register, the scout's mechanism unless one is typed; the
  backtest refuses a signal entry its random-entry placebo has not answered yes for, and a signal with
  filters until its filtered control has too. Save takes the
  automation from the library's own read, never from the page, under a name not yet taken: the
  editor refuses a name that exists, and a write when the file changed after it read it.
- **Adding an underlying to the full set queues fetches; it writes no config**
  (`/api/automations/builder/fullset-plan`, configcli `fullset_plan`, a dry run, counts only; and
  `/api/automations/builder/fullset-add`, configcli `fullset_add`, behind the CSRF token). Offered
  (`AddToFullSet`) only where the suggestion is not possible and says the underlying is outside the
  set (`full_set: false`; an older module that does not say gets no offer). The route sends the
  symbol (checked by shape, `FULLSET_SYMBOL`) and the automation's name; the span, the 300-session
  cap, the licence check and the rows are the orchestrator's. The page shows the plan first and
  adds on a second click. The bridge gives these two ops longer timeouts (`SLOW_OPS`).
- This surface **cannot touch `enable_live_trading`, flies' `live.enabled`/`gate0_confirmed`, or the
  live loss/deploy limits** in either direction: `configedit.GUARDED` refuses them, and the page
  shows them as locked rows with that table's hint.
- The halt flag (`state/halt-live.flag`) is reachable via `liveops.set_halt`, with **asymmetric
  friction**: setting it is one click (a two-step stop arrives late); clearing it needs the typed
  `RESUME LIVE`, checked on the server as well as the browser. Clearing arms nothing, and the page
  says so.
- What the page offers is an allow-list (`web/src/pages/Config/fieldMeta.ts`); the suite has no JSON
  schema, so that map is the form's schema. Every field must edit a key some code reads
  (`configFieldsAreRead.test.ts`). For the orchestrator target the same list is enforced in Python
  (`configedit.EDITABLE`, held to `fieldMeta.ts` by the orchestrator's `test_config_guards_1501.py`): a
  save at any other orchestrator pointer is refused as `guarded`, so a new orchestrator field needs its
  entry there too. Switching `modules.meic.enabled` off is refused (`not_flat`, 409, with blockers)
  while a MEIC live account is not flat and settled. Writes are gated like the orchestrator's settings server
  (loopback Host, CSRF, JSON content type), deliberately **not** on the broker credential scope — a
  config file is not the broker.

- **The advisor's old experiment loop is retired, and the console has no Advisor page.** Its
  `advised:*` books stay in the module ledgers as history, read by core's one rule: an arm the
  module's registry does not hold is history (`core.registry`). Compare marks it (`history`) and pairs
  it with nothing, the arm guide gives every arm the config does not hold one summary
  (`HISTORY_SUMMARY`), and earnings' per-strategy figures keep the books its config names, or the
  `strat_test:` books its loop manages where the config cannot say, so a lost config never pools a
  twin back in (`earnings-verdict.test.ts`). Every other page that tells history apart reads it from
  the server's one helper, `readers/armStatus.ts` `registryArms` / `isHistory` (pinned to core by
  `registry-arms-mirror.test.ts`): the calendar's days (its totals leave history out, and Compare's
  portfolio picker never defaults to it), the flies forest (a history arm is the twin, never the
  base) and pmcc's arm cells (its history arms listed on their own). No surface checks a name's prefix, and none reads the advisor's
  store. `/advisor`
  and its old deep links redirect home. The advisor's one surface is Suggest variants in Backtest › library's Hand-built tab.

- **The ladder's Live mode (the header's Paper/Live selector, paper by default) reads the live path, marked at paper's recorded bids.** It shows `live_loop --status` through
  `services/ladderLiveBridge.ts` (the gates, mode, arm, halt flag, held submissions and the last tick's
  checks are the module's own; no gate is re-derived) and `live_trades.db` through `readers/ladderLive.ts`
  (open and sold lots, orders, the journal), its open
  lots tab reads the module's `cli held --live`, its history tab `cli sold --live`, its decisions tab `cli decisions --live`, its arms tab `cli arms --live` (the lots, history and arms tabs with held lots at the paper loop's latest recorded bid,
  or off the loop's hours the fund's overnight bid when fresher, gross, unmarked where none), its performance
  tab `cli performance --live` (marked at paper's session bids), its costs tab `cli costs --live`, and its today tab reads the session from the module's own
  `cli day --live` (`services/ladderDayBridge.ts`, read only). It has no write path of any kind: the live
  bridge's one verb is `--status` (with `--login` for a further account), the stores open read only, the routes are GETs, and the pages have no
  control but those that change what is shown: the day stepper is two links and a date that opens the session
  calendar, and with more than one real account a button for each sets the address's `?login=`
  (`ladder-live-no-write.test.ts`). The web hooks read the login from the address (`lib/ladderLogin.ts`), key each
  cached answer by it and never show one account's while another's loads. The session calendar is the main account's
  only: its daily net is core's performance read, which knows no other live ledger. Arming is the `/live-ladder-start` command. A status it cannot read is
  neither ready nor not ready; the badge says `LIVE` only on an explicit `live.dry_run: false`. The live
  ledger is absent on most machines and that is an empty state, not an error. Every account is masked in
  the reader whatever the ledger holds. The suite-wide Live page also lists the ladder as a loop
  (`readLadderToday`, files and SQLite only), once per real account, each card with its masked account when there is
  more than one: its worst case is the cost of the open lots, it states no
  daily-loss limit, and its held lots are marked from the module's `cli summary --live` (the live ledger
  keeps no mark of its own).

- **Where a module classifies its own data, ask it — don't re-derive.** `services/screenBridge.ts`
  reads earnings screening metrics via `python -m cherrypick.earnings.screen_report --json`, memoised
  ~2 min; `services/verdictBridge.ts` reads the strategy verdict (`strategy_report --json`) the
  same way, and earnings' history takes its `flagged` chip from it (n/r, not zero, when the module could not be asked). A histogram built here off `scan_log` once named gates that never blocked a candidate alone:
  `scan_log` pools four reason vocabularies and has no sole-blocker column, which `screen_metrics`
  already solves.

- **Console preferences are read synchronously, from a local mirror.** The server store
  (`/api/config/prefs`) is the source of truth (it follows you to the desktop shell), but a preference
  fetched late cannot decide the first render — the paper/live default would paint paper and flip to
  live. So `web/src/lib/prefs.ts` keeps a localStorage mirror (hydrated at import, written through,
  reconciled once per session via `usePrefsSync`), never a react-query hook. A `?mode=` in the URL
  always outranks the preference; `useMode` states both directions.

- **Market data**: the status bar's ticker tape reads the streamer's cache through `/api/tape`. For the rest, the console opens its own DXLink session via the official `@tastytrade/api` SDK
  (`quoteStreamer`). The Python streamer and `stream_cache.db` are untouched; the cache is read
  read-only as the off-hours / disconnected fallback.
  - **The feed aggregates at 1s** (`FEED_AGGREGATION_S`), not the SDK's 10s, which held every event
    type — a live candle included — to one update per symbol per 10 seconds (measured with
    `scripts/probe_candles.py --aggregation 10`).
  - **Candles go to the feed directly** (`addCandleSubscription`/`removeCandleSubscription`): the
    SDK's `unsubscribe()` loops over every event type except Candle, so a candle subscribed through
    it can never be removed.

# Mirrors and bridges

The console CLAUDE.md keeps the rule: mirror a query, bridge a derivation, and pin
a mirror with a test against the module itself. These are the current ones.

- `server/test/pmcc-mirror.test.ts` — open count, book set and each book's net vs `run.py headline`,
  to the cent. Compares empty against empty until pmcc opens a position under its current design, so
  treat it as armed, not as evidence.
- `server/test/registry-arms-mirror.test.ts` — `readers/armStatus.ts`'s `armsIn` / `registryArms`
  (the arms each module's config names now; every other arm is history) vs `core.registry.arms_in`
  and `module_arms`, on the same documents and files: each module's shape (earnings' `strat_test:`
  books, `filtered:` and `exit:` arms, calendars' `friday:` books, automations' block, the registry spellings), notes, empty and
  unreadable ones included.
- `server/test/meic-mirror.test.ts` — `readers/meic.ts` (the largest mirror) per-arm trades,
  sessions, gross, fees and net vs `python run.py headline --era ALL`. Resolved rows are an
  allow-list (`pnl IS NOT NULL`), never a deny-list of statuses, or open rows leak fees with no gross.
- `server/test/meic-report.test.ts` — `readers/meicReport.ts`'s `VIX_BANDS` and `MIN_CONDORS` vs
  `core.volindex.MEIC_BANDS` and `core.tradereport.MIN_TRADES`, read from core's source in this checkout.
- `server/test/list-refresh.test.ts` — `readers/listRefresh.ts`'s last refresh on an early close (12:30) and the
  two times it reads from the `screeners.refresh` warning vs the orchestrator's `watchdog._check_income_refresh`, read
  from its source in this checkout.
- `server/test/earnings-rules-mirror.test.ts` — `readers/earningsCommon.ts`'s `EARNINGS_RULES` (the
  day's clock, the held-session limit, the wide-quote wait, the widest leg, the closes a check may take and the pin window), `exitLimits` (where a strategy's own rule closes a trade)
  and `sessionsBetween` (sessions held, weekends and holidays included) vs the earnings module's own
  constants, exit functions and `db_paper.session_span`, run on the same inputs; and
  `readers/earningsPositions.ts`'s `breakevenArmed` vs `exit_arm.trail_state` over `exit_arm.executable` marks,
  `patienceMinutes` and `checkOwed` vs `management.spread_patience_spent` and `first_check_pending`, and
  `endsOf`'s pin window vs `management._pin_risk`.
- `server/test/earnings-screening.test.ts` — `readers/earningsScreening.ts`'s `isFirstCheck` vs
  `screen_metrics.is_first_check` over every reason the scanner can give, and its scan time, reach and entry
  time vs `paper_loop`'s defaults. `web/test/earningsScreening.test.tsx` holds the distance bands' words to
  `screen_metrics.DISTANCE_EDGES`, read from this checkout.
- `server/test/earnings-report-mirror.test.ts` — `readers/earningsReport.ts`'s `SPLIT_NAMES` and `NEEDS` vs
  `cherrypick.earnings.trade_report`'s bands, `core.tradereport.MIN_TRADES` and `core.slices.MIN_N`.
- `server/test/earnings-record.test.ts` — `readers/earningsRecord.ts`'s `byReportOf` (reports, and the net without the
  worst three) vs `strategy_report --json`'s `concentration`, run on the same made-up ledger.
- `server/test/earnings-arm.test.ts` — `readers/earningsArm.ts`'s `STOPS` vs `verdict.STOP_REASONS`.
- `server/test/flies-mirror.test.ts` — `analytics/fliesPayoff.ts` is a port of `fly.py`'s payoff
  core, pinned against `fly.py`'s own fixtures (run unconditionally) and against
  `fly.position_pnl`/`position_floor`/`book_floor` over the ledger to the cent. The floor is computed
  on the module's strike-anchored scan (`scanPrices`/`bookFloor`), never the 120-point display grid.
  One thing is deliberately not equalised: which zone is "the band" on an exact peak tie is the
  module's recorded pick (`fly_books.band_low/high`), and changing that rule is a declared-boundary
  change for flies; the test tolerates a different pick only when both peaks agree to the cent. The
  forest sentence says what the floor knows and no more ("from 7659 upward", "at or below 7645",
  "locked").
- `web/test/marketProfile.test.ts` — `web/src/lib/marketProfile.ts` is a port of
  `cherrypick.core.marketprofile`, `buildProfile` and `buildComposite` (the Intraday chart's overlay
  draws from candles already in the browser, and the Profile tab rebuilds as its controls change, so a
  bridge would add a process per bar). Both implementations answer
  `packages/core/tests/fixtures/marketprofile_cases.json`: one hand-worked session and one hand-worked
  composite (the guard; a one-row value-area expansion fails it on both sides), seeded sessions shaped
  like SPX, NDX, QQQ, /NQ (overnight bars included) and SPY on an EDT date, composites of them,
  untested POCs (`untestedPocs`; a hand-worked case with both edges of a row, each shown to fail when
  widened) and overnight profiles (`overnightProfile`; a hand-worked night with a bar either side of
  the window, its end shown to fail when widened; `etInstant` places the window on EDT or EST), and
  the fixed row sizes (`rowSizeFor`, the fixture's `symbol_row_sizes`). One rule is the browser's own:
  `sessionDates` leaves out weekends and the market holidays it is given, which core's `session_dates`
  does not, because core reads recorded broker bars, where a cash symbol has no weekend or holiday
  session (a future's holiday sessions are real, and it is given no holidays), and the browser also
  reads the live feed, which carries bars on both (`web/test/sessionDatesWeekend.test.ts`, `web/test/profileHolidays.test.ts`).
  Runs unconditionally; no ledger involved. The Profile tab's reader (`readers/profileBars.ts`,
  `server/test/profile-bars.test.ts`) builds its test table from `scripts/fetch_profile_bars.py`'s own
  SCHEMA, so a renamed column fails there.
- `server/test/live-path-mirror.test.ts` — `LIVE_PATH_MODULES` in `services/liveLock.ts` (which
  modules have a live loop, so the lock and System pages can say "no live path") vs the
  orchestrator's `config.LIVE_PATH_MODULES`, read from this checkout. The orchestrator's
  `tests/test_live_path_modules.py` keeps that set equal to the packages that ship a `live_loop.py`.
  Mirrored rather than bridged because the lock is polled.
- **Compare › studies is bridged** (`services/studyCompareBridge.ts`, memoised 30 s per argument):
  `cherrypick.cli study-compare`, renamed to camelCase; a cell's `verdict` is kept only on a cell of
  kind `verdict`, and the `detail` block under the table is rebuilt field by field, so no verdict word
  in it reaches the page. An observation's `observation` block comes through as `replays` and
  `alreadyRead`; its cells are never shaped as `verdict` and its arms carry no verdict word, whatever
  the reply says. A cell's `via` survives on a reading only, a column's `observed` as names, and a fact
  with no count (both `count` and `of` null) with its words. Pinned by `server/test/study-compare-routes.test.ts`, with the route's gate and
  argument checks.
- **A study's trade report is bridged** (`services/studyTradeReportBridge.ts`, memoised 30 s per
  argument): `cherrypick.cli study-trade-report --study <slug> [--arm] [--window]`, its scopes renamed
  and its report passed as written. A report whose scope is not a backtest's is refused, so a module's
  paper or live report never shows there. Pinned by `server/test/study-trade-report-routes.test.ts`,
  with the route's gate and argument checks.
- **Model a trade is bridged** (`services/manageModelBridge.ts`): `/api/manage/model`
  runs `python -m cherrypick.manage model` with the name and the leg text, refused here before any
  process starts unless both read as manage reads them (`LEG`, `server/test/manage-model-bridge.test.ts`).
  The pricing is manage's American model and the caps its ruleset's; it prices and sends nothing.
- **bwb evidence is bridged** (`services/bwbEvidenceBridge.ts`): `live-gap` (the live arm against
  paper's same arm, refusals named with their gate, e.g. `live.vix9d_vix_max`), `entry-context`,
  `regime-split` and `iv-premium` (the `vol` tab). Each verb opens the ledger read-only.
- **Bridged, not mirrored:** calendars' exit-policy table and week anchors go through
  `services/calendarsBridge.ts` (memoised 5–10 min) — the policy replay is validated to the cent
  against the real books, and a TypeScript copy would be validating the wrong derivation; the
  anchors are NYSE holiday arithmetic whose structure tag keys every result. The NYSE holidays and early
  closes (the charts, and the top bar's check that a loop is ticking) go through `services/marketHolidaysBridge.ts` (`python -m cherrypick.core.calendar holidays`,
  memoised for a day; `server/test/market-holidays-bridge.test.ts` checks the real CLI and skips
  visibly without Python).
- **MEIC live readiness is bridged** (`services/meicStatusBridge.ts`, memoised 30 s): `live_loop --status`
  gives `arm_ready` (blockers and warnings), `open_ics` and `criticals_today` for the Live page's MEIC
  tab. The verdict is the module's own (`arm_verdict`); a failed or malformed answer is
  `{ok: false, error}` and the card says so, never "ready". `--status` reads files and the ledger
  only, never the broker.
- **The ladder's live readiness is bridged** (`services/ladderLiveBridge.ts`, memoised 10 s):
  `python -m cherrypick.ladder.live_loop --status` gives the nine gates with their reasons, `mode`,
  `ready`, the arm, the halt flag, `held` and the last tick's `checks` for the ladder's `live` tab.
  Whether the loop may act is the module's own `live_gates`; the bridge takes the stricter reading if a
  document says ready beside a failing gate, calls anything but an explicit `dry_run: false` dry-run, and
  gives `{ok: false, error}` for a dead or malformed answer, never ready and never not ready.
  `server/test/ladder-live-bridge.test.ts` pins the shape and, last, runs the module's own `--status`
  (this checkout's source, an empty home), skipping visibly when Python cannot. It is the only file
  that names `ladder.live_loop` and its only verb is `--status` (`ladder-live-no-write.test.ts`).
- **The ladder's day is bridged** (`services/ladderDayBridge.ts`, memoised 20 s per date): `cli day
  [--date] [--live]` (`day.py`) gives one session as what happened, passed through in the module's own
  snake_case inside a `BridgedResult`: the fills folded across the arms that shared them, each arm's
  realized money and its marks at the close (`rules.money`), the skips at a cap, the quote gaps and the
  next levels at the close (`rules.buy_level`, `paper_loop.chain_anchor`); live adds the session's arm and
  disarm from the arm journal, the dry-run intents and paper's twin arm. A date that is not `YYYY-MM-DD`
  is refused before a process starts. `cli held [--live]` (`held.py`) goes the same way: every open lot now at
  `summary`'s marks, by arm and fund, and the room each arm's limits leave. So do `cli sold [--from] [--to] [--fund] [--live]`
  and `cli sold-lot --id` (`sold.py`): every sold lot with each arm's sold and open sums, and one lot's bids while
  held; and `cli arms [--live]` (`arms.py`): each arm's rule and levels, what it waits for and has made, and live beside its twin; and `cli decisions [--date] [--live]` (`decisions.py`): one session's log and missed minutes, and the buys skipped since the start; and `cli performance [--since] [--live]` (`performance.py`): each arm's path to its total, its falls and the money it tied up, and live beside its twin; and `cli costs [--live]` (`costs.py`): what fees took from each arm, by source and side for live, and live's fills beside its twin's; and `cli changes [--live]` (`changes.py`): each arm beside the one it changes a rule of, the lots behind the gap, what a falling target has done, and the rule changes on record; and `cli guide` (`guide.py`): the rule as the settings have it and one made-up week, no ledger opened; a date, fund or lot id of another shape is refused before a process starts. `server/test/ladder-day-bridge.test.ts` pins the argv and the folds
  and, last, runs the module's own `cli day` (this checkout's source, an empty home), skipping visibly when
  Python cannot.
- **The ladder's live summary is bridged** (`services/ladderBridge.ts`, `readLadderLiveSummary`): `cli
  summary --live --live-db <live_trades.db>` (`analytics.live_summary`) gives the live ledger's arms with
  their held lots marked at the paper ledger's latest recorded bid (`latest_marks`), or outside the
  loop's hours at the fund's overnight bid when fresher (`source`), gross, and `live_arm`; a lot with no
  bid stays null and its arm counts it `unmarked`, never zero. Paper `cli summary` gives the same
  per-lot marks (`openLots`). The
  module opens both ledgers read only; the console's live reader still never opens the paper ledger
  itself. A module refusal (`ok: false`, no live ledger) passes on with its reason.
  `server/test/ladder-bridge.test.ts` pins the argv and the nulls and, last, runs the module's own verb
  (this checkout's source, an empty home), skipping visibly when Python cannot.
  `cli day --live` adds `net.marked_change`/`unmarked`, `open_lots`,
  `fund_days` (paper's snapshots for the live funds) and `paper_twin.marked_change`, on paper's basis.
- **Flies evidence** (`services/fliesEvidenceBridge.ts`, memoised 2 min): `run.py live-gap`
  (live vs paper paired per session, split at the `completion_rule` break; each unmatched entry
  carries the other book's reason and category, each pair its largest gap, and a "why the books
  differ" card sums them per era -- `WhyTable`, `SessionWhy`), `gate-sessions`
  (each gate arm against control over its own window from the ledger's breaks, not `ERAS`) and
  `selector-sessions` (departures and the model's procedure-v2 intervals). The module's JSON is
  passed through in its own snake_case inside a `BridgedResult`; a failed read is an error, never
  an empty table. The verbs open ledgers read-only.
- **An automation's readiness is bridged** (`readers/automationReadiness.ts`, memoised 60 s and cleared
  by a Builder save, a groups save, a pin and a retire): `python -m cherrypick.backtest read
  automation-specs` lists each finished Builder result's stored automation, and those rows go on stdin to
  `python -m cherrypick.automations.cli readiness`, which answers the three items. Nothing is judged
  here. The reader drops a licensed row before the module is asked while `backtestResultsOn` is false
  (the run item then reads `withheld`), and reads the run item `unknown` when the backtest read failed
  or the automation's only result did not parse. `server/test/automation-readiness.test.ts` pins it.
- **An automations session is bridged** (`readers/automationsDay.ts`, memoised 30 s):
  `python -m cherrypick.automations.cli day [--date]` gives Automations' `today` tab every automation's
  decision in words, its positions and their money, the estimated settlement of a position past its
  expiry's close (the engine's own `settle_position` at the last recorded price), the book's totals,
  what is left of the session and the next one. The reader turns the keys to camelCase and fills the fields an
  older module leaves out; a dead or
  malformed answer is `{ok: false, error}`, never an empty day, and a date not in `YYYY-MM-DD` is
  refused before a process starts. `server/test/automations-day.test.ts` pins the shape and, last,
  runs the module's own `day.read` over a ledger the paper loop's own test world writes (this checkout's
  source), skipping visibly when Python cannot.
- **What the automations hold is bridged** (`readers/automationsOpen.ts`, memoised 30 s):
  `python -m cherrypick.automations.cli open` gives Automations' `positions` tab every open trade with its net after
  entry costs, its path, what would end it, and the sums by automation and by day. The reader only turns the keys to
  camelCase; a failure is `{ok: false, error}`, never an empty book. `server/test/automations-open.test.ts` runs the
  module's own `openread.read` over a ledger the paper loop's test world writes, skipping visibly when Python cannot.
- **One closed automations trade is bridged** (`readers/automationsClosed.ts`, kept 60 s, a failure never):
  `python -m cherrypick.automations.cli trade --id` gives the `history` tab a trade's path, its best and worst net and
  the cycles of a rolled long. The list beside it is read from the ledger here, so the day a trade counts on is written
  twice: `closedOnOf` and the module's `closedread.closed_on`. `server/test/automations-closed.test.ts` holds the two
  equal, and the last point of the path equal to the row's net, over a ledger the module's own test world writes,
  skipping visibly when Python cannot.
- **The automations' decisions are bridged** (`readers/automationsDecided.ts`, kept 30 s, a failure never):
  `python -m cherrypick.automations.cli decided`, `decided-one --name --date` and `decided-rule --name --date` give the
  `decisions` tab every decision, one opened and the rule it turned on. The reader narrows to the dates, the automation
  and the symbol, and counts. `server/test/automations-decided.test.ts` holds the three answers' keys equal to what the
  page reads, and a day's net equal to the `history` tab's, over a ledger the module's own test world writes, skipping
  visibly when Python cannot.
- **The ticker tape's symbol list** (`readers/tape.ts`, `requestedSymbols`) reads the stream request files as
  the streamer does: `core.streamrequests.union_symbols` plus the non-option part of `union_legs`, without
  running a `leg_sources` query. `server/test/tape-requests-mirror.test.ts` runs core's own functions (this
  checkout's source) over the same folder and holds the two equal, skipping visibly when Python cannot.

import type { ModuleId } from "./moduleOrder";
import { SECTIONS } from "../pages/Config/fieldMeta";

/**
 * What the nav rail knows about a module's tabs, WITHOUT loading that module's code.
 *
 * Every manifest is `lazy()`, and React's server renderer emits the Suspense fallback for an
 * unresolved lazy component rather than waiting for it — so anything that lives inside a manifest
 * is invisible to `renderToString`, which is the only kind of test this package has. The rail and
 * the breadcrumb are the two things a route test most needs to assert on, so the tab list has to
 * live out here as plain data. It is also what lets `j`/`k` step tabs without the module being
 * open yet.
 *
 * That makes this a second copy of something the manifest also states, which is the shape of
 * mistake this repo takes seriously. Two guards, rather than trust: the manifest builds its slides
 * through `fliesSlide()`, so the ids are typed against this file and a typo will not compile; and
 * `ModuleFrame` compares the slides it was handed against `navSlideIds()` at runtime and renders a
 * visible warning chip for any divergence. A drift that only shows as a missing rail entry would
 * read as "that tab was removed".
 */

export interface NavSlide {
  id: string;
  label: string;
}

export interface NavGroup {
  label: string;
  ids: string[];
}

export interface ModuleNavDecl {
  slides: readonly NavSlide[];
  groups?: readonly NavGroup[];
  /** Ids that used to name a tab, mapped to the tab that replaced them. */
  legacy?: Readonly<Record<string, string>>;
  /** What an old id also has to put in the address to open what it named. */
  legacyQuery?: Record<string, Record<string, string>>;
  /** The tabs the SIMPLE view shows, in the module's own vocabulary; the detail view shows every
   *  tab. Absent means the module has not chosen, and both views show everything. */
  simple?: readonly string[];
}

/**
 * Flies' tabs. Five were renamed when the module moved to the frame (2026-09-22):
 *
 * - `now` → `session`, because the header's date filter can select a past day and "now" then
 *   names the wrong thing; the card inside already said "latest session — {date}".
 * - `exits` → `divergence`: the slide renders the arm-divergence card and nothing else. Flies has
 *   no exit data — positions settle at expiry.
 * - `calibration` → `completion`: the slide is the module's own question (completion, roll, why
 *   misses missed, live vs paper). `performance` stays the name of the suite-wide calibration
 *   reading every module shares, which is what `calibration` sounded like it meant.
 * - `journal` → `decisions`, matching what bwb/pmcc/curve/calendars already call the same thing.
 * - `openrange` → `openingrange`, matching the card, the doc and the study.
 *
 * `books`, `positions` and `history` are the three dense tables. From 2026-09-22 they opened as
 * overlay sheets from the cards whose numbers they explain; since 2026-09-24 they are pages in the
 * rail's `tables` group, and those cards link to them -- nothing on the surface opens an overlay,
 * so every place a reader can go can be reloaded, shared and reached from the rail. The old
 * `trades` id (the tab before the sheets) reaches `positions`.
 *
 * 2026-10-12: `divergence` → `gates`. The arm-divergence card answered GEX-centre agreement, a
 * question retired with the `gex` arm on 2026-08-21; the tab is now the gate arms against control
 * over each arm's own window. `divergence` and `exits` both reach it. `livegap` (live vs paper,
 * paired per session) and `selector` joined the evidence group, and `openingrange` moved there:
 * it is a study of past sessions, not today's book.
 */
export const FLIES_SLIDES = [
  { id: "session", label: "session" },
  { id: "summary", label: "summary" },
  { id: "forest", label: "forest" },
  { id: "timeline", label: "timeline" },
  { id: "positions", label: "positions" },
  { id: "history", label: "history" },
  { id: "books", label: "books" },
  { id: "openingrange", label: "opening range" },
  { id: "attempts", label: "attempts" },
  { id: "decisions", label: "decisions" },
  { id: "gates", label: "gates vs control" },
  { id: "livegap", label: "live vs paper" },
  { id: "selector", label: "selector" },
  { id: "regime", label: "regime cuts" },
  { id: "agent", label: "intraday agent" },
  { id: "completion", label: "completion" },
  { id: "performance", label: "performance" },
  { id: "analysis", label: "analysis" },
  { id: "costs", label: "costs" },
  { id: "guide", label: "help" },
] as const satisfies readonly NavSlide[];

export type FliesSlideId = (typeof FLIES_SLIDES)[number]["id"];

/**
 * MEIC's tabs, on the frame since 2026-09-25. Three changes of meaning, all toward what flies
 * already calls the same things:
 *
 * - `now` → `session`: it shows the resolved session (the header's day select), not the calendar
 *   day. The calendar periods (today / week / month / all) moved to `sessions`, beside the
 *   sessions themselves, since they are multi-session readings.
 * - `trades` → two tables in the suite's standard layout: `positions` (every trade the session
 *   held, entry side) and `history` (the closed ones: exit, how it ended, gross, fees, settlement,
 *   slippage, net). The old `trades` id reaches `history`.
 * - The old `history` is `sessions`. Its id now names the trade
 *   history, which is what the same id means on flies — a bookmark to it lands on the closest thing.
 */
export const MEIC_SLIDES = [
  // The gauge-led day summary (2026-10): the slide whose adopted visual language became the
  // suite's theme, and the pattern for every module's own summary — one per module, each in its
  // own KPI vocabulary; no central summary page.
  { id: "summary", label: "today" },
  // Every arm on one page: a line opens the arm's page.
  { id: "arms", label: "arms" },
  { id: "forest", label: "forest" },
  { id: "attempts", label: "attempts" },
  { id: "positions", label: "positions" },
  { id: "history", label: "history" },
  { id: "sessions", label: "sessions" },
  { id: "exits", label: "exits" },
  { id: "regime", label: "regime cuts" },
  // `calibration` folded into `performance` 2026-10-30; the old id lands there (legacy below).
  // No analysis tab: each arm's page holds its analysis, and the old `analysis` id reaches performance.
  { id: "performance", label: "performance" },
  // Where the money went, what the worst condors shared, and whether a group is worth testing.
  { id: "report", label: "report" },
  { id: "costs", label: "costs" },
  { id: "changes", label: "changes" },
  { id: "guide", label: "help" },
] as const satisfies readonly NavSlide[];

export type MeicSlideId = (typeof MEIC_SLIDES)[number]["id"];

/**
 * bwb's tabs, on the frame since 2026-09-25. `now` → `session` (tiles and shapes, each linking
 * into the rail); its dense cards became pages: `positions` (open trades, marked), `arms` (net by
 * arm beside the fire counts, with the module's honesty caveats) and `decisions`. `history` is the
 * completed positions in the suite's standard trade layout.
 *
 * 2026-10-12: `vol` (the entry term structure and implied variance, `regime-split`, `iv-premium`)
 * and `livegap` (the live arm against paper's same arm, with its refusals named by gate) joined
 * the evidence group. Both are the module's own reads, bridged.
 */
export const BWB_SLIDES = [
  { id: "summary", label: "today" },
  { id: "positions", label: "positions" },
  { id: "history", label: "history" },
  { id: "decisions", label: "decisions" },
  { id: "arms", label: "arms" },
  { id: "vol", label: "entry vol" },
  { id: "livegap", label: "live vs paper" },
  { id: "performance", label: "performance" },
  { id: "analysis", label: "analysis" },
  { id: "guide", label: "help" },
] as const satisfies readonly NavSlide[];

export type BwbSlideId = (typeof BWB_SLIDES)[number]["id"];

/**
 * earnings' tabs. `summary` is the day, `positions` the open trades, `decisions` why each exit was or was
 * not taken, `screening` the names the scan let in or refused, and `history` the closed trades; the old
 * `trades` id reaches it.
 *
 * `performance` opens on the strategy verdict (the module's `strategy_report --json`: net ÷ capital
 * at risk with an event-clustered interval, every strategy on one scale), then each arm's running net and
 * its reports. An arm's name opens the arm's page. Earnings
 * has no analysis or strategies tab: those ids and `detail` reach performance, and a `?arm=` on
 * them the arm's page. `screening` absorbed `upcoming` and the
 * rejection funnel that sat on the strategies page: the forward scan, the screen's verdicts and
 * why it refused, in one place. The old ids reach their new homes. `summary` stays: it is the
 * module's simple-view page, a suite pattern (packages/console/docs/pages.md, "A summary slide is a module's own").
 */
export const EARNINGS_SLIDES = [
  { id: "summary", label: "today" },
  { id: "positions", label: "positions" },
  { id: "history", label: "history" },
  { id: "decisions", label: "decisions" },
  { id: "screening", label: "screening" },
  { id: "performance", label: "performance" },
  { id: "costs", label: "costs" },
  { id: "report", label: "report" },
  { id: "changes", label: "changes" },
  { id: "guide", label: "help" },
] as const satisfies readonly NavSlide[];

export type EarningsSlideId = (typeof EARNINGS_SLIDES)[number]["id"];

/**
 * curve's tabs, on the frame since 2026-09-25. `now` → `session`; its cards became pages: `regime`
 * (the daily VIX/VIX3M read, recorded every session traded or not), `decisions`, `arms` (net by
 * arm with the noflip divergence) and `positions`. `history` is the completed cycles in the
 * suite's standard trade layout.
 */
export const CURVE_SLIDES = [
  { id: "summary", label: "today" },
  { id: "regime", label: "regime" },
  { id: "positions", label: "positions" },
  { id: "history", label: "history" },
  { id: "decisions", label: "decisions" },
  { id: "arms", label: "arms" },
  { id: "performance", label: "performance" },
  { id: "analysis", label: "analysis" },
  { id: "costs", label: "costs" },
  { id: "guide", label: "help" },
] as const satisfies readonly NavSlide[];

export type CurveSlideId = (typeof CURVE_SLIDES)[number]["id"];

/**
 * contango's tabs (2026-10-06): the VIX/VIX3M switch held in shares. `session` is today's read and
 * each arm's holding; `arms` and `performance` are the daily-NAV tear sheet against buy-and-hold
 * and against the arm's own rule; `costs` is every fill's slippage against the replay's 2 bps,
 * the missed windows and the distributions.
 */
export const CONTANGO_SLIDES = [
  { id: "summary", label: "today" },
  { id: "regime", label: "regime" },
  { id: "positions", label: "positions" },
  { id: "history", label: "history" },
  { id: "decisions", label: "decisions" },
  { id: "arms", label: "arms" },
  { id: "performance", label: "performance" },
  { id: "analysis", label: "analysis" },
  { id: "costs", label: "costs" },
  { id: "changes", label: "changes" },
  { id: "guide", label: "help" },
] as const satisfies readonly NavSlide[];

export type ContangoSlideId = (typeof CONTANGO_SLIDES)[number]["id"];

/**
 * weeklyput's tabs (2026-11-08): item 57's unhedged weekly index put, paper. `summary` (today) is the
 * entry session and each name's row for the cycle; `cycles` is the judged unit (one expiry, the
 * equal-weight mean of its names in bp) and `performance` the forward read of those cycles; `costs`
 * keeps fees, settlement and slippage apart. Open and settled puts are separate tables. No regime
 * tab: the module keeps no daily series. `performance` also lists the arms, each row opening the
 * arm's page (its reading, drawdown and analysis); the old `analysis` id reaches performance.
 */
export const WEEKLYPUT_SLIDES = [
  { id: "summary", label: "today" },
  { id: "cycles", label: "cycles" },
  { id: "positions", label: "positions" },
  { id: "history", label: "history" },
  { id: "decisions", label: "decisions" },
  { id: "performance", label: "performance" },
  { id: "costs", label: "costs" },
  { id: "changes", label: "changes" },
  { id: "guide", label: "help" },
] as const satisfies readonly NavSlide[];

export type WeeklyputSlideId = (typeof WEEKLYPUT_SLIDES)[number]["id"];

/**
 * ladder's tabs: the share dip ladder on leveraged index funds. `summary` (today) is each fund's
 * previous close and every arm's next buy level; `positions` the lots held, the old ones flagged as
 * the group's "hospital"; `history` the sold lots as the trades they were; `arms` each arm's lots,
 * net and open lots in the group's terms; `performance` and `costs` the shared reads of its sold lots.
 * The frame's paper/live selector (`?mode=live`) swaps every tab but help for the live loop's gates, mode
 * and own ledger (read only). The old
 * `live` tab is `summary` in live mode (the lightbox redirects it). No regime tab: the module keeps no
 * daily series.
 */
export const LADDER_SLIDES = [
  { id: "summary", label: "today" },
  { id: "positions", label: "open lots" },
  { id: "history", label: "history" },
  { id: "arms", label: "arms" },
  { id: "decisions", label: "decisions" },
  { id: "performance", label: "performance" },
  { id: "costs", label: "costs" },
  { id: "changes", label: "changes" },
  { id: "guide", label: "help" },
] as const satisfies readonly NavSlide[];

export type LadderSlideId = (typeof LADDER_SLIDES)[number]["id"];

/**
 * automations' tabs: item 75's arms in paper. `summary` (today) is one session as it happened (the
 * module's `cli day`): each automation's decision and money, the book and the next session; `positions` the open structures as the orders that opened them;
 * `history` the closed ones in the trade table standard; `performance` each arm's net and drawdown,
 * and the arms stacked; `analysis` the shared strategy analysis (streaks, drawdown episodes, capital,
 * durability and the reshuffle stress test) per automation; `costs` keeps fees, settlement and slippage
 * apart. The arms are whatever the ledger names, so no tab is one per arm. No regime tab: the module
 * keeps no daily series.
 */
export const AUTOMATIONS_SLIDES = [
  { id: "summary", label: "today" },
  // The Builder: build an automation here, then switch it on in its group on the tab after it.
  { id: "builder", label: "builder" },
  // Which automations switch together, and each group's switch and budget.
  { id: "groups", label: "groups" },
  { id: "positions", label: "positions" },
  { id: "history", label: "history" },
  { id: "decisions", label: "decisions" },
  // How often each automation enters, and where the sessions it did not enter stopped.
  { id: "entries", label: "entries" },
  // Every automation's paper record against its pinned Builder run, one row each.
  { id: "backtest", label: "vs backtest" },
  // No analysis tab: each automation's page holds its analysis, and the old `analysis` id reaches performance.
  { id: "performance", label: "performance" },
  { id: "costs", label: "costs" },
  { id: "changes", label: "changes" },
  { id: "guide", label: "help" },
] as const satisfies readonly NavSlide[];

export type AutomationsSlideId = (typeof AUTOMATIONS_SLIDES)[number]["id"];

/**
 * PMCC's tabs, on the frame since 2026-09-25. `now` → `session`; its cards became pages:
 * `decisions` (the arm rail, the attempt timeline, today's attempts and management verdicts, the
 * decision log), `arms` (the arm comparison) and `positions`. `history` is the completed cycles in
 * the suite's standard trade layout, each still expanding to its legs, rolls and settlement.
 */
export const PMCC_SLIDES = [
  { id: "summary", label: "today" },
  // A column per arm, a card per symbol it holds (2026-11-04); `arms` stays the closed-results comparison.
  { id: "board", label: "by arm" },
  { id: "positions", label: "positions" },
  { id: "tracker", label: "tracker" },
  { id: "history", label: "history" },
  { id: "decisions", label: "decisions" },
  { id: "arms", label: "arms" },
  // Lists the arms, each opening its page (`/pmcc/arm/<name>`), which holds its analysis: no analysis tab.
  { id: "performance", label: "performance" },
  { id: "costs", label: "costs" },
  { id: "guide", label: "help" },
] as const satisfies readonly NavSlide[];

export type PmccSlideId = (typeof PMCC_SLIDES)[number]["id"];

/**
 * calendars' tabs, on the frame since 2026-09-25. `now` → `session`; its cards became pages: `plan`
 * (the week's entry plan and window), `decisions` (the collapsed journal), `arms` and `positions`
 * (this week's structures and anything carried). `weeks` → `history`: every week per arm in the
 * suite's standard trade layout, each still expanding to its legs.
 */
export const CALENDARS_SLIDES = [
  { id: "summary", label: "today" },
  { id: "plan", label: "plan" },
  { id: "positions", label: "positions" },
  { id: "history", label: "history" },
  { id: "decisions", label: "decisions" },
  { id: "arms", label: "arms" },
  { id: "policies", label: "policies" },
  { id: "performance", label: "performance" },
  { id: "analysis", label: "analysis" },
  { id: "changes", label: "changes" },
  { id: "guide", label: "help" },
] as const satisfies readonly NavSlide[];

export type CalendarsSlideId = (typeof CALENDARS_SLIDES)[number]["id"];

/**
 * The suite surfaces, on the frame since 2026-09-25 -- the last five, so the lightbox is gone.
 *
 * - GEX keeps its four former page tabs.
 * - Live: every live loop's day on one page, the manage evaluation's positions and portfolio, and a
 *   tab per live loop (hidden while its live switch is off) -- all read-only.
 * - Reports keeps its two artifacts, `morning` and `eod`, written by separate packages (the
 *   technicals chart moved to Charts).
 * - Config has a page per `fieldMeta.ts` section plus `prefs`, read from that list rather than
 *   copied, so a section added there is a page here without a second edit.
 */
// 2026-10-30: `volume` is the skew tab's third chart, and
// `history` is a sparkline of today's recorded net GEX on `gex`, with when each symbol last recorded.
export const GEX_SLIDES = [
  { id: "gex", label: "gex" },
  { id: "skew", label: "iv skew" },
] as const satisfies readonly NavSlide[];

export type GexSlideId = (typeof GEX_SLIDES)[number]["id"];

// The experimental GEX panel (2026-10-31): one page, SPX only.
export const GEX_PANEL_SLIDES = [{ id: "panel", label: "panel" }] as const satisfies readonly NavSlide[];

// `today` (2026-10-15): every live loop on one page, first. Then the account-wide views from the
// manage evaluation (2026-10-18: `manage` split into `positions`, each trade's action, and
// `portfolio`, the account as one book), then each live loop's tab, named for its module (flies'
// was `today` until the summary took the name back the same day). `wheel` (2026-10-20) is the third
// account-wide view: each wheel cycle the evaluation follows; `pmcc` (the same day) the fourth, each
// PMCC on the real account -- not the paper pmcc module, which has its own page.
export const LIVE_SLIDES = [
  { id: "today", label: "today" },
  { id: "positions", label: "positions" },
  { id: "portfolio", label: "portfolio" },
  { id: "wheel", label: "wheel" },
  { id: "pmcc", label: "pmcc" },
  { id: "flies", label: "flies" },
] as const satisfies readonly NavSlide[];

// `external` (2026-11-08): the reports a person's own scripts write to data/external
// (docs/guide/external-reports.md), drawn source-neutrally.
export const REPORTS_SLIDES = [
  { id: "morning", label: "morning" },
  { id: "eod", label: "eod" },
  { id: "external", label: "external" },
] as const satisfies readonly NavSlide[];

/**
 * Compare (2026-10-12): every arm beside its control, from `core.compare`. One tab; scope, sort and
 * the open arm are query parameters.
 */
export const COMPARE_SLIDES = [
  // #1359 step 18: every arm and automation in one table, its readings and why it needs a look, from
  // the orchestrator's scorecard. First, so Compare opens on it.
  { id: "scorecard", label: "scorecard" },
  // Every arm beside its control, with its risk shape over its own window beside that (#994).
  { id: "arms", label: "arms" },
  // 2026-10-17: every arm's settled net per session as a month grid with weekly totals.
  { id: "calendar", label: "calendar" },
  // 2026-10-17: one chosen arm per module held together -- correlation, effective arms, drawdown benefit.
  { id: "portfolio", label: "portfolio" },
  // 2026-10-30, from Backtest: an arm's in-sample slice report (B5). Fails closed on the backtest
  // feature (`FAIL_CLOSED_SLIDES`): a report may come from a licensed replay.
  { id: "slices", label: "slices" },
  // Picked research studies side by side, window by window: each study's recorded verdict, readings
  // elsewhere. Fails closed on the backtest feature: every figure is a licensed result.
  { id: "studies", label: "studies" },
  // A signal studied on the underlying alone (packages/backtest signalstudy.py, #1179). Open to every
  // reader, so a study over public bars outlives a subscription; the server withholds a licensed one.
  { id: "signals", label: "signals" },
  // #1733: any runs' settings side by side in the Builder's words, differences only. Settings, no
  // figure; a library setting comes through the server's withholding read.
  { id: "settings", label: "settings" },
] as const satisfies readonly NavSlide[];

/**
 * Charts: one chart for every symbol (live intraday candles with the recorded sessions under them, or
 * the technicals package's daily chart), and the setups watchlist. `/charts/intraday`,
 * `/charts/technicals`, `/charts/profile` and `/reports/chart` redirect to `chart` with their query
 * translated.
 */
export const CHARTS_SLIDES = [
  { id: "chart", label: "chart" },
  { id: "setups", label: "setups" },
] as const satisfies readonly NavSlide[];

/** The screeners (2026-10-18 order): our own screens first -- the earnings calendar and its record,
 *  the signal board, the skate screen (2026-10-19) -- then the income lists (one tab each,
 *  2026-10-16), all three our own since the vendor's subscription ended on 2026-10-24. The fidelity
 *  tab, how well our rules matched the vendor's, was retired on 2026-10-19 (`packages/technicals/docs/reference.md`). */
export const SCREENERS_SLIDES = [
  { id: "earnings", label: "earnings" },
  { id: "board", label: "signal board" },
  { id: "skate", label: "skate" },
  { id: "income", label: "puts & calls" },
  { id: "credit-spreads", label: "credit spreads" },
  { id: "time-spreads", label: "time spreads" },
  { id: "jade-lizards", label: "jade lizards" },
  { id: "debit-spreads", label: "debit spreads" },
  { id: "valuation", label: "fair value" },
] as const satisfies readonly NavSlide[];

// 2026-10-30: the paper-only experiments, one page.
export const EXPERIMENTS_SLIDES = [{ id: "experiments", label: "experiments" }] as const satisfies readonly NavSlide[];

/**
 * Backtest (2026-10-17): the research register, the queue, the source registry and
 * `packages/backtest`'s replays. Always shown; `runs` and `data` show the vendor's data, so they fail
 * closed on `backtest_results` (`visibility.ts`). `studies` is what we tested and found (as cards,
 * first, and the landing tab), `queue` the research tasks the supervisor runs now, `sources` every
 * data store we hold and what it covers (#1194), `runs` the replays, `data` the licence and the
 * vendor's stores. `slices` moved to Compare.
 */
export const BACKTEST_SLIDES = [
  { id: "studies", label: "studies" },
  { id: "library", label: "library" },
  { id: "queue", label: "queue" },
  { id: "sources", label: "sources" },
  { id: "runs", label: "runs" },
  { id: "data", label: "data" },
] as const satisfies readonly NavSlide[];

/**
 * System (2026-10-01): the suite's own health, read-only. `health` is the verdict at a glance; the
 * rest are the detail behind it, one subsystem a tab. `modules` folded into `health` on 2026-10-30:
 * health already carried a second table of the same modules' live gates.
 */
export const SYSTEM_SLIDES = [
  { id: "health", label: "health" },
  { id: "supervisor", label: "supervisor" },
  { id: "data", label: "data" },
  { id: "environment", label: "environment" },
  { id: "logs", label: "logs" },
] as const satisfies readonly NavSlide[];

/**
 * Help (2026-11-09): the user guides in docs/guide, in the order docs/guide/README.md gives them, and
 * the FAQ. One `guides` tab holds every guide page (its own table of contents picks the page, at
 * `/help/<slug>`), so a new guide needs no tab.
 */
export const HELP_SLIDES = [
  { id: "guides", label: "guides" },
  { id: "faq", label: "faq" },
] as const satisfies readonly NavSlide[];

export const CONFIG_SLIDES: readonly NavSlide[] = [
  // The live loops: which arm each runs. First, beside the halt flag that rides every tab.
  { id: "live", label: "live" },
  ...SECTIONS.map((s) => ({ id: s.id, label: s.title.toLowerCase() })),
  { id: "prefs", label: "prefs" },
];

/**
 * Every page in the suite declares its tabs here. A full `Record` since the last lightbox moved
 * (2026-09-25): a module added to `moduleOrder.ts` without a declaration does not compile, where
 * before it would have rendered an empty rail.
 */
export const NAV_DECL: Record<ModuleId, ModuleNavDecl> = {
  flies: {
    slides: FLIES_SLIDES,
    simple: ["summary", "session", "forest", "performance", "positions", "guide"],
    groups: [
      { label: "today", ids: ["session", "summary", "forest", "timeline"] },
      { label: "tables", ids: ["positions", "history", "books"] },
      {
        label: "evidence",
        ids: ["attempts", "decisions", "gates", "livegap", "selector", "openingrange", "regime", "agent"],
      },
      { label: "study", ids: ["completion", "performance", "analysis", "costs"] },
      { label: "help", ids: ["guide"] },
    ],
    legacy: {
      now: "session",
      exits: "gates",
      divergence: "gates",
      calibration: "completion",
      journal: "decisions",
      openrange: "openingrange",
      trades: "positions",
    },
  },
  meic: {
    slides: MEIC_SLIDES,
    simple: ["summary", "arms", "forest", "positions", "history", "changes", "guide"],
    groups: [
      { label: "today", ids: ["summary", "arms", "forest", "attempts"] },
      { label: "tables", ids: ["positions", "history", "sessions"] },
      { label: "evidence", ids: ["exits", "regime"] },
      { label: "study", ids: ["performance", "report", "costs", "changes"] },
      { label: "help", ids: ["guide"] },
    ],
    legacy: { session: "summary", now: "summary", trades: "history", calibration: "performance", analysis: "performance" },
  },
  bwb: {
    slides: BWB_SLIDES,
    simple: ["summary", "performance", "positions", "guide"],
    groups: [
      { label: "today", ids: ["summary"] },
      { label: "tables", ids: ["positions", "history"] },
      { label: "evidence", ids: ["decisions", "arms", "vol", "livegap"] },
      { label: "study", ids: ["performance", "analysis"] },
      { label: "help", ids: ["guide"] },
    ],
    legacy: { session: "summary", now: "summary" },
  },
  earnings: {
    slides: EARNINGS_SLIDES,
    simple: ["summary", "performance", "positions", "history", "changes", "guide"],
    groups: [
      { label: "today", ids: ["summary"] },
      { label: "tables", ids: ["positions", "history"] },
      { label: "evidence", ids: ["decisions", "screening"] },
      { label: "study", ids: ["performance", "costs", "report", "changes"] },
      { label: "help", ids: ["guide"] },
    ],
    legacy: {
      session: "summary",
      now: "summary",
      overview: "summary",
      detail: "performance",
      strategies: "performance",
      trades: "history",
      upcoming: "screening",
      analysis: "performance",
    },
  },
  curve: {
    slides: CURVE_SLIDES,
    simple: ["summary", "regime", "performance", "positions", "guide"],
    groups: [
      { label: "today", ids: ["summary", "regime"] },
      { label: "tables", ids: ["positions", "history"] },
      { label: "evidence", ids: ["decisions", "arms"] },
      { label: "study", ids: ["performance", "analysis", "costs"] },
      { label: "help", ids: ["guide"] },
    ],
    legacy: { session: "summary", now: "summary" },
  },
  contango: {
    slides: CONTANGO_SLIDES,
    simple: ["summary", "regime", "arms", "positions", "history", "changes", "guide"],
    groups: [
      { label: "today", ids: ["summary", "regime"] },
      { label: "tables", ids: ["positions", "history"] },
      { label: "evidence", ids: ["decisions", "arms"] },
      { label: "study", ids: ["performance", "analysis", "costs", "changes"] },
      { label: "help", ids: ["guide"] },
    ],
    legacy: { session: "summary" },
  },
  weeklyput: {
    slides: WEEKLYPUT_SLIDES,
    simple: ["summary", "cycles", "positions", "history", "changes", "guide"],
    groups: [
      { label: "today", ids: ["summary"] },
      { label: "tables", ids: ["cycles", "positions", "history"] },
      { label: "evidence", ids: ["decisions"] },
      { label: "study", ids: ["performance", "costs", "changes"] },
      { label: "help", ids: ["guide"] },
    ],
    legacy: { session: "summary", analysis: "performance" },
  },
  ladder: {
    slides: LADDER_SLIDES,
    simple: ["summary", "arms", "positions", "history", "changes", "guide"],
    groups: [
      { label: "today", ids: ["summary"] },
      { label: "tables", ids: ["positions", "history"] },
      { label: "evidence", ids: ["arms", "decisions"] },
      { label: "study", ids: ["performance", "costs", "changes"] },
      { label: "help", ids: ["guide"] },
    ],
    legacy: { session: "summary", live: "summary" },
  },
  automations: {
    slides: AUTOMATIONS_SLIDES,
    simple: ["summary", "builder", "groups", "positions", "history", "changes", "guide"],
    groups: [
      { label: "today", ids: ["summary"] },
      { label: "set up", ids: ["builder", "groups"] },
      { label: "tables", ids: ["positions", "history"] },
      { label: "evidence", ids: ["decisions", "entries", "backtest"] },
      { label: "study", ids: ["performance", "costs", "changes"] },
      { label: "help", ids: ["guide"] },
    ],
    legacy: { session: "summary", analysis: "performance" },
  },
  calendars: {
    slides: CALENDARS_SLIDES,
    simple: ["summary", "plan", "arms", "positions", "history", "changes", "guide"],
    groups: [
      { label: "today", ids: ["summary", "plan"] },
      { label: "tables", ids: ["positions", "history"] },
      { label: "evidence", ids: ["decisions", "arms", "policies"] },
      { label: "study", ids: ["performance", "analysis", "changes"] },
      { label: "help", ids: ["guide"] },
    ],
    legacy: { session: "summary", now: "summary", weeks: "history" },
  },
  pmcc: {
    slides: PMCC_SLIDES,
    simple: ["summary", "board", "performance", "positions", "guide"],
    groups: [
      { label: "today", ids: ["summary", "board"] },
      { label: "tables", ids: ["positions", "tracker", "history"] },
      { label: "evidence", ids: ["decisions", "arms"] },
      { label: "study", ids: ["performance", "costs"] },
      { label: "help", ids: ["guide"] },
    ],
    legacy: { session: "summary", now: "summary", analysis: "performance" },
  },
  gex: { slides: GEX_SLIDES, legacy: { volume: "skew", history: "gex" } },
  gexpanel: { slides: GEX_PANEL_SLIDES },
  // Simple leaves out flies (2026-10-21): the module is retired, and its live tab is its history.
  live: {
    slides: LIVE_SLIDES,
    simple: ["today", "positions", "portfolio", "wheel", "pmcc"],
    legacy: { manage: "positions", execution: "today", meic: "today" },
  },
  charts: { slides: CHARTS_SLIDES },
  screeners: {
    slides: SCREENERS_SLIDES,
    simple: ["earnings", "board", "skate", "income", "credit-spreads", "time-spreads", "jade-lizards", "debit-spreads", "valuation"],
    groups: [
      { label: "screens", ids: ["earnings", "board", "skate"] },
      // Named for what the lists hold, not their source: they were the vendor's until 2026-10-24 and
      // are our own since, under the same names.
      { label: "income lists", ids: ["income", "credit-spreads", "time-spreads", "jade-lizards", "debit-spreads", "valuation"] },
    ],
    // Short puts and covered calls became one tab with a switch on 2026-10-30.
    legacy: { "short-puts": "income", "covered-calls": "income" },
    legacyQuery: { "short-puts": { list: "puts" }, "covered-calls": { list: "calls" } },
  },
  reports: { slides: REPORTS_SLIDES },
  compare: { slides: COMPARE_SLIDES },
  // An old `validation` link opens `data`; `/backtest/slices` is a route to Compare (App.tsx).
  backtest: { slides: BACKTEST_SLIDES, legacy: { validation: "data" } },
  experiments: { slides: EXPERIMENTS_SLIDES },
  system: { slides: SYSTEM_SLIDES, legacy: { modules: "health" } },
  help: { slides: HELP_SLIDES },
  config: { slides: CONFIG_SLIDES, legacy: { dev: "timing" } },
};

/** The declared ids, in rail order. */
export function navSlideIds(module: ModuleId): string[] {
  return (NAV_DECL[module]?.slides ?? []).map((s) => s.id);
}

/**
 * Which tab a URL segment means.
 *
 * The order matters: a renamed tab's old id must reach its replacement, not fall through to the
 * module's first tab. `/flies/exits` landing on `session` would look like a working link and
 * silently show the wrong page, which is worse than a 404.
 */
export function resolveSlide(
  module: ModuleId,
  slide: string,
  slides: readonly { id: string }[],
  preferred: readonly { id: string }[] = slides,
): string {
  if (slides.some((s) => s.id === slide)) return slide;
  const alias = NAV_DECL[module]?.legacy?.[slide];
  if (alias !== undefined && slides.some((s) => s.id === alias)) return alias;
  // No tab named (or an unknown one): the view's first tab, so the simple view lands on its own.
  return preferred[0]?.id ?? slides[0]?.id ?? slide;
}

/** The address an id the module does not have is rewritten to: the tab it resolved to, the query as it
 *  was, and what the old id itself stood for. */
export function rewrittenPath(module: ModuleId, slide: string, resolved: string, params: URLSearchParams): string {
  const next = new URLSearchParams(params);
  for (const [k, v] of Object.entries(NAV_DECL[module]?.legacyQuery?.[slide] ?? {})) next.set(k, v);
  const qs = next.toString();
  return `/${module}/${resolved}${qs ? `?${qs}` : ""}`;
}

export type ViewMode = "simple" | "detail";

/**
 * The tabs a view lists. Detail is every tab; simple is the module's own `simple` list, in the
 * module's tab order. A tab the reader is ON stays listed even when the view leaves it out, so a
 * deep link into a detail tab is never a page the rail cannot place.
 */
export function viewSlides<T extends { id: string }>(
  module: ModuleId,
  slides: readonly T[],
  view: ViewMode,
  current: string | null = null,
): T[] {
  const simple = NAV_DECL[module]?.simple;
  if (view === "detail" || simple === undefined) return [...slides];
  return slides.filter((s) => simple.includes(s.id) || s.id === current);
}

export interface NavGrouping {
  groups: Array<{ label: string | null; slides: NavSlide[] }>;
  /** Declared slides that no group claims — they would vanish from the rail. */
  ungrouped: string[];
  /** Ids a group names that are not declared slides — they would render as nothing. */
  unknown: string[];
}

/**
 * The rail's sections. A module with no declared groups gets one unlabelled group holding every
 * slide in order, which is what an unswept module wants.
 *
 * `ungrouped` and `unknown` are returned rather than silently dropped because both failures are
 * invisible on the page: a slide in no group simply does not appear, and a group naming a slide
 * that does not exist renders one fewer link. `navGroups.test.ts` asserts both are empty.
 */
export function navGroups(module: ModuleId, slides: readonly NavSlide[]): NavGrouping {
  const decl = NAV_DECL[module];
  const byId = new Map(slides.map((s) => [s.id, s]));
  if (decl?.groups === undefined) {
    return { groups: [{ label: null, slides: [...slides] }], ungrouped: [], unknown: [] };
  }
  const unknown: string[] = [];
  const claimed = new Set<string>();
  const groups = decl.groups.map((g) => {
    const members: NavSlide[] = [];
    for (const id of g.ids) {
      const slide = byId.get(id);
      if (slide === undefined) {
        unknown.push(id);
        continue;
      }
      claimed.add(id);
      members.push(slide);
    }
    return { label: g.label, slides: members };
  });
  const ungrouped = slides.filter((s) => !claimed.has(s.id)).map((s) => s.id);
  return { groups, ungrouped, unknown };
}

import type { BacktestScorecard } from "./backtest.js";
/**
 * The studies board (`run.py hypotheses-board`; packages/orchestrator `hypotheses.board`):
 * each row of the hypothesis register joined with its result files'
 * verdicts and its research-queue rows. The register decides the status; a verdict is the word the
 * study wrote, never worked out from figures. The console renames the reply and decides nothing.
 */

export type StudyGroup = "in_progress" | "declared" | "finished" | "observation";

export interface StudyVerdict {
  /** The arm the word is for; null when the file gives one word for the whole study. */
  arm: string | null;
  /** As written, lower case, `_` as a space: "fail", "pass", "no verdict". */
  verdict: string;
}

/** One tested setting of a grid study (packages/backtest `grid.block`). */
export interface StudyGridRow {
  arm: string;
  setting: number;
  /** As the study names it: "0.16", "14:00". */
  label: string;
  /** The arm's own mean net per session; null when the file has none. */
  mean: number | null;
  n: number | null;
  /** The arm's verdict word; null for a reference arm (the live setting, a reported one). */
  verdict: string | null;
  /** The live setting. */
  declared: boolean;
}

/**
 * A grid study's settings side by side, as the study wrote them. `neighbourhood` labels the live
 * setting and each passing one: "plateau", "lone_peak", "not_positive", "neighbour_better",
 * "no_neighbours" or "unmeasured". Description only; it never moves a verdict.
 */
export interface StudyGrid {
  parameter: string;
  measure: string;
  declared: string;
  rows: StudyGridRow[];
  neighbourhood: Record<string, string>;
}

export interface StudyResult {
  /** "register": a file the register lists. "queue": a conclusion a finished queue row declared that
   *  the register does not list yet (2026-11-02): the study's word, not yet recorded. */
  source: "register" | "queue";
  /** The file's name only; the full path stays on the Python side. */
  name: string;
  present: boolean;
  /** ET wall clock, as the orchestrator stamps. */
  modified: string | null;
  /** "design" / "holdout" when the file says so. */
  window: string | null;
  span: [string, string] | null;
  runId: string | null;
  /** Null: the file has no verdict word to read. */
  verdicts: StudyVerdict[] | null;
  /** The one word when every arm agrees, "mixed" when not, null when there is none. */
  summary: string | null;
  /** A grid study's settings side by side; null when the file has none. */
  grid: StudyGrid | null;
  /** The Markdown the study left beside the file (`results.md`), as written; null when none. */
  notes: string | null;
  /** Which version of its script's replay wrote the file; null when neither is known. */
  version: StudyVersion | null;
}

/** A correction to a study's replay, from the script's own log. */
export interface StudyCorrection {
  on: string;
  what: string;
  /** Made before any arm or outcome was read. */
  beforeRead: boolean;
}

/** A correction from the log of a package a study rests on: the automations engine, say. */
export interface PackageCorrection extends StudyCorrection {
  /** The package whose log it is in. */
  package: string;
}

export interface StudyVersion {
  /** The version the file was stamped with; null when it was written before stamping began. */
  version: number | null;
  /** The script's version now: the number of corrections in its log. */
  current: number | null;
  commit: string | null;
  /** A correction has landed since the file was written. */
  stale: boolean;
  /** The corrections the file predates, oldest first. */
  since: StudyCorrection[];
  /** Repo files the result rests on that differ now: code it ran on has changed since (#1082). */
  changedFiles: string[];
  /**
   * Corrections logged since the file was stamped in a package it rests on (that package's
   * `corrections.py`), oldest first, each with the package it is in (#1597).
   */
  packageSince: PackageCorrection[];
  /** The script's log, or a package log it rests on, could not be read. */
  error: string | null;
}

export interface StudyTask {
  id: number;
  /** The queue row's kind: `script`, `fetch-chain-paths`, ...; null from an older orchestrator. */
  kind: string | null;
  step: string;
  status: string;
  createdAt: string | null;
  startedAt: string | null;
  finishedAt: string | null;
}

export interface StudyRival {
  explanation: string;
  check: string;
}

export interface StudySuccessor {
  by: number;
  /** YYYY-MM-DD. */
  on: string;
  why: string;
}

export type StudyJudgedOn = "forward" | "replay" | "replay+forward";

export interface StudyRow {
  id: number;
  /** The research queue's study slug: item23. */
  study: string;
  title: string;
  /** The register's: observation, declared, running, passed, provisional (a history pass waiting on its forward read), failed, no_verdict, retired (closed unrun). */
  status: string;
  /** Items 1-17: their four parts live in the plan section, not the register. */
  legacy: boolean;
  /** `<file>#<heading>` in the repo. */
  pointer: string | null;
  /** The decision, in words. */
  outcome: string | null;
  /** The outcome says provisional: by declaration (an earlier study read this data) or a holdout
   *  too small to confirm a pass. */
  provisional: boolean;
  measure: string | null;
  expected: string | null;
  sample: string | null;
  rule: string | null;
  mechanism: string | null;
  rivals: StudyRival[];
  /** The study chain (2026-11-07): repo paths of its scripts and tests; empty on a legacy row. */
  scripts: string[];
  tests: string[];
  group: StudyGroup;
  /** The item that replaced this closed study, when one did (`tools/supersede_study.py`). */
  supersededBy: StudySuccessor | null;
  /** The items whose `supersededBy` names this one. */
  supersedes: number[];
  /** What the study is judged on: its forward block alone, a replay with a forward block, or a replay. */
  judgedOn: StudyJudgedOn;
  /** What the study waits on, in the orchestrator's words (`studycard.waiting_on`'s line). */
  waitingLine: string | null;
  results: StudyResult[];
  queueActive: boolean;
  tasks: StudyTask[];
  lastActivity: string | null;
}

export interface StudiesBoard {
  rows: StudyRow[];
  /** `itemN` studies seen in the queue or as a result folder with no register row. */
  unregistered: string[];
}

/**
 * One arm of a run in brief, for a studies tile (`python -m cherrypick.backtest read summaries`,
 * 2026-11-03): the mean net a session, sessions and trades as the run's own report states them, and
 * its running net over the run thinned to at most 48 points, for the line's shape only.
 */
export interface StudyArmFigures {
  mean: number | null;
  sessions: number | null;
  trades: number | null;
  path: number[];
}

export interface StudyRunFigures {
  module: string | null;
  window: string | null;
  arms: Record<string, StudyArmFigures>;
}

/** The runs asked for, by id; `missing` lists the ids with no report on this machine. */
export interface StudyRunSummaries {
  runs: Record<string, StudyRunFigures>;
  missing: string[];
}

/** Run ids one summaries read answers for (the package's `SUMMARY_RUNS`). */
export const STUDY_SUMMARY_RUNS = 80;

// --------------------------------------------------------------------------- study reports

/**
 * One study read as a report (orchestrator `study-report --study`, `orchestrator/studyreport.py`).
 * Every figure, sentence and piece of advice is the orchestrator's: the console draws and prints
 * them and works nothing out.
 */
export interface StudyStat {
  mean: number;
  t: number | null;
  n: number | null;
  p: number | null;
}

export interface StudyReportArm {
  arm: string;
  group: string;
  window: string;
  file: string;
  mean: number;
  t: number | null;
  /** Trades (or, where a study counts no trades, its observations). */
  n: number | null;
  p: number | null;
  verdict: string | null;
  sessions: number | null;
  entryRate: number | null;
  netPerTrade: number | null;
  /** True when net per trade was worked out from net per session and the entry count. */
  netPerTradeDerived: boolean;
  /** Net over buying power, a fraction; the baseline's beside it. */
  perRisk: number | null;
  perRiskBase: number | null;
  paired: StudyStat | null;
  pairedVs: string | null;
  pairedBoth: StudyStat | null;
  /** The arm's stats table and insights, when its script wrote a `scorecard` block (2026-11-07). */
  scorecard: BacktestScorecard | null;
}

export type StudyMeasureKey = "paired" | "paired_both" | "mean" | "net_per_trade" | "per_risk" | "entry_rate";

export interface StudyMeasure {
  key: StudyMeasureKey;
  label: string;
  note: string;
  /** Which measure's t-statistic goes with it, or null. */
  t: StudyMeasureKey | null;
}

export interface StudyParagraph {
  kind: string;
  /** Plain words with `**bold**` names. */
  text: string;
}

export type StudyAdviceKind = "rerun" | "data" | "new_study" | "ruleset" | "reread" | "register";

export interface StudyAdvice {
  kind: StudyAdviceKind;
  text: string;
  /** The figure or fact that prompted it. */
  why: string;
}

export interface StudyGate {
  key: string;
  name: string;
  text: string;
}

export interface StudyReportVerdict {
  arm: string | null;
  verdict: string;
  why: string | null;
  file: string;
}

/** A yearly study's year, or whole run, against bills in the orchestrator's words (`held`, `fell short,
 *  a hard year`, `held in 5 of 7`); `held` is null for a year under the floor or no year counted. */
export interface StudyAgainstBills {
  words: string;
  held: boolean | null;
}

/** One year of an arm's long run, as the study wrote it (`cherrypick.backtest.study.longrun`). */
export interface StudyLongRunYear {
  year: number;
  /** Where a partial year starts or stops, in the orchestrator's words: `from May`, `to Dec 4`; empty for a whole year. */
  span: string;
  n: number | null;
  net: number;
  /** The worst fall of the year's running net from its high, a negative dollar figure. */
  drawdown: number | null;
  /** The market that year in words (`rising, calm`), or null when the study could not read it. */
  market: string | null;
  /** Under the yearly rule, the year against bills; null for a study under dated splits. */
  against: StudyAgainstBills | null;
}

/** One VIX band of an arm's trades (`cherrypick.backtest.study.longrun`), tagged by the close before each entry. */
export interface StudyBandRow {
  band: string;
  /** The highest VIX close the band holds; null for the last band and for trades with no prior close. */
  top: number | null;
  n: number;
  net: number | null;
  /** Mean net a trade. */
  mean: number | null;
  /** The capital bar's t (net less the bill on its buying power); null under the study kit's floor of trades. */
  t: number | null;
}

/** An arm's trades by VIX band, or the study's words when it could not read the VIX file. */
export interface StudyLongRunBands {
  rows: StudyBandRow[];
  words: string | null;
}

/** An arm's tail ratio beside the market's over the same window; a reading, never judged. */
export interface StudyTailReference {
  /** The multiple of a year's mean net the tail bar was judged at. */
  bar: number;
  /** The arm's 99th-percentile year drawdown over a year of mean net; null with `why` when it has none. */
  ratio: number | null;
  why: string | null;
  market: {
    symbol: string;
    from: string | null;
    to: string | null;
    weeks: number | null;
    /** The same ratio for holding the market; null with `words` when the window cannot answer. */
    ratio: number | null;
    words: string | null;
  };
}

/** One arm's long run, year by year over the parts its verdict read; reported, never judged. */
export interface StudyLongRunArm {
  arm: string;
  /** Null or absent for a result written before the study kit split by band. */
  bands?: StudyLongRunBands | null;
  tailReference?: StudyTailReference | null;
  years: StudyLongRunYear[];
  all: { years: number; n: number | null; net: number; drawdown: number | null; against: StudyAgainstBills | null };
  /** The parts the verdict did not read, where the table stops. */
  leftOut: { from: string | null; before: string | null }[];
}

export interface StudyLongRun {
  file: string;
  arms: StudyLongRunArm[];
  /** Under the yearly rule, the arm whose losing years are the hard ones and the year floor. */
  bills: { baseline: string; minTrades: number } | null;
}

export interface StudyReport {
  study: string;
  provisional: boolean;
  windows: string[];
  arms: StudyReportArm[];
  comparisons: StudyReportArm[];
  verdicts: StudyReportVerdict[];
  measures: StudyMeasure[];
  gates: StudyGate[];
  reading: StudyParagraph[];
  advice: StudyAdvice[];
  failedSteps: string[];
  /** Each result file's year-by-year table, where the study wrote one. */
  longRun: StudyLongRun[];
}

export interface StudyTally {
  pass: number;
  fail: number;
  noVerdict: number;
}

/** One study active since the digest's date (`study-report --since`). */
export interface StudyDigestRow {
  id: number;
  study: string;
  title: string;
  status: string;
  outcome: string | null;
  finished: string;
  tally: StudyTally;
  provisional: boolean;
  failedSteps: string[];
}

export interface StudyDigest {
  since: string;
  studies: StudyDigestRow[];
  totals: StudyTally;
  /** Study ids that gave no reading: no verdict word in any file. */
  noReading: number[];
}

/** A study slug as the register spells it (`hypotheses.SLUG`). */
export function isStudySlug(v: string): boolean {
  return /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(v) && v.length <= 64;
}

/** A calendar date, YYYY-MM-DD. */
export function isIsoDate(v: string): boolean {
  return /^\d{4}-\d{2}-\d{2}$/.test(v) && !Number.isNaN(Date.parse(`${v}T00:00:00Z`));
}

/** Compare › studies: the fill a comparison reads. `model` is the verdict's; `mid` is a reading only. */
export type StudyCompareFill = "model" | "mid";

/** The most studies set side by side. */
export const STUDY_COMPARE_MAX = 6;

export function isStudyCompareFill(v: string): v is StudyCompareFill {
  return v === "model" || v === "mid";
}

/** One column of the comparison: a picked study's judged part or reported window, or the whole span. */
export interface StudyCompareColumn {
  key: string;
  from: string;
  through: string;
  /** The studies judged on exactly this span. */
  judged: string[];
  /** The studies that replayed and reported this span without judging it. */
  reported: string[];
  /** The picked observations with a reading in this column, a replay's by its own study. */
  observed: string[];
  whole: boolean;
}

/** One bar's word in a cell, and its reason when it could not judge. */
export interface StudyCompareBar {
  verdict: string | null;
  why: string | null;
}

/**
 * One arm's cell in one column. `verdict`: the recorded part, copied from the result. `reading`: the
 * study's rule over a window it was not judged on, bars only. `empty`: words saying why there is none.
 */
export interface StudyCompareCell {
  column: string;
  kind: "verdict" | "reading" | "empty";
  /** An empty cell's reason. */
  words: string | null;
  /** A verdict cell's recorded word for the part; null on any other. */
  verdict: string | null;
  n: number | null;
  capitalT: number | null;
  deltaT: number | null;
  bars: Record<string, StudyCompareBar>;
  /** Mean net per trade in whole-position dollars on the fill read; null on an empty cell. */
  meanNet: number | null;
  rows: number | null;
  first: string | null;
  last: string | null;
  /** On a reading only: the observation whose replay this reading is, in a replayed arm's
   *  "not replayed here" cell. Its own reading bars, never the replayed study's verdict. */
  via: string | null;
}

export interface StudyCompareArm {
  arm: string;
  /** The arm's recorded verdict and its one-line reason, from the study's result. */
  verdict: string | null;
  why: string | null;
  /** The arm the study's other arms are paired against and the chart shows by default (`hold`, else its first). */
  baseline: boolean;
  /** The bars the last part its verdict read failed, from the record. */
  failed: string[];
  cells: StudyCompareCell[];
}

export interface StudyCompareWindow {
  key: string;
  from: string;
  through: string;
  judged: boolean;
}

/** An observation's declaration as its result echoes it: each own arm's replayed `{study, arm}`
 *  (none for a new structure), and its words on sessions already read. */
export interface StudyCompareObservation {
  replays: Record<string, StudyCompareArmRef>;
  alreadyRead: string | null;
}

/** One picked study: the register's words, and its cells when it can be compared. */
export interface StudyCompareStudy {
  study: string;
  id: number | null;
  title: string | null;
  hypothesis: string | null;
  status: string | null;
  outcome: string | null;
  provisional: boolean;
  holdoutSeen: boolean;
  stale: boolean;
  comparable: boolean;
  /** Why it cannot be compared, in words. */
  why: string | null;
  verdictFill: string | null;
  fills: string[];
  windows: StudyCompareWindow[];
  arms: StudyCompareArm[];
  /** Set when the figures under the table stop before this date (a seen holdout's first split). */
  cutBefore: string | null;
  /** Set on an observation: a study declared and run, never judged. Every figure of it is a reading. */
  observation: StudyCompareObservation | null;
}

export interface StudyCompareDefinition {
  term: string;
  text: string;
}

/** A fact counted from the record and the table, with the rule it was counted by. `count` and `of`
 *  are null when there is nothing to count (no recorded verdict among the picks); `words` says so. */
export interface StudyCompareFact {
  key: string;
  count: number | null;
  of: number | null;
  words: string;
  rule: string;
}

export interface StudyCompareArmRef {
  study: string;
  arm: string;
}

/** One arm's running net, one point per trade: `[date, cents]`. Words in place of points when withheld. */
export interface StudyCompareCurve extends StudyCompareArmRef {
  points: [string, number][];
  judged: { from: string; through: string }[];
  words: string | null;
}

/** One column of a pair: sessions both traded, the mean difference and its t, or words. */
export interface StudyComparePairCell {
  column: string;
  sessions: number | null;
  meanDiff: number | null;
  t: number | null;
  words: string | null;
}

/** A derived pair: `a` less `b`, within one study (against its baseline) or the same arm across two. */
export interface StudyComparePair {
  kind: "within" | "across";
  a: StudyCompareArmRef;
  b: StudyCompareArmRef;
  cells: StudyComparePairCell[];
}

export interface StudyCompareGroup {
  band: string;
  n: number;
  meanNet: number | null;
  words: string | null;
}

export interface StudyCompareBandArm extends StudyCompareArmRef {
  groups: StudyCompareGroup[];
  words: string | null;
}

/** MEIC's VIX bands on the prior session's close; `top` null is unbounded. */
export interface StudyCompareBands {
  bands: { name: string; top: number | null }[];
  words: string | null;
  arms: StudyCompareBandArm[];
}

export interface StudyCompareSide {
  n: number;
  meanNet: number | null;
}

export interface StudyCompareFilterArm {
  arm: string;
  kept: StudyCompareSide;
  setAside: StudyCompareSide;
  noPrior: number;
  diff: number | null;
  t: number | null;
}

/** A picked child's declared filter splitting its picked parent's trades. */
export interface StudyCompareFilter {
  child: string;
  parent: string;
  words: string;
  note: string | null;
  arms: StudyCompareFilterArm[];
}

export interface StudyCompareYearCell {
  year: number;
  n: number | null;
  meanNet: number | null;
  words: string | null;
}

export interface StudyCompareYears {
  years: number[];
  arms: (StudyCompareArmRef & { cells: StudyCompareYearCell[]; words: string | null })[];
}

/** One arm over its own span: the tail figures are the record's or a reading's, as `source` says. */
export interface StudyCompareWhole extends StudyCompareArmRef {
  trades: number | null;
  from: string | null;
  through: string | null;
  perYear: number | null;
  yearNet: number | null;
  drawdownP99Year: number | null;
  worst: number | null;
  source: "record" | "reading" | null;
  words: string | null;
}

/** The readings under the table. Never a verdict. */
export interface StudyCompareDetail {
  cumulative: StudyCompareCurve[];
  pairs: StudyComparePair[];
  bands: StudyCompareBands;
  filters: StudyCompareFilter[];
  years: StudyCompareYears;
  whole: StudyCompareWhole[];
}

/** The comparison of the picks, or with none picked every study and whether it can be compared. */
export interface StudyCompare {
  fill: StudyCompareFill;
  columns: StudyCompareColumn[];
  studies: StudyCompareStudy[];
  definitions: StudyCompareDefinition[];
  facts: StudyCompareFact[];
  /** Null on the list form. */
  detail: StudyCompareDetail | null;
  /** The list form while the results gate is closed: names and register words only. */
  withheld: boolean;
}

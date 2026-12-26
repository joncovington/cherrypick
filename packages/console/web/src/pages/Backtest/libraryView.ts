import type {
  AutomationReadiness,
  BuilderAutomation,
  BuilderRuns,
  BuilderSchema,
  Grids,
  GroupsEditView,
  IdeaSearches,
  LibraryBoard,
  LibraryResult,
  LibraryRow,
  ResearchTask,
  VariantBatches,
} from "@console/shared";
import { changeLine, stoppedByPreflight } from "../Builder/BuilderRunCard";
import { ordinal } from "../../lib/format";
import { entrySegs, list, obj } from "../Builder/specWords";
import { runParam } from "../../lib/runRef";

/**
 * The library tab's reading of `backtest library results` (#1733), pure: each setting's facts read
 * from its automation (the structure, the days to expiry, the entry's kind, its filters, its exits),
 * the tabs, the filters and the sort. An idea shows when any of its settings matches every filter set,
 * and then shows the settings that match. Nothing here recomputes a figure: the net, the rank and the
 * random-entry answer are the backtest package's.
 */

type Obj = Record<string, unknown>;

/** A leg's side and direction in either spelling the module reads (`arms.py`). */
function leg(l: Obj): { right: "put" | "call" | null; sold: boolean; far: boolean } {
  const side = l["side"];
  const right = side === "put" || l["right"] === "P" ? "put" : side === "call" || l["right"] === "C" ? "call" : null;
  const sold = l["action"] === "STO" || (typeof side === "number" && side < 0);
  return { right, sold, far: l["expiry"] === "far" };
}

/** The structure in a few words, read from the legs alone; "N legs" where it is none of the named ones. */
export function structureOf(automation: Obj | null): string {
  if (automation === null) return "—";
  const legs = list(automation["legs"]).map((l) => leg(obj(l)));
  const puts = legs.filter((l) => l.right === "put");
  const calls = legs.filter((l) => l.right === "call");
  const sold = legs.filter((l) => l.sold).length;
  if (legs.some((l) => l.far)) {
    if (puts.length > 0 && calls.length > 0) return "double calendar";
    return legs.length === 2 ? "calendar" : `${legs.length}-leg calendar`;
  }
  if (legs.length === 1) return `${legs[0]!.sold ? "short" : "long"} ${legs[0]!.right ?? "option"}`;
  if (legs.length === 2 && (puts.length === 2 || calls.length === 2) && sold === 1) return `${puts.length === 2 ? "put" : "call"} spread`;
  if (legs.length === 2 && puts.length === 1 && calls.length === 1)
    return sold === 2 ? "short strangle" : sold === 0 ? "long strangle" : "risk reversal";
  if (legs.length === 4 && puts.length === 2 && calls.length === 2 && sold === 2) return "iron condor";
  if (legs.length === 3 && (puts.length === 3 || calls.length === 3)) return "butterfly";
  return `${legs.length} legs`;
}

/** The kinds of entry the filter offers, from the entry rule. */
export const SIGNAL_KINDS = ["crosses", "range", "gap", "candle pattern", "opening range", "another signal", "enters at a time"] as const;
export type SignalKind = (typeof SIGNAL_KINDS)[number];

export function signalKindOf(automation: Obj | null): SignalKind | null {
  if (automation === null) return null;
  const entry = obj(automation["entry"]);
  if (entry["kind"] === "time") return "enters at a time";
  if (entry["kind"] === "orb") return "opening range";
  const trigger = obj(entry["trigger"]);
  if (!("signal" in trigger)) return "enters at a time";
  const kind = obj(trigger["signal"])["kind"];
  if (kind === "cross") return "crosses";
  if (kind === "range") return "range";
  if (kind === "gap" || kind === "gap_fill") return "gap";
  if (kind === "candle") return "candle pattern";
  if (kind === "opening_range") return "opening range";
  return "another signal";
}

/** How many `only_when` filters the entry waits on. */
export function filterCountOf(automation: Obj | null): number {
  const signal = obj(obj(obj(obj(automation)["entry"])["trigger"])["signal"]);
  return list(signal["only_when"]).length;
}

/** The exit keys that close a trade before expiry on its P&L or a signal: a stop or a target. */
const STOPS_AND_TARGETS = [
  "profit_target_pct",
  "stop_credit_multiple",
  "stop_debit_pct",
  "profit_debit_pct",
  "stop_dollars",
  "profit_dollars",
  "trailing_stop",
  "touch",
  "signal",
];

export function hasStopOrTarget(automation: Obj | null): boolean {
  const exit = obj(obj(automation)["exit"]);
  return STOPS_AND_TARGETS.some((k) => k in exit);
}

/** The days to expiry the expiry rule reaches: [fewest, most], null where it does not say. */
export function daysOf(automation: Obj | null): [number, number] | null {
  const rule = obj(obj(automation)["expiry"]);
  const days = rule["days"];
  if (typeof days === "number") return rule["kind"] === "at_least" ? [days, Infinity] : [days, days];
  const lo = rule["min"];
  const hi = rule["max"];
  return typeof lo === "number" && typeof hi === "number" ? [lo, hi] : null;
}

export const RANDOM_ANSWERS = ["yes", "no", "too few", "not run", "fixed time"] as const;
export type RandomAnswer = (typeof RANDOM_ANSWERS)[number];

/** A setting's random-entry answer: the placebo's, "not run" for a signal entry's setting it did not
 *  replay, and "fixed time" where the entry waits on no signal (a fixed time is its own placebo). */
export function randomOf(r: LibraryResult, row: LibraryRow): RandomAnswer {
  if (row.placebo !== null) return row.placebo.answer;
  return r.signal === false ? "fixed time" : "not run";
}

/** The answer of the control that enters at random times inside the signal's filters; null where the
 *  setting's signal keeps no filters, so there is no such control to read. */
export function insideOf(row: LibraryRow): RandomAnswer | null {
  return row.placebo_filtered?.answer ?? null;
}

// ---------------------------------------------------------------------------------- tabs
export type LibraryTab = "worth" | "declared" | "out";

/** Whether an idea is on a tab. Worth a look: a setting passed that is not declared yet; declared: a
 *  setting is; screened out: none passed. An idea with a declared setting and another still to look at
 *  is on both of the first two. */
export function onTab(r: LibraryResult, tab: LibraryTab): boolean {
  if (tab === "declared") return r.declared.length > 0;
  if (tab === "out") return !r.rows.some((row) => row.passes);
  return r.rows.some((row) => row.passes && !r.declared.includes(row.id));
}

export function tabCounts(results: LibraryResult[]): Record<LibraryTab, number> {
  const count = (tab: LibraryTab) => results.filter((r) => onTab(r, tab)).length;
  return { worth: count("worth"), declared: count("declared"), out: count("out") };
}

// ---------------------------------------------------------------------------------- filters
export interface LibraryFilters {
  symbol: string | null;
  daysMin: number | null;
  daysMax: number | null;
  structure: string | null;
  signal: SignalKind | null;
  tradesMin: number | null;
  exits: "stop or target" | "held to expiry" | null;
  filters: "none" | "1" | "2 or more" | null;
  random: RandomAnswer | null;
}

export const NO_FILTERS: LibraryFilters = {
  symbol: null,
  daysMin: null,
  daysMax: null,
  structure: null,
  signal: null,
  tradesMin: null,
  exits: null,
  filters: null,
  random: null,
};

export type LibrarySort = "rank" | "net" | "trades" | "newest";

/** Whether one setting's automation meets the filters that read one. */
function automationMatches(a: Obj, f: LibraryFilters): boolean {
  const d = daysOf(a);
  const n = filterCountOf(a);
  if ((f.daysMin !== null || f.daysMax !== null) && d === null) return false;
  if (f.daysMin !== null && d !== null && d[1] < f.daysMin) return false;
  if (f.daysMax !== null && d !== null && d[0] > f.daysMax) return false;
  if (f.structure !== null && structureOf(a) !== f.structure) return false;
  if (f.signal !== null && signalKindOf(a) !== f.signal) return false;
  if (f.exits !== null && hasStopOrTarget(a) !== (f.exits === "stop or target")) return false;
  if (f.filters === "none" && n !== 0) return false;
  if (f.filters === "1" && n !== 1) return false;
  if (f.filters === "2 or more" && n < 2) return false;
  return true;
}

/** The filters that read a setting's automation. */
const AUTOMATION_FILTERS = ["daysMin", "daysMax", "structure", "signal", "exits", "filters"] as const;

/** Whether one setting meets every filter set. A setting whose automation could not be read meets only
 *  the filters that read no automation (symbol, trades, the random-entry answer). */
export function rowMatches(r: LibraryResult, row: LibraryRow, f: LibraryFilters): boolean {
  if (f.symbol !== null && r.symbol !== f.symbol) return false;
  if (f.tradesMin !== null && row.trades < f.tradesMin) return false;
  if (f.random !== null && randomOf(r, row) !== f.random) return false;
  if (row.automation === null) return AUTOMATION_FILTERS.every((k) => f[k] === null);
  return automationMatches(row.automation, f);
}

export function filtersSet(f: LibraryFilters): number {
  return Object.values(f).filter((v) => v !== null).length;
}

export interface ShownIdea {
  result: LibraryResult;
  /** The settings that match, the candidate as published first. */
  rows: LibraryRow[];
}

const rankOf = (row: LibraryRow): number => row.rank.dsr ?? -Infinity;
const bestBy = (rows: LibraryRow[], by: (row: LibraryRow) => number): number => Math.max(...rows.map(by));

/** The ideas on one tab that match the filters, each with its matching settings, sorted. */
export function shownIdeas(results: LibraryResult[], tab: LibraryTab, f: LibraryFilters, sort: LibrarySort): ShownIdea[] {
  const shown = results
    .filter((r) => onTab(r, tab))
    .map((r) => ({ result: r, rows: r.rows.filter((row) => rowMatches(r, row, f)) }))
    .filter((idea) => idea.rows.length > 0)
    .map((idea) => ({
      ...idea,
      rows: [...idea.rows].sort((a, b) => (a.id === "base" ? -1 : b.id === "base" ? 1 : rankOf(b) - rankOf(a))),
    }));
  const key: Record<LibrarySort, (i: ShownIdea) => number | string> = {
    rank: (i) => bestBy(i.rows, rankOf),
    net: (i) => bestBy(i.rows, (row) => row.net),
    trades: (i) => bestBy(i.rows, (row) => row.trades),
    newest: (i) => i.result.generated_at ?? "",
  };
  return shown.sort((a, b) => {
    const x = key[sort](a);
    const y = key[sort](b);
    return x === y ? a.result.name.localeCompare(b.result.name) : x < y ? 1 : -1;
  });
}

/** Each ranked point's place, "2nd of 61 ranked", by result and point. */
export function places(ranking: { result: string; point: string }[]): Map<string, string> {
  return new Map(ranking.map((p, i) => [`${p.result} ${p.point}`, `${ordinal(i + 1)} of ${ranking.length} ranked`]));
}

// ---------------------------------------------------------------------------------- words
/** A setting's label: the candidate as published, or for an adapted copy its change, or the setting. */
export const settingLabel = (row: LibraryRow, candidate?: LibraryResult["candidate"]): string =>
  row.id === "base" ? (candidate?.adapted?.words ?? "as published") : row.words;

/** "adapted from c4: monthly expiries only"; empty for a scout candidate. */
export function adaptedWords(candidate: LibraryResult["candidate"]): string {
  const a = candidate.adapted;
  return a ? `adapted from ${a.from}: ${a.words.replace(/^adapted: /, "")}` : "";
}

/** "7 days", "21–35 days", "30+ days"; empty where the expiry rule does not say. */
export function daysWords(a: Obj | null): string {
  const d = daysOf(a);
  if (d === null) return "";
  if (d[1] === Infinity) return `${d[0]}+ days`;
  return d[0] === d[1] ? `${d[0]} days` : `${d[0]}–${d[1]} days`;
}

/** "put spread · 7 days". */
export function shapeWords(a: Obj | null): string {
  const days = daysWords(a);
  return days === "" ? structureOf(a) : `${structureOf(a)} · ${days}`;
}

/** The entry in the Builder's own sentence, without its leading verb: the column already says it is the entry. */
export function entryWords(schema: BuilderSchema | null, a: Obj | null): string {
  if (a === null) return "—";
  const words = schema?.words;
  if (schema === null || words === undefined) return "—";
  const text = entrySegs(words, schema, obj(a["entry"]))
    .map((s) => s.t)
    .join("");
  return text.replace(/^Enters? /, "");
}

export function firstSentence(text: string): string {
  const m = /^(.+?[.!?])(\s|$)/.exec(text);
  return m ? m[1]! : text;
}

export function sourcesLabel(r: LibraryResult): string {
  const n = (r.candidate.sources ?? []).length;
  return n === 0 ? "no sources" : n === 1 ? "1 source" : `${n} sources`;
}

/** A save name the module accepts, at most 48 letters: the candidate's name, cut short where it must
 *  be, and the setting's id whole for a setting, so two settings of one idea never share a name. */
export function saveName(r: LibraryResult, row: LibraryRow): string {
  const change = r.candidate.adapted ? `-${r.candidate.adapted.change}` : "";
  const suffix = `${change}${row.id === "base" ? "" : `-${row.id.replace(/=/g, "-")}`}`;
  const base = r.candidate.name.replace(/[^A-Za-z0-9_.:-]/g, "-").replace(/^[^A-Za-z0-9]+/, "") || "library";
  return `${base.slice(0, Math.max(1, 48 - suffix.length))}${suffix}`.slice(0, 48);
}

/** A source's address, only where it is a web page: anything else is never made a link. */
export function safeUrl(url: string): string | null {
  try {
    const u = new URL(url);
    return u.protocol === "https:" || u.protocol === "http:" ? url : null;
  } catch {
    return null;
  }
}

// ---------------------------------------------------------------------------------- selection
/** A setting's key among the ticked ones. */
export const pickKey = (r: LibraryResult, row: LibraryRow): string => `${r.name} ${row.id}`;

/** The ticked settings still in the library: how many, named by idea, and the Compare › settings link. */
export function selectionOf(board: LibraryBoard, picked: Set<string>): { count: number; named: string; href: string } {
  const picks = board.results.flatMap((r) => r.rows.filter((row) => picked.has(pickKey(r, row))).map((row) => ({ r, row })));
  const named = board.results
    .map((r) => [r.candidate.title, picks.filter((p) => p.r === r).map((p) => settingLabel(p.row, r.candidate))] as const)
    .filter(([, labels]) => labels.length > 0)
    .map(([title, labels]) => `${title}: ${labels.join(", ")}`)
    .join("; ");
  const href = `/compare/settings?${picks.map((p) => `r=${encodeURIComponent(runParam({ kind: "library", result: p.r.name, point: p.row.id }))}`).join("&")}`;
  return { count: picks.length, named, href };
}

// ---------------------------------------------------------------------------------- hand-built
/**
 * The Hand-built tab (#1774): every saved automation that is not retired, each with its last run and
 * where its testing stands. One a register row names says its item under "from". Nothing here is a figure: a run is its kind, its status and its time, read
 * from the research queue's rows and the readiness read, so a licensed run counts by its status alone.
 */

/** The tab's id, in the address too. */
export const HAND_BUILT = "hand-built";
/** The tab of candidates our data did not cover. */
export const UNCOVERED = "uncovered";
export type ShownTab = LibraryTab | typeof HAND_BUILT | typeof UNCOVERED;
const SHOWN_TABS: readonly ShownTab[] = ["worth", "declared", "out", HAND_BUILT, UNCOVERED];

/** The tab the address names; the first tab where it names none we have. */
export function tabOf(params: URLSearchParams): ShownTab {
  const asked = params.get("tab");
  return SHOWN_TABS.find((t) => t === asked) ?? "worth";
}

/** The address on another tab: every other parameter kept, the open automation dropped. */
export function withTab(params: URLSearchParams, tab: ShownTab): URLSearchParams {
  const next = new URLSearchParams(params);
  next.delete("automation");
  if (tab === "worth") next.delete("tab");
  else next.set("tab", tab);
  return next;
}

/** The address with one hand-built automation open, or none. */
export function withAutomation(params: URLSearchParams, name: string | null): URLSearchParams {
  const next = new URLSearchParams(params);
  if (name === null) next.delete("automation");
  else next.set("automation", name);
  return next;
}

/** The hand-built automation the address opens: one on the tab, by its exact name, or none. */
export function openOf(params: URLSearchParams, names: string[]): string | null {
  const asked = params.get("automation");
  return tabOf(params) === HAND_BUILT && asked !== null && names.includes(asked) ? asked : null;
}

/** A saved automation's rule as its blocks hold it, for the structure and entry words. */
export function ruleOf(a: BuilderAutomation): Obj {
  return Object.assign({ symbol: a.symbol }, ...a.blocks.map((b) => b.keys)) as Obj;
}

/** The queue's study of each kind of test, and the word the tab uses for it. */
const RUN_KINDS: Record<string, string> = { builder: "explore", ideas: "ideas", grid: "settings", variants: "variants" };

/** The ten digits that end a run's name: when it was queued, and the order the tab sorts on. */
const stampOf = (name: string): string => /(\d{10})(-ask)?$/.exec(name)?.[1] ?? "";

export interface HandRun {
  kind: string;
  status: string;
  stamp: string;
}

export type HandState = "testing" | "failed" | "reference" | "run" | "none" | "unread";

export interface HandBuilt {
  name: string;
  symbol: string;
  /** "builder", or the register item that names it and its verdict. */
  from: string;
  /** The automation as the Builder read gave it, for its panel. */
  saved: BuilderAutomation;
  /** Its rule, for the structure and entry words. */
  automation: Obj;
  last: HandRun | null;
  state: HandState;
  /** Failed runs nothing has retried, dismissed or resolved. */
  failed: number;
  /** Its runs have been read: without them no last run is not "none yet". */
  read: boolean;
}

const LIVE = new Set(["queued", "running"]);
/** A run that ended without finishing and that nothing has retried, dismissed or resolved. */
const unresolved = (t: ResearchTask): boolean =>
  (t.status === "failed" || t.status === "stopped") && (t.failure == null || t.failure.state === "open");
/** A queue row's run: its step without the suffix of a batch's model call, so a batch's two rows are one. */
const runOf = (step: string): string => step.replace(/-ask$/, "");

/** The retired automations' names, from the groups read. */
export function retiredNames(groups: Pick<GroupsEditView, "groups" | "ungrouped"> | undefined): Set<string> {
  const members = [...(groups?.groups ?? []).flatMap((g) => g.members), ...(groups?.ungrouped ?? [])];
  return new Set(members.filter((m) => m.state === "retired").map((m) => m.name));
}

/** The saved automations that are not retired, newest run first. `tasks` are the research
 *  queue's rows (it keeps the newest only), `readiness` says whether a finished run exists. Until both
 *  are `read`, one with no run found is not called unrun. */
export function handBuilt(
  automations: BuilderAutomation[],
  retired: Set<string>,
  tasks: ResearchTask[],
  readiness: Record<string, AutomationReadiness> | undefined,
  read = true,
): HandBuilt[] {
  const mine = automations.filter((a) => !retired.has(a.name));
  const names = new Set(mine.map((a) => a.name));
  const byName = new Map<string, ResearchTask[]>();
  for (const t of tasks) {
    if (!(t.study in RUN_KINDS)) continue;
    const m = /^(.+)-\d{10}(-ask)?$/.exec(t.step);
    if (m === null || !names.has(m[1]!)) continue;
    byName.set(m[1]!, [...(byName.get(m[1]!) ?? []), t]);
  }
  const rows = mine.map((a): HandBuilt => {
    const own = byName.get(a.name) ?? [];
    const failedRuns = new Set(own.filter(unresolved).map((t) => `${t.study} ${runOf(t.step)}`));
    // A batch's replay waits behind its model call for good once that call has failed: not a test going.
    const live = own.filter((t) => LIVE.has(t.status) && !failedRuns.has(`${t.study} ${runOf(t.step)}`));
    const runs: HandRun[] = own
      .filter((t) => t.status !== "cancelled" && (!LIVE.has(t.status) || live.includes(t)))
      .map((t) => ({ kind: RUN_KINDS[t.study]!, status: t.status, stamp: stampOf(t.step) }));
    // A finished explore run the queue may no longer hold. A licensed one withheld has no name to
    // read a time from, and still counts by its status.
    const kept = readiness?.[a.name]?.run;
    if (kept !== undefined && (kept.run !== null || kept.state === "withheld")) {
      runs.push({ kind: "explore", status: "done", stamp: kept.run === null ? "" : stampOf(kept.run) });
    }
    // Newest first; at one stamp a queue row (it comes first) says more than the finished run it became.
    const last = runs.reduce<HandRun | null>((best, r) => (best === null || r.stamp > best.stamp ? r : best), null);
    const failed = failedRuns.size;
    const state: HandState =
      live.length > 0
        ? "testing"
        : failed > 0
          ? "failed"
          : a.reference !== null
            ? "reference"
            : runs.some((r) => r.status === "done")
              ? "run"
              : read
                ? "none"
                : "unread";
    const from = a.register === null ? "builder" : `item ${a.register.item}: ${a.register.verdict.replace(/_/g, " ")}`;
    return { name: a.name, symbol: a.symbol, from, saved: a, automation: ruleOf(a), last, state, failed, read };
  });
  return rows.sort((x, y) => {
    const a = x.last?.stamp ?? "";
    const b = y.last?.stamp ?? "";
    return a === b ? x.name.localeCompare(y.name) : a < b ? 1 : -1;
  });
}

/** "explore · running"; "none yet" for an automation never run, "not read" where nobody can say. */
export function lastRunWords({ last, read }: Pick<HandBuilt, "last" | "read">): string {
  if (last === null) return read ? "none yet" : "not read";
  return `${last.kind} · ${last.status}`;
}

export function stateWords(h: HandBuilt): string {
  if (h.state === "testing") return "testing";
  if (h.state === "failed") return `${h.failed} failed ${h.failed === 1 ? "run" : "runs"}`;
  if (h.state === "reference") return "reference pinned";
  if (h.state === "unread") return "not read";
  return h.state === "run" ? "run, no reference" : "not run";
}

/** The failed runs across the tab that nothing has answered yet. */
export function failedRuns(rows: HandBuilt[]): number {
  return rows.reduce((n, r) => n + r.failed, 0);
}

// ---------------------------------------------------------------------------------- the panel's runs
export interface PanelRun {
  key: string;
  stamp: string;
  kind: "explore run" | "find ideas" | "try settings" | "suggest variants";
  /** What an explore run changed from the one before; null for another kind or an unfinished run. */
  change: string | null;
  sizing: "one contract" | "as saved" | null;
  status: string;
  note: string | null;
  /** A finished explore run's own figures; null on every other row. */
  trades: number | null;
  net: number | null;
  /** The finished explore run this row opens, or null. */
  run: string | null;
  /** The finished idea search, settings grid or variant batch this row opens, or null. */
  result: string | null;
  /** A failed explore run the pre-flight stopped: Run anyway is offered. */
  preflight: boolean;
}

/** Failed rows listed per kind, as each kind's own list showed. */
const FAILED_SHOWN = 3;

interface AnyTask {
  id: number | null;
  status: string;
  note: string | null;
  /** A variant batch's part: its model call, or the replay that waits behind it. */
  part?: "ask" | "replay";
}

/** A kind's unfinished and failed queue rows, one row a run. A finished row makes none: its result does,
 *  where the server sent one, so a licensed result withheld has no row here. A run whose result arrived
 *  has none either: it was retried and finished. */
function taskRows(kind: PanelRun["kind"], tasks: Array<AnyTask & { name: string }>, finished: string[] = []): PanelRun[] {
  const row = (t: AnyTask & { name: string }): PanelRun => ({
    key: `${kind} ${t.name} ${String(t.id ?? "")}`,
    stamp: stampOf(t.name),
    kind,
    change: null,
    sizing: null,
    status: t.status,
    note: t.note,
    trades: null,
    net: null,
    run: null,
    result: null,
    preflight: kind === "explore run" && t.status === "failed" && stoppedByPreflight(t.note),
  });
  const ended = (t: AnyTask) => t.status === "failed" || t.status === "stopped";
  // A batch's replay stays queued behind a model call that failed: the failure is what happened.
  const askFailed = new Set(tasks.filter((t) => t.part === "ask" && ended(t)).map((t) => t.name));
  const live = tasks.filter((t) => LIVE.has(t.status) && !askFailed.has(t.name));
  const liveNames = new Set(live.map((t) => t.name));
  const failed = tasks.filter((t) => ended(t) && !liveNames.has(t.name) && !finished.includes(t.name));
  const seen = new Set<string>();
  const once = (t: { name: string }) => !seen.has(t.name) && seen.add(t.name) !== undefined;
  return [...live.filter(once), ...failed.filter(once).slice(0, FAILED_SHOWN)].map(row);
}

function doneRow(kind: PanelRun["kind"], name: string): PanelRun {
  return {
    key: `${kind} ${name}`,
    stamp: stampOf(name),
    kind,
    change: null,
    sizing: null,
    status: "done",
    note: null,
    trades: null,
    net: null,
    run: null,
    result: kind === "explore run" ? null : name,
    preflight: false,
  };
}

/** The result of one kind the panel draws: the one a row opened while the list still holds it, else the
 *  newest. */
export function shownResult(all: Array<{ name: string }>, picked: string[]): string | null {
  const opened = all.find((x) => picked.includes(x.name));
  if (opened !== undefined) return opened.name;
  return all.reduce<string | null>((best, x) => (best === null || stampOf(x.name) > stampOf(best) ? x.name : best), null);
}

/** The picks once a row opens `result`: one a kind, so an earlier pick of its kind gives way. */
export function withPicked(picked: string[], kinds: Array<Array<{ name: string }> | undefined>, result: string): string[] {
  const kind = kinds.find((all) => all?.some((x) => x.name === result)) ?? [];
  return [...picked.filter((p) => !kind.some((x) => x.name === p)), result];
}

/** One automation's explore runs, idea searches, settings grids and variant batches as one list, newest
 *  first, from the four list reads as the server sent them. */
export function panelRuns(
  runs: BuilderRuns | undefined,
  ideas: IdeaSearches | undefined,
  grids: Grids | undefined,
  variants: VariantBatches | undefined,
): PanelRun[] {
  const finished = (runs?.runs ?? []).map((r, i, all): PanelRun => ({
    ...doneRow("explore run", r.run),
    change: changeLine(r.changes, i < all.length - 1),
    sizing: r.sizing === "one_contract" ? "one contract" : "as saved",
    trades: Object.values(r.summary)[0]?.trades ?? null,
    net: r.net,
    run: r.run,
  }));
  const rows = [
    ...taskRows(
      "explore run",
      (runs?.tasks ?? []).map((t) => ({ ...t, name: t.run })),
      runs?.runs.map((r) => r.run),
    ),
    ...finished,
    ...taskRows(
      "find ideas",
      (ideas?.tasks ?? []).map((t) => ({ ...t, name: t.search })),
      ideas?.searches.map((s) => s.name),
    ),
    ...(ideas?.searches ?? []).map((s) => doneRow("find ideas", s.name)),
    ...taskRows(
      "try settings",
      (grids?.tasks ?? []).map((t) => ({ ...t, name: t.grid })),
      grids?.grids.map((g) => g.name),
    ),
    ...(grids?.grids ?? []).map((g) => doneRow("try settings", g.name)),
    ...taskRows(
      "suggest variants",
      (variants?.tasks ?? []).map((t) => ({ ...t, name: t.batch })),
      variants?.batches.map((b) => b.name),
    ),
    ...(variants?.batches ?? []).map((b) => doneRow("suggest variants", b.name)),
  ];
  return rows.sort((a, b) => (a.stamp === b.stamp ? a.key.localeCompare(b.key) : a.stamp < b.stamp ? 1 : -1));
}

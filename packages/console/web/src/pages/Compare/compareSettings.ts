import { LIBRARY_POINT, LIBRARY_RESULT, type BuilderSchema, type BuilderWords } from "@console/shared";
import type { Seg } from "../Builder/sentence";
import { entrySegs, exitEntries, expirySegs, gateSegs, joined, legSegs, limitEntries, list, obj, sizeSegs } from "../Builder/specWords";

/**
 * Compare › settings (#1733): the runs the address names, and their settings row by row in the
 * Builder's own words. Pure: the tab reads each run's automation and hands it here.
 */

type Obj = Record<string, unknown>;

/** One run set side by side: a library setting, a saved automation, or one of its Builder runs. */
export type RunRef =
  { kind: "library"; result: string; point: string } | { kind: "automation"; name: string } | { kind: "run"; name: string; run: string };

/** The most runs set side by side, A to F. */
export const MAX_RUNS = 6;

/** An automation's name, as the orchestrator's editor accepts one (the server's `ARM_NAME`). */
const NAME = /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$/;
const BUILDER_RUN = /^builder-(.+)-\d{10}$/;

/** A run as the address carries it: `library:<result>:<point>`, `automation:<name>`, `run:<run>`. */
export function runParam(r: RunRef): string {
  if (r.kind === "library") return `library:${r.result}:${r.point}`;
  return r.kind === "automation" ? `automation:${r.name}` : `run:${r.run}`;
}

function parseRun(v: string): RunRef | null {
  const i = v.indexOf(":");
  const kind = v.slice(0, i);
  const rest = v.slice(i + 1);
  if (kind === "library") {
    const j = rest.indexOf(":");
    const result = rest.slice(0, j);
    const point = rest.slice(j + 1);
    return j > 0 && LIBRARY_RESULT.test(result) && LIBRARY_POINT.test(point) ? { kind, result, point } : null;
  }
  if (kind === "automation") return NAME.test(rest) ? { kind, name: rest } : null;
  if (kind === "run") {
    const name = BUILDER_RUN.exec(rest)?.[1];
    return name !== undefined && NAME.test(name) ? { kind, name, run: rest } : null;
  }
  return null;
}

/** The runs named, each checked by shape; a malformed one or a repeat is dropped, and at most `MAX_RUNS`. */
export function parseRuns(values: string[]): RunRef[] {
  const out: RunRef[] = [];
  const seen = new Set<string>();
  for (const v of values) {
    const r = parseRun(v);
    if (r === null || seen.has(runParam(r))) continue;
    seen.add(runParam(r));
    out.push(r);
    if (out.length === MAX_RUNS) break;
  }
  return out;
}

// ------------------------------------------------------------------------------------------ rows
export type SettingSection = "TRADE" | "ENTRY" | "FILTERS" | "EXITS" | "SIZE";

export interface SettingRow {
  section: SettingSection;
  key: string;
  label: string;
  /** Each run's value as the page shows it; "—" where its settings could not be read. */
  values: string[];
  /** Whether each run's value differs from the first run's. The first never does, nor an unread run. */
  differs: boolean[];
}

const UNREAD = "—";
const NONE = "none";
/** A line as a cell reads it: its first letter lowered to run on, unless it starts a name ("RSI"). */
function text(segs: Seg[]): string {
  const s = segs
    .map((x) => x.t)
    .join("")
    .trim();
  return /^[A-Z][a-z]/.test(s) ? s.charAt(0).toLowerCase() + s.slice(1) : s;
}

/** Each leg's line, without the structure's lead: the symbol has its own row. */
function legsWords(W: BuilderWords, spec: Obj): string {
  const legs = list(spec["legs"]).map(obj);
  const byName = Object.fromEntries(legs.map((l) => [String(l["name"] ?? ""), l]));
  return text(
    joined(
      legs.map((l) => legSegs(W, l, byName)),
      "; ",
    ),
  );
}

const DAY_NAMES = ["Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays"];

/** The weekdays it enters: "every weekday", or the days by name ("Mondays and Fridays"). */
export function daysWords(weekdays: unknown): string {
  const days = [...new Set(list(weekdays).map(Number))].filter((d) => d >= 0 && d < 5).sort();
  if (weekdays === undefined || days.length === 0 || days.length === 5) return "every weekday";
  const names = days.map((d) => DAY_NAMES[d]!);
  return names.length === 1 ? names[0]! : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
}

/** Each run's gates, keyed by kind and its place among that kind's (`rsi:0`, `rsi:1`). */
function gatesByKind(W: BuilderWords, schema: BuilderSchema, spec: Obj): Map<string, string> {
  const count = new Map<string, number>();
  const out = new Map<string, string>();
  for (const g of list(spec["gates"]).map(obj)) {
    const kind = String(g["gate"] ?? "");
    const n = count.get(kind) ?? 0;
    count.set(kind, n + 1);
    out.set(`${kind}:${n}`, text(gateSegs(W, g, schema)));
  }
  return out;
}

/** The keys every run's map holds, in the order first met. */
function unionKeys(maps: Array<Map<string, string> | null>): string[] {
  return [...new Set(maps.flatMap((m) => (m === null ? [] : [...m.keys()])))];
}

/**
 * Every setting of every run as a row: trade (symbol, legs, expiry), entry (when, days, skipped
 * events), each filter by kind, each exit by kind, size and each limit. A setting one run leaves out
 * reads "none". Values are compared as worded, so the same rule however it is spelled reads the same.
 */
export function settingRows(W: BuilderWords, schema: BuilderSchema, specs: Array<Obj | null>): SettingRow[] {
  const rows: SettingRow[] = [];
  const add = (section: SettingSection, key: string, label: string, values: Array<string | null>) => {
    const shown = values.map((v) => v ?? UNREAD);
    const first = shown[0];
    rows.push({
      section,
      key,
      label,
      values: shown,
      differs: shown.map((v, i) => i > 0 && v !== UNREAD && first !== UNREAD && v !== first),
    });
  };
  const each = (f: (s: Obj) => string) => specs.map((s) => (s === null ? null : f(s)));

  add(
    "TRADE",
    "symbol",
    "Symbol",
    each((s) => String(s["symbol"] ?? NONE)),
  );
  add(
    "TRADE",
    "legs",
    "Legs",
    each((s) => legsWords(W, s) || NONE),
  );
  add(
    "TRADE",
    "expiry",
    "Expiry",
    each((s) => text(expirySegs(W, schema, obj(s["expiry"]))) || NONE),
  );
  add(
    "ENTRY",
    "when",
    "When",
    each((s) => text(entrySegs(W, schema, obj(s["entry"])))),
  );
  add(
    "ENTRY",
    "days",
    "Days",
    each((s) => daysWords(s["weekdays"])),
  );
  const skips = (s: Obj) => list(obj(s["skip_events"])["labels"]).map((l) => schema.event_about?.[String(l)]?.name ?? String(l));
  add(
    "ENTRY",
    "skips",
    "Skips",
    each((s) => skips(s).join(", ") || NONE),
  );

  const keyed = (section: SettingSection, prefix: string, maps: Array<Map<string, string> | null>, label: (k: string) => string) => {
    for (const k of unionKeys(maps))
      add(
        section,
        `${prefix}:${k}`,
        label(k),
        maps.map((m) => (m === null ? null : (m.get(k) ?? NONE))),
      );
  };
  const gates = specs.map((s) => (s === null ? null : gatesByKind(W, schema, s)));
  keyed("FILTERS", "gate", gates, (k) => {
    const [kind, n] = k.split(":");
    const name = W.gates[kind!]?.label ?? kind!;
    return n === "0" ? name : `${name} (${Number(n) + 1})`;
  });
  const exits = specs.map((s) => (s === null ? null : new Map(exitEntries(W, schema, obj(s["exit"])).map(([k, v]) => [k, text(v)]))));
  keyed("EXITS", "exit", exits, (k) => W.exits[k]?.label ?? k);

  add(
    "SIZE",
    "size",
    "Size",
    each((s) => text(sizeSegs(W, schema, obj(s["size"]))) || NONE),
  );
  const limits = specs.map((s) => (s === null ? null : new Map(limitEntries(W, obj(s["limits"])).map(([k, v]) => [k, text(v)]))));
  keyed("SIZE", "limit", limits, (k) => W.limits[k]?.label ?? k);
  return rows;
}

/** How many rows read the same in every run. */
export function sameCount(rows: SettingRow[]): number {
  return rows.filter((r) => !r.differs.some(Boolean)).length;
}

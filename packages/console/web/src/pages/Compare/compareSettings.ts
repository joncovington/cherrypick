import { ARM_NAME, ARM_SECTIONS, type ArmSettingRow, type ArmSettings, type BuilderSchema, type BuilderWords } from "@console/shared";
import type { Seg } from "../Builder/sentence";
import {
  entrySegs,
  eventNames,
  exitEntries,
  expirySegs,
  gateSegs,
  joined,
  legSegs,
  limitEntries,
  list,
  obj,
  sizeSegs,
} from "../Builder/specWords";

/**
 * Compare › settings (#1733): runs' settings row by row in the Builder's own words. Pure: the tab
 * reads each run's automation and hands it here.
 */

type Obj = Record<string, unknown>;

// ------------------------------------------------------------------------------------------ rows
export type SettingSection = ArmSettingRow["section"];

export interface SettingRow {
  section: SettingSection;
  key: string;
  label: string;
  /** Each run's value as the page shows it; "—" where its settings could not be read. */
  values: string[];
  /** Whether each run's value differs from the first readable run's. That run never does, nor an unread one. */
  differs: boolean[];
  /** A setting the module reads once for every arm: what runs, whatever an arm's own block says. */
  moduleWide: boolean;
}

const UNREAD = "—";
const NONE = "none";
/** What a module's arm reads on a setting its module has no such thing as, or another run on one of the arm's own. */
export const NOT_A_SETTING = "no such setting";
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

/** The weekdays it enters: "every weekday" (also when unset), the days by name ("Mondays and Fridays"), or "no day". */
export function weekdayWords(weekdays: unknown): string {
  if (weekdays === undefined || weekdays === null) return "every weekday";
  const days = [...new Set(list(weekdays).map(Number))].filter((d) => d >= 0 && d < 5).sort((a, b) => a - b);
  if (days.length === 0) return "no day";
  if (days.length === 5) return "every weekday";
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

/** One setting's line in a run, or a map of its lines by kind (filters, exits, limits). */
type Single = { section: SettingSection; key: string; field: string; label: string; read: (s: Obj) => string };
type ByKind = { section: SettingSection; prefix: string; label: (kind: string) => string; read: (s: Obj) => Map<string, string> };

/** The run the others are read against: the first whose settings could be read, or -1 when none could. */
export function baseOf(values: unknown[]): number {
  return values.findIndex((v) => v !== null && v !== UNREAD);
}

function rowOf(section: SettingSection, key: string, label: string, values: Array<string | null>, moduleWide = false): SettingRow {
  const shown = values.map((v) => v ?? UNREAD);
  const base = baseOf(shown);
  return {
    section,
    key,
    label,
    values: shown,
    differs: shown.map((v, i) => base >= 0 && i !== base && v !== UNREAD && v !== shown[base]),
    moduleWide,
  };
}

/** The rows, in order: each one setting, or one row per kind any run sets. */
function layout(W: BuilderWords, schema: BuilderSchema): Array<Single | ByKind> {
  const or = (v: string) => v || NONE;
  return [
    { section: "TRADE", key: "symbol", field: "symbol", label: "Symbol", read: (s) => String(s["symbol"] ?? NONE) },
    { section: "TRADE", key: "legs", field: "legs", label: "Legs", read: (s) => or(legsWords(W, s)) },
    { section: "TRADE", key: "expiry", field: "expiry", label: "Expiry", read: (s) => or(text(expirySegs(W, schema, obj(s["expiry"])))) },
    { section: "ENTRY", key: "when", field: "entry", label: "When", read: (s) => text(entrySegs(W, schema, obj(s["entry"]))) },
    { section: "ENTRY", key: "days", field: "weekdays", label: "Days", read: (s) => weekdayWords(s["weekdays"]) },
    {
      section: "ENTRY",
      key: "skips",
      field: "skip_events",
      label: "Skips",
      read: (s) => or(eventNames(schema, obj(s["skip_events"])["labels"]).join(", ")),
    },
    {
      section: "FILTERS",
      prefix: "gate",
      read: (s) => gatesByKind(W, schema, s),
      label: (k) => {
        const [kind, n] = k.split(":");
        const name = W.gates[kind!]?.label ?? kind!;
        return n === "0" ? name : `${name} (${Number(n) + 1})`;
      },
    },
    {
      section: "EXITS",
      prefix: "exit",
      read: (s) => new Map(exitEntries(W, schema, obj(s["exit"])).map(([k, v]) => [k, text(v)])),
      label: (k) => W.exits[k]?.label ?? k,
    },
    { section: "SIZE", key: "size", field: "size", label: "Size", read: (s) => or(text(sizeSegs(W, schema, obj(s["size"])))) },
    {
      section: "SIZE",
      prefix: "limit",
      read: (s) => new Map(limitEntries(W, obj(s["limits"])).map(([k, v]) => [k, text(v)])),
      label: (k) => W.limits[k]?.label ?? k,
    },
  ];
}

/**
 * Every setting of every run as a row: trade (symbol, legs, expiry), entry (when, days, skipped
 * events), each filter by kind, each exit by kind, size and each limit. A setting one run leaves out
 * reads "none". Values are compared as worded, so the same rule however it is spelled reads the same.
 *
 * A module's arm (#1798) comes as the part of its settings the automation format can say (`specs`)
 * and its module's own rows (`own`). An own row on an automation row's key fills that row; the rest
 * are rows of their own. A setting a run has no such thing as reads `NOT_A_SETTING`.
 */
export function settingRows(
  W: BuilderWords,
  schema: BuilderSchema,
  specs: Array<Obj | null>,
  own: Array<ArmSettingRow[] | undefined> = [],
): SettingRow[] {
  const ownOf = (i: number, key: string) => own[i]?.find((r) => r.key === key)?.value;
  const isArm = (i: number) => own[i] !== undefined;
  const shared = layout(W, schema).flatMap((r) => {
    if ("key" in r)
      return [
        rowOf(
          r.section,
          r.key,
          r.label,
          specs.map((s, i) => (s === null ? null : (ownOf(i, r.key) ?? (isArm(i) && !(r.field in s) ? NOT_A_SETTING : r.read(s))))),
        ),
      ];
    const maps = specs.map((s) => (s === null ? null : r.read(s)));
    const kinds = [...new Set(maps.flatMap((m) => (m === null ? [] : [...m.keys()])))];
    return kinds.map((k) =>
      rowOf(
        r.section,
        `${r.prefix}:${k}`,
        r.label(k),
        maps.map((m, i) => (m === null ? null : (m.get(k) ?? (isArm(i) ? NOT_A_SETTING : NONE)))),
      ),
    );
  });
  const sharedKeys = new Set(shared.map((r) => r.key));
  const byKey = new Map<string, ArmSettingRow>();
  for (const r of own.flatMap((rows) => rows ?? [])) if (!sharedKeys.has(r.key)) byKey.set(r.key, r);
  const theirs = [...byKey.values()].map((one) =>
    rowOf(
      one.section,
      one.key,
      one.label,
      specs.map((s, i) => (s === null ? null : (ownOf(i, one.key) ?? NOT_A_SETTING))),
      one.scope === "module",
    ),
  );
  return [...shared, ...theirs];
}

/**
 * A module's arms as the "which arm" list offers them: a running arm by its name, an off one (declared,
 * not running today) marked off but still offered, and a retired one, or one whose name the address
 * cannot carry (`ARM_NAME`: it would drop out of `?r=` on reload), greyed with why.
 */
export function armChoices(arms: ArmSettings[]): {
  offer: Array<{ name: string; text: string }>;
  greyed: Array<{ text: string; why: string }>;
} {
  const offer: Array<{ name: string; text: string }> = [];
  const greyed: Array<{ text: string; why: string }> = [];
  for (const a of arms) {
    if (!ARM_NAME.test(a.name)) greyed.push({ text: a.name, why: "its name cannot be carried in the address" });
    else if (a.state === "retired") greyed.push({ text: a.name, why: a.reason ?? "retired" });
    else offer.push({ name: a.name, text: a.state === "off" ? `${a.name} (off)` : a.name });
  }
  return { offer, greyed };
}

/** The rows by section, a section with none left out: what both the table and the phone's blocks draw. */
export function bySection(rows: SettingRow[]): Array<[SettingSection, SettingRow[]]> {
  return ARM_SECTIONS.map((sec): [SettingSection, SettingRow[]] => [sec, rows.filter((r) => r.section === sec)]).filter(
    ([, r]) => r.length > 0,
  );
}

/** How many rows read the same in every run. */
export function sameCount(rows: SettingRow[]): number {
  return rows.filter((r) => !r.differs.some(Boolean)).length;
}

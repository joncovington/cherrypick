import type { BuilderRunChange } from "@console/shared";
import { isLegId, legWords, parts, titleCase } from "./legWords";

/**
 * What a run changed from the one before, in words. The backtest names each key that differs with both
 * its values, and a list comes whole: every leg, for one strike rule moved. Here a list says only what
 * differs in it, each leg by its name and each filter by its own. Never prints a stored list or object;
 * the run's card keeps those behind its "Stored values".
 */

type Obj = Record<string, unknown>;

/** How many differences a list's one line names before it counts them instead. */
const ON_A_LINE = 2;

const isObj = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);
const absent = (v: unknown) => v === null || v === undefined;
const nested = (v: unknown) => typeof v === "object" && v !== null;
const spaced = (s: string) => s.replaceAll("_", " ");

function same(a: unknown, b: unknown): boolean {
  if (absent(a) && absent(b)) return true;
  if (Array.isArray(a) && Array.isArray(b)) return a.length === b.length && a.every((x, i) => same(x, b[i]));
  if (isObj(a) && isObj(b)) return [...new Set([...Object.keys(a), ...Object.keys(b)])].every((k) => same(a[k], b[k]));
  return a === b;
}

/** A value on one line: a list of plain values joined, anything deeper counted. */
export function plainValue(v: unknown): string {
  if (absent(v)) return "none";
  if (Array.isArray(v)) {
    if (v.length === 0) return "none";
    return v.some(nested) ? count(v.length, "entry", "entries") : v.map(plainValue).join(", ");
  }
  if (isObj(v)) return settings(v) || "no settings";
  return String(v);
}

function count(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** An object's own settings: "n 14, max 70". */
function settings(o: Obj, leave: readonly string[] = []): string {
  return Object.keys(o)
    .filter((k) => !leave.includes(k) && !absent(o[k]))
    .map((k) => `${spaced(k)} ${plainValue(o[k])}`)
    .join(", ");
}

const legName = (n: unknown) => (typeof n === "string" ? (isLegId(n) ? n : titleCase(n)) : "a leg");

/** Rules placed a distance from something, by what that is. */
const FROM: Record<string, string> = {
  spot: "the price",
  prev_close: "the previous close",
  open: "the open",
  entry_level: "the price at entry",
};

/** A strike rule, short: "same as L1", "0 points from L1 (nearest)", "0.16 delta". */
export function strikeWords(v: unknown): string {
  if (!isObj(v)) return absent(v) ? "none" : plainValue(v);
  const rule = String(v["rule"] ?? "");
  const used = ["rule", "match"];
  const take = (...keys: string[]) => used.push(...keys);
  const shift = (from: string) => {
    take("points", "pct");
    const by = [
      !absent(v["points"]) || absent(v["pct"]) ? `${plainValue(v["points"] ?? 0)} points` : "",
      absent(v["pct"]) ? "" : `${plainValue(v["pct"])}%`,
    ];
    return `${by.filter(Boolean).join(" and ")} from ${from}`;
  };
  let words: string;
  if (rule === "same_as") {
    take("leg");
    words = `same as ${legName(v["leg"])}`;
  } else if (rule === "from_leg") {
    take("leg");
    words = shift(legName(v["leg"]));
  } else if (FROM[rule]) {
    words = shift(FROM[rule]);
  } else if (rule === "delta") {
    take("target");
    words = `${plainValue(v["target"])} delta`;
  } else if (rule === "premium") {
    take("target");
    words = `priced near $${plainValue(v["target"])}`;
  } else if (rule === "match_width") {
    take("from", "width_of");
    const of = (Array.isArray(v["width_of"]) ? v["width_of"] : [v["width_of"]]).map(legName).join(" and ");
    words = `from ${legName(v["from"])} by the width of ${of}`;
  } else {
    words = rule ? spaced(rule) : "no rule";
  }
  const rest = settings(v, used);
  return `${words}${rest ? `, ${rest}` : ""}${absent(v["match"]) ? "" : ` (${plainValue(v["match"])})`}`;
}

/** The keys that spell a leg's order, in either spelling (`legWords.parts`). */
const ORDER = ["name", "action", "qty", "side", "right"];

function legParts(name: string, b: Obj, a: Obj): string[] {
  const [was, now] = [parts(b), parts(a)];
  const out: string[] = [];
  const order = (p: typeof was) => `${p.sign < 0 ? "Short" : "Long"} ${p.right === "C" ? "Call" : "Put"}`;
  if (order(was) !== order(now)) out.push(`${name}: ${order(was)} → ${order(now)}`);
  if (was.n !== now.n) out.push(`${name} quantity: ${was.n} → ${now.n}`);
  if (!same(b["strike"], a["strike"])) {
    const [from, to] = [strikeWords(b["strike"]), strikeWords(a["strike"])];
    out.push(from === to ? `${name} strike rule changed` : `${name} strike: ${from} → ${to}`);
  }
  for (const k of keysOf(b, a)) {
    if (ORDER.includes(k) || k === "strike" || same(b[k], a[k])) continue;
    // A leg with no expiry of its own sits on the near one.
    const [from, to] = k === "expiry" ? [b[k] ?? "near", a[k] ?? "near"] : [b[k], a[k]];
    if (same(from, to)) continue;
    if (nested(from) || nested(to)) out.push(...differ(`${name} ${spaced(k)}`, from, to));
    else out.push(`${name} ${spaced(k)}: ${plainValue(from)} → ${plainValue(to)}`);
  }
  return out;
}

const keysOf = (b: Obj, a: Obj) => [...new Set([...Object.keys(b), ...Object.keys(a)])];
const isLeg = (v: unknown) => isObj(v) && "strike" in v;

/** What an entry of a list is called: a leg by its name, a filter by its gate, else its place. */
const NAMED_BY = ["gate", "name", "kind", "arm"];
function nameOf(v: unknown, i: number, legs: boolean): string {
  if (isObj(v)) {
    if (legs && typeof v["name"] === "string" && v["name"]) return legName(v["name"]);
    const by = NAMED_BY.map((k) => v[k]).find((x) => typeof x === "string" && x !== "");
    if (!legs && by) return spaced(String(by));
  }
  return `${legs ? "leg" : "entry"} ${i + 1}`;
}

function whole(v: unknown, legs: boolean): string {
  if (!isObj(v)) return plainValue(v);
  if (!legs) return settings(v, NAMED_BY.filter((k) => typeof v[k] === "string").slice(0, 1));
  const { name: _n, strike, ...leg } = v;
  const rest = settings(leg, [...ORDER, "expiry"]);
  const far = absent(v["expiry"]) || v["expiry"] === "near" ? "" : `, ${plainValue(v["expiry"])} expiry`;
  return `${legWords(leg)}${far}, ${strikeWords(strike)}${rest ? `, ${rest}` : ""}`;
}

/** What differs in a list: a line each, and how many of its entries they are about. */
type Diff = { said: string[]; touched: number; legs: boolean };

/** Each difference between two lists of legs, filters or the like. Entries that did not change are paired
 *  first, so of two filters of one kind the one that moved is the one named; the rest pair by name, in
 *  order. An entry sharing its name with another is numbered by its place among them. */
function entries(before: unknown[], after: unknown[], legs: boolean): Diff {
  const named = (list: unknown[]) => {
    const names = list.map((v, i) => nameOf(v, i, legs));
    return list.map((v, i) => {
      const nth = names.slice(0, i).filter((n) => n === names[i]).length;
      // Entries with no name of their own ("entry 2") pair in order, not by place.
      return { v, name: nth ? `${names[i]} ${nth + 1}` : names[i]!, by: names[i]!.replace(/^(entry|leg) \d+$/, "$1") };
    });
  };
  const now = named(after);
  let moved = false;
  let place = 0;
  const left = named(before).filter((b) => {
    const at = now.findIndex((a) => same(a.v, b.v));
    if (at < 0) return true;
    const [a] = now.splice(at, 1);
    const was = after.indexOf(a!.v);
    moved ||= was < place;
    place = Math.max(place, was);
    return false;
  });
  const added = (v: unknown, name: string, verb: string) => {
    const words = whole(v, legs);
    return legs ? `${name} ${verb}: ${words}` : `${name} ${verb}${words ? ` (${words})` : ""}`;
  };
  const each: string[][] = [];
  for (const { v: b, name, by } of left) {
    const at = now.findIndex((a) => a.by === by);
    if (at < 0) {
      each.push([added(b, name, "removed")]);
      continue;
    }
    const a = now.splice(at, 1)[0]!.v;
    each.push(isObj(b) && isObj(a) ? (legs ? legParts(name, b, a) : inside(name, b, a)) : differ(name, b, a));
  }
  for (const a of now) each.push([added(a.v, a.name, "added")]);
  const said = each.flat();
  if (said.length > 0) return { said, touched: each.filter((e) => e.length > 0).length, legs };
  return { said: [moved ? "reordered" : legs ? "same trade, written differently" : "written differently"], touched: 0, legs };
}

function inside(name: string, b: Obj, a: Obj): string[] {
  return keysOf(b, a).flatMap((k) => (same(b[k], a[k]) ? [] : differ(`${name} ${spaced(k)}`, b[k], a[k])));
}

/** What differs in a list, or null where a plain "before → after" says it. */
function listDiff(b: unknown, a: unknown): Diff | null {
  if (!Array.isArray(b) && !Array.isArray(a)) return null;
  if (![b, a].every((v) => Array.isArray(v) || absent(v))) return null;
  const [was, now] = [(b ?? []) as unknown[], (a ?? []) as unknown[]];
  const all = [...was, ...now];
  if (all.some(nested)) {
    const legs = all.every(isLeg);
    return entries(was, now, legs);
  }
  if (all.length === 0 || !all.every((v) => typeof v === "string")) return null;
  const moved = [
    ...now.filter((v) => !was.includes(v)).map((v) => `${String(v)} added`),
    ...was.filter((v) => !now.includes(v)).map((v) => `${String(v)} removed`),
  ];
  return { said: moved.length ? [moved.join(", ")] : ["reordered"], touched: moved.length, legs: false };
}

/** A line about the whole list, naming no entry of it. */
const unnamed = (s: string) => /^(same trade|reordered)/.test(s);

/** One value inside a list's entry, its differences under `name`. */
function differ(name: string, b: unknown, a: unknown): string[] {
  const list = listDiff(b, a);
  // A leg names itself: "defend L1 quantity", not "defend legs L1 quantity".
  if (list) return list.said.map((s) => `${list.legs && !unnamed(s) ? name.replace(/ legs$/, "") : name} ${s}`);
  if (isObj(b) && isObj(a)) return inside(name, b, a);
  const [from, to] = [plainValue(b), plainValue(a)];
  return [from === to ? `${name} changed` : `${name} ${from} → ${to}`];
}

/** Whether a change holds a list or an object, whose stored values are too long to print. */
export function isDeep(c: BuilderRunChange): boolean {
  return nested(c.before) || nested(c.after);
}

/** Every difference of one change, a line each: the run card's list. */
export function changeParts(c: BuilderRunChange): string[] {
  const list = listDiff(c.before, c.after);
  if (list) {
    // A leg names itself; anything else is read under its key.
    const bare = list.legs && c.key === "legs" && !list.said.some(unnamed);
    return list.said.map((s) => (bare ? s : `${c.key}: ${s}`));
  }
  const [from, to] = [plainValue(c.before), plainValue(c.after)];
  return [from === to ? `${c.key}: changed` : `${c.key}: ${from} → ${to}`];
}

/** One change on one line: its differences, or how many when there are more than fit. */
export function changeWords(c: BuilderRunChange): string {
  const list = listDiff(c.before, c.after);
  if (!list) return changeParts(c)[0]!.replace(`${c.key}: `, `${c.key} `);
  if (list.said.length <= ON_A_LINE) {
    const said = changeParts(c);
    const lead = `${c.key}: `;
    return said.map((s, i) => (i > 0 && s.startsWith(lead) ? s.slice(lead.length) : s)).join("; ");
  }
  if (list.legs && c.key === "legs") {
    return count(list.touched, "leg changed", "legs changed");
  }
  return `${c.key}: ${list.said.length} changes`;
}

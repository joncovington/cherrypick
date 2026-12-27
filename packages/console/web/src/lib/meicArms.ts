import { meicSetApartGroup, type AttemptDaysPayload, type ModulePerformanceGroup } from "@console/shared";
import type { ArmRailEntry } from "../components/Attempts";
import { armNetAndSessions } from "../components/performance/ArmStrip";
import { niceTicks } from "../components/chart/scales";
import { reasonWords } from "./meicReasons";

/** The arms tab's figures, worked out from its three reads: the forest, the attempts and the performance. */

/** An arm's day over every symbol of the page's scope, as `/api/meic/forest` gives it. */
export interface ArmSession {
  arm: string;
  entered: number;
  /** Expired worthless. */
  expired: number;
  /** Held to the close and settled in the money. */
  settled: number;
  stopped: number;
  /** Closed by the loop before the close, at neither a stop nor expiry. */
  early: number;
  /** Not ended yet, a condor with one side still held included. */
  open: number;
  booked: number;
  realisedNet: number | null;
}

/** The arms' records, or why there are none. */
export type ArmPerf = { status: "loading" | "failed" } | { status: "ok"; groups: ModulePerformanceGroup[]; from: string | null };

/** One market day on an arm's strip: its net, `nothing` closed, or `n/r` where a condor's fees are missing. */
export interface StripDay {
  date: string;
  net: number | "nothing" | "n/r";
}

export interface ArmRecord {
  /** Null (n/r) where a condor in it has no fees recorded. */
  net: number | null;
  sessions: number;
  perSession: number | null;
}

export interface ArmLine {
  arm: string;
  /** Control or a past advisor arm: in no sum and on no shared scale. */
  apart: boolean;
  /** Null where the arm entered nothing. */
  session: ArmSession | null;
  /** Null with no close in the window. */
  record: ArmRecord | null;
  strip: StripDay[];
  checks: Refusals | null;
}

const cents = (v: number) => Math.round(v * 100) / 100;

/** What the arm has made so far this session: null for nothing closed yet, "n/r" for fees not recorded. */
export function sessionNet(s: ArmSession | null): number | "n/r" | null {
  if (s === null || s.booked === 0) return null;
  return s.realisedNet === null ? "n/r" : cents(s.realisedNet);
}

/** The last `count` market days up to `until`, oldest first: the same days for every arm. */
export function marketDaysTo(until: string, holidays: ReadonlySet<string>, from: string | null, count = 10): string[] {
  const out: string[] = [];
  const d = new Date(`${until}T00:00:00Z`);
  // Far enough back for `count` sessions whatever the holidays.
  for (let i = 0; i < count * 3 && out.length < count; i++, d.setUTCDate(d.getUTCDate() - 1)) {
    const iso = d.toISOString().slice(0, 10);
    if (from !== null && iso < from) break;
    if (d.getUTCDay() !== 0 && d.getUTCDay() !== 6 && !holidays.has(iso)) out.push(iso);
  }
  return out.reverse();
}

/** The first condor with no fees recorded, or null for none: the read gives a zero count for that. */
function feeGap(g: ModulePerformanceGroup | undefined): { session: string | null; records: number } | null {
  const gap = g?.firstUnscored;
  return gap == null || gap.records === 0 ? null : gap;
}

/** An arm's record, cut at the page's session where one is picked (`until`). */
export function armRecord(g: ModulePerformanceGroup | undefined, until: string | null): ArmRecord | null {
  if (g === undefined) return null;
  const upTo = until === null ? g.sessionNets : g.sessionNets.filter(([d]) => d <= until);
  // One with no date either may sit in any session, so it is missing from every cut.
  const gap = feeGap(g);
  const missing = gap !== null && (until === null || gap.session === null || gap.session <= until);
  if (upTo.length === 0 && !missing) return null;
  const whole = upTo.length === g.sessionNets.length;
  const r = whole ? armNetAndSessions(g) : { net: cents(upTo.reduce((n, [, v]) => n + v, 0)), sessions: upTo.length };
  const net = missing ? null : r.net;
  return { net, sessions: r.sessions, perSession: net === null || r.sessions === 0 ? null : cents(net / r.sessions) };
}

export function armStrip(g: ModulePerformanceGroup | undefined, days: string[]): StripDay[] {
  const nets = new Map(g?.sessionNets ?? []);
  const gap = feeGap(g);
  // The read dates only the first condor with no fees. Where there are more, any later day may hold one,
  // and its net would be a part of the day read as the whole.
  const unknown = (date: string) =>
    gap !== null && (gap.session === null || date === gap.session || (gap.records > 1 && date > gap.session));
  return days.map((date) => ({ date, net: unknown(date) ? "n/r" : (nets.get(date) ?? "nothing") }));
}

const OUTSIDE = "outside_entry_window";

/** An arm's checks inside its own entry times. */
export interface Refusals {
  checks: number;
  /** The checks outside its entry times, in no other figure here. */
  outside: number;
  fills: number;
  /** The checks a rule turned away. An entry that cleared every rule and did not fill is not one. */
  refused: number;
  unfilled: number;
  /** By outcome, in the shared order (`REFUSAL_ORDER`), so a reason keeps its place on every arm's bar. */
  parts: Array<{ key: string; n: number }>;
  /** The commonest recorded reason (`refusalDetails`), and its share of the refused. */
  top: { key: string; share: number } | null;
}

export const REFUSAL_ORDER = [
  "window_blocked",
  "cadence_blocked",
  "sign_rule_blocked",
  "gate_blocked",
  "duplicate_blocked",
  "no_candidate",
] as const;

export function armRefusals(r: Pick<ArmRailEntry, "attempts" | "fills" | "refusals" | "refusalDetails"> | undefined): Refusals | null {
  if (r === undefined || r.attempts === 0) return null;
  const at = (k: string) => {
    const i = (REFUSAL_ORDER as readonly string[]).indexOf(k);
    return i === -1 ? REFUSAL_ORDER.length : i;
  };
  const outside = r.refusalDetails[OUTSIDE] ?? 0;
  const parts = Object.entries(r.refusals)
    .map(([k, n]): [string, number] => [k, k === "window_blocked" ? n - outside : n])
    .filter(([k, n]) => k !== "no_fill" && n > 0)
    .map(([key, n]) => ({ key, n }))
    .sort((a, b) => at(a.key) - at(b.key) || a.key.localeCompare(b.key));
  const refused = parts.reduce((s, p) => s + p.n, 0);
  // Two recorded reasons can share a wording: they count as one, under the commoner one's key.
  const said = new Map<string, { key: string; n: number }>();
  for (const [key, n] of Object.entries(r.refusalDetails).sort((a, b) => b[1] - a[1])) {
    if (key === OUTSIDE || key === "no_fill" || n <= 0) continue;
    const words = reasonWords(key);
    said.set(words, { key: said.get(words)?.key ?? key, n: (said.get(words)?.n ?? 0) + n });
  }
  const most = [...said.values()].reduce<{ key: string; n: number } | null>((m, p) => (m === null || p.n > m.n ? p : m), null);
  return {
    checks: r.attempts - outside,
    outside,
    fills: r.fills,
    refused,
    unfilled: r.refusals["no_fill"] ?? 0,
    parts,
    top: most === null || refused === 0 ? null : { key: most.key, share: most.n / refused },
  };
}

/** Why an arm entered nothing: its commonest refusal, or its hours where it was never inside them. */
export const mainReason = (r: Refusals): string | null => r.top?.key ?? (r.checks === 0 && r.outside > 0 ? OUTSIDE : null);

/** The one reason every arm's every check was refused, or null where they differ or anything filled. */
export function oneReason(all: Refusals[]): string | null {
  const key = all[0] === undefined ? null : mainReason(all[0]);
  if (key === null) return null;
  return all.every((r) => r.fills === 0 && r.unfilled === 0 && (r.top?.share ?? 1) === 1 && mainReason(r) === key) ? key : null;
}

/** Why each arm closed nothing on a day, by arm and date; no words where no check is recorded. */
export type DayReasons = (arm: string, date: string) => string | null;

export function dayReasons(p: AttemptDaysPayload | undefined): DayReasons {
  const days = new Map((p?.days ?? []).map((d) => [`${d.arm}|${d.date}`, d]));
  return (arm, date) => {
    if (p?.voided.includes(date) === true) return "session left out of the record";
    const r = armRefusals(days.get(`${arm}|${date}`));
    if (r === null) return null;
    if (r.fills > 0) return "entered, nothing closed";
    const why = mainReason(r);
    return why !== null ? `no entry: ${reasonWords(why).replace(", no entries", "")}` : r.unfilled > 0 ? "no entry: did not fill" : null;
  };
}

/** A line for every arm that entered or checked an entry, and for each of `also` (the arm a live page reads). */
export function armLines(
  sessions: ArmSession[],
  rail: ArmRailEntry[],
  perf: ArmPerf,
  days: string[],
  until: string | null,
  also: string[] = [],
): ArmLine[] {
  const names = [...new Set([...sessions.map((s) => s.arm), ...rail.map((r) => r.arm), ...also])].sort();
  const groups = new Map(perf.status === "ok" ? perf.groups.map((g) => [g.tag, g]) : []);
  return names.map((arm) => {
    const g = groups.get(arm);
    return {
      arm,
      apart: meicSetApartGroup(arm) !== null,
      session: sessions.find((s) => s.arm === arm) ?? null,
      record: armRecord(g, until),
      strip: perf.status === "ok" ? armStrip(g, days) : [],
      checks: armRefusals(rail.find((r) => r.arm === arm)),
    };
  });
}

export interface BoardSum {
  arms: number;
  entered: number;
  expired: number;
  settled: number;
  stopped: number;
  early: number;
  open: number;
  /** Null with nothing closed yet, "n/r" where one arm's net is not known. */
  net: number | "n/r" | null;
}

/** The arms' own day added up: control and the past advisor arms are left out. */
export function boardSum(lines: ArmLine[]): BoardSum {
  const own = lines.filter((l) => !l.apart && l.session !== null).map((l) => l.session!);
  const add = (of: (s: ArmSession) => number) => own.reduce((n, s) => n + of(s), 0);
  const nets = own.map(sessionNet);
  const known = nets.filter((v): v is number => typeof v === "number");
  return {
    arms: own.length,
    entered: add((s) => s.entered),
    expired: add((s) => s.expired),
    settled: add((s) => s.settled),
    stopped: add((s) => s.stopped),
    early: add((s) => s.early),
    open: add((s) => s.open),
    net: nets.includes("n/r") ? "n/r" : known.length === 0 ? null : cents(known.reduce((s, v) => s + v, 0)),
  };
}

/* --- the payoff chart ------------------------------------------------------- */

export interface PayoffWindow {
  /** First and last grid point drawn. */
  from: number;
  to: number;
  top: number;
  bottom: number;
  dollars: number[];
  strikes: number[];
}

/** What to draw of the books' shared price grid: where a line still bends, the spot, and a margin. Past
 *  the outermost wings every line is flat, and the grid runs far past them. */
export function payoffWindow(prices: number[], lines: number[][], spot: number | null): PayoffWindow | null {
  const n = prices.length;
  if (n < 2 || lines.length === 0) return null;
  // Credits in cents add up to a hair of noise along a flat stretch: under a cent is no bend.
  const same = (a: number, b: number) => Math.abs(a - b) < 0.005;
  let from = n - 1;
  let to = 0;
  for (const l of lines) {
    const bend = l.findIndex((v) => !same(v, l[0]!));
    if (bend === -1) continue;
    from = Math.min(from, bend - 1);
    let end = n - 1;
    while (same(l[end - 1]!, l[n - 1]!)) end--;
    to = Math.max(to, end);
  }
  if (from >= to) [from, to] = [0, n - 1];
  if (spot !== null && spot >= prices[0]! && spot <= prices[n - 1]!) {
    while (prices[from]! > spot) from--;
    while (prices[to]! < spot) to++;
  }
  const pad = Math.max(1, Math.round((to - from) * 0.1));
  from = Math.max(0, from - pad);
  to = Math.min(n - 1, to + pad);
  const seen = lines.flatMap((l) => l.slice(from, to + 1));
  const max = Math.max(0, ...seen);
  const min = Math.min(0, ...seen);
  const ticks = niceTicks(min, max, 5);
  const step = ticks.length > 1 ? ticks[1]! - ticks[0]! : Math.max(max - min, 1);
  const bottom = Math.floor(min / step + 1e-9) * step;
  const top = Math.max(Math.ceil(max / step - 1e-9) * step, bottom + step);
  const dollars = Array.from({ length: Math.round((top - bottom) / step) + 1 }, (_, i) => bottom + i * step);
  const [lo, hi] = [prices[from]!, prices[to]!];
  const edge = (hi - lo) * 0.03;
  return { from, to, top, bottom, dollars, strikes: niceTicks(lo, hi, 6).filter((x) => x >= lo + edge && x <= hi - edge) };
}

/** The share of the chart's width and height the spot's label takes, on the narrowest chart. */
const LABEL = { wide: 0.32, tall: 0.18 };

/** Whether the spot's label moves from the foot of the chart to its top: a line runs under it at the foot
 *  and none does at the top. */
export function labelAtTop(prices: number[], lines: number[][], w: PayoffWindow, spot: number, left: boolean): boolean {
  const reach = (prices[w.to]! - prices[w.from]!) * LABEL.wide;
  const [a, b] = left ? [spot - reach, spot] : [spot, spot + reach];
  const step = prices[1]! - prices[0]!;
  // A line is straight between grid points, so the points either side of the label count too.
  const under = lines.flatMap((l) => l.filter((_, i) => i >= w.from && i <= w.to && prices[i]! > a - step && prices[i]! < b + step));
  const edge = (w.top - w.bottom) * LABEL.tall;
  return under.some((v) => v < w.bottom + edge) && !under.some((v) => v > w.top - edge);
}

/** One arm's page. */
export const meicArmHref = (name: string): string => `/meic/arm/${encodeURIComponent(name)}`;

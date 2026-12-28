/** Words and scales for an earnings arm's own page. Every dollar arrives computed; nothing here makes one. */
import type { EarningsArm, EarningsChange, EarningsReading, EarningsReadingKey, EarningsSwing, SessionDay } from "@console/shared";
import { calendarWeeks } from "../components/performance/SessionCalendar";
import { holdOf, saysOf } from "./earningsChanges";
import { roundAxis } from "./meicRecord";

/** The newest weeks an arm's calendar shows: History has them all. */
export const WEEKS = 10;

type Week = ReturnType<typeof calendarWeeks>[number];

const plus = (iso: string, days: number) => new Date(Date.parse(`${iso}T00:00:00Z`) + days * 86_400_000).toISOString().slice(0, 10);
const mondayOf = (iso: string) => plus(iso, -((new Date(`${iso}T00:00:00Z`).getUTCDay() + 6) % 7));

/** Every week from the first close to `last`, one with no close too. A day it closed nothing on has no cell unless
 *  the market was shut or closed early. `more`: weeks older than the ones given. */
export function armWeeks(
  days: ReadonlyArray<{ date: string; net: number }>,
  marks: readonly SessionDay[],
  last: string,
): { weeks: Week[]; more: boolean } {
  if (days.length === 0) return { weeks: [], more: false };
  const closed = new Map(days.map((d) => [d.date, d.net]));
  const early = new Set(marks.filter((m) => m.early_close === true).map((m) => m.date));
  const cells: SessionDay[] = [
    ...days.map((d) => (early.has(d.date) ? { ...d, early_close: true } : { date: d.date, net: d.net })),
    ...marks.filter((m) => !closed.has(m.date)),
  ];
  const by = new Map(calendarWeeks(cells).map((w) => [w.monday, w]));
  const all: Week[] = [];
  const end = mondayOf([last, days.at(-1)!.date].sort().at(-1)!);
  for (let m = mondayOf(days[0]!.date); m <= end; m = plus(m, 7))
    all.push(by.get(m) ?? { monday: m, cells: [undefined, undefined, undefined, undefined, undefined], net: null, unrecorded: false });
  return { weeks: all.slice(-WEEKS), more: all.length > WEEKS };
}

export const READING_WORDS: Record<EarningsReadingKey, { name: string; says: string; ends: [string, string] }> = {
  expected_move_pct: { name: "Expected move", says: "how far the options say it will go", ends: ["small", "large"] },
  implied_vs_avg_actual: {
    name: "Expected move against past moves",
    says: "priced under or over what it usually does",
    ends: ["cheap", "dear"],
  },
  iv_rv_ratio: {
    name: "Option prices against recent swings",
    says: "priced under or over the stock's last weeks",
    ends: ["cheap", "dear"],
  },
  term_structure: {
    name: "Near options against later ones",
    says: "how sharply the report is priced in",
    ends: ["a little dearer", "much dearer"],
  },
  winrate: { name: "Past reports inside the expected move", says: "the share of its own past reports", ends: ["fewer", "more"] },
};

/** The readings with thirds to draw, the ones still short of trades, and a half width in percent that holds every bar. */
export function splitReadings(readings: readonly EarningsReading[]): {
  drawn: EarningsReading[];
  waiting: EarningsReading[];
  axis: number;
} {
  const drawn = readings.filter((r) => r.thirds.length > 0);
  return {
    drawn,
    waiting: readings.filter((r) => r.thirds.length === 0),
    axis: Math.max(1, ...drawn.flatMap((r) => r.thirds.map((t) => Math.abs(t.share ?? 0)))),
  };
}

/** "about 32 trades in each": the smallest and largest third, where they differ by more than one. */
export function eachWords(drawn: readonly EarningsReading[]): string {
  const ns = drawn.flatMap((r) => r.thirds.map((t) => t.trades));
  const [lo, hi] = [Math.min(...ns), Math.max(...ns)];
  return hi - lo <= 1 ? `about ${hi} trades in each` : `${lo} to ${hi} trades in each`;
}

export interface Dot {
  t: EarningsSwing;
  /** Percent across, the furthest fall at the left, and percent up. */
  x: number;
  y: number;
}
/** Each priced trade on one plot: across, how far it fell; up, the best it reached. Neither passes zero. */
export function swingPlot(trades: readonly EarningsSwing[]): { dots: Dot[]; fall: number; rise: number } {
  const priced = trades.filter((t) => t.best !== null && t.worst !== null);
  const fall = roundAxis(priced.map((t) => Math.min(0, t.worst!)));
  const rise = roundAxis(priced.map((t) => Math.max(0, t.best!)));
  return {
    dots: priced.map((t) => ({ t, x: 100 + (Math.min(0, t.worst!) / fall) * 100, y: (Math.max(0, t.best!) / rise) * 100 })),
    fall,
    rise,
  };
}

/** The question a set-apart arm answers. */
export function askWords(c: Pick<EarningsChange, "kind" | "rule" | "strategy">): string {
  if (c.kind === "filter")
    return c.strategy === "iron_condor"
      ? "Is it better to skip names whose past moves vary widely, or whose options look cheap?"
      : "Is it better to skip names whose past moves vary widely?";
  const held = holdOf(c.rule);
  if (held !== null) return `Is it better to close once ${held} sessions have passed?`;
  if (c.rule === "protect-breakeven") return "Is it better to close a trade that was up and has come back to breakeven?";
  return `Is it better if it ${saysOf(c)}?`;
}

/** The profit target, for the link to Help. */
export function targetWords(r: EarningsArm["rules"]): { figure: string; words: string } | null {
  if (r.targetPct !== null) return { figure: `${r.targetPct}%`, words: "of the credit is its target" };
  return r.widthPct === null ? null : { figure: `${r.widthPct}%`, words: "of its width is its target" };
}

/**
 * One MEIC arm's page, worked out: the two nets on one line of days, the steps from what moved its prices to
 * its net, and what a dated rule does to a session ahead. Pure, so the rules are pinned without a DOM.
 */
import type { AheadSession, AttributionTotals, MeicRecord, MeicRecordDay } from "@console/shared";
import { pathOf } from "./meicRecord";

const cents = (v: number) => Math.round(v * 100) / 100;

/* --- the record, beside the arm it is read against --------------------------------------- */

/** One day either arm closed a condor: the net each had made by then. */
export interface PairDay {
  date: string;
  own: number;
  other: number | null;
}

/** Past this many times the arm's condors, the other's total only flattens the arm's own line. */
export const TOO_MANY = 5;

export interface Pair {
  days: PairDay[];
  /** Why the other arm is not drawn, or null where it is. */
  left: "none" | "fees" | "size" | null;
}

/** Both nets from the arm's own first session to its last. A day one arm sat out keeps its net so far. */
export function pairOf(own: readonly MeicRecordDay[], other: readonly MeicRecordDay[] | null): Pair {
  const path = pathOf(own);
  const [first, last] = [path[0]?.date, path.at(-1)?.date];
  if (first === undefined || last === undefined) return { days: [], left: null };
  const alone = (left: Pair["left"]): Pair => ({ days: path.map((p) => ({ date: p.date, own: p.soFar, other: null })), left });
  if (other === null) return alone(null);
  const beside = other.filter((d) => d.date >= first && d.date <= last);
  if (beside.length === 0) return alone("none");
  if (beside.some((d) => d.net === null)) return alone("fees");
  const sold = (days: readonly MeicRecordDay[]) => days.reduce((n, d) => n + d.condors, 0);
  if (sold(beside) > TOO_MANY * sold(own.filter((d) => d.date <= last))) return alone("size");
  const net = new Map([...beside].sort((a, b) => a.date.localeCompare(b.date)).map((d) => [d.date, d.net ?? 0]));
  const mine = new Map(path.map((p) => [p.date, p.soFar]));
  let [soFar, theirs] = [0, 0];
  const days = [...new Set([...net.keys(), ...mine.keys()])].sort().map((date): PairDay => {
    soFar = mine.get(date) ?? soFar;
    theirs += net.get(date) ?? 0;
    return { date, own: soFar, other: cents(theirs) };
  });
  return { days, left: null };
}

/* --- where the money came from ------------------------------------------------------------ */

export interface MoneyStep {
  key: "theta" | "vega" | "delta" | "gamma" | "vannaCharm" | "residual" | "fills" | "fees" | "settlement" | "net";
  name: string;
  says: string | null;
  /** Signed cash; null where the ledger never recorded it. */
  value: number | null;
  /** Where the bar stands, in dollars. */
  from: number;
  to: number;
}

const MOVES: ReadonlyArray<[key: "theta" | "vega" | "delta" | "gamma" | "vannaCharm" | "residual", name: string, says: string]> = [
  ["theta", "Time passing", "each option loses value by the minute"],
  ["vega", "Volatility", "what options cost, moving"],
  ["delta", "The index moving", "the first dollars of each move"],
  ["gamma", "Big moves", "losses speed up as a strike gets near"],
  ["vannaCharm", "Time and volatility on a move", "the two acting together"],
  ["residual", "Not explained", "what the model misses"],
];

/**
 * What moved the prices, then the fills and costs, down to the net. Slippage is inside the fills, so it is no
 * step of its own. With every condor of the record read, the ledger's own gross and fees are used, so the last
 * step is the net the page leads with to the cent; otherwise it is the net of the ones read. Null where a
 * condor has no fees recorded, since the steps would not add up.
 */
export function moneySteps(
  t: AttributionTotals,
  own: Pick<MeicRecord["own"], "condors" | "gross" | "fees" | "net">,
): { steps: MoneyStep[]; whole: boolean } | null {
  const whole = t.trades === own.condors;
  const { gross, fees, net } = whole ? own : { gross: t.gross, fees: t.fees === null ? null : t.fees + (t.settlement ?? 0), net: t.net };
  if (fees === null || net === null) return null;
  // One condor without its settlement recorded holds it in its fees, so a sum of the rest would read as all of it.
  const settled = t.settlement === null || t.settlementNotRecorded > 0 ? null : t.settlement;
  let at = 0;
  const step = (key: MoneyStep["key"], name: string, says: string | null, value: number | null): MoneyStep => {
    const from = at;
    at += value ?? 0;
    return { key, name, says, value: value === null ? null : cents(value) + 0, from, to: at };
  };
  const steps = [
    ...MOVES.map(([key, name, says]) => step(key, name, says, t[key])),
    step("fills", "Fills", "off the middle price, and at a stop", gross - MOVES.reduce((sum, [key]) => sum + t[key], 0)),
    step("fees", "Fees", settled === null ? "trading and settlement fees" : "commissions and exchange fees", (settled ?? 0) - fees),
    step(
      "settlement",
      "Settlement",
      settled === null ? "not recorded apart from the fees" : "cash settlement fees",
      settled === null ? null : -settled,
    ),
  ];
  return {
    steps: [
      ...steps,
      { key: "net", name: whole ? "Net" : "Net of those read", says: whole ? null : "not the record's net", value: net, from: 0, to: net },
    ],
    whole,
  };
}

/* --- the sessions ahead --------------------------------------------------------------------- */

const EARLY = new Set(["FOMC", "TripleWitching", "QuarterlyExpiry"]);

/** What a session ahead does to the arm. The chip goes by the rule's own label, never by its words. */
export function aheadOf(s: Pick<AheadSession, "gates" | "early_close" | "unknown">): {
  chip: "no trading" | "closes early" | null;
  words: string | null;
  depends: string | null;
} {
  const off = s.early_close || s.gates.some((g) => g.label === "EarlyClose");
  const shown = off ? s.gates.filter((g) => g.label === "EarlyClose") : s.gates;
  const words = shown.map((g) => [g.name ?? g.label, g.effect].filter((w) => w !== null).join(": "));
  const depends = shown.flatMap((g) => (g.depends_on === null ? [] : [`Depends on ${g.depends_on}.`]));
  const unsaid = s.unknown.length === 0 ? [] : [`The calendar does not say for ${s.unknown.join(", ")}.`];
  const all = [...(off && words.length === 0 ? ["Half day"] : words), ...unsaid];
  return {
    chip: off ? "no trading" : shown.some((g) => EARLY.has(g.label)) ? "closes early" : null,
    words: all.length === 0 ? null : all.join(" "),
    depends: depends.length === 0 ? null : depends.join(" "),
  };
}

/** "1 day off, 1 early close": the days ahead that are not normal ones. */
export function aheadWords(sessions: ReadonlyArray<Pick<AheadSession, "gates" | "early_close" | "unknown">>): string {
  const n = (chip: string) => sessions.filter((s) => aheadOf(s).chip === chip).length;
  const [off, early] = [n("no trading"), n("closes early")];
  const said = [
    off === 0 ? null : `${String(off)} ${off === 1 ? "day" : "days"} off`,
    early === 0 ? null : `${String(early)} early ${early === 1 ? "close" : "closes"}`,
  ].filter((w) => w !== null);
  return said.length === 0 ? "all normal days" : said.join(", ");
}

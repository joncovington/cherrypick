import type { SkateBand, SkateBandRead, SkateBest, SkateLeg, SkatePayload, SkateRow, SkateSide } from "@console/shared";

/**
 * The Skate tab's row logic, kept apart from the component so it is tested on its own. It selects
 * and orders; every figure and every verdict it reads is the run file's (`technicals.skate`).
 *
 * - A row is one name-side on the chosen band: that band's pick leg on the band's best expiry, shown
 *   only when the leg passed the hard filters (`hard`). The best expiry is the file's; nothing here
 *   re-ranks expiries.
 * - The soft thresholds (`soft.all`) are a marker, never a filter, except under the "passing only"
 *   toggle, which the user sets.
 * - Default order: history minus implied (`gap`), widest first; a leg with no gap sorts last.
 */

export interface SkateView {
  row: SkateRow;
  band: SkateBand;
  best: SkateBest;
  pick: SkateLeg;
  /** The other band's read, for the quieter column. */
  other: SkateBandRead;
  /** The file's `both_sides` flag for this band, as it stands: never worked out from the name's other side. */
  bothSides: boolean;
}

export const otherBand = (b: SkateBand): SkateBand => (b === "fixed" ? "byExpiry" : "fixed");

/** The band's pick on its best expiry, when one exists and passed the hard filters. */
function shown(row: SkateRow, band: SkateBand): SkateView | null {
  const read = row.bands[band];
  if (read.best === null || read.pick === null || !read.pick.hard) return null;
  return { row, band, best: read.best, pick: read.pick, other: row.bands[otherBand(band)], bothSides: row.bothSides[band] === true };
}

export function skateViews(rows: SkateRow[], side: SkateSide, band: SkateBand, passingOnly: boolean): SkateView[] {
  return rows
    .filter((r) => r.side === side)
    .map((r) => shown(r, band))
    .filter((v): v is SkateView => v !== null && (!passingOnly || v.pick.soft.all))
    .sort((a, b) => {
      const ga = a.pick.gap;
      const gb = b.pick.gap;
      if (ga === null && gb === null) return a.row.symbol.localeCompare(b.row.symbol);
      if (ga === null) return 1;
      if (gb === null) return -1;
      return gb - ga || a.row.symbol.localeCompare(b.row.symbol);
    });
}

export interface SkateCounts {
  /** Name-sides the run scored on this side. */
  read: number;
  /** Of those, with a hard-passing pick on the band. */
  tradable: number;
  /** Of those, also passing every soft threshold. */
  passing: number;
}

export function skateCounts(rows: SkateRow[], side: SkateSide, band: SkateBand): SkateCounts {
  const mine = rows.filter((r) => r.side === side);
  const views = mine.map((r) => shown(r, band)).filter((v): v is SkateView => v !== null);
  return { read: mine.length, tradable: views.length, passing: views.filter((v) => v.pick.soft.all).length };
}

/**
 * What the skate run says of one name on the income list (#994): its band's pick, the same one the
 * Skate tab would show, or `none` when the run measured the name and no strike passed the hard
 * filters. A name the run did not measure has no entry. Keyed by symbol, one side at a time.
 */
export type SkateLens = { kind: "pick"; view: SkateView } | { kind: "none"; row: SkateRow };

export function skateLens(rows: SkateRow[], side: SkateSide, band: SkateBand): Map<string, SkateLens> {
  const out = new Map<string, SkateLens>();
  for (const r of rows) {
    if (r.side !== side) continue;
    const v = shown(r, band);
    out.set(r.symbol, v === null ? { kind: "none", row: r } : { kind: "pick", view: v });
  }
  return out;
}

/** The run to read for a list session: that session's own run, else none -- a run from another day
 *  would price the name against another close. */
export function sameSessionRun(payload: SkatePayload | undefined, day: string | null): SkatePayload | null {
  return payload !== undefined && payload.status === "ok" && day !== null && payload.day === day ? payload : null;
}

/* The skate words the Skate tab and the income list's skate line share. */

export const SKATE_BAND_LABEL: Record<SkateBand, string> = { fixed: "fixed", byExpiry: "by expiry" };

const DASH = "—";

/** A rate difference in points: +4.2 pts. */
export function skatePoints(v: number | null): string {
  if (v === null) return DASH;
  const p = v * 100;
  return `${p > 0 ? "+" : p < 0 ? "−" : ""}${Math.abs(p).toFixed(1)} pts`;
}

export function skateDollars(v: number | null, digits = 2): string {
  return v === null ? DASH : `$${v.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;
}

export const SOFT_PASS_TITLE = "Passes every soft threshold";
export const BOTH_SIDES_TITLE =
  "The run marks this name: its best call and its best put both pass every soft threshold on this band, so the range brackets it from both sides at once";

/** The best expiry pays more per day than the monthly pick (the file's ratio). */
export const beatsMonthly = (b: SkateBest): boolean => b.vsMonthly !== null && b.vsMonthly > 1;

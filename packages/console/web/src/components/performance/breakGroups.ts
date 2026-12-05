import type { MeasurementBreak } from "@console/shared";

/** One marker's worth of measurement breaks: the session it sits on, the dates it spans and its words. */
export interface BreakGroup {
  session: string;
  from: string;
  to: string;
  /** Each kind of break once, in date order, with how many there were: `arm added ×4`. */
  labels: string[];
}

/** Breaks within this many sessions of a group's first share its marker. */
const WITHIN = 3;

/**
 * The breaks a line's chart marks, grouped so changes that fall close together share one numbered
 * marker. Each break sits on the line's first session on or after its date (one dated after the line
 * ends sits on its last), and joins the open group while it is within `WITHIN` sessions of that
 * group's first. The reader sends breaks newest first; groups come oldest first, as the chart reads.
 */
export function groupBreaks(breaks: MeasurementBreak[], sessions: string[]): BreakGroup[] {
  if (sessions.length === 0) return [];
  const at = (date: string) => {
    const i = sessions.findIndex((s) => s >= date);
    return i === -1 ? sessions.length - 1 : i;
  };
  const placed = [...breaks].sort((a, b) => a.date.localeCompare(b.date)).map((b) => ({ b, i: at(b.date) }));
  const groups: Array<{ first: number; items: MeasurementBreak[] }> = [];
  for (const { b, i } of placed) {
    const open = groups.at(-1);
    if (open !== undefined && i - open.first <= WITHIN) open.items.push(b);
    else groups.push({ first: i, items: [b] });
  }
  return groups.map(({ first, items }) => {
    const counts = new Map<string, number>();
    for (const b of items) counts.set(b.key, (counts.get(b.key) ?? 0) + 1);
    return {
      session: sessions[first]!,
      from: items[0]!.date,
      to: items.at(-1)!.date,
      labels: [...counts].map(([key, n]) => `${key.replace(/_/g, " ")}${n > 1 ? ` ×${String(n)}` : ""}`),
    };
  });
}

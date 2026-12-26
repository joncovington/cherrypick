import type { SessionDay } from "@console/shared";

/** What every arm's calendar says of one date, whichever arm: the module's own marks. */
interface DayMarks {
  ran: boolean;
  holiday: boolean;
  early: boolean;
  partial?: { from: string; to: string };
}

function isoDay(d: Date): string {
  return d.toISOString().slice(0, 10);
}

/**
 * A scope's sessions for `SessionCalendar`: its own closed net per date (a page's scoped daily nets,
 * so the symbol and arm pickers and the era narrow it as they narrow the figures beside it), laid
 * over the marks the arms' calendars share (`core.analysis.session_calendar`, one per arm in the
 * performance read). Those marks are the module's, not an arm's: the market's holidays and early
 * closes, and the loop's own log of the sessions it ran and the ones it was down for part of. So a
 * date any arm's calendar has a figure for (a close, or $0 quiet) is a session the loop ran.
 *
 * As in core: a date the scope closed something on reads its net; a holiday reads closed; a session
 * the loop ran whole that the scope closed nothing on reads $0 quiet; a date whose net is null (a
 * condor's fees not recorded) is `unrecorded`, a session with no net rather than an unknown one; a
 * session it was down for part of carries `partial` and is never quiet; a date nothing is known of
 * has no net. The days run from the scope's first close to the latest session the loop ran or the
 * scope closed, or to `through` where that is later.
 */
export function scopedSessionDays(
  nets: Array<{ date: string; net: number | null }>,
  frames: SessionDay[][],
  through: string | null = null,
): SessionDay[] {
  if (nets.length === 0) return [];
  const marks = new Map<string, DayMarks>();
  for (const calendar of frames) {
    for (const d of calendar) {
      const m = marks.get(d.date) ?? { ran: false, holiday: false, early: false };
      if (d.net !== undefined) m.ran = true;
      if (d.holiday === true) m.holiday = true;
      if (d.early_close === true) m.early = true;
      if (d.partial !== undefined) m.partial ??= d.partial;
      marks.set(d.date, m);
    }
  }
  const byDate = new Map(nets.map((n) => [n.date, n.net]));
  const dates = [...byDate.keys()].sort();
  const first = dates[0]!;
  const ranDates = [...marks.entries()].filter(([, m]) => m.ran || m.partial !== undefined).map(([d]) => d);
  const last = [dates.at(-1)!, ...ranDates, ...(through === null ? [] : [through])].sort().at(-1)!;

  const out: SessionDay[] = [];
  const day = new Date(first + "T00:00:00Z");
  for (; isoDay(day) <= last; day.setUTCDate(day.getUTCDate() + 1)) {
    const weekday = day.getUTCDay();
    if (weekday === 0 || weekday === 6) continue;
    const iso = isoDay(day);
    const net = byDate.get(iso);
    const m = marks.get(iso);
    const cell: SessionDay = { date: iso };
    // A recorded close stands, so the cells add up to the week.
    if (net === null) cell.unrecorded = true;
    else if (net !== undefined) cell.net = net;
    else if (m?.holiday === true) cell.holiday = true;
    else if (m?.ran === true && m.partial === undefined) Object.assign(cell, { net: 0, quiet: true });
    if (m?.partial !== undefined && m.holiday !== true) cell.partial = m.partial;
    if (m?.early === true) cell.early_close = true;
    out.push(cell);
  }
  return out;
}

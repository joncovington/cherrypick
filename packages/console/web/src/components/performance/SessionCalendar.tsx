import type { SessionDay } from "@console/shared";
import { weekOf } from "../CalendarHeatmap";
import { fmtCash } from "../../lib/format";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** `16 Nov` from an ISO date. */
function dayMonth(iso: string): string {
  return `${String(Number(iso.slice(8, 10)))} ${MONTHS[Number(iso.slice(5, 7)) - 1]}`;
}

/** The weeks of `days`, oldest first: each its Monday and its five weekdays (undefined where absent). */
export function calendarWeeks(days: SessionDay[]): Array<{ monday: string; cells: Array<SessionDay | undefined>; net: number }> {
  const weeks = new Map<string, Array<SessionDay | undefined>>();
  for (const d of days) {
    const { monday, weekday } = weekOf(d.date);
    if (weekday > 4) continue;
    let cells = weeks.get(monday);
    if (cells === undefined) {
      cells = [undefined, undefined, undefined, undefined, undefined];
      weeks.set(monday, cells);
    }
    cells[weekday] = d;
  }
  return [...weeks.entries()]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([monday, cells]) => ({ monday, cells, net: Math.round(cells.reduce((s, c) => s + (c?.net ?? 0), 0) * 100) / 100 }));
}

function Cell({ d, maxAbs }: { d: SessionDay | undefined; maxAbs: number }) {
  if (d === undefined) return <div className="sc-c sc-none" />;
  const day = String(Number(d.date.slice(8, 10)));
  const half = d.early_close === true ? <span className="sc-half" title="closed early">½</span> : null;
  if (d.holiday === true) {
    return (
      <div className="sc-c sc-off" title={`${d.date}: market closed`}>
        <span className="sc-d">{day}</span>
        <span className="sc-v">closed</span>
      </div>
    );
  }
  if (d.net === undefined) {
    return (
      <div className="sc-c sc-unknown" title={`${d.date}: no record of this session`}>
        <span className="sc-d">
          {day}
          {half}
        </span>
        <span className="sc-v">—</span>
      </div>
    );
  }
  const alpha = d.net === 0 ? 0 : Math.round((18 + 62 * (Math.abs(d.net) / maxAbs)) * 10) / 10;
  const style = alpha > 0 ? { background: `color-mix(in srgb, var(${d.net > 0 ? "--pos" : "--neg"}) ${String(alpha)}%, transparent)` } : undefined;
  return (
    <div className={`sc-c${d.quiet === true ? " sc-quiet" : ""}`} style={style} title={`${d.date}: ${d.quiet === true ? "ran, closed nothing" : fmtCash(d.net)}`}>
      <span className="sc-d">
        {day}
        {half}
      </span>
      <span className="sc-v">{d.quiet === true ? "$0" : fmtCash(d.net)}</span>
    </div>
  );
}

/**
 * An arm's sessions as a calendar: a row a weekday, a column a week, the week's net along the bottom.
 * A session that ran and closed nothing reads $0; a holiday reads closed; an early close carries ½.
 * Display only: the metrics count the sessions with a close (`core.analysis.session_calendar`).
 */
export function SessionCalendar({ days }: { days: SessionDay[] }) {
  const weeks = calendarWeeks(days);
  if (weeks.length === 0) return <p className="muted">no sessions yet</p>;
  const maxAbs = Math.max(...days.map((d) => Math.abs(d.net ?? 0)), 1);
  const ran = days.filter((d) => d.net !== undefined).length;
  const closed = days.filter((d) => d.net !== undefined && d.quiet !== true).length;
  return (
    <>
      <div className="sc-wrap">
        <div className="sc-grid" role="table" aria-label="Closed net by session: a row a weekday, a column a week" style={{ "--sc-weeks": weeks.length } as React.CSSProperties}>
          <div className="sc-hd" />
          {weeks.map((w) => (
            <div key={w.monday} className="sc-hd">
              {dayMonth(w.monday)}
            </div>
          ))}
          {WEEKDAYS.map((name, i) => [
            <div key={name} className="sc-wd">
              {name}
            </div>,
            ...weeks.map((w) => <Cell key={`${w.monday}-${name}`} d={w.cells[i]} maxAbs={maxAbs} />),
          ])}
          <div className="sc-wd">week</div>
          {weeks.map((w) => (
            <div key={`t-${w.monday}`} className={`sc-t${w.net < 0 ? " neg" : w.net > 0 ? " pos" : ""}`}>
              {fmtCash(w.net)}
            </div>
          ))}
        </div>
      </div>
      <p className="muted sc-note">
        {ran} sessions, {closed} with a close. Green deepens with the day&apos;s net; $0 ran and closed nothing; closed: no market; ½: closed early.
      </p>
    </>
  );
}

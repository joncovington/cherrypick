import { useEffect, useRef } from "react";
import type { ModulePerformanceGroup, SessionDay } from "@console/shared";
import { fmtCash } from "../../lib/format";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"];
/** Half a year of weeks: older ones are in the cumulative chart. */
const MAX_WEEKS = 26;

/** Where an arm no longer trading ends its calendar: its retired date, else its last close. */
export function calendarUntil(g: ModulePerformanceGroup): string | null {
  if (g.standing === undefined || g.standing.kind === "trading") return null;
  return g.standing.since ?? g.sessionNets.at(-1)?.[0] ?? null;
}

/** The Monday (an ISO date) of `date`'s week, and its weekday, Monday 0 to Friday 4. */
function weekOf(date: string): { monday: string; weekday: number } {
  const dt = new Date(date + "T00:00:00Z");
  const weekday = (dt.getUTCDay() + 6) % 7;
  dt.setUTCDate(dt.getUTCDate() - weekday);
  return { monday: dt.toISOString().slice(0, 10), weekday };
}

/** `16 Nov` from an ISO date. */
export function dayMonth(iso: string): string {
  return new Date(iso + "T00:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
}

/** The weeks of `days`, oldest first: each its Monday, its five weekdays (undefined where absent) and
 *  its net, null where it has no session with one, and n/r (`unrecorded`, net null) where a day in it
 *  has no net for want of fees. */
export function calendarWeeks(
  days: SessionDay[],
): Array<{ monday: string; cells: Array<SessionDay | undefined>; net: number | null; unrecorded: boolean }> {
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
    .map(([monday, cells]) => {
      const unrecorded = cells.some((c) => c?.unrecorded === true);
      const net =
        !unrecorded && cells.some((c) => c?.net !== undefined)
          ? Math.round(cells.reduce((s, c) => s + (c?.net ?? 0), 0) * 100) / 100
          : null;
      return { monday, cells, net, unrecorded };
    });
}

/** A session the loop ran: a close, $0, part of one, or a close with no net for want of fees. */
function ran(d: SessionDay): boolean {
  return d.net !== undefined || d.partial !== undefined || d.unrecorded === true;
}

/** What a session's cell shows: its class, its figure and its title. */
function shows(d: SessionDay): { cls: string; text: string; title: string } {
  const { net, partial } = d;
  const base =
    d.unrecorded === true
      ? { cls: " sc-nr", text: "n/r", title: "closed a condor whose fees are not recorded, so no net" }
      : net === undefined
        ? partial === undefined
          ? { cls: " sc-unknown", text: "—", title: "no record of this session" }
          : { cls: "", text: "partial", title: "nothing closed" }
        : d.quiet === true
          ? { cls: " sc-quiet", text: "$0", title: "ran, closed nothing" }
          : { cls: "", text: fmtCash(net), title: fmtCash(net) };
  return partial === undefined
    ? base
    : { cls: `${base.cls} sc-partial`, text: base.text, title: `${base.title}; the loop was down ${partial.from}–${partial.to} ET` };
}

export function Cell({
  d,
  maxAbs,
  onPick,
  current = null,
}: {
  d: SessionDay | undefined;
  maxAbs: number;
  onPick?: (date: string) => void;
  /** The session the page shows, ringed. */
  current?: string | null;
}) {
  if (d === undefined) return <div className="sc-c sc-none" />;
  const day = String(Number(d.date.slice(8, 10)));
  if (d.holiday === true) {
    return (
      <div className="sc-c sc-off" title={`${d.date}: market closed`}>
        <span className="sc-d">{day}</span>
        <span className="sc-v">closed</span>
      </div>
    );
  }
  const { net } = d;
  const { cls, text, title } = shows(d);
  const style =
    net === undefined || net === 0
      ? undefined
      : {
          background: `color-mix(in srgb, var(${net > 0 ? "--pos" : "--neg"}) ${String(18 + 62 * (Math.abs(net) / maxAbs))}%, transparent)`,
        };
  // A session the loop ran (a close, $0, or part of one) opens on a click where the page offers one;
  // a holiday or a date nothing is known of does not.
  const opens = onPick !== undefined && ran(d);
  const Tag = opens ? "button" : "div";
  return (
    <Tag
      className={`sc-c${cls}${opens ? " sc-open" : ""}${d.date === current ? " sc-current" : ""}`}
      {...(d.date === current ? { "aria-current": "date" as const } : {})}
      style={style}
      title={`${d.date}: ${title}${opens ? " · open this session" : ""}`}
      {...(opens ? { type: "button" as const, onClick: () => onPick(d.date) } : {})}
    >
      <span className="sc-d">
        {day}
        {d.early_close === true && (
          <span className="sc-half" title="closed early">
            ½
          </span>
        )}
      </span>
      <span className="sc-v">{text}</span>
      {d.held !== undefined && d.held > 0 && <span className="sc-held">● {d.held} held</span>}
    </Tag>
  );
}

/**
 * An arm's sessions as a calendar: a row a weekday, a column a week, the week's net along the bottom.
 * A session that ran and closed nothing reads $0; one the loop was down for part of has a dashed
 * edge (and reads partial where it closed nothing); a holiday reads closed; an early close carries ½.
 * `loopLog` false where the module keeps no log of its runs: a day with no close is then unknown.
 * Display only: the metrics count the sessions with a close (`core.analysis.session_calendar`).
 * `onPick`, where given, makes each session the loop ran (a close, $0, or part of one) a button that
 * opens that session.
 */
export function SessionCalendar({
  days: all,
  until = null,
  loopLog = true,
  onPick,
  weeks: most = MAX_WEEKS,
  current = null,
}: {
  days: SessionDay[];
  until?: string | null;
  loopLog?: boolean;
  onPick?: (date: string) => void;
  /** The newest weeks drawn: half a year unless the page asks for fewer (an arm's page beside its strip). */
  weeks?: number;
  /** The session the page shows (the ladder's day stepper), ringed. */
  current?: string | null;
}) {
  // An arm no longer trading ends at its last day: the loop log is the module's, not the arm's.
  const days = until === null ? all : all.filter((d) => d.date <= until);
  const weeks = calendarWeeks(days).slice(-most);
  // Where the weeks overflow (a phone), it opens on the newest, the ones a reader came for.
  const wrap = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (wrap.current !== null) wrap.current.scrollLeft = wrap.current.scrollWidth;
  }, [weeks.length]);
  if (weeks.length === 0) return <p className="muted">no sessions yet</p>;
  const shown = weeks.flatMap((w) => w.cells).filter((d): d is SessionDay => d !== undefined);
  const maxAbs = Math.max(...shown.map((d) => Math.abs(d.net ?? 0)), 1);
  const sessions = shown.filter(ran).length;
  const closed = shown.filter((d) => (d.net !== undefined && d.quiet !== true) || d.unrecorded === true).length;
  const unrecorded = shown.filter((d) => d.unrecorded === true).length;
  const partial = shown.filter((d) => d.partial !== undefined).length;
  const held = shown.some((d) => (d.held ?? 0) > 0);
  return (
    <>
      <div className="sc-wrap" ref={wrap}>
        <div
          className="sc-grid"
          role="table"
          aria-label="Closed net by session: a row a weekday, a column a week"
          style={{ "--sc-weeks": weeks.length } as React.CSSProperties}
        >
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
            ...weeks.map((w) => <Cell key={`${w.monday}-${name}`} d={w.cells[i]} maxAbs={maxAbs} onPick={onPick} current={current} />),
          ])}
          <div className="sc-wd">week</div>
          {weeks.map((w) => (
            <div key={`t-${w.monday}`} className={`sc-t${w.net === null ? "" : w.net < 0 ? " neg" : w.net > 0 ? " pos" : ""}`}>
              {w.unrecorded ? "n/r" : w.net === null ? "—" : fmtCash(w.net)}
            </div>
          ))}
        </div>
      </div>
      <p className="muted sc-note">
        {loopLog ? `${String(sessions)} sessions, ${String(closed)} with a close.` : `${String(closed)} sessions with a close.`} Green for a
        gain and red for a loss, deeper the larger;{" "}
        {loopLog ? "$0 ran and closed nothing" : "this module keeps no log of its loop's runs, so a session with no close reads —, not $0"};
        closed: no market; ½: closed early.
        {partial > 0 && ` Dashed: the loop was down for part of the session (${String(partial)}).`}
        {held && " ● held: positions open at the close, so a $0 day there was carrying risk, not idle."}
        {unrecorded > 0 && ` n/r: a condor's fees are not recorded, so the session and its week have no net (${String(unrecorded)}).`}
      </p>
    </>
  );
}

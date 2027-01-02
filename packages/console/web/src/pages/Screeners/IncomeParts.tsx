/** The pieces the income-list tabs share: the bar of what each filter hides with its switches, the reasons no
 *  row was built, the day stepper and the name search. They place counts and words, and decide nothing. */
import { useEffect, useRef, type ReactNode } from "react";
import type { ListRefresh } from "@console/shared";
import { WarnChip } from "../../components/WarnChip";
import { clock12 } from "../../lib/earningsToday";
import { fmtCount } from "../../lib/format";
import { at12, shortDay } from "../Earnings/EarningsParts";
import { dayLabel } from "../Meic/SummarySlide";

export function Layout({ children }: { children: ReactNode }) {
  return <div className="pf-layout pf-plain pa-layout mt-layout pk-layout">{children}</div>;
}

export function Empty({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="po-none">
      <b>{title}</b>
      <p>{children}</p>
    </div>
  );
}

export interface Reason {
  id: string;
  label: string;
  why: string;
  hidden: number;
  /** Names it would hide that are showing: said while its switch is off. */
  marked: number;
  on: boolean;
  /** Said in place of that count, for a reason that is no switch. */
  off?: string;
  control: ReactNode;
}

export function Switch({ label, on, onChange }: { label: string; on: boolean; onChange: (on: boolean) => void }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={`hide: ${label}`} className="fs-switch" onClick={() => onChange(!on)}>
      <span className="fs-track" aria-hidden="true" />
    </button>
  );
}

/** Every row on the day's list as one bar, the shown ones first, beside why the rest are hidden. */
export function FunnelBody({
  shown,
  total,
  noun,
  lead,
  reasons,
  children,
}: {
  shown: number;
  total: number;
  /** What a count counts: "Names", "Setups". */
  noun: string;
  lead: ReactNode;
  reasons: Reason[];
  children?: ReactNode;
}) {
  return (
    <div className="pk-funnel">
      <div>
        {lead}
        <div className="pk-bar" role="img" aria-label={`${shown} of ${total} shown`}>
          {shown > 0 ? <i className="is-shown" style={{ flexGrow: shown }} /> : null}
          {reasons.map((r, i) =>
            r.hidden > 0 ? <i key={r.id} className={`is-r${i}`} style={{ flexGrow: r.hidden }} title={`${r.label}: ${r.hidden}`} /> : null,
          )}
        </div>
        <ul className="mt-legend" aria-label="legend">
          <li>
            <i className="pk-key is-shown" />
            shown
          </li>
          <li>
            <i className="pk-key is-r1" />
            hidden, by the reason beside it
          </li>
        </ul>
        {children}
      </div>
      <div>
        <div className="pk-why-head" aria-hidden="true">
          <span />
          <span>Hidden because</span>
          <span>{noun}</span>
          <span>Hide</span>
        </div>
        <ul className="pk-why">
          {reasons.map((r, i) => (
            <li key={r.id}>
              <i className={`pk-key ${r.on ? `is-r${i}` : "is-off"}`} />
              <span title={r.why}>{r.label}</span>
              <span className={`pk-n ${r.on ? "" : "muted"}`}>{r.on ? fmtCount(r.hidden) : (r.off ?? `${fmtCount(r.marked)} shown`)}</span>
              {r.control}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

/** Why the rest of the names have no row, the largest count first; a reason with no words here shows as written. */
export function Drops({
  dropped,
  words,
  why = {},
}: {
  dropped: Record<string, number>;
  words: Record<string, string>;
  /** More on a reason, in its hover. */
  why?: Record<string, string>;
}) {
  const rows = Object.entries(dropped).sort((a, b) => b[1] - a[1]);
  const most = rows[0]?.[1] ?? 0;
  if (rows.length === 0) return null;
  return (
    <ul className="pk-drops">
      {rows.map(([reason, n]) => (
        <li key={reason}>
          <span title={why[reason]}>{words[reason] ?? reason}</span>
          <i>
            <i style={{ width: `${Math.max(1, (n / most) * 100)}%` }} />
          </i>
          <b>{fmtCount(n)}</b>
        </li>
      ))}
    </ul>
  );
}

/* --- a list refreshed during the day ------------------------------------------------------ */

interface Refreshable {
  day: string | null;
  days: string[];
  chainTakenAt: string | null;
  refresh?: ListRefresh | null;
}

/** 13:45 as 1:45: the lists are read in market hours, so the half of the day needs no saying. */
const hour = (at: string) => clock12(at).replace(/ [AP]M$/, "");
const spoken = (at: string[]) =>
  at.length < 2 ? at.map(hour).join("") : `${at.slice(0, -1).map(hour).join(", ")} and ${hour(at[at.length - 1]!)}`;

/** The days the stepper walks: the recorded ones, and the refreshed day in front of them. */
export const stepDays = (d: Refreshable): string[] => (d.refresh?.day != null ? [d.refresh.day, ...d.days] : d.days);

/** In place of what fits the account, on a refreshed list, which nothing has judged. */
export const accountLater = (refresh: ListRefresh): string =>
  // Another day's list is replaced by today's, never checked.
  refresh.record === null || !refresh.current
    ? "nothing has checked this day against your account"
    : refresh.record.overdue
      ? "not checked against your account"
      : `checked against your account after ${clock12(refresh.record.built)}`;

/** Said beside the prices: that the list is read again today, or that two reads in a row brought nothing.
 *  `later` is what the recorded list adds to this tab. */
export function RefreshChip({ data, later }: { data: Refreshable; later: string }) {
  const r = data.refresh;
  if (r == null) return null;
  if (r.late !== null) {
    const which = r.late.slots.length === 2 ? `The ${spoken(r.late.slots)} refreshes` : "The last two refreshes";
    const from = r.current && data.chainTakenAt ? at12(data.chainTakenAt).replace(/ [AP]M$/, "") : data.day ? shortDay(data.day) : null;
    return (
      <WarnChip label="refresh is late" title="Two refreshes brought nothing">
        <p>
          {which} did not finish{from === null ? "" : `, so these prices are from ${from}`}.
        </p>
        {r.next || r.record ? (
          <p>
            {r.next ? `The next one is due at ${hour(r.next)}. ` : ""}
            {r.record && !r.record.overdue ? `The list for the record at ${clock12(r.record.built)} does not depend on them.` : ""}
          </p>
        ) : null}
      </WarnChip>
    );
  }
  if (!r.shown) return null;
  if (r.record === null)
    return (
      <WarnChip tone="plain" label="refreshed list" title="Not the list for the record">
        <p>There is no list for the record for this day, so the page shows the last one read during the day.</p>
        <p>Nothing has checked it against your account, and a later day will not keep it.</p>
      </WarnChip>
    );
  return (
    <WarnChip tone="plain" label="today so far" title="Refreshed through the day">
      <p>
        {r.times.length > 0
          ? r.next
            ? `The list is read again at ${spoken(r.times)}.`
            : `The last read of the day was due at ${hour(r.times[r.times.length - 1]!)}.`
          : "This list was read during the day."}
      </p>
      <p>
        {r.record.overdue
          ? `The list kept for the record was due at ${clock12(r.record.built)} and is not here. If it is built it replaces this one. `
          : `The list kept for the record is read at ${hour(r.record.read)} and replaces this one at ${clock12(r.record.built)}. `}
        {r.record.overdue ? "" : later}
      </p>
    </WarnChip>
  );
}

/** When the prices were read, on every list: an old price is the one thing that is never left out. */
export function PricedChip({ data }: { data: Refreshable }) {
  if (!data.chainTakenAt || data.day === null) return null;
  return (
    <WarnChip label={`priced ${shortDay(data.day)}, ${at12(data.chainTakenAt)}`} title="Not a live price">
      <p>
        {data.refresh?.shown ? "These prices were read during the day." : "These are the afternoon reading’s prices."} Get a new one before
        you send an order.
      </p>
    </WarnChip>
  );
}

/** The day the list was built, newest first in `days`; null means the newest. */
export function DayStep({ days, day, onDay }: { days: string[]; day: string; onDay: (day: string | null) => void }) {
  const at = days.indexOf(day);
  const go = (i: number) => onDay(i === 0 ? null : days[i]!);
  return (
    <span className="mt-day">
      <button type="button" aria-label="previous session" disabled={at >= days.length - 1} onClick={() => go(at + 1)}>
        ‹
      </button>
      <select aria-label="session" value={day} onChange={(e) => go(days.indexOf(e.target.value))}>
        {days.map((d) => (
          <option key={d} value={d}>
            {dayLabel(d)}
          </option>
        ))}
      </select>
      <button type="button" aria-label="next session" disabled={at <= 0} onClick={() => go(at - 1)}>
        ›
      </button>
    </span>
  );
}

export function FindName({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <input
      className="pk-find"
      type="search"
      placeholder="Find a name"
      aria-label="Find a name"
      value={value}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}

/** Where the picked trade sits under the list (a phone), a press on a row brings it into view. Call the
 *  returned function on the press, before `pick` changes. */
export function useTradeJump(pick: string | null): () => void {
  const jump = useRef(false);
  useEffect(() => {
    if (!jump.current) return;
    jump.current = false;
    const el = document.querySelector(".pk-trade");
    if (el && el.getBoundingClientRect().top > window.innerHeight * 0.6) el.scrollIntoView({ block: "start" });
  }, [pick]);
  return () => {
    jump.current = true;
  };
}

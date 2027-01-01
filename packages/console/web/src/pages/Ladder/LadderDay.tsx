import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import type { TradingMode } from "@console/shared";
import { usePopover } from "../../lib/useModalDialog";
import { CardWait } from "../../components/CardWait";
import { useModulePerformance } from "../../lib/api";
import { useLadderLogin } from "../../lib/ladderLogin";
import { SessionCalendar } from "../../components/performance/SessionCalendar";
import { armWords } from "../../lib/ladderWords";
import { longDate } from "./ladderDayWords";

/** The session the ladder's tabs show: `?day=`, the arrows beside it and the calendar the date opens. */

/** The session the tab shows: `?day=` when it names one, else the latest the module holds. */
export function useDayParam(): string | null {
  const [params] = useSearchParams();
  const raw = params.get("day");
  return raw !== null && /^\d{4}-\d{2}-\d{2}$/.test(raw) ? raw : null;
}

/** The same page at another session: `?day=` set (or dropped for the latest), every other query kept. */
function dayHref(search: string, d: string | null): string {
  const next = new URLSearchParams(search);
  if (d === null) next.delete("day");
  else next.set("day", d);
  const q = next.toString();
  return q === "" ? "?" : `?${q}`;
}

type Sessions = { prev: string | null; next: string | null; latest: string | null };

/** Two links and the date: stepping changes only which session the page reads. Where a `calendar` is
 *  given, the date is a button that opens it (a session picked there is the page's `?day=`). */
export function DayStepper({
  sessions,
  date,
  calendar,
}: {
  sessions: Sessions | undefined;
  date: string | null;
  calendar?: (close: () => void) => ReactNode;
}) {
  const { search } = useLocation();
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const pop = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  // The popover joins the layer stack: Esc closes it alone and hands focus back to the date, a press
  // outside it (and not on a dialog opened over it) closes it, and the j/k shortcuts stand aside.
  usePopover(wrap, open, () => setOpen(false), { returnTo: trigger });
  useEffect(() => {
    if (open) pop.current?.focus();
  }, [open]);
  // The close button and a pick are not Esc: they hand focus back to the date themselves.
  const dismiss = () => {
    setOpen(false);
    trigger.current?.focus();
  };
  const prev = sessions?.prev ?? null;
  const next = sessions?.next ?? null;
  const step = (to: string | null, label: string, glyph: string) =>
    to === null ? (
      <span className="ld-step ld-step-off" aria-disabled="true" aria-label={label}>
        {glyph}
      </span>
    ) : (
      <Link className="ld-step" to={dayHref(search, to === sessions?.latest ? null : to)} replace aria-label={label}>
        {glyph}
      </Link>
    );
  const day = (
    <span>
      {date === null ? "—" : longDate(date)}
      {calendar !== undefined && " ▾"}
    </span>
  );
  return (
    <div className="ld-stepper-wrap" ref={wrap}>
      <nav className="ld-stepper" aria-label="session">
        {step(prev, "Previous session", "‹")}
        {calendar === undefined ? (
          <div className="ld-step-day">{day}</div>
        ) : (
          <button
            type="button"
            ref={trigger}
            className="ld-step-day"
            aria-expanded={open}
            aria-haspopup="dialog"
            aria-label="Pick a session"
            onClick={() => setOpen((o) => !o)}
          >
            {day}
          </button>
        )}
        {step(next, "Next session", "›")}
      </nav>
      {open && calendar !== undefined && (
        <div className="ld-cal-pop" role="dialog" aria-label="Pick a session" ref={pop} tabIndex={-1}>
          {calendar(dismiss)}
        </div>
      )}
    </div>
  );
}

/** The live tabs' stepper. The calendar's daily net comes from core's performance read, which knows the main
 *  account's ledger alone, so a further account steps by the arrows: never the main account's money there. */
export function LiveDayStepper({ sessions, date, arm }: { sessions: Sessions; date: string; arm: string | null }) {
  const login = useLadderLogin();
  return (
    <DayStepper
      sessions={sessions}
      date={date}
      calendar={
        login === null ? (close) => <DayCalendar arm={arm} date={date} latest={sessions.latest} close={close} mode="live" /> : undefined
      }
    />
  );
}

/** The arm's sessions as a calendar to pick a day from: its closed net per session (core's own
 *  `calendar`, the arm page's), this day ringed. A session picked becomes `?day=`. */
export function DayCalendar({
  arm,
  date,
  latest,
  close,
  mode = "paper",
}: {
  arm: string | null;
  date: string;
  latest: string | null;
  close: () => void;
  /** Which ledger's sessions: the live arm's under Live, never paper's. */
  mode?: TradingMode;
}) {
  const perf = useModulePerformance("ladder", "current", mode);
  const navigate = useNavigate();
  const { search } = useLocation();
  const group = arm === null ? undefined : perf.data?.groups.find((g) => g.tag === arm);
  return (
    <>
      <div className="ld-cal-head">
        <strong>Sessions · {arm === null ? "no arm" : armWords(arm)}</strong>
        <span className="muted">closed net</span>
        <button type="button" className="btn btn-quiet ld-cal-close" aria-label="Close" onClick={close}>
          ×
        </button>
      </div>
      {perf.data === undefined ? (
        <CardWait shape="lines" rows={2} />
      ) : group?.calendar === undefined ? (
        <p className="muted">No calendar for this arm: step with the arrows.</p>
      ) : (
        <SessionCalendar
          days={group.calendar}
          weeks={8}
          current={date}
          onPick={(d) => {
            close();
            void navigate(dayHref(search, d === latest ? null : d), { replace: true });
          }}
        />
      )}
    </>
  );
}

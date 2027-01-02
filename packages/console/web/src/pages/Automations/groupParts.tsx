/** The pieces the Groups tab's cards share: what the reads hold for each automation, the figures as they stand
 *  saved, the bars of risk, and the dialog. No figure is worked out here: each is the module's or the server's. */
import { useId, type ReactNode } from "react";
import type { AutomationState, AutomationsGroupsRead, AutomationsLine, AutomationsOpenMark, GroupsEditMember } from "@console/shared";
import { ModalShell } from "../../components/ModalShell";
import { useAutomationsPerformance, useGroupUnits } from "../../lib/api";
import { fmtFrac, plural } from "../../lib/format";
import { NR } from "../Earnings/EarningsParts";
import { Cash } from "../Meic/SummarySlide";
import { LockedSwitch, Toggle } from "./Toggle";
import { money } from "./groupLimits";

/** The address's word for the automations in no group. */
export const NO_GROUP = "_none";

export const groupAddress = (group: string | null, automation?: string): string =>
  `/automations/groups?group=${encodeURIComponent(group ?? NO_GROUP)}${automation === undefined ? "" : `&automation=${encodeURIComponent(automation)}`}`;

export const NONE = <span className="muted">none</span>;
const WAIT = <span className="muted">…</span>;

/** The five states an automation can be in, each with the color every bar and legend gives it. */
export const STATES: Array<{ id: AutomationState; cls: string; label: string; why: string }> = [
  { id: "on", cls: "is-on", label: "Trading", why: "Its group is on, its own switch is on, and its first day has come." },
  { id: "waiting", cls: "is-waiting", label: "Waiting for its first day", why: "Switched on. It joins on that day." },
  { id: "off_group", cls: "is-off_group", label: "Its group is off", why: "Its own switch is on, so it starts when the group does." },
  { id: "off_own", cls: "is-off_own", label: "Its own switch is off", why: "Everything saved in the builder starts this way." },
  { id: "retired", cls: "is-retired", label: "Retired", why: "Taken out of use. Its record is kept." },
];

export type ReadState = "wait" | "failed" | "ready";

export interface GroupReads {
  units: AutomationsGroupsRead | undefined;
  unitsState: ReadState;
  unitsError: string | null;
  lines: Record<string, AutomationsLine>;
  open: Record<string, AutomationsOpenMark>;
  linesState: ReadState;
}

/** The two reads the tab's figures come from: each group as one, and each automation's own line. */
export function useGroupReads(): GroupReads {
  const u = useGroupUnits();
  const p = useAutomationsPerformance();
  const error = u.data?.error ?? (u.isError && u.data === undefined ? "The console did not answer." : null);
  return {
    units: error === null ? u.data : undefined,
    unitsState: error !== null ? "failed" : u.data === undefined ? "wait" : "ready",
    unitsError: error,
    lines: p.data?.arms ?? {},
    open: p.data?.open ?? {},
    linesState: p.data !== undefined ? "ready" : p.isError ? "failed" : "wait",
  };
}

/** What stands where a figure would while its read is out, or after it failed; null once it is in. */
const pending = (s: ReadState): ReactNode | null => (s === "wait" ? WAIT : s === "failed" ? NR : null);

/** Closed net, as the module adds it up, over how many trades. */
export function ClosedCell({ line, state }: { line: AutomationsLine | undefined; state: ReadState }) {
  const n = line?.trades ?? 0;
  return (
    <span className="ag-fig" data-label="Closed net">
      {pending(state) ?? (n === 0 ? NONE : <Cash v={line!.net} />)}
      {state === "ready" && n > 0 ? <small>{plural(n, "trade")}</small> : null}
    </span>
  );
}

/** What is held open, at the middle price; n/r when one of them has no price yet, never a part of the sum. */
export function OpenCell({ open, state }: { open: AutomationsOpenMark | null | undefined; state: ReadState }) {
  const n = open?.positions ?? 0;
  return (
    <span className="ag-fig" data-label="Open now">
      {pending(state) ?? (n === 0 ? NONE : <Cash v={open!.marked} />)}
      {state === "ready" && n > 0 ? <small>{plural(n, "trade")}</small> : null}
    </span>
  );
}

/** The most held at risk in a day, as a bar of what it is allowed where it has a limit. */
export function RiskCell({
  peak,
  limit,
  share,
  without,
  state,
}: {
  peak: number | null | undefined;
  limit: number | null | undefined;
  /** The module's own fraction of the limit. */
  share: number | null | undefined;
  /** What to say beside a peak with no limit: "no cap", "no share". */
  without: string;
  state: ReadState;
}) {
  const held = pending(state);
  if (held !== null) return <span className="ag-risk">{held}</span>;
  if (peak === null || peak === undefined) return <span className="ag-risk muted">nothing held yet</span>;
  if (limit === null || limit === undefined)
    return (
      <span className="ag-risk">
        <small>
          {dollars(peak)}
          {without && `, ${without}`}
        </small>
      </span>
    );
  return (
    <span className="ag-risk">
      <i className="ag-track">
        <i className={(share ?? 0) > 1 ? "is-over" : undefined} style={{ width: `${Math.min(100, (share ?? 0) * 100)}%` }} />
      </i>
      <small title={share === null || share === undefined ? undefined : `${fmtFrac(share, 0)} of it`}>
        {dollars(peak)} of {dollars(limit)}
      </small>
    </span>
  );
}

/** Whole dollars, as a size and not a result: no sign and no color. */
export const dollars = (v: number): string => money(Math.round(v));

export function OwnSwitch({
  m,
  on,
  onChange,
}: {
  m: GroupsEditMember;
  /** Its own switch under the draft. */
  on: boolean;
  onChange: (on: boolean) => void;
}) {
  if (m.retired || m.state === "retired") return <LockedSwitch />;
  return <Toggle on={on} label={`${m.name}: its own switch`} pending={on !== m.enabled} onChange={onChange} />;
}

export function Box({ kick, title, onClose, children }: { kick: string; title: string; onClose: () => void; children: ReactNode }) {
  const id = useId();
  return (
    <ModalShell wrap="help-wrap" scrim="help-scrim" className="help-box ag-box" labelledBy={id} onClose={onClose}>
      <div className="help-head">
        <div>
          <div className="help-kick">{kick}</div>
          <h3 id={id} className="help-title">
            {title}
          </h3>
        </div>
        <button type="button" className="help-x" aria-label="Close" onClick={onClose}>
          ×
        </button>
      </div>
      <div className="help-body">{children}</div>
    </ModalShell>
  );
}

/** One labelled line of a form. */
export function Field({ id, label, about, children }: { id?: string; label: string; about?: string; children: ReactNode }) {
  return (
    <div className="ag-field">
      {id === undefined ? (
        <span title={about}>{label}</span>
      ) : (
        <label htmlFor={id} title={about}>
          {label}
        </label>
      )}
      <div>{children}</div>
    </div>
  );
}

/** A number typed: blank is none (undefined), and anything that is not a number above 0 is refused (null). */
export function amount(text: string): number | undefined | null {
  const t = text.trim().replace(/[$,%\s]/g, "");
  if (t === "") return undefined;
  const n = Number(t);
  return Number.isFinite(n) && n > 0 ? n : null;
}

/** A box for a number, staged when it is left or on Enter; what cannot be read stages nothing and is put back. */
export function NumberBox({
  id,
  label,
  value,
  read,
  onSet,
  narrow = false,
  whole = false,
}: {
  id: string;
  label?: string;
  value: number | undefined;
  read: (text: string) => number | undefined | null;
  onSet: (v: number | undefined) => void;
  narrow?: boolean;
  whole?: boolean;
}) {
  const shown = value === undefined ? "" : value.toLocaleString("en-US", { maximumFractionDigits: 2 });
  return (
    <input
      key={shown}
      id={id}
      className={narrow ? "ctl is-narrow" : "ctl"}
      type="text"
      inputMode={whole ? "numeric" : "decimal"}
      aria-label={label}
      defaultValue={shown}
      onBlur={(e) => {
        const v = read(e.currentTarget.value);
        if (v === null) e.currentTarget.value = shown;
        else if (v !== value) onSet(v);
        else e.currentTarget.value = shown;
      }}
      onKeyDown={(e) => {
        if (e.key === "Enter") e.currentTarget.blur();
      }}
    />
  );
}

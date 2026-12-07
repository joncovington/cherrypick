import { Link } from "react-router-dom";
import type { ChangeRow, ChangesModule } from "@console/shared";
import { useModuleChanges } from "../../lib/api";
import { fmtMoney, plural } from "../../lib/format";
import { readingWords } from "../changes/ChangesSlide";

/**
 * An arm against what it is read against, in one line per row of the changes read (`core.changes`):
 * the gap per trade or per session with its interval, the sessions, the reading and how far a decision
 * is, then a link to the change under test. A base (a control) says who is read against it instead.
 * The same read the changes tab makes; it computes no figure.
 */

/** Whether `name` is a control: other arms are read against it and it has no row of its own (calendars
 *  keeps one per weekday, `friday:control`). Before the changes read lands, the name says. */
export function isControl(name: string, rows: ChangeRow[] | undefined): boolean {
  if (rows === undefined) return name === "control" || name.endsWith(":control");
  return rows.some((r) => r.against === name) && !rows.some((r) => r.arm === name);
}

/** What a base's page says: the arms read against it by name (a module's control, or the strategy a
 *  variant is read against), or that it is the control before the changes read lands. */
export function baseWords(name: string, rows: ChangeRow[] | undefined): string {
  const against = (rows ?? []).filter((r) => r.against === name).map((r) => r.name);
  if (against.length === 0) return "This is the control: the module's other arms are read against it.";
  return `Read against it: ${against.join(", ")}. It has no row of its own.`;
}

export interface ControlLine {
  lead: string;
  /** The gap with its interval, drawn in its sign's colour; null before a paired session. */
  gap: string | null;
  tone: "pnl-pos" | "pnl-neg" | "";
  tail: string;
}

/** The arm's rows from the changes reader, one line each: the gap per record (or per session, as the
 *  row is read), its interval, the sessions, the reading and how far a decision is. */
export function controlLines(rows: ChangeRow[], arm: string, unit: string): ControlLine[] {
  return rows
    .filter((r) => r.arm === arm)
    .map((r) => {
      const lead = r.kind === "arm" ? `Against ${r.against}` : `${r.name}, against its one held-out test`;
      const g = r.gap;
      const perTrade = r.basis === "per_trade" && g?.per_trade != null;
      const v = g === null ? null : perTrade ? g.per_trade : g.per_session;
      const ci = g === null ? null : perTrade ? g.per_trade_ci : g.per_session_ci;
      if (v === null) return { lead, gap: null, tone: "", tail: `no paired session yet, ${readingWords(r)}.` };
      const n = r.sessions_to_decision;
      const decision =
        r.reading !== "leaning" && r.reading !== "too_early"
          ? ""
          : n === null
            ? "; a decision is out of reach"
            : `; ${plural(n, "more session")} to a decision`;
      return {
        lead,
        gap: `${fmtMoney(v)} per ${perTrade ? unit : "session"}${ci ? ` [${fmtMoney(ci[0])}, ${fmtMoney(ci[1])}]` : ""}`,
        tone: v < 0 ? "pnl-neg" : v > 0 ? "pnl-pos" : "",
        tail: `${r.sessions === null ? "" : ` over ${plural(r.sessions, "session")}`}, ${readingWords(r)}${decision}.`,
      };
    });
}

export function ControlLines({
  module,
  name,
  unit,
  base,
}: {
  module: ChangesModule;
  name: string;
  /** The module's word for one record (`recordUnit`), for a gap read per record. */
  unit: string;
  /** The words for a base, or null for an arm read against one. Omitted, the changes read decides
   *  (`isControl`, `baseWords`). */
  base?: string | null;
}) {
  const q = useModuleChanges(module);
  const rows = q.data?.rows;
  const words = base !== undefined ? base : isControl(name, rows) ? baseWords(name, rows) : null;
  if (words !== null) return <p className="muted ar-line">{words}</p>;
  if (q.data === undefined) {
    return <p className="muted ar-line">Against control: {q.isError ? "could not read the changes." : "reading the changes…"}</p>;
  }
  if (q.data.error !== null) return <p className="muted ar-line">Against control: {q.data.error}</p>;
  const lines = controlLines(q.data.rows, name, unit);
  const withheld = q.data.withheld;
  const hidden = withheld > 0 && (
    <p className="muted ar-line">
      {withheld} declared {withheld === 1 ? "item is" : "items are"} not shown: {withheld === 1 ? "its run is" : "their runs are"} licensed,
      and licensed results are hidden now.
    </p>
  );
  if (lines.length === 0)
    return (
      <>
        <p className="muted ar-line">Nothing is under test for it.</p>
        {hidden}
      </>
    );
  return (
    <>
      {lines.map((l, i) => (
        <p key={i} className="muted ar-line">
          {l.lead}: {l.gap !== null && <b className={l.tone}>{l.gap}</b>}
          {l.tail}
          {i === lines.length - 1 && (
            <>
              {" "}
              <Link to={`/${module}/changes`}>the change under test ›</Link>
            </>
          )}
        </p>
      ))}
      {hidden}
    </>
  );
}

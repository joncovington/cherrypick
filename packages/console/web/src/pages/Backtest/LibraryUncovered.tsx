import type { LibraryFix, LibraryUncovered, LibraryUncoveredBoard, LibraryUncoveredNeed } from "@console/shared";

/**
 * Backtest → library → Not covered: each candidate whose screen was refused because our data did not
 * cover a backtest of it, read through `/api/backtest/library/uncovered` (the orchestrator's
 * `library_uncovered`, which asks the screen script how each stands now). Each uncovered need is in the
 * Builder's words with its possible fixes as the server sent them. Read only: nothing here queues a fetch
 * or a requeue. The orchestrator's `library-requeue` job screens a candidate again once it is covered.
 */

/** A need as the Builder's suggestion line words it: field, expiry class, cadence. */
export function needWords(n: LibraryUncoveredNeed): string {
  return `${n.field}${n.expiry ? ` (${n.expiry})` : ""}${n.cadence ? ` at ${n.cadence}` : ""}`;
}

const span = (first: string | null, last: string | null) =>
  first && last ? `${first} to ${last}` : first ? `from ${first}` : last ? `through ${last}` : "";

/** One fix in words. A fix is listed, never started. */
export function fixWords(f: LibraryFix): string {
  switch (f.kind) {
    case "add_to_full_set": {
      const e = f.estimate;
      if (!e) return `Add ${f.symbol} to the full set: a vendor fetch, from the Hand-built tab or by hand.`;
      const total = Object.entries(e.requests)
        .filter(([k]) => k !== "sessions")
        .reduce((a, [, v]) => a + v, 0);
      const cap = e.within_cap ? "within one click's cap" : `more than one click adds (${e.cap_sessions} sessions)`;
      return `Add ${f.symbol} to the full set: about ${total.toLocaleString("en-US")} vendor requests over ${e.requests["sessions"] ?? 0} sessions from ${e.from}, ${cap}.`;
    }
    case "nearest_store":
      return `Nearest store: ${f.source ?? "?"}${span(f.first, f.last) ? ` holds ${span(f.first, f.last)}` : ""}${f.why ? ` (${f.why})` : ""}.`;
    case "monthly_candidate":
      return `Monthlies are covered by ${f.licensed ? "the licensed store " : ""}${f.source ?? "?"}${span(f.first, f.through) ? ` ${span(f.first, f.through)}` : ""}: a monthly-expiry version would be a new candidate.`;
    case "no_store":
      return `No store holds it: ${f.why}.`;
    case "none_known":
      return "No fix known.";
  }
}

/** Where a candidate stands now, in words. */
export function stateWords(c: LibraryUncovered): string {
  switch (c.state) {
    case "not_covered":
      return "still not covered";
    case "covered":
      return "covered now: queued again at the next requeue";
    case "planned":
      return "planned since";
    case "screened":
      return "screened since";
    case "refused":
      return `refused: ${c.why ?? "?"}`;
    default:
      return "could not be checked";
  }
}

function Need({ n }: { n: LibraryUncoveredNeed }) {
  return (
    <div className="lib-card-pt" data-need={n.field}>
      <b>{needWords(n)}</b>
      <ul className="lib-fixes">
        {n.fixes.map((f, i) => (
          <li key={i} data-fix={f.kind}>
            {fixWords(f)}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Candidate({ c }: { c: LibraryUncovered }) {
  return (
    <div className="lib-card" data-state={c.state ?? "unknown"}>
      <div className="lib-card-head">
        <b>{c.title ?? `${c.batch}-${c.candidate}`}</b>
        <span className="muted lib-sm">
          {c.symbol ? `${c.symbol} · ` : ""}batch {c.batch} · {c.candidate} · task {c.task}
          {c.failure === "dismissed" ? " · dismissed" : ""}
        </span>
        <span className={c.state === "covered" ? "chip chip-ok" : "chip muted"}>{stateWords(c)}</span>
      </div>
      {c.state === "not_covered" ? (c.needs ?? []).map((n) => <Need key={n.field} n={n} />) : null}
    </div>
  );
}

export function UncoveredList({ board }: { board: LibraryUncoveredBoard }) {
  const n = board.candidates.length;
  return (
    <div className="lib-uncovered">
      {board.errors.map((e) => (
        <p key={e.batch} className="pnl-neg lib-sm">
          Batch {e.batch} could not be checked: {e.error}
        </p>
      ))}
      {n === 0 ? (
        <p className="muted">No candidate is waiting on data: every screen our data refused has run again or been resolved.</p>
      ) : (
        board.candidates.map((c) => <Candidate key={`${c.batch}-${c.candidate}`} c={c} />)
      )}
      <p className="muted lib-sm lib-foot">
        A screen refused because our data did not cover it counted no try. Once our data covers it, the library-requeue job screens it again
        within the hour. The fixes are listed, never started: adding an underlying to the full set spends vendor requests, so it is the
        Builder’s capped click or the full set’s script by hand.
      </p>
    </div>
  );
}

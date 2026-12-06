import { useState } from "react";
import { MECHANISM_MAX } from "@console/shared";

/**
 * Declare from a Builder result (#1772): the person types the mechanism, one sentence on why the
 * item might hold, and the orchestrator writes the register row with it. What was declared is shown
 * by its register item number, the drafted row behind a fold.
 */
export function DeclareButton({ id, busy, onDeclare }: { id: string; busy: boolean; onDeclare: (id: string, mechanism: string) => void }) {
  const [open, setOpen] = useState(false);
  const [mechanism, setMechanism] = useState("");
  if (!open) {
    return (
      <button type="button" className="btn" disabled={busy} onClick={() => setOpen(true)}>
        Declare
      </button>
    );
  }
  const words = mechanism.trim();
  return (
    <form
      className="builder-declare"
      onSubmit={(e) => {
        e.preventDefault();
        if (words) onDeclare(id, words);
      }}
    >
      <label>
        <span className="muted">Why might it hold? One sentence, words only.</span>
        <input type="text" value={mechanism} maxLength={MECHANISM_MAX} onChange={(e) => setMechanism(e.target.value)} autoFocus />
      </label>
      <button type="submit" className="btn" disabled={busy || !words}>
        Declare
      </button>
      <button type="button" className="btn btn-quiet" onClick={() => setOpen(false)}>
        Cancel
      </button>
    </form>
  );
}

/**
 * Each declared item with its register item number. One that is in its result and not yet in the
 * register (the register write failed) offers Declare again, which writes the row from the stored draft.
 */
export function DeclaredItems<R extends { id: string; declaration?: unknown }>({
  rows,
  label,
  items,
  busy,
  onDeclare,
}: {
  rows: R[];
  label: (r: R) => string;
  items: Record<string, number> | undefined;
  busy: boolean;
  onDeclare: (id: string, mechanism: string) => void;
}) {
  return (
    <>
      {rows.map((r) => {
        const item = items?.[r.id];
        return (
          <div key={r.id} className="builder-idea-declared">
            {item !== undefined ? (
              <p>
                {label(r)} is declared as <strong>item {item}</strong>: its row is in the register, and its card on the studies board.
              </p>
            ) : (
              <div className="builder-idea-head">
                <span>{label(r)} is declared in its result, not yet in the register.</span>
                <DeclareButton id={r.id} busy={busy} onDeclare={onDeclare} />
              </div>
            )}
            <details className="builder-idea-declaration">
              <summary>The row as drafted</summary>
              <pre>{JSON.stringify(r.declaration, null, 2)}</pre>
            </details>
          </div>
        );
      })}
    </>
  );
}

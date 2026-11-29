import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import type { VariantBatch, VariantBatches, VariantRow } from "@console/shared";
import { builderSuggestVariants, useVariantBatch, useVariantBatches, variantDeclare, variantHoldout } from "../../lib/api";
import { fmtMoney } from "../../lib/format";
import { useFeatures } from "../../lib/useFeatures";
import { heldOutUsed } from "./BuilderIdeas";
import { RowAction, gridRowState, plateauWords } from "./BuilderGrid";

/**
 * The advisor's variants (#1548): up to five changes to one saved automation, proposed by a model that
 * read the automation's rules and what was already tried on it, never a figure from a run. Each is
 * replayed beside the automation over its newest long Builder run and read by the settings grid's
 * rules, every variant already tried on that run in the count. A survivor is a reason to declare it and
 * test it once on the later sessions; a pass there is a reason to try it in paper, never a verdict. The
 * page shows the model's words and the module's scores, and writes nothing but the two the grid has.
 * It shares the grid's layout, classes and row actions.
 */

/** A change in words, key by key: a merge patch over the automation's settings, a list replaced whole. */
export function changeWords(diff: Record<string, unknown> | null): string {
  if (!diff) return "no change recorded";
  return Object.entries(diff)
    .map(([key, value]) => {
      if (value === null) return `${key}: removed`;
      if (Array.isArray(value)) return `${key}: ${value.length} ${key === "legs" ? (value.length === 1 ? "leg" : "legs") : "items"}, replaced whole`;
      if (typeof value === "object") {
        const parts = Object.entries(value as Record<string, unknown>).map(([k, v]) => `${k} ${v === null ? "removed" : JSON.stringify(v)}`);
        return `${key}: ${parts.join(", ")}`;
      }
      return `${key}: ${JSON.stringify(value)}`;
    })
    .join("; ");
}

/** The two rows a batch runs as, said plainly: the model's call, then the replay that waits on it. */
function taskWords(part: "ask" | "replay", status: string): string {
  const what = part === "ask" ? "asking the model" : "replaying its variants";
  return status === "queued" && part === "replay" ? `${what}, after the model answers` : `${what} · ${status}`;
}

export function VariantList({ data, onOpen }: { data: VariantBatches; onOpen: (id: string) => void }) {
  const live = data.tasks.filter((t) => t.status === "queued" || t.status === "running");
  const failed = data.tasks.filter((t) => t.status === "failed");
  return (
    <div className="builder-ideas" data-batches={data.batches.length}>
      {live.map((t) => (
        <p key={t.id ?? `${t.batch}-${t.part}`} className="builder-run-live" data-status={t.status}>
          task {t.id ?? "?"} · {taskWords(t.part, t.status)}
        </p>
      ))}
      {failed.slice(0, 2).map((t) => (
        <p key={t.id ?? `${t.batch}-${t.part}`} className="error">
          {t.part === "ask" ? "The model's call" : "The replay"} for {t.batch.slice(-10)} failed{t.note ? `: ${t.note}` : ""}
        </p>
      ))}
      {data.batches.map((b) => (
        <p key={b.name} className="builder-idea-brief">
          <button type="button" className="link-button" onClick={() => onOpen(b.name)}>
            {b.name.slice(-10)}
          </button>{" "}
          · {b.tried - b.family} variants scored before {b.split}, {b.survivors} survive{b.survivors === 1 ? "s" : ""}
          {b.refused > 0 ? ` · ${b.refused} refused` : ""}
          {b.family > 0 ? ` · ${b.family} earlier on this run counted too` : ""}
        </p>
      ))}
      {data.tasks.length === 0 && data.batches.length === 0 && <p className="muted">No variants asked for yet.</p>}
      {data.withheld > 0 && <p className="muted">{data.withheld} licensed batch(es) not shown.</p>}
      {data.results_unavailable && <p className="error">The batches could not be read.</p>}
    </div>
  );
}

function VariantItem({ r, busy, onDeclare, onTest }: { r: VariantRow; busy: boolean; onDeclare: (id: string) => void; onTest: (id: string) => void }) {
  return (
    <li data-state={gridRowState(r)} className={r.survives ? "builder-idea survives" : "builder-idea"}>
      <div className="builder-idea-head">
        <span className="builder-idea-name">{r.name ?? r.setting}</span>
        <RowAction row={r} busy={busy} onDeclare={onDeclare} onTest={onTest} />
      </div>
      <div className="builder-variant-words">
        <span className="builder-variant-change">{changeWords(r.diff)}</span>
        {r.hypothesis && <span className="muted builder-variant-why">Proposed because: {r.hypothesis}</span>}
      </div>
      {r.scored ? (
        <div className="builder-idea-figs">
          <span>
            changes <span className="num">{r.moved}</span> days, <span className="num">{fmtMoney(r.mean_change ?? null)}</span>/day
            {r.change_ci && (
              <span className="muted">
                {" "}
                ({fmtMoney(r.change_ci[0])} to {fmtMoney(r.change_ci[1])})
              </span>
            )}
          </span>
          <span title="What is left after the luck of every variant tried on this run: the best random change's typical reach taken off">
            gains <span className="num">{fmtMoney(r.gain ?? null)}</span>, <span className="num">{fmtMoney(r.gain_shrunk ?? null)}</span> after
            the luck of every try
          </span>
          <span className="muted">
            vs random <span className="num">{(r.p_menu ?? 1).toFixed(3)}</span> · {plateauWords(r.plateau?.verdict)} ·{" "}
            {r.stability?.folds_positive ?? 0}/4 folds · {r.gates?.pays_at_1_5x ? "holds" : "gone"} at 1.5x costs
          </span>
        </div>
      ) : (
        <div className="builder-idea-figs">
          <span className="muted">Not scored: {r.why ?? "it changed too few sessions"}</span>
        </div>
      )}
    </li>
  );
}

export function VariantView({
  batch,
  busy = false,
  onDeclare = () => {},
  onTest = () => {},
}: {
  batch: VariantBatch;
  busy?: boolean;
  onDeclare?: (id: string) => void;
  onTest?: (id: string) => void;
}) {
  const declared = batch.rows.filter((r) => r.declaration);
  const own = batch.tried - batch.family;
  return (
    <div className="builder-ideas-view" data-batch={batch.name}>
      <p className="builder-ideas-lead">
        {batch.rows.length} variants proposed{batch.model_id ? ` by ${batch.model_id}` : ""} from the automation's rules alone, each
        replayed beside it on {batch.base.sessions} sessions before {batch.split} ({batch.run}). The later {batch.base.held_out_sessions}{" "}
        sessions were not read. <strong>{batch.survivors}</strong> survive every check{heldOutUsed(batch, "batch")}. They had to beat
        the luck of {own} {own === 1 ? "variant" : "variants"} here
        {batch.family > 0 ? ` and ${batch.family} tried on this run before` : ""}; Holm keeps {batch.holm_survivors}, BH keeps{" "}
        {batch.bh_survivors}.
      </p>
      {batch.base_matches_run === false && (
        <p className="error">Replaying the automation did not give the run's own trades again: read these rows with care.</p>
      )}
      <ol className="builder-ideas-list">
        {batch.rows.map((r) => (
          <VariantItem key={r.id} r={r} busy={busy} onDeclare={onDeclare} onTest={onTest} />
        ))}
      </ol>
      {batch.refused.length > 0 && (
        <div className="builder-variant-refused">
          <p className="muted">Refused before the replay:</p>
          <ul>
            {batch.refused.map((r) => (
              <li key={r.id} className="muted">
                <span className="builder-idea-name">{r.name ?? r.id}</span> · {changeWords(r.diff)} · {r.reason}
              </li>
            ))}
          </ul>
        </div>
      )}
      {batch.ideas.length > 0 && (
        <details className="builder-variant-ideas">
          <summary>Ideas the settings cannot express · {batch.ideas.length}</summary>
          <p className="muted">Kept as words for you to read. Nothing here was tested.</p>
          <ul>
            {batch.ideas.map((idea) => (
              <li key={idea.title}>
                <strong>{idea.title}</strong>: {idea.text}
              </li>
            ))}
          </ul>
        </details>
      )}
      {declared.map((r) => (
        <details key={r.id} className="builder-idea-declaration">
          <summary>Register row draft · {r.name ?? r.id}</summary>
          <p className="muted">
            Add it to the register on this machine (data/research/hypotheses.json) with its id, study slug and mechanism. It carries no
            figures: the change, the split and the rule, and the model's reason as proposed, not as the mechanism.
          </p>
          <pre>{JSON.stringify(r.declaration, null, 2)}</pre>
        </details>
      ))}
      <p className="muted builder-variant-hindsight">
        A held-out pass is a reason to try a variant in paper, saved as an automation and switched off, never a verdict.
      </p>
    </div>
  );
}

function BatchPanel({ name, id, onClose }: { name: string; id: string; onClose: () => void }) {
  const qc = useQueryClient();
  const q = useVariantBatch(name, id);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const act = async (f: () => Promise<{ ok: boolean; error?: string }>) => {
    setBusy(true);
    setError(null);
    try {
      const out = await f();
      if (!out.ok) setError(out.error ?? "refused");
      await qc.invalidateQueries({ queryKey: ["automations-builder-variant", name, id] });
      await qc.invalidateQueries({ queryKey: ["automations-builder-variants", name] });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div>
      <button type="button" className="link-button" onClick={onClose}>
        ← all batches
      </button>
      {q.isLoading && <div className="muted">Reading the batch…</div>}
      {(q.error || (!q.isLoading && !q.data)) && <div className="error">Could not read the batch.</div>}
      {error && <div className="error">{error}</div>}
      {q.data && (
        <VariantView
          batch={q.data}
          busy={busy}
          onDeclare={(variant) => void act(() => variantDeclare(name, id, variant))}
          onTest={(variant) => {
            if (window.confirm("Test this variant on the held-out sessions? Each variant gets one test, and every use is logged.")) {
              void act(() => variantHoldout(name, id, variant));
            }
          }}
        />
      )}
    </div>
  );
}

/** "Suggest variants" and the automation's batches, one opened whole when asked. */
export function VariantsPanel({ name }: { name: string }) {
  const qc = useQueryClient();
  const q = useVariantBatches(name);
  const features = useFeatures();
  const [open, setOpen] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  if (open !== null) return <BatchPanel name={name} id={open} onClose={() => setOpen(null)} />;
  // Known and off only: while it is unknown the button stays, and the orchestrator refuses without it.
  const noModel = features !== undefined && features.ok && features.capabilities["claude"] !== true;
  const run = async () => {
    setBusy(true);
    setNote(null);
    try {
      const out = await builderSuggestVariants(name);
      setNote(
        out.ok
          ? `Queued: the model's call, then the replay of what it proposes, split fixed at ${out.split ?? "?"}.`
          : (out.error ?? "refused"),
      );
      await qc.invalidateQueries({ queryKey: ["automations-builder-variants", name] });
    } catch (e) {
      setNote((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div>
      <button type="button" className="btn" disabled={busy || noModel} onClick={() => void run()} title={noModel ? "Needs the Claude CLI, which this machine does not have set up" : undefined}>
        {busy ? "Queuing…" : "Suggest variants"}
      </button>
      {noModel && <p className="muted builder-check">Asking a model needs the Claude CLI, which this machine does not have set up.</p>}
      {note && <p className="builder-check">{note}</p>}
      {q.isLoading && <div className="muted">Reading the batches…</div>}
      {q.error && <div className="error">Could not read the batches.</div>}
      {q.data && <VariantList data={q.data} onOpen={setOpen} />}
    </div>
  );
}

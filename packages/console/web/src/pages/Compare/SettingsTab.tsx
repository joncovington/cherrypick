import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQueries } from "@tanstack/react-query";
import type { BuilderDraftResult, BuilderRunCard, LibraryBoard } from "@console/shared";
import { Card } from "../../components/DataTable";
import { builderDraft, getJson, useAutomationsBuilder, useBuilderRuns, useBuilderSchema, useLibraryBoard } from "../../lib/api";
import { settingLabel } from "../Backtest/libraryView";
import {
  MAX_RUNS,
  parseRuns,
  runParam,
  sameCount,
  settingRows,
  type RunRef,
  type SettingRow,
  type SettingSection,
} from "./compareSettings";

/**
 * Compare › settings (#1733): any runs side by side, their settings in the Builder's own words, a value
 * that differs from the first run marked, and only the differences by default. A run is a library
 * setting (through the server's withholding read), a saved automation, or one of its Builder explore
 * runs (the automation it ran with). The runs ride in the address (`?r=`), so the library's selection
 * bar is a link. Settings only: no figure, and no write.
 */

type Obj = Record<string, unknown>;

interface Resolved {
  label: string;
  kind: string;
  spec: Obj | null;
  /** Why the settings could not be read, or null. */
  why: string | null;
  loading: boolean;
}

const LETTERS = "ABCDEF";
const SECTIONS: SettingSection[] = ["TRADE", "ENTRY", "FILTERS", "EXITS", "SIZE"];
const COUNT = ["No", "One", "Two", "Three", "Four", "Five", "Six"];

/** "26-11-15 17:30" from a Builder run's name. */
function runWhen(run: string): string {
  const d = /-(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})$/.exec(run);
  return d ? `${d[1]}-${d[2]}-${d[3]} ${d[4]}:${d[5]}` : run;
}

function fromLibrary(board: LibraryBoard | undefined, ref: Extract<RunRef, { kind: "library" }>): Omit<Resolved, "loading"> {
  const result = board?.results.find((r) => r.name === ref.result);
  const row = result?.rows.find((r) => r.id === ref.point);
  if (result === undefined || row === undefined) {
    return {
      label: `${ref.result} · ${ref.point}`,
      kind: "library",
      spec: null,
      why: "not in the library, or withheld while licensed results are",
    };
  }
  return {
    label: `${result.candidate.title} · ${settingLabel(row)}`,
    kind: "library",
    spec: row.automation,
    why: row.automation === null ? "its settings could not be read" : null,
  };
}

/** Each run's settings, read the way its kind is kept. */
function useResolved(refs: RunRef[]): Resolved[] {
  const board = useLibraryBoard();
  const reads = useQueries({
    queries: refs.map((ref) =>
      ref.kind === "automation"
        ? { queryKey: ["compare-settings-automation", ref.name], queryFn: () => builderDraft(ref.name), staleTime: 60_000 }
        : ref.kind === "run"
          ? {
              queryKey: ["automations-builder-run", ref.name, ref.run],
              queryFn: () =>
                getJson<BuilderRunCard>(
                  `/api/automations/builder/run?name=${encodeURIComponent(ref.name)}&run=${encodeURIComponent(ref.run)}`,
                ),
              staleTime: Infinity,
            }
          : { queryKey: ["compare-settings-none"], queryFn: () => null, enabled: false },
    ),
  });
  return refs.map((ref, i) => {
    if (ref.kind === "library") return { ...fromLibrary(board.data, ref), loading: board.isLoading };
    const q = reads[i]!;
    if (ref.kind === "automation") {
      const d = q.data as BuilderDraftResult | undefined;
      const missing = d !== undefined && (!d.ok || d.new === true || !d.automation);
      return {
        label: ref.name,
        kind: "automation",
        spec: missing ? null : ((d?.automation as Obj | null | undefined) ?? null),
        why: q.isError ? "could not be read" : missing ? (d?.error ?? "no saved automation by that name") : null,
        loading: q.isLoading,
      };
    }
    const card = q.data as BuilderRunCard | undefined;
    return {
      label: `${ref.name} · run of ${runWhen(ref.run)}`,
      kind: "explore run",
      spec: card?.spec ?? null,
      why: q.isError
        ? q.error instanceof Error
          ? q.error.message
          : "could not be read"
        : card !== undefined && !card.spec
          ? "this run kept no copy of its settings"
          : null,
      loading: q.isLoading,
    };
  });
}

function RunChip({ i, r, onRemove }: { i: number; r: Resolved; onRemove?: () => void }) {
  return (
    <span className="cs-run">
      <b>{LETTERS[i]}</b>
      {r.label}
      <i>{r.kind}</i>
      {onRemove ? (
        <button type="button" aria-label={`Remove ${LETTERS[i]}`} onClick={onRemove}>
          ×
        </button>
      ) : null}
    </span>
  );
}

type AddKind = "" | "library" | "run" | "automation";

/** "+ add a run…": its kind, then which one. */
function AddRun({ refs, add }: { refs: RunRef[]; add: (r: RunRef) => void }) {
  const [kind, setKind] = useState<AddKind>("");
  const [owner, setOwner] = useState("");
  const board = useLibraryBoard();
  const autos = useAutomationsBuilder();
  const runs = useBuilderRuns(owner, kind === "run" && owner !== "");
  const have = new Set(refs.map(runParam));
  const names = (autos.data?.automations ?? []).map((a) => a.name);
  const pick = (r: RunRef) => {
    add(r);
    setKind("");
    setOwner("");
  };
  if (refs.length >= MAX_RUNS) return <span className="muted cs-sm">at most {MAX_RUNS} side by side</span>;
  const choose = (label: string, options: Array<{ ref: RunRef; text: string }>) => (
    <select
      aria-label={label}
      value=""
      onChange={(e) => {
        const o = options.find((x) => runParam(x.ref) === e.target.value);
        if (o) pick(o.ref);
      }}
    >
      <option value="">{label}…</option>
      {options
        .filter((o) => !have.has(runParam(o.ref)))
        .map((o) => (
          <option key={runParam(o.ref)} value={runParam(o.ref)}>
            {o.text}
          </option>
        ))}
    </select>
  );
  return (
    <span className="cs-add">
      <select aria-label="add a run" value={kind} onChange={(e) => setKind(e.target.value as AddKind)}>
        <option value="">+ add a run…</option>
        <option value="library">from the library</option>
        <option value="run">an explore run</option>
        <option value="automation">an automation</option>
      </select>
      {kind === "library"
        ? choose(
            "which setting",
            (board.data?.results ?? []).flatMap((r) =>
              r.rows
                .filter((row) => row.automation !== null)
                .map((row) => ({
                  ref: { kind: "library", result: r.name, point: row.id } as RunRef,
                  text: `${r.candidate.title} · ${settingLabel(row)}`,
                })),
            ),
          )
        : null}
      {kind === "automation"
        ? choose(
            "which automation",
            names.map((n) => ({ ref: { kind: "automation", name: n } as RunRef, text: n })),
          )
        : null}
      {kind === "run" ? (
        <>
          <select aria-label="whose runs" value={owner} onChange={(e) => setOwner(e.target.value)}>
            <option value="">whose runs…</option>
            {names.map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
          {owner !== ""
            ? choose(
                "which run",
                (runs.data?.runs ?? []).map((r) => ({
                  ref: { kind: "run", name: owner, run: r.run } as RunRef,
                  text: `run of ${runWhen(r.run)}`,
                })),
              )
            : null}
        </>
      ) : null}
    </span>
  );
}

function cellClass(row: SettingRow, i: number): string {
  if (i === 0) return "";
  return row.differs[i] ? "cs-dif" : "cs-same";
}

function SettingsTable({ runs, rows }: { runs: Resolved[]; rows: SettingRow[] }) {
  return (
    <div className="table-scroll cs-wide">
      <table className="data-table cs-table">
        <thead>
          <tr>
            <th>Setting</th>
            {runs.map((r, i) => (
              <th key={i}>
                <RunChip i={i} r={r} />
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {SECTIONS.flatMap((sec) => {
            const these = rows.filter((r) => r.section === sec);
            if (these.length === 0) return [];
            return [
              <tr key={sec} className="cs-sec">
                <td colSpan={runs.length + 1}>{sec}</td>
              </tr>,
              ...these.map((row) => (
                <tr key={row.key}>
                  <td className="muted">{row.label}</td>
                  {row.values.map((v, i) => (
                    <td key={i} className={cellClass(row, i)}>
                      {v}
                    </td>
                  ))}
                </tr>
              )),
            ];
          })}
        </tbody>
      </table>
    </div>
  );
}

function SettingsStack({ rows }: { rows: SettingRow[] }) {
  return (
    <div className="cs-narrow">
      {SECTIONS.flatMap((sec) => {
        const these = rows.filter((r) => r.section === sec);
        if (these.length === 0) return [];
        return [
          <div key={sec} className="muted cs-sm cs-stack-sec">
            {sec}
          </div>,
          ...these.map((row) => (
            <div key={row.key} className="cs-set">
              <h5>{row.label}</h5>
              {row.values.map((v, i) => (
                <div key={i} className={`cs-val ${cellClass(row, i)}`}>
                  <b>{LETTERS[i]}</b>
                  <span>{v}</span>
                </div>
              ))}
            </div>
          )),
        ];
      })}
    </div>
  );
}

export function SettingsTab() {
  const [params, setParams] = useSearchParams();
  const refs = useMemo(() => parseRuns(params.getAll("r")), [params]);
  const runs = useResolved(refs);
  const schema = useBuilderSchema().data?.schema ?? null;
  const [diffOnly, setDiffOnly] = useState(true);
  const setRefs = (next: RunRef[]) =>
    setParams(
      (p) => {
        const q = new URLSearchParams(p);
        q.delete("r");
        for (const r of next) q.append("r", runParam(r));
        return q;
      },
      { replace: true },
    );
  const specs = runs.map((r) => r.spec);
  const rows = schema?.words ? settingRows(schema.words, schema, specs) : [];
  const same = sameCount(rows);
  const shown = diffOnly && runs.length > 1 ? rows.filter((r) => r.differs.some(Boolean)) : rows;
  const loading = runs.some((r) => r.loading) || schema === null;
  return (
    <>
      <p className="cs-q">How do these runs differ?</p>
      <Card title="Settings side by side">
        <p className="cs-lead">
          {refs.length === 0
            ? "Pick runs to set side by side: tick settings in the library, or add any run here."
            : `${COUNT[refs.length]} ${refs.length === 1 ? "run" : "runs"}, read in the Builder’s own words. A value that differs from A is marked.`}
        </p>
        <div className="cs-runs">
          {runs.map((r, i) => (
            <RunChip key={runParam(refs[i]!)} i={i} r={r} onRemove={() => setRefs(refs.filter((_, j) => j !== i))} />
          ))}
          <AddRun refs={refs} add={(r) => setRefs([...refs, r])} />
        </div>
        {runs.some((r) => r.why !== null && !r.loading) ? (
          <ul className="cs-why muted cs-sm">
            {runs.map((r, i) =>
              r.why !== null && !r.loading ? (
                <li key={i}>
                  {LETTERS[i]}: {r.why}
                </li>
              ) : null,
            )}
          </ul>
        ) : null}
        {refs.length > 0 && loading ? <p className="muted">Reading the settings…</p> : null}
        {refs.length > 0 && !loading ? (
          <>
            {runs.length > 1 ? (
              <div className="cs-bar">
                <label className="cs-toggle">
                  <input type="checkbox" checked={diffOnly} onChange={(e) => setDiffOnly(e.target.checked)} /> differences only
                </label>
                <span className="muted cs-sm">
                  {diffOnly
                    ? `${same} ${same === 1 ? "setting" : "settings"} the same in all, hidden · `
                    : `all ${rows.length} settings · `}
                  <button type="button" className="cs-link" onClick={() => setDiffOnly(!diffOnly)}>
                    {diffOnly ? "show them" : "differences only"}
                  </button>
                </span>
              </div>
            ) : null}
            {shown.length === 0 ? (
              <p className="muted">Every setting reads the same in all of them.</p>
            ) : (
              <>
                <SettingsTable runs={runs} rows={shown} />
                <SettingsStack rows={shown} />
              </>
            )}
          </>
        ) : null}
        <p className="muted cs-sm cs-foot">
          Any runs can be set side by side: library settings, explore runs and automations. This tab reads settings only; their results are
          on the other tabs.
        </p>
      </Card>
    </>
  );
}

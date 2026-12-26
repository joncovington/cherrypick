import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQueries, type UseQueryResult } from "@tanstack/react-query";
import {
  ARM_SETTING_MODULES,
  type ArmSettingRow,
  type ArmSettingsResult,
  type BuilderDraftResult,
  type BuilderRunCard,
  type LibraryBoard,
} from "@console/shared";
import { Card } from "../../components/DataTable";
import {
  armSettingsQuery,
  builderDraft,
  builderRunCardQuery,
  useArmSettings,
  useAutomationsBuilder,
  useBuilderRuns,
  useBuilderSchema,
  useLibraryBoard,
} from "../../lib/api";
import { MODULE_LABEL, isModuleId } from "../../lightbox/moduleOrder";
import { MAX_RUNS, parseRuns, runParam, runWhen, type RunRef } from "../../lib/runRef";
import { settingLabel } from "../Backtest/libraryView";
import { armChoices, baseOf, bySection, sameCount, settingRows, type SettingRow } from "./compareSettings";
import { CardWait } from "../../components/CardWait";

/**
 * Compare › settings (#1733): any runs side by side, their settings in the Builder's own words, a value
 * that differs from the first readable run marked, and only the differences by default. A run is a library
 * setting (through the server's withholding read), a saved automation, one of its Builder explore
 * runs (the automation it ran with), or a module's arm (#1798, worded by its module). The runs ride in
 * the address (`?r=`), so the library's selection bar is a link. Settings only: no figure, and no write.
 */

type Obj = Record<string, unknown>;

interface Resolved {
  label: string;
  kind: string;
  spec: Obj | null;
  /** A module arm's own rows, as its module words them; undefined for any other run. */
  own?: ArmSettingRow[];
  /** Why the settings could not be read, or null. */
  why: string | null;
  loading: boolean;
  /** A module arm's module's own word for the tab (that it is winding down, say), or null. */
  note?: string | null;
}

const LETTERS = "ABCDEF";
const COUNT = ["No", "One", "Two", "Three", "Four", "Five", "Six"];

const errorText = (q: UseQueryResult<unknown>): string => (q.error instanceof Error ? q.error.message : "could not be read");

function fromLibrary(board: UseQueryResult<LibraryBoard>, ref: Extract<RunRef, { kind: "library" }>): Resolved {
  const result = board.data?.results.find((r) => r.name === ref.result);
  const row = result?.rows.find((r) => r.id === ref.point);
  const loading = board.isLoading;
  if (result === undefined || row === undefined) {
    const why = board.isError ? errorText(board) : "not in the library, or withheld while licensed results are";
    return { label: `${ref.result} · ${ref.point}`, kind: "library", spec: null, why, loading };
  }
  const why = row.automation === null ? "its settings could not be read" : null;
  return {
    label: `${result.candidate.title} · ${settingLabel(row, result.candidate)}`,
    kind: "library",
    spec: row.automation,
    why,
    loading,
  };
}

function fromAutomation(q: UseQueryResult<BuilderDraftResult>, name: string): Resolved {
  const d = q.data;
  const missing = d !== undefined && (!d.ok || d.new === true || !d.automation);
  const why = q.isError ? errorText(q) : missing ? (d.error ?? "no saved automation by that name") : null;
  return {
    label: name,
    kind: "automation",
    spec: missing ? null : ((d?.automation as Obj | undefined) ?? null),
    why,
    loading: q.isLoading,
  };
}

function fromRun(q: UseQueryResult<BuilderRunCard>, ref: Extract<RunRef, { kind: "run" }>): Resolved {
  const card = q.data;
  const why = q.isError ? errorText(q) : card !== undefined && !card.spec ? "this run kept no copy of its settings" : null;
  return { label: `${ref.name} · run of ${runWhen(ref.run)}`, kind: "explore run", spec: card?.spec ?? null, why, loading: q.isLoading };
}

/** The module's name as the console's navigation spells it. */
const moduleName = (m: string): string => (isModuleId(m) ? MODULE_LABEL[m] : m);

function fromArm(q: UseQueryResult<ArmSettingsResult> | undefined, ref: Extract<RunRef, { kind: "arm" }>): Resolved {
  const label = `${moduleName(ref.module)} · ${ref.name}`;
  const arm = q?.data?.arms.find((a) => a.name === ref.name);
  const why = q?.isError ? errorText(q) : (q?.data?.error ?? (q?.data && !arm ? "not an arm of the module" : null));
  const kind = arm && arm.state !== "running" ? `arm, ${arm.state}` : "arm";
  return { label, kind, spec: arm?.spec ?? null, own: arm?.rows ?? [], why, loading: q?.isLoading ?? true, note: q?.data?.note ?? null };
}

/** Each run's settings, read the way its kind is kept: the library's one read, a draft by name, a run card, a module's arms. */
function useResolved(refs: RunRef[]): Resolved[] {
  const board = useLibraryBoard();
  const autos = useQueries({
    queries: refs.flatMap((r) =>
      r.kind === "automation"
        ? [{ queryKey: ["compare-settings-automation", r.name], queryFn: () => builderDraft(r.name), staleTime: 60_000 }]
        : [],
    ),
  });
  const cards = useQueries({ queries: refs.flatMap((r) => (r.kind === "run" ? [builderRunCardQuery(r.name, r.run)] : [])) });
  const modules = [...new Set(refs.flatMap((r) => (r.kind === "arm" ? [r.module] : [])))];
  const arms = useQueries({ queries: modules.map(armSettingsQuery) });
  let a = 0;
  let c = 0;
  return refs.map((ref) =>
    ref.kind === "library"
      ? fromLibrary(board, ref)
      : ref.kind === "automation"
        ? fromAutomation(autos[a++]!, ref.name)
        : ref.kind === "arm"
          ? fromArm(arms[modules.indexOf(ref.module)], ref)
          : fromRun(cards[c++]!, ref),
  );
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

type AddKind = "" | "library" | "run" | "arm" | "automation";

/** "+ add a run…": its kind, then which one. */
function AddRun({ refs, add }: { refs: RunRef[]; add: (r: RunRef) => void }) {
  const [kind, setKind] = useState<AddKind>("");
  const [owner, setOwner] = useState("");
  const board = useLibraryBoard();
  const autos = useAutomationsBuilder();
  const runs = useBuilderRuns(owner, kind === "run" && owner !== "");
  const moduleArms = useArmSettings(owner, kind === "arm" && owner !== "");
  const armList = armChoices(moduleArms.data?.arms ?? []);
  const have = new Set(refs.map(runParam));
  const names = (autos.data?.automations ?? []).map((a) => a.name);
  const pick = (r: RunRef) => {
    add(r);
    setKind("");
    setOwner("");
  };
  if (refs.length >= MAX_RUNS) return <span className="muted cs-sm">at most {MAX_RUNS} side by side</span>;
  /** `off` names what the list cannot offer, each shown greyed with its reason. */
  const choose = (label: string, options: Array<{ ref: RunRef; text: string }>, off: Array<{ text: string; why: string }> = []) => (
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
      {off.map((o) => (
        <option key={`off:${o.text}`} value="" disabled>
          {o.text} ({o.why})
        </option>
      ))}
    </select>
  );
  return (
    <span className="cs-add">
      <select
        aria-label="add a run"
        value={kind}
        onChange={(e) => {
          setKind(e.target.value as AddKind);
          setOwner("");
        }}
      >
        <option value="">+ add a run…</option>
        <option value="library">from the library</option>
        <option value="run">an explore run</option>
        <option value="arm">an arm</option>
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
                  text: `${r.candidate.title} · ${settingLabel(row, r.candidate)}`,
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
      {kind === "arm" ? (
        <>
          <select aria-label="whose arms" value={owner} onChange={(e) => setOwner(e.target.value)}>
            <option value="">which module…</option>
            {ARM_SETTING_MODULES.map((m) => (
              <option key={m} value={m}>
                {moduleName(m)}
              </option>
            ))}
          </select>
          {owner !== ""
            ? choose(
                "which arm",
                armList.offer.map((a) => ({
                  ref: { kind: "arm", module: owner, name: a.name } as RunRef,
                  text: a.text,
                })),
                armList.greyed,
              )
            : null}
        </>
      ) : null}
    </span>
  );
}

/** A run's cell: marked where it differs from the base run, quiet where it reads the same; the base's own is plain. */
const cellClass = (row: SettingRow, i: number, base: number): string => (i === base ? "" : row.differs[i] ? "cs-dif" : "cs-same");

function SettingsTable({ runs, rows, base }: { runs: Resolved[]; rows: SettingRow[]; base: number }) {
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
          {bySection(rows).flatMap(([sec, these]) => [
            <tr key={sec} className="cs-sec">
              <td colSpan={runs.length + 1}>{sec}</td>
            </tr>,
            ...these.map((row) => (
              <tr key={row.key}>
                <td className="muted">
                  {row.label}
                  <ModuleWide row={row} />
                </td>
                {row.values.map((v, i) => (
                  <td key={i} className={cellClass(row, i, base)}>
                    {v}
                  </td>
                ))}
              </tr>
            )),
          ])}
        </tbody>
      </table>
    </div>
  );
}

/** The mark on a setting the module reads once for every arm. */
const ModuleWide = ({ row }: { row: SettingRow }) => (row.moduleWide ? <span className="cs-scope">module-wide</span> : null);

function SettingsStack({ rows, base }: { rows: SettingRow[]; base: number }) {
  return (
    <div className="cs-narrow">
      {bySection(rows).flatMap(([sec, these]) => [
        <div key={sec} className="muted cs-sm cs-stack-sec">
          {sec}
        </div>,
        ...these.map((row) => (
          <div key={row.key} className="cs-set">
            <h5>
              {row.label}
              <ModuleWide row={row} />
            </h5>
            {row.values.map((v, i) => (
              <div key={i} className={`cs-val ${cellClass(row, i, base)}`}>
                <b>{LETTERS[i]}</b>
                <span>{v}</span>
              </div>
            ))}
          </div>
        )),
      ])}
    </div>
  );
}

export function SettingsTab() {
  const [params, setParams] = useSearchParams();
  const refs = useMemo(() => parseRuns(params.getAll("r")), [params]);
  const runs = useResolved(refs);
  const schemaQuery = useBuilderSchema();
  const schema = schemaQuery.data?.schema ?? null;
  const W = schema?.words ?? null;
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
  const rows =
    schema && W
      ? settingRows(
          W,
          schema,
          specs,
          runs.map((r) => r.own),
        )
      : [];
  const base = Math.max(0, baseOf(specs));
  const same = sameCount(rows);
  const shown = diffOnly && runs.length > 1 ? rows.filter((r) => r.differs.some(Boolean)) : rows;
  const loading = runs.some((r) => r.loading) || schemaQuery.isLoading;
  const problems = runs.flatMap((r, i) => (r.why !== null && !r.loading ? [`${LETTERS[i]}: ${r.why}`] : []));
  if (refs.length > 0 && !schemaQuery.isLoading && W === null)
    problems.push(`The Builder's words could not be read${schemaQuery.isError ? `: ${errorText(schemaQuery)}` : ""}.`);
  return (
    <>
      <p className="cs-q">How do these runs differ?</p>
      <Card title="Settings side by side">
        <p className="cs-lead">
          {refs.length === 0
            ? "Pick runs to set side by side: tick settings in the library, or add any run here."
            : `${COUNT[refs.length]} ${refs.length === 1 ? "run" : "runs"}, read in the Builder’s own words${refs.some((r) => r.kind === "arm") ? ", each arm in its module’s" : ""}. A value that differs from ${LETTERS[base]} is marked.`}
        </p>
        <div className="cs-runs">
          {runs.map((r, i) => (
            <RunChip key={runParam(refs[i]!)} i={i} r={r} onRemove={() => setRefs(refs.filter((_, j) => j !== i))} />
          ))}
          <AddRun refs={refs} add={(r) => setRefs([...refs, r])} />
        </div>
        {[...new Set(runs.flatMap((r) => (r.note ? [r.note] : [])))].map((n) => (
          <p key={n} className="cs-note cs-sm">
            {n}
          </p>
        ))}
        {problems.length > 0 ? (
          <ul className="cs-why muted cs-sm">
            {problems.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        ) : null}
        {refs.length > 0 && loading ? <CardWait shape="table" rows={8} /> : null}
        {refs.length > 0 && !loading && W !== null ? (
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
                <SettingsTable runs={runs} rows={shown} base={base} />
                <SettingsStack rows={shown} base={base} />
              </>
            )}
          </>
        ) : null}
        <p className="muted cs-sm cs-foot">
          Any runs can be set side by side: library settings, explore runs, arms and automations. This tab reads settings only; their
          results are on the other tabs.
        </p>
      </Card>
    </>
  );
}

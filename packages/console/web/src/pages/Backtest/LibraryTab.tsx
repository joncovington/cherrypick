import { Fragment, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { BuilderSchema, LibraryBoard, LibraryResult, LibraryRow } from "@console/shared";
import { Card, fmtMoney } from "../../components/DataTable";
import { getJson, libraryDeclare, librarySave, useBuilderSchema } from "../../lib/api";
import { entrySegs, obj } from "../Builder/specWords";
import {
  NO_FILTERS,
  SIGNAL_KINDS,
  daysOf,
  filtersSet,
  placeOf,
  randomOf,
  shownIdeas,
  structureOf,
  tabCounts,
  type LibraryFilters,
  type LibrarySort,
  type LibraryTab,
  type RandomAnswer,
  type ShownIdea,
} from "./libraryView";

/**
 * Backtest → library (#1733): every candidate the advisor's scout admitted and the library screened,
 * each with its settings, read through `/api/backtest/library` (`backtest library results`). The figures
 * are the design sessions' only, the rank is across every try in the library and the random-entry answer
 * is the placebo's; nothing here recomputes one. Declare drafts a passing setting's register row (the
 * backtest decides whether it may); Save as automation saves the setting the library tested, off. A
 * licensed result is withheld by the server while licensed results are, and only its count arrives.
 */

const TABS: Array<{ id: LibraryTab; label: string }> = [
  { id: "worth", label: "Worth a look" },
  { id: "declared", label: "Declared" },
  { id: "out", label: "Screened out" },
];

const SORTS: Array<{ id: LibrarySort; label: string }> = [
  { id: "rank", label: "rank, best first" },
  { id: "net", label: "net after fees" },
  { id: "trades", label: "trades" },
  { id: "newest", label: "newest" },
];

const RANDOM_WORDS: Record<RandomAnswer, string> = {
  yes: "beats a random entry time",
  no: "no better than random",
  "too few": "too few to say",
  "not run": "not run",
  "fixed time": "enters at a fixed time",
};

/** Settings shown before "+ N more settings". */
const FIRST_SETTINGS = 4;

function useLibrary() {
  return useQuery<LibraryBoard>({
    queryKey: ["backtest-library"],
    queryFn: () => getJson<LibraryBoard>("/api/backtest/library"),
    refetchInterval: 120_000,
  });
}

const settingLabel = (row: LibraryRow) => (row.id === "base" ? "as published" : row.words);

function daysWords(a: Record<string, unknown> | null): string {
  const d = daysOf(a);
  if (d === null) return "";
  if (d[1] === Infinity) return `${d[0]}+ days`;
  return d[0] === d[1] ? `${d[0]} days` : `${d[0]}–${d[1]} days`;
}

function shapeWords(a: Record<string, unknown> | null): string {
  const days = daysWords(a);
  return days === "" ? structureOf(a) : `${structureOf(a)} · ${days}`;
}

function entryWords(schema: BuilderSchema | null, a: Record<string, unknown> | null): string {
  if (a === null) return "—";
  const words = schema?.words;
  if (schema === null || words === undefined) return "—";
  // The Builder's own sentence, without its leading verb: the column already says it is the entry.
  const text = entrySegs(words, schema, obj(a["entry"]))
    .map((s) => s.t)
    .join("");
  return text.replace(/^Enters? /, "");
}

function RandomCell({ result, row }: { result: LibraryResult; row: LibraryRow }) {
  const r = randomOf(result, row);
  if (r === "not run" && !row.passes && row.id !== "base") return <span className="muted">not run: did not pass</span>;
  const tone = r === "yes" ? "lib-pass" : r === "no" ? "lib-fail" : "muted";
  return <span className={tone}>{RANDOM_WORDS[r]}</span>;
}

function RankCell({ board, result, row }: { board: LibraryBoard; result: LibraryResult; row: LibraryRow }) {
  if (row.rank.read !== "ranked") {
    return (
      <>
        <span className="muted">{row.rank.read}</span>
        {row.rank.why !== undefined ? <div className="muted lib-sm">{row.rank.why}</div> : null}
      </>
    );
  }
  return (
    <>
      {placeOf(board.ranking, result.name, row.id) ?? "ranked"}
      {row.rank.dsr !== null ? <div className="muted lib-sm">beats luck: {row.rank.dsr.toFixed(2)}</div> : null}
    </>
  );
}

function netCell(net: number) {
  return <span className={net >= 0 ? "pnl-pos" : "pnl-neg"}>{(net >= 0 ? "+" : "−") + fmtMoney(Math.abs(net))}</span>;
}

/** A save name the module accepts: the candidate's name, and the setting's id for a setting. */
export function saveName(result: LibraryResult, row: LibraryRow): string {
  const base = `${result.candidate.name}`.replace(/[^A-Za-z0-9_.:-]/g, "-").replace(/^[^A-Za-z0-9]+/, "") || "library";
  const name = row.id === "base" ? base : `${base}-${row.id.replace(/=/g, "-")}`;
  return name.slice(0, 48);
}

function Actions({ result, row }: { result: LibraryResult; row: LibraryRow }) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [naming, setNaming] = useState<string | null>(null);
  const declared = result.declared.includes(row.id);
  const declare = async () => {
    setBusy(true);
    const out = await libraryDeclare(result.name, row.id);
    setBusy(false);
    setNote(out.ok ? "declared: its register row is drafted into the result" : (out.error ?? "refused"));
    if (out.ok) void qc.invalidateQueries({ queryKey: ["backtest-library"] });
  };
  const save = async (name: string) => {
    setBusy(true);
    const out = await librarySave(result.name, row.id, name);
    setBusy(false);
    if (out.ok) setNaming(null);
    setNote(out.ok ? `saved as ${name}, switched off` : [out.error ?? "refused", ...(out.problems ?? [])].join(": "));
  };
  return (
    <div className="lib-act">
      {declared ? <span className="chip chip-ok">declared</span> : null}
      {!declared && row.passes ? (
        <button
          type="button"
          className="btn"
          disabled={busy || row.why_not !== null}
          title={row.why_not ?? "draft its register row into the result"}
          onClick={() => void declare()}
        >
          Declare
        </button>
      ) : null}
      {naming === null ? (
        <button
          type="button"
          className="btn btn-quiet"
          disabled={busy || row.automation === null}
          onClick={() => setNaming(saveName(result, row))}
        >
          Save as automation
        </button>
      ) : (
        <span className="lib-name">
          <input aria-label="name for the saved automation" value={naming} maxLength={48} onChange={(e) => setNaming(e.target.value)} />
          <button type="button" className="btn" disabled={busy || naming === ""} onClick={() => void save(naming)}>
            Save off
          </button>
          <button type="button" className="btn btn-quiet" onClick={() => setNaming(null)}>
            Cancel
          </button>
        </span>
      )}
      {!declared && row.passes && row.why_not !== null ? <div className="muted lib-sm">{row.why_not}</div> : null}
      {note !== null ? (
        <div className="muted lib-sm" role="status">
          {note}
        </div>
      ) : null}
    </div>
  );
}

function stateChip(result: LibraryResult) {
  if (result.declared.length > 0) return <span className="chip chip-ok">declared</span>;
  if (result.rows.some((r) => r.passes)) return <span className="chip">worth a look</span>;
  return <span className="chip muted">screened out</span>;
}

function Sources({ result }: { result: LibraryResult }) {
  const sources = result.candidate.sources ?? [];
  return (
    <div className="lib-srcs">
      {result.candidate.mechanism ? (
        <div>
          <span className="muted lib-sm">MECHANISM</span>
          <div>{result.candidate.mechanism}</div>
        </div>
      ) : null}
      {sources.length > 0 ? (
        <div>
          <span className="muted lib-sm">SOURCES</span>
          <ol>
            {sources.map((s, i) => (
              <li key={i}>
                {s.url ? (
                  <a href={s.url} target="_blank" rel="noreferrer noopener">
                    {s.title ?? s.url}
                  </a>
                ) : (
                  (s.title ?? "a source")
                )}
                {s.passage ? <q> {s.passage}</q> : null}
              </li>
            ))}
          </ol>
        </div>
      ) : null}
      {result.automations_refused !== null ? <div className="muted lib-sm">Nothing to save: {result.automations_refused}.</div> : null}
    </div>
  );
}

function sourcesLabel(result: LibraryResult): string {
  const n = (result.candidate.sources ?? []).length;
  return n === 0 ? "no sources" : n === 1 ? "1 source" : `${n} sources`;
}

interface IdeaProps {
  board: LibraryBoard;
  idea: ShownIdea;
  schema: BuilderSchema | null;
}

function useIdeaState() {
  const [open, setOpen] = useState(true);
  const [all, setAll] = useState(false);
  const [sources, setSources] = useState(false);
  return { open, setOpen, all, setAll, sources, setSources };
}

function IdeaRows({ board, idea, schema }: IdeaProps) {
  const s = useIdeaState();
  const { result } = idea;
  const rows = s.all ? idea.rows : idea.rows.slice(0, FIRST_SETTINGS);
  const hidden = idea.rows.length - rows.length;
  return (
    <>
      <tr className="lib-idea">
        <td className="lib-title">
          <button type="button" className="lib-exp" aria-expanded={s.open} onClick={() => s.setOpen(!s.open)}>
            <span className="lib-car">{s.open ? "▾" : "▸"}</span>
            <b>{result.candidate.title}</b>
          </button>
          <div className="muted lib-sm lib-under">
            {result.candidate.mechanism ? `${firstSentence(result.candidate.mechanism)} ` : ""}
            <button type="button" className="lib-link" aria-expanded={s.sources} onClick={() => s.setSources(!s.sources)}>
              {sourcesLabel(result)}
            </button>
          </div>
        </td>
        <td>scout</td>
        <td colSpan={7} />
        <td>{stateChip(result)}</td>
        <td />
      </tr>
      {s.open
        ? rows.map((row) => (
            <tr key={row.id} className={row.id === "base" ? "lib-pt lib-base" : "lib-pt"}>
              <td className="lib-setting">
                <b>{settingLabel(row)}</b>
              </td>
              <td />
              <td>{result.symbol}</td>
              <td className="lib-shape">{shapeWords(row.automation)}</td>
              <td className="lib-entry">{entryWords(schema, row.automation)}</td>
              <td className="num">{row.trades}</td>
              <td className="num">{netCell(row.net)}</td>
              <td className="lib-random">
                <RandomCell result={result} row={row} />
              </td>
              <td className="num lib-rank">
                <RankCell board={board} result={result} row={row} />
              </td>
              <td />
              <td className="lib-act-cell">
                <Actions result={result} row={row} />
              </td>
            </tr>
          ))
        : null}
      {s.open && hidden > 0 ? (
        <tr className="lib-pt">
          <td colSpan={11}>
            <button type="button" className="lib-link" onClick={() => s.setAll(true)}>
              + {hidden} more {hidden === 1 ? "setting" : "settings"}
            </button>
          </td>
        </tr>
      ) : null}
      {s.sources ? (
        <tr className="lib-src">
          <td colSpan={11}>
            <Sources result={result} />
          </td>
        </tr>
      ) : null}
    </>
  );
}

function IdeaCard({ board, idea, schema }: IdeaProps) {
  const s = useIdeaState();
  const { result } = idea;
  const rows = s.all ? idea.rows : idea.rows.slice(0, FIRST_SETTINGS - 1);
  const hidden = idea.rows.length - rows.length;
  const first = idea.rows[0]?.automation ?? null;
  return (
    <div className="lib-card">
      <div className="lib-card-head">
        <button type="button" className="lib-exp" aria-expanded={s.open} onClick={() => s.setOpen(!s.open)}>
          <span className="lib-car">{s.open ? "▾" : "▸"}</span>
          <b>{result.candidate.title}</b>
        </button>
        <div className="muted lib-sm">
          {result.candidate.mechanism ? `${firstSentence(result.candidate.mechanism)} ` : ""}
          <button type="button" className="lib-link" aria-expanded={s.sources} onClick={() => s.setSources(!s.sources)}>
            {sourcesLabel(result)}
          </button>{" "}
          · from scout
        </div>
        <div>{stateChip(result)}</div>
        <div className="muted lib-sm">
          {result.symbol} · {shapeWords(first)} · {entryWords(schema, first)}
        </div>
      </div>
      {s.sources ? (
        <div className="lib-card-pt">
          <Sources result={result} />
        </div>
      ) : null}
      {s.open
        ? rows.map((row) => (
            <div key={row.id} className="lib-card-pt">
              <b>{settingLabel(row)}</b>
              <div className="lib-kv">
                <span>trades</span>
                <div>{row.trades}</div>
                <span>net after fees</span>
                <div className="num">{netCell(row.net)}</div>
                <span>random entry</span>
                <div>
                  <RandomCell result={result} row={row} />
                </div>
                <span>rank</span>
                <div>
                  <RankCell board={board} result={result} row={row} />
                </div>
              </div>
              <Actions result={result} row={row} />
            </div>
          ))
        : null}
      {s.open && hidden > 0 ? (
        <div className="lib-card-pt">
          <button type="button" className="lib-link" onClick={() => s.setAll(true)}>
            + {hidden} more {hidden === 1 ? "setting" : "settings"}
          </button>
        </div>
      ) : null}
    </div>
  );
}

function firstSentence(text: string): string {
  const m = /^(.+?[.!?])(\s|$)/.exec(text);
  return m ? m[1]! : text;
}

function Filters({
  board,
  f,
  set,
  sort,
  setSort,
}: {
  board: LibraryBoard;
  f: LibraryFilters;
  set: (f: LibraryFilters) => void;
  sort: LibrarySort;
  setSort: (s: LibrarySort) => void;
}) {
  const symbols = useMemo(() => [...new Set(board.results.map((r) => r.symbol))].sort(), [board]);
  const structures = useMemo(
    () => [...new Set(board.results.flatMap((r) => r.rows.map((row) => structureOf(row.automation))))].filter((s) => s !== "—").sort(),
    [board],
  );
  const num = (v: string) => (v.trim() === "" || Number.isNaN(Number(v)) ? null : Number(v));
  const pick = <T extends string>(v: string) => (v === "" ? null : (v as T));
  return (
    <div className="lib-panel">
      <label>
        SYMBOL
        <select value={f.symbol ?? ""} onChange={(e) => set({ ...f, symbol: pick(e.target.value) })}>
          <option value="">any</option>
          {symbols.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
      </label>
      <label>
        DAYS TO EXPIRY
        <span className="lib-inline">
          <input
            aria-label="fewest days to expiry"
            placeholder="0"
            size={3}
            value={f.daysMin ?? ""}
            onChange={(e) => set({ ...f, daysMin: num(e.target.value) })}
          />{" "}
          to{" "}
          <input
            aria-label="most days to expiry"
            placeholder="any"
            size={3}
            value={f.daysMax ?? ""}
            onChange={(e) => set({ ...f, daysMax: num(e.target.value) })}
          />
        </span>
      </label>
      <label>
        STRUCTURE
        <select value={f.structure ?? ""} onChange={(e) => set({ ...f, structure: pick(e.target.value) })}>
          <option value="">any</option>
          {structures.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
      </label>
      <label>
        SIGNAL KIND
        <select value={f.signal ?? ""} onChange={(e) => set({ ...f, signal: pick(e.target.value) })}>
          <option value="">any signal</option>
          {SIGNAL_KINDS.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
      </label>
      <label>
        TRADES
        <span className="lib-inline">
          at least{" "}
          <input
            aria-label="fewest trades"
            placeholder="any"
            size={4}
            value={f.tradesMin ?? ""}
            onChange={(e) => set({ ...f, tradesMin: num(e.target.value) })}
          />
        </span>
      </label>
      <label>
        HAS EXITS
        <select value={f.exits ?? ""} onChange={(e) => set({ ...f, exits: pick(e.target.value) })}>
          <option value="">either</option>
          <option value="stop or target">a stop or a target</option>
          <option value="held to expiry">held to expiry</option>
        </select>
      </label>
      <label>
        FILTERS
        <select value={f.filters ?? ""} onChange={(e) => set({ ...f, filters: pick(e.target.value) })}>
          <option value="">any number</option>
          <option value="none">none</option>
          <option value="1">1</option>
          <option value="2 or more">2 or more</option>
        </select>
      </label>
      <label>
        AGAINST RANDOM ENTRY
        <select value={f.random ?? ""} onChange={(e) => set({ ...f, random: pick(e.target.value) })}>
          <option value="">any answer</option>
          {(["yes", "no", "too few", "not run", "fixed time"] as const).map((r) => (
            <option key={r} value={r}>
              {RANDOM_WORDS[r]}
            </option>
          ))}
        </select>
      </label>
      <label>
        SORT
        <select value={sort} onChange={(e) => setSort(e.target.value as LibrarySort)}>
          {SORTS.map((s) => (
            <option key={s.id} value={s.id}>
              {s.label}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

export function LibraryBody({ board, schema }: { board: LibraryBoard; schema: BuilderSchema | null }) {
  const [tab, setTab] = useState<LibraryTab>("worth");
  const [f, setF] = useState<LibraryFilters>(NO_FILTERS);
  const [sort, setSort] = useState<LibrarySort>("rank");
  const [panel, setPanel] = useState(false);
  const counts = tabCounts(board.results);
  const ideas = shownIdeas(board.results, tab, f, sort);
  const n = board.results.length;
  const set = filtersSet(f);
  return (
    <>
      <p className="lib-lead">
        {n} {n === 1 ? "candidate" : "candidates"} under test, <b>{board.library_trials} tries</b> counted across the library:{" "}
        {counts.worth} worth a look, {counts.declared} declared, {counts.out} screened out.
        {board.withheld > 0 ? <span className="muted"> {board.withheld} more withheld while licensed results are.</span> : null}
      </p>
      <div className="lib-tabs" role="tablist">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            className={tab === t.id ? "on" : ""}
            onClick={() => setTab(t.id)}
          >
            {t.label} {counts[t.id]}
          </button>
        ))}
      </div>
      <div className="lib-bar">
        <button type="button" className="btn btn-quiet" aria-expanded={panel} onClick={() => setPanel(!panel)}>
          filter &amp; sort
        </button>
        {set === 0 ? (
          <span className="muted lib-sm">no filters set</span>
        ) : (
          <button type="button" className="lib-link" onClick={() => setF(NO_FILTERS)}>
            {set} {set === 1 ? "filter" : "filters"} set · clear
          </button>
        )}
        <span className="muted lib-sm">
          {ideas.length} {ideas.length === 1 ? "candidate" : "candidates"} shown, {SORTS.find((s) => s.id === sort)!.label}
        </span>
      </div>
      {panel ? <Filters board={board} f={f} set={setF} sort={sort} setSort={setSort} /> : null}
      {ideas.length === 0 ? (
        <p className="muted">
          {n === 0 ? "No candidate has been screened yet: queue a scout batch from the advisor." : "No candidate on this tab matches."}
        </p>
      ) : (
        <>
          <div className="table-scroll lib-wide">
            <table className="data-table lib-table">
              <thead>
                <tr>
                  <th>Candidate and setting</th>
                  <th>From</th>
                  <th>Symbol</th>
                  <th>Structure</th>
                  <th>Entry</th>
                  <th className="num">Trades</th>
                  <th className="num">Net after fees</th>
                  <th>Against random entry</th>
                  <th className="num">Rank</th>
                  <th>State</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {ideas.map((idea) => (
                  <Fragment key={idea.result.name}>
                    <IdeaRows board={board} idea={idea} schema={schema} />
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
          <div className="lib-narrow">
            {ideas.map((idea) => (
              <IdeaCard key={idea.result.name} board={board} idea={idea} schema={schema} />
            ))}
          </div>
        </>
      )}
      <p className="muted lib-sm lib-foot">
        Net is after fees and slippage, over the design sessions only: the held-out sessions are never shown here. A random-entry answer is
        run for the setting as published and each setting that passed. The rank is across every try in the library. Save as automation saves
        it switched off, through the orchestrator’s editor; Declare drafts a register row for a setting that passed, with its sources and
        mechanism.
      </p>
    </>
  );
}

export function BacktestLibraryTab() {
  const q = useLibrary();
  const schema = useBuilderSchema().data?.schema ?? null;
  return (
    <>
      <p className="lib-q">Which automations are under test, and which survived?</p>
      <Card title="Automations under test" updatedAt={q.dataUpdatedAt || undefined} isError={q.isError}>
        {q.isLoading ? (
          <p className="muted">Reading the library…</p>
        ) : q.error || q.data === undefined ? (
          <p className="pnl-neg">{q.error instanceof Error ? q.error.message : "library unavailable"}</p>
        ) : (
          <LibraryBody board={q.data} schema={schema} />
        )}
      </Card>
    </>
  );
}

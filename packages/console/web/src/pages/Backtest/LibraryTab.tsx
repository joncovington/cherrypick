import { useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import type { BuilderSchema, LibraryBoard, LibraryResult, LibraryRow } from "@console/shared";
import { Card } from "../../components/DataTable";
import { TabStrip } from "../../components/TabStrip";
import { WarnChip } from "../../components/WarnChip";
import { toneOf } from "../../lib/attribution";
import { fmtCash } from "../../lib/format";
import { libraryDeclare, librarySave, useBuilderSchema, useLibraryBoard, useLibraryUncovered } from "../../lib/api";
import { UncoveredList } from "./LibraryUncovered";
import { FailedRunsChip, HandBuiltList, TestPanel, useHandBuilt } from "./LibraryHandBuilt";
import { MAX_RUNS } from "../../lib/runRef";
import {
  HAND_BUILT,
  NO_FILTERS,
  UNCOVERED,
  entryWords,
  openOf,
  tabOf,
  withAutomation,
  withTab,
  RANDOM_ANSWERS,
  SIGNAL_KINDS,
  filtersSet,
  firstSentence,
  pickKey,
  places,
  randomOf,
  insideOf,
  safeUrl,
  saveName,
  selectionOf,
  settingLabel,
  adaptedWords,
  shapeWords,
  shownIdeas,
  sourcesLabel,
  structureOf,
  tabCounts,
  type HandBuilt,
  type LibraryFilters,
  type LibrarySort,
  type LibraryTab,
  type RandomAnswer,
  type ShownIdea,
  type ShownTab,
} from "./libraryView";
import { CardWait } from "../../components/CardWait";

/**
 * Backtest → library (#1733): every candidate the advisor's scout admitted and the library screened,
 * each with its settings, read through `/api/backtest/library` (`backtest library results`). The figures
 * are the design sessions' only, the rank is across every try in the library and the random-entry answer
 * is the placebo's; nothing here recomputes one. Declare drafts a passing setting's register row (the
 * backtest decides whether it may); Save as automation saves the setting the library tested, off. A
 * licensed result is withheld by the server while licensed results are, and only its count arrives.
 * Not covered lists the candidates our data could not screen, with possible fixes (`LibraryUncovered`).
 * Hand-built lists the saved automations no register row names, each tested from its row
 * (`LibraryHandBuilt`). The tab and the open hand-built automation are in the address
 * (`?tab=hand-built&automation=<name>`), so a link lands on one and a reload keeps it.
 */

const TABS: Array<{ id: LibraryTab; label: string }> = [
  { id: "worth", label: "Worth a look" },
  { id: "declared", label: "Declared" },
  { id: "out", label: "Screened out" },
];

const SORTS: Array<{ id: LibrarySort; label: string }> = [
  { id: "rank", label: "rank, best first" },
  { id: "net", label: "net after fees and slippage" },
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

function RandomCell({ result, row }: { result: LibraryResult; row: LibraryRow }) {
  const r = randomOf(result, row);
  if (r === "not run" && !row.passes && row.id !== "base") return <span className="muted">not run: did not pass</span>;
  const inside = insideOf(row);
  return (
    <>
      <span className={answerTone(r)}>{RANDOM_WORDS[r]}</span>
      {inside !== null ? (
        <div className="lib-sm">
          <span className="muted">inside its filters: </span>
          <span className={answerTone(inside)}>{RANDOM_WORDS[inside]}</span>
        </div>
      ) : null}
    </>
  );
}

function answerTone(r: RandomAnswer): string {
  return r === "yes" ? "lib-pass" : r === "no" ? "lib-fail" : "muted";
}

function RankCell({ place, result, row }: { place: Map<string, string>; result: LibraryResult; row: LibraryRow }) {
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
      {place.get(`${result.name} ${row.id}`) ?? "ranked"}
      {row.rank.dsr !== null ? <div className="muted lib-sm">beats luck: {row.rank.dsr.toFixed(2)}</div> : null}
    </>
  );
}

export function Actions({ result, row }: { result: LibraryResult; row: LibraryRow }) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [naming, setNaming] = useState<string | null>(null);
  const declared = result.declared.includes(row.id);
  // Its register item (#1772); a point in its result and not in the register may be declared again.
  const item = result.items?.[row.id];
  const unregistered = declared && result.items !== undefined && item === undefined;
  const declare = async () => {
    setBusy(true);
    const out = await libraryDeclare(result.name, row.id);
    setBusy(false);
    setNote(out.ok ? `declared as item ${out.item ?? "?"}: its row is in the register` : (out.error ?? "refused"));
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
      {declared ? <span className="chip chip-ok">{item !== undefined ? `declared · item ${item}` : "declared"}</span> : null}
      {unregistered ? (
        <button
          type="button"
          className="btn"
          disabled={busy}
          title="write its register row from the drafted one"
          onClick={() => void declare()}
        >
          Declare again
        </button>
      ) : null}
      {!declared && row.passes ? (
        <button
          type="button"
          className="btn"
          disabled={busy || row.why_not !== null}
          title={row.why_not ?? "write its register row"}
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
            {sources.map((s, i) => {
              const href = s.url ? safeUrl(s.url) : null;
              return (
                <li key={i}>
                  {href !== null ? (
                    <a href={href} target="_blank" rel="noreferrer noopener">
                      {s.title ?? href}
                    </a>
                  ) : (
                    (s.title ?? s.url ?? "a source")
                  )}
                  {s.passage ? <q> {s.passage}</q> : null}
                </li>
              );
            })}
          </ol>
        </div>
      ) : null}
      {result.automations_refused !== null ? <div className="muted lib-sm">Nothing to save: {result.automations_refused}.</div> : null}
    </div>
  );
}

/** The settings ticked to set side by side in Compare › settings, by result and point. */
interface Selection {
  picked: Set<string>;
  toggle: (result: LibraryResult, row: LibraryRow) => void;
}

function PickBox({ sel, result, row }: { sel: Selection; result: LibraryResult; row: LibraryRow }) {
  const on = sel.picked.has(pickKey(result, row));
  const why =
    row.automation === null
      ? "its settings could not be read"
      : !on && sel.picked.size >= MAX_RUNS
        ? `at most ${MAX_RUNS} side by side`
        : null;
  return (
    <label className="lib-pick" title={why ?? undefined}>
      <input
        type="checkbox"
        checked={on}
        disabled={why !== null}
        aria-label={`Select ${settingLabel(row, result.candidate)} to compare`}
        onChange={() => sel.toggle(result, row)}
      />
    </label>
  );
}

/** The ticked settings, named by idea, and the link that sets them side by side. */
function SelectionBar({ board, picked, clear }: { board: LibraryBoard; picked: Set<string>; clear: () => void }) {
  const s = selectionOf(board, picked);
  if (s.count === 0) return null;
  return (
    <div className="lib-selbar" role="status">
      <b>
        {s.count} {s.count === 1 ? "setting" : "settings"} selected
      </b>
      <span className="muted">{s.named}</span>
      <span className="lib-grow" />
      <Link className="btn btn-primary" to={s.href}>
        Compare settings
      </Link>
      <button type="button" className="btn btn-quiet" onClick={clear}>
        Clear
      </button>
    </div>
  );
}

interface IdeaProps {
  sel: Selection;
  place: Map<string, string>;
  idea: ShownIdea;
  schema: BuilderSchema | null;
}

/** An idea's open, all-settings and sources state, and the settings it shows (`first` of them until all). */
function useIdea(idea: ShownIdea, first: number) {
  const [open, setOpen] = useState(true);
  const [all, setAll] = useState(false);
  const [sources, setSources] = useState(false);
  const rows = all ? idea.rows : idea.rows.slice(0, first);
  return { open, setOpen, setAll, sources, setSources, rows, hidden: idea.rows.length - rows.length };
}
type IdeaState = ReturnType<typeof useIdea>;

function IdeaToggle({ result, s }: { result: LibraryResult; s: IdeaState }) {
  return (
    <button type="button" className="lib-exp" aria-expanded={s.open} onClick={() => s.setOpen(!s.open)}>
      <span className="lib-car">{s.open ? "▾" : "▸"}</span>
      <b>{result.candidate.title}</b>
      {result.candidate.adapted ? <span className="chip lib-adapted">{adaptedWords(result.candidate)}</span> : null}
    </button>
  );
}

function IdeaLine({ result, s }: { result: LibraryResult; s: IdeaState }) {
  return (
    <>
      {result.candidate.mechanism ? `${firstSentence(result.candidate.mechanism)} ` : ""}
      <button type="button" className="lib-link" aria-expanded={s.sources} onClick={() => s.setSources(!s.sources)}>
        {sourcesLabel(result)}
      </button>
    </>
  );
}

function MoreButton({ s }: { s: IdeaState }) {
  return (
    <button type="button" className="lib-link" onClick={() => s.setAll(true)}>
      + {s.hidden} more {s.hidden === 1 ? "setting" : "settings"}
    </button>
  );
}

function IdeaRows({ sel, place, idea, schema }: IdeaProps) {
  const s = useIdea(idea, FIRST_SETTINGS);
  const { result } = idea;
  return (
    <>
      <tr className="lib-idea">
        <td />
        <td className="lib-title">
          <IdeaToggle result={result} s={s} />
          <div className="muted lib-sm lib-under">
            <IdeaLine result={result} s={s} />
          </div>
        </td>
        <td>scout</td>
        <td colSpan={7} />
        <td>{stateChip(result)}</td>
        <td />
      </tr>
      {s.open
        ? s.rows.map((row) => (
            <tr key={row.id} className={row.id === "base" ? "lib-pt lib-base" : "lib-pt"}>
              <td className="lib-pick-cell">
                <PickBox sel={sel} result={result} row={row} />
              </td>
              <td className="lib-setting">
                <b>{settingLabel(row, result.candidate)}</b>
              </td>
              <td />
              <td>{result.symbol}</td>
              <td className="lib-shape">{shapeWords(row.automation)}</td>
              <td className="lib-entry">{entryWords(schema, row.automation)}</td>
              <td className="num">{row.trades}</td>
              <td className="num">
                <span className={toneOf(row.net)}>{fmtCash(row.net)}</span>
              </td>
              <td className="lib-random">
                <RandomCell result={result} row={row} />
              </td>
              <td className="num lib-rank">
                <RankCell place={place} result={result} row={row} />
              </td>
              <td />
              <td className="lib-act-cell">
                <Actions result={result} row={row} />
              </td>
            </tr>
          ))
        : null}
      {s.open && s.hidden > 0 ? (
        <tr className="lib-pt">
          <td />
          <td colSpan={11}>
            <MoreButton s={s} />
          </td>
        </tr>
      ) : null}
      {s.sources ? (
        <tr className="lib-src">
          <td colSpan={12}>
            <Sources result={result} />
          </td>
        </tr>
      ) : null}
    </>
  );
}

/** A phone's card shows one setting fewer before "more": each setting is a block of its own there. */
function IdeaCard({ sel, place, idea, schema }: IdeaProps) {
  const s = useIdea(idea, FIRST_SETTINGS - 1);
  const { result } = idea;
  const first = idea.rows[0]?.automation ?? null;
  return (
    <div className="lib-card">
      <div className="lib-card-head">
        <IdeaToggle result={result} s={s} />
        <div className="muted lib-sm">
          <IdeaLine result={result} s={s} /> · from scout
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
        ? s.rows.map((row) => (
            <div key={row.id} className="lib-card-pt">
              <div className="lib-card-set">
                <PickBox sel={sel} result={result} row={row} />
                <b>{settingLabel(row, result.candidate)}</b>
              </div>
              <div className="lib-kv">
                <span>trades</span>
                <div>{row.trades}</div>
                <span>net after fees and slippage</span>
                <div className="num">
                  <span className={toneOf(row.net)}>{fmtCash(row.net)}</span>
                </div>
                <span>random entry</span>
                <div>
                  <RandomCell result={result} row={row} />
                </div>
                <span>rank</span>
                <div>
                  <RankCell place={place} result={result} row={row} />
                </div>
              </div>
              <Actions result={result} row={row} />
            </div>
          ))
        : null}
      {s.open && s.hidden > 0 ? (
        <div className="lib-card-pt">
          <MoreButton s={s} />
        </div>
      ) : null}
    </div>
  );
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
          {RANDOM_ANSWERS.map((r) => (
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

/** A tab's count, or that its read has not answered ("…") or failed ("—"): never a zero nobody read. */
function TabCount({ n, failed }: { n: number | undefined; failed: boolean }) {
  if (n !== undefined) return <>{n}</>;
  return <span title={failed ? "could not be read" : "not read yet"}>{failed ? "—" : "…"}</span>;
}

/**
 * The lead line, the tabs and the open tab. Each tab draws from its own read: Hand-built and Not covered
 * never wait on the library's, which is the slowest here; the other three do.
 */
export function LibraryBody({
  board,
  failed = false,
  schema,
  hand,
  handNote = null,
  handReading = false,
}: {
  /** Undefined until the library has been read once. */
  board: LibraryBoard | undefined;
  /** The library's last read failed. */
  failed?: boolean;
  schema: BuilderSchema | null;
  /** The hand-built automations, newest run first. */
  hand: HandBuilt[];
  /** Why there are none to list yet: still reading, or the read failed. */
  handNote?: string | null;
  /** The saved automations are still being read. */
  handReading?: boolean;
}) {
  const [params, setParams] = useSearchParams();
  const tab = tabOf(params);
  // Functional and replaced: a tab or a row is a view of this page, and every other parameter stays.
  const setTab = (t: ShownTab) => setParams((was) => withTab(was, t), { replace: true });
  const open = openOf(
    params,
    hand.map((h) => h.name),
  );
  const setOpen = (name: string | null) => setParams((was) => withAutomation(was, name), { replace: true });
  /** An automation the address names that the tab does not list. */
  const unlisted = tab === HAND_BUILT && open === null ? params.get("automation") : null;
  const uncovered = useLibraryUncovered();
  const [f, setF] = useState<LibraryFilters>(NO_FILTERS);
  const [sort, setSort] = useState<LibrarySort>("rank");
  const [panel, setPanel] = useState(false);
  const counts = useMemo(() => (board === undefined ? undefined : tabCounts(board.results)), [board]);
  const scout = tab !== UNCOVERED && tab !== HAND_BUILT;
  const ideas = useMemo(() => (scout && board !== undefined ? shownIdeas(board.results, tab, f, sort) : []), [board, scout, tab, f, sort]);
  const place = useMemo(() => places(board?.ranking ?? []), [board]);
  const [picked, setPicked] = useState<Set<string>>(() => new Set());
  const sel: Selection = {
    picked,
    toggle: (result, row) =>
      setPicked((was) => {
        const next = new Set(was);
        const k = pickKey(result, row);
        if (!next.delete(k)) next.add(k);
        return next;
      }),
  };
  const n = board?.results.length ?? 0;
  const set = filtersSet(f);
  // A note with nothing listed says the saved automations are not read, so their number is not known.
  const handCount = hand.length === 0 && handNote !== null ? undefined : hand.length;
  const handFailed = handCount === undefined && !handReading;
  return (
    <div className="lib-body">
      <p className="lib-lead">
        {board !== undefined && counts !== undefined ? (
          <>
            {n} {n === 1 ? "candidate" : "candidates"} under test, <b>{board.library_trials} tries</b> counted across the library:{" "}
            {counts.worth} worth a look, {counts.declared} declared, {counts.out} screened out.
          </>
        ) : (
          <span className="muted">{failed ? "No read of the library to show yet." : "Reading the library…"}</span>
        )}
        {handCount !== undefined ? ` ${handCount} hand-built.` : null}
        {board !== undefined && board.withheld > 0 ? (
          <span className="muted"> {board.withheld} more withheld while licensed results are.</span>
        ) : null}
      </p>
      <TabStrip>
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            className={tab === t.id ? "study-tab is-on" : "study-tab"}
            onClick={() => setTab(t.id)}
          >
            {t.label} <TabCount n={counts?.[t.id]} failed={failed} />
          </button>
        ))}
        <button
          type="button"
          role="tab"
          aria-selected={tab === HAND_BUILT}
          className={tab === HAND_BUILT ? "study-tab is-on" : "study-tab"}
          onClick={() => setTab(HAND_BUILT)}
        >
          Hand-built <TabCount n={handCount} failed={handFailed} />
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === UNCOVERED}
          className={tab === UNCOVERED ? "study-tab is-on" : "study-tab"}
          onClick={() => setTab(UNCOVERED)}
        >
          Not covered <TabCount n={uncovered.data?.candidates.length} failed={uncovered.isError} />
        </button>
      </TabStrip>
      {tab === UNCOVERED ? (
        uncovered.data !== undefined ? (
          <UncoveredList board={uncovered.data} />
        ) : uncovered.isLoading ? (
          <p className="muted">Asking how each refused candidate stands now…</p>
        ) : (
          <p className="pnl-neg">{uncovered.error instanceof Error ? uncovered.error.message : "the review is unavailable"}</p>
        )
      ) : null}
      {tab === HAND_BUILT ? (
        hand.length === 0 ? (
          <p className="muted">{handNote ?? "No saved automation to test: save one in the Builder and it is tested from here."}</p>
        ) : (
          <>
            <div className="lib-bar">
              <span className="muted lib-sm">
                {hand.length} {hand.length === 1 ? "automation" : "automations"} shown, newest run first
              </span>
            </div>
            {unlisted !== null ? <p className="muted">{unlisted} is not listed here: it is retired or no longer saved.</p> : null}
            <HandBuiltList rows={hand} schema={schema} open={open} onOpen={setOpen} panel={(r) => <TestPanel key={r.name} a={r.saved} />} />
          </>
        )
      ) : null}
      {!scout ? null : board === undefined ? (
        // The lead line says a failed read; the chip at the card's head says why.
        failed ? null : (
          <CardWait shape="table" />
        )
      ) : (
        <>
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
                      <th className="lib-pick-cell" aria-label="compare" />
                      <th>Candidate and setting</th>
                      <th>From</th>
                      <th>Symbol</th>
                      <th>Structure</th>
                      <th>Entry</th>
                      <th className="num">Trades</th>
                      <th className="num">Net after fees and slippage</th>
                      <th>Against random entry</th>
                      <th className="num">Rank</th>
                      <th>State</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {ideas.map((idea) => (
                      <IdeaRows key={idea.result.name} sel={sel} place={place} idea={idea} schema={schema} />
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="lib-narrow">
                {ideas.map((idea) => (
                  <IdeaCard key={idea.result.name} sel={sel} place={place} idea={idea} schema={schema} />
                ))}
              </div>
            </>
          )}
          <SelectionBar board={board} picked={picked} clear={() => setPicked(new Set())} />
          <p className="muted lib-sm lib-foot">
            Net is after fees and slippage, over the design sessions only: the held-out sessions are never shown here. A random-entry answer
            is run for the setting as published and each setting that passed. The rank is across every try in the library. Save as
            automation saves it switched off, through the orchestrator’s editor; Declare writes a register row for a setting that passed,
            with its sources and mechanism, and the studies board shows it by its item number.
          </p>
        </>
      )}
    </div>
  );
}

/**
 * Why the library's read last failed, held across the page's next ask. A failed read with nothing
 * kept goes back to pending when it is asked again and its error is cleared, so the reason is carried
 * here until a read succeeds.
 */
export function heldReason(held: string | null, q: { error: unknown; isSuccess: boolean }): string | null {
  if (q.error) return q.error instanceof Error ? q.error.message : "library unavailable";
  return q.isSuccess ? null : held;
}

/**
 * The library's card from one state of its read. A failed read is a chip at the head with the
 * server's reason, never a line in the body, and the last good board stays drawn under it. The tabs
 * draw before any board does.
 */
export function LibraryCard({
  board,
  reason,
  updatedAt,
  schema,
  hand,
  handNote,
  handReading = false,
}: {
  board: LibraryBoard | undefined;
  /** Why the last read failed; null while none has. */
  reason: string | null;
  /** When the board on screen was read. */
  updatedAt?: number;
  schema: BuilderSchema | null;
  hand: HandBuilt[];
  handNote: string | null;
  handReading?: boolean;
}) {
  const failedRuns = hand.some((r) => r.failed > 0) ? <FailedRunsChip key="runs" rows={hand} /> : null;
  const failedRead =
    reason !== null ? (
      <WarnChip key="read" tone="bad" label="library read failed" title="The library could not be read">
        {reason}
      </WarnChip>
    ) : null;
  const warnings = [failedRead, failedRuns].filter((w) => w !== null);
  return (
    <Card
      title="Automations under test"
      updatedAt={updatedAt || undefined}
      isError={reason !== null && board !== undefined}
      warnings={warnings}
    >
      <LibraryBody board={board} failed={reason !== null} schema={schema} hand={hand} handNote={handNote} handReading={handReading} />
    </Card>
  );
}

/** Held outside the component: leaving the page and coming back mounts the failed read as pending
 *  again, and the reason must still be on the chip. */
let lastReason: string | null = null;

export function BacktestLibraryTab() {
  const q = useLibraryBoard();
  const schema = useBuilderSchema().data?.schema ?? null;
  const hand = useHandBuilt();
  lastReason = heldReason(lastReason, q);
  return (
    <>
      <p className="lib-q">Which automations are under test, and which survived?</p>
      <LibraryCard
        board={q.data}
        reason={lastReason}
        updatedAt={q.dataUpdatedAt}
        schema={schema}
        hand={hand.rows}
        handNote={hand.note}
        handReading={hand.reading}
      />
    </>
  );
}

import { useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import type { BridgedResult, BuilderAutomation, BuilderSchema, ResearchQueue, ResearchTask } from "@console/shared";
import {
  builderBacktest,
  builderFindIdeas,
  builderReference,
  builderSuggestVariants,
  builderTrySettings,
  gridDeclare,
  gridHoldout,
  ideaDeclare,
  ideaHoldout,
  useAutomationsBuilder,
  useAutomationsReadiness,
  useBuilderRuns,
  useGridResult,
  useGrids,
  useGroupsEdit,
  useIdeaSearch,
  useIdeaSearches,
  useVariantBatch,
  useVariantBatches,
  variantDeclare,
  variantHoldout,
} from "../../lib/api";
import { useBridged } from "../../lib/bridged";
import { fmtMoney } from "../../lib/format";
import { useFeatures } from "../../lib/useFeatures";
import { variantsOffReason } from "../../lib/visibility";
import { CardHelpButton, HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { WarnChip } from "../../components/WarnChip";
import { AddToFullSet, SuggestionLine, runBlocked, windowLabel } from "../Builder/BuilderPage";
import { SECTION_HELP } from "../Builder/BuilderHelp";
import { RunCardPanel } from "../Builder/BuilderRunCard";
import { Action as IdeaAction, IdeaSearchView, rowState } from "../Builder/BuilderIdeas";
import { GridView, RowAction, gridRowState } from "../Builder/BuilderGrid";
import { VariantView } from "../Builder/BuilderVariants";
import { useBuilderAct } from "../Builder/BuilderResult";
import {
  entryWords,
  failedRuns,
  handBuilt,
  lastRunWords,
  panelRuns,
  retiredNames,
  shapeWords,
  shownResult,
  stateWords,
  withPicked,
  type HandBuilt,
  type PanelRun,
} from "./libraryView";
import { CardWait } from "../../components/CardWait";

/**
 * Backtest › library's Hand-built tab (#1774): every saved automation that is not retired, and the one
 * place a saved automation is tested. A row opens its Test it panel: the window, the four starts (an
 * explore run, an idea search, a settings grid, a batch of variants), every run of it in one list and
 * one result of each search: the newest, or the one a row of the list opened. Each start is the Builder's own route with the Builder's own body,
 * and each result is read through the Builder's own gated reads: a licensed result stays withheld while
 * licensed results are, and only its count arrives. Nothing here writes a config or turns anything on.
 */

// ---------------------------------------------------------------------------------- the tab's read
const QUIET_MS = 60_000;
const LIVE_MS = 5_000;
const TEST_STUDIES = new Set(["builder", "ideas", "grid", "variants"]);

/** Poll fast only while a test of some automation is queued or running. */
function pollMs(data: BridgedResult<ResearchQueue> | undefined): number {
  const live = data?.data?.tasks.some((t) => TEST_STUDIES.has(t.study) && (t.status === "queued" || t.status === "running"));
  return live ? LIVE_MS : QUIET_MS;
}

/** A read as it stands: `data` is its last good answer, kept through a later failure. */
type Read<T> = { data?: T | undefined; isLoading: boolean };
export interface HandBuiltRead {
  rows: HandBuilt[];
  /** Why there are none to list. */
  note: string | null;
  /** They are not listed because the reads have not answered yet. */
  reading: boolean;
}

/** The tab's rows from the state of its four reads. The queue and the readiness read only add to a row:
 *  without them it still lists, its runs as not read. */
export function handBuiltRead(
  builder: Read<{ automations: BuilderAutomation[]; error: string | null }>,
  groups: Read<Parameters<typeof retiredNames>[0]>,
  tasks: ResearchTask[] | undefined,
  readiness: Parameters<typeof handBuilt>[3],
): HandBuiltRead {
  const none = (note: string, reading = false): HandBuiltRead => ({ rows: [], note, reading });
  if (builder.isLoading || groups.isLoading) return none("Reading the saved automations…", true);
  if (builder.data === undefined) return none("The saved automations could not be read.");
  // Without the groups a retired automation cannot be told apart, so none is listed.
  if (groups.data === undefined) return none("The automations' groups could not be read, so which are retired is not known.");
  const read = tasks !== undefined && readiness !== undefined;
  const rows = handBuilt(builder.data.automations, retiredNames(groups.data), tasks ?? [], readiness, read);
  return { rows, note: builder.data.error, reading: false };
}

export function useHandBuilt(): HandBuiltRead {
  const { data, isLoading } = useAutomationsBuilder();
  const groupsRead = useGroupsEdit();
  const [groups, groupsLoading] = [groupsRead.data, groupsRead.isLoading];
  const readiness = useAutomationsReadiness().data?.automations;
  const queue = useBridged<ResearchQueue>(["backtest", "queue"], "/api/backtest/queue", pollMs).data?.data?.tasks;
  return useMemo(
    () => handBuiltRead({ data, isLoading }, { data: groups, isLoading: groupsLoading }, queue, readiness),
    [data, isLoading, groups, groupsLoading, queue, readiness],
  );
}

/** The chip at the card's top right while a hand-built automation's run has failed and nothing has
 *  answered it. */
export function FailedRunsChip({ rows }: { rows: HandBuilt[] }) {
  const n = failedRuns(rows);
  if (n === 0) return null;
  const failed = rows.filter((r) => r.failed > 0);
  return (
    <WarnChip tone="warn" label={`${n} failed ${n === 1 ? "run" : "runs"}`} title="A test of a hand-built automation failed">
      <ul className="rdy-list">
        {failed.map((r) => (
          <li key={r.name}>
            <Link to={`/backtest/library?tab=hand-built&automation=${encodeURIComponent(r.name)}`}>{r.name}</Link>: {r.failed}
          </li>
        ))}
      </ul>
    </WarnChip>
  );
}

// ---------------------------------------------------------------------------------- the list
const STATE_CHIP: Record<HandBuilt["state"], string> = {
  testing: "chip chip-hold",
  failed: "chip chip-bad",
  reference: "chip chip-ok",
  run: "chip",
  none: "chip muted",
  unread: "chip muted",
};

/** The tab's rows: a table on a wide screen, From and Entry folded under other cells on a tablet, a card
 *  each on a phone. One row's panel opens in place, under it. */
export function HandBuiltList({
  rows,
  schema,
  open,
  onOpen,
  panel,
}: {
  rows: HandBuilt[];
  schema: BuilderSchema | null;
  open: string | null;
  onOpen: (name: string | null) => void;
  panel: (row: HandBuilt) => ReactNode;
}) {
  return (
    <div className="hb-list" role="table" aria-label="Hand-built automations">
      <div className="hb-row hb-head" role="row">
        <span role="columnheader">Automation</span>
        <span role="columnheader" className="hb-from">
          From
        </span>
        <span role="columnheader">Symbol</span>
        <span role="columnheader">Structure</span>
        <span role="columnheader" className="hb-entry">
          Entry
        </span>
        <span role="columnheader">Last run</span>
        <span role="columnheader">State</span>
      </div>
      {rows.map((r) => {
        const isOpen = r.name === open;
        const entry = entryWords(schema, r.automation);
        return (
          <div key={r.name} className={isOpen ? "hb-item is-open" : "hb-item"}>
            <div className="hb-row" role="row">
              <div className="hb-name" role="cell">
                <button type="button" className="lib-exp" aria-expanded={isOpen} onClick={() => onOpen(isOpen ? null : r.name)}>
                  <span className="lib-car">{isOpen ? "▾" : "▸"}</span>
                  <b>{r.name}</b>
                </button>
                <div className="muted lib-sm lib-under">
                  {r.saved.register === null ? "hand-built · " : <span className="hb-from-under">{r.from} · </span>}
                  <Link to={`/automations/builder?automation=${encodeURIComponent(r.name)}`}>open in builder ›</Link>
                </div>
              </div>
              <div className="hb-from" role="cell">
                {r.from}
              </div>
              <div className="hb-sym" role="cell">
                {r.symbol}
              </div>
              <div className="hb-struct" role="cell">
                {shapeWords(r.automation)}
                <div className="muted lib-sm hb-entry-under">{entry}</div>
              </div>
              <div className="hb-entry" role="cell">
                {entry}
              </div>
              <div className="hb-last" role="cell">
                {lastRunWords(r)}
              </div>
              <div className="hb-state" role="cell">
                <span className={STATE_CHIP[r.state]}>{stateWords(r)}</span>
              </div>
            </div>
            {isOpen ? <div className="hb-open">{panel(r)}</div> : null}
          </div>
        );
      })}
    </div>
  );
}

// ---------------------------------------------------------------------------------- the starts
export type StartKind = "explore" | "ideas" | "settings" | "variants";

const STARTS: Array<{ kind: StartKind; label: string }> = [
  { kind: "explore", label: "Explore run" },
  { kind: "ideas", label: "Find ideas" },
  { kind: "settings", label: "Try settings" },
  { kind: "variants", label: "Suggest variants" },
];

/** One start, by the route and the body the Builder sent for it; its answer in a sentence. */
export async function startTest(
  kind: StartKind,
  name: string,
  opts: { window?: string; oneContract?: boolean; goOn?: boolean } = {},
): Promise<{ ok: boolean; text: string }> {
  if (kind === "explore") {
    const r = await builderBacktest(name, opts.window, { oneContract: opts.oneContract, goOn: opts.goOn });
    if (!r.ok) return { ok: false, text: `Not queued: ${r.error ?? "refused"}` };
    const how = [r.one_contract ? "at one contract" : null, r.go_on ? "past the pre-flight" : null].filter(Boolean).join(", ");
    return {
      ok: true,
      text: `Queued ${r.run ?? "the run"} (task ${String(r.task ?? "?")}), ${r.window?.[0] ?? "?"} to ${r.window?.[1] ?? "?"}${how ? `, ${how}` : ""}.`,
    };
  }
  if (kind === "ideas") {
    const r = await builderFindIdeas(name);
    return { ok: r.ok, text: r.ok ? `Queued (task ${String(r.task ?? "?")}), split fixed at ${r.split ?? "?"}.` : (r.error ?? "refused") };
  }
  if (kind === "settings") {
    const r = await builderTrySettings(name);
    return {
      ok: r.ok,
      text: r.ok
        ? `Queued (task ${String(r.task ?? "?")}), split fixed at ${r.split ?? "?"}. Each setting is a full replay.`
        : (r.error ?? "refused"),
    };
  }
  const r = await builderSuggestVariants(name);
  return {
    ok: r.ok,
    text: r.ok
      ? `Queued: the model's call, then the replay of what it proposes, split fixed at ${r.split ?? "?"}.`
      : (r.error ?? "refused"),
  };
}

/** The query each start's list is read under, refetched once it is queued. */
const LIST_KEY: Record<StartKind, string> = {
  explore: "automations-builder-runs",
  ideas: "automations-builder-ideas",
  settings: "automations-builder-grids",
  variants: "automations-builder-variants",
};

// ---------------------------------------------------------------------------------- the panel
const TEST_HELP: CardHelpContent = {
  title: "Testing a saved automation",
  body: (
    <>
      <HelpSection title="Explore run">
        <p>
          Queues the saved automation over the window you pick, each a span one of our stores holds for every block (the vendor&apos;s only
          where it reaches further back than ours). It is descriptive, never a trial or a verdict, and moves no label. Before it replays, a
          pre-flight reads a few sessions for whether the store can price it, and stops a run it cannot; Run anyway queues it again past
          that, over the window and sizing chosen.
        </p>
      </HelpSection>
      <HelpSection title="One contract">
        <p>
          Read an automation at one contract first: whether the trade works, before how its sizing behaves. A one-contract run is never
          pinned as the reference or read for a budget.
        </p>
      </HelpSection>
      <HelpSection title="Versions tried">
        <p>Explore runs are not trials, so a study declared later should name how many versions were looked at first.</p>
      </HelpSection>
      <HelpSection title="The reference">
        <p>
          The automation&apos;s page sets paper against the run you pin with Use as reference, and the yardstick moves only when you pin
          another.
        </p>
      </HelpSection>
      <HelpSection title="Declare and Promote">
        <p>
          Declare is a study declaration made and reviewed outside the page. Promote turns the automation on, which stays a hand edit or its
          group&apos;s switch.
        </p>
      </HelpSection>
    </>
  ),
};

/** "3001021000" as "01-02 10:00", the way the Builder named a run. */
function stampLabel(stamp: string): string {
  const m = /^\d{2}(\d{2})(\d{2})(\d{2})(\d{2})$/.exec(stamp);
  return m ? `${m[1]}-${m[2]} ${m[3]}:${m[4]}` : "—";
}

function StatusChip({ r }: { r: PanelRun }) {
  if (r.status === "done") return <span className="chip chip-ok">done</span>;
  if (r.status === "running") return <span className="chip chip-hold">running</span>;
  if (r.status === "failed") return <span className="chip chip-bad">{r.preflight ? "failed · pre-flight" : "failed"}</span>;
  return <span className={r.status === "stopped" ? "chip chip-warn" : "chip"}>{r.status}</span>;
}

export function TestPanelView({
  a,
  versions,
  rows,
  withheld,
  chosen,
  onChoose,
  oneContract,
  onOneContract,
  busy,
  note,
  onStart,
  onRunAnyway,
  onOpen,
  onPin,
  pinning,
  variantsOff,
  runsNote = null,
  shown = [],
  onShow = () => {},
  children,
}: {
  a: BuilderAutomation;
  /** Finished explore runs the server sent: the versions tried on this data. Null until they are read. */
  versions: number | null;
  rows: PanelRun[];
  /** Licensed results left out of every list while licensed results are withheld. */
  withheld: number;
  chosen: string | null;
  onChoose: (key: string) => void;
  oneContract: boolean;
  onOneContract: (on: boolean) => void;
  busy: boolean;
  note: { ok: boolean; text: string } | null;
  onStart: (kind: StartKind) => void;
  onRunAnyway: () => void;
  onOpen: (run: string) => void;
  onPin: (run: string | null) => void;
  pinning: boolean;
  variantsOff: string | null;
  /** Why the runs cannot be listed yet: still reading, or the read failed. */
  runsNote?: string | null;
  /** The search, grid and batch drawn in the blocks below the list. */
  shown?: string[];
  /** Draw another finished search, grid or batch in its block. */
  onShow?: (result: string) => void;
  children?: ReactNode;
}) {
  const windows = a.suggestion?.windows ?? [];
  const pick = windows.find((w) => w.key === chosen) ?? null;
  const why = runBlocked(a, false, { kind: "saved", name: a.name });
  const off: Record<StartKind, string | null> = { explore: why, ideas: null, settings: null, variants: variantsOff };
  return (
    <div className="hb-panel">
      <div className="hb-panel-head">
        <h3 className="hb-ttl">Test it</h3>
        <CardHelpButton cardTitle="Test it" help={TEST_HELP} />
        <span className="lib-grow" />
        <span className="hb-chips">
          <WarnChip
            tone={versions !== null && versions > 0 ? "warn" : "plain"}
            label={versions === null ? "versions tried: not read" : `${versions} ${versions === 1 ? "version" : "versions"} tried`}
            title="Versions tried on this data"
          >
            Explore runs are not trials, so a study declared later should name how many versions were looked at first.
          </WarnChip>
          <span className="chip" title="Every test reads the automation as it is saved">
            saved, unedited
          </span>
          {pick?.licensed ? (
            <span className="chip" title="Its result is licensed: it stays on this machine and shows only while licensed results may">
              licensed data
            </span>
          ) : null}
        </span>
      </div>
      {a.suggestion ? <SuggestionLine s={a.suggestion} /> : null}
      {a.suggestion ? <AddToFullSet name={a.name} symbol={a.symbol} s={a.suggestion} /> : null}
      <div className="hb-over">
        <span className="hb-lbl">Over</span>
        <select
          className="builder-input hb-window"
          aria-label="Over"
          value={chosen ?? ""}
          disabled={busy || windows.length === 0}
          onChange={(e) => onChoose(e.currentTarget.value)}
        >
          {windows.length === 0 ? <option value="">no window our stores hold</option> : null}
          {windows.map((w) => (
            <option key={w.key} value={w.key}>
              {windowLabel(w)}
            </option>
          ))}
        </select>
        <label className="hb-one" title="Replays at one contract, its group's caps set aside, without saving a copy">
          <input type="checkbox" checked={oneContract} disabled={busy} onChange={(e) => onOneContract(e.currentTarget.checked)} />
          one contract
        </label>
        <span className="lib-grow" />
        <button
          type="button"
          className="btn"
          disabled
          title="A study declaration (RULE, CHAIN, the register row) is written and reviewed outside the page"
        >
          Declare…
        </button>
        <button type="button" className="btn" disabled title="Turning an automation on is a hand edit or its group's switch">
          Promote to paper
        </button>
      </div>
      {pick ? (
        <p className="muted lib-sm hb-window-note">
          {pick.source}: {pick.holds}.{pick.thin ? " A thin span: sessions it lacks are skipped, not filled." : ""}
        </p>
      ) : null}
      <div className="hb-starts">
        {STARTS.map((s) => (
          <button
            key={s.kind}
            type="button"
            className={s.kind === "explore" ? "btn btn-primary" : "btn"}
            disabled={busy || off[s.kind] !== null}
            title={off[s.kind] ?? undefined}
            onClick={() => onStart(s.kind)}
          >
            {s.label}
          </button>
        ))}
      </div>
      {note ? (
        <p className={note.ok ? "builder-check" : "error"} role="status">
          {note.text}
        </p>
      ) : null}
      <div className="hb-runs" role="table" aria-label="Runs of this automation">
        <div className="hb-run hb-run-head" role="row">
          <span role="columnheader">Run</span>
          <span role="columnheader">Kind and change</span>
          <span role="columnheader" className="num">
            Trades
          </span>
          <span role="columnheader" className="num">
            Net after fees and slippage
          </span>
          <span role="columnheader">Status</span>
          <span role="columnheader" aria-label="actions" />
        </div>
        {rows.map((r) => (
          <div key={r.key} className="hb-run" role="row">
            <div role="cell">
              <span className="hb-when">{stampLabel(r.stamp)}</span>
              {r.sizing ? <span className="chip hb-sizing">{r.sizing}</span> : null}
            </div>
            <div role="cell">
              {r.kind}
              {r.change ? <div className="muted lib-sm">{r.change}</div> : null}
            </div>
            <div role="cell" className="hb-figs" data-label="trades">
              {r.run !== null ? <span className="hb-fig num">{r.trades ?? "—"}</span> : null}
            </div>
            <div role="cell" className="hb-figs" data-label="net after fees and slippage">
              {r.run !== null ? <span className="hb-fig num">{fmtMoney(r.net)}</span> : null}
            </div>
            <div role="cell">
              <StatusChip r={r} />
              {r.status !== "done" && r.note ? <div className="muted lib-sm hb-why">{r.note}</div> : null}
            </div>
            <div role="cell" className="hb-acts">
              {r.run !== null ? (
                <button type="button" className="btn" onClick={() => onOpen(r.run!)}>
                  Open result
                </button>
              ) : null}
              {r.result === null ? null : shown.includes(r.result) ? (
                <span className="muted lib-sm">shown below</span>
              ) : (
                <button type="button" className="btn" onClick={() => onShow(r.result!)}>
                  Open result
                </button>
              )}
              {r.run !== null && r.sizing !== "one contract" ? (
                r.run === a.reference ? (
                  <button type="button" className="btn" disabled={pinning} onClick={() => onPin(null)}>
                    Unpin
                  </button>
                ) : (
                  <button type="button" className="btn" disabled={pinning} onClick={() => onPin(r.run)}>
                    Use as reference
                  </button>
                )
              ) : null}
              {r.preflight ? (
                <button
                  type="button"
                  className="btn"
                  disabled={busy || why !== null}
                  title={why ?? "Queues it again past the pre-flight, over the window and sizing chosen"}
                  onClick={onRunAnyway}
                >
                  Run anyway
                </button>
              ) : null}
            </div>
          </div>
        ))}
        {runsNote !== null ? <p className="muted hb-none">{runsNote}</p> : null}
        {runsNote === null && rows.length === 0 ? <p className="muted hb-none">No test of it yet.</p> : null}
      </div>
      {withheld > 0 ? <p className="muted lib-sm">{withheld} licensed result(s) not shown.</p> : null}
      {children ? <div className="hb-blocks">{children}</div> : null}
    </div>
  );
}

// ---------------------------------------------------------------------------------- the result blocks
interface ListState {
  tasks: Array<{ status: string }>;
  results: number;
  withheld: number;
  unavailable: boolean;
}

/** Why a block lists nothing, or null when it has a result to list. */
export function emptyWhy(list: ListState | undefined, noun: string, failed = false): string | null {
  if (list === undefined) return failed ? "The results could not be read." : "Reading…";
  if (list.results > 0) return null;
  if (list.unavailable) return "The results could not be read.";
  const live = list.tasks.find((t) => t.status === "queued" || t.status === "running");
  if (live !== undefined) return `No ${noun} yet: its run is ${live.status}.`;
  if (list.tasks.some((t) => t.status === "failed")) return `No ${noun} yet: its run failed.`;
  if (list.withheld > 0) return `${list.withheld} licensed result(s) not shown.`;
  return `No ${noun} yet.`;
}

export function ResultBlock({ title, help, empty, children }: { title: string; help: string; empty: string | null; children: ReactNode }) {
  return (
    <section className="hb-block">
      <div className="hb-block-head">
        <h4 className="hb-ttl">{title}</h4>
        <CardHelpButton cardTitle={title.split(" · ")[0]!} help={SECTION_HELP[help]!} />
      </div>
      {empty !== null ? <p className="muted">{empty}</p> : children}
    </section>
  );
}

/** Rows shown before the whole result is opened. */
const FIRST_ROWS = 4;

/** A result's first rows, the ones a person can act on leading, each with its own action; and the way
 *  to the whole result. */
function ResultRows<R extends { id: string }>({
  rows,
  actionable,
  label,
  action,
  lead,
  onWhole,
}: {
  rows: R[];
  actionable: (r: R) => boolean;
  label: (r: R) => string;
  action: (r: R) => ReactNode;
  lead: string;
  onWhole: () => void;
}) {
  const first = [...rows.filter(actionable), ...rows.filter((r) => !actionable(r))].slice(0, FIRST_ROWS);
  return (
    <>
      <p className="muted lib-sm">{lead}</p>
      {first.map((r) => (
        <div key={r.id} className="hb-res-row">
          <span className="hb-res-name">{label(r)}</span>
          {action(r)}
        </div>
      ))}
      <button type="button" className="lib-link" onClick={onWhole}>
        the whole result ›
      </button>
    </>
  );
}

function Whole({ onClose, children }: { onClose: () => void; children: ReactNode }) {
  return (
    <>
      <button type="button" className="lib-link" onClick={onClose}>
        ← its first rows
      </button>
      {children}
    </>
  );
}

const HOLDOUT = (what: string) => `Test this ${what} on the held-out sessions? Each ${what} gets one test, and every use is logged.`;
const survive = (n: number) => `${n} survive${n === 1 ? "s" : ""}`;

function IdeasNewest({ name, id }: { name: string; id: string }) {
  const q = useIdeaSearch(name, id);
  const [whole, setWhole] = useState(false);
  const { busy, error, act } = useBuilderAct([
    ["automations-builder-idea-search", name, id],
    ["automations-builder-ideas", name],
  ]);
  const onDeclare = (idea: string, mechanism: string) => void act(() => ideaDeclare(name, id, idea, mechanism));
  const onTest = (idea: string) => {
    if (window.confirm(HOLDOUT("idea"))) void act(() => ideaHoldout(name, id, idea));
  };
  if (q.isLoading) return <CardWait shape="table" />;
  if (q.error || !q.data) return <p className="error">Could not read the search.</p>;
  return (
    <>
      {error && <p className="error">{error}</p>}
      {whole ? (
        <Whole onClose={() => setWhole(false)}>
          <IdeaSearchView search={q.data} busy={busy} onDeclare={onDeclare} onTest={onTest} />
        </Whole>
      ) : (
        <ResultRows
          rows={q.data.rows}
          actionable={(r) => rowState(r) !== "failed"}
          label={(r) => r.idea}
          action={(r) => <IdeaAction row={r} busy={busy} onDeclare={onDeclare} onTest={onTest} />}
          lead={`${q.data.tried} tried before ${q.data.split}, ${survive(q.data.survivors)}`}
          onWhole={() => setWhole(true)}
        />
      )}
    </>
  );
}

function GridNewest({ name, id }: { name: string; id: string }) {
  const q = useGridResult(name, id);
  const [whole, setWhole] = useState(false);
  const { busy, error, act } = useBuilderAct([
    ["automations-builder-grid", name, id],
    ["automations-builder-grids", name],
  ]);
  const onDeclare = (setting: string, mechanism: string) => void act(() => gridDeclare(name, id, setting, mechanism));
  const onTest = (setting: string) => {
    if (window.confirm(HOLDOUT("setting"))) void act(() => gridHoldout(name, id, setting));
  };
  if (q.isLoading) return <CardWait shape="table" />;
  if (q.error || !q.data) return <p className="error">Could not read the grid.</p>;
  return (
    <>
      {error && <p className="error">{error}</p>}
      {whole ? (
        <Whole onClose={() => setWhole(false)}>
          <GridView grid={q.data} busy={busy} onDeclare={onDeclare} onTest={onTest} />
        </Whole>
      ) : (
        <ResultRows
          rows={q.data.rows}
          actionable={(r) => gridRowState(r) !== "failed"}
          label={(r) => r.setting}
          action={(r) => <RowAction row={r} busy={busy} onDeclare={onDeclare} onTest={onTest} />}
          lead={`${q.data.tried} tried before ${q.data.split}, ${survive(q.data.survivors)}`}
          onWhole={() => setWhole(true)}
        />
      )}
    </>
  );
}

function VariantsNewest({ name, id }: { name: string; id: string }) {
  const q = useVariantBatch(name, id);
  const [whole, setWhole] = useState(false);
  const { busy, error, act } = useBuilderAct([
    ["automations-builder-variant", name, id],
    ["automations-builder-variants", name],
  ]);
  const onDeclare = (variant: string, mechanism: string) => void act(() => variantDeclare(name, id, variant, mechanism));
  const onTest = (variant: string) => {
    if (window.confirm(HOLDOUT("variant"))) void act(() => variantHoldout(name, id, variant));
  };
  if (q.isLoading) return <CardWait shape="table" />;
  if (q.error || !q.data) return <p className="error">Could not read the batch.</p>;
  return (
    <>
      {error && <p className="error">{error}</p>}
      {whole ? (
        <Whole onClose={() => setWhole(false)}>
          <VariantView batch={q.data} busy={busy} onDeclare={onDeclare} onTest={onTest} />
        </Whole>
      ) : (
        <ResultRows
          rows={q.data.rows}
          actionable={(r) => gridRowState(r) !== "failed"}
          label={(r) => r.name ?? r.id}
          action={(r) => <RowAction row={r} busy={busy} onDeclare={onDeclare} onTest={onTest} />}
          lead={`${q.data.rows.length} proposed before ${q.data.split}, ${survive(q.data.survivors)}`}
          onWhole={() => setWhole(true)}
        />
      )}
    </>
  );
}

/** One saved automation's Test it panel, with its reads and its starts. */
export function TestPanel({ a }: { a: BuilderAutomation }) {
  const name = a.name;
  const qc = useQueryClient();
  const runsRead = useBuilderRuns(name, true);
  const ideasRead = useIdeaSearches(name);
  const gridsRead = useGrids(name);
  const variantsRead = useVariantBatches(name);
  const runs = runsRead.data;
  const ideas = ideasRead.data;
  const grids = gridsRead.data;
  const variants = variantsRead.data;
  const runsNote = runsRead.isLoading
    ? "Reading the runs…"
    : runsRead.error || runs === undefined
      ? "Could not read the runs."
      : runs.results_unavailable
        ? "The results could not be read."
        : null;
  const variantsOff = variantsOffReason(useFeatures())?.reason ?? null;
  const windows = a.suggestion?.windows ?? [];
  const [windowKey, setWindowKey] = useState<string | null>(null);
  const chosen = windows.some((w) => w.key === windowKey) ? windowKey : (windows[0]?.key ?? null);
  const [oneContract, setOneContract] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  /** The older results a row of the list opened, in place of each kind's newest. */
  const [picked, setPicked] = useState<string[]>([]);
  const [pinning, setPinning] = useState(false);

  const start = async (kind: StartKind, goOn = false) => {
    setBusy(true);
    setNote(null);
    try {
      setNote(await startTest(kind, name, kind === "explore" ? { window: chosen ?? undefined, oneContract, goOn } : {}));
    } catch (e) {
      setNote({ ok: false, text: (e as Error).message });
    } finally {
      setBusy(false);
      void qc.invalidateQueries({ queryKey: [LIST_KEY[kind], name] });
      void qc.invalidateQueries({ queryKey: ["bridged", "backtest", "queue"] });
    }
  };
  const pin = async (run: string | null) => {
    setPinning(true);
    const r = await builderReference(name, run);
    setPinning(false);
    setNote(r.ok ? null : { ok: false, text: r.problems?.join("; ") ?? r.error ?? "The pin was not saved." });
    void qc.invalidateQueries({ queryKey: ["automations-builder"] });
    void qc.invalidateQueries({ queryKey: ["automations-readiness"] });
  };

  if (open !== null) {
    return (
      <div className="hb-panel">
        <RunCardPanel name={name} run={open} onClose={() => setOpen(null)} />
      </div>
    );
  }
  const idea = shownResult(ideas?.searches ?? [], picked);
  const grid = shownResult(grids?.grids ?? [], picked);
  const batch = shownResult(variants?.batches ?? [], picked);
  const show = (result: string) => setPicked((was) => withPicked(was, [ideas?.searches, grids?.grids, variants?.batches], result));
  const state = (l: { tasks: Array<{ status: string }>; withheld: number; results_unavailable: boolean } | undefined, results: number) =>
    l === undefined ? undefined : { tasks: l.tasks, results, withheld: l.withheld, unavailable: l.results_unavailable };
  return (
    <TestPanelView
      a={a}
      versions={runs === undefined || runs.results_unavailable ? null : runs.runs.length}
      rows={panelRuns(runs, ideas, grids, variants)}
      withheld={(runs?.withheld ?? 0) + (ideas?.withheld ?? 0) + (grids?.withheld ?? 0) + (variants?.withheld ?? 0)}
      chosen={chosen}
      onChoose={setWindowKey}
      oneContract={oneContract}
      onOneContract={setOneContract}
      busy={busy}
      note={note}
      onStart={(kind) => void start(kind)}
      onRunAnyway={() => void start("explore", true)}
      onOpen={setOpen}
      onPin={(run) => void pin(run)}
      pinning={pinning}
      variantsOff={variantsOff}
      runsNote={runsNote}
      shown={[idea, grid, batch].filter((x): x is string => x !== null)}
      onShow={show}
    >
      <ResultBlock
        title="Ideas · entry filters to declare"
        help="ideas"
        empty={emptyWhy(state(ideas, ideas?.searches.length ?? 0), "idea search", ideasRead.isError)}
      >
        {idea !== null ? <IdeasNewest key={idea} name={name} id={idea} /> : null}
      </ResultBlock>
      <ResultBlock
        title="Settings · exits and width to declare"
        help="grid"
        empty={emptyWhy(state(grids, grids?.grids.length ?? 0), "settings grid", gridsRead.isError)}
      >
        {grid !== null ? <GridNewest key={grid} name={name} id={grid} /> : null}
      </ResultBlock>
      <ResultBlock
        title="Variants · changes a model proposes"
        help="variants"
        empty={emptyWhy(state(variants, variants?.batches.length ?? 0), "variant batch", variantsRead.isError)}
      >
        {batch !== null ? <VariantsNewest key={batch} name={name} id={batch} /> : null}
      </ResultBlock>
    </TestPanelView>
  );
}

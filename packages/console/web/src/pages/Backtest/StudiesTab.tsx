import { type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import type { BacktestOverview, StudiesBoard, StudyGroup, StudyRow } from "@console/shared";
import { HelpSection } from "../../components/CardHelp";
import { Card } from "../../components/DataTable";
import { ListViewContext, ViewSwitch, useViewChoice } from "../../components/ViewSwitch";
import { useBridged } from "../../lib/bridged";
import { useBacktestResultsOn } from "../../lib/backtestResults";
import { MiniMarkdown } from "../../lib/miniMarkdown";
import { StudyCards, notesHref, notesName, planUrl } from "./StudyCards";
import { resultLabel, statusWord, studyHref, useStudies } from "./studyIndex";
import { GuideLink } from "../../components/GuideLink";

/**
 * The Backtest page's studies tab (as cards): what
 * we tested and what we found. One tile per hypothesis-register item, read through
 * `/api/backtest/studies` (the orchestrator's `hypotheses-board`), opening to a lightbox with its
 * decision, verdicts, run figures, grid, declaration, rivals and queue rows (`StudyCards.tsx`).
 *
 * Every word is the orchestrator's: the register's status, the study's own verdict, the group. A
 * file with no verdict word says so; nothing is worked out here from figures.
 */

export { notesHref, notesName, planUrl, resultLabel, statusWord };

/** One line for a row's results: "design fail · holdout fail". */
export function resultsLine(row: StudyRow): string {
  if (row.results.length === 0) return "—";
  return row.results.map((r) => `${resultLabel(r)} ${!r.present ? "missing" : (r.summary ?? "see plan")}`).join(" · ");
}

/** "27 studies: 2 in progress, 2 declared, 20 finished (18 failed, 2 no verdict), 3 observations." */
export function headline(board: StudiesBoard): string {
  const count = (g: StudyGroup) => board.rows.filter((r) => r.group === g).length;
  const finished = board.rows.filter((r) => r.group === "finished");
  const by = ["passed", "provisional", "failed", "no_verdict", "retired"]
    .map((s) => [s, finished.filter((r) => r.status === s).length] as const)
    .filter(([, n]) => n > 0)
    .map(([s, n]) => `${n} ${statusWord(s)}`);
  const parts = [
    `${count("in_progress")} in progress`,
    `${count("declared")} declared`,
    `${finished.length} finished${by.length ? ` (${by.join(", ")})` : ""}`,
    `${count("observation")} observation${count("observation") === 1 ? "" : "s"}`,
  ];
  return `${board.rows.length} studies: ${parts.join(", ")}.`;
}

/** The design and holdout windows, as one line. */
export function windowsLine(o: BacktestOverview | null): string | null {
  const w = o?.windows;
  return w?.design && w.holdout ? `Design window ${w.design[0]} to ${w.design[1]}; holdout ${w.holdout[0]} to ${w.holdout[1]}.` : null;
}

/** One study's notes, full width, with the way back to its card. */
export function StudyNotes({ board, study, resultName }: { board: StudiesBoard; study: string; resultName: string }) {
  const row = board.rows.find((r) => r.study === study);
  const result = row?.results.find((r) => r.name === resultName);
  return (
    <div className="study-notes-page">
      <p style={{ margin: "0 0 8px" }}>
        <Link to={studyHref(study)}>← back to {row ? `${row.id} ${row.title}` : study}</Link>
      </p>
      {result?.notes ? (
        <>
          <p className="muted" style={{ margin: "0 0 8px" }}>
            {notesName(resultName)}, beside {resultName} on this machine. Licensed figures: never shared.
          </p>
          <MiniMarkdown source={result.notes} />
        </>
      ) : (
        <p className="muted">
          No {notesName(resultName)} for {study} on this machine.
        </p>
      )}
    </div>
  );
}

export function BacktestStudiesTab() {
  const { data, isLoading, isError, error, dataUpdatedAt } = useStudies();
  const [params] = useSearchParams();
  const resultsOn = useBacktestResultsOn();
  const overview = useBridged<BacktestOverview>(["backtest", "overview"], "/api/backtest/overview", 60_000, resultsOn);
  const ov = overview.data?.ok ? overview.data.data : null;
  const context = windowsLine(ov);
  const [view, setView] = useViewChoice("backtest-studies");
  let body: ReactNode;
  if (isLoading) {
    body = (
      <div className="study-tiles" aria-busy="true">
        {[0, 1, 2, 3, 4, 5].map((i) => (
          <div key={i} className="study-tile study-tile-skeleton skeleton" />
        ))}
      </div>
    );
  } else if (isError) body = <p className="muted">{(error as Error).message}</p>;
  else if (data === undefined || !data.ok || data.data === null)
    body = <p className="muted">{data?.error ?? "studies board read unavailable"}</p>;
  else if (params.get("study") && params.get("notes")) {
    body = <StudyNotes board={data.data} study={params.get("study")!} resultName={params.get("notes")!} />;
  } else {
    const b = data.data;
    body = (
      <>
        <p style={{ margin: "0 0 4px" }}>{headline(b)}</p>
        {context ? (
          <p className="muted" style={{ margin: "0 0 8px" }}>
            {context}
          </p>
        ) : null}
        {b.unregistered.length > 0 ? (
          <p className="pnl-neg" style={{ margin: "0 0 8px" }}>
            Ran with no register row: {b.unregistered.join(", ")}. Add each to the register on this machine,{" "}
            <code>data/research/hypotheses.json</code>.
          </p>
        ) : null}
        {b.rows.length === 0 ? <p className="muted">The register has no rows.</p> : <StudyCards board={b} />}
      </>
    );
  }
  return (
    <Card
      title="Studies"
      collapseKey="backtest-studies"
      updatedAt={dataUpdatedAt}
      isError={isError}
      controls={<ViewSwitch view={view} onChange={setView} />}
      help={{
        title: "Reading the studies",
        body: (
          <>
            <HelpSection title="One card per register item">
              <p>
                One card per item in the hypothesis register (<code>data/research/hypotheses.json</code>, kept on this machine). A verdict
                is the word the study wrote in its result file; the files stay on this machine.
              </p>
            </HelpSection>
            <HelpSection title="Opening a card">
              <p>A card opens to its run&apos;s figures, pass test, rivals, per-arm verdicts, queue rows and links.</p>
              <p>The switch in the card head lists the studies as rows, one line a study; a row opens the same card.</p>
            </HelpSection>
            <GuideLink to="/help/research-and-backtests#reading-a-studys-report" />
          </>
        ),
      }}
    >
      <ListViewContext.Provider value={view}>{body}</ListViewContext.Provider>
    </Card>
  );
}

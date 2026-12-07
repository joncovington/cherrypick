import { useState, type ReactNode } from "react";
import type {
  ArmAnalysis,
  ArmWindow,
  ChangesModule,
  ModuleAnalysisResult,
  ModulePerformanceGroup,
  PerformanceModuleId,
  TradingMode,
} from "@console/shared";
import { useModuleAnalysis, useModulePerformance } from "../../lib/api";
import { plural } from "../../lib/format";
import { Card } from "../DataTable";
import { Section } from "../Section";
import { useOpenParam } from "../../pages/Backtest/CardLightbox";
import { BoxOpen, FliesBoxHost } from "../../pages/Flies/FliesBoxes";
import { excursionsWaiting, maeNetWaiting } from "./waitingWords";
import { ArmStrip, recordUnit } from "../performance/ArmStrip";
import { ArmCumulative } from "../performance/ArmCumulative";
import { ExcursionsCard } from "../performance/ExcursionsCard";
import { MetricTiles, type MetricTileKey } from "../performance/MetricTiles";
import { MaeNetCard, RollingCard, TailCard } from "../performance/PerformanceViews";
import { chartReference, cumulativeHelp, exitsAndBreaks, recordQuestion, referenceWords } from "../performance/PerformanceSlide";
import { SessionCalendar, calendarUntil, calendarWeeks, dayMonth } from "../performance/SessionCalendar";
import { TradeNetHistogram } from "../performance/TradeNetHistogram";
import {
  BreakdownsCard,
  CapitalCard,
  DurabilityCard,
  ExecutionCard,
  HeldCard,
  OPTION_CUTS,
  RunsCard,
  StressCard,
  analysisBoxes,
  breakdownTabs,
} from "../analysis/AnalysisSlide";
import { ControlLines } from "./ControlLine";
import { WaitingLine, type WaitingItem } from "./WaitingLine";

/**
 * One arm's record, as its page reads top to bottom: where the read starts, the arm against control,
 * then the record (the strip and the tiles under it, each figure once; the one running-net chart,
 * closed and marked, with the market's trend under it; the calendar), the risk (what it holds now, how
 * far positions swung, the session nets, the stress test, its capital), the run (runs, calendar days
 * held), edge (without the biggest winners, worse fills), the breakdowns folded, and one waiting line
 * for every figure still short of data, each with when it will show. The performance and analysis
 * reads the module's tabs make, from the same keys; it computes no figure, and draws nothing until
 * both reads land so no card appears and then folds away.
 */

export const ARM_RECORD_JUMPS = [
  { id: "arm-record", label: "The record" },
  { id: "arm-risk", label: "The risk" },
  { id: "arm-run", label: "The run" },
  { id: "arm-edge", label: "Edge" },
] as const;

type Thresholds = ModuleAnalysisResult["thresholds"];

/** The weeks the calendar shows until the reader asks for the rest. */
const NEAR_WEEKS = 6;

/** `At 20 sessions (14 now)`. */
function at(threshold: number, now: number): string {
  return `At ${String(threshold)} sessions (${String(now)} now)`;
}

function sessionsOf(g: ModulePerformanceGroup): number {
  return typeof g.reading["sessions"] === "number" ? g.reading["sessions"] : g.sessionNets.length;
}

/** The per-session Sharpe pair is still refused: core names the sessions it waits for and the arm has fewer.
 *  Both the tiles it leaves out and the waiting line that says so read this one answer. */
function sharpeWaiting(g: ModulePerformanceGroup, thresholds: Thresholds): boolean {
  return thresholds !== undefined && sessionsOf(g) < thresholds.sharpeSessions;
}

/** Where the arm's figures are read from (core's `read_from`, and what set it), over how many sessions
 *  with a close, on which ledger: the page's one window line. */
export function armReadLine(w: ArmWindow, sessions: number, mode: TradingMode): string {
  const from = w.read_from ?? w.start;
  const lead =
    from === null
      ? "read over all time"
      : w.read_from_set_by === "first_entry"
        ? `read from ${dayMonth(from)}, its first entry`
        : `read from ${dayMonth(from)}, where ${w.scope === "arm_era" ? "its era" : "the suite window"} opens`;
  return `${lead} · ${plural(sessions, "session")} with a close · ${mode}`;
}

/** The tiles under the strip an arm's page leaves out: the per-trade drawdown (the strip's fall is the
 *  arm's), capture rate for a book of shares (no max profit to capture), and the per-session Sharpe pair
 *  while it waits for core's minimum sessions (said on the waiting line instead). */
export function armTileOmissions(g: ModulePerformanceGroup, holdsShares: boolean, thresholds: Thresholds): Set<MetricTileKey> {
  const out = new Set<MetricTileKey>(["maxDrawdown"]);
  if (holdsShares) out.add("capture");
  if (sharpeWaiting(g, thresholds)) {
    out.add("sessionSharpe");
    out.add("psr");
  }
  return out;
}

/** Every figure on an arm's page still short of data, each with when it shows, from core's own
 *  thresholds: the per-session Sharpe pair, the rolling window, the CVaR, the stress test, and an
 *  allocation not declared; besides those, `excursions` and `maeNet` (the cards that fold whole). */
export function armWaiting({
  g,
  a,
  thresholds,
  excursions,
  maeNet,
}: {
  g: ModulePerformanceGroup;
  a: ArmAnalysis | undefined;
  thresholds: Thresholds;
  excursions: string | null;
  maeNet: string | null;
}): WaitingItem[] {
  const out: WaitingItem[] = [];
  const sessions = sessionsOf(g);
  if (thresholds !== undefined && sharpeWaiting(g, thresholds)) {
    out.push({ when: at(thresholds.sharpeSessions, sessions), what: "per-session Sharpe and P(Sharpe > 0)" });
  }
  const eras = g.rolling ?? [];
  const current = eras.at(-1);
  if (thresholds !== undefined && current !== undefined && eras.every((e) => e.points.length === 0)) {
    const when =
      eras.length > 1
        ? `At ${String(thresholds.rollingSessions)} sessions in its era (${String(current.sessions)} now)`
        : at(thresholds.rollingSessions, current.sessions);
    out.push({ when, what: "the rolling mean and Sharpe" });
  }
  const cvarMin = g.reading["cvar_min_sessions"];
  if (g.reading["cvar"] == null && typeof cvarMin === "number" && sessions < cvarMin) {
    out.push({ when: at(cvarMin, sessions), what: "session CVaR" });
  }
  if (a !== undefined && a.stress.withheld !== null) {
    out.push(
      thresholds !== undefined
        ? { when: at(thresholds.stressSessions, a.stress.sessions), what: "the reordered and block stress tests" }
        : { when: null, what: `stress test withheld: ${a.stress.withheld}` },
    );
  }
  if (excursions !== null) out.push({ when: null, what: excursions });
  if (maeNet !== null) out.push({ when: null, what: maeNet });
  if (a?.execution?.withheld != null) out.push({ when: null, what: `worse fills: ${a.execution.withheld}` });
  if (a?.capital !== undefined && a.capital.allocation.current === null) {
    out.push({ when: "Not set", what: "an allocation, so no return on allocation" });
  }
  return out;
}

/** The page while its reads land: each section's anchor, the record's card a skeleton of fixed height. */
function Loading({ question, control }: { question: string; control: ReactNode }) {
  return (
    <div className="pf-layout ar-loading">
      {control}
      <Section concept="stand" tag="the record" question={question} id={ARM_RECORD_JUMPS[0].id}>
        <Card title="the record">
          <span className="skeleton skeleton-text" style={{ width: "60%" }} />
          <span className="skeleton skeleton-text" style={{ width: "40%" }} />
        </Card>
      </Section>
      {ARM_RECORD_JUMPS.slice(1).map((j) => (
        <div key={j.id} id={j.id} />
      ))}
    </div>
  );
}

function CalendarCard({ module, g, updatedAt }: { module: PerformanceModuleId; g: ModulePerformanceGroup; updatedAt: number }) {
  const [everyWeek, setEveryWeek] = useState(false);
  const until = calendarUntil(g);
  const days = g.calendar ?? [];
  if (days.length === 0) return null;
  const weeksHeld = calendarWeeks(until === null ? days : days.filter((d) => d.date <= until)).length;
  return (
    <Card
      title="which days made money"
      className="lv-12"
      collapseKey={`arm-${module}-calendar`}
      updatedAt={updatedAt}
      controls={
        weeksHeld > NEAR_WEEKS ? (
          <button type="button" className="btn btn-quiet" onClick={() => setEveryWeek((v) => !v)} aria-pressed={everyWeek}>
            {everyWeek ? `the last ${String(NEAR_WEEKS)} weeks` : `every week (${String(weeksHeld)})`}
          </button>
        ) : undefined
      }
    >
      <SessionCalendar days={days} until={until} loopLog={g.loopLog !== false} weeks={everyWeek ? undefined : NEAR_WEEKS} />
    </Card>
  );
}

export function ArmRecord({
  module,
  name,
  mode = "paper",
  reference = "control",
  holdings,
}: {
  module: PerformanceModuleId & ChangesModule;
  name: string;
  mode?: TradingMode;
  /** The arm drawn beside it on the chart (`referenceFor`); null for a control. */
  reference?: string | null;
  /** What the arm holds now, from the module's own read (ladder's open lots), first under the risk. */
  holdings?: ReactNode;
}) {
  const perfQ = useModulePerformance(module, "current", mode);
  const anQ = useModuleAnalysis(module, "current", mode);
  const perfLb = useOpenParam("perf");
  const anLb = useOpenParam("an");
  const question = recordQuestion(name);
  const data = perfQ.data;
  const an = anQ.data;
  const unit = recordUnit(module);
  const control = <ControlLines module={module} name={name} unit={unit} />;
  if (data === undefined || (an === undefined && !anQ.isError)) return <Loading question={question} control={control} />;
  if (!data.ok) {
    return (
      <div className="pf-layout">
        <Section concept="stand" tag="the record" question={question} id={ARM_RECORD_JUMPS[0].id}>
          <Card title="the record" isError>
            <p className="muted">{data.error ?? "calibration reading unavailable"}</p>
          </Card>
        </Section>
      </div>
    );
  }
  const updatedAt = perfQ.dataUpdatedAt;
  const anAt = anQ.dataUpdatedAt;
  const g = data.groups.find((x) => x.tag === name);
  const a = an?.ok === true ? an.groups.find((x) => x.tag === name)?.analysis : undefined;
  const holdsShares = an?.ok === true && an.holdsShares === true;
  const thresholds = an?.ok === true ? an.thresholds : undefined;
  const key = (part: string) => `arm-${module}-${part}`;
  const excursionsWait = excursionsWaiting(data.excursions, name, unit);
  const maeNetWait = data.excursions.ok ? maeNetWaiting(data.maeNet, name) : null;
  const showExcursions = data.excursions.ok && excursionsWait === null;
  const showMaeNet = data.excursions.ok && data.maeNet !== undefined && maeNetWait === null;
  const ref = chartReference(data.groups, name, reference);
  const referenceNote = referenceWords(ref);
  const { tabs, box } = exitsAndBreaks(data, name);
  const cutTabs = breakdownTabs(a?.buckets, holdsShares ? OPTION_CUTS : undefined);
  const said = g === undefined ? [] : armWaiting({ g, a, thresholds, excursions: excursionsWait, maeNet: maeNetWait });
  const hasRolling = (g?.rolling ?? []).some((e) => e.points.length > 0);
  const cvar = g !== undefined && typeof g.reading["cvar"] === "number" ? g.reading["cvar"] : null;
  const cvarMin = typeof g?.reading["cvar_min_sessions"] === "number" ? g.reading["cvar_min_sessions"] : undefined;

  return (
    <div className="pf-layout">
      {a?.window !== undefined && <p className="muted ar-line">{armReadLine(a.window, a.stress.sessions, data.mode)}</p>}
      {an !== undefined && !an.ok && <p className="muted ar-line">Analysis: {an.error ?? "could not be read"}</p>}
      {control}

      <Section concept="stand" tag="the record" question={question} id="arm-record">
        {g === undefined ? (
          <Card title="the record" updatedAt={updatedAt}>
            <p className="muted">{`no closed ${unit}s for ${name} in this window`}</p>
          </Card>
        ) : (
          <>
            <Card title="where it stands" className="lv-12" collapseKey={key("stands")} updatedAt={updatedAt}>
              {g.strip !== undefined && <ArmStrip module={module} g={g} until={calendarUntil(g)} />}
              <MetricTiles
                reading={g.reading}
                peakRisk={g.peakRisk}
                underStrip={g.strip !== undefined}
                omit={armTileOmissions(g, holdsShares, thresholds)}
              />
              <TradeNetHistogram nets={g.tradeNets} />
            </Card>
            <Card
              title="cumulative net, by session"
              className="lv-12"
              collapseKey={key("cumulative")}
              updatedAt={updatedAt}
              help={cumulativeHelp(data.mode === "live", data.era, name, referenceNote)}
              flag={data.mode === "live" ? "live ledger" : data.era.note !== null ? "evidence window" : undefined}
            >
              <ArmCumulative g={g} reference={ref.drawn} breaks={data.breaks} regime={data.regime} byRegime={g.byRegime} />
              {ref.leftOff !== null && <p className="muted pf-pointer">{referenceNote}</p>}
              {tabs.length > 0 && (
                <div className="pf-mores">
                  {tabs.map((x) => (
                    <BoxOpen key={x.id} lb={perfLb} id="detail" tab={x.id}>
                      {x.label}
                    </BoxOpen>
                  ))}
                </div>
              )}
            </Card>
            <CalendarCard module={module} g={g} updatedAt={updatedAt} />
          </>
        )}
      </Section>

      <Section concept="risk" tag="the risk" question="What does it hold, and how far did it swing?" id="arm-risk">
        {holdings}
        {showExcursions && <ExcursionsCard excursions={data.excursions} arm={name} />}
        {showMaeNet && data.maeNet !== undefined && (
          <Card title="worst open loss against net" collapseKey={key("mae-net")} updatedAt={updatedAt}>
            <MaeNetCard maeNet={data.maeNet} tag={name} />
          </Card>
        )}
        {g !== undefined && g.sessionNets.length >= 2 && (
          <Card title="session nets" collapseKey={key("tail")} updatedAt={updatedAt} flag="report-only">
            <TailCard sessionNets={g.sessionNets} tail={g.tail} cvar={cvar} armPage cvarMin={cvarMin} />
          </Card>
        )}
        {a !== undefined && a.stress.withheld === null && <StressCard tag={name} a={a} cardKey={key("stress")} updatedAt={anAt} armPage />}
        {a !== undefined && <CapitalCard a={a} cardKey={key("capital")} updatedAt={anAt} armPage />}
      </Section>

      <Section concept="hist" tag="the run" question="How has it run?" id="arm-run">
        {a !== undefined && <RunsCard a={a} cardKey={key("runs")} updatedAt={anAt} />}
        {a !== undefined && <HeldCard a={a} cardKey={key("held")} updatedAt={anAt} />}
        {g !== undefined && hasRolling && (
          <Card
            title={`rolling · ${thresholds === undefined ? "" : `${String(thresholds.rollingSessions)} `}sessions`}
            collapseKey={key("rolling")}
            updatedAt={updatedAt}
          >
            <RollingCard eras={g.rolling ?? []} windowSessions={thresholds?.rollingSessions} />
          </Card>
        )}
      </Section>

      <Section concept="edge" tag="edge" question="Does the edge survive the biggest winners and worse fills?" id="arm-edge">
        {a !== undefined && <DurabilityCard a={a} cardKey={key("durability")} updatedAt={anAt} />}
        {a?.execution != null && a.execution.withheld === null && <ExecutionCard a={a} cardKey={key("execution")} updatedAt={anAt} />}
        {a?.buckets !== undefined && cutTabs.length > 0 && (
          <BreakdownsCard tag={name} cuts={a.buckets} tabs={cutTabs} cardKey={key("breakdowns")} updatedAt={anAt} defaultCollapsed />
        )}
      </Section>

      <WaitingLine items={said} />
      {tabs.length > 0 && <FliesBoxHost lb={perfLb} boxes={[box]} />}
      {a !== undefined && <FliesBoxHost lb={anLb} boxes={analysisBoxes(name, a, cutTabs)} />}
    </div>
  );
}

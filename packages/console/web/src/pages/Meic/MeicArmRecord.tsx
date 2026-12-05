import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import type {
  ArmBacktestReading,
  ChangeRow,
  ExcursionsResult,
  MaeNetResult,
  ModulePerformanceGroup,
  ModulePerformanceResult,
  TradingMode,
} from "@console/shared";
import { useArmReading, useModuleChanges, useModulePerformance } from "../../lib/api";
import { fmtCount, fmtMoney, plural } from "../../lib/format";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { readingWords } from "../../components/changes/ChangesSlide";
import { ArmBacktestSection } from "../../components/armpage/ArmBacktest";
import { useOpenParam } from "../Backtest/CardLightbox";
import { BoxOpen, FliesBoxHost } from "../Flies/FliesBoxes";
import { ArmStrip, recordUnit } from "../../components/performance/ArmStrip";
import { MetricTiles, statisticsLine } from "../../components/performance/MetricTiles";
import { TradeNetHistogram } from "../../components/performance/TradeNetHistogram";
import { CumulativeCard, markerHost } from "../../components/performance/CumulativeCard";
import { UnderwaterCard } from "../../components/performance/UnderwaterCard";
import { ExcursionsCard } from "../../components/performance/ExcursionsCard";
import { SessionCalendar, calendarUntil, calendarWeeks, dayMonth } from "../../components/performance/SessionCalendar";
import { MaeNetCard, RegimeCard, RollingCard, TailCard } from "../../components/performance/PerformanceViews";
import { groupBreaks } from "../../components/performance/breakGroups";
import {
  chartReference,
  cumulativeHelp,
  exitsAndBreaks,
  recordQuestion,
  referenceWords,
} from "../../components/performance/PerformanceSlide";

/**
 * A MEIC arm's record, as its page leads with it: where the record is read from, the arm against
 * control in one line, then the record (the strip beside its calendar, the reading's statistics
 * folded over the per-trade net, the running net with the changes grouped under numbered markers),
 * what is still waiting on data in one line, and its shape (rolling, regime, tail, drawdown). The same
 * reads the performance tab and the changes tab make, from the same keys; it computes no figure.
 */

const UNIT = recordUnit("meic");
/** The weeks the calendar shows beside the strip until the reader asks for the rest. */
const NEAR_WEEKS = 6;

/** Where the record is read from and to, over how many sessions, which symbols and which ledger. The
 *  performance read takes no era or symbol of the header's: it is the suite's evidence window, every
 *  symbol, so the line says that rather than the header's picks. */
export function readWindow(era: Pick<ModulePerformanceResult["era"], "from">, g: ModulePerformanceGroup, mode: TradingMode): string {
  const to = calendarUntil(g) ?? g.sessionNets.at(-1)?.[0] ?? null;
  const n = typeof g.reading["sessions"] === "number" ? g.reading["sessions"] : g.sessionNets.length;
  const from = era.from === null ? "read over all time" : `read from ${dayMonth(era.from)}, where the suite's evidence window opens,`;
  return `${from}${to === null ? "" : ` to ${dayMonth(to)}`} · ${fmtCount(n)} session${n === 1 ? "" : "s"} with a close · every symbol · ${mode}`;
}

export interface ControlLine {
  lead: string;
  /** The gap with its interval, drawn in its sign's colour; null before a paired session. */
  gap: string | null;
  tone: "pnl-pos" | "pnl-neg" | "";
  tail: string;
}

/** The arm's rows from the changes reader, one line each: the gap per condor (or per session, as the
 *  row is read), its interval, the sessions, the reading and how far a decision is. */
export function controlLines(rows: ChangeRow[], arm: string, unit: string): ControlLine[] {
  return rows
    .filter((r) => r.arm === arm)
    .map((r) => {
      const lead = r.kind === "arm" ? `Against ${r.against}` : `${r.name}, against its one held-out test`;
      const g = r.gap;
      const perTrade = r.basis === "per_trade" && g?.per_trade != null;
      const v = g === null ? null : perTrade ? g.per_trade : g.per_session;
      const ci = g === null ? null : perTrade ? g.per_trade_ci : g.per_session_ci;
      if (v === null) return { lead, gap: null, tone: "", tail: `no paired session yet, ${readingWords(r)}.` };
      const n = r.sessions_to_decision;
      const decision =
        r.reading !== "leaning" && r.reading !== "too_early"
          ? ""
          : n === null
            ? "; a decision is out of reach"
            : `; ${String(n)} more session${n === 1 ? "" : "s"} to a decision`;
      return {
        lead,
        gap: `${fmtMoney(v)} per ${perTrade ? unit : "session"}${ci ? ` [${fmtMoney(ci[0])}, ${fmtMoney(ci[1])}]` : ""}`,
        tone: v < 0 ? "pnl-neg" : v > 0 ? "pnl-pos" : "",
        tail: `${r.sessions === null ? "" : ` over ${plural(r.sessions, "session")}`}, ${readingWords(r)}${decision}.`,
      };
    });
}

/** The backtest folds into the waiting line only when no stored run has tried the arm: a matched run,
 *  a withheld one (a licence statement) or a failed read keeps its card. */
export function backtestWaiting(d: ArmBacktestReading | undefined): string | null {
  if (d === undefined || d.error !== null || d.chosen !== null) return null;
  return `vs its backtest: no stored run has tried ${d.arm}'s settings as they are now`;
}

/** The excursions fold when none of the arm's positions is priced; a failed read keeps its card. */
export function excursionsWaiting(ex: ExcursionsResult, arm: string, unit: string): string | null {
  if (!ex.ok || ex.data === null || ex.data.positions.some((p) => p.tag === arm)) return null;
  const n = Object.values(ex.data.notPricedByTag?.[arm] ?? {}).reduce((s, c) => s + c, 0);
  return n > 0
    ? `excursions: none of its ${fmtCount(n)} ${unit}${n === 1 ? "" : "s"} priced yet`
    : `excursions: none of its ${unit}s priced yet`;
}

/** The worst open loss folds when no marked position carries the arm's tag; a failed read keeps its card. */
export function maeNetWaiting(m: MaeNetResult | undefined, arm: string): string | null {
  if (m === undefined || !m.ok || m.pairs.some((p) => p.tag === arm)) return null;
  return `worst open loss: no marked position is tagged ${arm}`;
}

function ControlLines({ name }: { name: string }) {
  const q = useModuleChanges("meic");
  if (name === "control") return <p className="muted ar-line">This is the control: every other arm is read against it.</p>;
  if (q.data === undefined) {
    return <p className="muted ar-line">Against control: {q.isError ? "could not read the changes." : "reading the changes…"}</p>;
  }
  if (q.data.error !== null) return <p className="muted ar-line">Against control: {q.data.error}</p>;
  const lines = controlLines(q.data.rows, name, UNIT);
  if (lines.length === 0) return <p className="muted ar-line">Nothing is under test for it.</p>;
  return (
    <>
      {lines.map((l, i) => (
        <p key={i} className="muted ar-line">
          {l.lead}: {l.gap !== null && <b className={l.tone}>{l.gap}</b>}
          {l.tail}
          {i === lines.length - 1 && (
            <>
              {" "}
              <Link to="/meic/changes">the change under test ›</Link>
            </>
          )}
        </p>
      ))}
    </>
  );
}

function RecordCards({
  name,
  data,
  g,
  updatedAt,
}: {
  name: string;
  data: ModulePerformanceResult;
  g: ModulePerformanceGroup;
  updatedAt: number;
}) {
  const lb = useOpenParam("perf");
  const [everyWeek, setEveryWeek] = useState(false);
  const until = calendarUntil(g);
  const ref = chartReference(data.groups, name, "control");
  const referenceNote = referenceWords(ref);
  const onAxis = useMemo(() => (ref.drawn !== undefined ? [g, ref.drawn] : [g]), [g, ref.drawn]);
  // Grouped over the sessions of the line the markers ride, so a change before the arm's first close
  // sits at its own date on the chart.
  const grouped = useMemo(
    () =>
      groupBreaks(
        data.breaks,
        onAxis[markerHost(onAxis)]!.sessionNets.map(([s]) => s),
      ),
    [data.breaks, onAxis],
  );
  const { tabs, box } = exitsAndBreaks(data, name);
  const days = g.calendar ?? [];
  const weeksHeld = calendarWeeks(until === null ? days : days.filter((d) => d.date <= until)).length;
  return (
    <>
      <Card title="where it stands" className="lv-4" collapseKey="meic-arm-strip" updatedAt={updatedAt}>
        <ArmStrip module="meic" g={g} until={until} ruled={false} />
      </Card>
      {days.length > 0 && (
        <Card
          title="closed net by session"
          className="lv-8"
          collapseKey="meic-arm-calendar"
          controls={
            weeksHeld > NEAR_WEEKS ? (
              <button type="button" className="btn btn-quiet ar-weeks" onClick={() => setEveryWeek((v) => !v)} aria-pressed={everyWeek}>
                {everyWeek ? `the last ${String(NEAR_WEEKS)} weeks` : `every week (${String(weeksHeld)})`}
              </button>
            ) : undefined
          }
        >
          <SessionCalendar days={days} until={until} loopLog={g.loopLog !== false} weeks={everyWeek ? undefined : NEAR_WEEKS} />
        </Card>
      )}
      <Card title="per-trade net" className="lv-12" collapseKey="meic-arm-trades" updatedAt={updatedAt}>
        <details className="ar-stats">
          <summary>
            statistics <span className="muted">· {statisticsLine(g.reading, UNIT)}</span>
          </summary>
          <MetricTiles reading={g.reading} peakRisk={g.peakRisk} underStrip />
        </details>
        <TradeNetHistogram nets={g.tradeNets} />
      </Card>
      <Card
        title="cumulative net P&L"
        className="lv-12"
        collapseKey="meic-arm-cumulative"
        updatedAt={updatedAt}
        help={cumulativeHelp(data.mode === "live", data.era, name, referenceNote)}
        flag={data.mode === "live" ? "live ledger" : data.era.note !== null ? "evidence window" : undefined}
      >
        <CumulativeCard groups={onAxis} breaks={data.breaks} grouped={grouped} />
        {grouped.length > 0 && (
          <>
            <ol className="ar-breaks">
              {grouped.map((gr) => (
                <li key={gr.session}>
                  <b>{gr.from === gr.to ? dayMonth(gr.from) : `${dayMonth(gr.from)} – ${dayMonth(gr.to)}`}</b> {gr.labels.join(", ")}
                </li>
              ))}
            </ol>
            <p className="muted pf-pointer">
              Changes within three sessions of each other share one numbered marker, drawn on the first session on or after them.
            </p>
          </>
        )}
        {ref.leftOff !== null && <p className="muted pf-pointer">{referenceNote}</p>}
        {tabs.length > 0 && (
          <div className="pf-mores">
            {tabs.map((x) => (
              <BoxOpen key={x.id} lb={lb} id="detail" tab={x.id}>
                {x.label}
              </BoxOpen>
            ))}
          </div>
        )}
      </Card>
      {tabs.length > 0 && <FliesBoxHost lb={lb} boxes={[box]} />}
    </>
  );
}

export function MeicArmRecord({ name, mode }: { name: string; mode: TradingMode }) {
  const { data, dataUpdatedAt } = useModulePerformance("meic", "current", mode);
  const backtest = useArmReading("meic", name);
  const question = recordQuestion(name);
  if (data === undefined || !data.ok) {
    return (
      <>
        <div id="meic-arm-record" className="pf-layout">
          <Section concept="stand" tag="the record" question={question}>
            <Card title="performance" isError={data !== undefined}>
              {data === undefined ? (
                <span className="skeleton skeleton-text" style={{ width: "50%" }} />
              ) : (
                <p className="muted">{data.error ?? "calibration reading unavailable"}</p>
              )}
            </Card>
          </Section>
        </div>
        <div id="meic-arm-shape" />
      </>
    );
  }
  const g = data.groups.find((x) => x.tag === name);
  const waiting = [
    backtestWaiting(backtest.data),
    excursionsWaiting(data.excursions, name, UNIT),
    data.excursions.ok ? maeNetWaiting(data.maeNet, name) : null,
  ];
  const showBacktest = backtest.isError || (backtest.data !== undefined && waiting[0] === null);
  const showExcursions = data.excursions.ok && waiting[1] === null;
  const showMaeNet = data.excursions.ok && data.maeNet !== undefined && waiting[2] === null;
  const said = waiting.filter((w): w is string => w !== null);
  return (
    <>
      <div id="meic-arm-record" className="pf-layout">
        {g !== undefined && <p className="muted ar-line">{readWindow(data.era, g, data.mode)}</p>}
        <ControlLines name={name} />
        <Section concept="stand" tag="the record" question={question}>
          {g === undefined ? (
            <Card title="performance" updatedAt={dataUpdatedAt}>
              <p className="muted">{`no closed trades for ${name} in this window`}</p>
            </Card>
          ) : (
            <RecordCards name={name} data={data} g={g} updatedAt={dataUpdatedAt} />
          )}
          {said.length > 0 && (
            <section className="card lv-12 ar-waiting" aria-label="waiting on data">
              <span>Waiting on data</span>
              <span className="muted">{said.join(" · ")}</span>
            </section>
          )}
        </Section>
        {showBacktest && <ArmBacktestSection module="meic" arm={name} />}
      </div>
      <div id="meic-arm-shape" className="pf-layout">
        {g !== undefined && (
          <Section concept="risk" tag="shape" question="Is it holding up, and where does it lose?">
            <Card title="rolling · 20 sessions" collapseKey="performance-meic-rolling" updatedAt={dataUpdatedAt}>
              <RollingCard eras={g.rolling ?? []} />
            </Card>
            <Card title="cumulative net by regime" collapseKey="performance-meic-regime" updatedAt={dataUpdatedAt}>
              <RegimeCard sessionNets={g.sessionNets} regime={data.regime} byRegime={g.byRegime} />
            </Card>
            <Card title="session nets and the tail" collapseKey="performance-meic-tail" updatedAt={dataUpdatedAt} flag="report-only">
              <TailCard sessionNets={g.sessionNets} tail={g.tail} cvar={typeof g.reading["cvar"] === "number" ? g.reading["cvar"] : null} />
            </Card>
            {g.underwater !== undefined && g.underwater.series.length > 0 && (
              <Card title="drawdown" className="lv-12 ar-drawdown" collapseKey="meic-arm-drawdown" updatedAt={dataUpdatedAt}>
                <UnderwaterCard u={g.underwater} />
              </Card>
            )}
          </Section>
        )}
        {(showExcursions || showMaeNet) && (
          <Section concept="risk" question="How far did positions swing?">
            {showExcursions && <ExcursionsCard excursions={data.excursions} arm={name} />}
            {showMaeNet && data.maeNet !== undefined && (
              <Card title="worst open loss against net" collapseKey="performance-meic-mae-net" updatedAt={dataUpdatedAt}>
                <MaeNetCard maeNet={data.maeNet} tag={name} />
              </Card>
            )}
          </Section>
        )}
      </div>
    </>
  );
}

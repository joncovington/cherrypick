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
import { WaitingLine } from "../../components/armpage/WaitingLine";
import { ControlLines } from "../../components/armpage/ControlLine";

export { controlLines, type ControlLine } from "../../components/armpage/ControlLine";
import { useOpenParam } from "../Backtest/CardLightbox";
import { BoxOpen, FliesBoxHost } from "../Flies/FliesBoxes";
import { ArmStrip, armNetAndSessions, recordUnit } from "../../components/performance/ArmStrip";
import { MetricTiles, statisticsLine } from "../../components/performance/MetricTiles";
import { TradeNetHistogram } from "../../components/performance/TradeNetHistogram";
import { CumulativeCard } from "../../components/performance/CumulativeCard";
import { UnderwaterCard } from "../../components/performance/UnderwaterCard";
import { ExcursionsCard } from "../../components/performance/ExcursionsCard";
import { SessionCalendar, calendarUntil, calendarWeeks, dayMonth } from "../../components/performance/SessionCalendar";
import { MaeNetCard } from "../../components/performance/PerformanceViews";
import {
  chartReference,
  cumulativeHelp,
  exitsAndBreaks,
  recordQuestion,
  referenceWords,
  ShapeCards,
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
  const n = armNetAndSessions(g).sessions;
  const from = era.from === null ? "read over all time" : `read from ${dayMonth(era.from)}, where the suite's evidence window opens,`;
  return `${from}${to === null ? "" : ` to ${dayMonth(to)}`} · ${plural(n, "session")} with a close · every symbol · ${mode}`;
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
  const what = n > 0 ? `${fmtCount(n)} ${unit}${n === 1 ? "" : "s"}` : `${unit}s`;
  return `excursions: none of its ${what} priced yet`;
}

/** The worst open loss folds when no marked position carries the arm's tag; a failed read keeps its card. */
export function maeNetWaiting(m: MaeNetResult | undefined, arm: string): string | null {
  if (m === undefined || !m.ok || m.pairs.some((p) => p.tag === arm)) return null;
  return `worst open loss: no marked position is tagged ${arm}`;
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
  // No strip where core names none (`ArmStrip`): the tiles then keep their sample and net.
  const strip = g.strip !== undefined;
  const ref = chartReference(data.groups, name, "control");
  const referenceNote = referenceWords(ref);
  const onAxis = useMemo(() => (ref.drawn !== undefined ? [g, ref.drawn] : [g]), [g, ref.drawn]);
  const { tabs, box } = exitsAndBreaks(data, name);
  const days = g.calendar ?? [];
  const weeksHeld = calendarWeeks(until === null ? days : days.filter((d) => d.date <= until)).length;
  return (
    <>
      {strip && (
        <Card title="where it stands" className="lv-4" collapseKey="meic-arm-strip" updatedAt={updatedAt}>
          <ArmStrip module="meic" g={g} until={until} ruled={false} />
        </Card>
      )}
      {days.length > 0 && (
        <Card
          title="closed net by session"
          className="lv-8"
          collapseKey="meic-arm-calendar"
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
      )}
      <Card title="per-trade net" className="lv-12" collapseKey="meic-arm-trades" updatedAt={updatedAt}>
        <details className="ar-stats">
          <summary>
            statistics <span className="muted">· {statisticsLine(g.reading, UNIT)}</span>
          </summary>
          <MetricTiles reading={g.reading} peakRisk={g.peakRisk} underStrip={strip} />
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
        <CumulativeCard groups={onAxis} breaks={data.breaks} grouped />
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
  const backtestWait = backtestWaiting(backtest.data);
  const excursionsWait = excursionsWaiting(data.excursions, name, UNIT);
  const maeNetWait = data.excursions.ok ? maeNetWaiting(data.maeNet, name) : null;
  const showBacktest = backtest.isError || (backtest.data !== undefined && backtestWait === null);
  const showExcursions = data.excursions.ok && excursionsWait === null;
  const showMaeNet = data.excursions.ok && data.maeNet !== undefined && maeNetWait === null;
  const said = [backtestWait, excursionsWait, maeNetWait].filter((w): w is string => w !== null);
  return (
    <>
      <div id="meic-arm-record" className="pf-layout">
        {g !== undefined && <p className="muted ar-line">{readWindow(data.era, g, data.mode)}</p>}
        <ControlLines
          module="meic"
          name={name}
          unit={UNIT}
          base={name === "control" ? "This is the control: every other arm is read against it." : null}
        />
        <Section concept="stand" tag="the record" question={question}>
          {g === undefined ? (
            <Card title="performance" updatedAt={dataUpdatedAt}>
              <p className="muted">{`no closed trades for ${name} in this window`}</p>
            </Card>
          ) : (
            <RecordCards name={name} data={data} g={g} updatedAt={dataUpdatedAt} />
          )}
          <WaitingLine items={said.map((what) => ({ when: null, what }))} />
        </Section>
        {showBacktest && <ArmBacktestSection module="meic" arm={name} />}
      </div>
      <div id="meic-arm-shape" className="pf-layout">
        {g !== undefined && (
          <Section concept="risk" tag="shape" question="Is it holding up, and where does it lose?">
            <ShapeCards module="meic" g={g} regime={data.regime} updatedAt={dataUpdatedAt} />
            {g.underwater !== undefined && g.underwater.series.length > 0 && (
              <Card title="drawdown" className="lv-12 ar-drawdown" collapseKey="meic-arm-drawdown" updatedAt={dataUpdatedAt}>
                <UnderwaterCard u={g.underwater} firstUnscored={g.firstUnscored} />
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

import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { meicSetApartGroup, type ChangeRow, type FeesUnrecorded, type TradingMode } from "@console/shared";
import { READING_CHIP, gapWords, readingWords } from "../../components/changes/ChangesSlide";
import { useModuleChanges, getJson } from "../../lib/api";
import { historyFoldLabel, standingLabel, useArmStandings } from "../../components/performance/ArmList";
import { meicArmHref } from "./MeicArmPage";
import { Card, PnlCell, SortTh, fmtMoney, fmtNum, fmtPct, sortRows, useSort, SkeletonRows } from "../../components/DataTable";
import { HelpSection, HelpWarn, type CardHelpContent } from "../../components/CardHelp";
import { SeriesLegend, SERIES_COLORS } from "../../components/Charts";
import { TimeLineChart } from "../../components/chart/TimeLineChart";
import { TimeBarChart } from "../../components/chart/TimeBarChart";
import { TabStrip } from "../../components/ScopeBar";
import { Section } from "../../components/Section";
import { powerNote, WithheldNote } from "../../lib/power";
import { BucketTable, type BreakdownRow } from "./MeicBreakdownsPanel";
import { DailyRiskTiles, dailyRiskFlag, dailyRiskNote } from "../../components/performance/DailyRiskTiles";
import { plural } from "../../lib/format";
import { tokenAlpha } from "../../components/chart/cssvars";
import { useOpenParam } from "../Backtest/CardLightbox";
import { BoxOpen, FliesBoxHost, type FliesBox } from "../Flies/FliesBoxes";
import { CardWait } from "../../components/CardWait";

interface Performance {
  arms: Array<{
    arm: string;
    trades: number;
    sessions: number;
    grossPnl: number;
    fees: number;
    /** Null (n/r), with the win rate, expectancy and profit factor, while a settled row lacks fees. */
    netPnl: number | null;
    winRatePct: number | null;
    expectancy: number | null;
    profitFactor: number | null;
    maxDrawdown: number | null;
  }>;
  /** Stops before the first day holding a condor without recorded fees (`seriesFees`). */
  equity: Array<{ date: string; netPnl: number; equity: number; drawdown: number }>;
  seriesFees: FeesUnrecorded;
  risk: {
    sharpe: number | null;
    sortino: number | null;
    calmar: number | null;
    recoveryFactor: number | null;
    sampleSize: number;
    undersampledFlag: boolean;
    sharpeOverfitFlag: boolean;
  };
  periods: Array<{
    period: string;
    trades: number;
    /** Null (n/r) for a period holding a condor without recorded fees, as is every cumulative from it on. */
    netPnl: number | null;
    cumulative: number | null;
    winRatePct: number | null;
    profitFactor: number | null;
    avgWin: number | null;
    avgLoss: number | null;
    expectancy: number | null;
  }>;
  studyArms: Array<{ arm: string; points: Array<{ date: string; cumulative: number }>; fees: FeesUnrecorded }>;
  bySession: BreakdownRow[];
  byIvRank: BreakdownRow[];
  regimeCoverage: Array<{ dimension: string; tagged: number; untagged: number; coveragePct: number; degenerate: boolean }>;
}

const GRANULARITIES = ["daily", "weekly", "monthly"] as const;

type ArmRow = Performance["arms"][number];

const ARM_SORTS = {
  arm: (p: ArmRow) => p.arm,
  trades: (p: ArmRow) => p.trades,
  sessions: (p: ArmRow) => p.sessions,
  gross: (p: ArmRow) => p.grossPnl,
  fees: (p: ArmRow) => p.fees,
  net: (p: ArmRow) => p.netPnl,
  win: (p: ArmRow) => p.winRatePct,
  expectancy: (p: ArmRow) => p.expectancy,
  pf: (p: ArmRow) => p.profitFactor,
  dd: (p: ArmRow) => p.maxDrawdown,
};

const ARMS_HELP: CardHelpContent = {
  title: "Arm comparison",
  body: (
    <>
      <HelpSection title="Every arm">
        <p>
          Every arm, ranked by net: the variance test&apos;s payoff. A header click re-ranks, and a third click returns to the server&apos;s
          order. Max DD sorts by the drawdown&apos;s size, deepest first. An arm&apos;s name opens it.
        </p>
      </HelpSection>
      <HelpSection title="Where each arm stands">
        <p>
          A retired arm (configured, opens nothing new) is marked and faded, its record kept. A history arm, one the config no longer names,
          is folded under the table until shown: kept as a record, never pooled with any arm.
        </p>
      </HelpSection>
      <HelpSection title="Against control">
        <p>
          The arm&apos;s net less control&apos;s, paired session by session and per trade, with its 95% interval and its reading, from the
          changes tab. It is read over MEIC&apos;s current measurement era, which can be shorter than the scope above; an arm with no paired
          session in that era reads a dash.
        </p>
      </HelpSection>
    </>
  ),
};

/** An arm's line from the changes reader, keyed by its tag. */
export function vsControlByArm(rows: ChangeRow[] | undefined): Map<string, ChangeRow> {
  return new Map((rows ?? []).filter((r) => r.kind !== "declared").map((r) => [r.arm, r]));
}

export function VsControl({ row, arm }: { row: ChangeRow | undefined; arm: string }) {
  if (arm === "control") return <span className="muted">—</span>;
  if (row === undefined || row.gap === null) return <span className="muted">—</span>;
  const perTrade = row.basis === "per_trade" && row.gap.per_trade !== null;
  const v = perTrade ? row.gap.per_trade : row.gap.per_session;
  // The interval is on the changes tab and in the title; the cell keeps the gap and its reading.
  return (
    <span className="mp-vs" title={`${gapWords(row)} — see the changes tab`}>
      <span className={v !== null && v > 0 ? "pnl-pos" : v !== null && v < 0 ? "pnl-neg" : undefined}>
        {v === null ? "—" : `${fmtMoney(v)}/${perTrade ? "trade" : "session"}`}
      </span>
      <span className={READING_CHIP[row.reading]}>{readingWords(row)}</span>
    </span>
  );
}

/* Cumulative NET, not "equity on a $100k base": the base is a display constant, not a bankroll these
   arms trade (an arm can take hundreds of one-lot entries in a session, a sampling stream rather than
   a book). The drawdown is real and stays. */
/** Why the set-apart arms (`meicSetApartGroup`) are kept off the arms' figures and axis, said once for every card. */
const SET_APART_WHY = "The sampling arm control and the past advisor arms trade hundreds of condors a session against the arms' handful";

const CUMULATIVE_HELP: CardHelpContent = {
  title: "Cumulative net and drawdown",
  body: (
    <>
      <HelpWarn title="1-lot samples, not a sized book">
        <p>
          The base under the curve is a drawing constant. These arms take one-lot entries and do not compound, so the line is cumulative
          net, not equity. The drawdown below it is real.
        </p>
      </HelpWarn>
      <HelpSection title="With no arm picked">
        <p>
          The curve, the periods, the ratios and the breakdowns are the arms&apos; own. {SET_APART_WHY}, so they are left out. Pick one in
          the header to read it alone.
        </p>
      </HelpSection>
    </>
  ),
};

const PERIOD_HELP: CardHelpContent = {
  title: "Per period",
  body: (
    <HelpSection title="Bars and line">
      <p>
        Each period&apos;s net as a bar, the cumulative as the line. The trends open the same periods&apos; win rate, expectancy, average
        win and loss, and trade count.
      </p>
    </HelpSection>
  ),
};

const STUDY_HELP: CardHelpContent = {
  title: "Study arms",
  body: (
    <>
      <HelpWarn title="Wider than the page's scope">
        <p>Cumulative net per arm over every arm-tagged trade. It ignores the symbol and arm picked in the header, but not the era.</p>
      </HelpWarn>
      <HelpSection title="Set apart">
        <p>
          {SET_APART_WHY}. On the arms&apos; axis their lines would flatten every other arm into the floor, so they are drawn beneath on an
          axis of their own.
        </p>
      </HelpSection>
    </>
  ),
};

type StudyArm = Performance["studyArms"][number];

/** The study lines split for their two axes: the arms, and the set-apart arms (`meicSetApartGroup`) beneath. */
export function splitStudyArms(lines: StudyArm[]): { arms: StudyArm[]; setApart: StudyArm[] } {
  const split: { arms: StudyArm[]; setApart: StudyArm[] } = { arms: [], setApart: [] };
  for (const a of lines) (meicSetApartGroup(a.arm) === null ? split.arms : split.setApart).push(a);
  return split;
}

/** Who the second axis holds, by group: "control and 9 advised arms: each trades ...". */
export function setApartWords(lines: StudyArm[]): string {
  const control = lines.some((a) => meicSetApartGroup(a.arm) === "control");
  const advised = lines.filter((a) => meicSetApartGroup(a.arm) === "advised").length;
  const parts = [control ? "control" : null, advised > 0 ? `${String(advised)} advised arm${advised === 1 ? "" : "s"}` : null];
  const who = parts.filter((x) => x !== null).join(" and ");
  const [trades, flatten] = lines.length === 1 ? ["trades", "it would"] : ["each trades", "they would"];
  return `${who.charAt(0).toUpperCase()}${who.slice(1)}: ${trades} hundreds of condors a session, so on the arms' axis ${flatten} flatten them.`;
}

/** "n/r from 2026-06-29: fees not recorded on 1 condor", or null while the series has a net throughout. */
export function feesGapWords(fees: FeesUnrecorded | undefined): string | null {
  return fees?.from == null ? null : `n/r from ${fees.from}: fees not recorded on ${plural(fees.condors, "condor")}`;
}

/** The per-period chart's bars and cumulative line: a period with no net has no bar, and the line
 *  stops where the cumulative does, so neither is drawn as $0. */
export function periodBars(periods: Performance["periods"]): {
  bars: Array<{ x: string; y: number }>;
  overlay: Array<{ x: string; y: number }>;
} {
  return {
    bars: periods.flatMap((p) => (p.netPnl === null ? [] : [{ x: p.period, y: p.netPnl }])),
    overlay: periods.flatMap((p) => (p.cumulative === null ? [] : [{ x: p.period, y: p.cumulative }])),
  };
}

/** The periods without a net for want of fees, said under the bars: null where every period has one. */
export function periodGapNote(periods: Performance["periods"]): string | null {
  const nr = periods.filter((p) => p.netPnl === null && p.trades > 0);
  if (nr.length === 0) return null;
  const which = nr.length === 1 ? `${nr[0]!.period} is` : `${String(nr.length)} periods, from ${nr[0]!.period}, are`;
  return `${which} n/r: a condor's fees are not recorded, so the bar is left out and the cumulative stops before it.`;
}

/** The study lines that stop short for unrecorded fees, one sentence each; empty when none does. */
export function studyGapNotes(lines: StudyArm[]): string[] {
  return lines.flatMap((a) => {
    const words = feesGapWords(a.fees);
    return words === null ? [] : [`${a.arm}: ${words}; its line stops before that day.`];
  });
}

/** One axis of study lines with its legend. */
/** `first` offsets the colours, so no colour names two arms across the card's two axes. */
function StudyLines({ lines, first = 0 }: { lines: StudyArm[]; first?: number }) {
  const colour = (i: number) => SERIES_COLORS[(first + i) % SERIES_COLORS.length]!;
  return (
    <>
      <TimeLineChart
        series={lines.map((a, i) => ({ label: a.arm, color: colour(i), points: a.points.map((p) => ({ x: p.date, y: p.cumulative })) }))}
      />
      <SeriesLegend items={lines.map((a, i) => ({ label: a.arm, color: colour(i) }))} />
      {studyGapNotes(lines).map((note) => (
        <p key={note} className="muted">
          {note}
        </p>
      ))}
    </>
  );
}

const BUCKET_HELP: CardHelpContent = {
  title: "Breakdowns",
  body: (
    <>
      <HelpSection title="What was known at entry">
        <p>
          Win rate and average net by the session&apos;s quality and by the IV-rank band at entry. A breakdown too thin to read is withheld
          and says why.
        </p>
      </HelpSection>
      <HelpSection title="Regime coverage">
        <p>
          How many trades carry each regime tag. Under half is shown in red; a degenerate dimension has one value for nearly every trade, so
          it cannot split them.
        </p>
      </HelpSection>
    </>
  ),
};

/** A cut's table, or the reason it is withheld. */
export function PoweredTable({ rows, head }: { rows: BreakdownRow[]; head: string }) {
  const note = powerNote(rows);
  return note !== null ? <WithheldNote note={note} /> : <BucketTable rows={rows} head={head} />;
}

function Trends({ periods }: { periods: Performance["periods"] }) {
  return (
    <div className="pf-row">
      <div className="card">
        <h3 className="card-subhead">win rate</h3>
        <TimeLineChart
          height={150}
          yFormat={(v) => `${v.toFixed(0)}%`}
          series={[
            {
              label: "win %",
              color: "var(--pos)",
              points: periods.filter((p) => p.winRatePct !== null).map((p) => ({ x: p.period, y: p.winRatePct! })),
            },
          ]}
        />
      </div>
      <div className="card">
        <h3 className="card-subhead">expectancy per trade</h3>
        <TimeLineChart
          height={150}
          series={[
            {
              label: "expectancy",
              color: "var(--amber-line)",
              points: periods.filter((p) => p.expectancy !== null).map((p) => ({ x: p.period, y: p.expectancy! })),
            },
          ]}
        />
      </div>
      <div className="card">
        <h3 className="card-subhead">average win and loss</h3>
        <TimeLineChart
          height={150}
          series={[
            {
              label: "avg win",
              color: "var(--pos)",
              points: periods.filter((p) => p.avgWin !== null).map((p) => ({ x: p.period, y: p.avgWin! })),
            },
            {
              label: "avg loss",
              color: "var(--neg)",
              points: periods.filter((p) => p.avgLoss !== null).map((p) => ({ x: p.period, y: p.avgLoss! })),
            },
          ]}
        />
        <SeriesLegend
          items={[
            { label: "avg win", color: "var(--pos)" },
            { label: "avg loss", color: "var(--neg)" },
          ]}
        />
      </div>
      <div className="card">
        <h3 className="card-subhead">trades</h3>
        <TimeBarChart height={150} yFormat={(v) => v.toFixed(0)} bars={periods.map((p) => ({ x: p.period, y: p.trades }))} />
      </div>
    </div>
  );
}

export function MeicPerformanceTab({
  mode,
  symbol,
  profile,
  era = null,
  ready = true,
}: {
  mode: TradingMode;
  symbol: string | null;
  profile: string | null;
  era?: string | null;
  /** False until the page knows its default era: a read before then is for the wrong one. */
  ready?: boolean;
}) {
  const [granularity, setGranularity] = useState<(typeof GRANULARITIES)[number]>("daily");
  const params = new URLSearchParams({ mode, granularity });
  if (symbol !== null) params.set("symbol", symbol);
  if (profile !== null) params.set("profile", profile);
  if (era !== null) params.set("era", era);
  const {
    data,
    isPending: isLoading,
    dataUpdatedAt,
  } = useQuery<Performance>({
    queryKey: ["meic-performance", mode, granularity, symbol, profile, era],
    queryFn: async () => {
      return getJson<Performance>(`/api/meic/performance?${params.toString()}`);
    },
    refetchInterval: 60_000,
    enabled: ready,
  });
  const lb = useOpenParam("mperf");

  // The server ranks the arms by net; a header click re-ranks, and a third click returns to that.
  const armSort = useSort();
  const changes = useModuleChanges("meic");
  const vsByArm = vsControlByArm(changes.data?.rows);
  // Where each arm stands, from the suite's performance read (the module's registry and config).
  const standings = useArmStandings("meic", mode);
  // A picked arm always shows, history or not: the header's pick narrows the table to it.
  const [showHistory, setShowHistory] = useState(false);
  // Each arm's standing word (null while trading), read once per arm.
  const label = new Map((data?.arms ?? []).map((p) => [p.arm, standingLabel(standings.get(p.arm))]));
  const isHistory = (arm: string) => standings.get(arm)?.kind === "history";
  const historyCount = (data?.arms ?? []).filter((p) => isHistory(p.arm)).length;
  // Folded only beside other arms: a picked arm, or a table of nothing but history, shows in full.
  const fold = profile === null && historyCount > 0 && historyCount < (data?.arms.length ?? 0);
  const risk = data?.risk;
  const equity = data?.equity ?? [];
  const periods = data?.periods ?? [];
  const seriesGap = feesGapWords(data?.seriesFees);
  const periodNote = periodGapNote(periods);
  const study = splitStudyArms(data?.studyArms ?? []);

  const boxes: FliesBox[] = [
    {
      id: "trends",
      kicker: `performance › ${granularity}`,
      title: "Trends by period",
      tabs: [{ id: "all", label: "trends" }],
      body: () => <Trends periods={periods} />,
    },
  ];

  return (
    <div className="pf-layout">
      <Section concept="hist" tag="side by side" question="How do the arms compare, risk-adjusted?">
        <Card
          title="risk-adjusted ratios"
          className="lv-12"
          collapseKey="meic-perf-risk"
          updatedAt={dataUpdatedAt}
          help={{ title: "Risk-adjusted ratios", body: dailyRiskNote(risk, seriesGap) }}
          flag={dailyRiskFlag(risk, seriesGap)}
        >
          <DailyRiskTiles
            risk={risk}
            maxDrawdown={equity.length > 0 ? Math.max(...equity.map((e) => e.drawdown), 0) : null}
            notRecorded={seriesGap}
          />
        </Card>

        <Card title="arm comparison" className="lv-12" collapseKey="meic-perf-arms" updatedAt={dataUpdatedAt} help={ARMS_HELP}>
          <div className="table-scroll">
            <table className="data-table num-from-1 mp-arms">
              <thead>
                <tr>
                  <SortTh label="arm" k="arm" sort={armSort} />
                  <SortTh label="trades" k="trades" sort={armSort} />
                  <SortTh label="sessions" k="sessions" sort={armSort} />
                  <SortTh label="gross" k="gross" sort={armSort} />
                  <SortTh label="fees" k="fees" sort={armSort} />
                  <SortTh label="net" k="net" sort={armSort} />
                  <SortTh label="win %" k="win" sort={armSort} />
                  <SortTh label="expectancy" k="expectancy" sort={armSort} />
                  <SortTh label="PF" k="pf" sort={armSort} />
                  <SortTh label="max DD" k="dd" sort={armSort} title="sorts by the drawdown's size: deepest first" />
                  <th title="this era, from the changes tab">vs control</th>
                </tr>
              </thead>
              <tbody>
                {isLoading ? (
                  <SkeletonRows n={5} cols={11} />
                ) : data?.arms.length === 0 ? (
                  <tr>
                    <td colSpan={11} className="muted">
                      no arm-tagged trades (this ledger has no arm column)
                    </td>
                  </tr>
                ) : (
                  sortRows(data?.arms ?? [], armSort, ARM_SORTS)
                    .filter((p) => showHistory || !fold || !isHistory(p.arm))
                    .map((p) => (
                      <tr key={p.arm} className={label.get(p.arm) ? "mp-faint" : undefined}>
                        <td>
                          <Link to={meicArmHref(p.arm)}>{p.arm}</Link>
                          {label.get(p.arm) && <span className="al-st">{label.get(p.arm)}</span>}
                        </td>
                        <td>{p.trades}</td>
                        <td className="muted">{p.sessions}</td>
                        <td>{fmtMoney(p.grossPnl)}</td>
                        <td className="pnl-neg">{fmtMoney(-p.fees)}</td>
                        <td>{p.netPnl === null ? <span className="muted">n/r</span> : <PnlCell v={p.netPnl} />}</td>
                        <td>{p.netPnl === null ? <span className="muted">n/r</span> : fmtPct(p.winRatePct)}</td>
                        <td>
                          {p.netPnl === null ? <span className="muted">n/r</span> : p.expectancy !== null ? fmtMoney(p.expectancy) : "—"}
                        </td>
                        <td>
                          {p.netPnl === null ? (
                            <span className="muted">n/r</span>
                          ) : p.profitFactor !== null ? (
                            p.profitFactor.toFixed(2)
                          ) : (
                            "—"
                          )}
                        </td>
                        <td className="pnl-neg">
                          {p.maxDrawdown === null ? <span className="muted">n/r</span> : fmtMoney(-p.maxDrawdown)}
                        </td>
                        <td>
                          <VsControl row={vsByArm.get(p.arm)} arm={p.arm} />
                        </td>
                      </tr>
                    ))
                )}
              </tbody>
            </table>
          </div>
          {fold && (
            <button type="button" className="al-fold" aria-expanded={showHistory} onClick={() => setShowHistory((v) => !v)}>
              {historyFoldLabel(showHistory, historyCount)}
            </button>
          )}
        </Card>
      </Section>

      <Section concept="hist" tag="by period" question="How did it build up, period by period?">
        <Card
          title="cumulative net and drawdown"
          collapseKey="meic-perf-cumulative"
          updatedAt={dataUpdatedAt}
          help={CUMULATIVE_HELP}
          flag="1-lot samples"
        >
          {isLoading ? (
            <CardWait shape="chart" />
          ) : (
            <>
              <TimeLineChart
                series={[{ label: "cumulative", color: "var(--pos)", points: equity.map((e) => ({ x: e.date, y: e.equity })) }]}
              />
              <TimeLineChart
                height={120}
                series={[
                  {
                    label: "drawdown",
                    color: "var(--neg)",
                    fill: tokenAlpha("--neg", 0.2),
                    points: equity.map((e) => ({ x: e.date, y: -e.drawdown })),
                  },
                ]}
              />
              <SeriesLegend
                items={[
                  { label: "cumulative", color: "var(--pos)" },
                  { label: "underwater", color: "var(--neg)" },
                ]}
              />
              {seriesGap !== null && <p className="muted">{seriesGap}, so the curve stops before that day.</p>}
            </>
          )}
        </Card>

        <Card
          title="per period"
          collapseKey="meic-perf-periods"
          updatedAt={dataUpdatedAt}
          help={PERIOD_HELP}
          controls={<TabStrip tabs={GRANULARITIES} value={granularity} onChange={setGranularity} />}
        >
          {isLoading ? (
            <CardWait shape="chart" />
          ) : (
            <>
              <TimeBarChart {...periodBars(periods)} />
              <SeriesLegend
                items={[
                  { label: "period net", color: "var(--pos)" },
                  { label: "cumulative", color: "var(--accent)" },
                ]}
              />
              {periodNote !== null && <p className="muted">{periodNote}</p>}
              {periods.length > 0 && (
                <div className="pf-mores pf-push">
                  <BoxOpen lb={lb} id="trends">
                    win rate, expectancy, wins and losses, trades
                  </BoxOpen>
                </div>
              )}
            </>
          )}
        </Card>

        <Card
          title="study arms"
          className="lv-12"
          collapseKey="meic-perf-study"
          updatedAt={dataUpdatedAt}
          help={STUDY_HELP}
          flag="ignores the header's scope"
        >
          {isLoading ? (
            <CardWait shape="table" />
          ) : (data?.studyArms.length ?? 0) === 0 ? (
            <p className="muted">no arm-tagged history</p>
          ) : (
            <>
              {study.arms.length > 0 ? (
                <StudyLines lines={study.arms} />
              ) : (
                <p className="muted">no arm-tagged history beside the set-apart arms</p>
              )}
              {study.setApart.length > 0 && (
                <>
                  <h3 className="card-subhead">set apart, on an axis of their own</h3>
                  <p className="muted">{setApartWords(study.setApart)}</p>
                  <StudyLines lines={study.setApart} first={study.arms.length} />
                </>
              )}
            </>
          )}
        </Card>
      </Section>

      <Section concept="dir" tag="what shaped it" question="When does it do better?">
        <Card title="by session quality" className="lv-4" collapseKey="meic-perf-session" updatedAt={dataUpdatedAt} help={BUCKET_HELP}>
          {isLoading ? <CardWait shape="table" /> : <PoweredTable rows={data?.bySession ?? []} head="session" />}
        </Card>
        <Card title="by IV-rank band" className="lv-4" collapseKey="meic-perf-ivr" updatedAt={dataUpdatedAt} help={BUCKET_HELP}>
          {isLoading ? <CardWait shape="table" /> : <PoweredTable rows={data?.byIvRank ?? []} head="IV rank" />}
        </Card>
        <Card title="regime coverage" className="lv-4" collapseKey="meic-perf-coverage" updatedAt={dataUpdatedAt} help={BUCKET_HELP}>
          {isLoading ? (
            <CardWait shape="table" />
          ) : (
            <div className="table-scroll">
              <table className="data-table data-table-labelled num-from-1">
                <thead>
                  <tr>
                    <th>dimension</th>
                    <th>tagged</th>
                    <th>untagged</th>
                    <th>coverage</th>
                  </tr>
                </thead>
                <tbody>
                  {(data?.regimeCoverage ?? []).map((r) => (
                    <tr key={r.dimension}>
                      <td>
                        {r.dimension} {r.degenerate && <span className="chain-badge chain-badge-short">degenerate</span>}
                      </td>
                      <td>{r.tagged}</td>
                      <td className="muted">{r.untagged}</td>
                      <td className={r.coveragePct < 50 ? "pnl-neg" : ""}>{fmtNum(r.coveragePct, 0)}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </Section>
      <FliesBoxHost lb={lb} boxes={boxes} />
    </div>
  );
}

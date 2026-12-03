import { Card, SortTh, sortRows, useSort } from "../DataTable";
import { fmtMoney, fmtPct } from "../../lib/format";
import type { ExitReasonRow, ModulePerformanceGroup, TradingMode } from "@console/shared";
import { useModulePerformance, type PerformanceModuleId } from "../../lib/api";
import { matchesArm } from "../../lib/armTag";
import { HelpSection, HelpWarn, type CardHelpContent } from "../CardHelp";
import { Section } from "../Section";
import { useOpenParam } from "../../pages/Backtest/CardLightbox";
import { BoxOpen, FliesBoxHost, type FliesBox } from "../../pages/Flies/FliesBoxes";
import { MetricTiles } from "./MetricTiles";
import { ExcursionsCard } from "./ExcursionsCard";
import { CumulativeCard } from "./CumulativeCard";
import { TradeNetHistogram } from "./TradeNetHistogram";
import { ArmList, type ArmListRow } from "./ArmList";
import { UnderwaterCard } from "./UnderwaterCard";
import { MaeNetCard, RegimeCard, RollingCard, TailCard } from "./PerformanceViews";
import { GuideLink } from "../GuideLink";

/** A row's win rate as a fraction, or null for an empty row. */
export function exitWinRate(r: ExitReasonRow): number | null {
  return r.n > 0 ? r.wins / r.n : null;
}

/**
 * The exit-reason tally, sortable once the reader's rows are known to be rows (not `unavailable`).
 * Win rate and average net per reason say where an arm's money goes: a reason that wins most of
 * its trades for little, beside one that loses rarely but large, is the shape the tiles' break-even
 * win rate warns about, broken down by how each trade ended.
 */
export function ExitReasonsBody({ rows }: { rows: ExitReasonRow[] }) {
  const sort = useSort();
  const sorted = sortRows(rows, sort, {
    tag: (r) => r.tag,
    reason: (r) => r.reason,
    n: (r) => r.n,
    win: exitWinRate,
    avg: (r) => r.avgNet,
    net: (r) => r.net,
  });
  const toned = (v: number | null) => (v === null ? "muted" : v >= 0 ? "pnl-pos" : "pnl-neg");
  return (
    <div className="table-scroll">
      <table className="data-table">
        <thead>
          <tr>
            <SortTh label="tag" k="tag" sort={sort} />
            <SortTh label="reason" k="reason" sort={sort} />
            <SortTh label="n" k="n" sort={sort} />
            <SortTh label="win rate" k="win" sort={sort} />
            <SortTh label="avg net" k="avg" sort={sort} />
            <SortTh label="net" k="net" sort={sort} />
          </tr>
        </thead>
        <tbody>
          {sorted.map((r) => {
            const win = exitWinRate(r);
            return (
              <tr key={`${r.tag}-${r.reason}`}>
                <td>{r.tag}</td>
                <td>{r.reason}</td>
                <td>{r.n}</td>
                <td>{fmtPct(win === null ? null : win * 100, 0)}</td>
                <td className={toned(r.avgNet)}>{fmtMoney(r.avgNet)}</td>
                <td className={toned(r.net)}>{fmtMoney(r.net)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** An arm card's ?. */
export function armHelp(): CardHelpContent {
  return {
    title: "An arm's reading",
    body: (
      <>
        <HelpSection title="The tiles">
          <p>
            One calibration reading per arm, from the suite&apos;s one metric vocabulary. Net figures are after fees; a tile&apos;s footer is
            the sample it was computed over. The histogram is each trade&apos;s net.
          </p>
        </HelpSection>
        <GuideLink to="/help/reading-results#provisional-and-the-minimum-number-of-sessions" />
      </>
    ),
  };
}

interface EraStamp {
  from: string | null;
  note: string | null;
  moduleEra: string | null;
}

/** The cumulative card's ?: the live ledger and the evidence window lead as warnings when they apply. */
export function cumulativeHelp(live: boolean, era: EraStamp, arm: string | null, controlDrawn: boolean): CardHelpContent {
  return {
    title: "Net P&L over time",
    body: (
      <>
        {live && (
          <HelpWarn title="The live ledger">
            <p>A measurement of the live book, not a promotion reading. Those are paper only.</p>
          </HelpWarn>
        )}
        {era.note !== null && (
          <HelpWarn title="Evidence window">
            <p>
              Scoped to the suite&apos;s current evidence window ({era.from ?? "all time"}): {era.note}
              {era.moduleEra !== null && (
                <> This module&apos;s own {era.moduleEra} era is read by the era stamped on each position; earlier eras are in the history tab.</>
              )}
            </p>
          </HelpWarn>
        )}
        <HelpSection title="The lines">
          <p>
            Cumulative net per arm, one line each. A circle marks a measurement break, on the first arm&apos;s line only.
            {arm !== null && (
              <>
                {" "}
                Showing {arm}, picked in the header{controlDrawn && "; control is drawn as the reference"}.
              </>
            )}
          </p>
        </HelpSection>
        <GuideLink to="/help/reading-results#measurement-boundaries-never-pool-across-one" />
      </>
    ),
  };
}

const HERE = { exits: "exit reasons", breaks: "measurement breaks" } as const;

export const LIST_HELP: CardHelpContent = {
  title: "The arms",
  body: (
    <>
      <HelpSection title="Where each arm stands">
        <p>
          Trading arms enter on today&apos;s rule. Retired arms are still configured and open nothing new; their record stays. History arms
          are no longer in the config: kept as a record, never pooled with any arm, and folded until you show them.
        </p>
      </HelpSection>
      <HelpSection title="The columns">
        <p>
          Sessions traded, closed trades, net after fees, the deepest fall below a previous high (by session) and the worst session. A row
          opens the arm&apos;s page, which holds everything else about it.
        </p>
      </HelpSection>
    </>
  ),
};

/** One arm's list row, from its reading: every figure is core's. */
export function armRow(g: ModulePerformanceGroup): ArmListRow {
  const n = (k: string) => (typeof g.reading[k] === "number" ? (g.reading[k] as number) : null);
  // `worst_session` is {session, net}, or null before any session.
  const worst = g.reading["worst_session"] as { net?: unknown } | null | undefined;
  return {
    tag: g.tag,
    standing: g.standing,
    sessions: n("sessions"),
    trades: n("sample"),
    net: n("net_pnl"),
    fall: g.underwater?.max ?? null,
    worst: typeof worst?.net === "number" ? worst.net : null,
  };
}

/**
 * The suite-wide performance slide: one calibration reading per arm, via
 * `GET /api/performance/:module` (`server/src/readers/performance.ts`). Generic over every module
 * this reads (curve/pmcc/calendars/bwb/meic/flies/earnings all share ONE schema registry and ONE
 * metric vocabulary -- `core.metrics.calibration_reading`), so this component is not written per
 * module the way each module's OWN richer tab is.
 *
 * Laid out under the questions it answers (2026-11-07): how each arm did, how it got there, how far
 * positions swung. The exit-reason tally and the
 * measurement breaks are lightboxes from the cumulative card (`?perf=`).
 */
/** The record's question: one arm's when the slide is narrowed to it (an arm's page, the picker). */
export function recordQuestion(arm: string | null): string {
  return arm === null ? "How has each arm done?" : `How has ${arm} done?`;
}

export function PerformanceSlide({
  module,
  mode = "paper",
  arm = null,
  armCards = true,
  reference = "control",
  armLink,
}: {
  module: PerformanceModuleId;
  mode?: TradingMode;
  /** False where the module compares its arms in one table of its own (MEIC): the per-arm cards are
   *  not drawn, and the cumulative chart stays. */
  armCards?: boolean;
  /** The arm a narrowed slide draws beside the picked one: what it is read against (calendars' Friday
   *  arms against `friday:control`); null draws none (the picked arm is a control). */
  reference?: string | null;
  /** Each arm's page, for a module whose arms have pages and no arms table to open them from: with no
   *  arm picked, the slide lists the arms (`ArmList`), each row leading here, in place of a card each. */
  armLink?: (arm: string) => string;
  /** The page's arm picker (flies, MEIC): narrows the arm cards and exit reasons to that arm.
   *  The cumulative chart keeps `control` beside it as the reference. null is every arm. */
  arm?: string | null;
}) {
  const { data, isLoading, dataUpdatedAt } = useModulePerformance(module, "current", mode);
  const lb = useOpenParam("perf");

  if (isLoading || data === undefined) {
    return (
      <div className="pf-layout">
        <Section concept="stand" tag="the record" question={recordQuestion(arm)}>
          <Card title="performance">
            <span className="skeleton skeleton-text" style={{ width: "50%" }} />
          </Card>
        </Section>
      </div>
    );
  }

  if (!data.ok) {
    return (
      <div className="pf-layout">
        <Section concept="stand" tag="the record" question={recordQuestion(arm)}>
          <Card title="performance" isError>
            <p className="muted">{data.error ?? "calibration reading unavailable"}</p>
          </Card>
        </Section>
      </div>
    );
  }

  const groupByTag = new Map(data.groups.map((g) => [g.tag, g]));
  // The arm picker, applied to what was read. Control stays on the cumulative chart as the line the
  // picked arm is read against; it is drawn there only, not given a card of its own.
  const shown = data.groups.filter((g) => matchesArm(g.tag, arm));
  // The shape cards each read one arm: shown only when exactly one is picked.
  const only = shown.length === 1 ? shown[0] : undefined;
  // A module whose arms have pages lists them, each row opening its page, in place of a card each.
  const listing = armLink !== undefined && arm === null;
  const control = arm !== null && reference !== null && arm !== reference ? groupByTag.get(reference) : undefined;
  const charted = control !== undefined ? [...shown, control] : shown;

  const exitRows = Array.isArray(data.exitReasons) ? data.exitReasons.filter((r) => matchesArm(r.tag, arm)) : [];
  const tabs: Array<{ id: keyof typeof HERE; label: string }> = [];
  if (exitRows.length > 0) tabs.push({ id: "exits", label: HERE.exits });
  if (data.breaks.length > 0) tabs.push({ id: "breaks", label: HERE.breaks });
  const box: FliesBox = {
    id: "detail",
    kicker: "performance ›",
    title: "Exits and breaks",
    tabs,
    body: (tab) =>
      tab === "breaks" ? (
        <>
          {data.breaks.map((b, i) => (
            <p key={i} className="muted" style={{ fontSize: 12, margin: "0.3rem 0" }}>
              <strong>{b.date}</strong> · {b.key}
              {b.scope !== null && ` (${b.scope})`}
              {b.note !== null && ` — ${b.note}`}
            </p>
          ))}
        </>
      ) : (
        <ExitReasonsBody rows={exitRows} />
      ),
  };

  return (
    <div className="pf-layout">
      {shown.length === 0 ? (
        <Section concept="stand" tag="the record" question={recordQuestion(arm)}>
          <Card title="performance" updatedAt={dataUpdatedAt}>
            <p className="muted">
              {arm !== null && data.groups.length > 0 ? `no closed trades for ${arm} in this window` : "no closed trades in this window yet"}
              {data.era.moduleEra !== null && <> (the {data.era.moduleEra} era)</>}
            </p>
          </Card>
        </Section>
      ) : (
        <>
          {!armCards && !listing && arm === null && (
            <p className="muted pf-pointer">
              Each arm&apos;s card is on its own page, opened from the arm&apos;s name where the arms are listed.
            </p>
          )}
          {listing && (
            <Section concept="stand" tag="the arms" question={recordQuestion(null)}>
              <Card title={`arms · ${String(shown.length)}`} collapseKey={`performance-${module}-arms`} updatedAt={dataUpdatedAt} help={LIST_HELP}>
                <ArmList rows={shown.map(armRow)} worstHead="worst session" href={armLink} />
              </Card>
            </Section>
          )}
          {armCards && !listing && (
          <Section concept="stand" tag="the record" question={recordQuestion(arm)}>
            {shown.map((g) => (
              <Card
                key={g.tag}
                title={g.tag}
                collapseKey={`performance-${module}-${g.tag}`}
                updatedAt={dataUpdatedAt}
                help={armHelp()}
              >
                <MetricTiles reading={g.reading} peakRisk={g.peakRisk} />
                <TradeNetHistogram nets={g.tradeNets} />
              </Card>
            ))}
          </Section>
          )}

          {only !== undefined ? (
            <Section concept="risk" tag="shape" question="Is it holding up, and where does it lose?">
              <Card title="rolling · 20 sessions" collapseKey={`performance-${module}-rolling`} updatedAt={dataUpdatedAt}>
                <RollingCard eras={only.rolling ?? []} />
              </Card>
              <Card title="cumulative net by regime" collapseKey={`performance-${module}-regime`} updatedAt={dataUpdatedAt}>
                <RegimeCard sessionNets={only.sessionNets} regime={data.regime} byRegime={only.byRegime} />
              </Card>
              <Card title="session nets and the tail" collapseKey={`performance-${module}-tail`} updatedAt={dataUpdatedAt} flag="report-only">
                <TailCard
                  sessionNets={only.sessionNets}
                  tail={only.tail}
                  cvar={typeof only.reading["cvar"] === "number" ? (only.reading["cvar"] as number) : null}
                />
              </Card>
            </Section>
          ) : (
            !listing && <p className="muted pf-pointer">Pick an arm for its rolling, regime and tail cards: each reads one arm&apos;s sessions.</p>
          )}

          <Section concept="hist" tag="over time" question="How did it get here?">
            <Card
              title="cumulative net P&L"
              className="lv-12"
              collapseKey={`performance-${module}-cumulative`}
              updatedAt={dataUpdatedAt}
              help={cumulativeHelp(data.mode === "live", data.era, arm, control !== undefined)}
              flag={data.mode === "live" ? "live ledger" : data.era.note !== null ? "evidence window" : undefined}
            >
              <CumulativeCard groups={charted} breaks={data.breaks} />
              {only?.underwater !== undefined && only.underwater.series.length > 0 && <UnderwaterCard u={only.underwater} />}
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
          </Section>
        </>
      )}

      {data.excursions.ok && (
        <Section concept="risk" question="How far did positions swing?">
          <ExcursionsCard excursions={data.excursions} arm={arm} />
          {data.maeNet !== undefined && (
            <Card title="worst open loss against net" collapseKey={`performance-${module}-mae-net`} updatedAt={dataUpdatedAt}>
              <MaeNetCard maeNet={data.maeNet} tag={arm} />
            </Card>
          )}
        </Section>
      )}
      {tabs.length > 0 && <FliesBoxHost lb={lb} boxes={[box]} />}
    </div>
  );
}

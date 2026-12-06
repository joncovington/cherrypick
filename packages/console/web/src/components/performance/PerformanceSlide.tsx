import { Card, SortTh, sortRows, useSort } from "../DataTable";
import { fmtMoney, fmtPct } from "../../lib/format";
import type { ExitReasonRow, MeasurementBreak, ModulePerformanceGroup, ModulePerformanceResult, TradingMode } from "@console/shared";
import { useModulePerformance, type PerformanceModuleId } from "../../lib/api";
import { matchesArm } from "../../lib/armTag";
import { HelpSection, HelpWarn, type CardHelpContent } from "../CardHelp";
import { Section } from "../Section";
import { useOpenParam } from "../../pages/Backtest/CardLightbox";
import { controlScaleOf } from "../../pages/Backtest/StudyCards";
import { BoxOpen, FliesBoxHost, type FliesBox } from "../../pages/Flies/FliesBoxes";
import { MetricTiles } from "./MetricTiles";
import { ExcursionsCard } from "./ExcursionsCard";
import { CumulativeCard } from "./CumulativeCard";
import { TradeNetHistogram } from "./TradeNetHistogram";
import { ArmListSection } from "./ArmListSection";
import { ArmStrip } from "./ArmStrip";
import { SessionCalendar, calendarUntil } from "./SessionCalendar";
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
            One calibration reading per arm, from the suite&apos;s one metric vocabulary. Net figures are after fees; a tile&apos;s footer
            is the sample it was computed over. The histogram is each trade&apos;s net.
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

/**
 * The line a narrowed chart draws beside the picked arm: the reference it is read against, unless that
 * reference trades on another scale (`controlScaleOf`: more than ten times the other arms' median
 * trades a session, MEIC's sampling `control`). On one axis such a line flattens the picked arm into
 * a floor (#1738: control's $983k beside bp-25k's $15.7k), so it is left off and the card says so.
 */
export function chartReference(
  groups: ModulePerformanceGroup[],
  arm: string | null,
  reference: string | null,
): { drawn: ModulePerformanceGroup | undefined; leftOff: { tag: string; scale: number } | null } {
  if (reference === null || arm === null || arm === reference) return { drawn: undefined, leftOff: null };
  const ref = groups.find((g) => g.tag === reference);
  if (ref === undefined) return { drawn: undefined, leftOff: null };
  const rates = Object.fromEntries(
    groups.map((g) => [g.tag, g.sessionNets.length > 0 ? g.tradeNets.length / g.sessionNets.length : null] as const),
  );
  const scale = controlScaleOf(rates, reference);
  return scale === null ? { drawn: ref, leftOff: null } : { drawn: undefined, leftOff: { tag: reference, scale } };
}

/** The set-apart chart draws no breaks (they mark the arms' chart); one list, so its effect does not re-run on every render. */
const NO_BREAKS: MeasurementBreak[] = [];

/** The cumulative chart's lines split for its two axes: the arms, and those `setApart` names beneath. */
export function splitCharted(
  groups: ModulePerformanceGroup[],
  setApart: ((arm: string) => string | null) | undefined,
): { onAxis: ModulePerformanceGroup[]; beneath: ModulePerformanceGroup[] } {
  const apart = (g: ModulePerformanceGroup) => setApart?.(g.tag) != null;
  return { onAxis: groups.filter((g) => !apart(g)), beneath: groups.filter(apart) };
}

/** Who the second axis holds, and why. */
export function setApartNote(beneath: ModulePerformanceGroup[]): string {
  const one = beneath.length === 1;
  const who = one ? beneath[0]!.tag : `These ${String(beneath.length)} arms`;
  return `${who} ${one ? "trades" : "trade"} on another scale from the arms above, set apart from their pooled figures; on one axis ${one ? "it" : "they"} would flatten them.`;
}

/** What the chart says of its reference line, as a sentence; null when there is none to speak of. */
export function referenceWords(ref: ReturnType<typeof chartReference>): string | null {
  if (ref.drawn !== undefined) return `The reference, ${ref.drawn.tag}, is drawn beside it.`;
  if (ref.leftOff !== null) {
    return `The reference, ${ref.leftOff.tag}, is left off: it trades ${ref.leftOff.scale.toFixed(0)} times as often a session as the arms' median, and on one axis it would flatten this arm's line.`;
  }
  return null;
}

/** The cumulative card's ?: the live ledger and the evidence window lead as warnings when they apply. */
export function cumulativeHelp(live: boolean, era: EraStamp, arm: string | null, referenceNote: string | null): CardHelpContent {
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
                <>
                  {" "}
                  This module&apos;s own {era.moduleEra} era is read by the era stamped on each position; earlier eras are in the history
                  tab.
                </>
              )}
            </p>
          </HelpWarn>
        )}
        <HelpSection title="The lines">
          <p>
            Cumulative net per arm, one line each. A circle marks a measurement break, on the line with the most sessions only.
            {arm !== null && (
              <>
                {" "}
                Showing {arm}, picked in the header.{referenceNote !== null && ` ${referenceNote}`}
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

/** The cumulative card's lightbox: the exit reasons (narrowed to the arm) and the measurement breaks,
 *  each a tab where it has rows. */
export function exitsAndBreaks(
  data: Pick<ModulePerformanceResult, "exitReasons" | "breaks">,
  arm: string | null,
): { tabs: Array<{ id: keyof typeof HERE; label: string }>; box: FliesBox } {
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
  return { tabs, box };
}

/** The shape cards, read over one arm's sessions: rolling, regime and the tail. */
export function ShapeCards({
  module,
  g,
  regime,
  updatedAt,
}: {
  module: PerformanceModuleId;
  g: ModulePerformanceGroup;
  regime: ModulePerformanceResult["regime"];
  updatedAt: number;
}) {
  return (
    <>
      <Card title="rolling · 20 sessions" collapseKey={`performance-${module}-rolling`} updatedAt={updatedAt}>
        <RollingCard eras={g.rolling ?? []} />
      </Card>
      <Card title="cumulative net by regime" collapseKey={`performance-${module}-regime`} updatedAt={updatedAt}>
        <RegimeCard sessionNets={g.sessionNets} regime={regime} byRegime={g.byRegime} firstUnscored={g.firstUnscored} />
      </Card>
      <Card title="session nets and the tail" collapseKey={`performance-${module}-tail`} updatedAt={updatedAt} flag="report-only">
        <TailCard
          sessionNets={g.sessionNets}
          tail={g.tail}
          cvar={typeof g.reading["cvar"] === "number" ? (g.reading["cvar"] as number) : null}
        />
      </Card>
    </>
  );
}

/** The record's question: one arm's when the slide is narrowed to it (an arm's page, the picker). */
export function recordQuestion(arm: string | null): string {
  return arm === null ? "How has each arm done?" : `How has ${arm} done?`;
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
export function PerformanceSlide({
  module,
  mode = "paper",
  arm = null,
  armCards = true,
  reference = "control",
  armLink,
  setApart,
  armsShareLots = false,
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
  /** The module's rule for the arms its pooled figures leave out (MEIC: `meicSetApartGroup`). With no arm
   *  picked, the cumulative chart draws them beneath the arms, on an axis of their own (#1779). */
  setApart?: (arm: string) => string | null;
  /** The module's arms hold the same lots (ladder: every arm can buy the same fill). With no arm picked,
   *  the excursion and worst-open-loss cards read one row per arm, never a figure pooled across arms. */
  armsShareLots?: boolean;
  /** The page's arm picker (flies, MEIC): narrows the arm cards and exit reasons to that arm.
   *  The cumulative chart keeps the reference beside it (`chartReference`). null is every arm. */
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

  // The arm picker, applied to what was read. The reference stays on the cumulative chart as the
  // line the picked arm is read against (unless it trades on another scale: `chartReference`); it is
  // drawn there only, not given a card of its own.
  const shown = data.groups.filter((g) => matchesArm(g.tag, arm));
  // The shape cards each read one arm: shown only when exactly one is picked.
  const only = shown.length === 1 ? shown[0] : undefined;
  // A module whose arms have pages lists them, each row opening its page, in place of a card each.
  const listing = armLink !== undefined && arm === null;
  const ref = chartReference(data.groups, arm, reference);
  const referenceNote = referenceWords(ref);
  const charted = ref.drawn !== undefined ? [...shown, ref.drawn] : shown;
  // Every arm at once: a module's set-apart arms trade on another scale (MEIC's control, ~$983k beside
  // bp-25k's $15.7k), so on the arms' axis they would flatten every other line into the floor.
  const { onAxis, beneath } = splitCharted(charted, arm === null ? setApart : undefined);

  const { tabs, box } = exitsAndBreaks(data, arm);

  return (
    <div className="pf-layout">
      {shown.length === 0 ? (
        <Section concept="stand" tag="the record" question={recordQuestion(arm)}>
          <Card title="performance" updatedAt={dataUpdatedAt}>
            <p className="muted">
              {arm !== null && data.groups.length > 0
                ? `no closed trades for ${arm} in this window`
                : "no closed trades in this window yet"}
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
            <ArmListSection module={module} groups={shown} href={armLink} updatedAt={dataUpdatedAt} question={recordQuestion(null)} />
          )}
          {armCards && !listing && (
            <Section concept="stand" tag="the record" question={recordQuestion(arm)}>
              {shown.map((g) => (
                <Card key={g.tag} title={g.tag} collapseKey={`performance-${module}-${g.tag}`} updatedAt={dataUpdatedAt} help={armHelp()}>
                  {only === g && g.strip !== undefined ? (
                    <>
                      <ArmStrip module={module} g={g} until={calendarUntil(g)} />
                      <MetricTiles reading={g.reading} peakRisk={g.peakRisk} underStrip />
                    </>
                  ) : (
                    <MetricTiles reading={g.reading} peakRisk={g.peakRisk} />
                  )}
                  <TradeNetHistogram nets={g.tradeNets} />
                </Card>
              ))}
            </Section>
          )}

          {only !== undefined ? (
            <Section concept="risk" tag="shape" question="Is it holding up, and where does it lose?">
              <ShapeCards module={module} g={only} regime={data.regime} updatedAt={dataUpdatedAt} />
            </Section>
          ) : (
            !listing && (
              <p className="muted pf-pointer">Pick an arm for its rolling, regime and tail cards: each reads one arm&apos;s sessions.</p>
            )
          )}

          <Section concept="hist" tag="over time" question="How did it get here?">
            <Card
              title="cumulative net P&L"
              className="lv-12"
              collapseKey={`performance-${module}-cumulative`}
              updatedAt={dataUpdatedAt}
              help={cumulativeHelp(data.mode === "live", data.era, arm, referenceNote)}
              flag={data.mode === "live" ? "live ledger" : data.era.note !== null ? "evidence window" : undefined}
            >
              <CumulativeCard groups={onAxis} breaks={data.breaks} />
              {beneath.length > 0 && (
                <>
                  <h3 className="card-subhead">set apart, on an axis of their own</h3>
                  <p className="muted pf-pointer">{setApartNote(beneath)}</p>
                  <CumulativeCard groups={beneath} breaks={NO_BREAKS} firstColour={onAxis.length} />
                </>
              )}
              {ref.leftOff !== null && <p className="muted pf-pointer">{referenceNote}</p>}
              {only?.underwater !== undefined && only.underwater.series.length > 0 && (
                <UnderwaterCard u={only.underwater} firstUnscored={only.firstUnscored} />
              )}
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

          {only?.calendar !== undefined && only.calendar.length > 0 && (
            <Section concept="hist" tag="calendar" question="Which days made money?">
              <Card title="closed net by session" collapseKey={`performance-${module}-calendar`} updatedAt={dataUpdatedAt}>
                <SessionCalendar days={only.calendar} until={calendarUntil(only)} loopLog={only.loopLog !== false} />
              </Card>
            </Section>
          )}
        </>
      )}

      {data.excursions.ok && (
        <Section concept="risk" question="How far did positions swing?">
          <ExcursionsCard excursions={data.excursions} arm={arm} byArm={armsShareLots} />
          {data.maeNet !== undefined && (
            <Card title="worst open loss against net" collapseKey={`performance-${module}-mae-net`} updatedAt={dataUpdatedAt}>
              <MaeNetCard maeNet={data.maeNet} tag={arm} byArm={armsShareLots} />
            </Card>
          )}
        </Section>
      )}
      {tabs.length > 0 && <FliesBoxHost lb={lb} boxes={[box]} />}
    </div>
  );
}

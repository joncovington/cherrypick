import { Link } from "react-router-dom";
import { useArmStandings } from "../../components/performance/ArmList";
import { StandingLine } from "../../components/armpage/ModuleArmPage";
import type { TradingMode } from "@console/shared";
import { AnalysisSlide } from "../../components/analysis/AnalysisSlide";
import { AttemptsTab } from "../../components/AttemptsTab";
import { SessionsAheadSection } from "../../components/armpage/SessionsAhead";
import { ModuleCosts } from "../../components/costs/ModuleCosts";
import { RegimeCutsTab } from "../../components/RegimeCutsTab";
import { Section } from "../../components/Section";
import { MeicForestCard } from "./MeicForestCard";
import { MeicHistoryTable, MeicPositionsTable } from "./MeicTables";
import { MeicBreakdowns } from "./MeicDeepCards";
import { AttributionSection } from "../../components/attribution/AttributionSection";
import { MeicArmRecord } from "./MeicArmRecord";
import { useMeicHref } from "./SummarySlide";
import { CardWait } from "../../components/CardWait";

/**
 * One MEIC arm's page (`/meic/arm/<name>`, framed as the arms tab). It leads with the arm's record
 * (`MeicArmRecord`): where the record is read from, the arm against control in one line, the strip
 * beside its calendar, its statistics folded over the per-trade net, the running net with the changes
 * under numbered markers, what still waits on data in one line, and its shape. Then its breakdowns,
 * where its money came from by Greek (the attribution of MEIC's condors, from the store the nightly job
 * fills), today (its book's payoff at expiry, its positions and its attempts), the sessions ahead
 * (`core.ahead`), its costs, its regime cuts, its analysis and its history. Every section is the tab
 * it comes from with the arm fixed, so a figure here is the tab's figure; the header's mode and era
 * still apply where the tab reads them, the arm picker does not. A read scoped by the era waits until
 * the era resolves (`ready`), so none is made for the wrong era first.
 */

export const MEIC_ARM_JUMPS = [
  { id: "meic-arm-record", label: "The record" },
  { id: "meic-arm-shape", label: "Shape" },
  { id: "meic-arm-breakdowns", label: "Breakdowns" },
  { id: "meic-arm-greeks", label: "Greeks" },
  { id: "meic-arm-today", label: "Today" },
  { id: "meic-arm-ahead", label: "Sessions ahead" },
  { id: "meic-arm-costs", label: "Costs" },
  { id: "meic-arm-regime", label: "Regime cuts" },
  { id: "meic-arm-analysis", label: "Analysis" },
  { id: "meic-arm-history", label: "History" },
] as const;

export function meicArmHref(name: string): string {
  return `/meic/arm/${encodeURIComponent(name)}`;
}

/** Where the era-scoped sections stand while the header's default era is read. */
function EraWait() {
  return <CardWait shape="page" />;
}

export function MeicArmPage({
  name,
  mode,
  era,
  resolvedEra,
  ready,
  symbol,
  day,
  reasons,
}: {
  name: string;
  mode: TradingMode;
  /** The header's era as picked (null: the default), which the costs read takes. */
  era: string | null;
  /** The era the header resolves to, which the history and attempts read take. */
  resolvedEra: string | null;
  /** False until the header's default era is known: the reads it scopes wait for it. */
  ready: boolean;
  symbol: string | null;
  day: string | null;
  reasons: string[];
}) {
  const scope = { day, symbol, profile: name, era: resolvedEra };
  const href = useMeicHref();
  const standing = useArmStandings("meic", mode).get(name);
  return (
    <div className="pf-layout meic-arm-page">
      <nav className="grp-crumbs" aria-label="Where you are">
        <Link to={href("/meic/arms")}>arms</Link>
        {" / "}
        <b>{name}</b>
      </nav>
      {standing !== undefined && <StandingLine s={standing} />}
      <nav className="ar-jump" aria-label="On this page">
        {MEIC_ARM_JUMPS.map((j) => (
          <a key={j.id} href={`#${j.id}`}>
            {j.label}
          </a>
        ))}
      </nav>
      <MeicArmRecord name={name} mode={mode} />
      <div id="meic-arm-breakdowns" className="pf-layout">
        {ready ? <MeicBreakdowns mode={mode} symbol={symbol} profile={name} era={resolvedEra} /> : <EraWait />}
      </div>
      <div id="meic-arm-greeks" className="pf-layout">
        {ready && <AttributionSection module="meic" mode={mode} arm={name} era={resolvedEra} />}
      </div>
      <div id="meic-arm-today" className="pf-layout">
        {ready && (
          <>
            <Section concept="dir" tag="forest" question="What does its book pay at expiry?">
              <MeicForestCard mode={mode} scope={scope} />
            </Section>
            <Section concept="stand" tag="positions" question="What did it enter on this session?">
              <MeicPositionsTable mode={mode} scope={scope} />
            </Section>
            <AttemptsTab module="meic" mode={mode} date={day} scope={{ arm: name, symbol, era: resolvedEra, ready }} />
          </>
        )}
      </div>
      <div id="meic-arm-ahead">
        <SessionsAheadSection module="meic" arm={name} />
      </div>
      <div id="meic-arm-costs">
        <ModuleCosts module="meic" mode={mode} era={era} arm={name} />
      </div>
      <div id="meic-arm-regime">
        <RegimeCutsTab module="meic" arm={name} />
      </div>
      <div id="meic-arm-analysis">
        <AnalysisSlide module="meic" mode={mode} arm={name} onArmPage />
      </div>
      <div id="meic-arm-history">{ready && <MeicHistoryTable mode={mode} scope={scope} reasons={reasons} />}</div>
    </div>
  );
}

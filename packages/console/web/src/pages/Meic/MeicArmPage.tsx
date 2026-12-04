import { Link } from "react-router-dom";
import { useArmStandings } from "../../components/performance/ArmList";
import { StandingLine } from "../../components/armpage/ModuleArmPage";
import type { TradingMode } from "@console/shared";
import { AnalysisSlide } from "../../components/analysis/AnalysisSlide";
import { AttemptsTab } from "../../components/AttemptsTab";
import { ChangesSection } from "../../components/changes/ChangesSlide";
import { ArmBacktestSection } from "../../components/armpage/ArmBacktest";
import { SessionsAheadSection } from "../../components/armpage/SessionsAhead";
import { ModuleCosts } from "../../components/costs/ModuleCosts";
import { PerformanceSlide } from "../../components/performance/PerformanceSlide";
import { RegimeCutsTab } from "../../components/RegimeCutsTab";
import { Section } from "../../components/Section";
import { MeicForestCard } from "./MeicForestCard";
import { MeicHistoryTable, MeicPositionsTable } from "./MeicTables";
import { MeicBreakdowns } from "./MeicDeepCards";
import { AttributionSection } from "../../components/attribution/AttributionSection";

/**
 * One MEIC arm's page (`/meic/arm/<name>`, framed as the arms tab): the arm's whole record in the
 * order every arm page uses. Against control first (its rows from the changes reader, read per trade
 * over MEIC's current measurement era), then what it did (its performance card and running net with
 * control beside it, its exit reasons and breaks), its breakdowns, where its money came from by Greek (the
 * attribution of MEIC's condors, from the store the nightly job fills), today (its book's payoff at expiry, its positions and
 * its attempts), the sessions ahead (`core.ahead`), its costs, its regime cuts, its analysis and its history. Every
 * section is the tab it comes from with the arm fixed, so a figure here is the tab's figure; the header's
 * mode and era still apply, the arm picker does not.
 */

export const MEIC_ARM_JUMPS = [
  { id: "meic-arm-control", label: "Against control" },
  { id: "meic-arm-backtest", label: "Against its backtest" },
  { id: "meic-arm-record", label: "What it did" },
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

export function MeicArmPage({
  name,
  mode,
  era,
  resolvedEra,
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
  symbol: string | null;
  day: string | null;
  reasons: string[];
}) {
  const scope = { day, symbol, profile: name, era: resolvedEra };
  const standing = useArmStandings("meic", mode).get(name);
  return (
    <div className="pf-layout meic-arm-page">
      <nav className="grp-crumbs" aria-label="Where you are">
        <Link to="/meic/arms">arms</Link>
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
      <div id="meic-arm-control">
        {name === "control" ? (
          <p className="muted">This is the control: every other arm is read against it.</p>
        ) : (
          <ChangesSection module="meic" arm={name} />
        )}
      </div>
      <div id="meic-arm-backtest">
        <ArmBacktestSection module="meic" arm={name} />
      </div>
      <div id="meic-arm-record">
        <PerformanceSlide module="meic" mode={mode} arm={name} />
      </div>
      <div id="meic-arm-breakdowns" className="pf-layout">
        <MeicBreakdowns mode={mode} symbol={symbol} profile={name} era={resolvedEra} />
      </div>
      <div id="meic-arm-greeks" className="pf-layout">
        <AttributionSection module="meic" mode={mode} arm={name} era={resolvedEra} />
      </div>
      <div id="meic-arm-today" className="pf-layout">
        <Section concept="dir" tag="forest" question="What does its book pay at expiry?">
          <MeicForestCard mode={mode} scope={scope} />
        </Section>
        <Section concept="stand" tag="positions" question="What did it enter on this session?">
          <MeicPositionsTable mode={mode} scope={scope} />
        </Section>
        <AttemptsTab module="meic" mode={mode} date={day} scope={{ arm: name, symbol, era: resolvedEra }} />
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
      <div id="meic-arm-history">
        <MeicHistoryTable mode={mode} scope={scope} reasons={reasons} />
      </div>
    </div>
  );
}

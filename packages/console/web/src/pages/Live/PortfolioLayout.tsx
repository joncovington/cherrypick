import type { ManageAccount } from "@console/shared";
import { AddingTradesCard } from "./IncomeCard";
import { ContributionCard, DirectionCard, IncomeParentCard, RoomCard, StressCard, guidanceChips } from "./PortfolioCards";
import { LimitTiles, NameDayCard, ReportsCard, SourceCard, StressLimitCard } from "./LimitCards";
import { LadderCard, RiskMatrixCard } from "./ScenarioCards";
import { Section } from "../../components/Section";
import { useLiveMarks } from "./LiveMarks";
import { liveAccountOf } from "./liveLegs";

/**
 * The portfolio tab's layout (2026-11-06, docs: the "portfolio tab layouts" review): the cards grouped
 * under the questions a manager asks, in that order: am I inside my limits, what if it moves, which way
 * am I leaning, where did the P&L come from, am I paid enough, do I have room, what could I add. A card
 * the evaluation carries nothing for is not drawn. What needs attention is on the cards themselves: each
 * guidance item is a chip at the top right of the card whose figure it judges (`guidanceChips`). Cards in a row share its height
 * and fold to two a row, then one, as the page narrows (container queries on `.pf-layout`). What
 * explains or audits a card opens from it as a lightbox (PortfolioBox.tsx) instead of taking a row.
 */

export function PortfolioLayout({ a }: { a: ManageAccount }) {
  const live = liveAccountOf(useLiveMarks()?.payload ?? null, a.account);
  const p = a.portfolio;
  if (!p) return null;
  return (
    <div className="pf-layout pf-plain pa-layout">
      {p.bands ? (
        <Section tag={null} concept="stand" question="Am I inside my limits?">
          <LimitTiles p={p} limits={a.limits} />
        </Section>
      ) : null}
      <Section tag={null} concept="risk" question="What happens if it moves?">
        <StressLimitCard p={p} />
        <StressCard p={p} />
        <RiskMatrixCard p={p} />
      </Section>
      <Section tag={null} concept="dir" question="Which way am I leaning?">
        <NameDayCard p={p} />
        <ReportsCard p={p} />
        <DirectionCard p={p} live={live} />
        <ContributionCard p={p} figure="bwd" />
      </Section>
      {a.pnlSource ? (
        <Section tag={null} concept="hist" question="Where did the P&L come from?">
          <SourceCard s={a.pnlSource} />
        </Section>
      ) : null}
      <Section tag={null} concept="income" question="Am I being paid enough?">
        <IncomeParentCard p={p} premium={a.premium} live={live} />
        <ContributionCard p={p} figure="theta" />
      </Section>
      <Section tag={null} concept="room" question="Do I have room to act?">
        <RoomCard p={p} limits={a.limits} />
        <LadderCard ladder={p.ladder} warnings={guidanceChips(p, "expiries")} />
      </Section>
      <Section tag={null} concept="add" question="What could I add?">
        <AddingTradesCard c={p.candidates} t={p.timeSpreads} netLiq={p.netLiq} />
      </Section>
    </div>
  );
}

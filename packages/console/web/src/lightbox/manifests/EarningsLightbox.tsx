import { EarningsChanges } from "../../pages/Earnings/EarningsChanges";
import { EarningsArmPage } from "../../pages/Earnings/EarningsArmPage";
import { armWords } from "../../lib/earningsToday";
import { useParams } from "react-router-dom";
import { EarningsHelp } from "../../pages/Earnings/EarningsHelp";
import { useState } from "react";
import { useEarnings } from "../../lib/api";
import { IntegrityStrip } from "../../pages/Earnings/IntegrityStrip";
import { PaperLiveBadge } from "../../components/shell/PaperLiveBadge";
import { usePage } from "../../components/ScopeBar";
import { EarningsHistory } from "../../pages/Earnings/EarningsHistory";
import { EarningsCosts } from "../../pages/Earnings/EarningsCosts";
import { EarningsDecisions } from "../../pages/Earnings/EarningsDecisions";
import { EarningsLoopPill, EarningsToday } from "../../pages/Earnings/EarningsToday";
import { EarningsRecord } from "../../pages/Earnings/EarningsRecord";
import { EarningsScreening } from "../../pages/Earnings/EarningsScreening";
import { EarningsPositions } from "../../pages/Earnings/EarningsPositions";
import { EarningsTradeReport } from "../../pages/Earnings/EarningsTradeReport";
import { ModuleFrame } from "../ModuleFrame";
import { EARNINGS_SLIDES, type EarningsSlideId } from "../navGroups";
import type { SlideDef } from "../types";

const EARNINGS_LABEL = Object.fromEntries(EARNINGS_SLIDES.map((s) => [s.id, s.label])) as Record<EarningsSlideId, string>;

function EraScope({ era, onChange }: { era: string | null; onChange: (v: string | null) => void }) {
  return (
    <select
      className={`chip review-session-select ${era === null ? "" : "scope-select-off-default"}`}
      value={era ?? ""}
      onChange={(e) => onChange(e.target.value === "" ? null : e.target.value)}
      aria-label="era"
      title="The advisor era began 2026-08-21, when every hand-designed variant retired and management params came under advisor experiments. Earlier trades ran under different rules — pooling them reads as one experiment when it is really two."
    >
      <option value="">this era (default)</option>
      <option value="ALL">all history</option>
    </select>
  );
}

/**
 * earnings on the module frame (2026-09-25): a left rail of pages, and nothing on the surface opens
 * an overlay. The tab names and the reasons for them are declared in `navGroups.ts` (`screening` holds
 * the forward scan and the funnel; the strategy verdict opens `performance` and each arm's page).
 */
export function EarningsLightbox({ slide }: { slide: string }) {
  // `/<module>/arm/<name>`: the arm's own page.
  const armPage = useParams()["name"] ?? null;
  const [era, setEra] = useState<string | null>(null);
  const reviewsPage = usePage();
  const { data, dataUpdatedAt } = useEarnings(reviewsPage.page, era);
  const attention = (data?.integrity.measurementBreaks.length ?? 0) > 0 || (data?.integrity.schemaDrift.length ?? 0) > 0;

  const slides: Array<SlideDef & { id: EarningsSlideId }> = [
    {
      id: "summary",
      label: EARNINGS_LABEL.summary,
      ownControls: true,
      render: () => (
        <EarningsToday
          era={era}
          pickers={<EraScope era={era} onChange={setEra} />}
          integrity={<IntegrityStrip data={data} updatedAt={dataUpdatedAt} />}
          integrityAttention={attention}
        />
      ),
    },
    {
      id: "decisions",
      label: EARNINGS_LABEL.decisions,
      ownControls: true,
      render: () => (
        <EarningsDecisions
          era={era}
          pickers={<EraScope era={era} onChange={setEra} />}
          integrity={<IntegrityStrip data={data} updatedAt={dataUpdatedAt} />}
          integrityAttention={attention}
        />
      ),
    },
    {
      id: "screening",
      label: EARNINGS_LABEL.screening,
      ownControls: true,
      render: () => (
        <EarningsScreening
          era={era}
          pickers={<EraScope era={era} onChange={setEra} />}
          integrity={<IntegrityStrip data={data} updatedAt={dataUpdatedAt} />}
          integrityAttention={attention}
        />
      ),
    },
    {
      id: "performance",
      label: EARNINGS_LABEL.performance,
      ownControls: true,
      render: () =>
        armPage !== null ? (
          <EarningsArmPage
            key={armPage}
            name={armPage}
            era={era}
            pickers={<EraScope era={era} onChange={setEra} />}
            integrity={<IntegrityStrip data={data} updatedAt={dataUpdatedAt} />}
            integrityAttention={attention}
          />
        ) : (
          <EarningsRecord
            era={era}
            pickers={<EraScope era={era} onChange={setEra} />}
            integrity={<IntegrityStrip data={data} updatedAt={dataUpdatedAt} />}
            integrityAttention={attention}
          />
        ),
    },
    {
      id: "costs",
      label: EARNINGS_LABEL.costs,
      ownControls: true,
      render: () => (
        <EarningsCosts
          era={era}
          pickers={<EraScope era={era} onChange={setEra} />}
          integrity={<IntegrityStrip data={data} updatedAt={dataUpdatedAt} />}
          integrityAttention={attention}
        />
      ),
    },
    {
      id: "report",
      label: EARNINGS_LABEL.report,
      ownControls: true,
      render: () => (
        <EarningsTradeReport integrity={<IntegrityStrip data={data} updatedAt={dataUpdatedAt} />} integrityAttention={attention} />
      ),
    },
    { id: "changes", label: EARNINGS_LABEL.changes, ownControls: true, render: () => <EarningsChanges /> },
    { id: "guide", label: EARNINGS_LABEL.guide, ownControls: true, render: () => <EarningsHelp /> },
    {
      id: "positions",
      label: EARNINGS_LABEL.positions,
      ownControls: true,
      render: () => (
        <EarningsPositions integrity={<IntegrityStrip data={data} updatedAt={dataUpdatedAt} />} integrityAttention={attention} />
      ),
    },
    {
      id: "history",
      label: EARNINGS_LABEL.history,
      ownControls: true,
      render: () => (
        <EarningsHistory
          era={era}
          pickers={<EraScope era={era} onChange={setEra} />}
          integrity={<IntegrityStrip data={data} updatedAt={dataUpdatedAt} />}
          integrityAttention={attention}
        />
      ),
    },
  ];

  return (
    <ModuleFrame
      module="earnings"
      slide={slide}
      slides={slides}
      leaf={armPage === null ? undefined : { name: armWords(armPage), back: "/earnings/performance" }}
      // The page shows the paper record: the live path sends no order yet, so there is no mode toggle.
      badge={<PaperLiveBadge mode="paper" />}
      session={null}
      headerControls={<EraScope era={era} onChange={setEra} />}
      integrity={<IntegrityStrip data={data} updatedAt={dataUpdatedAt} />}
      integrityAttention={attention}
      loopPill={
        armPage !== null || ["summary", "history", "changes", "positions", "screening", "decisions", "costs"].includes(slide) ? (
          <EarningsLoopPill />
        ) : undefined
      }
    />
  );
}

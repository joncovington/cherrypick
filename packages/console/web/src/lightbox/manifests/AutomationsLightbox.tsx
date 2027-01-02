import { useParams, useSearchParams } from "react-router-dom";
import { ChangesSlide } from "../../components/changes/ChangesSlide";
import { useAutomations, useAutomationsPerformance } from "../../lib/api";
import { PaperLiveBadge } from "../../components/shell/PaperLiveBadge";
import { LoopPill } from "../../components/ScopeBar";
import {
  AutomationsCosts,
  AutomationsDecisions,
  AutomationsHelp,
  AutomationsHistory,
  AutomationsPerformancePage,
  AutomationsPositions,
  AutomationsToday,
} from "../../pages/Automations/AutomationsPages";
import { AutomationsTodayHead } from "../../pages/Automations/AutomationsDay";
import { AutomationsHistoryHead } from "../../pages/Automations/AutomationsClosed";
import { AutomationsDecisionsHead } from "../../pages/Automations/AutomationsDecided";
import { AutomationsPositionsHead } from "../../pages/Automations/AutomationsOpen";
import { AutomationsGroupsHead, AutomationsGroupsPage, groupLeaf } from "../../pages/Automations/AutomationsGroups";
import { AutomationsEntriesPage } from "../../pages/Automations/AutomationEntries";
import { AutomationsVsBacktestPage } from "../../pages/Automations/AutomationsVsBacktest";
import { AutomationsBuilderHead, BuilderPage } from "../../pages/Builder/BuilderPage";
import { ModuleFrame } from "../ModuleFrame";
import { AUTOMATIONS_SLIDES, type AutomationsSlideId } from "../navGroups";
import type { SlideDef } from "../types";

const LABEL = Object.fromEntries(AUTOMATIONS_SLIDES.map((s) => [s.id, s.label])) as Record<AutomationsSlideId, string>;

/**
 * automations (item 75's arms, paper), on the module frame. One ledger read (`/api/automations`) feeds the
 * session, the register and the open structures; the closed trades and each arm's net and drawdown have
 * their own reads. The loop acts in each arm's entry window and marks open structures through the day,
 * so an idle loop pill outside a session is the design.
 */
export function AutomationsLightbox({ slide }: { slide: string }) {
  const { data, isLoading } = useAutomations();
  const perf = useAutomationsPerformance();
  // An automation's own page sits under the groups tab, with the address of its own.
  const { name } = useParams();
  const [params] = useSearchParams();
  const iteration = data?.lastIteration ?? null;
  const loopState = iteration === null ? "no-data" : iteration.ageSeconds < 900 ? "live" : "idle";

  const slides: Array<SlideDef & { id: AutomationsSlideId }> = [
    {
      id: "summary",
      label: LABEL.summary,
      head: () => <AutomationsTodayHead />,
      render: () => <AutomationsToday data={data} loading={isLoading} />,
    },
    { id: "builder", label: LABEL.builder, head: () => <AutomationsBuilderHead />, render: () => <BuilderPage /> },
    {
      id: "groups",
      label: LABEL.groups,
      head: name === undefined ? () => <AutomationsGroupsHead /> : undefined,
      render: () => <AutomationsGroupsPage />,
    },
    {
      id: "positions",
      label: LABEL.positions,
      head: () => <AutomationsPositionsHead />,
      render: () => <AutomationsPositions data={data} />,
    },
    {
      id: "history",
      label: LABEL.history,
      head: () => <AutomationsHistoryHead />,
      render: () => <AutomationsHistory data={data} />,
    },
    {
      id: "decisions",
      label: LABEL.decisions,
      head: () => <AutomationsDecisionsHead />,
      render: () => <AutomationsDecisions data={data} />,
    },
    { id: "entries", label: LABEL.entries, render: () => <AutomationsEntriesPage /> },
    { id: "backtest", label: LABEL.backtest, render: () => <AutomationsVsBacktestPage /> },
    { id: "performance", label: LABEL.performance, render: () => <AutomationsPerformancePage perf={perf.data} /> },
    { id: "costs", label: LABEL.costs, render: () => <AutomationsCosts perf={perf.data} /> },
    { id: "changes", label: LABEL.changes, render: () => <ChangesSlide module="automations" /> },
    { id: "guide", label: LABEL.guide, render: () => <AutomationsHelp /> },
  ];

  return (
    <ModuleFrame
      module="automations"
      slide={slide}
      slides={slides}
      leaf={slide === "groups" && name === undefined ? groupLeaf(params) : undefined}
      badge={<PaperLiveBadge mode="paper" />}
      loopPill={
        <LoopPill
          state={data === undefined ? undefined : loopState}
          ageSeconds={iteration?.ageSeconds ?? null}
          detail={iteration === null ? "no loop iterations recorded" : `${iteration.phase} · ${iteration.status}`}
        />
      }
      session={data?.session ?? null}
      integrityAttention={(data?.measurementBreaks.length ?? 0) > 0}
    />
  );
}

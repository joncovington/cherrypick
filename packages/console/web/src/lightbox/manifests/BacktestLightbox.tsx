import { BacktestDataTab } from "../../pages/Backtest/DataCards";
import { BacktestRunsTab } from "../../pages/Backtest/RunsCards";
import { BacktestQueueTab } from "../../pages/Backtest/QueueTab";
import { BacktestSourcesTab } from "../../pages/Backtest/SourcesTab";
import { BacktestStudiesTab } from "../../pages/Backtest/StudiesTab";
import { BacktestLibraryTab } from "../../pages/Backtest/LibraryTab";
import { ModuleFrame } from "../ModuleFrame";
import type { SlideDef } from "../types";

/**
 * Backtest (2026-10-17): the research register, the queue, the source registry and `packages/backtest`'s
 * replays, read through `/api/backtest/*` and `/api/sources`. Always shown; `runs` and `data` show only
 * the vendor's data, so they fail closed on `backtest_results` (`visibility.ts`), and the server
 * refuses those reads on its own. This manifest holds the page list and nothing else.
 */
export const slides: SlideDef[] = [
  // What we tested and what we found (2026-10-29), first from 2026-11-03: one card per study, its
  // run's figures and its queue rows in the lightbox it opens.
  { id: "studies", label: "studies", render: () => <BacktestStudiesTab /> },
  // Every candidate the scout admitted and the library screened (#1733): its settings, their design
  // read, rank and random-entry answer, Declare and Save as automation. Licensed results withheld by the
  // server while licensed results are.
  { id: "library", label: "library", render: () => <BacktestLibraryTab /> },
  // What the queue is doing now (2026-10-24): running, queued, recent failures, runs by hand.
  { id: "queue", label: "queue", render: () => <BacktestQueueTab /> },
  // Every data store we hold and what it covers (#1194): always shown, the vendor's rows only while
  // their results may be.
  { id: "sources", label: "sources", render: () => <BacktestSourcesTab /> },
  { id: "runs", label: "runs", render: () => <BacktestRunsTab /> },
  // The licence clock and the vendor's stores; slices moved to Compare.
  { id: "data", label: "data", render: () => <BacktestDataTab /> },
];

export function BacktestLightbox({ slide }: { slide: string }) {
  return <ModuleFrame module="backtest" slide={slide} slides={slides} session={null} />;
}

import { ComparePage } from "../../pages/Compare/ComparePage";
import { ScorecardTab } from "../../pages/Compare/ScorecardTab";
import { CalendarTab } from "../../pages/Compare/CalendarTab";
import { PortfolioTab } from "../../pages/Compare/PortfolioTab";
import { SlicesTab } from "../../pages/Compare/SlicesTab";
import { StudiesTab } from "../../pages/Compare/StudiesTab";
import { SignalsTab } from "../../pages/Compare/SignalsTab";
import { SettingsTab } from "../../pages/Compare/SettingsTab";
import { ModuleFrame } from "../ModuleFrame";
import { ModeToggle } from "../../components/ModeToggle";
import { useMode } from "../../lib/useMode";
import { StudiesPrintButton } from "../../pages/Compare/StudiesPrint";
import type { SlideDef } from "../types";

/**
 * Compare (2026-10-12): every arm in the suite beside its control, one section per module, from
 * `core.compare`. One tab; the scope, sort and open arm ride in the query string, which the frame
 * carries across.
 */
export const slides: SlideDef[] = [
  // #1359 step 18: every arm and automation in one table, and why each needs a look (the orchestrator's scorecard).
  { id: "scorecard", label: "scorecard", render: () => <ScorecardTab /> },
  { id: "arms", label: "arms", render: () => <ComparePage /> },
  { id: "calendar", label: "calendar", render: () => <CalendarTab /> },
  { id: "portfolio", label: "portfolio", render: () => <PortfolioTab /> },
  // B5: an arm's in-sample slice report (`technicals slices`); never a gate. Fails closed on backtest.
  { id: "slices", label: "slices", render: () => <SlicesTab /> },
  // Research studies side by side, window by window (orchestrator study-compare). Fails closed on backtest.
  { id: "studies", label: "studies", render: () => <StudiesTab /> },
  // #1179: a signal studied on the underlying alone (packages/backtest signalstudy.py). Open to every
  // reader; a licensed result is withheld on the server unless the backtest feature is on.
  { id: "signals", label: "signals", render: () => <SignalsTab /> },
  // #1733, #1798: any runs' settings side by side, differences only (library settings, explore runs, arms, automations).
  { id: "settings", label: "settings", render: () => <SettingsTab /> },
];

/** Each tab's bridge, for the header chip; the arms tab reads core.analysis alone in live. */
const SOURCE: Record<string, string> = {
  scorecard: "orchestrator scorecard",
  arms: "core.compare · core.analysis",
  calendar: "core.metrics",
  portfolio: "core.portfolio",
  studies: "orchestrator study-compare",
  signals: "backtest signalstudy",
  settings: "automations words, module arms",
};

/** The header's controls: the source chip, the mode toggle where a tab reads live ledgers, and the
 *  studies tab's Print button. */
export function CompareHeaderControls({
  slide,
  mode,
  setMode,
}: {
  slide: string;
  mode: ReturnType<typeof useMode>[0];
  setMode: ReturnType<typeof useMode>[1];
}) {
  // Arms, calendar and portfolio read paper or live ledgers (meic, flies, earnings and bwb keep a
  // live one). The arms tab's paired comparison is paper only; in live it shows each live arm's risk.
  const moded = slide === "arms" || slide === "calendar" || slide === "portfolio";
  return (
    <>
      <span
        className="chip"
        title="arms: python -m cherrypick.core.compare (core.ledgers rows, core.stats figures), its risk columns python -m cherrypick.core.analysis"
      >
        {`source: ${slide === "arms" && mode === "live" ? "core.analysis" : (SOURCE[slide] ?? "core.compare")}`}
      </span>
      {moded && <ModeToggle mode={mode} onChange={setMode} />}
      {slide === "studies" && <StudiesPrintButton />}
    </>
  );
}

export function CompareLightbox({ slide }: { slide: string }) {
  const [mode, setMode] = useMode();
  return (
    <ModuleFrame
      module="compare"
      slide={slide}
      slides={slides}
      session={null}
      headerControls={<CompareHeaderControls slide={slide} mode={mode} setMode={setMode} />}
    />
  );
}

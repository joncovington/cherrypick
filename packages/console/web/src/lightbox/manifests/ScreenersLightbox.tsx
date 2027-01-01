import { EarningsCalendarTab } from "../../pages/Screeners/EarningsCalendarTab";
import { CreditHead, CreditSpreadTab } from "../../pages/Screeners/CreditSpreadTab";
import { NeedsDolt } from "../../pages/Screeners/NeedsDolt";
import { IncomeHead, IncomeListsTab } from "../../pages/Screeners/OwnListTab";
import { SignalBoardTab } from "../../pages/Screeners/SignalBoardTab";
import { SkateTab } from "../../pages/Screeners/SkateTab";
import { TimeHead, TimeSpreadsTab } from "../../pages/Screeners/TimeSpreadsTab";
import { DebitHead, DebitSpreadTab } from "../../pages/Screeners/DebitSpreadTab";
import { JadeHead, JadeLizardTab } from "../../pages/Screeners/JadeLizardTab";
import { ValuationHead, ValuationTab } from "../../pages/Screeners/ValuationTab";
import { ModuleFrame } from "../ModuleFrame";
import type { SlideDef } from "../types";

/**
 * Our income lists (short puts and covered calls 2026-10-19, credit spreads 2026-10-24): one tab per list; the earnings calendar (2026-10-17); the signal board (2026-10-17); and
 * the skate screen (2026-10-19). This manifest holds the page list and nothing else.
 */
export const slides: SlideDef[] = [
  // Our own lists only: the vendor's subscription ended 2026-10-24, and its saved days are no longer shown.
  // One tab since 2026-10-30, with a put/call switch; `short-puts` and `covered-calls` land on it.
  { id: "income", label: "puts & calls", render: () => <IncomeListsTab />, head: () => <IncomeHead /> },
  // The setups are read from the history store, which Dolt fills.
  {
    id: "credit-spreads",
    label: "credit spreads",
    render: () => (
      <NeedsDolt slide="credit-spreads" label="credit spreads">
        <CreditSpreadTab />
      </NeedsDolt>
    ),
    head: () => <CreditHead />,
  },
  // The time-spread scanner (2026-11-06): broker reads only, no Dolt. No tested edge.
  { id: "time-spreads", label: "time spreads", render: () => <TimeSpreadsTab />, head: () => <TimeHead /> },
  { id: "jade-lizards", label: "jade lizards", render: () => <JadeLizardTab />, head: () => <JadeHead /> },
  // The credit spreads' setups, so the history store too.
  {
    id: "debit-spreads",
    label: "debit spreads",
    render: () => (
      <NeedsDolt slide="debit-spreads" label="debit spreads">
        <DebitSpreadTab />
      </NeedsDolt>
    ),
    head: () => <DebitHead />,
  },
  // The fair-value file (2026-10-27) is built from Dolt's annual statements in the history store.
  {
    id: "valuation",
    label: "fair value",
    render: () => (
      <NeedsDolt slide="valuation" label="fair value">
        <ValuationTab />
      </NeedsDolt>
    ),
    head: () => <ValuationHead />,
  },
  {
    id: "earnings",
    label: "earnings",
    render: () => (
      <NeedsDolt slide="earnings" label="earnings">
        <EarningsCalendarTab />
      </NeedsDolt>
    ),
  },
  {
    id: "board",
    label: "signal board",
    render: () => (
      <NeedsDolt slide="board" label="signal board">
        <SignalBoardTab />
      </NeedsDolt>
    ),
  },
  {
    id: "skate",
    label: "skate",
    render: () => (
      <NeedsDolt slide="skate" label="skate">
        <SkateTab />
      </NeedsDolt>
    ),
  },
];

export function ScreenersLightbox({ slide }: { slide: string }) {
  return <ModuleFrame module="screeners" slide={slide} slides={slides} session={null} />;
}

import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { LibraryResult, LibraryRow } from "@console/shared";
import { Actions } from "../src/pages/Backtest/LibraryTab";

const html = (el: React.ReactElement) =>
  renderToString(<QueryClientProvider client={new QueryClient()}>{el}</QueryClientProvider>).replace(/<!--\s*-->/g, "");

const ROW: LibraryRow = {
  id: "base",
  words: "as published",
  trades: 40,
  sessions: 120,
  net: 900,
  net_stressed: 400,
  passes: true,
  rank: { read: "ranked", sharpe: 1.2, dsr: 0.6 },
  placebo: null,
  automation: null,
  why_not: "this point is declared already",
};

const RESULT: LibraryResult = {
  name: "library-2612011200-c1",
  symbol: "SPY",
  licensed: false,
  generated_at: null,
  candidate: { id: "c1", name: "spy-puts", title: "Puts", mechanism: "puts are dear", sources: [] },
  signal: false,
  automations_refused: null,
  rows: [ROW],
  declared: ["base"],
};

describe("a declared library point (#1772)", () => {
  it("is named by its register item", () => {
    const out = html(<Actions result={{ ...RESULT, items: { base: 134 } }} row={ROW} />);
    expect(out).toContain("declared · item 134");
    expect(out).not.toContain("Declare again");
  });

  it("offers Declare again while its row is in its result and not in the register", () => {
    expect(html(<Actions result={{ ...RESULT, items: {} }} row={ROW} />)).toContain("Declare again");
    // A read with no item numbers at all says nothing it does not know.
    expect(html(<Actions result={RESULT} row={ROW} />)).not.toContain("Declare again");
  });
});

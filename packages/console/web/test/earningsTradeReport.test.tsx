import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import type { TradeReport, TradeReportPayload } from "@console/shared";
import { TradeReportView } from "../src/pages/Meic/MeicTradeReport";
import fixture from "./fixtures/earnings-trade-report.json";

/** The earnings report tab over a made-up document (`trade_report-paper.json` shape): one scope per arm,
 *  chips named through `earningsArmName`, a set-apart arm's group as a chip, and the shared view. */
const doc = fixture as unknown as { scopes: TradeReport[] };
const text = (node: React.ReactElement) => renderToString(node).replace(/<!--\s*-->/g, "");
const byName = (name: string) => doc.scopes.find((s) => s.scope.name === name) as TradeReport;

const asked: Array<string | null> = [];
vi.mock("../src/lib/api", () => ({
  useEarningsTradeReport: (arm: string | null) => {
    asked.push(arm);
    const report = byName(arm ?? "strat_test:iron_condor");
    const payload: TradeReportPayload = {
      mode: "paper",
      as_of: "2026-12-18",
      scopes: doc.scopes.map((s) => ({ name: s.scope.name, arm: s.scope.arm ?? null, symbol: null, trades: s.footnote.trades })),
      report,
      reason: null,
    };
    return { data: payload, isLoading: false, error: null };
  },
}));

const { EarningsTradeReport, armChipName } = await import("../src/pages/Earnings/EarningsTradeReport");

describe("earnings report tab", () => {
  it("names every arm as a chip with its trade count, and marks the set-apart arm", () => {
    const html = text(<EarningsTradeReport />);
    expect(html).toContain("iron_condor · 60");
    expect(html).toContain("filtered · iron_condor · 6");
    expect(html).toContain(">filtered<");
    expect(asked[0]).toBeNull();
  });

  it("names a twin by what it is and the control it copies", () => {
    expect(armChipName("strat_test:iron_fly")).toBe("iron_fly");
    expect(armChipName("filtered:iron_condor")).toBe("filtered · iron_condor");
    expect(armChipName("exit:protect-breakeven:iron_condor")).toBe("protect-breakeven · iron_condor");
  });

  it("draws a full arm's bands and a thin arm's withholding", () => {
    expect(text(<TradeReportView report={byName("strat_test:iron_condor")} />)).toContain("Move dispersion");
    expect(text(<TradeReportView report={byName("strat_test:iron_fly")} />)).toContain("20 of 50 trades");
  });

  it("reads a debit arm's credit floor as n/r", () => {
    const html = text(<TradeReportView report={byName("strat_test:expected_move_butterfly")} />);
    expect(html).toContain("n/r");
    expect(html).toContain("opens for a debit");
  });
});

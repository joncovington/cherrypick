import type { ExitPlan } from "@console/shared";

/** A put spread sold at 1.56: half the credit, a loss of the credit, or 21 days left. */
export const exitPlan = (over: Partial<ExitPlan> = {}): ExitPlan => ({
  kind: "credit",
  shape: "put credit spread",
  riskCap: 0.035,
  takeProfit: { price: 0.78, side: "buy", dollars: 75.44, rule: "credit.take_profit", evidence: "tested", share: 0.5, capped: false },
  stop: { price: 3.12, side: "buy", dollars: -158.56, rule: "credit.stop", evidence: "practice", basis: "credit", share: 1 },
  timeExit: { date: "2027-01-29", days: 8, rule: "credit.time_exit", count: 21, fallsOn: null, evidence: "practice" },
  earnings: null,
  ...over,
});

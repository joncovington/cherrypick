import fs from "node:fs";
import path from "node:path";

/** One plan as `manage exit-plans` writes it; `price` tells two plans apart. */
export const PLAN = (price = 0.78) => ({
  kind: "credit",
  shape: "put credit spread",
  price: 1.56,
  risk_cap: 0.035,
  fee_open: 2.28,
  fee_close: 0.28,
  take_profit: { price, side: "buy", dollars: 75.44, rule: "credit.take_profit", evidence: "tested", share: 0.5, capped: false },
  stop: { price: 3.12, side: "buy", dollars: -158.56, rule: "credit.stop", evidence: "practice", basis: "credit", share: 1 },
  time_exit: { date: "2027-02-22", days: 32, rule: "days_held", count: 30, falls_on: "2027-02-20", evidence: "ours" },
  earnings: null,
});

/** A day's plans, and an evaluation whose designated account is its second. */
export function writePlans(manage: string, session: string, builtAt: string, plans: Record<string, unknown>): void {
  fs.mkdirSync(manage, { recursive: true });
  const write = (name: string, doc: unknown) => fs.writeFileSync(path.join(manage, `${name}-${session}.json`), JSON.stringify(doc));
  write("exit-plans", { session, lists_built_at: builtAt, plans });
  write("eval", {
    accounts: [
      { account: "****9999", net_liq: 5000, portfolio: {} },
      { account: "****1234", net_liq: 13850, designated: true, portfolio: {} },
    ],
  });
}

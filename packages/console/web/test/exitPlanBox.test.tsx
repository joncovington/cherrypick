import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import type { ExitPlan } from "@console/shared";
import { ABOUT, ExitPlanBox, exitNote, type ExitPlanProps } from "../src/pages/Screeners/ExitPlanBox";
import { exitPlan } from "./fixtures/exitPlan";

/** The box says manage's plan in words. Every price, dollar and day is the plan's own. */

const html = (over: Partial<ExitPlanProps> = {}) =>
  renderToString(
    <ExitPlanBox plan={exitPlan()} account={{ name: "****1234", netLiq: 13850 }} atRisk={346.28} expiry="2027-02-19" {...over} />,
  ).replace(/<!-- -->/g, "");
const text = (over: Partial<ExitPlanProps> = {}) =>
  html(over)
    .replace(/<svg.*?<\/svg>/gs, "")
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ");
const gain = exitPlan().takeProfit!;
const stop = exitPlan().stop!;
const out = exitPlan().timeExit!;

describe("the exit plan box", () => {
  it("says each exit as a price, its dollars after fees and the rule behind it", () => {
    const t = text();
    expect(t).toContain("Take the gain buy back at 0.78 +$75.44 half the credit");
    expect(t).toMatch(/Cut the loss buy back at 3\.12 [−-]\$158\.56 loses the credit once/);
    expect(t).toContain("Out by Fri, Jan 29 21 days left, 8 days after you open it");
  });

  it("names a debit's shares, a cap on the gain and a stop set by the most it can lose", () => {
    const debit = exitPlan({
      kind: "debit",
      takeProfit: { ...gain, side: "sell", share: 0.75 },
      stop: { ...stop, side: "sell", basis: "debit", share: 0.5 },
    });
    expect(text({ plan: debit })).toMatch(/sell at 0\.78 \+\$75\.44 three quarters of the debit .* half the debit/);
    expect(text({ plan: exitPlan({ takeProfit: { ...gain, share: 0.5, capped: true } }) })).toContain("half of the most it can make");
    expect(text({ plan: exitPlan({ stop: { ...stop, basis: "max_loss", share: 0.5 } }) })).toContain("half of the most it can lose");
    expect(text({ plan: exitPlan({ takeProfit: { ...gain, share: 0.4 } }) })).toContain("40% of the credit");
    expect(text({ plan: exitPlan({ stop: { ...stop, share: 2 } }) })).toContain("loses 2 times the credit");
  });

  it("says why the last day is the day it is", () => {
    const by = (over: Partial<typeof out>, more: Partial<ExitPlanProps> = {}) =>
      text({ plan: exitPlan({ timeExit: { ...out, ...over } }), ...more });
    expect(by({ date: "2027-02-22", rule: "days_held", count: 30, fallsOn: "2027-02-20" })).toContain(
      "Mon, Feb 22 30 days held falls on a Saturday",
    );
    expect(by({ date: "2027-02-16", rule: "credit.time_exit", fallsOn: "2027-02-15" })).toContain("21 days left falls on a market holiday");
    expect(by({ rule: "days_held", count: 30 })).toContain("Jan 29 30 days held");
    expect(by({ rule: "expiry", count: 3 }, { expires: "the short call expires" })).toContain("before the short call expires");
    expect(text({ plan: exitPlan({ timeExit: null }) })).toContain("Out by Fri, Feb 19 the day it expires");
  });

  it("sets the most it can lose against the rule's own share of the account", () => {
    expect(html()).toMatch(/chip-ok"[^>]*title="Most it can lose, against the 3\.5% limit for one trade in \*\*\*\*1234\."/);
    expect(text()).toContain("risks 2.5% of account");
    expect(html({ atRisk: 500 })).toMatch(/chip-warn"[^>]*>risks 3\.6% of account/);
    expect(text({ account: null })).not.toContain("of account");
  });

  it("warns where a gap can lose more than the stop, and where a report comes first", () => {
    expect(text({ atRisk: null })).toContain("can lose more");
    expect(text({ plan: exitPlan({ earnings: "2027-01-27" }) })).toContain("earnings Jan 27");
    expect(text()).not.toMatch(/can lose more|earnings/);
  });

  it("gives a covered call no stop and no risk chip", () => {
    const t = text({ plan: exitPlan({ stop: null }), atRisk: null });
    expect(t).toContain("Cut the loss none the shares carry the loss");
    expect(t).not.toMatch(/can lose more|of account/);
  });

  it("drops the stop for a put whose seller would own the shares", () => {
    const t = text({ atRisk: null, own: { price: 43.99, cash: 4500 } });
    expect(t).toContain("needs $4,500 cash");
    expect(t).toContain("Cut the loss none you would own 100 at 43.99 Decide by Fri, Jan 29 keep it or close it");
    expect(t).not.toMatch(/3\.12|can lose more/);
  });

  it("gives each line its rule's evidence grade", () => {
    const h = html();
    expect(h).toMatch(/Evidence: tested, a published test[^"]*">Take the gain/);
    expect(h).toMatch(/Evidence: practice, practitioner doctrine[^"]*">Cut the loss/);
    expect(h).toMatch(/Evidence: practice, practitioner doctrine[^"]*">Out by/);
  });

  it("says the exits limit a loss and earn nothing more, and never advises the trade", () => {
    const about = ABOUT.flat().join(" ");
    expect(about).toContain("They limit a loss. No test shows they earn more.");
    for (const t of [about, text(), text({ plan: null }), text({ atRisk: null, own: { price: 43.99, cash: 4500 } })])
      expect(t).not.toMatch(/recommend|should|best|suggest/i);
    expect(html()).toContain('aria-label="About the exit plan"');
  });

  it("works nothing out for a trade with no plan", () => {
    for (const plan of [null, undefined, exitPlan({ takeProfit: null })]) {
      const t = text({ plan });
      expect(t).toContain("No plan saved for this trade");
      expect(t).not.toMatch(/\$|Take the gain|of account/);
    }
  });
});

describe("the note beside the order", () => {
  it("repeats the plan's prices and day", () => {
    expect(exitNote(exitPlan())).toBe("exit at 0.78 or 3.12, out by Jan 29");
    expect(exitNote(exitPlan(), true)).toBe("exit at 0.78, decide by Jan 29");
    expect(exitNote(exitPlan({ stop: null, timeExit: null }))).toBe("exit at 0.78");
    expect(exitNote(null)).toBeNull();
  });
});

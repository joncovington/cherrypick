import { describe, expect, it } from "vitest";
import fs from "node:fs";
import path from "node:path";
import type { ReactElement } from "react";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { EarningsCosts as Costs, EarningsCostScope } from "@console/shared";
import { fmtUsd } from "../src/components/summary/kit";
import { byNet, byPremium, carryWords, dollars, monthWords, premiumWords, shareRows, stepsOf } from "../src/lib/earningsCosts";
import {
  CarryCard,
  EarningsCosts,
  GroupsCard,
  PremiumCard,
  TimeCard,
  TookCard,
  WaysCard,
  nameOf,
} from "../src/pages/Earnings/EarningsCosts";

/** Earnings' costs tab on the made-up states `pnpm state-preview` draws. */
const state = (name: string) =>
  (
    JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "tools", "states", `earnings-costs-${name}.json`), "utf-8")) as {
      api: Record<string, unknown>;
    }
  ).api["/api/earnings/costs"] as Costs;
const era = state("era");
const every = state("all");
const of = (strategy: string | null, x = era) => x.scopes.find((s) => s.strategy === strategy)!;
const ALL = of(null);
const FLY = of("expected_move_butterfly");
const nothing = () => {};

const html = (el: ReactElement, client = new QueryClient(), at = "/earnings/costs") =>
  renderToString(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[at]}>{el}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
const text = (s: string) =>
  s
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ");
const took = (s: EarningsCostScope, x = era) => html(<TookCard x={x} s={s} onPick={nothing} />);

describe("the made-up states", () => {
  it("add up on every line", () => {
    for (const x of [era, every])
      for (const s of [...x.scopes, ...x.scopes.flatMap((v) => v.months), ...x.apart]) {
        const m = s.sum;
        expect(m.gross - (m.fees ?? 0) - m.notSplit - (m.settlement ?? 0) - (m.slippage ?? 0)).toBeCloseTo(m.net, 2);
      }
  });
});

describe("what costs took", () => {
  it("starts each cost where the last one ended, down to the net", () => {
    for (const s of [ALL.sum, FLY.sum, every.scopes[0]!.sum]) {
      const steps = stepsOf(s);
      const costs = steps.slice(1, -1);
      expect(costs[0]!.to).toBe(s.gross);
      costs.slice(1).forEach((c, i) => expect(c.to).toBeCloseTo(costs[i]!.from, 6));
      expect(costs.at(-1)!.from).toBeCloseTo(s.net, 2);
    }
    expect(stepsOf(ALL.sum).map((t) => t.name)).toEqual(["Gross", "Fees", "Settlement fees", "Slippage", "Net"]);
    expect(stepsOf(every.scopes[0]!.sum).map((t) => t.name)).toContain("Fees and slippage, not split");
    expect(stepsOf(FLY.sum).at(-1)!.cls).toBe("is-loss");
  });

  it("names the biggest cost, and only where all of them were recorded apart", () => {
    expect(shareRows(ALL)[0]).toEqual(["Slippage, the biggest", "60.0%"]);
    expect(shareRows(ALL).at(-1)).toEqual(["All costs", "75.1%", true]);
    const names = shareRows(every.scopes[0]!).map(([n]) => n);
    expect(names).toEqual(["Slippage, where recorded", "Fees, where split", "Not split", "Settlement fees", "All costs"]);
  });

  it("gives no share of a loss", () => {
    const cal = of("atm_calendar");
    const s = text(took(cal));
    expect(shareRows(cal)).toEqual([]);
    expect(s).toContain(`${dollars(cal.sum.cost)} in costs, on top of a loss before them`);
    expect(s).not.toContain("Each cost, of the gross");
    expect(text(took({ ...cal, sum: { ...cal.sum, gross: 0 } }))).toContain("with no gain to take them from");
  });

  it("warns of what a figure leaves out, only where it does", () => {
    expect(text(took(ALL))).toContain("older exits: spread in the price");
    expect(text(took(ALL))).not.toContain("no slippage record");
    const old = text(took(every.scopes[0]!, every));
    expect(old).toContain("31 trades: no slippage record");
    expect(old).toContain("Net at twice the slippage n/r");
    const later = { ...ALL, ways: { ...ALL.ways, older: { trades: 0, in: 0, out: 0, both: 0 } } };
    expect(text(took(later))).not.toContain("older exits");
    expect(text(took(ALL, { ...era, apart: [] }))).not.toContain("set-apart trades left out");
  });

  it("opens the closed trades of the strategy picked", () => {
    expect(took(ALL)).toContain('href="/earnings/history"');
    expect(took(FLY)).toContain('href="/earnings/history?strategy=expected_move_butterfly"');
    expect(took(FLY).match(/aria-pressed="true"/g)).toHaveLength(1);
  });
});

describe("the strategies compared", () => {
  it("puts the dearest against its premium first, and one with none recorded last", () => {
    const rows = byPremium(era.scopes);
    expect(rows).toHaveLength(era.scopes.length - 1);
    expect(rows.map((s) => s.sum.ofPremium)).toEqual([...rows.map((s) => s.sum.ofPremium!)].sort((a, b) => b - a));
    const none = era.scopes.map((s) => (s === FLY ? { ...s, sum: { ...s.sum, premium: null, premiumEach: null, ofPremium: null } } : s));
    expect(byPremium(none).at(-1)!.strategy).toBe("expected_move_butterfly");
    expect(text(html(<PremiumCard x={{ ...era, scopes: none }} on={null} />))).toContain("premium not recorded");
    expect(text(html(<PremiumCard x={era} on={null} />))).toContain("28.8% of premium went to costs on the butterfly");
  });

  it("says which are ahead, and what became of the rest", () => {
    const s = text(html(<CarryCard x={era} on={null} />));
    expect(s).toContain("3 of 7 strategies are ahead after costs 1 made money until costs, 3 lost before them");
    expect(carryWords([{ strategy: "a", retired: false, state: "ahead" }])).toBe("none lost its gain to costs");
    expect(byNet(era.scopes)[0]!.strategy).toBe("iron_condor");
    expect(s.indexOf("Set apart, not in the total above")).toBeGreaterThan(s.indexOf("All strategies"));
    expect(s).toContain("6 ended trials");
  });

  it("adds a column for the unsplit costs only where there are some", () => {
    expect(html(<CarryCard x={era} on={null} />)).not.toContain("Not split");
    expect(html(<CarryCard x={every} on={null} />)).toContain("Not split");
  });

  it("marks the one picked in both", () => {
    for (const s of [html(<CarryCard x={era} on="iron_fly" />), html(<PremiumCard x={era} on="iron_fly" />)])
      expect(s.match(/is-on/g)).toHaveLength(1);
    for (const s of [html(<CarryCard x={era} on={null} />), html(<PremiumCard x={era} on={null} />)]) expect(s).not.toContain("is-on");
  });
});

describe("where it lands", () => {
  it("compares the later trades alone, and says an older exit is in the price", () => {
    const s = text(html(<WaysCard x={era} s={ALL} />));
    expect(s).toContain("$13.98 in and $11.05 out, a trade the 141 trades entered from Oct 26, charged the same way");
    expect(s).toMatch(/Slippage, 45 older -\$446\.23 in the price -\$446\.23/);
  });

  it("does not compare where no later trade has closed", () => {
    const only = { ...ALL, ways: { ...ALL.ways, later: { trades: 0, in: 0, out: 0, both: 0, inEach: 0, outEach: 0 } } };
    const s = text(html(<WaysCard x={era} s={only} />));
    expect(s).toContain("n/r to compare yet");
    expect(s).not.toContain("Slippage, from");
  });

  it("names the sizes and the exits", () => {
    expect(
      [
        { from: 0, to: 100 },
        { from: 100, to: 200 },
        { from: 400, to: null },
      ].map(premiumWords),
    ).toEqual(["under $100", "$100 to $200", "$400 and over"]);
    const none = { ...ALL, exits: [{ reason: "none", sum: ALL.sum }] };
    expect(text(html(<GroupsCard s={none} />))).toContain("Not recorded");
  });
});

describe("over time", () => {
  it("marks the week the way exits are charged changed, and says the two sides differ", () => {
    const s = html(<TimeCard x={era} s={ALL} />);
    expect(s.match(/is-turn/g)).toHaveLength(1);
    expect(text(s)).toContain("$25.04 a trade since Oct 26 $14.18 before");
    expect(text(s)).toContain("rule changed Oct 26");
  });

  it("marks no change where every trade came after it", () => {
    const later = { ...ALL, before: null, weeks: ALL.weeks.filter((w) => w.from >= era.midFrom) };
    const s = html(<TimeCard x={era} s={later} />);
    expect(s).not.toContain("is-turn");
    expect(text(s)).toContain("charged the same way throughout");
    expect(text(s)).not.toContain("rule changed");
    expect(text(html(<TimeCard x={era} s={{ ...ALL, since: null }} />))).toContain("all entered before Oct 26");
  });

  it("says a week had nothing entered, and gives a month its year only where two share a name", () => {
    const quiet = { ...ALL, weeks: [{ ...ALL.weeks[0]!, trades: 0, cost: 0, fees: 0, slippage: 0 }, ...ALL.weeks.slice(1)] };
    expect(html(<TimeCard x={era} s={quiet} />)).toContain("nothing entered");
    expect(monthWords("2026-10", ["2026-10", "2027-01"])).toBe("October");
    expect(monthWords("2026-10", ["2026-10", "2027-10"])).toBe("October 2026");
  });
});

describe("the page", () => {
  const page = (at = "/earnings/costs", data: Costs | null = era) => {
    const client = new QueryClient();
    if (data !== null) client.setQueryData(["earnings-costs", ""], data);
    return html(<EarningsCosts era={null} />, client, at);
  };

  it("reads the strategy in the link on every card that follows it, and all of them where it names none", () => {
    const s = text(page("/earnings/costs?on=expected_move_butterfly"));
    expect(s).toContain("164.3% of the gross went to costs");
    expect(s).toContain(`All ${FLY.sum.trades} trades`);
    expect(s).toContain(`${dollars(FLY.since!.costEach)} a trade since`);
    expect(s).toContain(fmtUsd(FLY.sum.net));
    expect(text(page("/earnings/costs?on=gone"))).toContain("75.1% of the gross");
    expect(nameOf(ALL)).toBe("All strategies");
  });

  it("narrows the groups to the strategy picked, and links its own trades", () => {
    const groups = (at: string) => page(at).split("How it closed</span>")[1]!.split("Cost per trade, by week")[0]!;
    const picked = groups("/earnings/costs?on=expected_move_butterfly");
    expect(text(picked)).toContain(dollars(FLY.exits[0]!.sum.costEach));
    expect(picked).not.toBe(groups("/earnings/costs"));
    expect(html(<WaysCard x={era} s={FLY} />)).toContain('href="/earnings/history?strategy=expected_move_butterfly"');
  });

  it("asks for the era it is given", () => {
    const client = new QueryClient();
    client.setQueryData(["earnings-costs", "ALL"], every);
    expect(text(html(<EarningsCosts era="ALL" />, client))).toContain("eras pooled");
  });

  it("reads n/r, not zero, for a cost never recorded", () => {
    const sum = { ...FLY.sum, fees: null, settlement: null, slippage: null, notSplit: FLY.sum.cost, notSplitTrades: FLY.sum.trades };
    const bare = { ...FLY, sum, twice: null };
    expect(stepsOf(sum).at(-2)!.value).toBeNull();
    expect(stepsOf(sum).find((s) => s.name.includes("not split"))!.to).toBe(sum.gross);
    expect(shareRows({ ...ALL, sum: { ...ALL.sum, slippage: null } })).toContainEqual(["Slippage, the biggest", "n/r"]);
    expect(text(html(<WaysCard x={era} s={bare} />))).toMatch(/Fees n\/r n\/r n\/r .*Settlement fees n\/r n\/r n\/r/);
  });

  it("says when eras are added together", () => {
    expect(text(page())).toContain("since Oct 5");
    expect(text(page("/earnings/costs", every))).toContain("eras pooled");
  });

  it("tells nothing closed from not loaded", () => {
    expect(text(page("/earnings/costs", { ...era, scopes: [], states: [], apart: [] }))).toContain("No trade has closed in this era yet");
    expect(page("/earnings/costs", null)).toContain("skeleton");
  });
});

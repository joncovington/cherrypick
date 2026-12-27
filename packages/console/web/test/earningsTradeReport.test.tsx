import { describe, expect, it } from "vitest";
import fs from "node:fs";
import path from "node:path";
import type { ReactElement } from "react";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { EarningsReport, EarningsReportArm } from "@console/shared";
import { fmtUsd } from "../src/components/summary/kit";
import { groupWords } from "../src/lib/earningsReport";
import { EarningsTradeReport, GroupCard, LeadCard, LineCard, LossCard, MoneyCard } from "../src/pages/Earnings/EarningsTradeReport";

/** Earnings' report tab on the made-up states `pnpm state-preview` draws. */
const state = (name: string) =>
  (
    JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "tools", "states", `${name}.json`), "utf-8")) as {
      api: Record<string, unknown>;
    }
  ).api["/api/earnings/trade-report"] as EarningsReport;
const full = state("earnings-trade-report");
const few = state("earnings-trade-report-few");
const own = full.own!;

const html = (el: ReactElement, client = new QueryClient()) =>
  renderToString(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/earnings/report"]}>{el}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
const text = (s: string) =>
  s
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ");
const nothing = () => {};
const money = (over: Partial<EarningsReportArm> = {}) => html(<MoneyCard x={full} own={{ ...own, ...over }} onPick={nothing} />);

describe("where the money went", () => {
  it("draws one bar a trade and says how many lost and won", () => {
    const s = money();
    expect(s.match(/<rect/g)).toHaveLength(own.trades);
    const lost = own.sorted.filter((t) => t.net < 0).length;
    expect(text(s)).toContain(`lost, ${lost} trades won, ${own.trades - lost} trades`);
    expect(s).toContain(fmtUsd(own.money.net!));
  });

  it("marks the arms with too few trades to split", () => {
    expect(money().match(/too few/g)).toHaveLength(full.arms.filter((a) => a.trades < full.needed).length);
  });

  it("says a figure is not recorded rather than zero", () => {
    const s = text(money({ credit: false, capped: null, money: { ...own.money, entry: null, exit: null } }));
    expect(s).toMatch(/Entries n\/r Exits n\/r/);
    expect(s).toMatch(/stopped at the credit n\/r/);
    expect(s).toContain("debit: no entry, exit");
    expect(text(money())).not.toContain("debit: no entry");
  });

  it("warns when a trade has no net, and carries the caveat on the fills", () => {
    expect(text(money({ noNet: 2 }))).toContain("2 with no net");
    expect(text(money())).toContain("paper fills run optimistic");
    expect(text(money({ caveat: null }))).not.toContain("optimistic");
  });

  it("opens closed trades on the strategy a copy trades", () => {
    expect(money()).toContain("/earnings/history?strategy=iron_condor");
    expect(money({ arm: "exit:protect-breakeven:iron_condor" })).toContain("/earnings/history?strategy=iron_condor");
  });
});

describe("how it built up", () => {
  it("numbers the marks as the list does", () => {
    const s = html(<LineCard own={own} />);
    expect(s.match(/class="er-mark /g)).toHaveLength(own.marks.length);
    own.marks.forEach((m, i) => expect(text(s)).toContain(`${i + 1} ${m.symbol}`));
  });
  it("says where the line stops, and why there is none", () => {
    const stopped = { ...own, stopsBefore: "2026-12-01" };
    expect(text(html(<LineCard own={stopped} />))).toContain("stops before Dec 1");
    expect(text(html(<LineCard own={{ ...stopped, points: [], marks: [] }} />))).toContain("no line: a trade closed Dec 1 has no net");
  });
  it("draws no line from one trade", () => {
    expect(html(<LineCard own={{ ...own, points: own.points.slice(0, 1), marks: [] }} />)).toContain("second closed trade");
  });
});

describe("the largest losses", () => {
  it("counts them in the title and shows a missing reading as n/r", () => {
    const s = text(html(<LossCard own={own} />));
    expect(s).toContain("The five largest losses");
    expect(s).toContain("n/r");
    expect(text(html(<LossCard own={{ ...own, losses: own.losses.slice(0, 2) }} />))).toContain("The two largest losses");
    expect(text(html(<LossCard own={{ ...own, losses: [] }} />))).toContain("none has lost yet");
  });
});

describe("every group", () => {
  const card = (x: EarningsReport) => html(<GroupCard x={x} own={x.own!} onPick={nothing} />);
  it("grays a thin group, and shows the trades with no reading and the whole arm", () => {
    const s = card(full);
    const split = own.splits!.find((g) => g.key === "dispersion")!;
    expect(s.match(/class="er-thin"/g)).toHaveLength(split.groups.filter((g) => g.thin).length);
    expect(text(s)).toContain(`not recorded ${split.none!.trades}`);
    expect(text(s)).toMatch(new RegExp(`All ${own.sessions} ${own.trades} `));
    expect(s).toContain(fmtUsd(own.money.net!));
  });
  it("says how far an arm is from its groups, and offers one that has them", () => {
    const s = text(card(few));
    expect(s).toContain(`${few.own!.trades} of 50 closed trades`);
    expect(s).toContain(`needs ${50 - few.own!.trades} more`);
    expect(s).toContain("Read Iron condor");
    expect(text(card({ ...few, arms: few.arms.filter((a) => a.trades < 50) }))).not.toContain("Read ");
  });
});

describe("worth testing", () => {
  it("lists each lead with its standing, as a lead only", () => {
    const [a, b, ...rest] = own.leads!.rows;
    const rows = [
      { ...a!, status: "forward-test" as const, reason: "scored on its own" },
      { ...b!, status: "confounded" as const },
      ...rest,
    ];
    const s = text(html(<LeadCard x={full} own={{ ...own, leads: { ...own.leads!, rows } }} />));
    expect(s).toContain(`${own.leads!.rows.length} groups listed`);
    for (const w of ["in a forward test", "confounded", "not adopted", "a lead, never advice"]) expect(s).toContain(w);
  });
  it("is left out while the arm has too few trades", () => {
    const client = new QueryClient();
    client.setQueryData(["earnings-trade-report", null], few);
    const s = text(html(<EarningsTradeReport />, client));
    expect(s).toContain("Which trades did better or worse?");
    expect(s).not.toContain("Is anything worth testing?");
  });
});

describe("a group in words", () => {
  it.each([
    ["iv_rv_ratio", "<0.75", "under 0.75"],
    ["iv_rv_ratio", "1–1.3", "1 to 1.3"],
    ["dispersion", "≥0.2", "0.20 and over"],
    ["capital_at_risk", "1500–2500", "$1,500 to $2,500"],
    ["expected_move_method", "straddle_fallback", "straddle price"],
    ["timing", "after close (assumed)", "after, assumed"],
    ["ending", "stop_loss", "at stop"],
  ] as const)("%s %s", (split, key, words) => expect(groupWords(split, key)).toBe(words));
});

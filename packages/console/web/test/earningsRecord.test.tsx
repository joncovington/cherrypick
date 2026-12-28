import { describe, expect, it } from "vitest";
import fs from "node:fs";
import path from "node:path";
import type { ReactElement } from "react";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { EarningsRecord as Record_, EarningsRecordArm, EarningsShare } from "@console/shared";
import { fmtUsd } from "../src/components/summary/kit";
import { apartWords, axisOf, changeWords, endsOf, leftOut, sideOf, verdictOf } from "../src/lib/earningsRecord";
import { ArmsList, EarningsRecord, PathCard, ReportsCard, ShareCard, WithoutCard, nameOf } from "../src/pages/Earnings/EarningsRecord";

/** Earnings' performance tab on the made-up states `pnpm state-preview` draws. */
const state = (name: string) =>
  (
    JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "tools", "states", `earnings-performance-${name}.json`), "utf-8")) as {
      api: Record<string, unknown>;
    }
  ).api["/api/earnings/record"] as Record_;
const busy = state("busy");
const few = state("few");
const arm = (name: string, x = busy) => x.arms.find((a) => a.arm === name)!;
const CON = arm("strat_test:iron_condor");
const nothing = () => {};

const html = (el: ReactElement, client = new QueryClient(), at = "/earnings/performance") =>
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
const share = (x: Record_) => html(<ShareCard x={x} onFlagged={nothing} />);
const s0 = busy.shares[0]!;
const ranged = (range: EarningsShare["range"], reports = 40) => ({ ...s0, range, reports });

describe("the verdict", () => {
  it("takes a side only when the whole range is on it", () => {
    expect(sideOf(ranged([0.1, 5]))).toBe("up");
    expect(sideOf(ranged([-5, -0.1]))).toBe("down");
    expect(sideOf(ranged([0, 5]))).toBe("unclear");
    expect(sideOf(ranged([-5, 0]))).toBe("unclear");
    expect(sideOf(ranged(null))).toBe("none");
  });

  it("counts trading strategies alone, and says what of the rest", () => {
    const of = (...ranges: Array<[EarningsShare["range"], number?]>) =>
      verdictOf({ arms: [], shares: ranges.map(([r, n], i) => ({ ...ranged(r, n), arm: `a${i}` })) });
    expect(verdictOf(busy)).toMatchObject({ up: 0, of: 4, ranged: 7, rest: "every trading range crosses zero, so none can be told yet" });
    expect(of([[1, 2]], [[-1, 2]])).toMatchObject({ up: 1, of: 2, rest: "a range on its own side of zero is all this sample can show" });
    expect(of([[1, 2]], [[-3, -2]])).toMatchObject({ up: 1, rest: "1 clearly below zero" });
    expect(of([null, 1], [null, 1])).toMatchObject({ up: 0, ranged: 0, rest: "no range yet: a range needs 2 reports" });
    expect(of([null, 3])).toMatchObject({ rest: "no range: nothing was recorded at risk" });
    expect(of()).toMatchObject({ of: 0, rest: "every trading strategy's closed trades are flagged and left out" });
  });

  it("colors a range by its side, and says how many rest on few reports", () => {
    const s = share(busy);
    expect(s.match(/ek-range is-down/g)).toHaveLength(1);
    expect(s).not.toContain("ek-range is-up");
    expect(text(s)).toContain("below zero");
    const early = share(few);
    expect(early.match(/ek-range is-up/g)).toHaveLength(1);
    expect(text(early)).toContain("4 under 30 reports");
    expect(text(s)).toContain("1 under 30 reports");
    const enough = { ...busy, shares: busy.shares.map((x) => ({ ...x, reports: 30 })) };
    expect(text(share(enough))).not.toContain("under 30 reports");
  });

  it("puts retired strategies under their own heading, with the date", () => {
    const s = text(share(busy));
    expect(s.indexOf("Retired, opens nothing new")).toBeGreaterThan(s.indexOf("Butterfly"));
    expect(s.indexOf("Calendar")).toBeGreaterThan(s.indexOf("Retired, opens nothing new"));
    expect(s).toContain("retired Oct 15");
    expect(text(share(few))).not.toContain("Retired");
  });

  it("says a share was not recorded, or that there are too few reports", () => {
    const x = { ...busy, shares: [{ ...s0, share: null, range: null, reports: 1 }], arms: [CON] };
    const s = text(share(x));
    expect(s).toContain("n/r");
    expect(s).toContain("too few reports for a range");
    expect(text(share({ ...x, shares: [{ ...x.shares[0]!, reports: 3 }] }))).toContain("nothing recorded at risk");
    expect(s).toContain("1 report ");
    expect(s).not.toContain("looks good by luck too");
  });

  it("says flagged trades are left out, or counted, and nothing when there are none", () => {
    expect(text(share(busy))).toContain("4 flagged trades left out");
    const counted = share({ ...busy, flagged: { ...busy.flagged!, trades: 1, apart: 1, counted: true } });
    expect(text(counted)).toContain("1 flagged trade counted");
    expect(counted).toContain("?flagged=1");
    expect(counted).toContain("1 of them in set-apart arms");
    expect(share({ ...busy, flagged: { ...busy.flagged!, trades: 0 } })).not.toContain("ek-flagged");
  });

  it("lists a strategy the verdict left out, and says why", () => {
    const x = { ...busy, shares: busy.shares.slice(1), arms: busy.arms.map((a) => (a === CON ? { ...a, flagged: a.money.trades } : a)) };
    expect(leftOut(busy)).toEqual([]);
    expect(text(share(x))).toContain("Not in the verdict Iron condor › every trade is flagged");
    expect(leftOut({ ...x, arms: busy.arms })[0]!.why).toBe("not in the module's verdict");
    const all = text(share({ ...x, shares: [] }));
    expect(all).toContain("Every closed trade is flagged and left out");
    expect(all).toContain("4 flagged trades left out");
  });

  it("tells a verdict it could not read from an era with no close", () => {
    expect(text(share({ ...busy, error: "no module", shares: [] }))).toContain("The verdict could not be read no module");
    expect(text(share({ ...busy, shares: [], arms: [] }))).toContain("No trade has closed in this era yet");
  });

  it("holds every share and range inside its scale", () => {
    const most = Math.max(...busy.shares.flatMap((s) => s.range!.map(Math.abs)));
    expect(axisOf(busy.shares)).toBeGreaterThanOrEqual(most);
    expect(axisOf([{ ...s0, share: 70, range: null }])).toBeGreaterThanOrEqual(70);
  });
});

describe("the list", () => {
  const list = (x = busy, on = CON.arm) => html(<ArmsList x={x} on={on} onPick={nothing} />);

  it("totals the strategies, retired ones too, before the set-apart arms", () => {
    const s = text(list());
    const total = s.indexOf(`All 7 strategies ${busy.all.trades} ${fmtUsd(busy.all.net)}`);
    expect(total).toBeGreaterThan(s.indexOf("Retired"));
    expect(s.indexOf("Set apart, in no total")).toBeGreaterThan(total);
  });

  it("folds the ended trials without a figure, unless one of them is picked", () => {
    const trial = busy.arms.find((a) => a.group === "advised")!;
    expect(text(list())).toContain("6 ended trials show each");
    expect(list()).not.toContain(nameOf(trial));
    expect(list(busy, trial.arm)).toContain(nameOf(trial));
  });

  it("marks the one picked, and the ones with few trades", () => {
    expect(list().match(/aria-pressed="true"/g)).toHaveLength(1);
    const chips = (trades: number) =>
      text(list({ ...busy, arms: [{ ...CON, money: { ...CON.money, trades } }] })).includes("under 30 trades");
    expect([chips(29), chips(30)]).toEqual([true, false]);
  });

  it("says what a set-apart arm is", () => {
    expect(apartWords({ arm: "filtered:iron_fly", group: "filtered" })).toBe("entry filters on iron fly");
    expect(apartWords({ arm: "exit:hold-3:iron_condor", group: "exit" })).toBe("one exit added to iron condor");
    expect(apartWords(CON)).toBeNull();
  });
});

describe("the line and the reports", () => {
  const path_ = (a: EarningsRecordArm, x = busy) => text(html(<PathCard x={x} a={a} onPick={nothing} />));
  const reports = (a: EarningsRecordArm, x = busy) => html(<ReportsCard x={x} a={a} />);
  const without = (a: EarningsRecordArm, x = busy) => text(html(<WithoutCard x={x} a={a} />));

  it("counts flagged trades in the line, and says so only for an arm with some", () => {
    expect(path_(CON)).toContain("every trade, flagged too");
    expect(path_(arm("strat_test:expected_move_butterfly"))).not.toContain("flagged too");
    expect(text(reports(CON))).toContain("flagged left out");
    expect(text(reports(CON, { ...busy, flagged: { ...busy.flagged!, counted: true } }))).toContain("flagged counted");
  });

  it("leads with the net of the one picked", () => {
    const fly = arm("strat_test:iron_fly");
    expect(path_(fly)).toContain(`${fmtUsd(fly.money.net)} net, Iron fly`);
  });

  it("needs two sessions for a line", () => {
    const one = { ...CON, days: CON.days.slice(0, 1), money: { ...CON.money, trades: 1 } };
    expect(path_(one)).toContain("1 trade closed, on 1 session");
    expect(path_({ ...CON, furthest: 0, belowNow: 0 })).toContain("never below");
  });

  it("reads n/r for a settlement never recorded", () => {
    expect(path_({ ...CON, money: { ...CON.money, settlement: null } })).toContain("Settlement fees n/r");
  });

  it("names a change by what it did, and one it does not know by its key", () => {
    expect([changeWords("review_2026_11"), changeWords("some_new_rule")]).toEqual(["exit rules changed", "some new rule"]);
  });

  it("draws one bar a report, none for one that came to nothing", () => {
    const r = CON.byReport!;
    const bars = (s: string) => s.match(/<i class="is-(worthless|stopped)" style/g)?.length ?? 0;
    expect(bars(reports(CON))).toBe(r.rows.length);
    const flat = { ...CON, byReport: { ...r, rows: [{ ...r.rows[0]!, net: 0 }, ...r.rows.slice(1)] } };
    expect(bars(reports(flat))).toBe(r.rows.length - 1);
    expect(text(reports(CON))).toContain(`${r.won} of ${r.rows.length} reports made money`);
    expect(endsOf([1])).toEqual([1]);
    expect(endsOf([1, 2, 3])).toEqual([1, 3]);
  });

  it("opens history for a strategy, and a set-apart arm's own page", () => {
    const filtered = arm("filtered:iron_condor");
    expect(reports(CON)).toContain("/earnings/history?strategy=iron_condor");
    for (const s of [reports(filtered), html(<PathCard x={busy} a={filtered} onPick={nothing} />)])
      expect(s).not.toContain("/earnings/history");
    expect(reports(filtered)).toContain("own page");
  });

  it("adds up from the net to the net without the worst three", () => {
    const r = CON.byReport!;
    const s = without(CON);
    expect(r.net - r.worst.reduce((a, e) => a + e.net, 0)).toBeCloseTo(r.without, 2);
    for (const v of [r.net, ...r.worst.map((e) => -e.net), r.without]) expect(s).toContain(fmtUsd(v));
  });

  it("takes nothing out where nothing would be left", () => {
    const rows = CON.byReport!.rows.slice(0, 3);
    expect(without({ ...CON, byReport: { ...CON.byReport!, rows, worst: rows } })).toContain("3 reports so far");
  });

  it("says why it has no reports", () => {
    const none = { ...CON, byReport: null };
    expect(without(none, { ...busy, error: "no module" })).toContain("Which trades are flagged could not be read no module");
    expect(text(reports(none))).toContain("Every closed trade of this one is flagged");
  });
});

describe("the page", () => {
  const page = (at: string, data: Record_ | null = busy, key = { flagged: false }) => {
    const client = new QueryClient();
    if (data !== null) client.setQueryData(["earnings-record", key.flagged ? "flagged=1" : ""], data);
    return html(<EarningsRecord era={null} />, client, at);
  };

  it("reads the arm in the link, and the first where it names none it knows", () => {
    const on = (q: string) => text(page(`/earnings/performance${q}`)).match(/net, ([A-Z][a-z -]+?) \d/)?.[1];
    expect([on(""), on("?on=strat_test:iron_fly"), on("?on=gone")]).toEqual(["Iron condor", "Iron fly", "Iron condor"]);
  });

  it("asks for flagged trades counted when the link does", () => {
    const at = "/earnings/performance?flagged=1";
    expect(page(at)).not.toContain("trading strategies");
    expect(page(at, busy, { flagged: true })).toContain("trading strategies");
  });

  it("shows the first card alone with nothing closed, and a placeholder until it loads", () => {
    const s = text(page("/earnings/performance", { ...busy, shares: [], arms: [] }));
    expect(s).toContain("No trade has closed in this era yet");
    expect(s).not.toContain("How did each one get here?");
    expect(page("/earnings/performance", null)).toContain("skeleton");
  });

  it("sends an old link to one strategy to its own page", () => {
    expect(page("/earnings/performance?arm=strat_test:iron_fly")).toBe("");
  });
});

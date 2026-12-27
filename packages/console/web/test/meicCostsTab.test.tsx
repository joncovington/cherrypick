import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { MeicCostRecord, MeicCostSum, MeicReportRules } from "@console/shared";
import { axisFrom, costGroupWord, costsOf, dragSpan, refusalsSaid, stepsOf } from "../src/lib/meicCosts";
import { ArmsCostCard, CompareCard, CostsBody, CreditCard, DragCard, EntriesCard } from "../src/pages/Meic/MeicCosts";
import { recordRead } from "../src/pages/Meic/MeicRecord";

/** MEIC's costs tab: the sums it works out itself, and what each card says of the arm picked. */

const html = (el: React.ReactElement) =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
const text = (el: React.ReactElement) =>
  html(el)
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ");

/** Ten condors: $1,000 of credit, $200 gross, $70 fees, $10 settlement, $20 slippage. */
const sum = (over: Partial<MeicCostSum> = {}, costed: Partial<NonNullable<MeicCostSum["costed"]>> = {}): MeicCostSum => ({
  condors: 10,
  sessions: 5,
  credit: 1000,
  gross: 200,
  fees: 70,
  settlement: 10,
  unsplit: 0,
  net: 120,
  costed: { condors: 10, credit: 1000, gross: 200, fees: 70, settlement: 10, slippage: 20, ...costed },
  ...over,
});
/** The same condors with nothing split and nothing earned before costs. */
const early = sum({ settlement: null, unsplit: 10, fees: 80 }, { fees: 80, settlement: 0 });
const behind = sum({ gross: 60, net: -20 }, { gross: 60 });
const lost = sum({ gross: -500, net: -580 }, { gross: -500 });

const listed = (arm: string, over: object = {}) => ({ arm, group: null, retired: false, ...over });
const record = (over: Partial<MeicCostRecord> = {}): MeicCostRecord => ({
  mode: "paper",
  arms: [
    { ...listed("arm-a"), ...sum() },
    { ...listed("arm-b"), ...behind },
    { ...listed("arm-c"), ...lost },
    { ...listed("arm-old", { retired: true }), ...sum() },
    { ...listed("control", { group: "control" }), ...sum() },
    { ...listed("advised:past", { group: "advised" }), ...sum() },
  ],
  pooled: 40,
  own: sum(),
  splits: [
    {
      key: "credit",
      groups: [
        { key: "50", ...sum({}, { credit: 400 }) },
        { key: "over", ...sum() },
      ],
    },
    { key: "ending", groups: [{ key: "early", ...early }] },
  ],
  compare: { symbol: "SPX", fromHour: 14, paper: sum(), live: sum({}, { slippage: 50 }), liveArm: "arm-live", needed: 50 },
  entries: [
    { ...listed("arm-a"), sessions: 8, entered: 6, refusals: [{ outcome: "window_blocked", sessions: 2 }] },
    { ...listed("arm-b"), sessions: 4, entered: 4, refusals: [] },
    { ...listed("arm-old", { retired: true }), sessions: 3, entered: 0, refusals: [{ outcome: "gate_blocked", sessions: 3 }] },
    { ...listed("control", { group: "control" }), sessions: 9, entered: 9, refusals: [] },
  ],
  ...over,
});
const RULES: MeicReportRules = { mode: "paper", rules: ["a rule"], fills: ["a fill"], caveat: null, reason: null };
const COLOURS = new Map([["arm-a", "red"]]);
const shared = { arm: null, colour: "blue" };
const body = (over: Partial<React.ComponentProps<typeof CostsBody>> = {}) => (
  <CostsBody x={record()} rules={RULES} arm={null} onArm={() => undefined} {...over} />
);

describe("the sums", () => {
  it("counts every cost in the drag and puts slippage back only before costs", () => {
    const k = costsOf(sum())!;
    expect(k.share!.fees).toBeCloseTo(7);
    expect({ ...k, share: { ...k.share, fees: 7 } }).toEqual({
      drag: 10,
      share: { fees: 7, settlement: 1, slippage: 2 },
      each: { fees: 7, settlement: 1, slippage: 2 },
      cost: 10,
      credit: 100,
      before: 22,
      net: 12,
      twice: 10,
    });
    expect(costsOf(sum({ costed: null }))).toBeNull();
    expect(costsOf(sum({}, { credit: 0 }))).toMatchObject({ drag: null, share: null });
  });

  it("steps from the credit to the net, each where the last ended, slippage in none", () => {
    const steps = stepsOf(sum())!;
    expect(steps.map((s) => [s.key, s.value, s.from, s.to])).toEqual([
      ["credit", 1000, 0, 1000],
      ["back", -800, 200, 1000],
      ["gross", 200, 0, 200],
      ["fees", -70, 130, 200],
      ["settlement", -10, 120, 130],
      ["net", 120, 0, 120],
    ]);
    const cash = (keys: string[]) => steps.filter((s) => keys.includes(s.key)).reduce((t, s) => t + s.value!, 0);
    expect(cash(["credit", "back"])).toBe(200);
    expect(cash(["gross", "fees", "settlement"])).toBe(120);
    expect(stepsOf(sum({ fees: null, net: null }))).toBeNull();
    expect(stepsOf(sum({ credit: null }))).toBeNull();
    expect(stepsOf(early)!.find((s) => s.key === "settlement")!.value).toBeNull();
  });

  it("spans a split's drags, and rounds an axis up", () => {
    expect(dragSpan([sum(), sum({}, { credit: 400 })])).toBe("10 to 25%");
    expect(dragSpan([sum()])).toBe("10%");
    expect(dragSpan([sum({ costed: null })])).toBe("n/r");
    expect([14.3, 27.6, 7, 0].map((v) => axisFrom([v]))).toEqual([15, 30, 8, 1]);
  });

  it("names groups and refusals in words", () => {
    expect(["50", "200", "over", "none"].map((k) => costGroupWord("credit", k))).toEqual([
      "under $50",
      "$150 to $200",
      "$200 and over",
      "not recorded",
    ]);
    expect([costGroupWord("symbol", "XSP"), costGroupWord("ending", "early"), costGroupWord("entry", "14")]).toEqual([
      "XSP",
      "closed early",
      "2:00 to 3:00",
    ]);
    expect(
      refusalsSaid([
        { outcome: "window_blocked", sessions: 12 },
        { outcome: "odd_one", sessions: 1 },
      ]),
    ).toBe("outside its hours 12, odd one 1");
  });

  it("asks with every filter in the address", () => {
    expect(recordRead("cost-record", "paper", { symbol: "SPX", profile: "arm-a", era: "advisor", day: null }).url).toBe(
      "/api/meic/cost-record?mode=paper&symbol=SPX&era=advisor&profile=arm-a",
    );
  });
});

describe("from credit to net", () => {
  const card = (own: MeicCostSum, over: Partial<MeicCostRecord> = {}) =>
    text(<CreditCard x={record({ own, ...over })} {...shared} colours={COLOURS} rules={RULES} onPick={null} />);
  it("leads with the drag, and says slippage is already in gross", () => {
    const t = card(sum());
    expect(t).toContain("10.0% of every credit went to costs");
    expect(t).toContain("$10.00 a condor, 10 condors in 5 sessions");
    expect(t).toContain("Slippage, already in gross -$20.00");
    expect(t).toContain("Net at twice the slippage +$100.00");
    expect(t).toContain("slippage modeled");
    expect(t).not.toContain("no settlement split");
    expect(card(sum(), { mode: "live" })).toContain("entry slippage measured, stops modeled");
  });
  it("reads a settlement never split as n/r, not as nothing", () => {
    const t = card(early);
    expect(t).toContain("Settlement, of credit n/r");
    expect(t).toMatch(/Settlement n\/r Net/);
    expect(t).toContain("10 with no settlement split");
  });
  it("says how many recorded no cost, and works out no net from a part", () => {
    const t = card(sum({}, { condors: 7 }));
    expect(t).toContain("3 without every cost");
    expect(t).toContain("Net at twice the slippage n/r");
    expect(t).toContain("Slippage, already in gross n/r");
  });
  it("says so when the steps cannot be drawn, or nothing has closed", () => {
    expect(card(sum({ fees: null, net: null }))).toContain("the steps do not add up");
    expect(card(sum({ condors: 0, sessions: 0, costed: null }))).toContain("no condor has closed here yet");
  });
});

describe("every arm", () => {
  it("counts its own trading arms, before costs and after", () => {
    const t = text(<ArmsCostCard x={record()} colours={COLOURS} picked={null} />);
    expect(t).toContain("1 of 3 arms still ahead after costs");
    expect(t).toContain("2 of 3 ahead before them");
    expect(t).toContain("control");
    expect(t).not.toContain("arm-old");
    expect(t).toContain("1 retired arm");
    expect(t).toContain("1 past study");
  });
  it("says what its averages leave out, over the arms it shows", () => {
    const x = record({
      arms: [
        { ...listed("arm-a"), ...early },
        { ...listed("arm-b"), ...sum({ condors: 14 }) },
        { ...listed("arm-old", { retired: true }), ...early },
      ],
    });
    const t = text(<ArmsCostCard x={x} colours={COLOURS} picked={null} />);
    expect(t).toContain("4 without every cost");
    expect(t).toContain("10 with no settlement split");
    expect(text(<ArmsCostCard x={x} colours={COLOURS} picked="arm-old" />)).toContain("20 with no settlement split");
  });
  it("shows a retired arm or past study that is picked", () => {
    expect(text(<ArmsCostCard x={record()} colours={COLOURS} picked="arm-old" />)).toContain("arm-old");
    expect(html(<ArmsCostCard x={record()} colours={COLOURS} picked="advised:past" />)).toMatch(/is-on[^>]*>.*?past/);
  });
});

describe("by group", () => {
  it("lists each split's span, and the groups of the one open under the whole", () => {
    const t = text(<DragCard x={record()} {...shared} />);
    expect(t).toContain("Credit taken 10 to 25%");
    expect(t).toMatch(/under \$50 10 25\.0% \$10\.00 \$40\.00/);
    expect(t).toMatch(/All 10 10\.0% \$10\.00 \$100\.00/);
  });
  it("says a bar's settlement was not recorded", () => {
    const x = record({ splits: [{ key: "credit", groups: [{ key: "50", ...early }] }] });
    expect(html(<DragCard x={x} {...shared} />)).toContain("under $50: trading fees 8.0%, settlement n/r, slippage 2.0%");
  });
});

describe("paper against live", () => {
  it("sets the two side by side and warns while live is thin", () => {
    const t = text(<CompareCard x={record()} arm="arm-a" />);
    expect(t).toContain("SPX, from 2:00");
    expect(t).toContain("10 live condors, too few");
    expect(t).toContain("Slippage $2.00 $5.00 +$3.00");
    expect(t).toContain("All costs $10.00 $13.00 +$3.00");
    expect(t).toContain("Paper condors, arm-a 10");
    expect(t).toContain("Live condors, arm-live 10");
    expect(text(<CompareCard x={record({ mode: "live" })} arm="arm-live" />)).toContain("Paper condors, all arms");
  });
  it("says what its averages leave out, on either side", () => {
    const { compare } = record();
    const t = text(<CompareCard x={record({ compare: { ...compare, paper: early, live: sum({ condors: 13 }) } })} arm={null} />);
    expect(t).toContain("3 without every cost");
    expect(t).toContain("10 with no settlement split");
  });
  it("warns of thin paper by the same rule", () => {
    const { compare } = record();
    const at = (paper: MeicCostSum) => text(<CompareCard x={record({ compare: { ...compare, paper } })} arm="arm-a" />);
    expect(at(sum({ condors: 1 }))).toContain("1 paper condor, too few");
    expect(at(sum({ condors: 50 }))).not.toMatch(/paper condors?, too few/);
  });
  it("stops warning at the number needed, and gives no difference from n/r", () => {
    const { compare } = record();
    const at = (live: MeicCostSum) => text(<CompareCard x={record({ compare: { ...compare, live } })} arm={null} />);
    expect(at(sum({ condors: 50 }))).not.toContain("live condors, too few");
    expect(at(sum({ condors: 49 }))).toContain("49 live condors, too few");
    expect(at(early)).toContain("Settlement $1.00 n/r n/r");
    expect(at(sum({ condors: 0, costed: null }))).toContain("no live SPX condor from 2:00 on");
  });
});

describe("sessions with an entry", () => {
  const card = (arm: string | null) => text(<EntriesCard x={record()} colours={COLOURS} arm={arm} colour="blue" />);
  it("lists the trading arms, or the one picked, with why it missed the rest", () => {
    expect(card(null)).toContain("arm-a outside its hours 2 6 of 8");
    expect(card(null)).toContain("arm-b every session 4 of 4");
    expect(card(null)).not.toMatch(/arm-old|control/);
    expect(card("arm-old")).toContain("arm-old a gate 3 0 of 3");
    expect(card("arm-old")).not.toContain("arm-a");
    expect(card("control")).toContain("9 of 9");
  });
});

describe("the page", () => {
  it("counts one arm as one, and keys an arm that never filled", () => {
    const x = record({ arms: record().arms.filter((a) => a.arm === "arm-a" || a.retired) });
    expect(text(body({ x }))).toContain("1 arm and 1 retired");
    expect(html(<EntriesCard x={x} colours={COLOURS} arm={null} colour="blue" />)).toContain("background:var(--chart-neutral)");
  });
  it("asks its questions in order", () => {
    const t = text(body());
    const at = ["Where did the credit go?", "Do costs decide it?", "Which condors cost the most?", "Does paper charge enough"].map((q) =>
      t.indexOf(q),
    );
    expect(at.every((i) => i >= 0)).toBe(true);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
  });
  it("shows none of the last arm's figures while another loads", () => {
    const t = text(body({ loading: true, arm: "arm-b" }));
    expect(t).not.toContain("of every credit went to costs");
    expect(t).not.toContain("Cost drag by group");
    expect(t).not.toContain("Sessions with an entry");
    expect(t).toContain("Every arm, a condor");
  });
});

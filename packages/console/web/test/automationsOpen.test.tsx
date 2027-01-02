import fs from "node:fs";
import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { AutomationDayLeg, AutomationsOpen } from "@console/shared";
import { comesDue, dayTicks, nearWords, ordered, priceScales, runs, sidePhrase, strikeWords } from "../src/lib/automationsOpen";

vi.mock("../src/lib/prefs", () => ({
  useBoolPref: () => false,
  usePrefsSync: () => undefined,
  usePrefsVersion: () => 0,
  writePref: async () => undefined,
  getPref: () => undefined,
}));

const { OpenView } = await import("../src/pages/Automations/AutomationsOpen");

/** Automations › positions draws the module's read as it is. The trades are the made-up ones in `tools/states`. */
const scenario = (name: string) =>
  JSON.parse(fs.readFileSync(new URL(`../../tools/states/automations-positions-${name}.json`, import.meta.url), "utf8")) as {
    route: string;
    expect: string[];
    api: Record<string, AutomationsOpen>;
  };
const state = (name: string) => scenario(name).api["/api/automations/open"]!;
const OPEN = state("open");
const MIXED = state("mixed");
const NONE = state("none");

const html = (doc: AutomationsOpen, at = "/automations/positions") =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[at]}>
        <OpenView doc={doc} />
      </MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
const words = (doc: AutomationsOpen, at?: string) =>
  html(doc, at)
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ");
/** One card's words, from its title to the next card's. */
const card = (out: string, from: string, to?: string) => out.slice(out.indexOf(from), to === undefined ? undefined : out.indexOf(to));

describe("Automations › positions", () => {
  it("draws every made-up state with what it says it shows", () => {
    for (const name of ["open", "mixed", "none"]) {
      const s = scenario(name);
      const out = words(s.api["/api/automations/open"]!, s.route);
      for (const text of s.expect) expect(out, `${name}: ${text}`).toContain(text);
    }
  });

  it("leads with the net after entry costs and lays out the rows that reach it, as the module gave them", () => {
    const out = card(words(OPEN), "Everything open", "Open trades");
    expect(out).toContain("+$2,209.96 net, if all closed now");
    for (const row of [
      "Paid to open -$37,405.00",
      "Worth now, at the middle price +$39,870.00",
      "Since they opened +$2,465.00",
      "Entry fees -$55.04",
      "Entry slippage -$200.00",
      "Net +$2,209.96",
    ])
      expect(out).toContain(row);
    expect(out).toContain("Most they can lose $37,405");
    expect(out).toContain("Next to close Jan 21 calendar-7-30, 3:30 PM");
  });

  it("says which trades the money leaves out, and dates a price that is not today's", () => {
    const out = card(words(MIXED), "Everything open", "Open trades");
    for (const chip of ["1 expired, not counted", "1 not priced, not counted", "1 rolled", "1 on an older price", "priced 3:59 PM"])
      expect(out).toContain(chip);
    expect(out).toContain("4 trades at the middle price");
    expect(words({ ...OPEN, today: "2027-01-23" })).toContain("priced Jan 20, 3:59 PM");
  });

  it("narrows the list to one automation and leaves the other cards covering everything", () => {
    const all = html(OPEN);
    const one = html(OPEN, "/automations/positions?auto=calendar-14-28&trade=p1");
    expect(all.match(/class="pk-row"/g)).toHaveLength(9);
    expect(one.match(/class="pk-row"/g)).toHaveLength(3);
    const out = words(OPEN, "/automations/positions?auto=calendar-14-28&trade=p1");
    expect(out).toContain("+$2,209.96 net, if all closed now");
    expect(out).toContain("$18,625 of $37,405");
    // The trade named is another automation's, so the first of the list is drawn.
    expect(one.match(/aria-pressed="true"/g)).toHaveLength(1);
    expect(out).toMatch(/calendar-14-28 \? opened Jan 8/);
    // One that holds nothing is no filter.
    expect(html(OPEN, "/automations/positions?auto=gone").match(/class="pk-row"/g)).toHaveLength(9);
  });

  it("lists the picked trade's target and stop, and every other rule it carries", () => {
    const target = card(words(MIXED, "/automations/positions?trade=p2"), "What would end it");
    expect(target).toContain("Its rule closes it Jan 22, 3:30 PM");
    expect(target).toContain("Profit target, 15% of the debit +$738.00");
    expect(target).toContain("Stop none set");
    const condor = words(MIXED, "/automations/positions?trade=p3");
    expect(condor).toContain("It expires Jan 22, 4:00 PM");
    expect(condor).toContain("Before an event Fed decision");
    expect(condor).toContain("Taken in to open +$260.00");
    expect(condor).toContain("Cost to close now, at the middle price -$170.00");
  });

  it("calls a rolled trade rolled, never paid for, and a late one late", () => {
    const rolled = words(MIXED, "/automations/positions?trade=p1");
    expect(rolled).toContain("Value when it rolled");
    expect(rolled).toContain("Since it rolled");
    expect(rolled).toContain("Its rule rolls the short Jan 29");
    expect(words(MIXED, "/automations/positions?trade=p5")).toContain("late to close");
  });

  it("gives a trade with no price n/r and no graph, never a zero", () => {
    const out = card(words(MIXED, "/automations/positions?trade=p4"), "no price recorded yet");
    expect(out).toContain("No price has been recorded for it yet.");
    expect(html(MIXED, "/automations/positions?trade=p4")).not.toContain("ao-graphs");
  });

  it("says which trade the older price belongs to, in the list and on its card", () => {
    const list = card(words(MIXED, "/automations/positions?trade=p2"), "Open trades", "Most they can lose, by automation");
    expect(list.match(/priced Jan 19/g)).toHaveLength(1);
    expect(words(MIXED, "/automations/positions?trade=p5")).toContain("priced Jan 19, 3:59 PM");
    expect(words(OPEN)).not.toContain("priced Jan 19");
    // One stuck earlier the same day gives its time.
    const stuck = {
      ...OPEN,
      trades: OPEN.trades.map((t, i) => (i === 0 ? { ...t, mark: { ...t.mark!, time: "10:00", older: true } } : t)),
    };
    expect(card(words(stuck), "Open trades")).toContain("priced 10:00 AM");
    // Before the next open it is still the time that tells it from the rest of that session.
    expect(card(words({ ...stuck, today: "2027-01-21" }), "Open trades", "Most they can lose, by automation")).toContain("priced 10:00 AM");
  });

  it("names the next to close as one whose time has not passed, and counts the late ones", () => {
    const out = card(words(MIXED), "Everything open", "Open trades");
    expect(out).toContain("1 late to close or roll");
    expect(out).toContain("Next to close Jan 22 calendar-7-30, 3:30 PM");
    expect(words(OPEN)).not.toContain("late to close");
    const all = { ...MIXED, trades: MIXED.trades.map((t) => ({ ...t, nextExit: { ...t.nextExit, overdue: true } })) };
    expect(words(all)).not.toContain("Next to");
  });

  it("never says none sold, or none past, of a trade whose symbol has no price", () => {
    const blind = { ...OPEN, prices: {}, trades: OPEN.trades.map((t) => ({ ...t, near: null })) };
    const list = card(words(blind), "Open trades", "Most they can lose, by automation");
    expect(list).toContain("9 with no price to place");
    expect(list).toContain("no price yet");
    expect(list).not.toContain("none sold");
    expect(list).not.toContain("none past");
  });

  it("says nothing is open, and why when the module could not be read", () => {
    expect(words(NONE)).toContain("none open now");
    expect(words(NONE)).not.toContain("When does each one end?");
    const failed = words({ ...NONE, ok: false, error: "arms: bad" });
    expect(failed).toContain("arms: bad");
    expect(failed).not.toContain("open now");
  });
});

describe("the words and places of the open trades", () => {
  const leg = (side: number, right: string, strike: number, far = false): AutomationDayLeg => ({
    name: null,
    side,
    right,
    strike,
    expiry: null,
    far,
  });

  it("names a calendar's strikes once, and a spread's sold and owned apart", () => {
    expect(strikeWords([leg(-1, "P", 90), leg(1, "P", 90, true), leg(-1, "C", 110), leg(1, "C", 110, true)])).toBe("90 put, 110 call");
    expect(strikeWords([leg(1, "C", 80, true), leg(-1, "C", 110)])).toBe("sold 110 call, owns 80 call");
    expect(strikeWords([leg(1, "C", 80)])).toBe("owns 80 call");
    expect(strikeWords([])).toBe("strikes n/r");
  });

  it("says which side of the strike the price is on", () => {
    const n = (right: "P" | "C", pct: number) => ({ right, strike: 100, pct, past: pct < 0 });
    expect([n("P", 1.2), n("P", -1.2), n("C", 1.2), n("C", -1.2)].map(sidePhrase)).toEqual([
      "above the put it sold",
      "below the put it sold",
      "below the call it sold",
      "above the call it sold",
    ]);
    expect([n("P", 1.2), n("C", -1.2), n("P", 0.04), null].map((near) => nearWords({ near, legs: [] }))).toEqual([
      "put 1.2% away",
      "call 1.2% past",
      "at the put",
      "none sold",
    ]);
  });

  it("sorts with an unpriced trade last, both ways", () => {
    const ids = (by: Parameters<typeof ordered>[1]) => ordered(MIXED.trades, by).map((t) => t.positionId);
    expect(ids("best")[0]).toBe("p3");
    expect(ids("worst")[0]).toBe("p2");
    expect([ids("best").at(-1), ids("worst").at(-1)]).toEqual(["p4", "p4"]);
    expect(ids("nearest")[0]).toBe("p1");
    expect(ids("soonest")).toEqual(MIXED.trades.map((t) => t.positionId));
  });

  it("gives each symbol one line that holds every strike and price on it", () => {
    const s = priceScales(OPEN)["INDX"]!;
    for (const t of OPEN.trades.filter((t) => t.symbol === "INDX"))
      for (const l of t.legs) expect(l.strike! > s.lo && l.strike! < s.hi).toBe(true);
  });

  it("breaks the line at a night, a refused mark and a missed stretch", () => {
    const path = {
      openMinute: 570,
      gapMinutes: 45,
      sessions: [
        { session: "2027-01-19", closeMinute: 960 },
        { session: "2027-01-20", closeMinute: 960 },
      ],
      points: [
        [0, 570, 10, 1],
        [0, 585, 11, 2],
        [0, 600, null, null],
        [0, 615, 12, 3],
        [0, 700, 13, 4],
        [1, 570, 14, 5],
      ] as Array<[number, number, number | null, number | null]>,
    };
    expect(runs(path, "net").map((r) => r.map((p) => p[1]))).toEqual([[1, 2], [3], [4], [5]]);
    expect(runs(path, "price").at(-1)![0]![0]).toBe(50);
    // A loop that marks less often has missed nothing in the same stretch.
    expect(runs({ ...path, gapMinutes: 180 }, "net").map((r) => r.map((p) => p[1]))).toEqual([[1, 2], [3, 4], [5]]);
  });

  it("names a handful of days under a long trade", () => {
    expect(dayTicks(3)).toEqual([0, 1, 2]);
    expect(dayTicks(40)).toEqual([0, 8, 16, 24, 32]);
    expect([comesDue(["close"]), comesDue(["close", "roll"]), comesDue(["settle"], 1)]).toEqual(["close", "close or roll", "expires"]);
  });
});

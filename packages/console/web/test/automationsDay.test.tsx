import fs from "node:fs";
import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { AutomationDayCard, AutomationsDay } from "@console/shared";
import { byGroup, firstPick, graphScale, nextUp, spreadLabels, windowWords } from "../src/lib/automationsDay";

vi.mock("../src/lib/prefs", () => ({
  useBoolPref: () => false,
  usePrefsSync: () => undefined,
  usePrefsVersion: () => 0,
  writePref: async () => undefined,
  getPref: () => undefined,
}));

const { DayView } = await import("../src/pages/Automations/AutomationsDay");

/**
 * Automations › today draws the module's day as it is: states, words and money come from the document, nothing is
 * added up here. The days are the made-up ones in `tools/states`.
 */
const state = (name: string): AutomationsDay =>
  (
    JSON.parse(fs.readFileSync(new URL(`../../tools/states/automations-today-${name}.json`, import.meta.url), "utf8")) as {
      api: Record<string, AutomationsDay>;
    }
  ).api["/api/automations/day"]!;
const CLOSED = state("closed");
const MIDDAY = state("midday");
const GAPS = state("gaps");

const text = (doc: AutomationsDay, at = "/automations/summary") =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[at]}>
        <DayView doc={doc} />
      </MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
/** The words alone, one space between elements. */
const words = (doc: AutomationsDay, at?: string) =>
  text(doc, at)
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/&amp;/g, "&")
    .replace(/\s+/g, " ");
const only = (doc: AutomationsDay, name: string, over: Partial<AutomationDayCard>): AutomationsDay => ({
  ...doc,
  cards: doc.cards.map((c) => (c.name === name ? { ...c, ...over } : c)),
});

describe("Automations › today", () => {
  it("keeps the three kinds of money apart, each from the module's book", () => {
    const out = words(CLOSED);
    expect(out).toContain("-$330.00 open trades, today");
    expect(out).toContain("+$998.74 closed today, net");
    expect(out).toContain("+$1,148.24 settling, estimated");
    expect(words({ ...CLOSED, book: { ...CLOSED.book, change: 12.5 } })).toContain("+$12.50 open trades, today");
  });

  it("reads none, never a zero, where nothing closed", () => {
    const out = words(MIDDAY);
    expect(out).toContain("none yet closed today, net nothing has closed yet");
    expect(out).toContain("All of them 9 none -$330.00");
    const over = words({ ...MIDDAY, sessionOver: true, later: null, book: { ...MIDDAY.book, realised: 0 } });
    expect(over).toContain("none closed today, net nothing closed");
    expect(over).toContain("All of them 9 none -$330.00");
  });

  it("groups by what was decided, a full one apart from a rule that said no, though it holds a trade", () => {
    expect(byGroup(CLOSED.cards).map((g) => [g.id, g.cards.length])).toEqual([
      ["entered", 3],
      ["full", 1],
      ["rule", 2],
      ["no_data", 1],
      ["off", 1],
    ]);
    expect(byGroup(GAPS.cards).map((g) => g.id)).toContain("unplaced");
  });

  it("says why one stayed out as its reading against its rule", () => {
    expect(words(CLOSED)).toContain("stochastic 31, needs 50 or more");
    const out = words(MIDDAY, "/automations/summary?auto=put-spread-1300");
    expect(out).toContain("31 stochastic the last of 5 checks, 1:00 to 1:04 PM");
    expect(out).toContain("50 or more needed");
    expect(out).toContain("where it may enter");
    expect(out.match(/stopped here/g)).toHaveLength(1);
  });

  it("gives a sentence and no scale where the reading has no whole range", () => {
    const out = words(CLOSED, "/automations/summary?auto=call-spread-next-day");
    expect(out).toContain("No option prices were recorded at 12:20 PM.");
    expect(out).not.toContain("where it may enter");
  });

  it("names a strike as sold only where the picked trade sold it", () => {
    const first = words(CLOSED);
    expect(first).toContain("2515 call sold");
    const other = words(CLOSED, "/automations/summary?trade=c7:0114");
    expect(other).toContain("2500 call sold");
    expect(other).not.toContain("2515 call sold");
  });

  it("falls back to the first with a trade when the picked one is not in the day", () => {
    expect(firstPick(CLOSED.cards)?.name).toBe("calendar-7-30");
    expect(words(CLOSED, "/automations/summary?auto=gone")).toContain("calendar-7-30 ? entered");
  });

  it("shows a settling trade's estimate with the price it used, and that its own mark is older", () => {
    const out = words(CLOSED, "/automations/summary?auto=condor-1345");
    expect(out).toContain("Worth at INDX 2,471.00");
    expect(out).toContain("Estimated net +$1,148.24");
    expect(out).toContain("older marks");
  });

  it("gives a closed trade's rows from the ledger, costs in their own", () => {
    const out = words(CLOSED);
    for (const row of ["Gross +$1,035.00", "Fees -$13.76", "Settlement fees $0.00", "Slippage -$22.50", "Net +$998.74"])
      expect(out).toContain(row);
  });

  it("marks a close at a floor and says so beside the total (#1686, #1936)", () => {
    expect(text(GAPS)).toContain("modelled-chip");
    expect(words(GAPS)).toContain("1 at a floor");
    expect(words(GAPS)).toContain("counts 1 trade settled at a floor");
    expect(text(CLOSED)).not.toContain("modelled-chip");
  });

  it("reads n/r where a trade's day is not known, and says the figure is without it", () => {
    expect(words(GAPS)).toContain("1 n/r, not counted");
    expect(words(GAPS)).toContain("1 of 4 n/r");
    const none = only(CLOSED, "diagonal-monthly", { change: null, unmarked: 1 });
    expect(words(none)).toMatch(/diagonal-monthly Call diagonal, BRDX 1 of 1 none n\/r/);
  });

  it("says a graph has no prices rather than drawing an empty one", () => {
    expect(words(GAPS, "/automations/summary?auto=diagonal-weekly")).toContain("No BRDX prices were recorded this session.");
  });

  it("calls an earlier session that day, never today", () => {
    const out = words(GAPS);
    expect(out).toContain("What did Jan 20 make?");
    expect(out).toContain("Not trading that day");
    expect(out).not.toMatch(/, today|Of that, today|Opened today|INDX today/);
  });

  it("lists what is left today while anything is, else the next session", () => {
    expect(nextUp(MIDDAY)?.today).toBe(true);
    expect(nextUp({ ...MIDDAY, later: { ...MIDDAY.later!, items: [] } })?.today).toBe(false);
    const out = words(CLOSED);
    expect(out).toContain("closes its Jan 14 trade");
    expect(out).toContain("holds 1 of 1 full");
    expect(out).toContain("may enter, holds 4 of 5 no rules");
  });

  it("makes a group's heading and every row a button, so either can bring the graph into view", () => {
    const out = text(CLOSED);
    expect(out.match(/<button type="button" class="ad-group"/g)).toHaveLength(5);
    expect(out.match(/<button type="button" class="pk-row"/g)).toHaveLength(CLOSED.cards.length);
  });

  it("says why when the day could not be read, never an empty day", () => {
    const out = words({ ...CLOSED, ok: false, error: "the day read is unavailable" });
    expect(out).toContain("the day read is unavailable");
    expect(out).not.toContain("What did the day make?");
  });
});

describe("the day's graph", () => {
  it("keeps a strike sold far away off the scale, so the day is not flattened", () => {
    const near = graphScale([100, 101], [102]);
    expect(near.hi).toBeGreaterThan(102);
    const far = graphScale([100, 101], [102, 180]);
    expect(far.hi).toBeLessThan(110);
  });

  it("parts two labels that would overlap and keeps both on the plot", () => {
    expect(spreadLabels([95, 97], 15)).toEqual([85, 100]);
    expect(spreadLabels([80, 10], 15)).toEqual([80, 10]);
  });

  it("writes a window across noon with both halves of the day", () => {
    expect([windowWords("13:00–13:04"), windowWords("11:58–12:02")]).toEqual(["1:00 to 1:04 PM", "11:58 AM to 12:02 PM"]);
  });
});

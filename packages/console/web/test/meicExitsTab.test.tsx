import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { MeicDivergence, MeicExits, MeicStop, MeicTouches } from "@console/shared";
import { byHour, extremes, noReading, stopBars, touchSum } from "../src/lib/meicExits";
import { ExitsBody, noStopsWords } from "../src/pages/Meic/MeicExitsTab";
import { useClosedTable } from "../src/pages/Meic/MeicTables";
import { AgreementCard } from "../src/pages/Meic/MeicDivergenceCard";

/** MEIC's exits tab: how the condors ended, the stops against holding, and what a touch came to. */

const stop = (id: string, diff: number, o: Partial<MeicStop> = {}): MeicStop => ({
  id,
  arm: "pm",
  symbol: "SPX",
  tradeDate: "2026-12-09",
  side: "put",
  at: "2026-12-09 14:31:00-05:00",
  paid: 3,
  held: 3 + diff / 100,
  paidCash: -300,
  heldCash: -300 - diff,
  diff,
  ...o,
});
const touch = (arm: string, o: Partial<MeicTouches> = {}): MeicTouches => ({
  arm,
  hasStop: false,
  worthless: 0,
  settled: 0,
  stopped: 0,
  early: 0,
  hours: [],
  ...o,
});
const exits = (o: Partial<MeicExits> = {}): MeicExits => ({
  mode: "paper",
  window: { from: null, to: null, label: "all time" },
  arms: [
    {
      arm: "bp",
      group: null,
      condors: 4,
      endings: [
        { ending: "expired", trades: 3 },
        { ending: "settled", trades: 1 },
      ],
      net: -10,
    },
    { arm: "pm", group: null, condors: 2, endings: [{ ending: "stopped", trades: 2 }], net: null },
    { arm: "control", group: "control", condors: 1200, endings: [{ ending: "expired", trades: 1200 }], net: 2400 },
    { arm: "advised:old-one", group: "advised", condors: 9, endings: [{ ending: "expired", trades: 9 }], net: 9 },
  ],
  open: 0,
  stops: [stop("a", 450), stop("b", -300)],
  total: { stops: 2, saved: 1, sessions: 1, paid: -600, held: -750, diff: 150 },
  perStop: null,
  stopArms: [
    { arm: "pm", group: null, stops: 2, saved: 1, sessions: 1, paid: -600, held: -750, diff: 150 },
    { arm: "advised:old-one", group: "advised", stops: 7, saved: 1, sessions: 3, paid: -900, held: -200, diff: -700 },
  ],
  waiting: 0,
  unsettled: 0,
  touches: [touch("bp", { worthless: 1, settled: 3 }), touch("pm", { hasStop: true, stopped: 2 })],
  ...o,
});
const html = (el: React.ReactElement) =>
  renderToString(<MemoryRouter initialEntries={["/meic/exits?mode=paper"]}>{el}</MemoryRouter>).replace(/<!-- -->/g, "");
const text = (el: React.ReactElement) =>
  html(el)
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ");
const body = (x: MeicExits, arm: string | null = null, loading = false) => (
  <ExitsBody x={x} arm={arm} onArm={() => undefined} loading={loading} />
);

describe("the arithmetic", () => {
  it("draws a bar a stop, and past the most it draws, the average of neighbors, every stop once", () => {
    expect(stopBars([stop("a", 5), stop("b", -5)]).map((b) => b.diff)).toEqual([5, -5]);
    const many = Array.from({ length: 7 }, (_, i) => stop(String(i), 60 - i * 10));
    const bars = stopBars(many, 3);
    expect(bars.map((b) => b.stops.length)).toEqual([2, 2, 3]);
    expect(bars.map((b) => b.diff)).toEqual([55, 35, 10]);
  });
  it("takes three from each end, and all of six or fewer once", () => {
    const ids = (n: number) => extremes(Array.from({ length: n }, (_, i) => stop(String(i), -i))).map((s) => s.id);
    expect(ids(6)).toEqual(["0", "1", "2", "3", "4", "5"]);
    expect(ids(4)).toEqual(["0", "1", "2", "3"]);
    expect(ids(9)).toEqual(["0", "1", "2", "6", "7", "8"]);
  });
  it("has a reading only when the interval leaves zero out", () => {
    expect(noReading(null)).toBe(true);
    expect(noReading({ mean: 5, ci95: [-1, 11] })).toBe(true);
    expect(noReading({ mean: 5, ci95: [1, 9] })).toBe(false);
    expect(noReading({ mean: -5, ci95: [-9, -1] })).toBe(false);
  });
  it("adds touches up by whether the arm has a stop", () => {
    const t = exits().touches;
    expect(touchSum(t, false)).toEqual({ worthless: 1, settled: 3, stopped: 0, early: 0, sides: 4 });
    expect(touchSum(t, true).stopped).toBe(2);
  });
  it("lists every hour between the first and the last, with what was seen at the close in the last one", () => {
    const rows = byHour({
      touches: [touch("bp", { hours: [{ hour: 12, n: 2 }] })],
      stops: [stop("a", 1), stop("b", 1, { at: "2026-12-09 16:00:04-05:00" }), stop("c", 1, { at: null })],
    });
    expect(rows).toEqual([
      { hour: 12, touched: 2, stopped: 0 },
      { hour: 13, touched: 0, stopped: 0 },
      { hour: 14, touched: 0, stopped: 1 },
      { hour: 15, touched: 0, stopped: 1 },
    ]);
  });
});

describe("the tab", () => {
  it("gives each arm its shares and net per condor, and folds past studies until one is picked", () => {
    const all = text(body(exits()));
    expect(all).toContain("bp 4 75% 25% – -$2.50");
    expect(all).toContain("pm 2 – – 100% n/r");
    expect(all).toContain("control 1,200 100% – – +$2.00");
    expect(all).toContain("1 past study");
    expect(all).not.toContain("old-one 9 100%");
    expect(text(body(exits(), "advised:old-one"))).toContain("old-one 9 100%");
  });
  it("sets the stops against holding, and says there is no reading without an interval", () => {
    const all = text(body(exits()));
    expect(all).toContain("+$150.00 against holding 1 of 2 stops cost less than the settlement would have");
    expect(all).toContain("Paid at the stops -$600.00 Holding them would have cost -$750.00 Difference, before fees +$150.00");
    expect(all).toContain("Too few sessions for an interval");
    expect(all).toContain("no reading yet");
    expect(text(body(exits({ perStop: { mean: 75, ci95: [20, 130] } })))).not.toContain("no reading yet");
  });
  it("marks a set-apart arm in the table of stops", () => {
    expect(text(body(exits()))).toContain("old-one past study, set apart 7 1 -$900.00 -$200.00 -$700.00");
  });
  it("never shows the last arm's figures under the one just picked", () => {
    const wait = text(body(exits(), "bp", true));
    expect(wait).toContain("bp 4 75%");
    expect(wait).not.toContain("against holding");
    expect(wait).not.toContain("bp's");
    expect(text(body(exits(), "bp"))).toContain("Did bp's stops pay?");
  });
  it("links the stopped trades to their own days, and a stop to its trade", () => {
    const all = html(body(exits({ stops: [stop("a", 450), stop("b", -300, { tradeDate: "2026-11-20" })] })));
    expect(all).toContain("/meic/history?mode=paper&amp;from=2026-11-20&amp;to=2026-12-09&amp;ending=stopped");
    expect(all).toContain("/meic/history?mode=paper&amp;from=2026-12-09&amp;to=2026-12-09&amp;trade=a");
  });
  it("opens the closed trades on the ending its link names, and on none it does not know", () => {
    const Probe = () => <i>{useClosedTable("paper", { day: null, symbol: null, profile: null, era: null }).ending ?? "all"}</i>;
    const at = (q: string) =>
      renderToString(
        <MemoryRouter initialEntries={[`/meic/history${q}`]}>
          <Probe />
        </MemoryRouter>,
      );
    expect(at("?ending=stopped")).toBe("<i>stopped</i>");
    expect(at("?ending=nonsense")).toBe("<i>all</i>");
    expect(at("")).toBe("<i>all</i>");
  });
  it("says why there is nothing to compare", () => {
    expect(noStopsWords({ waiting: 2, unsettled: 1 }).title).toBe("2 sides stopped today");
    expect(noStopsWords({ waiting: 0, unsettled: 1 }).title).toBe("Nothing to compare with");
    expect(noStopsWords({ waiting: 0, unsettled: 0 }).title).toBe("No side was stopped");
    const none = exits({ stops: [], total: { stops: 0, saved: 0, sessions: 0, paid: 0, held: 0, diff: 0 }, stopArms: [] });
    expect(text(body(none))).toContain("No side was stopped");
    expect(text(body(none))).not.toContain("Which stops made the difference?");
  });
  it("draws one line where nothing closed", () => {
    const empty = text(body(exits({ arms: [], stops: [], stopArms: [], touches: [] })));
    expect(empty).toContain("no condor has closed in this window");
    expect(empty).not.toContain("Did the stops pay?");
  });
});

describe("where two arms agree, on the attempts tab", () => {
  const data = (rates: number[]): MeicDivergence =>
    ({
      date: "2026-12-09",
      ticks: 300,
      allAgreeRatePct: 11,
      outcomes: [],
      pairs: rates.map((r, i) => ({ arms: `a vs ${String(i)}`, ticks: 300, agreementRatePct: r })),
    }) as unknown as MeicDivergence;
  it("puts the most alike first, counts the ones at 80% or over, and folds the rest", () => {
    const t = text(<AgreementCard data={data([20, 100, 80, 79.9, 5, 6, 7])} />);
    expect(t).toContain("2 too alike");
    expect(t.indexOf("a vs 1")).toBeLessThan(t.indexOf("a vs 2"));
    expect(t).toMatch(/1 more pair(?!s)/);
    expect(t).not.toContain("a vs 4");
  });
});

import { describe, it, expect, vi, beforeEach } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { NAV_DECL } from "../src/lightbox/navGroups";
import type { MeicSummarySlice } from "@console/shared";

/**
 * The today tab reads `useMeicSummary`, the one-read endpoint (readers/meic.ts, "The summary slide's one
 * read"). The tests mock that hook and render to a string, and pin what the page promises:
 *
 *   - the payload's own figures reach the page verbatim, and the money column adds up;
 *   - a figure the ledger cannot give reads n/r, never zero;
 *   - the head card holds every control in every state, an error and an empty window included.
 */

const { useMeicSummaryMock } = vi.hoisted(() => ({ useMeicSummaryMock: vi.fn() }));
vi.mock("../src/lib/api", async (original) => ({
  ...(await original<typeof import("../src/lib/api")>()),
  useMeicSummary: useMeicSummaryMock,
}));

const { MeicSummary, openSuffix, columnShort, dayLabel, leadingArms, windowWords } = await import("../src/pages/Meic/SummarySlide");
const { etToday } = await import("../src/components/table/DateRange");

const html = (node: React.ReactElement) =>
  renderToString(node)
    .replace(/<!--\s*-->/g, "")
    .replace(/&#x27;/g, "'");

/** The page's TEXT as a reader sees it — tags stripped, for assertions that span inline elements.
 *  Takes the RENDERED string (from html() or render()), not an element. */
const text = (page: string) => page.replace(/<[^>]+>/g, "");

/** The slide reads ?range= off the URL now — render inside a router with the URL stated. */
function render(url: string, node: React.ReactElement): string {
  return html(<MemoryRouter initialEntries={[url]}>{node}</MemoryRouter>);
}

const PROPS = {
  mode: "paper" as const,
  onMode: () => {},
  day: null,
  onDay: () => {},
  sessions: ["2026-10-09", "2026-10-08", "2026-10-07"],
  session: "2026-10-09",
  onDayStep: () => {},
  pickers: <span>the pickers</span>,
  integrity: <p>the breaks</p>,
};

function slice(over: Partial<MeicSummarySlice> = {}): MeicSummarySlice {
  return {
    mode: "paper",
    window: { from: "2026-10-09", to: "2026-10-09", label: "day" },
    era: null,
    hero: {
      trades: 10,
      sessions: 1,
      gross: 1938.75,
      fees: 512.87,
      settlement: 24,
      slippage: 0,
      net: 1401.88,
      credit: 2278.75,
      winPct: 80,
      wins: 8,
      daysWon: 1,
      daysLost: 0,
      openTrades: 0,
      openRisk: 0,
      feesMissing: 0,
      shape: { median: 150, avgWin: 200, avgLoss: -158, worst: -158, n: 10, mean: 140.19, ci95: [61.5, 218.88] },
    },
    capturePct: 50,
    captureRawPct: 72.3,
    returnOnRisk: { capitalAtRisk: 7561.25, rorPct: 18.5, rorRawPct: 18.5404, coverage: "10/10" },
    legs: [
      { side: "put", credit: 1200, expired: 9, stopped: 1, settled: 0, other: 0, stopCost: 150, settleCost: 0, paidBack: 150 },
      { side: "call", credit: 1078.75, expired: 9, stopped: 0, settled: 1, other: 0, stopCost: 0, settleCost: 190, paidBack: 190 },
    ],
    exits: { premium: 2278.75, stops: 150, settled: 190, early: 0, earlyTrades: 0 },
    pairs: { trades: 10, clean: 9, cleanPct: 90, doubleStopPct: 0, breakevenBarPct: 26.5 },
    entryTime: [
      { hour: "9", label: "09:00-10:00", offSession: false, net: 900, count: 6, avg: 150, winPct: 83.3 },
      { hour: "10", label: "10:00-11:00", offSession: false, net: 501.88, count: 4, avg: 125.47, winPct: 50 },
    ],
    evaluations: {
      evaluated: 772,
      filled: 10,
      refused: 762,
      outcomes: [
        { outcome: "window_blocked", n: 640, dominantDetail: "outside_entry_window" },
        { outcome: "gate_blocked", n: 80, dominantDetail: "max_open_bp_reached" },
        { outcome: "cadence_blocked", n: 42, dominantDetail: "entry_spacing_wait" },
      ],
      market: { gexNegPct: 61.4, medianIvRank: 0.38, quality: "normal" },
    },
    arms: [
      { arm: "control", symbol: "SPX", evaluated: 386, filled: 9, refused: 377, dominant: "window_blocked", net: 1231.27 },
      { arm: "bp-1000", symbol: "SPX", evaluated: 386, filled: 1, refused: 385, dominant: "gate_blocked", net: 170.61 },
    ],
    delta: [
      { bucket: "0.10-0.15", trades: 4, winPct: 75, avgNet: 310.5 },
      { bucket: "0.15-0.20", trades: 6, winPct: 83.3, avgNet: 32.1 },
    ],
    wing: [{ bucket: "50-wide", trades: 10, winPct: 80, avgNet: 140.2 }],
    weekday: [{ bucket: "Fri", trades: 10, winPct: 80, avgNet: 140.2 }],
    ...over,
  };
}

/** The hook's answer: a payload, or none in one of its states. */
const answer = (data: MeicSummarySlice | null | undefined, over = {}) =>
  useMeicSummaryMock.mockReturnValue({ data, isLoading: false, isError: false, error: null, ...over });

beforeEach(() => {
  useMeicSummaryMock.mockReset();
  answer(slice());
});

const page = (props = {}, url = "/") => render(url, <MeicSummary {...PROPS} {...props} />);
const words = (props = {}, url = "/") => text(page(props, url));
/** One card's words, by its title: from its heading to the next card's. */
function card(title: string, props = {}, url = "/"): string {
  const parts = page(props, url).split("<h2>");
  const found = parts.find((p) => p.startsWith(`${title}</h2>`));
  if (found === undefined) throw new Error(`no card ${title}`);
  return text(found);
}

describe("the head card", () => {
  it("holds the ledger, the range, the session, the pickers and the caveats", () => {
    const html = page();
    expect(html).toMatch(/aria-pressed="true"[^>]*>Paper</);
    expect(html).toMatch(/aria-pressed="false"[^>]*>Live</);
    for (const r of ["day", "week", "month", "year", "all"]) expect(html).toContain(`>${r}</button>`);
    expect(text(html)).toContain("the pickers");
    expect(text(html)).toContain("no tested edge");
    expect(text(html)).toContain("measurement integrity");
    expect(text(html)).not.toContain("the breaks"); // shut until asked for
  });

  it("offers the sessions, the latest first and once", () => {
    const options = [...page().matchAll(/<option value="([^"]*)"[^>]*>([^<]*)</g)].map((m) => [m[1], m[2]]);
    expect(options).toEqual([
      ["", dayLabel("2026-10-09")],
      ["2026-10-08", dayLabel("2026-10-08")],
      ["2026-10-07", dayLabel("2026-10-07")],
    ]);
  });

  it("says when the latest session is not today, and not when a session was picked", () => {
    expect(words()).toContain("Nothing traded today");
    expect(words({ day: "2026-10-09" })).not.toContain("Nothing traded today");
  });

  it("names a wider window in words and steps no day in it", () => {
    answer(slice({ window: { from: "2026-10-05", to: "2026-10-11", label: "week of 2026-10-05" } }));
    const html = page({}, "/?range=week");
    expect(text(html)).toContain(windowWords("week of 2026-10-05"));
    expect(html).not.toContain('aria-label="previous day"');
    expect(html).toContain('aria-label="session"'); // the week is the one holding it, so it is picked here too
    expect(page({}, "/?range=all")).not.toContain('aria-label="session"');
    expect(windowWords("month of 2026-10")).toBe("October 2026");
    expect(windowWords("week of 2026-10-05")).toMatch(/^Week of Oct 5/);
    expect(windowWords("all time")).toBe("All time");
  });

  it("gives a day its year only when it is not this one", () => {
    expect(dayLabel("2026-10-09", "2026-12-25")).toBe("Fri, Oct 9");
    expect(dayLabel("2026-10-09", "2027-01-04")).toBe("Fri, Oct 9, 2026");
  });

  it("cannot step with no sessions to step through", () => {
    expect(page({ sessions: [], session: null })).toMatch(/aria-label="previous day" disabled=""/);
  });

  it("stands in every state, so a window that reads nothing can be left", () => {
    answer(undefined, { isError: true, error: new Error("HTTP 503") });
    expect(words()).toContain("the summary read failed: HTTP 503");
    expect(words()).toContain("the pickers");
    expect(words()).not.toContain("no rows in this window");
    answer(null);
    expect(words()).toContain("no rows in this window");
    expect(words()).toContain("the pickers");
    expect(words()).not.toContain("Net and costs");
    answer(undefined, { isLoading: true });
    expect(words()).toContain("loading");
    expect(words()).not.toContain("no rows in this window");
  });
});

describe("the read", () => {
  it("takes the page's mode, scope and day, and the range off the URL", () => {
    page({ mode: "live", day: "2026-10-08", scope: { profile: "pm-200", symbol: "SPX", era: "advisor" } }, "/?range=week");
    expect(useMeicSummaryMock.mock.calls[0]![0]).toEqual({
      mode: "live",
      symbol: "SPX",
      profile: "pm-200",
      era: "advisor",
      day: "2026-10-08",
      range: "week",
    });
  });

  it("falls through to the day on a range it does not know", () => {
    page({}, "/?range=fortnight");
    expect(useMeicSummaryMock.mock.calls[0]![0].range).toBe("day");
  });
});

describe("net and costs", () => {
  /** The money column, label then figure, as the page prints it. */
  const column = () => [...page().matchAll(/<div[^>]*><dt>([^<]*)<\/dt><dd>(.*?)<\/dd><\/div>/g)].map((m) => [m[1]!, text(m[2]!)] as const);
  const figure = (label: string) => column().find(([k]) => k === label)?.[1];
  const cents = (v: string) => Math.round(Number(v.replace(/[$,+]/g, "")) * 100);

  it("walks from premium sold to the net, and the rows add up", () => {
    const c = column();
    const at = (label: string) => c.findIndex(([k]) => k === label);
    const order = ["Premium sold", "Stopped legs bought back", "Settled in the money", "Gross", "Fees", "Settlement fees", "Net"];
    expect(order.map(at)).toEqual([...order.map(at)].sort((a, b) => a - b));
    expect(figure("Settled in the money")).toBe("-$190.00");
    const sum = (...labels: string[]) => labels.reduce((n, l) => n + cents(figure(l)!), 0);
    expect(sum("Premium sold", "Stopped legs bought back", "Settled in the money")).toBe(cents(figure("Gross")!));
    expect(sum("Gross", "Fees", "Settlement fees")).toBe(cents(figure("Net")!));
  });

  it("gives closing early its own line only when a condor was", () => {
    expect(figure("Closed early")).toBeUndefined();
    answer(slice({ exits: { premium: 2278.75, stops: 150, settled: 130, early: 60, earlyTrades: 1 } }));
    expect(figure("Closed early")).toBe("-$60.00");
  });

  it("states the interval, the wins and the rates, unclamped", () => {
    const c = card("Net and costs");
    expect(c).toContain("+$1,401.88 net");
    expect(c).toContain("8 of 10 condors won, after every cost");
    expect(page()).toContain('aria-label="net per condor +$140.19, 95% interval +$61.50 to +$218.88"');
    expect(figure("Return on risk")).toBe("18.5%");
    expect(figure("Premium kept")).toBe("72.3%");
    expect(figure("Fee drag")).toBe("22.5%");
    expect(figure("Still open")).toBe("none");
    expect(c).toContain("slippage $0.00, in the fills");
  });

  it("counts the sessions up over a window of several", () => {
    answer(slice({ hero: { ...slice().hero, sessions: 3, daysWon: 1 } }));
    expect(card("Net and costs")).toContain("1 of 3 sessions up");
  });

  it("a net over condors whose fees were never recorded is n/r, never gross less $0", () => {
    answer(
      slice({
        hero: { ...slice().hero, net: null, winPct: null, feesMissing: 2, shape: undefined },
        captureRawPct: null,
        returnOnRisk: { capitalAtRisk: 7561.25, rorPct: null, rorRawPct: null, coverage: "10/10" },
      }),
    );
    expect(card("Net and costs")).toContain("fees not recorded on 2 of 10 condors");
    for (const label of ["Fees", "Settlement fees", "Net", "Return on risk", "Premium kept", "Fee drag"]) {
      expect([label, figure(label)]).toEqual([label, "n/r"]);
    }
    expect(figure("Gross")).toBe("+$1,938.75");
  });

  it("says where settlement fees are when their split was never recorded", () => {
    answer(slice({ hero: { ...slice().hero, settlement: null } }));
    expect(figure("Settlement fees")).toBe("n/r");
    expect(figure("Fees, settlement included")).toBe("-$512.87");
  });

  it("marks what is held while its close is ahead", () => {
    const today = etToday();
    const mark = { value: -310.5, at: "2026-10-09T17:05:00.000Z", unmarked: 0, basis: "" };
    answer(
      slice({
        hero: { ...slice().hero, openTrades: 2, openRisk: 820, openMark: mark },
        window: { from: today, to: today, label: "day" },
      }),
    );
    expect(card("Net and costs")).toContain("2 open, settling at the close");
    expect(card("Net and costs")).toContain("marked 13:05");
    expect(figure("Open, marked")).toBe("-$310.50");
    expect(figure("Marked net")).toBe("+$1,091.38");
    // A stopped side is in the net and in the mark: counted once.
    answer(
      slice({
        hero: { ...slice().hero, openTrades: 2, openRisk: 820, openMark: { ...mark, booked: -45 } },
        window: { from: today, to: today, label: "day" },
      }),
    );
    expect(figure("Marked net")).toBe("+$1,136.38");
  });

  it("reads n/r with a held condor it could not mark, and shows the risk of one it does not mark", () => {
    answer(slice({ hero: { ...slice().hero, openTrades: 3, openMark: { value: null, at: null, unmarked: 1, basis: "" } } }));
    expect(card("Net and costs")).toContain("1 of 3 condors held could not be marked");
    expect(figure("Marked net")).toBe("n/r");
    answer(slice({ hero: { ...slice().hero, openTrades: 2, openRisk: 820, openMark: null } }));
    expect(figure("Open risk")).toBe("$820.00");
    expect(figure("Marked net")).toBeUndefined();
    expect(card("Net and costs")).toContain("2 still open"); // the fixture's session is past
    expect(openSuffix(1, "2026-10-09", "2026-10-10")).toBe("1 still open");
    expect(openSuffix(1, "2026-10-10", "2026-10-10")).toBe("1 open, settling at the close");
  });

  it("links to the trades, positions and attempts behind it, with their counts", () => {
    const html = page();
    for (const to of ["/meic/history", "/meic/positions", "/meic/attempts"]) expect(html).toContain(`href="${to}"`);
    expect(card("Net and costs")).toContain("Closed trades 10");
    expect(card("Net and costs")).toContain("Every attempt 772");
    // Those tabs read one session: a week's count is not what they list.
    answer(slice({ window: { from: "2026-10-05", to: "2026-10-11", label: "week of 2026-10-05" } }));
    expect(card("Net and costs")).not.toContain("Closed trades 10");
  });
});

describe("a window with nothing closed", () => {
  const none = {
    ...slice().hero,
    trades: 0,
    sessions: 0,
    gross: 0,
    fees: 0,
    settlement: 0,
    net: 0,
    credit: 0,
    wins: 0,
    winPct: null,
    shape: undefined,
  };
  const today = etToday();

  it("says so and keeps only the refusals, waiting while a close is ahead", () => {
    answer(slice({ hero: none, window: { from: today, to: today, label: "day" } }));
    const w = words({ scope: { profile: "pm-200" } });
    expect(w).toContain("No closes");
    expect(w).toContain("The figures fill in when pm-200 settles a condor.");
    expect(w).not.toContain("Premium sold"); // no column over nothing: "net $0.00" would read as broke even
    for (const c of ["By arm", "By entry time", "Leg outcomes"]) expect(w).not.toContain(c);
    expect(card("Entries refused")).toContain("10 of 772 evaluations filled");
  });

  it("does not wait on a window that is over", () => {
    answer(slice({ hero: none }));
    expect(words()).toContain("Nothing closed in this window.");
    expect(words()).not.toContain("fill in when");
  });

  it("keeps every card while condors are held", () => {
    answer(slice({ hero: { ...none, openTrades: 2, openRisk: 820 } }));
    for (const c of ["By arm", "By entry time", "Leg outcomes"]) expect(words()).toContain(c);
  });

  it("keeps the by-arm card when only the set-apart arms traded", () => {
    answer(slice({ hero: none, setApart: [{ group: "control", arms: 1, trades: 9, net: 1231.27 }] }));
    expect(card("By arm")).toContain("control +$1,231.27 on 9 trades");
  });
});

describe("by arm", () => {
  const row = (arm: string, net: number | null, symbol = "SPX") => ({
    arm,
    symbol,
    evaluated: 386,
    filled: 9,
    refused: 377,
    dominant: "window_blocked",
    net,
  });

  it("names each arm, its fills, its main refusal and its net, with the set-apart ones last and barless", () => {
    const c = card("By arm");
    expect(c.indexOf("bp-1000")).toBeLessThan(c.indexOf("control"));
    expect(c).toContain("1 of 386gate");
    expect(c).toContain("+$170.61");
    expect(c).toContain("+$1,231.27");
    expect(page()).toContain('href="/meic/arm/bp-1000"');
    const control = page().match(/<tr class="is-apart">.*?<\/tr>/s)![0];
    expect(control).toContain("set apart");
    expect(control).not.toContain("mt-zero");
  });

  it("reads n/r where one of an arm's condors has no fees recorded", () => {
    answer(
      slice({ arms: [row("bp-1000", 170.61), row("control", null)], setApart: [{ group: "control", arms: 1, trades: 9, net: null }] }),
    );
    expect(page().match(/<tr class="is-apart">.*?<\/tr>/s)![0]).toMatch(/mt-arm-net"><span class="muted">n\/r</);
    expect(card("By arm")).toContain("control n/r on 9 trades");
  });

  it("names the symbol only when there is more than one", () => {
    expect(card("By arm")).not.toContain("SPX");
    answer(slice({ arms: [row("bp-1000", 170.61), row("bp-1000", 12, "XSP")] }));
    expect(card("By arm")).toContain("XSP");
  });

  it("cuts a long list by the size of the net, so a cut cannot hide the losses", () => {
    const rows = [...[500, 40, 30, 20, 10, 5, 4, 3, 2].map((n, i) => row(`a${i}`, n)), row("big-loss", -9000), row("control", 7)];
    const kept = leadingArms(rows).map((a) => a.arm);
    expect(kept).toHaveLength(8);
    expect(kept.slice(-2)).toEqual(["big-loss", "control"]);
    expect(leadingArms(rows.slice(0, 8))).toHaveLength(8);
    expect(leadingArms(rows, "a8").map((a) => a.arm)).toContain("a8"); // the picked arm is never cut
    answer(slice({ arms: rows }));
    expect(card("By arm")).toContain("3 more rows");
  });
});

describe("by entry time", () => {
  it("draws net per condor by hour, with the count and the total one press away", () => {
    const c = card("By entry time");
    expect(c).toContain("+$150.00");
    expect(c).toContain("09:006 condors");
    expect(page()).toContain('title="09:00-10:00 · +$150.00 a condor, +$900.00 in total, 83% won · 6 condors"');
  });

  it("a condor without recorded fees reads n/r and draws no bar (#1829)", () => {
    const base = slice();
    answer(slice({ entryTime: [{ ...base.entryTime[0]!, net: null, avg: null, winPct: null }, base.entryTime[1]!] }));
    expect(page()).toContain('title="09:00-10:00 · n/r: fees not recorded on a condor here · 6 condors"');
    expect(page()).toMatch(/<div class="mt-col-up"><span class="mt-col-v muted">n\/r<\/span><\/div>/);
    expect(card("By entry time")).toContain("+$125.47");
  });

  it("an hour whose condors are all still open reads open, not $0.00", () => {
    const base = slice().entryTime;
    answer(slice({ entryTime: [base[0]!, { ...base[1]!, net: 0, avg: null, winPct: null }] }));
    expect(card("By entry time")).toContain("open10:00");
    expect(card("By entry time")).not.toContain("$0.00");
  });

  it("draws a loss under the line, as far as it lost on the gains' own scale", () => {
    const base = slice().entryTime[0]!;
    answer(
      slice({
        entryTime: [
          { ...base, avg: 100 },
          { ...base, hour: "10", avg: -50 },
        ],
      }),
    );
    const [up, down] = [
      /mt-col-up">(?:(?!<\/div>).)*height:(\d+)px/.exec(page())![1],
      /mt-col-down"><i style="height:(\d+)px/.exec(page())![1],
    ];
    expect(Number(up) / Number(down)).toBeCloseTo(2, 1);
  });

  it("shortens a figure for a phone without rounding it to nothing", () => {
    expect(columnShort(1234.56, 5)).toBe("+$1,235");
    expect(columnShort(-1234.56, 6)).toBe("-$1.2K");
    expect(columnShort(-123_456.78, 5)).toBe("-$123K");
    expect(columnShort(-0.34, 5)).toBe("-$0.34");
    expect(columnShort(-88.4, 5)).toBe("-$88");
  });
});

describe("wing, delta and weekday", () => {
  const week = { from: "2026-10-05", to: "2026-10-11", label: "week of 2026-10-05" };

  it("show for a window wider than a day only", () => {
    expect(words()).not.toContain("By wing width");
    answer(slice({ window: week }));
    expect(card("By short-call delta")).toContain("0.10-0.154 condors, 75% won");
    expect(card("By weekday")).toContain("+$140.20");
  });

  it("list the wings by width, not by the first digit", () => {
    const wing = ["10-wide", "2-wide", "5-wide"].map((bucket) => ({ bucket, trades: 1, winPct: 0, avgNet: 1 }));
    answer(slice({ window: week, wing }));
    const c = card("By wing width");
    expect(c.indexOf("2-wide")).toBeLessThan(c.indexOf("5-wide"));
    expect(c.indexOf("5-wide")).toBeLessThan(c.indexOf("10-wide"));
  });

  it("a bucket with a condor without recorded fees reads n/r; a day that did not trade has no figure", () => {
    answer(
      slice({
        window: week,
        weekday: [
          { bucket: "Thu", trades: 0, winPct: null, avgNet: null },
          { bucket: "Fri", trades: 10, winPct: null, avgNet: null },
        ],
      }),
    );
    expect(page()).toContain('title="Fri · n/r: fees not recorded on a condor here · 10 condors"');
    expect(card("By weekday")).toContain("—Thu0 condors");
    expect(card("By weekday")).not.toContain("$0.00");
  });
});

describe("how the legs ended", () => {
  it("counts each side's endings and what they cost", () => {
    const c = card("Leg outcomes");
    expect(c).toContain("Put side 9 worthless, 1 stopped");
    expect(c).toContain("Call side 9 worthless, 1 settled");
    expect(c).toContain("Paid back-$190.00");
    expect(page()).toContain('title="stops $0.00, settled in the money $190.00"');
    expect(c).not.toContain("closed early");
  });

  it("names a side closed early, and puts it in the legend", () => {
    const legs = slice().legs.map((l) => ({ ...l, expired: l.expired - 2, other: 2 }));
    answer(slice({ legs }));
    expect(card("Leg outcomes")).toContain("settled in the moneyclosed early");
    expect(card("Leg outcomes")).toContain("7 worthless, 1 stopped, 2 closed early");
    expect(card("Leg outcomes")).toContain("Paid back at stops and settlement"); // what closing early cost is not on record by side
  });

  it("an older server's payload has no cost to state", () => {
    answer(slice({ exits: undefined, legs: slice().legs.map(({ settleCost: _s, paidBack: _p, ...l }) => l) }));
    expect(card("Leg outcomes")).toContain("Paid backn/r");
    expect(card("Net and costs")).not.toContain("Settled in the money");
  });
});

describe("entries refused", () => {
  it("ranks the refusals and says what most of a mixed one was", () => {
    const c = card("Entries refused");
    expect(c).toContain("762 refused");
    expect(c).toContain("10 of 772 evaluations filled");
    expect(c.indexOf("Outside the entry window")).toBeLessThan(c.indexOf("Stopped by a gate"));
    expect(c.indexOf("Stopped by a gate")).toBeLessThan(c.indexOf("Waiting between entries"));
    expect(c).toContain("mostly max open bp reached");
    expect(c).not.toContain("mostly outside entry window"); // the outcome's own words say it
    expect(c).toContain("Negative gamma at refusal61%");
    expect(c).toContain("Median IV rank at refusal0.38");
  });

  it("ranks by count whatever order the reader sends", () => {
    const ev = slice().evaluations;
    answer(slice({ evaluations: { ...ev, outcomes: [...ev.outcomes].reverse() } }));
    const c = card("Entries refused");
    expect(c.indexOf("Outside the entry window")).toBeLessThan(c.indexOf("Waiting between entries"));
  });
});

describe("the nav", () => {
  it("still pins the summary slide in MEIC's today group", () => {
    expect(NAV_DECL.meic.groups.find((g) => g.label === "today")?.ids).toContain("summary");
  });
});

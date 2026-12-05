import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { IncomeListPayload, IncomeListRow, SkateBandRead, SkateLeg, SkatePayload, SkateRow } from "@console/shared";
import { skateLens } from "../src/pages/Screeners/skateRows";
import { writePref } from "../src/lib/prefs";

/**
 * The income list's skate lens (#994): a list row the same session's skate run has a strike for gets
 * that strike's line, under the row and outside its button; a row the run measured with nothing passing
 * says so; a row the run never measured, or a run from another session, adds nothing. Every figure and
 * both markers are the run's: the lens words them and never re-derives them.
 */

function leg(over: Partial<SkateLeg> = {}): SkateLeg {
  return {
    expiry: "2026-10-30",
    days: 10,
    role: "pick",
    option: "X",
    sameBand: false,
    strike: 95,
    offset: 0.004,
    outsideGrid: false,
    quote: { bid: 0.4, ask: 0.45, volume: 40, openInterest: 900 },
    mid: 0.425,
    iv: 0.3,
    delta: -0.08,
    impliedSkate: 0.88,
    skate: 0.91,
    skateRecent: 0.9,
    gap: 0.03,
    yieldBid: 0.12,
    yieldMid: 0.13,
    perDayBid: 3.91,
    testedPerCycle: 0.1,
    testedPerMonth: 0.11,
    feeOpen: 1.14,
    netPremiumBid: 38.86,
    netYieldBid: 0.118,
    historyWindows: 2772,
    historyWindowsRecent: 750,
    hard: true,
    soft: { skate: true, skateRecent: true, yield: true, all: true },
    ...over,
  }; // fmt: skip
}

function band(pick: Partial<SkateLeg> | null): SkateBandRead {
  if (pick === null) return { best: null, pick: null };
  const l = leg(pick);
  return { best: { expiry: l.expiry, strike: l.strike, perDayBid: l.perDayBid, skate: l.skate, monthly: null, vsMonthly: null }, pick: l };
}

function srow(
  symbol: string,
  fixed: SkateBandRead,
  byExpiry: SkateBandRead,
  bothSides: SkateRow["bothSides"] = { fixed: false, byExpiry: false },
): SkateRow {
  return {
    symbol,
    side: "P",
    spot: 100,
    fund: false,
    earnings: "2027-01-28",
    divYield: 0,
    stage: 2,
    monthly: null,
    bands: { fixed, byExpiry },
    bothSides,
  };
}

// BOTH: the run's flag says both sides on the fixed band, though no call of BOTH is in the run at all,
// so a lens that worked the marker out from the name's other side could never show it.
const skateRows: SkateRow[] = [
  srow("PICK", band({ strike: 95 }), band({ strike: 93, expiry: "2026-11-06", days: 17, perDayBid: 2.5 })),
  srow("BOTH", band({ strike: 47, soft: { skate: true, skateRecent: false, yield: true, all: false } }), band(null), {
    fixed: true,
    byExpiry: false,
  }),
  srow("NONE", band({ hard: false }), band(null)),
  srow("ELSEWHERE", band({ strike: 10 }), band(null)),
];

function skatePayload(day: string, rows: SkateRow[] = skateRows): SkatePayload {
  return {
    status: "ok",
    day,
    days: [day],
    run: "1505",
    runs: ["1505"],
    measuredAt: "2026-10-20T19:05:01+00:00",
    bandDay: "2026-10-17",
    complete: true,
    problem: null,
    config: {
      haircut: 0.75,
      byExpiry: [[14, 0.65]],
      hard: { minOpenInterest: 100, maxSpreadPct: 0.1, maxSpreadAbs: 0.05 },
      soft: { skate: 0.84, skateRecent: 0.8, yield: 0.06 },
      stageTwo: 60,
      monthDays: 35,
    },
    rows,
  }; // fmt: skip
}

function irow(symbol: string): IncomeListRow {
  return {
    symbol,
    type: "Stock",
    spot: 100,
    expiry: "2026-12-18",
    dte: 59,
    window: null,
    strike: 88,
    delta: -0.16,
    iv: 0.3,
    bid: 1.2,
    ask: 1.3,
    mid: 1.25,
    working: 1.225,
    premium: 122.5,
    returnFraction: 0.0139,
    annualFraction: 0.0861,
    distanceFraction: -0.12,
    openInterest: 900,
    volume: 40,
    passes: true,
    quiet: false,
    earnings: "clear",
    earningsDate: "2027-01-28",
    earningsEstimated: false,
    exDividendInTrade: null,
    exDividend: null,
    exDividendDate: null,
    leveraged: null,
    fit: null,
    fair: null,
  }; // fmt: skip
}

const list: IncomeListPayload = {
  list: "short-puts",
  day: "2026-10-20",
  days: ["2026-10-20"],
  builtAt: "b",
  chainTakenAt: "2026-10-20T18:45:00Z",
  chainComplete: true,
  chainProblem: null,
  names: 4,
  dropped: {},
  targetDelta: 0.16,
  rows: ["PICK", "BOTH", "NONE", "UNMEASURED"].map(irow),
  fitBasis: null,
}; // fmt: skip

let skate: SkatePayload | undefined;
vi.mock("../src/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../src/lib/api")>()),
  useIncomeList: () => ({ data: list, isLoading: false, isError: false }),
  useSkate: () => ({ data: skate, isLoading: false, isError: false }),
}));

const { OwnListTab } = await import("../src/pages/Screeners/OwnListTab");

function render(url = "/screeners/income?premium=0"): string {
  // `&view=rows` in a test url asks for the rows view, which the tab keeps as a preference.
  const rows = url.includes("view=rows");
  void writePref("view.income-short-puts", rows ? "rows" : undefined);
  try {
    return renderToString(
      <MemoryRouter initialEntries={[url]}>
        <OwnListTab list="short-puts" />
      </MemoryRouter>,
    ).replace(/<!-- -->/g, "");
  } finally {
    void writePref("view.income-short-puts", undefined);
  }
}

/** One list item of the rows view, by symbol. */
function item(html: string, symbol: string): string {
  const at = html.indexOf(`<span class="tr-sym">${symbol}`);
  expect(at, `no row for ${symbol}`).toBeGreaterThan(-1);
  const next = html.indexOf('role="listitem"', at);
  return html.slice(at, next === -1 ? undefined : next);
}

describe("skateLens", () => {
  it("keys one side's names to the band's pick, or none when nothing passed the hard filters", () => {
    const lens = skateLens(skateRows, "P", "fixed");
    expect(lens.get("PICK")?.kind).toBe("pick");
    expect(lens.get("NONE")?.kind).toBe("none");
    expect(lens.get("UNMEASURED")).toBeUndefined();
    expect(skateLens(skateRows, "C", "fixed").size).toBe(0);
  });
});

describe("the income list's skate line", () => {
  it("adds the band's strike under a row skate has one for, and links into the Skate tab", () => {
    skate = skatePayload("2026-10-20");
    const html = render("/screeners/income?premium=0&view=rows");
    const pick = item(html, "PICK");
    expect(pick).toContain("95P");
    expect(pick).toContain("$3.91 per day on the bid");
    expect(pick).toContain("skated 91.0% of past days");
    expect(pick).toContain("88.0% implied");
    expect(pick).toContain("+3.0 pts");
    expect(pick).toContain(">passes<");
    expect(pick).toContain("/screeners/skate?day=2026-10-20&amp;side=puts&amp;premium=0&amp;q=PICK");
    // The line sits outside the row's button, so it shows before the row is opened.
    expect(pick.indexOf("sk-note")).toBeGreaterThan(pick.indexOf("</button>"));
  });

  it("shows both sides from the run's own flag, never from the name's other side", () => {
    skate = skatePayload("2026-10-20");
    const both = item(render("/screeners/income?premium=0&view=rows"), "BOTH");
    expect(both).toContain(">both sides<");
    expect(both).toContain(">soft miss<");
    expect(item(render("/screeners/income?premium=0&view=rows"), "PICK")).not.toContain("both sides");
  });

  it("says when the run measured a name and no strike passed, and adds nothing for a name it never measured", () => {
    skate = skatePayload("2026-10-20");
    const html = render("/screeners/income?premium=0&view=rows");
    expect(item(html, "NONE")).toContain("no strike in the fixed band passes its hard filters");
    expect(item(html, "UNMEASURED")).not.toContain("sk-note");
    expect(html).toContain("2 shown with a skate strike, 1 measured with none passing");
  });

  it("follows the band the panel picks, and is off when asked", () => {
    skate = skatePayload("2026-10-20");
    expect(item(render("/screeners/income?premium=0&view=rows&skate=by-expiry"), "PICK")).toContain("93P");
    const off = render("/screeners/income?premium=0&view=rows&skate=off");
    expect(off).not.toContain("sk-note");
    expect(off).toContain("no skate line");
  });

  it("counts only the rows on screen, and leaves a missing rate out of the line", () => {
    skate = skatePayload("2026-10-20", [
      srow("PICK", band({ strike: 95, skate: null, gap: null }), band(null)),
      ...skateRows.filter((r) => r.symbol !== "PICK"),
    ]);
    const html = render("/screeners/income?premium=0&view=rows&q=PICK");
    const pick = item(html, "PICK");
    expect(pick).toContain("88.0% implied");
    expect(pick).not.toContain("skated");
    expect(pick).not.toContain("· — ");
    expect(html).toContain("1 shown with a skate strike, 0 measured with none passing");
  });

  it("never blames the list's session for another day's unreadable run", () => {
    skate = { ...skatePayload("2026-10-21"), status: "unreadable" };
    const html = render("/screeners/income?premium=0&view=rows");
    expect(html).not.toContain("would not parse");
    expect(html).toContain("no skate run for 2026-10-20, so no skate lines");
  });

  it("reads only the list's own session: another day's run adds no line and says so", () => {
    skate = skatePayload("2026-10-19");
    const html = render("/screeners/income?premium=0&view=rows");
    expect(html).not.toContain("sk-note");
    expect(html).toContain("no skate run for 2026-10-20, so no skate lines");
  });

  it("puts the chosen band's line on the card and the other band beside it, once each", () => {
    skate = skatePayload("2026-10-20");
    const html = render("/screeners/income?premium=0");
    const card = html.slice(html.indexOf('aria-label="PICK: short put'), html.indexOf('aria-label="UNMEASURED: short put'));
    expect(card).toContain("95P");
    expect(card).toContain("skate · by expiry band");
    expect(card).toContain("93P");
    expect(card).not.toContain("skate · fixed band");
  });
});

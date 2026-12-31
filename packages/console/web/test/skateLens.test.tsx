import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { IncomeListPayload, IncomeListRow, SkateBandRead, SkateLeg, SkatePayload, SkateRow } from "@console/shared";
import { skateLens } from "../src/pages/Screeners/skateRows";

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
    cashNeeded: null,
    trade: null,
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

function render(query = ""): string {
  return renderToString(
    <MemoryRouter initialEntries={[`/screeners/income?premium=0${query}`]}>
      <OwnListTab list="short-puts" />
    </MemoryRouter>,
  ).replace(/<!-- -->/g, "");
}

/** One name's row in the list. */
function item(html: string, symbol: string): string {
  const at = html.indexOf(`aria-label="${symbol}: `);
  expect(at, `no row for ${symbol}`).toBeGreaterThan(-1);
  return html.slice(at, html.indexOf("</li>", at));
}
/** The picked trade's skate block, as words. */
function block(symbol: string, query = ""): string {
  const html = render(`&pick=${symbol}${query}`);
  const at = html.indexOf('class="pk-skate');
  return at === -1
    ? ""
    : html
        .slice(at, html.indexOf('class="pk-order"', at))
        .replace(/^[^>]*>/, "")
        .replace(/<[^>]*>?/g, " ")
        .replace(/\s+/g, " ");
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

describe("skate on the income list", () => {
  it("marks only the names whose strike passes every limit", () => {
    skate = skatePayload("2026-10-20");
    const html = render();
    expect(item(html, "PICK")).toContain(">skate passes<");
    for (const s of ["BOTH", "NONE", "UNMEASURED"]) expect(item(html, s)).not.toContain("skate");
  });

  it("shows the picked name's strike, rates and verdict, and links into the Skate tab", () => {
    skate = skatePayload("2026-10-20");
    const words = block("PICK");
    expect(words).toContain("95P");
    expect(words).toContain("of past days held 91%");
    expect(words).toContain("priced in 88%");
    expect(words).toContain("$3.91");
    expect(words).toMatch(/ passes /);
    expect(render("&pick=PICK")).toContain("/screeners/skate?day=2026-10-20&amp;side=puts&amp;premium=0&amp;q=PICK");
  });

  it("shows both sides from the run's own flag, and a miss as a miss", () => {
    skate = skatePayload("2026-10-20");
    expect(block("BOTH")).toMatch(/soft miss both sides/);
    expect(block("PICK")).not.toContain("both sides");
  });

  it("follows the band picked, and leaves out a rate the run did not record", () => {
    skate = skatePayload("2026-10-20", [srow("PICK", band({ strike: 95, skate: null }), band({ strike: 93 }))]);
    expect(block("PICK", "&skate=by-expiry")).toContain("93P");
    expect(block("PICK")).not.toContain("held");
  });

  it("says when no strike passed, when the name was not measured, and when the day has no run", () => {
    skate = skatePayload("2026-10-20");
    expect(block("NONE")).toContain("No strike on this band passes");
    expect(block("UNMEASURED")).toContain("Skate did not measure this name");
    expect(render("&pick=UNMEASURED")).not.toContain("In skate");
    skate = { ...skatePayload("2026-10-20"), complete: false };
    expect(block("UNMEASURED")).toContain("cut short");
    skate = skatePayload("2026-10-19"); // another day's run would price the name against another close
    expect(render()).not.toContain("skate passes");
    expect(block("PICK")).toContain("No skate run reads for this day");
  });
});

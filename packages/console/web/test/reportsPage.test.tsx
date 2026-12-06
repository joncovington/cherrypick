import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { MorningPayload, ReviewPayload } from "@console/shared";

/**
 * The console's first component tests, and they exist because of the failure they catch: a page
 * that throws at render is a BLANK page in the browser, and tsc, the server tests and the
 * production build all pass cleanly while it happens. Nothing rendered a page.
 *
 * Server-rendered rather than DOM-rendered: `renderToString` needs no jsdom and no
 * testing-library, so this costs the package zero new dependencies.
 *
 * **The data hooks are mocked, and that is the point.** An earlier version of this file rendered
 * with live hooks, which under a server render never resolve — so every test only ever exercised
 * the loading state, and a crash in the loaded state (reading a field off an absent block) sailed
 * straight through a green suite into a blank page. A render test that never renders the data is
 * not a render test.
 *
 * **Renders `MorningPage`/`ReviewPage` directly, not through `ReportsLightbox`** (2026-09): the
 * wrapper's slide frame is not what this file tests, and rendering the pages themselves puts a
 * crash in the report content straight in front of it. `routes.test.tsx` covers that the `/reports` route itself resolves; this file covers
 * that the actual report content survives every shape of missing data, which is the crash class
 * this file exists for.
 */

const PACK_BASE = {
  session: "2026-08-17",
  factVersion: 2,
  generatedAt: "2026-08-17T12:20:00+00:00",
  readings: {
    spx: {
      value: 7798.99,
      basis: "prior",
      session: "2026-08-14",
      asOf: null,
      source: "stream_cache:SPX",
      label: "S&P 500 (SPX)",
      priorClose: 7744.6,
      priorChangePct: 0.7,
    },
  },
  levels: null,
  sectors: null,
  gates: [],
  phase: { phase: "yellow", reason: "one gate unmeasured", gatesTotal: 5, gatesMeasured: 4, gatesMet: 3 },
  calendar: null,
};

const DEPLOYMENT = {
  score: 71.3,
  zone: "full",
  signals: [
    { id: "vix_level", label: "VIX percentile", status: "measured", score: 82.4, value: 14.2, weight: 0.25, detail: "18th percentile" },
    { id: "credit", label: "Credit proxy", status: "unknown", score: null, value: null, weight: 0.15, detail: "too little history" },
  ],
  signalsMeasured: 4,
  signalsTotal: 5,
  weightsRenormalized: true,
  deferred: ["factor_crowding"],
  reason: null,
  note: "a recorded measurement -- feeds no gate, no phase, no sizing",
};

let morning: MorningPayload;
// `era` is not optional to the page — it reads `data.era.sessions` unguarded — and casting
// this fixture through `unknown` is what let an incomplete one compile. Kept minimal but complete.
const EMPTY_REVIEW = {
  sessions: [],
  current: null,
  note: null,
  era: { eraFrom: null, eraNote: null, sessions: 0, from: null, to: null },
} as unknown as ReviewPayload;
let review: ReviewPayload = EMPTY_REVIEW;

vi.mock("../src/lib/api", () => ({
  useMorningReport: () => ({ data: morning, isLoading: false, isError: false }),
  useReview: () => ({ data: review, isLoading: false, isError: false }),
}));

const { MorningPage } = await import("../src/pages/Morning/MorningPage");
const { ReviewPage } = await import("../src/pages/Review/ReviewPage");

function setMorning(deployment: unknown): void {
  const current = deployment === "absent" ? { ...PACK_BASE } : { ...PACK_BASE, deployment };
  morning = { sessions: ["2026-08-17"], current, note: null } as unknown as MorningPayload;
}

/** The report is tabbed (`?view=`); no view is the Brief. Each block's card lives on one tab. */
function renderMorning(view?: string): string {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return renderToString(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[view === undefined ? "/reports" : `/reports?view=${view}`]}>
        <MorningPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function renderReview(): string {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return renderToString(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/reports"]}>
        <ReviewPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("the report pages render", () => {
  it("MorningPage renders the morning report", () => {
    setMorning(DEPLOYMENT);
    expect(renderMorning()).toContain("Morning report");
  });

  it("ReviewPage renders the suite review", () => {
    setMorning(DEPLOYMENT);
    expect(renderReview()).toContain("Suite review");
  });
});

describe("the deployment card survives every shape of missing block", () => {
  it("renders the score and its record-only framing when the block is there", () => {
    setMorning(DEPLOYMENT);
    const html = renderMorning("risk");
    expect(html).toContain("Deployment score");
    expect(html).toContain("71.3");
    expect(html).toContain("record-only");
    expect(html).toContain("FULL DEPLOY");
  });

  it("the Brief carries the score as record-only beside the phase", () => {
    setMorning(DEPLOYMENT);
    const html = renderMorning().replace(/<!-- -->/g, "");
    expect(html).toContain("Deployment score");
    expect(html).toContain("71.3");
    expect(html).toContain("record-only · 4 of 5 signals");
  });

  it("an unmeasured signal shows an em dash, never a zero contribution", () => {
    setMorning(DEPLOYMENT);
    const html = renderMorning("risk");
    expect(html).toContain("Credit proxy");
    expect(html).toContain("—");
  });

  it("a null block simply omits the card", () => {
    setMorning(null);
    for (const view of [undefined, "risk"]) {
      const html = renderMorning(view);
      expect(html).toContain("Morning report");
      expect(html).not.toContain("Deployment score");
    }
  });

  it("an ABSENT block omits the card too — this is the one that blanked the page", () => {
    // A console process outlives its own rebuilds, so the server answering may predate the field
    // and omit it entirely. `deployment === null` sails past undefined; the first property read
    // then throws and React renders nothing at all.
    setMorning("absent");
    for (const view of [undefined, "risk"]) {
      const html = renderMorning(view);
      expect(html).toContain("Morning report");
      expect(html).not.toContain("Deployment score");
    }
  });

  it("a scoreless block says why instead of showing a number", () => {
    setMorning({ ...DEPLOYMENT, score: null, zone: null, reason: "only 2 of 5 signals measured" });
    expect(renderMorning("risk")).toContain("only 2 of 5 signals measured");
  });
});

/** A futures leg as the reader shapes it; `value: null` is a leg the pack holds but could not measure. */
function future(label: string, value: number | null) {
  return {
    value,
    basis: value === null ? null : "live",
    session: null,
    asOf: null,
    source: null,
    label,
    product: null,
    priorSettle: null,
    priorSettleSession: null,
    changeVsPriorClosePct: null,
    changeReason: value === null ? "no_contract_mapped" : null,
  };
}

const PROXIES = {
  wti_proxy: {
    value: 71.04,
    basis: "prior",
    session: "2026-08-14",
    asOf: null,
    source: "stream_cache:USO",
    label: "WTI crude (ETF proxy)",
  },
  gold_proxy: { value: 243.18, basis: "prior", session: "2026-08-14", asOf: null, source: "stream_cache:GLD", label: "Gold (ETF proxy)" },
};

function setCommodities(premarket: unknown): string {
  const current = { ...PACK_BASE, readings: { ...PACK_BASE.readings, ...PROXIES }, premarket };
  morning = { sessions: ["2026-08-17"], current, note: null } as unknown as MorningPayload;
  return renderMorning("tape");
}

describe("the scorecard fronts the S&P, crude and gold as futures", () => {
  it("shows /ES, /CL and /GC from the pre-market tape, not SPX or the ETF proxies", () => {
    const html = setCommodities({
      futures: {
        es: future("S&P 500 e-mini (/ES)", 7751.75),
        cl: future("WTI crude (/CL)", 61.37),
        gc: future("Gold (/GC)", 3412.6),
      },
      indexes: {},
      measuredFutures: 3,
      recordOnly: true,
    });
    expect(html).toContain("S&amp;P 500 e-mini (/ES)");
    expect(html).toContain("7,751.75");
    expect(html).not.toContain("S&amp;P 500 (SPX)");
    expect(html).toContain("WTI crude (/CL)");
    expect(html).toContain("Gold (/GC)");
    expect(html).toContain("3,412.60");
    expect(html).not.toContain("ETF proxy");
  });

  it("falls back to the proxy only for a future the pack does not carry", () => {
    // A pack from before /GC was on the tape: /ES and crude are futures, gold is still GLD.
    const html = setCommodities({
      futures: { es: future("S&P 500 e-mini (/ES)", 7751.75), cl: future("WTI crude (/CL)", 61.37) },
      indexes: {},
      measuredFutures: 1,
      recordOnly: true,
    });
    expect(html).toContain("WTI crude (/CL)");
    expect(html).not.toContain("WTI crude (ETF proxy)");
    expect(html).toContain("Gold (ETF proxy)");
  });

  it("an unmeasured future stays unmeasured rather than borrowing the proxy's number", () => {
    const html = setCommodities({
      futures: {
        es: future("S&P 500 e-mini (/ES)", null),
        cl: future("WTI crude (/CL)", null),
        gc: future("Gold (/GC)", null),
      },
      indexes: {},
      measuredFutures: 0,
      recordOnly: true,
    });
    expect(html).toContain("Gold (/GC)");
    expect(html).not.toContain("7,798.99");
    expect(html).not.toContain("243.18");
    expect(html).not.toContain("71.04");
  });

  it("a pack with no tape at all still fronts SPX and both proxies", () => {
    const html = setCommodities(undefined);
    expect(html).toContain("S&amp;P 500 (SPX)");
    expect(html).toContain("WTI crude (ETF proxy)");
    expect(html).toContain("Gold (ETF proxy)");
  });
});

describe("the hot-options card", () => {
  const row = (symbol: string) => ({
    symbol,
    rank: 1,
    contracts: 100,
    calls: 60,
    puts: 40,
    putCall: 0.67,
    customerSidePct: null,
    avgContracts: null,
    relativeVolume: null,
  });

  function setHot(): string {
    const hotOptions = {
      session: "2026-10-02",
      lagSessions: 0,
      listingsAsOf: null,
      totalContracts: 1000,
      totalPutCall: 0.8,
      underlyings: 2,
      baselineSessions: 0,
      indexes: [],
      equities: [row("NVDA"), row("F")],
      funds: [],
      unclassified: [],
      classification: null,
      reason: null,
    };
    morning = { sessions: ["2026-10-03"], current: { ...PACK_BASE, hotOptions }, note: null } as unknown as MorningPayload;
    return renderMorning("options");
  }

  it("every column sorts, and the rows start in the pack's ranking with its stored rank as the #", () => {
    const html = setHot().replace(/<!-- -->/g, "");
    for (const label of ["#", "Underlying", "Contracts", "Calls", "Puts", "P/C", "vs avg", "Customer sides"]) {
      expect(html).toContain(`<button type="button" class="th-sort">${label}</button>`);
    }
    expect(html.indexOf("NVDA")).toBeLessThan(html.indexOf(">F<"));
  });

  it("a long ranking shows its top five and offers the rest", () => {
    const names = ["AAPL", "MSFT", "NVDA", "TSLA", "AMZN", "META", "GOOG"];
    morning = {
      sessions: ["2026-10-03"],
      current: { ...PACK_BASE, hotOptions: { ...HOT_BASE, equities: names.map(row) } },
      note: null,
    } as unknown as MorningPayload;
    const html = renderMorning("options").replace(/<!-- -->/g, "");
    expect(html).toContain(">AMZN<");
    expect(html).not.toContain(">META<");
    expect(html).toContain("show all 7");
  });
});

const HOT_BASE = {
  session: "2026-10-02",
  lagSessions: 0,
  listingsAsOf: null,
  totalContracts: 1000,
  totalPutCall: 0.8,
  underlyings: 7,
  baselineSessions: 0,
  indexes: [],
  equities: [],
  funds: [],
  unclassified: [],
  classification: null,
  reason: null,
};

describe("the morning report's tabs", () => {
  it("opens on the Brief, with every tab in the strip and Brief selected", () => {
    setMorning(DEPLOYMENT);
    const html = renderMorning();
    for (const label of ["Brief", "Risk", "Tape", "Options", "Calendar"]) expect(html).toContain(`>${label}</button>`);
    expect(html).toMatch(/aria-selected="true" class="study-tab is-on">Brief</);
    expect(html).toContain("Session phase");
    expect(html).not.toContain("Scorecard");
  });

  it("an unknown view falls back to the Brief rather than an empty page", () => {
    setMorning(DEPLOYMENT);
    const html = renderMorning("nonsense");
    expect(html).toMatch(/aria-selected="true" class="study-tab is-on">Brief</);
    expect(html).toContain("Session phase");
  });

  it("each block's card is on its own tab and nowhere else", () => {
    setMorning(DEPLOYMENT);
    expect(renderMorning("tape")).toContain("Scorecard");
    expect(renderMorning("risk")).not.toContain("Scorecard");
    expect(renderMorning("risk")).toContain("Gates");
    expect(renderMorning("tape")).not.toContain("FULL DEPLOY");
  });

  it("the Brief's tiles are buttons that open their detail", () => {
    setMorning(DEPLOYMENT);
    const html = renderMorning();
    for (const label of [
      "Open the pre-market detail",
      "Open the gamma levels",
      "Open the vol term structure",
      "Open the expected move and yields",
    ]) {
      expect(html).toContain(`aria-label="${label}"`);
    }
  });
});

describe("the suite review's summary table", () => {
  const module = (over: Record<string, unknown>) => ({
    module: "meic",
    ok: true,
    reason: null,
    loopTicked: true,
    iterations: 10,
    errors: 0,
    closed: 0,
    net: 0,
    gross: 0,
    cost: 0,
    wins: 0,
    capitalAtRisk: null,
    onMaxRisk: null,
    n: 0,
    events: null,
    singleEvent: false,
    breaks: [],
    suspectedBreak: null,
    expectedBasis: null,
    expected: null,
    observed: null,
    carriedPositions: 0,
    carriedCapital: null,
    carriedCapitalUnknown: 0,
    arms: [],
    setApart: [],
    ...over,
  });
  const arm = (name: string, net: number) => ({
    arm: name,
    closed: 1,
    net,
    wins: net > 0 ? 1 : 0,
    capitalAtRisk: null,
    onMaxRisk: null,
    centredBy: null,
  });

  function withReview(modules: unknown[], status = "final"): string {
    review = {
      ...EMPTY_REVIEW,
      sessions: ["2026-11-13"],
      current: { session: "2026-11-13", status, factVersion: 10, generatedAt: null, modules, note: null },
    } as unknown as ReviewPayload;
    try {
      return renderReview().replace(/<!-- -->/g, "");
    } finally {
      review = EMPTY_REVIEW;
    }
  }

  it("one row a module that traded, the first open with its top three arms, the idle ones on one line", () => {
    const html = withReview([
      module({
        module: "meic",
        closed: 5,
        net: 120,
        wins: 3,
        arms: [arm("w15", 90), arm("w20", 60), arm("ctl", -10), arm("pm", -20), arm("late", 0)],
      }),
      module({ module: "earnings", closed: 2, net: -40, wins: 1, arms: [arm("a", -40), arm("b", 0)] }),
      module({ module: "contango" }),
      module({ module: "flies", loopTicked: false }),
    ]);
    expect(html).toContain(`id="review-mod-meic"`);
    expect(html).toContain(`id="review-mod-earnings"`);
    expect(html).not.toContain(`id="review-mod-contango"`);
    expect(html).toMatch(/No trades:.*contango.*flies.*loop did not tick/s);
    // meic is open: its three largest arms and a count of the rest; earnings is closed.
    expect(html).toContain(">w15<");
    expect(html).toContain(">late<");
    expect(html).not.toContain(">ctl<");
    expect(html).not.toContain(">pm<");
    expect(html).toContain("2 more");
    expect(html).not.toContain(">a<");
  });

  it("an attention line names its module as a link to that row", () => {
    const html = withReview([
      module({ module: "bwb", closed: 3, net: 5, wins: 2, suspectedBreak: { ratio: 0.12, trades: 3, trailingMedian: 25 } }),
    ]);
    expect(html).toContain(`class="rv-jump">bwb</button>`);
    expect(html).toContain("looks like a regime change with no journaled break");
  });

  it("a module with no row is named in plain text, not a link to nowhere", () => {
    const html = withReview([module({ module: "flies", loopTicked: false })]);
    expect(html).toContain("<strong>flies</strong> did not tick at all");
    expect(html).not.toContain(`class="rv-jump">flies`);
  });

  it("an unreadable store gets a row that says so", () => {
    const html = withReview([module({ module: "earnings", ok: false, reason: "database is locked" })]);
    expect(html).toContain(`id="review-mod-earnings"`);
    expect(html).toContain("unreadable");
    expect(html).toContain("could not be read — database is locked");
  });

  it("no suite total: the table has no total row", () => {
    const html = withReview([
      module({ module: "meic", closed: 1, net: 10, wins: 1 }),
      module({ module: "earnings", closed: 1, net: 20, wins: 1 }),
    ]);
    expect(html).not.toMatch(/>\s*total\s*</i);
    expect(html).not.toContain("30.00");
  });
});

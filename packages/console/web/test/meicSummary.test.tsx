import { describe, it, expect, vi, beforeEach } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { NAV_DECL } from "../src/lightbox/navGroups";
import type { MeicSummarySlice } from "@console/shared";

/**
 * The trade-summary slide reads `useMeicSummary` — the one-read endpoint (readers/meic.ts, "The
 * summary slide's one read"). The tests mock that hook (the chartPage pattern: no jsdom here, so
 * renderToString over a mocked query hook) and pin what the CONTRACT promises:
 *
 *   - the payload's own figures survive to the DOM verbatim (a styling pass must not move a
 *     number, and the slide must not re-derive money the reader already computed);
 *   - a card whose slice is empty says "no rows in this window" — never a zero, which would read
 *     as "traded and broke even";
 *   - the prototype badge is GONE: the fixture phase is over, and a badge claiming fixture data
 *     over real figures would be its own lie. Shown to fail during the wiring when the badge was
 *     still rendered above real numbers.
 */

const { useMeicSummaryMock } = vi.hoisted(() => ({ useMeicSummaryMock: vi.fn() }));
vi.mock("../src/lib/api", () => ({
  useMeicSummary: useMeicSummaryMock,
}));

const { MeicSummary, openSuffix, weekdayShort } = await import("../src/pages/Meic/SummarySlide");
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
  day: null,
  onDayStep: () => {},
  canStepDay: true,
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
      credit: 1938.75,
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
      { side: "put", credit: 1200, expired: 9, stopped: 1, settled: 0, other: 0, stopCost: 150 },
      { side: "call", credit: 738.75, expired: 10, stopped: 0, settled: 0, other: 0, stopCost: 0 },
    ],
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
    entries: {
      rows: [
        { time: "15:26", arm: "bp-1000", symbol: "SPX", credit: 515, structure: "expired OTM", net: 202, provisional: false },
        { time: "09:46", arm: "control", symbol: "SPX", credit: 505, structure: "stopped/closed", net: -158, provisional: false },
      ],
      total: 10,
      pages: 1,
      page: 1,
    },
    ...over,
  };
}

beforeEach(() => {
  useMeicSummaryMock.mockReset();
  useMeicSummaryMock.mockReturnValue({ data: slice(), isLoading: false, isError: false, error: null });
});

describe("MeicSummary (trade summary, the one-read slide)", () => {
  it("renders the payload's figures verbatim — no re-derivation", () => {
    const page = render("/", <MeicSummary {...PROPS} />);
    const words = text(page);
    // The strip: five tiles, each figure once.
    expect(words).toContain("closed net+$1,401.88");
    expect(words).toContain("10 condors · after every cost");
    expect(words).toContain("opennone");
    expect(words).toContain("net per condor+$140.19");
    expect(words).toContain("95% +$61.50 to +$218.88");
    expect(words).toContain("won8 of 10");
    expect(words).toContain("80% of condors · 1 of 1 session");
    expect(words).toContain("filled10 of 772");
    expect(words).toContain("762 evaluations refused");
    // The cost line adds up to the net; slippage is already inside the fills.
    expect(words).toContain("gross +$1,938.75 − fees $512.87 − settlement $24.00 = net +$1,401.88");
    expect(words).toContain("slippage $0.00, already in the fills");
    // The statistics line: the old gauges' figures, unclamped, each with its denominator.
    expect(words).toContain("premium capture 72.3%");
    expect(words).toContain("return on risk 18.5% of $7,561.25 at risk (10/10 settled rows)");
    expect(words).toContain("fee drag 26.5%");
    expect(words).toContain("open risk $0.00");
    // The old net card and gauges are gone: no figure appears twice.
    expect(words).not.toContain("net p&l");
    expect(words).not.toContain("kept after fees");
    expect(words.split("+$1,938.75").length - 1).toBe(1); // gross once, in the cost line
    expect(words.split("+$1,401.88").length - 1).toBe(2); // net twice: its tile and the cost line's total
    expect(page).toContain("credit +$1,200.00"); // put wing's credit sold
    expect(page).toContain("avg +$150.00/trade"); // per-trade bars, not totals
    expect(page).toContain("6"); // the evidence strip's own count, beside its bar
    expect(words).toContain("Below it, in gray: how many condors were entered, with the count under each bar"); // the grey bars say what they are
    expect(page).toContain("clean 90.0%");
    expect(page).toContain("double-stop 0.0%");
    expect(page).toContain("fee bar 26.5% of credit");
  });

  it("open rows on a past day read 'still open'; 'settling at the close' only while that close is ahead", () => {
    const openHero = { ...slice().hero, openTrades: 2 };
    useMeicSummaryMock.mockReturnValue({ data: slice({ hero: openHero }), isLoading: false, isError: false, error: null });
    const past = text(render("/", <MeicSummary {...PROPS} />)); // the fixture's window is 2026-10-09
    expect(past).toContain("2 still open");
    expect(past).not.toContain("settling at the close");
    const today = etToday();
    useMeicSummaryMock.mockReturnValue({
      data: slice({ hero: openHero, window: { from: today, to: today, label: "day" } }),
      isLoading: false,
      isError: false,
      error: null,
    });
    const live = text(render("/", <MeicSummary {...PROPS} />));
    expect(live).toContain("2 open, settling at the close");
    expect(openSuffix(1, "2026-10-09", "2026-10-10")).toBe("1 still open");
    expect(openSuffix(1, "2026-10-10", "2026-10-10")).toBe("1 open, settling at the close");
  });

  it("a window with no usable capital says so — never a zero-gauge reading as 'broke even'", () => {
    useMeicSummaryMock.mockReturnValue({
      data: slice({ returnOnRisk: { capitalAtRisk: null, rorPct: null, rorRawPct: null, coverage: null } }),
      isLoading: false,
      isError: false,
      error: null,
    });
    const words = text(render("/", <MeicSummary {...PROPS} />));
    expect(words).toContain("return on risk n/r: no capital at risk recorded");
  });

  it("labels the window the reader states — the day's session by name, wider ranges verbatim", () => {
    const page = render("/", <MeicSummary {...PROPS} />);
    expect(page).toContain("Friday, October 9, 2026"); // 2026-10-09, the day window
    useMeicSummaryMock.mockReturnValue({
      data: slice({ window: { from: "2026-10-05", to: null, label: "week of 2026-10-05" } }),
      isLoading: false,
      isError: false,
      error: null,
    });
    const week = render("/", <MeicSummary {...PROPS} />);
    expect(week).toContain("week of 2026-10-05");
  });

  it("keeps the refusal ledger honest: payload order, dominant detail, neutral bars", () => {
    const page = text(render("/", <MeicSummary {...PROPS} />));
    expect(page).toContain("10 filled of 772 evaluated");
    expect(page).toContain("762 refused");
    expect(page).toContain("outside_entry_window"); // dominant detail carried, not re-derived
    expect(page).toContain("at refusal: GEX− 61% of refusals · median IV rank 0.38 · session quality normal");
  });

  it("by arm carries identity and the dominant refusal; net is the reader's own", () => {
    const page = render("/", <MeicSummary {...PROPS} />);
    expect(page).toContain("+$1,231.27");
    expect(page).toContain("+$170.61");
    expect(page).toContain("window blocked");
    // The comparison card states that it does not narrow.
    expect(page).toContain("the comparison card does not narrow");
  });

  it("by arm sorts by its identity, counts and net; the refusal label stays plain", () => {
    const page = render("/", <MeicSummary {...PROPS} />);
    const sortable = [...page.matchAll(/<button type="button" class="th-sort">([^<]*)/g)].map((m) => m[1]);
    expect(sortable).toEqual(expect.arrayContaining(["arm", "sym", "eval", "filled", "net"]));
    expect(sortable).not.toContain("dominant refusal");
  });

  it("a missing payload says so for the whole slide — never a wall of zeros", () => {
    useMeicSummaryMock.mockReturnValue({ data: null, isLoading: false, isError: false, error: null });
    const page = render("/", <MeicSummary {...PROPS} />);
    expect(page).toContain("no rows in this window");
    expect(page).not.toContain("+$");
    expect(page).not.toContain("closed net");
  });

  it("an error page reads as a failure, not as an empty window", () => {
    useMeicSummaryMock.mockReturnValue({ data: undefined, isLoading: false, isError: true, error: new Error("HTTP 503") });
    const page = render("/", <MeicSummary {...PROPS} />);
    expect(page).toContain("the summary read failed");
    expect(page).toContain("HTTP 503");
    expect(page).not.toContain("no rows in this window");
  });

  it("the range selection reaches the query, and the slide keeps the day contract", () => {
    // Render once and inspect the query args the hook received.
    render("/", <MeicSummary {...PROPS} />);
    const arg = useMeicSummaryMock.mock.calls[0][0];
    expect(arg.range).toBe("day");
    expect(arg.mode).toBe("paper");
    expect(arg.day).toBeNull();
    expect(arg.symbol).toBeNull();
    expect(arg.profile).toBeNull();
  });

  it("the range rides the URL — ?range=week selects the week segment and reaches the query", () => {
    const page = render("/?range=week", <MeicSummary {...PROPS} />);
    expect(page).toContain('aria-selected="false" class="">day</button>'); // day off
    expect(page).toContain('aria-selected="true" class="ts-seg-on">week</button>'); // week on
    const arg = useMeicSummaryMock.mock.calls[0][0];
    expect(arg.range).toBe("week");
  });

  it("an unrecognised range falls through to the day, like the header's day select", () => {
    render("/?range=fortnight", <MeicSummary {...PROPS} />);
    const arg = useMeicSummaryMock.mock.calls[0][0];
    expect(arg.range).toBe("day");
  });

  it("a condor without recorded fees reads n/r in its entries row and its entry-hour bar (#1829)", () => {
    const base = slice();
    const feeless = {
      ...base,
      entryTime: [{ ...base.entryTime[0]!, net: null, avg: null, winPct: null }, base.entryTime[1]!],
      entries: { ...base.entries, rows: [{ ...base.entries.rows[0]!, net: null }, base.entries.rows[1]!] },
    };
    useMeicSummaryMock.mockReturnValueOnce({ data: feeless, isLoading: false, isError: false, error: null });
    const page = render("/", <MeicSummary {...PROPS} />);
    expect(page).toMatch(/<span class="ts-muted" title="fees not recorded">n\/r<\/span>/);
    expect(page).toContain('title="09:00-10:00 · n/r: fees not recorded on a condor here · 6 entries"');
    expect(page).toMatch(/<div class="ts-time-area"><span class="ts-muted">n\/r<\/span><\/div>/);
    // The hour with fees keeps its figures.
    expect(page).toContain("total +$501.88");
  });

  it("a weekday with a condor without recorded fees reads n/r and draws no bar (#1829)", () => {
    const week = slice({
      window: { from: "2026-10-05", to: "2026-10-09", label: "week of 2026-10-05" },
      weekday: [
        { bucket: "Thu", trades: 0, winPct: null, avgNet: null },
        { bucket: "Fri", trades: 10, winPct: null, avgNet: null },
      ],
    });
    useMeicSummaryMock.mockReturnValueOnce({ data: week, isLoading: false, isError: false, error: null });
    const page = render("/", <MeicSummary {...PROPS} />);
    expect(page).toContain('title="Fri · n/r: fees not recorded on a condor here · 10 trades · nothing settled"');
    expect(page).toMatch(/<div class="ts-wday-axis" style="height:90px"><\/div><div class="ts-wday-label"><span class="ts-wday-day">Fri/);
    expect(page).toContain('<div class="ts-wday-sub">n/r</div>');
    // A day that did not trade is no figure to miss: $0.
    expect(page).toMatch(/Thu[\s\S]*?<div class="ts-wday-sub">\+\$0\.00<\/div>/);
  });

  it("a weekday figure of $1,000 or more carries its short form for a phone, a smaller one only itself (#1839)", () => {
    expect(weekdayShort(1234.56)).toBe("+$1,235");
    expect(weekdayShort(-1000)).toBe("-$1,000");
    expect(weekdayShort(-999.99)).toBeNull();
    // Whole dollars up to $100,000, so a figure near it never rounds to a misleading "$100.0K".
    expect(weekdayShort(99_960)).toBe("+$99,960");
    expect(weekdayShort(-123_456.78)).toBe("-$123K");
    const week = slice({
      window: { from: "2026-10-05", to: "2026-10-09", label: "week of 2026-10-05" },
      weekday: [
        { bucket: "Thu", trades: 4, winPct: 50, avgNet: -1234.56 },
        { bucket: "Fri", trades: 10, winPct: 80, avgNet: 140.2 },
      ],
    });
    useMeicSummaryMock.mockReturnValueOnce({ data: week, isLoading: false, isError: false, error: null });
    const page = render("/", <MeicSummary {...PROPS} />);
    expect(page).toContain(
      '<div class="ts-wday-sub"><span class="ts-wday-full">-$1,234.56</span><span class="ts-wday-short">-$1,235</span></div>',
    );
    expect(page).toContain('<div class="ts-wday-sub">+$140.20</div>');
    // The columns sit in the container the narrow-card layout is keyed to (`meicWeekdayPhone.test.ts`).
    expect(page).toContain('<div class="ts-week-box"><div class="ts-week">');
  });

  it("the entries page rides the URL — ?page=2 reaches the query and the pager renders", () => {
    render("/?page=2", <MeicSummary {...PROPS} />);
    const arg = useMeicSummaryMock.mock.calls[0][0];
    expect(arg.page).toBe(2);
    const withPages = { ...slice(), entries: { ...slice().entries, pages: 3, page: 2 } };
    useMeicSummaryMock.mockReturnValueOnce({ data: withPages, isLoading: false, isError: false, error: null });
    const page = render("/?page=2", <MeicSummary {...PROPS} />);
    expect(page).toContain("page 2 of 3");
    expect(page).toContain('aria-label="previous page"');
    expect(page).toContain('aria-label="next page"');
    // The clamp: ?page=9 comes back as the reader's clamped page 3 of 3, next arrow off
    // (React omits disabled when false).
    const clamped = { ...slice(), entries: { ...slice().entries, pages: 3, page: 3 } };
    useMeicSummaryMock.mockReturnValueOnce({ data: clamped, isLoading: false, isError: false, error: null });
    const last = render("/?page=9", <MeicSummary {...PROPS} />);
    expect(last).toContain("page 3 of 3");
    expect(last).toContain('aria-label="next page" disabled=""');
  });

  it("a page that is not a positive integer falls through to the first", () => {
    render("/?page=0", <MeicSummary {...PROPS} />);
    expect(useMeicSummaryMock.mock.calls[0][0].page).toBe(1);
    render("/?page=-2", <MeicSummary {...PROPS} />);
    expect(useMeicSummaryMock.mock.calls[1][0].page).toBe(1);
    render("/?page=spam", <MeicSummary {...PROPS} />);
    expect(useMeicSummaryMock.mock.calls[2][0].page).toBe(1);
  });

  it("one page means no pager at all", () => {
    const page = render("/", <MeicSummary {...PROPS} />);
    expect(page).not.toContain("ts-pager");
  });

  it("the prototype badge is gone — real figures must not carry it", () => {
    const page = render("/", <MeicSummary {...PROPS} />);
    expect(page).not.toContain("fixture");
    expect(page).not.toContain("prototype");
  });

  it("a net over condors whose fees were never recorded is n/r, never gross less $0", () => {
    useMeicSummaryMock.mockReturnValue({
      // As the reader returns it: the net and every rate read over it are null.
      data: slice({
        hero: { ...slice().hero, net: null, winPct: null, feesMissing: 2 },
        capturePct: null,
        captureRawPct: null,
        returnOnRisk: { capitalAtRisk: 7561.25, rorPct: null, rorRawPct: null, coverage: "10/10" },
      }),
      isLoading: false,
      isError: false,
      error: null,
    });
    const words = text(render("/", <MeicSummary {...PROPS} />));
    expect(words).toContain("closed netn/r");
    expect(words).toContain("fees not recorded on 2 of 10 condors");
    expect(words).toContain("= net n/r");
    expect(words).not.toContain("+$1,401.88");
    expect(words).toContain("wonn/r"); // the win count reads those fees as $0 too
    expect(words).toContain("fee drag n/r"); // the recorded fees alone understate it
    expect(words).toContain("− fees n/r"); // a partial fee sum is never shown as the total
    expect(words).toContain("return on risk n/r: fees not recorded on every condor");
  });

  it("an arm row or set-apart line over condors whose fees were never recorded reads n/r, as the hero does", () => {
    useMeicSummaryMock.mockReturnValue({
      data: slice({
        arms: [
          { arm: "control", symbol: "SPX", evaluated: 386, filled: 9, refused: 377, dominant: "window_blocked", net: null },
          { arm: "bp-1000", symbol: "SPX", evaluated: 386, filled: 1, refused: 385, dominant: "gate_blocked", net: 170.61 },
        ],
        setApart: [{ group: "control", arms: 1, trades: 9, net: null }],
      }),
      isLoading: false,
      isError: false,
      error: null,
    });
    const words = text(render("/", <MeicSummary {...PROPS} />));
    expect(words).toContain("control n/r on 9 trades");
    expect(words).toContain("+$170.61");
    expect(words).toContain("n/r: fees not recorded on one of that row's condors");
    const page = render("/", <MeicSummary {...PROPS} />);
    // The control row's own net cell.
    expect(page).toMatch(
      /<td>control<span class="ts-muted"> · set apart<\/span><\/td>(?:(?!<\/tr>).)*<td class="num"><span class="ts-muted">n\/r<\/span><\/td><\/tr>/s,
    );
  });

  it("an open condor is counted with its risk, and the strip says it is not marked here", () => {
    useMeicSummaryMock.mockReturnValue({
      data: slice({ hero: { ...slice().hero, openTrades: 2, openRisk: 820 } }),
      isLoading: false,
      isError: false,
      error: null,
    });
    const words = text(render("/", <MeicSummary {...PROPS} />));
    expect(words).toContain("open2 held");
    expect(words).toContain("open risk $820.00 · not marked here");
  });

  it("a held book marked today shows its mark and the marked net in place of net per condor", () => {
    const basis = "unrealised net if bought back now";
    useMeicSummaryMock.mockReturnValue({
      data: slice({
        hero: {
          ...slice().hero,
          openTrades: 2,
          openRisk: 820,
          openMark: { value: -310.5, at: "2026-10-09T17:05:00.000Z", unmarked: 0, basis },
        },
      }),
      isLoading: false,
      isError: false,
      error: null,
    });
    const words = text(render("/", <MeicSummary {...PROPS} />));
    expect(words).toContain("open, marked-$310.50");
    expect(words).toContain("2 condors held · marked 13:05");
    expect(words).toContain("marked net+$1,091.38"); // +$1,401.88 closed − $310.50 open
    expect(words).toContain("closed + open, before closing costs");
    expect(words).not.toContain("net per condor+$140.19"); // the tile, not the entry-time caption
    expect(words).not.toContain("not marked here");
  });

  it("a held book with a condor it could not mark reads n/r, and says how many", () => {
    useMeicSummaryMock.mockReturnValue({
      data: slice({
        hero: { ...slice().hero, openTrades: 3, openRisk: 900, openMark: { value: null, at: null, unmarked: 1, basis: "" } },
      }),
      isLoading: false,
      isError: false,
      error: null,
    });
    const words = text(render("/", <MeicSummary {...PROPS} />));
    expect(words).toContain("open, markedn/r");
    expect(words).toContain("1 of 3 condors held could not be marked or have no fees recorded");
    expect(words).toContain("marked netn/r");
  });

  it("a window with nothing closed or held folds its empty cards into one waiting line", () => {
    const empty = {
      ...slice().hero,
      trades: 0,
      sessions: 0,
      gross: 0,
      fees: 0,
      settlement: 0,
      net: 0,
      credit: 0,
      winPct: null,
      wins: 0,
      daysWon: 0,
      shape: undefined,
    };
    useMeicSummaryMock.mockReturnValue({
      // Today's session, so the close the line waits on is still ahead.
      data: slice({
        hero: empty,
        window: { from: etToday(), to: etToday(), label: "day" },
        legs: [],
        entryTime: [],
        entries: { rows: [], total: 0, pages: 0, page: 1 },
      }),
      isLoading: false,
      isError: false,
      error: null,
    });
    const words = text(render("/", <MeicSummary {...PROPS} scope={{ profile: "pm-200" }} />));
    expect(words).toContain("closed netno closes");
    expect(words).not.toContain("= net"); // no cost line over nothing closed: "net $0.00" would contradict "no closes"
    expect(words).toContain("Waiting on a close: leg outcomes, by arm, by entry time and the entries fill in when pm-200 settles a condor");
    expect(words).not.toContain("no rows in this window");
    expect(words).toContain("10 filled of 772 evaluated"); // the gate's ledger has figures, so it keeps its card
  });

  it("a window with condors held and none closed is not waiting: its cards stay", () => {
    const heldOnly = {
      ...slice().hero,
      trades: 0,
      net: 0,
      gross: 0,
      fees: 0,
      wins: 0,
      winPct: null,
      openTrades: 2,
      openRisk: 820,
      shape: undefined,
    };
    useMeicSummaryMock.mockReturnValue({ data: slice({ hero: heldOnly }), isLoading: false, isError: false, error: null });
    const words = text(render("/", <MeicSummary {...PROPS} />));
    expect(words).not.toContain("Waiting on a close");
    expect(words).toContain("open2 held");
    expect(words).toContain("10 filled of 772 evaluated");
    expect(words).toContain("the comparison card does not narrow"); // by arm
  });

  it("a window where only the set-apart arms traded keeps the by-arm card the set-apart line points to", () => {
    const none = { ...slice().hero, trades: 0, net: 0, gross: 0, fees: 0, wins: 0, winPct: null, shape: undefined };
    useMeicSummaryMock.mockReturnValue({
      data: slice({ hero: none, setApart: [{ group: "control", arms: 1, trades: 9, net: 1231.27 }] }),
      isLoading: false,
      isError: false,
      error: null,
    });
    const words = text(render("/", <MeicSummary {...PROPS} />));
    expect(words).toContain("on its own row in by arm");
    expect(words).toContain("the comparison card does not narrow");
    expect(words).not.toMatch(/Waiting on a close[^.]*by arm/);
  });

  it("a past window with nothing closed says so rather than waiting", () => {
    const none = { ...slice().hero, trades: 0, net: 0, gross: 0, fees: 0, wins: 0, winPct: null, shape: undefined };
    useMeicSummaryMock.mockReturnValue({ data: slice({ hero: none }), isLoading: false, isError: false, error: null });
    const words = text(render("/", <MeicSummary {...PROPS} />)); // the fixture's window is 2026-10-09, past
    expect(words).toContain("Nothing closed in this window");
    expect(words).not.toContain("Waiting on a close");
  });

  it("the won tile counts every session with a close, a flat one included", () => {
    useMeicSummaryMock.mockReturnValue({
      data: slice({ hero: { ...slice().hero, sessions: 2, daysWon: 1, daysLost: 0 } }),
      isLoading: false,
      isError: false,
      error: null,
    });
    expect(text(render("/", <MeicSummary {...PROPS} />))).toContain("1 of 2 sessions");
  });

  it("the strip links to the trades, positions and attempts behind it", () => {
    const page = render("/", <MeicSummary {...PROPS} />);
    expect(page).toContain('href="/meic/history"');
    expect(page).toContain('href="/meic/positions"');
    expect(page).toContain('href="/meic/attempts"');
  });

  it("the entries sit behind a fold that names their count, open when a page is asked for", () => {
    const shut = render("/", <MeicSummary {...PROPS} />);
    expect(text(shut)).toContain("entries · 10 condors");
    expect(shut).toMatch(/<details class="ts-fold">/);
    const open = render("/?page=2", <MeicSummary {...PROPS} />);
    expect(open).toMatch(/<details class="ts-fold" open="">/);
  });

  it("one read-window line names the mode, the scope and the era", () => {
    const words = text(render("/", <MeicSummary {...PROPS} scope={{ era: "advisor" }} />));
    expect(words).toContain("Paper · the arms · era advisor");
    expect(words).not.toContain("trade summary");
    useMeicSummaryMock.mockReturnValue({ data: slice({ mode: "live" }), isLoading: false, isError: false, error: null });
    const live = text(render("/", <MeicSummary {...PROPS} mode="live" scope={{ profile: "pm-200", symbol: "SPX" }} />));
    expect(live).toContain("Live · pm-200 · SPX · every era");
  });

  it("nav still pins the summary slide in MEIC's today group", () => {
    // NAV_DECL is a Record keyed by module; the today group's ids carry the slide order.
    const group = NAV_DECL.meic.groups.find((g) => g.label === "today");
    expect(group?.ids).toContain("summary");
  });
});

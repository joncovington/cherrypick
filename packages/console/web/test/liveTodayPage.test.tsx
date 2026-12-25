import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { LiveMeicPayload, LiveTodayHand, LiveTodayLoop, LiveTodayPayload } from "@console/shared";
import {
  LiveTodayView,
  LoopDetail,
  breakerFigure,
  dayCounts,
  firstPick,
  lastSeen,
  loopFacts,
  openAtMark,
  overnightNote,
  suiteBadgeText,
  unrealisedTitle,
} from "../src/pages/Live/LiveTodayPage";
import { DayChains, JournalTable, LoopOrders, bwbChains, meicChains } from "../src/pages/Live/LiveTodayOrders";
import { expiredWords, handHasContent, handModel } from "../src/pages/Live/HandToday";
import { inView } from "./viewTables";
import { DryRunChip, DryRunTip } from "../src/pages/Live/DryRunChip";
import { fmtMoney } from "../src/lib/format";

/**
 * The Live page's `today` tab. Pinned: a quiet day says plainly that nothing needs attention; an
 * attention item is listed with its loop; settlement never recorded reads n/r, never $0.00; a suite
 * total that could not be summed reads n/r; and the header badge says how many loops are armed and
 * whether the halt flag is up.
 */

function loop(id: LiveTodayLoop["loop"], over: Partial<LiveTodayLoop> = {}): LiveTodayLoop {
  return {
    loop: id,
    to: `/live/${id}`,
    ledger: "ok",
    ledgerError: null,
    arm: {
      armed: false,
      date: null,
      at: null,
      stale: false,
      disarmTime: "17:00",
      pastDisarm: false,
      liveEnabled: true,
      arm: null,
      symbol: "SPX",
    },
    loopState: null,
    open: 0,
    working: 0,
    workingBasis: "",
    worstCase: null,
    worstCaseBasis: "",
    entriesToday: 0,
    today: {
      trades: 0,
      gross: 0,
      fees: 0,
      settlementFees: 0,
      settlementRecorded: 0,
      settlementTrades: 0,
      net: 0,
      feesTrades: 0,
      netRecorded: 0,
      basis: "",
    },
    pairs: [],
    mark: null,
    breaker: { limit: null, figure: null, figureKind: "net", tripped: null, basis: "" },
    orphans: { at: null, count: 0 },
    held: 0,
    brokerHealth: null,
    overdue: [],
    moduleEnabled: true,
    retired: false,
    ...over,
  };
}

function payload(over: Partial<LiveTodayPayload> = {}): LiveTodayPayload {
  return {
    generatedAt: "2026-10-15T16:00:00Z",
    session: "2026-10-15",
    halted: false,
    loops: [loop("flies"), loop("meic"), loop("bwb")],
    attention: [],
    suite: {
      loops: 3,
      armed: [],
      net: 0,
      gross: 0,
      fees: 0,
      settlementFees: 0,
      trades: 0,
      summed: ["flies", "meic", "bwb"],
      excluded: [],
      feesUnrecorded: [],
      unrealised: { value: 0, at: null, summed: [], overnight: [], unmarked: [] },
    },
    hand: hand({ status: "none", reason: "no position evaluation today yet (newest 2026-10-14)" }),
    ...over,
  };
}

function hand(over: Partial<LiveTodayHand> = {}): LiveTodayHand {
  return {
    status: "ok",
    reason: null,
    evaluatedSession: "2026-10-15",
    snapshotAt: "2026-10-15T12:00:00-0400",
    markedAt: "2026-10-15T12:05:00-04:00",
    underlyings: ["SPX"],
    orders: [],
    openLegs: [],
    unreconciled: [],
    expiredHeld: [],
    afterPublish: [],
    knownModules: { meic: "2026-10-15T12:04:00-04:00" },
    loopFills: 0,
    cash: 0,
    mark: 0,
    gross: 0,
    fees: 0,
    settlement: 0,
    net: 0,
    netBasis: "realised: nothing held",
    caveats: [],
    ...over,
  };
}

/** A made-up hand iron condor still held: +$220 in, $2.00 fees, the four legs at a −$50 mark. */
const HAND_IC: Partial<LiveTodayHand> = {
  orders: [
    {
      orderId: "200",
      at: "2026-10-15T15:35:00Z",
      kind: "open",
      legs: [
        { symbol: "SPXW  261015P04980000", action: "Sell to Open", quantity: 1, price: 2.5, value: 250 },
        { symbol: "SPXW  261015P04970000", action: "Buy to Open", quantity: 1, price: 1.2, value: -120 },
        { symbol: "SPXW  261015C05080000", action: "Sell to Open", quantity: 1, price: 1.3, value: 130 },
        { symbol: "SPXW  261015C05090000", action: "Buy to Open", quantity: 1, price: 0.4, value: -40 },
      ],
      cash: 220,
      fees: 2,
    },
  ],
  openLegs: [
    {
      symbol: "SPXW  261015P04980000",
      right: "P",
      strike: 4980,
      quantity: -1,
      mid: 0.5,
      value: -50,
      markSource: "feed",
      markAgeSeconds: 1,
    },
  ],
  loopFills: 6,
  cash: 220,
  mark: -50,
  gross: 170,
  fees: 2,
  settlement: null,
  net: 168,
  netBasis: "at mark: held legs at mid, not yet settled",
};

const render = (d: LiveTodayPayload, show?: string) =>
  renderToString(
    <MemoryRouter initialEntries={[show === undefined ? "/live/today" : `/live/today?show=${show}`]}>
      <LiveTodayView data={d} />
    </MemoryRouter>,
  );

const detailOf = (l: LiveTodayLoop) =>
  renderToString(
    <MemoryRouter>
      <LoopDetail l={l} attention={[]} />
    </MemoryRouter>,
  );

describe("LiveTodayView", () => {
  it("shows each loop's dry-run posture beside its arm chip, armed or not: live cherry, unknown never dry run", () => {
    const html = render(
      payload({
        loops: [
          loop("flies"), // no dry-run setting: no chip
          loop("meic", { dryRun: "dry-run" }),
          loop("ladder", { dryRun: "live" }),
          loop("meic.alt" as LiveTodayLoop["loop"], { dryRun: "unknown" }),
        ],
      }),
    );
    // On each loop's row; the open card is flies', which has none.
    expect(html.match(/data-dry-run="/g)?.length).toBe(3);
    expect(html).toMatch(/<span class="chip" data-dry-run="dry-run">dry run<\/span>/);
    expect(html).toMatch(/<span class="chip chip-cherry" data-dry-run="live">live<\/span>/);
    expect(html).toMatch(/<span class="chip muted" data-dry-run="unknown">unknown<\/span>/);
    expect(html).not.toMatch(/data-dry-run="unknown">dry run/);
  });

  it("explains dry run in plain words behind the card's ?, not on the chip", () => {
    expect(renderToString(<DryRunChip state="dry-run" />)).not.toContain("live.dry_run");
    const open = renderToString(<DryRunTip />).replace(/&rsquo;|’/g, "'");
    for (const s of [
      "sends nothing",
      "already holds is still managed",
      "By hand in the module",
      "never from the console",
      "Unknown means",
    ]) {
      expect(open).toContain(s);
    }
  });

  it("draws no attention chip and no badge when nothing needs attention", () => {
    const html = render(payload());
    expect(html).not.toContain("att-chip");
    expect(html).not.toContain("needs attention</span>"); // and no loop card carries a badge
    expect(html).not.toContain('title="needs attention"'); // nor a row
  });

  it("leaves a retired loop out entirely: no row, no card, even when the link asks for it", () => {
    const html = render(payload({ loops: [loop("flies", { moduleEnabled: false, retired: true }), loop("meic")] }), "flies");
    expect(html).not.toContain("module disabled");
    expect(html).not.toContain('href="/live/flies"');
    expect(html).not.toContain("loop-card-flies");
    expect(html).toContain("loop-card-meic");
    expect(html).not.toContain("<b>flies</b>");
    expect(html.match(/not armed/g)?.length).toBe(2); // meic's row and its card
  });

  it("opens an attention item from the chip, and marks its loop's card", () => {
    const html = render(
      payload({
        attention: [{ loop: "meic", kind: "orphaned_orders", detail: "1 working broker order no live ledger knows", to: "/live/meic" }],
      }),
    ).replace(/<!-- -->/g, "");
    expect(html).toContain("att-chip"); // the chip is a button when there is something to open
    expect(html).toContain("needs attention · 1");
    expect(html).toContain('id="loop-card-meic"'); // where the list's "Go to meic" scrolls
    expect(html).toContain('aria-label="1 needs attention"'); // so does its row
    expect(html).toContain("1 needs attention</span>"); // the loop's own card carries the count
    expect(html.match(/needs attention<\/span>/g)).toHaveLength(1); // flies and bwb carry none
  });

  it("says 'need' on a loop card with more than one item", () => {
    const item = (kind: "orphaned_orders" | "held_submission") => ({ loop: "meic" as const, kind, detail: "x", to: "/live/meic" });
    const html = render(payload({ attention: [item("orphaned_orders"), item("held_submission")] })).replace(/<!-- -->/g, "");
    expect(html).toContain("2 need attention</span>");
    expect(html).not.toContain("2 needs attention");
  });

  it("shows settlement never recorded as n/r, and an unsummed suite total as n/r", () => {
    const flies = loop("flies", {
      today: {
        trades: 2,
        gross: 80,
        fees: 11,
        settlementFees: null,
        settlementRecorded: 5,
        settlementTrades: 1,
        net: 64,
        feesTrades: 2,
        netRecorded: 64,
        basis: "",
      },
    });
    const html = render(
      payload({
        loops: [loop("bwb", { ledger: "failed", ledgerError: "boom", today: null }), flies, loop("meic")],
        suite: {
          loops: 3,
          unrealised: { value: 0, at: null, summed: [], overnight: [], unmarked: [] },
          armed: [],
          net: null,
          gross: null,
          fees: null,
          settlementFees: null,
          trades: null,
          summed: [],
          excluded: [{ loop: "bwb", reason: "the live ledger could not be read" }],
          feesUnrecorded: [],
        },
      }),
    );
    // settlement and fees are the detail tab's fields (2026-11-04)
    expect(detailOf(flies)).toContain("n/r (1 of 2)");
    expect(html).toContain("read failed");
    expect(html).toMatch(/Net today, all loops[\s\S]*?n\/r/);
  });

  it("reads a trade's unrecorded fees as n/r, never gross less $0, and says why the suite net is n/r", () => {
    // Live row 6 (2026-06-29): gross −$2.00, fees never recorded.
    const meic = loop("meic", {
      today: {
        trades: 2,
        gross: 2,
        fees: null,
        settlementFees: 0,
        settlementRecorded: 0,
        settlementTrades: 2,
        net: null,
        feesTrades: 1,
        netRecorded: -0.96,
        basis: "",
      },
    });
    const html = render(
      payload({
        loops: [meic, loop("flies")],
        suite: {
          loops: 2,
          unrealised: { value: 0, at: null, summed: [], overnight: [], unmarked: [] },
          armed: [],
          net: null,
          gross: 2,
          fees: null,
          settlementFees: 0,
          trades: 2,
          summed: ["flies", "meic"],
          excluded: [],
          feesUnrecorded: ["meic"],
        },
      }),
    );
    expect(detailOf(meic)).toContain("n/r (1 of 2)");
    expect(html).toContain("its net is unknown; -$0.96 over the other 1");
    expect(html).toContain("fees were never recorded on a trade resolved today in meic");
  });

  it("labels MEIC's breaker figure gross, and a net breaker without a label", () => {
    const d = payload({
      loops: [
        loop("flies", { breaker: { limit: 500, figure: -40, figureKind: "net", tripped: false, basis: "" } }),
        loop("meic", { breaker: { limit: 300, figure: 4, figureKind: "gross", tripped: false, basis: "" } }),
      ],
    });
    expect(render(d, "meic")).toContain(">$4.00 gross of −$300.00<");
    expect(render(d, "flies")).toContain(">-$40.00 of −$500.00<");
  });

  it("drops the breaker's ok, never a trip, an unknown or a missing limit", () => {
    const b = (over: Partial<LiveTodayLoop["breaker"]>) =>
      breakerFigure(loop("meic", { breaker: { limit: 200, figure: 0, figureKind: "gross", tripped: false, basis: "", ...over } }));
    expect(b({})).toBe("$0.00 gross of −$200.00");
    expect(b({ figure: -212.4, tripped: true })).toBe("TRIPPED · -$212.40 gross of −$200.00");
    expect(b({ figure: null, tripped: null })).toContain("unknown");
    expect(b({ limit: null })).toBe("no limit set");
  });

  it("the rows beside a net add up to it, each cost with its sign, and n/r where one was not recorded", () => {
    const day = (over: object) => loop("meic", { today: { ...loop("meic").today!, trades: 1, gross: 10, fees: 2, net: 8, ...over } });
    const rows = (l: LiveTodayLoop) => loopFacts(l).map((f) => `${f.label} ${f.value}`);
    expect(rows(day({ settlementFees: 5, net: 3 }))).toEqual([
      "Gross +$10.00",
      "Fees -$2.00",
      "Settlement -$5.00",
      "Entries today 0",
      "Orders working 0",
      "Live switch on",
    ]);
    expect(rows(day({ settlementFees: null, net: null }))).toContain("Settlement n/r");
    expect(rows(day({ fees: null, net: null }))).toContain("Fees n/r");
    // No ledger is not a flat day: a dash, never a zero.
    expect(
      rows(loop("earnings", { ledger: "absent", today: null }))
        .slice(0, 5)
        .every((x) => x.endsWith("—")),
    ).toBe(true);
  });

  it("the line under a net counts the day", () => {
    expect(dayCounts(loop("meic"))).toBe("nothing closed today");
    expect(dayCounts(loop("meic", { today: { ...loop("meic").today!, trades: 2 } }))).toBe("2 resolved");
    expect(
      dayCounts(
        loop("ladder", {
          dayLines: [
            { label: "Bought", value: "3" },
            { label: "Would buy", value: "TQQQ" },
          ],
        }),
      ),
    ).toBe("nothing closed today, bought 3");
  });

  it("lists every loop, and draws the card of the picked one only", () => {
    const loops = [loop("meic"), loop("ladder"), loop("earnings")];
    const html = render(payload({ loops }), "earnings");
    for (const id of ["meic", "ladder", "earnings"]) expect(html).toContain(`<b>${id}</b>`);
    expect(html.match(/id="loop-card-/g)).toHaveLength(1);
    expect(html).toContain('id="loop-card-earnings"');
    expect(html.match(/aria-pressed="true"/g)).toHaveLength(1);
    // A link to a loop that is not there falls back to the page's own pick.
    expect(render(payload({ loops }), "nope")).toContain('id="loop-card-meic"');
    expect(render(payload({ loops: [] }))).toContain("No module with a live path is switched on.");
  });

  it("opens on what needs attention, then what is armed, then the first", () => {
    const armed = loop("ladder", { arm: { ...loop("ladder").arm, armed: true } });
    const past = loop("meic", { arm: { ...loop("meic").arm, armed: true, pastDisarm: true } });
    const all = [past, armed, loop("earnings")];
    expect(firstPick(all, [{ loop: "earnings", kind: "held_submission", detail: "", to: "" }])).toBe("earnings");
    expect(firstPick(all, [])).toBe("ladder");
    expect(firstPick([loop("meic"), loop("earnings")], [])).toBe("meic");
    expect(firstPick([], [])).toBeNull();
  });

  it("earnings' orders tab is its journal, and says so when it decided nothing", () => {
    const html = renderToString(
      <JournalTable rows={[{ at: "2026-10-15T19:50:00Z", symbol: "KO", action: "entry_refused", reason: "broker accepted the check" }]} />,
    );
    for (const w of ["15:50", "KO", "entry refused", "broker accepted the check"]) expect(html).toContain(w);
    expect(renderToString(<JournalTable rows={[]} />)).toContain("decided nothing today");
    // A ledger that was not read never says the loop decided nothing.
    const orders = (over: Partial<LiveTodayLoop>) => renderToString(<LoopOrders l={loop("earnings", over)} session="2026-10-15" />);
    expect(orders({ ledger: "failed" })).toContain("could not be read");
    expect(orders({ ledger: "absent" })).toContain("No live ledger");
    expect(orders({ journal: [] })).toContain("decided nothing today");
  });

  it("the foot names a loop's state unless it is running", () => {
    const at = (state: "live" | "idle" | "no-data", ageSeconds: number | null) =>
      lastSeen(loop("meic", { loopState: { state, lastAt: null, ageSeconds } }));
    expect(at("live", 22)).toBe("checked 22s ago");
    expect(at("idle", 2760)).toBe("idle, 46m ago");
    expect(at("no-data", null)).toBe("no iterations");
  });

  it("says nothing is open only when it knows: an unread ledger is n/r, and a mark left on a flat loop is no part", () => {
    const base = payload();
    const unread = payload({
      suite: {
        ...base.suite,
        unrealised: { ...base.suite.unrealised, value: null, unmarked: [{ loop: "meic", reason: "the live ledger could not be read" }] },
      },
    });
    expect(render(base)).toContain("nothing open");
    expect(render(unread)).not.toContain("nothing open");
    const flat = loop("meic", { open: 0, mark: { value: 12, at: null, basis: "" } });
    expect(openAtMark(payload({ loops: [flat] }))).toEqual([]);
  });

  it("a net of nothing is gray, not a gain", () => {
    const html = render(payload());
    expect(html).toContain('class="pf-hero muted"');
    expect(html).not.toContain("pnl-pos");
  });

  it("names MEIC's missing supervisor job rather than a missing loop record", () => {
    const loops = [loop("meic"), loop("bwb")];
    expect(render(payload({ loops }), "meic")).toContain("no meic-live job");
    expect(render(payload({ loops }), "bwb")).toContain("no loop record");
  });
});

describe("the suite badge", () => {
  it("counts the loops armed now and names the halt flag", () => {
    expect(suiteBadgeText(payload())).toBe("none armed");
    expect(suiteBadgeText(payload({ halted: true, suite: { ...payload().suite, armed: ["flies", "meic"] } }))).toBe("2 armed · HALTED");
  });
});

/** Live → today as cards (2026-11-04): each loop's card carries the simple view's fields; its
 *  lightbox's detail tab carries every field the old table's detail view did. */
describe("the loop cards and their detail", () => {
  const labels = (html: string) => [...html.matchAll(/<th scope="row">([^<]*)<\/th>/g)].map((m) => m[1]!.replace(/&amp;/g, "&"));

  const tileLabels = (html: string) => [...html.matchAll(/<span class="stat-label">([^<]*)<\/span>/g)].map((m) => m[1]!);

  it("a card shows the open count, worst case, mark and breaker, and the net's parts and counts as rows", () => {
    const html = render(payload({ loops: [loop("meic")], hand: undefined }));
    const card = tileLabels(html);
    expect(card).toEqual(["open", "worst case", "mark"]);
    expect(html).toContain("Loss breaker");
    expect(html).toContain("no meic-live job");
    for (const h of ["Gross", "Fees", "Settlement", "Entries today", "Orders working", "Live switch"])
      expect(html).toContain(`<dt>${h}</dt>`);
    const detail = labels(
      renderToString(
        <MemoryRouter>
          <LoopDetail l={loop("meic")} attention={[]} />
        </MemoryRouter>,
      ),
    );
    for (const h of ["gate · symbol", "entries", "resolved", "gross", "fees", "settlement", "working", "net", "arm"])
      expect(detail).toContain(h);
  });

  it("the ladder's card and detail show what it holds and what it cost, in place of a worst case, and its unrealized", () => {
    const ladder = loop("ladder", {
      open: 2,
      worstCase: -470.47,
      holding: { lots: 2, shares: 14, cost: 470.47 },
      mark: { value: -5.84, at: "2026-10-15T15:59:00Z", basis: "at the recorded bid" },
    });
    const html = render(payload({ loops: [ladder], hand: undefined }));
    expect(tileLabels(html)).toEqual(["open", "open cost", "unrealized"]);
    expect(html).toContain("2 (14 sh)");
    expect(html).toContain(fmtMoney(470.47));
    expect(html).toContain(fmtMoney(-5.84));
    expect(html).not.toContain(fmtMoney(-470.47));
    const detail = renderToString(
      <MemoryRouter>
        <LoopDetail l={ladder} attention={[]} />
      </MemoryRouter>,
    );
    expect(labels(detail)).toEqual(expect.arrayContaining(["open", "open cost", "unrealized"]));
    expect(labels(detail)).not.toContain("worst case");
    expect(detail).toContain("2 (14 sh)");
    // Every other loop keeps its worst case and mark.
    expect(tileLabels(render(payload({ loops: [loop("meic")], hand: undefined })))).toEqual(["open", "worst case", "mark"]);
  });

  it("the broker positions card links to Live → positions, and a loop card to its own page", () => {
    const html = render(payload(), "meic");
    expect(html).toContain('href="/live/positions"');
    expect(html).toContain('href="/live/meic"');
  });

  it("draws a loop's day by arm and symbol, one line each, and nothing where there is no pair", () => {
    const money = (net: number | null, trades: number): LiveTodayLoop["today"] => ({
      trades,
      gross: 10,
      fees: net === null ? null : 2,
      settlementFees: 0,
      settlementRecorded: 0,
      settlementTrades: trades,
      net,
      feesTrades: trades,
      netRecorded: 0,
      basis: "",
    });
    const meic = loop("meic", {
      pairs: [
        { arm: null, symbol: "XSP", open: 0, today: money(8, 1) },
        { arm: "pm-200", symbol: "XSP", open: 1, today: money(null, 1) },
        { arm: "pm-200", symbol: "SPX", open: 0, today: money(0, 0) },
      ],
    });
    const html = render(payload({ loops: [meic], hand: undefined })).replace(/<!-- -->/g, "");
    expect(html).toContain("arm not recorded · XSP");
    expect(html).toContain("pm-200 · XSP");
    expect(html).toContain("pm-200 · SPX");
    // A pair with unrecorded fees reads n/r, never a partial figure; one with nothing resolved reads a dash.
    expect(html).toMatch(/pm-200 · XSP<\/span><span class="lt-pair-net muted">n\/r<\/span>/);
    expect(html).toMatch(/pm-200 · SPX<\/span><span class="lt-pair-net muted">—<\/span>/);
    expect(html).toContain("1 resolved · 1 open");
    const detail = renderToString(
      <MemoryRouter>
        <LoopDetail l={meic} attention={[]} />
      </MemoryRouter>,
    ).replace(/<!-- -->/g, "");
    expect(detail).toContain("today by arm and symbol");
    // No pair, no list: a section with no data is hidden.
    expect(render(payload({ loops: [loop("meic")], hand: undefined }))).not.toContain("lt-pairs");
    expect(
      renderToString(
        <MemoryRouter>
          <LoopDetail l={loop("meic")} attention={[]} />
        </MemoryRouter>,
      ),
    ).not.toContain("today by arm and symbol");
  });

  it("draws a losing loop's net red, and names what needs attention in its detail", () => {
    const meic = loop("meic", {
      today: {
        trades: 1,
        gross: -50,
        fees: 2,
        settlementFees: 0,
        settlementRecorded: 0,
        settlementTrades: 1,
        net: -52,
        feesTrades: 1,
        netRecorded: -52,
        basis: "",
      },
    });
    expect(render(payload({ loops: [meic] })).replace(/<!-- -->/g, "")).toMatch(/class="pf-hero pnl-neg"[^>]*>-\$52\.00/);
    const detail = renderToString(
      <MemoryRouter>
        <LoopDetail
          l={meic}
          attention={[{ loop: "meic", kind: "orphaned_orders", detail: "1 working broker order no live ledger knows", to: "/live/meic" }]}
        />
      </MemoryRouter>,
    );
    expect(detail.replace(/<!-- -->/g, "")).toContain("orphaned orders: 1 working broker order no live ledger knows");
  });
});

/** A loop's orders today as chains, from its own live read. */
describe("the loop order chains", () => {
  const meicOpen = {
    id: 7,
    tradeDate: "2026-10-15",
    entryTime: "2026-10-15T10:05:00",
    symbol: "SPX",
    arm: "live",
    status: "open",
    working: false,
    putStrike: 5800,
    callStrike: 5900,
    wingWidth: 25,
    quantity: 1,
    netCredit: 2.6,
    entryCash: 260,
    putHeld: false,
    callHeld: true,
    putClosing: false,
    callClosing: false,
    fillConfirmedAt: null,
    overdue: false,
    mark: null,
  };
  const meicDone = {
    mode: "live" as const,
    id: 6,
    tradeDate: "2026-10-15",
    entryTime: "2026-10-15T09:45:00",
    symbol: "SPX",
    putStrike: 5795,
    callStrike: 5905,
    wingWidth: 25,
    netCredit: 2.4,
    quantity: 1,
    status: "expired",
    entryCash: 240,
    exitCash: 0,
    exitKind: "expired" as const,
    gross: 240,
    fees: 4,
    settlementFees: 0,
    slippage: null,
    net: 236,
    exitReason: "expired worthless",
    ivRankAtEntry: null,
  };

  it("MEIC: an open condor with a stopped side, then today's resolved ones; yesterday's history is left out", () => {
    const chains = meicChains({
      session: "2026-10-15",
      open: [meicOpen],
      history: [meicDone, { ...meicDone, id: 5, tradeDate: "2026-10-14" }],
    } as unknown as LiveMeicPayload);
    expect(chains.map((c) => c.id)).toEqual(["meic-7", "meic-6"]);
    expect(chains[0]!.steps.map((x) => x.role)).toEqual(["open", "close"]);
    expect(chains[0]!.steps[0]!.what).toBe("5775/5800P · 5900/5925C");
    expect(chains[0]!.steps[0]!.price).toBe("2.60 cr");
    expect(chains[1]!.net).toBe(236);
    expect(chains[1]!.steps.map((x) => x.role)).toEqual(["open", "expired"]);
  });

  it("bwb: the add-on joins the chain once it fired, and only today's closes are listed", () => {
    const open = {
      positionId: "p1",
      symbol: "SPX",
      arm: "control",
      status: "open",
      bodyStrike: 5800,
      nearStrike: 5830,
      farStrike: 5780,
      expiration: "2026-10-31",
      entrySpot: null,
      entryCredit: 1.1,
      entryMaxLoss: null,
      quantity: 1,
      entryCash: 110,
      addOnCash: 45,
      peakAbsDelta: null,
      belowFlipSeen: false,
      armedAt: null,
      addonFiredAt: "2026-10-15T11:20:00",
      addonShortStrike: 5760,
      addonLongStrike: 5750,
      addonCredit: 0.45,
      currentCloseCost: null,
      currentSpot: null,
      entrySession: "2026-10-13",
      unrealisedGross: null,
      unrealisedNet: -30,
      feesToDate: 3,
    };
    const closed = {
      positionId: "p0",
      symbol: "SPX",
      arm: "control",
      entrySession: "2026-10-10",
      closedSession: "2026-10-15",
      status: "closed",
      exitReason: "target",
      bodyStrike: 5700,
      nearStrike: 5730,
      farStrike: 5680,
      expiration: "2026-10-24",
      entrySpot: null,
      entryCredit: 1.0,
      armedAt: null,
      addonFiredAt: null,
      addonShortStrike: null,
      addonLongStrike: null,
      addonCredit: null,
      quantity: 1,
      entryCash: 100,
      addOnCash: null,
      exitCash: 120,
      exitKind: "closed" as const,
      grossPnl: 220,
      fees: 4,
      settlementFees: 0,
      slippage: 1,
      netPnl: 215,
    };
    const chains = bwbChains(
      [open] as never,
      [closed, { ...closed, positionId: "old", closedSession: "2026-10-14" }] as never,
      "2026-10-15",
    );
    expect(chains.map((c) => c.id)).toEqual(["bwb-p1", "bwb-p0"]);
    expect(chains[0]!.steps.map((x) => x.role)).toEqual(["open", "add"]);
    expect(chains[0]!.net).toBe(-30);
    expect(chains[1]!.steps.map((x) => x.role)).toEqual(["open", "closed"]);
    expect(chains[1]!.net).toBe(215);
  });

  it("draws a resolved chain's net, red when it lost", () => {
    const html = renderToString(
      <DayChains
        chains={[{ id: "x", title: "SPX iron condor", sub: "", steps: [], open: false, net: -40, netLabel: "net" }]}
        empty="none"
      />,
    );
    expect(html).toContain("lt-chain is-neg");
    expect(html).toContain("ended · net");
  });
});

/** The hand row and card (2026-11-03): 0DTE trades placed by hand, which no loop manages. */
describe("the hand row", () => {
  it("states the hand net beside the loops' total and never adds it in", () => {
    const html = render(payload({ hand: hand(HAND_IC) }));
    expect(html).toMatch(/<dt>By hand, not in the totals<\/dt><dd class="pnl-pos">\+\$168\.00/);
    expect(html).toContain("By hand: $168.00 at mark, not in the loops&#x27; total.");
    // the loops' total is still the loops' alone
    expect(html).toMatch(/Net today, all loops[\s\S]*?class="pf-hero muted"[^>]*>\$0\.00</);
  });

  it("lists each hand order with its legs, net price, cash and fees", () => {
    const html = render(payload({ hand: hand(HAND_IC) }));
    expect(html).toContain("By hand, SPX 0DTE");
    // one trade card, its legs in the order-chain look
    expect(html.match(/tc-card/g)?.length).toBe(1);
    for (const leg of ["1 4980P @ 2.50", "1 4970P @ 1.20", "1 5080C @ 1.30", "1 5090C @ 0.40"]) expect(html).toContain(leg);
    expect(html.match(/>STO</g)?.length).toBe(2);
    expect(html.match(/>BTO</g)?.length).toBe(2);
    expect(html).toContain("2.20 cr");
    expect(html).toContain("+$220.00");
    expect(html).toContain("fees $2.00");
    expect(html).toContain("11:35"); // 15:35Z in ET
    expect(html).toContain("no loop manages these"); // the amber flag stays on the card
  });

  it("names a leg the fills cannot explain, and draws no net for it", () => {
    const html = render(
      payload({
        hand: hand({
          ...HAND_IC,
          unreconciled: [{ symbol: "SPXW  261015C05100000", held: -1, loopFills: 0, handFills: 0 }],
          mark: null,
          gross: null,
          net: null,
        }),
      }),
    );
    expect(html).toContain("does not reconcile");
    expect(html).toContain("SPXW  261015C05100000: -1 held, but today&#x27;s fills explain 0");
    expect(html).toContain("By hand: n/r");
    expect(html).toMatch(/class="lv-state is-bad"[^>]*>SPXW  261015C05100000: -1 held/);
  });

  it("lists yesterday's expired legs muted, never red, on a morning with no hand trade", () => {
    const html = render(
      payload({
        hand: hand({
          expiredHeld: [
            { symbol: "SPXW  261014P04950000", expiry: "2026-10-14", quantity: -1 },
            { symbol: "SPXW  261014P04940000", expiry: "2026-10-14", quantity: 1 },
          ],
          caveats: ["the account history holds nothing older than today, so today's fills may not all be in it"],
        }),
      }),
    );
    expect(html).toContain("By hand, ");
    expect(html).toMatch(
      /class="lv-state"[^>]*>2 expired legs still listed by the broker until it processes the expiry, not counted here \(2026-10-14: −1 4950P \+1 4940P\)/,
    );
    expect(html).toMatch(/class="lv-state"[^>]*>the account history holds nothing older than today/);
    expect(html).not.toContain("is-bad");
  });

  it("names one expired leg in the singular", () => {
    expect(expiredWords([{ symbol: "SPXW  261014C05100000", expiry: "2026-10-14", quantity: -1 }])).toBe(
      "1 expired leg still listed by the broker until it processes the expiry, not counted here (2026-10-14: −1 5100C)",
    );
    expect(expiredWords([])).toBeNull();
  });

  it("draws no by-hand section on a day with nothing by hand, whatever its general notes say", () => {
    const html = render(payload());
    expect(html).not.toContain("What was traded by hand?");
    expect(html).not.toContain("By hand, ");
    expect(html).not.toContain("tc-card");
    const noted = render(payload({ hand: hand({ caveats: ["the account history holds nothing older than today"] }) }));
    expect(noted).not.toContain("What was traded by hand?");
  });

  it("shows a hand view that could not be read, since silence would read as no trades", () => {
    const html = render(payload({ hand: hand({ status: "unread", reason: "the account history failed" }) }));
    expect(html).toContain("What was traded by hand?");
    expect(html).toContain("not read: the account history failed");
  });

  it("shows only the accounts with something by hand, and names the account when several carry a hand view", () => {
    const html = render(
      payload({
        hand: hand({ status: "none", account: "****2375" }),
        handOthers: [hand({ ...HAND_IC, account: "margin ****4222" }), hand({ status: "none", account: "margin ****8569" })],
      }),
    );
    expect(html).toContain("What was traded by hand?");
    expect(html).toContain("margin ****4222");
    expect(html).not.toContain("****2375 ·");
    expect(html).not.toContain("****8569");
    expect(html.match(/What was traded by hand\?/g)).toHaveLength(1);
  });

  it("says what has something to show", () => {
    expect(handHasContent(hand({ status: "none" }))).toBe(false);
    expect(handHasContent(hand({ caveats: ["x"] }))).toBe(false);
    expect(handHasContent(hand(HAND_IC))).toBe(true);
    expect(handHasContent(hand({ status: "unread" }))).toBe(true);
    expect(handHasContent(hand({ afterPublish: ["SPXW  261015P04980000"] }))).toBe(true);
    expect(handHasContent(hand({ expiredHeld: [{ symbol: "SPXW  261014P04950000", expiry: "2026-10-14", quantity: -1 }] }))).toBe(true);
  });

  it("says beside the total when the ladder is at the overnight bid and the other loops at the close, and only then", () => {
    const d = payload({
      loops: [
        loop("meic", { open: 2, mark: { value: 50, at: "2030-01-02T21:00:00.000Z", basis: "net of fees to date" } }),
        loop("ladder", {
          open: 1,
          mark: { value: -5, at: "2030-01-03T04:40:00.000Z", basis: "each held lot at its fund's overnight bid", overnight: true },
        }),
      ],
    });
    d.suite.unrealised = { value: 45, at: "2030-01-02T21:00:00.000Z", summed: ["meic", "ladder"], overnight: ["ladder"], unmarked: [] };
    const html = render(d).replace(/<!-- -->/g, "");
    expect(html).toContain("ladder at the overnight bid; meic at the close");
    expect(overnightNote({ ...d.suite.unrealised, summed: ["ladder"] })).toBe("ladder at the overnight bid");
    d.suite.unrealised = { ...d.suite.unrealised, overnight: [] };
    expect(render(d)).not.toContain("overnight bid;");
    expect(overnightNote({ ...d.suite.unrealised, value: null, overnight: ["ladder"] })).toBeNull();
  });

  it("leads the open line with the loops' unrealised total, then each loop's part; the hand trades beside it, never in it", () => {
    const d = payload({
      loops: [
        loop("flies", { open: 1, mark: { value: -20, at: "2030-01-02T17:44:30.000Z", basis: "mid mark, net of fees" } }),
        loop("meic", { open: 2, mark: { value: 50, at: "2030-01-02T17:44:10.000Z", basis: "net of fees to date" } }),
        loop("bwb", { open: 0, mark: null }),
      ],
      hand: hand(HAND_IC),
    });
    d.suite.unrealised = { value: 30, at: "2030-01-02T17:44:10.000Z", summed: ["flies", "meic"], overnight: [], unmarked: [] };
    const items = openAtMark(d);
    expect(items.map((i) => [i.label, i.value])).toEqual([
      ["flies", -20],
      ["meic", 50],
      ["by hand", 168],
    ]);
    const html = render(d).replace(/<!-- -->/g, "");
    expect(html).toMatch(/<dt>Open at mark<\/dt><dd class="pnl-pos"[^>]*>\+\$30\.00/);
    expect(html).toMatch(/<dt>MEIC<\/dt><dd class="pnl-pos">\+\$50\.00/);
    // the hand trades' 168 is beside the total, never in it, and the realised total is untouched
    expect(html).not.toContain("$198.00");
    expect(html).toMatch(/Net today, all loops[\s\S]*?class="pf-hero muted"[^>]*>\$0\.00</);
    expect(unrealisedTitle(d.suite.unrealised)).toContain("over flies, meic");
  });

  it("reads the total n/r and names the loop that could not be marked", () => {
    const d = payload({ loops: [loop("bwb", { open: 1, mark: { value: null, at: null, basis: "n/r when any is unmarked" } })] });
    d.suite.unrealised = { value: null, at: null, summed: [], unmarked: [{ loop: "bwb", reason: "1 open, not all marked" }] };
    const html = render(d).replace(/<!-- -->/g, "");
    expect(html).toMatch(/<dd class="muted" title="Not totalled: bwb — 1 open, not all marked">n\/r/);
  });

  it("says nothing is open when no loop holds anything and no hand leg is held", () => {
    const d = payload({
      loops: [loop("flies", { open: 0, mark: null }), loop("meic", { open: 0, mark: { value: null, at: null, basis: "x" } })],
    });
    expect(openAtMark(d)).toEqual([]);
    expect(render(d)).toContain(">nothing open<");
  });
});

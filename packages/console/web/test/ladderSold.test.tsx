import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { LadderSold, LadderSoldArm, LadderSoldLot, LadderSoldPath, LadderSoldSums } from "@console/shared";

vi.mock("../src/lib/prefs", () => ({
  useBoolPref: () => false,
  usePrefsSync: () => undefined,
  usePrefsVersion: () => 0,
  writePref: async () => undefined,
  getPref: () => undefined,
}));

const page = await import("../src/pages/Ladder/LadderSold");

/** The history tab, paper and live: every lot, price and time here is invented. */
const html = (el: React.ReactElement) =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
const words = (el: React.ReactElement) =>
  html(el)
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ")
    .replace(/ ([.,])/g, "$1");

const lot = (over: Partial<LadderSoldLot> = {}): LadderSoldLot => ({
  position_id: "session:SEMX:2026-11-24:1",
  arm: "session",
  symbol: "SEMX",
  shares: 10,
  fill: "SEMX|a",
  buy_price: 40,
  bought_session: "2026-11-24",
  bought_time: "10:12:00",
  sell_price: 41.6,
  sold_session: "2026-11-25",
  sold_time: "15:20:00",
  days: 1,
  ref_close: 43,
  buy_level: 40,
  target: 41.6,
  reason: "target_gain",
  entry: -400,
  exit: 416,
  gross: 16,
  fees: -0.04,
  buy_fees: null,
  sell_fees: null,
  fees_source: null,
  settlement: 0,
  slippage: 0,
  net: 15.96,
  net_pct: 3.99,
  ...over,
});
const sums = (over: Partial<LadderSoldSums> = {}): LadderSoldSums => ({
  lots: 1,
  entry: -400,
  exit: 416,
  gross: 16,
  fees: -0.04,
  settlement: 0,
  slippage: 0,
  net: 15.96,
  per_lot: 15.96,
  bands: [0, 1, 0, 0],
  longest_days: 1,
  on_schedule_fee: 0,
  ...over,
});
const open = (over: Partial<NonNullable<LadderSoldArm["open"]>> = {}): NonNullable<LadderSoldArm["open"]> => ({
  open: 2,
  cost: -700,
  worth: 660,
  mark: -40,
  fees: -0.05,
  net: -40.05,
  unmarked: 0,
  unmarked_cost: 0,
  bands: [0, 1, 0, 1],
  oldest_days: 30,
  overnight: null,
  ...over,
});
const arm = (over: Partial<LadderSoldArm> = {}): LadderSoldArm => ({
  arm: "session",
  enabled: true,
  sold: sums(),
  open: open(),
  total: -24.09,
  ...over,
});
const chain = lot({ position_id: "chain:SEMX:2026-11-24:1", arm: "chain", shares: 5, entry: -200, exit: 208, gross: 8, net: 7.96 });
const payload = (over: Partial<LadderSold> = {}): LadderSold => ({
  ok: true,
  mode: "paper",
  date: "2026-12-01",
  from: null,
  to: null,
  fund: null,
  twin_arm: "session",
  funds: ["SEMX"],
  arms: [
    arm({ arm: "chain", enabled: false, sold: sums({ net: 7.96 }), open: open({ open: 0, bands: [0, 0, 0, 0] }), total: 7.96 }),
    arm(),
  ],
  lots: [lot(), chain],
  breaks: [],
  ...over,
});
const body = (t: LadderSold, over: Record<string, unknown> = {}) => (
  <page.LadderSoldBody
    res={{ ok: true, data: t, error: null }}
    live={t.mode === "live"}
    arm={null}
    onArm={() => undefined}
    onAll={() => undefined}
    onFund={() => undefined}
    {...over}
  />
);

describe("what the lots add up to", () => {
  it("opens on live's paper twin and sets the open lots beside the sold ones, down to one total", () => {
    const out = words(body(payload()));
    expect(out).toContain("Net of 1 lot sold +$15.96");
    expect(out).toContain("Gross +$16.00 Fees -$0.04 Settlement fees $0.00 Slippage $0.00 Net +$15.96");
    expect(out).toContain("2 open lots, after fees -$40.05");
    expect(out).toContain("Total, sold and open -$24.09");
    expect(out).toContain("Up or down at the bid -$40.00");
  });

  it("reads the arm picked, and lists one that is switched off", () => {
    const out = words(body(payload(), { arm: "chain" }));
    expect(out).toContain("switched off");
    expect(out).toContain("No lot is open.");
    expect(out).toContain("Total, sold and open +$7.96");
  });

  it("shows a range as its sold lots alone: no open side, no total", () => {
    const ranged = { from: "2026-11-23", to: "2026-11-27", arms: [arm({ open: null, total: null })] };
    const out = words(body(payload(ranged)));
    expect(out).toContain("Sold in this range");
    expect(out).toContain("Net of the lots sold");
    expect(out).not.toContain("Total, sold and open");
    expect(out).not.toContain("Still open,");
    expect(out).not.toContain("Oldest still open");
    expect(out).not.toContain("n/r");
  });

  it("says a range sold nothing rather than drawing zeros", () => {
    const none = sums({ lots: 0, entry: 0, exit: 0, gross: 0, fees: 0, net: 0, bands: [0, 0, 0, 0], longest_days: null });
    const out = words(body(payload({ from: "2026-10-01", lots: [], arms: [arm({ sold: none, open: null, total: null })] })));
    expect(out).toContain("No lot sold in this range");
    expect(out).toContain("No lot sold in what is picked");
    expect(out).toContain("Longest a sale took none sold");
  });

  it("reads the total n/r while an open lot has no price, naming its cost", () => {
    const out = words(body(payload({ arms: [arm({ open: open({ unmarked: 1, unmarked_cost: -300 }), total: null })] })));
    expect(out).toContain("1 open lot n/r");
    expect(out).toContain("2 open lots, after fees n/r");
    expect(out).toContain("Total, sold and open n/r");
    expect(out).toContain("Cost, with a price");
    expect(out).toContain("After fees, lots with a price");
  });

  it("says when the open lots are at an overnight bid, with its time", () => {
    expect(words(body(payload()))).toContain("open lots are as of now");
    const late = open({ overnight: { date: "2026-12-01", time: "21:30" } });
    expect(words(body(payload({ arms: [arm({ open: late })] })))).toContain("open lots at the overnight bid, Dec 1, 9:30 PM");
  });

  it("never totals across arms", () => {
    const out = words(body(payload(), { all: true }));
    expect(out).toContain("Pick an arm to see what it adds up to");
    expect(out).not.toContain("Net of");
    expect(out).not.toContain("How long lots took to sell");
    expect(out).not.toContain("+$23.92");
    // One pair of trades is one row, each arm with its own net.
    expect(out).toContain("1 of 1 sale, newest sale first");
    expect(out).toContain("+$15.96");
    expect(out).toContain("+$7.96");
  });
});

describe("every sold lot", () => {
  const cards = (over: Partial<LadderSoldLot>, live = false, t = payload()) => (
    <page.LotsCard t={t} lots={[lot(over)]} live={live} onArm={() => undefined} initiallyOpen={lot(over).position_id} />
  );

  it("adds a lot up across its row", () => {
    const out = words(body(payload()));
    expect(out).toContain("-$400.00 +$416.00 +$16.00 -$0.04 $0.00 $0.00 +$15.96");
    expect(out).toContain("1 of 1 lot, newest sale first");
  });

  it("names the other arms that made the same trades, never its own", () => {
    const own = lot({ position_id: "session:SEMX:2026-11-24:2" });
    const out = html(cards({}, false, payload({ lots: [lot(), own, chain] })));
    expect(out.match(/class="link-button"/g)).toHaveLength(1);
    expect(words(cards({}))).toContain("Same buy and sale in");
    expect(words(cards({ fill: "SEMX|other" }))).not.toContain("Same buy and sale in");
  });

  it("splits a live lot's fee, and marks one the broker has not billed", () => {
    const over = { buy_fees: -0.01, sell_fees: -0.03, ref_close: null };
    const billed = words(cards({ ...over, fees_source: "broker" }, true));
    expect(billed).toContain("of it, the buy -$0.01");
    expect(billed).toContain("of it, the sale -$0.03");
    expect(billed).not.toContain("schedule");
    expect(billed).not.toContain("Previous close");
    expect(words(cards({ ...over, fees_source: "modeled" }, true))).toContain("Fees from the schedule");
  });

  it("counts the live lots on the schedule fee", () => {
    const t = payload({ mode: "live", arms: [arm({ sold: sums({ lots: 3, on_schedule_fee: 1 }) })], lots: [lot()] });
    expect(words(body(t))).toContain("1 lot on the schedule fee");
    expect(words(body(payload({ mode: "live", arms: [arm()], lots: [lot()] })))).not.toContain("on the schedule fee");
  });
});

describe("a lot opened", () => {
  const path = (over: Partial<LadderSoldPath> = {}): LadderSoldPath => ({
    ok: true,
    position_id: "x",
    split: null,
    points: [
      { date: "2026-11-24", time: "10:12:00", bid: 40 },
      { date: "2026-11-24", time: "11:00:00", bid: 38 },
      { date: "2026-11-25", time: "15:20:00", bid: 41.6 },
    ],
    low: { price: 38, date: "2026-11-24", time: "11:00:00", mark: -20 },
    ...over,
  });
  const detail = (l: LadderSoldLot, p = path()) => (
    <page.LotDetail l={l} res={{ ok: true, data: p, error: null }} live={false} money={null} />
  );

  it("draws the bids inside the plot, higher prices higher", () => {
    const { y, line } = page.heldPath(path(), lot());
    expect(y(41.6)).toBeLessThan(y(40));
    expect(y(40)).toBeLessThan(y(38));
    const ys = line.split(" ").map((p) => Number(p.split(",")[1]));
    expect(Math.min(...ys)).toBeGreaterThan(0);
    expect(Math.max(...ys)).toBeLessThan(100);
  });

  it("pulses the buy, then the sale", () => {
    const out = html(detail(lot()));
    expect(out).toContain('class="eh-end ls-buy pulse-dot"');
    expect(out).toContain('class="eh-end ls-sell pulse-dot is-second"');
  });

  it("gives the lowest bid, when, and what the lot was down", () => {
    const out = words(detail(lot()));
    expect(out).toContain("Lowest bid seen 38.00, Nov 24, 11:00 AM");
    expect(out).toContain("The lot then, before fees -$20.00");
    expect(out).toContain("Target, gain over cost 41.60");
  });

  it("words each target by the reason it sold", () => {
    expect(words(detail(lot({ reason: "target_breakeven" })))).toContain("Target, breakeven after fees");
    expect(words(detail(lot({ reason: "target_floor" })))).toContain("Target, 95% of cost");
    expect(words(detail(lot({ reason: null })))).toContain("Why it sold n/r");
  });

  it("shows for several arms only what they share: no arm's dollars as the lot's", () => {
    const shared = (o: Partial<LadderSoldLot>) => (
      <page.LotDetail
        l={lot()}
        shared={[lot(), { ...chain, ...o }]}
        res={{ ok: true, data: path(), error: null }}
        live={false}
        money={null}
      />
    );
    expect(words(shared({}))).not.toContain("The lot then");
    expect(words(shared({}))).toContain("Target, gain over cost 41.60");
    expect(words(shared({ reason: "target_breakeven" }))).toContain("Why it sold differs by arm");
    expect(words(shared({ buy_level: 39 }))).toContain("Buy level differs by arm");
  });

  it("says so where no price was recorded, and where the read failed", () => {
    const none = words(detail(lot(), path({ points: [], low: null })));
    expect(none).toContain("No price recorded");
    expect(none).toContain("Lowest bid seen n/r");
    const failed = <page.LotDetail l={lot()} res={{ ok: false, data: null, error: "boom" }} live={false} money={null} />;
    expect(words(failed)).toContain("the prices could not be read");
  });
});

describe("a read with nothing to show", () => {
  it("tells a ledger that never ran from a read that failed", () => {
    expect(words(body(payload(), { absent: true }))).toContain("The ladder has not run on this machine");
    expect(words(body(payload(), { res: { ok: false, data: null, error: "boom" } }))).toContain("the sold lots could not be read");
  });
});

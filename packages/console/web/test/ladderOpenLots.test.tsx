import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type {
  LadderHeld,
  LadderHeldArm,
  LadderHeldBook,
  LadderHeldFund,
  LadderHeldLot,
  LadderHeldRoom,
  LadderLiveHeld,
} from "@console/shared";

vi.mock("../src/lib/prefs", () => ({
  useBoolPref: () => false,
  usePrefsSync: () => undefined,
  usePrefsVersion: () => 0,
  writePref: async () => undefined,
  getPref: () => undefined,
}));

const page = await import("../src/pages/Ladder/LadderLots");

/** The open lots tab, paper and live: every lot, price, limit and time here is invented. */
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

const D = "2026-12-01";
const lot = (over: Partial<LadderHeldLot> = {}): LadderHeldLot => ({
  position_id: "a",
  symbol: "SEMX",
  shares: 10,
  price: 40,
  bought_session: "2026-11-24",
  bought_time: "10:12:00",
  days: 7,
  old: false,
  target: 41.6,
  stage: "gain",
  next_target: null,
  low: { price: 37.5, date: D, time: "09:51:00" },
  cost: -400,
  bid: 38,
  worth: 380,
  mark: -20,
  fees: -0.02,
  to_go_pct: 9.47,
  ...over,
});
const blind = lot({ position_id: "b", symbol: "TQEX", bid: null, worth: null, mark: null, fees: null, to_go_pct: null, low: null });
const book = (over: Partial<LadderHeldBook> = {}): LadderHeldBook => ({
  open: 1,
  cost: -400,
  worth: 380,
  mark: -20,
  fees: -0.02,
  net: -20.02,
  unmarked: 0,
  unmarked_cost: 0,
  oldest_days: 7,
  over_18: 0,
  in_loss: 1,
  nearest_pct: 9.47,
  ...over,
});
const FLAT = book({
  open: 0,
  cost: null,
  worth: null,
  mark: null,
  fees: null,
  net: null,
  oldest_days: null,
  in_loss: 0,
  nearest_pct: null,
});
const fund = (lots: LadderHeldLot[], over: Partial<LadderHeldFund> = {}): LadderHeldFund => ({
  ...book({ open: lots.length }),
  symbol: lots[0]!.symbol,
  bid: lots[0]!.bid,
  bid_date: D,
  bid_time: "14:40:00",
  source: "session",
  lots,
  ...over,
});
const room = (over: Partial<LadderHeldRoom> = {}): LadderHeldRoom => ({
  lots: 5,
  dollars: null,
  per_fund: [{ symbol: "SEMX", open: 1, taken: 1, lots: 5, lot_dollars: 500 }],
  open: 1,
  taken: 1,
  used_dollars: 400,
  resting_buys: 0,
  resting_dollars: 0,
  more: 4,
  binds: null,
  ...over,
});
const arm = (name: string, over: Partial<LadderHeldArm> = {}): LadderHeldArm => ({
  arm: name,
  enabled: true,
  entry: "session",
  book: book(),
  funds: [fund([lot()])],
  room: room(),
  ...over,
});
const held = (arms: LadderHeldArm[], twin: string | null = "live-shadow"): LadderHeld => ({
  ok: true,
  mode: "paper",
  date: D,
  twin_arm: twin,
  arms,
});
const paper = (arms: LadderHeldArm[], pick: string | null = null) =>
  words(<page.LadderPaperLots res={{ ok: true, data: held(arms), error: null }} arm={pick} onArm={() => undefined} />);
const live = (over: Partial<LadderLiveHeld> = {}, status?: never) =>
  words(
    <page.LadderLiveLots
      status={status}
      res={{
        ok: true,
        error: null,
        data: {
          ok: true,
          mode: "live",
          date: D,
          arm: "shadow",
          dry_run: false,
          book: book(),
          funds: [fund([lot({ sell: { limit: 41.6, tif: "GTC" } })])],
          room: room({ dollars: 2000 }),
          loss: { limit: 100, down: 20, past: false },
          ...over,
        },
      }}
    />,
  );

describe("whose lots", () => {
  it("opens on live's twin, takes a pick, and falls back to the first arm", () => {
    const h = held([arm("session"), arm("live-shadow")]);
    expect(page.shownArm(h, null)?.arm).toBe("live-shadow");
    expect(page.shownArm(h, "session")?.arm).toBe("session");
    expect(page.shownArm(h, "gone")?.arm).toBe("live-shadow");
    expect(page.shownArm({ ...h, twin_arm: null }, null)?.arm).toBe("session");
    expect(page.shownArm({ ...h, arms: [] }, null)).toBeNull();
  });

  it("groups by what makes an arm buy, and keeps a rule it has no words for, last", () => {
    const arms = [arm("x", { entry: "new_rule" }), arm("c", { entry: "close_reset" }), arm("s"), arm("o", { entry: "once" })];
    expect(page.byRule(arms).map(([r, a]) => [r, a.map((x) => x.arm)])).toEqual([
      ["One lot a session", ["o"]],
      ["Every session", ["s"]],
      ["Every close", ["c"]],
      ["new rule", ["x"]],
    ]);
  });

  it("says an arm with nothing open holds no lot, never n/r or a zero", () => {
    const row = paper([arm("live-shadow"), arm("session", { book: FLAT, funds: [] })]).split("Every arm ›")[0]!;
    expect(row).toContain("no lot");
    expect(row).not.toContain("n/r");
    expect(row).not.toContain("$0.00");
  });
});

describe("what is held and its worth", () => {
  it("gives the mark before fees, the net after them, and rows that add up", () => {
    const out = paper([arm("live-shadow")]);
    expect(out).toContain("1 lot open on SEMX, before fees.");
    expect(out).toMatch(
      /Paid for the lots -\$400\.00 Worth at the bid \$380\.00 Up or down at the bid -\$20\.00 Fees, buying and selling, estimated -\$0\.02 After fees -\$20\.02/,
    );
  });

  it("names a lot with no bid, leaves it out, and says the cost row is the priced lots'", () => {
    const out = paper([
      arm("live-shadow", {
        book: book({ open: 2, unmarked: 1, unmarked_cost: -400 }),
        funds: [
          fund([lot()]),
          fund([blind], { bid: null, bid_date: null, bid_time: null, source: null, unmarked: 1, cost: null, worth: null, mark: null }),
        ],
      }),
    ]);
    expect(out).toContain("1 lot n/r, cost $400.00, left out.");
    expect(out).toContain("Paid for the lots with a price");
    expect(out).toContain("TQEX bid n/r");
  });

  it("is one line and the room left where nothing is held", () => {
    const out = paper([arm("live-shadow", { book: FLAT, funds: [], room: room({ open: 0, taken: 0, more: 5 }) })]);
    expect(out).toContain("This arm holds no lot");
    expect(out).not.toContain("How far is each lot");
    expect(out).toContain("0 of 5 lots open");
  });
});

describe("every lot on its fund's price", () => {
  it("names the sell price, the low and its time, and how far the bid must rise", () => {
    const out = paper([arm("live-shadow")]);
    expect(out).toContain("10 at 40.00 Nov 24, 10:12 AM held 7 days");
    expect(out).toContain("sells at 41.60");
    expect(out).toContain("low 37.50, today 9:51 AM");
    expect(out).toContain("9.5% to its sale");
    expect(out).not.toContain("over 18 days Held");
  });

  it("says when and how low a falling sell price goes next, with its key only then", () => {
    const falls = lot({ stage: "breakeven", next_target: { price: 38, from: "2026-12-19" } });
    const out = paper([arm("live-shadow", { funds: [fund([falls])] })]);
    expect(out).toContain("sells at 41.60 (at breakeven)");
    expect(out).toContain("then 38.00 from Dec 19");
    expect(out).toContain("next lower sell price");
    expect(paper([arm("live-shadow")])).not.toContain("next lower sell price");
  });

  it("says what kind of bid it is and from when", () => {
    const f = fund([lot()]);
    expect(page.bidWords(f, D)).toBe("bid 38.00 at 2:40 PM");
    expect(page.bidWords({ ...f, source: "overnight", bid_time: "21:30:00" }, D)).toBe("overnight bid 38.00 at 9:30 PM");
    expect(page.bidWords({ ...f, bid_date: "2026-11-27", bid_time: "13:01:00" }, D)).toBe("bid 38.00, Nov 27 1:01 PM");
    expect(page.bidWords({ ...f, bid: null }, D)).toBe("bid n/r");
  });

  it("keeps every mark inside the scale", () => {
    const out = html(
      <page.LadderPaperLots
        res={{
          ok: true,
          data: held([arm("live-shadow", { funds: [fund([lot({ next_target: { price: 33.1, from: "2026-12-19" } })])] })]),
          error: null,
        }}
        arm={null}
        onArm={() => undefined}
      />,
    );
    const lefts = [...out.matchAll(/left:(-?[\d.]+)%/g)].map((m) => Number(m[1]));
    expect(lefts.length).toBeGreaterThan(5);
    expect(lefts.every((v) => v >= 0 && v <= 100)).toBe(true);
  });
});

describe("live", () => {
  it("shows the sell at the broker, and warns when a lot has none, but not in a practice run", () => {
    expect(live()).toContain("sell resting at the broker");
    const bare = { funds: [fund([lot({ sell: null })])] };
    expect(live(bare)).toContain("no sell at the broker");
    expect(live({ ...bare, dry_run: true })).not.toContain("no sell at the broker");
  });

  it("names the sell's own price where it is not the lot's", () => {
    expect(live({ funds: [fund([lot({ sell: { limit: 41.2, tif: "GTC" } })])] })).toContain("sell resting at the broker at 41.20");
    expect(live()).not.toContain("resting at the broker at");
  });

  it("says no money is in a lot and how many buys rest", () => {
    const out = live({
      book: FLAT,
      funds: [],
      room: room({ dollars: 2000, open: 0, taken: 5, used_dollars: 1900, resting_buys: 5, resting_dollars: 1900, more: 0, binds: "lots" }),
    });
    expect(out).toContain("No live lot is held No money is in a lot. 5 buys are resting.");
    expect(out).toContain("0 of 5 lots open 5 buys are resting below the price.");
    expect(out).toContain("$1,900.00 of $2,000.00");
    expect(out).not.toContain("at its cap");
  });

  it("reads the loss limit, past it, and one that cannot be judged", () => {
    expect(live()).toContain("$20.00 down of $100.00");
    expect(live()).not.toContain("past its loss limit");
    expect(live({ loss: { limit: 100, down: 120, past: true } })).toContain("past its loss limit");
    const unknown = live({ loss: { limit: 100, down: null, past: null } });
    expect(unknown).toContain("n/r of $100.00");
    expect(unknown).toContain("loss limit n/r");
    expect(unknown).not.toContain("past its loss limit");
  });

  it("says why the loop leaves a lot alone, and does not also say a sell is missing", () => {
    const at = (apart: "review" | "other_arm") => live({ funds: [fund([lot({ sell: null, apart })])] });
    expect(at("review")).toContain("waits for a person");
    expect(at("other_arm")).toContain("another arm's lot");
    expect(at("review") + at("other_arm")).not.toContain("no sell at the broker");
  });

  it("names the account masked in the header, and never whole", () => {
    const client = new QueryClient();
    client.setQueryData(["ladder-live-status"], { ok: true, mode: "live", account: "****1234" });
    const out = renderToString(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <page.LadderLotsHead mode="live" onMode={() => undefined} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(out).toContain("****1234");
    expect(out).not.toMatch(/\b\d?[A-Z]{2}\d{5}\b/);
  });

  it("says when it could not be read or has never run, never an empty book", () => {
    const at = (res: Parameters<typeof page.LadderLiveLots>[0]["res"], absent = false) =>
      words(<page.LadderLiveLots res={res} status={undefined} absent={absent} />);
    expect(at({ ok: false, data: null, error: "locked" })).toContain("the live lots could not be read");
    expect(at({ ok: false, data: null, error: "locked" })).not.toContain("No live lot is held");
    expect(at(undefined, true)).toContain("Live has not run on this machine");
  });
});

describe("room left", () => {
  it("says what may still be bought, at the cap, and when another limit binds", () => {
    expect(page.roomWords(room(), false)).toBe("This arm can still buy 4 more.");
    expect(page.roomWords(room({ more: 0, binds: "lots" }), false)).toBe("Its lot limits allow no other until one sells.");
    expect(page.roomWords(room({ more: 0, binds: "dollars" }), false)).toBe("The dollar ceiling has no room for a full-size lot.");
    expect(page.roomWords(room({ open: 5, more: 0, binds: "lots" }), false)).toBe("At its cap until a lot sells.");
    expect(page.roomWords(room({ resting_buys: 1 }), true)).toBe("1 buy is resting below the price.");
    expect(page.roomWords(room({ open: 5, more: 0, binds: "lots" }), true)).toBe("At its cap until a lot sells.");
    expect(page.roomWords(room(), true)).toBe("No buy is resting now.");
  });

  it("gives an arm switched off no room, and still its lots", () => {
    const out = paper([arm("live-shadow", { enabled: false, room: null })]);
    expect(out).toContain("switched off");
    expect(out).toContain("No room to show");
    expect(out).toContain("10 at 40.00");
  });
});

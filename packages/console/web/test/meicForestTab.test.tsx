import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { addUp, bookMoney, condorRows, focusOf, forestBooks, listOrder, listValue, payZones, roomAt } from "../src/lib/meicForest";
import { ForestBody, closedRows, listLines, openRows, roomLines, zoneWords } from "../src/pages/Meic/MeicForest";
import type { ForestArm, ForestPosition, MeicForest } from "../src/pages/Meic/MeicForestCard";

/** MEIC's forest tab: the arms beside the chart, one book's money and condors, and each book's room. */

const PRICES = [7300, 7310, 7320, 7330, 7340, 7350, 7360, 7370];
/** A 7320/7350 condor, 10 wide, for $200. */
const at = (sp: number) => 200 - 100 * (Math.min(Math.max(7320 - sp, 0), 10) + Math.min(Math.max(sp - 7350, 0), 10));

let n = 0;
const condor = (o: Partial<ForestPosition> = {}): ForestPosition => ({
  icOrderId: `c${++n}`,
  putStrike: 7320,
  callStrike: 7350,
  wingWidth: 10,
  putWing: null,
  callWing: null,
  netCredit: 2,
  quantity: 1,
  held: null,
  ending: "expired",
  atSpot: 200,
  gross: 200,
  fees: 7,
  settlementFees: 0,
  stopped: o.ending === "stopped",
  ...o,
});
const OPEN = { ending: null, gross: null, fees: null, settlementFees: null } as const;

const book = (arm: string, positions: ForestPosition[]): ForestArm => ({
  arm,
  positions,
  prices: PRICES,
  pnl: PRICES.map((p) => at(p) * positions.length),
  outcome: { entered: positions.length, stopped: 0, expired: 0, open: 0, realisedNet: 0 },
  perPosition: positions.map((p) => ({ icOrderId: p.icOrderId, pnl: PRICES.map(at) })),
});

const forest = (o: Partial<MeicForest>): MeicForest => ({
  mode: "paper",
  tradeDate: "2026-12-22",
  symbol: "SPX",
  symbols: ["SPX"],
  tradesToday: 1,
  openPositions: 0,
  asEntered: [],
  arms: [],
  session: (o.asEntered ?? []).map((a) => ({
    arm: a.arm,
    entered: 1,
    expired: 1,
    settled: 0,
    stopped: 0,
    early: 0,
    open: 0,
    booked: 1,
    realisedNet: 0,
  })),
  armSymbols: ["SPX"],
  releasedStrikes: [],
  lastSpot: 7335,
  settle: 7335,
  ...o,
});

const render = (f: MeicForest, o: { picked?: string | null; page?: string | null; checked?: string[]; mode?: "paper" | "live" } = {}) =>
  renderToString(
    <MemoryRouter>
      <ForestBody
        f={f}
        checked={o.checked ?? []}
        picked={o.picked}
        page={o.page ?? null}
        mode={o.mode ?? "paper"}
        onPick={() => undefined}
        onGo={() => undefined}
      />
    </MemoryRouter>,
  ).replace(/<!-- -->/g, "");
const text = (html: string) => html.replace(/<[^>]+>/g, "|").replace(/\|+/g, "|");

describe("a book's money", () => {
  it("runs from the payoff held to the settle down to the net, each step its own row", () => {
    const m = bookMoney(
      [
        condor(),
        condor({ ending: "settled", atSpot: -300, gross: -300, settlementFees: 5 }),
        condor({ ending: "stopped", gross: -240, atSpot: 200 }),
        condor({ ending: "early", gross: 60, atSpot: 200 }),
      ],
      true,
    );
    expect(m).toMatchObject({ atSettle: 300, stops: -440, early: -140, fees: 28, settlementFees: 5, gross: -280, net: -313 });
    expect(m.atSettle! + m.stops! + m.early! - m.fees! - m.settlementFees!).toBeCloseTo(m.net!, 2);
  });
  it("says the stops changed nothing on a day without one, whatever the payoff rounds to", () => {
    const m = bookMoney([condor({ gross: 63.75, atSpot: 63.76 }), condor({ ending: "settled", gross: -41.87, atSpot: -41.88 })], true);
    expect(m.stops).toBe(0);
    expect(m.atSettle).toBe(21.88);
  });
  it("puts an early close under early closes, not stops", () => {
    const m = bookMoney([condor({ ending: "early", gross: 63.75, atSpot: 228.75 })], true);
    expect([m.stops, m.early]).toEqual([0, -165]);
    expect(closedRows(m, 7335).map((r) => r?.label)).toContain("What closing early changed");
  });
  it("counts a stop whose other side settled in the money as a stop", () => {
    const m = bookMoney([condor({ ending: "settled", stopped: true, gross: -550, atSpot: -300 })], true);
    expect([m.atSettle, m.stops]).toEqual([-300, -250]);
  });
  it("starts at the gross where no settle is recorded", () => {
    const m = bookMoney([condor({ ending: "stopped", gross: -240 })], false);
    expect([m.atSettle, m.stops]).toEqual([null, null]);
    expect(closedRows(m, null).flatMap((r) => (r === null ? [] : [r.label]))).toEqual(["Before fees", "Fees", "Settlement fees", "Net"]);
  });
  it("counts a half-stopped condor in the open figure alone", () => {
    const m = bookMoney(
      [
        condor({ ...OPEN, ending: "part", held: "call", gross: -351, fees: 8, atSpot: -245 }),
        condor({ ending: "stopped", gross: -100, fees: 5 }),
      ],
      false,
    );
    expect(m).toMatchObject({ open: 1, closed: 1, here: -245, net: -105 });
  });
  it("has no net while a condor's fees are unknown, and keeps an unsplit settlement in the fees", () => {
    expect(bookMoney([condor(), condor({ fees: null })], true).net).toBeNull();
    const m = bookMoney([condor({ ending: "settled", fees: 12, settlementFees: null })], true);
    expect(m.net).toBe(188);
    expect(m.settlementFees).toBeNull();
    expect(closedRows(m, 7335).flatMap((r) => (r === null ? [] : [r.label]))).toContain("Settlement fees");
  });
});

describe("the odd cent", () => {
  // Three condors whose fees and payoffs run past the cent, as the paper engine books them.
  const odd = () => condor({ gross: 41.875, atSpot: 41.87, fees: 6.887, settlementFees: 0 });
  it("is rounded once over the book, so the net is the other tabs' and the rows still add up", () => {
    const m = bookMoney([odd(), odd(), odd(), condor({ ending: "stopped", gross: -50.005, atSpot: 200, fees: 8.333 })], true);
    expect(m.net).toBe(Math.round((3 * (41.875 - 6.887) - 50.005 - 8.333) * 100) / 100);
    expect(Math.round((m.atSettle! + m.stops! + m.early! - m.fees! - m.settlementFees! - m.net!) * 100)).toBe(0);
  });
  it("is not rounded arm by arm into every arm", () => {
    const books = forestBooks(forest({ asEntered: [book("a", [odd()]), book("b", [odd()]), book("c", [odd()])] }));
    const lines = listLines(books, false, new Map());
    expect([lines[0]!.value, lines[1]!.value]).toEqual([104.96, 34.99]);
  });
  it("reads settlement in the fees of a book that split only some of it", () => {
    const m = bookMoney(
      [condor({ ending: "settled", fees: 7, settlementFees: 5 }), condor({ ending: "stopped", fees: 12, settlementFees: null })],
      true,
    );
    expect([m.fees, m.settlementFees]).toEqual([24, null]);
  });
});

describe("where a book pays", () => {
  it("ends each stretch where the line meets zero", () => {
    expect(payZones(PRICES, PRICES.map(at))).toEqual([{ from: 7318, to: 7352 }]);
  });
  it("leaves an end open past the last strike, and ignores a hair above zero", () => {
    expect(payZones([1, 2, 3], [100, 100, -100])).toEqual([{ from: null, to: 2.5 }]);
    expect(payZones([1, 2, 3], [0.001, 0.001, 0.001])).toEqual([]);
    expect(zoneWords([{ from: null, to: 7352 }])).toBe("below 7,352");
    expect(zoneWords([{ from: 731.84, to: 735.26 }])).toBe("731.8 – 735.3");
    expect(zoneWords([])).toBe("nowhere");
  });
  it("measures room to the nearest edge", () => {
    const z = [{ from: 7318, to: 7352 }];
    expect(roomAt(z, 7335)).toEqual({ below: 17, above: 17, least: 17 });
    expect(roomAt(z, 7345)).toMatchObject({ least: 7 });
    expect(roomAt(z, 7318)).toBe("outside");
    expect(roomAt([{ from: null, to: 7352 }], 7300)).toEqual({ below: null, above: 52, least: 52 });
  });
});

describe("the arms", () => {
  const a = book("bp-25k", [condor(), condor(), condor()]);
  const b = book("bp-10k", [condor({ gross: 500, atSpot: 500 }), condor({ gross: 500, atSpot: 500 })]);
  const c = book(
    "control",
    Array.from({ length: 9 }, () => condor()),
  );
  const f = forest({ asEntered: [a, b, c] });
  const books = forestBooks(f);
  const colours = new Map([
    ["bp-25k", "red"],
    ["bp-10k", "blue"],
  ]);

  it("list best first, control last, with every arm adding up all but control", () => {
    expect(listOrder(books, false).map((x) => x.arm)).toEqual(["bp-10k", "bp-25k", "control"]);
    const lines = listLines(books, false, colours);
    expect(lines.map((l) => [l.name, l.condors, l.value])).toEqual([
      ["Every arm", 5, 986 + 579],
      ["bp-10k", 2, 986],
      ["bp-25k", 3, 579],
      ["control", 9, 1737],
    ]);
  });
  it("open on the one with the most condors, control only where nothing else entered", () => {
    expect(focusOf(books, false, undefined, null)!.arm).toBe("bp-25k");
    expect(focusOf(books, false, undefined, "bp-10k")!.arm).toBe("bp-10k");
    expect(focusOf(books, false, "control", "bp-10k")!.arm).toBe("control");
    expect(focusOf(books, false, null, "bp-10k")).toBeNull();
    // An arm picked on another session that this one does not have.
    expect(focusOf(books, false, "gone", null)!.arm).toBe("bp-25k");
    expect(focusOf([books[2]!], false, undefined, null)!.arm).toBe("control");
  });
  it("say none open before the close, never $0", () => {
    const held = book("bp-25k", [condor({ ...OPEN, atSpot: 120 })]);
    const day = forestBooks(forest({ asEntered: [a, b, c], arms: [held] }));
    expect(listValue([day.find((x) => x.arm === "bp-10k")!], true)).toBeNull();
    const lines = listLines(day, true, colours);
    expect(lines.find((l) => l.name === "bp-10k")!.word).toBe("none open");
    expect(lines[0]).toMatchObject({ name: "Every arm", condors: 1, value: 120 });
  });
  it("rank by room, the ones outside after, control last", () => {
    const wide = { ...book("wide", [condor()]), pnl: PRICES.map(() => 100) };
    const out = { ...book("out", [condor()]), pnl: PRICES.map((p) => (p < 7330 ? 100 : -100)) };
    const rooms = roomLines(forestBooks(forest({ asEntered: [out, c, a, wide] })), false, 7335, true);
    expect(rooms.map((r) => [r.arm, r.room])).toEqual([
      ["wide", null],
      ["bp-25k", 17],
      ["out", "outside"],
      ["control", 17],
    ]);
  });
  it("add up on one grid", () => {
    expect(addUp([a, b])[2]).toBe(1000);
  });
});

describe("the condors", () => {
  it("fold the ones alike into a line, and no others", () => {
    const rows = condorRows([
      book("a", [condor(), condor(), condor({ ending: "stopped", gross: -50 }), condor({ callWing: 25 })]),
      book("b", [condor()]),
    ]);
    expect(rows.map((r) => [r.arm, r.ids.length, r.net, r.credit])).toEqual(
      [
        ["a", 2, 386, 400],
        ["a", 1, -57, 200],
        ["a", 1, 193, 200],
        ["b", 1, 193, 200],
      ].sort((x, y) => String(x[0]).localeCompare(String(y[0]))) as never,
    );
  });
});

describe("the tab", () => {
  const closed = forest({
    asEntered: [
      book("bp-25k", [condor({ icOrderId: "one" }), condor({ ending: "stopped", gross: -240 })]),
      book("bp-10k", [condor()]),
      book("control", [condor(), condor(), condor()]),
    ],
  });
  it("draws the picked arm with its money, its condors and links to their trades", () => {
    const html = render(closed, { checked: ["bp-25k", "pm1400-n1"] });
    const out = text(html);
    expect(out).toContain("bp-25k's book".replace("'", "&#x27;"));
    expect(out).toContain("book as entered");
    expect(out).toContain(
      "Held to the settle at 7,335|+$400.00|What the stops changed|-$440.00|Fees|-$14.00|Settlement fees|$0.00|Net|-$54.00",
    );
    expect(out).toContain("1 arm with no entry");
    expect(html).toContain('href="/meic/history?trade=one"');
    expect(html).toContain('aria-label="arm"');
  });
  it("leads a line of several condors to the arm's trades, not to the first of them", () => {
    const html = render(forest({ asEntered: [book("bp-25k", [condor({ icOrderId: "x1" }), condor({ icOrderId: "x2" })])] }));
    expect(html).not.toContain("trade=x1");
    expect(html).toContain('href="/meic/history');
  });
  it("draws every arm but control", () => {
    const html = render(closed, { picked: null });
    expect(text(html)).toContain("Every arm&#x27;s book");
    expect(text(html)).toContain("3 condors, after every cost");
    expect(html.match(/<polyline/g)).toHaveLength(2);
  });
  it("before the close leads with what the open condors pay, and keeps what is made apart", () => {
    const open = condor({ ...OPEN, atSpot: 120 });
    const f = forest({
      settle: null,
      asEntered: [
        book("bp-25k", [open, condor({ ending: "stopped", gross: -240 })]),
        book("bp-10k", [condor({ ending: "stopped", gross: -90 })]),
      ],
      arms: [book("bp-25k", [open])],
    });
    const out = text(render(f));
    expect(out).toContain("+$120.00| if it settles here|before fees, on the 1 condor still open");
    expect(out).toContain("Already made, on stops|-$247.00");
    expect(out).toContain("book as it stands");
    expect(out).not.toContain("Held to the settle");
    expect(out).toContain("+$200.00 in");
    // The other arm holds nothing: its own net, never a payoff of $0.
    const other = text(render(f, { picked: "bp-10k" }));
    expect(other).toContain("-$97.00| net|1 condor, after every cost; none is still open");
    expect(other).toContain("Before fees");
  });
  it("reads one live arm with no list and no comparison", () => {
    const html = render(forest({ asEntered: [book("live", [condor()])] }), { mode: "live" });
    expect(html).not.toContain("fo-arms");
    expect(html).not.toContain("Where each book pays");
  });
  it("says so where no arm entered", () => {
    expect(text(render(forest({})))).toContain("No arm entered on Dec 22");
  });
  it("names the symbol where the day traded two", () => {
    expect(text(render({ ...closed, symbols: ["SPX", "XSP"] }))).toContain("SPX only");
  });
  it("bounds the room before the close, and leaves the unbounded side in words", () => {
    const m = bookMoney([condor({ ...OPEN })], false);
    const rows = openRows(m, [100, -100], [{ from: null, to: 7352 }], 7335).flatMap((r) => (r === null ? [] : [[r.label, r.value]]));
    expect(rows).toContainEqual(["Room below", "no strike held"]);
    expect(rows).toContainEqual(["Room above", "17 pts"]);
    expect(rows.map((r) => r[0])).not.toContain("Already made");
  });
});

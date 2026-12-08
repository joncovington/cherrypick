import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { AutomationDayCard, AutomationDayPosition, AutomationsDay } from "@console/shared";

vi.mock("../src/lib/prefs", () => ({
  useBoolPref: () => false,
  usePrefsSync: () => undefined,
  usePrefsVersion: () => 0,
  writePref: async () => undefined,
  getPref: () => undefined,
}));

const { DayView, headline, subline, legWords, money } = await import("../src/pages/Automations/AutomationsDay");

/**
 * Automations › today draws the module's day as it is: states, words and money come from the document,
 * nothing is added up here. Invented numbers throughout. Shown to fail: with the settling row's figures
 * read from the last mark instead of the estimate, "shows a settling position's estimate" drew the mark.
 */

const html = (el: React.ReactElement, at = "/automations") =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[at]}>{el}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");

const pos = (over: Partial<AutomationDayPosition>): AutomationDayPosition => ({
  positionId: "x:2026-11-16",
  symbol: "SPX",
  state: "entered",
  entrySession: "2026-11-16",
  entryTime: "13:00",
  entryMinute: 780,
  entrySpot: 6000,
  expiration: "2026-11-16",
  quantity: 2,
  legs: [
    { name: "short_put", right: "P", side: -1, strike: 5990, expiry: "2026-11-16", far: false },
    { name: "long_put", right: "P", side: 1, strike: 5980, expiry: "2026-11-16", far: false },
  ],
  entryMid: 2.5,
  entryValue: 500,
  entryFees: 6.5,
  entrySlippage: 5,
  closesAt: null,
  mark: { time: "15:45", value: -100, spot: 6010 },
  changeToday: 400,
  unrealised: 400,
  settling: null,
  exit: null,
  ...over,
});

const card = (over: Partial<AutomationDayCard>): AutomationDayCard => ({
  name: "spread",
  symbol: "SPX",
  group: "default",
  due: true,
  state: "entered",
  decision: { state: "entered", step: null, words: null, window: "13:00–13:04", checks: null },
  positions: [],
  realised: null,
  settling: null,
  change: null,
  unrealised: null,
  realisedFloor: 0,
  realisedPriced: null,
  realisedModelled: {},
  settlingFloor: 0,
  ...over,
});

const SETTLING = pos({
  state: "settling",
  settling: {
    estimated: true,
    spot: 5995,
    minute: 959,
    time: "15:59",
    exitValue: 0,
    gross: 500,
    fees: 6.5,
    settlement: 0,
    slippage: 5,
    net: 488.5,
    floorSettled: false,
  },
});
const HELD = pos({
  positionId: "cal:2026-11-13",
  state: "held",
  entrySession: "2026-11-13",
  entryTime: "15:30",
  expiration: "2026-11-18",
  entryMid: -40,
  entryValue: -4000,
  quantity: 1,
  closesAt: "15:30",
  mark: { time: "15:50", value: 3900, spot: 5995 },
  changeToday: -150,
  unrealised: -100,
});

const DOC: AutomationsDay = {
  ok: true,
  error: null,
  absent: false,
  session: "2026-11-16",
  weekday: "Mon",
  isToday: true,
  sessionOver: true,
  halfDay: false,
  tradingDay: true,
  sessions: ["2026-11-13", "2026-11-16"],
  previous: "2026-11-13",
  next: null,
  paths: {
    SPX: {
      openMinute: 570,
      closeMinute: 960,
      points: [
        [570, 6000],
        [780, 6000],
        [945, 6010],
        [959, 5995],
      ],
      first: { minute: 570, time: "09:30", spot: 6000 },
      last: { minute: 959, time: "15:59", spot: 5995 },
      low: 5995,
      high: 6010,
      gap: null,
    },
  },
  cards: [
    card({ name: "spread", state: "settling", positions: [SETTLING], settling: 488.5 }),
    card({ name: "calendar", state: "held", due: false, decision: null, positions: [HELD], change: -150, unrealised: -100 }),
    card({
      name: "gold",
      symbol: "GLD",
      state: "passed",
      decision: {
        state: "passed",
        step: "gates",
        words: "Move today was -0.69%. It enters only when today's move is between 0 and 0.7%.",
        gate: {
          gate: "change_pct",
          label: "Move today",
          value: -0.69,
          read: "-0.69%",
          rule: "It enters only when today's move is between 0 and 0.7%.",
        },
        window: "12:20–12:24",
        checks: 5,
      },
    }),
  ],
  notDue: [{ name: "long-put", weekdays: "Wed, Thu", holding: false }],
  off: 12,
  retired: 3,
  counts: { due: 2, entered: 1, passed: 1, noData: 0, pending: 0, settling: 1, settled: 0, closed: 0, open: 1 },
  book: {
    realised: null,
    settling: 488.5,
    change: -150,
    unrealised: -100,
    realisedFloor: 0,
    realisedPriced: null,
    realisedModelled: {},
    settlingFloor: 0,
  },
  ahead: {
    session: "2026-11-17",
    weekday: "Tue",
    items: [
      { time: "morning", name: "spread", kind: "settles", words: "Settles at the posted close." },
      { time: "12:20", name: "gold", kind: "due", words: "Enters only when today's move is between 0 and 0.7%.", holds: 0, maxOpen: 2 },
    ],
  },
};

describe("Automations › today", () => {
  it("says what happened in a sentence from the module's counts", () => {
    expect(headline(DOC)).toBe(
      "One automation entered and one stayed out. One of the day's positions expired at the close and settles when the close posts, usually the next morning.",
    );
    const counts = { ...DOC.counts, due: 5, passed: 2, noData: 2, settling: 0 };
    expect(headline({ ...DOC, counts })).toBe("One automation entered, two stayed out and two had no data.");
  });

  it("says once when several underlyings were missing the same stretch", () => {
    const gap = { from: "09:30", to: "11:52", fromMinute: 570, toMinute: 712 };
    const spx = { ...DOC.paths["SPX"]!, gap };
    const lines = subline({ ...DOC, cards: [], paths: { SPX: spx, GLD: spx } });
    expect(lines).toEqual(["No GLD or SPX prices were recorded from 09:30 to 11:52, so the rules due then could not be checked."]);
  });

  it("shows a settling position's estimate, labelled, with the price it used", () => {
    const out = html(<DayView doc={DOC} />);
    expect(out).toContain("expired · settling");
    expect(out).toContain("Worth at SPX 5995.00");
    expect(out).toContain('<span>Estimated net</span><span class="mono pnl-pos">+$488.50</span>');
    expect(out).toContain("at SPX 5995.00, 15:59");
  });

  it("shows the settled figures, and no estimate, once the ledger holds the settlement", () => {
    const settled = pos({
      state: "settled",
      settling: null,
      exit: {
        reason: "settlement",
        session: "2026-11-16",
        time: null,
        settlePrice: 5996,
        exitValue: 0,
        gross: 500,
        fees: 6.5,
        settlement: 0,
        slippage: 5,
        net: 488.5,
        floorSettled: false,
        modelled: [],
      },
    });
    const doc = {
      ...DOC,
      cards: [card({ name: "spread", state: "settled", positions: [settled], realised: 488.5 })],
      book: { ...DOC.book, realised: 488.5, settling: null },
    };
    const out = html(<DayView doc={doc} />);
    expect(out).toContain("Settled at 5996.00");
    expect(out).toContain('<span>Net</span><span class="mono pnl-pos">+$488.50</span>');
    expect(out).not.toContain("Estimated net");
  });

  it("marks a close and an estimate at a floor, counts them, and gives the realized net without them (#1686)", () => {
    const exit = (net: number, floorSettled: boolean) =>
      pos({
        positionId: `p${String(net)}`,
        state: "settled",
        settling: null,
        exit: {
          reason: "settlement",
          session: "2026-11-16",
          time: null,
          settlePrice: 5996,
          exitValue: 0,
          gross: net,
          fees: 0,
          settlement: 0,
          slippage: 0,
          net,
          floorSettled,
          modelled: floorSettled ? ["floor_settled"] : [],
        },
      });
    const floored = { ...SETTLING, positionId: "est", settling: { ...SETTLING.settling!, floorSettled: true } };
    const doc: AutomationsDay = {
      ...DOC,
      cards: [
        card({
          name: "far",
          state: "settled",
          positions: [exit(-900, true)],
          realised: -900,
          realisedFloor: 1,
          realisedPriced: null,
          realisedModelled: { floor_settled: 1 },
        }),
        card({ name: "near", state: "settled", positions: [exit(300, false)], realised: 300, realisedFloor: 0, realisedPriced: 300 }),
        card({ name: "est", state: "settling", positions: [floored], settling: 488.5, settlingFloor: 1 }),
      ],
      book: {
        ...DOC.book,
        realised: -600,
        settling: 488.5,
        realisedFloor: 1,
        realisedPriced: 300,
        realisedModelled: { floor_settled: 1 },
        settlingFloor: 1,
      },
      counts: { ...DOC.counts, settled: 2, settling: 1 },
    };
    const out = html(<DayView doc={doc} />);
    // A chip on each position at a floor, and on its automation's name in the net table: four in all.
    expect(out.match(/class="chip chip-warn modelled-chip"/g)?.length).toBe(4);
    expect(out).toContain("closed and settled today; 1 settled at a floor, P&amp;L without it $300.00");
    expect(out).toContain("15:59; counts 1 trade settled at a floor");
    expect(out).toContain("⚑ 1 close today settled at a floor");
    expect(out).toContain("P&amp;L without it is $300.00.");
    expect(out).toContain("1 settling estimate settles a far leg at its floor");
  });

  it("chips a close on a stand-in quote beyond the band with its kinds, counts each, and gives no figure without them (#1936)", () => {
    const closed = pos({
      positionId: "band",
      state: "closed",
      settling: null,
      exit: {
        reason: "stop",
        session: "2026-11-16",
        time: "14:10",
        settlePrice: null,
        exitValue: -60,
        gross: 40,
        fees: 0,
        settlement: 0,
        slippage: 0,
        net: 40,
        floorSettled: false,
        modelled: ["estimated", "bounded"],
      },
    });
    const kinds = { estimated: 1, bounded: 1 };
    const doc: AutomationsDay = {
      ...DOC,
      cards: [card({ name: "band", state: "closed", positions: [closed], realised: 40, realisedPriced: 40, realisedModelled: kinds })],
      book: { ...DOC.book, realised: 40, settling: null, realisedPriced: 40, realisedModelled: kinds },
      counts: { ...DOC.counts, closed: 1, settling: 0 },
    };
    const out = html(<DayView doc={doc} />);
    // On the position and on its automation's name in the net table.
    expect(out.match(/<span class="modelled-chip-word"> stand-in · bounded<\/span>/g)?.length).toBe(2);
    expect(out).toContain("⚑ 1 close today closed on a stand-in quote: its net is priced");
    expect(out).toContain("1 close today closed beyond the stored band: its net is at the costly end");
    expect(out).not.toContain("without");
    expect(out).not.toContain("settling estimate settles");
  });

  it("marks nothing on a day with no floor trade", () => {
    const out = html(<DayView doc={DOC} />);
    expect(out).not.toContain("modelled");
    expect(out).not.toContain("⚑");
  });

  it("says when the last mark is older than the last price the estimate uses", () => {
    expect(subline(DOC).join(" ")).toContain("spread's last mark was at 15:45 with SPX at 6010.00; SPX was 5995.00 at 15:59");
  });

  it("words a gate that said no, never as the engine's check", () => {
    const out = html(<DayView doc={DOC} />);
    expect(out).toContain("Move today was −0.69%. It enters only when today&#x27;s move is between 0 and 0.7%.");
    expect(out).not.toContain("gate:");
    expect(out).toContain("Checked 5 times in its window, 12:20–12:24.");
  });

  it("gives the book's row from the module's totals, beside each automation's", () => {
    const out = html(<DayView doc={DOC} />);
    expect(out).toContain(">book<");
    expect(out).toContain("−$150.00");
    expect(out).toContain("−$100.00");
  });

  it("lists who was not due and how many are off in one line, with Groups beside it", () => {
    const out = html(<DayView doc={DOC} />);
    expect(out).toContain("Not due on Mondays: long-put (Wed, Thu).");
    expect(out).toContain("12 automations are switched off and 3 retired.");
    expect(out).toContain('href="/automations/groups"');
  });

  it("steps to the previous session and not past the last", () => {
    const out = html(<DayView doc={DOC} />);
    expect(out).toContain('href="/automations?date=2026-11-13"');
    expect(out).toContain('class="ad-step ad-step-off"');
  });

  it("steps from the latest session the ledger holds back to today", () => {
    const out = html(<DayView doc={{ ...DOC, isToday: false }} />, "/automations?date=2026-11-16");
    expect(out).toContain('aria-label="today" href="/automations"');
  });

  it("says why when the day could not be read, never an empty day", () => {
    const out = html(<DayView doc={{ ...DOC, ok: false, error: "the day read is unavailable" }} />);
    expect(out).toContain("the day read is unavailable");
    expect(out).not.toContain("net by automation");
  });

  it("words a structure's legs and expiry, and money with a true minus", () => {
    expect(legWords(SETTLING)).toBe("2 × sold 5990 put · bought 5980 put, expiring 2026-11-16");
    expect(money(-5)).toBe("−$5.00");
    expect(money(0)).toBe("$0.00");
    expect(money(null)).toBe("—");
  });
});

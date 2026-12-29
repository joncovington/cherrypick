import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { LadderArmSummary, LadderOpenLot, LadderPayload, LadderStatus, LadderSummary } from "@console/shared";

vi.mock("../src/lib/prefs", () => ({
  useBoolPref: () => false,
  usePrefsSync: () => undefined,
  usePrefsVersion: () => 0,
  writePref: async () => undefined,
  getPref: () => undefined,
}));

const { LadderArms, LadderHelp } = await import("../src/pages/Ladder/LadderPages");
const { LADDER_SLIDES } = await import("../src/lightbox/navGroups");
const { isModuleVisible } = await import("../src/lib/visibility");

const html = (el: React.ReactElement) =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");

const lot = (over: Partial<LadderOpenLot> = {}): LadderOpenLot => ({
  positionId: "once:TQQQ:2026-11-19:1",
  arm: "once",
  symbol: "TQQQ",
  quantity: 20,
  buyPrice: 46.5,
  buySession: "2026-11-19",
  buyTime: "2026-11-19T16:01:31-05:00",
  entryValue: -930,
  targetPrice: 48.36,
  targetStage: "gain",
  lastBid: 46.1,
  lastMarkTime: "2026-11-19T19:59:46-05:00",
  markSource: "session",
  valueAtBid: 922,
  unrealisedAtBid: -8,
  daysHeld: 1,
  hospital: false,
  ...over,
});

const payload = (over: Partial<LadderPayload> = {}): LadderPayload => ({
  arms: [
    { arm: "chain", summary: "chain summary text", entry: "chain", target: "fixed", enabled: true },
    { arm: "session-decay", summary: "fifth arm text", entry: "session", target: "decay", enabled: true },
  ],
  session: "2026-11-20",
  dbPresent: true,
  today: "2026-11-20",
  openLots: [
    lot(),
    lot({
      positionId: "decay:SOXL:2026-10-20:1",
      arm: "decay",
      symbol: "SOXL",
      buySession: "2026-10-20",
      daysHeld: 31,
      hospital: true,
      targetStage: "breakeven",
      lastBid: null,
      valueAtBid: null,
      unrealisedAtBid: null,
    }),
  ],
  measurementBreaks: [],
  lastIteration: { ranAt: 1, phase: "session", status: "ok", ageSeconds: 42 },
  ...over,
});

const status = (over: Partial<LadderStatus> = {}): LadderStatus => ({
  ok: true,
  error: null,
  date: "2026-11-20",
  hours: "08:15-20:00 ET",
  inHours: true,
  arms: { chain: { entry: "chain", target: "fixed" }, session: { entry: "session", target: "fixed" } },
  funds: { TQQQ: { bid: 47.41, ask: 47.42, refClose: 49.01, nextBuy: { chain: 45.34, session: null } } },
  ...over,
});

const arm = (over: Partial<LadderArmSummary> = {}): LadderArmSummary => ({
  lots: 8,
  closed: 6,
  open: 2,
  netPnl: 262.99,
  grossPnl: 263.38,
  fees: 0.39,
  unrealisedAtBid: -62.05,
  unmarked: 0,
  soldWithin18d: 6,
  inHospital: 0,
  medianHoldDays: 1,
  longestClosedHoldDays: 3,
  oldestOpenDays: 0,
  symbols: ["SOXL", "TQQQ"],
  ...over,
});

describe("ladder's arms tab", () => {
  const summary = (): LadderSummary => ({
    ok: true,
    error: null,
    arms: { chain: arm(), session: arm({ netPnl: -10, unrealisedAtBid: 4, inHospital: 2 }) },
    openLots: {},
  });

  it("shows realised and unrealised and the two together, in the module's order", () => {
    const out = html(<LadderArms summary={summary()} status={status()} />);
    expect(out.indexOf("chain")).toBeLessThan(out.indexOf("session"));
    expect(out).toContain("$262.99");
    expect(out).toContain("-$62.05");
    expect(out).toContain("$200.94"); // 262.99 - 62.05
    expect(out).toContain("-$6.00"); // -10 + 4
  });

  it("reads n/r for an arm holding a lot with no price, and draws no total", () => {
    const s = summary();
    s.arms = { chain: arm({ unrealisedAtBid: null, unmarked: 1 }) };
    const out = html(<LadderArms summary={s} status={status()} />);
    expect(out.match(/>n\/r</g)).toHaveLength(2);
    expect(out).toContain("1 of 2 open lots have no recorded bid");
    expect(out).toContain("$262.99");
  });

  it("describes every declared arm from the config, a fifth included, with no code change", () => {
    const out = html(<LadderArms summary={summary()} status={status()} decl={payload().arms} />);
    expect(out).toContain("fifth arm text");
    expect(out).toContain("session-decay");
    expect(out).toContain("chain summary text");
  });

  it("says the module's summary could not be read", () => {
    expect(
      html(<LadderArms summary={{ ok: false, error: "ladder read unavailable — boom", arms: {}, openLots: {} }} status={undefined} />),
    ).toContain("ladder read unavailable — boom");
  });
});

describe("ladder's help", () => {
  it("says plainly that the rule is not a tested edge and names the four arms and the verdicts", () => {
    const out = html(<LadderHelp status={status()} />);
    expect(out).toContain("not a tested edge");
    for (const arm of ["session", "chain", "once", "decay"]) expect(out).toContain(arm);
    expect(out).toContain("Item 26");
    expect(out).toContain("Item 27");
    expect(out).toContain("Item 95");
    expect(out).toContain("Holm");
    expect(out).toContain("Item 96");
    expect(out).toContain("no gain on TQQQ");
    expect(out).toContain("Item 135, on SOXL alone: failed every arm");
    // A later test re-ran the falling target too, so item 27's pass never stands as the last word.
    expect(out).toContain("Item 129, at real stock quotes: failed every arm");
    expect(out.indexOf("Item 129")).toBeGreaterThan(out.indexOf("Item 27"));
    expect(out).toContain("$0.0008 per share");
  });

  it("writes rates with per, never a", () => {
    const out = html(<LadderHelp status={status()} />);
    expect(out).not.toMatch(/\b(a|one lot a) (session|day|minute|share)\b/);
  });
});

describe("ladder's place in the console", () => {
  it("has a tab for each page the spec names", () => {
    expect(LADDER_SLIDES.map((s) => s.id)).toEqual([
      "summary",
      "positions",
      "history",
      "arms",
      "decisions",
      "performance",
      "costs",
      "changes",
      "guide",
    ]);
  });

  it("is hidden when the suite says its module is off, shown when unknown", () => {
    const off = {
      ok: true,
      capabilities: {},
      modules: { ladder: { configured: false, enabled: false, missing: [] } },
      services: {},
      features: {},
    } as never;
    expect(isModuleVisible("ladder", off)).toBe(false);
    expect(isModuleVisible("ladder", undefined)).toBe(true);
  });
});

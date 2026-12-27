import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import fs from "node:fs";
import path from "node:path";
import type { AttributionStep, AttributionTrade, AttributionTradeResult } from "@console/shared";
import { TradeAttributionView } from "../src/components/attribution/TradeAttribution";
import { Ladder } from "../src/components/attribution/Ladder";
import {
  asCost,
  coverageWords,
  cumulative,
  exitChip,
  fmtCashGrouped,
  ladderAddsUp,
  perTrade,
  quarterRows,
  rowAddsUp,
} from "../src/lib/attribution";

/**
 * Greek attribution on the console. What these pin: every row adds up to the cent (a quarter hour is the
 * sum of its steps and the last row is the trade; the ladder's identities hold), an unrecorded settlement
 * reads n/r, a trade over the bound says that spot and quote disagree, thin coverage is said in words and numbers,
 * and the page has no path to an order or to the nightly job that writes the store.
 */

const html = (node: React.ReactElement) => renderToString(<MemoryRouter>{node}</MemoryRouter>).replace(/<!--\s*-->/g, "");

const money = {
  theta: 96.94,
  vega: -12.62,
  delta: -170.49,
  gamma: -98.94,
  vannaCharm: 2.73,
  residual: -0.12,
  marked: -182.5,
  unmarked: -15.0,
  gross: -197.5,
  fees: 8.33,
  settlement: 0.0,
  net: -205.83,
  thetaVega: 84.32,
  crossingThetaVega: 0,
  slippageInGross: 5.0,
}; // fmt: skip

const step = (
  t0: string,
  t1: string,
  v: [number, number, number, number, number, number],
  extra: Partial<AttributionStep> = {},
): AttributionStep => ({
  t0,
  t1,
  theta: v[0],
  vega: v[1],
  delta: v[2],
  gamma: v[3],
  vannaCharm: v[4],
  residual: v[5],
  net: Math.round((v[0] + v[1] + v[2] + v[3] + v[4] + v[5]) * 100) / 100,
  thetaVega: Math.round((v[0] + v[1]) * 100) / 100,
  crossesClose: false,
  unpricedLegs: 0,
  atIntrinsicLegs: 0,
  ...extra,
}); // fmt: skip

// 14:21 to 14:40, steps in two quarter hours; the figures are chosen so their cents do not sum in floats
const STEPS = [
  step("2026-11-24T14:21:00-05:00", "2026-11-24T14:24:00-05:00", [0.1, 0.2, -0.3, 0.07, 0.01, 0.0]),
  step("2026-11-24T14:24:00-05:00", "2026-11-24T14:29:00-05:00", [0.1, -0.2, 0.3, -0.07, 0.01, 0.01]),
  step("2026-11-24T14:29:00-05:00", "2026-11-24T14:31:00-05:00", [0.02, 0.01, -0.1, 0.1, 0.03, -0.02]),
  step("2026-11-24T14:31:00-05:00", "2026-11-24T14:39:00-05:00", [0.3, 0.3, 0.3, -0.31, 0.1, 0.03]),
];

const tradeMoney = (steps: AttributionStep[]) => {
  const sum = (k: "theta" | "vega" | "delta" | "gamma" | "vannaCharm" | "residual" | "net") =>
    Math.round(steps.reduce((a, s) => a + Math.round(s[k] * 100), 0)) / 100;
  const m = {
    ...money,
    theta: sum("theta"),
    vega: sum("vega"),
    delta: sum("delta"),
    gamma: sum("gamma"),
    vannaCharm: sum("vannaCharm"),
    residual: sum("residual"),
    marked: sum("net"),
  };
  return { ...m, thetaVega: Math.round((m.theta + m.vega) * 100) / 100, unmarked: -15, gross: m.marked - 15, net: m.marked - 15 - 8.33 };
};

const TRADE: AttributionTrade = {
  ...tradeMoney(STEPS),
  positionId: "T1",
  arm: "control",
  session: "2026-11-24",
  symbol: "SPX",
  clock: { clock: "trading", overnightFraction: 0.25, nonTradingDayFraction: 0.1 },
  samples: 5,
  entryTime: "2026-11-24T14:20:30-05:00",
  exitTime: "2026-11-24T14:40:00-05:00",
  firstMark: "2026-11-24T14:21:00-05:00",
  lastMark: "2026-11-24T14:39:00-05:00",
  coverage: 0.9,
  overBound: false,
  overBoundCause: null,
  unpricedLegSteps: 0,
  coverageFloor: 0.9,
  reasons: { at_intrinsic: "a leg's mid was at or under its intrinsic value, where no vol prices it" },
  exits: [{ side: "put", time: "2026-11-24T14:29:00-05:00", reason: "per_side_stop" }],
  steps: STEPS,
}; // fmt: skip

const tradeResult = (over: Partial<AttributionTrade> = {}): AttributionTradeResult => ({
  ok: true,
  read: true,
  attributed: true,
  reason: null,
  error: null,
  trade: { ...TRADE, ...over },
}); // fmt: skip

describe("the figures add up", () => {
  it("sums steps into quarter hours in whole cents, and the last row is the trade", () => {
    const { rows, total } = quarterRows(STEPS);
    expect(rows.map((r) => [r.from, r.steps])).toEqual([
      ["14:15", 2],
      ["14:30", 2],
    ]);
    expect(rows.every(rowAddsUp)).toBe(true);
    expect(rowAddsUp(total)).toBe(true);
    expect(total.steps).toBe(4);
    for (const k of ["theta", "vega", "delta", "gamma", "vannaCharm", "residual"] as const) {
      expect(total[k]).toBe(TRADE[k]);
      expect(Math.round(rows.reduce((a, r) => a + r[k] * 100, 0))).toBe(Math.round(TRADE[k] * 100));
    }
    expect(total.net).toBe(TRADE.marked);
  });

  it("keeps the ladder's identities to the cent, and says when they do not hold", () => {
    expect(ladderAddsUp(TRADE)).toEqual({ marked: true, gross: true, net: true });
    expect(ladderAddsUp({ ...TRADE, residual: TRADE.residual + 0.01 }).marked).toBe(false);
    expect(ladderAddsUp({ ...TRADE, unmarked: TRADE.unmarked + 0.01 }).gross).toBe(false);
    expect(ladderAddsUp({ ...TRADE, net: (TRADE.net ?? 0) + 0.01 }).net).toBe(false);
    // an unrecorded settlement is not subtracted: the fee total holds it
    expect(ladderAddsUp({ ...TRADE, settlement: null }).net).toBe(true);
    expect(ladderAddsUp({ ...TRADE, fees: null, net: null }).net).toBeNull();
  });

  it("flags a trade whose steps do not sum to its marked path", () => {
    const out = html(<TradeAttributionView mode="paper" result={tradeResult({ marked: TRADE.marked + 1 })} />);
    expect(out).toContain("does not reconcile");
    expect(html(<TradeAttributionView mode="paper" result={tradeResult()} />)).not.toContain("does not reconcile");
  });

  it("builds the running totals from cents and leaves the first point at zero", () => {
    const c = cumulative(STEPS)!;
    expect(c.at[0]).toBe(0);
    expect(c.series.theta[0]).toBe(0);
    expect(c.series.theta[c.series.theta.length - 1]).toBe(TRADE.theta);
    expect(cumulative([])).toBeNull();
  });
});

describe("money in the suite's layout", () => {
  it("signs cash flow, groups thousands and reads null as n/r, never $0.00", () => {
    expect(fmtCashGrouped(188026.41)).toBe("+$188,026.41");
    expect(fmtCashGrouped(-37202.83)).toBe("-$37,202.83");
    expect(fmtCashGrouped(0)).toBe("$0.00");
    expect(fmtCashGrouped(null)).toBe("n/r");
    expect(asCost(8.33)).toBe(-8.33);
    expect(asCost(null)).toBeNull();
    expect(perTrade(100, 0)).toBeNull();
    expect(perTrade(-37202.83, 1218)).toBe(-30.54);
  });

  it("shows fees and settlement as costs, slippage as a measure inside gross, and an unrecorded settlement as n/r", () => {
    const one = html(<Ladder money={TRADE} />);
    expect(one).toContain("-$8.33"); // fees as signed cash
    expect(one).toContain("already inside gross");
    expect(one).toContain("model error plus rounding");
    const unrecorded = html(<Ladder money={{ ...TRADE, settlement: null }} />);
    expect(unrecorded).toContain("n/r");
    expect(unrecorded).toContain("not recorded");
    const arm = html(<Ladder money={{ ...TRADE, settlement: 12 }} trades={10} settlementNotRecorded={4} />);
    expect(arm).toContain("recorded on 6 of 10 trades; the rest is inside fees");
    expect(arm).toContain("per trade");
  });
});

describe("a trade's card", () => {
  it("shows the split, the stop, the coverage and what the clock does", () => {
    const out = html(<TradeAttributionView mode="paper" result={tradeResult()} />);
    for (const s of [
      "where this trade",
      "theta + vega",
      "marked path",
      "off the path",
      "net, after fees",
      "put side stopped 14:29",
      "trading minutes",
      "steps across a close",
      "none",
      "all 4 steps",
    ]) {
      expect(out).toContain(s);
    }
    expect(out).toContain("one figure: the part the clock does not move");
    expect(exitChip({ side: "call", time: "2026-11-24T15:30:00-05:00", reason: "force_close_fomc" })).toBe("call side closed early 15:30");
    expect(exitChip({ side: "call", time: "2026-11-24T16:00:00-05:00", reason: "expired_settlement" })).toBeNull();
  });

  it("names the step and says spot and quote disagree where the residual is over the bound", () => {
    const out = html(
      <TradeAttributionView
        mode="paper"
        result={tradeResult({
          overBound: true,
          overBoundCause: { t0: "2026-11-24T14:31:00-05:00", t1: "2026-11-24T14:39:00-05:00", residual: 87.39, reason: "at_intrinsic" },
        })}
      />,
    );
    expect(out).toContain("Residual over the bound");
    expect(out).toContain("14:31:00 to 14:39:00");
    expect(out).toContain("spot and quote disagree");
    expect(out).not.toMatch(/bad quote/i);
    expect(out).toContain("residual over the bound"); // the chip
  });

  it("leads with how little of the trade the quotes cover, in words and in the ledger's own gross", () => {
    const out = html(
      <TradeAttributionView
        mode="paper"
        result={tradeResult({
          coverage: 0.03,
          firstMark: "2026-11-24T14:21:00-05:00",
          lastMark: "2026-11-24T14:25:00-05:00",
          entryTime: "2026-11-24T09:46:00-05:00",
          exitTime: "2026-11-24T16:00:00-05:00",
        })}
      />,
    );
    expect(out).toContain("cover 3% of the time this trade was held");
    expect(html(<TradeAttributionView mode="paper" result={tradeResult({ coverage: 0.002 })} />)).toContain("cover &lt;1% of the time");
    expect(out).toContain("4 minutes of 6 hours 14 minutes");
    expect(out).toContain(`The ledger&#x27;s gross is ${fmtCashGrouped(TRADE.gross)}`);
    expect(
      coverageWords({
        entryTime: "2026-11-24T09:46:00-05:00",
        exitTime: "2026-11-24T16:00:00-05:00",
        firstMark: "2026-11-24T09:46:25-05:00",
        lastMark: "2026-11-24T09:55:23-05:00",
      }),
    ).toBe("9 minutes of 6 hours 14 minutes");
  });

  it("counts leg steps with no price and never drops them", () => {
    expect(html(<TradeAttributionView mode="paper" result={tradeResult({ unpricedLegSteps: 6 })} />)).toContain("6 leg steps not priced");
  });

  it("reads a live trade as any other, and says when no arm was recorded for it", () => {
    const live = html(<TradeAttributionView mode="live" result={tradeResult({ arm: "live" })} />);
    expect(live).toContain("theta");
    expect(live).toContain("arm <b>not recorded</b>");
    expect(live).not.toContain("arm <b>live</b>");
    expect(html(<TradeAttributionView mode="live" result={tradeResult({ arm: "dc-35" })} />)).toContain("arm <b>dc-35</b>");
    // On paper no close is read under the account tag, so an arm called `live` is an arm.
    expect(html(<TradeAttributionView mode="paper" result={tradeResult({ arm: "live" })} />)).toContain("arm <b>live</b>");
  });

  it("says why a trade cannot be read, and what a module that is not read says", () => {
    const refused: AttributionTradeResult = {
      ok: true,
      read: true,
      attributed: false,
      reason: "no quote history",
      error: null,
      trade: null,
    };
    expect(html(<TradeAttributionView mode="paper" result={refused} />)).toContain("no quote history");
    const other: AttributionTradeResult = {
      ok: true,
      read: false,
      attributed: false,
      reason: "not read for this module",
      error: null,
      trade: null,
    };
    expect(html(<TradeAttributionView mode="paper" result={other} />)).toContain("not read for this module");
    expect(
      html(
        <TradeAttributionView
          mode="paper"
          result={{ ok: false, read: false, attributed: false, reason: null, error: "timed out", trade: null }}
        />,
      ),
    ).toContain("timed out");
  });
});

describe("the page holds no path to an order", () => {
  const SRC = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1")), "..", "src");
  const files = [
    "pages/Meic/MeicArmPage.tsx",
    "lib/meicArmPage.ts",
    "components/attribution/TradeAttribution.tsx",
    "components/attribution/Ladder.tsx",
    "components/attribution/TradeChart.tsx",
    "lib/attribution.ts",
  ];

  it("only reads: no order, arm or write call, and no way to ask for the job that fills the store", () => {
    for (const file of files) {
      const text = fs.readFileSync(path.join(SRC, file), "utf-8");
      for (const word of [
        "createOrder",
        "replaceOrder",
        "cancelOrder",
        "postJson",
        'method: "POST"',
        "useMutation",
        "/api/config",
        "/api/live",
        "price --",
        "--confirm",
      ]) {
        expect(text.includes(word), `${file} names ${word}`).toBe(false);
      }
    }
    const api = fs.readFileSync(path.join(SRC, "lib/api.ts"), "utf-8");
    for (const name of ["useArmAttribution", "useTradeAttribution"]) {
      const at = api.indexOf(`export function ${name}`);
      const end = api.indexOf("\nexport ", at + 10);
      const fn = api.slice(at, end);
      expect(fn).toContain("getJson");
      expect(fn).not.toMatch(/POST|PUT|DELETE|PATCH|useMutation/);
    }
  });
});

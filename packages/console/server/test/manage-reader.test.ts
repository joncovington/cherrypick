import { describe, it, expect, beforeEach } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { ConsoleConfig } from "../src/config.js";
import { pmccNet, readManage } from "../src/readers/manage.js";

/**
 * The position evaluation reader passes packages/manage's verdicts through and derives nothing. The
 * guards: the latest session is the default, the package's snake_case fields land where the page
 * reads them, an absent number stays null (never zero), and a missing store is an empty payload
 * rather than a thrown route.
 */

let tmp: string;
let config: ConsoleConfig;

function evalDoc(session: string): Record<string, unknown> {
  return {
    eval_version: 1,
    session,
    snapshot_generated_at: `${session}T10:00:02-0400`,
    ok: true,
    ruleset: "manage-2026-10",
    rules: { ruleset: "manage-2026-10" },
    rule_warnings: [],
    accounts: [
      {
        account: "****1234",
        net_liq: 20000,
        risk_budget: 400,
        pnl_gross: -120,
        counts: { CLOSE: 1, HOLD: 1 },
        trades: [
          {
            trade_id: "KO",
            trade_id_provisional: false,
            merged_ids: ["KO-260101-2"],
            underlying: "KO",
            kind: "debit",
            cost: 253,
            value: 106,
            pnl_gross: -147,
            capture: -0.58,
            nearest_short_dte: 38,
            recommendation: { action: "CLOSE", confidence: 65, rule: "debit.stop", reason: "down 58%", agreeing: [], conflicts: [] },
            fired: [{ rule: "debit.stop", action: "CLOSE", confidence: 65, reason: "down 58%", legs: null }],
            legs: [{ label: "+1 2026-11-20 87.5P", quantity: 1, mid: 1.22, open_price: 3.06, capture: -0.6, delta: -0.3, iv: 0.21 }],
            order: {
              legs: [{ side: "STC", quantity: 1, leg: "+1 2026-11-20 87.5P", mid: 1.22 }],
              net: 106,
              net_price: 1.06,
              net_side: "cr",
            },
            opening: { net: -253, net_price: 2.53, net_side: "db" },
            basis: "order_chain",
            fees: -2.25,
            pnl_net: -149.25,
            chain: {
              cash: -253,
              fees: -2.25,
              rolls: 0,
              orders: [
                {
                  date: "2026-10-07",
                  role: "open",
                  net: -253,
                  net_price: 2.53,
                  net_side: "db",
                  fees: -2.25,
                  legs: ["BTO 1 2026-11-20 87.5P @ 3.06", "STO 1 2026-11-20 80P @ 0.53"],
                },
              ],
            },
            explanation: "You paid $253 for this, and it is worth $106 now, a loss of $147 (58%).",
            exit_levels: { stop: { close_value: 126.5, net_price: 1.265, net_side: "cr" }, time_exit: { date: "2026-10-30" } },
            earnings: { date: "2026-10-27", days: 14, time_of_day: "BTO", before_nearest_short_expiry: true },
            profile: null,
          },
          {
            trade_id: "IWM",
            underlying: "IWM",
            kind: "debit",
            pnl_gross: 27,
            recommendation: { action: "HOLD", confidence: 70, rule: "hold", reason: "no rule fired" },
            fired: [],
            legs: [],
          },
        ],
      },
    ],
  };
}

beforeEach(() => {
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), "manage-reader-"));
  fs.mkdirSync(path.join(tmp, "manage"));
  config = { paths: { manageDir: path.join(tmp, "manage") } } as unknown as ConsoleConfig;
});

describe("readManage", () => {
  it("is an empty payload when nothing has been evaluated", () => {
    config = { paths: { manageDir: path.join(tmp, "absent") } } as unknown as ConsoleConfig;
    const out = readManage(config);
    expect(out.session).toBeNull();
    expect(out.accounts).toEqual([]);
  });

  it("passes the premium pace through in the page's names, and null before it existed", () => {
    const doc = evalDoc("2026-10-30");
    const [account] = doc["accounts"] as Array<Record<string, unknown>>;
    account!["premium"] = {
      target: { pct_nlv: 0.002, dollars: 40, theta: 38, ratio: 0.95 },
      error: null,
      history_from: "2025-09-25",
      months: [{ month: "2026-10", collected: 600, orders: 3, kept: -80.25, closed: 6 }],
      week: { from: "2026-10-26", collected: 150, orders: 1, kept: null, closed: 0 },
      unmatched: { legs: 1, net: -12 },
      zero_dte: { legs: 3, net: -45.5, underlyings: ["SPX"] },
    };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-30.json"), JSON.stringify(doc));
    expect(readManage(config).accounts[0]!.premium).toEqual({
      target: { pctNlv: 0.002, dollars: 40, theta: 38, ratio: 0.95 },
      error: null,
      historyFrom: "2025-09-25",
      months: [{ month: "2026-10", collected: 600, orders: 3, kept: -80.25, closed: 6 }],
      week: { from: "2026-10-26", collected: 150, orders: 1, kept: null, closed: 0 },
      unmatched: { legs: 1, net: -12 },
      zeroDte: { legs: 3, net: -45.5, underlyings: ["SPX"] },
    });
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-30.json"), JSON.stringify(evalDoc("2026-10-30")));
    expect(readManage(config).accounts[0]!.premium).toBeNull();
  });

  it("passes a trade's stable-ID flags through, and settles them when an evaluation predates them", () => {
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-30.json"), JSON.stringify(evalDoc("2026-10-30")));
    const [ko, other] = readManage(config).accounts[0]!.trades;
    expect(ko).toMatchObject({ tradeId: "KO", tradeIdProvisional: false, mergedIds: ["KO-260101-2"] });
    expect(other).toMatchObject({ tradeIdProvisional: false, mergedIds: [] });
  });

  it("passes a trade's intent question through, a verdict under each option, and null where it has none", () => {
    const doc = evalDoc("2026-10-30") as { accounts: Array<{ trades: Array<Record<string, unknown>> }> };
    doc.accounts[0]!.trades[0]!["intent_ask"] = {
      kind: "wheel",
      asked: true,
      current: null,
      options: ["wheel", "no_wheel"],
      verdicts: {
        wheel: { action: "HOLD", rule: null, reason: null },
        no_wheel: { action: "ROLL", rule: "roll.naked_put", reason: "tested" },
      },
      suggested: "wheel",
      evidence: ["2 completed wheel cycles on KO"],
      note: null,
      key: "trades.KO-260101-1.intent",
      scope: "trade",
    };
    doc.accounts[0]!.trades[1]!["intent_ask"] = { kind: "other", scope: "trade" }; // not a question manage asks
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-30.json"), JSON.stringify(doc));
    const [ko, other] = readManage(config).accounts[0]!.trades;
    expect(ko!.intentAsk).toEqual({
      kind: "wheel",
      asked: true,
      current: null,
      options: ["wheel", "no_wheel"],
      verdicts: {
        wheel: { action: "HOLD", rule: null, reason: null },
        no_wheel: { action: "ROLL", rule: "roll.naked_put", reason: "tested" },
      },
      suggested: "wheel",
      evidence: ["2 completed wheel cycles on KO"],
      note: null,
      key: "trades.KO-260101-1.intent",
      scope: "trade",
    });
    expect(other!.intentAsk).toBeNull();
  });

  it("passes the ledger through in the page's names, and null before it existed", () => {
    const doc = evalDoc("2026-11-04");
    const [account] = doc["accounts"] as Array<Record<string, unknown>>;
    const b = { puts: 149, calls: 58, shares: 199.5, dividends: 26, fees: -3.5, net: 432.5, legs: 3 };
    account!["ledger"] = {
      error: null,
      history_from: "2026-05-13",
      rows: 7,
      windows: { "1M": b, ALL: b },
      months: [{ month: "2026-10", puts: 0, calls: 58, shares: 199.5, dividends: 0, fees: -2.5, net: 257.5 }],
      names: [{ underlying: "AAA", windows: { ALL: b } }],
      lots: [
        {
          underlying: "AAA",
          symbol: "AAA   261120P00045000",
          right: "P",
          opened: "2026-08-03",
          closed: "2026-08-21",
          how: "assigned",
          net: 149,
          fees: -1,
        },
      ],
      open: [{ underlying: "BBB", symbol: "BBB   261218C00055000", right: "C", opened: "2026-10-22", quantity: -1, net: 79 }],
      excluded: { zero_dte: { legs: 1, net: 299, underlyings: ["SPX"] }, unmatched: { legs: 0, net: 0 } },
    };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-11-04.json"), JSON.stringify(doc));
    const l = readManage(config).accounts[0]!.ledger!;
    expect(l).toMatchObject({ error: null, historyFrom: "2026-05-13", rows: 7 });
    expect(l.windows["ALL"]).toEqual(b);
    expect(l.windows["6M"]).toBeUndefined();
    expect(l.months[0]).toEqual({ month: "2026-10", puts: 0, calls: 58, shares: 199.5, dividends: 0, fees: -2.5, net: 257.5 });
    expect(l.names).toEqual([{ underlying: "AAA", windows: { ALL: b } }]);
    expect(l.lots[0]).toMatchObject({ right: "P", how: "assigned", net: 149, fees: -1 });
    expect(l.open[0]).toMatchObject({ underlying: "BBB", quantity: -1, net: 79 });
    expect(l.excluded).toEqual({
      zeroDte: { legs: 1, net: 299, underlyings: ["SPX"] },
      unmatched: { legs: 0, net: 0 },
      outsideWheel: { legs: 0, net: 0, underlyings: [] },
    });
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-11-04.json"), JSON.stringify(evalDoc("2026-11-04")));
    expect(readManage(config).accounts[0]!.ledger).toBeNull();
  });

  it("passes the payoff through, a curve with a bad point not drawn, and null before it existed", () => {
    const doc = evalDoc("2026-11-04");
    const [account] = doc["accounts"] as Array<Record<string, unknown>>;
    account!["payoff"] = {
      names: [
        {
          underlying: "AAA",
          spot: 50.0,
          model: "american",
          div_yield: null,
          yield_source: "no dividend record: none assumed",
          why: null,
          rate: 0.04,
          cost: -120.0,
          pnl_now: 30.0,
          grid: [40.0, 50.0, 60.0],
          curves: [
            { label: "today", date: "2026-11-04", days: 0, expiry: false, pnl: [-700.0, null, 100.0] },
            { label: "at expiry 2026-12-18", date: "2026-12-18", days: 44, expiry: true, pnl: [-680.0, 120.0, 120.0] },
          ],
          breakevens: [46.8],
          legs: [{ leg: "-1 2026-12-18 48P", quantity: -1.0, mid: 0.9, iv: 0.29 }],
        },
        { underlying: "BBB", spot: null, model: "american", div_yield: null, yield_source: null, why: "no price for the underlying" },
      ],
    };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-11-04.json"), JSON.stringify(doc));
    const p = readManage(config).accounts[0]!.payoff!;
    const [aaa, bbb] = p.names;
    expect(aaa).toMatchObject({ underlying: "AAA", model: "american", pnlNow: 30, cost: -120, grid: [40, 50, 60], breakevens: [46.8] });
    expect(aaa!.curves[0]!.pnl).toBeNull(); // a null point: never drawn as zero
    expect(aaa!.curves[1]).toMatchObject({ expiry: true, pnl: [-680, 120, 120] });
    expect(aaa!.legs[0]).toEqual({ leg: "-1 2026-12-18 48P", quantity: -1, mid: 0.9, iv: 0.29 });
    expect(bbb).toMatchObject({ why: "no price for the underlying", grid: [], curves: [] });
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-11-04.json"), JSON.stringify(evalDoc("2026-11-04")));
    expect(readManage(config).accounts[0]!.payoff).toBeNull();
  });

  it("passes needs-a-look through, nulls kept, and null before it existed", () => {
    const doc = evalDoc("2026-11-04");
    const [account] = doc["accounts"] as Array<Record<string, unknown>>;
    const leg = {
      underlying: "AAA",
      symbol: "AAA   261218P00049000",
      leg: "2026-12-18 49P",
      right: "P",
      strike: 49.0,
      expiration: "2026-12-18",
      dte: 44,
      quantity: -1.0,
      spot: null,
      distance: null,
      mid: 0.9,
      extrinsic: null,
    };
    account!["attention"] = {
      near_pct: 0.03,
      expiring_days: 7,
      items: [{ ...leg, spot: 50.0, distance: 0.0204, extrinsic: 0.9, level: "near", why: "2.0% from the strike (alert at 3%)" }],
      expiring: [leg],
      names: ["AAA"],
    };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-11-04.json"), JSON.stringify(doc));
    const a = readManage(config).accounts[0]!.attention!;
    expect(a).toMatchObject({ nearPct: 0.03, expiringDays: 7 });
    expect(a.items[0]).toMatchObject({ underlying: "AAA", leg: "2026-12-18 49P", distance: 0.0204, level: "near", quantity: -1 });
    expect(a.expiring[0]).toMatchObject({ spot: null, distance: null, extrinsic: null, mid: 0.9 });
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-11-04.json"), JSON.stringify(evalDoc("2026-11-04")));
    expect(readManage(config).accounts[0]!.attention).toBeNull();
  });

  it("passes the trades still asked what they are for through, and none before it existed", () => {
    const doc = evalDoc("2026-11-25");
    const [account] = doc["accounts"] as Array<Record<string, unknown>>;
    account!["attention"] = {
      near_pct: 0.03,
      expiring_days: 7,
      items: [],
      expiring: [],
      intent: [
        {
          trade_id: "XYZ-261001-1",
          underlying: "XYZ",
          kind: "wheel",
          shape: "naked put",
          legs: ["-1 2026-11-20 50P"],
          scope: "trade",
          suggested: "wheel",
          evidence: ["2 completed wheel cycles on XYZ"],
          note: null,
        },
        {
          trade_id: null,
          underlying: "ABC",
          kind: "pmcc",
          shape: "diagonal",
          legs: [],
          scope: "contract",
          suggested: null,
          evidence: [],
          note: null,
        },
        { trade_id: "BAD-1", underlying: "BAD", kind: "other", scope: "trade" }, // not a question manage asks
        { trade_id: "BAD-2", underlying: "BAD", kind: "pmcc", scope: "name" }, // a pairing manage never writes
        { trade_id: "BAD-3", underlying: "BAD", kind: "wheel", scope: "contract" },
      ],
    };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-11-25.json"), JSON.stringify(doc));
    const got = readManage(config).accounts[0]!.attention!.intent!;
    expect(got).toHaveLength(2);
    expect(got[0]).toEqual({
      tradeId: "XYZ-261001-1",
      underlying: "XYZ",
      kind: "wheel",
      shape: "naked put",
      legs: ["-1 2026-11-20 50P"],
      scope: "trade",
      suggested: "wheel",
      evidence: ["2 completed wheel cycles on XYZ"],
      note: null,
    });
    expect(got[1]).toMatchObject({ tradeId: null, kind: "pmcc", scope: "contract", suggested: null });
    // An evaluation written before it carries none.
    delete (account!["attention"] as Record<string, unknown>)["intent"];
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-11-25.json"), JSON.stringify(doc));
    expect(readManage(config).accounts[0]!.attention!.intent).toEqual([]);
  });

  it("passes the cost-strike call through, and reads a status manage did not write as no quote", () => {
    const doc = evalDoc("2026-11-21");
    const [account] = doc["accounts"] as Array<Record<string, unknown>>;
    const row = {
      underlying: "AAA",
      shares: 100,
      contracts: 1,
      effective_cost: 49.06,
      spot: 49.0,
      min_bid_pct: 0.02,
      expiration: "2026-11-20",
      dte: 38,
      window: "standard",
      strike: 50.0,
      symbol: ".AAA261120C50",
      bid: 1.2,
      ask: 1.3,
      bid_pct: 0.0245,
      credit: 120.0,
      source: "stream cache",
      status: "pays",
      pays: true,
      why: "the call bids 1.20",
    };
    account!["attention"] = {
      near_pct: 0.03,
      expiring_days: 7,
      items: [],
      expiring: [],
      cost_call: {
        enabled: true,
        min_bid_pct: 0.02,
        taken_at: "2026-11-21T10:00:00-0500",
        rows: [row, { ...row, underlying: "BBB", status: "mystery", bid: null, bid_pct: null, credit: null }],
      },
    };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-11-21.json"), JSON.stringify(doc));
    const c = readManage(config).accounts[0]!.attention!.costCall!;
    expect(c).toMatchObject({ enabled: true, minBidPct: 0.02, takenAt: "2026-11-21T10:00:00-0500" });
    expect(c.rows[0]).toMatchObject({
      underlying: "AAA",
      effectiveCost: 49.06,
      strike: 50,
      bid: 1.2,
      bidPct: 0.0245,
      credit: 120,
      status: "pays",
    });
    expect(c.rows[1]).toMatchObject({ underlying: "BBB", status: "no quote", bid: null, credit: null });
    // An evaluation from before it carries none.
    account!["attention"] = { near_pct: 0.03, expiring_days: 7, items: [], expiring: [] };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-11-21.json"), JSON.stringify(doc));
    expect(readManage(config).accounts[0]!.attention!.costCall).toBeNull();
  });

  it("passes manage's pre-open flag through, and none on an evaluation without it", () => {
    const doc = { ...evalDoc("2026-10-21"), pre_open: { taken_at: "07:17", expiring_unpriced: ["SPCX"] } };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-21.json"), JSON.stringify(doc));
    expect(readManage(config).preOpen).toEqual({ takenAt: "07:17", expiringUnpriced: ["SPCX"] });
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-21.json"), JSON.stringify(evalDoc("2026-10-21")));
    expect(readManage(config).preOpen).toBeNull();
  });

  it("carries the watchdog's stale-snapshot WARN on the newest session only", () => {
    for (const s of ["2026-10-19", "2026-10-20"]) {
      fs.writeFileSync(path.join(tmp, "manage", `eval-${s}.json`), JSON.stringify(evalDoc(s)));
    }
    const wd = path.join(tmp, "watchdog.last.json");
    config = { paths: { manageDir: path.join(tmp, "manage"), watchdogLast: wd } } as unknown as ConsoleConfig;
    expect(readManage(config).snapshotStale).toBeNull(); // no watchdog run yet
    const message = "the 2026-10-20 snapshot is v11 and the installed code takes v14: views read empty";
    fs.writeFileSync(wd, JSON.stringify({ findings: [{ key: "manage.snapshot_version", status: "WARN", message }] }));
    expect(readManage(config).snapshotStale).toBe(message);
    expect(readManage(config, "2026-10-19").snapshotStale).toBeNull();
    fs.writeFileSync(wd, JSON.stringify({ findings: [{ key: "manage.snapshot_version", status: "OK", message: "current" }] }));
    expect(readManage(config).snapshotStale).toBeNull();
  });

  it("defaults to the latest session and passes the package's verdicts through", () => {
    for (const s of ["2026-10-13", "2026-10-14"]) {
      fs.writeFileSync(path.join(tmp, "manage", `eval-${s}.json`), JSON.stringify(evalDoc(s)));
    }
    const out = readManage(config);
    expect(out.session).toBe("2026-10-14");
    expect(out.sessions).toEqual(["2026-10-13", "2026-10-14"]);
    const [ko, iwm] = out.accounts[0]!.trades;
    expect(ko!.action).toBe("CLOSE");
    expect(ko!.confidence).toBe(65);
    expect(ko!.order?.netSide).toBe("cr");
    expect(ko!.opening).toEqual({ net: -253, netPrice: 2.53, netSide: "db" });
    expect(ko!.explanation).toContain("You paid $253");
    expect(ko!.basis).toBe("order_chain");
    expect(ko!.pnlNet).toBeCloseTo(-149.25);
    expect(ko!.chain?.orders[0]).toMatchObject({ role: "open", netPrice: 2.53, netSide: "db" });
    expect(ko!.chain?.orders[0]!.legs).toHaveLength(2);
    expect(iwm!.chain).toBeNull();
    expect(ko!.stop?.netPrice).toBeCloseTo(1.265);
    expect(ko!.timeExit).toBe("2026-10-30");
    expect(ko!.earnings?.beforeNearestShortExpiry).toBe(true);
    // Absent numbers stay null -- never a zero the page would print as $0.00.
    expect(iwm!.value).toBeNull();
    expect(iwm!.capture).toBeNull();
    expect(iwm!.order).toBeNull();
    expect(iwm!.opening).toBeNull();
    expect(iwm!.explanation).toBeNull();
    expect(out.accounts[0]!.counts).toEqual({ CLOSE: 1, HOLD: 1 });
    expect(out.accounts[0]!.excluded).toEqual([]);
  });

  it("passes the matrix's horizons, its history row and the ideas through", () => {
    const doc = evalDoc("2026-11-06");
    const acct = (doc["accounts"] as Array<Record<string, unknown>>)[0]!;
    acct["portfolio"] = {
      benchmark: "SPY",
      net_liq: 10000,
      scenarios: {
        moves: [-0.1, 0, 0.1],
        iv_shift_weighting: "term",
        matrix: [{ iv_shift: 0, pnl: [-900, 0, -800] }],
        horizons: [
          {
            horizon_days: 0,
            window_days: 5,
            matrix: [{ iv_shift: 0, pnl: [-900, 0, -800] }],
            realistic: { iv_shift: [0.08, 0, -0.03], vix_multiple: [1.4, 1, 0.85], windows: [30, null, 20], pnl: [-850, 0, -880] },
          },
          { horizon_days: 7, window_days: 5, matrix: [{ iv_shift: 0, pnl: [-950, 400, -820] }], realistic: null },
        ],
        realistic: { enabled: true, source: "cboe", since: "2006-01-01", through: "2026-10-30", vix: 20, error: null },
        graph: { moves: [], curves: [] },
        left_out: [],
      },
      ideas: [
        {
          key: "index_bucket",
          header: "AAA and BBB are one bet",
          subheader: "Two trades can lose $900 together",
          explanation: "These indexes rise and fall together.",
          trades: ["AAA-1", "BBB-1"],
          effect: {
            change: "closing the AAA iron condor",
            basis: "realistic",
            moves: [-0.1, 0, 0.1],
            before: [-850, 0, -880],
            after: [-600, 0, -500],
            worst_before: -880,
            worst_after: -600,
            theta_before: 40,
            theta_after: 30,
          },
        },
        { key: "expiry_cluster", header: "Two trades expire on 18 December", subheader: "s", explanation: "e", trades: [], effect: null },
      ],
    };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-11-06.json"), JSON.stringify(doc));
    const p = readManage(config, "2026-11-06").accounts[0]!.portfolio!;
    const s = p.scenarios!;
    expect(s.horizons.map((h) => h.horizonDays)).toEqual([0, 7]);
    expect(s.horizons[0]!.realistic).toEqual({
      ivShift: [0.08, 0, -0.03],
      vixMultiple: [1.4, 1, 0.85],
      windows: [30, null, 20],
      pnl: [-850, 0, -880],
    });
    expect(s.horizons[1]!.realistic).toBeNull();
    expect(s.realistic).toEqual({ enabled: true, source: "cboe", since: "2006-01-01", through: "2026-10-30", vix: 20, error: null });
    expect(p.ideas.map((i) => i.key)).toEqual(["index_bucket", "expiry_cluster"]);
    expect(p.ideas[0]!.effect).toMatchObject({ worstBefore: -880, worstAfter: -600, thetaAfter: 30, basis: "realistic" });
    expect(p.ideas[1]!.effect).toBeNull();
  });

  it("passes a cash account's buying-power parts through", () => {
    const doc = evalDoc("2026-10-19");
    const acct = (doc["accounts"] as Array<Record<string, unknown>>)[0]!;
    acct["portfolio"] = {
      benchmark: "SPY",
      bands: {
        delta: { low: -20, high: 20, basis: "net_liq", value: 1, inside: true },
        theta: { low: 0.001, high: 0.003, value: 0.002, inside: true },
        buying_power: { low: 0, high: 0.8, value: 0.25, vix: 19.5, inside: true, basis: "cash" },
        stock_exposure: { low: 0, high: 0.65, value: 0.3, puts: 3000, shares: 1000, left_out: [], inside: true },
        spread_risk: { low: 0, high: 0.35, value: 0.25, dollars: 2500, inside: true },
        stress: { low: -0.2, high: null, value: -0.17, move: -0.2, iv_shift: 0.1, pnl: -1700, left_out: ["ABC"], inside: true },
      },
    };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-19.json"), JSON.stringify(doc));
    const b = readManage(config, "2026-10-19").accounts[0]!.portfolio!.bands!;
    expect(b.buyingPower).toEqual({ low: 0, high: 0.8, value: 0.25, vix: 19.5, inside: true, basis: "cash" });
    expect(b.stockExposure).toEqual({ low: 0, high: 0.65, value: 0.3, inside: true, puts: 3000, shares: 1000 });
    expect(b.spreadRisk).toEqual({ low: 0, high: 0.35, value: 0.25, inside: true, dollars: 2500 });
    expect(b.cashStress).toEqual({
      low: -0.2,
      high: null,
      value: -0.17,
      inside: true,
      move: -0.2,
      ivShift: 0.1,
      pnl: -1700,
      leftOut: ["ABC"],
      // An evaluation from before the split: unread, never zero.
      modelled: null,
      estimated: null,
      trades: [],
      notPriced: [],
      after: [],
    });
    expect(b.nameDay).toBeNull();
  });

  it("passes the stress by trade, the name's normal day, the reports and the P&L by source through", () => {
    const doc = evalDoc("2026-10-19");
    const acct = (doc["accounts"] as Array<Record<string, unknown>>)[0]!;
    const money = { gross: 50, fees: 1, settlement: 0, net: 49 };
    acct["excluded"] = [{ underlying: "SPX", legs: 4, reason: "0DTE", expired: 3 }];
    acct["portfolio"] = {
      benchmark: "SPY",
      underlyings: [
        { underlying: "AAA", normal_day: { move_pct: 0.02, side: "down", dollars: 60, pct_net_liq: 0.006, partial: true } },
        { underlying: "BBB" },
      ],
      bands: {
        delta: {},
        theta: {},
        name_day: { low: 0, high: 0.005, value: 0.006, underlying: "AAA", inside: false, over: ["AAA"], left_out: ["CCC"] },
        stress: {
          low: -0.2,
          value: -0.27,
          pnl: -2700,
          modeled: -2500,
          estimated: -200,
          inside: false,
          trades: [
            {
              trade_id: "AAA-1",
              underlying: "AAA",
              shape: "iron condor",
              expiration: "2026-10-30",
              pnl: null,
              estimated: false,
              not_priced: ["-1 48P"],
            },
          ],
          not_priced: ["AAA-1"],
          after: [{ expiration: "2026-10-30", pnl: -1000, value: -0.1, trades: 3, inside: true }],
        },
      },
      ladder: {
        expiries: [],
        earnings: {
          reports: [
            { trade_id: "AAA-1", underlying: "AAA", date: "2026-10-28", time_of_day: "AMC", expiration: "2026-10-30", downside: -90 },
          ],
        },
      },
      candidates: { stress_hold: true, waiting: [{ underlying: "AAA", stress_after_pct: -0.28 }] },
      time_spreads: { stress_hold: true },
    };
    acct["pnl_source"] = {
      periods: [
        {
          id: "week",
          partial: true,
          from: "2026-10-16",
          to: "2026-10-19",
          positions: money,
          zero_dte: { gross: 1 },
          by_name: [{ underlying: "AAA", ...money }],
          by_day: [],
          net_liq_change: 60,
          deposits: 0,
          income: 1,
          unexplained: 10,
        },
      ],
      months: [{ month: "2026-10", positions: money, zero_dte: money }],
      zero_dte_underlyings: ["SPX", "XSP"],
    };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-19.json"), JSON.stringify(doc));
    const a = readManage(config, "2026-10-19").accounts[0]!;
    const p = a.portfolio!;
    expect(a.excluded[0]!.expired).toBe(3);
    expect(p.bands!.cashStress!.trades[0]).toEqual({
      tradeId: "AAA-1",
      underlying: "AAA",
      shape: "iron condor",
      expiration: "2026-10-30",
      pnl: null,
      estimated: false,
      notPriced: ["-1 48P"],
    });
    expect(p.bands!.cashStress!.after).toEqual([{ expiration: "2026-10-30", pnl: -1000, value: -0.1, trades: 3, inside: true }]);
    expect(p.bands!.cashStress!.modelled).toBe(-2500);
    expect(p.bands!.nameDay).toEqual({
      low: 0,
      high: 0.005,
      value: 0.006,
      inside: false,
      underlying: "AAA",
      over: ["AAA"],
      leftOut: ["CCC"],
    });
    expect(p.underlyings.map((u) => u.normalDay)).toEqual([
      { movePct: 0.02, side: "down", dollars: 60, pctNetLiq: 0.006, partial: true },
      null,
    ]);
    expect(p.ladder!.earnings.reports![0]!.timeOfDay).toBe("AMC");
    expect(p.candidates!.stressHold).toBe(true);
    expect(p.candidates!.waiting[0]!.stressAfterPct).toBe(-0.28);
    expect(p.timeSpreads!.stressHold).toBe(true);
    const w = a.pnlSource!.periods[0]!;
    expect(w.positions).toEqual(money);
    // A side with a column missing is unread, never a zero.
    expect(w.zeroDte).toBeNull();
    expect(w.byName).toEqual([{ underlying: "AAA", ...money }]);
    expect([w.partial, w.unexplained]).toEqual([true, 10]);
    expect(a.pnlSource!.months[0]!.id).toBe("2026-10");
  });

  it("passes the portfolio reading through, and an older evaluation has none", () => {
    const doc = evalDoc("2026-10-19");
    const acct = (doc["accounts"] as Array<Record<string, unknown>>)[0]!;
    acct["portfolio"] = {
      benchmark: "SPY",
      benchmark_spot: 763.28,
      complete: false,
      unmodelled_legs: [],
      no_beta: ["ABC"],
      account_type: { margin_or_cash: "Cash", type_name: "Traditional IRA" },
      bwd: 5.85,
      bwd_dollars_per_1pct: 44.63,
      leverage: 0.313,
      theta: 43.68,
      theta_pct_net_liq: 0.00306,
      front_dte: 2,
      theta_ex_front: 40.1,
      vega_30: -8.87,
      breakeven: { kind: "short_gamma", points: 15.22, pct: 0.01994 },
      expected_move_pct: 0.01026,
      expected_move: 7.83,
      realised_move: null,
      buying_power_used: 7622.5,
      buying_power_used_pct: 0.534,
      stress: [{ shock: -0.1, pnl: -1569.16, pct_net_liq: -0.1099, left_out: ["ABC"] }],
      dispersion: {
        sigmas: 2,
        horizon_days: 1,
        pnl: -812.4,
        pct_net_liq: -0.0569,
        names: [{ underlying: "META", iv: 0.56, iv_source: "iv_index", move_pct: 0.0586, side: "down", pnl: -400.1 }],
        left_out: ["ABC"],
      },
      bands: {
        delta: {
          low: -21.84,
          high: 32.76,
          basis: "theta",
          value: 5.85,
          inside: true,
          leverage: 0.313,
          leverage_low: -1.168,
          leverage_high: 1.752,
        },
        dispersion: { low: -0.1, high: null, value: -0.0569, inside: true },
        theta: { low: 0.001, high: 0.003, value: 0.00306, inside: false },
        buying_power: { low: 0, high: 0.3, value: 0.534, vix: 19.99, inside: false },
      },
      vix: 19.99,
      net_liq: 14273.72,
      scenarios: {
        moves: [-0.1, 0, 0.1],
        iv_shift_weighting: "term",
        matrix: [{ iv_shift: 0.05, pnl: [-1437, -48, null] }],
        graph: { moves: [-0.15, 0, 0.15], curves: [{ horizon_days: 4, pnl: [-2533, 537, -4] }] },
        left_out: [],
      },
      ladder: {
        expiries: [{ expiration: "2026-11-20", trades: ["META"], downside: -6837, downside_unknown: 1, theta: 77.27 }],
        earnings: {
          trades: ["META"],
          theta: 35,
          theta_share: 0.724,
          downside: -4292.5,
          by_date: [{ date: "2026-10-28", trades: ["META"], downside: -4292.5, downside_unknown: 0 }],
        },
      },
      candidates: {
        source_session: "2026-10-19",
        taken_at: "2026-10-19T18:45:00+00:00",
        account_basis: "cash",
        names: 458,
        excluded: { "earnings inside the trade": 120 },
        fits: [
          {
            underlying: "AAL",
            kind: "short_put",
            alternative_to: null,
            expiry: "2026-11-20",
            legs: [{ strike: 11, right: "P", quantity: -1, bid: 0.31, ask: 0.35, delta: -0.4 }],
            units: 1,
            binding: "per-trade risk",
            per_unit: {
              credit: 0.33,
              natural: 0.31,
              cash: 33,
              max_loss: 1067,
              buying_power: 1067,
              stress_loss: 251.07,
              theta: 0.87,
              bwd: null,
            },
            theta_per_bp: 0.00082,
            earnings_date: "2026-10-22",
            earnings_unknown: false,
          },
        ],
        fits_total: 1,
        too_big: [],
        too_big_total: 0,
        waiting: [
          {
            underlying: "XLF",
            kind: "call_spread",
            alternative_to: null,
            expiry: "2026-12-18",
            legs: [],
            units: 0,
            binding: "buying power",
            per_unit: { credit: 0.6, natural: 0.55, cash: 60, max_loss: 190, buying_power: 190, stress_loss: 190, theta: 0.5, bwd: -0.4 },
            theta_per_bp: 0.0026,
            if_room: {
              units: 2,
              binding: "per-trade risk",
              bp_after_pct: 0.4532,
              bp_cap_pct: 0.3,
              bp_level: "far_over",
              theta_after_pct: 0.0148,
              theta_ceiling_pct: 0.003,
              theta_over: true,
            },
          },
          { underlying: "ODD", kind: "put_spread", units: 0, binding: "buying power", if_room: { units: 1, bp_level: "sideways" } },
        ],
        waiting_total: 33,
        bp_used_pct: 0.4305,
        bp_cap_pct: 0.3,
        bp_warn_over: 0.1,
        error: null,
      },
      guidance: [
        {
          rule: "portfolio.theta",
          action: "REVIEW",
          confidence: 40,
          reason: "above the ceiling",
          drivers: [{ underlying: "GOOGL", theta: 9.06 }],
        },
      ],
      underlyings: [
        {
          underlying: "FXI",
          beta: 0.274,
          bwd: -0.61,
          theta: -1.34,
          vega_30: 3.93,
          bwd_share: 0.011,
          theta_share: 0.029,
          beta_doubt: "beta +0.27 but three-month correlation -0.75: opposite signs",
        },
      ],
      hedges: null,
      broker_check: {
        available: true,
        legs_compared: 30,
        legs_left_out: ["-1 GOOGL 370C"],
        bwd_ours: 5.85,
        bwd_broker: 7.1,
        bwd_gap: -1.25,
        theta_ours: 43.68,
        theta_broker: 41.2,
        theta_gap: 2.48,
        underlyings: [
          {
            underlying: "META",
            legs: 4,
            bwd_ours: 6.2,
            bwd_broker: 7.0,
            bwd_gap: -0.8,
            theta_ours: 6.4,
            theta_broker: 6.0,
            theta_gap: 0.4,
          },
        ],
        legs_on_broker_iv: 7,
        expiring: {
          legs: ["-2 SPCX 160C"],
          bwd_ours: 0,
          bwd_broker: -30.69,
          bwd_gap: 30.69,
          theta_ours: 180.5,
          theta_broker: 554.55,
          theta_gap: -374.05,
        },
      },
    };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-19.json"), JSON.stringify(doc));
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-16.json"), JSON.stringify(evalDoc("2026-10-16")));

    const p = readManage(config, "2026-10-19").accounts[0]!.portfolio!;
    expect(p.bwd).toBe(5.85);
    expect([p.theta, p.thetaExFront, p.frontDte]).toEqual([43.68, 40.1, 2]);
    expect(p.accountKind).toEqual({ marginOrCash: "Cash", typeName: "Traditional IRA" });
    expect(p.bands?.delta).toEqual({
      low: -21.84,
      high: 32.76,
      basis: "theta",
      value: 5.85,
      inside: true,
      leverage: 0.313,
      leverageLow: -1.168,
      leverageHigh: 1.752,
    });
    expect(p.leverage).toBe(0.313);
    expect(p.dispersion).toEqual({
      sigmas: 2,
      horizonDays: 1,
      pnl: -812.4,
      pctNetLiq: -0.0569,
      names: [{ underlying: "META", movePct: 0.0586, side: "down", pnl: -400.1 }],
      leftOut: ["ABC"],
    });
    expect(p.bands?.dispersion).toEqual({ low: -0.1, high: null, value: -0.0569, inside: true });
    expect(p.volExpansion).toBeNull(); // not in this evaluation
    expect(p.bands?.theta.inside).toBe(false);
    expect(p.breakeven).toEqual({ kind: "short_gamma", points: 15.22, pct: 0.01994 });
    expect(p.guidance[0]!.drivers).toEqual([{ underlying: "GOOGL", figures: [{ kind: "theta", value: 9.06 }] }]);
    expect(p.underlyings[0]!.betaDoubt).toMatch(/opposite signs/);
    expect(p.stress[0]!.leftOut).toEqual(["ABC"]);
    expect(p.complete).toBe(false);
    // Absent stays null, never zero.
    expect(p.realisedMove).toBeNull();
    expect(p.hedges).toBeNull();
    expect(p.netLiq).toBe(14273.72);
    // An evaluation from before the cash caps: no basis, and no cash parts.
    expect(p.bands?.buyingPower).toEqual({ low: 0, high: 0.3, value: 0.534, vix: 19.99, inside: false, basis: null });
    expect(p.bands?.stockExposure).toBeNull();
    expect(p.bands?.cashStress).toBeNull();
    expect(p.scenarios?.ivShiftWeighting).toBe("term");
    expect(p.scenarios?.matrix[0]).toEqual({ ivShift: 0.05, pnl: [-1437, -48, null] }); // a missing cell stays null
    expect(p.scenarios?.graph.curves[0]).toEqual({ horizonDays: 4, pnl: [-2533, 537, -4] });
    // An evaluation from before the horizons and ideas: none, never a guess.
    expect(p.scenarios?.horizons).toEqual([]);
    expect(p.scenarios?.realistic).toBeNull();
    expect(p.ideas).toEqual([]);
    expect(p.ladder?.expiries[0]).toEqual({
      expiration: "2026-11-20",
      trades: ["META"],
      downside: -6837,
      downsideUnknown: 1,
      theta: 77.27,
    });
    expect(p.ladder?.earnings.thetaShare).toBe(0.724);
    expect(p.ladder?.earnings.byDate).toEqual([{ date: "2026-10-28", trades: ["META"], downside: -4292.5 }]);
    const c = p.candidates!;
    expect(c.accountBasis).toBe("cash");
    expect(c.excluded).toEqual({ "earnings inside the trade": 120 });
    expect(c.fits[0]).toMatchObject({ underlying: "AAL", kind: "short_put", units: 1, binding: "per-trade risk" });
    expect(c.fits[0]!.perUnit).toMatchObject({ credit: 0.33, buyingPower: 1067, stressLoss: 251.07, bwd: null });
    expect(c.fits[0]!.alternative).toBeNull();
    expect(c.fits[0]!.ifRoom).toBeNull();
    expect(c).toMatchObject({ waitingTotal: 33, bpUsedPct: 0.4305, bpCapPct: 0.3, bpWarnOver: 0.1 });
    expect(c.waiting[0]!.ifRoom).toEqual({
      units: 2,
      binding: "per-trade risk",
      bpAfterPct: 0.4532,
      bpCapPct: 0.3,
      bpLevel: "far_over",
      thetaAfterPct: 0.0148,
      thetaCeilingPct: 0.003,
      thetaOver: true,
    });
    // A grade the reader does not know is no grade, never a colour guessed at.
    expect(c.waiting[1]!.ifRoom!.bpLevel).toBeNull();
    expect(p.brokerCheck).toEqual({
      legsCompared: 30,
      legsLeftOut: ["-1 GOOGL 370C"],
      bwdOurs: 5.85,
      bwdBroker: 7.1,
      bwdGap: -1.25,
      thetaOurs: 43.68,
      thetaBroker: 41.2,
      thetaGap: 2.48,
      underlyings: [{ underlying: "META", legs: 4, bwdGap: -0.8, thetaGap: 0.4 }],
      legsOnBrokerIv: 7,
      expiring: {
        legs: ["-2 SPCX 160C"],
        bwdOurs: 0,
        bwdBroker: -30.69,
        bwdGap: 30.69,
        thetaOurs: 180.5,
        thetaBroker: 554.55,
        thetaGap: -374.05,
      },
    });
    // An evaluation from before the reading existed has no portfolio, not an empty one.
    expect(readManage(config, "2026-10-16").accounts[0]!.portfolio).toBeNull();
  });

  it("passes an earnings trade and the rules waiting for its call through, and an ordinary trade has neither", () => {
    const doc = evalDoc("2026-10-18");
    const trades = (doc["accounts"] as Array<Record<string, unknown>>)[0]!["trades"] as Array<Record<string, unknown>>;
    trades[1]!["earnings_trade"] = { key: "IWM|2026-10-23", report: "2026-10-20", time_of_day: "AMC", lead_days: 4, passed: false };
    trades[1]!["held_for_earnings"] = [{ rule: "credit.time_exit", action: "CLOSE", confidence: 75, reason: "losing", legs: null }];
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-18.json"), JSON.stringify(doc));
    const [ko, iwm] = readManage(config).accounts[0]!.trades;
    expect(iwm!.earningsTrade).toEqual({ report: "2026-10-20", timeOfDay: "AMC", leadDays: 4, passed: false });
    expect(iwm!.heldForEarnings.map((f) => f.rule)).toEqual(["credit.time_exit"]);
    expect(ko!.earningsTrade).toBeNull();
    expect(ko!.heldForEarnings).toEqual([]);
  });

  it("carries each guidance driver's figures with their kind, and both shares for concentration", () => {
    const doc = evalDoc("2026-10-19");
    const acct = (doc["accounts"] as Array<Record<string, unknown>>)[0]!;
    acct["portfolio"] = {
      benchmark: "SPY",
      guidance: [
        { rule: "portfolio.delta", confidence: 40, reason: "outside", drivers: [{ underlying: "META", bwd: 6.22 }] },
        // The cap is breached by the delta share; the theta share comes first in the row and is smaller.
        {
          rule: "portfolio.concentration",
          confidence: 40,
          reason: "over 25%",
          drivers: [{ underlying: "SPY", theta_share: 0.128, bwd_share: 0.31 }],
        },
        { rule: "portfolio.vol_expansion", confidence: 30, reason: "over 10%", drivers: [{ underlying: "SPY", vega_30: -412.5 }] },
      ],
    };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-19.json"), JSON.stringify(doc));
    const [delta, conc, vol] = readManage(config).accounts[0]!.portfolio!.guidance;
    expect(delta!.drivers).toEqual([{ underlying: "META", figures: [{ kind: "bwd", value: 6.22 }] }]);
    expect(conc!.drivers).toEqual([
      {
        underlying: "SPY",
        figures: [
          { kind: "bwd_share", value: 0.31 },
          { kind: "theta_share", value: 0.128 },
        ],
      },
    ]);
    expect(vol!.drivers).toEqual([{ underlying: "SPY", figures: [{ kind: "vega_30", value: -412.5 }] }]);
  });

  it("reads the caption figures from the evaluation's own ruleset, and none where it embeds none", () => {
    const doc = evalDoc("2026-10-19");
    doc["rules"] = {
      ruleset: "manage-2026-10",
      portfolio: {
        theta: { confidence: 55 },
        delta: { confidence: 50 },
        breakeven: { confidence: 55 },
        buying_power: { confidence: 60 },
        concentration: { confidence: 55 },
        candidates: {
          per_trade_risk_pct: 0.02,
          per_trade_risk_pct_by_shape: { "debit spread": 0.01, calendar: null },
          notional_per_name_pct: { cash: 0.25, margin: 0.5 },
          max_name_theta_share: 0.2,
        },
      },
    };
    const acct = (doc["accounts"] as Array<Record<string, unknown>>)[0]!;
    acct["portfolio"] = {
      benchmark: "SPY",
      candidates: { account_basis: "margin", fits: [{ underlying: "AAA", kind: "put_spread", risk_cap_pct: 0.015 }], too_big: [] },
    };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-19.json"), JSON.stringify(doc));
    const p = readManage(config).accounts[0]!.portfolio!;
    expect(p.ruleConfidence).toEqual({ low: 50, high: 60 });
    expect(p.candidates!.fits[0]!.riskCapPct).toBe(0.015);
    // A margin account is held to the margin notional cap, not the cash one.
    expect(p.candidates!.caps).toEqual({
      perTradeRiskPct: 0.02,
      riskByShape: { "debit spread": 0.01 },
      notionalPerNamePct: 0.5,
      maxNameThetaShare: 0.2,
    });

    (acct["portfolio"] as Record<string, unknown>)["candidates"] = { account_basis: "cash", fits: [], too_big: [] };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-19.json"), JSON.stringify(doc));
    expect(readManage(config).accounts[0]!.portfolio!.candidates!.caps!.notionalPerNamePct).toBe(0.25);

    doc["rules"] = { ruleset: "manage-2026-10" };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-19.json"), JSON.stringify(doc));
    const bare = readManage(config).accounts[0]!.portfolio!;
    expect(bare.ruleConfidence).toBeNull();
    expect(bare.candidates!.caps).toBeNull();
  });

  it("passes the same-expiry badge through, false on an older evaluation", () => {
    const doc = evalDoc("2026-10-19");
    const acct = (doc["accounts"] as Array<Record<string, unknown>>)[0]!;
    const cand = (u: string, held?: boolean) => ({
      underlying: u,
      kind: "put_spread",
      legs: [],
      units: 1,
      per_unit: {},
      ...(held === undefined ? {} : { held_same_expiry: held }),
    });
    acct["portfolio"] = { benchmark: "SPY", candidates: { fits: [cand("NKE", true), cand("SLV", false), cand("OLD")], too_big: [] } };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-19.json"), JSON.stringify(doc));
    const fits = readManage(config).accounts[0]!.portfolio!.candidates!.fits;
    expect(fits.map((c) => [c.underlying, c.heldSameExpiry])).toEqual([
      ["NKE", true],
      ["SLV", false],
      ["OLD", false],
    ]);
  });

  it("passes a spread's odds through, none on an older evaluation", () => {
    const doc = evalDoc("2026-10-19");
    const acct = (doc["accounts"] as Array<Record<string, unknown>>)[0]!;
    const odds = { p_loss: 0.2, p_max_loss: 0.11, break_even: 23.66, entry_cost: 4.74, entry_cost_share: 0.13 };
    const cand = { underlying: "CCL", kind: "put_spread", legs: [], units: 1, per_unit: {} };
    acct["portfolio"] = {
      benchmark: "SPY",
      candidates: {
        fits: [
          { ...cand, odds },
          { ...cand, underlying: "OLD" },
        ],
        too_big: [],
      },
    };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-19.json"), JSON.stringify(doc));
    const fits = readManage(config).accounts[0]!.portfolio!.candidates!.fits;
    expect(fits[0]!.odds).toEqual({ pLoss: 0.2, pMaxLoss: 0.11, breakEven: 23.66, entryCost: 4.74, entryCostShare: 0.13 });
    expect(fits[1]!.odds).toBeNull();
  });

  it("passes the ex-earnings list through as its own list, and a refused one with no list", () => {
    const doc = evalDoc("2026-10-19");
    const acct = (doc["accounts"] as Array<Record<string, unknown>>)[0]!;
    const cand = (u: string, units: number) => ({ underlying: u, kind: "put_spread", legs: [], units, per_unit: {} });
    const ex = {
      trades: ["NFLX", "UAL"],
      unpriced: [],
      dollars: 595,
      error: null,
      fits: [cand("SLV", 2)],
      too_big: [],
      waiting: [],
      bp_used_pct: 0.39,
    };
    acct["portfolio"] = {
      benchmark: "SPY",
      candidates: { fits: [], too_big: [], waiting: [cand("SLV", 0)], bp_used_pct: 0.43, ex_earnings: ex },
    };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-19.json"), JSON.stringify(doc));
    const c = readManage(config).accounts[0]!.portfolio!.candidates!;
    expect(c.bpUsedPct).toBe(0.43);
    expect(c.exEarnings).toMatchObject({ trades: ["NFLX", "UAL"], dollars: 595, error: null });
    expect(c.exEarnings!.list!.bpUsedPct).toBe(0.39);
    expect(c.exEarnings!.list!.fits.map((r) => [r.underlying, r.units])).toEqual([["SLV", 2]]);
    expect(c.exEarnings!.list!.exEarnings).toBeNull();

    const refused = { trades: ["TSLA"], unpriced: ["TSLA"], dollars: null, error: "cannot free it" };
    acct["portfolio"] = { benchmark: "SPY", candidates: { fits: [], too_big: [], ex_earnings: refused } };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-19.json"), JSON.stringify(doc));
    const r = readManage(config).accounts[0]!.portfolio!.candidates!.exEarnings!;
    expect(r).toMatchObject({ unpriced: ["TSLA"], dollars: null, error: "cannot free it", list: null });

    acct["portfolio"] = { benchmark: "SPY", candidates: { fits: [], too_big: [] } };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-19.json"), JSON.stringify(doc));
    expect(readManage(config).accounts[0]!.portfolio!.candidates!.exEarnings).toBeNull();
  });

  it("badges a candidate from the session's own income lists, and none without them", () => {
    const doc = evalDoc("2026-10-19");
    const acct = (doc["accounts"] as Array<Record<string, unknown>>)[0]!;
    const cand = (u: string) => ({ underlying: u, kind: "put_spread", legs: [], units: 0, per_unit: {} });
    acct["portfolio"] = { benchmark: "SPY", candidates: { fits: [], too_big: [], waiting: [cand("TSLL"), cand("SLV")] } };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-19.json"), JSON.stringify(doc));
    const tech = path.join(tmp, "technicals");
    config = { paths: { manageDir: path.join(tmp, "manage"), technicalsDir: tech } } as unknown as ConsoleConfig;
    const none = readManage(config).accounts[0]!.portfolio!.candidates!.waiting;
    expect(none.map((c) => c.leveraged)).toEqual([null, null]);
    fs.mkdirSync(path.join(tech, "income-lists", "intraday"), { recursive: true });
    const lists = {
      "short-puts": [
        { symbol: "TSLL", leveraged: "leveraged" },
        { symbol: "SLV", leveraged: null },
      ],
      "covered-calls": [],
    };
    // A list refreshed during the day is not the session's own.
    fs.writeFileSync(path.join(tech, "income-lists", "intraday", "2026-10-19.json"), JSON.stringify({ lists }));
    const refreshed = readManage(config).accounts[0]!.portfolio!.candidates!.waiting;
    expect(refreshed.map((c) => c.leveraged)).toEqual([null, null]);
    fs.writeFileSync(path.join(tech, "income-lists", "2026-10-19.json"), JSON.stringify({ lists }));
    const badged = readManage(config).accounts[0]!.portfolio!.candidates!.waiting;
    expect(badged.map((c) => [c.underlying, c.leveraged])).toEqual([
      ["TSLL", "leveraged"],
      ["SLV", null],
    ]);
  });

  it("an evaluation written before the wheel view has no wheel, never an empty one", () => {
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-14.json"), JSON.stringify(evalDoc("2026-10-14")));
    const a = readManage(config).accounts[0]!;
    expect(a.wheel).toBeNull();
    expect(a.trades[0]!.wheel).toBeNull();
  });

  it("passes each rule's evidence grade through, and keeps an old evaluation's number", () => {
    const doc = evalDoc("2026-10-20");
    const acct = (doc["accounts"] as Array<Record<string, unknown>>)[0]!;
    const ko = (acct["trades"] as Array<Record<string, unknown>>)[0]!;
    ko["recommendation"] = { action: "CLOSE", evidence: "practice", rule: "debit.stop", reason: "down 58%", agreeing: [], conflicts: [] };
    ko["fired"] = [{ rule: "debit.stop", action: "CLOSE", evidence: "practice", reason: "down 58%", legs: null }];
    acct["portfolio"] = {
      guidance: [{ rule: "portfolio.theta", evidence: "practice", reason: "theta over the band", drivers: [] }],
    };
    doc["rules"] = { ruleset: "manage-2026-10", portfolio: { theta: { evidence: "practice" }, vol_expansion: { evidence: "ours" } } };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-20.json"), JSON.stringify(doc));
    const a = readManage(config).accounts[0]!;
    const t = a.trades.find((x) => x.tradeId === "KO")!;
    expect(t.evidence).toBe("practice");
    expect(t.confidence).toBeNull();
    expect(t.fired[0]).toMatchObject({ evidence: "practice", confidence: null });
    expect(a.portfolio!.guidance[0]).toMatchObject({ evidence: "practice", confidence: null });
    expect(a.portfolio!.ruleEvidence).toEqual(["practice", "ours"]);
    // An evaluation from before grades keeps its number, and has no grade.
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-21.json"), JSON.stringify(evalDoc("2026-10-21")));
    const old = readManage(config).accounts[0]!.trades.find((x) => x.tradeId === "KO")!;
    expect(old.evidence).toBeNull();
    expect(old.confidence).toBe(65);
  });

  it("passes the short puts with no intent through, both verdicts as manage wrote them", () => {
    const doc = evalDoc("2026-10-20");
    const acct = (doc["accounts"] as Array<Record<string, unknown>>)[0]!;
    acct["wheel"] = {
      cycles: [],
      flagged: [],
      outside: {},
      left_out: [],
      error: null,
      intent_candidates: [
        {
          trade_id: "XYZ-261001-1",
          underlying: "XYZ",
          legs: ["-1 2026-11-20 50P"],
          contracts: 1,
          strikes: [50.0],
          expiration: "2026-11-20",
          dte: 38,
          cash_secured: 5000.0,
          net_if_assigned: 49.0,
          earnings: null,
          history: { cycles_complete: 2, assignments: 0 },
          wheel_path: true,
          now: { action: "CLOSE", rule: "credit.breached", reason: "short strike in the money" },
          as_wheel: { action: "ROLL_OR_CLOSE", rule: "wheel.tested", reason: "roll, close or take the assignment" },
          changes: true,
          suggested: "wheel",
          evidence: ["2 completed wheel cycles on XYZ"],
          note: "the name's intent 'pmcc' is for another trade on XYZ, not this put",
          key: "trades.XYZ-261001-1.intent",
        },
      ],
    };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-20.json"), JSON.stringify(doc));
    const [c] = readManage(config).accounts[0]!.wheel!.intentCandidates;
    expect(c).toEqual({
      tradeId: "XYZ-261001-1",
      underlying: "XYZ",
      legs: ["-1 2026-11-20 50P"],
      contracts: 1,
      strikes: [50],
      expiration: "2026-11-20",
      dte: 38,
      cashSecured: 5000,
      netIfAssigned: 49,
      earnings: null,
      history: { cyclesComplete: 2, assignments: 0 },
      wheelPath: true,
      now: { action: "CLOSE", rule: "credit.breached", reason: "short strike in the money" },
      asWheel: { action: "ROLL_OR_CLOSE", rule: "wheel.tested", reason: "roll, close or take the assignment" },
      changes: true,
      suggested: "wheel",
      evidence: ["2 completed wheel cycles on XYZ"],
      note: "the name's intent 'pmcc' is for another trade on XYZ, not this put",
      key: "trades.XYZ-261001-1.intent",
    });
  });

  it("a candidate from before the suggestion reads as none and no evidence, keyed to its name", () => {
    const doc = evalDoc("2026-10-20");
    const acct = (doc["accounts"] as Array<Record<string, unknown>>)[0]!;
    acct["wheel"] = {
      cycles: [],
      flagged: [],
      outside: {},
      left_out: [],
      error: null,
      intent_candidates: [
        {
          trade_id: "XYZ-261001-1",
          underlying: "XYZ",
          legs: ["-1 2026-11-20 50P"],
          contracts: 1,
          strikes: [50.0],
          history: { cycles_complete: 0, assignments: 0 },
          wheel_path: false,
          now: { action: null, rule: null, reason: null },
          as_wheel: { action: null, rule: null, reason: null },
          changes: false,
          key: "positions.XYZ.intent",
        },
      ],
    };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-20.json"), JSON.stringify(doc));
    const [c] = readManage(config).accounts[0]!.wheel!.intentCandidates;
    expect(c).toMatchObject({ suggested: null, evidence: [], note: null, key: "positions.XYZ.intent" });
  });

  it("an evaluation from before the list reads as none, never as missing", () => {
    const doc = evalDoc("2026-10-20");
    const acct = (doc["accounts"] as Array<Record<string, unknown>>)[0]!;
    acct["wheel"] = { cycles: [], flagged: [], outside: {}, left_out: [], error: null };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-20.json"), JSON.stringify(doc));
    expect(readManage(config).accounts[0]!.wheel!.intentCandidates).toEqual([]);
  });

  it("passes the wheel cycles and the wheel rules' notes through, keeping every null null", () => {
    // A cycle as packages/manage's evaluator writes it (test_wheel_rules: a put sold alone, tested).
    const doc = evalDoc("2026-10-20");
    const acct = (doc["accounts"] as Array<Record<string, unknown>>)[0]!;
    acct["wheel"] = {
      cycles: [
        {
          underlying: "XYZ",
          status: "open",
          reconciled: true,
          problems: [],
          flat: false,
          start: "2026-10-01",
          start_known: true,
          end: null,
          days: 12,
          assignments: 0,
          called_away: 0,
          shares: 0.0,
          basis_known: true,
          lots: [],
          open_options: [{ symbol: "XYZ 261120P00050000", leg: "2026-11-20 50P", quantity: -1.0 }],
          credits: 100.0,
          debits: 0,
          net_cash: 100.0,
          fees: -1.1,
          net_premium: 100.0,
          dividends: 0.0,
          tax_basis: null,
          wheel_basis: null,
          breakeven: { price: 49.011, basis: "put strike less net cash" },
          option_pnl: { realised: 0.0, unrealised: -20.0 },
          stock_pnl: { realised: 0.0, unrealised: 0.0 },
          pnl_net: -21.1,
          skate_yield: {
            value: -0.128,
            capped: false,
            capital: 5000.0,
            basis: "comparison figure: net P&L / time-weighted capital x 365 / days",
          },
          events: [{ date: "2026-10-01", what: "open", legs: ["STO 1 2026-11-20 50P @ 1.00"], cash: 100.0, fees: -1.1 }],
          today: [
            {
              leg: "2026-11-20 50P",
              symbol: "XYZ 261120P00050000",
              right: "P",
              strike: 50.0,
              expiration: "2026-11-20",
              dte: 38,
              quantity: -1.0,
              spot: 50.0,
              mid: 1.2,
              open_price: 1.0,
              wide: null,
              tested: true,
              intrinsic: 0.0,
              extrinsic: 1.2,
              extrinsic_dollars: 120.0,
              band: null,
              band_missing: "no band for the name in the snapshot",
              beyond_band: null,
              resting_btc: [{ order_id: 9, status: "Live", price: 0.1, quantity: 1, time_in_force: "GTC", legs: 1 }],
              btc_price: 0.1,
              mark_at_or_under_btc: false,
            },
          ],
          trade_ids: ["KO"],
        },
        {
          underlying: "ABC",
          status: "unreconciled",
          reconciled: false,
          problems: ["the history starts after the cycle did"],
          start: "2026-09-01",
          start_known: false,
          end: null,
          days: null,
          shares: 100,
          basis_known: false,
          lots: [{ date: null, shares: 100, price: null, source: "before the history" }],
          open_options: [],
          credits: null,
          debits: null,
          net_cash: null,
          fees: 0,
          net_premium: null,
          dividends: null,
          tax_basis: null,
          wheel_basis: null,
          breakeven: null,
          option_pnl: { realised: null, unrealised: null },
          stock_pnl: { realised: null, unrealised: null },
          pnl_net: null,
          skate_yield: { value: null, capped: false, capital: null, basis: "comparison figure" },
          events: [],
          today: [],
          trade_ids: [],
        },
      ],
      flagged: [{ underlying: "ABC", date: "2026-09-03", kind: "share delivery", row: "Receive Deliver 100 ABC" }],
      outside: { ABC: ["2026-08-01: STO 1 ABC (no cycle running)"] },
      left_out: ["SPX"],
      bands_day: null,
      bands_missing: "the snapshot carries no skate bands",
      error: null,
    };
    const ko = (acct["trades"] as Array<Record<string, unknown>>)[0]!;
    ko["wheel"] = [
      {
        underlying: "XYZ",
        start: "2026-10-01",
        status: "open",
        take_profit: [{ leg: "2026-11-20 50P", mid: 1.2, btc_price: 0.03, source: "the default", hit: false }],
        rolls: [
          {
            leg: "2026-11-20 50P",
            expiration: "2026-12-18",
            quoted_at: "2026-10-12T18:45:00Z",
            why: null,
            net_zero: {
              close_price: 1.2,
              open: { strike: 47.0, bid: 1.7, ask: 1.9, mid: 1.8 },
              net: 0.6,
              expiration: "2026-12-18",
              legs: ["BTC 1 2026-11-20 50P @ 1.20", "STO 1 2026-12-18 47P @ 1.80 (quoted 1.70/1.90)"],
              check: {
                verdict: "ok",
                credit: 60,
                max_loss_before: 4850,
                max_loss_after: null,
                problems: [],
                notes: ["n"],
                after: ["-1 2026-12-18 47P"],
              },
              check_error: null,
            },
            premium_gambit: null,
            premium_gambit_why: "the price the short was sold at is unknown",
          },
        ],
        next_leg: null,
      },
    ];
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-20.json"), JSON.stringify(doc));
    const a = readManage(config).accounts[0]!;
    const w = a.wheel!;
    expect(w.error).toBeNull();
    expect(w.bandsMissing).toBe("the snapshot carries no skate bands");
    expect(w.flagged).toEqual([{ underlying: "ABC", date: "2026-09-03", kind: "share delivery", row: "Receive Deliver 100 ABC" }]);
    expect(w.outside).toEqual({ ABC: ["2026-08-01: STO 1 ABC (no cycle running)"] });
    expect(w.leftOut).toEqual(["SPX"]);
    const [xyz, abc] = w.cycles;
    expect(xyz).toMatchObject({
      underlying: "XYZ",
      status: "open",
      netCash: 100,
      fees: -1.1,
      netPremium: 100,
      pnlNet: -21.1,
      days: 12,
      breakeven: { price: 49.011, basis: "put strike less net cash" },
      tradeIds: ["KO"],
      basisKnown: true,
    });
    expect(xyz!.optionPnl).toEqual({ realised: 0, unrealised: -20 });
    expect(xyz!.today[0]).toMatchObject({ tested: true, extrinsicDollars: 120, btcPrice: 0.1, markAtOrUnderBtc: false });
    expect(xyz!.today[0]!.restingBtc[0]!.orderId).toBe("9");
    // Nulls stay null: no basis with no shares, no band, an unset `wide` is not false.
    expect(xyz!.taxBasis).toBeNull();
    expect(xyz!.wheelBasis).toBeNull();
    expect(xyz!.today[0]!.band).toBeNull();
    expect(xyz!.today[0]!.beyondBand).toBeNull();
    expect(xyz!.today[0]!.wide).toBeNull();
    expect(abc).toMatchObject({ status: "unreconciled", reconciled: false, basisKnown: false, startKnown: false });
    expect(abc!.problems).toEqual(["the history starts after the cycle did"]);
    expect(abc!.credits).toBeNull();
    expect(abc!.days).toBeNull();
    expect(abc!.breakeven).toBeNull();
    expect(abc!.stockPnl).toEqual({ realised: null, unrealised: null });
    expect(abc!.pnlNet).toBeNull();
    expect(abc!.skateYield!.value).toBeNull();
    expect(abc!.lots[0]).toEqual({ date: null, shares: 100, price: null, source: "before the history" });
    // The trade's wheel notes: the rolls with their check-roll verdicts.
    const note = a.trades[0]!.wheel![0]!;
    expect(note.takeProfit![0]).toEqual({ leg: "2026-11-20 50P", mid: 1.2, btcPrice: 0.03, source: "the default", hit: false });
    const roll = note.rolls![0]!;
    expect(roll.netZero!.check).toMatchObject({ verdict: "ok", credit: 60, maxLossBefore: 4850, maxLossAfter: null });
    expect(roll.netZero!.open).toEqual({ strike: 47, bid: 1.7, ask: 1.9, mid: 1.8 });
    expect(roll.premiumGambit).toBeNull();
    expect(roll.premiumGambitWhy).toBe("the price the short was sold at is unknown");
    expect(roll.netZeroWhy).toBeNull();
    expect(note.nextLeg).toBeNull();
    expect(a.trades[1]!.wheel).toBeNull();
  });

  it("an evaluation written before the PMCC view has no PMCC, never an empty one", () => {
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-14.json"), JSON.stringify(evalDoc("2026-10-14")));
    const a = readManage(config).accounts[0]!;
    expect(a.pmcc).toBeNull();
    expect(a.trades[0]!.pmcc).toBeNull();
  });

  it("passes the PMCC view and the trade's PMCC note through, keeping every null null", () => {
    // As packages/manage's evaluator writes it (test_pmcc: a failed width with one quoted roll).
    const doc = evalDoc("2026-10-20");
    const acct = (doc["accounts"] as Array<Record<string, unknown>>)[0]!;
    acct["pmcc"] = {
      positions: [
        {
          underlying: "XYZ",
          recognized: true,
          recognition: "pmcc",
          recognized_by: "entered at 0.82 delta (at least 0.80)",
          intent: "pmcc",
          intent_source: "contract",
          intent_key: "XYZ 280121C00040000",
          chain_since: "2026-04-01",
          continued: ["XYZ 271217C00035000"],
          possible_roll: { symbol: "XYZ 270115C00038000", leg: "2027-01-15 38C", closed: "2026-03-30" },
          reconciled: true,
          problems: [],
          spot: 43.0,
          div_yield: 0.0,
          long: {
            symbol: "XYZ 280121C00040000",
            leg: "2028-01-21 40C",
            strike: 40.0,
            expiration: "2028-01-21",
            dte: 465,
            quantity: 1.0,
            mid: 8.0,
            opened: "2026-04-01",
            days_at_entry: 660,
            delta_at_entry: 0.8248,
            delta_at_entry_why: null,
            entry_fills: [{ date: "2026-04-01", price: 15.12, close: 50.0, div_yield: 0.0, iv: 0.3, delta: 0.8248 }],
            delta: 0.7075,
            intrinsic: 3.0,
            extrinsic: 5.0,
            extrinsic_share: 0.625,
            roll: [],
            roll_delta_unknown: false,
          },
          short: {
            symbol: "XYZ 261120C00045000",
            leg: "2026-11-20 45C",
            strike: 45.0,
            expiration: "2026-11-20",
            dte: 38,
            quantity: -1.0,
            mid: 0.8,
            open_price: 6.0,
            tested: false,
            intrinsic: 0.0,
            extrinsic: 0.8,
            prob_itm: 0.3038,
            band: null,
            band_missing: "band not in the snapshot",
            beyond_band: null,
            assignment: { near_zero: false, dividend: false, exposed: false, why: null },
            earnings: { date: null, inside: null, past: null, why: "no report date in the snapshot" },
          },
          width: {
            width: 5.0,
            net_cost: 762.0,
            net_cost_per_share: 7.62,
            basis: "linked orders",
            passes: false,
            cost_share: 1.524,
            warn_share: 0.75,
            thin: false,
            pnl_if_assigned: -262.0,
            pnl_if_assigned_net: -265.3,
            assumes: "the long exercised to deliver the shares",
          },
          shorts: [
            {
              symbol: "XYZ 260515C00055000",
              leg: "2026-05-15 55C",
              sold: "2026-04-01",
              sold_price: 1.5,
              cash: 150.0,
              fees: -1.1,
              status: "expiration",
            },
            {
              symbol: "XYZ 261120C00045000",
              leg: "2026-11-20 45C",
              sold: "2026-09-25",
              sold_price: 6.0,
              cash: 600.0,
              fees: -1.1,
              status: "open",
            },
          ],
          orders: [1, 2],
          net_cash: -762.0,
          fees: -3.3,
          long_cost: 1512.0,
          premiums: 750.0,
          skate_yield: { value: 0.829, capped: false, basis: "comparison figure" },
          rolls: {
            candidates: [
              {
                expiration: "2026-12-18",
                open: { strike: 48.0, bid: 0.75, ask: 0.85, mid: 0.8 },
                delta: 0.246,
                close_price: 0.8,
                net: 0.0,
                legs: ["BTC 1 2026-11-20 45C @ 0.80", "STO 1 2026-12-18 48C @ 0.80 (quoted 0.75/0.85)"],
                check: { verdict: "ok", credit: 0.0, max_loss_before: 762.0, max_loss_after: 762.0, problems: [], notes: [], after: [] },
                check_error: null,
              },
            ],
            why: null,
            quoted_expiries: ["2026-12-18"],
            quoted_at: "2026-10-12T18:45:00Z",
          },
          trade_ids: ["KO"],
        },
      ],
      underlying_history_error: null,
      bands_missing: "band not in the snapshot",
      error: null,
    };
    (acct["trades"] as Array<Record<string, unknown>>)[0]!["pmcc"] = {
      underlying: "XYZ",
      long: "2028-01-21 40C",
      short: "2026-11-20 45C",
      recognized: true,
      recognized_by: "entered at 0.82 delta (at least 0.80)",
      reconciled: true,
      width_passes: false,
      pnl_if_assigned: -262.0,
      assignment_exposed: false,
      roll_long: [],
    };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-20.json"), JSON.stringify(doc));
    const a = readManage(config).accounts[0]!;
    const p = a.pmcc!.positions[0]!;
    expect(a.pmcc!.error).toBeNull();
    expect(a.pmcc!.bandsMissing).toBe("band not in the snapshot");
    expect(p).toMatchObject({
      underlying: "XYZ",
      recognized: true,
      recognition: "pmcc",
      reconciled: true,
      longCost: 1512,
      premiums: 750,
      orders: ["1", "2"],
      tradeIds: ["KO"],
    });
    expect(p).toMatchObject({ intent: "pmcc", intentSource: "contract", intentKey: "XYZ 280121C00040000" });
    // -762 cash and -3.30 fees, with the expired short in the cash, plus the legs at (8 - 0.80) x 100.
    expect(p.net).toBeCloseTo(-45.3);
    expect(p).toMatchObject({
      chainSince: "2026-04-01",
      continued: ["XYZ 271217C00035000"],
      possibleRoll: { symbol: "XYZ 270115C00038000", leg: "2027-01-15 38C", closed: "2026-03-30" },
    });
    expect(p.width).toMatchObject({
      passes: false,
      pnlIfAssigned: -262,
      pnlIfAssignedNet: -265.3,
      netCostPerShare: 7.62,
      basis: "linked orders",
    });
    expect(p.width).toMatchObject({ costShare: 1.524, warnShare: 0.75, thin: false });
    expect(p.long).toMatchObject({ deltaAtEntry: 0.8248, deltaAtEntryWhy: null, extrinsicShare: 0.625, roll: [], rollDeltaUnknown: false });
    // Written before the record: no basis, never guessed.
    expect(p.long.entryFills[0]).toMatchObject({ divYield: 0, iv: 0.3, basis: null, gapSeconds: null, deltaLow: null });
    expect(p.short.assignment).toEqual({
      nearZero: false,
      dividend: false,
      exposed: false,
      why: null,
      exDividendDate: null,
      dividendAmount: null,
    });
    expect(p.short.earnings).toEqual({ date: null, inside: null, past: null, why: "no report date in the snapshot" });
    expect(p.short.band).toBeNull();
    expect(p.short.probItm).toBeCloseTo(0.3038);
    expect(p.shorts.map((s) => s.status)).toEqual(["expiration", "open"]);
    expect(p.rolls!.candidates[0]).toMatchObject({ delta: 0.246, net: 0, check: { verdict: "ok", maxLossAfter: 762 } });
    expect(p.rolls!.quotedAt).toBe("2026-10-12T18:45:00Z");
    expect(a.trades[0]!.pmcc).toMatchObject({ widthPasses: false, assignmentExposed: false, pnlIfAssigned: -262, error: null });
    expect(a.trades[1]!.pmcc).toBeNull();
  });

  it("an unknown delta at entry, an unpriced roll and an unjudged exposure stay null", () => {
    const doc = evalDoc("2026-10-20");
    const acct = (doc["accounts"] as Array<Record<string, unknown>>)[0]!;
    acct["pmcc"] = {
      positions: [
        {
          underlying: "ABC",
          recognized: false,
          recognized_by: "delta at entry unknown (no close for 2026-04-01 in the snapshot)",
          reconciled: false,
          problems: ["the long's opening predates the history"],
          long: {
            symbol: "L",
            leg: "L",
            delta_at_entry: null,
            delta_at_entry_why: "no close for 2026-04-01 in the snapshot",
            delta: null,
            roll: [],
          },
          short: {
            symbol: "S",
            leg: "S",
            tested: null,
            assignment: { near_zero: null, dividend: null, exposed: null, why: null },
            earnings: {},
          },
          width: { passes: null, pnl_if_assigned: null, pnl_if_assigned_net: null, basis: "open_legs" },
          shorts: [],
          orders: [],
          net_cash: null,
          fees: 0,
          long_cost: null,
          premiums: null,
          skate_yield: { value: null, capped: false, basis: "comparison figure" },
          rolls: null,
          trade_ids: [],
        },
      ],
      underlying_history_error: "the snapshot carries no underlying history (taken before v13)",
      bands_missing: null,
      error: null,
    };
    (acct["trades"] as Array<Record<string, unknown>>)[0]!["pmcc"] = { error: "PMCC rules failed: KeyError: 'x'" };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-20.json"), JSON.stringify(doc));
    const a = readManage(config).accounts[0]!;
    const p = a.pmcc!.positions[0]!;
    expect(p.recognized).toBe(false);
    expect(p.recognition).toBeNull(); // written before the field: never guessed from the flag
    expect(p).toMatchObject({ intentSource: null, intentKey: null });
    expect(p).toMatchObject({ chainSince: null, continued: [], possibleRoll: null }); // older evaluation
    expect(p.long.deltaAtEntry).toBeNull();
    expect(p.long.deltaAtEntryWhy).toBe("no close for 2026-04-01 in the snapshot");
    expect(p.long.rollDeltaUnknown).toBeNull();
    expect(p.short.tested).toBeNull();
    expect(p.short.assignment.exposed).toBeNull();
    expect(p.short.earnings).toEqual({ date: null, inside: null, past: null, why: null });
    expect(p.width.passes).toBeNull();
    expect(p.width.pnlIfAssigned).toBeNull();
    expect(p.rolls).toBeNull();
    expect(p.longCost).toBeNull();
    expect(a.pmcc!.underlyingHistoryError).toBe("the snapshot carries no underlying history (taken before v13)");
    expect(a.trades[0]!.pmcc).toMatchObject({ error: "PMCC rules failed: KeyError: 'x'", widthPasses: null, recognized: null });
  });

  it("an account with no wheel view says why", () => {
    const doc = evalDoc("2026-10-20");
    (doc["accounts"] as Array<Record<string, unknown>>)[0]!["wheel"] = { cycles: [], error: "no trade history in this snapshot" };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-20.json"), JSON.stringify(doc));
    const w = readManage(config).accounts[0]!.wheel!;
    expect(w.cycles).toEqual([]);
    expect(w.error).toBe("no trade history in this snapshot");
    expect(w.bandsMissing).toBeNull();
  });

  it("reads an older session when asked", () => {
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-13.json"), JSON.stringify(evalDoc("2026-10-13")));
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-14.json"), "{not json");
    expect(readManage(config, "2026-10-13").session).toBe("2026-10-13");
    const bad = readManage(config, "2026-10-14");
    expect(bad.error).toMatch(/unreadable/);
    expect(bad.accounts).toEqual([]);
  });

  it("passes where each figure came from: a leg's IV source, a roll's quotes and the PMCC limits (2026-10-21)", () => {
    const doc = evalDoc("2026-10-21");
    doc["rules"] = { ruleset: "manage-2026-10", pmcc: { recognize: { min_long_days: 180, max_short_days: 60, entry_min_delta: 0.8 } } };
    const acct = (doc["accounts"] as Array<Record<string, unknown>>)[0]!;
    const trades = acct["trades"] as Array<Record<string, unknown>>;
    trades[0]!["legs"] = [
      {
        label: "-1 2026-11-20 42C",
        quantity: -1,
        mid: 0.92,
        iv: 0.19,
        iv_source: "broker",
        wide: true,
        div_yield: 0.031,
        div_source: "history",
      },
      {
        label: "+1 2029-01-19 80C",
        quantity: 1,
        mid: 7.1,
        iv: null,
        iv_source: "unpriceable",
        wide: false,
        div_yield: 0,
        div_source: "none",
      },
      { label: "+1 2026-11-20 87.5P", quantity: 1, mid: 1.22, iv: 0.21 },
    ];
    trades[0]!["wheel"] = [
      {
        underlying: "KO",
        start: "2026-10-01",
        status: "open",
        problems: null,
        take_profit: [],
        rolls: [
          {
            leg: "2026-11-20 50P",
            expiration: "2026-12-04",
            quoted_at: "2026-10-21T14:35:47-0600",
            source: "roll-out chains",
            considered: [
              { expiration: "2026-11-27", net_zero: false },
              { expiration: "2026-12-04", net_zero: true },
            ],
            why: null,
            net_zero: null,
            premium_gambit: null,
          },
          { leg: "2026-11-20 55P", expiration: "2026-12-18", quoted_at: "2026-10-21T18:45:01+00:00", why: null },
        ],
        next_leg: {
          strike: 60,
          band: 59.4,
          band_kind: "fixed",
          expiration: "2026-12-18",
          quote: { strike: 60, bid: 1, ask: 1.2, mid: 1.1 },
          quoted_at: "2026-10-21T18:45:01+00:00",
          contracts: 1,
        },
      },
    ];
    acct["pmcc"] = {
      positions: [
        {
          underlying: "XYZ",
          long: {},
          short: {},
          width: {},
          rolls: {
            candidates: [],
            why: null,
            quoted_expiries: [],
            quoted_at: "2026-10-21T18:45:01+00:00",
            chains_taken_at: "2026-10-21T14:35:47-0600",
          },
        },
      ],
    };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-21.json"), JSON.stringify(doc));
    const a = readManage(config).accounts[0]!;
    const [broker, unpriceable, older] = a.trades[0]!.legs;
    expect(broker).toMatchObject({ iv: 0.19, ivSource: "broker", wide: true, divYield: 0.031, divSource: "history" });
    expect(unpriceable).toMatchObject({ iv: null, ivSource: "unpriceable", wide: false, divYield: 0, divSource: "none" });
    expect(older).toMatchObject({ iv: 0.21, ivSource: null, wide: null }); // before #504: unknown, never "mid"
    expect(older).toMatchObject({ divYield: null, divSource: null }); // before 2026-11-07: no yield carried
    const [chains, income] = a.trades[0]!.wheel![0]!.rolls!;
    expect(chains).toMatchObject({ source: "roll-out chains", quotedAt: "2026-10-21T14:35:47-0600" });
    expect(chains!.considered).toEqual([
      { expiration: "2026-11-27", netZero: false },
      { expiration: "2026-12-04", netZero: true },
    ]);
    expect(income).toMatchObject({ source: null, considered: [] });
    expect(a.trades[0]!.wheel![0]!.nextLeg!.quotedAt).toBe("2026-10-21T18:45:01+00:00");
    const p = a.pmcc!;
    expect(p.positions[0]!.rolls).toMatchObject({ quotedAt: "2026-10-21T18:45:01+00:00", chainsTakenAt: "2026-10-21T14:35:47-0600" });
    expect(p.recognize).toEqual({ entryMinDelta: 0.8, minLongDays: 180, maxShortDays: 60 });
    // An evaluation embedding no PMCC rules names no limits.
    const bare = evalDoc("2026-10-21");
    (bare["accounts"] as Array<Record<string, unknown>>)[0]!["pmcc"] = { positions: [] };
    fs.writeFileSync(path.join(tmp, "manage", "eval-2026-10-21.json"), JSON.stringify(bare));
    expect(readManage(config).accounts[0]!.pmcc!.recognize).toBeNull();
  });
});

describe("pmccNet", () => {
  const p = { reconciled: true, net_cash: -1524, fees: -6.6, long: { quantity: 2 } };

  it("adds the linked orders' cash and fees to both legs at the marks, whole position", () => {
    expect(pmccNet(p, 8, 0.8)).toBeCloseTo(-90.6);
  });

  it("is unknown where the orders do not reconcile or a figure is missing", () => {
    expect(pmccNet({ ...p, reconciled: false }, 8, 0.8)).toBeNull();
    expect(pmccNet({ ...p, net_cash: null }, 8, 0.8)).toBeNull();
    expect(pmccNet({ ...p, fees: null }, 8, 0.8)).toBeNull();
    expect(pmccNet({ ...p, long: {} }, 8, 0.8)).toBeNull();
    expect(pmccNet(p, null, 0.8)).toBeNull();
    expect(pmccNet(p, 8, null)).toBeNull();
  });
});

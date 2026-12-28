import { afterEach, beforeEach, describe, expect, it } from "vitest";
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import type { ConsoleConfig } from "../src/config.js";
import { DEFAULTS, FIRST_PASS, PRICES_FROM, RETIRED_FROM, TESTS, readEarningsGuide } from "../src/readers/earningsGuide.js";
import { madeUpEarnings } from "./fixtures/earningsLedger.js";

/** Earnings' help tab: its rules from the settings file, and the module's own where the file leaves one out. */
let config: ConsoleConfig;
let done: () => void;
const file = () => path.join(config.paths.cherrypick, "config", "earnings.json");
const set = (over: object) => fs.writeFileSync(file(), JSON.stringify({ ...JSON.parse(fs.readFileSync(file(), "utf-8")), ...over }));
beforeEach(() => ({ config, done } = madeUpEarnings()));
afterEach(() => done());

describe("the strategies", () => {
  it("lists those that open in the page's order, a new one last and a retired one never", () => {
    set({ strategies: { _note: "x", zebra: {}, atm_calendar: {}, iron_fly: {}, expected_move_butterfly: {}, iron_condor: {} } });
    expect(readEarningsGuide(config).strategies.map((s) => s.strategy)).toEqual([
      "iron_condor",
      "iron_fly",
      "expected_move_butterfly",
      "zebra",
    ]);
    expect(readEarningsGuide(config).retired.map((r) => r.strategy)).toEqual(["atm_calendar", "double_calendar", "broken_wing_butterfly"]);
  });

  it("reads each one's target and stop from its settings, and the module's own where they give none", () => {
    set({
      strategies: {
        iron_condor: { profit_target_pct: 0.4, stop_loss_credit_multiple: 2.1, take_profit_width_frac: 0.3 },
        iron_fly: {},
        expected_move_butterfly: { take_profit_width_frac: 0.6, profit_target_pct: 0.1, stop_loss_credit_multiple: 3 },
      },
    });
    const [condor, fly, butterfly] = readEarningsGuide(config).strategies;
    expect(condor).toMatchObject({ targetPct: 40, stopPct: 110, widthPct: null, overnight: true });
    expect(fly).toMatchObject({ targetPct: 10, stopPct: 100 });
    expect(readEarningsGuide(config).contracts).toBe(1);
    expect(butterfly).toMatchObject({ targetPct: null, stopPct: null, widthPct: 60, overnight: false });
  });
});

describe("the clock", () => {
  it("moves the closing times three hours on a half day, and enters nothing", () => {
    expect(readEarningsGuide(config).clock).toEqual({
      firstPass: "06:30",
      prices: "09:30",
      exits: "09:40",
      normal: { expiryClose: "15:20", enter: { from: "15:35", to: "15:55" }, lastCheck: "15:40", close: "16:00" },
      half: { expiryClose: "12:20", enter: null, lastCheck: "12:40", close: "13:00" },
    });
  });

  it("follows the settings", () => {
    set({
      entry_scan_at: "",
      entry_window_start: "15:30",
      entry_window_end: "15:50",
      symbol_watch: { at: "07:15" },
      management: { exec_window_start: "09:50", expiry_close_time: "15:10" },
    });
    const { clock } = readEarningsGuide(config);
    expect(clock).toMatchObject({ firstPass: "07:15", exits: "09:50" });
    expect(clock.normal).toMatchObject({ expiryClose: "15:10", enter: { from: "15:30", to: "15:50" } });
    expect(clock.half.expiryClose).toBe("12:10");
    set({ symbol_watch: { enabled: false, at: "07:15" } });
    expect(readEarningsGuide(config).clock.firstPass).toBeNull();
  });
});

describe("the rest", () => {
  it("reads how a trade ends from the settings, else the module's own", () => {
    expect(readEarningsGuide(config).ends).toEqual({ sessions: 3, firstMorning: true, patience: 30, pinDollars: 1, pinMinutes: 60 });
    set({
      management: {
        hold_winners_max_days: 4,
        close_losers_first_morning: false,
        spread_gate_patience_minutes: 20,
        pin_guard_dollars: 2,
        pin_guard_window_minutes: 45,
      },
    });
    expect(readEarningsGuide(config).ends).toEqual({ sessions: 4, firstMorning: false, patience: 20, pinDollars: 2, pinMinutes: 45 });
  });

  it("gives a limit only where the strategies share it, the fly's own move apart", () => {
    const limits = (over: object) => ({ max_front_expiration_days: 9, min_expected_move_pct: 0.04, ...over });
    set({
      strategy_defaults: { min_price: 10 },
      strategies: {
        iron_condor: limits({}),
        iron_fly: { max_front_expiration_days: 9, min_expected_move_dollars: 0.9 },
        expected_move_butterfly: limits({}),
      },
    });
    expect(readEarningsGuide(config).screen).toMatchObject({ minPrice: 10, minMovePct: 4, flyMinDollars: 0.9, maxDays: 9 });
    set({ strategies: { iron_condor: limits({}), expected_move_butterfly: limits({ max_front_expiration_days: 5 }) } });
    expect(readEarningsGuide(config).screen).toMatchObject({ minMovePct: 4, flyMinDollars: null, maxDays: null });
  });

  it("lists the tests switched on, each at its own level", () => {
    set({
      symbol_screen: { avg_volume: "pass", winrate: "near_miss", iv_rv_ratio: "off" },
      strategy_defaults: {
        min_avg_volume: 1_500_000,
        min_winrate: 0.5,
        near_miss_min_winrate: 0.4,
        min_market_cap: 2e9,
        max_risk_per_trade_pct: 0.05,
      },
      strategies: { iron_condor: {}, iron_fly: { min_market_cap: 1e9 } },
    });
    const { more, riskPct } = readEarningsGuide(config).screen;
    expect(riskPct).toBe(5);
    expect(more).toEqual([
      { test: "avg_volume", min: 1_500_000 },
      { test: "winrate", min: 40 },
      { test: "market_cap", min: null },
      { test: "combined_option_volume", min: null },
    ]);
  });

  it("says when a strategy has a closing rule of its own", () => {
    set({ management: { hold_winners_max_days: 3, iron_fly: { _note: "x" }, atm_calendar: { pin_guard_dollars: 2 } } });
    expect(readEarningsGuide(config).ownRules).toBe(false);
    set({ management: { iron_fly: { hold_winners_max_days: 2 } } });
    expect(readEarningsGuide(config).ownRules).toBe(true);
  });

  it("says whether the live path is on", () => {
    expect(readEarningsGuide(config).live).toBe(false);
    set({ live: { enabled: "true" } });
    expect(readEarningsGuide(config).live).toBe(false);
    set({ live: { enabled: true, gate0_confirmed: " " } });
    expect(readEarningsGuide(config).live).toBe(false);
    set({ live: { enabled: true, gate0_confirmed: "someone, 2027-01-04" }, max_contracts_per_leg: 2 });
    expect(readEarningsGuide(config)).toMatchObject({ live: true, contracts: 2 });
  });

  it("names the strategies it knows, with no figure, where the file cannot be read", () => {
    fs.writeFileSync(file(), "{");
    const g = readEarningsGuide(config);
    expect(g).toMatchObject({ read: false, live: false, contracts: null, screen: { minPrice: null, maxDays: null, more: [] } });
    expect(g.strategies).toHaveLength(4);
    expect(g.strategies.every((s) => s.targetPct === null && s.stopPct === null && s.widthPct === null)).toBe(true);
    expect(g.clock.normal.expiryClose).toBe("15:20");
  });
});

const PACKAGES = path.resolve(__dirname, "..", "..", "..");
const module = spawnSync(
  "python",
  [
    "-c",
    `
import json
from datetime import datetime
from zoneinfo import ZoneInfo
from cherrypick.earnings import paper_loop as p, scanner as s, sizing as z, strat_test_harness as h
from cherrypick.earnings.strategies import expected_move_butterfly as fly
at = lambda hh, mm, day=21: p.phase_for(datetime(2027, 1, day, hh, mm, tzinfo=ZoneInfo("America/New_York")), {}, entry_done=False, forward_scan_done=False)
x = s.CREDIT_EXIT_DEFAULTS
defaults = {"target": x["profit_target_pct"], "stop": x["stop_loss_credit_multiple"], "width": fly.DEFAULTS["take_profit_width_frac"], "contracts": z.DEFAULTS["max_contracts_per_leg"]}
print(json.dumps({"defaults": defaults, "tests": s._SOFT_CRITERIA, "retired": h.STRAT_TEST_RETIRED, "first": [at(6, 29), at(6, 30)], "prices": [at(9, 29), at(9, 30)]}))
`,
  ],
  {
    encoding: "utf-8",
    timeout: 60_000,
    env: { ...process.env, PYTHONPATH: [path.join(PACKAGES, "core"), path.join(PACKAGES, "earnings", "src")].join(path.delimiter) },
  },
);

describe.skipIf(module.status !== 0)("the module's own times", () => {
  it("are the ones held here", () => {
    const said = JSON.parse(module.stdout) as { defaults: object; tests: string[]; retired: object; first: string[]; prices: string[] };
    expect(said.defaults).toEqual(DEFAULTS);
    expect(said.tests).toEqual(TESTS);
    expect(said.retired).toEqual(RETIRED_FROM);
    expect([FIRST_PASS, said.first]).toEqual(["06:30", ["off_hours", "forward_scan"]]);
    expect([PRICES_FROM, said.prices]).toEqual(["09:30", ["pre_open", "open_window"]]);
  });
});

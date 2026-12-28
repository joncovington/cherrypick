import type { EarningsGuide, EarningsGuideDay, EarningsGuideStrategy } from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { num } from "./db.js";
import {
  closesFirstMorning,
  CREDIT,
  EARNINGS_RULES,
  obj,
  policyOf,
  r2,
  readSettings,
  strategySettings,
  type Json,
} from "./earningsCommon.js";
import { clockOf, isClock, minutes } from "./earningsToday.js";

/**
 * Earnings' help tab: the rules its loop runs by, from the settings file, with the module's default where the file
 * leaves one out. No ledger and no result: how a strategy is doing belongs to the tabs this points at.
 */

/** The first session each retired strategy opened nothing (`strat_test_harness.STRAT_TEST_RETIRED`). */
export const RETIRED_FROM: Record<(typeof EARNINGS_RULES.retired)[number], string> = {
  atm_calendar: "2026-10-15",
  double_calendar: "2026-10-15",
  broken_wing_butterfly: "2026-10-26",
};
/** `paper_loop`: when the loop first passes over coming reports, and when it starts pricing what is held. */
export const FIRST_PASS = "06:30";
export const PRICES_FROM = "09:30";
const CLOSE = 16 * 60;
const ORDER = ["iron_condor", "iron_fly", "directional_credit_spread", "expected_move_butterfly"];

const percent = (v: number | null) => (v === null ? null : r2(v * 100));

function strategyOf(strategy: string, settings: Json): EarningsGuideStrategy {
  const own = strategySettings(strategy, settings);
  const credit = CREDIT.has(strategy);
  const multiple = num(own["stop_loss_credit_multiple"]);
  return {
    strategy,
    targetPct: credit ? percent(num(own["profit_target_pct"])) : null,
    stopPct: credit && multiple !== null ? percent(multiple - 1) : null,
    widthPct: credit ? null : percent(num(own["take_profit_width_frac"])),
    overnight: credit,
  };
}

/** The strategies that open, the known ones in the page's order; every known one where the file could not be read. */
function opening(settings: Json, read: boolean): string[] {
  const set = Object.keys(obj(settings["strategies"])).filter((s) => !s.startsWith("_") && !(s in RETIRED_FROM));
  return read ? [...ORDER.filter((s) => set.includes(s)), ...set.filter((s) => !ORDER.includes(s))] : ORDER;
}

/** The value every one of these strategies is set to, or null where they differ or one has none. */
function shared(strategies: readonly string[], settings: Json, key: string): number | null {
  const all = new Set(strategies.map((s) => num(strategySettings(s, settings)[key])));
  return all.size === 1 ? [...all][0]! : null;
}

export function readEarningsGuide(config: ConsoleConfig): EarningsGuide {
  const settings = readSettings(config);
  const read = Object.keys(settings).length > 0;
  const strategies = opening(settings, read);
  const credit = strategies.find((s) => CREDIT.has(s)) ?? "iron_condor";
  const watch = obj(settings["symbol_watch"]);
  const policy = (key: string, fallback: number) => num(policyOf(credit, settings, key)) ?? fallback;
  const time = (v: unknown, fallback: string) => (isClock(v) ? v : fallback);
  const expiry = time(policyOf(credit, settings, "expiry_close_time"), EARNINGS_RULES.expiryClose);
  const day = (early: number, enter: EarningsGuideDay["enter"]): EarningsGuideDay => ({
    expiryClose: clockOf(minutes(expiry) - early),
    enter,
    lastCheck: clockOf(CLOSE - early - EARNINGS_RULES.managementTail),
    close: clockOf(CLOSE - early),
  });
  return {
    read,
    live: obj(settings["live"])["enabled"] === true,
    contracts: num(settings["max_contracts_per_leg"]),
    strategies: strategies.map((s) => strategyOf(s, settings)),
    retired: EARNINGS_RULES.retired.map((strategy) => ({ strategy, from: RETIRED_FROM[strategy] })),
    clock: {
      firstPass: watch["enabled"] === false ? null : time(watch["at"], FIRST_PASS),
      prices: PRICES_FROM,
      exits: time(policyOf(credit, settings, "exec_window_start"), EARNINGS_RULES.exits),
      normal: day(0, {
        from: time(settings["entry_scan_at"] || settings["entry_window_start"], EARNINGS_RULES.scan),
        to: time(settings["entry_window_end"], EARNINGS_RULES.lastEntry),
      }),
      half: day(EARNINGS_RULES.halfDayShift, null),
    },
    ends: {
      sessions: policy("hold_winners_max_days", EARNINGS_RULES.holdDays),
      firstMorning: closesFirstMorning(credit, settings),
      patience: policy("spread_gate_patience_minutes", EARNINGS_RULES.spreadPatience),
      pinDollars: policy("pin_guard_dollars", EARNINGS_RULES.pinDollars),
      pinMinutes: policy("pin_guard_window_minutes", EARNINGS_RULES.pinWindow),
    },
    screen: {
      minPrice: shared(strategies, settings, "min_price"),
      minMovePct: percent(
        shared(
          strategies.filter((s) => s !== "iron_fly"),
          settings,
          "min_expected_move_pct",
        ),
      ),
      flyMinDollars: num(strategySettings("iron_fly", settings)["min_expected_move_dollars"]),
      maxDays: shared(strategies, settings, "max_front_expiration_days"),
    },
  };
}

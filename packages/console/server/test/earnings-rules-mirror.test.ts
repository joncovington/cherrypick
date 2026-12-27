/**
 * `EARNINGS_RULES` and `exitLimits` MIRROR the earnings module: the session cap and which strategies it
 * binds, the day's times, the retired strategies, and the gross at which a trade is stopped or taken.
 * The page draws them and the module acts on them, so they are held to one answer here. It skips,
 * visibly, where Python or the packages cannot be run.
 */
import { spawnSync } from "node:child_process";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { EARNINGS_RULES, exitLimits, sessionsBetween } from "../src/readers/earningsCommon.js";

const PACKAGES = path.resolve(__dirname, "..", "..", "..");
const RULES = `
import json
from datetime import date
from cherrypick.earnings import management as m, paper_loop as p, scanner, session_clock as s, strat_test_harness as h
d = m.POLICY_DEFAULTS
print(json.dumps({
    "holdDays": d["hold_winners_max_days"], "overnight": list(m.OVERNIGHT), "exits": d["exec_window_start"],
    "expiryClose": d["expiry_close_time"], "retired": list(h.STRAT_TEST_RETIRED), "scan": p.ENTRY_SCAN_AT,
    "midFrom": scanner.MID_EXIT_FROM, "lastEntry": p.ENTRY_WINDOW_END, "halfDayShift": s.for_date(date(2026, 12, 24)).shift,
}))
`;
// argv[1]: [gross dollars]; the module's verdict on a 1.32 credit, and on a two-lot 2.30 debit fly five wide.
const VERDICTS = `
import json, sys
from cherrypick.earnings import scanner
from cherrypick.earnings.strategies import expected_move_butterfly as fly
legs = json.dumps([{"symbol": "ZZZ   270122C%08d" % (k * 1000)} for k in (95, 100, 105)])
def credit(gross):
    cfg = {"profit_target_pct": 0.5, "stop_loss_credit_multiple": 1.5}
    return scanner.evaluate_credit_spread_exit(1.32, 1.32 - gross / 100, cfg).get("reason")
def debit(gross):
    scanner.compute_generic_exit_debit = lambda *a: -(2.30 + gross / 100)
    cfg = {"strategies": {fly.NAME: {"take_profit_width_frac": 0.5}}}
    return fly.evaluate_position({"legs_json": legs, "quantity": 2}, {}, cfg).get("reason")
q = json.loads(sys.argv[1])
print(json.dumps({"credit": [credit(g) for g in q["credit"]], "debit": [debit(g) for g in q["debit"]]}))
`;

// argv[1]: [entry day, day read] pairs; the module's own count.
const SPANS = `
import json, sys
from datetime import datetime
from zoneinfo import ZoneInfo
from cherrypick.earnings import db_paper
at = lambda d: datetime.fromisoformat(d + "T12:00").replace(tzinfo=ZoneInfo("America/New_York")).timestamp()
pairs = json.loads(sys.argv[1])
print(json.dumps({"spans": [db_paper.session_span(at(a), at(b)) for a, b in pairs]}))
`;

function python(program: string, ...args: string[]): Record<string, unknown> | undefined {
  const out = spawnSync("python", ["-c", program, ...args], {
    encoding: "utf-8",
    timeout: 60_000,
    env: { ...process.env, PYTHONPATH: [path.join(PACKAGES, "core"), path.join(PACKAGES, "earnings", "src")].join(path.delimiter) },
  });
  if (out.status !== 0 || typeof out.stdout !== "string") return undefined;
  return JSON.parse(out.stdout) as Record<string, unknown>;
}

const rules = python(RULES);

describe.skipIf(rules === undefined)("the console's copy of earnings' rules", () => {
  it("holds the module's own values", () => {
    expect(rules).toEqual(EARNINGS_RULES);
  });

  it("counts the sessions held as the module does, weekends and holidays included", () => {
    const pairs: Array<[string, string]> = [
      ["2027-01-14", "2027-01-14"],
      ["2027-01-14", "2027-01-15"],
      ["2027-01-15", "2027-01-16"],
      ["2027-01-15", "2027-01-18"],
      ["2027-01-15", "2027-01-19"],
      ["2027-01-15", "2027-01-20"],
      ["2027-01-15", "2027-01-23"],
    ];
    const cal = { available: true, holidays: ["2027-01-18"], earlyCloses: [] };
    expect(python(SPANS, JSON.stringify(pairs))).toEqual({ spans: pairs.map(([a, b]) => sessionsBetween(a, b, cal)) });
  });

  it("puts the stop and the target where the module closes, and not a dollar before", () => {
    const c = exitLimits("iron_condor", 132, 1, [], { profit_target_pct: 0.5, stop_loss_credit_multiple: 1.5 });
    const f = exitLimits("expected_move_butterfly", -230, 2, [95, 100, 105], { take_profit_width_frac: 0.5 });
    const got = python(
      VERDICTS,
      JSON.stringify({ credit: [c.target! + 1, c.target! - 1, c.stop! + 1, c.stop! - 1], debit: [f.target! + 1, f.target! - 1, -229] }),
    );
    expect(got).toEqual({ credit: ["profit_target", null, null, "stop_loss"], debit: ["profit_target", null, null] });
  });
});

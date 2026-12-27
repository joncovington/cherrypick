/**
 * `EARNINGS_RULES` and `exitLimits` MIRROR the earnings module: the session cap and which strategies it
 * binds, the day's times, the retired strategies, and the gross at which a trade is stopped or taken.
 * The page draws them and the module acts on them, so they are held to one answer here. It skips,
 * visibly, where Python or the packages cannot be run.
 */
import { spawnSync } from "node:child_process";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { breakevenArmed, checkOwed, endsOf, patienceMinutes } from "../src/readers/earningsPositions.js";
import { EARNINGS_RULES, exitLimits, sessionsBetween } from "../src/readers/earningsCommon.js";

const PACKAGES = path.resolve(__dirname, "..", "..", "..");
const RULES = `
import inspect, json, re
from datetime import date
from cherrypick.earnings import management as m, paper_loop as p, scanner, session_clock as s, strat_test_harness as h
d = m.POLICY_DEFAULTS
print(json.dumps({
    "holdDays": d["hold_winners_max_days"], "overnight": list(m.OVERNIGHT), "exits": d["exec_window_start"],
    "expiryClose": d["expiry_close_time"], "retired": list(h.STRAT_TEST_RETIRED), "scan": p.ENTRY_SCAN_AT,
    "spreadPatience": d["spread_gate_patience_minutes"], "pinDollars": d["pin_guard_dollars"],
    "pinWindow": d["pin_guard_window_minutes"], "managementTail": s.MANAGEMENT_END_BEFORE_CLOSE,
    "widestLeg": d["max_leg_spread_pct"], "perCheck": int(re.search(r'"max_executions_per_tick", (\\d+)', inspect.getsource(p.manage)).group(1)),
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

// argv[1]: [[session, "HH:MM", gross dollars]] on a 1.32 credit; whether each alone arms the breakeven copy.
const ARMS = `
import json, sys
from datetime import datetime, time
from zoneinfo import ZoneInfo
from cherrypick.earnings import exit_arm as x
def armed(day, hhmm, gross):
    at = datetime.fromisoformat(day + "T" + hhmm).replace(tzinfo=ZoneInfo("America/New_York")).timestamp()
    if not x.executable(day, at, "2027-01-20", time(9, 40)):
        return False
    share = x.share_of_credit(132.0, 132.0 - gross)
    return x.trail_state([share, 1.0], 0.5, 0.0)["armed_at"] is not None
print(json.dumps({"armed": [armed(*m) for m in json.loads(sys.argv[1])]}))
`;

// argv[1]: one session's events as ["HH:MM", gate, reason]; the wait at 11:00 and whether the first check is owed.
const PASSES = `
import json, sys
from datetime import datetime
from zoneinfo import ZoneInfo
from cherrypick.earnings import management as m
at = lambda t: datetime.fromisoformat("2027-01-21T" + t).replace(tzinfo=ZoneInfo("America/New_York"))
out = []
for events in json.loads(sys.argv[1]):
    rows = [{"occurred_at": at(t).timestamp(), "gate": g, "reason": r} for t, g, r in events]
    out.append([m.spread_patience_spent(rows, {"spread_gate_patience_minutes": 0}, at("11:00")),
                m.first_check_pending(rows, m.POLICY_DEFAULTS, at("11:00"))])
print(json.dumps({"passes": out}))
`;

// argv[1]: [day, "HH:MM", dollars from a sold strike]; whether the module closes on it.
const PINS = `
import json, sys
from datetime import datetime
from zoneinfo import ZoneInfo
from cherrypick.earnings import management as m
def pinned(day, hhmm, off):
    now = datetime.fromisoformat(day + "T" + hhmm).replace(tzinfo=ZoneInfo("America/New_York"))
    legs = [{"symbol": "ZZZ   %sC00100000" % day[2:].replace("-", ""), "action": "Sell to Open"}]
    return bool(m._pin_risk({"expiration": day}, legs, 100 + off, m.POLICY_DEFAULTS, now))
print(json.dumps({"pins": [pinned(*q) for q in json.loads(sys.argv[1])]}))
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

  it("arms the breakeven copy where the module does", () => {
    const marks: Array<[string, string, number]> = [
      ["2027-01-21", "09:40", 33],
      ["2027-01-21", "09:40", 32.5],
      ["2027-01-21", "09:39", 60],
      ["2027-01-20", "15:50", 60],
      ["2027-01-22", "15:59", 90],
    ];
    const got = marks.map(([session, time, gross]) => breakevenArmed([{ session, time, gross }], "2027-01-20", 66, EARNINGS_RULES.exits));
    expect(python(ARMS, JSON.stringify(marks))).toEqual({ armed: got });
    expect(got).toEqual([true, false, false, false, true]);
  });

  it("counts a wait, and owes the first check, as the module does", () => {
    type E = [string, string | null, string];
    const sessions: E[][] = [
      [],
      [["09:39", null, "working"]],
      [["09:40", null, "working"]],
      [["10:00", null, "unpriceable"]],
      [
        ["10:15", "spread_too_wide", "stop_loss"],
        ["10:30", "tick_execution_cap", "stop_loss"],
        ["10:45", "spread_too_wide", "stop_loss"],
      ],
    ];
    const sec = (t: string) => Date.parse(`2027-01-21T${t}:00-05:00`) / 1000;
    const got = sessions.map((es) => [
      patienceMinutes(
        es.map(([t, gate]) => ({ at: sec(t), gate })),
        sec("11:00"),
      ),
      checkOwed(
        es.map(([time, gate, reason]) => ({ time, gate, reason })),
        "09:40",
      ),
    ]);
    expect(python(PASSES, JSON.stringify(sessions))).toEqual({ passes: got });
    expect(got.at(-1)).toEqual([45, true]);
  });

  it("opens the window near a sold strike when the module does, a half day included", () => {
    const cal = { available: true, holidays: [], earlyCloses: ["2026-12-24"] };
    const pin = (day: string) =>
      endsOf({ strategy: "expected_move_butterfly", entered: null, sessionCap: null, expiration: day }, {}, cal).pin!;
    const before = (t: string) => `${String(Number(t.slice(0, 2)) - 1).padStart(2, "0")}:59`;
    const asked = ["2027-01-22", "2026-12-24"].flatMap((day) => {
      const p = pin(day);
      return [
        [day, p.time, p.dollars],
        [day, before(p.time), p.dollars],
        [day, p.time, p.dollars + 0.01],
      ];
    });
    expect(python(PINS, JSON.stringify(asked))).toEqual({ pins: [true, false, false, true, false, false] });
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

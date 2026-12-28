import { describe, expect, it } from "vitest";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import type { ReactElement } from "react";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { BridgedResult, EarningsChanges, EarningsGuide, EarningsRecord, StudiesBoard } from "@console/shared";
import {
  EXAMPLE,
  changeSays,
  changesFinding,
  clockRows,
  endRows,
  exampleLimits,
  foundLead,
  recordFinding,
  screenRows,
  shareOf,
  studyFindings,
  tabsByGroup,
  worthAt,
} from "../src/lib/earningsGuide";
import { EARNINGS_SLIDES } from "../src/lightbox/navGroups";
import {
  ApartCard,
  EndsCard,
  ExampleCard,
  FoundCard,
  HelpBody,
  StrategiesCard,
  TabsCard,
  TestingCard,
  findings,
} from "../src/pages/Earnings/EarningsHelp";

/** Earnings' help tab on the made-up states `pnpm state-preview` draws. */
const state = (name: string) => {
  const { api } = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "tools", "states", `${name}.json`), "utf-8")) as {
    api: Record<string, unknown>;
  };
  return {
    g: api["/api/earnings/guide"] as EarningsGuide,
    studies: api["/api/backtest/studies"] as BridgedResult<StudiesBoard>,
    record: api["/api/earnings/record"] as EarningsRecord,
    changes: api["/api/earnings/changes"] as EarningsChanges,
  };
};
const { g, studies, record, changes } = state("earnings-help");
const unread = state("earnings-help-unread");
const ok = <T,>(data: T) => ({ data, failed: null });
const OUT = { data: undefined, failed: null };
const html = (el: ReactElement) => renderToString(<MemoryRouter>{el}</MemoryRouter>).replace(/<!--\s*-->/g, "");
const text = (el: ReactElement) =>
  html(el)
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ");

describe("the made-up trade", () => {
  it("adds up from the legs to the net", () => {
    const e = EXAMPLE;
    expect([e.entry, e.exit, e.gross, e.net]).toEqual([142, -58, 84, 72.48]);
    expect(e.gross - e.fees - e.settlement - e.slippage).toBeCloseTo(e.net, 6);
    expect([worthAt(100), worthAt(94), worthAt(106), worthAt(50), worthAt(200)]).toEqual([142, 142, 142, -358, -358]);
    expect(e.shape.even.map((p) => Math.abs(worthAt(p)))).toEqual([0, 0]);
  });

  it("draws each cost as money out, and closes at the target the settings hold", () => {
    const s = text(<ExampleCard g={g} />);
    expect(s).toMatch(/Fees -\$5\.12 Settlement fees \$0\.00 Slippage -\$6\.40 Net \+\$72\.48/);
    expect(s).toContain("$71 or less");
    expect(s).toContain("$213 or more");
    expect(s).toContain("That is within the $71 it may cost, so it closes.");
    expect(exampleLimits({ strategies: [{ ...g.strategies[0]!, targetPct: 25, stopPct: 100 }] })).toEqual({ target: 106.5, stop: 284 });
  });

  it("does not say it met a target it missed, or one it was not told", () => {
    const at = (targetPct: number | null) => text(<ExampleCard g={{ ...g, strategies: [{ ...g.strategies[0]!, targetPct }] }} />);
    expect(at(80)).not.toContain("so it closes");
    expect(at(80)).toContain("The settings would hold it for $28.40 or less");
    expect(at(null)).toContain("Target, buy back at n/r");
    expect(at(null)).not.toContain("so it closes");
  });
});

describe("what the tests have found", () => {
  const rows = studies.data!.rows;
  it("takes each verdict from the register, and leaves out a study it does not hold", () => {
    expect(studyFindings(rows).map((f) => [f.word, f.tone])).toEqual([
      ["failed", "bad"],
      ["passed", "good"],
      ["failed", "bad"],
      ["provisional", ""],
      ["no verdict", ""],
    ]);
    expect(studyFindings([{ study: "item31", status: "passed", provisional: true }])[0]).toMatchObject({ word: "provisional", tone: "" });
    expect(studyFindings(rows.slice(0, 1)).map((f) => f.study)).toEqual(["item31"]);
  });

  it("reads paper's own record from the strategies still trading", () => {
    const share = (arm: string, range: [number, number] | null) => ({ ...record.shares[0]!, arm, range });
    const arms = [
      { ...record.arms[0]!, arm: "a", retired: false },
      { ...record.arms[0]!, arm: "old", retired: true },
    ];
    const word = (...shares: Array<ReturnType<typeof share>>) => recordFinding({ error: null, arms, shares });
    expect(word(share("a", [-1, 1]), share("old", [-3, -1])).word).toBe("still open");
    expect(word(share("a", [-3, -1]))).toMatchObject({ word: "1 of 1 below zero", tone: "bad" });
    expect(word(share("a", [1, 3]), share("b", [-3, -1]))).toMatchObject({ word: "1 of 2 above zero", tone: "good" });
    expect(recordFinding({ error: "no", arms, shares: [] }).word).toBe("not read");
  });

  it("counts the set-apart tests that are done", () => {
    const c = (...statuses: Array<"pending" | "pass" | "fail">) =>
      changesFinding({ error: null, changes: statuses.map((status) => ({ ...changes.changes[0]!, status })) });
    expect(c("pending", "pending").word).toBe("not scored");
    expect(c("pending", "fail")).toMatchObject({ word: "1 of 2 failed", tone: "bad" });
    expect(c("pass", "fail")).toMatchObject({ word: "1 of 2 passed", tone: "good" });
    expect(c().word).toBe("none running");
  });

  it("says no edge only while nothing has passed", () => {
    const found = studyFindings(rows);
    expect(foundLead(found)).toMatchObject({ value: "1", unit: "of 5 passed" });
    expect(foundLead(found.filter((f) => f.tone !== "good")).value).toBe("No edge shown");
  });

  it("waits for every read, and says which could not be made", () => {
    expect(findings(ok(studies), OUT, ok(changes))).toBeNull();
    expect(html(<FoundCard f={null} />)).toContain("loading");
    const f = findings(ok(unread.studies), { data: undefined, failed: "gone" }, ok(changes))!;
    const s = text(<FoundCard f={f} />);
    expect(s).toContain("studies not read");
    expect(s).toContain("the studies could not be read");
    expect(s).not.toContain("No study");
    expect(s).not.toContain("No edge shown");
    expect(s).toContain("Paper's own record not read");
  });

  it("says a register that was read holds no study of these rules", () => {
    const none = { ok: true, data: { rows: [], unregistered: [] }, error: null };
    expect(text(<FoundCard f={findings(ok(none), ok(record), ok(changes))} />)).toContain("No study here");
  });

  it("opens each study", () => {
    expect(html(<FoundCard f={findings(ok(studies), ok(record), ok(changes))} />)).toContain('href="/backtest/studies?study=item31"');
  });
});

describe("the rules", () => {
  it("puts a share in words", () => {
    expect([50, 25, 40, 100].map((p) => shareOf(p, "the credit"))).toEqual([
      "half the credit",
      "a quarter of the credit",
      "40% of the credit",
      "all of the credit",
    ]);
  });

  it("gives each strategy its own target and stop", () => {
    const s = text(<StrategiesCard g={g} />);
    expect(s).toContain("The four strategies");
    expect(s).toContain("4 opening, 3 retired");
    expect(s).toMatch(/Iron fly .*40% of the credit half the credit .*Credit spread/);
    expect(s).toMatch(/Butterfly .*worth half its width none/);
    const odd = { ...g, strategies: [{ ...g.strategies[0]!, strategy: "zebra_spread" }] };
    expect(text(<StrategiesCard g={odd} />)).toMatch(/The one strategy .*Its question is not written here yet/);
  });

  it("keeps the module's order, and one answer only where the strategies share it", () => {
    const rows = endRows(g);
    expect(rows.map((r) => r.n)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, null, null]);
    expect(rows.map((r) => r.name).slice(4, 8)).toEqual(["At target", "At stop", "Third session", "Losing the first morning"]);
    expect(rows[4]).toMatchObject({ credit: "each its own", pays: "worth half its width" });
    expect(rows[5]).toMatchObject({ credit: "half the credit lost", pays: "no stop" });
    expect(rows[0]!.says).toBe("3:20 PM on the day any leg expires, whatever it has made. 12:20 PM on a half day.");
    expect(endRows({ ...g, strategies: g.strategies.filter((s) => s.strategy !== "iron_fly") })[4]!.credit).toBe("half the credit made");
    const other = endRows({ ...g, ends: { sessions: 2, firstMorning: false, patience: 10, pinDollars: 2, pinMinutes: 45 } });
    expect(other[6]!.name).toBe("Second session");
    expect(other[7]!.credit).toBe("does not apply");
    expect(other[8]!.pays).toBe("waits up to 10 min");
    expect(other[1]!.says).toBe("In the last 45 minutes of expiry day, the price is within $2 of a strike it sold.");
    expect(text(<EndsCard g={unread.g} />)).toMatch(/It has made enough\. n\/r n\/r/);
  });

  it("sets a half day beside a normal one", () => {
    const rows = clockRows(g);
    expect(rows[0]).toMatchObject({ normal: "~6:30 AM", half: "~6:30 AM" });
    expect(rows.find((r) => r.name === "Screen and enter")).toMatchObject({ normal: "3:35–3:55 PM", half: "none" });
    expect(rows.find((r) => r.name === "Exits stop")).toMatchObject({ normal: "3:35 PM", half: "12:40 PM" });
    const late = { ...g.clock, normal: { ...g.clock.normal, enter: { from: "15:45", to: "15:55" } } };
    expect(clockRows({ clock: late }).find((r) => r.name === "Exits stop")!.normal).toBe("3:40 PM");
    expect(clockRows({ clock: { ...g.clock, firstPass: null } })).toHaveLength(rows.length - 1);
  });

  it("gives the screen's limits, or says they are set per strategy", () => {
    const of = (s: EarningsGuide) => Object.fromEntries(screenRows(s));
    expect(of(g)).toMatchObject({
      Price: "$10 or more",
      "Expected move": "4% or more; the fly asks $0.90 or more",
      "Nearest expiry": "Within 9 days",
    });
    const apart = { ...g.screen, minPrice: null, minMovePct: null, maxDays: null };
    expect(of({ ...g, screen: apart })).toMatchObject({ Price: "Set per strategy", "Nearest expiry": "Set per strategy" });
    expect(of(unread.g)).toMatchObject({ Price: null, "Expected move": null, "Nearest expiry": null, Risk: null });
  });

  it("lists the tests the settings switch on, and no other", () => {
    const of = Object.fromEntries(screenRows(g));
    expect(of).toMatchObject({
      "Shares traded": "1,500,000 a day or more",
      "Company size": "$2 billion or more",
      "Options traded": "Set per strategy",
      Risk: "One contract may lose 5% of the paper account at most",
    });
    expect(of).not.toHaveProperty("Past reports");
    expect(of).not.toHaveProperty("Option prices");
  });

  it("warns where a strategy has a rule of its own", () => {
    expect(text(<EndsCard g={g} />)).toContain("a strategy has its own");
    expect(text(<EndsCard g={{ ...g, ownRules: false }} />)).not.toContain("a strategy has its own");
  });

  it("says what each set-apart arm changes", () => {
    const c = (kind: "filter" | "exit", rule: string, strategy: string, targetPct: number | null = 50) =>
      changeSays({ kind, rule, strategy, rules: { ...changes.changes[0]!.rules, targetPct } });
    expect(c("filter", "filter", "iron_condor")).toContain("options look cheap");
    expect(c("filter", "filter", "iron_fly")).not.toContain("cheap");
    expect(c("exit", "protect-breakeven", "iron_condor")).toContain("made a quarter of the credit");
    expect(c("exit", "protect-breakeven", "iron_condor", null)).toContain("made half its target");
    expect(c("exit", "hold-3", "expected_move_butterfly")).toBe("Closes once 3 sessions have passed, whatever it has made.");
    expect(c("exit", "new-rule", "iron_fly")).toBe("New rule.");
  });
});

const PACKAGES = path.resolve(__dirname, "..", "..", "..");
const order = spawnSync(
  "python",
  [
    "-c",
    `
import inspect, json, re
from cherrypick.earnings import management as m, scanner as s
body = inspect.getsource(m.evaluate).split('"""')[2]
body = body.replace("_strategy_verdict(", inspect.getsource(s.evaluate_credit_spread_exit), 1)
known = {"expiry_close", "pin_risk", "entry_session", "assignment_risk", "profit_target", "stop_loss", "max_hold", "pead_loser"}
print(json.dumps([w for w in re.findall(r'"([a-z_]+)"', body) if w in known]))
`,
  ],
  {
    encoding: "utf-8",
    timeout: 60_000,
    env: { ...process.env, PYTHONPATH: [path.join(PACKAGES, "core"), path.join(PACKAGES, "earnings", "src")].join(path.delimiter) },
  },
);

describe.skipIf(order.status !== 0)("the order of the rules", () => {
  it("is the one the module tries them in", () => {
    expect(endRows(g).flatMap((r) => r.reason ?? [])).toEqual(JSON.parse(order.stdout));
  });
});

describe("the page", () => {
  it("gives every tab of the rail one question", () => {
    const tabs = tabsByGroup().flatMap((t) => t.tabs);
    expect(tabs.map((t) => t.id).sort()).toEqual(EARNINGS_SLIDES.map((s) => s.id).sort());
    expect(new Set(tabs.map((t) => t.answers)).size).toBe(tabs.length);
    expect(html(<TabsCard />)).toContain('href="/earnings/decisions"');
  });

  it("says what the live path is doing", () => {
    expect(text(<TestingCard g={g} />)).toContain("live path: rehearsal only");
    expect(text(<TestingCard g={{ ...g, live: false }} />)).toContain("live path: off");
    const s = text(<TestingCard g={unread.g} />);
    expect(s).toContain("live path: not read");
    expect(s).toContain("settings not read");
    expect(s).toContain("Size n/r");
  });

  it("tells the set-apart tests not read from none, and from still loading", () => {
    expect(text(<ApartCard x={changes} failed={null} />)).toContain("judged once, at 70 reports");
    expect(text(<ApartCard x={{ ...changes, changes: [], trials: [] }} failed={null} />)).toContain("none yet");
    expect(text(<ApartCard x={undefined} failed="gone" />)).toContain("could not be read: gone");
    expect(html(<ApartCard x={undefined} failed={null} />)).toContain("loading");
  });

  it("keeps the tabs and the words when the rules cannot be read", () => {
    const s = text(<HelpBody g={undefined} failed="gone" found={null} changes={OUT} />);
    expect(s).toContain("the rules could not be read: gone");
    expect(s).toContain("Every tab, by the question it answers");
    expect(s).not.toContain("How a trade ends");
  });
});

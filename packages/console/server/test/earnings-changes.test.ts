import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import type { ConsoleConfig } from "../src/config.js";
import { readEarningsChanges, setEarningsChangesCaller } from "../src/readers/earningsChanges.js";
import { NOW, madeUpEarnings } from "./fixtures/earningsLedger.js";

/** The changes read: the module's own pairs and verdicts under the console's names, and the ended trials
 *  from the ledger. */
let config: ConsoleConfig;
let done: () => void;
let asked: string[][] = [];

const side = (order_id: string, net: number, exit_reason = "profit_target") => ({ order_id, net, exit_reason, closed: "2027-01-05" });
const pair = (n: number, net: number) => ({
  symbol: `ZZ${n}`,
  session: "2027-01-04",
  changed: n < 8,
  control: side(`c${n}`, net),
  arm: n < 8 ? null : side(`filtered-c${n}`, net - 1),
  difference: n < 8 ? -net : -1,
});
const printed = (over: Record<string, unknown> = {}) => ({
  arm: "filtered:iron_condor",
  kind: "filter",
  rule: "filter",
  strategy: "iron_condor",
  start: "2026-12-21",
  changed: { pairs: 8, difference: 80.4 },
  same: { pairs: 2, difference: -2 },
  difference: 78.4,
  interval: [-10, 200],
  no_copy: 2,
  open_pairs: 1,
  ror_pct: { control: -3.5, arm: 1.25 },
  tests: { effect: true, return: true },
  events: 12,
  status: "pending",
  pairs: Array.from({ length: 10 }, (_, n) => pair(n, -10.05)),
  ...over,
});
const answer = (json: Record<string, unknown> | null, error: string | null = null) =>
  setEarningsChangesCaller((argv) => {
    asked.push(argv);
    return { ok: error === null, json, error };
  });

beforeEach(() => {
  ({ config, done } = madeUpEarnings());
  asked = [];
  answer({ ok: true, needed: 70, changes: [printed()] });
});
afterEach(() => {
  setEarningsChangesCaller();
  done();
});

describe("the changes under test", () => {
  it("asks the module about this console's own paper ledger", async () => {
    await readEarningsChanges(config, NOW);
    expect(asked).toEqual([["--db", path.join(config.paths.earningsDir, "paper_trades.db")]]);
  });

  it("passes the module's figures on unchanged, a left-out trade with no copy", async () => {
    const x = await readEarningsChanges(config, NOW);
    expect(x).toMatchObject({ error: null, needed: 70 });
    const c = x.changes[0]!;
    expect(c).toMatchObject({
      changed: { pairs: 8, difference: 80.4 },
      same: { pairs: 2, difference: -2 },
      difference: 78.4,
      interval: [-10, 200],
      noCopy: 2,
      openPairs: 1,
      perHundred: { original: -3.5, copy: 1.25 },
      reports: 12,
      status: "pending",
    });
    expect(c.pairs[0]).toMatchObject({ copy: null, original: { orderId: "c0", net: -10.05 }, difference: 10.05 });
    expect(c.pairs[9]!.copy).toMatchObject({ orderId: "filtered-c9", net: -11.05 });
  });

  it("adds up what it does not list, so the shown pairs, the rest and the same ones make the total", async () => {
    const c = (await readEarningsChanges(config, NOW)).changes[0]!;
    expect(c.originals).toBe(-80.4);
    expect(c.rest).toEqual({ pairs: 2, difference: 20.1 });
    expect(c.nets!.original).toBeCloseTo(
      c.pairs.reduce((n, p) => n + p.original.net, 0),
      6,
    );
    expect(Math.round((c.nets!.original + c.difference!) * 100)).toBe(Math.round(c.nets!.copy * 100));
    const shown = c.pairs.filter((p) => p.changed).slice(0, 6);
    expect(shown.reduce((n, p) => n + p.difference, 0) + c.rest.difference + c.same.difference).toBeCloseTo(c.difference!, 6);
  });

  it("reads a strategy's exits from the settings, and says nothing it does not find there", async () => {
    answer({
      ok: true,
      needed: 70,
      changes: [
        printed(),
        printed({ arm: "exit:hold-3:expected_move_butterfly", kind: "exit", rule: "hold-3", strategy: "expected_move_butterfly" }),
      ],
    });
    const file = path.join(config.paths.cherrypick, "config", "earnings.json");
    const settings = {
      strategy_defaults: { stop_loss_credit_multiple: 1.5 },
      strategies: { iron_condor: { profit_target_pct: 0.35 }, expected_move_butterfly: { take_profit_width_frac: 0.5 } },
      management: { hold_winners_max_days: 4 },
    };
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, JSON.stringify(settings));
    let rules = (await readEarningsChanges(config, NOW)).changes.map((c) => c.rules);
    expect(rules).toEqual([
      { targetPct: 35, stopPct: 50, widthPct: null, sessions: 4, firstMorning: true },
      { targetPct: null, stopPct: null, widthPct: 50, sessions: null, firstMorning: false },
    ]);
    fs.writeFileSync(file, "{}");
    rules = (await readEarningsChanges(config, NOW)).changes.map((c) => c.rules);
    expect(rules[0]).toEqual({ targetPct: null, stopPct: null, widthPct: null, sessions: 3, firstMorning: true });
    fs.writeFileSync(file, JSON.stringify({ management: { iron_condor: { close_losers_first_morning: false } } }));
    rules = (await readEarningsChanges(config, NOW)).changes.map((c) => c.rules);
    expect(rules[0]!.firstMorning).toBe(false);
  });

  it("says why when the module could not be asked, and still lists the trials", async () => {
    answer(null, "not installed");
    const x = await readEarningsChanges(config, NOW);
    expect(x).toMatchObject({ error: "not installed", changes: [] });
    expect(x.trials).toHaveLength(1);
    answer({ ok: false });
    expect((await readEarningsChanges(config, NOW)).error).toBe("the changes read gave nothing");
  });
});

describe("the ended trials", () => {
  it("each has its own net and dates, and no other arm is one", async () => {
    const { trials } = await readEarningsChanges(config, NOW);
    // 4000 less 5 to open and 6 to close.
    expect(trials).toEqual([
      {
        arm: "advised:trial:iron_condor",
        strategy: "iron_condor",
        retired: false,
        first: "2026-12-01",
        last: "2026-12-02",
        trades: 1,
        net: 3989,
      },
    ]);
  });

  it("says there is no ledger yet, not that the module is missing", async () => {
    const empty = fs.mkdtempSync(path.join(os.tmpdir(), "no-ledger-"));
    const x = await readEarningsChanges({ ...config, paths: { ...config.paths, earningsDir: empty } }, NOW);
    expect(x).toMatchObject({ error: "no paper ledger yet", changes: [], trials: [] });
    fs.rmSync(empty, { recursive: true });
  });
});

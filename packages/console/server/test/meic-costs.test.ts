import { afterEach, beforeEach, describe, expect, it } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import type { MeicCostRecord, MeicCostSplitKey } from "@console/shared";
import { loadConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import { setFeeFillSource } from "../src/readers/meicFeeFill.js";
import { readMeicCostRecord } from "../src/readers/meicCosts.js";
import { readMeicRecord } from "../src/readers/meicRecord.js";

/** The costs tab's read: what each condor paid is counted once, what was never recorded is not a zero, and every card obeys every filter. */

const SCHEMA = fs.readFileSync(path.join(__dirname, "fixtures", "meic-ledger-schema.sql"), "utf-8");

interface Trade {
  id: string;
  arm: string;
  symbol: string;
  era: string;
  day: string;
  pnl: number;
  fees: number | null;
  settlement: number | null;
  slippage: number;
  mid: number | null;
  credit: number | null;
  at: string | null;
  width: number;
  reason: string;
}
const trade = (over: Partial<Trade> & Pick<Trade, "id">): Trade => ({
  arm: "mine",
  symbol: "SPX",
  era: "advisor",
  day: "2026-11-02",
  pnl: 160,
  fees: 7,
  settlement: 0,
  slippage: 4,
  mid: null,
  credit: 1.6,
  at: "14:30",
  width: 10,
  reason: "expired_settlement",
  ...over,
});
type Attempt = [arm: string, symbol: string, day: string, outcome: string];

function ledger(file: string, trades: Trade[], attempts: Attempt[]): void {
  const db = new Database(file);
  db.exec(SCHEMA);
  const put = db.prepare(
    `INSERT INTO ic_trades (ic_order_id, trade_date, arm, live_arm, symbol, era, status, exit_reason, pnl, fees, settlement_fees,
       slippage_dollars, entry_mid_at_submit, net_credit, quantity, dollar_multiplier, wing_width, entry_time, created_at, updated_at)
     VALUES (@id, @day, @tag, @arm, @symbol, @era, 'closed', @reason, @pnl, @fees, @settlement, @slippage, @mid, @credit, 1, 100, @width,
       @entry, @day, @day)`,
  );
  // The live ledger tags every row with the account and keeps the arm in a column of its own.
  const live = path.basename(file) === "meic_trades.db";
  for (const t of trades) put.run({ ...t, tag: live ? "live" : t.arm, entry: t.at === null ? null : `${t.day} ${t.at}:00-05:00` });
  const tried = db.prepare("INSERT INTO entry_attempts (ts, trade_date, arm, symbol, outcome) VALUES (?, ?, ?, ?, ?)");
  for (const [arm, symbol, day, outcome] of attempts) tried.run(day, day, arm, symbol, outcome);
  db.close();
}

function home(o: { paper?: Trade[]; live?: Trade[]; attempts?: Attempt[]; off?: string[] }) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "console-meic-costs-"));
  if (o.paper) ledger(path.join(dir, "paper_trades.db"), o.paper, o.attempts ?? []);
  if (o.live) ledger(path.join(dir, "meic_trades.db"), o.live, []);
  const risk = path.join(dir, "risk.json");
  const arms = ["mine", "other", "control", ...(o.off ?? [])];
  fs.writeFileSync(risk, JSON.stringify({ profiles: Object.fromEntries(arms.map((a) => [a, { enabled: !(o.off ?? []).includes(a) }])) }));
  const config = loadConfig();
  return { ...config, paths: { ...config.paths, cherrypick: dir, meicDir: dir, meicRiskConfig: risk } } as ReturnType<typeof loadConfig>;
}
const ALL = { symbol: null, profile: null, era: null };
const groups = (x: MeicCostRecord, key: MeicCostSplitKey) => x.splits.find((s) => s.key === key)!.groups;

beforeEach(() => setFeeFillSource(() => Promise.resolve({})));
afterEach(() => {
  setFeeFillSource();
  closePooledDbs();
});

describe("what a condor paid", () => {
  it("takes the settlement out of the recorded total once, and never the slippage", async () => {
    const x = await readMeicCostRecord(
      home({ paper: [trade({ id: "a", pnl: 100, fees: 12, settlement: 5, slippage: 4 }), trade({ id: "b" })] }),
      "paper",
      ALL,
    );
    expect(x.own).toMatchObject({ condors: 2, sessions: 1, credit: 320, gross: 260, fees: 14, settlement: 5, net: 241, unsplit: 0 });
    expect(x.own.costed).toEqual({ condors: 2, credit: 320, gross: 260, fees: 14, settlement: 5, slippage: 8 });
  });

  it("leaves a fee that was never split in the fees, and says how many", async () => {
    const early = trade({ id: "a", fees: 10, settlement: null, reason: "force_close_fomc" });
    const mixed = await readMeicCostRecord(home({ paper: [early, trade({ id: "b", fees: 12, settlement: 5 })] }), "paper", ALL);
    expect(mixed.own).toMatchObject({ fees: 17, settlement: 5, unsplit: 1 });
    const [group] = groups(mixed, "ending").filter((g) => g.key === "early");
    expect(group).toMatchObject({ fees: 10, settlement: null, unsplit: 1 });
  });

  it("reads a slippage of 0 as not recorded, unless it was measured", async () => {
    const paper = [trade({ id: "a", slippage: 0 }), trade({ id: "b", slippage: 6 })];
    const x = await readMeicCostRecord(home({ paper }), "paper", ALL);
    expect(x.own.condors).toBe(2);
    expect(x.own.costed).toMatchObject({ condors: 1, credit: 160, slippage: 6 });
    const only = await readMeicCostRecord(home({ paper: paper.slice(0, 1) }), "paper", ALL);
    expect(only.own.costed).toBeNull();
    const live = await readMeicCostRecord(home({ live: [trade({ id: "c", slippage: 0, mid: 1.6 })] }), "live", { ...ALL, profile: "mine" });
    expect(live.own.costed).toMatchObject({ condors: 1, slippage: 0 });
  });

  it("has no sum over a condor that recorded no fees or no credit", async () => {
    const x = await readMeicCostRecord(
      home({ paper: [trade({ id: "a", fees: null }), trade({ id: "b" }), trade({ id: "c", credit: null })] }),
      "paper",
      ALL,
    );
    expect(x.own).toMatchObject({ fees: null, net: null, credit: null });
    expect(x.own.costed!.condors).toBe(1);
  });
});

describe("the groups", () => {
  it("add up to the scope, in reading order, a credit on an edge in the group above it", async () => {
    const paper = [49, 50, 99, 100, 150, 199, 200, null].map((c, i) =>
      trade({ id: String(i), credit: c === null ? null : c / 100, width: [2, 10, 5][i % 3]!, at: ["9:59", "10:00", null][i % 3]! }),
    );
    const x = await readMeicCostRecord(home({ paper }), "paper", ALL);
    expect(groups(x, "credit").map((g) => [g.key, g.condors])).toEqual([
      ["50", 1],
      ["100", 2],
      ["150", 1],
      ["200", 2],
      ["over", 1],
      ["none", 1],
    ]);
    expect(groups(x, "width").map((g) => g.key)).toEqual(["2", "5", "10"]);
    for (const s of x.splits) expect(s.groups.reduce((t, g) => t + g.condors, 0)).toBe(8);
  });
});

/** One condor of each kind that a filter has to keep out, told apart by its fees. */
const KINDS = [
  trade({ id: "a", fees: 1 }),
  trade({ id: "b", fees: 10, arm: "other" }),
  trade({ id: "c", fees: 100, symbol: "XSP" }),
  trade({ id: "d", fees: 1000, era: "sample", day: "2026-08-10" }),
  trade({ id: "e", fees: 10_000, arm: "control" }),
  trade({ id: "f", fees: 100_000, arm: "advised:past" }),
  trade({ id: "g", fees: 1_000_000, at: "13:59" }),
];

describe("the filters", () => {
  const read = (over: Partial<typeof ALL>) => readMeicCostRecord(home({ paper: KINDS }), "paper", { ...ALL, ...over });
  it("reach the credit, the groups and the comparison", async () => {
    const seen = async (over: Partial<typeof ALL>) => {
      const x = await read(over);
      for (const s of x.splits) expect(s.groups.reduce((t, g) => t + (g.fees ?? 0), 0)).toBe(x.own.fees);
      return [x.own.fees, x.compare.paper.fees];
    };
    expect(await seen({})).toEqual([1_000_111, 11]);
    expect(await seen({ profile: "other" })).toEqual([10, 10]);
    expect(await seen({ profile: "control" })).toEqual([10_000, 10_000]);
    expect(await seen({ symbol: "XSP" })).toEqual([100, 100]);
    expect(await seen({ era: "sample" })).toEqual([1000, 1000]);
  });

  it("leave every arm in the list whichever is picked, the best a condor first", async () => {
    const x = await read({ profile: "other" });
    expect(x.arms.map((a) => a.arm)).toEqual(["other", "control", "advised:past", "mine"]);
    expect(x.arms.map((a) => a.group)).toEqual([null, "control", "advised", null]);
    expect(x.pooled).toBe(4);
  });

  it("agree with the performance tab's net for every arm", async () => {
    const config = home({ paper: KINDS });
    const [mine, theirs] = [await readMeicCostRecord(config, "paper", ALL), await readMeicRecord(config, "paper", ALL)];
    expect(mine.own.net).toBe(theirs.own.net);
    expect(mine.arms.map((a) => [a.arm, a.net])).toEqual(theirs.arms.map((a) => [a.arm, a.net]));
  });

  it("say which arms are retired", async () => {
    const x = await readMeicCostRecord(home({ paper: [trade({ id: "a" }), trade({ id: "b", arm: "gone" })], off: ["gone"] }), "paper", ALL);
    expect(x.arms.map((a) => [a.arm, a.retired])).toEqual([
      ["gone", true],
      ["mine", false],
    ]);
  });
});

describe("paper against live", () => {
  const live = [
    trade({ id: "l1", arm: "pm", fees: 8 }),
    trade({ id: "l2", arm: "pm", fees: 8, day: "2026-11-03" }),
    trade({ id: "l3", arm: "am", fees: 500 }),
    trade({ id: "l4", arm: "pm", fees: 9000, at: "11:00" }),
    trade({ id: "l5", arm: "pm", fees: 70_000, symbol: "XSP" }),
  ];
  it("reads the live arm with the most condors, never two together, from the same hour on", async () => {
    const x = await readMeicCostRecord(home({ paper: KINDS, live }), "paper", ALL);
    expect(x.compare).toMatchObject({ symbol: "SPX", fromHour: 14, liveArm: "pm" });
    expect(x.compare.live).toMatchObject({ condors: 2, fees: 16 });
  });
  it("on the live page reads the arm picked, beside every paper arm that is not set apart", async () => {
    const x = await readMeicCostRecord(home({ paper: KINDS, live }), "live", { ...ALL, profile: "am" });
    expect(x.compare.liveArm).toBe("am");
    expect(x.compare.live.fees).toBe(500);
    expect(x.compare.paper.fees).toBe(11);
    expect(x.arms.map((a) => a.arm)).toEqual(["am"]);
  });
  it("follows the symbol picked, and says when live has none", async () => {
    const xsp = await readMeicCostRecord(home({ paper: KINDS, live }), "paper", { ...ALL, symbol: "XSP" });
    expect([xsp.compare.symbol, xsp.compare.live.fees, xsp.compare.paper.fees]).toEqual(["XSP", 70_000, 100]);
    const none = await readMeicCostRecord(home({ paper: KINDS }), "paper", ALL);
    expect(none.compare).toMatchObject({ liveArm: null, live: { condors: 0, costed: null } });
  });
});

describe("sessions entered", () => {
  const attempts: Attempt[] = [
    ["mine", "SPX", "2026-08-10", "gate_blocked"],
    ["mine", "SPX", "2026-11-02", "gate_blocked"],
    ["mine", "SPX", "2026-11-02", "filled"],
    ["mine", "SPX", "2026-11-02", "cadence_blocked"],
    ["mine", "SPX", "2026-11-03", "gate_blocked"],
    ["mine", "SPX", "2026-11-03", "window_blocked"],
    ["mine", "XSP", "2026-11-04", "no_candidate"],
    ["mine", "XSP", "2026-11-05", "window_blocked"],
    ["other", "SPX", "2026-11-02", "window_blocked"],
  ];
  const read = async (over: Partial<typeof ALL>) =>
    (await readMeicCostRecord(home({ paper: KINDS, attempts }), "paper", { ...ALL, ...over })).entries;

  it("counts a session as entered on any fill, else under its last refusal", async () => {
    const [mine, other] = await read({});
    expect(mine).toMatchObject({
      arm: "mine",
      sessions: 4,
      entered: 1,
      refusals: [
        { outcome: "window_blocked", sessions: 2 },
        { outcome: "no_candidate", sessions: 1 },
      ],
    });
    expect(other).toMatchObject({ arm: "other", sessions: 1, entered: 0, retired: false });
  });
  it("obeys the symbol, the arm and the era, an earlier era ending where the next begins", async () => {
    expect((await read({ symbol: "XSP" })).map((e) => [e.arm, e.sessions])).toEqual([["mine", 2]]);
    expect((await read({ profile: "other" })).map((e) => e.arm)).toEqual(["other"]);
    expect((await read({ era: "sample" })).map((e) => [e.arm, e.sessions, e.entered])).toEqual([["mine", 1, 0]]);
    expect((await read({ era: "ALL" })).find((e) => e.arm === "mine")!.sessions).toBe(5);
  });
});

it("reads an empty page with no ledger", async () => {
  const x = await readMeicCostRecord(home({}), "paper", ALL);
  expect(x).toMatchObject({ arms: [], splits: [], entries: [], own: { condors: 0, costed: null } });
});

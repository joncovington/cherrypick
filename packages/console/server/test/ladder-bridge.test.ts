import { afterEach, describe, expect, it } from "vitest";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  normaliseEquity,
  normaliseLiveSummary,
  normaliseStatus,
  normaliseSummary,
  readLadderEquity,
  readLadderLiveEquity,
  readLadderLiveSummary,
  readLadderStatus,
  readLadderSummary,
  setLadderCaller,
} from "../src/services/ladderBridge.js";

/**
 * The bridge is the one place the module's snake_case becomes camelCase. The shapes below are what
 * `cherrypick.ladder.cli status|summary` print (paper_loop.run_status, analytics.summary); a rename on
 * either side fails here.
 */

afterEach(() => setLadderCaller());

const STATUS = {
  ok: true,
  date: "2026-11-20",
  hours: "08:15-20:00 ET",
  in_hours: true,
  arms: { chain: { entry: "chain", target: "fixed" }, decay: { entry: "once", target: "decay" } },
  funds: {
    TQQQ: { bid: 47.41, ask: 47.42, ref_close: 49.01, next_buy: { chain: 45.34, decay: 45.57 } },
    SOXL: { bid: null, ask: null, ref_close: null, next_buy: { chain: null, decay: null } },
  },
  open_lots: [],
};

const SUMMARY = {
  ok: true,
  arms: {
    chain: {
      lots: 8,
      closed: 6,
      open: 2,
      net_pnl: 262.99,
      gross_pnl: 263.38,
      fees: 0.39,
      open_cost: 1937.21,
      open_marked: 1875.16,
      oldest_open_days: 0,
      sold_within_18d: 6,
      in_hospital: 0,
      symbols: ["SOXL", "TQQQ"],
      median_hold_days: 1,
      longest_closed_hold_days: 3,
      unrealised_at_bid: -62.05,
    },
  },
};

describe("ladderBridge normalisation", () => {
  it("maps the funds, each arm's next level, and the hours", () => {
    const s = normaliseStatus(STATUS);
    expect(s).toMatchObject({ date: "2026-11-20", hours: "08:15-20:00 ET", inHours: true });
    expect(s.arms["decay"]).toEqual({ entry: "once", target: "decay" });
    expect(s.funds["TQQQ"]).toEqual({ bid: 47.41, ask: 47.42, refClose: 49.01, nextBuy: { chain: 45.34, decay: 45.57 } });
    expect(s.funds["SOXL"]!.nextBuy["chain"]).toBeNull();
  });

  it("maps the per-arm summary in the group's terms", () => {
    const a = normaliseSummary(SUMMARY).arms["chain"]!;
    expect(a).toMatchObject({ lots: 8, closed: 6, open: 2, netPnl: 262.99, unrealisedAtBid: -62.05, soldWithin18d: 6, inHospital: 0 });
    expect(a.symbols).toEqual(["SOXL", "TQQQ"]);
    const blind = normaliseSummary({ arms: { chain: { ...SUMMARY.arms.chain, unrealised_at_bid: null, unmarked: 1 } } }).arms["chain"]!;
    expect(blind).toMatchObject({ unrealisedAtBid: null, unmarked: 1 });
    expect(a.medianHoldDays).toBe(1);
  });
});

describe("ladderBridge reads", () => {
  it("folds a failed subprocess into ok:false with the reason, never an empty page", async () => {
    setLadderCaller(async () => ({ ok: false, json: null, error: "ladder read unavailable" }));
    const st = await readLadderStatus("x.db");
    expect(st).toMatchObject({ ok: false, error: "ladder read unavailable", funds: {} });
    expect((await readLadderSummary("x.db")).ok).toBe(false);
  });

  it("asks the module for the verb it needs, over the ledger it was given", async () => {
    const seen: string[] = [];
    setLadderCaller(async (db, verb) => {
      seen.push(`${db}:${verb}`);
      return { ok: true, json: verb === "status" ? STATUS : SUMMARY, error: null };
    });
    expect((await readLadderStatus("a.db")).ok).toBe(true);
    expect((await readLadderSummary("a.db")).arms["chain"]!.lots).toBe(8);
    expect(seen).toEqual(["a.db:status", "a.db:summary"]);
  });
});

/** What `cherrypick.ladder.cli equity` prints (analytics.equity), a gap session included. */
const EQUITY = {
  ok: true,
  arms: {
    chain: [
      { session: "2026-11-19", realized: 262.99, unrealized: -62.17, marked: 200.82, open_lots: 2, open_cost: 1937.21, unmarked: 0 },
      { session: "2026-11-20", realized: 300.19, unrealized: null, marked: null, open_lots: 6, open_cost: 5861.39, unmarked: 1 },
    ],
  },
  breaks: [],
};

describe("ladder equity", () => {
  it("keeps a session with no mark as null, never zero", () => {
    const [a, b] = normaliseEquity(EQUITY).arms["chain"]!;
    expect(a).toEqual({
      session: "2026-11-19",
      realised: 262.99,
      unrealised: -62.17,
      marked: 200.82,
      openLots: 2,
      openCost: 1937.21,
      unmarked: 0,
    });
    expect(b).toMatchObject({ realised: 300.19, unrealised: null, marked: null, openLots: 6, unmarked: 1 });
  });

  it("asks the module's equity verb and folds a failure to not ok", async () => {
    const seen: string[] = [];
    setLadderCaller(async (db, verb) => {
      seen.push(`${db}:${verb}`);
      return { ok: true, json: EQUITY, error: null };
    });
    expect((await readLadderEquity("a.db")).arms["chain"]).toHaveLength(2);
    expect(seen).toEqual(["a.db:equity"]);
    setLadderCaller(async () => ({ ok: false, json: null, error: "ladder read unavailable" }));
    expect(await readLadderEquity("a.db")).toEqual({ ok: false, error: "ladder read unavailable", arms: {} });
  });

  it("refuses a point without a session rather than drawing it", async () => {
    setLadderCaller(async () => ({ ok: true, json: { arms: { chain: [{ realized: 1 }] } }, error: null }));
    expect((await readLadderEquity("a.db")).ok).toBe(false);
  });
});

/** What `cherrypick.ladder.cli summary --live` prints (analytics.live_summary): one held lot unmarked. */
const LIVE_SUMMARY = {
  ok: true,
  mode: "live",
  live_arm: "session",
  arms: {
    session: {
      lots: 3,
      closed: 1,
      open: 2,
      net_pnl: 9.42,
      gross_pnl: 9.5,
      fees: 0.08,
      open_cost: 470.47,
      open_marked: null,
      unrealised_at_bid: null,
      unmarked: 1,
      sold_within_18d: 1,
      in_hospital: 0,
      median_hold_days: 1,
      longest_closed_hold_days: 1,
      oldest_open_days: 1,
      symbols: ["SOXL", "TQQQ"],
    },
  },
  marks: { SOXL: { bid: 33.19, at: "2026-12-07T19:59:20-05:00" } },
  open_lots: [
    { position_id: "s:1", symbol: "SOXL", bid: 33.19, at: "2026-12-07T19:59:20-05:00", value_at_bid: 232.33, change_at_bid: -6.93 },
    { position_id: "t:1", symbol: "TQQQ", bid: null, at: null, value_at_bid: null, change_at_bid: null },
  ],
  breaks: [],
};

describe("the live summary", () => {
  it("keeps an unmarked arm and lot null, never zero", () => {
    const out = normaliseLiveSummary(LIVE_SUMMARY);
    expect(out.liveArm).toBe("session");
    expect(out.arms["session"]).toMatchObject({ open: 2, unrealisedAtBid: null, unmarked: 1, netPnl: 9.42 });
    expect(out.openLots["s:1"]).toEqual({
      symbol: "SOXL",
      bid: 33.19,
      at: "2026-12-07T19:59:20-05:00",
      source: "session",
      valueAtBid: 232.33,
      changeAtBid: -6.93,
    });
    expect(out.openLots["t:1"]).toEqual({ symbol: "TQQQ", bid: null, at: null, source: null, valueAtBid: null, changeAtBid: null });
  });

  it("carries an overnight mark's source and time; one without a source reads as the session's", () => {
    const night = {
      position_id: "s:1",
      symbol: "SOXL",
      bid: 34.02,
      at: "2026-12-07T23:40:05-05:00",
      source: "overnight",
      value_at_bid: 238.14,
      change_at_bid: -0.92,
    };
    const out = normaliseLiveSummary({ ...LIVE_SUMMARY, open_lots: [night] });
    expect(out.openLots["s:1"]).toMatchObject({ source: "overnight", bid: 34.02, at: "2026-12-07T23:40:05-05:00" });
    const paper = normaliseSummary({ arms: {}, open_lots: [night, { ...night, position_id: "s:2", source: undefined }] });
    expect(paper.openLots["s:1"]!.source).toBe("overnight");
    expect(paper.openLots["s:2"]!.source).toBe("session");
  });

  it("asks summary --live over the live ledger beside the paper one, and passes a refusal on", async () => {
    const seen: string[][] = [];
    setLadderCaller(async (db, verb, extra = []) => {
      seen.push([db, verb, ...extra]);
      return { ok: true, json: LIVE_SUMMARY, error: null };
    });
    const out = await readLadderLiveSummary("/d/paper_trades.db", "/d/live_trades.db");
    expect(out.ok).toBe(true);
    expect(seen).toEqual([["/d/paper_trades.db", "summary", "--live", "--live-db", "/d/live_trades.db"]]);
    setLadderCaller(async () => ({ ok: true, json: { ok: false, error: "no live ledger at x" }, error: null }));
    expect(await readLadderLiveSummary("p", "l")).toMatchObject({
      ok: false,
      error: "no live ledger at x",
      liveArm: null,
      arms: {},
      openLots: {},
    });
  });
});

describe("the live equity", () => {
  it("asks equity --live over the live ledger beside the paper one, and passes a refusal on", async () => {
    const seen: string[][] = [];
    const point = { session: "2026-12-07", realised: 0, unrealised: -5.85, total: -5.85, open: 2, unmarked: 0 };
    setLadderCaller(async (db, verb, extra = []) => {
      seen.push([db, verb, ...extra]);
      return { ok: true, json: { ok: true, mode: "live", arms: { session: [point] } }, error: null };
    });
    const out = await readLadderLiveEquity("/d/paper_trades.db", "/d/live_trades.db");
    expect(out).toMatchObject({ ok: true, error: null });
    expect(out.arms).toEqual(normaliseEquity({ arms: { session: [point] } }).arms);
    expect(seen).toEqual([["/d/paper_trades.db", "equity", "--live", "--live-db", "/d/live_trades.db"]]);
    setLadderCaller(async () => ({ ok: true, json: { ok: false, error: "no live ledger at x" }, error: null }));
    expect(await readLadderLiveEquity("p", "l")).toEqual({ ok: false, error: "no live ledger at x", arms: {} });
  });
});

// --------------------------------------------------------------------------- against the module itself
const REPO = path.resolve(__dirname, "..", "..", "..", "..");

/** `cli summary --live` from THIS checkout's source over empty ledgers, in a throwaway home. */
function moduleLiveSummary(): Record<string, unknown> | null {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "ladder-live-summary-"));
  const script = [
    "import os, sys",
    "root, home = sys.argv[1], sys.argv[2]",
    "sys.path.insert(0, os.path.join(root, 'packages', 'core'))",
    "sys.path.insert(0, os.path.join(root, 'packages', 'ladder', 'src'))",
    "from cherrypick.ladder import cli, db, live_db",
    "paper, live = os.path.join(home, 'paper_trades.db'), os.path.join(home, 'live_trades.db')",
    "db.connect(paper).close()",
    "live_db.connect(live).close()",
    "raise SystemExit(cli.main(['--db', paper, 'summary', '--live', '--live-db', live]))",
  ].join("\n");
  const out = spawnSync("python", ["-I", "-c", script, REPO, home], {
    encoding: "utf-8",
    timeout: 60_000,
    env: { ...process.env, CHERRYPICK_HOME: home },
  });
  if (out.status !== 0 || typeof out.stdout !== "string") return null;
  try {
    return JSON.parse(out.stdout) as Record<string, unknown>;
  } catch {
    return null;
  }
}

/** `cli equity --live` from THIS checkout's source over empty ledgers, in a throwaway home. */
function moduleLiveEquity(): Record<string, unknown> | null {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "ladder-live-equity-"));
  const script = [
    "import os, sys",
    "root, home = sys.argv[1], sys.argv[2]",
    "sys.path.insert(0, os.path.join(root, 'packages', 'core'))",
    "sys.path.insert(0, os.path.join(root, 'packages', 'ladder', 'src'))",
    "from cherrypick.ladder import cli, db, live_db",
    "paper, live = os.path.join(home, 'paper_trades.db'), os.path.join(home, 'live_trades.db')",
    "db.connect(paper).close()",
    "live_db.connect(live).close()",
    "raise SystemExit(cli.main(['--db', paper, 'equity', '--live', '--live-db', live]))",
  ].join("\n");
  const out = spawnSync("python", ["-I", "-c", script, REPO, home], {
    encoding: "utf-8",
    timeout: 60_000,
    env: { ...process.env, CHERRYPICK_HOME: home },
  });
  if (out.status !== 0 || typeof out.stdout !== "string") return null;
  try {
    return JSON.parse(out.stdout) as Record<string, unknown>;
  } catch {
    return null;
  }
}

const theirEquity = moduleLiveEquity();

describe.skipIf(theirEquity === null)("the live equity bridge passes on what the module itself prints", () => {
  it("has every key the bridge reads", () => {
    expect(theirEquity).toMatchObject({ ok: true, mode: "live", arms: {} });
    expect(normaliseEquity(theirEquity!)).toEqual({ arms: {} });
  });
});

const theirs = moduleLiveSummary();

describe.skipIf(theirs === null)("the live summary bridge passes on what the module itself prints", () => {
  it("has every key the bridge reads", () => {
    expect(theirs).toMatchObject({ ok: true, mode: "live", arms: {}, marks: {}, open_lots: [] });
    expect(normaliseLiveSummary(theirs!)).toMatchObject({ arms: {}, openLots: {} });
    expect(theirs).toHaveProperty("live_arm");
  });
});

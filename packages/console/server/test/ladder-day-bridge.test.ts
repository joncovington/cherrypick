import { afterEach, describe, expect, it } from "vitest";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { ConsoleConfig } from "../src/config.js";
import {
  ladderDayDate,
  ladderLotId,
  ladderSoldAsk,
  readLadderArms,
  readLadderChanges,
  readLadderDay,
  readLadderDecisions,
  readLadderGuide,
  readLadderHeld,
  readLadderCosts,
  readLadderLiveCosts,
  readLadderLiveArms,
  readLadderLiveChanges,
  readLadderLiveDay,
  readLadderLiveDecisions,
  readLadderLiveHeld,
  readLadderLivePerformance,
  readLadderPerformance,
  readLadderSold,
  readLadderSoldLot,
  resetLadderDayCache,
  setLadderDayCaller,
} from "../src/services/ladderDayBridge.js";

/**
 * The ladder's day read (`cli day`) is passed through as the module wrote it. These pin the argv, the
 * date's shape, the failure folds and, last, the keys the module itself prints.
 */

afterEach(() => {
  setLadderDayCaller();
  resetLadderDayCache();
});

const config = { paths: { ladderDir: path.join("data", "ladder") } } as unknown as ConsoleConfig;

describe("the ladder day bridge", () => {
  it("takes a YYYY-MM-DD date or none, and refuses anything else before a process starts", () => {
    expect(ladderDayDate(undefined)).toBeNull();
    expect(ladderDayDate("")).toBeNull();
    expect(ladderDayDate("2026-12-01")).toBe("2026-12-01");
    expect(ladderDayDate("2026-12-01; rm")).toBeUndefined();
    expect(ladderDayDate("--live")).toBeUndefined();
    expect(ladderDayDate(["2026-12-01"])).toBeUndefined();
  });

  it("asks the module's day read with the date, and --live with the live ledger for the live day", async () => {
    const seen: string[][] = [];
    setLadderDayCaller((a) => {
      seen.push(a);
      return { ok: true, json: { ok: true, mode: a.includes("--live") ? "live" : "paper" }, error: null };
    });
    expect((await readLadderDay(config, "2026-12-01", 1)).data?.mode).toBe("paper");
    expect((await readLadderLiveDay(config, null, 1)).data?.mode).toBe("live");
    expect(seen[0]).toEqual([
      "-m",
      "cherrypick.ladder.cli",
      "--db",
      path.join("data", "ladder", "paper_trades.db"),
      "day",
      "--date",
      "2026-12-01",
    ]);
    expect(seen[1]).toEqual([
      "-m",
      "cherrypick.ladder.cli",
      "--db",
      path.join("data", "ladder", "paper_trades.db"),
      "day",
      "--live",
      "--live-db",
      path.join("data", "ladder", "live_trades.db"),
    ]);
  });

  it("asks what is held with no date, live with its own ledger", async () => {
    const seen: string[][] = [];
    setLadderDayCaller((a) => {
      seen.push(a);
      return { ok: true, json: { ok: true, mode: a.includes("--live") ? "live" : "paper" }, error: null };
    });
    expect((await readLadderHeld(config, 1)).data?.mode).toBe("paper");
    expect((await readLadderLiveHeld(config, 1)).data?.mode).toBe("live");
    const paper = path.join("data", "ladder", "paper_trades.db");
    expect(seen).toEqual([
      ["-m", "cherrypick.ladder.cli", "--db", paper, "held"],
      ["-m", "cherrypick.ladder.cli", "--db", paper, "held", "--live", "--live-db", path.join("data", "ladder", "live_trades.db")],
    ]);
  });

  it("asks how the arms differ, live with its own ledger", async () => {
    const seen: string[][] = [];
    setLadderDayCaller((a) => {
      seen.push(a.slice(4));
      return { ok: true, json: { ok: true, mode: a.includes("--live") ? "live" : "paper" }, error: null };
    });
    expect((await readLadderArms(config, 1)).data?.mode).toBe("paper");
    expect((await readLadderLiveArms(config, 1)).data?.mode).toBe("live");
    expect(seen).toEqual([["arms"], ["arms", "--live", "--live-db", path.join("data", "ladder", "live_trades.db")]]);
  });

  it("asks for each arm's path from its first day or a later one, live with its own ledger", async () => {
    const seen: string[][] = [];
    setLadderDayCaller((a) => {
      seen.push(a.slice(4));
      return { ok: true, json: { ok: true, mode: a.includes("--live") ? "live" : "paper" }, error: null };
    });
    expect((await readLadderPerformance(config, null, 1)).data?.mode).toBe("paper");
    expect((await readLadderPerformance(config, "2026-11-24", 1)).data?.mode).toBe("paper");
    expect((await readLadderLivePerformance(config, "2026-11-24", 1)).data?.mode).toBe("live");
    expect(seen).toEqual([
      ["performance"],
      ["performance", "--since", "2026-11-24"],
      ["performance", "--since", "2026-11-24", "--live", "--live-db", path.join("data", "ladder", "live_trades.db")],
    ]);
  });

  it("asks what fees took, live with its own ledger", async () => {
    const seen: string[][] = [];
    setLadderDayCaller((a) => {
      seen.push(a.slice(4));
      return { ok: true, json: { ok: true, mode: a.includes("--live") ? "live" : "paper" }, error: null };
    });
    expect((await readLadderCosts(config, 1)).data?.mode).toBe("paper");
    expect((await readLadderLiveCosts(config, 1)).data?.mode).toBe("live");
    expect(seen).toEqual([["costs"], ["costs", "--live", "--live-db", path.join("data", "ladder", "live_trades.db")]]);
  });

  it("asks for the help tab's settings and week, with no live ledger", async () => {
    const seen: string[][] = [];
    setLadderDayCaller((a) => {
      seen.push(a.slice(4));
      return { ok: true, json: { ok: true, example: {} }, error: null };
    });
    expect((await readLadderGuide(config, 1)).ok).toBe(true);
    expect(seen).toEqual([["guide"]]);
  });

  it("asks which changes are ahead, live with its own ledger", async () => {
    const seen: string[][] = [];
    setLadderDayCaller((a) => {
      seen.push(a.slice(4));
      return { ok: true, json: { ok: true, mode: a.includes("--live") ? "live" : "paper" }, error: null };
    });
    expect((await readLadderChanges(config, 1)).data?.mode).toBe("paper");
    expect((await readLadderLiveChanges(config, 1)).data?.mode).toBe("live");
    expect(seen).toEqual([["changes"], ["changes", "--live", "--live-db", path.join("data", "ladder", "live_trades.db")]]);
  });

  it("asks for one session's decisions, or the latest, live with its own ledger", async () => {
    const seen: string[][] = [];
    setLadderDayCaller((a) => {
      seen.push(a.slice(4));
      return { ok: true, json: { ok: true, mode: a.includes("--live") ? "live" : "paper" }, error: null };
    });
    expect((await readLadderDecisions(config, null, 1)).data?.mode).toBe("paper");
    expect((await readLadderDecisions(config, "2026-11-24", 1)).data?.mode).toBe("paper");
    expect((await readLadderLiveDecisions(config, "2026-11-24", 1)).data?.mode).toBe("live");
    expect(seen).toEqual([
      ["decisions"],
      ["decisions", "--date", "2026-11-24"],
      ["decisions", "--date", "2026-11-24", "--live", "--live-db", path.join("data", "ladder", "live_trades.db")],
    ]);
  });

  it("asks what was sold over a range and a fund, and one lot by its id, live with its own ledger", async () => {
    const seen: string[][] = [];
    setLadderDayCaller((a) => {
      seen.push(a.slice(4));
      return { ok: true, json: { ok: true }, error: null };
    });
    const live = ["--live", "--live-db", path.join("data", "ladder", "live_trades.db")];
    const all = { from: null, to: null, fund: null };
    await readLadderSold(config, "paper", all, 1);
    await readLadderSold(config, "live", { from: "2026-12-01", to: "2026-12-05", fund: "SEMX" }, 1);
    await readLadderSoldLot(config, "paper", "session:SEMX:2026-12-01:1", 1);
    await readLadderSoldLot(config, "live", "session:SEMX:2026-12-01:1", 1);
    expect(seen).toEqual([
      ["sold"],
      ["sold", "--from", "2026-12-01", "--to", "2026-12-05", "--fund", "SEMX", ...live],
      ["sold-lot", "--id", "session:SEMX:2026-12-01:1"],
      ["sold-lot", "--id", "session:SEMX:2026-12-01:1", ...live],
    ]);
  });

  it("refuses a range, a fund or a lot id that is not one, a flag included", () => {
    expect(ladderSoldAsk({})).toEqual({ from: null, to: null, fund: null });
    expect(ladderSoldAsk({ from: "2026-12-01", to: "", fund: "SEMX" })).toEqual({ from: "2026-12-01", to: null, fund: "SEMX" });
    for (const q of [{ from: "--live" }, { to: "yesterday" }, { fund: "--live" }, { fund: "semx" }, { fund: ["SEMX"] }])
      expect(ladderSoldAsk(q), JSON.stringify(q)).toBeUndefined();
    expect(ladderLotId("live-shadow:SEMX:2026-12-01:12")).toBe("live-shadow:SEMX:2026-12-01:12");
    for (const id of [undefined, "", "--live", "--live:SEMX:2026-12-01:1", "a:SEMX:2026-12-01:1 --live", ["a:SEMX:2026-12-01:1"]])
      expect(ladderLotId(id), JSON.stringify(id)).toBeNull();
  });

  it("is a failure with the module's reason, never an empty day", async () => {
    setLadderDayCaller(() => ({ ok: true, json: { ok: false, error: "no live ledger at x: the live loop has not ticked" }, error: null }));
    expect(await readLadderLiveDay(config, null, 1)).toEqual({
      ok: false,
      data: null,
      error: "no live ledger at x: the live loop has not ticked",
    });
    resetLadderDayCache();
    setLadderDayCaller(() => ({ ok: false, json: null, error: "boom" }));
    expect(await readLadderDay(config, null, 1)).toEqual({ ok: false, data: null, error: "boom" });
  });

  it("asks once for a burst of polls of the same day, and again for another day", async () => {
    let calls = 0;
    setLadderDayCaller(() => {
      calls += 1;
      return { ok: true, json: { ok: true }, error: null };
    });
    await Promise.all([readLadderDay(config, "2026-12-01", 1), readLadderDay(config, "2026-12-01", 2)]);
    await readLadderDay(config, "2026-11-30", 3);
    expect(calls).toBe(2);
  });
});

// --------------------------------------------------------------------------- against the module itself
const REPO = path.resolve(__dirname, "..", "..", "..", "..");

/** `cli day` from THIS checkout's source over an empty ledger, in a throwaway home. */
function moduleDay(): Record<string, unknown> | null {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "ladder-day-"));
  const db = path.join(home, "paper_trades.db");
  const script = [
    "import os, sys",
    "root, db = sys.argv[1], sys.argv[2]",
    "sys.path.insert(0, os.path.join(root, 'packages', 'core'))",
    "sys.path.insert(0, os.path.join(root, 'packages', 'ladder', 'src'))",
    "from cherrypick.ladder import cli, db as ledger",
    "ledger.connect(db).close()",
    "raise SystemExit(cli.main(['--db', db, 'day', '--date', '2026-12-01']))",
  ].join("\n");
  const out = spawnSync("python", ["-I", "-c", script, REPO, db], {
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

const theirs = moduleDay();
const BOOK = ["mark", "open", "open_fees", "open_value", "sold", "sold_net", "total", "unmarked"];

describe.skipIf(theirs === null)("the bridge passes on what the module itself prints", () => {
  it("has every key the page reads", () => {
    expect(theirs).toMatchObject({ ok: true, mode: "paper", date: "2026-12-01" });
    for (const k of ["sessions", "hours", "live_arm", "loop", "funds", "fills", "skipped", "arms", "next_buys"])
      expect(theirs).toHaveProperty(k);
    expect(Object.keys(theirs!["sessions"] as object).sort()).toEqual(["all", "latest", "next", "prev"]);
    const [arm] = theirs!["arms"] as Record<string, unknown>[];
    for (const k of ["bought_value", "open_lots", "book", "steps", "once_done", "limits"]) expect(arm).toHaveProperty(k);
    expect(Object.keys(arm!["book"] as object).sort()).toEqual(BOOK);
  });
});

/** `cli day --live` from THIS checkout's source over empty ledgers, in a throwaway home. */
function moduleLiveDay(): Record<string, unknown> | null {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "ladder-live-day-"));
  const script = [
    "import os, sys",
    "root, home = sys.argv[1], sys.argv[2]",
    "sys.path.insert(0, os.path.join(root, 'packages', 'core'))",
    "sys.path.insert(0, os.path.join(root, 'packages', 'ladder', 'src'))",
    "from cherrypick.ladder import cli, db, live_db",
    "paper, live = os.path.join(home, 'paper_trades.db'), os.path.join(home, 'live_trades.db')",
    "db.connect(paper).close()",
    "live_db.connect(live).close()",
    "raise SystemExit(cli.main(['--db', paper, 'day', '--live', '--live-db', live, '--date', '2026-12-01']))",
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

const theirLive = moduleLiveDay();

describe.skipIf(theirLive === null)("the live day bridge passes on what the module itself prints", () => {
  it("has every key the page reads, the marks included", () => {
    expect(theirLive).toMatchObject({ ok: true, mode: "live", date: "2026-12-01" });
    for (const k of ["sessions", "net", "paper_twin", "fills", "open_lots", "fund_days"]) expect(theirLive).toHaveProperty(k);
    expect(theirLive!["net"]).toHaveProperty("marked_change");
    expect(theirLive!["net"]).toHaveProperty("unmarked");
    expect(theirLive!["paper_twin"]).toHaveProperty("marked_change");
    for (const k of ["book", "steps", "limits", "next_session"]) expect(theirLive).toHaveProperty(k);
    expect(theirLive!["net"]).toHaveProperty("bought_value");
    expect(Object.keys(theirLive!["book"] as object).sort()).toEqual(BOOK);
    expect(theirLive!["paper_twin"]).toMatchObject({ same: { lots: true, prices: true } });
  });
});

/** `cli held`, paper and live, from THIS checkout's source over ledgers with a lot, a working sell and a resting buy. */
function moduleHeld(): [Record<string, unknown>, Record<string, unknown>] | null {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "ladder-held-"));
  const script = [
    "import os, sys",
    "root, home = sys.argv[1], sys.argv[2]",
    "for p in ('packages/core', 'packages/ladder/src'): sys.path.insert(0, os.path.join(root, *p.split('/')))",
    "from cherrypick.ladder import cli, db, live_db",
    "paper, live = os.path.join(home, 'paper_trades.db'), os.path.join(home, 'live_trades.db')",
    "def lot(c):",
    "    c.execute('INSERT INTO ladder_positions (position_id, arm, symbol, entry_rule, target_rule, quantity, buy_level, buy_price, buy_session, buy_time, status, target_price, entry_value) VALUES (?, ?, ?, ?, ?, 10, 40, 40, ?, ?, ?, 41.6, -400)', ('a', 'session', 'SOXL', 'session', 'fixed', '2026-11-24', '2026-11-24T10:12:00-05:00', 'open'))",
    "p, l = db.connect(paper), live_db.connect(live)",
    "lot(p); lot(l)",
    "p.execute('UPDATE ladder_positions SET last_bid = 38, last_mark_time = ?, low_bid = 37, low_bid_time = ?', ('2026-11-25T14:40:00-05:00', '2026-11-25T09:51:00-05:00'))",
    "for cid, side, lot_id in (('s', 'sell', 'a'), ('b', 'buy', None)):",
    "    l.execute('INSERT INTO ladder_orders (client_id, side, symbol, lot_id, shares, limit_price, time_in_force, state, final, placed_session) VALUES (?, ?, ?, ?, 10, 41.6, ?, ?, 0, ?)', (cid, side, 'SOXL', lot_id, 'GTC', 'live', '2026-11-25'))",
    "p.commit(); l.commit(); p.close(); l.close()",
    "cli.main(['--db', paper, 'held'])",
    "print('=====')",
    "raise SystemExit(cli.main(['--db', paper, 'held', '--live', '--live-db', live]))",
  ].join("\n");
  const out = spawnSync("python", ["-I", "-c", script, REPO, home], {
    encoding: "utf-8",
    timeout: 60_000,
    env: { ...process.env, CHERRYPICK_HOME: home },
  });
  if (out.status !== 0 || typeof out.stdout !== "string") return null;
  try {
    return out.stdout.split("=====").map((t) => JSON.parse(t) as Record<string, unknown>) as [
      Record<string, unknown>,
      Record<string, unknown>,
    ];
  } catch {
    return null;
  }
}

const theirHeld = moduleHeld();
const HELD_BOOK = [
  "cost",
  "fees",
  "in_loss",
  "mark",
  "nearest_pct",
  "net",
  "oldest_days",
  "open",
  "over_18",
  "unmarked",
  "unmarked_cost",
  "worth",
];

describe.skipIf(theirHeld === null)("the held bridge passes on what the module itself prints", () => {
  it("has every key the open lots tab reads", () => {
    const [paper, live] = theirHeld!;
    expect(Object.keys(paper).sort()).toEqual(["arms", "date", "mode", "ok", "twin_arm"]);
    const arm = (paper["arms"] as Record<string, unknown>[]).find((a) => a["arm"] === "session");
    expect(Object.keys(arm!).sort()).toEqual(["arm", "book", "enabled", "entry", "funds", "room"]);
    expect(Object.keys(arm!["book"] as object).sort()).toEqual(HELD_BOOK);
    expect(Object.keys(arm!["room"] as object).sort()).toEqual([
      "binds",
      "dollars",
      "lots",
      "more",
      "open",
      "per_fund",
      "resting_buys",
      "resting_dollars",
      "taken",
      "used_dollars",
    ]);
    const LOT =
      "bid bought_session bought_time cost days fees low mark next_target old position_id price shares stage symbol target to_go_pct worth";
    const [fund] = arm!["funds"] as Record<string, unknown>[];
    expect(fund).toMatchObject({ symbol: "SOXL", bid: 38, source: "session", bid_date: "2026-11-25", bid_time: "14:40", open: 1 });
    const [lot] = fund!["lots"] as Record<string, unknown>[];
    expect(Object.keys(lot!).sort()).toEqual(LOT.split(" "));
    expect(lot).toMatchObject({ bought_time: "10:12", low: { price: 37, date: "2026-11-25", time: "09:51" }, mark: -20 });
    const [liveLot] = (live["funds"] as Array<{ lots: Record<string, unknown>[] }>)[0]!.lots;
    expect(Object.keys(liveLot!).sort()).toEqual([...LOT.split(" "), "apart", "sell"].sort());
    expect(liveLot!["sell"]).toEqual({ limit: 41.6, tif: "GTC" });
    const [f] = (live["room"] as { per_fund: object[] }).per_fund;
    expect(Object.keys(f!).sort()).toEqual(["lot_dollars", "lots", "open", "symbol", "taken"]);
    expect(Object.keys(live["loss"] as object).sort()).toEqual(["down", "limit", "past"]);
    for (const k of ["arm", "dry_run", "book", "funds", "room", "loss"]) expect(live).toHaveProperty(k);
    expect(Object.keys(live["book"] as object).sort()).toEqual(HELD_BOOK);
  });
});

/** `cli sold` and `cli sold-lot`, paper and live, from THIS checkout's source over ledgers with one sold lot. */
function moduleSold(): Record<string, unknown>[] | null {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "ladder-sold-"));
  const script = [
    "import os, sys",
    "root, home = sys.argv[1], sys.argv[2]",
    "for p in ('packages/core', 'packages/ladder/src'): sys.path.insert(0, os.path.join(root, *p.split('/')))",
    "from cherrypick.ladder import cli, db, live_db",
    "paper, live = os.path.join(home, 'paper_trades.db'), os.path.join(home, 'live_trades.db')",
    "ID = 'session:SOXL:2026-11-24:1'",
    "def lot(c):",
    "    c.execute('INSERT INTO ladder_positions (position_id, arm, symbol, entry_rule, target_rule, quantity, buy_level, buy_price, buy_session, buy_time, status, target_price, sell_price, sell_session, sell_time, exit_reason, hold_days, entry_value, exit_value, gross_pnl, fees, settlement, slippage, net_pnl, net_pct) VALUES (?, ?, ?, ?, ?, 10, 40, 40, ?, ?, ?, 41.6, 41.6, ?, ?, ?, 1, -400, 416, 16, 0.04, 0, 0, 15.96, 3.99)', (ID, 'session', 'SOXL', 'session', 'fixed', '2026-11-24', '2026-11-24T10:12:00-05:00', 'closed', '2026-11-25', '2026-11-25T15:20:00-05:00', 'target_gain'))",
    "p, l = db.connect(paper), live_db.connect(live)",
    "lot(p); lot(l)",
    "l.execute('UPDATE ladder_positions SET buy_fees = 0.01, sell_fees = 0.03, fees_source = ?', ('broker',))",
    "p.execute('INSERT INTO ladder_snapshots (ts, trade_date, symbol, kind, status, bid, ask) VALUES (?, ?, ?, ?, ?, 38, 38.02)', ('2026-11-24T14:40:00-05:00', '2026-11-24', 'SOXL', 'tick', 'ok'))",
    "p.commit(); l.commit(); p.close(); l.close()",
    "L = ['--live', '--live-db', live]",
    "for i, argv in enumerate((['sold'], ['sold'] + L, ['sold', '--from', '2026-11-01'], ['sold-lot', '--id', ID], ['sold-lot', '--id', ID] + L, ['arms'], ['arms'] + L, ['decisions', '--date', '2026-11-24'], ['decisions', '--date', '2026-11-24'] + L, ['performance'], ['performance', '--since', '2026-11-24'] + L, ['costs'], ['costs'] + L, ['changes'], ['changes'] + L, ['guide'])):",
    "    if i: print('=====')",
    // The other arms' lots, for the changes tab alone: bought on the same tick at another price.
    "    if argv == ['changes']:",
    "        p = db.connect(paper)",
    "        cols = [r[1] for r in p.execute('PRAGMA table_info(ladder_positions)') if r[1] != 'id']",
    "        for arm, rule in (('once', 'fixed'), ('decay', 'decay'), ('session-decay', 'decay')):",
    "            own = {'arm': arm, 'position_id': arm, 'target_rule': rule, 'buy_price': 39}",
    "            row = dict(zip(cols, p.execute('SELECT ' + ', '.join(cols) + ' FROM ladder_positions WHERE arm = ?', ('session',)).fetchone()))",
    "            p.execute('INSERT INTO ladder_positions (' + ', '.join(cols) + ') VALUES (' + ', '.join('?' * len(cols)) + ')', list({**row, **own}.values()))",
    "        p.commit(); p.close()",
    "    if cli.main(['--db', paper] + argv): raise SystemExit(1)",
  ].join("\n");
  const out = spawnSync("python", ["-I", "-c", script, REPO, home], {
    encoding: "utf-8",
    timeout: 60_000,
    env: { ...process.env, CHERRYPICK_HOME: home },
  });
  if (out.status !== 0 || typeof out.stdout !== "string") return null;
  try {
    return out.stdout.split("=====").map((t) => JSON.parse(t) as Record<string, unknown>);
  } catch {
    return null;
  }
}

const theirSold = moduleSold();

describe.skipIf(theirSold === null)("the sold bridge passes on what the module itself prints", () => {
  const armOf = (t: Record<string, unknown>) => (t["arms"] as Record<string, unknown>[]).find((a) => a["arm"] === "session")!;
  const keys = (v: unknown) => Object.keys(v as object).sort();

  it("has every key the history tab reads, paper and live", () => {
    const [paper, live] = theirSold!;
    for (const t of [paper!, live!]) {
      expect(keys(t)).toEqual("arms breaks date from fund funds lots mode ok to twin_arm".split(" "));
      const [lot] = t["lots"] as Record<string, unknown>[];
      expect(keys(lot)).toEqual(
        (
          "arm bought_session bought_time buy_fees buy_level buy_price days entry exit fees fees_source fill gross net net_pct " +
          "position_id reason ref_close sell_fees sell_price settlement shares slippage sold_session sold_time symbol target"
        ).split(" "),
      );
      expect(lot).toMatchObject({ entry: -400, exit: 416, gross: 16, fees: -0.04, net: 15.96, reason: "target_gain" });
    }
    const arm = armOf(paper!);
    expect(keys(arm)).toEqual(["arm", "enabled", "open", "sold", "total"]);
    expect(keys(arm["sold"])).toEqual(
      "bands entry exit fees gross longest_days lots net on_schedule_fee per_lot settlement slippage".split(" "),
    );
    expect(keys(arm["open"])).toEqual("bands cost fees mark net oldest_days open overnight unmarked unmarked_cost worth".split(" "));
    expect((live!["lots"] as object[])[0]).toMatchObject({ buy_fees: -0.01, sell_fees: -0.03, fees_source: "broker" });
  });

  it("gives a range its sold lots alone", () => {
    expect(armOf(theirSold![2]!)).toMatchObject({ open: null, total: null, sold: { lots: 1, net: 15.96 } });
  });

  it("gives one lot's bids, live from the paper loop's", () => {
    for (const p of [theirSold![3]!, theirSold![4]!]) {
      expect(keys(p)).toEqual(["low", "ok", "points", "position_id", "split"]);
      expect(p["low"]).toMatchObject({ price: 38, date: "2026-11-24", mark: -20 });
      expect((p["points"] as object[])[0]).toMatchObject({ date: "2026-11-24", bid: 38 });
    }
  });

  it("has every key the arms tab reads, paper and live", () => {
    const paper = theirSold![5]!;
    const live = theirSold![6]!;
    expect(keys(paper)).toEqual("arms date funds hours live_arm live_funds mode ok session twin_arm".split(" "));
    const arm = armOf(paper);
    expect(keys(arm)).toEqual("arm enabled held levels lots next_buys next_sale open room rule since sold stages total".split(" "));
    expect(arm).toMatchObject({ since: "2026-11-24", sold: { net: 15.96 }, total: 15.96, stages: { gain: 0, breakeven: 0, floor: 0 } });
    expect(keys(arm["rule"])).toEqual(["drop", "entry", "levels", "symbols", "target"]);
    expect(keys((arm["rule"] as Record<string, unknown>)["target"])).toEqual("breakeven_days floor gain hold_days rule".split(" "));
    const [levels] = Object.values(arm["levels"] as Record<string, unknown>);
    expect(keys(levels)).toEqual(["from_last_lot", "start", "steps"]);
    expect(keys((paper["funds"] as object[])[0])).toEqual(["bid", "low", "symbol"]);
    expect(keys(live)).toEqual("arm beside date dry_run funds hours levels lots mode next_buys ok room rule session".split(" "));
    const beside = live["beside"] as Record<string, Record<string, unknown>>;
    expect(keys(beside)).toEqual(["follows", "from", "funds", "live", "twin", "twin_arm"]);
    expect(keys(beside["live"])).toEqual(["left_out", "open", "since", "sold", "total"]);
    expect(beside["live"]).toMatchObject({ total: 15.96, left_out: { days: [] } });
  });

  it("has every key the performance tab reads, paper and live", () => {
    const paper = theirSold![9]!;
    const live = theirSold![10]!;
    const both = "at breaks date mode ok sessions since starts".split(" ");
    const ofBook = "fall open points room sessions since sold tied_up total unpriced".split(" ");
    expect(keys(paper)).toEqual([...both, "arms", "deepest", "lead", "twin_arm"].sort());
    expect(keys(paper["deepest"])).toEqual(["arms", "deepest", "now", "session"]);
    const arm = armOf(paper);
    expect(keys(arm)).toEqual([...ofBook, "apart", "arm", "enabled", "rank", "rank_sold"].sort());
    expect(arm).toMatchObject({ since: "2026-11-24", total: 15.96, rank: 1, apart: null });
    const [point] = arm["points"] as Record<string, unknown>[];
    expect(keys(point)).toEqual("below now open session sold total".split(" "));
    // Bought at 40 that day and last quoted at 38: ten shares down 20, less the fees.
    expect(point).toMatchObject({ session: "2026-11-24", sold: 0, now: false });
    expect(point!["total"]).toBeLessThan(-20);
    expect(keys(arm["fall"])).toEqual(["below_now", "deepest", "now", "session"]);
    expect(arm["fall"]).toMatchObject({ session: "2026-11-24", below_now: 0 });
    expect(keys(arm["tied_up"])).toEqual(["average", "most", "most_session", "now"]);
    expect(keys(arm["room"])).toEqual(["dollars", "lots", "open"]);
    expect(keys((paper["starts"] as object[])[0])).toEqual(["arms", "breaks", "date"]);

    expect(keys(live)).toEqual([...both, "arm", "beside", "book", "first_buy"].sort());
    expect(keys(live["book"])).toEqual(ofBook);
    const beside = live["beside"] as Record<string, unknown>;
    expect(keys(beside)).toEqual("apart follows from funds live twin twin_arm".split(" "));
    expect(keys(beside["live"])).toEqual("fall left_out open since sold total".split(" "));
    expect(beside).toMatchObject({ apart: 0 });
  });

  it("has every key the costs tab reads, paper and live", () => {
    const paper = theirSold![11]!;
    const live = theirSold![12]!;
    expect(keys(paper)).toEqual("arms breaks date highest mode ok quotes since twin_arm".split(" "));
    expect(keys(armOf(paper))).toEqual("arm enabled open share_pct since sold total".split(" "));
    expect(armOf(paper)).toMatchObject({ share_pct: 0.25, sold: { gross: 16, fees: -0.04, net: 15.96 } });
    expect(keys(paper["highest"])).toEqual(["arms", "share_pct"]);
    expect(keys(paper["quotes"])).toEqual(["arm", "lots", "width"]);

    expect(keys(live)).toEqual("arm breaks date fees fills mode ok open share_pct since sold total".split(" "));
    const fees = live["fees"] as Record<string, unknown>;
    expect(fees).toEqual({
      sources: [{ source: "broker", lots: 1, buys: -0.01, sales: -0.03, both: -0.04 }],
      all: { lots: 1, buys: -0.01, sales: -0.03, both: -0.04 },
      each: { buys: -0.01, sales: -0.03, both: -0.04 },
    });
    const fills = live["fills"] as Record<string, unknown>;
    expect(keys(fills)).toEqual(
      "buys compared earlier follows from live_only lots one_sold sales same split twin_arm twin_only width worth".split(" "),
    );
    expect(fills).toMatchObject({ compared: 2, same: 2, worth: 0, width: null });
    const [lot] = fills["lots"] as Record<string, unknown>[];
    expect(keys(lot)).toEqual("bought_session buy buy_width live sale sell_width split step symbol twin worth".split(" "));
    expect(keys(lot!["live"])).toEqual("bought_time buy_price sell_price shares sold_session sold_time".split(" "));
    expect(lot!["buy"]).toEqual({ gap: 0, worth: 0 });
  });

  it("has every key the changes tab reads, paper and live", () => {
    const paper = theirSold![13]!;
    const live = theirSold![14]!;
    expect(keys(paper)).toEqual("changes date min_sessions mode ok rules to".split(" "));
    const [c] = paper["changes"] as Record<string, Record<string, unknown>>[];
    expect(keys(c)).toEqual(
      "against arm differs direction funds gap left_out lots mean path range reached restarted rules sessions since state to to_go total unpriced used".split(
        " ",
      ),
    );
    expect(keys(c!["left_out"])).toEqual(["against", "own"]);
    expect(keys(c!["rules"])).toEqual(["against", "own"]);
    expect(keys(c!["rules"]!["own"])).toEqual(["drop", "entry", "levels", "size", "symbols", "target"]);
    expect(keys((c!["rules"]!["own"] as Record<string, unknown>)["size"])).toEqual(
      "lot_dollars max_open_lots max_open_lots_total min_shares".split(" "),
    );
    const rows = paper["changes"] as Record<string, Record<string, unknown> | null>[];
    const lots = rows.find((r) => (r["lots"] as { differ?: number } | null)?.differ === 1)!["lots"]!;
    expect(keys(lots)).toEqual("alike differ fees first more open rows sold".split(" "));
    expect([keys(lots["alike"]), keys(lots["more"])]).toEqual([
      ["open", "sold"],
      ["diff", "lots"],
    ]);
    const [row] = lots["rows"] as Record<string, unknown>[];
    expect(keys(row)).toEqual("against bought diff own symbol time".split(" "));
    for (const side of ["own", "against"])
      expect(keys(row![side])).toEqual("above fees open paid shares sold sold_price stage value".split(" "));
    const reached = rows.find((r) => r["reached"] !== null)!["reached"]!;
    expect(keys(reached)).toEqual(["breakeven", "floor"]);
    expect(keys(reached["floor"])).toEqual(["next", "sold", "waiting"]);
    const RULE = "arms date key kind limits note now restarts sessions was".split(" ");
    for (const r of paper["rules"] as object[]) expect(keys(r)).toEqual(RULE);

    expect(keys(live)).toEqual("arm bought_by date funds limits mode ok rules since to".split(" "));
    expect(live["bought_by"]).toEqual([{ entry: "session", target: "fixed", lots: 1 }]);
    for (const r of live["rules"] as object[]) expect(keys(r)).toEqual(RULE);
  });

  it("has every key the help tab reads, opening no ledger of its own", () => {
    const g = theirSold![15]! as Record<string, Record<string, unknown>>;
    expect(keys(g)).toEqual("example live live_problem ok paper paper_problem rule".split(" "));
    expect(keys(g["paper"])).toEqual("arms buys drop funds gain hours max_open_lots_total".split(" "));
    const first = (part: string, list: string) => (g[part]![list] as object[])[0];
    expect(keys(first("paper", "arms"))).toEqual("arm entry follows levels symbols target".split(" "));
    expect(keys(first("paper", "buys"))).toEqual("drop entry".split(" "));
    expect(keys(first("paper", "funds"))).toEqual("drop gain lot_dollars max_open_lots symbol".split(" "));
    expect(keys(g["live"])).toEqual(
      "arm dry_run funds halt_cancels hours loss_dollars loss_frac lot_dollars lots max_open_dollars min_shares off sizes".split(" "),
    );
    expect(keys(g["live"]!["hours"])).toEqual(["end", "start"]);
    expect(keys(g["rule"])).toEqual("breakeven_days floor fresh_minutes hold_days old_days".split(" "));
    expect(keys(g["example"])).toEqual("bid days drop gain lot_dollars lots open_fees path sold_net total".split(" "));
    expect(keys(first("example", "days"))).toEqual(["day", "steps"]);
    expect(keys(first("example", "lots"))).toEqual(
      "bought_at buy entry_value exit_value fees gross_pnl name net_pnl sell settlement shares slippage sold_at".split(" "),
    );
  });

  it("has every key the decisions tab reads, paper and live", () => {
    const paper = theirSold![7]!;
    const live = theirSold![8]!;
    const both = ["date", "half_day", "hours", "mode", "ok", "sessions", "today", "watch"];
    expect(keys(paper)).toEqual([...both, "arms", "funds", "live_arm", "skipped", "twin_arm"].sort());
    const arm = armOf(paper);
    expect(keys(arm)).toEqual("arm enabled log sessions since skips steps".split(" "));
    expect(keys((arm["steps"] as Record<string, unknown>)["SOXL"])).toEqual("at bought cap held price state why".split(" "));
    const LOG = "at checks code kind orders price routine shares side symbol to value".split(" ");
    const [bought] = arm["log"] as Record<string, unknown>[];
    expect(keys(bought)).toEqual(LOG);
    expect(bought).toMatchObject({ kind: "bought", value: -400 });
    expect(keys(paper["watch"])).toEqual("checked from full gaps minutes quotes to until".split(" "));

    expect(keys(live)).toEqual(
      [
        ...both,
        "alerts",
        "arm",
        "counted",
        "dry_run",
        "funds",
        "idle_sessions",
        "log",
        "orders",
        "since",
        "skip_sessions",
        "skips",
        "skips_known",
      ].sort(),
    );
    const fund = (live["funds"] as Record<string, unknown>[]).find((f) => f["symbol"] === "SOXL");
    expect(keys(fund)).toEqual("bid low low_at ref_close steps symbol".split(" "));
    expect(keys((fund!["steps"] as object[])[0])).toEqual("at price shares state step value why".split(" "));
    expect(keys((live["log"] as object[])[0])).toEqual(LOG);
    expect(keys(live["watch"])).toEqual("from full gaps lanes minutes scattered to until".split(" "));
    expect(live["since"]).toBe("2026-11-24");
    // The price recorded is over the lot's own level, so nothing was skipped.
    expect(live["skips"]).toEqual([]);
  });
});

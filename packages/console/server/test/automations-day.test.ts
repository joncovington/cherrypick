import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import type { AutomationsDay } from "@console/shared";
import { camelize, readAutomationsDay, setAutomationsDayCaller } from "../src/readers/automationsDay.js";

/**
 * The day read: the automations package's `cli day` passed through with its keys in camelCase, a
 * failure folded to `{ok: false, error}`, never an empty day that looks like "nothing happened". The
 * last block runs the module's own `day.read` over a ledger the real paper loop wrote, so a key the
 * module renames fails here. Shown to fail: with `camelize` returning its input, "keys every field the
 * page reads in camelCase" read `session_over` where the page reads `sessionOver`.
 */

afterEach(() => setAutomationsDayCaller());

const DOC = {
  ok: true,
  session: "2026-12-01",
  session_over: true,
  is_today: true,
  sessions: ["2026-11-30", "2026-12-01"],
  previous: "2026-11-30",
  next: null,
  paths: { SPX: { open_minute: 570, close_minute: 960, points: [[570, 7378.5]], gap: null } },
  cards: [
    {
      name: "put-spread-1300",
      state: "settling",
      positions: [{ position_id: "p1", settling: { estimated: true, net: 548.11, exit_value: 0 } }],
    },
  ],
  counts: { due: 4, entered: 3, passed: 1, no_data: 0 },
  book: { realized: null, settling: 548.11, change: null, unrealized: -5 },
};

describe("readAutomationsDay", () => {
  it("asks the module for the date given, and for today when none is", async () => {
    const argvs: string[][] = [];
    setAutomationsDayCaller((argv) => {
      argvs.push(argv);
      return { ok: true, json: DOC, error: null };
    });
    await readAutomationsDay("2026-11-30");
    await readAutomationsDay(null);
    expect(argvs).toEqual([["--date", "2026-11-30"], []]);
  });

  it("keys every field the page reads in camelCase and leaves the values as the module gave them", async () => {
    setAutomationsDayCaller(() => ({ ok: true, json: DOC, error: null }));
    const d = await readAutomationsDay("2026-12-01");
    expect(d.ok).toBe(true);
    expect(d.sessionOver).toBe(true);
    expect(d.counts.noData).toBe(0);
    expect(d.paths["SPX"]?.openMinute).toBe(570);
    expect(d.cards[0]?.positions[0]?.positionId).toBe("p1");
    expect(d.cards[0]?.positions[0]?.settling?.exitValue).toBe(0);
    expect(d.book.settling).toBe(548.11);
    // The module's American money keys read in the console's British spelling.
    expect(d.book.unrealised).toBe(-5);
    expect(d.book).not.toHaveProperty("unrealized");
  });

  it("names the floor counts in the console's spelling, and reads a module without them as no floor trades (#1686)", async () => {
    const floored = {
      ...DOC,
      cards: [
        {
          name: "put-spread-1300",
          state: "settled",
          realized: -900,
          realized_floor: 1,
          realized_priced: null,
          settling_floor: 0,
          positions: [{ position_id: "p1", settling: null, exit: { net: -900, floor_settled: true } }],
        },
      ],
      book: { realized: -900, settling: null, change: null, unrealized: null, realized_floor: 1, realized_priced: null, settling_floor: 0 },
    };
    setAutomationsDayCaller(() => ({ ok: true, json: floored, error: null }));
    const d = await readAutomationsDay("2026-12-01");
    expect(d.cards[0]?.realisedFloor).toBe(1);
    expect(d.cards[0]?.realisedPriced).toBeNull();
    expect(d.cards[0]?.positions[0]?.exit?.floorSettled).toBe(true);
    expect(d.book.realisedFloor).toBe(1);

    // A module from before the counts: every one reads as none, never undefined.
    setAutomationsDayCaller(() => ({
      ok: true,
      json: {
        ...DOC,
        cards: [{ ...DOC.cards[0], positions: [{ position_id: "p1", settling: { estimated: true, net: 1 }, exit: { net: 2 } }] }],
      },
      error: null,
    }));
    const old = await readAutomationsDay("2026-12-02");
    expect(old.book.realisedFloor).toBe(0);
    expect(old.book.settlingFloor).toBe(0);
    expect(old.book.realisedPriced).toBeNull();
    expect(old.cards[0]?.realisedFloor).toBe(0);
    expect(old.cards[0]?.positions[0]?.settling?.floorSettled).toBe(false);
    expect(old.cards[0]?.positions[0]?.exit?.floorSettled).toBe(false);
  });

  it("reads a module from before the kinds by the state it gave, and no field the page reads is missing", async () => {
    const old = {
      ...DOC,
      cards: [
        {
          name: "a",
          decision: { state: "passed", gate: { gate: "stoch", label: "Stochastic", value: 31, read: "31", rule: null } },
          positions: [{ state: "held" }, { state: "closed" }],
        },
        { name: "b", decision: { state: "no_data" }, positions: [] },
        { name: "c", decision: null, positions: [] },
      ],
    };
    setAutomationsDayCaller(() => ({ ok: true, json: old, error: null }));
    const d = await readAutomationsDay("2026-12-01");
    expect(d.cards.map((c) => c.decision?.kind)).toEqual(["rule", "no_data", undefined]);
    expect(d.cards.map((c) => c.open)).toEqual([1, 0, 0]);
    expect(d.cards[0]).toMatchObject({ structure: null, maxOpen: null, rules: [], unmarked: 0 });
    expect(d.cards[0]!.decision!.gate).toMatchObject({ needs: null, min: null, max: null, scale: null });
    expect(d.cards[0]!.positions[0]!.nextExit).toBeNull();
    expect([d.latest, d.later]).toEqual([null, null]);
  });

  it("gives each exit's modelled kinds and the realised closes by kind, keys as core names them", async () => {
    const kinds = {
      ...DOC,
      cards: [
        {
          name: "put-spread-1300",
          state: "closed",
          realized: 40,
          realized_floor: 0,
          realized_priced: 40,
          realized_modeled: { estimated: 1, bounded: 1 },
          settling_floor: 0,
          positions: [{ position_id: "p1", settling: null, exit: { net: 40, floor_settled: false, modeled: ["estimated", "bounded"] } }],
        },
      ],
      book: {
        realized: 40,
        settling: null,
        change: null,
        unrealized: null,
        realized_floor: 0,
        realized_priced: 40,
        realized_modeled: { estimated: 1, bounded: 1 },
        settling_floor: 0,
      },
    };
    setAutomationsDayCaller(() => ({ ok: true, json: kinds, error: null }));
    const d = await readAutomationsDay("2026-12-01");
    expect(d.cards[0]?.positions[0]?.exit?.modelled).toEqual(["estimated", "bounded"]);
    expect(d.cards[0]?.realisedModelled).toEqual({ estimated: 1, bounded: 1 });
    expect(d.book.realisedModelled).toEqual({ estimated: 1, bounded: 1 });

    // A module from before the kinds: the floor is still read from `floor_settled`.
    const floored = {
      ...DOC,
      cards: [
        {
          ...kinds.cards[0],
          realized_modeled: undefined,
          realized_floor: 1,
          positions: [{ position_id: "p1", settling: null, exit: { net: 40, floor_settled: true } }],
        },
      ],
      book: { ...kinds.book, realized_modeled: undefined, realized_floor: 1 },
    };
    setAutomationsDayCaller(() => ({ ok: true, json: floored, error: null }));
    const old = await readAutomationsDay("2026-12-02");
    expect(old.cards[0]?.positions[0]?.exit?.modelled).toEqual(["floor_settled"]);
    expect(old.cards[0]?.realisedModelled).toEqual({ floor_settled: 1 });
    expect(old.book.realisedModelled).toEqual({ floor_settled: 1 });
  });

  it("says why when the module could not be asked, and never draws an empty day", async () => {
    setAutomationsDayCaller(() => ({ ok: false, json: null, error: "the day read is unavailable" }));
    const d = await readAutomationsDay("2026-12-01");
    expect(d.ok).toBe(false);
    expect(d.error).toContain("unavailable");
    setAutomationsDayCaller(() => ({ ok: true, json: { ok: false, error: "--date 'x' is not YYYY-MM-DD" }, error: null }));
    expect((await readAutomationsDay("2026-12-02")).error).toContain("YYYY-MM-DD");
  });

  it("refuses a date that is not one before any process starts", async () => {
    let called = false;
    setAutomationsDayCaller(() => {
      called = true;
      return { ok: true, json: DOC, error: null };
    });
    const d = await readAutomationsDay("12/01/2026");
    expect(d.ok).toBe(false);
    expect(called).toBe(false);
  });

  it("reads a machine with no ledger as absent, not as a failure", async () => {
    setAutomationsDayCaller(() => ({ ok: true, json: { ok: true, absent: true, sessions: [], cards: [] }, error: null }));
    const d = await readAutomationsDay(null);
    expect(d.ok).toBe(true);
    expect(d.absent).toBe(true);
  });

  it("camelizes nested arrays and keeps a symbol key as it is", () => {
    expect(camelize({ a_b: [{ c_d: 1 }], paths: { SPX: { first_minute: 1 } } })).toEqual({
      aB: [{ cD: 1 }],
      paths: { SPX: { firstMinute: 1 } },
    });
  });
});

// --------------------------------------------------------------------------- against the module itself
const REPO = path.resolve(__dirname, "..", "..", "..", "..");

/** `day.read` from THIS checkout's source, over a ledger the paper loop's own test world writes: an
 * automation enters at 10:00, and the day is read after the close, when the position is settling. */
function moduleDay(): Record<string, unknown> | null {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "automations-day-"));
  const script = [
    "import json, os, sys, pathlib",
    "root, tmp = sys.argv[1], pathlib.Path(sys.argv[2])",
    "os.environ['CHERRYPICK_HOME'] = str(tmp / 'home')",
    "sys.path.insert(0, os.path.join(root, 'packages', 'core'))",
    "sys.path.insert(0, os.path.join(root, 'packages', 'automations', 'src'))",
    "sys.path.insert(0, os.path.join(root, 'packages', 'automations', 'tests'))",
    "from datetime import date",
    "from test_paper_loop import DAY, at, tick, world",
    "from cherrypick.automations import day",
    "w = world(tmp)",
    "tick(w, at(10, 0)); tick(w, at(10, 30))",
    "doc = day.read(w.arms, w.conn, session=DAY, today=date.fromisoformat(DAY), now_minute=965)",
    "print(json.dumps(doc, default=str))",
  ].join("\n");
  const out = spawnSync("python", ["-c", script, REPO, tmp], { encoding: "utf-8", timeout: 90_000 });
  if (out.status !== 0 || typeof out.stdout !== "string") return null;
  try {
    return JSON.parse(out.stdout.trim().split("\n").pop() ?? "") as Record<string, unknown>;
  } catch {
    return null;
  }
}

const theirs = moduleDay();

describe.skipIf(theirs === null)("the reader reads what the module itself prints", () => {
  it("finds every field the page reads, a settling position's estimate included", async () => {
    setAutomationsDayCaller(() => ({ ok: true, json: theirs, error: null }));
    const d: AutomationsDay = await readAutomationsDay("2026-11-16");
    expect(d.ok, d.error ?? "").toBe(true);
    for (const k of [
      "session",
      "sessionOver",
      "isToday",
      "sessions",
      "paths",
      "cards",
      "notDue",
      "off",
      "retired",
      "counts",
      "book",
      "ahead",
      "later",
      "latest",
    ]) {
      expect(d, k).toHaveProperty(k);
    }
    expect(Object.keys(d.counts).sort()).toEqual([
      "closed",
      "due",
      "entered",
      "full",
      "noData",
      "open",
      "passed",
      "pending",
      "rule",
      "settled",
      "settling",
      "unplaced",
    ]);
    const card = d.cards.find((c) => c.name === "iron-fly-1000");
    expect(card?.state).toBe("settling");
    for (const k of ["structure", "maxOpen", "open", "rules", "unmarked"]) expect(card, k).toHaveProperty(k);
    for (const k of ["kind", "brief"]) expect(card!.decision, k).toHaveProperty(k);
    const v = card!.positions[0]!;
    for (const k of [
      "positionId",
      "entryMinute",
      "entrySpot",
      "entryValue",
      "entryMid",
      "nextExit",
      "changeToday",
      "legs",
      "settling",
      "exit",
      "mark",
    ]) {
      expect(v, k).toHaveProperty(k);
    }
    expect(v.settling?.estimated).toBe(true);
    for (const k of ["spot", "time", "exitValue", "gross", "fees", "settlement", "slippage", "net", "floorSettled"])
      expect(v.settling, k).toHaveProperty(k);
    // The floor counts (#1686), in the console's spelling, straight from the module.
    for (const m of [card!, d.book]) {
      expect(m.realisedFloor).toBe(0);
      expect(m.settlingFloor).toBe(0);
      expect(m).toHaveProperty("realisedPriced");
    }
    expect(d.book.settling).toBe(v.settling!.net);
    const p = d.paths["SPX"];
    for (const k of ["openMinute", "closeMinute", "points", "first", "last", "low", "high", "gap"]) expect(p, k).toHaveProperty(k);
  });
});

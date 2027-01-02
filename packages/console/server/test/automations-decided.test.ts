import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Fastify from "fastify";
import { afterAll, afterEach, describe, expect, it } from "vitest";
import type { AutomationsDecided } from "@console/shared";
import type { ConsoleConfig } from "../src/config.js";
import { readAutomationsClosed } from "../src/readers/automationsClosed.js";
import {
  readAutomationDecidedOne,
  readAutomationDecidedRule,
  readAutomationsDecided,
  setAutomationsDecidedCaller,
  type AutomationsDecidedQuery,
} from "../src/readers/automationsDecided.js";
import { closePooledDbs } from "../src/readers/db.js";
import { registerModuleRoutes } from "../src/routes/modules.js";

/** The automations' decisions tab: the module's decisions narrowed and counted. Every name and figure is invented. */

const DATES = { from: null, to: null };
const decision = (name: string, session: string, kind: string, out: string | null = null, tries = 1) => ({
  name,
  symbol: name === "beta" ? "BRDX" : "INDX",
  session,
  kind,
  out,
  brief: null,
  minute: 600,
  tries,
});
const end = (id: string, name: string, session: string, reason: string, net: number | null) => ({
  position_id: id,
  name,
  symbol: name === "beta" ? "BRDX" : "INDX",
  session,
  minute: reason === "settlement" ? null : 930,
  reason,
  opened: "2026-11-20",
  net,
});
const ALL = {
  ok: true,
  today: "2026-11-25",
  automations: [
    { name: "alpha", symbol: "INDX", structure: "Iron condor", on: false, opens: 600 },
    { name: "beta", symbol: "BRDX", structure: "Call diagonal", on: true, opens: 945 },
    { name: "delta", symbol: "INDX", structure: "Long put", on: true, opens: 630 },
    { name: "never", symbol: "GLDR", structure: "Long put", on: true, opens: 570 },
  ],
  decisions: [
    decision("alpha", "2026-11-23", "entered"),
    decision("alpha", "2026-11-24", "rule", "VIX too high", 5),
    decision("beta", "2026-11-23", "full", "Already full", 15),
    decision("beta", "2026-11-24", "rule", "VIX too high", 15),
    decision("delta", "2026-11-23", "no_data", "No price for its underlying"),
    decision("delta", "2026-11-24", "unplaced", "No strike fits its rule"),
    decision("delta", "2026-11-25", "pending"),
  ],
  ended: [
    end("a1", "alpha", "2026-11-24", "settlement", 100.1),
    end("a2", "alpha", "2026-11-24", "time", 0.2),
    end("b1", "beta", "2026-11-25", "roll", -40),
    end("b2", "beta", "2026-11-25", "time", null),
  ],
  rolled: [{ name: "beta", symbol: "BRDX", session: "2026-11-25" }],
  unrecorded: ["2026-11-23"],
};
const give = (json: Record<string, unknown>) => setAutomationsDecidedCaller(() => ({ ok: true, json, error: null }));
const read = (q: Partial<AutomationsDecidedQuery> = {}): Promise<AutomationsDecided> => {
  give(ALL);
  return readAutomationsDecided({ range: DATES, automation: null, symbol: null, ...q }, 1);
};
const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);

afterEach(() => setAutomationsDecidedCaller());

describe("the automations' decisions", () => {
  it("adds up the same on every card, whatever narrows it", async () => {
    const narrowed: Array<Partial<AutomationsDecidedQuery>> = [
      {},
      { automation: "alpha" },
      { symbol: "BRDX" },
      { symbol: "INDX" },
      { range: { from: "2026-11-24", to: "2026-11-24" } },
      { range: { from: "2026-11-24", to: null }, automation: "delta" },
    ];
    for (const q of narrowed) {
      const t = await read(q);
      const said = JSON.stringify(q);
      expect(t.decided, said).toBeGreaterThan(0);
      expect(sum(Object.values(t.counts)), said).toBe(t.decided);
      expect(sum(t.reasons.map((r) => r.count)), said).toBe(t.decided - t.counts.entered);
      expect(sum(t.rows.map((r) => r.decided)), said).toBe(t.decided);
      expect(sum(t.rows.map((r) => r.entered)), said).toBe(t.counts.entered);
      const cells = t.rows.flatMap((r) => r.cells);
      expect(cells.filter((c) => c.kind === "pending").length, said).toBe(t.pending);
      expect(cells.filter((c) => c.kind !== null).length, said).toBe(t.decided + t.pending);
      expect(sum(cells.map((c) => c.ended)), said).toBe(t.trades);
      expect(sum(t.ends.map((e) => e.trades.length)), said).toBe(t.trades);
    }
  });

  it("keeps today's undecided out of every count, and a roll's next trade out of the entries", async () => {
    const t = await read();
    expect([t.decided, t.pending, t.counts.entered, t.rolledInto]).toEqual([6, 1, 1, 1]);
    expect([t.automations, t.sessionsDecided, t.sessionsEntered]).toEqual([3, 2, 1]);
  });

  it("lists the reasons by how often, each with the automations it kept out", async () => {
    const t = await read();
    expect(t.reasons[0]).toEqual({ out: "VIX too high", kind: "rule", count: 2, names: ["alpha", "beta"] });
    expect(t.reasons.length).toBe(4);
  });

  it("puts the ones switched on first, by when they decide, and leaves out one with nothing", async () => {
    const t = await read();
    expect(t.rows.map((r) => [r.name, r.on])).toEqual([
      ["delta", true],
      ["beta", true],
      ["alpha", false],
    ]);
  });

  it("gives a day on which it only closed a square of its own, with what rolled apart", async () => {
    const beta = (await read()).rows.find((r) => r.name === "beta")!;
    expect(beta.cells.at(-1)).toMatchObject({ session: "2026-11-25", kind: null, ended: 2, rolled: 1 });
    expect(beta.decided).toBe(2);
  });

  it("adds a day's net to the cent and counts a trade with no net beside it, never as a zero", async () => {
    const t = await read();
    expect(t.ends.map((e) => [e.session, e.net, e.noNet])).toEqual([
      ["2026-11-24", 100.3, 0],
      ["2026-11-25", -40, 1],
    ]);
  });

  it("offers every choice and every session the dates hold, whatever is picked", async () => {
    const t = await read({ automation: "alpha" });
    expect(t.options).toEqual({ automations: ["alpha", "beta", "delta"], symbols: ["BRDX", "INDX"] });
    expect(t.sessions).toEqual(["2026-11-23", "2026-11-24", "2026-11-25"]);
    expect((await read({ range: { from: "2026-11-24", to: null } })).unrecorded).toEqual([]);
    expect(t.unrecorded).toEqual(["2026-11-23"]);
    give({ ...ALL, unrecorded: ["2026-11-25"] });
    expect((await readAutomationsDecided({ range: DATES, automation: "alpha", symbol: null }, 9e9)).unrecorded).toEqual([]);
  });

  it("tells a machine with no ledger from a module that did not answer", async () => {
    give({ ok: true, absent: true });
    expect(await readAutomationsDecided({ range: DATES, automation: null, symbol: null }, 1)).toMatchObject({ ok: true, absent: true });
    setAutomationsDecidedCaller(() => ({ ok: false, json: null, error: "not installed" }));
    expect(await readAutomationsDecided({ range: DATES, automation: null, symbol: null }, 1)).toMatchObject({
      ok: false,
      absent: false,
      error: "not installed",
    });
  });

  it("does not keep a failure, and asks once for everything a range is cut from", async () => {
    let asked = 0;
    setAutomationsDecidedCaller(() =>
      asked++ === 0 ? { ok: false, json: null, error: "timed out" } : { ok: true, json: ALL, error: null },
    );
    const q = { range: DATES, automation: null, symbol: null };
    expect((await readAutomationsDecided(q, 1)).ok).toBe(false);
    expect((await readAutomationsDecided(q, 2)).ok).toBe(true);
    await readAutomationsDecided({ ...q, symbol: "BRDX" }, 3);
    expect(asked).toBe(2);
  });
});

describe("one decision, and its rule", () => {
  it("asks the module for that automation and that day, and the rule within the dates", async () => {
    const asked: string[][] = [];
    setAutomationsDecidedCaller((argv) => {
      asked.push(argv);
      return { ok: true, json: { ok: true, max_open: 1, left_out: 2 }, error: null };
    });
    expect((await readAutomationDecidedOne("alpha", "2026-11-24", 1)).maxOpen).toBe(1);
    expect((await readAutomationDecidedRule("alpha", "2026-11-24", { from: "2026-11-23", to: null }, 1)).leftOut).toBe(2);
    expect(asked).toEqual([
      ["decided-one", "--name", "alpha", "--date", "2026-11-24"],
      ["decided-rule", "--name", "alpha", "--date", "2026-11-24", "--from", "2026-11-23"],
    ]);
  });

  it("says why when the module could not answer", async () => {
    setAutomationsDecidedCaller(() => ({ ok: true, json: { ok: false, error: "arms: bad" }, error: null }));
    expect(await readAutomationDecidedOne("alpha", "2026-11-24", 1)).toMatchObject({ ok: false, error: "arms: bad", tries: [] });
    expect(await readAutomationDecidedRule("alpha", "2026-11-24", DATES, 1)).toMatchObject({ ok: false, found: false });
  });

  it("refuses a name or a day that is not one, before anything runs", async () => {
    let asked = 0;
    setAutomationsDecidedCaller(() => {
      asked++;
      return { ok: true, json: { ok: true }, error: null };
    });
    const app = Fastify();
    registerModuleRoutes(app, { paths: {} } as unknown as ConsoleConfig);
    const code = async (url: string) => (await app.inject({ method: "GET", url })).statusCode;
    for (const at of ["one", "rule"]) {
      const base = `/api/automations/decided/${at}`;
      for (const bad of ["", "?name=alpha", "?name=alpha&date=today", "?date=2026-11-24", "?name=--db&date=2026-11-24"])
        expect(await code(base + bad), base + bad).toBe(400);
      expect(asked).toBe(at === "one" ? 0 : 1);
      expect(await code(`${base}?name=alpha&date=2026-11-24`)).toBe(200);
    }
    await app.close();
  });
});

/** The module's own answers over a ledger and a minute record its loop wrote: a renamed key, or a day's net the
 *  history tab adds up differently, fails here. */
const REPO = path.resolve(__dirname, "..", "..", "..", "..");
const made = fs.mkdtempSync(path.join(os.tmpdir(), "automations-decided-"));
type Doc = Record<string, unknown>;
function moduleDecisions(): { all: Doc; one: Doc; rule: Doc; name: string; session: string } | null {
  const script = [
    "import json, os, sys, pathlib",
    "root, tmp = sys.argv[1], pathlib.Path(sys.argv[2])",
    "os.environ['CHERRYPICK_HOME'] = str(tmp / 'home')",
    "for p in ('core', 'automations/src', 'automations/tests'): sys.path.insert(0, os.path.join(root, 'packages', *p.split('/')))",
    "import test_decided as t",
    "w = t.world(tmp)",
    "t.tick(w, t.at(10, 0))",
    "w.cache.summary('SPX', t.NEXT, prev_close=6003.0)",
    "t.paper_loop.run_settlements(w.config, w.conn, cache_path=w.cache_path, when=t.at(9, 31, t.NEXT))",
    "w.conn.execute('UPDATE automations_positions SET exit_time = ?', (f'{t.NEXT}T09:31:00-04:00',))",
    "w.conn.commit()",
    "db = w.conn.execute('PRAGMA database_list').fetchone()[2]",
    "print(json.dumps({'db': db, 'name': t.ARM, 'session': t.DAY, 'all': t.every(w), 'one': t.one(w), 'rule': t.rule(w)}))",
  ].join("\n");
  const out = spawnSync("python", ["-c", script, REPO, made], { encoding: "utf-8", timeout: 90_000 });
  if (out.status !== 0) return null;
  const got = JSON.parse(out.stdout.trim().split("\n").pop() ?? "{}");
  fs.copyFileSync(got.db, path.join(made, "paper_trades.db"));
  return got;
}
const theirs = moduleDecisions();

describe.skipIf(theirs === null)("the reader reads what the module itself prints", () => {
  afterAll(() => {
    closePooledDbs();
    fs.rmSync(made, { recursive: true, force: true });
  });

  it("finds every field the page reads, and each day's net is the history tab's", async () => {
    const { all, one, rule, name, session } = theirs!;
    setAutomationsDecidedCaller((argv) => ({
      ok: true,
      json: { ok: true, ...(argv[0] === "decided" ? all : argv[0] === "decided-one" ? one : rule) },
      error: null,
    }));
    const t = await readAutomationsDecided({ range: DATES, automation: null, symbol: null }, 1);
    expect([t.decided, t.counts.entered, t.trades]).toEqual([1, 1, 1]);
    for (const row of t.rows) for (const [k, v] of Object.entries(row)) expect(v, k).not.toBeUndefined();
    for (const [k, v] of Object.entries(t.ends[0]!.trades[0]!)) expect(v, k).not.toBeUndefined();

    const d = await readAutomationDecidedOne(name, session, 1);
    const r = await readAutomationDecidedRule(name, session, DATES, 1);
    // Every key the page's types name is the module's own: a blank the reader fills in would hide a renamed one.
    const keys = (x: object) => Object.keys(x).filter((k) => k !== "ok" && k !== "error");
    const camel = (k: string) => k.replace(/_([a-z])/g, (_, c: string) => c.toUpperCase());
    expect(keys(d).sort()).toEqual(keys(one).map(camel).sort());
    expect(keys(r).sort()).toEqual(
      keys(rule)
        .map(camel)
        .filter((k) => k !== "name" && k !== "session")
        .sort(),
    );
    expect([d.kind, d.tries.length, d.opened!.positionId]).toEqual(["entered", 1, t.ends[0]!.trades[0]!.positionId]);
    expect(r.found).toBe(true);

    const book = readAutomationsClosed(
      { paths: { automationsDir: made } } as unknown as ConsoleConfig,
      { range: DATES, automation: null, symbol: null, ending: null, at: null, show: 1000 },
      { available: false, holidays: [], earlyCloses: [] },
    );
    expect(t.ends.map((e) => [e.session, e.trades.length, e.net])).toEqual(book.days.map((x) => [x.day, x.trades, x.net]));
    expect(d.opened!.net).toBe(book.money.net);
  });
});

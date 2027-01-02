import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import type { AutomationsOpen } from "@console/shared";
import { readAutomationsOpen, setAutomationsOpenCaller } from "../src/readers/automationsOpen.js";

/** The open read: the module's `cli open` with its keys in camelCase, a failure never an empty book. The last block
 *  runs the module's own `openread.read` over a ledger the real paper loop wrote, so a renamed key fails here. */
afterEach(() => setAutomationsOpenCaller());

describe("readAutomationsOpen", () => {
  it("says why when the module could not be asked or refused, and holds no figure then", async () => {
    setAutomationsOpenCaller(() => ({ ok: false, json: null, error: "not installed" }));
    const d = await readAutomationsOpen();
    expect([d.ok, d.error, d.trades.length, d.total.net]).toEqual([false, "not installed", 0, null]);
    setAutomationsOpenCaller(() => ({ ok: true, json: { ok: false, error: "arms: bad" }, error: null }));
    expect((await readAutomationsOpen()).error).toBe("arms: bad");
  });

  it("reads a machine with no ledger as absent, not as a failure", async () => {
    setAutomationsOpenCaller(() => ({ ok: true, json: { ok: true, absent: true, trades: [] }, error: null }));
    const d = await readAutomationsOpen();
    expect([d.ok, d.absent]).toEqual([true, true]);
  });

  it("keeps a symbol as the module keyed it", async () => {
    setAutomationsOpenCaller(() => ({ ok: true, json: { ok: true, absent: false, prices: { INDX: { spot: 2471 } } }, error: null }));
    expect((await readAutomationsOpen()).prices).toEqual({ INDX: { spot: 2471 } });
  });
});

const REPO = path.resolve(__dirname, "..", "..", "..", "..");

function moduleOpen(): Record<string, unknown> | null {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "automations-open-"));
  const script = [
    "import json, os, sys, pathlib",
    "root, tmp = sys.argv[1], pathlib.Path(sys.argv[2])",
    "os.environ['CHERRYPICK_HOME'] = str(tmp / 'home')",
    "sys.path.insert(0, os.path.join(root, 'packages', 'core'))",
    "sys.path.insert(0, os.path.join(root, 'packages', 'automations', 'src'))",
    "sys.path.insert(0, os.path.join(root, 'packages', 'automations', 'tests'))",
    "from datetime import date",
    "from test_paper_loop import DAY, at, tick, world",
    "from cherrypick.automations import openread",
    "w = world(tmp)",
    "tick(w, at(10, 0)); tick(w, at(10, 30))",
    "print(json.dumps(openread.read(w.arms, w.conn, today=date.fromisoformat(DAY), now_minute=720), default=str))",
  ].join("\n");
  const out = spawnSync("python", ["-c", script, REPO, tmp], { encoding: "utf-8", timeout: 90_000 });
  if (out.status !== 0 || typeof out.stdout !== "string") return null;
  try {
    return JSON.parse(out.stdout.trim().split("\n").pop() ?? "") as Record<string, unknown>;
  } catch {
    return null;
  }
}

const theirs = moduleOpen();

describe.skipIf(theirs === null)("the reader reads what the module itself prints", () => {
  it("finds every field the page reads", async () => {
    setAutomationsOpenCaller(() => ({ ok: true, json: theirs, error: null }));
    const d: AutomationsOpen = await readAutomationsOpen();
    const t = d.trades[0]!;
    for (const k of [
      "positionId",
      "automation",
      "group",
      "symbol",
      "entrySession",
      "entryTime",
      "entrySpot",
      "rolled",
      "expiration",
      "quantity",
      "legs",
      "entryValue",
      "entryFees",
      "entrySlippage",
      "maxLoss",
      "mark",
      "since",
      "net",
      "best",
      "worst",
      "near",
      "nextExit",
      "closing",
      "ends",
      "path",
    ] satisfies Array<keyof typeof t>)
      expect(t[k], k).toBeDefined();
    expect(Object.keys(t.path).sort()).toEqual(["gapMinutes", "openMinute", "points", "sessions"]);
    expect(Object.keys(t.mark!).sort()).toEqual(["older", "session", "time", "value"]);
    expect(t.path.sessions[0]!.closeMinute).toBe(960);
    expect(t.nextExit.overdue).toBe(false);
    expect(Object.keys(d.total).sort()).toEqual(
      ["entryFees", "entrySlippage", "entryValue", "maxLoss", "net", "open", "past", "rolled", "since", "unpriced", "worth"].sort(),
    );
    expect(d.byAutomation[0]!.maxOpen).toBeDefined();
    expect(d.byDay[0]!.hows.length).toBeGreaterThan(0);
    expect(d.week.next).toBe(false);
    expect(d.prices[t.symbol]!.spot).toBeGreaterThan(0);
  });
});

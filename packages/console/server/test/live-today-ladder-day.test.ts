import { describe, expect, it } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { ConsoleConfig } from "../src/config.js";
import { endedArm, ladderDayLines } from "../src/readers/liveToday.js";

/** The Live page's ladder card after the session: the arm journal says it was armed, and the journal's
 *  dry-run rows say what it would have rested. */

function homeWith(lines: object[]): ConsoleConfig {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "live-ladder-day-"));
  fs.mkdirSync(path.join(home, "data", "live"), { recursive: true });
  fs.writeFileSync(path.join(home, "data", "live", "arm_events.jsonl"), `${lines.map((l) => JSON.stringify(l)).join("\n")}\nnot json\n`);
  return { paths: { cherrypick: home } } as unknown as ConsoleConfig;
}

describe("the session's ended arm", () => {
  it("reads the arm and the disarm for the module and the session only", () => {
    const config = homeWith([
      { at: "2026-12-01T02:11:04-05:00", module: "ladder", event: "arm", armed_for: "2026-12-01", actor: "live-ladder-start" },
      { at: "2026-12-01T09:30:00-05:00", module: "meic", event: "disarm", record_date: "2026-12-01", reason: "x" },
      {
        at: "2026-12-01T20:00:03-05:00",
        module: "ladder",
        event: "disarm",
        record_date: "2026-12-01",
        actor: "ladder-tick",
        reason: "past_disarm_at",
      },
      { at: "2026-11-30T20:00:03-05:00", module: "ladder", event: "disarm", record_date: "2026-11-30", reason: "past_disarm_at" },
    ]);
    expect(endedArm(config, "ladder", "2026-12-01")).toEqual({ armedAt: "02:11", endedAt: "20:00", reason: "past_disarm_at" });
    expect(endedArm(config, "ladder", "2026-11-29")).toBeNull();
  });

  it("is none while the arm has not ended, and with no journal", () => {
    const config = homeWith([{ at: "2026-12-01T02:11:04-05:00", module: "ladder", event: "arm", armed_for: "2026-12-01" }]);
    expect(endedArm(config, "ladder", "2026-12-01")).toBeNull();
    expect(
      endedArm({ paths: { cherrypick: path.join(os.tmpdir(), "no-such-home-xyz") } } as unknown as ConsoleConfig, "ladder", "2026-12-01"),
    ).toBeNull();
  });
});

describe("the ladder card's day lines", () => {
  const row = (over: object) => ({
    id: 1,
    tradeDate: "2026-12-01",
    arm: "session",
    symbol: "TQQQ",
    mode: "dry_run",
    reason: "would place buy TQQQ ldr.b.TQQQ.20261201.1.10x4684",
    occurrences: 1,
    firstTs: null,
    lastTs: null,
    detail: JSON.stringify({ shares: 10, limit: 46.84 }),
    ...over,
  });
  it("names each buy a dry-run loop would rest that session, with its shares and limit", () => {
    const lines = ladderDayLines(
      [
        row({}),
        row({ tradeDate: "2026-11-30" }),
        row({ mode: "blocked", reason: "name_cap_full" }),
        row({ reason: "would cancel buy TQQQ x" }),
      ],
      "2026-12-01",
      0,
      0,
    );
    expect(lines).toEqual([
      { label: "Bought", value: "0" },
      { label: "Sold", value: "0" },
      { label: "Would have rested", value: "buy 10 TQQQ at 46.84" },
    ]);
  });
});

import { afterEach, describe, expect, it } from "vitest";
import { lineFrom, readGroupUnits, setGroupsReadCaller } from "../src/readers/automationGroupsRead.js";

/**
 * The group read: the automations package's answer passed through, its lines put in the performance
 * page's own shape and nothing else computed. Shown to fail: with `net_stress` read as `netStress`, the
 * line test read 0 for the stress net.
 */

const LINE = {
  trades: 2,
  net: -200,
  gross: -194,
  fees: 2,
  settlement: 0,
  slippage: 4,
  net_stress: -202,
  net_mid: -196,
  wins: 1,
  mean: -100,
  worst: -500,
  drawdown: 500,
  curve: [
    { x: "2026-11-02", y: 300 },
    { x: "2026-11-03", y: -200 },
  ],
};

afterEach(() => setGroupsReadCaller());

describe("the group read", () => {
  it("puts the package's line in the page's shape", () => {
    const l = lineFrom(LINE);
    expect([l.netStress, l.netMid, l.drawdown, l.curve.length]).toEqual([-202, -196, 500, 2]);
    expect(lineFrom(undefined)).toMatchObject({ trades: 0, net: 0, mean: null, curve: [] });
  });

  it("carries the floor-settled count and the net without them, and reads a line without them as measured", () => {
    const l = lineFrom({ ...LINE, net: -300, floor_settled: 2, net_priced: 50 });
    expect([l.floorSettled, l.netPriced]).toEqual([2, 50]);
    expect(lineFrom({ ...LINE, floor_settled: 1, net_priced: null }).netPriced).toBeNull();
    const old = lineFrom(LINE);
    expect([old.floorSettled, old.netPriced]).toEqual([0, old.net]);
  });

  it("carries the module's counts by kind, and reads a line from before them as its floor count alone", () => {
    const l = lineFrom({ ...LINE, floor_settled: 1, net_priced: 50, modeled: { floor_settled: 1, bounded: 2 } });
    expect(l.modelled).toEqual({ floor_settled: 1, bounded: 2 });
    expect(lineFrom({ ...LINE, floor_settled: 2, net_priced: 50 }).modelled).toEqual({ floor_settled: 2 });
    expect(lineFrom(LINE).modelled).toEqual({});
  });

  it("passes every group and the automations in none through", async () => {
    setGroupsReadCaller(() => ({
      ok: true,
      error: null,
      json: {
        ok: true,
        groups: [
          {
            name: "g",
            members: ["a", "b"],
            line: LINE,
            risk: { peak: 1600, session: "2026-11-06", cap: 2000, of_cap: 0.8 },
            together: null,
          },
        ],
        ungrouped: { members: ["c"], line: { ...LINE, net: 999 } },
      },
    }));
    const out = await readGroupUnits(1);
    expect(out.error).toBeNull();
    expect(out.groups[0]!.risk).toEqual({ peak: 1600, session: "2026-11-06", cap: 2000, of_cap: 0.8 });
    expect(out.groups[0]!.line.netStress).toBe(-202);
    expect(out.ungrouped).toMatchObject({ members: ["c"], line: { net: 999 } });
  });

  it("adds what each group holds open, and gives no figure once one of its trades is unpriced", async () => {
    setGroupsReadCaller(() => ({
      ok: true,
      error: null,
      json: {
        ok: true,
        groups: [
          { name: "g", members: ["a", "b", "idle"], line: LINE },
          { name: "h", members: ["d", "e"], line: LINE },
          { name: "i", members: ["idle"], line: LINE },
        ],
        ungrouped: { members: ["c"], line: LINE },
      },
    }));
    const open = {
      a: { positions: 2, marked: 10.1 },
      b: { positions: 1, marked: -30.25 },
      c: { positions: 1, marked: 5 },
      d: { positions: 1, marked: 7 },
      e: { positions: 2, marked: null },
    };
    const out = await readGroupUnits(3, open);
    expect(out.groups.map((g) => g.open)).toEqual([{ positions: 3, marked: -20.15 }, { positions: 3, marked: null }, null]);
    expect(out.ungrouped.open).toEqual({ positions: 1, marked: 5 });
  });

  it("carries the stretch the worst fall ran over, and none where the package gives none that fits", () => {
    expect(lineFrom({ ...LINE, fall: { start: 0, end: 1 } }).fall).toEqual({ start: 0, end: 1 });
    expect(lineFrom({ ...LINE, fall: { start: null, end: 1 } }).fall).toEqual({ start: null, end: 1 });
    for (const bad of [undefined, null, { start: 0, end: 2 }, { start: 1, end: 1 }, { start: 0.5, end: 1 }])
      expect(lineFrom({ ...LINE, fall: bad }).fall).toBeNull();
  });

  it("says why when the package refuses", async () => {
    setGroupsReadCaller(() => ({ ok: true, error: null, json: { ok: false, error: "groups.x: no arm belongs to this group" } }));
    expect((await readGroupUnits(2)).error).toBe("groups.x: no arm belongs to this group");
  });
});

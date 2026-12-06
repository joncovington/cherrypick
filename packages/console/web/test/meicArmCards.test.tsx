import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { armParamTarget } from "../src/components/armpage/ModuleArmPage";
import type { ArmRailEntry } from "../src/components/Attempts";
import type { ForestArm } from "../src/pages/Meic/MeicForestCard";
import type { ModulePerformanceGroup } from "@console/shared";
import { armNetAndSessions } from "../src/components/performance/ArmStrip";
import { ArmTileView, armRecord, armTiles, perfStatus, type ArmPerf, type ArmTile } from "../src/pages/Meic/MeicArmCards";
import { meicArmHref } from "../src/pages/Meic/MeicArmPage";

/** MEIC's arms board (2026-11-04): a tile per arm from the forest and attempts reads the page makes. */

const prices = [5800, 5850, 5900];

function forestArm(arm: string, entered: number, realisedNet: number, stopped = 0, open = entered - stopped): ForestArm {
  return {
    arm,
    positions: [],
    prices,
    pnl: [-100, 200, -100],
    outcome: { entered, stopped, expired: 0, open, realisedNet },
    perPosition: [],
  };
}

function rail(arm: string, attempts: number, fills: number, refusals: Record<string, number>): ArmRailEntry {
  return {
    arm,
    attempts,
    fills,
    sessionsSeen: 1,
    sessionsWithFills: fills > 0 ? 1 : 0,
    resolvedToday: null,
    doubleStoppedToday: null,
    refusals,
    lastRefusal: null,
    lastAttemptTs: null,
    lastFillTs: null,
  };
}

const tile = (t: ArmTile, spot: number | null, to = "/meic/arm/x", perf: ArmPerf = { status: "loading" }) =>
  renderToString(
    <MemoryRouter>
      <ArmTileView t={t} spot={spot} to={to} perf={perf} />
    </MemoryRouter>,
  );

function text(html: string): string {
  return html
    .replace(/<!-- -->/g, "")
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

describe("the MEIC arm tiles", () => {
  it("orders arms by realised net high to low, and names each arm's commonest refusal and its share", () => {
    const tiles = armTiles(
      [forestArm("a", 4, 120), forestArm("b", 5, -80, 2), forestArm("c", 3, 300)],
      [rail("a", 100, 4, { cadence_blocked: 60, window_blocked: 36 }), rail("b", 200, 5, { sign_rule_blocked: 50 }), rail("c", 40, 3, {})],
    );
    expect(tiles.map((t) => t.arm)).toEqual(["c", "a", "b"]);
    expect(tiles.find((t) => t.arm === "a")!.refusal).toEqual({ reason: "too soon after its last entry", count: 60, of: 100 });
    expect(tiles.find((t) => t.arm === "c")!.refusal).toBeNull();
  });

  it("sets control apart while it trades on another scale, and sorts it last whatever its net", () => {
    const tiles = armTiles([forestArm("control", 296, 900), forestArm("a", 5, 10), forestArm("b", 6, -40)], []);
    expect(tiles.map((t) => t.arm)).toEqual(["a", "b", "control"]);
    expect(tiles.find((t) => t.arm === "control")!.otherScale).toBe(true);
    // A control on the arms' own scale is an arm like the rest.
    const same = armTiles([forestArm("control", 6, 900), forestArm("a", 5, 10), forestArm("b", 6, -40)], []);
    expect(same[0]!.arm).toBe("control");
    expect(same[0]!.otherScale).toBe(false);
  });

  it("keeps an arm that only checked entries, with no book to draw", () => {
    const tiles = armTiles([forestArm("a", 2, 50)], [rail("a", 30, 2, {}), rail("quiet", 80, 0, { window_blocked: 80 })]);
    const quiet = tiles.find((t) => t.arm === "quiet")!;
    expect(quiet.entered).toBe(0);
    expect(quiet.realised).toBeNull();
    const html = text(tile(quiet, null));
    expect(html).toContain("no book to draw");
    expect(html).toContain("0 filled of 80 checks");
    expect(html).toContain("80 of 80 refused: outside its entry times, on a no-entry day, or at an entry limit");
    expect(html).not.toContain("100%");
  });

  it("a losing arm's tile is red, a control on another scale is dashed and not ranked", () => {
    const [a, , control] = armTiles(
      [forestArm("control", 296, 900), forestArm("a", 5, -10), forestArm("b", 6, -40)],
      [rail("control", 312, 296, {})],
    );
    const loss = tile(a!, 5850);
    expect(loss).toContain("is-neg");
    expect(loss).toContain("pnl-neg");
    const ctl = tile(control!, 5850);
    expect(ctl).toContain("is-other-scale");
    expect(text(ctl)).toContain("another scale");
    expect(text(ctl)).toContain("not ranked");
  });

  it("a tile opens the arm's page, keeping the page's query", () => {
    const [a] = armTiles([forestArm("bp-10k", 5, 10)], []);
    const out = tile(a!, null, `${meicArmHref("bp-10k")}?mode=live`);
    expect(out).toContain('href="/meic/arm/bp-10k?mode=live"');
    expect(out).not.toContain("<button");
  });

  it("an old ?arm= link goes to that arm's page with the rest of its query", () => {
    expect(armParamTarget(new URLSearchParams("arm=bp-10k&mode=live"), meicArmHref)).toBe("/meic/arm/bp-10k?mode=live");
    expect(armParamTarget(new URLSearchParams("arm=advised:late window"), meicArmHref)).toBe("/meic/arm/advised%3Alate%20window");
    expect(armParamTarget(new URLSearchParams("arm="), meicArmHref)).toBeNull();
    expect(armParamTarget(new URLSearchParams("mode=live"), meicArmHref)).toBeNull();
  });

  it("says each refusal in words, and an outcome it does not know by its own name", () => {
    const refusal = (key: string) => armTiles([], [rail("a", 10, 0, { [key]: 4 })])[0]!.refusal!.reason;
    expect(refusal("duplicate_blocked")).toBe("the same structure already held");
    expect(refusal("gate_blocked")).toBe("an entry gate or a wait");
    expect(refusal("no_candidate")).toBe("no candidate it could enter");
    // An entry that cleared every gate and did not fill was turned away by no rule.
    const unfilled = armTiles([], [rail("a", 10, 0, { no_fill: 6, window_blocked: 3 })])[0]!.refusal!;
    expect(unfilled).toEqual({ reason: "outside its entry times, on a no-entry day, or at an entry limit", count: 3, of: 10 });
    expect(armTiles([], [rail("a", 10, 0, { no_fill: 6 })])[0]!.refusal).toBeNull();
    expect(refusal("new_rule_blocked")).toBe("new rule blocked");
  });

  it("labels the big figure as this session's, so a good day is not read as the arm's record", () => {
    const [a] = armTiles([forestArm("bp-25k", 44, 4800.06)], [rail("bp-25k", 392, 44, { sign_rule_blocked: 125 })]);
    const html = text(tile(a!, null));
    expect(html).toMatch(/this session \+\$4,800\.06/);
    expect(tile(a!, null)).toContain('aria-label="bp-25k: this session +$4,800.06"');
    expect(html).toContain("44 filled of 392 checks");
    expect(html).toContain("125 of 392 refused: the sign rule, or a strike already held");
    expect(tile(a!, null)).toContain('style="width:31.9%"');
  });

  it("draws no refusal bar for an arm with no refusal, nor for control on another scale", () => {
    const [a] = armTiles([forestArm("a", 4, 10)], [rail("a", 40, 4, {})]);
    expect(tile(a!, null)).toContain('style="width:0%"');
    expect(tile(a!, null)).not.toContain("<span></span>");
    expect(text(tile(a!, null))).not.toContain("refused");
    const c = armTiles([forestArm("control", 296, 900), forestArm("a", 5, 10)], [rail("control", 400, 296, { window_blocked: 104 })]).find(
      (t) => t.arm === "control",
    )!;
    expect(c.refusal).not.toBeNull();
    expect(tile(c, null)).toContain('style="width:0%"');
  });
});

const group = (tag: string, nets: Array<[string, number]>, net = 15736.17, sessions = 44): ModulePerformanceGroup =>
  ({ tag, reading: { net_pnl: net, sessions }, sessionNets: nets, tradeNets: [] }) as unknown as ModulePerformanceGroup;

const days = Array.from({ length: 12 }, (_, i): [string, number] => [
  `2026-11-${String(i + 10).padStart(2, "0")}`,
  i % 3 === 0 ? -100 * (i + 1) : 50 * (i + 1),
]);

describe("each arm's record on its tile", () => {
  it("is its net and sessions since the window opens, and its last ten sessions with a close", () => {
    const r = armRecord(group("bp-25k", days), null)!;
    expect(r.net).toBe(15736.17);
    expect(r.sessions).toBe(44);
    expect(r.last.map(([d]) => d)).toEqual(days.slice(-10).map(([d]) => d));
  });

  it("ends at the session the page reads, so its last bar is this session", () => {
    const r = armRecord(group("bp-25k", days), "2026-11-15")!;
    expect(r.last.at(-1)![0]).toBe("2026-11-15");
    expect(r.last).toHaveLength(6);
    // Its net and sessions stop there too, not at the window's last close.
    expect(r.net).toBe(days.slice(0, 6).reduce((n, [, v]) => n + v, 0));
    expect(r.sessions).toBe(6);
  });

  it("is none for an arm with no close in the window", () => {
    expect(armRecord(undefined, null)).toBeNull();
    expect(armRecord(group("x", []), null)).toBeNull();
    expect(armRecord(group("bp-25k", days), "2026-11-01")).toBeNull();
  });

  it("draws the strip with its dates and the record under it, scaled within the tile", () => {
    const perf: ArmPerf = { status: "ok", groups: [group("bp-25k", days)], from: "2026-08-21" };
    const [a] = armTiles([forestArm("bp-25k", 44, 4800.06)], [], perf, null);
    const out = tile(a!, null, undefined, perf);
    const html = text(out);
    expect(html).toContain("last 10 sessions with a close");
    expect(html).toContain("12 Nov");
    expect(html).toContain("21 Nov");
    expect(html).toContain("since 21 Aug +$15,736.17 over 44 sessions");
    expect(out.match(/class="meic-arm-day"/g)).toHaveLength(10);
    // The largest move fills its half; the rest scale to it.
    expect(out).toContain('style="height:100%"');
  });

  it("says when the arm has no close in the window, and what the board waits on otherwise", () => {
    const empty: ArmPerf = { status: "ok", groups: [], from: "2026-08-21" };
    const [a] = armTiles([forestArm("new", 1, 5)], [], empty, null);
    expect(text(tile(a!, null, undefined, empty))).toContain("no close since 21 Aug");
    expect(text(tile(a!, null))).toContain("reading its record");
    expect(text(tile(a!, null, undefined, { status: "failed" }))).toContain("its record could not be read");
  });

  it("reads the board's state from the performance query, in live as in paper", () => {
    const ok = { ok: true, groups: [], era: { from: "2026-08-21" } } as never;
    expect(perfStatus({ data: undefined, isError: false })).toEqual({ status: "loading" });
    expect(perfStatus({ data: undefined, isError: true })).toEqual({ status: "failed" });
    expect(perfStatus({ data: { ok: false } as never, isError: false })).toEqual({ status: "failed" });
    expect(perfStatus({ data: ok, isError: false })).toEqual({ status: "ok", groups: [], from: "2026-08-21" });
    const g = group("a", days);
    const full = { ok: true, groups: [g], era: { from: null } } as never;
    expect(perfStatus({ data: full, isError: false })).toEqual({ status: "ok", groups: [g], from: null });
  });

  it("puts each bar on its own side, scaled to the largest move whatever its sign", () => {
    const perf: ArmPerf = {
      status: "ok",
      groups: [
        group("a", [
          ["2026-11-10", -1000],
          ["2026-11-11", 500],
        ]),
      ],
      from: "2026-08-21",
    };
    const out = tile(armTiles([forestArm("a", 2, 1)], [], perf, null)[0]!, null, undefined, perf);
    expect(out).toContain('<span class="meic-arm-up"></span><span class="meic-arm-down"><span style="height:100%"></span></span>');
    expect(out).toContain('<span class="meic-arm-up"><span style="height:50%"></span></span><span class="meic-arm-down"></span>');
    expect(out).toContain('aria-label="a, last 2 sessions with a close: 10 Nov -$1,000.00, 11 Nov +$500.00"');
    // A move far smaller than the largest keeps a sliver rather than reading as flat.
    const tiny: ArmPerf = {
      status: "ok",
      groups: [
        group("a", [
          ["2026-11-10", -1000],
          ["2026-11-11", 3],
        ]),
      ],
      from: "2026-08-21",
    };
    expect(tile(armTiles([forestArm("a", 2, 1)], [], tiny, null)[0]!, null, undefined, tiny)).toContain(
      '<span class="meic-arm-up"><span style="height:1%"></span></span>',
    );
    // A strip of flat sessions draws no bar and no NaN.
    const flat: ArmPerf = { status: "ok", groups: [group("a", [["2026-11-10", 0]])], from: "2026-08-21" };
    const zero = tile(armTiles([forestArm("a", 1, 0)], [], flat, null)[0]!, null, undefined, flat);
    expect(zero).not.toContain("NaN");
    expect(zero).not.toContain("height:");
  });

  it("gives each arm its own group's record, ending at the session the board reads", () => {
    const perf: ArmPerf = {
      status: "ok",
      groups: [group("a", days, 111, 12), group("b", days.slice(0, 2), -222, 2)],
      from: "2026-08-21",
    };
    const tiles = armTiles([forestArm("a", 2, 10), forestArm("b", 2, 5)], [], perf, "2026-11-15");
    const a = tiles.find((t) => t.arm === "a")!.record!;
    const b = tiles.find((t) => t.arm === "b")!.record!;
    // a closed past the picked session, so its record is cut there; b closed before it and keeps its reading.
    expect(a.net).toBe(days.slice(0, 6).reduce((n, [, v]) => n + v, 0));
    expect(a.last.at(-1)![0]).toBe("2026-11-15");
    expect(b.net).toBe(-222);
    expect(b.last).toHaveLength(2);
  });

  it("says no close on record when the window has no start", () => {
    const none: ArmPerf = { status: "ok", groups: [], from: null };
    expect(text(tile(armTiles([forestArm("new", 1, 5)], [], none, null)[0]!, null, undefined, none))).toContain("no close on record");
  });

  it("falls back to the closes when the reading has no net or sessions", () => {
    const g = { tag: "a", reading: {}, sessionNets: days.slice(0, 3), tradeNets: [] } as unknown as ModulePerformanceGroup;
    expect(armNetAndSessions(g)).toEqual({ net: null, sessions: 3 });
  });

  it("says fewer than ten where the arm has fewer", () => {
    const perf: ArmPerf = { status: "ok", groups: [group("bp-25k", days.slice(0, 4), 10, 4)], from: "2026-08-21" };
    const [a] = armTiles([forestArm("bp-25k", 44, 1)], [], perf, null);
    const html = text(tile(a!, null, undefined, perf));
    expect(html).toContain("last 4 sessions with a close");
    expect(html).toContain("over 4 sessions");
    const one: ArmPerf = { status: "ok", groups: [group("bp-25k", days.slice(0, 1), 10, 1)], from: "2026-08-21" };
    expect(text(tile(armTiles([forestArm("bp-25k", 1, 1)], [], one, null)[0]!, null, undefined, one))).toContain("over 1 session ");
  });
});

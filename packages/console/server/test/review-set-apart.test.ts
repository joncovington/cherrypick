import { describe, it, expect, beforeEach } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { ConsoleConfig } from "../src/config.js";
import { readReview } from "../src/readers/review.js";

/**
 * #1762: from fact set v11 MEIC's return on risk is the arms' own, and the set carries `pooled` (the
 * arms' figures it is of) and `set_apart` (control and the advised arms, each on its own line). The
 * review row reads the pooled arms, so its net and its return are of the same trades, and names
 * what it left out. A v10 set has neither and reads as it always did.
 */

let tmp: string;
let config: ConsoleConfig;

const ret = (net: number, capital: number) => ({ net, capital_at_risk: capital, on_max_risk: net / capital });

function writeFacts(session: string, factVersion: number, meic: Record<string, unknown>): void {
  fs.writeFileSync(
    path.join(tmp, "review", `eod-${session}.json`),
    JSON.stringify({ session, status: "final", fact_version: factVersion, modules: { meic: { ok: true, ...meic } } }),
  );
}

const results = { closed: 388, gross: 62318.38, cost: 388, net: 61930.38, wins: 350 };
const sample = { n: 388, effective_n: 1, single_event: true, breaks: [] };

beforeEach(() => {
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-review-apart-"));
  fs.mkdirSync(path.join(tmp, "review"), { recursive: true });
  fs.writeFileSync(path.join(tmp, "config.json"), JSON.stringify({}));
  config = {
    port: 0,
    paths: { reviewDir: path.join(tmp, "review"), orchestratorConfig: path.join(tmp, "config.json") },
  } as unknown as ConsoleConfig;
});

describe("the review row of a module that sets arms apart", () => {
  it("reads the pooled arms, net and return alike, and lists each group left out", () => {
    writeFacts("2026-12-04", 11, {
      results,
      sample,
      return: ret(7048.56, 38765.03),
      pooled: {
        closed: 69,
        gross: 7117.56,
        cost: 69,
        net: 7048.56,
        wins: 50,
        losses: 19,
        return: ret(7048.56, 38765.03),
        sample: { n: 69, effective_n: 2, single_event: false },
      },
      set_apart: {
        control: {
          arms: ["control"],
          closed: 319,
          gross: 55200.81,
          cost: 319,
          net: 54881.81,
          wins: 300,
          losses: 19,
          return: ret(54881.81, 246421.11),
          sample: { ...sample, n: 319 },
        },
      },
    });
    const m = readReview(config).current?.modules[0];
    expect(m).toBeDefined();
    expect([m?.closed, m?.net, m?.gross, m?.wins, m?.n]).toEqual([69, 7048.56, 7117.56, 50, 69]);
    // The row's sample is the pooled arms', not the whole ledger's single event; breaks stay the ledger's.
    expect([m?.events, m?.singleEvent]).toEqual([2, false]);
    expect(m?.breaks).toEqual([]);
    expect(m?.capitalAtRisk).toBe(38765.03);
    expect(m?.setApart).toEqual([
      {
        group: "control",
        arms: ["control"],
        closed: 319,
        net: 54881.81,
        wins: 300,
        capitalAtRisk: 246421.11,
        onMaxRisk: 54881.81 / 246421.11,
      },
    ]);
    // Each line is rounded to the cent on its own, so the lines may sum a cent from the whole (they do on 2026-12-04).
    expect(Math.abs((m?.net ?? 0) + (m?.setApart ?? []).reduce((a, g) => a + g.net, 0) - results.net)).toBeLessThanOrEqual(0.011);
  });

  it("a MEIC set written before v11 is split from its arm rows, so the row agrees with the era", () => {
    const g = (closed: number, net: number, capital: number) => ({
      closed,
      gross: net + closed,
      cost: closed,
      net,
      wins: closed,
      return: ret(net, capital),
    });
    writeFacts("2026-12-02", 10, {
      results,
      sample,
      return: ret(61930.38, 285186.14),
      by_arm: { "bp-25k": g(44, 4800, 20000), "bp-10k": g(25, 2248.56, 18765.03), control: g(319, 54881.82, 246421.11) },
    });
    const { current, era } = readReview(config);
    const m = current?.modules[0];
    expect([m?.closed, m?.net, m?.capitalAtRisk]).toEqual([69, 7048.56, 38765.03]);
    expect(m?.onMaxRisk).toBeCloseTo(7048.56 / 38765.03, 9);
    expect(m?.setApart.map((l) => [l.group, l.arms, l.closed, l.net])).toEqual([["control", ["control"], 319, 54881.82]]);
    // Its events are the session's, which the arm rows do not carry; its count is the arms'.
    expect([m?.n, m?.events, m?.singleEvent]).toEqual([69, 1, true]);
    expect(era.netByModule["meic"]).toBeCloseTo(m?.net ?? 0, 9);
  });

  it("a set with no arm rows reads its whole-ledger results and sets nothing apart", () => {
    writeFacts("2026-12-03", 10, { results, sample, return: ret(61930.38, 285186.14) });
    const m = readReview(config).current?.modules[0];
    expect([m?.closed, m?.net]).toEqual([388, 61930.38]);
    expect(m?.setApart).toEqual([]);
  });

  it("the era adds up MEIC's arms alone, from the arm rows, in a set of either version", () => {
    const byArm = {
      "bp-25k": { closed: 2, net: 30 },
      unassigned: { closed: 1, net: 10 },
      control: { closed: 300, net: 5000 },
      "advised:entry-window-1330": { closed: 40, net: -700 },
    };
    // A set written before v8 spells its arm rows `by_profile`.
    writeFacts("2026-12-03", 7, { results: { ...results, net: 4340, closed: 343 }, sample, by_profile: byArm });
    writeFacts("2026-12-04", 11, {
      results: { ...results, net: 4340, closed: 343 },
      sample,
      by_arm: byArm,
      pooled: { closed: 3, net: 40 },
      set_apart: {},
    });
    const { era } = readReview(config);
    expect(era.netByModule["meic"]).toBe(80);
    expect(era.closedByModule["meic"]).toBe(6);
    expect(era.trendByModule["meic"]?.map((t) => t.net)).toEqual([40, 40]);
  });
});

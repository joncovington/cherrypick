import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { UnderwaterCard, drawnDepths } from "../src/components/performance/UnderwaterCard";

const text = (node: React.ReactElement) => renderToString(node).replace(/<!--\s*-->/g, "");

describe("UnderwaterCard", () => {
  it("says the arm never fell below its high rather than drawing a flat zero as a red band", () => {
    const flat = {
      series: [
        ["2026-11-16", 0],
        ["2026-11-17", 0],
      ] as [string, number][],
      current: 0,
      max: 0,
      typical: 0,
      recovery_days: null,
      episodes: 0,
      closed: 0,
    };
    expect(text(<UnderwaterCard u={flat} firstUnscored={undefined} />)).toContain("Never below its high");
  });

  it("draws the chart when it did fall", () => {
    const fell = {
      series: [
        ["2026-11-16", 0],
        ["2026-11-17", -42.5],
      ] as [string, number][],
      current: -42.5,
      max: -42.5,
      typical: -42.5,
      recovery_days: null,
      episodes: 1,
      closed: 0,
    };
    expect(text(<UnderwaterCard u={fell} firstUnscored={undefined} />)).not.toContain("Never below its high");
  });
});

/**
 * #1858: a session holding a trade with no recorded net has no net, so neither does the fall below the
 * high from it on. The chart stops before that session (`firstUnscored`, from core) and says so; the
 * figures above it are core's over every session and are unchanged until a declared boundary.
 */
describe("UnderwaterCard with a trade whose net is not recorded (#1858)", () => {
  const u = {
    series: [
      ["2026-11-16", 0],
      ["2026-11-17", -42.5],
      ["2026-11-18", -10],
      ["2026-11-19", -80],
    ] as [string, number][],
    current: -80,
    max: -80,
    typical: -42.5,
    recovery_days: null,
    episodes: 1,
    closed: 0,
  };
  const NOTE = "n/r from 2026-11-18: net not recorded on 2 trades; the drawdown chart stops before that session";

  it("draws the fall only before the first session holding one", () => {
    expect(drawnDepths(u, { session: "2026-11-18", records: 2 })).toEqual(u.series.slice(0, 2));
    // A session missing from the series still stops it, by date.
    const gap = { ...u, series: [u.series[0]!, u.series[1]!, u.series[3]!] };
    expect(drawnDepths(gap, { session: "2026-11-18", records: 1 })).toEqual(u.series.slice(0, 2));
    expect(drawnDepths(u, undefined)).toEqual(u.series);
    expect(drawnDepths(u, { session: null, records: 1 })).toEqual(u.series);
  });

  it("says the chart stops and the figures do not, and keeps the figures", () => {
    const out = text(<UnderwaterCard u={u} firstUnscored={{ session: "2026-11-18", records: 2 }} />);
    expect(out).toContain(NOTE);
    expect(out).toContain("the figures above it read every session");
    expect(out).toContain("-$80.00");
    expect(out).toContain("height:9rem");
    expect(text(<UnderwaterCard u={u} firstUnscored={undefined} />)).not.toContain("n/r from");
    expect(text(<UnderwaterCard u={u} firstUnscored={{ session: null, records: 0 }} />)).not.toContain("n/r from");
  });

  it("draws no chart, and never says it stayed at its high, when every fall comes after the cut", () => {
    const out = text(<UnderwaterCard u={u} firstUnscored={{ session: "2026-11-17", records: 1 }} />);
    expect(out).not.toContain("height:9rem");
    expect(out).not.toContain("Never below its high");
    expect(out).toContain("n/r from 2026-11-17: net not recorded on 1 trade;");
  });

  it("never says it stayed at its high when the sessions after the cut are unknown", () => {
    const flat = { ...u, series: u.series.map(([s]) => [s, 0] as [string, number]), current: 0, max: 0, typical: 0, episodes: 0 };
    const out = text(<UnderwaterCard u={flat} firstUnscored={{ session: "2026-11-18", records: 1 }} />);
    expect(out).not.toContain("Never below its high");
    expect(out).toContain("n/r from 2026-11-18");
    expect(text(<UnderwaterCard u={flat} firstUnscored={undefined} />)).toContain("Never below its high");
  });
});

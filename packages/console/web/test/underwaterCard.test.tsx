import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { UnderwaterCard } from "../src/components/performance/UnderwaterCard";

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
    expect(text(<UnderwaterCard u={flat} />)).toContain("Never below its high");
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
    expect(text(<UnderwaterCard u={fell} />)).not.toContain("Never below its high");
  });
});

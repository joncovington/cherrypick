import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MeicPeriodLine, foldPeriods } from "../src/pages/Meic/MeicPeriodLine";

const text = (node: React.ReactElement) =>
  renderToString(node)
    .replace(/<[^>]+>/g, "")
    .replace(/<!-- -->/g, "");

describe("the calendar periods line", () => {
  it("reads a period n/r, with no win rate, while a condor in it has no fees recorded (#1829)", () => {
    const line = text(
      <MeicPeriodLine
        periods={[
          { label: "TODAY", net: null, trades: 2, wins: null, losses: null },
          { label: "WEEK", net: 120, trades: 4, wins: 3, losses: 1 },
        ]}
      />,
    );
    expect(line).toContain("today n/r 2 trades · fees not recorded on every condor");
    expect(line).toContain("week $120.00 4 trades · 75% won");
  });

  it("reads the net alone n/r even where a period's counts came back", () => {
    const line = text(<MeicPeriodLine periods={[{ label: "TODAY", net: null, trades: 2, wins: 1, losses: 0 }]} />);
    expect(line).toContain("today n/r 2 trades · fees not recorded on every condor");
  });

  it("keeps the year beside all time when only one of them reads n/r", () => {
    const folded = foldPeriods([
      { label: "YEAR", net: null, trades: 4, wins: null, losses: null },
      { label: "ALL", net: 120, trades: 4, wins: 3, losses: 1 },
    ]);
    expect(folded.map((p) => p.label)).toEqual(["YEAR", "ALL"]);
  });
});

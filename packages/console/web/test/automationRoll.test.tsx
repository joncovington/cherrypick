import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { ExitsCard } from "../src/pages/Automations/AutomationDid";
import { HISTORY_DEFS } from "../src/pages/Automations/AutomationsPages";
import { howEnded } from "../src/pages/Automations/automationsModels";

describe("a short-leg roll (#1980)", () => {
  it("reads as a roll with the long carried, never the raw reason", () => {
    expect(howEnded("roll")).toBe("rolled: short bought back, long carried");
  });

  it("names the roll in the table of how trades ended", () => {
    const html = renderToString(<ExitsCard exits={[{ kind: "roll", trades: 2, share: 1, run_share: 1, net: 120 }]} />);
    expect(html).toContain("rolled: short bought back, long carried");
  });

  it("names the roll in the history's exit column title", () => {
    const how = HISTORY_DEFS.find((c) => c.id === "how");
    expect(how?.title).toContain("roll (the short bought back and sold again");
  });
});

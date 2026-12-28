import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { earningsArmName } from "@console/shared";
import { SessionCalendar } from "../src/components/performance/SessionCalendar";

const html = (el: React.ReactElement) => renderToString(el).replace(/<!--\s*-->/g, "");

describe("an earnings arm's name", () => {
  it("names a strategy arm by its strategy and a twin by its experiment", () => {
    expect(earningsArmName("strat_test:iron_condor")).toEqual({ name: "iron_condor", twinOf: null });
    expect(earningsArmName("advised:pead-gate-off:iron_fly")).toEqual({ name: "pead-gate-off", twinOf: "iron_fly" });
  });
});

describe("an arm's calendar marks the sessions holding a position", () => {
  it("puts held on a day that closed nothing and explains it once", () => {
    const out = html(
      <SessionCalendar
        days={[
          { date: "2026-11-30", net: 0, quiet: true, held: 3 },
          { date: "2026-12-01", net: 120 },
        ]}
      />,
    );
    expect(out).toContain("● 3 held");
    expect(out).toContain("● held: positions open at the close");
    const plain = html(<SessionCalendar days={[{ date: "2026-12-01", net: 120 }]} />);
    expect(plain).not.toContain("held");
  });
});

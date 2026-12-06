import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { BucketTable } from "../src/pages/Meic/MeicBreakdownsPanel";

describe("the deep breakdowns' bucket table", () => {
  it("reads a bucket with trades but no figures n/r, and an empty one as a dash (#1829)", () => {
    const out = renderToString(
      <BucketTable
        head="wing"
        rows={[
          { bucket: "2-wide", trades: 3, sessions: 1, winPct: null, avgNet: null },
          { bucket: "5-wide", trades: 0, sessions: 0, winPct: null, avgNet: null },
        ]}
      />,
    ).replace(/<!--\s*-->/g, "");
    const row = (b: string) => new RegExp(`<td>${b}</td>[\\s\\S]*?</tr>`).exec(out)?.[0] ?? "";
    expect(row("2-wide").match(/<span class="muted">n\/r<\/span>/g)).toHaveLength(2);
    expect(row("5-wide")).not.toContain("n/r");
  });
});

import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { CardWait } from "../src/components/CardWait";

describe("the loading placeholder", () => {
  it("says loading in words and hides its blocks from a screen reader", () => {
    const html = renderToString(<CardWait shape="table" rows={4} height="9rem" />);
    expect(html).toContain('<span class="visually-hidden">loading</span>');
    expect(html).toContain('aria-hidden="true"');
    expect(html).toContain("min-height:9rem");
    expect(html.match(/<div>/g)).toHaveLength(4);
  });

  it("guard: a first load draws CardWait, not a line of its own", () => {
    // The clock's own blank, and the table rows that keep a table's real head.
    const own = ["StatusHeader.tsx", "DataTable.tsx", "CardWait.tsx"];
    const src = join(import.meta.dirname, "../src");
    const found = (readdirSync(src, { recursive: true }) as string[])
      .filter((f) => f.endsWith(".tsx") && !own.some((o) => f.endsWith(o)))
      .filter((f) => /className="skeleton[ "]|>\s*(loading|reading)\b[^<]*…\s*</i.test(readFileSync(join(src, f), "utf8")));
    // The live chart's note sits over a chart already drawn.
    expect(found.map((f) => f.replace(/\\/g, "/"))).toEqual(["pages/Intraday/IntradayPage.tsx"]);
  });
});

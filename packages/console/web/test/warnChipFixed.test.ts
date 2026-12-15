import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

/**
 * A warning chip's hover card is fixed, placed by WarnChip from the chip's position. Absolute, a chip
 * inside a table's scroll box (`.table-scroll` is `overflow-x: auto`, which clips both ways) has its card
 * cut off at the table's edge.
 */
describe("the warning chip's hover card", () => {
  const web = path.resolve(__dirname, "..");
  const css = fs.readFileSync(path.join(web, "src", "styles.css"), "utf8");
  const tsx = fs.readFileSync(path.join(web, "src", "components", "WarnChip.tsx"), "utf8");

  it("is fixed, so no scroll box clips it", () => {
    const block = /\n\.warn-card \{([^}]*)\}/.exec(css)?.[1] ?? "";
    expect(block).toMatch(/position:\s*fixed/);
  });

  it("is placed in the window from the chip, and follows it through a scroll", () => {
    expect(tsx).toMatch(/top: r\.bottom/);
    expect(tsx).toMatch(/addEventListener\("scroll", follow, true\)/);
  });
});

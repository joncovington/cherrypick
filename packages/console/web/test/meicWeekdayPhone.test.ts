import { describe, it, expect } from "vitest";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

/**
 * #1839: on a phone the today tab's by-weekday card has five columns a fifth of the card wide, too
 * narrow for a day and its two pills in a row, or for a figure in the thousands. Measured in a browser
 * at 360, 390 and 768 (see the PR); this holds the CSS that produced it: under 560px the label stacks
 * and a figure's short form takes the full one's place, and above it the short form is hidden.
 */
const css = fs
  .readFileSync(path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "src", "styles.css"), "utf8")
  .replace(/\r\n/g, "\n");

/** The body of the first rule block whose header matches `header`, braces balanced. */
function block(header: RegExp): string {
  const m = header.exec(css);
  expect(m, `no ${header} in styles.css`).not.toBeNull();
  const open = css.indexOf("{", m!.index);
  let depth = 0;
  for (let i = open; i < css.length; i++) {
    if (css[i] === "{") depth++;
    if (css[i] === "}" && --depth === 0) return css.slice(open + 1, i);
  }
  throw new Error(`unbalanced ${header}`);
}

describe("the by-weekday card on a phone (#1839)", () => {
  const phone = block(/@media \(max-width: 560px\)\s*\{\s*\.ts-week/);

  it("stacks each day's label, the day above its count and win rate", () => {
    expect(block(/\.ts-wday-label\s*\{/)).not.toMatch(/flex-direction/);
    expect(phone).toMatch(/\.ts-wday-label\s*\{[^}]*flex-direction:\s*column/);
  });

  it("shows a figure's short form in place of the full one, and only there", () => {
    expect(block(/^\.ts-wday-short\s*\{/m)).toMatch(/display:\s*none/);
    expect(phone).toMatch(/\.ts-wday-full\s*\{[^}]*display:\s*none/);
    expect(phone).toMatch(/\.ts-wday-short\s*\{[^}]*display:\s*inline/);
  });
});

import { describe, it, expect } from "vitest";
import { block } from "./cssBlock";

/**
 * #1839: in a narrow card (a phone, a tablet's column, a split pane) the today tab's by-weekday card
 * has five columns too narrow for a day and its two pills in a row, or for a figure in the thousands.
 * Measured in a browser at 360, 390 and 768 (see the PR); this holds the CSS that produced it: the
 * card's own width decides, and under 600px of it the label stacks and a figure's short form takes
 * the full one's place; above it the short form is hidden.
 */
describe("the by-weekday card in a narrow card (#1839)", () => {
  const phone = block(/@container wday \(max-width: 600px\)\s*\{/);

  it("is laid out by the card's own width, not the viewport", () => {
    expect(block(/^\.ts-week-box\s*\{/m)).toMatch(/container:\s*wday \/ inline-size/);
  });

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

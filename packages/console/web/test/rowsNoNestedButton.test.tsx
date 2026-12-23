import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { ListViewContext } from "../src/components/ViewSwitch";
import { WarnChip } from "../src/components/WarnChip";
import { TradeCards, type TradeCardModel } from "../src/pages/Live/TradeCard";
import { CardRows } from "../src/pages/Live/CardRows";

/**
 * A rows view's line opens its card on a button, and its chips are buttons of their own: a button
 * inside a button is invalid HTML, so the chips sit beside the toggle, never inside it.
 */

/** The deepest a <button> opens inside another, read from the markup. */
function nestedButtons(html: string): number {
  let depth = 0;
  let nested = 0;
  for (const m of html.matchAll(/<(\/?)button\b/g)) {
    if (m[1]) depth--;
    else {
      if (depth > 0) nested++;
      depth++;
    }
  }
  return nested;
}

const chip = (
  <WarnChip label="28-63" title="28-63 day monthly">
    a chip that opens its own card
  </WarnChip>
);

const model: TradeCardModel = {
  key: "k",
  symbol: "AAA",
  spot: "100",
  shape: "put 95P",
  chips: chip,
  cash: 100,
  side: [],
  bar: null,
  hideBar: true,
  barTitle: "",
  label: "label",
  open: { date: "proposed", price: "1.00 cr" },
  legs: [],
  after: [],
  foot: [],
};

describe("a rows view", () => {
  it("draws a trade row's chips beside its toggle, not inside it", () => {
    const html = renderToString(
      <ListViewContext.Provider value="rows">
        <TradeCards models={[model]} />
      </ListViewContext.Provider>,
    );
    expect(html).toContain("warn-chip-btn");
    expect(html).toContain('aria-expanded="false"');
    expect(nestedButtons(html)).toBe(0);
  });

  it("draws a card row's chips beside its toggle, not inside it", () => {
    const html = renderToString(
      <CardRows rows={[{ key: "k", symbol: "AAA", shape: "s", cash: 1, label: "l", after: "a", chips: chip, card: null }]} />,
    );
    expect(html).toContain("warn-chip-btn");
    expect(nestedButtons(html)).toBe(0);
  });
});

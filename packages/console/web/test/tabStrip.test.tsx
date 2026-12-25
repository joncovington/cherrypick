import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { TabStrip } from "../src/components/TabStrip";

describe("TabStrip", () => {
  it("is a named tablist with its tabs and one underline a screen reader skips", () => {
    const out = renderToString(
      <TabStrip className="mb-tabs" label="Sections">
        <button role="tab" aria-selected className="study-tab is-on">
          One
        </button>
      </TabStrip>,
    );
    expect(out).toContain('<div class="study-tabs mb-tabs" role="tablist" aria-label="Sections">');
    expect(out.match(/<span class="study-tab-line" aria-hidden="true"><\/span>/g)).toHaveLength(1);
  });
});

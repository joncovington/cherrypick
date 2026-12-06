import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { WaitingLine, waitingGroups } from "../src/components/armpage/WaitingLine";

const text = (node: React.ReactElement) => renderToString(node).replace(/<!--\s*-->/g, "");

describe("the waiting line", () => {
  it("groups what waits by when it will show, in the order first named", () => {
    expect(
      waitingGroups([
        { when: "At 20 sessions (5 now)", what: "session CVaR" },
        { when: "Not set", what: "an allocation, so no return on allocation" },
        { when: "At 20 sessions (5 now)", what: "the reordered and block stress tests" },
        { when: null, what: "excursions: none of its lots priced yet" },
      ]),
    ).toEqual([
      { when: "At 20 sessions (5 now)", what: ["session CVaR", "the reordered and block stress tests"] },
      { when: "Not set", what: ["an allocation, so no return on allocation"] },
      { when: null, what: ["excursions: none of its lots priced yet"] },
    ]);
  });

  it("draws one dashed card, a line per group, and nothing when nothing waits", () => {
    const html = text(
      <WaitingLine
        items={[
          { when: "At 20 sessions (5 now)", what: "session CVaR" },
          { when: "At 20 sessions (5 now)", what: "the reordered and block stress tests" },
        ]}
      />,
    );
    expect(html).toContain('class="card lv-12 ar-waiting" aria-label="waiting on data"');
    expect(html).toContain("At 20 sessions (5 now): session CVaR, the reordered and block stress tests.");
    expect(text(<WaitingLine items={[]} />)).toBe("");
  });
});

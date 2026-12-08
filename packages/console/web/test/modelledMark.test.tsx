import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import {
  ModelledChip,
  ModelledNote,
  countKinds,
  floorCounts,
  floorKinds,
  modelledFlag,
  modelledFlagText,
  modelledFoot,
  ModelledTotalChip,
  withModelledHelp,
} from "../src/components/ModelledMark";

const text = (el: React.ReactElement | null) => (el === null ? "" : renderToString(el).replace(/<!--\s*-->/g, ""));

describe("the modelled-close marker", () => {
  it("is a chip with its word on the row, and nothing on a measured row", () => {
    const out = text(<ModelledChip kinds={["floor_settled"]} />);
    expect(out).toContain('class="chip chip-warn modelled-chip"');
    expect(out).toContain('<span class="modelled-chip-word"> floor</span>');
    expect(out).toContain("settled at a floor: its net is the floor value");
    expect(text(<ModelledChip kinds={[]} />)).toBe("");
    expect(text(<ModelledChip kinds={undefined} />)).toBe("");
  });

  it("counts rows and lines, and flags only what it counts", () => {
    expect(countKinds([{ modelled: ["floor_settled"] }, { modelled: [] }, { modelled: ["floor_settled"] }])).toEqual({ floor_settled: 2 });
    expect(floorCounts({ floorSettled: 0 })).toEqual({});
    expect(floorCounts({ floorSettled: 3 })).toEqual({ floor_settled: 3 });
    expect(floorCounts(undefined)).toEqual({});
    expect(floorKinds({ floorSettled: 1 })).toEqual(["floor_settled"]);
    expect(floorKinds({})).toEqual([]);
    expect(modelledFlagText({ floor_settled: 1 })).toBe("⚑ 1 floor");
    expect(modelledFlagText({})).toBeUndefined();
    expect(modelledFlag({}, "not re-run")).toBe("not re-run");
    expect(modelledFlag(undefined)).toBeUndefined();
    const both = text(<>{modelledFlag({ floor_settled: 2 }, "not predictions")}</>);
    expect(both).toContain("<span>not predictions</span>");
    expect(both).toContain("<span>⚑ 2 floor</span>");
  });

  it("adds the count to a tile's foot, and gives the totals' chip, only where one is counted", () => {
    expect(modelledFoot({}, "base")).toBe("base");
    expect(modelledFoot({ floor_settled: 2 }, "base")).toBe("base; counts 2 trades settled at a floor");
    expect(text(<ModelledTotalChip counts={{}} withoutFloor={1} />)).toBe("");
    expect(text(<ModelledTotalChip counts={{ floor_settled: 1 }} withoutFloor={818.07} />)).toContain(
      "⚑ 1 at a floor · P&amp;L without it $818.07",
    );
    expect(text(<ModelledTotalChip counts={{ floor_settled: 2 }} withoutFloor={null} />)).toContain("no measured close without them");
  });

  it("puts the warning first in the card's help, and leaves help alone with nothing to warn of", () => {
    const help = { title: "Drawdown", body: <p>the help</p> };
    expect(withModelledHelp(help, {}, "x")).toBe(help);
    expect(withModelledHelp(undefined, {}, "x")).toBeUndefined();
    const made = withModelledHelp(undefined, { floor_settled: 1 }, "Drawdown")!;
    expect(made.title).toBe("Drawdown");
    const body = text(<>{withModelledHelp(help, { floor_settled: 2 }, "x")!.body}</>);
    expect(body).toContain("2 closes counted here settled at a floor");
    expect(body.indexOf("Modelled closes")).toBeLessThan(body.indexOf("the help"));
  });

  it("says in words what the chip's title says, with the P&L without them where a total is shown", () => {
    expect(text(<ModelledNote counts={{}} />)).toBe("");
    const one = text(<ModelledNote counts={{ floor_settled: 1 }} noun="structure" scope="in these dates" withoutFloor={818.07} />);
    expect(one).toContain('class="modelled-note"');
    expect(one).toContain("⚑ 1 structure in these dates settled at a floor: its net is the floor value");
    expect(one).toContain("P&amp;L without it is $818.07.");
    const many = text(<ModelledNote counts={{ floor_settled: 2 }} noun="trade" withoutFloor={null} />);
    expect(many).toContain("2 trades settled at a floor: each net is the floor value");
    expect(many).toContain("No measured trade is left without them.");
    expect(text(<ModelledNote counts={{ floor_settled: 1 }} />)).not.toContain("without");
  });
});

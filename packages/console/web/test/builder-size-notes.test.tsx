import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import type { BuilderSchema } from "@console/shared";
import FIXTURE from "./fixtures/builderSchema.json";
import { BuilderForm, type OpenSections } from "../src/pages/Builder/BuilderForm";
import { allocationHint, compoundNote, groupAllocationOf } from "../src/pages/Builder/sizeNotes";

const html = (el: React.ReactElement) => renderToString(el).replace(/<!--\s*-->/g, "");

describe("a percent of the group's allocation (#1853)", () => {
  it("sizes from the whole of the group's allocation, and says nothing until there is one", () => {
    expect(allocationHint({ group_allocation_pct: 5 }, 400, 10000)).toBe(
      "At the example's worst case of $400 a contract, 5% of the group's $10,000 ($500) fits up to 1 contract.",
    );
    expect(allocationHint({ group_allocation_pct: 5, allocation: 99 }, 400, 10000)).toContain("5% of the group's $10,000");
    expect(allocationHint({ group_allocation_pct: 5 }, 400, null)).toBeNull();
  });
  it("reads the group's allocation today, none for no group or a group without one", () => {
    const groups = [
      { name: "a", allocation: 9, budget: { today: { allocation: 5000 } } },
      { name: "b", budget: { today: {} } },
      { name: "c", allocation: 7000 },
    ];
    expect(groupAllocationOf(groups, "a")).toBe(5000);
    expect(groupAllocationOf(groups, "b")).toBeNull();
    expect(groupAllocationOf(groups, "c")).toBe(7000);
    expect(groupAllocationOf(groups, "z")).toBeNull();
    expect(groupAllocationOf(groups, null)).toBeNull();
    expect(groupAllocationOf(undefined, "a")).toBeNull();
  });
  it("is offered only to an automation whose group has an allocation, or whose size already says it", () => {
    const schema = {
      ...(FIXTURE as unknown as BuilderSchema),
      sizes: { ...(FIXTURE as unknown as BuilderSchema).sizes, group_allocation_pct: ["group_allocation_pct", "max_dollars"] },
    } as BuilderSchema;
    const form = (size: Record<string, unknown>, groupAllocation: number | null) =>
      html(
        <BuilderForm
          schema={schema}
          spec={{ symbol: "SPX", legs: [], size }}
          labels={{}}
          onChange={() => {}}
          open={{ trade: false, entry: false, filters: false, exits: false, size: true }}
          onOpen={() => {}}
          strategy={null}
          setStrategy={() => {}}
          preset={null}
          setPreset={() => {}}
          payoff={{ empty: false, stale: false, data: { name: "x", symbol: "SPX", state: "placed", max_loss: 400 }, last: null } as never}
          groupAllocation={groupAllocation}
        />,
      );
    const offered = 'value="group_allocation_pct"';
    expect(form({ contracts: 1 }, null)).not.toContain(offered);
    expect(form({ contracts: 1 }, 50000)).toContain(offered);
    expect(form({ group_allocation_pct: 5 }, null)).toContain(offered);
    expect(form({ group_allocation_pct: 5 }, 50000)).toContain("5% of the group&#x27;s $50,000 ($2,500) fits up to 6 contracts");
  });
});

describe("allocationHint: what a share of an allocation fits on this shape", () => {
  it("divides the budget by the example's worst case, rounding down", () => {
    expect(allocationHint({ allocation_pct: 10, allocation: 10000 }, 400)).toBe(
      "At the example's worst case of $400 a contract, 10% of $10,000 ($1,000) fits up to 2 contracts.",
    );
    expect(allocationHint({ allocation_pct: 10, allocation: 10000 }, 1000)).toContain("fits up to 1 contract.");
  });
  it("reads the worst case as a magnitude, whatever its sign, and says where compounding starts", () => {
    expect(allocationHint({ allocation_pct: 10, allocation: 10000 }, -400)).toContain("fits up to 2 contracts.");
    expect(allocationHint({ allocation_pct: 10, allocation: 10000, compound: true }, 400)).toContain(
      "fits up to 2 contracts to start with.",
    );
    expect(allocationHint({ allocation_pct: 0.7, allocation: 10000 }, 0.7)).toContain("fits up to 100 contracts");
  });
  it("holds the count to the size's own caps and says so", () => {
    const base = { allocation_pct: 10, allocation: 10000 };
    expect(allocationHint({ ...base, max_contracts: 1 }, 400)).toContain("fits up to 1 contract, held down by its caps.");
    expect(allocationHint({ ...base, max_dollars: 400 }, 400)).toContain("fits up to 1 contract, held down by its caps.");
    expect(allocationHint({ ...base, max_contracts: 5 }, 400)).not.toContain("caps");
  });
  it("enters the minimum when the budget fits fewer, and calls a progression a starting count", () => {
    expect(allocationHint({ allocation_pct: 10, allocation: 10000, minimum: 3 }, 400)).toContain(
      "fits only 2, but its minimum of 3 still enters, past the budget.",
    );
    expect(allocationHint({ allocation_pct: 10, allocation: 10000, minimum: 2 }, 400)).toContain("fits up to 2 contracts.");
    expect(allocationHint({ allocation_pct: 10, allocation: 10000, progression: { after: "loss", step: 1 } }, 400)).toContain(
      "to start with",
    );
  });
  it("says a minimum still enters when the budget buys none", () => {
    expect(allocationHint({ allocation_pct: 5, allocation: 10000, minimum: 1 }, 1000)).toContain(
      "its minimum of 1 still enters, past the budget.",
    );
  });
  it("says so when the budget buys none", () => {
    expect(allocationHint({ allocation_pct: 5, allocation: 10000 }, 1000)).toContain(
      "fits none, so it would not enter unless a minimum is set.",
    );
  });
  it("says nothing until there is a percent, an allocation and a worst case", () => {
    expect(allocationHint({ allocation: 10000 }, 400)).toBeNull();
    expect(allocationHint({ allocation_pct: 10 }, 400)).toBeNull();
    expect(allocationHint({ allocation_pct: 10, allocation: 10000 }, null)).toBeNull();
    expect(allocationHint({ allocation_pct: 10, allocation: 10000 }, 0)).toBeNull();
    expect(allocationHint({ allocation_pct: 10, allocation: 10000 }, undefined)).toBeNull();
  });
});

describe("compoundNote: turning compounding on for an automation that has traded", () => {
  it("counts the trades it already closed and says it changes what the results mean", () => {
    const n = compoundNote({ compound: true }, 12)!;
    expect(n).toContain("12 trades");
    expect(n).toContain("those before it was switched on too");
  });
  it("is silent with no closed trades, or when it is not compounding on its own", () => {
    expect(compoundNote({ compound: true }, 0)).toBeNull();
    expect(compoundNote({ compound: true }, null)).toBeNull();
    expect(compoundNote({ compound: false }, 12)).toBeNull();
    expect(compoundNote({}, 12)).toBeNull();
  });
});

describe("the Size section shows both notes", () => {
  const SCHEMA = FIXTURE as unknown as BuilderSchema;
  const open: OpenSections = { trade: false, entry: false, filters: false, exits: false, size: true };
  const payoff = { empty: false, stale: false, data: { name: "x", symbol: "SPX", state: "placed", max_loss: 400 }, last: null } as never;
  const form = (size: Record<string, unknown>, closedTrades: number | null) =>
    html(
      <BuilderForm
        groupAllocation={null}
        schema={SCHEMA}
        spec={{ symbol: "SPX", legs: [], size }}
        labels={{}}
        onChange={() => {}}
        open={open}
        onOpen={() => {}}
        strategy={null}
        setStrategy={() => {}}
        preset={null}
        setPreset={() => {}}
        payoff={payoff}
        closedTrades={closedTrades}
      />,
    );
  it("puts the hint under a share-of-an-allocation size, and not under a count", () => {
    expect(form({ allocation_pct: 10, allocation: 10000 }, null)).toContain("fits up to 2 contracts");
    expect(form({ contracts: 1 }, null)).not.toContain("worst case");
  });
  it("puts the compound note under the Compound row only when it compounds and has closed trades", () => {
    expect(form({ allocation_pct: 10, allocation: 10000, compound: true }, 12)).toContain("It has already closed 12 trades");
    expect(form({ allocation_pct: 10, allocation: 10000, compound: true }, null)).not.toContain("already closed");
    expect(form({ allocation_pct: 10, allocation: 10000, compound: false }, 12)).not.toContain("already closed");
  });
  it("shows no hint from a payoff that is only the last one drawn", () => {
    const stale = { empty: false, stale: true, data: null, last: { name: "x", symbol: "SPX", state: "placed", max_loss: 400 } } as never;
    const out = html(
      <BuilderForm
        groupAllocation={null}
        schema={SCHEMA}
        spec={{ symbol: "SPX", legs: [], size: { allocation_pct: 10, allocation: 10000 } }}
        labels={{}}
        onChange={() => {}}
        open={open}
        onOpen={() => {}}
        strategy={null}
        setStrategy={() => {}}
        preset={null}
        setPreset={() => {}}
        payoff={stale}
      />,
    );
    expect(out).not.toContain("worst case");
  });
});

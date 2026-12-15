import { describe, expect, it } from "vitest";
import type { AutomationsLine } from "@console/shared";
import { floorFoot } from "../src/pages/Automations/automationsModels";

const line = (over: Partial<AutomationsLine>): AutomationsLine =>
  ({ trades: 3, net: -900, floorSettled: 0, netPriced: -900, ...over }) as AutomationsLine;

describe("floorFoot", () => {
  it("adds the count and the P&L without them only when some trades settled at a floor", () => {
    expect(floorFoot(line({}), "base")).toBe("base");
    expect(floorFoot(line({ floorSettled: 2, netPriced: 130 }), "base")).toBe("base; 2 settled at a floor, P&L without them $130.00");
    expect(floorFoot(line({ floorSettled: 3, netPriced: null }), "base")).toBe(
      "base; 3 settled at a floor, no measured trade without them",
    );
    expect(floorFoot(line({ floorSettled: 1, netPriced: 818.07 }), "base")).toBe("base; 1 settled at a floor, P&L without it $818.07");
    expect(floorFoot(undefined, "base")).toBe("base");
  });

  it("reads a line from a server that predates the count as having no floor trades", () => {
    const old = { trades: 3, net: -900 } as unknown as AutomationsLine;
    expect(floorFoot(old, "base")).toBe("base");
  });
});

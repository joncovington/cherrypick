import { describe, it, expect } from "vitest";
import { NAV_DECL, PMCC_SLIDES } from "../src/lightbox/navGroups";
import { armHref } from "../src/components/armpage/ModuleArmPage";

describe("pmcc's arms on performance", () => {
  it("has no analysis tab: each arm's page holds it, and the old address reaches performance", () => {
    const ids = PMCC_SLIDES.map((x) => x.id as string);
    expect(ids).not.toContain("analysis");
    expect(ids).toContain("performance");
    expect(NAV_DECL.pmcc.legacy?.["analysis"]).toBe("performance");
    expect(NAV_DECL.pmcc.groups?.flatMap((g) => g.ids as readonly string[])).not.toContain("analysis");
  });

  it("links each arm to its page under performance", () => {
    expect(armHref("pmcc", "shield:held")).toBe("/pmcc/arm/shield%3Aheld");
  });
});

import { describe, it, expect, vi } from "vitest";

vi.mock("../src/lib/prefs", () => ({
  useBoolPref: () => false,
  usePrefsSync: () => undefined,
  usePrefsVersion: () => 0,
  writePref: async () => undefined,
  getPref: () => undefined,
}));

const { LADDER_SLIDES } = await import("../src/lightbox/navGroups");
const { isModuleVisible } = await import("../src/lib/visibility");

describe("ladder's place in the console", () => {
  it("has a tab for each page the spec names", () => {
    expect(LADDER_SLIDES.map((s) => s.id)).toEqual([
      "summary",
      "positions",
      "history",
      "arms",
      "decisions",
      "performance",
      "costs",
      "changes",
      "guide",
    ]);
  });

  it("is hidden when the suite says its module is off, shown when unknown", () => {
    const off = {
      ok: true,
      capabilities: {},
      modules: { ladder: { configured: false, enabled: false, missing: [] } },
      services: {},
      features: {},
    } as never;
    expect(isModuleVisible("ladder", off)).toBe(false);
    expect(isModuleVisible("ladder", undefined)).toBe(true);
  });
});

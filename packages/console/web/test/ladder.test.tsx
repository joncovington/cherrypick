import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { LadderStatus } from "@console/shared";

vi.mock("../src/lib/prefs", () => ({
  useBoolPref: () => false,
  usePrefsSync: () => undefined,
  usePrefsVersion: () => 0,
  writePref: async () => undefined,
  getPref: () => undefined,
}));

const { LadderHelp } = await import("../src/pages/Ladder/LadderPages");
const { LADDER_SLIDES } = await import("../src/lightbox/navGroups");
const { isModuleVisible } = await import("../src/lib/visibility");

const html = (el: React.ReactElement) =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");

const status = (over: Partial<LadderStatus> = {}): LadderStatus => ({
  ok: true,
  error: null,
  date: "2026-11-20",
  hours: "08:15-20:00 ET",
  inHours: true,
  arms: { chain: { entry: "chain", target: "fixed" }, session: { entry: "session", target: "fixed" } },
  funds: { TQQQ: { bid: 47.41, ask: 47.42, refClose: 49.01, nextBuy: { chain: 45.34, session: null } } },
  ...over,
});

describe("ladder's help", () => {
  it("says plainly that the rule is not a tested edge and names the four arms and the verdicts", () => {
    const out = html(<LadderHelp status={status()} />);
    expect(out).toContain("not a tested edge");
    for (const arm of ["session", "chain", "once", "decay"]) expect(out).toContain(arm);
    expect(out).toContain("Item 26");
    expect(out).toContain("Item 27");
    expect(out).toContain("Item 95");
    expect(out).toContain("Holm");
    expect(out).toContain("Item 96");
    expect(out).toContain("no gain on TQQQ");
    expect(out).toContain("Item 135, on SOXL alone: failed every arm");
    // A later test re-ran the falling target too, so item 27's pass never stands as the last word.
    expect(out).toContain("Item 129, at real stock quotes: failed every arm");
    expect(out.indexOf("Item 129")).toBeGreaterThan(out.indexOf("Item 27"));
    expect(out).toContain("$0.0008 per share");
  });

  it("writes rates with per, never a", () => {
    const out = html(<LadderHelp status={status()} />);
    expect(out).not.toMatch(/\b(a|one lot a) (session|day|minute|share)\b/);
  });
});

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

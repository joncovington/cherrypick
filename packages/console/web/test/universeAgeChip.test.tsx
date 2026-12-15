import { describe, it, expect, vi, beforeEach } from "vitest";
import { renderToString } from "react-dom/server";

/** The universe age chip is quiet when nothing is wrong and names the first problem when something is. */

let problems: string[] = [];
vi.mock("../src/lib/api", () => ({
  useUniverseAge: () => ({ data: { problems, builtDay: null, syncDay: null } }),
  useStatus: () => ({ data: undefined, isError: false }),
  useOverview: () => ({ data: undefined }),
  useMorningReport: () => ({ data: undefined }),
}));

const { UniverseAgeChip } = await import("../src/components/shell/StatusBar");

describe("UniverseAgeChip", () => {
  beforeEach(() => {
    problems = [];
  });

  it("renders nothing when the build and the sync are current", () => {
    expect(renderToString(<UniverseAgeChip />)).toBe("");
  });

  it("names the first problem, counts the rest and lists them all in its title", () => {
    problems = ["universe not rebuilt since 2026-12-09", "watchlist not synced since 2026-12-09"];
    const html = renderToString(<UniverseAgeChip />);
    expect(html).toContain("chip-warn");
    expect(html).toContain("universe not rebuilt since 2026-12-09");
    expect(html).toContain("+1");
    expect(html).toMatch(/title="universe not rebuilt since 2026-12-09 · watchlist not synced since 2026-12-09"/);
  });
});

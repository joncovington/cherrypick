import { describe, it, expect } from "vitest";
import { FLIES_SLIDES, NAV_DECL, navGroups, navSlideIds, resolveSlide } from "../src/lightbox/navGroups";
import { MODULE_ORDER } from "../src/lightbox/moduleOrder";

/**
 * The nav declaration is a second copy of something each manifest also states, so the failures
 * here are the quiet kind: a slide in no group simply does not appear in the rail, and a group
 * naming a slide that does not exist renders one fewer link. Neither throws, neither logs, and
 * both read as "that tab was removed on purpose".
 *
 * Shown to fail before this landed, which is the only reason to trust it:
 *   - dropping "openingrange" from the `today` group     -> ungrouped: ["openingrange"]
 *   - adding a stray "books" id to the `evidence` group  -> unknown:   ["books"]
 * Both were reverted; the assertions below are what caught them.
 */

describe("the flies nav declaration", () => {
  const decl = NAV_DECL.flies!;

  it("puts every declared slide in exactly one group", () => {
    const { groups, ungrouped, unknown } = navGroups("flies", decl.slides);
    expect(ungrouped).toEqual([]);
    expect(unknown).toEqual([]);
    const placed = groups.flatMap((g) => g.slides.map((s) => s.id));
    expect(placed.length).toBe(decl.slides.length);
    expect(new Set(placed).size).toBe(decl.slides.length);
  });

  it("names every slide exactly once", () => {
    const ids = FLIES_SLIDES.map((s) => s.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it("every legacy id points at a tab that exists, and shadows none", () => {
    const ids = new Set(navSlideIds("flies"));
    for (const [old, replacement] of Object.entries(decl.legacy ?? {})) {
      // An alias to a tab that was itself renamed later would send readers nowhere.
      expect(ids.has(replacement)).toBe(true);
      // An alias whose key is also a live tab would never be consulted — a rename undone by
      // accident, looking like it still works.
      expect(ids.has(old)).toBe(false);
    }
  });
});

describe("the live nav declaration", () => {
  // 2026-10-15: each live loop's tab carries its module's name; flies' used to be `today`, and the
  // all-loops summary took `today` back the same day, so the `today -> flies` alias went with it.
  const decl = NAV_DECL.live!;

  it("opens on the all-loops summary, then the account's positions and portfolio, then each live loop", () => {
    // 2026-10-18: `manage` split in two and moved up beside `today`: both read the whole account.
    // 2026-10-20: the wheel joins them, the third view of the same evaluation.
    // 2026-10-20: then the PMCCs, the fourth view.
    // 2026-10-24: execution (B10) was a tab of its own; 2026-11-06 it became a card on meic's tab.
    expect(navSlideIds("live")).toEqual(["today", "positions", "portfolio", "wheel", "pmcc", "flies"]);
  });

  it("sends the old execution and meic tabs to today, which lists MEIC's orders", () => {
    expect(resolveSlide("live", "execution", decl.slides)).toBe("today");
    expect(resolveSlide("live", "meic", decl.slides)).toBe("today");
  });

  it("sends the old manage tab to positions, so a bookmark still lands on the actions", () => {
    expect(resolveSlide("live", "manage", decl.slides)).toBe("positions");
  });

  it("resolves /live/today to the summary itself", () => {
    expect(resolveSlide("live", "today", decl.slides)).toBe("today");
  });

  it("every legacy id points at a tab that exists, and shadows none", () => {
    const ids = new Set(navSlideIds("live"));
    for (const [old, replacement] of Object.entries(decl.legacy ?? {})) {
      expect(ids.has(replacement)).toBe(true);
      expect(ids.has(old)).toBe(false);
    }
  });
});

describe("resolveSlide", () => {
  const slides = NAV_DECL.flies!.slides;

  it("passes a live id straight through", () => {
    expect(resolveSlide("flies", "forest", slides)).toBe("forest");
  });

  it("sends a renamed tab's old id to its replacement", () => {
    expect(resolveSlide("flies", "exits", slides)).toBe("gates");
    expect(resolveSlide("flies", "divergence", slides)).toBe("gates");
    expect(resolveSlide("flies", "now", slides)).toBe("session");
  });

  it("falls back to the first tab for an id that means nothing", () => {
    expect(resolveSlide("flies", "no-such-slide", slides)).toBe("session");
    expect(resolveSlide("flies", "", slides)).toBe("session");
  });
});

describe("every page's nav declaration", () => {
  // The flies checks above, over every page on the frame -- the suite surfaces included since they
  // moved (2026-09-25). Driven off MODULE_ORDER, so a page added there is covered the day it lands.
  for (const module of MODULE_ORDER) {
    it(`${module}: every tab is unique, reachable from the rail, and every old id lands on a real one`, () => {
      const decl = NAV_DECL[module];
      const ids = navSlideIds(module);
      expect(ids.length).toBeGreaterThan(0);
      expect(new Set(ids).size).toBe(ids.length);
      const { groups, ungrouped, unknown } = navGroups(module, decl.slides);
      expect(ungrouped).toEqual([]);
      expect(unknown).toEqual([]);
      expect(groups.flatMap((g) => g.slides.map((s) => s.id)).sort()).toEqual([...ids].sort());
      for (const [old, replacement] of Object.entries(decl.legacy ?? {})) {
        expect(ids).toContain(replacement);
        expect(ids).not.toContain(old);
      }
    });
  }
});

describe("a module that declares no groups", () => {
  it("groups whatever it is handed into one unlabelled run", () => {
    const slides = [
      { id: "a", label: "a" },
      { id: "b", label: "b" },
    ];
    const { groups, ungrouped, unknown } = navGroups("gex", slides);
    expect(groups).toEqual([{ label: null, slides }]);
    expect(ungrouped).toEqual([]);
    expect(unknown).toEqual([]);
  });
});

describe("the screeners nav declaration", () => {
  it("puts jade lizards in the income lists, after time spreads, in both modes", () => {
    const decl = NAV_DECL.screeners;
    const income = decl.groups.find((g) => g.label === "income lists");
    expect(income?.ids.slice(2, 4)).toEqual(["time-spreads", "jade-lizards"]);
    expect(decl.simple).toContain("jade-lizards");
  });

  it("puts debit spreads directly after jade lizards, in both modes", () => {
    const decl = NAV_DECL.screeners;
    const income = decl.groups.find((g) => g.label === "income lists");
    for (const ids of [income?.ids ?? [], decl.simple as readonly string[]]) {
      expect(ids[ids.indexOf("jade-lizards") + 1]).toBe("debit-spreads");
    }
  });
});

describe("earnings' old tab addresses", () => {
  it("sends the strategies tab, and its old ids, to performance", () => {
    const { slides, simple } = NAV_DECL.earnings;
    expect(slides.some((x) => x.id === "strategies")).toBe(false);
    expect(resolveSlide("earnings", "strategies", slides)).toBe("performance");
    expect(resolveSlide("earnings", "detail", slides)).toBe("performance");
    expect(simple).toContain("performance");
  });
});

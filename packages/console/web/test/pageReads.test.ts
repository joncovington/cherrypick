import { describe, expect, it, vi } from "vitest";
import { OPENING_MS, PageReads, WARM_MS, type Learned } from "../src/lib/pageReads";

// A page's first reads are remembered by its path and made early when its link is pointed at. Each early
// read goes once, to that page, while it is fresh; real money and arming are never read early.

const reader = () => vi.fn((url: string) => Promise.resolve(`early ${url}`));

describe("what a visit teaches", () => {
  /** A tab already open on another page, whose frame has read the desk. */
  const open = (learned: Learned) => {
    const p = new PageReads(learned);
    p.take("/api/desk", "/first/page", false, -60_000);
    return p;
  };

  it("keeps the unscoped reads of the page's opening moments, and no later ones", () => {
    const learned: Learned = {};
    const p = open(learned);
    p.take("/api/meic/costs", "/meic/costs", false, 0);
    p.take("/api/meic/costs?arm=x", "/meic/costs", true, 1);
    p.take("/api/meic/late", "/meic/costs", false, OPENING_MS + 1);
    expect(learned).toEqual({ "/meic/costs": ["/api/meic/costs"] });
  });

  it("counts a bare address and the tab it lands on as one visit", () => {
    const learned: Learned = {};
    const p = open(learned);
    p.take("/api/a", "/meic", false, 0);
    p.take("/api/b", "/meic/summary", false, 100);
    expect(learned).toEqual({ "/meic": ["/api/a", "/api/b"] });
  });

  it("leaves out the frame's own reads: a tab's first page, and any read made before", () => {
    const learned: Learned = {};
    const p = open(learned);
    p.take("/api/desk", "/meic/costs", false, 0);
    p.take("/api/meic/costs", "/meic/costs", false, 1);
    expect(learned).toEqual({ "/meic/costs": ["/api/meic/costs"] });
  });

  it.each([
    "/api/live/today",
    "/api/live/arming",
    "/api/manage/live",
    "/api/system/health",
    "/api/system/modules",
    "/api/ladder/live",
    "/api/config/live-arm",
    "/api/performance/meic?mode=live",
    "/api/pnl?day=2026-12-24",
  ])("never remembers %s, nor makes it early if a stored list names it", (url) => {
    const learned: Learned = {};
    open(learned).take(url, "/x/y", false, 0);
    expect(learned).toEqual({});
    const read = reader();
    new PageReads({ "/x/y": [url] }).start("/x/y", 0, read);
    expect(read).not.toHaveBeenCalled();
  });
});

describe("an early read", () => {
  const warm = () => {
    const p = new PageReads({ "/a/b": ["/api/a"] });
    const read = reader();
    p.start("/a/b", 0, read);
    return { p, read };
  };

  it("is handed to its page once", async () => {
    const { p } = warm();
    expect(await p.take("/api/a", "/a/b", false, 100)).toBe("early /api/a");
    expect(p.take("/api/a", "/a/b", false, 200)).toBeNull();
  });

  it("is not for another page, a stale click, or a page opened after a write", () => {
    expect(warm().p.take("/api/a", "/other/page", false, 100)).toBeNull();
    expect(warm().p.take("/api/a", "/a/b", false, WARM_MS + 1)).toBeNull();
    const { p } = warm();
    p.drop();
    expect(p.take("/api/a", "/a/b", false, 100)).toBeNull();
  });

  it("is made once however often the link is pointed at, and not for what was just read", () => {
    const { p, read } = warm();
    p.start("/a/b", 500, read);
    expect(read).toHaveBeenCalledTimes(1);
    const q = new PageReads({ "/a/b": ["/api/a"] });
    q.take("/api/a", "/c/d", false, 0);
    const again = reader();
    q.start("/a/b", 1000, again);
    expect(again).not.toHaveBeenCalled();
  });
});

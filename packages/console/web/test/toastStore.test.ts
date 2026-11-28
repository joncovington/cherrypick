import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";

type Store = typeof import("../src/lib/toast");

// The store is a module singleton; each test gets a fresh copy.
async function fresh(): Promise<Store> {
  vi.resetModules();
  return import("../src/lib/toast");
}

// The titles on screen: `useToasts` with React's store hook stood in by one that reads the snapshot.
function titles(s: Store): string[] {
  return s.useToasts().map((t) => t.title);
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.doMock("react", () => ({
    useSyncExternalStore: (_sub: unknown, get: () => unknown) => get(),
  }));
});

afterEach(() => {
  vi.doUnmock("react");
  vi.useRealTimers();
});

describe("the toast stack", () => {
  it("drops a toast when its time runs out", async () => {
    const s = await fresh();
    s.pushToast({ tone: "info", title: "a", ttlMs: 1000 });
    vi.advanceTimersByTime(999);
    expect(titles(s)).toEqual(["a"]);
    vi.advanceTimersByTime(1);
    expect(titles(s)).toEqual([]);
  });

  it("shows at most four, pushing out the oldest that isn't a warning", async () => {
    const s = await fresh();
    s.pushToast({ tone: "warn", title: "w" });
    s.pushToast({ tone: "entry", title: "e1" });
    s.pushToast({ tone: "entry", title: "e2" });
    s.pushToast({ tone: "exit", title: "x" });
    expect(titles(s)).toHaveLength(s.MAX_TOASTS);
    s.pushToast({ tone: "info", title: "new" });
    expect(titles(s)).toEqual(["w", "e2", "x", "new"]);
  });

  it("pushes out the oldest when every toast is a warning", async () => {
    const s = await fresh();
    for (const t of ["w1", "w2", "w3", "w4", "w5"]) s.pushToast({ tone: "warn", title: t });
    expect(titles(s)).toEqual(["w2", "w3", "w4", "w5"]);
  });

  it("a pushed-out toast's timer is gone with it", async () => {
    const s = await fresh();
    for (const t of ["a", "b", "c", "d", "e"]) s.pushToast({ tone: "info", title: t, ttlMs: 1000 });
    vi.advanceTimersByTime(1000);
    expect(titles(s)).toEqual([]);
    expect(vi.getTimerCount()).toBe(0);
  });

  it("holds every timer while paused and resumes with the time each had left", async () => {
    const s = await fresh();
    s.pushToast({ tone: "info", title: "a", ttlMs: 1000 });
    vi.advanceTimersByTime(600);
    s.pauseToasts();
    vi.advanceTimersByTime(10_000);
    expect(titles(s)).toEqual(["a"]);
    s.resumeToasts();
    vi.advanceTimersByTime(399);
    expect(titles(s)).toEqual(["a"]);
    vi.advanceTimersByTime(1);
    expect(titles(s)).toEqual([]);
  });

  it("a toast pushed while paused waits for the resume", async () => {
    const s = await fresh();
    s.pauseToasts();
    s.pushToast({ tone: "info", title: "a", ttlMs: 1000 });
    vi.advanceTimersByTime(5000);
    expect(titles(s)).toEqual(["a"]);
    s.resumeToasts();
    vi.advanceTimersByTime(1000);
    expect(titles(s)).toEqual([]);
  });

  it("dismissing the last toast clears the hold, so the next one runs on its own", async () => {
    const s = await fresh();
    s.pushToast({ tone: "info", title: "a" });
    s.pauseToasts();
    s.dismissToast(1);
    s.pushToast({ tone: "info", title: "b", ttlMs: 1000 });
    vi.advanceTimersByTime(1000);
    expect(titles(s)).toEqual([]);
  });
});

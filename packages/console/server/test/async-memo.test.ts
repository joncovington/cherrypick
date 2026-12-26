import { describe, it, expect } from "vitest";
import { AsyncMemo, STALE_MS, keepGood } from "../src/services/asyncMemo.js";

/** The bridges' shared memo: a value per key for its TTL, and one load per key at a time. */

describe("AsyncMemo", () => {
  it("never stores a load that was in flight when the memo was cleared", async () => {
    const memo = new AsyncMemo<string>();
    let release!: (v: string) => void;
    const old = memo.get("k", 1_000, 0, () => new Promise<string>((res) => (release = res)));
    await new Promise((res) => setTimeout(res, 0));
    memo.clear();
    const fresh = memo.get("k", 1_000, 1, () => "after the write");
    release("before the write");
    expect(await old).toBe("before the write"); // whoever waited still gets an answer
    expect(await fresh).toBe("after the write");
    expect(await memo.get("k", 1_000, 2, () => "unread")).toBe("after the write");
  });

  it("runs one load for concurrent requests of a key, and serves the rest from memory", async () => {
    const memo = new AsyncMemo<number>();
    let loads = 0;
    let release!: (v: number) => void;
    const load = () => {
      loads += 1;
      return new Promise<number>((res) => (release = res));
    };
    const a = memo.get("k", 1_000, 0, load);
    const b = memo.get("k", 1_000, 10, load);
    await new Promise((res) => setTimeout(res, 0)); // the load starts on the next microtask
    release(7);
    expect(await Promise.all([a, b])).toEqual([7, 7]);
    expect(await memo.get("k", 1_000, 500, load)).toBe(7);
    expect(loads).toBe(1);
  });

  it("past the TTL serves the old value at once and refreshes it in the background, keys apart", async () => {
    const memo = new AsyncMemo<string>();
    let loads = 0;
    const load = (v: string) => () => {
      loads += 1;
      return v;
    };
    expect(await memo.get("a", 1_000, 0, load("one"))).toBe("one");
    expect(await memo.get("b", 1_000, 0, load("other"))).toBe("other");
    // Stale: the request is answered from memory, and one load replaces the value.
    expect(await memo.get("a", 1_000, 1_000, load("two"))).toBe("one");
    expect(await memo.get("a", 1_000, 1_001, load("three"))).toBe("one"); // the refresh is still the one in flight
    await new Promise((res) => setTimeout(res, 0));
    expect(await memo.get("a", 1_000, 1_002, load("four"))).toBe("two");
    expect(loads).toBe(3);
  });

  it("past the stale window waits for the load, as a first read does", async () => {
    const memo = new AsyncMemo<string>();
    expect(await memo.get("a", 1_000, 0, () => "old")).toBe("old");
    expect(await memo.get("a", 1_000, 1_000 + STALE_MS, () => "new")).toBe("new");
  });

  it("keeps serving the old value when a background refresh throws, and retries next time", async () => {
    const memo = new AsyncMemo<string>();
    expect(await memo.get("a", 1_000, 0, () => "old")).toBe("old");
    expect(
      await memo.get("a", 1_000, 1_000, () => {
        throw new Error("boom");
      }),
    ).toBe("old");
    await new Promise((res) => setTimeout(res, 0));
    expect(await memo.get("a", 1_000, 1_001, () => "new")).toBe("old");
    await new Promise((res) => setTimeout(res, 0));
    expect(await memo.get("a", 1_000, 1_002, () => "newer")).toBe("new");
  });

  it("does not remember a load that threw, so the next request tries again", async () => {
    const memo = new AsyncMemo<number>();
    await expect(
      memo.get("k", 1_000, 0, () => {
        throw new Error("boom");
      }),
    ).rejects.toThrow("boom");
    expect(await memo.get("k", 1_000, 1, () => 3)).toBe(3);
  });
});

describe("keepGood", () => {
  const good = { ok: true, json: { ok: true, n: 1 } };
  const settle = () => new Promise((r) => setTimeout(r, 0));

  it.each([
    ["a spawn that failed", { ok: false, json: null }],
    ["a reply that says it failed", { ok: true, json: { ok: false } }],
  ])("hands %s to whoever waited, and asks again next time", async (_name, bad) => {
    const memo = new AsyncMemo<typeof bad | typeof good>();
    expect(await keepGood(memo, "k", 100, 0, () => bad)).toEqual(bad);
    expect(await keepGood(memo, "k", 100, 1, () => good)).toEqual(good);
  });

  it("keeps the last good answer when a refresh fails", async () => {
    const memo = new AsyncMemo<{ ok: boolean; json: Record<string, unknown> | null }>();
    await keepGood(memo, "k", 100, 0, () => good);
    await keepGood(memo, "k", 100, 200, () => ({ ok: false, json: null }));
    await settle();
    expect(await keepGood(memo, "k", 100, 300, () => ({ ok: false, json: null }))).toEqual(good);
  });
});

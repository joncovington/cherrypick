import { afterEach, describe, expect, it, vi } from "vitest";
import { ANSWER_WAIT_MS, postArm, postDisarm } from "../src/lib/liveArming";

// The arm dialog cannot be closed while a confirm or a disarm is in flight, so each POST must stop
// waiting on its own: it carries a time limit, and running out says what that means.

type Seen = { url: string; signal: AbortSignal | null | undefined };

function stubFetch(seen: Seen[]) {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      if (url === "/api/csrf")
        return Promise.resolve(
          new Response(JSON.stringify({ token: "t" }), { status: 200, headers: { "content-type": "application/json" } }),
        );
      seen.push({ url, signal: init?.signal });
      return Promise.reject(new DOMException("The operation timed out.", "TimeoutError"));
    }),
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("guard: an arm or disarm POST stops waiting", () => {
  it("waits longer than the server's own 120 s limit on a module command", () => {
    expect(ANSWER_WAIT_MS).toBeGreaterThan(120_000);
  });

  it("the confirm carries a time limit and says what running out means", async () => {
    const seen: Seen[] = [];
    stubFetch(seen);
    await expect(postArm("meic", "d", "YES")).rejects.toThrow(/No answer from the server after 150 s\. The arm may still have run/);
    expect(seen).toHaveLength(1);
    expect(seen[0]!.signal).toBeInstanceOf(AbortSignal);
  });

  it("the disarm the same", async () => {
    const seen: Seen[] = [];
    stubFetch(seen);
    await expect(postDisarm("meic")).rejects.toThrow(/No answer from the server after 150 s\. The disarm may still have run/);
    expect(seen[0]!.signal).toBeInstanceOf(AbortSignal);
  });

  it("any other failure passes through unchanged", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        url === "/api/csrf"
          ? Promise.resolve(new Response(JSON.stringify({ token: "t" }), { status: 200 }))
          : Promise.reject(new TypeError("Failed to fetch")),
      ),
    );
    await expect(postDisarm("meic")).rejects.toThrow("Failed to fetch");
  });
});

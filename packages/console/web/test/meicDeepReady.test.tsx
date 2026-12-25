import { describe, it, expect, vi, beforeEach } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

// Every query the page asks for, with its options: a server render never fetches, so whether a read
// is held shows only in what it was asked with.
const asked: Array<{ queryKey: readonly unknown[]; enabled?: unknown }> = [];
vi.mock("@tanstack/react-query", async (real) => {
  const rq = await real<typeof import("@tanstack/react-query")>();
  return {
    ...rq,
    useQuery: (opts: Parameters<typeof rq.useQuery>[0]) => {
      asked.push(opts as (typeof asked)[number]);
      return rq.useQuery(opts);
    },
  };
});

const { MeicDeepCards } = await import("../src/pages/Meic/MeicDeepCards");
const { MeicLightbox } = await import("../src/lightbox/manifests/MeicLightbox");

const deepAsks = () => asked.filter((o) => o.queryKey[0] === "meic-deep");
const render = (el: React.ReactElement, client = new QueryClient()) =>
  renderToString(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/meic/sessions"]}>{el}</MemoryRouter>
    </QueryClientProvider>,
  );

beforeEach(() => {
  asked.length = 0;
});

describe("the sessions tab's deep read waits for the page's era (#1739)", () => {
  it("is asked for held while the page does not know its era, and live once it does", () => {
    render(<MeicDeepCards mode="paper" ready={false} />);
    expect(deepAsks().map((o) => o.enabled)).toEqual([false]);
    asked.length = 0;
    render(<MeicDeepCards mode="paper" />);
    expect(deepAsks().map((o) => o.enabled)).toEqual([true]);
  });

  it("shows its skeletons while held, never the empty scope's line or a calendar", () => {
    const out = render(<MeicDeepCards mode="paper" ready={false} />);
    expect(out).toContain("skeleton");
    expect(out).not.toContain("no closed trades");
    expect(out).not.toContain("sc-grid");
    // With the marks in and the nets held, the calendar waits too: it never says there are none.
    const c = new QueryClient();
    c.setQueryData(["performance", "meic", "ALL", "paper"], { ok: true, groups: [] });
    expect(render(<MeicDeepCards mode="paper" ready={false} />, c)).not.toContain("no sessions yet");
  });

  it("is held by the MEIC page until its scope read answers, and runs once it has", () => {
    render(<MeicLightbox slide="sessions" />);
    expect(deepAsks().map((o) => o.enabled)).toEqual([false]);

    asked.length = 0;
    const c = new QueryClient();
    c.setQueryData(["meic-scope", "paper", null], { symbols: [], arms: [], eras: [{ era: "e1", trades: 3 }], currentEra: "e1" });
    render(<MeicLightbox slide="sessions" />, c);
    expect(deepAsks().map((o) => [o.enabled, o.queryKey[4]])).toEqual([[true, "e1"]]);
  });

  it("holds the performance and attempts tabs' reads the same way, drawing their skeletons meanwhile", () => {
    const reads = { performance: ["meic-performance"], attempts: ["attempts", "occupancy"] };
    const known = new QueryClient();
    known.setQueryData(["meic-scope", "paper", null], { symbols: [], arms: [], eras: [{ era: "e1", trades: 3 }], currentEra: "e1" });
    for (const [slide, keys] of Object.entries(reads)) {
      const enabled = () => asked.filter((o) => keys.includes(String(o.queryKey[0]))).map((o) => o.enabled);
      asked.length = 0;
      const out = render(<MeicLightbox slide={slide} />);
      expect(new Set(enabled()), slide).toEqual(new Set([false]));
      expect(out).toContain("skeleton");
      expect(out).not.toContain("nothing recorded for this day");
      asked.length = 0;
      render(<MeicLightbox slide={slide} />, known);
      expect(new Set(enabled()), slide).toEqual(new Set([true]));
    }
  });
});

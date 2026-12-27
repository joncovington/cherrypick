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

const { MeicLightbox } = await import("../src/lightbox/manifests/MeicLightbox");

const deepAsks = () => asked.filter((o) => ["meic-sessions", "meic-deep"].includes(String(o.queryKey[0])));
const render = (el: React.ReactElement, client = new QueryClient()) =>
  renderToString(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/meic/sessions"]}>{el}</MemoryRouter>
    </QueryClientProvider>,
  );

beforeEach(() => {
  asked.length = 0;
});

describe("the sessions tab's reads wait for the page's era (#1739)", () => {
  it("is held by the MEIC page until its scope read answers, and runs once it has", () => {
    render(<MeicLightbox slide="sessions" />);
    expect(deepAsks().map((o) => o.enabled)).toEqual([false, false]);

    asked.length = 0;
    const c = new QueryClient();
    c.setQueryData(["meic-scope", "paper", null], { symbols: [], arms: [], eras: [{ era: "e1", trades: 3 }], currentEra: "e1" });
    render(<MeicLightbox slide="sessions" />, c);
    expect(deepAsks().map((o) => [o.enabled, o.queryKey[4]])).toEqual([
      [true, "e1"],
      [true, "e1"],
    ]);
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
      // The strikes held wait once more: for the checks, which say the day and the symbol to draw.
      const first = asked.filter((o) => String(o.queryKey[0]) === keys[0]).map((o) => o.enabled);
      expect(new Set(first), slide).toEqual(new Set([true]));
    }
  });
});

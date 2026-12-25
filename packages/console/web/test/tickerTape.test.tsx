import fs from "node:fs";
import path from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { TapeEntry, TapePayload } from "@console/shared";
import type { QuoteState } from "../src/lib/wsClient";

/** The status bar's tape: priced by one poll, drawn twice so the join never shows, still under reduced motion. */

let tape: TapePayload | undefined;
let quote: QuoteState | undefined;
const quoted = vi.fn<(symbol: string) => void>();
const future = (product: string) => ({
  ...{ product, label: `/${product}`, name: product, contract: `/${product}H7` },
  ...{ streamerSymbol: `/${product}H27:X`, expiration: "2027-03-19", reason: null },
});
vi.mock("../src/lib/api", () => ({
  useTape: () => ({ data: tape }),
  useFuturesTicker: () => ({ data: { refreshedAt: null, entries: ["ES", "NQ", "CL", "GC", "ZB"].map(future) } }),
}));
vi.mock("../src/lib/useQuote", () => ({
  useQuote: (s: string) => {
    quoted(s);
    return quote;
  },
}));

const { BASE_LAP_S, playbackRate, TickerTape } = await import("../src/components/shell/TickerTape");
const { formatPrice, FuturesTicker } = await import("../src/components/shell/FuturesTicker");

const entry = (symbol: string, over: Partial<TapeEntry> = {}): TapeEntry => ({
  ...{ symbol, label: symbol, product: null, contract: null, expiration: null },
  ...{ price: 101, change: 1, changePct: 1, fresh: true },
  ...over,
});
const render = (el = <TickerTape />) => renderToString(<MemoryRouter>{el}</MemoryRouter>).replace(/<!-- -->/g, "");

beforeEach(() => {
  quoted.mockClear();
  quote = undefined;
  tape = {
    speedPxPerSecond: 65,
    groups: [
      { name: "Futures", entries: [entry("/YMH27:XCBT", { label: "/YM", product: "YM" })] },
      { name: "Indexes", entries: [entry("SPX"), entry("SKEW", { change: null, changePct: null, fresh: false })] },
      { name: "Stocks", entries: [entry("ZZTOP", { price: 99, change: -1, changePct: -1 })] },
    ],
  };
});

describe("TickerTape", () => {
  it("holds quotes for /GC and /ZB alone, never for a symbol of its own", () => {
    render();
    expect(new Set(quoted.mock.calls.map(([s]) => s))).toEqual(new Set(["/GCH27:X", "/ZBH27:X"]));
  });

  it("links a symbol to its chart, and only where there is one", () => {
    const html = render();
    expect(html).toContain('href="/charts/chart?symbol=ZZTOP&amp;tf=1d"');
    expect(html).toContain('href="/charts/chart?symbol=SPX&amp;tf=5m"');
    expect(html).toContain('href="/charts/chart?symbol=/GC&amp;tf=5m"');
    expect(html).not.toContain("symbol=SKEW");
    expect(html).not.toContain("YMH27");
  });

  it("hides the second lap from a screen reader and the tab order", () => {
    const [, first, second] = render().split('<div class="tape-lap"');
    expect(first).not.toContain("tabindex");
    expect(second).toMatch(/^ aria-hidden="true"/);
    expect(second!.match(/<a /g)!.length).toBe(second!.match(/tabindex="-1"/g)!.length);
  });

  it("states direction by an arrow as well as color, and no change for an old price", () => {
    const html = render();
    expect(html).toContain("▲1.00%");
    expect(html).toContain("▼1.00%");
    expect(html).toMatch(/tape-muted[^>]*><span class="tape-symbol">SKEW<\/span><span class="tape-price">101\.00<\/span><\/span>/);
  });

  it("says why there is no tape", () => {
    tape = { speedPxPerSecond: 65, groups: [] };
    expect(render()).toContain("no streamed symbols yet");
    tape = { speedPxPerSecond: 65, groups: [], degraded: { reason: "locked" } };
    expect(render()).toContain("ticker tape unavailable");
    // /GC and /ZB have left the fixed futures on a narrow bar whether or not there is a tape to join.
    expect(render()).toContain("symbol=/GC");
  });
});

describe("the fixed futures", () => {
  it("link to their charts and show a live change with an arrow", () => {
    quote = { last: 99, prevClose: 100, source: "dxlink", direction: null, ts: 0 };
    const html = render(<FuturesTicker />);
    expect(html).toContain('href="/charts/chart?symbol=/ES&amp;tf=5m"');
    expect(html).toContain('▼<span class="futures-chip-pct">1.00%');
  });

  it("show no change for a cached price", () => {
    quote = { last: 99, prevClose: 100, source: "cache", direction: null, ts: 0 };
    expect(render(<FuturesTicker />)).not.toContain("futures-chip-change");
  });

  it("print the 10-year note in halves of a 32nd", () => {
    expect(formatPrice("ZN", 105.984375)).toBe("105'31+");
    expect(formatPrice("ZN", 106)).toBe("106'00");
  });
});

describe("the tape's motion", () => {
  const css = fs.readFileSync(path.resolve(__dirname, "../src/styles.css"), "utf8");

  it("moves a lap at the configured speed, from the stylesheet's own length", () => {
    expect(css).toContain(`animation: ticker-tape ${String(BASE_LAP_S)}s linear infinite`);
    expect((BASE_LAP_S * 6500) / (6500 * playbackRate(6500, 65))).toBe(100);
    expect(playbackRate(13_000, 65)).toBe(0.5);
    expect(playbackRate(0, 65)).toBe(1);
  });

  it("stops under reduced motion and scrolls by hand", () => {
    const at = css.indexOf("(prefers-reduced-motion: reduce) {\n  .tape-run {");
    expect(at).toBeGreaterThan(0);
    const block = css.slice(at, css.indexOf("\n}", at));
    expect(block).toMatch(/\.tape-run \{\s*animation: none/);
    expect(block).toMatch(/\.tape \{\s*overflow-x: auto/);
  });
});

import { afterEach, describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { LibraryResult, LibraryRow } from "@console/shared";
import { Actions } from "../src/pages/Backtest/LibraryTab";
import { gridDeclare, ideaDeclare, variantDeclare } from "../src/lib/api";

const html = (el: React.ReactElement) =>
  renderToString(<QueryClientProvider client={new QueryClient()}>{el}</QueryClientProvider>).replace(/<!--\s*-->/g, "");

const ROW: LibraryRow = {
  id: "base",
  words: "as published",
  trades: 40,
  sessions: 120,
  net: 900,
  net_stressed: 400,
  passes: true,
  rank: { read: "ranked", sharpe: 1.2, dsr: 0.6 },
  placebo: null,
  automation: null,
  why_not: "this point is declared already",
};

const RESULT: LibraryResult = {
  name: "library-2612011200-c1",
  symbol: "SPY",
  licensed: false,
  generated_at: null,
  candidate: { id: "c1", name: "spy-puts", title: "Puts", mechanism: "puts are dear", sources: [] },
  signal: false,
  automations_refused: null,
  rows: [ROW],
  declared: ["base"],
};

describe("a declared library point (#1772)", () => {
  it("is named by its register item", () => {
    const out = html(<Actions result={{ ...RESULT, items: { base: 134 } }} row={ROW} />);
    expect(out).toContain("declared · item 134");
    expect(out).not.toContain("Declare again");
  });

  it("offers Declare again while its row is in its result and not in the register", () => {
    expect(html(<Actions result={{ ...RESULT, items: {} }} row={ROW} />)).toContain("Declare again");
    // A read with no item numbers at all says nothing it does not know.
    expect(html(<Actions result={RESULT} row={ROW} />)).not.toContain("Declare again");
  });
});

describe("Declare's calls (#1772)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("send the typed mechanism with the item", async () => {
    const calls: Array<{ url: string; body: unknown }> = [];
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      if (url === "/api/csrf") return new Response(JSON.stringify({ token: "t" }), { status: 200 });
      calls.push({ url, body: JSON.parse(String(init?.body)) });
      return new Response(JSON.stringify({ ok: true }), { status: 200 });
    });
    const why = "Dealers hedge into the close.";
    await ideaDeclare("mine", "ideas-mine-2611181000", "vix:above:3", why);
    await gridDeclare("mine", "grid-mine-2611181000", "width=x1.5", why);
    await variantDeclare("mine", "variants-mine-2611291400", "v2", why);
    expect(calls.map((c) => (c.body as { mechanism?: string }).mechanism)).toEqual([why, why, why]);
  });
});

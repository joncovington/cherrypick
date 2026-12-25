import { afterEach, describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { LibraryBoard } from "@console/shared";
import { getJsonWithReason } from "../src/lib/api";
import { LibraryCard, heldReason } from "../src/pages/Backtest/LibraryTab";

/**
 * Backtest › library when its read fails (#2207): the reason reaches the page, the card says so with
 * a chip, and the last good read stays on screen. Before, the page sat on "Reading the library…" or
 * swapped a drawn board for a line that named a URL and a status.
 */

const html = (el: React.ReactElement) =>
  renderToString(
    <MemoryRouter initialEntries={["/backtest/library"]}>
      <QueryClientProvider client={new QueryClient()}>{el}</QueryClientProvider>
    </MemoryRouter>,
  ).replace(/<!--\s*-->/g, "");

const BOARD: LibraryBoard = { results: [], library_trials: 0, ranking: [], withheld: 0 };
const REASON = "config bridge unavailable — timed out after 45 s";
const card = (board: LibraryBoard | undefined, reason: string | null, updatedAt?: number) =>
  html(<LibraryCard board={board} reason={reason} updatedAt={updatedAt} schema={null} hand={[]} handNote={null} />);

afterEach(() => vi.unstubAllGlobals());

const answer = (status: number, body: string) =>
  vi.stubGlobal("fetch", async () => new Response(body, { status, headers: { "content-type": "application/json" } }));

describe("a read that keeps the server's reason", () => {
  it("throws the body's error when the answer carries one", async () => {
    answer(502, JSON.stringify({ error: REASON, code: "unavailable" }));
    await expect(getJsonWithReason("/api/backtest/library")).rejects.toThrow(REASON);
  });

  it("falls back to the address and status when the body says nothing", async () => {
    answer(502, "<html>bad gateway</html>");
    await expect(getJsonWithReason("/api/backtest/library")).rejects.toThrow("/api/backtest/library: HTTP 502");
    answer(500, JSON.stringify({ code: "unavailable" }));
    await expect(getJsonWithReason("/api/backtest/library")).rejects.toThrow("/api/backtest/library: HTTP 500");
  });

  it("returns a good answer as it is", async () => {
    answer(200, JSON.stringify(BOARD));
    await expect(getJsonWithReason<LibraryBoard>("/api/backtest/library")).resolves.toEqual(BOARD);
  });
});

describe("the reason the card holds", () => {
  it("is the failure's own text", () => {
    expect(heldReason(null, { error: new Error(REASON), isSuccess: false })).toBe(REASON);
  });

  it("stays while the page asks again, and goes with a good read", () => {
    // A failed read with nothing kept goes back to pending on its next ask, its error cleared.
    expect(heldReason(REASON, { error: null, isSuccess: false })).toBe(REASON);
    expect(heldReason(REASON, { error: null, isSuccess: true })).toBeNull();
    expect(heldReason(null, { error: null, isSuccess: false })).toBeNull();
  });
});

describe("the library card", () => {
  it("reads as loading on a first load, with no chip", () => {
    const out = card(undefined, null);
    expect(out).toContain("Reading the library…");
    expect(out).not.toContain("library read failed");
  });

  it("shows no chip on a good read", () => {
    const out = card(BOARD, null, 1);
    expect(out).toContain("candidates under test");
    expect(out).not.toContain("library read failed");
  });

  it("says a failed read failed, with the reason on the chip and no loading or error line", () => {
    const out = card(undefined, REASON);
    expect(out).toContain("library read failed");
    expect(out).toContain(REASON);
    expect(out).toContain("card-warns");
    expect(out).not.toContain("Reading the library…");
    expect(out).not.toContain("pnl-neg");
  });

  it("keeps the last good board under the chip when a later read fails", () => {
    const out = card(BOARD, REASON, 1);
    expect(out).toContain("library read failed");
    expect(out).toContain("candidates under test");
    expect(out).toContain("Hand-built");
    expect(out).not.toContain("pnl-neg");
  });
});

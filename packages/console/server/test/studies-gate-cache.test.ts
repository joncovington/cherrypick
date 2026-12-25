import { afterEach, expect, it } from "vitest";
import { readStudies, resetStudiesCache, setStudiesCaller, TTL_MS } from "../src/services/studiesBridge.js";

/**
 * The orchestrator takes a licensed result's figures out of the studies board while the results gate is
 * closed. The board is served stale while it refreshes, so a board read with the gate open must never
 * answer a request made once it has closed.
 */

afterEach(() => {
  setStudiesCaller();
  resetStudiesCache();
});

const board =
  (word: string, withheld = false) =>
  async () => ({ ok: true, json: { ok: true, rows: [], unregistered: [word], ...(withheld ? { withheld } : {}) }, error: null });

it("keeps a board per gate state, and serves a stale one only to the same state", async () => {
  setStudiesCaller(board("with figures"));
  await readStudies(true, 0);
  setStudiesCaller(board("withheld", true));
  expect((await readStudies(false, 1)).data?.unregistered).toEqual(["withheld"]);
  expect((await readStudies(true, TTL_MS)).data?.unregistered).toEqual(["with figures"]); // stale, refreshing
});

it("never serves or keeps a board with its figures in while the caller says the gate is closed", async () => {
  setStudiesCaller(board("with figures"));
  expect(await readStudies(false, 0)).toMatchObject({ ok: false, data: null });
  setStudiesCaller(board("withheld", true));
  expect((await readStudies(false, 1)).data?.unregistered).toEqual(["withheld"]);
});

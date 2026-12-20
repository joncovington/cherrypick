import { describe, it, expect } from "vitest";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { CandleBar } from "@console/shared";

import {
  buildComposite,
  buildProfile,
  defaultRowSize,
  rowSizeFor,
  etInstant,
  overnightProfile,
  sessionDates,
  untestedPocs,
  NO_HOLIDAYS,
} from "../src/lib/marketProfile";

/**
 * The Intraday chart's profile is a TypeScript mirror of `cherrypick.core.marketprofile`. Both answer
 * the same fixture file, which `packages/core/tests/test_marketprofile.py` also reads, so the two
 * cannot drift apart without a red test on one side. The fixture's first case is worked by hand in
 * the Python test, and its value area (99-103) is the guard: a one-row expansion gives 100-103 and
 * fails here too (shown by breaking the port that way on purpose).
 */

interface FixtureCase {
  name: string;
  row_size: number;
  bar_seconds: number;
  session: string | null;
  bars: CandleBar[];
  expected: Record<string, unknown> & { rows: { price: number; letters: string; volume: number }[] };
}

const HERE = path.dirname(fileURLToPath(import.meta.url));
const FIXTURE = JSON.parse(
  fs.readFileSync(path.join(HERE, "..", "..", "..", "core", "tests", "fixtures", "marketprofile_cases.json"), "utf-8"),
) as {
  row_sizes: [number, number][];
  symbol_row_sizes: [string, number, number][];
  cases: FixtureCase[];
  composites: FixtureComposite[];
  untested: FixtureUntested[];
};

interface FixtureUntested {
  name: string;
  row_size: number;
  bar_seconds: number;
  sessions: string[];
  bars?: CandleBar[];
  bars_from?: string;
  expected: Array<[string, number]>;
}

describe("overnightProfile mirrors core.marketprofile.overnight_profile", () => {
  const overnight = (FIXTURE as unknown as { overnight: Array<FixtureComposite & { session: string }> }).overnight;
  it.each(overnight.map((c) => [c.name, c] as const))("%s", (_name, c) => {
    const bars = c.bars ?? FIXTURE.cases.find((k) => k.name === c.bars_from)!.bars;
    const got = overnightProfile(bars, { session: c.session, rowSize: c.row_size, barSeconds: c.bar_seconds });
    expect(got).not.toBeNull();
    const p = got!;
    expect(p.rows.map((r) => [r.price, r.tpo])).toEqual(c.expected.rows.map((r) => [r.price, r.tpo]));
    p.rows.forEach((r, i) => expect(r.volume).toBeCloseTo(c.expected.rows[i]!.volume, 6));
    for (const [ts, py] of Object.entries(COMPOSITE_KEYS)) {
      const want = c.expected[py];
      const have = (p as unknown as Record<string, unknown>)[ts];
      if (typeof want === "number") expect(have, ts).toBeCloseTo(want, 6);
      else expect(have, ts).toEqual(want);
    }
  });

  it("places 18:00 and 09:30 ET on the right instant either side of a clock change", () => {
    expect(etInstant("2026-11-13", 18 * 60)).toBe(Date.parse("2026-11-13T23:00:00Z") / 1000); // EST
    expect(etInstant("2026-07-15", 9 * 60 + 30)).toBe(Date.parse("2026-07-15T13:30:00Z") / 1000); // EDT
  });
});

describe("untestedPocs mirrors core.marketprofile.untested_pocs", () => {
  it.each(FIXTURE.untested.map((c) => [c.name, c] as const))("%s", (_name, c) => {
    const bars = c.bars ?? FIXTURE.cases.find((k) => k.name === c.bars_from)!.bars;
    expect(untestedPocs(bars, { sessions: c.sessions, rowSize: c.row_size, barSeconds: c.bar_seconds })).toEqual(c.expected);
  });
});

interface FixtureComposite {
  name: string;
  row_size: number;
  bar_seconds: number;
  sessions: string[];
  bars?: CandleBar[];
  bars_from?: string;
  expected: Record<string, unknown> & { rows: { price: number; tpo: number; volume: number }[] };
}

/** The Python key each composite field answers for. */
const COMPOSITE_KEYS: Record<string, string> = {
  sessions: "sessions",
  rowSize: "row_size",
  high: "high",
  low: "low",
  poc: "poc",
  val: "val",
  vah: "vah",
  tpoTotal: "tpo_total",
  volumeTotal: "volume_total",
  volumePoc: "volume_poc",
};

describe("buildComposite mirrors core.marketprofile.build_composite", () => {
  it.each(FIXTURE.composites.map((c) => [c.name, c] as const))("%s", (_name, c) => {
    const bars = c.bars ?? FIXTURE.cases.find((k) => k.name === c.bars_from)!.bars;
    const got = buildComposite(bars, { sessions: c.sessions, rowSize: c.row_size, barSeconds: c.bar_seconds });
    expect(got).not.toBeNull();
    const p = got!;
    expect(p.rows.map((r) => [r.price, r.tpo])).toEqual(c.expected.rows.map((r) => [r.price, r.tpo]));
    p.rows.forEach((r, i) => expect(r.volume).toBeCloseTo(c.expected.rows[i]!.volume, 6));
    for (const [ts, py] of Object.entries(COMPOSITE_KEYS)) {
      const want = c.expected[py];
      const have = (p as unknown as Record<string, unknown>)[ts];
      if (typeof want === "number") expect(have, ts).toBeCloseTo(want, 6);
      else expect(have, ts).toEqual(want);
    }
  });
});

/** The Python key each mirror field answers for. */
const KEYS: Record<string, string> = {
  session: "session",
  rowSize: "row_size",
  periods: "periods",
  open: "open",
  close: "close",
  high: "high",
  low: "low",
  poc: "poc",
  val: "val",
  vah: "vah",
  tpoTotal: "tpo_total",
  ibLow: "ib_low",
  ibHigh: "ib_high",
  extensionUp: "extension_up",
  extensionDown: "extension_down",
  tailHigh: "tail_high",
  tailLow: "tail_low",
  poorHigh: "poor_high",
  poorLow: "poor_low",
  singlePrints: "single_prints",
  volumeTotal: "volume_total",
  volumePoc: "volume_poc",
};

describe("marketProfile mirrors core.marketprofile", () => {
  it.each(FIXTURE.symbol_row_sizes)("row size for %s at %d is %d", (symbol, price, size) => {
    expect(rowSizeFor(symbol, price)).toBe(size);
  });

  it.each(FIXTURE.row_sizes)("default row size for %d is %d", (price, size) => {
    expect(defaultRowSize(price)).toBe(size);
  });

  it.each(FIXTURE.cases.map((c) => [c.name, c] as const))("%s", (_name, c) => {
    const got = buildProfile(c.bars, { rowSize: c.row_size, barSeconds: c.bar_seconds, session: c.session });
    expect(got).not.toBeNull();
    const p = got!;
    expect(p.rows.map((r) => [r.price, r.letters])).toEqual(c.expected.rows.map((r) => [r.price, r.letters]));
    p.rows.forEach((r, i) => expect(r.volume).toBeCloseTo(c.expected.rows[i]!.volume, 6));
    for (const [ts, py] of Object.entries(KEYS)) {
      const want = c.expected[py];
      const have = (p as unknown as Record<string, unknown>)[ts];
      // Volume shares sum in float, so a total can land 1e-10 off a whole number on either side.
      if (typeof want === "number") expect(have, ts).toBeCloseTo(want, 6);
      else expect(have, ts).toEqual(want);
    }
  });

  it("the hand-worked case's value area is the two-row expansion's", () => {
    const c = FIXTURE.cases[0]!;
    const p = buildProfile(c.bars, { rowSize: c.row_size, barSeconds: c.bar_seconds, session: c.session })!;
    expect([p.poc, p.val, p.vah]).toEqual([101, 99, 103]);
  });

  it("profiles /NQ's day session only and reads its sessions", () => {
    const nq = FIXTURE.cases.find((c) => c.name.startsWith("/NQ"))!;
    expect(sessionDates(nq.bars, NO_HOLIDAYS)).toEqual(["2026-11-13"]);
  });

  it("refuses a bar that straddles two periods", () => {
    const t = FIXTURE.cases[0]!.bars[0]!.t + 5 * 60; // 09:35
    expect(() => buildProfile([{ t, o: 1, h: 1, l: 1, c: 1, v: 0 }], { rowSize: 1, barSeconds: 900 })).toThrow();
    expect(buildProfile([], { rowSize: 1, barSeconds: 60 })).toBeNull();
  });
});

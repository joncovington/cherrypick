import { afterEach, describe, expect, it } from "vitest";
import type { ConsoleConfig } from "../src/config.js";
import { readMeicChanges, setMeicChangesCaller } from "../src/readers/meicChanges.js";

/** MEIC's changes tab: the console asks MEIC for exactly the filters picked and renames what it prints. */

const CONFIG = { paths: { meicDir: "books" } } as unknown as ConsoleConfig;
const PRINTED = {
  arm: "arm-b",
  against: "arm-a",
  asked: null,
  state: "running",
  says: "b",
  starts: null,
  first: "2026-11-02",
  last: "2026-12-01",
  since: "2026-11-09",
  settings: [],
  sessions: 12,
  gap: 4,
  range: [1, 7],
  reading: "ready",
  direction: "better",
  togo: 0,
  better: 9,
  trimmed: 3.5,
  paired_first: "2026-11-09",
  paired_last: "2026-12-01",
  unscored: 0,
  path: [["2026-12-01", 4, 1, 7]],
};
const good = {
  ok: true,
  json: {
    ok: true,
    min_sessions: 10,
    first: "2026-11-02",
    last: "2026-12-01",
    changes: [PRINTED],
    past: [],
    rules: [],
    unscored: { changes: 3, past: 1 },
  },
  error: null,
};

afterEach(() => setMeicChangesCaller());

describe("MEIC's changes read", () => {
  it("asks for the paper ledger with the count, symbol and era picked", async () => {
    const asked: string[][] = [];
    setMeicChangesCaller((argv) => (asked.push(argv), good));
    await readMeicChanges(CONFIG, "since", { symbol: null, era: null });
    await readMeicChanges(CONFIG, "all", { symbol: "XSP", era: "ALL" });
    expect(asked[0]![1]).toMatch(/books.paper_trades\.db$/);
    expect(asked.map((a) => a.slice(2))).toEqual([
      ["changes", "--scope=since", "--era=advisor"],
      ["changes", "--scope=all", "--era=ALL", "--symbol=XSP"],
    ]);
  });

  it("keeps one answer for each set of filters", async () => {
    let n = 0;
    setMeicChangesCaller(() => (n++, good));
    const read = (symbol: string | null, count: "since" | "all") => readMeicChanges(CONFIG, count, { symbol, era: null }, 1000);
    await read("SPX", "since");
    await read("SPX", "since");
    expect(n).toBe(1);
    await read("XSP", "since");
    await read("SPX", "all");
    expect(n).toBe(3);
  });

  it("passes every figure through under the console's names", async () => {
    setMeicChangesCaller(() => good);
    const x = await readMeicChanges(CONFIG, "since", { symbol: null, era: null });
    const { togo, paired_first, paired_last, ...rest } = PRINTED;
    expect(x.changes).toEqual([{ ...rest, toGo: togo, pairedFirst: paired_first, pairedLast: paired_last }]);
    expect(x.unscored).toEqual({ changes: 3, past: 1 });
    expect([x.error, x.needed, x.first, x.last]).toEqual([null, 10, "2026-11-02", "2026-12-01"]);
  });

  it("says why it could not be read, and reads again rather than keeping the failure", async () => {
    const answers = [
      { ok: true, json: { ok: false, error: "KeyError: x" }, error: null },
      { ok: false, json: null, error: "timed out" },
      good,
    ];
    setMeicChangesCaller(() => answers.shift()!);
    const read = () => readMeicChanges(CONFIG, "since", { symbol: null, era: null }, 1000);
    expect(await read()).toMatchObject({ error: "KeyError: x", changes: [] });
    expect((await read()).error).toBe("timed out");
    expect((await read()).error).toBeNull();
  });
});

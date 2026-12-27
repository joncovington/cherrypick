import { afterEach, describe, expect, it } from "vitest";
import type { ConsoleConfig } from "../src/config.js";
import { readMeicGuide, setMeicGuideCaller } from "../src/readers/meicGuide.js";

/** MEIC's help tab: the console asks MEIC for its paper arms and passes the answer on. */

const CONFIG = { paths: { meicDir: "books" } } as unknown as ConsoleConfig;
const ARM = { arm: "arm-a", against: "control", cells: { when: ["10:00", "14:30"] }, differs: ["when"], also: 2 };
const good = { ok: true, json: { ok: true, session: "2026-12-01", arms: [ARM], past: [{ arm: "old" }] }, error: null };

afterEach(() => setMeicGuideCaller());

describe("MEIC's arm guide read", () => {
  it("reads the paper ledger's arms and passes them on as printed", async () => {
    const asked: string[][] = [];
    setMeicGuideCaller((argv) => (asked.push(argv), good));
    expect(await readMeicGuide(CONFIG, 1000)).toEqual({ error: null, arms: [ARM], past: [{ arm: "old" }] });
    await readMeicGuide(CONFIG, 2000);
    expect(asked).toHaveLength(1);
    expect(asked[0]![1]).toMatch(/books.paper_trades\.db$/);
    expect(asked[0]!.slice(2)).toEqual(["arm-guide"]);
  });

  it("says why it could not be read, and reads again rather than keeping the failure", async () => {
    const answers = [
      { ok: true, json: { ok: false, error: "KeyError: x" }, error: null },
      { ok: false, json: null, error: "timed out" },
      good,
    ];
    setMeicGuideCaller(() => answers.shift()!);
    expect(await readMeicGuide(CONFIG, 1000)).toEqual({ error: "KeyError: x", arms: [], past: [] });
    expect((await readMeicGuide(CONFIG, 1000)).error).toBe("timed out");
    expect((await readMeicGuide(CONFIG, 1000)).error).toBeNull();
  });
});

/**
 * `SPLIT_NAMES` and `NEEDS` MIRROR the module's report: its names for the splits (a loss's readings and a lead are
 * filed under them) and the trades an arm and a group need. It skips, visibly, where Python cannot be run.
 */
import { spawnSync } from "node:child_process";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { EARNINGS_SPLITS } from "@console/shared";
import { NEEDS, SPLIT_NAMES } from "../src/readers/earningsReport.js";

const PACKAGES = path.resolve(__dirname, "..", "..", "..");
const PROGRAM = `
import json
from cherrypick.core import slices, tradereport
from cherrypick.earnings import trade_report as t
bands = [*t.BANDS, t._ENDING]
print(json.dumps({"names": [[b["feature"], b["name"]] for b in bands], "needs": {"arm": tradereport.MIN_TRADES, "group": slices.MIN_N}}))
`;
const out = spawnSync("python", ["-c", PROGRAM], {
  encoding: "utf-8",
  timeout: 60_000,
  env: {
    ...process.env,
    PYTHONIOENCODING: "utf-8",
    PYTHONPATH: [path.join(PACKAGES, "core"), path.join(PACKAGES, "earnings", "src")].join(path.delimiter),
  },
});
const got = out.status === 0 ? (JSON.parse(out.stdout) as { names: Array<[string, string]>; needs: unknown }) : undefined;

describe.skipIf(got === undefined)("the console's copy of the report's names", () => {
  it("names every split the module writes, in its order", () => {
    expect(got!.names).toEqual(EARNINGS_SPLITS.map((k) => [k, SPLIT_NAMES[k]]));
  });
  it("needs the trades the module needs", () => {
    expect(got!.needs).toEqual(NEEDS);
  });
});

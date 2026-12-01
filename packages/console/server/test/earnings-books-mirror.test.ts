/**
 * `earningsBooks` MIRRORS `core.registry.arms_in("earnings", doc)`: the books earnings runs now, which
 * the per-strategy figures keep and everything else is history (#1579). A subprocess per earnings read
 * is not worth carrying for a config read, so the rule is repeated here and this test holds the two
 * copies to one answer on the same files. It skips, visibly, where Python or core cannot be run.
 */

import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, expect, it } from "vitest";

import type { ConsoleConfig } from "../src/config.js";
import { earningsBooks } from "../src/readers/earnings.js";

const CORE = path.resolve(__dirname, "..", "..", "..", "core");
const PROGRAM = [
  "import json, sys",
  "from cherrypick.core import registry",
  "got = registry.module_arms('earnings', sys.argv[1])",
  "print(json.dumps(None if got is None else sorted(got)))",
].join("; ");

function core(dir: string): string[] | null | undefined {
  const out = spawnSync("python", ["-c", PROGRAM, dir], {
    encoding: "utf-8",
    timeout: 60_000,
    env: { ...process.env, PYTHONPATH: CORE },
  });
  if (out.status !== 0 || typeof out.stdout !== "string") return undefined;
  return JSON.parse(out.stdout) as string[] | null;
}

const probe = fs.mkdtempSync(path.join(os.tmpdir(), "earnings-books-probe-"));
const available = core(probe) !== undefined;

const CASES: Array<[string, string | null]> = [
  ["two strategies", JSON.stringify({ strategies: { iron_fly: {}, iron_condor: {} } })],
  ["a note beside them", JSON.stringify({ strategies: { iron_fly: {}, _why: "a note" } })],
  ["only a note", JSON.stringify({ strategies: { _why: "a note" } })],
  ["an empty block", JSON.stringify({ strategies: {} })],
  ["no block", JSON.stringify({ books: { control: {} } })],
  ["a list, not a block", JSON.stringify({ strategies: ["iron_fly"] })],
  ["unreadable", "{not json"],
  ["no file", null],
];

describe.skipIf(!available)("earningsBooks agrees with core.registry", () => {
  for (const [name, text] of CASES) {
    it(name, () => {
      const dir = fs.mkdtempSync(path.join(os.tmpdir(), "earnings-books-"));
      if (text !== null) fs.writeFileSync(path.join(dir, "earnings.json"), text);
      const config = { paths: { fliesConfig: path.join(dir, "flies.json") } } as unknown as ConsoleConfig;
      const mine = earningsBooks(config);
      expect(mine === null ? null : [...mine].sort()).toEqual(core(dir));
    });
  }
});

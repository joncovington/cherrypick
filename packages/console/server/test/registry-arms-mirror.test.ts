/**
 * `armsIn` / `registryArms` MIRROR `core.registry.arms_in` / `module_arms`: the arms each module's
 * config names now, which every console read uses to tell a registry arm from history (#1579). A
 * subprocess per read is not worth carrying for a config read, so the rule is repeated here and this
 * test holds the two copies to one answer on the same documents and files. It skips, visibly, where
 * Python or core cannot be run.
 */

import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, expect, it } from "vitest";

import type { ConsoleConfig } from "../src/config.js";
import { armsIn, registryArms } from "../src/readers/armStatus.js";

const CORE = path.resolve(__dirname, "..", "..", "..", "core");
// argv[1]: a JSON list of [module, doc] pairs; prints core's answer for each, sorted, in order.
const DOCS = [
  "import json, sys",
  "from cherrypick.core import registry",
  "out = [registry.arms_in(m, d) for m, d in json.loads(sys.argv[1])]",
  "print(json.dumps([None if a is None else sorted(a) for a in out]))",
].join("; ");
// argv[1]: a module, argv[2]: a config dir; core's read of that module's file.
const FILE = [
  "import json, sys",
  "from cherrypick.core import registry",
  "got = registry.module_arms(sys.argv[1], sys.argv[2])",
  "print(json.dumps(None if got is None else sorted(got)))",
].join("; ");

function python(program: string, args: string[]): unknown {
  const out = spawnSync("python", ["-c", program, ...args], {
    encoding: "utf-8",
    timeout: 60_000,
    env: { ...process.env, PYTHONPATH: CORE },
  });
  if (out.status !== 0 || typeof out.stdout !== "string") return undefined;
  return JSON.parse(out.stdout) as unknown;
}

const sorted = (s: Set<string> | null) => (s === null ? null : [...s].sort());
const available = python(DOCS, ["[]"]) !== undefined;

const DOC_CASES: Array<[string, string, unknown]> = [
  ["earnings, two strategies", "earnings", { strategies: { iron_fly: {}, iron_condor: {} } }],
  ["earnings, a strategy with no filtered arm", "earnings", { strategies: { directional_credit_spread: {} } }],
  ["earnings, the condor alone", "earnings", { strategies: { iron_condor: {} } }],
  ["earnings, a note beside them", "earnings", { strategies: { iron_fly: {}, _why: "a note" } }],
  ["earnings, only a note", "earnings", { strategies: { _why: "a note" } }],
  ["earnings, an empty block", "earnings", { strategies: {} }],
  ["earnings, no strategies block", "earnings", { books: { control: {} } }],
  ["earnings, a list, not a block", "earnings", { strategies: ["iron_fly"] }],
  ["pmcc, books", "pmcc", { books: { shield: {}, control: { enabled: false } } }],
  ["flies, arms with a note", "flies", { arms: { control: {}, _note: "x" } }],
  ["meic, profiles", "meic", { profiles: { "pm-200": {}, "pm-1400": {} } }],
  ["the first spelling wins, even empty", "pmcc", { arms: {}, books: { shield: {} } }],
  ["the first spelling wins, even not a block", "pmcc", { arms: ["x"], books: { shield: {} } }],
  ["no registry at all", "pmcc", { defaults: {} }],
  ["calendars, books and their Friday twins", "calendars", { books: { control: {}, path: {} } }],
  ["automations", "automations", { automations: { a1: {}, _note: "x" }, arms: { ignored: {} } }],
  ["automations, empty", "automations", { automations: {} }],
  ["not an object", "pmcc", ["control"]],
];

describe.skipIf(!available)("armsIn agrees with core.registry.arms_in", () => {
  const theirs = python(DOCS, [JSON.stringify(DOC_CASES.map(([, m, d]) => [m, d]))]) as Array<string[] | null>;
  DOC_CASES.forEach(([name, module, doc], i) => {
    it(name, () => {
      expect(sorted(armsIn(module, doc))).toEqual(theirs[i]);
    });
  });
});

describe.skipIf(!available)("registryArms agrees with core.registry.module_arms", () => {
  const FILE_CASES: Array<[string, string | null]> = [
    ["a registry", JSON.stringify({ books: { shield: {} } })],
    ["unreadable", "{not json"],
    ["no file", null],
  ];
  for (const [name, text] of FILE_CASES) {
    it(name, () => {
      const dir = fs.mkdtempSync(path.join(os.tmpdir(), "registry-arms-"));
      if (text !== null) fs.writeFileSync(path.join(dir, "pmcc.json"), text);
      const config = { paths: { fliesConfig: path.join(dir, "flies.json") } } as unknown as ConsoleConfig;
      expect(sorted(registryArms(config, "pmcc"))).toEqual(python(FILE, ["pmcc", dir]));
    });
  }
});

describe("registryArms reads MEIC's own risk file, never the example it falls back to", () => {
  it("names nothing history while the home file is missing", () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "registry-arms-meic-"));
    const example = path.join(dir, "config.risk.example.json");
    fs.writeFileSync(example, JSON.stringify({ books: { control: {} } }));
    const own = path.join(dir, "meic.risk.json");
    const config = { paths: { meicRiskConfig: own, meicRiskConfigFallback: example } } as unknown as ConsoleConfig;
    expect(registryArms(config, "meic")).toBeNull();
    fs.writeFileSync(own, JSON.stringify({ books: { control: {}, "pm-200": {} } }));
    expect(sorted(registryArms(config, "meic"))).toEqual(["control", "pm-200"]);
  });
});

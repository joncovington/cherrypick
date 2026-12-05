#!/usr/bin/env node
// Show that the console's guards can still fail: the vitest counterpart of scripts/guard_mutants.py.
//
// Each workspace's guard tests run once clean, where they must pass, and once under each of its mutants
// (tools/guard-mutants/mutants.mjs), where they must fail ON AN ASSERTION. A mutant whose tests still pass
// SURVIVED: the guard no longer catches the regression it was written for. A clean run that fails, a
// mutant that fails without an assertion (a crash, or source text it can no longer find) and a vitest
// that will not run are errors. Any of those exits 1; all killed exits 0. CI runs it in the console job.
//
// Read-only: the source on disk is never edited. The mutant is applied in memory by the workspace's
// `vitest.mutants.config.ts` (tools/guard-mutants/plugin.mjs), inside one vitest process, and the tests
// build their own fixtures.
//
//     node tools/guard-mutants.mjs [--only ID ...] [--json]

import { spawnSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { ENV, MUTANTS } from "./guard-mutants/mutants.mjs";

const CONSOLE = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const CONFIG = "vitest.mutants.config.ts";
const TIMEOUT_MS = 600_000;

/** Run `tests` in the workspace with its mutants config, optionally under a mutant. */
export function runVitest(workspace, tests, mutantId = null) {
  const cwd = path.join(CONSOLE, workspace);
  const env = { ...process.env };
  delete env[ENV];
  if (mutantId) env[ENV] = mutantId;
  const vitest = path.join(cwd, "node_modules", "vitest", "vitest.mjs");
  const res = spawnSync(process.execPath, [vitest, "run", "-c", CONFIG, ...tests], {
    cwd,
    env,
    encoding: "utf-8",
    timeout: TIMEOUT_MS,
    windowsHide: true,
  });
  const out = `${res.stdout ?? ""}${res.stderr ?? ""}${res.error ? `\n${res.error.message}` : ""}`.trim();
  return { code: res.status ?? -1, out };
}

/** A mutant counts as killed only when a guard ASSERTED against it, not when a test crashed under it. */
export function killedByAnAssertion(out) {
  return /AssertionError/.test(out);
}

const tail = (out, n = 6) =>
  out
    .split("\n")
    .filter((l) => l.trim())
    .slice(-n)
    .join("\n");

export function check(mutants, run = runVitest) {
  const baseline = {};
  const results = [];
  const byWorkspace = new Map();
  for (const m of mutants) byWorkspace.set(m.workspace, [...(byWorkspace.get(m.workspace) ?? []), m]);
  for (const [workspace, ms] of byWorkspace) {
    const tests = [...new Set(ms.flatMap((m) => m.tests))];
    const clean = run(workspace, tests);
    baseline[workspace] = { ok: clean.code === 0, ...(clean.code === 0 ? {} : { exit: clean.code, tail: tail(clean.out) }) };
    for (const m of ms) {
      const row = { id: m.id, breaks: m.breaks, workspace };
      if (clean.code !== 0) {
        results.push({ ...row, verdict: "error", detail: "the clean run already fails" });
        continue;
      }
      const r = run(workspace, m.tests, m.id);
      if (r.code === 1 && killedByAnAssertion(r.out)) results.push({ ...row, verdict: "killed" });
      else if (r.code === 1) results.push({ ...row, verdict: "error", detail: `failed without an assertion: ${tail(r.out)}` });
      else if (r.code === 0) results.push({ ...row, verdict: "survived", detail: tail(r.out) });
      else results.push({ ...row, verdict: "error", detail: `vitest exit ${r.code}: ${tail(r.out)}` });
    }
  }
  // A failed clean run already marks each of its mutants an error, so every mutant killed is the verdict;
  // a run of no mutants vouches for nothing.
  const ok = results.length > 0 && results.every((r) => r.verdict === "killed");
  return { ok, baseline, mutants: results };
}

function main(argv) {
  const json = argv.includes("--json");
  const at = argv.indexOf("--only");
  const only = at >= 0 ? argv.slice(at + 1).filter((a) => !a.startsWith("--")) : null;
  const mutants = MUTANTS.filter((m) => !only || only.includes(m.id));
  if (mutants.length === 0 || (only && mutants.length !== new Set(only).size)) {
    console.error(`unknown mutant id; known: ${MUTANTS.map((m) => m.id).join(", ")}`);
    return 2;
  }
  const started = Date.now();
  const report = { ...check(mutants), seconds: Math.round((Date.now() - started) / 100) / 10 };
  if (json) console.log(JSON.stringify(report, null, 2));
  else {
    for (const r of report.mutants) console.log(`${r.verdict.padEnd(9)} ${r.id.padEnd(30)} ${r.breaks}`);
    console.log(`${report.ok ? "OK" : "FAILED"} in ${report.seconds}s`);
  }
  if (!report.ok) {
    for (const [ws, b] of Object.entries(report.baseline)) if (!b.ok) console.error(`clean run of ${ws} failed:\n${b.tail}`);
    for (const r of report.mutants) if (r.verdict !== "killed") console.error(`${r.id} ${r.verdict}: ${r.detail ?? ""}`);
  }
  return report.ok ? 0 : 1;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  process.exit(main(process.argv.slice(2)));
}

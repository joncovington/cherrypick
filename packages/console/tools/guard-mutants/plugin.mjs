// The vite plugin that applies the guard mutant named by CHERRYPICK_GUARD_MUTANT: it rewrites that mutant's
// source file in memory as vitest loads it. Loaded by each workspace's `vitest.mutants.config.ts`; without the
// variable it changes nothing, so the clean run of the same config is the real code.

import path from "node:path";
import { ENV, MUTANTS } from "./mutants.mjs";

// One spelling for a path on any machine: forward slashes, and on Windows one case (a drive letter can
// arrive either way), so the mutant's file is never missed and left quietly unapplied.
const posix = (p) => {
  const slashed = p.split(path.sep).join("/").replace(/\\/g, "/");
  return process.platform === "win32" ? slashed.toLowerCase() : slashed;
};

export function guardMutants(workspace, root) {
  const id = process.env[ENV];
  const mutant = id ? MUTANTS.find((m) => m.id === id) : undefined;
  if (id && mutant === undefined) throw new Error(`unknown guard mutant ${id}`);
  const target = mutant && mutant.workspace === workspace ? posix(path.resolve(root, mutant.file)) : null;
  return {
    name: "guard-mutants",
    enforce: "pre",
    transform(code, moduleId) {
      if (target === null || posix(moduleId.split("?")[0]) !== target) return null;
      const source = code.replace(/\r\n/g, "\n");
      const at = source.indexOf(mutant.find);
      // Text that is gone, or there twice, is the finding: never a mutant that quietly does nothing.
      if (at < 0 || source.indexOf(mutant.find, at + 1) >= 0) {
        throw new Error(`cannot apply ${mutant.id}: ${mutant.file} does not hold its text exactly once`);
      }
      return { code: source.slice(0, at) + mutant.replace + source.slice(at + mutant.find.length), map: null };
    },
  };
}

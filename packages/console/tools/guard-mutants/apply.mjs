// Swaps in the mutant named by CHERRYPICK_GUARD_MUTANT, for one vitest run. Called from each workspace's
// `test/guard-mutant.setup.ts` with that workspace's `vi` (vitest resolves only from the workspaces).
// Without the variable it does nothing, so the clean run of the same config is the real code.

import path from "node:path";
import { BY_ID, ENV } from "./mutants.mjs";

export function apply(vi, workspace, workspaceRoot) {
  const id = process.env[ENV];
  if (!id) return;
  const mutant = BY_ID.get(id);
  if (mutant === undefined) throw new Error(`unknown guard mutant ${id}`);
  if (mutant.workspace !== workspace) return;
  const target = path.resolve(workspaceRoot, mutant.module);
  vi.doMock(target, async (importOriginal) => {
    const original = await importOriginal();
    // A renamed or removed export is the finding, not a mutant that quietly does nothing.
    if (!(mutant.name in original)) throw new Error(`cannot apply ${id}: ${mutant.module} has no export ${mutant.name}`);
    return { ...original, [mutant.name]: mutant.replace(original[mutant.name]) };
  });
}

// The guard mutants' config (tools/guard-mutants.mjs): the defaults vitest runs this workspace with, plus
// the setup file that swaps in the mutant named by CHERRYPICK_GUARD_MUTANT. `pnpm test` does not use it.
import { defineConfig } from "vitest/config";

export default defineConfig({
  test: { setupFiles: ["test/guard-mutant.setup.ts"] },
});

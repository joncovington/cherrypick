// The guard mutants' config (tools/guard-mutants.mjs): the defaults vitest runs this workspace with, plus the
// plugin that rewrites the source of the mutant named by CHERRYPICK_GUARD_MUTANT. `pnpm test` does not use it.
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";
import { guardMutants } from "../tools/guard-mutants/plugin.mjs";

export default defineConfig({ plugins: [guardMutants("server", fileURLToPath(new URL(".", import.meta.url)))] });

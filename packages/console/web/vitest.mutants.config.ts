// The guard mutants' config (tools/guard-mutants.mjs): this workspace's own vite config, plus the setup
// file that swaps in the mutant named by CHERRYPICK_GUARD_MUTANT. `pnpm test` does not use it.
import { defineConfig, mergeConfig } from "vitest/config";
import viteConfig from "./vite.config";

export default mergeConfig(viteConfig, defineConfig({ test: { setupFiles: ["test/guard-mutant.setup.ts"] } }));

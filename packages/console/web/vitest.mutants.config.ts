// The guard mutants' config (tools/guard-mutants.mjs): this workspace's own vite config, plus the plugin that
// rewrites the source of the mutant named by CHERRYPICK_GUARD_MUTANT. `pnpm test` does not use it.
import { fileURLToPath } from "node:url";
import { defineConfig, mergeConfig } from "vitest/config";
import viteConfig from "./vite.config";
import { guardMutants } from "../tools/guard-mutants/plugin.mjs";

export default mergeConfig(
  viteConfig,
  defineConfig({ plugins: [guardMutants("web", fileURLToPath(new URL(".", import.meta.url)))] }),
);

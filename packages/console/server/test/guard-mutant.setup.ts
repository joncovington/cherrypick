// Loaded only by vitest.mutants.config.ts: swaps in the guard mutant named by CHERRYPICK_GUARD_MUTANT
// (tools/guard-mutants/mutants.mjs). Without the variable it does nothing.
import path from "node:path";
import { fileURLToPath } from "node:url";
import { vi } from "vitest";
import { apply } from "../../tools/guard-mutants/apply.mjs";

apply(vi, "server", path.resolve(path.dirname(fileURLToPath(import.meta.url)), ".."));

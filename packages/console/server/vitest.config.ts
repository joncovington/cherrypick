import { defineConfig } from "vitest/config";

// Half the logical cores on a developer's machine. There the tests that read the real ledgers run, and many
// start python of their own: one worker per logical core overloads the machine until tests time out, and
// finishes no sooner. CI has no ledger and skips them, so it keeps vitest's own count.
export default defineConfig({
  test: { setupFiles: ["test/setup.ts"], maxWorkers: process.env["CI"] ? undefined : "50%" },
});

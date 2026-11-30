// The console's guard mutants: the vitest counterpart of scripts/guard_mutants_plugin.py.
//
// A guard is only worth its failures ("A guard has to be shown to fail", docs/conventions/working-rules.md).
// Each entry breaks one guard the way a regression would, and names the test files that must then FAIL on
// an assertion. tools/guard-mutants.mjs runs those files once clean (they must pass) and once per mutant
// (they must not). The source on disk is never edited: the workspace's `vitest.mutants.config.ts` loads
// `plugin.mjs`, which rewrites the one module's source in memory as vitest loads it, inside that one run.
// So a mutant reaches an inline check and a call a module makes to itself, as the Python side's does.
//
// Each entry:
//   id        unique, kebab-case
//   breaks    what the mutant does, in the words a failure report should use
//   workspace "server" or "web": where vitest runs, with that workspace's config
//   tests     test files, relative to the workspace, that must fail under the mutant
//   file      the source file rewritten, relative to the workspace
//   find      text that must appear in it exactly once (a renamed or reworded line is the finding)
//   replace   what it becomes

export const ENV = "CHERRYPICK_GUARD_MUTANT";

export const MUTANTS = [
  {
    id: "console-arm-any-confirm",
    breaks: "the arm route takes any confirmation, not only the literal YES",
    workspace: "server",
    tests: ["test/live-arming.test.ts"],
    file: "src/routes/liveArming.ts",
    find: 'if (body["confirm"] !== "YES")',
    replace: "if (false)",
  },
  {
    id: "console-arm-token-reused",
    breaks: "an arm confirmation token can be spent twice",
    workspace: "server",
    tests: ["test/live-arming.test.ts"],
    file: "src/services/liveArmingBridge.ts",
    find: "  dialogs.delete(id);\n  return d.loop",
    replace: "  return d.loop",
  },
  {
    id: "console-arm-any-loop",
    breaks: "a retired or unknown loop gets an arm switch",
    workspace: "server",
    tests: ["test/live-arming.test.ts"],
    file: "src/services/liveArmingBridge.ts",
    find: "(ARMABLE as readonly string[]).includes(loop)",
    replace: "true",
  },
  {
    id: "console-licensed-tabs-open",
    breaks: "backtest's licensed tabs show without an explicit backtest_results: true",
    workspace: "web",
    tests: ["test/visibility.test.ts", "test/routes.test.tsx"],
    file: "src/lib/visibility.ts",
    find: 'return known(f) && f.features["backtest_results"] === true;',
    replace: "return true;",
  },
];

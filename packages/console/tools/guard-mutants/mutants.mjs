// The console's guard mutants: the vitest counterpart of scripts/guard_mutants_plugin.py.
//
// A guard is only worth its failures ("A guard has to be shown to fail", docs/conventions/working-rules.md).
// Each entry breaks one guard the way a regression would, and names the test files that must then FAIL on
// an assertion. tools/guard-mutants.mjs runs those files once clean (they must pass) and once per mutant
// (they must not). The source is never edited: the workspace's setup file (`test/guard-mutant.setup.ts`,
// loaded by its `vitest.mutants.config.ts`) swaps one export with `vi.doMock`, inside that one test run.
//
// A mutant replaces an export where another module imports it. A function a module calls from inside
// itself is not reached by a replaced export (an ES module's own bindings are its own), so the target is
// the export the guarded code imports, or the export the test itself asserts on.
//
// Each entry:
//   id        unique, kebab-case
//   breaks    what the mutant does, in the words a failure report should use
//   workspace "server" or "web": where vitest runs, with that workspace's config
//   tests     test files, relative to the workspace, that must fail under the mutant
//   module    the module whose export is swapped, relative to the workspace
//   name      the export
//   replace   (original) => the export's replacement

export const ENV = "CHERRYPICK_GUARD_MUTANT";

export const MUTANTS = [
  {
    id: "console-arm-token-reused",
    breaks: "an arm confirmation token can be spent twice",
    workspace: "server",
    tests: ["test/live-arming.test.ts"],
    module: "src/services/liveArmingBridge.ts",
    name: "spendDialog",
    // Remembers every token it has spent and hands it back again: a confirmation reused.
    replace: (spend) => {
      const spent = new Map();
      return (id, loop, now) => {
        const dialog = spend(id, loop, now) ?? (spent.get(id)?.loop === loop ? spent.get(id) : null);
        if (dialog !== null && typeof id === "string") spent.set(id, dialog);
        return dialog;
      };
    },
  },
  {
    id: "console-arm-any-loop",
    breaks: "a retired or unknown loop gets an arm switch",
    workspace: "server",
    tests: ["test/live-arming.test.ts"],
    module: "src/services/liveArmingBridge.ts",
    name: "isArmable",
    replace: () => () => true,
  },
  {
    id: "console-licensed-tabs-open",
    breaks: "backtest's licensed tabs show without an explicit backtest_results: true",
    workspace: "web",
    tests: ["test/visibility.test.ts"],
    module: "src/lib/visibility.ts",
    name: "isBacktestResultsOn",
    replace: () => () => true,
  },
];

export const BY_ID = new Map(MUTANTS.map((m) => [m.id, m]));

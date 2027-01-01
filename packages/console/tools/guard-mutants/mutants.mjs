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
    id: "console-arm-any-login",
    breaks: "a MEIC or ladder login its config does not name gets an arm switch",
    workspace: "server",
    tests: ["test/live-arming.test.ts"],
    file: "src/services/liveArmingBridge.ts",
    find: "further.includes(loop)",
    replace: 'loop.includes(".")',
  },
  {
    id: "console-arm-drops-login",
    breaks: "arming a second MEIC or ladder login arms the main account",
    workspace: "server",
    tests: ["test/live-arming.test.ts"],
    file: "src/services/liveArmingBridge.ts",
    find: '...(login === null ? [] : ["--login", login])',
    replace: "",
  },
  {
    id: "console-ladder-login-reads-main",
    breaks: "a ladder login its config does not name reads the main account's money under that name",
    workspace: "server",
    tests: ["test/ladder-live-accounts.test.ts"],
    file: "src/routes/modules.ts",
    find: 'if (typeof asked !== "string" || !ladderLiveAccounts(config).includes(asked))\n        return reply',
    replace:
      'if (typeof asked !== "string" || !ladderLiveAccounts(config).includes(asked)) return read(null, query, reply);\n      if (false)\n        return reply',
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
  {
    id: "console-study-compare-open",
    breaks: "Compare › studies' read answers without an explicit backtest_results: true",
    workspace: "server",
    tests: ["test/study-compare-routes.test.ts"],
    file: "src/routes/backtest.ts",
    find: "Promise<BridgedResult<StudyCompare> | FastifyReply> => {\n      if (!backtestResultsOn(await getFeatures())) return refuse(reply);",
    replace: "Promise<BridgedResult<StudyCompare> | FastifyReply> => {",
  },
  {
    id: "console-fail-closed-deep-link-dropped",
    breaks: "a deep link into a fail-closed tab falls to the first tab while the features answer is loading",
    workspace: "web",
    tests: ["test/visibility.test.ts"],
    file: "src/lib/visibility.ts",
    find: "return pending && FAIL_CLOSED_SLIDES.get(module)?.has(slide) === true;",
    replace: "return false;",
  },
  {
    id: "console-attribution-asks-to-write",
    breaks: "the attribution bridge asks core for the verb that writes its store",
    workspace: "server",
    tests: ["test/attribution-bridge.test.ts"],
    file: "src/services/attributionBridge.ts",
    find: 'if (steps) argv.push("--steps");',
    replace: 'argv.push("price");',
  },
  {
    id: "console-attribution-settlement-zero",
    breaks: "a settlement the ledger does not record is read as $0",
    workspace: "server",
    tests: ["test/attribution-bridge.test.ts"],
    file: "src/services/attributionBridge.ts",
    find: 'settlement: numOrNull(o["settlement"]),',
    replace: 'settlement: num(o["settlement"]),',
  },
  {
    id: "console-attribution-unpriced-drawn",
    breaks: "an arm with no condor priced draws its money steps instead of saying so",
    workspace: "web",
    tests: ["test/meicArmPage.test.tsx"],
    file: "src/pages/Meic/MeicArmPage.tsx",
    find: "if (read === 0)",
    replace: "if (read < 0)",
  },
  {
    id: "console-attribution-ladder-unchecked",
    breaks: "a row that does not add to the cent is shown without saying so",
    workspace: "web",
    tests: ["test/attribution.test.tsx"],
    file: "src/components/attribution/TradeAttribution.tsx",
    find: "const reconciles = adds.marked && adds.gross && adds.net !== false;",
    replace: "const reconciles = true;",
  },
  {
    id: "console-attribution-settlement-drawn-zero",
    breaks: "a settlement the ledger does not record is drawn as $0.00 on the ladder",
    workspace: "web",
    tests: ["test/attribution.test.tsx"],
    file: "src/components/attribution/Ladder.tsx",
    find: "cell(allUnrecorded ? null : asCost(money.settlement))",
    replace: "cell(asCost(money.settlement ?? 0))",
  },
];

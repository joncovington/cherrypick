/**
 * The prefix of an advisor arm, in every module that runs them: `advised:<experiment>` (MEIC) or
 * `advised:<experiment>:<strategy>` (earnings). An advised arm is a twin of a strategy's own book,
 * opened beside it, so a pooled figure that added it in would count the strategy's trades twice
 * over; each module sets them apart (`meicSetApartGroup`, `earningsSetApartGroup`).
 */
export const ADVISED_ARM_PREFIX = "advised:";

/** Whether `arm` is an advisor arm (`ADVISED_ARM_PREFIX`), in any module. */
export function isAdvisedArm(arm: string): boolean {
  return arm.startsWith(ADVISED_ARM_PREFIX);
}

/**
 * `isAdvisedArm` in SQL, negated: `arm` (an SQL expression, never NULL) is not an advisor arm. GLOB,
 * not LIKE: case-sensitive, as `startsWith` is (LIKE would set `ADVISED:x` apart too). Each module's
 * reader builds its pooled scope from it, and a test per module pins that the SQL and the rule agree.
 */
export function notAdvisedClause(arm: string): [clause: string, param: string] {
  return [`${arm} NOT GLOB ?`, `${ADVISED_ARM_PREFIX}*`];
}

/**
 * The prefix of earnings' filtered arm (#2110): `filtered:<strategy>`, a paper twin of a strategy's
 * own book that opens only the entries the season review's declared filters keep. Like an advised
 * twin it holds the strategy's trades again, so no pooled figure adds it in. MIRRORS
 * `core.registry.EARNINGS_FILTERED`.
 */
export const FILTERED_ARM_PREFIX = "filtered:";

/** Whether `arm` is earnings' filtered arm (`FILTERED_ARM_PREFIX`). */
export function isFilteredArm(arm: string): boolean {
  return arm.startsWith(FILTERED_ARM_PREFIX);
}

/**
 * The prefix of earnings' exit arm: `exit:<exit>:<strategy>`, a paper twin of a strategy's own book that
 * copies every entry and adds one exit (protect-breakeven on the condor, hold-3 on the expected move butterfly). It holds the strategy's trades
 * again, so no pooled figure adds it in. MIRRORS `core.registry.EARNINGS_EXIT`.
 */
export const EXIT_ARM_PREFIX = "exit:";

/** Whether `arm` is earnings' exit arm (`EXIT_ARM_PREFIX`). */
export function isExitArm(arm: string): boolean {
  return arm.startsWith(EXIT_ARM_PREFIX);
}

/** The groups an earnings arm is set apart in. */
export type EarningsSetApartGroup = "advised" | "filtered" | "exit";

/**
 * The group an earnings arm is set apart in, or null for one of the 7 strategy arms
 * (`strat_test:<strategy>`) a pooled figure adds up. With no arm picked, every pooled earnings
 * figure is the strategy arms' alone; the advised twins, the filtered arm and the exit arm are each shown on a
 * line and cards of their own, never added in (owner's calls, 2026-12-06 and #2110, as #1738 for
 * MEIC). The server applies it once, in the earnings readers (`notEarningsSetApartClause`); a test
 * pins that the two agree.
 */
export function earningsSetApartGroup(arm: string): EarningsSetApartGroup | null {
  if (isAdvisedArm(arm)) return "advised";
  if (isFilteredArm(arm)) return "filtered";
  return isExitArm(arm) ? "exit" : null;
}

/**
 * `earningsSetApartGroup(arm) === null` in SQL: `arm` (an SQL expression, never NULL) is a pooled
 * earnings arm. GLOB, case-sensitive, as `startsWith` is.
 */
export function notEarningsSetApartClause(arm: string): [clause: string, params: string[]] {
  return [
    `${arm} NOT GLOB ? AND ${arm} NOT GLOB ? AND ${arm} NOT GLOB ?`,
    [`${ADVISED_ARM_PREFIX}*`, `${FILTERED_ARM_PREFIX}*`, `${EXIT_ARM_PREFIX}*`],
  ];
}

/** How earnings names a strategy's own book: `strat_test:<strategy>`. */
export const EARNINGS_STRATEGY_PREFIX = "strat_test:";

/**
 * An earnings arm's name as a page shows it: the strategy for a `strat_test:` book; for an advised
 * twin (`advised:<experiment>:<strategy>`) the experiment, with the strategy it twins; for the
 * filtered arm (`filtered:<strategy>`) "filtered", with its strategy; for the exit arm
 * (`exit:<exit>:<strategy>`) its exit, with its strategy. Any other tag reads as itself.
 */
export function earningsArmName(tag: string): { name: string; twinOf: string | null } {
  if (tag.startsWith(EARNINGS_STRATEGY_PREFIX)) return { name: tag.slice(EARNINGS_STRATEGY_PREFIX.length), twinOf: null };
  if (isFilteredArm(tag)) return { name: "filtered", twinOf: tag.slice(FILTERED_ARM_PREFIX.length) || null };
  if (isExitArm(tag)) {
    const parts = tag.split(":");
    return { name: parts.slice(1, -1).join(":") || tag, twinOf: parts.length > 2 ? parts.at(-1)! : null };
  }
  if (isAdvisedArm(tag)) {
    const parts = tag.split(":");
    return { name: parts.slice(1, -1).join(":") || tag, twinOf: parts.length > 2 ? parts.at(-1)! : null };
  }
  return { name: tag, twinOf: null };
}

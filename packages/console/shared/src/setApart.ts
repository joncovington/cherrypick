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

/** The groups an earnings arm is set apart in. */
export type EarningsSetApartGroup = "advised";

/**
 * The group an earnings arm is set apart in, or null for one of the 7 strategy arms
 * (`strat_test:<strategy>`) a pooled figure adds up. With no arm picked, every pooled earnings
 * figure is the strategy arms' alone; the advised twins are shown on their own line and their own
 * cards, never added in (owner's call, 2026-12-06, as #1738 for MEIC). The server applies it once,
 * in the earnings readers (`notAdvisedClause`); a test pins that the two agree.
 */
export function earningsSetApartGroup(arm: string): EarningsSetApartGroup | null {
  return isAdvisedArm(arm) ? "advised" : null;
}

/** How earnings names a strategy's own book: `strat_test:<strategy>`. */
export const EARNINGS_STRATEGY_PREFIX = "strat_test:";

/**
 * An earnings arm's name as a page shows it: the strategy for a `strat_test:` book; for an advised
 * twin (`advised:<experiment>:<strategy>`) the experiment, with the strategy it twins. Any other
 * tag reads as itself.
 */
export function earningsArmName(tag: string): { name: string; twinOf: string | null } {
  if (tag.startsWith(EARNINGS_STRATEGY_PREFIX)) return { name: tag.slice(EARNINGS_STRATEGY_PREFIX.length), twinOf: null };
  if (isAdvisedArm(tag)) {
    const parts = tag.split(":");
    return { name: parts.slice(1, -1).join(":") || tag, twinOf: parts.length > 2 ? parts.at(-1)! : null };
  }
  return { name: tag, twinOf: null };
}

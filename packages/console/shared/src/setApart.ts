/**
 * The prefix of an advisor arm, in every module that runs them: `advised:<experiment>` (MEIC) or
 * `advised:<experiment>:<strategy>` (earnings). An advised arm is a twin of a strategy's own book,
 * opened beside it, so a pooled figure that added it in would count the strategy's trades twice
 * over; each module sets them apart (`meicSetApartGroup`, `earningsSetApartGroup`).
 */
export const ADVISED_ARM_PREFIX = "advised:";

/** The groups an earnings arm is set apart in. */
export type EarningsSetApartGroup = "advised";

/**
 * The group an earnings arm is set apart in, or null for one of the 7 strategy arms
 * (`strat_test:<strategy>`) a pooled figure adds up. With no arm picked, every pooled earnings
 * figure is the strategy arms' alone; the advised twins are shown on their own line and their own
 * cards, never added in (owner's call, 2026-12-06, as #1738 for MEIC). The server's SQL twin is
 * `earningsPooledClause` in the earnings reader; a test pins that the two agree.
 */
export function earningsSetApartGroup(arm: string): EarningsSetApartGroup | null {
  return arm.startsWith(ADVISED_ARM_PREFIX) ? "advised" : null;
}

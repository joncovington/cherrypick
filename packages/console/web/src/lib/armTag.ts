/**
 * Whether a group passes the page's arm picker. Performance, analysis, regime cuts and costs all key
 * a group by its arm alone (core.metrics' and core.analysis' bridges, #1579), so a tag is an arm.
 */

/** True when `tag` is the picked arm, or when no arm is picked. */
export function matchesArm(tag: string, arm: string | null | undefined): boolean {
  return arm === null || arm === undefined || tag === arm;
}

import type { ArmRiskRow, ArmsRiskResult, CompareArm } from "@console/shared";

/**
 * The arms tab's join of `core.analysis`'s risk reading onto `core.compare`'s arms (#994): one arm
 * of one module, its risk row or none. Both readings stay their own, each over its own window; this
 * only finds which risk row describes the same arm.
 *
 * Both key an arm by its name alone (`core.analysis` groups by arm, #1579), so an arm's risk row is
 * the one tagged with it; none, or more than one, leaves the cell empty rather than guessed.
 */
export function riskFor(module: string, arm: CompareArm, risk: ArmsRiskResult | undefined): ArmRiskRow | null {
  if (risk === undefined) return null;
  const mine = risk.rows.filter((r) => r.module === module && r.tag === arm.arm);
  return mine.length === 1 ? (mine[0] as ArmRiskRow) : null;
}

/** A module's risk read that failed, by name, so its section says so instead of showing dashes. */
export function riskFailure(module: string, risk: ArmsRiskResult | undefined): string | null {
  return risk?.failures.find((f) => f.module === module)?.error ?? null;
}

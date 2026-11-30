import type { ArmRiskRow, ArmsRiskResult, CompareArm } from "@console/shared";

/**
 * The arms tab's join of `core.analysis`'s risk reading onto `core.compare`'s arms (#994): one arm
 * of one module, its risk row or none. Both readings stay their own, each over its own window; this
 * only finds which risk row describes the same arm.
 *
 * `core.analysis` groups an advised arm's rows by experiment and tags each group `<arm>@<id>`
 * (`analysis/__main__.py`); `core.compare` keeps one row per arm and names the experiment it pairs
 * with. So an arm matches its own tag, or the one `<arm>@<id>` that names compare's experiment. Where
 * the risk reading splits an arm into more than one group, no one group describes compare's row,
 * and the cell is left empty rather than guessed.
 */
export function riskFor(module: string, arm: CompareArm, risk: ArmsRiskResult | undefined): ArmRiskRow | null {
  if (risk === undefined) return null;
  const mine = risk.rows.filter((r) => r.module === module && (r.tag === arm.arm || r.tag.startsWith(`${arm.arm}@`)));
  if (mine.length !== 1) return null;
  const only = mine[0] as ArmRiskRow;
  if (only.tag === arm.arm) return only;
  return arm.experiment_id !== null && only.tag === `${arm.arm}@${arm.experiment_id}` ? only : null;
}

/** A module's risk read that failed, by name, so its section says so instead of showing dashes. */
export function riskFailure(module: string, risk: ArmsRiskResult | undefined): string | null {
  return risk?.failures.find((f) => f.module === module)?.error ?? null;
}

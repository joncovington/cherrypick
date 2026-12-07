import type { ExcursionsResult, MaeNetResult } from "@console/shared";
import { fmtCount } from "../../lib/format";

/** What an arm's page says on its waiting line for a card that folds whole (`WaitingLine`). */

/** The excursions fold when none of the arm's positions is priced; a failed read keeps its card. */
export function excursionsWaiting(ex: ExcursionsResult, arm: string, unit: string): string | null {
  if (!ex.ok || ex.data === null || ex.data.positions.some((p) => p.tag === arm)) return null;
  const n = Object.values(ex.data.notPricedByTag?.[arm] ?? {}).reduce((s, c) => s + c, 0);
  const what = n > 0 ? `${fmtCount(n)} ${unit}${n === 1 ? "" : "s"}` : `${unit}s`;
  return `excursions: none of its ${what} priced yet`;
}

/** The worst open loss folds when no marked position carries the arm's tag; a failed read keeps its card. */
export function maeNetWaiting(m: MaeNetResult | undefined, arm: string): string | null {
  if (m === undefined || !m.ok || m.pairs.some((p) => p.tag === arm)) return null;
  return `worst open loss: no marked position is tagged ${arm}`;
}

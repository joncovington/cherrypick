import type { FirstUnscored } from "@console/shared";
import { plural } from "../../lib/format";

/**
 * Where a session series stops being whole: the first session holding a trade with no recorded net
 * (`firstUnscored`, from core), from which every running figure is unknown. The cards that draw a
 * running line from the series stop it there (#1848, #1858); the series itself stays whole for every
 * other reader. Compared by date, so a session missing from the series because none of its trades has
 * a net still stops it.
 */
export function beforeUnscored<T>(series: Array<[string, T]>, f: FirstUnscored | undefined): Array<[string, T]> {
  const stop = f?.session ?? null;
  return stop === null ? series : series.filter(([s]) => s < stop);
}

/** "n/r from <session>: net not recorded on <n> trades", or null when the series is whole. */
export function unscoredWords(f: FirstUnscored | undefined): string | null {
  if (f?.session == null) return null;
  return `n/r from ${f.session}: net not recorded on ${plural(f.records, "trade")}`;
}

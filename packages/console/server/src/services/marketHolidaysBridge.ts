import type { MarketHolidaysPayload } from "@console/shared";
import { AsyncMemo } from "./asyncMemo.js";
import { spawnModuleCliAsync, type SpawnedJson } from "./moduleCli.js";

/**
 * The NYSE holidays and early closes, bridged from core's calendar rather than computed here: a second
 * calendar in TypeScript would be free to disagree with the one the suite trades off. Used by the charts
 * to keep a live bar on a market holiday from making a cash symbol's session, and by the desk to judge a loop only
 * while the market is open (`loopLiveness.ts`).
 *
 * It asks for the ET year before, of and after today: the sessions panel reaches twenty sessions back,
 * so January needs December's holidays. Holidays only move with the year, so the answer is memoised
 * for a day, keyed on the years asked.
 */

const UNAVAILABLE = "market holidays unavailable: cherrypick.core must be installed (scripts/dev-install)";
const TTL_MS = 86_400_000;

type Days = Pick<MarketHolidaysPayload, "holidays" | "earlyCloses">;
type Caller = (years: readonly number[]) => SpawnedJson | Promise<SpawnedJson>;

function spawnCli(years: readonly number[]): Promise<SpawnedJson> {
  return spawnModuleCliAsync(["-m", "cherrypick.core.calendar", "holidays", "--year", ...years.map(String)], UNAVAILABLE);
}

let caller: Caller = spawnCli;
const memo = new AsyncMemo<Days>();

/** Swap the subprocess out in tests. Pass nothing to restore the real one. */
export function setMarketHolidaysCaller(fn?: Caller): void {
  caller = fn ?? spawnCli;
  memo.clear();
}

/** The ET year of `nowMs`, with the one before and after. */
export function holidayYears(nowMs: number): number[] {
  const year = Number(new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", year: "numeric" }).format(nowMs));
  return [year - 1, year, year + 1];
}

/** Every ISO date in a `{year: [dates]}` answer, in order. */
function flatten(byYear: object): string[] {
  return Object.values(byYear as Record<string, unknown>)
    .flatMap((list) => (Array.isArray(list) ? list : []))
    .filter((d): d is string => typeof d === "string" && /^\d{4}-\d{2}-\d{2}$/.test(d))
    .sort();
}

/** The calendar's answer, flattened; throws on a failed or empty answer so the memo never keeps it. */
async function load(years: readonly number[]): Promise<Days> {
  const spawned = await caller(years);
  const byYear = spawned.json?.["holidays"];
  if (!spawned.ok || byYear === null || typeof byYear !== "object") {
    throw new Error(spawned.error ?? "calendar answered without holidays");
  }
  const early = spawned.json?.["early_closes"];
  return { holidays: flatten(byYear), earlyCloses: early !== null && typeof early === "object" ? flatten(early) : [] };
}

/**
 * The holidays for the years around `nowMs`. A failure is reported as unavailable, never as an empty
 * calendar, and is not memoised: the next request asks again.
 */
export async function readMarketHolidays(nowMs: number = Date.now()): Promise<MarketHolidaysPayload> {
  const years = holidayYears(nowMs);
  try {
    const days = await memo.get(years.join(","), TTL_MS, nowMs, () => load(years));
    return { available: true, years, ...days };
  } catch (e) {
    return { available: false, years, holidays: [], earlyCloses: [], error: e instanceof Error ? e.message : String(e) };
  }
}

import type { DeskLiveness, MarketHolidaysPayload } from "@console/shared";

/**
 * Whether a paper loop has gone quiet, by the watchdog's own rule (`orchestrator/watchdog.py`,
 * `<module>.fresh`): judged only inside the regular session, against the module's `freshness_minutes`.
 * Off-hours, on a weekend, on a holiday and past an early close a stopped loop is expected, so its age
 * is still reported and nothing is judged.
 */

/** The watchdog's default for a module that declares no `freshness_minutes`. */
export const DEFAULT_FRESHNESS_MINUTES = 20;

const OPEN_S = (9 * 60 + 30) * 60;
const CLOSE_S = 16 * 3600;
const EARLY_CLOSE_S = 13 * 3600;

const ET_PARTS = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/New_York",
  hourCycle: "h23",
  weekday: "short",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

/**
 * Seconds since today's 09:30 ET open while the regular session is on, else null. The days come from
 * core's calendar. When it cannot be read, weekends are still known and a weekday counts as a full
 * session: a loop that really stopped must not hide behind a failed read.
 */
export function secondsIntoSession(nowMs: number, calendar: Pick<MarketHolidaysPayload, "holidays" | "earlyCloses">): number | null {
  const p = Object.fromEntries(ET_PARTS.formatToParts(nowMs).map((x) => [x.type, x.value]));
  const day = `${p["year"]!}-${p["month"]!}-${p["day"]!}`;
  if (p["weekday"] === "Sat" || p["weekday"] === "Sun" || calendar.holidays.includes(day)) return null;
  const at = Number(p["hour"]) * 3600 + Number(p["minute"]) * 60 + Number(p["second"]);
  const close = calendar.earlyCloses.includes(day) ? EARLY_CLOSE_S : CLOSE_S;
  return at >= OPEN_S && at <= close ? at - OPEN_S : null;
}

/**
 * One producer's reading. A null `cadenceSeconds` (no declared cadence) is never judged. Inside the
 * session the age counts from the open at the earliest, so the last tick of the session before is not
 * late at 09:30.
 */
export function judgeLiveness(
  row: Pick<DeskLiveness, "id" | "label" | "kind" | "ageSeconds" | "cadenceSeconds">,
  freshnessMinutes: number | null,
  sessionSeconds: number | null,
): DeskLiveness {
  const limitSeconds = row.cadenceSeconds === null ? null : (freshnessMinutes ?? DEFAULT_FRESHNESS_MINUTES) * 60;
  let overBy: number | null = null;
  if (row.ageSeconds !== null && limitSeconds !== null && sessionSeconds !== null) {
    const quiet = Math.min(row.ageSeconds, sessionSeconds);
    if (quiet > limitSeconds) overBy = quiet - limitSeconds;
  }
  return { ...row, limitSeconds, overBy };
}

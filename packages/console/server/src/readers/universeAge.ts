import path from "node:path";
import type { UniverseAgePayload } from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { readJson } from "./db.js";

/**
 * The stock universe (`scripts/build_stock_universe.py`): is its nightly build current, and did the
 * watchlist sync land? The status bar shows a chip only when one of them is not.
 *
 * "A night was missed" is judged against the liquidity verdict's day (`liquidity/verdicts.json`,
 * `updated_on`). The verdict runs at 18:57 ET, after the build (18:00) and the sync (18:30), and only on
 * trading days, so an older build or sync missed a night the suite otherwise ran, with no trading
 * calendar here. Four days is the backstop for when the verdict has stopped too. A switch that is off
 * (`market_report.universe`, `universe_watchlist`) is never judged.
 */

const MAX_AGE_MS = 4 * 24 * 3600 * 1000;

interface SyncRecord {
  at: string;
  action: string;
  applied: boolean;
  verified: boolean | null;
  reason: string | null;
}

export interface UniverseAgeInput {
  universeOn: boolean;
  watchlistOn: boolean;
  builtAt: string | null;
  sync: SyncRecord | null;
  verdictDay: string | null;
  now: Date;
}

function nyDay(iso: string): string {
  return new Date(iso).toLocaleDateString("en-CA", { timeZone: "America/New_York" });
}

function missed(iso: string, verdictDay: string | null, now: Date): boolean {
  if (verdictDay !== null && nyDay(iso) < verdictDay) return true;
  return now.getTime() - new Date(iso).getTime() > MAX_AGE_MS;
}

export function judgeUniverseAge(input: UniverseAgeInput): UniverseAgePayload {
  const { builtAt, sync, verdictDay, now } = input;
  const problems: string[] = [];
  if (input.universeOn) {
    if (builtAt === null) problems.push("universe never built");
    else if (missed(builtAt, verdictDay, now)) problems.push(`universe not rebuilt since ${nyDay(builtAt)}`);
  }
  if (input.watchlistOn) {
    if (sync === null) problems.push("watchlist sync has no record yet");
    else if (sync.action === "refuse") problems.push(`watchlist not synced: ${sync.reason ?? "refused"}`);
    else if (sync.verified === false) problems.push("watchlist did not read back as sent");
    else if (missed(sync.at, verdictDay, now)) problems.push(`watchlist not synced since ${nyDay(sync.at)}`);
  }
  return {
    problems,
    builtDay: builtAt === null ? null : nyDay(builtAt),
    syncDay: sync === null ? null : nyDay(sync.at),
  };
}

function str(v: unknown): string | null {
  return typeof v === "string" && v !== "" ? v : null;
}

function asSync(raw: Record<string, unknown> | null): SyncRecord | null {
  const at = str(raw?.["at"]);
  const action = str(raw?.["action"]);
  if (raw === null || at === null || action === null) return null;
  const verified = raw["verified"];
  return {
    at,
    action,
    applied: raw["applied"] === true,
    verified: typeof verified === "boolean" ? verified : null,
    reason: str(raw["reason"]),
  };
}

export function readUniverseAge(config: ConsoleConfig, now: Date = new Date()): UniverseAgePayload {
  const mr = readJson(config.paths.orchestratorConfig)?.["market_report"];
  const switches = mr !== null && typeof mr === "object" ? (mr as Record<string, unknown>) : {};
  const root = config.paths.marketReportDir ?? path.join(path.dirname(config.paths.technicalsDir), "market-report");
  const universe = readJson(path.join(root, "universe", "universe.json"));
  const verdicts = readJson(path.join(root, "liquidity", "verdicts.json"));
  return judgeUniverseAge({
    universeOn: switches["universe"] === true,
    watchlistOn: switches["universe"] === true && switches["universe_watchlist"] === true,
    builtAt: str(universe?.["built_at"]),
    sync: asSync(readJson(path.join(root, "universe", "watchlist-sync.json"))),
    verdictDay: str(verdicts?.["updated_on"]),
    now,
  });
}

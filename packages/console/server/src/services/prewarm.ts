import type { FastifyInstance } from "fastify";
import { loadsSettled } from "./asyncMemo.js";

/**
 * Keeps the module-CLI bridges' answers warm, so no page waits on a cold python read.
 *
 * The bridges serve a stale answer while they refresh (`AsyncMemo`), for up to an hour past their
 * TTL. That covers a page someone is using; it does not cover the first visit after a restart, or
 * one after an idle hour, which waited out the whole read (System › data 27 s, calendars' policy
 * table 13-18 s, 2026-11-02). So the console asks for those pages' default reads itself: once
 * shortly after it starts listening, then every `INTERVAL_MS`, which is inside the stale window, so
 * a visit is always answered from memory.
 *
 * Through `app.inject`, the same route and arguments the page uses, so the warmed key is the one the
 * page reads. One at a time, so a pass runs no more python at once than one page read does; a pass costs
 * what opening those pages would, and a fresh key is answered from memory without spawning.
 */

/** The default reads of the pages whose data comes from a module CLI. */
export const PREWARM_URLS = [
  "/api/system/quote-history",
  "/api/system/impliedvar",
  "/api/calendars",
  "/api/calendars/policies",
  "/api/earnings/verdict?",
  "/api/earnings/screen?mode=paper",
  "/api/earnings",
  "/api/desk",
  "/api/bwb/vol",
  "/api/compare?scope=era",
  // The arms tab's risk columns (#994): every module's core.analysis read, paper.
  "/api/analysis?mode=paper",
  "/api/compare/scorecard",
  // The arm, performance and calendar tabs' default reads, paper: 2-7 s each when cold.
  "/api/performance/meic?era=current&mode=paper",
  "/api/performance/meic?era=ALL&mode=paper",
  "/api/performance/ladder?era=current&mode=paper",
  "/api/performance/ladder?era=ALL&mode=paper",
  "/api/performance/earnings?era=current&mode=paper",
  "/api/performance/automations?era=current&mode=paper",
  "/api/performance/automations/standings?mode=paper",
  "/api/performance/weeklyput?era=current&mode=paper",
  "/api/performance/pmcc?era=current&mode=paper",
  // The swings cards' own read, which prices every closed position's marks.
  "/api/performance/meic/excursions?era=current&mode=paper",
  "/api/performance/ladder/excursions?era=current&mode=paper",
  "/api/performance/earnings/excursions?era=current&mode=paper",
  "/api/performance/weeklyput/excursions?era=current&mode=paper",
  "/api/performance/pmcc/excursions?era=current&mode=paper",
  "/api/calendar?mode=paper",
  // Every modification under test, on each module's changes tab, arm pages and MEIC's performance tab.
  "/api/changes/meic",
  "/api/changes/earnings",
  "/api/changes/ladder",
  "/api/changes/weeklyput",
  "/api/changes/automations",
  // Not a bridge: its first read after a restart counts every pmcc mark (see readers/pmcc.ts).
  "/api/pmcc",
  // The Backtest page's boards. The gated ones answer 404 while the results gate is closed.
  "/api/backtest/studies",
  "/api/backtest/library",
  "/api/backtest/library/uncovered",
  "/api/backtest/overview",
  "/api/backtest/fullset",
  "/api/compare/studies",
] as const;

/** Reads behind the licence gate: closed, they answer 404 by design, which is no failure to log. */
const GATED: ReadonlySet<string> = new Set(["/api/backtest/overview", "/api/backtest/fullset", "/api/compare/studies"]);

const FIRST_PASS_DELAY_MS = 10_000;
export const INTERVAL_MS = 30 * 60_000;

export async function prewarmOnce(app: FastifyInstance, urls: readonly string[] = PREWARM_URLS): Promise<number> {
  let failed = 0;
  for (const url of urls) {
    try {
      const res = await app.inject({ method: "GET", url, headers: { host: "127.0.0.1" } });
      if (res.statusCode >= 400 && !(res.statusCode === 404 && GATED.has(url))) failed += 1;
    } catch {
      failed += 1;
    }
    // A stale key answers at once and refreshes in the background: wait for that refresh, so the
    // pass still runs one python process at a time.
    await loadsSettled();
  }
  return failed;
}

export function startPrewarm(app: FastifyInstance, log: (msg: string) => void): void {
  let running = false;
  const pass = (): void => {
    if (running) return;
    running = true;
    void prewarmOnce(app)
      .then((failed) => {
        if (failed > 0) log(`prewarm: ${String(failed)} of ${String(PREWARM_URLS.length)} reads answered with an error`);
      })
      .finally(() => {
        running = false;
      });
  };
  setTimeout(pass, FIRST_PASS_DELAY_MS).unref();
  setInterval(pass, INTERVAL_MS).unref();
}

import type { FastifyInstance } from "fastify";
import type { ConsoleConfig } from "../config.js";
import { readFliesLive } from "../readers/fliesLive.js";
import { meicLiveAccounts, readMeicLive } from "../readers/meicLive.js";
import { readMeicLiveGap } from "../readers/meicLiveGap.js";
import type { LiveDryRun } from "@console/shared";
import { dryRunOfLadder, dryRunOfMeic, readLiveToday } from "../readers/liveToday.js";
import fs from "node:fs";
import { readEarningsDryRun } from "../services/earningsLiveBridge.js";
import { readLadderLiveStatus } from "../services/ladderLiveBridge.js";
import { readLadderLiveMarks } from "../services/ladderBridge.js";
import { ladderDbPath } from "../readers/ladder.js";
import { ladderLiveDbPath } from "../readers/ladderLive.js";
import type { LadderLiveSummary } from "@console/shared";
import { readExecution } from "../services/executionBridge.js";
import { readMeicReadiness } from "../services/meicStatusBridge.js";

/**
 * The Live page's endpoint (2026-09-17). Read-only: the flies live pilot's day, composed in
 * `readers/fliesLive.ts`. `?session=YYYY-MM-DD` reads a past session's rows (the ledger keeps
 * them); default is today's ET session. There is no write here and nothing that touches an order.
 */
export function registerLiveRoutes(app: FastifyInstance, config: ConsoleConfig): void {
  app.get<{ Querystring: { session?: string } }>("/api/live/flies", async (req, reply) => {
    const session = req.query.session;
    if (session !== undefined && !/^\d{4}-\d{2}-\d{2}$/.test(session)) {
      reply.code(400);
      return { ok: false, error: "session must be YYYY-MM-DD" };
    }
    return readFliesLive(config, session ?? null);
  });
  // MEIC's live loop (the Live page's meic tab): arming, halt, orphans, held submissions, open ICs
  // and resolved history, from files only (`readers/meicLive.ts`), plus the module's own arm verdict
  // (`services/meicStatusBridge.ts`). Nothing here touches an order.
  // `?login=<name>` reads the live account on another broker login (MEIC's `live_accounts`); only a
  // login MEIC lists is read, so the query names a file set this reader already knows, never a path.
  app.get("/api/live/meic", async (req) => {
    const asked = (req.query as Record<string, unknown>)["login"];
    const login = typeof asked === "string" && meicLiveAccounts(config).includes(asked) ? asked : null;
    return { ...readMeicLive(config, new Date(), login), readiness: await readMeicReadiness(Date.now(), login) };
  });
  // MEIC live against its paper twin (`live-shadow`), paired per session (`readers/meicLiveGap.ts`).
  app.get("/api/live/meic/gap", async () => readMeicLiveGap(config));
  // Every live loop's day on one payload (the Live page's today tab), composed from the per-loop
  // readers above plus bwb's (`readers/liveToday.ts`). Nothing here touches an order.
  // Each loop's dry-run posture is its own `--status` answer (MEIC's, per login, and the ladder's), read here
  // through the bridges' memos so the page's poll does not spawn a process each time.
  app.get("/api/live/today", async () => {
    const meics: Array<[string, string | null]> = [
      ["meic", null],
      ...meicLiveAccounts(config).map((l): [string, string | null] => [`meic.${l}`, l]),
    ];
    const dryRuns: Record<string, LiveDryRun> = {};
    // The ladder's held lots at the paper loop's recorded bids (`summary --live`, memoised), asked only
    // where a live ledger exists, so a machine that never ran the live loop spawns nothing.
    let ladderMarks: LadderLiveSummary | undefined;
    await Promise.all([
      fs.existsSync(ladderLiveDbPath(config))
        ? readLadderLiveMarks(ladderDbPath(config), ladderLiveDbPath(config)).then(
            (m) => {
              ladderMarks = m;
            },
            () => undefined,
          )
        : Promise.resolve(),
      // A posture that cannot be read is `unknown` for that loop; it never fails the page's arm state.
      ...meics.map(async ([id, login]) => {
        dryRuns[id] = await readMeicReadiness(Date.now(), login).then(dryRunOfMeic, () => "unknown" as const);
      }),
      readEarningsDryRun().then(
        (d) => {
          dryRuns["earnings"] = d;
        },
        () => {
          dryRuns["earnings"] = "unknown";
        },
      ),
      readLadderLiveStatus().then(
        (s) => {
          dryRuns["ladder"] = dryRunOfLadder(s);
        },
        () => {
          dryRuns["ladder"] = "unknown";
        },
      ),
    ]);
    return readLiveToday(config, new Date(), dryRuns, ladderMarks);
  });
  // B10: each live arm's execution record by week (orchestrator `execution --json`). Read-only.
  app.get("/api/live/execution", async () => readExecution());
}

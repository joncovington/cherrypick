import type { FastifyInstance, FastifyReply } from "fastify";
import {
  isBacktestArm,
  isBacktestCapital,
  isBacktestPosition,
  isBacktestRiskPct,
  isBacktestRiskUnit,
  isBacktestRunId,
  isBacktestSession,
  isIsoDate,
  isStudyCompareFill,
  isStudySlug,
  STUDY_COMPARE_MAX,
  STUDY_SUMMARY_RUNS,
  type BacktestOverview,
  type FullSetProgress,
  type BacktestRunReport,
  type BacktestTradeLog,
  type BacktestTradePath,
  type BridgedResult,
  type ResearchQueue,
  type StudiesBoard,
  type StudyCompare,
  type StudyDigest,
  type StudyReport,
  type StudyRunSummaries,
  type StudyTradeReportPayload,
} from "@console/shared";
import { readStudyDigest, readStudyReport } from "../services/studyReportBridge.js";
import { readStudyCompare } from "../services/studyCompareBridge.js";
import { readStudyTradeReport } from "../services/studyTradeReportBridge.js";
import { backtestResultsOn, getFeatures } from "../services/featuresBridge.js";
import {
  readBacktestOverview,
  readBacktestPath,
  readBacktestRun,
  readBacktestTrades,
  readFullSetProgress,
  readRunSummaries,
} from "../services/backtestBridge.js";
import { readResearchQueue } from "../services/researchQueueBridge.js";
import { readStudies } from "../services/studiesBridge.js";
import type { ConsoleConfig } from "../config.js";
import { readSlices } from "../readers/slices.js";
import { readQueueLog } from "../readers/logs.js";

/**
 * `GET /api/backtest/overview`, `GET /api/backtest/runs/:id`, `GET /api/backtest/runs/:id/trades`,
 * `GET /api/backtest/runs/:id/path`, `GET /api/backtest/summaries`, `GET /api/backtest/queue`,
 * `GET /api/backtest/studies`, `GET /api/backtest/studies/digest` and
 * `GET /api/backtest/studies/:study/report`, `GET /api/backtest/studies/:study/trade-report` — the
 * Backtest page; `GET /api/compare/studies` — Compare ›
 * studies, which fails closed like every route here.
 *
 * **The page is open; what shows the vendor's data refuses on its own, fail closed.** The queue's rows,
 * the studies board, its weekly digest and a study's report answer every reader: while the results
 * gate is closed the orchestrator itself withholds a licensed result's figures from the board and
 * refuses a licensed study's report. Every other route serves results derived from licensed vendor history:
 * unless the orchestrator's features answer was read and says `backtest_results: true`
 * (`featuresBridge.backtestResultsOn`; true until the licence's purge date), the answer is the same 404
 * an unknown API path gets, before any subprocess runs. The browser hiding a tab is never what keeps
 * the data in.
 *
 * A run id is checked against the runner's own shape before it is spawned; anything else is a 400
 * and runs nothing. The queue is read-only: rows are added on the command line (`run.py queue-add`).
 */

function refuse(reply: FastifyReply): FastifyReply {
  // The body the production not-found handler sends for an unknown `/api/` path, so a closed gate
  // reads as no route at all.
  return reply.code(404).send({ error: "not found" });
}

export function registerBacktestRoutes(app: FastifyInstance, config?: ConsoleConfig): void {
  app.get("/api/backtest/overview", async (_req, reply): Promise<BridgedResult<BacktestOverview> | FastifyReply> => {
    if (!backtestResultsOn(await getFeatures())) return refuse(reply);
    return readBacktestOverview();
  });

  // The full set's fetch progress: counts of the licensed stores, so behind the same gate as the Data tab.
  app.get("/api/backtest/fullset", async (_req, reply): Promise<BridgedResult<FullSetProgress> | FastifyReply> => {
    if (!backtestResultsOn(await getFeatures())) return refuse(reply);
    return readFullSetProgress();
  });

  app.get<{ Params: { id: string }; Querystring: { capital?: string; risk?: string; unit?: string; dd?: string } }>(
    "/api/backtest/runs/:id",
    async (req, reply): Promise<BridgedResult<BacktestRunReport> | FastifyReply> => {
      if (!backtestResultsOn(await getFeatures())) return refuse(reply);
      if (!isBacktestRunId(req.params.id)) return reply.code(400).send({ error: "not a run id" });
      // The cards' account: whole dollars or nothing (the run's own peak risk). Anything else is a
      // 400 and runs nothing.
      const capital = req.query.capital;
      if (capital !== undefined && !isBacktestCapital(capital)) {
        return reply.code(400).send({ error: "capital must be whole dollars" });
      }
      // The compounded lens's risk per session, in percent, or nothing (the package's default).
      const risk = req.query.risk;
      if (risk !== undefined && !isBacktestRiskPct(risk)) {
        return reply.code(400).send({ error: "risk must be a percent above 0 and at most 100" });
      }
      // The lens's risk unit: one of the package's declared names, or nothing (max loss).
      const unit = req.query.unit;
      if (unit !== undefined && !isBacktestRiskUnit(unit)) {
        return reply.code(400).send({ error: "unit must be max_loss or stop" });
      }
      // The sizing check's drawdown cap, in percent: the same shape as the risk percent.
      const dd = req.query.dd;
      if (dd !== undefined && !isBacktestRiskPct(dd)) {
        return reply.code(400).send({ error: "dd must be a percent above 0 and at most 100" });
      }
      return readBacktestRun(
        req.params.id,
        capital === undefined ? undefined : Number(capital),
        risk === undefined ? undefined : Number(risk),
        unit,
        dd === undefined ? undefined : Number(dd),
      );
    },
  );

  // One arm's trade log, asked for when it is opened. Both the id and the arm are checked for shape
  // before anything is spawned; the module refuses an arm the run does not have.
  app.get<{ Params: { id: string }; Querystring: { arm?: string } }>(
    "/api/backtest/runs/:id/trades",
    async (req, reply): Promise<BridgedResult<BacktestTradeLog> | FastifyReply> => {
      if (!backtestResultsOn(await getFeatures())) return refuse(reply);
      if (!isBacktestRunId(req.params.id)) return reply.code(400).send({ error: "not a run id" });
      const arm = req.query.arm;
      if (arm === undefined || !isBacktestArm(arm)) return reply.code(400).send({ error: "not an arm name" });
      return readBacktestTrades(req.params.id, arm);
    },
  );

  // One trade's path through its session (MEIC's condors), asked for when a trade is opened. Every
  // argument is checked for shape before anything is spawned; the module refuses one it cannot find.
  app.get<{ Params: { id: string }; Querystring: { arm?: string; session?: string; position?: string } }>(
    "/api/backtest/runs/:id/path",
    async (req, reply): Promise<BridgedResult<BacktestTradePath> | FastifyReply> => {
      if (!backtestResultsOn(await getFeatures())) return refuse(reply);
      if (!isBacktestRunId(req.params.id)) return reply.code(400).send({ error: "not a run id" });
      const { arm, session, position } = req.query;
      if (arm === undefined || !isBacktestArm(arm)) return reply.code(400).send({ error: "not an arm name" });
      if (session === undefined || !isBacktestSession(session)) return reply.code(400).send({ error: "not a session date" });
      if (position === undefined || !isBacktestPosition(position)) return reply.code(400).send({ error: "not a position id" });
      return readBacktestPath(req.params.id, arm, session, position);
    },
  );

  // Runs in brief for the studies tiles (`?ids=A,B`): every id is checked for shape, and their count
  // capped, before anything is spawned.
  app.get<{ Querystring: { ids?: string } }>(
    "/api/backtest/summaries",
    async (req, reply): Promise<BridgedResult<StudyRunSummaries> | FastifyReply> => {
      if (!backtestResultsOn(await getFeatures())) return refuse(reply);
      const ids = (req.query.ids ?? "").split(",").filter((x) => x !== "");
      if (ids.length > STUDY_SUMMARY_RUNS) return reply.code(400).send({ error: `at most ${String(STUDY_SUMMARY_RUNS)} run ids` });
      if (!ids.every(isBacktestRunId)) return reply.code(400).send({ error: "not a run id" });
      return readRunSummaries(ids);
    },
  );

  // The research queue's rows (orchestrator `queue-list`). Open: a row is a task's name, step, status
  // and times, not its figures. A task's log may print figures, so `/queue/:id/log` stays gated.
  app.get("/api/backtest/queue", async (): Promise<BridgedResult<ResearchQueue>> => readResearchQueue());

  // The studies board (orchestrator `hypotheses-board`). Open: the register's rows and verdict words
  // are already public, and while the results gate is closed the board itself takes a licensed
  // result's figures out (`hypotheses.withhold_licensed`). A study's report stays gated.
  app.get("/api/backtest/studies", async (): Promise<BridgedResult<StudiesBoard>> => readStudies(backtestResultsOn(await getFeatures())));

  // The studies active since a date, with their verdict counts (orchestrator `study-report --since`):
  // the studies tab's This week. Open, as the board is: register words and verdict counts, no figures.
  // The date is checked before anything spawns.
  app.get<{ Querystring: { since?: string } }>(
    "/api/backtest/studies/digest",
    async (req, reply): Promise<BridgedResult<StudyDigest> | FastifyReply> => {
      const since = req.query.since ?? "";
      if (!isIsoDate(since)) return reply.code(400).send({ error: "since must be a date, YYYY-MM-DD" });
      return readStudyDigest(since);
    },
  );

  // One study read as a report (orchestrator `study-report --study`): its arms, measures, gates,
  // reading and advice. Open: the orchestrator itself refuses a study with a licensed result file while
  // the results gate is closed ("withheld: ..."), and reads one wholly on our own data as always. The
  // slug is checked before anything spawns.
  app.get<{ Params: { study: string } }>(
    "/api/backtest/studies/:study/report",
    async (req, reply): Promise<BridgedResult<StudyReport> | FastifyReply> => {
      if (!isStudySlug(req.params.study)) return reply.code(400).send({ error: "not a study name" });
      return readStudyReport(req.params.study);
    },
  );

  // One study's trade-analysis report (orchestrator `study-trade-report`): one arm on one judged window,
  // built on demand from licensed rows, so the 404 comes before any spawn while the gate is closed; then
  // the slug, arm and window are checked.
  app.get<{ Params: { study: string }; Querystring: { arm?: string; window?: string } }>(
    "/api/backtest/studies/:study/trade-report",
    async (req, reply): Promise<BridgedResult<StudyTradeReportPayload> | FastifyReply> => {
      if (!backtestResultsOn(await getFeatures())) return refuse(reply);
      if (!isStudySlug(req.params.study)) return reply.code(400).send({ error: "not a study name" });
      const arm = req.query.arm ?? null;
      const window = req.query.window ?? null;
      const word = /^[A-Za-z0-9_.:+-]{1,64}$/;
      if ((arm !== null && !word.test(arm)) || (window !== null && !word.test(window))) {
        return reply.code(400).send({ error: "not an arm or window name" });
      }
      return readStudyTradeReport({ study: req.params.study, arm, window });
    },
  );

  // Compare › studies (orchestrator `study-compare`): picked studies side by side, window by window, or
  // with none picked every study and whether it can be compared. Every figure is from licensed results:
  // the 404 comes before any spawn while the gate is closed, then each slug, the count and the fill.
  app.get<{ Querystring: { s?: string; fill?: string } }>(
    "/api/compare/studies",
    async (req, reply): Promise<BridgedResult<StudyCompare> | FastifyReply> => {
      if (!backtestResultsOn(await getFeatures())) return refuse(reply);
      const studies = (req.query.s ?? "").split(",").filter((x) => x !== "");
      const fill = req.query.fill ?? "model";
      if (!studies.every(isStudySlug)) return reply.code(400).send({ error: "not a study name" });
      if (studies.length > STUDY_COMPARE_MAX) return reply.code(400).send({ error: `at most ${STUDY_COMPARE_MAX} studies` });
      if (new Set(studies).size !== studies.length) return reply.code(400).send({ error: "a study picked twice" });
      if (!isStudyCompareFill(fill)) return reply.code(400).send({ error: "fill is model or mid" });
      return readStudyCompare({ studies, fill });
    },
  );

  // One task's log tail, for its expanded row. The id is a positive integer and the path is built
  // from it alone, so nothing outside `logs/research-queue/` can be named.
  app.get<{ Params: { id: string } }>("/api/backtest/queue/:id/log", async (req, reply) => {
    if (!backtestResultsOn(await getFeatures()) || config === undefined) return refuse(reply);
    if (!/^[1-9]\d{0,8}$/.test(req.params.id)) return reply.code(400).send({ error: "task id must be a positive integer" });
    const result: BridgedResult<{ lines: string[] }> = {
      ok: true,
      data: { lines: readQueueLog(config, Number(req.params.id)) },
      error: null,
    };
    return result;
  });

  // B5's slice reports (`technicals slices` files). Behind the same gate: one may be built from a
  // licensed replay.
  app.get("/api/backtest/slices", async (_req, reply) => {
    if (!backtestResultsOn(await getFeatures()) || config === undefined) return refuse(reply);
    return readSlices(config);
  });
}

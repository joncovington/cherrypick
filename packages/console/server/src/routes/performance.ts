import type { FastifyInstance } from "fastify";
import type { ConsoleConfig } from "../config.js";
import {
  MODULE_SCHEMA,
  readArmStandings,
  readModuleExcursions,
  readModulePerformance,
  type PerformanceModuleId,
} from "../readers/performance.js";
import { readArmsRisk, readModuleAnalysis } from "../readers/analysis.js";
import { readPnlCalendar, readPnlExcursion, readPnlTrace, readPnlTrades } from "../readers/pnlCalendar.js";
import { readArmAttribution, readTradeAttribution } from "../readers/attribution.js";
import { readPortfolio, readPortfolioSources, windowQuery } from "../readers/portfolio.js";

function isPerformanceModule(v: string): v is PerformanceModuleId {
  return Object.prototype.hasOwnProperty.call(MODULE_SCHEMA, v);
}

type ModuleQuery = { Params: { module: string }; Querystring: { era?: string; mode?: string } };

export function registerPerformanceRoutes(app: FastifyInstance, config: ConsoleConfig): void {
  app.get<ModuleQuery>("/api/performance/:module", async (req, reply) => {
    const { module } = req.params;
    if (!isPerformanceModule(module)) {
      reply.code(404);
      return { ok: false, error: `unknown module ${JSON.stringify(module)}` };
    }
    const era = req.query.era === "ALL" ? "ALL" : "current";
    const mode = req.query.mode === "live" ? "live" : "paper";
    return readModulePerformance(config, module, era, mode);
  });

  // The swings cards' read, one row per closed position: apart, so a page that draws none never carries it.
  app.get<{ Params: { module: string }; Querystring: { era?: string; mode?: string; arm?: string } }>(
    "/api/performance/:module/excursions",
    async (req, reply) => {
      const { module } = req.params;
      if (!isPerformanceModule(module)) {
        reply.code(404);
        return { ok: false, error: `unknown module ${JSON.stringify(module)}` };
      }
      const era = req.query.era === "ALL" ? "ALL" : "current";
      const mode = req.query.mode === "live" ? "live" : "paper";
      return readModuleExcursions(config, module, era, mode, req.query.arm || null);
    },
  );

  // Each arm's standing alone, for the pages that only label arms.
  app.get<{ Params: { module: string }; Querystring: { mode?: string } }>("/api/performance/:module/standings", async (req, reply) => {
    const { module } = req.params;
    if (!isPerformanceModule(module)) {
      reply.code(404);
      return { ok: false, error: `unknown module ${JSON.stringify(module)}` };
    }
    return readArmStandings(config, module, req.query.mode === "live" ? "live" : "paper");
  });

  // Every arm's net per session, for the Compare page's calendar tab (core.metrics' session nets).
  app.get<{ Querystring: { mode?: string } }>("/api/calendar", async (req) => {
    const mode = req.query.mode === "live" ? "live" : "paper";
    return readPnlCalendar(config, mode);
  });

  // One arm's trades on one session: the calendar's day drill.
  app.get<{ Querystring: { module?: string; session?: string; tag?: string; mode?: string } }>(
    "/api/calendar/trades",
    async (req, reply) => {
      const { module, session, tag } = req.query;
      if (module === undefined || !isPerformanceModule(module)) {
        reply.code(404);
        return { ok: false, error: `unknown module ${JSON.stringify(module)}` };
      }
      if (session === undefined || !/^\d{4}-\d{2}-\d{2}$/.test(session) || !tag) {
        reply.code(400);
        return { ok: false, error: "session (YYYY-MM-DD) and tag are required" };
      }
      const mode = req.query.mode === "live" ? "live" : "paper";
      return readPnlTrades(config, module, session, tag, mode);
    },
  );

  // One closed position's excursion: a trade row in the calendar's drill.
  app.get<{ Querystring: { module?: string; position?: string; mode?: string } }>("/api/calendar/excursion", async (req, reply) => {
    const { module, position } = req.query;
    if (module === undefined || !isPerformanceModule(module)) {
      reply.code(404);
      return { ok: false, error: `unknown module ${JSON.stringify(module)}` };
    }
    if (!position) {
      reply.code(400);
      return { ok: false, error: "position is required" };
    }
    const mode = req.query.mode === "live" ? "live" : "paper";
    return readPnlExcursion(config, module, position, mode);
  });

  // One arm's Greek P&L attribution over the header's era and symbol: MEIC's arm page.
  app.get<{ Querystring: { module?: string; arm?: string; era?: string; symbol?: string; mode?: string } }>(
    "/api/attribution",
    async (req, reply) => {
      const { module, arm } = req.query;
      if (module === undefined || !isPerformanceModule(module)) {
        reply.code(404);
        return { ok: false, error: `unknown module ${JSON.stringify(module)}` };
      }
      if (!arm) {
        reply.code(400);
        return { ok: false, error: "arm is required" };
      }
      const mode = req.query.mode === "live" ? "live" : "paper";
      return readArmAttribution(
        config,
        module,
        arm,
        req.query.era ? req.query.era : null,
        mode,
        req.query.symbol ? req.query.symbol : null,
      );
    },
  );

  // One closed position's attribution with its steps: a trade card, opened on a click.
  app.get<{ Querystring: { module?: string; position?: string; mode?: string } }>("/api/attribution/trade", async (req, reply) => {
    const { module, position } = req.query;
    if (module === undefined || !isPerformanceModule(module)) {
      reply.code(404);
      return { ok: false, error: `unknown module ${JSON.stringify(module)}` };
    }
    if (!position) {
      reply.code(400);
      return { ok: false, error: "position is required" };
    }
    const mode = req.query.mode === "live" ? "live" : "paper";
    return readTradeAttribution(config, module, position, mode);
  });

  // One closed position's entry and management trace: beside its excursion in the calendar drill.
  app.get<{ Querystring: { module?: string; position?: string; mode?: string } }>("/api/calendar/trace", async (req, reply) => {
    const { module, position } = req.query;
    if (module === undefined || !isPerformanceModule(module)) {
      reply.code(404);
      return { ok: false, error: `unknown module ${JSON.stringify(module)}` };
    }
    if (!position) {
      reply.code(400);
      return { ok: false, error: "position is required" };
    }
    const mode = req.query.mode === "live" ? "live" : "paper";
    return readPnlTrace(config, module, position, mode);
  });

  // The chosen arms held together (core.portfolio): Compare's portfolio tab.
  app.get<{
    Querystring: {
      arms?: string;
      period?: string;
      weights?: string;
      mode?: string;
      from?: string;
      to?: string;
      last?: string;
      compare?: string;
    };
  }>("/api/portfolio", async (req) => {
    const arms = (req.query.arms ?? "")
      .split(",")
      .map((a) => a.trim())
      .filter((a) => a !== "");
    return readPortfolio(config, {
      arms,
      period: req.query.period === "week" ? "week" : "day",
      weights: req.query.weights === "booked" ? "booked" : "equal_risk",
      mode: req.query.mode === "live" ? "live" : "paper",
      ...windowQuery(req.query),
    });
  });

  // The backtest results the portfolio tab can hold beside paper arms; a licensed one only while the
  // results gate is open (readers/portfolio.ts).
  app.get("/api/portfolio/backtests", async () => readPortfolioSources());

  // Every arm of every module, for the Compare page's risk tab: picked from each module's analysis.
  app.get<{ Querystring: { mode?: string } }>("/api/analysis", async (req) => {
    const mode = req.query.mode === "live" ? "live" : "paper";
    return readArmsRisk(config, mode);
  });

  // The per-arm strategy analysis (packages/core/docs/module-map.md), over the same modules, window
  // and ledger as the performance read above.
  app.get<ModuleQuery>("/api/analysis/:module", async (req, reply) => {
    const { module } = req.params;
    if (!isPerformanceModule(module)) {
      reply.code(404);
      return { ok: false, error: `unknown module ${JSON.stringify(module)}` };
    }
    const era = req.query.era === "ALL" ? "ALL" : "current";
    const mode = req.query.mode === "live" ? "live" : "paper";
    return readModuleAnalysis(config, module, era, mode);
  });
}

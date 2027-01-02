import { isoDate, parseDateRange } from "../readers/dateRange.js";
import type { FastifyInstance, FastifyReply, FastifyRequest } from "fastify";
import { EARNINGS_REPORT_SORTS, isArmSettingModule, type TradingMode } from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { readMeicForest, resolveMeicSession } from "../readers/meic.js";
import { readMeicReport, readMeicReportRules, readMeicReportStudies, readMeicReportTrend } from "../readers/meicReport.js";
import { readMeicChanges } from "../readers/meicChanges.js";
import { readMeicGuide } from "../readers/meicGuide.js";
import { readMeicCostRecord } from "../readers/meicCosts.js";
import { readMeicRecord, readMeicRecordMarket } from "../readers/meicRecord.js";
import { readMeicExits } from "../readers/meicExits.js";
import { readMeicOpen } from "../readers/meicOpen.js";
import { ATTEMPT_DAYS_MAX, readAttemptDays, readEntryAttempts } from "../readers/attempts.js";
import { readDecisions } from "../readers/decisions.js";
import { isBookModule, readBookGuide, readFliesArmGuide } from "../readers/experimentGuide.js";
import { readOccupancy } from "../readers/occupancy.js";
import { readRetiredArms } from "../readers/armStatus.js";
import { SUMMARY_READERS } from "../readers/summary/index.js";
import {
  MEIC_ENDINGS,
  readMeic,
  readMeicCosts,
  readMeicAnalytics,
  readMeicDivergence,
  readMeicDeepAnalytics,
  readMeicSessions,
  readMeicSummary,
  readMeicScope,
  readMeicLoopStatus,
  type MeicScopeFilter,
  type MeicTradeQuery,
} from "../readers/meic.js";
import { parsePage } from "../readers/paging.js";
import {
  readFlies,
  readFliesAnalytics,
  readFliesForest,
  readFliesMeta,
  readFliesTimeline,
  readFliesHistory,
  readFliesPerformance,
  readFliesJournal,
  readVoidedRows,
  readFliesTradeLog,
  readFliesCosts,
  readFliesLoopStatus,
  ERAS,
  type FliesFilter,
} from "../readers/flies.js";
import {
  pmccDbPath,
  readPmcc,
  readPmccAssignments,
  readPmccHistory,
  readPmccMeta,
  resolvePmccSession,
  readPmccCosts,
} from "../readers/pmcc.js";
import { POSITION_ID, readPmccTracker, readPmccTrackerIndex, readPmccWeekly } from "../services/pmccTrackerBridge.js";
import { readCurve, readCurveHistory, readCurveMeta, resolveCurveSession } from "../readers/curve.js";
import { readContangoMetrics, readCurveEquity, readPmccEquity } from "../services/navBridge.js";
import { readContango, readContangoHistory } from "../readers/contango.js";
import { readWeeklyput, readWeeklyputHistory, weeklyputDbPath } from "../readers/weeklyput.js";
import { ladderDbPath, readLadder } from "../readers/ladder.js";
import { readLadderStatus, readLadderSummary } from "../services/ladderBridge.js";
import { ladderLiveAccounts, readLadderLive } from "../readers/ladderLive.js";
import { readLadderLiveStatus } from "../services/ladderLiveBridge.js";
import {
  ladderDayDate,
  ladderLotId,
  ladderSoldAsk,
  readLadderArms,
  readLadderChanges,
  readLadderCosts,
  readLadderDay,
  readLadderDecisions,
  readLadderGuide,
  readLadderHeld,
  readLadderLiveArms,
  readLadderLiveChanges,
  readLadderLiveCosts,
  readLadderLiveDay,
  readLadderLiveDecisions,
  readLadderLiveHeld,
  readLadderLivePerformance,
  readLadderPerformance,
  readLadderSold,
  readLadderSoldLot,
} from "../services/ladderDayBridge.js";
import { readAutomations, readAutomationsHistory, readAutomationsPerformance } from "../readers/automations.js";
import { readAutomationGroups } from "../services/automationsGroupsBridge.js";
import { readAutomationsBuilder, readBuilderSchema } from "../services/automationsBuilderBridge.js";
import { readWeeklyputCycles, readWeeklyputStatus, readWeeklyputSummary } from "../services/weeklyputBridge.js";
import path from "node:path";
import { readBwb, readBwbHistory, readBwbMeta } from "../readers/bwb.js";
import { readCalendars, readCalendarsWeek, readCalendarsWeeks } from "../readers/calendars.js";
import { readRegimeCuts } from "../readers/regimeCuts.js";
import { isAgentSession, readFliesAgent, readFliesAgentPack } from "../readers/fliesAgent.js";
import { readOpeningRange } from "../readers/openingRange.js";
import { readCalendarsPolicies } from "../services/calendarsBridge.js";
import { readEarnings } from "../readers/earnings.js";
import { readEarningsLive } from "../readers/earningsLive.js";
import { readEarningsChanges } from "../readers/earningsChanges.js";
import { readEarningsReport } from "../readers/earningsReport.js";
import { readEarningsRecord } from "../readers/earningsRecord.js";
import { readEarningsArm } from "../readers/earningsArm.js";
import { readEarningsCosts } from "../readers/earningsCosts.js";
import { readEarningsGuide } from "../readers/earningsGuide.js";
import { readEarningsClosed, readEarningsTrade } from "../readers/earningsClosed.js";
import { readEarningsScreening } from "../readers/earningsScreening.js";
import { readEarningsDecision, readEarningsDecisions } from "../readers/earningsDecisions.js";
import { readEarningsPosition, readEarningsPositions } from "../readers/earningsPositions.js";
import { readEarningsToday } from "../readers/earningsToday.js";
import { readMarketHolidays } from "../services/marketHolidaysBridge.js";
import { readScreenMetrics } from "../services/screenBridge.js";
import { readGex } from "../readers/gex.js";
import { buildGexProfile, gexSymbols } from "../services/gexProfile.js";
import { buildGexPanel } from "../services/gexPanel.js";
import { readLogTail } from "../readers/logs.js";
import { backtestResultsOn, getFeatures } from "../services/featuresBridge.js";
import { readAutomationReadingFor } from "../readers/automationReading.js";
import { readAllAutomationReadings } from "../readers/automationReadings.js";
import { readAutomationEntriesFor, readAutomationsEntries } from "../readers/automationEntries.js";
import { SESSION, readAutomationsDay } from "../readers/automationsDay.js";
import { automationTradeId, readAutomationsClosed, readAutomationTrade } from "../readers/automationsClosed.js";
import { readAutomationDecidedOne, readAutomationDecidedRule, readAutomationsDecided } from "../readers/automationsDecided.js";
import { readAutomationsOpen } from "../readers/automationsOpen.js";
import { readAutomationConditionsFor } from "../readers/automationConditions.js";
import { readGroupUnits } from "../readers/automationGroupsRead.js";
import { readAutomationsReadiness } from "../readers/automationReadiness.js";
import { readArmReading } from "../readers/armReading.js";
import { readArmSettings } from "../readers/armSettings.js";
import { readSystemPanel } from "../services/suite.js";
import { suiteEra } from "../readers/db.js";

function parseMode(q: unknown): TradingMode {
  const mode = (q as Record<string, unknown> | undefined)?.["mode"];
  return mode === "live" ? "live" : "paper";
}

export function registerModuleRoutes(app: FastifyInstance, config: ConsoleConfig): void {
  const parseMeicScope = (q: unknown): MeicScopeFilter => {
    const query = (q ?? {}) as Record<string, unknown>;
    const pick = (k: string): string | null => {
      const v = query[k];
      if (typeof v !== "string" || v === "" || v.length > 40) return null;
      // For symbol and profile "ALL" means unfiltered, so it drops to null. For
      // era it is a real selection — every era at once — and must survive.
      if (v === "ALL") return k === "era" ? "ALL" : null;
      return v;
    };
    return { symbol: pick("symbol"), profile: pick("profile"), era: pick("era") };
  };
  const parseMeicTradeQuery = (q: unknown): MeicTradeQuery => {
    const query = (q ?? {}) as Record<string, unknown>;
    const text = (k: string, max: number): string => {
      const v = query[k];
      return typeof v === "string" ? v.slice(0, max) : "";
    };
    const int = (k: string, fallback: number): number => {
      const n = Number(query[k]);
      return Number.isFinite(n) ? Math.trunc(n) : fallback;
    };
    const outcome = text("outcome", 10);
    const reason = text("reason", 60);
    const ending = MEIC_ENDINGS.find((e) => e === query["ending"]) ?? null;
    const date = text("date", 10);
    const range = parseDateRange(query);
    // The column sort rides the shared parser, so it is read exactly as every other paged table's
    // is; the reader honours only the ids it names.
    const { sort, dir } = parsePage(query);
    return {
      ...range,
      ...parseMeicScope(query),
      day: date === "" ? null : date,
      outcome: outcome === "wins" || outcome === "losses" || outcome === "open" ? outcome : "all",
      view: text("view", 10) === "history" ? "history" : "positions",
      reason: reason === "" ? null : reason,
      ending,
      search: text("search", 60),
      limit: int("limit", 100),
      offset: int("offset", 0),
      ...(sort !== undefined ? { sort, dir } : {}),
    };
  };
  // The screening metrics, classified by the module that owns them rather than re-derived here.
  app.get("/api/earnings/screen", async (req) => {
    const q = (req.query ?? {}) as Record<string, unknown>;
    const explicit = typeof q["since"] === "string" && /^\d{4}-\d{2}-\d{2}$/.test(q["since"]) ? q["since"] : null;
    // Era-default like every other earnings surface: screen_report already takes --since, so the
    // era bound rides the module's own classifier rather than a console-side re-derivation.
    const since = explicit ?? (q["era"] === "ALL" ? null : suiteEra(config.paths.orchestratorConfig).from);
    return readScreenMetrics(parseMode(req.query) === "live" ? "live" : "paper", since);
  });

  app.get("/api/meic", async (req) => readMeic(config, parseMode(req.query), parseMeicTradeQuery(req.query)));
  app.get("/api/meic/analytics", async (req) => readMeicAnalytics(config, parseMode(req.query), parseMeicScope(req.query)));
  // `date` is not part of MeicScopeFilter (symbol/profile/era), so it is read on its own here --
  // null means "the latest session IN THE SCOPED ERA", which the reader resolves as every meic card
  // does. Only era is passed on: the divergence buckets pool every arm and symbol on purpose.
  app.get("/api/meic/divergence", async (req) => {
    const q = (req.query ?? {}) as Record<string, unknown>;
    const raw = q["date"];
    const date = typeof raw === "string" && /^\d{4}-\d{2}-\d{2}$/.test(raw) ? raw : null;
    return readMeicDivergence(config, parseMode(req.query), date, parseMeicScope(req.query).era);
  });
  app.get("/api/meic/sessions", async (req) => readMeicSessions(config, parseMode(req.query), parseMeicScope(req.query)));
  app.get("/api/meic/deep", async (req) => readMeicDeepAnalytics(config, parseMode(req.query), parseMeicScope(req.query)));
  // The summary slide's one read (readers/meic.ts, "The summary slide's one read"): every figure
  // the slide renders from one payload, so the cards cannot disagree. `range` is the toolbar's
  // day/week/month/year/all; `date` is the page's resolved session, which "day" scopes to.
  app.get("/api/meic/summary", async (req) => {
    const q = (req.query ?? {}) as Record<string, unknown>;
    const rawDay = q["date"];
    const day = typeof rawDay === "string" && /^\d{4}-\d{2}-\d{2}$/.test(rawDay) ? rawDay : null;
    return readMeicSummary(
      config,
      parseMode(req.query),
      parseMeicScope(req.query),
      typeof q["range"] === "string" ? q["range"] : undefined,
      day,
    );
  });
  // Every other module's simplified-view summary: one mechanism, each module's own reader and
  // KPIs (readers/summary/). An unknown module is a 404, never an empty summary. The page header's
  // arm/symbol/era ride the query (the same transport keys the module pages send) so the summary
  // narrows the way the page beside it does -- MEIC's slide has always, the generic one until now.
  app.get("/api/summary/:module", async (req, reply) => {
    const { module } = req.params as { module: string };
    const reader = Object.prototype.hasOwnProperty.call(SUMMARY_READERS, module) ? SUMMARY_READERS[module] : undefined;
    if (reader === undefined) return reply.code(404).send({ error: `no summary for ${module}` });
    const q = (req.query ?? {}) as Record<string, unknown>;
    const rawDay = q["date"];
    const day = typeof rawDay === "string" && /^\d{4}-\d{2}-\d{2}$/.test(rawDay) ? rawDay : null;
    const pick = (key: string): string | null => {
      const v = q[key];
      return typeof v === "string" && v !== "" ? v : null;
    };
    return reader(config, {
      mode: parseMode(req.query),
      range: typeof q["range"] === "string" ? q["range"] : undefined,
      day,
      arm: pick("arm"),
      symbol: pick("symbol"),
      era: pick("era"),
    });
  });
  app.get("/api/meic/scope", async (req) => readMeicScope(config, parseMode(req.query), parseMeicScope(req.query).era));
  // Scope (era x symbol x profile) reaches the forest, so the header's arm/symbol/era controls
  // narrow the curves the way they already narrow the session, history and calibration slides.
  // `date` is not part of MeicScopeFilter, so it stays on parseFliesFilter's own read.
  app.get("/api/meic/forest", async (req) => {
    const f = parseFliesFilter(req.query);
    const fsym = (req.query as Record<string, unknown>)["fsym"];
    return readMeicForest(
      config,
      parseMode(req.query),
      f.date,
      parseMeicScope(req.query),
      typeof fsym === "string" && fsym !== "" ? fsym : null,
    );
  });
  app.get("/api/meic/exits", async (req) => {
    const range = (req.query as Record<string, unknown>)["range"];
    return readMeicExits(
      config,
      parseMode(req.query),
      parseMeicScope(req.query),
      typeof range === "string" ? range : undefined,
      parseFliesFilter(req.query).date,
    );
  });
  app.get("/api/meic/record", async (req) => readMeicRecord(config, parseMode(req.query), parseMeicScope(req.query)));
  app.get("/api/meic/record/market", async (req) => readMeicRecordMarket(config, parseMode(req.query), parseMeicScope(req.query)));
  app.get("/api/meic/open", async (req) =>
    readMeicOpen(config, parseMode(req.query), parseFliesFilter(req.query).date, parseMeicScope(req.query)),
  );
  // Both take meic's resolved session when no date is asked for, not their own one-table
  // MAX(trade_date): on a no-trade day the attempts table and the trade log name different days
  // (see resolveMeicSession).
  // The header's arm/symbol/era controls narrow the attempts page the way they already narrow the
  // session, forest, history and calibration slides. `arm` is the shared attempts transport key
  // (the same one the flies page sends); MEIC's own scope calls the same thing `profile`, so it is
  // mapped here. `era` bounds the resolved day (`resolveMeicSession(..., era)`), matching the
  // forest -- otherwise an older era with no session picked named the current era's latest day.
  app.get("/api/meic/attempts", async (req) => {
    const f = parseFliesFilter(req.query);
    const mode = parseMode(req.query);
    const era = parseMeicScope(req.query).era;
    return readEntryAttempts(config, "meic", mode, f.date ?? resolveMeicSession(config, mode, era), {
      arm: f.arm,
      symbol: f.symbol,
    });
  });
  // Every arm and symbol whatever the header picks, like the ten-session strip it explains.
  app.get("/api/meic/attempts/days", async (req, reply) => {
    const { from, to } = req.query as Record<string, unknown>;
    const at = (v: unknown) => (typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v) ? Date.parse(v) : NaN);
    const span = (at(to) - at(from)) / 86_400_000;
    if (!(span >= 0 && span < ATTEMPT_DAYS_MAX))
      return reply.code(400).send({ error: `from and to must be dates, in order, at most ${String(ATTEMPT_DAYS_MAX)} days` });
    return readAttemptDays(config, "meic", parseMode(req.query), from as string, to as string);
  });
  app.get("/api/meic/occupancy", async (req) => {
    const f = parseFliesFilter(req.query);
    const mode = parseMode(req.query);
    const era = parseMeicScope(req.query).era;
    return readOccupancy(config, "meic", mode, f.date ?? resolveMeicSession(config, mode, era), {
      arm: f.arm,
      symbol: f.symbol,
    });
  });
  app.get("/api/flies/occupancy", async (req) => {
    const f = parseFliesFilter(req.query);
    return readOccupancy(config, "flies", parseMode(req.query), f.date, { arm: f.arm, symbol: f.symbol });
  });
  app.get("/api/flies/attempts", async (req) => {
    const f = parseFliesFilter(req.query);
    return readEntryAttempts(config, "flies", parseMode(req.query), f.date, { arm: f.arm, symbol: f.symbol });
  });
  // pmcc is paper-only, so mode is fixed rather than parsed. calendars has no equivalent route:
  // its books share one entry plan, so there is no per-arm entry decision to show.
  //
  // Explicit-date requests (f.date) still win; only the no-date default falls back to pmcc's own
  // resolved session rather than readEntryAttempts' own MAX(trade_date) -- see resolvePmccSession's
  // own comment for the incident this fixes (the loop's last RUN vs. the attempts table's last ROW
  // can differ for a module whose loop ticks a few times a day rather than continuously).
  app.get("/api/pmcc/attempts", async (req) => {
    const f = parseFliesFilter(req.query);
    return readEntryAttempts(config, "pmcc", "paper", f.date ?? resolvePmccSession(config));
  });
  // The collapsed decision journal (readers/decisions.ts), one route per paper module (bwb's, below,
  // takes a mode). No date param on purpose: each module's own persistentTop/"now" card always means
  // "this session", matching entry-attempts-today beside it.
  for (const module of ["curve", "pmcc", "contango", "weeklyput", "automations"] as const) {
    app.get(`/api/${module}/decisions`, async () => readDecisions(config, module, null));
  }
  // Same paper-only, no-date-param-means-today shape as pmcc's own attempts route above, and the
  // same resolveCurveSession fallback rather than readEntryAttempts' own MAX(trade_date) guess.
  app.get("/api/curve/attempts", async (req) => {
    const f = parseFliesFilter(req.query);
    return readEntryAttempts(config, "curve", "paper", f.date ?? resolveCurveSession(config));
  });
  app.get("/api/bwb/decisions", async (req) => readDecisions(config, "bwb", null, parseMode(req.query)));
  app.get("/api/meic/loop", async (req) => readMeicLoopStatus(config, parseMode(req.query), parseMeicScope(req.query)));
  /** An automation's name from `?name=`, or null when it is not one. */
  function automationName(query: unknown): string | null {
    const name = String(((query ?? {}) as Record<string, unknown>)["name"] ?? "");
    return /^[a-z0-9][a-z0-9-]{1,47}$/.test(name) ? name : null;
  }
  const BAD_AUTOMATION_NAME = { error: "name: an automation's name" };
  const BAD_SESSION = { error: "session must be YYYY-MM-DD" };
  /** null = the latest artifact; a date = that session's dated file; false = malformed. */
  function parseRegimeSession(query: unknown): string | null | false {
    const q = (query ?? {}) as Record<string, unknown>;
    const raw = q["session"];
    if (raw === undefined || raw === "") return null;
    return typeof raw === "string" && /^\d{4}-\d{2}-\d{2}$/.test(raw) ? raw : false;
  }

  const parseFliesFilter = (q: unknown): FliesFilter => {
    const query = (q ?? {}) as Record<string, unknown>;
    const date = typeof query["date"] === "string" && /^\d{4}-\d{2}-\d{2}$/.test(query["date"]) ? query["date"] : null;
    const arm = typeof query["arm"] === "string" && query["arm"] !== "" && query["arm"].length <= 40 ? query["arm"] : null;
    // "ALL", any declared era key, or null for the module's own evidence window. An unknown value
    // falls back to the default rather than pooling — widening is only ever a stated choice.
    const rawEra = query["era"];
    const era = rawEra === "ALL" ? "ALL" : typeof rawEra === "string" && ERAS.some((e) => e.key === rawEra) ? rawEra : null;
    const symbol = typeof query["symbol"] === "string" && query["symbol"] !== "" && query["symbol"].length <= 12 ? query["symbol"] : null;
    return { arm, date, symbol, era };
  };
  app.get("/api/flies", async (req) =>
    readFlies(config, parseMode(req.query), parseFliesFilter(req.query), {
      books: parsePage(req.query, "books"),
      positions: parsePage(req.query, "positions"),
    }),
  );

  app.get("/api/flies/tradelog", async (req) => {
    const q = (req.query ?? {}) as Record<string, unknown>;
    const outcome = typeof q["outcome"] === "string" ? q["outcome"] : "all";
    return readFliesTradeLog(config, parseMode(req.query), {
      ...parsePage(req.query),
      outcome: outcome === "wins" || outcome === "losses" || outcome === "pinned" || outcome === "risk-free" ? outcome : "all",
      search: typeof q["search"] === "string" ? q["search"].slice(0, 60) : "",
      // The page-level arm selector, threaded through like `era` — the log used to ignore it.
      arm: parseFliesFilter(req.query).arm,
      era: parseFliesFilter(req.query).era,
      // Validated to an ISO date rather than passed through: these go into a `trade_date >= ?`
      // comparison against TEXT dates, where a malformed bound would silently match nothing and
      // read as "no trades in that range".
      from: isoDate(q["from"]),
      to: isoDate(q["to"]),
    });
  });
  // The experiment guides: what each arm/profile is and how it got there. Config + ledger only, so
  // they cost nothing and never need the market.
  app.get("/api/flies/arms", async (req) => readFliesArmGuide(config, parseMode(req.query)));
  // Which arms each module's config retires: the arm filters hide them unless asked.
  app.get("/api/arms/retired", async () => readRetiredArms(config));
  // The book modules' arm guides (calendars, pmcc, curve, contango, bwb; paper). An unknown module is
  // a 404, so the name is never used to build a path it does not already name.
  app.get<{ Params: { module: string } }>("/api/arms/guide/:module", async (req, reply) => {
    if (!isBookModule(req.params.module)) return reply.code(404).send({ error: "no arm guide for that module" });
    return readBookGuide(config, req.params.module);
  });
  // Costs pages (fee drag, where the premium went, entry outcomes per session), paper or live,
  // scoped to an era like the trade logs: "ALL" pools every era, anything else is checked here.
  const costsEra = (q: unknown): string | null => {
    const era = (q as Record<string, unknown> | undefined)?.["era"];
    return typeof era === "string" && /^[A-Za-z0-9_-]{1,20}$/.test(era) ? era : null;
  };
  app.get("/api/meic/costs", async (req) => readMeicCosts(config, parseMode(req.query), costsEra(req.query)));
  app.get("/api/flies/costs", async (req) => readFliesCosts(config, parseMode(req.query), costsEra(req.query)));
  // MEIC's help tab: its paper arms and what each sets, so it takes no mode and no filter.
  app.get("/api/meic/guide", async () => readMeicGuide(config));

  app.get("/api/flies/analytics", async (req) => readFliesAnalytics(config, parseMode(req.query), parseFliesFilter(req.query)));
  app.get("/api/flies/loop", async (req) => readFliesLoopStatus(config, parseMode(req.query)));
  app.get("/api/flies/meta", async (req) => readFliesMeta(config, parseMode(req.query), parseFliesFilter(req.query).era));
  app.get("/api/flies/history", async (req) =>
    readFliesHistory(config, parseMode(req.query), parseFliesFilter(req.query), parseDateRange(req.query)),
  );
  app.get("/api/flies/voided", async (req) => readVoidedRows(config, parseMode(req.query), parseFliesFilter(req.query)));
  app.get("/api/flies/journal", async (req) => {
    const f = parseFliesFilter(req.query);
    return readFliesJournal(config, parseMode(req.query), f.date, f.arm);
  });
  app.get("/api/flies/performance", async (req) => {
    const q = req.query as Record<string, unknown>;
    const gran = ["daily", "weekly", "monthly"].includes(String(q["granularity"])) ? String(q["granularity"]) : "daily";
    return readFliesPerformance(config, parseMode(req.query), gran, parseFliesFilter(req.query));
  });
  app.get("/api/flies/timeline", async (req) => {
    const f = parseFliesFilter(req.query);
    return readFliesTimeline(config, parseMode(req.query), f.date);
  });
  app.get("/api/flies/forest", async (req) => {
    const f = parseFliesFilter(req.query);
    return readFliesForest(config, parseMode(req.query), f.date, f.arm);
  });
  // The 09:30-10:00 window, read from the gex recorder's spot trail rather than a flies ledger --
  // it is a market fact, the same for every module whose entry window opens at 10:00, so no `mode`.
  app.get("/api/flies/opening-range", async (req, reply) => {
    const session = parseRegimeSession(req.query);
    if (session === false) return reply.code(400).send(BAD_SESSION);
    return readOpeningRange(config, session);
  });
  // The regime-cuts artifact (2026-09-19), paper-only by construction (the writer cuts the paper
  // ledger), so no `mode`. `?session=` reads a dated artifact instead of the latest.
  app.get("/api/flies/regime-cuts", async (req, reply) => {
    const session = parseRegimeSession(req.query);
    if (session === false) return reply.code(400).send(BAD_SESSION);
    return readRegimeCuts(config, "flies", session);
  });
  // The intraday agent's page. Paper-only by construction: the agent's paper arm, its record and the
  // module's qualification file. No `mode`; the live shadow arrives with its own page state (step 4).
  app.get("/api/flies/agent", async (req, reply) => {
    const session = (req.query as Record<string, unknown>)["session"];
    if (session !== undefined && !isAgentSession(session)) {
      return reply.code(400).send({ error: "session must be YYYY-MM-DD" });
    }
    return readFliesAgent(config, session ?? null);
  });
  app.get("/api/flies/agent/pack", async (req, reply) => {
    const q = req.query as Record<string, unknown>;
    const index = Number(q["index"]);
    if (!isAgentSession(q["session"]) || !Number.isInteger(index) || index < 0) {
      return reply.code(400).send({ error: "session must be YYYY-MM-DD and index a whole number" });
    }
    const pack = readFliesAgentPack(config, q["session"], index);
    return pack ?? reply.code(404).send({ error: "no pack on that record" });
  });
  app.get("/api/meic/regime-cuts", async (req, reply) => {
    const session = parseRegimeSession(req.query);
    if (session === false) return reply.code(400).send(BAD_SESSION);
    return readRegimeCuts(config, "meic", session);
  });
  // MEIC's report tab: the condors picked, worst to best, and the same ones split into groups. The trend
  // (core's), the register's studies and the module's own words load apart, since each has its own source.
  app.get("/api/meic/report", async (req) => readMeicReport(config, parseMode(req.query), parseMeicScope(req.query)));
  app.get("/api/meic/report/trend", async (req) => readMeicReportTrend(config, parseMode(req.query), parseMeicScope(req.query)));
  app.get("/api/meic/report/studies", async () => readMeicReportStudies(backtestResultsOn(await getFeatures())));
  app.get("/api/meic/report/rules", async (req) => readMeicReportRules(config, parseMode(req.query)));
  // MEIC's costs tab: what the condors picked collected and paid, beside the other ledger's.
  app.get("/api/meic/cost-record", async (req) => readMeicCostRecord(config, parseMode(req.query), parseMeicScope(req.query)));
  // MEIC's changes tab: paper only, so it takes no `mode`. Every arm is listed, so `profile` narrows nothing.
  app.get("/api/meic/changes", async (req) => {
    const whole = (req.query as Record<string, unknown> | undefined)?.["count"] === "all";
    return readMeicChanges(config, whole ? "all" : "since", parseMeicScope(req.query));
  });
  // Earnings' changes tab: paper only, and over each arm's whole count, so it takes no scope.
  app.get("/api/earnings/changes", async () => readEarningsChanges(config));
  // Earnings' trade-analysis report: paper only (the live path sends no order yet), so the route takes no
  // `mode`; one arm of `data/earnings/trade_report-paper.json`, picked by `arm`.
  app.get("/api/earnings/trade-report", async (req) => {
    const q = (req.query as Record<string, unknown> | undefined) ?? {};
    const arm = typeof q["arm"] === "string" && /^[A-Za-z0-9:._-]{1,80}$/.test(q["arm"]) ? q["arm"] : null;
    return readEarningsReport(config, arm);
  });
  // PMCC. No `mode` on any of these: the module has no live loop and no live store, so a mode
  // parameter could only ever name a book that does not exist.
  // `era`: "ALL" pools every era, an era key narrows to it, anything else is the current era --
  // widening is only ever a stated choice.
  app.get("/api/pmcc", async (req) => {
    const era = (req.query as Record<string, unknown> | undefined)?.["era"];
    return readPmcc(config, typeof era === "string" && /^[A-Za-z0-9_-]{1,20}$/.test(era) ? era : null);
  });
  app.get("/api/pmcc/meta", async () => readPmccMeta(config));
  // The pmcc costs page and its marked equity, scoped to the same era rule as /api/pmcc.
  app.get("/api/pmcc/costs", async (req) => {
    const era = (req.query as Record<string, unknown> | undefined)?.["era"];
    return readPmccCosts(config, typeof era === "string" && /^[A-Za-z0-9_-]{1,20}$/.test(era) ? era : null);
  });
  app.get("/api/pmcc/equity", async (req) => {
    const era = (req.query as Record<string, unknown> | undefined)?.["era"];
    return readPmccEquity(
      path.join(config.paths.pmccDir, "paper_trades.db"),
      typeof era === "string" && /^[A-Za-z0-9_-]{1,20}$/.test(era) ? era : null,
    );
  });
  app.get("/api/pmcc/assignments", async () => ({ rows: readPmccAssignments(config) }));
  app.get("/api/pmcc/history", async (req) => {
    const q = (req.query ?? {}) as Record<string, unknown>;
    const pick = (k: string, max: number): string | null => {
      const v = q[k];
      return typeof v === "string" && v !== "" && v.length <= max ? v : null;
    };
    return readPmccHistory(
      config,
      { arm: pick("arm", 40) ?? pick("book", 40), symbol: pick("symbol", 12), range: parseDateRange(q) },
      parsePage(req.query),
    );
  });
  // The position tracker and the arms' weekly A/B, bridged from the module's own analytics. The
  // id is validated before it can reach the subprocess's argv.
  app.get("/api/pmcc/tracker", async (req, reply) => {
    const position = (req.query as Record<string, unknown> | undefined)?.["position"];
    if (typeof position !== "string" || !POSITION_ID.test(position)) {
      return reply.code(400).send({ error: "position must be SYMBOL:arm:YYYY-MM-DD" });
    }
    return readPmccTracker(pmccDbPath(config), position);
  });
  app.get("/api/pmcc/tracker/index", async () => readPmccTrackerIndex(pmccDbPath(config)));
  app.get("/api/pmcc/weekly", async (req) => {
    const era = (req.query as Record<string, unknown> | undefined)?.["era"];
    return readPmccWeekly(pmccDbPath(config), typeof era === "string" && /^[A-Za-z0-9_-]{1,20}$/.test(era) ? era : null);
  });

  // curve (VXX term-structure roll-yield harvest). No `mode` here either -- paper-only, no live loop.
  app.get("/api/curve", async () => readCurve(config));
  app.get("/api/curve/meta", async () => readCurveMeta(config));
  // Each arm's daily marked equity and its tear sheet (`curve equity`, core.metrics.nav).
  app.get("/api/curve/equity", async () => readCurveEquity(path.join(config.paths.curveDir, "paper_trades.db")));
  // contango (the VIX/VIX3M switch held in shares). Paper-only, no `mode`.
  app.get("/api/contango", async () => readContango(config));
  app.get("/api/contango/history", async (req) => {
    const q = (req.query ?? {}) as Record<string, unknown>;
    const arm = typeof q["arm"] === "string" && q["arm"] !== "" && q["arm"].length <= 40 ? q["arm"] : null;
    return readContangoHistory(config, { arm, range: parseDateRange(q) });
  });
  // contango's arms, buy-and-hold and expected path (`contango metrics`, core.metrics.nav).
  app.get("/api/contango/metrics", async () => readContangoMetrics(path.join(config.paths.contangoDir, "paper_trades.db")));
  // weeklyput (item 57's unhedged put, paper). The ledger read, the settled puts, and the module's own
  // calendar and per-cycle derivation (`status`, `cycles`, `summary`): the page never re-derives them.
  app.get("/api/weeklyput", async () => readWeeklyput(config));
  app.get("/api/weeklyput/history", async (req) => {
    const q = (req.query ?? {}) as Record<string, unknown>;
    const arm = typeof q["arm"] === "string" && q["arm"] !== "" && q["arm"].length <= 40 ? q["arm"] : null;
    const symbol = typeof q["symbol"] === "string" && /^[A-Z]{1,5}$/.test(q["symbol"]) ? q["symbol"] : null;
    return readWeeklyputHistory(config, { arm, symbol, range: parseDateRange(q) });
  });
  // ladder (paper). The lots held, and the module's own next buy levels and per-arm
  // summary and its book by session (`status`, `summary`, `equity`): the page never re-derives them.
  // Read-only; no order path.
  app.get("/api/ladder", async () => readLadder(config));
  app.get("/api/ladder/status", async () => readLadderStatus(ladderDbPath(config)));
  app.get("/api/ladder/summary", async () => readLadderSummary(ladderDbPath(config)));
  // The ladder's live view: `live_trades.db` (absent on most machines) and the module's own `live_loop
  // --status`. Two GETs and no verb: arming is `/live-ladder-start`, never a route here.
  // Every live route takes `?login=<name>`, the real account on another broker login. One the ladder's config
  // does not name is refused: the main account's figures must never stand under another account's name.
  const ofAccount =
    (read: (login: string | null, query: Record<string, unknown>, reply: FastifyReply) => unknown) =>
    async (req: FastifyRequest, reply: FastifyReply): Promise<unknown> => {
      const query = (req.query ?? {}) as Record<string, unknown>;
      const asked = query["login"];
      if (asked === undefined || asked === "" || asked === "main") return read(null, query, reply);
      if (typeof asked !== "string" || !ladderLiveAccounts(config).includes(asked))
        return reply.code(404).send({ error: "the ladder's settings name no live account on that login" });
      return read(asked, query, reply);
    };
  app.get(
    "/api/ladder/live",
    ofAccount((login) => readLadderLive(config, new Date(), login)),
  );
  app.get(
    "/api/ladder/live/status",
    ofAccount((login) => readLadderLiveStatus(Date.now(), login)),
  );
  // One session as what happened (`cli day`, `day.py`): the fills folded across arms, each arm's money,
  // the gaps and the next buys; live adds the arm, the dry-run intents and paper's twin. Read only.
  app.get<{ Querystring: { date?: string } }>("/api/ladder/day", async (req, reply) => {
    const date = ladderDayDate(req.query?.date);
    if (date === undefined) return reply.code(400).send({ error: "date must be YYYY-MM-DD" });
    return readLadderDay(config, date);
  });
  app.get(
    "/api/ladder/live/day",
    ofAccount((login, query, reply) => {
      const date = ladderDayDate(query["date"]);
      if (date === undefined) return reply.code(400).send({ error: "date must be YYYY-MM-DD" });
      return readLadderLiveDay(config, date, Date.now(), login);
    }),
  );
  // What is held now and the room left (`cli held`, `held.py`), paper and live. Read only.
  app.get("/api/ladder/held", async () => readLadderHeld(config));
  app.get(
    "/api/ladder/live/held",
    ofAccount((login) => readLadderLiveHeld(config, Date.now(), login)),
  );
  // How the arms differ and what each has made, for the arms tab (`cli arms`).
  app.get("/api/ladder/arms", async () => readLadderArms(config));
  app.get(
    "/api/ladder/live/arms",
    ofAccount((login) => readLadderLiveArms(config, Date.now(), login)),
  );
  // One session's log, its missed minutes and the buys skipped since the start (`cli decisions`, `decisions.py`).
  app.get<{ Querystring: { date?: string } }>("/api/ladder/decisions", async (req, reply) => {
    const date = ladderDayDate(req.query?.date);
    if (date === undefined) return reply.code(400).send({ error: "date must be YYYY-MM-DD" });
    return readLadderDecisions(config, date);
  });
  app.get(
    "/api/ladder/live/decisions",
    ofAccount((login, query, reply) => {
      const date = ladderDayDate(query["date"]);
      if (date === undefined) return reply.code(400).send({ error: "date must be YYYY-MM-DD" });
      return readLadderLiveDecisions(config, date, Date.now(), login);
    }),
  );
  // Each arm's path to its total, its falls and what it tied up, from a day (`cli performance`), paper and live.
  app.get<{ Querystring: { since?: string } }>("/api/ladder/performance", async (req, reply) => {
    const since = ladderDayDate(req.query?.since);
    if (since === undefined) return reply.code(400).send({ error: "since must be YYYY-MM-DD" });
    return readLadderPerformance(config, since);
  });
  app.get(
    "/api/ladder/live/performance",
    ofAccount((login, query, reply) => {
      const since = ladderDayDate(query["since"]);
      if (since === undefined) return reply.code(400).send({ error: "since must be YYYY-MM-DD" });
      return readLadderLivePerformance(config, since, Date.now(), login);
    }),
  );
  // What fees took, and live's fills beside its paper twin's (`cli costs`, `costs.py`), paper and live.
  app.get("/api/ladder/costs", async () => readLadderCosts(config));
  app.get(
    "/api/ladder/live/costs",
    ofAccount((login) => readLadderLiveCosts(config, Date.now(), login)),
  );
  // Each arm against the one it changes a rule of, and the rules changed on record (`cli changes`, `changes.py`).
  app.get("/api/ladder/changes", async () => readLadderChanges(config));
  app.get(
    "/api/ladder/live/changes",
    ofAccount((login) => readLadderLiveChanges(config, Date.now(), login)),
  );
  // The rule as the settings have it, and one made-up week, for the help tab (`cli guide`, `guide.py`). No ledger.
  app.get("/api/ladder/guide", async () => readLadderGuide(config));
  // Every sold lot with what each arm's sold and open lots come to, and one lot's bids while it was held
  // (`cli sold`, `cli sold-lot`, `sold.py`), paper and live. Read only.
  const sold = (mode: "paper" | "live", query: unknown, reply: FastifyReply, login: string | null = null) => {
    const ask = ladderSoldAsk((query ?? {}) as Record<string, unknown>);
    if (ask === undefined) return reply.code(400).send({ error: "from and to must be YYYY-MM-DD and fund a symbol" });
    return readLadderSold(config, mode, ask, Date.now(), login);
  };
  const soldLot = (mode: "paper" | "live", query: unknown, reply: FastifyReply, login: string | null = null) => {
    const id = ladderLotId((query as { id?: unknown } | undefined)?.id);
    if (id === null) return reply.code(400).send({ error: "id must be a lot's id" });
    return readLadderSoldLot(config, mode, id, Date.now(), login);
  };
  app.get("/api/ladder/sold", async (req, reply) => sold("paper", req.query, reply));
  app.get(
    "/api/ladder/live/sold",
    ofAccount((login, query, reply) => sold("live", query, reply, login)),
  );
  app.get("/api/ladder/sold/lot", async (req, reply) => soldLot("paper", req.query, reply));
  app.get(
    "/api/ladder/live/sold/lot",
    ofAccount((login, query, reply) => soldLot("live", query, reply, login)),
  );
  app.get("/api/weeklyput/status", async () => readWeeklyputStatus(weeklyputDbPath(config)));
  app.get("/api/weeklyput/cycles", async () => readWeeklyputCycles(weeklyputDbPath(config)));
  app.get("/api/weeklyput/summary", async () => readWeeklyputSummary(weeklyputDbPath(config)));
  // automations (item 75, paper). One ledger read per question: the arms and what they hold, the closed
  // structures, each arm's net and drawdown, and the decision journal. Read-only; no order path.
  app.get("/api/automations", async () => readAutomations(config));
  app.get("/api/automations/history", async (req) => {
    const q = (req.query ?? {}) as Record<string, unknown>;
    const arm = typeof q["arm"] === "string" && q["arm"] !== "" && q["arm"].length <= 60 ? q["arm"] : null;
    return readAutomationsHistory(config, { arm, range: parseDateRange(q) });
  });
  app.get("/api/automations/performance", async () => readAutomationsPerformance(config));
  app.get("/api/automations/groups", async () => readAutomationGroups());
  app.get("/api/automations/builder", async () => readAutomationsBuilder());
  app.get("/api/automations/builder/schema", async () => readBuilderSchema());
  // One automation's paper record set against its pinned Builder run (the backtest package computes it).
  app.get("/api/automations/automation/reading", async (req, reply) => {
    const name = automationName(req.query);
    if (name === null) return reply.code(400).send(BAD_AUTOMATION_NAME);
    return readAutomationReadingFor(name);
  });
  // Every automation's reading against its pinned run, one row each (the backtest package computes them).
  app.get("/api/automations/readings", async () => readAllAutomationReadings());
  // How often each automation enters and where the rest stopped (the automations package computes it).
  app.get("/api/automations/entries", async () => readAutomationsEntries());
  // One session as it happened: each automation's decision and money, the book, the next session (the
  // automations package works it out, settling estimates included). `date` is optional, YYYY-MM-DD.
  app.get("/api/automations/day", async (req, reply) => {
    const q = (req.query ?? {}) as Record<string, unknown>;
    const date = typeof q["date"] === "string" && q["date"] !== "" ? q["date"] : null;
    if (date !== null && !SESSION.test(date)) return reply.code(400).send({ error: "date: YYYY-MM-DD" });
    return readAutomationsDay(date);
  });
  // Everything the automations hold now: worth, strikes, paths, what would end each, and what they can lose.
  app.get("/api/automations/open", async () => readAutomationsOpen());
  // The history tab: the closed trades of a range, narrowed, and what they add up to; and one of them opened.
  app.get("/api/automations/closed", async (req) => {
    const q = (req.query ?? {}) as Record<string, unknown>;
    const text = (k: string) => (typeof q[k] === "string" && q[k] !== "" && q[k].length <= 120 ? q[k] : null);
    const show = Number(q["show"]);
    const ending = text("how");
    return readAutomationsClosed(
      config,
      {
        range: parseDateRange(q),
        automation: text("auto"),
        symbol: text("symbol"),
        // "none" asks for the trades that recorded no ending.
        ending: ending === "none" ? "" : ending,
        show: Number.isInteger(show) && show > 0 ? show : undefined,
        at: text("at"),
      },
      await readMarketHolidays(),
    );
  });
  app.get("/api/automations/trade", async (req, reply) => {
    const id = automationTradeId(((req.query ?? {}) as Record<string, unknown>)["id"]);
    if (id === null) return reply.code(400).send({ error: "id: a closed trade's id" });
    return readAutomationTrade(id);
  });
  // The decisions tab: what each automation decided on each session of a range; one of them opened; and the rule it
  // turned on, on each session.
  app.get("/api/automations/decided", async (req) => {
    const q = (req.query ?? {}) as Record<string, unknown>;
    const text = (k: string) => (typeof q[k] === "string" && q[k] !== "" && q[k].length <= 120 ? q[k] : null);
    return readAutomationsDecided({ range: parseDateRange(q), automation: text("auto"), symbol: text("symbol") });
  });
  app.get("/api/automations/decided/one", async (req, reply) => {
    const name = automationName(req.query);
    if (name === null) return reply.code(400).send(BAD_AUTOMATION_NAME);
    const date = isoDate((req.query as Record<string, unknown>)["date"]);
    if (date === null) return reply.code(400).send({ error: "date: YYYY-MM-DD" });
    return readAutomationDecidedOne(name, date);
  });
  app.get("/api/automations/decided/rule", async (req, reply) => {
    const name = automationName(req.query);
    if (name === null) return reply.code(400).send(BAD_AUTOMATION_NAME);
    const date = isoDate((req.query as Record<string, unknown>)["date"]);
    if (date === null) return reply.code(400).send({ error: "date: YYYY-MM-DD" });
    return readAutomationDecidedRule(name, date, parseDateRange(req.query));
  });
  // Each automation's readiness to be switched on: three warnings, never a refusal (the automations
  // package answers them from the backtest package's finished runs).
  app.get("/api/automations/readiness", async () => readAutomationsReadiness());
  // Every group as one unit (the automations package computes it), and what each holds open.
  app.get("/api/automations/groups/read", async () => readGroupUnits(Date.now(), readAutomationsPerformance(config).open));
  // A module arm against the stored run whose arm has its settings (the backtest package computes it).
  app.get("/api/arm/reading", async (req, reply) => {
    const q = (req.query ?? {}) as Record<string, unknown>;
    const module = String(q["module"] ?? "");
    const arm = String(q["arm"] ?? "");
    if (module !== "meic") return reply.code(404).send({ error: "module: only meic's arms have replay runs" });
    if (!/^[A-Za-z0-9][A-Za-z0-9:_.-]{0,79}$/.test(arm)) return reply.code(400).send({ error: "arm: an arm's name" });
    return readArmReading(module, arm);
  });
  // A module's running arms, each setting in the module's own words (Compare › settings, #1798). Read only.
  app.get("/api/arms/settings/:module", async (req, reply) => {
    const module = String((req.params as Record<string, unknown>)["module"] ?? "");
    if (!isArmSettingModule(module)) return reply.code(404).send({ error: "module: its arms are not worded yet" });
    return readArmSettings(module);
  });
  app.get("/api/automations/automation/entries", async (req, reply) => {
    const name = automationName(req.query);
    if (name === null) return reply.code(400).send(BAD_AUTOMATION_NAME);
    return readAutomationEntriesFor(name);
  });
  // One automation's record in today's market conditions (the automations package cuts it, core stamps it).
  app.get("/api/automations/automation/conditions", async (req, reply) => {
    const name = automationName(req.query);
    if (name === null) return reply.code(400).send(BAD_AUTOMATION_NAME);
    return readAutomationConditionsFor(name);
  });
  app.get("/api/curve/history", async (req) => {
    const q = (req.query ?? {}) as Record<string, unknown>;
    const pick = (k: string, max: number): string | null => {
      const v = q[k];
      return typeof v === "string" && v !== "" && v.length <= max ? v : null;
    };
    return readCurveHistory(
      config,
      { arm: pick("arm", 40) ?? pick("book", 40), symbol: pick("symbol", 12), range: parseDateRange(q) },
      parsePage(req.query),
    );
  });

  // bwb (SPX daily-laddered put broken-wing butterfly / 1-3-2 add-on trigger experiment). Paper by
  // default; `?mode=live` reads the narrow live pilot's own ledger (`live_trades.db`), never a merge.
  app.get("/api/bwb", async (req) => readBwb(config, parseMode(req.query)));
  app.get("/api/bwb/meta", async (req) => readBwbMeta(config, parseMode(req.query)));
  app.get("/api/bwb/history", async (req) => {
    const q = (req.query ?? {}) as Record<string, unknown>;
    const pick = (k: string, max: number): string | null => {
      const v = q[k];
      return typeof v === "string" && v !== "" && v.length <= max ? v : null;
    };
    return readBwbHistory(
      config,
      { arm: pick("arm", 40) ?? pick("book", 40), symbol: pick("symbol", 12), range: parseDateRange(q) },
      parsePage(req.query),
      parseMode(q),
    );
  });

  // Weekly double calendars. No `mode` here either, and for the same structural reason as PMCC's.
  app.get("/api/calendars", async () => readCalendars(config));
  app.get("/api/calendars/weeks", async (req) => readCalendarsWeeks(config, parseDateRange(req.query)));
  app.get("/api/calendars/week", async (req) => {
    const week = (req.query as Record<string, unknown> | undefined)?.["week"];
    if (typeof week !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(week)) return { rows: [] };
    return { rows: readCalendarsWeek(config, week) };
  });
  // The derived exit-policy table, from the module's own derivation. Served with its validation
  // attached because that is how the module hands it over -- the ranking never travels alone.
  app.get("/api/calendars/policies", async () => readCalendarsPolicies());

  // "ALL" widens an earnings surface to full history; anything else (or absence) means the current
  // era — the suite's data_epoch, since earnings has no era column of its own.
  const isoDay = (v: unknown) => (typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v) ? v : null);
  const parseEarningsEra = (q: unknown): string | null => {
    const v = ((q ?? {}) as Record<string, unknown>)["era"];
    return v === "ALL" ? "ALL" : null;
  };
  const parseEarningsStrategy = (q: unknown): string | null => {
    const v = ((q ?? {}) as Record<string, unknown>)["strategy"];
    return typeof v === "string" && v !== "" ? v : null;
  };
  app.get("/api/earnings", async (req) =>
    readEarnings(
      config,
      { trades: parsePage(req.query, "trades"), reviews: parsePage(req.query, "reviews") },
      parseEarningsEra(req.query),
      parseDateRange(req.query),
      parseEarningsStrategy(req.query),
    ),
  );
  // The today tab in one read: one window and era behind every card (`readEarningsToday`).
  app.get("/api/earnings/today", async (req) => {
    const q = (req.query ?? {}) as Record<string, unknown>;
    const day = q["day"];
    return readEarningsToday(
      config,
      {
        range: typeof q["range"] === "string" ? q["range"] : undefined,
        day: isoDate(day),
        era: parseEarningsEra(q),
      },
      await readMarketHolidays(),
    );
  });
  // The history tab in one read: the closed trades of a range, narrowed (`readEarningsClosed`).
  app.get("/api/earnings/closed", async (req) => {
    const q = (req.query ?? {}) as Record<string, unknown>;
    const text = (k: string) => (typeof q[k] === "string" && q[k] !== "" ? (q[k] as string) : null);
    const offset = Number(q["offset"]);
    return readEarningsClosed(
      config,
      {
        era: parseEarningsEra(q),
        range: parseDateRange(q),
        strategy: text("strategy"),
        symbol: text("symbol"),
        // "none" asks for the trades that recorded no reason.
        reason: text("reason") === "none" ? "" : text("reason"),
        sort: EARNINGS_REPORT_SORTS.find((s) => s === q["sort"]) ?? "newest",
        offset: Number.isInteger(offset) && offset > 0 ? offset : 0,
        at: text("at"),
      },
      await readMarketHolidays(),
    );
  });
  app.get<{ Params: { id: string } }>("/api/earnings/trade/:id", async (req, reply) => {
    const t = readEarningsTrade(config, req.params.id, await readMarketHolidays());
    return t ?? reply.code(404).send({ error: "no such trade" });
  });
  // The positions tab: what is held now, narrowed to a name or a strategy; and one open trade opened up.
  app.get("/api/earnings/positions", async (req) => {
    const q = (req.query ?? {}) as Record<string, unknown>;
    const text = (k: string) => (typeof q[k] === "string" && q[k] !== "" ? (q[k] as string) : null);
    return readEarningsPositions(config, { symbol: text("symbol"), strategy: text("strategy") }, await readMarketHolidays());
  });
  app.get<{ Params: { id: string } }>("/api/earnings/position/:id", async (req, reply) => {
    const t = readEarningsPosition(config, req.params.id, await readMarketHolidays());
    return t ?? reply.code(404).send({ error: "no such open trade" });
  });
  // The decisions tab: the exits the loop saw in a range and what held them; and one trade's session, step by step.
  app.get("/api/earnings/decisions", async (req) => {
    const q = (req.query ?? {}) as Record<string, unknown>;
    return readEarningsDecisions(
      config,
      {
        span: (["week", "month", "year", "all"] as const).find((s) => s === q["span"]) ?? "day",
        day: isoDay(q["day"]),
        symbol: typeof q["symbol"] === "string" && q["symbol"] !== "" ? q["symbol"] : null,
        era: parseEarningsEra(q),
      },
      await readMarketHolidays(),
    );
  });
  app.get<{ Params: { id: string } }>("/api/earnings/decision/:id", async (req, reply) => {
    const day = isoDay(((req.query ?? {}) as Record<string, unknown>)["day"]);
    const t = readEarningsDecision(config, req.params.id, day, await readMarketHolidays());
    return t ?? reply.code(404).send({ error: "no exit seen on that trade" });
  });
  // The screening tab: this morning's scan of the names reporting soon, and what one session reviewed.
  app.get("/api/earnings/screening", async (req) => {
    const q = (req.query ?? {}) as Record<string, unknown>;
    return readEarningsScreening(config, { day: isoDay(q["day"]), era: parseEarningsEra(req.query) }, await readMarketHolidays());
  });
  // The performance tab: the verdict's shares beside each arm's own record; `flagged=1` counts the flagged trades.
  app.get("/api/earnings/record", async (req) =>
    readEarningsRecord(config, {
      era: parseEarningsEra(req.query),
      flagged: ((req.query ?? {}) as Record<string, unknown>)["flagged"] === "1",
    }),
  );
  // One arm's own page. A name of a shape no arm has is no arm.
  app.get<{ Params: { name: string } }>("/api/earnings/arm/:name", async (req, reply) => {
    if (!/^[A-Za-z0-9:._-]{1,80}$/.test(req.params.name)) return reply.code(404).send({ error: "no such arm" });
    return readEarningsArm(
      config,
      req.params.name,
      { era: parseEarningsEra(req.query), flagged: ((req.query ?? {}) as Record<string, unknown>)["flagged"] === "1" },
      await readMarketHolidays(),
    );
  });
  // The costs tab: what fees, settlement fees and slippage took from the closed paper trades.
  app.get("/api/earnings/costs", async (req) => readEarningsCosts(config, parseEarningsEra(req.query)));
  // The help tab: the rules as the settings file has them now, so it takes no era.
  app.get("/api/earnings/guide", async () => readEarningsGuide(config));
  // Open positions as the managed loop sees them: latest mark, and whether the loop is alive.
  app.get("/api/earnings/live", async (req) => readEarningsLive(config, parseMode(req.query)));
  app.get("/api/gex", async (req) => readGex(config, parsePage(req.query)));
  app.get("/api/gex/symbols", async () => ({ symbols: gexSymbols(config) }));
  app.get("/api/gex/profile/:symbol", async (req, reply) => {
    const { symbol } = req.params as { symbol: string };
    const wanted = symbol.toUpperCase();
    // Only symbols the recorder is still writing. `buildGexProfile` deliberately falls back to the
    // most recent PAST expiration so a weekend still shows Friday's profile; for a symbol the suite retired
    // weeks ago that fallback computes a gamma profile off a dead chain and returns it as a claim
    // about now. The shared stream cache still holds 34 such underlyings from other modules.
    if (!gexSymbols(config).includes(wanted)) {
      return reply.code(404).send({ error: `no recorded GEX for ${wanted}` });
    }
    return buildGexProfile(config, wanted);
  });
  // The experimental GEX panel (`/gexpanel`): SPX only, the one symbol the recorder writes.
  app.get("/api/gex/panel", async (_req, reply) => {
    if (!gexSymbols(config).includes("SPX")) return reply.code(404).send({ error: "no recorded GEX for SPX" });
    return buildGexPanel(config, "SPX");
  });
  app.get<{ Querystring: { source?: string; limit?: string } }>("/api/logs", async (req) => {
    const limit = Math.min(Math.max(Number.parseInt(req.query.limit ?? "", 10) || 50, 1), 1000);
    return { lines: readLogTail(config, limit, req.query.source || undefined, await getFeatures()) };
  });
  app.get("/api/system", async () => readSystemPanel(config));
}

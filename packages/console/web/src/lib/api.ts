import { loginKey, ofLogin, sameLogin, useLadderLogin } from "./ladderLogin";
import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { sessionHolidaysFor } from "./marketProfile";
import { pageReads } from "./pageReads";
import type {
  AttemptDaysPayload,
  AlertDaemonHealth,
  AutomationsReadiness,
  EarningsHistoryPayload,
  MarketHolidaysPayload,
  UniverseAgePayload,
  ArmSettingsResult,
  ProfileBarsPayload,
  ArmCostsPayload,
  EquityPayload,
  ExternalReportsPayload,
  ContangoMetrics,
  ContangoHistory,
  ContangoPayload,
  BridgedResult,
  LadderDay,
  LadderChanges,
  LadderCosts,
  LadderDecisions,
  LadderArms,
  LadderGuide,
  LadderHeld,
  LadderLiveArms,
  LadderLiveChanges,
  LadderLiveCosts,
  LadderLiveDay,
  LadderLiveDecisions,
  LadderLiveHeld,
  LadderSold,
  LadderSoldPath,
  LadderLivePayload,
  LadderLiveStatus,
  LadderPayload,
  LadderStatus,
  LadderLivePerformance,
  LadderPerformance,
  WeeklyputCycles,
  WeeklyputHistory,
  WeeklyputPayload,
  WeeklyputStatus,
  WeeklyputSummary,
  AutomationsHistory,
  AutomationsPayload,
  AutomationGroupsResult,
  GroupsChange,
  GroupsCheckResult,
  AutomationRetireResult,
  GroupBudgetFromBacktest,
  GroupsEditView,
  BuilderBacktestResult,
  BuilderDraftResult,
  BuilderResult,
  BuilderRunCard,
  BuilderRuns,
  GridActionResult,
  GridResult,
  Grids,
  IdeaActionResult,
  IdeaSearch,
  IdeaSearches,
  BuilderSaveResult,
  VariantActionResult,
  VariantBatch,
  VariantBatches,
  BuilderReferenceResult,
  AutomationEntries,
  AutomationConditions,
  AutomationReading,
  AutomationsReadings,
  AheadModule,
  ArmBacktestReading,
  Scorecard,
  SessionsAhead,
  AutomationsEntries,
  AutomationsDay,
  AutomationsClosed,
  AutomationsDecided,
  AutomationDecidedOne,
  AutomationDecidedRule,
  AutomationsOpen,
  AutomationTrade,
  ChangesModule,
  ModuleChanges,
  AutomationsGroupsRead,
  BuilderSchemaResult,
  BuilderPayoff,
  BuilderStrategyResult,
  BuilderEntryResult,
  BuilderToday,
  AutomationsPerformance,
  CurveEquity,
  OverviewPayload,
  StatusPayload,
  MeicEnding,
  MeicPayload,
  MeicSummarySlice,
  FliesPayload,
  EarningsArm,
  EarningsChanges,
  EarningsPositionDetail,
  EarningsPositions,
  EarningsScreenCounts,
  EarningsScreening,
  EarningsCosts,
  EarningsDecisions,
  EarningsGuide,
  EarningsDecisionDetail,
  EarningsRecord,
  EarningsReport,
  EarningsClosed,
  EarningsToday,
  EarningsTradeDetail,
  EarningsPayload,
  GexPayload,
  Paged,
  TradingMode,
  TtWatchlistIndex,
  TtWatchlistPayload,
  TtWatchlistRow,
  ReviewPayload,
  MorningPayload,
  TechnicalsChartPayload,
  TechnicalsWatchlist,
  EarningsCalendarPayload,
  SignalBoardPayload,
  SkatePayload,
  SkateRecordPayload,
  IncomeList,
  IncomeListPayload,
  CreditSpreadPayload,
  DebitSpreadPayload,
  JadeLizardPayload,
  ValuationPayload,
  TimeSpreadsPayload,
  PmccPayload,
  PmccCycleRow,
  PmccHistory,
  PmccMeta,
  PmccAssignment,
  PmccBridged,
  PmccTracker,
  PmccTrackerIndexRow,
  PmccWeeklyRow,
  CurvePayload,
  CurveCycleRow,
  CurveHistory,
  CurveMeta,
  BwbPayload,
  BwbCycleRow,
  BwbHistory,
  BwbMeta,
  CalendarsPayload,
  CalendarsPoliciesPayload,
  CalendarsPosition,
  CalendarsWeekRow,
  CalendarsWeeks,
  DeskPayload,
  FuturesTickerPayload,
  SystemDataPayload,
  SystemEnvironmentPayload,
  TapePayload,
  SystemHealthPayload,
  SystemLogSource,
  SystemModulesPayload,
  SystemSupervisorPayload,
  VersionPayload,
  HelpIndexPayload,
  HelpPagePayload,
} from "@console/shared";

/** GET a JSON payload; a non-2xx answer throws `<url>: HTTP <status>`. The one place a query body reads the
 *  server. A read already made for this page while its link was pointed at is used (`pageReads.ts`). */
export async function getJson<T>(url: string): Promise<T> {
  if (typeof window !== "undefined") {
    const early = pageReads.take(url, window.location.pathname, window.location.search !== "", Date.now());
    if (early !== null) return (await early) as T;
  }
  return readJson<T>(url);
}

/** The request itself, always sent. */
export async function readJson<T>(url: string): Promise<T> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url}: HTTP ${res.status}`);
  return (await res.json()) as T;
}

/**
 * `getJson` for a read whose failure the page explains: a non-2xx answer throws the body's own
 * `error` where it carries one (a bridge's "timed out after 45 s"), else `<url>: HTTP <status>`.
 */
export async function getJsonWithReason<T>(url: string): Promise<T> {
  const res = await fetch(url);
  if (res.ok) return (await res.json()) as T;
  let reason: unknown;
  try {
    reason = ((await res.json()) as Record<string, unknown>)["error"];
  } catch {
    reason = undefined;
  }
  throw new Error(typeof reason === "string" && reason !== "" ? reason : `${url}: HTTP ${res.status}`);
}

let csrfToken: string | null = null;

export async function getCsrf(): Promise<string> {
  if (csrfToken !== null) return csrfToken;
  const { token } = await getJson<{ token: string }>("/api/csrf");
  csrfToken = token;
  return token;
}

/** The server's words when it refuses a token (`security.ts`). */
export const CSRF_REFUSED = "missing or invalid csrf token";

/**
 * A write with the page's CSRF token. The server makes a new token each time it starts, so a page left
 * open across a console restart holds a stale one and every write from it is refused. On that refusal,
 * and only that one, the token is fetched again and the request sent once more. That retry is safe: the
 * server refuses a bad token in its request hook, before any route runs, so the first request wrote
 * nothing. Any other answer, a failure included, is returned as it came.
 */
export async function csrfFetch(url: string, init: RequestInit = {}): Promise<Response> {
  const send = async () =>
    fetch(url, { ...init, headers: { ...(init.headers as Record<string, string> | undefined), "x-csrf-token": await getCsrf() } });
  pageReads.drop();
  const res = await send();
  // Again once it has landed: a read made meanwhile may be from before it.
  pageReads.drop();
  if (res.status !== 403) return res;
  const body = (await res
    .clone()
    .json()
    .catch(() => ({}))) as { error?: unknown };
  if (body.error !== CSRF_REFUSED) return res;
  csrfToken = null;
  const again = await send();
  pageReads.drop();
  return again;
}

export async function mutateJson<T>(url: string, method: "POST" | "DELETE", body?: unknown): Promise<T> {
  const res = await csrfFetch(url, {
    method,
    headers: body !== undefined ? { "content-type": "application/json" } : {},
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error(`${url}: HTTP ${res.status}`);
  return (await res.json()) as T;
}

export function useStatus() {
  return useQuery<StatusPayload>({
    queryKey: ["status"],
    queryFn: () => getJson<StatusPayload>("/api/status"),
    refetchInterval: 5_000,
  });
}

/** The flies order-alert daemon's health, off `/api/system`; null where the daemon is not configured. */
export function useAlertDaemon() {
  return useQuery<AlertDaemonHealth | null>({
    queryKey: ["system", "alert-daemon"],
    queryFn: async () => (await getJson<{ alertDaemon: AlertDaemonHealth | null }>("/api/system")).alertDaemon,
    refetchInterval: 60_000,
  });
}

/** The installed version and the cached release check. Polling asks only the console: the server
 *  asks GitHub at most every six hours, in the background, so the first answer lands a poll later. */
/** The stock universe's build and watchlist sync, judged; a daily job, so a slow poll. */
export function useUniverseAge() {
  return useQuery<UniverseAgePayload>({
    queryKey: ["universe-age"],
    queryFn: () => getJson<UniverseAgePayload>("/api/universe/age"),
    refetchInterval: 300_000,
  });
}

export function useVersion() {
  return useQuery<VersionPayload>({
    queryKey: ["version"],
    queryFn: () => getJson<VersionPayload>("/api/version"),
    refetchInterval: 60_000,
  });
}

/** The Help page's guide index. The files change only with the checkout, so no polling. */
export function useHelpIndex() {
  return useQuery<HelpIndexPayload>({
    queryKey: ["help", "index"],
    queryFn: () => getJson<HelpIndexPayload>("/api/help/index"),
    staleTime: 60_000,
  });
}

export function useHelpPage(slug: string | null) {
  return useQuery<HelpPagePayload>({
    queryKey: ["help", "page", slug],
    queryFn: () => getJson<HelpPagePayload>(`/api/help/page/${encodeURIComponent(slug ?? "")}`),
    enabled: slug !== null,
    staleTime: 60_000,
    retry: false,
  });
}

export function useOverview() {
  return useQuery<OverviewPayload>({
    queryKey: ["overview"],
    queryFn: () => getJson<OverviewPayload>("/api/overview"),
    refetchInterval: 15_000,
  });
}

/** The suite matrix (liveness, exposure, entries, evidence clock, EOD) the top bar's problem list
 *  read -- same cadence as the per-module dashboards, since it composes their own readers. */
export function useDesk() {
  return useQuery<DeskPayload>({
    queryKey: ["desk"],
    queryFn: () => getJson<DeskPayload>("/api/desk"),
    refetchInterval: 15_000,
  });
}

export function useReview(session?: string) {
  return useQuery<ReviewPayload>({
    queryKey: ["review", session ?? "latest"],
    queryFn: () => getJson<ReviewPayload>(`/api/review${session ? `?session=${session}` : ""}`),
    // The fact set changes twice a day, not continuously — polling it hard would be noise.
    refetchInterval: 60_000,
  });
}

/** Which contract each futures-ticker product is today. The map changes once a day at most; the
 *  prices are on the quote socket, so this only needs to notice a roll. */
export function useFuturesTicker() {
  return useQuery<FuturesTickerPayload>({
    queryKey: ["futures-ticker"],
    queryFn: () => getJson<FuturesTickerPayload>("/api/futures-ticker"),
    refetchInterval: 300_000,
  });
}

/** The status bar's scrolling tape: the streamer's symbols, priced from its cache, and the tape's speed. */
export function useTape() {
  return useQuery<TapePayload>({
    queryKey: ["tape"],
    queryFn: () => getJson<TapePayload>("/api/tape"),
    refetchInterval: 5_000,
  });
}

/** The System page, one query per tab at the cadence its data changes. */
export function useSystemHealth() {
  return useQuery<SystemHealthPayload>({
    queryKey: ["system", "health"],
    queryFn: () => getJson<SystemHealthPayload>("/api/system/health"),
    refetchInterval: 10_000,
  });
}

export function useSystemSupervisor() {
  return useQuery<SystemSupervisorPayload>({
    queryKey: ["system", "supervisor"],
    queryFn: () => getJson<SystemSupervisorPayload>("/api/system/supervisor"),
    refetchInterval: 5_000,
  });
}

export function useSystemModules() {
  return useQuery<SystemModulesPayload>({
    queryKey: ["system", "modules"],
    queryFn: () => getJson<SystemModulesPayload>("/api/system/modules"),
    refetchInterval: 15_000,
  });
}

export function useSystemData() {
  return useQuery<SystemDataPayload>({
    queryKey: ["system", "data"],
    queryFn: () => getJson<SystemDataPayload>("/api/system/data"),
    refetchInterval: 30_000,
  });
}

export function useSystemEnvironment() {
  return useQuery<SystemEnvironmentPayload>({
    queryKey: ["system", "environment"],
    queryFn: () => getJson<SystemEnvironmentPayload>("/api/system/environment"),
    refetchInterval: 60_000,
  });
}

export function useLogSources() {
  return useQuery<{ sources: SystemLogSource[] }>({
    queryKey: ["system", "log-sources"],
    queryFn: () => getJson<{ sources: SystemLogSource[] }>("/api/system/log-sources"),
    refetchInterval: 300_000,
  });
}

export interface LogLine {
  source: string;
  level: string;
  ts: string | null;
  text: string;
}

/** One log, or (no source) the merged view of watchdog, notify and the trading loops. */
export function useLogs(source: string | null, limit: number) {
  const qs = new URLSearchParams({ limit: String(limit), ...(source !== null ? { source } : {}) });
  return useQuery<{ lines: LogLine[] }>({
    queryKey: ["logs", source ?? "merged", limit],
    queryFn: () => getJson<{ lines: LogLine[] }>(`/api/logs?${qs.toString()}`),
    refetchInterval: 10_000,
  });
}

export function useExternalReports() {
  return useQuery<ExternalReportsPayload>({
    queryKey: ["external-reports"],
    queryFn: () => getJson<ExternalReportsPayload>("/api/external-reports"),
    // Files a person's own script writes a few times a day at most.
    refetchInterval: 60_000,
  });
}

export function useMorningReport(session?: string) {
  return useQuery<MorningPayload>({
    queryKey: ["morning", session ?? "latest"],
    queryFn: () => getJson<MorningPayload>(`/api/morning${session ? `?session=${session}` : ""}`),
    // The pack is written once before the open (the narrative may land a little later) — a minute
    // is already far finer than the data.
    refetchInterval: 60_000,
  });
}

/** The market's holidays and early closes, last year to next (core's calendar). A failed calendar is
 *  asked again within a minute; a good one every six hours. */
export function useMarketHolidays(enabled = true) {
  return useQuery<MarketHolidaysPayload>({
    queryKey: ["market-holidays"],
    enabled,
    queryFn: () => getJson<MarketHolidaysPayload>("/api/charts/market-holidays"),
    staleTime: 6 * 3_600_000,
    refetchInterval: (query) => (query.state.data?.available === true ? 6 * 3_600_000 : 60_000),
  });
}

/** Every MEIC arm's entry checks for each day between two, for the ten-session strips. */
export function useMeicAttemptDays(mode: TradingMode, from: string | null, to: string | null) {
  return useQuery<AttemptDaysPayload>({
    queryKey: ["meic", "attempt-days", mode, from, to],
    enabled: from !== null && to !== null,
    queryFn: () => getJson<AttemptDaysPayload>(`/api/meic/attempts/days?mode=${mode}&from=${from ?? ""}&to=${to ?? ""}`),
    refetchInterval: 60_000,
  });
}

/** The market holidays a symbol's live bars make no session on (`sessionHolidaysFor`). */
export function useSessionHolidays(symbol: string): ReadonlySet<string> {
  const q = useMarketHolidays(!symbol.startsWith("/"));
  return useMemo(() => sessionHolidaysFor(symbol, q.data), [symbol, q.data]);
}

/** The recorded profile bars: one symbol's newest `sessions` sessions, 5-minute bars, regular hours (the
 *  sessions panel) or extended (the intraday chart's untested POCs). An empty symbol fetches nothing. */
export function useProfileBars(symbol: string, sessions: number, hours: "regular" | "extended" = "regular") {
  return useQuery<ProfileBarsPayload>({
    queryKey: ["profile-bars", symbol, sessions, hours],
    enabled: symbol !== "",
    queryFn: () =>
      getJson<ProfileBarsPayload>(`/api/charts/profile-bars?symbol=${encodeURIComponent(symbol)}&sessions=${sessions}&hours=${hours}`),
    // The recorder writes once a day (17:15 ET); a viewer left open picks it up within the hour.
    refetchInterval: 3_600_000,
    placeholderData: (prev) => prev,
  });
}

export function useTechnicalsChart(symbol?: string) {
  return useQuery<TechnicalsChartPayload>({
    queryKey: ["technicals-chart", symbol ?? ""],
    queryFn: () => getJson<TechnicalsChartPayload>(`/api/technicals/chart${symbol ? `?symbol=${encodeURIComponent(symbol)}` : ""}`),
    // Written once a session by the report job.
    refetchInterval: 300_000,
  });
}

export function useIncomeList(list: IncomeList, day: string | null) {
  return useQuery<IncomeListPayload>({
    queryKey: ["income-list", list, day],
    queryFn: () => getJson<IncomeListPayload>(`/api/screeners/own/${list}${day ? `?day=${encodeURIComponent(day)}` : ""}`),
    // Built after the afternoon chains, and read again during the day where that is switched on.
    refetchInterval: 300_000,
  });
}

/** The fair-value file (technicals valuation, 2026-10-27): one DCF estimate a name a session. */
export function useValuation(day: string | null) {
  return useQuery<ValuationPayload>({
    queryKey: ["valuation", day],
    queryFn: () => getJson<ValuationPayload>(`/api/screeners/valuation${day ? `?day=${encodeURIComponent(day)}` : ""}`),
    // Built once a session, in the morning after the statements landing.
    refetchInterval: 300_000,
  });
}

/** The time-spread scanner's day (scripts/fetch_time_spreads.py): no tested edge. */
export function useTimeSpreads(day: string | null) {
  return useQuery<TimeSpreadsPayload>({
    queryKey: ["time-spreads", day],
    queryFn: () => getJson<TimeSpreadsPayload>(`/api/screeners/time-spreads${day ? `?day=${encodeURIComponent(day)}` : ""}`),
    // Scanned about 10:30 ET, or on demand.
    refetchInterval: 300_000,
  });
}

/** Our credit-spread list (income-lists version 2), from the same file as the two above. */
export function useCreditSpreadList(day: string | null) {
  return useQuery<CreditSpreadPayload>({
    queryKey: ["income-list", "credit-spreads", day],
    queryFn: () => getJson<CreditSpreadPayload>(`/api/screeners/own/credit-spreads${day ? `?day=${encodeURIComponent(day)}` : ""}`),
    refetchInterval: 300_000,
  });
}

export function useEarningsCalendar(day: string | null) {
  return useQuery<EarningsCalendarPayload>({
    queryKey: ["earnings-calendar", day ?? "latest"],
    queryFn: () => getJson<EarningsCalendarPayload>(`/api/screeners/earnings${day ? `?day=${day}` : ""}`),
    // Written twice an evening (19:10 and a late pass); nothing changes in between.
    refetchInterval: 600_000,
  });
}

/** One calendar name's past reports, fetched when its row's chart is shown. Rebuilt once an evening. */
export function useEarningsHistory(symbol: string) {
  return useQuery<EarningsHistoryPayload>({
    queryKey: ["earnings-history", symbol],
    queryFn: () => getJson<EarningsHistoryPayload>(`/api/screeners/earnings-history/${encodeURIComponent(symbol)}`),
    staleTime: 900_000,
  });
}

export function useSignalBoard(day: string | null) {
  return useQuery<SignalBoardPayload>({
    queryKey: ["signal-board", day ?? "latest"],
    queryFn: () => getJson<SignalBoardPayload>(`/api/screeners/board${day ? `?day=${day}` : ""}`),
    // Written once a morning.
    refetchInterval: 900_000,
  });
}

export function useSkate(day: string | null, enabled = true) {
  return useQuery<SkatePayload>({
    enabled,
    queryKey: ["skate", day ?? "latest"],
    queryFn: () => getJson<SkatePayload>(`/api/screeners/skate${day ? `?day=${encodeURIComponent(day)}` : ""}`),
    // Two runs a session (12:00 and 15:05 ET).
    refetchInterval: 300_000,
  });
}

export function useSkateRecord() {
  return useQuery<SkateRecordPayload>({
    queryKey: ["skate-record"],
    queryFn: () => getJson<SkateRecordPayload>("/api/screeners/skate/record"),
    // Written once a morning by the technicals-skate job.
    refetchInterval: 900_000,
  });
}

export function useSetupsWatchlist() {
  return useQuery<TechnicalsWatchlist>({
    queryKey: ["technicals-setups"],
    queryFn: () => getJson<TechnicalsWatchlist>("/api/technicals/setups"),
    // Written once a session by the report job, with the chart files.
    refetchInterval: 300_000,
  });
}

export interface MeicTradeQuery extends DateRangeQuery {
  /** null = the latest session, resolved server-side like every other Today card. */
  day: string | null;
  symbol: string | null;
  profile: string | null;
  era: string | null;
  outcome: string;
  /** `positions`: every trade the session held; `history`: the closed ones. */
  view: "positions" | "history";
  reason: string | null;
  /** How the condor ended; absent is every ending. */
  ending?: MeicEnding | null;
  search: string;
  limit: number;
  offset: number;
  /** A server-sorted column, as on PageState: the reader orders every match before paging. */
  sort?: string;
  dir?: "asc" | "desc";
}

export function useMeic(mode: TradingMode, q: MeicTradeQuery) {
  const params = new URLSearchParams({
    mode,
    outcome: q.outcome,
    view: q.view,
    search: q.search,
    limit: String(q.limit),
    offset: String(q.offset),
  });
  if (q.day !== null) params.set("date", q.day);
  if (q.symbol !== null) params.set("symbol", q.symbol);
  if (q.profile !== null) params.set("profile", q.profile);
  if (q.era !== null) params.set("era", q.era);
  if (q.reason !== null) params.set("reason", q.reason);
  if (q.ending != null) params.set("ending", q.ending);
  if (q.sort !== undefined) {
    params.set("sort", q.sort);
    params.set("dir", q.dir ?? "desc");
  }
  rangeParams(params, q);
  return useQuery<MeicPayload>({
    queryKey: [
      "meic",
      mode,
      q.view,
      q.day,
      q.from,
      q.to,
      q.symbol,
      q.profile,
      q.era,
      q.outcome,
      q.reason,
      q.ending,
      q.search,
      q.limit,
      q.offset,
      q.sort,
      q.dir,
    ],
    queryFn: () => getJson<MeicPayload>(`/api/meic?${params.toString()}`),
    refetchInterval: 15_000,
    // A page that briefly empties while the next one loads reads as "no
    // trades"; holding the previous page keeps paging visually continuous.
    placeholderData: (prev) => prev,
  });
}

export interface MeicSummaryQuery {
  mode: TradingMode;
  /** The page's symbol/arm/era scope (MeicScope), and the page's day for "day" range. */
  symbol: string | null;
  profile: string | null;
  era: string | null;
  day: string | null;
  /** The toolbar's range — the reader anchors each label the same way the analytics read does. */
  range: "day" | "week" | "month" | "year" | "all";
}

/** The summary slide's one read — one payload, one fetch, so the slide's cards cannot disagree. */
export function useMeicSummary(q: MeicSummaryQuery) {
  const params = new URLSearchParams({ mode: q.mode, range: q.range });
  if (q.symbol !== null) params.set("symbol", q.symbol);
  if (q.profile !== null) params.set("profile", q.profile);
  if (q.era !== null) params.set("era", q.era);
  if (q.day !== null) params.set("date", q.day);
  return useQuery<MeicSummarySlice>({
    queryKey: ["meic-summary", q.mode, q.symbol, q.profile, q.era, q.day, q.range],
    queryFn: () => getJson<MeicSummarySlice>(`/api/meic/summary?${params.toString()}`),
    refetchInterval: 30_000,
    // Same rule as the trade log above: a window that briefly empties mid-refetch must not read
    // as "no trades in this range".
    placeholderData: (prev) => prev,
  });
}

export interface FliesFilter {
  arm: string | null;
  date: string | null;
  /** null = every symbol in scope. Only meaningful with era "ALL" — the current era is SPX alone. */
  symbol: string | null;
  /** null = the module's current era (SPX from 2026-08-01); "ALL" = every era, a stated choice. */
  era: string | null;
}

export function fliesQuery(mode: TradingMode, filter: FliesFilter): string {
  const params = new URLSearchParams({ mode });
  if (filter.arm !== null) params.set("arm", filter.arm);
  if (filter.date !== null) params.set("date", filter.date);
  if (filter.symbol !== null) params.set("symbol", filter.symbol);
  if (filter.era !== null) params.set("era", filter.era);
  return params.toString();
}

/**
 * A history table's date range, both sides inclusive and either open (components/table/DateRange).
 * Optional on the filters that carry it, so a caller with no range control need not name one.
 */
export interface DateRangeQuery {
  from?: string | null;
  to?: string | null;
}

export const NO_DATE_RANGE: DateRangeQuery = {};

function rangeParams(params: URLSearchParams, r: DateRangeQuery): void {
  if (r.from != null) params.set("from", r.from);
  if (r.to != null) params.set("to", r.to);
}

export interface PageState {
  limit: number;
  offset: number;
  /** A server-sorted column (2026-10-16): the server orders the WHOLE result before paging it, so
   *  a sorted page is a slice of the sorted set, not one page re-ordered. Absent: the reader's own
   *  order. */
  sort?: string;
  dir?: "asc" | "desc";
}

export const FIRST_PAGE: PageState = { limit: 100, offset: 0 };
/** Mirrors the server's PAGE_SIZES; anything larger is clamped there. */
export const PAGE_SIZES = [50, 100, 200, 500] as const;

/** Serialize one table's page under its own prefix, so several can share an endpoint. */
function pageParams(params: URLSearchParams, prefix: string, page: PageState): void {
  const key = (k: string): string => (prefix === "" ? k : `${prefix}${k[0]!.toUpperCase()}${k.slice(1)}`);
  params.set(key("limit"), String(page.limit));
  params.set(key("offset"), String(page.offset));
  if (page.sort !== undefined) {
    params.set(key("sort"), page.sort);
    params.set(key("dir"), page.dir ?? "desc");
  }
}

export function useFlies(mode: TradingMode, filter: FliesFilter, books: PageState, positions: PageState) {
  const params = new URLSearchParams(fliesQuery(mode, filter));
  pageParams(params, "books", books);
  pageParams(params, "positions", positions);
  return useQuery<FliesPayload>({
    queryKey: ["flies", mode, filter, books, positions],
    queryFn: () => getJson<FliesPayload>(`/api/flies?${params.toString()}`),
    refetchInterval: 15_000,
    placeholderData: (prev) => prev,
  });
}

export interface FliesTradeLogRow {
  tradeDate: string;
  /** Full ISO entry timestamp with its market offset — rendered from the string, never via a Date. */
  entryTime: string | null;
  symbol: string;
  arm: string | null;
  entryMode: string | null;
  kind: string | null;
  side: string | null;
  center: number | null;
  /** Near wing, in points. */
  wingWidth: number | null;
  /** Far wing, only when the wing is BROKEN; null on a symmetric fly. */
  farWidth: number | null;
  window: string | null;
  quantity: number | null;
  /** Net entry price per share, signed: credit +, debit −. */
  price: number | null;
  /** Whole-position dollars, signed cash flow: entry + exit = gross; gross − fees − settlement = net. */
  entryCash: number | null;
  exitCash: number | null;
  exitKind: "closed" | "settled" | "expired" | null;
  gross: number | null;
  /** Trading fees — the fee TOTAL when `settlementFees` is null (the split was never recorded). */
  fees: number | null;
  settlementFees: number | null;
  /** Already inside gross — informational, never subtracted. */
  slippage: number | null;
  pnl: number | null;
  latencyMin: number | null;
  pinned: boolean;
}

/** Scope-wide totals for the log — every matching row, never the rendered page. */
export interface FliesTradeLogTotals {
  trades: number;
  sessions: number;
  netPnl: number;
  grossPnl: number;
  fees: number;
  settlementFees: number;
  slippage: number;
  /** How many of `trades` recorded slippage — the slippage sum covers only those. */
  slippageTrades: number;
}

export type FliesTradeLog = Paged<FliesTradeLogRow> & { totals: FliesTradeLogTotals };

export function useFliesTradeLog(
  mode: TradingMode,
  outcome: string,
  search: string,
  page: PageState,
  era: string | null = null,
  range: { from: string | null; to: string | null } = { from: null, to: null },
  arm: string | null = null,
) {
  const params = new URLSearchParams({ mode, outcome, search });
  if (era !== null) params.set("era", era);
  if (arm !== null) params.set("arm", arm);
  if (range.from !== null) params.set("from", range.from);
  if (range.to !== null) params.set("to", range.to);
  pageParams(params, "", page);
  return useQuery<FliesTradeLog>({
    queryKey: ["flies-tradelog", mode, outcome, search, page, era, range.from, range.to, arm],
    queryFn: () => getJson<FliesTradeLog>(`/api/flies/tradelog?${params.toString()}`),
    refetchInterval: 60_000,
    placeholderData: (prev) => prev,
  });
}

/** The filter selects' own options, narrowed to the same era as the data — an option that selects
 *  nothing reads as "nothing happened" rather than "not in this era". */
export interface FliesMeta {
  arms: string[];
  dates: string[];
  symbols: string[];
  eras: Array<{ era: string; label: string; trades: number }>;
  currentEra: string;
}

export function useFliesMeta(mode: TradingMode, era: string | null = null) {
  return useQuery<FliesMeta>({
    queryKey: ["flies-meta", mode, era],
    queryFn: () => getJson<FliesMeta>(`/api/flies/meta?mode=${mode}${era !== null ? `&era=${era}` : ""}`),
    staleTime: 300_000,
  });
}

/**
 * PMCC. No mode argument anywhere: the module is paper-only by construction, not by preference.
 */
/** `era`: null = the module's current era; "ALL" pools every era, a stated choice; or one era key.
 *  Only the arm comparison is era-scoped. */
export function usePmcc(era: string | null = null) {
  return useQuery<PmccPayload>({
    queryKey: ["pmcc", era],
    queryFn: () => getJson<PmccPayload>(`/api/pmcc${era === null ? "" : `?era=${encodeURIComponent(era)}`}`),
    // The loop marks every tick in session; 15s matches the other module dashboards.
    refetchInterval: 15_000,
    placeholderData: (prev) => prev,
  });
}

/**
 * One PMCC position, week by week (the tracker tab), bridged from the module's own analytics. A
 * position only changes when the loop marks or trades it, and the server answers an idle one from
 * memory, so a 30s poll is cheap.
 */
export function usePmccTracker(position: string | null) {
  return useQuery<PmccBridged<PmccTracker>>({
    queryKey: ["pmcc-tracker", position],
    queryFn: () => getJson<PmccBridged<PmccTracker>>(`/api/pmcc/tracker?position=${encodeURIComponent(position ?? "")}`),
    enabled: position !== null,
    refetchInterval: 30_000,
    placeholderData: (prev) => prev,
  });
}

export function usePmccTrackerIndex() {
  return useQuery<PmccBridged<PmccTrackerIndexRow[]>>({
    queryKey: ["pmcc-tracker-index"],
    queryFn: () => getJson<PmccBridged<PmccTrackerIndexRow[]>>("/api/pmcc/tracker/index"),
    refetchInterval: 60_000,
    placeholderData: (prev) => prev,
  });
}

/** The arms' weekly A/B: per (arm, symbol, ISO week), the change in net P&L. */
export function usePmccWeekly(era: string | null = null) {
  const q = era === null ? "" : `?era=${encodeURIComponent(era)}`;
  return useQuery<PmccBridged<PmccWeeklyRow[]>>({
    queryKey: ["pmcc-weekly", era],
    queryFn: () => getJson<PmccBridged<PmccWeeklyRow[]>>(`/api/pmcc/weekly${q}`),
    refetchInterval: 60_000,
    placeholderData: (prev) => prev,
  });
}

export interface PmccHistoryFilter extends DateRangeQuery {
  arm: string | null;
  symbol: string | null;
}

export function usePmccHistory(filter: PmccHistoryFilter, page: PageState) {
  const params = new URLSearchParams();
  if (filter.arm !== null) params.set("arm", filter.arm);
  if (filter.symbol !== null) params.set("symbol", filter.symbol);
  rangeParams(params, filter);
  pageParams(params, "", page);
  return useQuery<PmccHistory>({
    queryKey: ["pmcc-history", filter, page],
    queryFn: () => getJson<PmccHistory>(`/api/pmcc/history?${params.toString()}`),
    // A cycle closes a few times a week at most — polling it hard would be noise.
    refetchInterval: 60_000,
    placeholderData: (prev) => prev,
  });
}

export function usePmccMeta() {
  return useQuery<PmccMeta>({
    queryKey: ["pmcc-meta"],
    queryFn: () => getJson<PmccMeta>("/api/pmcc/meta"),
    staleTime: 300_000,
  });
}

/**
 * curve (VXX term-structure roll-yield harvest). No mode argument: paper-only by construction, the
 * same reasoning as pmcc's hook above.
 */
export function useCurve() {
  return useQuery<CurvePayload>({
    queryKey: ["curve"],
    queryFn: () => getJson<CurvePayload>("/api/curve"),
    refetchInterval: 15_000,
    placeholderData: (prev) => prev,
  });
}

export interface CurveHistoryFilter extends DateRangeQuery {
  arm: string | null;
  symbol: string | null;
}

export function useCurveHistory(filter: CurveHistoryFilter, page: PageState) {
  const params = new URLSearchParams();
  if (filter.arm !== null) params.set("arm", filter.arm);
  if (filter.symbol !== null) params.set("symbol", filter.symbol);
  rangeParams(params, filter);
  pageParams(params, "", page);
  return useQuery<CurveHistory>({
    queryKey: ["curve-history", filter, page],
    queryFn: () => getJson<CurveHistory>(`/api/curve/history?${params.toString()}`),
    refetchInterval: 60_000,
    placeholderData: (prev) => prev,
  });
}

export function useCurveMeta() {
  return useQuery<CurveMeta>({
    queryKey: ["curve-meta"],
    queryFn: () => getJson<CurveMeta>("/api/curve/meta"),
    staleTime: 300_000,
  });
}

/**
 * bwb (SPX daily-laddered put broken-wing butterfly / 1-3-2 add-on trigger experiment). Paper by
 * default; `live` reads the narrow live pilot's own ledger, and the payload says which book it is.
 */
export function useBwb(mode: TradingMode = "paper") {
  return useQuery<BwbPayload>({
    queryKey: ["bwb", mode],
    queryFn: () => getJson<BwbPayload>(`/api/bwb?mode=${mode}`),
    refetchInterval: 15_000,
    placeholderData: (prev) => prev,
  });
}

export interface BwbHistoryFilter extends DateRangeQuery {
  arm: string | null;
  symbol: string | null;
}

export function useBwbHistory(filter: BwbHistoryFilter, page: PageState, mode: TradingMode = "paper") {
  const params = new URLSearchParams();
  params.set("mode", mode);
  if (filter.arm !== null) params.set("arm", filter.arm);
  if (filter.symbol !== null) params.set("symbol", filter.symbol);
  rangeParams(params, filter);
  pageParams(params, "", page);
  return useQuery<BwbHistory>({
    queryKey: ["bwb-history", mode, filter, page],
    queryFn: () => getJson<BwbHistory>(`/api/bwb/history?${params.toString()}`),
    refetchInterval: 60_000,
    placeholderData: (prev) => prev,
  });
}

export function useBwbMeta(mode: TradingMode = "paper") {
  return useQuery<BwbMeta>({
    queryKey: ["bwb-meta", mode],
    queryFn: () => getJson<BwbMeta>(`/api/bwb/meta?mode=${mode}`),
    staleTime: 300_000,
  });
}

// ---- collapsed decision journal (curve/pmcc/bwb; readers/decisions.ts) ----

import type { DecisionsModule } from "@console/shared";
export type { DecisionsModule };

export interface DecisionRow {
  arm: string;
  symbol: string;
  reason: string;
  accepted: boolean;
  occurrences: number;
  detail: string | null;
}

export interface DecisionsPayload {
  module: DecisionsModule;
  mode: TradingMode;
  tradeDate: string | null;
  rows: DecisionRow[];
}

/** `mode` is honoured only by a module with a live book (bwb); the rest are paper-only routes. */
export function useDecisions(module: DecisionsModule, mode: TradingMode = "paper") {
  return useQuery<DecisionsPayload>({
    queryKey: ["decisions", module, mode],
    queryFn: () => getJson<DecisionsPayload>(`/api/${module}/decisions${mode === "live" ? "?mode=live" : ""}`),
    refetchInterval: 30_000,
  });
}

export interface PmccAssignmentRow extends PmccAssignment {
  positionId: string;
  symbol: string;
  assignedSession: string;
}

export function usePmccAssignments() {
  return useQuery<{ rows: PmccAssignmentRow[] }>({
    queryKey: ["pmcc-assignments"],
    queryFn: () => getJson<{ rows: PmccAssignmentRow[] }>("/api/pmcc/assignments"),
    refetchInterval: 60_000,
  });
}

export function useCalendars() {
  return useQuery<CalendarsPayload>({
    queryKey: ["calendars"],
    queryFn: () => getJson<CalendarsPayload>("/api/calendars"),
    // The loop marks every 30s in session; 15s matches the other module dashboards.
    refetchInterval: 15_000,
    placeholderData: (prev) => prev,
  });
}

export function useCalendarsWeeks(range: DateRangeQuery = NO_DATE_RANGE) {
  const params = new URLSearchParams();
  rangeParams(params, range);
  return useQuery<CalendarsWeeks>({
    queryKey: ["calendars-weeks", range.from, range.to],
    queryFn: () => getJson<CalendarsWeeks>(`/api/calendars/weeks?${params.toString()}`),
    // A week finishes once a week. Polling this hard would be noise.
    refetchInterval: 60_000,
    placeholderData: (prev) => prev,
  });
}

export function useCalendarsWeek(week: string | null) {
  return useQuery<{ rows: CalendarsPosition[] }>({
    queryKey: ["calendars-week", week],
    queryFn: () => getJson<{ rows: CalendarsPosition[] }>(`/api/calendars/week?week=${week ?? ""}`),
    enabled: week !== null,
    staleTime: 60_000,
  });
}

export function useCalendarsPolicies() {
  return useQuery<CalendarsPoliciesPayload>({
    queryKey: ["calendars-policies"],
    queryFn: () => getJson<CalendarsPoliciesPayload>("/api/calendars/policies"),
    // A replay over the whole mark path, memoised server-side; the answer only moves when a week
    // completes. Nothing here justifies a poll.
    staleTime: 300_000,
  });
}

/** Earnings' reviews a page at a time, with the ledger's integrity readings. */
export function useEarnings(reviews: PageState, era: string | null = null) {
  const params = new URLSearchParams();
  // The payload carries the closed trades too; the history tab reads them from `useEarningsClosed`.
  pageParams(params, "trades", { offset: 0, limit: 1 });
  pageParams(params, "reviews", reviews);
  if (era !== null) params.set("era", era);
  return useQuery<EarningsPayload>({
    queryKey: ["earnings", reviews, era],
    queryFn: () => getJson<EarningsPayload>(`/api/earnings?${params.toString()}`),
    refetchInterval: 30_000,
    placeholderData: (prev) => prev,
  });
}

export interface EarningsMark {
  markedAt: string | null;
  /** Per share, a debit to close positive. */
  exitDebit: number | null;
  /** Whole-position dollars to close, signed (a debit paid is −). */
  exitCash: number | null;
  unrealizedPnl: number | null;
  spot: number | null;
  source: string | null;
  maxLegSpreadPct: number | null;
}

export interface EarningsEvent {
  orderId: string;
  occurredAt: string | null;
  phase: string | null;
  action: string;
  reason: string;
  executed: boolean;
  gate: string | null;
}

export interface EarningsOpenPosition {
  orderId: string;
  symbol: string;
  strategy: string;
  expiration: string | null;
  /** Per share, signed (credit +, debit −). */
  entryCredit: number | null;
  /** Whole-position entry cash, signed. */
  entryCash: number | null;
  quantity: number | null;
  capitalAtRisk: number | null;
  openedAt: string | null;
  status: string | null;
  closeAttempts: number | null;
  maxUnrealizedPnl: number | null;
  minUnrealizedPnl: number | null;
  mark: EarningsMark | null;
  lastEvent: EarningsEvent | null;
}

export interface EarningsLivePayload {
  positions: EarningsOpenPosition[];
  events: EarningsEvent[];
  loop: {
    ranAt: string | null;
    phase: string | null;
    status: string | null;
    openPositions: number | null;
    marksWritten: number | null;
    actionsTaken: number | null;
    quotesFresh: number | null;
    quotesStale: number | null;
    openCapital: number | null;
    note: string | null;
  } | null;
  openCapital: number;
  generatedAt: string;
}

/** Open earnings positions and the managed loop's own vital signs. Polled at the loop's own
 *  cadence — a faster poll would only redraw the same minute's marks. */
/** Earnings' today tab in one read. `day` null is today, whatever it holds. */
export function useEarningsToday(q: { range: string; day: string | null; era: string | null }) {
  const params = new URLSearchParams({ range: q.range });
  if (q.day !== null) params.set("day", q.day);
  if (q.era !== null) params.set("era", q.era);
  return useQuery<EarningsToday>({
    queryKey: ["earnings-today", q.range, q.day, q.era],
    queryFn: () => getJson<EarningsToday>(`/api/earnings/today?${params.toString()}`),
    refetchInterval: 30_000,
    placeholderData: (prev) => prev,
  });
}

/** Earnings' changes tab: every arm under test against its original, and the ended trials. */
export function useEarningsChanges() {
  return useQuery<EarningsChanges>({
    queryKey: ["earnings-changes"],
    queryFn: () => getJson<EarningsChanges>("/api/earnings/changes"),
    refetchInterval: 60_000,
  });
}

/** Earnings' history tab in one read. `at` asks for the page holding that trade, whatever `offset` says. */
export function useEarningsClosed(q: {
  era: string | null;
  from: string | null;
  to: string | null;
  strategy: string | null;
  symbol: string | null;
  reason: string | null;
  sort: string;
  offset: number;
  at: string | null;
}) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(q)) if (v !== null) params.set(k, String(v));
  return useQuery<EarningsClosed>({
    queryKey: ["earnings-closed", params.toString()],
    queryFn: () => getJson<EarningsClosed>(`/api/earnings/closed?${params.toString()}`),
    refetchInterval: 60_000,
    placeholderData: (prev) => prev,
  });
}

/** Earnings' open trades, narrowed to a name or a strategy. */
export function useEarningsPositions(q: { symbol: string | null; strategy: string | null }) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(q)) if (v !== null) params.set(k, v);
  return useQuery<EarningsPositions>({
    queryKey: ["earnings-positions", params.toString()],
    queryFn: () => getJson<EarningsPositions>(`/api/earnings/positions?${params.toString()}`),
    refetchInterval: 30_000,
    placeholderData: (prev) => prev,
  });
}

/** Earnings' screening tab: this morning's scan, and one session's reviews. */
export function useEarningsScreening(q: { day: string | null; era: string | null }) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(q)) if (v !== null) params.set(k, v);
  return useQuery<EarningsScreening>({
    queryKey: ["earnings-screening", params.toString()],
    queryFn: () => getJson<EarningsScreening>(`/api/earnings/screening?${params.toString()}`),
    refetchInterval: 60_000,
    placeholderData: (prev) => prev,
  });
}

/** Earnings' help tab: its rules as the settings have them. They move when someone edits the file, not on a timer. */
export function useEarningsGuide() {
  return useQuery<EarningsGuide>({
    queryKey: ["earnings-guide"],
    queryFn: () => getJson<EarningsGuide>("/api/earnings/guide"),
    staleTime: 60_000,
  });
}

/** Earnings' decisions tab: the exits the loop saw in a range, what held them, and how it usually goes. */
export function useEarningsDecisions(q: { span: string | null; day: string | null; symbol: string | null; era: string | null }) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(q)) if (v !== null) params.set(k, v);
  return useQuery<EarningsDecisions>({
    queryKey: ["earnings-decisions", params.toString()],
    queryFn: () => getJson<EarningsDecisions>(`/api/earnings/decisions?${params.toString()}`),
    refetchInterval: 30_000,
    placeholderData: (prev) => prev,
  });
}

/** What costs took from the closed paper trades, by strategy. */
export function useEarningsCosts(era: string | null) {
  const qs = era === null ? "" : `?era=${encodeURIComponent(era)}`;
  return useQuery<EarningsCosts>({
    queryKey: ["earnings-costs", era ?? ""],
    queryFn: () => getJson<EarningsCosts>(`/api/earnings/costs${qs}`),
    refetchInterval: 120_000,
    placeholderData: (prev) => prev,
  });
}

/** One trade's session step by step, no later than `day`. */
export function useEarningsDecision(orderId: string, day: string | null) {
  return useQuery<EarningsDecisionDetail>({
    queryKey: ["earnings-decision", orderId, day ?? ""],
    queryFn: () =>
      getJson<EarningsDecisionDetail>(`/api/earnings/decision/${encodeURIComponent(orderId)}${day === null ? "" : `?day=${day}`}`),
    refetchInterval: 30_000,
  });
}

/** The module's own counts of what its screen did, over the era. A subprocess the server keeps for two minutes. */
export function useEarningsScreen(era: string | null) {
  return useQuery<EarningsScreenCounts>({
    queryKey: ["earnings-screen-counts", era ?? ""],
    queryFn: () => getJson<EarningsScreenCounts>(`/api/earnings/screen?mode=paper${era === null ? "" : `&era=${era}`}`),
    staleTime: 120_000,
    refetchInterval: 120_000,
  });
}

/** One open earnings trade opened up. */
export function useEarningsPosition(orderId: string) {
  return useQuery<EarningsPositionDetail>({
    queryKey: ["earnings-position", orderId],
    queryFn: () => getJson<EarningsPositionDetail>(`/api/earnings/position/${encodeURIComponent(orderId)}`),
    refetchInterval: 30_000,
  });
}

/** One earnings trade opened up: its path, legs and move. */
export function useEarningsTrade(orderId: string) {
  return useQuery<EarningsTradeDetail>({
    queryKey: ["earnings-trade", orderId],
    queryFn: () => getJson<EarningsTradeDetail>(`/api/earnings/trade/${encodeURIComponent(orderId)}`),
    refetchInterval: 60_000,
  });
}

export function useEarningsLive(mode: TradingMode = "paper") {
  return useQuery<EarningsLivePayload>({
    queryKey: ["earnings-live", mode],
    queryFn: () => getJson<EarningsLivePayload>(`/api/earnings/live?mode=${mode}`),
    refetchInterval: 60_000,
    placeholderData: (prev) => prev,
  });
}

export interface SymbolAnalysis {
  symbol: string;
  bars: Array<{ t: number; o: number; h: number; l: number; c: number; v: number }>;
  overlays: Record<string, Array<number | null>>;
  levels: Array<{ price: number; kind: "support" | "resistance"; touches: number }>;
  trend: { "1m": string | null; "6m": string | null };
}

export interface BlacklistRow {
  symbol: string;
  reason: string;
  addedAt: string;
}

export interface ChainEodStatus {
  latest: { tradeDate: string; symbols: number } | null;
  running: boolean;
}

export interface CollectorsPayload {
  dx: string;
  etDate: string;
  candles: {
    running: boolean;
    progress: { done: number; total: number } | null;
    lastResult: { warmed: number; failed: number; finishedAt: number } | null;
  };
  chain: {
    latest: { tradeDate: string; symbols: number } | null;
    running: boolean;
    progress: { done: number; total: number } | null;
    lastResult: { tradeDate: string; captured: number; skipped: number; finishedAt: number } | null;
  };
}

/**
 * The integrity block alone, for the strip that rides every tab.
 *
 * Separate from `useGex` because that one is gated to the history tab -- it pages the regime table,
 * and fetching 100 rows every ten seconds on tabs that do not show them would be waste. This asks
 * for `limit=1` (2.9KB against 21KB) and is always enabled, because a stale flip is exactly what a
 * reader of the CHART tab needs to know and that is the tab where the table is not wanted.
 */
export function useGexIntegrity() {
  return useQuery<GexPayload>({
    queryKey: ["gex-integrity"],
    queryFn: () => getJson<GexPayload>("/api/gex?limit=1"),
    refetchInterval: 30_000,
    placeholderData: (prev) => prev,
  });
}

export function useGex(enabled = true, page: PageState = FIRST_PAGE) {
  const params = new URLSearchParams();
  pageParams(params, "", page);
  return useQuery<GexPayload>({
    queryKey: ["gex", page],
    queryFn: () => getJson<GexPayload>(`/api/gex?${params.toString()}`),
    refetchInterval: 10_000,
    enabled,
    placeholderData: (prev) => prev,
  });
}

// ---- shared module performance (server/src/readers/performance.ts) ----
//
// Types live in @console/shared (types/performance.ts) -- server/src/readers/performance.ts's
// readModulePerformance is the source of truth both sides import against. Field names inside
// `reading` stay snake_case, matching core.metrics' own calibration_reading JSON verbatim
// (readModuleMetrics's own convention, kept through the bridge and the route) rather than a
// ~20-key hand mapping to camelCase.

export type {
  PerformanceModuleId,
  ModulePerformanceGroup,
  ExitReasonRow,
  HeldBackRow,
  MeasurementBreak,
  ExcursionPosition,
  ExcursionsDistribution,
  ExcursionsData,
  ExcursionsResult,
  ModulePerformanceResult,
} from "@console/shared";
import type { ArmStandingsResult, ModuleExcursionsResult, ModulePerformanceResult, PerformanceModuleId } from "@console/shared";
import type { LibraryBoard, LibraryUncoveredBoard } from "@console/shared";
import type {
  ArmsRiskResult,
  AttributionArmResult,
  AttributionTradeResult,
  ModuleAnalysisResult,
  PnlCalendarResult,
  PnlExcursion,
  PnlTrace,
  PortfolioReading,
  PortfolioSources,
  PnlTradesResult,
} from "@console/shared";

/** Every arm's net per session, for the Compare page's calendar tab (`GET /api/calendar`). */
export function usePnlCalendar(mode: TradingMode = "paper") {
  return useQuery<PnlCalendarResult>({
    queryKey: ["pnl-calendar", mode],
    queryFn: () => getJson<PnlCalendarResult>(`/api/calendar?mode=${mode}`),
    refetchInterval: 120_000,
    placeholderData: (prev) => prev,
  });
}

/** One arm's trades on one session, for the calendar's day drill (`GET /api/calendar/trades`). Fetched
 *  only once a row is opened; a closed day never moves, so it is not polled. */
export function usePnlTrades(module: string, session: string, tag: string, mode: TradingMode, enabled: boolean) {
  const q = new URLSearchParams({ module, session, tag, mode });
  return useQuery<PnlTradesResult>({
    queryKey: ["pnl-trades", module, session, tag, mode],
    queryFn: () => getJson<PnlTradesResult>(`/api/calendar/trades?${q.toString()}`),
    enabled,
    staleTime: 300_000,
  });
}

/** One closed position's excursion (`GET /api/calendar/excursion`), fetched when its row is opened.
 *  A closed position never changes, so it is never refetched. */
export function usePnlExcursion(module: string, position: string, mode: TradingMode) {
  const q = new URLSearchParams({ module, position, mode });
  return useQuery<PnlExcursion>({
    queryKey: ["pnl-excursion", module, position, mode],
    queryFn: () => getJson<PnlExcursion>(`/api/calendar/excursion?${q.toString()}`),
    staleTime: Infinity,
  });
}

/** One arm's Greek P&L attribution over the header's era (`GET /api/attribution`). The nightly job
 *  moves it, so it is read again every few minutes, not every poll. */
export function useArmAttribution(
  module: string,
  arm: string,
  era: string | null,
  mode: TradingMode,
  symbol: string | null = null,
  ready = true,
) {
  const q = new URLSearchParams({ module, arm, mode });
  if (era !== null) q.set("era", era);
  if (symbol !== null) q.set("symbol", symbol);
  return useQuery<AttributionArmResult>({
    queryKey: ["attribution", module, arm, era, mode, symbol],
    enabled: ready,
    queryFn: () => getJson<AttributionArmResult>(`/api/attribution?${q.toString()}`),
    staleTime: 120_000,
    refetchInterval: 300_000,
    placeholderData: (prev) => prev,
  });
}

/** One closed position's attribution with its steps (`GET /api/attribution/trade`), read when its
 *  card opens and never refetched: a closed trade does not change. */
export function useTradeAttribution(module: string, position: string, mode: TradingMode) {
  const q = new URLSearchParams({ module, position, mode });
  return useQuery<AttributionTradeResult>({
    queryKey: ["attribution-trade", module, position, mode],
    queryFn: () => getJson<AttributionTradeResult>(`/api/attribution/trade?${q.toString()}`),
    staleTime: Infinity,
  });
}

/** One closed position's entry and management trace (`GET /api/calendar/trace`), fetched when its row
 *  is opened, and never refetched. */
export function usePnlTrace(module: string, position: string, mode: TradingMode) {
  const q = new URLSearchParams({ module, position, mode });
  return useQuery<PnlTrace>({
    queryKey: ["pnl-trace", module, position, mode],
    queryFn: () => getJson<PnlTrace>(`/api/calendar/trace?${q.toString()}`),
    staleTime: Infinity,
  });
}

/** The portfolio tab's window: a first session or `shared`, a last session, the last N periods, and
 *  the other windows to read the same arms over. Each absent field is core's default. */
export interface PortfolioWindow {
  from?: string;
  to?: string;
  last?: number;
  compare?: "halves" | "before";
}

/** The chosen arms held together (`GET /api/portfolio`), for the Compare page's portfolio tab. */
export function usePortfolio(
  arms: string[],
  period: "day" | "week",
  weights: "equal_risk" | "booked",
  mode: TradingMode,
  win: PortfolioWindow = {},
) {
  const q = new URLSearchParams({ arms: arms.join(","), period, weights, mode });
  for (const [k, v] of Object.entries(win)) if (v !== undefined) q.set(k, String(v));
  return useQuery<PortfolioReading>({
    queryKey: ["portfolio", q.toString()],
    queryFn: () => getJson<PortfolioReading>(`/api/portfolio?${q.toString()}`),
    enabled: arms.length > 0,
    refetchInterval: 300_000,
    placeholderData: (prev) => prev,
  });
}

/** The backtest results the portfolio tab can hold beside paper arms (`GET /api/portfolio/backtests`). */
export function usePortfolioSources() {
  return useQuery<PortfolioSources>({
    queryKey: ["portfolio-sources"],
    queryFn: () => getJson<PortfolioSources>("/api/portfolio/backtests"),
    staleTime: 600_000,
  });
}

/** Every arm of every module's analysis row, for the Compare page's risk tab (`GET /api/analysis`). */
export function useArmsRisk(mode: TradingMode = "paper") {
  return useQuery<ArmsRiskResult>({
    queryKey: ["arms-risk", mode],
    queryFn: () => getJson<ArmsRiskResult>(`/api/analysis?mode=${mode}`),
    refetchInterval: 120_000,
    placeholderData: (prev) => prev,
  });
}
import type { OpeningRangePayload, RegimeCutsModule, RegimeCutsPayload, TradeReportPayload } from "@console/shared";

/** One module's strategy analysis per arm (`GET /api/analysis/:module`), over the same ledger and
 * window as `useModulePerformance`. Polled slower: it moves only when a trade closes. */
export function useModuleAnalysis(module: PerformanceModuleId, era: "current" | "ALL" = "current", mode: TradingMode = "paper") {
  return useQuery<ModuleAnalysisResult>({
    queryKey: ["analysis", module, era, mode],
    queryFn: () => getJson<ModuleAnalysisResult>(`/api/analysis/${module}?era=${era}&mode=${mode}`),
    refetchInterval: 120_000,
    placeholderData: (prev) => prev,
  });
}

/** One module's calibration reading, exit reasons and measurement breaks in one
 * request (`GET /api/performance/:module`). `era="current"` (the default) bounds to the suite's own
 * data_epoch, matching every other era-scoped surface's default (`readers/meic.ts::CURRENT_ERA`,
 * ...); `era="ALL"` pools every session on file. */
export function useModulePerformance(module: PerformanceModuleId, era: "current" | "ALL" = "current", mode: TradingMode = "paper") {
  return useQuery<ModulePerformanceResult>({
    queryKey: ["performance", module, era, mode],
    queryFn: () => getJson<ModulePerformanceResult>(`/api/performance/${module}?era=${era}&mode=${mode}`),
    refetchInterval: 60_000,
    placeholderData: (prev) => prev,
  });
}

/** One module's excursions and each one's net (`GET /api/performance/:module/excursions`), over
 * `useModulePerformance`'s current window: megabytes for a large ledger, so asked for only once `enabled`.
 * `arm` narrows it to what that arm's page draws. No earlier arm's answer stands in while one loads. */
export function useModuleExcursions(module: PerformanceModuleId, mode: TradingMode, arm: string | null, enabled = true) {
  return useQuery<ModuleExcursionsResult>({
    queryKey: ["excursions", module, mode, arm],
    queryFn: () =>
      getJson<ModuleExcursionsResult>(
        `/api/performance/${module}/excursions?era=current&mode=${mode}${arm === null ? "" : `&arm=${encodeURIComponent(arm)}`}`,
      ),
    enabled,
    refetchInterval: 120_000,
  });
}

/** Each arm's standing by tag (`GET /api/performance/:module/standings`), over every era. */
export function useArmStandingsRead(module: PerformanceModuleId, mode: TradingMode) {
  return useQuery<ArmStandingsResult>({
    queryKey: ["arm-standings", module, mode],
    queryFn: () => getJson<ArmStandingsResult>(`/api/performance/${module}/standings?mode=${mode}`),
    refetchInterval: 60_000,
    placeholderData: (prev) => prev,
  });
}

/** The regime-cuts artifact for one module (`GET /api/<module>/regime-cuts[?session=]`): the
 * module's own nightly per-arm x per-regime cut, rendered without recomputation. `session`
 * null = the latest artifact. Polled slowly: the file changes once a day. */
/** The 09:30-10:00 window for one session. Polls faster than the artifact readers because it is
 *  live during the half-hour it describes, and settles the moment the entry window opens. */
export function useOpeningRange(session: string | null = null) {
  const qs = session === null ? "" : `?session=${encodeURIComponent(session)}`;
  return useQuery<OpeningRangePayload>({
    queryKey: ["opening-range", session],
    queryFn: () => getJson<OpeningRangePayload>(`/api/flies/opening-range${qs}`),
    refetchInterval: 60_000,
    placeholderData: (prev) => prev,
  });
}

/** Earnings' performance tab: each strategy's verdict beside its own record; `flagged` counts the flagged trades. */
export function useEarningsRecord(q: { era: string | null; flagged: boolean }) {
  const params = new URLSearchParams();
  if (q.era !== null) params.set("era", q.era);
  if (q.flagged) params.set("flagged", "1");
  return useQuery<EarningsRecord>({
    queryKey: ["earnings-record", params.toString()],
    queryFn: () => getJson<EarningsRecord>(`/api/earnings/record?${params.toString()}`),
    refetchInterval: 120_000,
    placeholderData: (prev) => prev,
  });
}

/** One earnings arm's own page. Polled as often as the positions tab: it carries what the arm holds now. */
export function useEarningsArm(name: string, q: { era: string | null; flagged: boolean }) {
  const params = new URLSearchParams();
  if (q.era !== null) params.set("era", q.era);
  if (q.flagged) params.set("flagged", "1");
  return useQuery<EarningsArm>({
    queryKey: ["earnings-arm", name, params.toString()],
    queryFn: () => getJson<EarningsArm>(`/api/earnings/arm/${encodeURIComponent(name)}?${params.toString()}`),
    refetchInterval: 30_000,
    // Another era or the flagged switch keeps the page up; another arm does not.
    placeholderData: (prev, was) => (was?.queryKey[1] === name ? prev : undefined),
  });
}

/** Earnings' trade-analysis report, paper only (`GET /api/earnings/trade-report?arm=`). Polled slowly:
 *  the file is rewritten once a day. */
export function useEarningsTradeReport(arm: string | null) {
  const qs = arm === null ? "" : `?arm=${encodeURIComponent(arm)}`;
  return useQuery<EarningsReport>({
    queryKey: ["earnings-trade-report", arm],
    queryFn: () => getJson<EarningsReport>(`/api/earnings/trade-report${qs}`),
    refetchInterval: 300_000,
    placeholderData: (prev) => prev,
  });
}

export function useRegimeCuts(module: RegimeCutsModule, session: string | null = null) {
  const qs = session === null ? "" : `?session=${encodeURIComponent(session)}`;
  return useQuery<RegimeCutsPayload>({
    queryKey: ["regime-cuts", module, session],
    queryFn: () => getJson<RegimeCutsPayload>(`/api/${module}/regime-cuts${qs}`),
    refetchInterval: 300_000,
    placeholderData: (prev) => prev,
  });
}

/** Daily-series readings (core.metrics.nav) -- slow-moving (one point per session), so a minute's staleness is fine. */
export function useCurveEquity(enabled = true) {
  return useQuery<CurveEquity>({
    queryKey: ["curve-equity"],
    queryFn: () => getJson<CurveEquity>("/api/curve/equity"),
    enabled,
    staleTime: 60_000,
    refetchInterval: 300_000,
  });
}

export function useContangoMetrics() {
  return useQuery<ContangoMetrics>({
    queryKey: ["contango-metrics"],
    queryFn: () => getJson<ContangoMetrics>("/api/contango/metrics"),
    staleTime: 60_000,
    refetchInterval: 300_000,
  });
}

export function useContango() {
  return useQuery<ContangoPayload>({
    queryKey: ["contango"],
    queryFn: () => getJson<ContangoPayload>("/api/contango"),
    refetchInterval: 30_000,
  });
}

/** contango's closed stints over the date range (by exit session), with totals over all of them. */
export function useContangoHistory(filter: { arm: string | null; from: string | null; to: string | null }) {
  const params = new URLSearchParams();
  if (filter.arm !== null) params.set("arm", filter.arm);
  rangeParams(params, filter);
  return useQuery<ContangoHistory>({
    queryKey: ["contango-history", filter],
    queryFn: () => getJson<ContangoHistory>(`/api/contango/history?${params.toString()}`),
    refetchInterval: 60_000,
    placeholderData: (prev) => prev,
  });
}

/** weeklyput's ledger: every put, the cycle register, the loop's last run. */
export function useWeeklyput() {
  return useQuery<WeeklyputPayload>({
    queryKey: ["weeklyput"],
    queryFn: () => getJson<WeeklyputPayload>("/api/weeklyput"),
    refetchInterval: 30_000,
  });
}

/** The module's own calendar (`weeklyput status`): today's entry session, the window, the next cycle. */
export function useWeeklyputStatus() {
  return useQuery<WeeklyputStatus>({
    queryKey: ["weeklyput-status"],
    queryFn: () => getJson<WeeklyputStatus>("/api/weeklyput/status"),
    staleTime: 30_000,
    refetchInterval: 60_000,
  });
}

/** One row per expiry with the cycle's equal-weight mean, as the module derives it. */
export function useWeeklyputCycles() {
  return useQuery<WeeklyputCycles>({
    queryKey: ["weeklyput-cycles"],
    queryFn: () => getJson<WeeklyputCycles>("/api/weeklyput/cycles"),
    staleTime: 30_000,
    refetchInterval: 60_000,
  });
}

/** The forward read per arm (`weeklyput summary`). */
export function useWeeklyputSummary() {
  return useQuery<WeeklyputSummary>({
    queryKey: ["weeklyput-summary"],
    queryFn: () => getJson<WeeklyputSummary>("/api/weeklyput/summary"),
    staleTime: 30_000,
    refetchInterval: 60_000,
  });
}

/** Settled puts over the date range (by expiry), with totals over all of them. */
export function useWeeklyputHistory(filter: { arm: string | null; from: string | null; to: string | null }) {
  const params = new URLSearchParams();
  if (filter.arm !== null) params.set("arm", filter.arm);
  rangeParams(params, filter);
  return useQuery<WeeklyputHistory>({
    queryKey: ["weeklyput-history", filter],
    queryFn: () => getJson<WeeklyputHistory>(`/api/weeklyput/history?${params.toString()}`),
    refetchInterval: 60_000,
    placeholderData: (prev) => prev,
  });
}

/** ladder's ledger: the lots held, the loop's last run and the measurement breaks. */
export function useLadder() {
  return useQuery<LadderPayload>({
    queryKey: ["ladder"],
    queryFn: () => getJson<LadderPayload>("/api/ladder"),
    refetchInterval: 30_000,
  });
}

/** The module's own read of the day (`ladder status`): each fund's previous close and each arm's next buy level. */
export function useLadderStatus() {
  return useQuery<LadderStatus>({
    queryKey: ["ladder-status"],
    queryFn: () => getJson<LadderStatus>("/api/ladder/status"),
    staleTime: 20_000,
    refetchInterval: 30_000,
  });
}

/** The ladder's live ledger (`live_trades.db`): open and sold lots, orders, the journal. Read only. Every live
 *  read is of the account the address names (`?login=`), or of `account` where the caller holds it. */
export function useLadderLive(account?: string | null) {
  const named = useLadderLogin();
  const login = account === undefined ? named : account;
  return useQuery<LadderLivePayload>({
    queryKey: loginKey(["ladder-live"], login),
    // A login the ladder does not trade is refused, and asking again changes nothing: say so at once, in the
    // server's words. The next poll still asks.
    queryFn: () => (login === null ? getJson<LadderLivePayload> : getJsonWithReason<LadderLivePayload>)(ofLogin("/api/ladder/live", login)),
    ...(login === null ? {} : { retry: false }),
    staleTime: 10_000,
    refetchInterval: 15_000,
  });
}

/** The module's own live readiness (`live_loop --status`): the gates, the mode, the arm, the last checks. */
/** One ladder session as what happened (`cli day`); `date` null is the latest session with data. */
export function useLadderDay(date: string | null) {
  return useQuery<BridgedResult<LadderDay>>({
    queryKey: ["ladder-day", date],
    queryFn: () => getJson<BridgedResult<LadderDay>>(`/api/ladder/day${date === null ? "" : `?date=${date}`}`),
    staleTime: 20_000,
    refetchInterval: 30_000,
  });
}

/** One session's log, its missed minutes and the buys each arm skipped (`cli decisions`); no date is the latest. */
export function useLadderDecisions(date: string | null) {
  return useQuery<BridgedResult<LadderDecisions>>({
    queryKey: ["ladder-decisions", date],
    queryFn: () => getJson<BridgedResult<LadderDecisions>>(`/api/ladder/decisions${date === null ? "" : `?date=${date}`}`),
    staleTime: 20_000,
    refetchInterval: 30_000,
  });
}

/** Live's session, and its skipped buys, orders and alerts since its first order (`cli decisions --live`). */
export function useLadderLiveDecisions(date: string | null) {
  const login = useLadderLogin();
  return useQuery<BridgedResult<LadderLiveDecisions>>({
    queryKey: loginKey(["ladder-live-decisions", date], login),
    queryFn: () =>
      getJson<BridgedResult<LadderLiveDecisions>>(ofLogin(`/api/ladder/live/decisions${date === null ? "" : `?date=${date}`}`, login)),
    staleTime: 20_000,
    refetchInterval: 30_000,
  });
}

/** Every open lot now and each arm's room (`cli held`). */
export function useLadderHeld() {
  return useQuery<BridgedResult<LadderHeld>>({
    queryKey: ["ladder-held"],
    queryFn: () => getJson<BridgedResult<LadderHeld>>("/api/ladder/held"),
    staleTime: 20_000,
    refetchInterval: 30_000,
  });
}

/** Each arm's rule, its levels now, what it waits for and what it has made (`cli arms`). */
export function useLadderArms() {
  return useQuery<BridgedResult<LadderArms>>({
    queryKey: ["ladder-arms"],
    queryFn: () => getJson<BridgedResult<LadderArms>>("/api/ladder/arms"),
    staleTime: 20_000,
    refetchInterval: 30_000,
  });
}

/** Live's rule, levels and limits, beside its paper twin (`cli arms --live`). */
export function useLadderLiveArms() {
  const login = useLadderLogin();
  return useQuery<BridgedResult<LadderLiveArms>>({
    queryKey: loginKey(["ladder-live-arms"], login),
    queryFn: () => getJson<BridgedResult<LadderLiveArms>>(ofLogin("/api/ladder/live/arms", login)),
    staleTime: 20_000,
    refetchInterval: 30_000,
  });
}

const counted = (since: string | null) => (since === null ? "" : `?since=${since}`);

/** Each arm's path to its total, its falls and what it tied up, counted from `since` or its first day (`cli performance`). */
export function useLadderPerformance(since: string | null) {
  return useQuery<BridgedResult<LadderPerformance>>({
    queryKey: ["ladder-performance", since],
    queryFn: () => getJson<BridgedResult<LadderPerformance>>(`/api/ladder/performance${counted(since)}`),
    staleTime: 20_000,
    refetchInterval: 30_000,
    // The last window stays up while the next is read.
    placeholderData: (prev) => prev,
  });
}

/** Live's own path, beside its paper twin (`cli performance --live`). */
export function useLadderLivePerformance(since: string | null) {
  const login = useLadderLogin();
  return useQuery<BridgedResult<LadderLivePerformance>>({
    queryKey: loginKey(["ladder-live-performance", since], login),
    queryFn: () => getJson<BridgedResult<LadderLivePerformance>>(ofLogin(`/api/ladder/live/performance${counted(since)}`, login)),
    staleTime: 20_000,
    refetchInterval: 30_000,
    // The last window stays up while the next is read; one account's never stands in for another's.
    placeholderData: (prev, q) => (sameLogin(q?.queryKey, login) ? prev : undefined),
  });
}

/** What fees took from each arm, and the quote at each of the twin's fills (`cli costs`). */
export function useLadderCosts() {
  return useQuery<BridgedResult<LadderCosts>>({
    queryKey: ["ladder-costs"],
    queryFn: () => getJson<BridgedResult<LadderCosts>>("/api/ladder/costs"),
    staleTime: 20_000,
    refetchInterval: 30_000,
  });
}

/** Live's fees by source and side, and its fills beside its paper twin's (`cli costs --live`). */
export function useLadderLiveCosts() {
  const login = useLadderLogin();
  return useQuery<BridgedResult<LadderLiveCosts>>({
    queryKey: loginKey(["ladder-live-costs"], login),
    queryFn: () => getJson<BridgedResult<LadderLiveCosts>>(ofLogin("/api/ladder/live/costs", login)),
    staleTime: 20_000,
    refetchInterval: 30_000,
  });
}

/** Each arm against the one it changes a rule of, to the last session over, and the rules changed (`cli changes`). */
export function useLadderChanges() {
  return useQuery<BridgedResult<LadderChanges>>({
    queryKey: ["ladder-changes"],
    queryFn: () => getJson<BridgedResult<LadderChanges>>("/api/ladder/changes"),
    staleTime: 60_000,
    refetchInterval: 120_000,
  });
}

/** The rule as the settings have it now, and one made-up week worked by it (`cli guide`). */
export function useLadderGuide() {
  return useQuery<BridgedResult<LadderGuide>>({
    queryKey: ["ladder-guide"],
    queryFn: () => getJson<BridgedResult<LadderGuide>>("/api/ladder/guide"),
    staleTime: 60_000,
  });
}

/** What live trades by, and what changed on its own record (`cli changes --live`). */
export function useLadderLiveChanges() {
  const login = useLadderLogin();
  return useQuery<BridgedResult<LadderLiveChanges>>({
    queryKey: loginKey(["ladder-live-changes"], login),
    queryFn: () => getJson<BridgedResult<LadderLiveChanges>>(ofLogin("/api/ladder/live/changes", login)),
    staleTime: 60_000,
    refetchInterval: 120_000,
  });
}

/** The live ledger's open lots and live's room (`cli held --live`). */
export function useLadderLiveHeld() {
  const login = useLadderLogin();
  return useQuery<BridgedResult<LadderLiveHeld>>({
    queryKey: loginKey(["ladder-live-held"], login),
    queryFn: () => getJson<BridgedResult<LadderLiveHeld>>(ofLogin("/api/ladder/live/held", login)),
    staleTime: 20_000,
    refetchInterval: 30_000,
  });
}

const soldBase = (mode: TradingMode) => (mode === "live" ? "/api/ladder/live/sold" : "/api/ladder/sold");

/** Every sold lot, and what each arm's sold and open lots come to (`cli sold`), by the day sold. */
export function useLadderSold(mode: TradingMode, ask: { from: string | null; to: string | null; fund: string | null }) {
  const named = useLadderLogin();
  const login = mode === "live" ? named : null;
  const params = new URLSearchParams();
  rangeParams(params, ask);
  if (ask.fund !== null) params.set("fund", ask.fund);
  const qs = params.toString();
  return useQuery<BridgedResult<LadderSold>>({
    queryKey: loginKey(["ladder-sold", mode, qs], login),
    queryFn: () => getJson<BridgedResult<LadderSold>>(ofLogin(`${soldBase(mode)}${qs === "" ? "" : `?${qs}`}`, login)),
    staleTime: 20_000,
    refetchInterval: 60_000,
    // The last range stays up while the next is read; no other ledger's or account's stands in for it.
    placeholderData: (prev, q) => (q?.queryKey[1] === mode && sameLogin(q.queryKey, login) ? prev : undefined),
  });
}

/** The bids while one sold lot was held (`cli sold-lot`), read when its row opens. It never changes. */
export function useLadderSoldLot(mode: TradingMode, id: string) {
  const named = useLadderLogin();
  const login = mode === "live" ? named : null;
  return useQuery<BridgedResult<LadderSoldPath>>({
    queryKey: loginKey(["ladder-sold-lot", mode, id], login),
    queryFn: () => getJson<BridgedResult<LadderSoldPath>>(ofLogin(`${soldBase(mode)}/lot?id=${encodeURIComponent(id)}`, login)),
    staleTime: 600_000,
  });
}

/** The live ledger's session (`cli day --live`), with paper's twin arm. */
export function useLadderLiveDay(date: string | null) {
  const login = useLadderLogin();
  return useQuery<BridgedResult<LadderLiveDay>>({
    queryKey: loginKey(["ladder-live-day", date], login),
    queryFn: () => getJson<BridgedResult<LadderLiveDay>>(ofLogin(`/api/ladder/live/day${date === null ? "" : `?date=${date}`}`, login)),
    staleTime: 20_000,
    refetchInterval: 30_000,
  });
}

export function useLadderLiveStatus() {
  const login = useLadderLogin();
  return useQuery<LadderLiveStatus>({
    queryKey: loginKey(["ladder-live-status"], login),
    queryFn: () => getJson<LadderLiveStatus>(ofLogin("/api/ladder/live/status", login)),
    staleTime: 10_000,
    refetchInterval: 15_000,
  });
}

/** automations' ledger: every arm the ledger names, what each holds, and today's register. */
export function useAutomations() {
  return useQuery<AutomationsPayload>({
    queryKey: ["automations"],
    queryFn: () => getJson<AutomationsPayload>("/api/automations"),
    refetchInterval: 30_000,
  });
}

/** The automation groups: each group's switch and its automations' verdicts, from the package. */
export function useAutomationGroups() {
  return useQuery<AutomationGroupsResult>({
    queryKey: ["automations-groups"],
    queryFn: () => getJson<AutomationGroupsResult>("/api/automations/groups"),
    staleTime: 60_000,
    refetchInterval: 120_000,
  });
}

/** Each automation's readiness to be switched on: three warnings, from the automations module. */
export function useAutomationsReadiness() {
  return useQuery<AutomationsReadiness>({
    queryKey: ["automations-readiness"],
    queryFn: () => getJson<AutomationsReadiness>("/api/automations/readiness"),
    staleTime: 60_000,
    refetchInterval: 300_000,
  });
}

/** The Builder page: every automation block by block, with its labels and backtest suggestion. */
export function useAutomationsBuilder() {
  return useQuery<BuilderResult>({
    queryKey: ["automations-builder"],
    queryFn: () => getJson<BuilderResult>("/api/automations/builder"),
    staleTime: 60_000,
    refetchInterval: 300_000,
  });
}

/** A Builder POST whose refusal body (an error, the module's problems) is the answer, not a throw. */
async function builderPost<T extends { ok: boolean; error?: string }>(url: string, body: unknown): Promise<T> {
  const res = await csrfFetch(url, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  let json: Record<string, unknown> = {};
  try {
    json = (await res.json()) as Record<string, unknown>;
  } catch {
    json = {};
  }
  if (res.ok) return json as T;
  return { ...json, ok: false, error: typeof json["error"] === "string" ? json["error"] : `HTTP ${res.status}` } as T;
}

/** The Groups page: every group with its spec and members, and the automations in none. */
export function useGroupsEdit() {
  return useQuery<GroupsEditView>({
    queryKey: ["automations-groups-edit"],
    queryFn: () => getJson<GroupsEditView>("/api/automations/groups/edit"),
    staleTime: 30_000,
  });
}

/** A group's budget from its members' pinned backtest runs; null until asked for a group. */
export function useGroupBudget(group: string | null) {
  return useQuery<GroupBudgetFromBacktest>({
    queryKey: ["automations-group-budget", group],
    queryFn: () => getJson<GroupBudgetFromBacktest>(`/api/automations/groups/budget?group=${encodeURIComponent(group ?? "")}`),
    enabled: group !== null,
    staleTime: 60_000,
  });
}

/** The module's check of a change to the groups; writes nothing. */
export function groupsCheck(change: GroupsChange): Promise<GroupsCheckResult> {
  return builderPost("/api/automations/groups/check", change);
}

/** That check, then the groups block, the moves and the switches it returned written through the config
 *  editor. */
export function groupsSave(
  change: GroupsChange,
): Promise<{ ok: boolean; error?: string; problems?: string[]; moved?: string[]; switched?: string[]; backup?: string | null }> {
  return builderPost("/api/automations/groups/save", change);
}

/** Retire (`retired` true) or reinstate one automation through the config editor, after the module's own
 *  check. Either way it is off afterwards: reinstating never switches one on. */
export function automationRetire(name: string, retired: boolean): Promise<AutomationRetireResult> {
  return builderPost<AutomationRetireResult>("/api/automations/retire", { name, retired });
}

/** The module's check of one automation; by name alone, the automation as the editor starts from it. */
export function builderDraft(name: string, automation?: Record<string, unknown>): Promise<BuilderDraftResult> {
  return builderPost<BuilderDraftResult>("/api/automations/builder/draft", automation === undefined ? { name } : { name, automation });
}

/** The library (#1733): every candidate screened, a licensed one withheld by the server while licensed
 *  results are. One read for the library tab and Compare › settings. A failure carries the server's
 *  reason, and is asked again once, not three times: the read is the page's heaviest and may run to
 *  its 45 s limit, so three more tries would hold the loading text for minutes. */
export function useLibraryBoard() {
  return useQuery<LibraryBoard>({
    queryKey: ["backtest-library"],
    queryFn: () => getJsonWithReason<LibraryBoard>("/api/backtest/library"),
    refetchInterval: 120_000,
    retry: 1,
  });
}

/** The library's candidates our data did not cover, each need with its possible fixes. Read only. */
export function useLibraryUncovered() {
  return useQuery<LibraryUncoveredBoard>({
    queryKey: ["backtest-library-uncovered"],
    queryFn: () => getJson<LibraryUncoveredBoard>("/api/backtest/library/uncovered"),
    refetchInterval: 300_000,
  });
}

/** Declare one passing point of a library result (#1733): its row drafted into the result and written
 * into the register (#1772), with the scout's mechanism. */
export function libraryDeclare(id: string, point: string): Promise<{ ok: boolean; error?: string; item?: number }> {
  return builderPost("/api/backtest/library/declare", { id, point });
}

/** Save one point of a library result as an automation named `name`, off; the server takes the
 *  automation from the library's own read and refuses a name already taken. */
export function librarySave(id: string, point: string, name: string): Promise<{ ok: boolean; error?: string; problems?: string[] }> {
  return builderPost("/api/backtest/library/save", { id, point, name });
}

/** Save one automation through the orchestrator's config editor. It is always saved off. */
export function builderSave(name: string, automation: Record<string, unknown>): Promise<BuilderSaveResult> {
  return builderPost<BuilderSaveResult>("/api/automations/builder/save", { name, automation });
}

/** Pin one of the automation's Builder runs as its backtest reference (`run` null unpins). */
export function builderReference(name: string, run: string | null): Promise<BuilderReferenceResult> {
  return builderPost<BuilderReferenceResult>("/api/automations/builder/reference", { name, run });
}

/** The form's choices: the engine's own tables. They change only with the code. */
export function useBuilderSchema() {
  return useQuery<BuilderSchemaResult>({
    queryKey: ["automations-builder-schema"],
    queryFn: () => getJson<BuilderSchemaResult>("/api/automations/builder/schema"),
    staleTime: 600_000,
  });
}

/** "Would it enter now?": the engine's decision of this automation now, as paper would make it. */
export function builderToday(name: string, automation?: Record<string, unknown>): Promise<BuilderToday & { ok?: boolean }> {
  return builderPost<BuilderToday & { ok: boolean }>(
    "/api/automations/builder/today",
    automation === undefined ? { name } : { name, automation },
  );
}

/** The structure this automation's rules would take and its payoff at expiry, from the module. */
export function builderPayoff(name: string, automation?: Record<string, unknown>): Promise<BuilderPayoff & { ok?: boolean }> {
  return builderPost<BuilderPayoff & { ok: boolean }>(
    "/api/automations/builder/payoff",
    automation === undefined ? { name } : { name, automation },
  );
}

/** A strategy's legs and expiry from its settings, and a whole automation from it, by the module. */
export function builderStrategy(
  strategy: string,
  settings: Record<string, string | number>,
): Promise<BuilderStrategyResult & { ok?: boolean }> {
  return builderPost<BuilderStrategyResult & { ok: boolean }>("/api/automations/builder/strategy", { strategy, settings });
}

/** An entry preset's entry and the gates of the filters stacked on it, by the module. */
export function builderEntry(
  entry: string,
  settings: Record<string, string | number>,
  filters: Array<{ filter: string; settings: Record<string, string | number> }>,
): Promise<BuilderEntryResult & { ok?: boolean }> {
  return builderPost<BuilderEntryResult & { ok: boolean }>("/api/automations/builder/entry", { entry, settings, filters });
}

/** Queue one explore backtest of a saved automation over one of its suggestion's windows (by key), or
 *  the last year when none is named; the dates and the store are the module's own. `oneContract` replays
 *  at one contract; `goOn` replays past a pre-flight that finds the store cannot price most entries. */
export function builderBacktest(
  name: string,
  window?: string,
  opts: { oneContract?: boolean; goOn?: boolean } = {},
): Promise<BuilderBacktestResult> {
  const body: Record<string, unknown> = { name };
  if (window !== undefined) body["window"] = window;
  if (opts.oneContract) body["one_contract"] = true;
  if (opts.goOn) body["go_on"] = true;
  return builderPost<BuilderBacktestResult>("/api/automations/builder/backtest", body);
}

/** What adding an underlying to the full set would fetch: the backtest planner's counts. */
export interface FullSetPlan {
  symbol: string;
  from: string | null;
  through: string | null;
  requests: Record<string, number>;
  concurrent: number | null;
  cap_sessions: number | null;
  within_cap: boolean;
}

export interface FullSetAdded {
  ok: true;
  symbol: string;
  from: string | null;
  through: string | null;
  tasks: number[];
  run: { task: number | null; run: string | null } | null;
  run_error: string | null;
}

export function fullSetPlan(symbol: string): Promise<FullSetPlan> {
  return getJson<FullSetPlan>(`/api/automations/builder/fullset-plan?symbol=${encodeURIComponent(symbol)}`);
}

/** Add the underlying to the full set and queue its fetches, then `name`'s backtest after them. */
export function fullSetAdd(name: string, symbol: string): Promise<FullSetAdded> {
  return builderPost<FullSetAdded>("/api/automations/builder/fullset-add", { name, symbol });
}

/** A Builder result list's refetch: every 10 s while one of its queue rows is queued or running, else not. */
function pollWhileLive(q: { state: { data?: { tasks: { status: string }[] } } }): number | false {
  return q.state.data?.tasks.some((t) => t.status === "queued" || t.status === "running") ? 10_000 : false;
}

/** One automation's run card: its queued backtests and their results. Polled while one is live. */
export function useBuilderRuns(name: string, enabled: boolean) {
  return useQuery<BuilderRuns>({
    queryKey: ["automations-builder-runs", name],
    queryFn: () => getJson<BuilderRuns>(`/api/automations/builder/runs?name=${encodeURIComponent(name)}`),
    enabled,
    staleTime: 5_000,
    refetchInterval: pollWhileLive,
  });
}

/** Queue one idea search of a saved automation; its run and split are the backtest package's. */
export function builderFindIdeas(name: string): Promise<IdeaActionResult> {
  return builderPost<IdeaActionResult>("/api/automations/builder/ideas", { name });
}

/** Declare one surviving idea: its row drafted into its search, the split already fixed, and written
 * into the register with the mechanism the person typed (#1772). */
export function ideaDeclare(name: string, id: string, idea: string, mechanism: string): Promise<IdeaActionResult> {
  return builderPost<IdeaActionResult>("/api/automations/builder/idea-declare", { name, id, idea, mechanism });
}

/** A declared idea's one held-out test. It cannot be repeated. */
export function ideaHoldout(name: string, id: string, idea: string): Promise<IdeaActionResult> {
  return builderPost<IdeaActionResult>("/api/automations/builder/idea-holdout", { name, id, idea });
}

/** One automation's idea searches: queued and finished. Polled while one is live. */
export function useIdeaSearches(name: string) {
  return useQuery<IdeaSearches>({
    queryKey: ["automations-builder-ideas", name],
    queryFn: () => getJson<IdeaSearches>(`/api/automations/builder/ideas?name=${encodeURIComponent(name)}`),
    staleTime: 5_000,
    refetchInterval: pollWhileLive,
  });
}

/** Queue one settings grid of a saved automation; its run and split are the backtest package's. */
export function builderTrySettings(name: string): Promise<GridActionResult> {
  return builderPost<GridActionResult>("/api/automations/builder/grid", { name });
}

/** Declare one surviving setting: its row drafted into its grid, the split already fixed, and written
 * into the register with the mechanism the person typed (#1772). */
export function gridDeclare(name: string, id: string, setting: string, mechanism: string): Promise<GridActionResult> {
  return builderPost<GridActionResult>("/api/automations/builder/grid-declare", { name, id, setting, mechanism });
}

/** A declared setting's one held-out test. It cannot be repeated. */
export function gridHoldout(name: string, id: string, setting: string): Promise<GridActionResult> {
  return builderPost<GridActionResult>("/api/automations/builder/grid-holdout", { name, id, setting });
}

/** One automation's settings grids: queued and finished. Polled while one is live. */
export function useGrids(name: string) {
  return useQuery<Grids>({
    queryKey: ["automations-builder-grids", name],
    queryFn: () => getJson<Grids>(`/api/automations/builder/grids?name=${encodeURIComponent(name)}`),
    staleTime: 5_000,
    refetchInterval: pollWhileLive,
  });
}

/** One settings grid's rows. Declare and the held-out test change it, so it is refetched after either. */
export function useGridResult(name: string, id: string) {
  return useQuery<GridResult>({
    queryKey: ["automations-builder-grid", name, id],
    queryFn: () =>
      getJson<GridResult>(`/api/automations/builder/grid-result?name=${encodeURIComponent(name)}&id=${encodeURIComponent(id)}`),
    staleTime: 60_000,
  });
}

/** Ask the model for variants of a saved automation: its call, then the replay after it, both queued. */
export function builderSuggestVariants(name: string): Promise<VariantActionResult> {
  return builderPost<VariantActionResult>("/api/automations/builder/variants", { name });
}

/** Declare one surviving variant: its row drafted into its batch, the split already fixed, and written
 * into the register with the mechanism the person typed (#1772). */
export function variantDeclare(name: string, id: string, variant: string, mechanism: string): Promise<VariantActionResult> {
  return builderPost<VariantActionResult>("/api/automations/builder/variant-declare", { name, id, variant, mechanism });
}

/** A declared variant's one held-out test. It cannot be repeated. */
export function variantHoldout(name: string, id: string, variant: string): Promise<VariantActionResult> {
  return builderPost<VariantActionResult>("/api/automations/builder/variant-holdout", { name, id, variant });
}

/** One automation's variant batches: queued and finished. Polled while one is live. */
export function useVariantBatches(name: string) {
  return useQuery<VariantBatches>({
    queryKey: ["automations-builder-variants", name],
    queryFn: () => getJson<VariantBatches>(`/api/automations/builder/variant-batches?name=${encodeURIComponent(name)}`),
    staleTime: 5_000,
    refetchInterval: pollWhileLive,
  });
}

/** One batch's rows. Declare and the held-out test change it, so it is refetched after either. */
export function useVariantBatch(name: string, id: string) {
  return useQuery<VariantBatch>({
    queryKey: ["automations-builder-variant", name, id],
    queryFn: () =>
      getJson<VariantBatch>(`/api/automations/builder/variant-batch?name=${encodeURIComponent(name)}&id=${encodeURIComponent(id)}`),
    staleTime: 60_000,
  });
}

/** One idea search whole. Declare and the held-out test change it, so it is refetched after either. */
export function useIdeaSearch(name: string, id: string) {
  return useQuery<IdeaSearch>({
    queryKey: ["automations-builder-idea-search", name, id],
    queryFn: () =>
      getJson<IdeaSearch>(`/api/automations/builder/idea-search?name=${encodeURIComponent(name)}&id=${encodeURIComponent(id)}`),
    staleTime: 60_000,
  });
}

/** One Builder run's whole card, read once: a finished result never changes. For `useQueries` too. */
export function builderRunCardQuery(name: string, run: string) {
  return {
    queryKey: ["automations-builder-run", name, run],
    queryFn: () => getJson<BuilderRunCard>(`/api/automations/builder/run?name=${encodeURIComponent(name)}&run=${encodeURIComponent(run)}`),
    staleTime: Infinity,
  };
}

/** A module's running arms, each setting in the module's words (Compare › settings, #1798). */
export function armSettingsQuery(module: string) {
  return {
    queryKey: ["arm-settings", module],
    queryFn: () => getJson<ArmSettingsResult>(`/api/arms/settings/${encodeURIComponent(module)}`),
    staleTime: 60_000,
  };
}

export function useArmSettings(module: string, enabled = true) {
  return useQuery<ArmSettingsResult>({ ...armSettingsQuery(module), enabled });
}

/** One Builder run's whole card. */
export function useBuilderRunCard(name: string, run: string) {
  return useQuery<BuilderRunCard>(builderRunCardQuery(name, run));
}

/** Each arm's closed trades, net and drawdown, and the arms stacked. */
/** A module arm against the stored run whose arm has its settings (`backtest read arm-reading`). */
export function useArmReading(module: "meic", arm: string) {
  return useQuery<ArmBacktestReading>({
    queryKey: ["arm-reading", module, arm],
    queryFn: () => getJson<ArmBacktestReading>(`/api/arm/reading?module=${module}&arm=${encodeURIComponent(arm)}`),
    staleTime: 60_000,
    refetchInterval: 300_000,
  });
}

/** One arm's next sessions and what its dated gates do there (`core.ahead`). */
export function useSessionsAhead(module: AheadModule, arm: string) {
  return useQuery<SessionsAhead>({
    queryKey: ["sessions-ahead", module, arm],
    queryFn: () => getJson<SessionsAhead>(`/api/ahead/${module}?arm=${encodeURIComponent(arm)}`),
    staleTime: 300_000,
    refetchInterval: 900_000,
  });
}

/** Compare's scorecard: every arm and automation, and why it needs a look (the orchestrator's `scorecard`). */
export function useScorecard() {
  return useQuery<Scorecard>({
    queryKey: ["compare-scorecard"],
    queryFn: () => getJson<Scorecard>("/api/compare/scorecard"),
    staleTime: 120_000,
    refetchInterval: 300_000,
  });
}

/** Every modification under test in one module (`core.changes`). */
export function useModuleChanges(module: ChangesModule) {
  return useQuery<ModuleChanges>({
    queryKey: ["changes", module],
    queryFn: () => getJson<ModuleChanges>(`/api/changes/${module}`),
    staleTime: 60_000,
    refetchInterval: 300_000,
  });
}

/** Every automation group read as one unit (the automations package's `groups-read`). */
export function useGroupUnits() {
  return useQuery<AutomationsGroupsRead>({
    queryKey: ["automations-group-units"],
    queryFn: () => getJson<AutomationsGroupsRead>("/api/automations/groups/read"),
    staleTime: 30_000,
    refetchInterval: 120_000,
  });
}

/** One automations session as it happened; `date` null is today, or the latest the ledger holds. */
export function useAutomationsDay(date: string | null) {
  return useQuery<AutomationsDay>({
    queryKey: ["automations-day", date],
    queryFn: () =>
      getJson<AutomationsDay>(date === null ? "/api/automations/day" : `/api/automations/day?date=${encodeURIComponent(date)}`),
    staleTime: 30_000,
    refetchInterval: 60_000,
    placeholderData: (prev) => prev,
  });
}

/** Everything the automations hold now. */
export function useAutomationsOpen() {
  return useQuery<AutomationsOpen>({
    queryKey: ["automations-open"],
    queryFn: () => getJson<AutomationsOpen>("/api/automations/open"),
    staleTime: 30_000,
    refetchInterval: 60_000,
    placeholderData: (prev) => prev,
  });
}

/** Every automation's entry funnel from the session register (the automations package's). */
export function useAutomationsEntries() {
  return useQuery<AutomationsEntries>({
    queryKey: ["automations-entries"],
    queryFn: () => getJson<AutomationsEntries>("/api/automations/entries"),
    staleTime: 30_000,
    refetchInterval: 120_000,
  });
}

/** One automation's record in today's market conditions (each underlying's daily-bar trend and volatility). */
export function useAutomationConditions(name: string) {
  return useQuery<AutomationConditions>({
    queryKey: ["automation-conditions", name],
    queryFn: () => getJson<AutomationConditions>(`/api/automations/automation/conditions?name=${encodeURIComponent(name)}`),
    staleTime: 300_000,
  });
}

/** One automation's entry funnel, and its pinned run's through the same steps beside it. */
export function useAutomationEntries(name: string) {
  return useQuery<AutomationEntries>({
    queryKey: ["automation-entries", name],
    queryFn: () => getJson<AutomationEntries>(`/api/automations/automation/entries?name=${encodeURIComponent(name)}`),
    staleTime: 30_000,
    refetchInterval: 120_000,
  });
}

/** One automation's paper record against its pinned Builder run (the backtest package's reading). */
export function useAutomationReading(name: string) {
  return useQuery<AutomationReading>({
    queryKey: ["automation-reading", name],
    queryFn: () => getJson<AutomationReading>(`/api/automations/automation/reading?name=${encodeURIComponent(name)}`),
    staleTime: 30_000,
    refetchInterval: 120_000,
  });
}

/** Every automation's reading against its pinned run, one row each (the vs-backtest tab, Groups' chips). */
export function useAutomationsReadings() {
  return useQuery<AutomationsReadings>({
    queryKey: ["automations-readings"],
    queryFn: () => getJson<AutomationsReadings>("/api/automations/readings"),
    staleTime: 30_000,
    refetchInterval: 120_000,
  });
}

export function useAutomationsPerformance() {
  return useQuery<AutomationsPerformance>({
    queryKey: ["automations-performance"],
    queryFn: () => getJson<AutomationsPerformance>("/api/automations/performance"),
    staleTime: 30_000,
    refetchInterval: 60_000,
  });
}

/** Closed structures over the date range (by the session they ended), with totals over all of them. */
export function useAutomationsHistory(filter: { arm: string | null; from: string | null; to: string | null }) {
  const params = new URLSearchParams();
  if (filter.arm !== null) params.set("arm", filter.arm);
  rangeParams(params, filter);
  return useQuery<AutomationsHistory>({
    queryKey: ["automations-history", filter],
    queryFn: () => getJson<AutomationsHistory>(`/api/automations/history?${params.toString()}`),
    refetchInterval: 60_000,
    placeholderData: (prev) => prev,
  });
}

/** The history tab: the closed trades of a range, narrowed, and what they add up to. */
export function useAutomationsClosed(q: {
  from: string | null;
  to: string | null;
  auto: string | null;
  symbol: string | null;
  how: string | null;
  show: number | null;
  at: string | null;
}) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(q)) if (v !== null) params.set(k, String(v));
  return useQuery<AutomationsClosed>({
    queryKey: ["automations-closed", params.toString()],
    queryFn: () => getJson<AutomationsClosed>(`/api/automations/closed?${params.toString()}`),
    refetchInterval: 60_000,
    placeholderData: (prev) => prev,
  });
}

/** One closed automations trade as it went, asked of the module. */
export function useAutomationTrade(id: string) {
  return useQuery<AutomationTrade>({
    queryKey: ["automation-trade", id],
    queryFn: () => getJson<AutomationTrade>(`/api/automations/trade?id=${encodeURIComponent(id)}`),
    // A trade that could not be read is asked for again, on its own and on opening it again.
    staleTime: (query) => (query.state.data?.ok === false ? 0 : 60_000),
    refetchInterval: (query) => (query.state.data?.ok === false ? 60_000 : false),
  });
}

/** The decisions tab: every decision of a range, narrowed, and the trades that ended in it. */
export function useAutomationsDecided(q: { from: string | null; to: string | null; auto: string | null; symbol: string | null }) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(q)) if (v !== null) params.set(k, v);
  return useQuery<AutomationsDecided>({
    queryKey: ["automations-decided", params.toString()],
    queryFn: () => getJson<AutomationsDecided>(`/api/automations/decided?${params.toString()}`),
    refetchInterval: 60_000,
    placeholderData: (prev) => prev,
  });
}

/** One decision opened: its tries, its rules and what it opened. */
export function useAutomationDecidedOne(name: string, date: string) {
  return useQuery<AutomationDecidedOne>({
    queryKey: ["automation-decided-one", name, date],
    queryFn: () => getJson<AutomationDecidedOne>(`/api/automations/decided/one?name=${encodeURIComponent(name)}&date=${date}`),
    refetchInterval: 60_000,
  });
}

/** The rule one decision turned on, on each session of the range. */
export function useAutomationDecidedRule(q: { name: string; date: string; from: string | null; to: string | null }) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(q)) if (v !== null) params.set(k, v);
  return useQuery<AutomationDecidedRule>({
    queryKey: ["automation-decided-rule", params.toString()],
    queryFn: () => getJson<AutomationDecidedRule>(`/api/automations/decided/rule?${params.toString()}`),
    refetchInterval: 60_000,
  });
}

/** pmcc's costs read and marked equity, scoped to the page's era selector (null: the current era). */
export function usePmccCosts(era: string | null) {
  return useQuery<ArmCostsPayload>({
    queryKey: ["pmcc-costs", era],
    queryFn: () => getJson<ArmCostsPayload>(`/api/pmcc/costs${era === null ? "" : `?era=${encodeURIComponent(era)}`}`),
    staleTime: 60_000,
  });
}

export function usePmccEquity(era: string | null) {
  return useQuery<EquityPayload>({
    queryKey: ["pmcc-equity", era],
    queryFn: () => getJson<EquityPayload>(`/api/pmcc/equity${era === null ? "" : `?era=${encodeURIComponent(era)}`}`),
    staleTime: 60_000,
    refetchInterval: 300_000,
  });
}

/** meic's and flies' costs reads (`/api/<module>/costs`), on the page's mode and era. */
export function useModuleCosts(module: "meic" | "flies", mode: TradingMode, era: string | null) {
  const params = new URLSearchParams({ mode });
  if (era !== null) params.set("era", era);
  return useQuery<ArmCostsPayload>({
    queryKey: [`${module}-costs`, mode, era],
    queryFn: () => getJson<ArmCostsPayload>(`/api/${module}/costs?${params.toString()}`),
    staleTime: 60_000,
  });
}

/** The debit-spread list (income-lists version 5), beside what manage says one may cost. */
export function useDebitSpreadList(day: string | null) {
  return useQuery<DebitSpreadPayload>({
    queryKey: ["income-list", "debit-spreads", day],
    queryFn: () => getJson<DebitSpreadPayload>(`/api/screeners/own/debit-spreads${day ? `?day=${encodeURIComponent(day)}` : ""}`),
    refetchInterval: 300_000,
  });
}

/** The jade lizard list (income-lists version 4), joined to manage's form for the account. */
export function useJadeLizardList(day: string | null) {
  return useQuery<JadeLizardPayload>({
    queryKey: ["income-list", "jade-lizards", day],
    queryFn: () => getJson<JadeLizardPayload>(`/api/screeners/own/jade-lizards${day ? `?day=${encodeURIComponent(day)}` : ""}`),
    refetchInterval: 300_000,
  });
}

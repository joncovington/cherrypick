import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { TradingMode } from "@console/shared";
import { CardWait } from "./CardWait";
import { Card } from "./DataTable";
import { HelpSection, HelpWarn, type CardHelpContent } from "./CardHelp";
import {
  FilterGroup,
  FilterSortButton,
  FilterSortPanel,
  FilterSummary,
  FilterSwitch,
  SortSection,
  sortRows,
  useSortChoice,
  type SortOption,
} from "./FilterSort";
import { ChoiceGroup } from "../pages/Flies/FliesFilter";
import { GuideLink } from "./GuideLink";

/** Modules with a per-arm entry decision. calendars has none — its books share one entry plan. */
import type { AttemptsModule } from "@console/shared";
export type { AttemptsModule };
import { AXIS_MUTED } from "./Charts";
// The two ledgers stamp their attempts differently and both mean ET — see etTime.ts for why
// reading them with one rule silently slides a whole session sideways.
import { etClock, etMinuteOfDay, parseSuiteTs } from "../lib/etTime";
import { OUTCOME_COLOR_OF, OUTCOME_LABEL_OF, OUTCOMES } from "./chart/tokens";
import { getJson } from "../lib/api";

/**
 * The entry-attempts surfaces: the arm rail and the attempt timeline.
 *
 * Both modules run their arms as independent portfolios with unbounded capital
 * (2026-08-11), so every arm sees the same market with the same money and the
 * only thing separating them is which entries the rules let through. That makes
 * the refusals the primary reading rather than a diagnostic — these two views
 * exist to answer "why is this arm quiet", now and at any past minute of the
 * session, without going to the logs.
 *
 * One component pair serves MEIC and flies. The two modules keep separate
 * ledgers by design (neither may read the other's) but the server normalizes
 * them to one row shape, so the pages do not have to know the difference.
 */

/** One timeline mark: what the chart and its hover line read. The day is the payload's tradeDate. */
export interface AttemptRow {
  ts: string | null;
  arm: string;
  symbol: string | null;
  outcome: string;
  blockDetail: string | null;
  blockingStrike: number | null;
  secondsUntilCadenceClear: number | null;
  spot: number | null;
}

export interface ArmRailEntry {
  arm: string;
  attempts: number;
  fills: number;
  sessionsSeen: number;
  sessionsWithFills: number;
  /** MEIC only — flies has no two-sided structure to stop out twice. */
  resolvedToday: number | null;
  doubleStoppedToday: number | null;
  refusals: Record<string, number>;
  /** Refusals by their recorded detail, exact like `refusals`; a row with none is under its outcome. */
  refusalDetails: Record<string, number>;
  lastRefusal: string | null;
  lastAttemptTs: string | null;
  lastFillTs: string | null;
}

export interface AttemptsPayload {
  mode: TradingMode;
  module: AttemptsModule;
  tradeDate: string | null;
  breaks: Array<{ arm: string; reason: string }>;
  arms: ArmRailEntry[];
  /** Thinned for transport to the chart's own resolution -- never a source for an exact count.
      See blockedByStrike below. */
  timeline: AttemptRow[];
  /** Exact `sign_rule_blocked` counts per "arm|strike", computed server-side from the untinned
      rows -- what OccupancyMap reads instead of tallying timeline itself. */
  blockedByStrike: Record<string, number>;
}

/**
 * Builds the query string for the divergence/session request (MeicDivergenceCard).
 * Exported so the wiring is pinned without a DOM.
 */
export function sessionQuery(mode: TradingMode, date: string | null, era: string | null = null): string {
  const qs = new URLSearchParams({ mode });
  if (date !== null) qs.set("date", date);
  if (era !== null) qs.set("era", era);
  return qs.toString();
}

/** The page-level arm/symbol/era narrowing for the attempts page. The server reader filters the
    timeline, the rail's lifetime counts and the occupancy legs by arm and symbol; the era bounds
    which session a no-date request resolves to (attempts tables carry no era column). The header's
    dropdowns used to move every MEIC slide but this one (2026-10-07). */
export interface AttemptsScope {
  arm: string | null;
  symbol: string | null;
  era: string | null;
  /** False while the page's own scope (its default era) is still being read: nothing is asked yet, since
   *  the answer would be for the wrong era and be thrown away. Absent is ready. */
  ready?: boolean;
}

export const NO_ATTEMPTS_SCOPE: AttemptsScope = { arm: null, symbol: null, era: null };

/** The attempts request URL. Exported so a test can pin that the page scope is actually sent. */
export function attemptsQuery(mode: TradingMode, date: string | null, scope: AttemptsScope): string {
  const qs = new URLSearchParams({ mode });
  if (date !== null) qs.set("date", date);
  if (scope.arm !== null) qs.set("arm", scope.arm);
  if (scope.symbol !== null) qs.set("symbol", scope.symbol);
  if (scope.era !== null) qs.set("era", scope.era);
  return qs.toString();
}

/** Exported for OccupancyMap, which needs the same day's timeline to derive which strikes
    refused an entry -- sharing this hook (rather than a second near-identical query on the
    same endpoint) means one interval, one in-flight request, one type. */
export function useAttempts(module: AttemptsModule, mode: TradingMode, date: string | null, scope: AttemptsScope = NO_ATTEMPTS_SCOPE) {
  return useQuery<AttemptsPayload>({
    queryKey: ["attempts", module, mode, date, scope.arm, scope.symbol, scope.era],
    queryFn: async () => {
      return getJson<AttemptsPayload>(`/api/${module}/attempts?${attemptsQuery(mode, date, scope)}`);
    },
    refetchInterval: 20_000,
    enabled: scope.ready !== false,
  });
}

/** A ticking wall clock, so the rail's "since" figures advance between polls. */
function useNow(active: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [active]);
  return now;
}

function fmtGap(seconds: number): string {
  if (seconds < 0) return "0s";
  if (seconds < 60) return `${Math.floor(seconds)}s`;
  const m = Math.floor(seconds / 60);
  if (m < 60) return `${m}m ${Math.floor(seconds % 60)}s`;
  return `${Math.floor(m / 60)}h ${m % 60}m`;
}

/**
 * How long until this arm may enter again, derived from the LEDGER rather than
 * from config.
 *
 * The reader has no access to `min_seconds_between_entries`, and inferring a
 * spacing from observed gaps would be a guess wearing a countdown's clothes. So
 * the target instant comes from the arm's most recent cadence refusal, which
 * recorded exactly how many seconds it still had to wait at a known timestamp.
 * Returns null when the arm is not currently cadence-bound, which is the honest
 * answer rather than a zero.
 */
function cadenceRemaining(rows: AttemptRow[], arm: string, now: number): number | null {
  for (let i = rows.length - 1; i >= 0; i -= 1) {
    const row = rows[i]!;
    if (row.arm !== arm) continue;
    // Only the arm's LATEST attempt speaks to its state right now; anything
    // earlier has been superseded by whatever it did next.
    if (row.outcome !== "cadence_blocked" || row.secondsUntilCadenceClear === null) return null;
    const at = parseSuiteTs(row.ts);
    if (at === null) return null;
    return Math.max(row.secondsUntilCadenceClear - (now - at) / 1000, 0);
  }
  return null;
}

/** The arm cards' orderings: the recorded order, then name, size (entries, opportunities) and timing. */
export const ARM_SORTS: SortOption<ArmRailEntry>[] = [
  { id: "read", label: "as recorded", hint: "the module's order", key: () => 0 },
  { id: "name", label: "name", hint: "A to Z", key: (a) => a.arm },
  { id: "entries", label: "entries", hint: "most first", key: (a) => -a.fills },
  { id: "tries", label: "opportunities", hint: "most first", key: (a) => -a.attempts },
  {
    id: "lastfill",
    label: "last fill",
    hint: "latest first",
    key: (a) => {
      const at = parseSuiteTs(a.lastFillTs);
      return at === null ? null : -at;
    },
  },
];

/** The ? of the arm cards: what a card says, where "next entry in" comes from, and any measurement breaks. */
function armRailHelp(module: AttemptsModule, mode: TradingMode, breaks: Array<{ arm: string; reason: string }>): CardHelpContent {
  const subtitle =
    mode === "paper"
      ? module === "pmcc"
        ? // pmcc's books isolate one variable each and it has no entry-cadence gate, so the
          // meic/flies subtitle would describe pacing this module does not do.
          "One arm per variable, paper only."
        : "One portfolio each, with unbounded capital, paced by cadence."
      : module === "flies"
        ? "Live pilot: real capital, one arm, one position at a time."
        : "Live: real capital, under the configured concurrency cap.";
  return {
    title: "Reading the arm cards",
    body: (
      <>
        {breaks.length > 0 && (
          <HelpWarn title="Measurement breaks">
            {/* Stated where the numbers are read rather than left in a journal nobody opens. */}
            {breaks.map((b, i) => (
              <p key={i}>
                <strong>{b.arm !== "*" ? `${b.arm}: ` : ""}</strong>
                {b.reason}
              </p>
            ))}
            <p>A day with a break does not pool with its neighbours.</p>
          </HelpWarn>
        )}
        <HelpSection title="What the arms are">
          <p>{subtitle}</p>
        </HelpSection>
        <HelpSection title="Next entry in">
          <p>
            Counted from the arm&apos;s latest cadence refusal, which recorded how long it still had to wait; it is not read from config. An
            arm not held by cadence says what holds it, or that it is eligible.
          </p>
        </HelpSection>
        <HelpSection title="Opportunities">
          <p>
            Entries are shown against every evaluation, with the rule that took the rest: that ratio is the experiment, since every arm sees
            the same market with the same money. The bar splits the refusals by rule.
          </p>
        </HelpSection>
        <GuideLink to="/help/experimenting-with-arms#reading-an-arm" />
      </>
    ),
  };
}

/**
 * One card per arm: how far through its cadence it is, what it has taken today,
 * and what is currently holding it back.
 *
 * The single highest-value view of this design — it makes the pacing visible
 * rather than inferred, and turns "that arm has been quiet for an hour" from a
 * thing you notice at EOD into a thing you see at 10:30.
 */
export function ArmRail({
  module,
  mode,
  date = null,
  scope = NO_ATTEMPTS_SCOPE,
}: {
  module: AttemptsModule;
  mode: TradingMode;
  date?: string | null;
  scope?: AttemptsScope;
}) {
  const { data, isPending } = useAttempts(module, mode, date, scope);
  const arms = data?.arms ?? [];
  const now = useNow(arms.length > 0);

  const [sort, setSort] = useSortChoice(`arm-rail-${module}`, "read");
  const [quietOnly, setQuietOnly] = useState(false);
  const [panel, setPanel] = useState(false);
  const anchor = useRef<HTMLButtonElement>(null);
  const option = ARM_SORTS.find((s) => s.id === sort.id) ?? ARM_SORTS[0];
  const shown = sortRows(quietOnly ? arms.filter((a) => a.fills === 0) : arms, option, sort.reversed);
  const changed = (quietOnly ? 1 : 0) + (sort.id !== "read" || sort.reversed ? 1 : 0);
  const reset = () => {
    setQuietOnly(false);
    setSort({ id: "read", reversed: false });
  };
  const breaks = data?.breaks ?? [];

  return (
    <Card
      title={`Arms${data?.tradeDate != null ? ` (${data.tradeDate})` : ""}`}
      collapseKey={`arm-rail-${module}`}
      help={armRailHelp(module, mode, breaks)}
      // A cadence change or an arm added mid-session makes this day non-poolable with its
      // neighbours, and a reader comparing arms has no other way to know: the flag says so on the card.
      flag={breaks.length > 0 ? `measurement break${breaks.length === 1 ? "" : "s"}` : undefined}
      controls={
        arms.length > 0 ? <FilterSortButton changed={changed} open={panel} onOpen={() => setPanel(!panel)} anchor={anchor} /> : null
      }
    >
      {isPending ? (
        <CardWait shape="table" rows={9} height="19rem" />
      ) : arms.length === 0 ? (
        <p className="muted">no entry attempts recorded for this day — the loop may not have reached its entry window yet</p>
      ) : (
        <>
          <FilterSummary
            parts={[
              quietOnly ? "arms with no entry yet" : "every arm",
              `by ${option?.label ?? sort.id}${sort.reversed ? ", reversed" : ""}`,
            ]}
            note={`${String(shown.length)} of ${String(arms.length)} arms`}
            changed={changed}
            onOpen={() => setPanel(true)}
            onReset={reset}
          />
          <FilterSortPanel open={panel} onClose={() => setPanel(false)} onReset={reset} anchor={anchor}>
            <FilterGroup title="show">
              <FilterSwitch
                label="no entry yet"
                description="only arms that have not taken an entry this day"
                on={quietOnly}
                onChange={setQuietOnly}
              />
            </FilterGroup>
            <SortSection sorts={ARM_SORTS} choice={sort} fallback="read" onChange={setSort} />
          </FilterSortPanel>
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fill, minmax(min(230px, 100%), 1fr))",
              gap: "0.6rem",
            }}
          >
            {shown.map((a) => {
              const remaining = cadenceRemaining(data?.timeline ?? [], a.arm, now);
              const lastFill = parseSuiteTs(a.lastFillTs);
              const refusals = Object.entries(a.refusals).sort((x, y) => y[1] - x[1]);
              return (
                <div
                  key={a.arm}
                  style={{
                    border: "1px solid var(--border)",
                    borderRadius: 6,
                    padding: "0.55rem 0.65rem",
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
                    <strong>{a.arm}</strong>
                    <span className={a.fills > 0 ? "pnl-pos" : "muted"} style={{ fontSize: 12 }}>
                      {a.fills} {a.fills === 1 ? "entry" : "entries"}
                    </span>
                  </div>

                  <div style={{ fontSize: 12, marginTop: "0.35rem" }}>
                    {remaining !== null ? (
                      <span style={{ color: OUTCOME_COLOR_OF["cadence_blocked"] }}>
                        next entry in <strong>{fmtGap(remaining)}</strong>
                      </span>
                    ) : a.lastRefusal !== null ? (
                      <span className="muted">
                        held by <strong>{a.lastRefusal}</strong>
                      </span>
                    ) : (
                      <span className="pnl-pos">eligible</span>
                    )}
                  </div>

                  {/* Fills per OPPORTUNITY, not fills alone. With every arm on unbounded capital and
                    the same market, this ratio and the rule that consumed the rest IS the
                    experiment: on 2026-08-11 control took 9 of 1,505 and the binding rule was the
                    duplicate check, not the cadence everyone assumed. */}
                  <div className="muted" style={{ fontSize: 11, marginTop: "0.25rem" }}>
                    {a.fills} of {a.attempts.toLocaleString()} opportunities
                    {a.attempts > 0 && ` · ${((a.fills / a.attempts) * 100).toFixed(1)}%`}
                  </div>

                  <div className="muted" style={{ fontSize: 11, marginTop: "0.15rem" }}>
                    {lastFill !== null
                      ? `last fill ${etClock(a.lastFillTs)} · ${fmtGap((now - lastFill) / 1000)} ago`
                      : "no fill yet today"}
                  </div>

                  {/* The count that would have stopped a debrief calling a two-position arm a
                    validated thesis. On the card, not in a tooltip. */}
                  {a.fills > 0 && a.fills < 5 && (
                    <div style={{ fontSize: 11, marginTop: "0.15rem", color: OUTCOME_COLOR_OF["no_fill"] }}>
                      {a.fills} {a.fills === 1 ? "entry" : "entries"} — too few to read
                    </div>
                  )}

                  {/* An arm evaluating every tick and never filling is the failure this rail exists to
                    catch, and one day cannot show it — today looks identical to "quiet this
                    morning". Escalates to a warning once it has sat out more than one session. */}
                  {a.sessionsWithFills === 0 && a.sessionsSeen > 0 && (
                    <div
                      style={{
                        fontSize: 11,
                        marginTop: "0.15rem",
                        color: a.sessionsSeen > 1 ? OUTCOME_COLOR_OF["gate_blocked"] : undefined,
                      }}
                      className={a.sessionsSeen > 1 ? undefined : "muted"}
                      title="Enabled and evaluating, but it has never taken an entry. Check the dominant refusal — a gate may be holding it out permanently rather than situationally."
                    >
                      no entries in {a.sessionsSeen} {a.sessionsSeen === 1 ? "session" : "sessions"}
                    </div>
                  )}
                  {a.sessionsWithFills > 0 && a.sessionsWithFills < a.sessionsSeen && (
                    <div className="muted" style={{ fontSize: 11, marginTop: "0.15rem" }}>
                      traded {a.sessionsWithFills} of {a.sessionsSeen} sessions
                    </div>
                  )}

                  {/* Double stops: price crossed BOTH short strikes in one session, so both sides were
                    paid to close and nothing was collected. A single-side stop is the design working
                    and averages about -$15; a double averages -$149, and 4.5% of the sample era's
                    trades carry 47% of every stop-related dollar lost. The most direct read on
                    whether an arm's stop policy is working, and it was buried in deep analytics. */}
                  {a.doubleStoppedToday !== null && (a.resolvedToday ?? 0) > 0 && (
                    <div
                      style={{ fontSize: 11, marginTop: "0.15rem" }}
                      className={a.doubleStoppedToday === 0 ? "muted" : undefined}
                      title="Both short sides stopped in the same session — the whipsaw case, and the only outcome that can lose multiples of the credit."
                    >
                      <span style={a.doubleStoppedToday > 0 ? { color: OUTCOME_COLOR_OF["gate_blocked"] } : undefined}>
                        {a.doubleStoppedToday} double-stopped
                      </span>{" "}
                      of {a.resolvedToday} resolved
                      {a.doubleStoppedToday > 0 && ` · ${((a.doubleStoppedToday / (a.resolvedToday || 1)) * 100).toFixed(1)}%`}
                    </div>
                  )}

                  {/* Refusals as a proportion bar: which rule is actually doing the
                    work on this arm today, at a glance and without a table. */}
                  {refusals.length > 0 && (
                    <>
                      <div style={{ display: "flex", height: 5, marginTop: "0.4rem", borderRadius: 3, overflow: "hidden" }}>
                        {refusals.map(([outcome, n]) => (
                          <span
                            key={outcome}
                            title={`${OUTCOME_LABEL_OF[outcome] ?? outcome}: ${n}`}
                            style={{
                              width: `${(n / (a.attempts - a.fills || 1)) * 100}%`,
                              background: OUTCOME_COLOR_OF[outcome] ?? "var(--text-dim)",
                            }}
                          />
                        ))}
                      </div>
                      <div className="muted" style={{ fontSize: 11, marginTop: "0.3rem" }}>
                        {refusals
                          .slice(0, 3)
                          .map(([outcome, n]) => `${OUTCOME_LABEL_OF[outcome] ?? outcome} ${n}`)
                          .join(" · ")}
                      </div>
                    </>
                  )}
                </div>
              );
            })}
          </div>
        </>
      )}
    </Card>
  );
}

const LANE_H = 22;
const SESSION_START_MIN = 9 * 60 + 30;
const SESSION_END_MIN = 16 * 60;

/**
 * Minute of the day in ET — the only clock this chart's axis knows.
 *
 * This used to read the browser's local clock, which is right only for a viewer sitting in ET.
 * Two zones west, an attempt stamped 10:00 ET became 08:00 and was plotted 120 minutes left of a
 * 09:30-anchored axis: off the left edge of the viewBox entirely for the first hour and a half of
 * the session, and over the arm-label gutter for the hour after that. On 2026-08-13 that put 15 of
 * the day's 34 fills outside the canvas and 11 more underneath the labels, which reads exactly like
 * an arm that barely traded.
 */

const TIMELINE_HELP: CardHelpContent = {
  title: "Reading the entry attempts",
  body: (
    <>
      <HelpSection title="What a mark is">
        <p>
          Every evaluated opportunity, filled or refused, one lane per arm across the regular session in Eastern time. A wide mark is a
          fill, painted over the refusals that follow it; a thin one is a refusal, coloured by the rule that stopped it.
        </p>
      </HelpSection>
      <HelpSection title="Why it is drawn this way">
        <p>
          The axis is the whole session, so a lane that stops half way reads as an arm that stopped, not a chart that ran out. Hover a mark
          for the reason, the blocking strike and any wait still to run.
        </p>
      </HelpSection>
    </>
  ),
};

/**
 * One lane per arm across the session, every evaluated entry marked by outcome.
 *
 * When an arm goes quiet this says immediately whether it was the cadence, the
 * sign rule, or a gate — the diagnosis that was missing on the day a MEIC arm
 * took zero trades and nothing recorded which gate had refused each tick.
 *
 * Drawn against the whole RTH session rather than only the range that has data,
 * so a lane that stops half way reads as an arm that stopped rather than as the
 * chart running out — the same reason the flies timeline breaks its lines
 * across gaps instead of interpolating.
 */
export function AttemptTimeline({
  module,
  mode,
  date = null,
  scope = NO_ATTEMPTS_SCOPE,
}: {
  module: AttemptsModule;
  mode: TradingMode;
  date?: string | null;
  scope?: AttemptsScope;
}) {
  const { data, isPending } = useAttempts(module, mode, date, scope);
  const [hover, setHover] = useState<AttemptRow | null>(null);
  const [sort, setSort] = useSortChoice(`attempt-lanes-${module}`, "read");
  const [armOnly, setArmOnly] = useState<string | null>(null);
  const [marks, setMarks] = useState<"all" | "fills">("all");
  const [panel, setPanel] = useState(false);
  const anchor = useRef<HTMLButtonElement>(null);
  const allRows = data?.timeline ?? [];
  const everyArm = data?.arms ?? [];
  const option = ARM_SORTS.find((s) => s.id === sort.id) ?? ARM_SORTS[0];
  const shownArms = sortRows(armOnly === null ? everyArm : everyArm.filter((a) => a.arm === armOnly), option, sort.reversed);
  const arms = shownArms.map((a) => a.arm);
  const rows = marks === "fills" ? allRows.filter((r) => r.outcome === "filled") : allRows;
  const changed = (armOnly !== null ? 1 : 0) + (marks !== "all" ? 1 : 0) + (sort.id !== "read" || sort.reversed ? 1 : 0);
  const reset = () => {
    setArmOnly(null);
    setMarks("all");
    setSort({ id: "read", reversed: false });
  };

  const width = 1150;
  const pad = { l: 92, r: 12, t: 18, b: 24 };
  const height = pad.t + pad.b + Math.max(arms.length, 1) * LANE_H;
  const X = (min: number) => pad.l + ((min - SESSION_START_MIN) / (SESSION_END_MIN - SESSION_START_MIN)) * (width - pad.l - pad.r);

  // Hour gridlines, plus the 6-minute ticks the cadence is measured in — light
  // enough to read as texture rather than as data.
  const hourTicks: number[] = [];
  for (let m = SESSION_START_MIN; m <= SESSION_END_MIN; m += 60) hourTicks.push(m);

  return (
    <Card
      title={`Entry attempts${data?.tradeDate != null ? ` (${data.tradeDate})` : ""}`}
      collapseKey={`attempt-timeline-${module}`}
      help={TIMELINE_HELP}
      controls={
        allRows.length > 0 ? <FilterSortButton changed={changed} open={panel} onOpen={() => setPanel(!panel)} anchor={anchor} /> : null
      }
    >
      {isPending ? (
        <CardWait shape="chart" height="17rem" />
      ) : allRows.length === 0 ? (
        <p className="muted">nothing recorded for this day</p>
      ) : (
        <>
          <FilterSummary
            parts={[
              armOnly ?? "every arm",
              marks === "fills" ? "fills only" : "every attempt",
              `by ${option?.label ?? sort.id}${sort.reversed ? ", reversed" : ""}`,
            ]}
            note={`${String(rows.length)} of ${String(allRows.length)} marks`}
            changed={changed}
            onOpen={() => setPanel(true)}
            onReset={reset}
          />
          <FilterSortPanel open={panel} onClose={() => setPanel(false)} onReset={reset} anchor={anchor}>
            <FilterGroup title="arm">
              <div className="ldg-windows" role="group" aria-label="Arm">
                <button
                  type="button"
                  className={armOnly === null ? "ldg-win is-on" : "ldg-win"}
                  aria-pressed={armOnly === null}
                  onClick={() => setArmOnly(null)}
                >
                  all
                </button>
                {everyArm.map((a) => (
                  <button
                    key={a.arm}
                    type="button"
                    className={armOnly === a.arm ? "ldg-win is-on" : "ldg-win"}
                    aria-pressed={armOnly === a.arm}
                    onClick={() => setArmOnly(a.arm)}
                  >
                    {a.arm}
                  </button>
                ))}
              </div>
            </FilterGroup>
            <FilterGroup title="marks">
              <ChoiceGroup
                label="Marks"
                value={marks}
                options={[
                  { id: "all", label: "every attempt" },
                  { id: "fills", label: "fills only" },
                ]}
                onChange={setMarks}
              />
            </FilterGroup>
            <SortSection sorts={ARM_SORTS} choice={sort} fallback="read" onChange={setSort} />
          </FilterSortPanel>
          <svg
            viewBox={`0 0 ${width} ${height}`}
            role="img"
            aria-label="entry attempt timeline"
            style={{ width: "100%", height: "auto", display: "block" }}
            onMouseLeave={() => setHover(null)}
          >
            {hourTicks.map((m) => (
              <g key={m}>
                <line x1={X(m)} x2={X(m)} y1={pad.t - 4} y2={height - pad.b} stroke="var(--chart-grid)" strokeWidth={1} />
                <text x={X(m)} y={height - pad.b + 14} fontSize={10} fill={AXIS_MUTED} textAnchor="middle">
                  {`${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}`}
                </text>
              </g>
            ))}
            {arms.map((arm, i) => {
              const y = pad.t + i * LANE_H;
              return (
                <g key={arm}>
                  <text x={pad.l - 8} y={y + LANE_H / 2 + 3} fontSize={11} fill={AXIS_MUTED} textAnchor="end">
                    {arm}
                  </text>
                  <line x1={pad.l} x2={width - pad.r} y1={y + LANE_H / 2} y2={y + LANE_H / 2} stroke="var(--chart-grid)" strokeWidth={1} />
                  {rows
                    .filter((r) => r.arm === arm)
                    // Fills last, so they paint OVER the refusals rather than under them. SVG draws
                    // in document order and the rows arrive in time order, so a fill was buried by
                    // any refusal landing on the same pixel column a few seconds later — and at a
                    // 15s poll there are always several. The sort is stable, so time order survives
                    // within each group.
                    .sort((x, y) => Number(x.outcome === "filled") - Number(y.outcome === "filled"))
                    .map((r, j) => {
                      const min = etMinuteOfDay(r.ts);
                      if (min === null) return null;
                      const filled = r.outcome === "filled";
                      return (
                        <rect
                          key={`${arm}-${j}`}
                          x={X(min) - (filled ? 2 : 1)}
                          y={y + (filled ? 3 : 7)}
                          width={filled ? 4 : 2}
                          height={filled ? LANE_H - 6 : LANE_H - 14}
                          fill={OUTCOME_COLOR_OF[r.outcome] ?? "var(--text-dim)"}
                          opacity={filled ? 1 : 0.75}
                          onMouseEnter={() => setHover(r)}
                        />
                      );
                    })}
                </g>
              );
            })}
          </svg>

          <div className="legend-row" style={{ marginTop: "0.4rem" }}>
            {OUTCOMES.filter((o) => rows.some((r) => r.outcome === o.key)).map((o) => (
              <span key={o.key} className="muted" style={{ fontSize: 11, marginRight: "0.8rem" }}>
                <i style={{ background: o.color, display: "inline-block", width: 8, height: 8, marginRight: 4 }} />
                {o.label}
              </span>
            ))}
          </div>

          <p className="muted" style={{ fontSize: 12, minHeight: "1.2em", margin: "0.35rem 0 0" }}>
            {hover !== null
              ? `${etClock(hover.ts)} ${hover.arm} — ${OUTCOME_LABEL_OF[hover.outcome] ?? hover.outcome}` +
                (hover.blockDetail !== null ? ` (${hover.blockDetail})` : "") +
                (hover.blockingStrike !== null ? ` at ${hover.blockingStrike}` : "") +
                (hover.secondsUntilCadenceClear !== null ? `, ${Math.round(hover.secondsUntilCadenceClear)}s still to wait` : "") +
                (hover.spot !== null ? ` · spot ${hover.spot.toFixed(2)}` : "")
              : "hover a mark for the reason"}
          </p>
        </>
      )}
    </Card>
  );
}

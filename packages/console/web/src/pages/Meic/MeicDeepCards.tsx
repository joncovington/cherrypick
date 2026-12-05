import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import type { TradingMode } from "@console/shared";
import { Card } from "../../components/DataTable";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Section } from "../../components/Section";
import { SessionCalendar, calendarUntil } from "../../components/performance/SessionCalendar";
import { getJson, useModulePerformance } from "../../lib/api";
import { scopedSessionDays } from "../../lib/sessionDays";
import { BreakdownsPanel, type BreakdownCut, type BreakdownRow } from "./MeicBreakdownsPanel";

interface DeepAnalytics {
  calendar: Array<{ date: string; net: number; trades: number }>;
  nlv: Array<{ date: string; nlv: number }>;
  byDelta: BreakdownRow[];
  byWing: BreakdownRow[];
  bySymbol: BreakdownRow[];
  byWeekday: BreakdownRow[];
  byHour: BreakdownRow[];
}

/** The deep read's query. `ready` false holds it: the page does not know its era yet, and a read
 *  for the era it would then drop is a second pass over the ledger for nothing. */
export function deepQuery(mode: TradingMode, symbol: string | null, profile: string | null, era: string | null, ready: boolean) {
  const params = new URLSearchParams({ mode });
  if (symbol !== null) params.set("symbol", symbol);
  if (profile !== null) params.set("profile", profile);
  if (era !== null) params.set("era", era);
  return {
    queryKey: ["meic-deep", mode, symbol, profile, era],
    queryFn: () => getJson<DeepAnalytics>(`/api/meic/deep?${params.toString()}`),
    refetchInterval: 60_000,
    enabled: ready,
  };
}

/** `loading` covers a held read as well as one in flight: neither has anything to draw. */
function useDeep(mode: TradingMode, symbol: string | null, profile: string | null, era: string | null, ready = true) {
  const { data, isPending } = useQuery<DeepAnalytics>(deepQuery(mode, symbol, profile, era, ready));
  return { data, loading: isPending };
}

function NlvChart({ points }: { points: Array<{ date: string; nlv: number }> }) {
  if (points.length < 2) return <p className="muted">no EOD summaries yet</p>;
  const width = 720;
  const height = 160;
  const m = { l: 8, r: 8, t: 8, b: 8 };
  const ys = points.map((p) => p.nlv);
  const y0 = Math.min(...ys);
  const y1 = Math.max(...ys);
  const rising = ys[ys.length - 1]! >= ys[0]!;
  const sx = (i: number) => m.l + (i / (points.length - 1)) * (width - m.l - m.r);
  const sy = (v: number) => m.t + ((y1 - v) / Math.max(y1 - y0, 1)) * (height - m.t - m.b);
  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      role="img"
      aria-label="NLV over time"
      style={{ width: "100%", height: "auto", display: "block" }}
    >
      <polyline
        points={points.map((p, i) => `${sx(i).toFixed(1)},${sy(p.nlv).toFixed(1)}`).join(" ")}
        fill="none"
        stroke={rising ? "var(--pos)" : "var(--neg)"}
        strokeWidth={1.6}
      />
    </svg>
  );
}

const WEEK = ["Mon", "Tue", "Wed", "Thu", "Fri"];

/** The weekday cut as the week runs: the read hands it over by name, Fri first. */
function inWeekOrder(rows: BreakdownRow[]): BreakdownRow[] {
  return [...rows].sort((a, b) => WEEK.indexOf(a.bucket) - WEEK.indexOf(b.bucket));
}

/** The scope's cuts, in the order the panel draws them. An arm's page leaves the symbol cut out. */
function cuts(data: DeepAnalytics | undefined, withSymbol: boolean): BreakdownCut[] {
  return [
    { title: "By short-call delta", head: "delta", rows: data?.byDelta },
    { title: "By wing width", head: "wing", rows: data?.byWing },
    ...(withSymbol ? [{ title: "By symbol", head: "symbol", rows: data?.bySymbol }] : []),
    { title: "By weekday", head: "weekday", rows: data?.byWeekday === undefined ? undefined : inWeekOrder(data.byWeekday) },
    { title: "By entry hour (ET) — * is off-session", head: "hour", rows: data?.byHour },
  ];
}

const NLV_HELP: CardHelpContent = {
  title: "Account value (NLV)",
  body: (
    <HelpSection title="Why it is unscoped">
      <p>
        closing_nlv is a broker balance for the whole account, and the daily summary carries no arm column to group it by, so the page's
        symbol, arm and era filters do not narrow this line. It is written only by the end-of-day report, so paper mode has none.
      </p>
    </HelpSection>
  ),
};

/** The era's breakdowns (delta, wing, symbol, weekday, entry hour), narrowed to `profile` when given:
 *  what an arm's page shows in place of a single day's split. */
export function MeicBreakdowns({
  mode,
  symbol,
  profile,
  era,
}: {
  mode: TradingMode;
  symbol: string | null;
  profile: string | null;
  era: string | null;
}) {
  const { data, loading } = useDeep(mode, symbol, profile, era);
  return (
    <Section concept="edge" tag="breakdowns" question="Where does its net come from, over the era?">
      <BreakdownsPanel scope={profile ?? "the arms"} cuts={cuts(data, false)} loading={loading} />
    </Section>
  );
}

/**
 * The sessions tab's calendar, laid out as every arm page's is (`SessionCalendar`): the scope's own
 * closed net per session (the deep read, narrowed by the symbol and arm pickers and the era), over
 * the module's marks from the arms' calendars (holidays, early closes, the sessions the loop ran and
 * the ones it was down for part of). A picked arm no longer trading ends at its last day.
 */
function MeicSessionsCalendar({
  mode,
  profile,
  nets,
  netsLoading,
  onPick,
}: {
  mode: TradingMode;
  profile: string | null;
  nets: Array<{ date: string; net: number }>;
  netsLoading: boolean;
  onPick?: (date: string) => void;
}) {
  // Every era: the marks are dates, and the page's era may reach past the current one. Read from
  // the card's first draw, beside the nets and not after them: it is the slower of the two.
  const { data: perf, isLoading, isError } = useModulePerformance("meic", "ALL", mode);
  const groups = perf?.groups;
  const picked = profile === null ? undefined : groups?.find((g) => g.tag === profile);
  const days = useMemo(
    () =>
      scopedSessionDays(
        nets,
        (groups ?? []).map((g) => g.calendar ?? []),
      ),
    [nets, groups],
  );
  // Held until the marks land, so a holiday never reads unknown and then turns closed.
  if (isLoading || netsLoading) return <span className="skeleton skeleton-text" style={{ width: "40%" }} />;
  return (
    <>
      <SessionCalendar days={days} until={picked === undefined ? null : calendarUntil(picked)} onPick={onPick} />
      {isError && <p className="muted sc-note">The arms&apos; calendars did not load, so holidays and $0 sessions read as unknown here.</p>}
    </>
  );
}

const NO_NETS: Array<{ date: string; net: number }> = [];

export function MeicDeepCards({
  mode,
  symbol = null,
  profile = null,
  era = null,
  ready = true,
  onPickSession,
}: {
  mode: TradingMode;
  symbol?: string | null;
  profile?: string | null;
  era?: string | null;
  /** False until the page knows its era: the deep read waits. */
  ready?: boolean;
  /** Opens a session from its calendar cell. */
  onPickSession?: (date: string) => void;
}) {
  const { data, loading } = useDeep(mode, symbol, profile, era, ready);
  return (
    <>
      <Section concept="hist" tag="calendar" question="Which days made money?">
        <Card title="Closed net by session (after every cost)" className="lv-12">
          <MeicSessionsCalendar
            mode={mode}
            profile={profile}
            nets={data?.calendar ?? NO_NETS}
            netsLoading={loading}
            onPick={onPickSession}
          />
        </Card>
      </Section>

      {/* Paper mode has no NLV and cannot have one: `closing_nlv` is written only by
          `db.cmd_save_daily_summary`, reachable solely from the agent-driven /eod-report, and it is
          a BROKER fact rather than something derivable from ic_trades -- the session roll-up
          deliberately does not invent it. Rendering an empty chart in paper was reporting an
          absence as a flat line. */}
      {mode === "live" && (
        <Section concept="stand" tag="account" question="What is the account worth?">
          <Card title="Account value (NLV) over time" className="lv-12" help={NLV_HELP} flag="account-level · unscoped">
            {loading ? <span className="skeleton skeleton-text" style={{ width: "40%" }} /> : <NlvChart points={data?.nlv ?? []} />}
          </Card>
        </Section>
      )}

      <Section concept="edge" tag="breakdowns" question="Where does the net come from?">
        <BreakdownsPanel scope={profile ?? "the arms"} cuts={cuts(data, true)} loading={loading} />
      </Section>
    </>
  );
}

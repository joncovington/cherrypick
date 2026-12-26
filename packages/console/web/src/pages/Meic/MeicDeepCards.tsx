import { useQuery } from "@tanstack/react-query";
import type { TradingMode } from "@console/shared";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Section } from "../../components/Section";
import { getJson } from "../../lib/api";
import { BreakdownsPanel, type BreakdownCut, type BreakdownRow } from "./MeicBreakdownsPanel";

interface DeepAnalytics {
  /** A day holding a condor without recorded fees has no net (null): its cell reads n/r. */
  calendar: Array<{ date: string; net: number | null; trades: number }>;
  nlv: Array<{ date: string; nlv: number }>;
  byDelta: BreakdownRow[];
  byWing: BreakdownRow[];
  bySymbol: BreakdownRow[];
  byWeekday: BreakdownRow[];
  byHour: BreakdownRow[];
}

/** The scope's deep read. `ready` false holds it: the page does not know its era yet, and a read
 *  for the era it would then drop is a second pass over the ledger for nothing. `loading` covers a
 *  held read as well as one in flight: neither has anything to draw. */
export function useDeep(mode: TradingMode, symbol: string | null, profile: string | null, era: string | null, ready = true) {
  const params = new URLSearchParams({ mode });
  if (symbol !== null) params.set("symbol", symbol);
  if (profile !== null) params.set("profile", profile);
  if (era !== null) params.set("era", era);
  const { data, isPending } = useQuery<DeepAnalytics>({
    queryKey: ["meic-deep", mode, symbol, profile, era],
    queryFn: () => getJson<DeepAnalytics>(`/api/meic/deep?${params.toString()}`),
    refetchInterval: 60_000,
    enabled: ready,
  });
  return { data, loading: isPending };
}

export function NlvChart({ points }: { points: Array<{ date: string; nlv: number }> }) {
  if (points.length < 2) return <p className="muted">no end-of-day balance recorded yet</p>;
  const width = 720;
  const height = 160;
  const m = { l: 8, r: 8, t: 8, b: 8 };
  const ys = points.map((p) => p.nlv);
  const y0 = Math.min(...ys);
  const y1 = Math.max(...ys);
  const rising = ys[ys.length - 1]! >= ys[0]!;
  const sx = (i: number) => m.l + (i / (points.length - 1)) * (width - m.l - m.r);
  const sy = (v: number) => m.t + ((y1 - v) / Math.max(y1 - y0, 1)) * (height - m.t - m.b);
  const colour = rising ? "var(--pos)" : "var(--neg)";
  return (
    <>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label="NLV over time"
        style={{ width: "100%", height: "auto", display: "block" }}
      >
        <polyline
          points={points.map((p, i) => `${sx(i).toFixed(1)},${sy(p.nlv).toFixed(1)}`).join(" ")}
          fill="none"
          stroke={colour}
          strokeWidth={1.6}
        />
      </svg>
      <div className="pf-legend pf-legend-small">
        <span>
          <span className="pf-swatch" style={{ background: colour }} aria-hidden="true" />
          Account value (NLV)
        </span>
      </div>
    </>
  );
}

/** An arm's cuts, in the order the panel draws them. */
function cuts(data: DeepAnalytics | undefined): BreakdownCut[] {
  return [
    { title: "By short-call delta", head: "delta", rows: data?.byDelta },
    { title: "By wing width", head: "wing", rows: data?.byWing },
    { title: "By weekday", head: "weekday", rows: data?.byWeekday },
    { title: "By entry hour (ET) — * is off-session", head: "hour", rows: data?.byHour },
  ];
}

export const NLV_HELP: CardHelpContent = {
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
      <BreakdownsPanel arm={profile} cuts={cuts(data)} loading={loading} />
    </Section>
  );
}

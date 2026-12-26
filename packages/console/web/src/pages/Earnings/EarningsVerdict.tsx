import { useQuery } from "@tanstack/react-query";
import { Link, Navigate, useSearchParams } from "react-router-dom";
import type { Verdict, VerdictArm, VerdictResult } from "@console/shared";
import { armHref, armParamTarget } from "../../components/armpage/ModuleArmPage";
import { AXIS_FONT, CHART_GRID, CHART_GRID_STRONG } from "../../components/Charts";
import { HelpSection, HelpWarn, type CardHelpContent } from "../../components/CardHelp";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { fmtMoney } from "../../lib/format";
import { useMeasure } from "../../lib/useMeasure";
import { getJson } from "../../lib/api";
import { EarningsArmCards } from "./EarningsArmCards";
import { CardWait } from "../../components/CardWait";

/**
 * earnings' strategy verdict: one question per arm -- is there an edge after costs, and how sure are
 * we -- drawn from the module's own derivation (`strategy_report --json`, `cherrypick.earnings.verdict`);
 * nothing here computes a figure. It is read in two places. The performance tab opens on every arm's
 * edge in one chart (`EarningsEdgeSection`) above one card per arm (`EarningsArmCards`), and each arm's page
 * opens on its own (`EarningsArmEdge`). The shared slides beside it (record, costs, analysis) describe
 * the ledger and judge nothing: the verdict is these sections'. Each arm is read on its own, never
 * pooled into its control, and no trade count is called "significant". The interval resamples
 * earnings EVENTS, because every strategy opens on the same name the same night -- ten trades on one
 * report are one draw. The verdict reads the paper ledger, controls only, flagged rows left out unless
 * asked; each section states that scope, because the slides beside it read every row.
 */

/** The section's name on an arm's page, and its jump there. */
export const EDGE_LABEL = "edge after costs";

export function useVerdict(era: string | null, flagged: boolean) {
  return useQuery<VerdictResult>({
    queryKey: ["earnings-verdict", era, flagged],
    queryFn: async () => {
      const q = new URLSearchParams();
      if (era !== null) q.set("era", era);
      if (flagged) q.set("flagged", "1");
      return getJson<VerdictResult>(`/api/earnings/verdict?${q.toString()}`);
    },
    refetchInterval: 120_000,
  });
}

export const pctFmt = (v: number) => `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`;

/** Where an interval sits against zero -- a statistical fact, stated, never a tone. */
export function intervalRead(a: VerdictArm): string {
  const ci = a.ci.ror_pct;
  if (ci === null) return "too few events for an interval";
  if (ci[0] > 0) return "interval above zero";
  if (ci[1] < 0) return "interval below zero";
  return "interval spans zero";
}

function armLabel(a: VerdictArm): string {
  return a.strategy.replaceAll("_", " ");
}

export const COVARIATE_LABEL: Record<string, string> = {
  term_structure: "term structure",
  iv_rv_ratio: "IV / RV",
  winrate: "historical winrate",
  expected_move_pct: "expected move",
  implied_vs_avg_actual: "implied ÷ average actual move",
};

/** A path in the verdict's scope: `?flagged=1` while flagged rows are included. */
function withScope(path: string, flagged: boolean): string {
  return flagged ? `${path}?flagged=1` : path;
}

/** The verdict's one scope switch, `?flagged=1`, shared by the performance tab's chart and an arm's page. */
export function useVerdictScope() {
  const [params, setParams] = useSearchParams();
  const flagged = params.get("flagged") === "1";
  const toggleFlagged = () => {
    const next = new URLSearchParams(params);
    if (flagged) next.delete("flagged");
    else next.set("flagged", "1");
    setParams(next, { replace: true });
  };
  return { flagged, toggleFlagged };
}

/** The verdict's scope, stated wherever its figures are: it reads the controls only and leaves the
 *  flagged rows out unless asked, so its nets need not match a read of every row beside it. The
 *  flagged-rows switch is drawn while some row is flagged, or while it is on (so it can be turned off). */
export function VerdictScope({ v, flagged, onToggle }: { v: Verdict; flagged: boolean; onToggle: () => void }) {
  const excludedN = v.excluded.reduce((s, e) => s + e.n, 0);
  return (
    <div className="muted" style={{ fontSize: 12, display: "flex", gap: "0.75rem", alignItems: "center", flexWrap: "wrap" }}>
      <span>
        controls only · net = gross − every cost · {Math.round(v.ci_level * 100)}% intervals resample earnings events (seed{" "}
        {v.bootstrap.seed})
      </span>
      {(flagged || excludedN > 0) && (
        <button
          type="button"
          className={`chip ${flagged ? "scope-select-off-default" : ""}`}
          onClick={onToggle}
          title={v.flag_rules.map((r) => `${r.key}: ${r.note}`).join("\n")}
        >
          {flagged ? "including flagged rows" : `${excludedN} flagged rows left out`}
        </button>
      )}
    </div>
  );
}

/** The chart's own cutoff: below this many pixels of chart it puts each arm's name above its strip
 *  instead of beside it, where a name column beside the strip would leave the strip too short. */
const EDGE_NARROW_BELOW = 760;

/**
 * The edge chart: net ÷ capital at risk per arm, a dot at the point estimate and a line across its
 * 90% event-clustered interval, against one zero. One axis, so a $300 butterfly and a $3,000 iron
 * fly read on the same scale. A retired arm is drawn faint and says when it stopped. It is drawn at
 * the width its card has (`useMeasure`), so its text keeps its size; a narrow card (a tablet's
 * column, a phone) puts each name on a line of its own above the strip.
 */
function EdgeChart({ arms, hrefFor }: { arms: VerdictArm[]; hrefFor: (arm: string) => string }) {
  const [ref, width] = useMeasure(1150);
  const narrow = width < EDGE_NARROW_BELOW;
  const rowH = narrow ? 46 : 30;
  const m = narrow ? { l: 8, r: 56, t: 22, b: 8 } : { l: 300, r: 110, t: 22, b: 8 };
  const height = m.t + m.b + rowH * arms.length;
  const vals = arms.flatMap((a) => [a.ror_pct ?? 0, ...(a.ci.ror_pct ?? [])]);
  const span = Math.max(10, ...vals.map((v) => Math.abs(v)));
  const lo = -span * 1.05;
  const hi = span * 1.05;
  const X = (v: number) => m.l + ((v - lo) / (hi - lo)) * (width - m.l - m.r);
  // Half the ticks on a phone, where a label every 10% would touch its neighbour.
  const step = (span > 60 ? 50 : span > 30 ? 20 : 10) * (width < 480 ? 2 : 1);
  const ticks: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(v);

  return (
    <div ref={ref}>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label="net as a share of capital at risk, by arm, with 90% intervals"
        style={{ width: "100%", height: "auto", display: "block" }}
      >
        {ticks.map((v) => (
          <g key={v}>
            <line
              x1={X(v)}
              y1={m.t - 6}
              x2={X(v)}
              y2={height - m.b}
              stroke={v === 0 ? CHART_GRID_STRONG : CHART_GRID}
              strokeWidth={v === 0 ? 1.5 : 1}
            />
            <text x={X(v)} y={m.t - 10} textAnchor="middle" {...AXIS_FONT}>
              {v === 0 ? "0" : pctFmt(v)}
            </text>
          </g>
        ))}
        {arms.map((a, i) => {
          // Narrow: the name and its count on a line of their own, the strip under them.
          const top = m.t + rowH * i;
          const y = narrow ? top + rowH - 12 : top + rowH / 2;
          const textY = narrow ? top + 16 : y + 4;
          const point = a.ror_pct;
          const ci = a.ci.ror_pct;
          const color = point === null ? "var(--text-muted)" : point >= 0 ? "var(--pos)" : "var(--neg)";
          const faint = a.retired !== null;
          const count = faint ? `retired ${a.retired}` : `n ${a.n}`;
          return (
            <Link key={a.arm} to={hrefFor(a.arm)} aria-label={`${armLabel(a)}: open its page`}>
              <g opacity={faint ? 0.45 : 1} style={{ cursor: "pointer" }}>
                <title>
                  {`${armLabel(a)} · ${a.n} trades over ${a.ci.events} events\n` +
                    `net ${fmtMoney(a.net)} on ${fmtMoney(a.capital_at_risk)} at risk = ${point === null ? "—" : pctFmt(point)}\n` +
                    (ci === null ? "no interval" : `90% interval ${pctFmt(ci[0])} to ${pctFmt(ci[1])} · ${intervalRead(a)}`)}
                </title>
                {/* the whole row is the hit target, not just the dot */}
                <rect x={0} y={top} width={width} height={rowH} fill="transparent" />
                <text x={8} y={textY} fontSize={13} fill="var(--text)">
                  {armLabel(a)}
                  {narrow && (
                    <tspan {...AXIS_FONT} fontFamily="var(--text-face)" fontSize={11} dx={8}>
                      {count}
                    </tspan>
                  )}
                </text>
                {!narrow && (
                  <text x={m.l - 12} y={textY} textAnchor="end" {...AXIS_FONT} fontSize={11}>
                    {count}
                  </text>
                )}
                {ci !== null && <line x1={X(ci[0])} y1={y} x2={X(ci[1])} y2={y} stroke={color} strokeWidth={2} strokeLinecap="round" />}
                {point !== null && <circle cx={X(point)} cy={y} r={5} fill={color} stroke="var(--card)" strokeWidth={2} />}
                <text x={width - m.r + 10} y={y + 4} {...AXIS_FONT} fontSize={11}>
                  {point === null ? "—" : pctFmt(point)}
                </text>
              </g>
            </Link>
          );
        })}
      </svg>
    </div>
  );
}

export function NotReady({ q }: { q: ReturnType<typeof useVerdict> }) {
  if (q.isLoading) return <CardWait shape="page" />;
  if (q.isError) return <p className="muted">the verdict could not be read</p>;
  return <p className="muted">{q.data?.error ?? "no verdict"}</p>;
}

const EDGE_HELP: CardHelpContent = {
  title: "Edge after costs",
  body: (
    <>
      <HelpSection title="What it shows">
        <p>
          Each strategy&apos;s net as a share of the capital it put at risk, a dot, and its 90% interval, the line. A dot right of zero with
          its whole line right of zero is an edge this sample can show; a line across zero is not yet a read either way.
        </p>
      </HelpSection>
      <HelpSection title="Why the interval counts reports">
        <p>
          Every strategy opens on the same name the same night, so ten trades on one report are one draw. The interval resamples the
          reports, not the trades.
        </p>
      </HelpSection>
      <HelpWarn title="Its own scope">
        <p>
          The verdict reads the paper ledger, each strategy&apos;s control only, and leaves the flagged rows out unless you include them.
          The arm list below reads every row, so the two nets need not match.
        </p>
      </HelpWarn>
    </>
  ),
};

/** Every arm's edge after costs in one chart, at the top of the performance tab. */
export function EarningsEdgeSection({ era }: { era: string | null }) {
  const { flagged, toggleFlagged } = useVerdictScope();
  const q = useVerdict(era, flagged);
  const v = q.data?.verdict ?? null;
  return (
    <Section concept="edge" tag={EDGE_LABEL} question="Which strategies show an edge after costs?">
      <Card title="net ÷ capital at risk, 90% interval" collapseKey="earnings-edge" help={EDGE_HELP} flag="paper ledger">
        {v === null ? (
          <NotReady q={q} />
        ) : (
          <>
            <VerdictScope v={v} flagged={flagged} onToggle={toggleFlagged} />
            <EdgeChart arms={v.arms} hrefFor={(arm) => withScope(armHref("earnings", arm), flagged)} />
            <div className="pf-legend pf-legend-small">
              <span>
                <span className="pf-swatch" style={{ background: "var(--pos)" }} aria-hidden="true" />
                net ÷ capital at risk above 0, dot with its 90% interval
              </span>
              <span>
                <span className="pf-swatch" style={{ background: "var(--neg)" }} aria-hidden="true" />
                below 0
              </span>
            </div>
          </>
        )}
      </Card>
    </Section>
  );
}

/**
 * earnings' performance tab: the edge chart, then one card per strategy arm and the advised twins'
 * cards set apart (`EarningsArmCards`), each opening the arm's page. An old link to the strategies board's drill-down (`/earnings/strategies?arm=`, which the
 * legacy `strategies` id resolves here) goes to the arm's page with the rest of its query.
 */
export function EarningsPerformance({ era }: { era: string | null }) {
  const [params] = useSearchParams();
  const target = armParamTarget(params, (name) => armHref("earnings", name));
  if (target !== null) return <Navigate to={target} replace />;
  return (
    <>
      <div className="pf-layout">
        <EarningsEdgeSection era={era} />
        <EarningsArmCards />
      </div>
    </>
  );
}

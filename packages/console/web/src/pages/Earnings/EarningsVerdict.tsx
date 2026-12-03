import { useQuery } from "@tanstack/react-query";
import { Link, Navigate, useSearchParams } from "react-router-dom";
import type { Verdict, VerdictArm, VerdictResult } from "@console/shared";
import { armHref } from "../../components/armpage/ModuleArmPage";
import { AXIS_FONT, CHART_GRID, CHART_GRID_STRONG } from "../../components/Charts";
import { DataCard, PnlCell } from "../../components/DataTable";
import { DivergingBars } from "../../components/grid/DivergingBars";
import { GridCard } from "../../components/grid/GridCard";
import { fmtMoney, fmtPct } from "../../lib/format";
import { getJson } from "../../lib/api";

/**
 * earnings' strategies page (2026-10-23): the verdict board. One question per arm -- is there an
 * edge after costs, and how sure are we -- drawn from the module's own derivation
 * (`strategy_report --json`, `cherrypick.earnings.verdict`); nothing here computes a figure.
 *
 * The verdict is this board's alone; the shared `performance` and `analysis` tabs beside it describe
 * the same ledger and judge nothing. Each arm is read on its own, never pooled into its control, and
 * no trade count is called "significant". The interval resamples earnings EVENTS, because every
 * strategy opens on the same name the same night -- ten trades on one report are one draw. Each arm
 * opens its own page (`/earnings/arm/<name>`), whose top section is this verdict for that arm
 * (`EarningsArmEdge`); an old `?arm=` link is sent there.
 */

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
export function withScope(path: string, flagged: boolean): string {
  return flagged ? `${path}?flagged=1` : path;
}

/** The verdict's one scope switch, `?flagged=1`, shared by the board and an arm's page. */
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
 *  flagged rows out unless asked, so its nets need not match a read of every row beside it. */
export function VerdictScope({ v, flagged, onToggle }: { v: Verdict; flagged: boolean; onToggle: () => void }) {
  const excludedN = v.excluded.reduce((s, e) => s + e.n, 0);
  return (
    <div className="muted" style={{ fontSize: 12, display: "flex", gap: "0.75rem", alignItems: "center", flexWrap: "wrap" }}>
      <span>
        controls only · net = gross − every cost · {Math.round(v.ci_level * 100)}% intervals resample earnings events (seed{" "}
        {v.bootstrap.seed})
      </span>
      <button
        type="button"
        className={`chip ${flagged ? "scope-select-off-default" : ""}`}
        onClick={onToggle}
        title={v.flag_rules.map((r) => `${r.key}: ${r.note}`).join("\n")}
      >
        {flagged ? "including flagged rows" : `${excludedN} flagged rows left out`}
      </button>
    </div>
  );
}

/**
 * The edge chart: net ÷ capital at risk per arm, a dot at the point estimate and a line across its
 * 90% event-clustered interval, against one zero. One axis, so a $300 butterfly and a $3,000 iron
 * fly read on the same scale. A retired arm is drawn faint and says when it stopped.
 */
function EdgeChart({ arms, armHref }: { arms: VerdictArm[]; armHref: (arm: string) => string }) {
  const width = 1150;
  const rowH = 30;
  const m = { l: 250, r: 150, t: 22, b: 8 };
  const height = m.t + m.b + rowH * arms.length;
  const vals = arms.flatMap((a) => [a.ror_pct ?? 0, ...(a.ci.ror_pct ?? [])]);
  const span = Math.max(10, ...vals.map((v) => Math.abs(v)));
  const lo = -span * 1.05;
  const hi = span * 1.05;
  const X = (v: number) => m.l + ((v - lo) / (hi - lo)) * (width - m.l - m.r);
  const step = span > 60 ? 50 : span > 30 ? 20 : 10;
  const ticks: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(v);

  return (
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
        const y = m.t + rowH * i + rowH / 2;
        const point = a.ror_pct;
        const ci = a.ci.ror_pct;
        const color = point === null ? "var(--text-muted)" : point >= 0 ? "var(--pos)" : "var(--neg)";
        const faint = a.retired !== null;
        return (
          <Link key={a.arm} to={armHref(a.arm)} aria-label={`${armLabel(a)}: open the drill-down`}>
            <g opacity={faint ? 0.45 : 1} style={{ cursor: "pointer" }}>
              <title>
                {`${armLabel(a)} · ${a.n} trades over ${a.ci.events} events\n` +
                  `net ${fmtMoney(a.net)} on ${fmtMoney(a.capital_at_risk)} at risk = ${point === null ? "—" : pctFmt(point)}\n` +
                  (ci === null ? "no interval" : `90% interval ${pctFmt(ci[0])} to ${pctFmt(ci[1])} · ${intervalRead(a)}`)}
              </title>
              {/* the whole row is the hit target, not just the dot */}
              <rect x={0} y={y - rowH / 2} width={width} height={rowH} fill="transparent" />
              <text x={8} y={y + 4} fontSize={13} fill="var(--text)">
                {armLabel(a)}
              </text>
              <text x={m.l - 12} y={y + 4} textAnchor="end" {...AXIS_FONT} fontSize={11}>
                {faint ? `retired ${a.retired}` : `n ${a.n}`}
              </text>
              {ci !== null && <line x1={X(ci[0])} y1={y} x2={X(ci[1])} y2={y} stroke={color} strokeWidth={2} strokeLinecap="round" />}
              {point !== null && <circle cx={X(point)} cy={y} r={5} fill={color} stroke="var(--card)" strokeWidth={2} />}
              <text x={width - m.r + 12} y={y + 4} {...AXIS_FONT} fontSize={11}>
                {point === null ? "—" : pctFmt(point)}
              </text>
            </g>
          </Link>
        );
      })}
    </svg>
  );
}

/** Cumulative net by trade number, with each measurement break as a faint tick and no label on the
 *  plot -- the names live in the hover and the integrity strip, where they cannot overlap. */
function CumulativeMini({ arm, breaks }: { arm: VerdictArm; breaks: Array<{ date: string; key: string }> }) {
  const pts = arm.cumulative;
  if (pts.length < 2) return <p className="muted">fewer than two closed trades</p>;
  const width = 360;
  const height = 120;
  const m = { l: 4, r: 4, t: 6, b: 6 };
  const ys = pts.map((p) => p.cumulative);
  const lo = Math.min(0, ...ys);
  const hi = Math.max(0, ...ys);
  const X = (i: number) => m.l + ((i - 1) / (pts.length - 1)) * (width - m.l - m.r);
  const Y = (v: number) => m.t + ((hi - v) / (hi - lo || 1)) * (height - m.t - m.b);
  const ticks = breaks
    .map((b) => ({ ...b, i: pts.find((p) => (p.opened ?? "") >= b.date)?.i }))
    .filter((b): b is { date: string; key: string; i: number } => b.i !== undefined && b.i > 1);
  const last = ys[ys.length - 1]!;
  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      role="img"
      aria-label={`cumulative net of ${armLabel(arm)} by trade`}
      // A fixed height, stretched to the card's width: a card with a long exit-reason list must not
      // shrink its line to a sliver. Strokes stay their own width under the stretch.
      preserveAspectRatio="none"
      style={{ width: "100%", height: 96, flexShrink: 0, display: "block" }}
    >
      <line x1={m.l} y1={Y(0)} x2={width - m.r} y2={Y(0)} stroke={CHART_GRID_STRONG} vectorEffect="non-scaling-stroke" />
      {ticks.map((b) => (
        <line key={`${b.key}-${b.date}`} x1={X(b.i)} y1={m.t} x2={X(b.i)} y2={height - m.b} stroke={CHART_GRID} strokeDasharray="2 3" vectorEffect="non-scaling-stroke">
          <title>{`${b.date} · ${b.key}`}</title>
        </line>
      ))}
      <polyline
        points={pts.map((p) => `${X(p.i).toFixed(1)},${Y(p.cumulative).toFixed(1)}`).join(" ")}
        fill="none"
        stroke={last >= 0 ? "var(--pos)" : "var(--neg)"}
        strokeWidth={2}
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  );
}

function ArmCard({ arm, breaks, href }: { arm: VerdictArm; breaks: Array<{ date: string; key: string }>; href: string }) {
  return (
    // The label is the link rather than `to`: GridCard appends the current query string to `to`,
    // and the arm's link may carry the scope (`?flagged=1`) already, so `to` would write two `?`s.
    <GridCard
      label={
        <Link to={href} className="gcard-label-link" title={`${armLabel(arm)}: trades, stops and covariates`}>
          {armLabel(arm)}
          {arm.retired !== null ? ` · retired ${arm.retired}` : ""}
        </Link>
      }
      span={4}
      h={304}
      foot={`${arm.n} trades · net ${fmtMoney(arm.net)} · without its worst 3 events ${fmtMoney(arm.concentration.net_ex_worst3)}`}
    >
      <CumulativeMini arm={arm} breaks={breaks} />
      <div className="card-subhead">net by exit reason</div>
      <DivergingBars
        rows={arm.by_exit_reason.map((r) => ({
          label: `${r.reason.replaceAll("_", " ")} · ${r.n}`,
          value: r.net,
        }))}
        format={fmtMoney}
      />
    </GridCard>
  );
}

export function NotReady({ q }: { q: ReturnType<typeof useVerdict> }) {
  if (q.isLoading) return <p className="muted">reading the verdict…</p>;
  if (q.isError) return <p className="muted">the verdict could not be read</p>;
  return <p className="muted">{q.data?.error ?? "no verdict"}</p>;
}

export function EarningsVerdict({ era }: { era: string | null }) {
  const [params] = useSearchParams();
  const { flagged, toggleFlagged } = useVerdictScope();
  const armParam = params.get("arm");
  const q = useVerdict(era, flagged);
  const v = q.data?.verdict ?? null;

  // An arm's page, carrying the verdict's scope with it.
  const hrefFor = (arm: string) => withScope(armHref("earnings", arm), flagged);
  if (armParam !== null) {
    // An old drill-down link: its arm's page, with the rest of its query (the scope included).
    const rest = new URLSearchParams(params);
    rest.delete("arm");
    const search = rest.toString();
    return <Navigate to={`${armHref("earnings", armParam)}${search === "" ? "" : `?${search}`}`} replace />;
  }

  if (v === null) return <NotReady q={q} />;
  const scopeLine = <VerdictScope v={v} flagged={flagged} onToggle={toggleFlagged} />;

  const live = v.arms.filter((a) => a.retired === null);
  return (
    <div className="grid-12">
      <div className="span-12">{scopeLine}</div>
      <GridCard
        label="edge after costs — net ÷ capital at risk, 90% interval"
        span={12}
        h={304}
        foot="a dot right of zero with its whole line right of zero is an edge this sample can show; a line across zero is not yet a read either way"
      >
        <EdgeChart arms={v.arms} armHref={hrefFor} />
      </GridCard>

      <div className="span-12">
        <DataCard
          title="Where the money goes (net of costs)"
          headers={[
            "arm",
            "trades",
            "win %",
            "gross",
            "costs",
            "net",
            "cost drag",
            "net ÷ risk",
            "90% interval",
            "without worst 3 events",
            "stops · green first",
          ]}
          numFrom={1}
          loading={false}
          rowCount={v.arms.length}
        >
          {v.arms.map((a) => (
            <tr key={a.arm} className={a.retired !== null ? "muted" : ""}>
              <td>
                <Link to={hrefFor(a.arm)}>{armLabel(a)}</Link>
              </td>
              <td>{a.n}</td>
              <td>{fmtPct(a.win_pct)}</td>
              <td>
                <PnlCell v={a.gross} />
              </td>
              <td>{fmtMoney(-a.costs)}</td>
              <td>
                <PnlCell v={a.net} />
              </td>
              <td title="costs ÷ premium at entry">{fmtPct(a.cost_drag_pct, 1)}</td>
              <td>{a.ror_pct === null ? "—" : pctFmt(a.ror_pct)}</td>
              <td className="muted">{a.ci.ror_pct === null ? "—" : `${pctFmt(a.ci.ror_pct[0])} to ${pctFmt(a.ci.ror_pct[1])}`}</td>
              <td>
                <PnlCell v={a.concentration.net_ex_worst3} />
              </td>
              <td title="stop exits, and how many were in the green first">
                {a.stops.n} · {a.stops.green_first}
              </td>
            </tr>
          ))}
        </DataCard>
      </div>

      {/* arm cards: direct children of the board's grid */}
      {[...live, ...v.arms.filter((a) => a.retired !== null)].map((a) => (
        <ArmCard key={a.arm} arm={a} breaks={v.breaks} href={hrefFor(a.arm)} />
      ))}
    </div>
  );
}

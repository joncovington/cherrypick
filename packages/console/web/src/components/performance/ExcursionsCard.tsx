import { fmtMoney } from "../../lib/format";
import type { ExcursionsResult } from "../../lib/api";
import type { ArmDistributions } from "@console/shared";
import { Card } from "../DataTable";
import { HelpSection, type CardHelpContent } from "../CardHelp";
import { Tile } from "./Tile";
import { ARM_COLORS } from "../chart/tokens";
import { niceTicks } from "../chart/scales";
import { AXIS_MUTED } from "../Charts";
import { CHART_GRID, CHART_GRID_STRONG } from "../Charts";

const EXCURSIONS_HELP: CardHelpContent = {
  title: "Excursions (MAE / MFE)",
  body: (
    <HelpSection title="Reading the scatter">
      <p>
        MAE is the deepest a position went against its entry and MFE the best it got before close. Each point is one position: MAE across
        (always at or below zero), MFE up (at or above zero), coloured by arm. A cluster near the origin closed near entry; one in the far
        lower right swung wide both ways, without reading a table of rows.
      </p>
      <p>
        On an arm&apos;s page that arm is drawn in colour, over every other arm&apos;s positions in one faint layer, so it reads against the
        whole tab. Hover gives the picked arm&apos;s positions, and the tiles are the arm&apos;s own medians.
      </p>
      <p>
        Where a module&apos;s arms hold the same lots (ladder), a median over every arm would count one lot once per arm holding it, so the
        tab gives one row per arm in place of the two tiles.
      </p>
    </HelpSection>
  ),
};

/** Positions left out, each count with its reason: `12 — no usable mark …; 1 — no position 'x'`. */
const leftOutWords = (counts: [string, number][]): string => counts.map(([reason, n]) => `${String(n)} — ${reason}`).join("; ");

/** One row per arm: its priced positions, its own MAE and MFE medians, and how many it left out. */
function ByArmTable({ byTag, notPricedByTag }: { byTag: ArmDistributions; notPricedByTag: Record<string, Record<string, number>> }) {
  const tags = [...new Set([...Object.keys(byTag), ...Object.keys(notPricedByTag)])].sort();
  if (tags.length === 0) return <p className="muted">no positions in this window</p>;
  return (
    <div className="table-scroll">
      <table className="data-table">
        <thead>
          <tr>
            <th>arm</th>
            <th className="num">priced</th>
            <th className="num">MAE median</th>
            <th className="num">MFE median</th>
            <th className="num">left out</th>
          </tr>
        </thead>
        <tbody>
          {tags.map((tag) => {
            const d = byTag[tag];
            const out = Object.entries(notPricedByTag[tag] ?? {});
            const left = out.reduce((n, [, k]) => n + k, 0);
            return (
              <tr key={tag}>
                <td>{tag === "" ? "(no arm)" : tag}</td>
                <td className="num">{String(d?.mae.n ?? 0)}</td>
                {d === undefined || d.mae.n === 0 ? (
                  <td className="num muted" colSpan={2}>
                    none priced
                  </td>
                ) : (
                  <>
                    <td className="num pnl-neg">{fmtMoney(d.mae.median)}</td>
                    <td className="num pnl-pos">{fmtMoney(d.mfe.median)}</td>
                  </>
                )}
                <td className="num muted" title={leftOutWords(out) || undefined}>
                  {left === 0 ? "none" : `${String(left)} not priced`}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/**
 * MAE/MFE (packages/core/docs/module-map.md) -- the deepest a position went against its entry and the
 * best it got before close, per `services/excursionsBridge.ts`. Distribution tiles first (the
 * suite-wide summary every module's reading already carries elsewhere), then one point per
 * position: x = MAE (always <= 0), y = MFE (always >= 0), colored by tag -- so a cluster near the
 * origin reads as "closed near entry" and a cluster in the far lower-right reads as "wide swings
 * both ways," without reading 94 rows of a table.
 */
export function ExcursionsCard({ excursions, arm = null }: { excursions: ExcursionsResult; arm?: string | null }) {
  if (!excursions.ok || excursions.data === null) {
    return (
      <Card title="excursions (MAE / MFE)" collapseKey="performance-excursions">
        <p className="muted">{excursions.error ?? "unavailable"}</p>
      </Card>
    );
  }

  const { positions, maeDistribution, mfeDistribution, notPriced, notPricedByTag, distributionByTag, armsShareLots, backdrop } =
    excursions.data;
  // An arm's page counts its own positions left out, never the whole module's. A reading from a server
  // older than the split has no per-arm counts: it says none rather than the module's as the arm's.
  const unpriced = Object.entries(arm === null ? notPriced : (notPricedByTag?.[arm] ?? {})).sort((a, b) => b[1] - a[1]);
  const tags = backdrop?.tags ?? [...new Set(positions.map((p) => p.tag))].sort();
  const colorOf = (tag: string) => ARM_COLORS[tags.indexOf(tag) % ARM_COLORS.length]!;
  // An arm's page: its positions drawn (with their hover) over the rest of the tab, which is one faint
  // path rather than an element per position -- MEIC's paper tab holds ~19,000.
  const picked = arm !== null && tags.includes(arm) ? arm : null;
  const shown = picked === null ? positions : positions.filter((p) => p.tag === picked);
  // An answer narrowed to the arm carries the others as bare points already.
  const others =
    picked === null
      ? []
      : backdrop !== undefined
        ? backdrop.points.map(([mae, mfe]) => ({ mae, mfe }))
        : positions.filter((p) => p.tag !== picked && Number.isFinite(p.mae) && Number.isFinite(p.mfe));
  const absent = arm !== null && picked === null;
  // An arm's page reads that arm's own medians where core splits them by arm, and says "none priced"
  // for an arm with none: never the module's. Only an older server's reading falls back to the tab's.
  const split = arm !== null && distributionByTag !== undefined;
  const own = split ? distributionByTag[arm] : undefined;
  const nonePriced = split && (own === undefined || own.mae.n === 0);
  const mae = own?.mae ?? maeDistribution;
  const mfe = own?.mfe ?? mfeDistribution;
  const pooledOnArm = arm !== null && !split;
  // Arms that hold the same lots (ladder) read per arm on the tab: a pooled median counts a lot per arm.
  const perArm = armsShareLots === true && arm === null && distributionByTag !== undefined;

  const width = 1150;
  const height = 320;
  const pad = { l: 66, r: 12, t: 16, b: 30 };

  let scatter = null;
  if (positions.length > 0) {
    // The axes fit every arm's positions, whichever way the others came.
    const drawn = backdrop !== undefined ? [...positions, ...others] : positions;
    const maes = drawn.map((p) => p.mae);
    const mfes = drawn.map((p) => p.mfe);
    const xMin = Math.min(...maes, 0);
    const xMax = Math.max(...maes, 0);
    const yMin = Math.min(...mfes, 0);
    const yMax = Math.max(...mfes, 0);
    const xSpan = xMax - xMin || 1;
    const ySpan = yMax - yMin || 1;
    const X = (v: number) => pad.l + ((v - xMin) / xSpan) * (width - pad.l - pad.r);
    const Y = (v: number) => height - pad.b - ((v - yMin) / ySpan) * (height - pad.t - pad.b);

    scatter = (
      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label="MAE vs MFE scatter"
        style={{ width: "100%", height: "auto", display: "block" }}
      >
        {niceTicks(yMin, yMax, 5).map((v) => (
          <g key={`y${v}`}>
            <line x1={pad.l} y1={Y(v)} x2={width - pad.r} y2={Y(v)} stroke={Math.abs(v) < 1e-9 ? CHART_GRID_STRONG : CHART_GRID} />
            <text x={4} y={Y(v) + 3} fontSize={9} fill={AXIS_MUTED} fontFamily="var(--num-face)">
              {fmtMoney(v)}
            </text>
          </g>
        ))}
        {niceTicks(xMin, xMax, 6).map((v) => (
          <g key={`x${v}`}>
            <line x1={X(v)} y1={pad.t} x2={X(v)} y2={height - pad.b} stroke={Math.abs(v) < 1e-9 ? CHART_GRID_STRONG : CHART_GRID} />
            <text x={X(v)} y={height - 8} fontSize={9} fill={AXIS_MUTED} textAnchor="middle" fontFamily="var(--num-face)">
              {v.toFixed(0)}
            </text>
          </g>
        ))}
        <text x={width - pad.r} y={height - 8} fontSize={9} fill={AXIS_MUTED} textAnchor="end">
          MAE ($)
        </text>
        <text
          x={10}
          y={pad.t + (height - pad.t - pad.b) / 2}
          fontSize={9}
          fill={AXIS_MUTED}
          textAnchor="middle"
          transform={`rotate(-90 10 ${pad.t + (height - pad.t - pad.b) / 2})`}
        >
          MFE ($)
        </text>
        {others.length > 0 && (
          <path
            d={others.map((p) => `M${X(p.mae).toFixed(1)},${Y(p.mfe).toFixed(1)}h0`).join("")}
            stroke={AXIS_MUTED}
            strokeWidth={6}
            strokeLinecap="round"
            opacity={0.22}
            fill="none"
            aria-hidden="true"
            data-layer="other-arms"
          />
        )}
        {shown.map((p) => (
          <circle key={p.id} cx={X(p.mae)} cy={Y(p.mfe)} r={3.5} fill={colorOf(p.tag)} opacity={0.75}>
            <title>{`${p.tag} · ${p.symbol} — MAE ${fmtMoney(p.mae)}, MFE ${fmtMoney(p.mfe)} (n=${String(p.n)} marks), ${p.basis}`}</title>
          </circle>
        ))}
      </svg>
    );
  }

  return (
    <Card title="excursions (MAE / MFE)" collapseKey="performance-excursions" help={EXCURSIONS_HELP}>
      {perArm ? (
        <ByArmTable byTag={distributionByTag} notPricedByTag={notPricedByTag ?? {}} />
      ) : (
        <div className="stats-grid">
          <Tile
            label={pooledOnArm ? "MAE median · all arms" : "MAE median"}
            value={nonePriced ? "none priced" : fmtMoney(mae.median)}
            tone={nonePriced || mae.median === null ? "dim" : "neg"}
            n={nonePriced ? 0 : mae.n}
          />
          <Tile
            label={pooledOnArm ? "MFE median · all arms" : "MFE median"}
            value={nonePriced ? "none priced" : fmtMoney(mfe.median)}
            tone={nonePriced || mfe.median === null ? "dim" : "pos"}
            n={nonePriced ? 0 : mfe.n}
          />
        </div>
      )}
      {!perArm && unpriced.length > 0 && (
        <p className="muted" style={{ marginTop: "0.4rem", fontSize: 12 }}>
          not priced, so left out: {leftOutWords(unpriced)}
        </p>
      )}
      {absent && positions.length > 0 && (
        <p className="muted" style={{ marginTop: "0.4rem", fontSize: 12 }}>
          no priced position for {arm} in this window, so every arm is drawn
        </p>
      )}
      {positions.length === 0 ? (
        <p className="muted" style={{ marginTop: "0.6rem" }}>
          no closed position has a usable mark path in this window yet
        </p>
      ) : (
        <>
          {scatter}
          <div className="forest-legend" style={{ marginTop: "0.4rem" }}>
            {picked === null ? (
              tags.map((tag) => (
                <span key={tag}>
                  <i style={{ background: colorOf(tag) }} /> {tag}
                </span>
              ))
            ) : (
              <>
                <span>
                  <i style={{ background: colorOf(picked) }} /> {picked} ({String(shown.length)})
                </span>
                <span>
                  <i style={{ background: AXIS_MUTED, opacity: 0.4 }} /> other arms ({String(others.length)})
                </span>
              </>
            )}
          </div>
          {perArm && (
            <p className="muted" style={{ marginTop: "0.4rem", fontSize: 12 }}>
              A lot several arms hold is one dot per arm, drawn on top of each other.
            </p>
          )}
        </>
      )}
    </Card>
  );
}

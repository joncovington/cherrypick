import type { CvarTail, FirstUnscored, MaeNetResult, MaeQuartiles, RegimeNet, RollingEra, SessionRegime } from "@console/shared";
import { histogramBins } from "../../pages/Compare/NetHistogram";
import { fmtAxisDollars, fmtCash, fmtNum } from "../../lib/format";
import { signTone } from "../../lib/bridged";
import { dayMonth } from "../../pages/Live/TradeCard";
import { Tile } from "./Tile";
import { TileGrid, tileCount } from "./TileGrid";
import { beforeUnscored, unscoredWords } from "./unscored";

/**
 * The performance tab's four views for one arm (#996 part 3). Every figure is core's
 * (`core.metrics`: `rolling_eras`, `cvar_tail`, `net_by_label`, `mae-net`'s quartiles); these only
 * place them. The charts are plain scaled SVG, one viewBox wide, so a phone draws the same marks
 * smaller. Tone comes only from a number's sign.
 */

const VW = 640;
const VH = 150;
const PAD = 8;

const tone = (v: number | null): "pos" | "neg" | undefined => (v === null ? undefined : v > 0 ? "pos" : v < 0 ? "neg" : undefined);

/** y for a value over [lo, hi] (lo and hi include zero, so the zero line is always on the chart). */
function scaleY(lo: number, hi: number, h = VH) {
  const span = hi - lo || 1;
  return (v: number) => +(h - PAD - ((h - 2 * PAD) * (v - lo)) / span).toFixed(1);
}

// ------------------------------------------------------------------ rolling
/** `core.metrics.ROLLING_WINDOW`: where each era's line starts, for a view with no analysis read to say (the
 *  arm page reads core's `rolling_sessions` instead). */
export const ROLLING_WINDOW = 20;

/** One line per era, restarting at each era start; an era under the window draws none and says so. */
export function RollingCard({
  eras,
  windowSessions = ROLLING_WINDOW,
}: {
  eras: RollingEra[];
  /** The sessions a line waits for (core's `rolling_sessions` on the analysis read); the constant where no
   *  analysis read is at hand. */
  windowSessions?: number;
}) {
  const sessions = eras.reduce((n, e) => n + e.sessions, 0);
  if (eras.length === 0 || sessions === 0) return <p className="muted">No sessions to roll over yet.</p>;
  const x = (i: number) => +(PAD + ((VW - 2 * PAD) * i) / Math.max(sessions - 1, 1)).toFixed(1);
  // Each era's first session's position on the shared axis.
  const offsets: number[] = [];
  let seen = 0;
  for (const e of eras) {
    offsets.push(seen);
    seen += e.sessions;
  }
  const current = eras[eras.length - 1] as RollingEra;
  const now = current.points[current.points.length - 1];
  const lastDrawn = [...eras].reverse().find((e) => e.points.length > 0);
  const lastPoint = lastDrawn?.points[lastDrawn.points.length - 1];
  const all = eras.flatMap((e) => e.points);
  const means = all.map((p) => p[1]);
  const sharpes = all.map((p) => p[2]).filter((v): v is number => v !== null);
  const chart = (pick: (p: RollingEra["points"][number]) => number | null, values: number[], label: string, colour: string) => {
    const y = scaleY(Math.min(0, ...values), Math.max(0, ...values));
    return (
      <svg
        className="pv-stretch"
        width="100%"
        height={VH}
        preserveAspectRatio="none"
        viewBox={`0 0 ${VW} ${VH}`}
        role="img"
        aria-label={label}
      >
        <line x1={PAD} x2={VW - PAD} y1={y(0)} y2={y(0)} stroke="var(--chart-grid-strong)" />
        {eras.map((e, k) => (
          <line key={`b${e.start}`} x1={x(offsets[k] ?? 0)} x2={x(offsets[k] ?? 0)} y1={4} y2={VH - 4} stroke="var(--amber-line)" />
        ))}
        {eras.map((e, k) => {
          const pts = e.points
            .map((p, j) => [x((offsets[k] ?? 0) + windowSessions - 1 + j), pick(p)] as const)
            .filter((p): p is readonly [number, number] => p[1] !== null);
          if (pts.length === 0) return null;
          const d = pts.map(([px, v], j) => `${j === 0 ? "M" : "L"}${px},${y(v)}`).join(" ");
          return <path key={`l${e.start}`} d={d} fill="none" stroke={colour} strokeWidth={1.8} data-era={e.start} />;
        })}
      </svg>
    );
  };
  return (
    <div className="pv-card">
      <TileGrid count={3}>
        <Tile
          label="this era"
          value={now !== undefined ? fmtCash(now[1]) : `${String(current.sessions)} of ${String(windowSessions)} sessions`}
          tone={now !== undefined ? tone(now[1]) : "dim"}
          note={
            now !== undefined
              ? `net per session, last ${String(windowSessions)}`
              : `from ${dayMonth(current.start)}: its line starts at the ${String(windowSessions)}th`
          }
        />
        <Tile
          label={lastDrawn === undefined ? "no era long enough" : `${dayMonth(lastDrawn.start)} – ${dayMonth(lastDrawn.end)}, last window`}
          value={lastPoint === undefined ? "—" : fmtCash(lastPoint[1])}
          tone={lastPoint === undefined ? "dim" : tone(lastPoint[1])}
          note={lastPoint === undefined ? undefined : `Sharpe per session ${fmtNum(lastPoint[2], 2)}`}
        />
        <Tile label="eras" value={String(eras.length)} note={eras.map((e) => `${dayMonth(e.start)}: ${String(e.sessions)}`).join(" · ")} />
      </TileGrid>
      {all.length === 0 ? (
        <p className="muted pv-note">No era has {windowSessions} sessions yet, so there is no line to draw.</p>
      ) : (
        <>
          <div className="pv-axis-label muted">net per session, {windowSessions}-session mean</div>
          {chart((p) => p[1], means, `${String(windowSessions)}-session rolling mean net per session, one line per era`, "var(--accent)")}
          <div className="pv-axis-label muted">Sharpe per session, {windowSessions}-session window</div>
          {chart(
            (p) => p[2],
            sharpes,
            `${String(windowSessions)}-session rolling per-session Sharpe, one line per era`,
            "var(--chart-special)",
          )}
        </>
      )}
      <p className="muted pv-note">
        Amber lines are where an era starts; each era&apos;s window starts over there, so no window mixes two set-ups. An era under{" "}
        {windowSessions} sessions draws no line.
      </p>
    </div>
  );
}

// ------------------------------------------------------------------ regime
export const REGIME_FILL: Record<string, string> = {
  uptrend: "var(--chart-special-2)",
  range: "var(--chart-neutral)",
  downtrend: "var(--amber-line)",
  unmeasured: "var(--surface-hover)",
};
/** The legend's order is the fill table's. */
export const REGIME_ORDER = Object.keys(REGIME_FILL);

/**
 * The arm's cumulative net with the market's trend each session as a ribbon under it. The running net
 * stops before the first session holding a trade with no recorded net (`firstUnscored`) and says so;
 * the ribbon, which describes the market, runs to the last session.
 */
export function RegimeCard({
  sessionNets,
  regime,
  byRegime,
  firstUnscored,
}: {
  sessionNets: Array<[string, number]>;
  regime: SessionRegime | undefined;
  byRegime: Record<string, RegimeNet> | undefined;
  firstUnscored: FirstUnscored | undefined;
}) {
  if (sessionNets.length === 0) return <p className="muted">No sessions yet.</p>;
  if (regime === undefined || !regime.ok) return <p className="muted">{regime?.error ?? "The market regime could not be read."}</p>;
  const n = sessionNets.length;
  const cum: number[] = [];
  let run = 0;
  for (const [, v] of beforeUnscored(sessionNets, firstUnscored)) cum.push((run += v));
  const words = unscoredWords(firstUnscored);
  const y = scaleY(Math.min(0, ...cum), Math.max(0, ...cum));
  const x = (i: number) => +(PAD + ((VW - 2 * PAD) * i) / Math.max(n - 1, 1)).toFixed(1);
  const w = (VW - 2 * PAD) / Math.max(n - 1, 1);
  const d = cum.map((v, i) => `${i === 0 ? "M" : "L"}${x(i)},${y(v)}`).join(" ");
  return (
    <div className="pv-card">
      <svg
        className="pv-stretch"
        width="100%"
        height={VH + 22}
        preserveAspectRatio="none"
        viewBox={`0 0 ${VW} ${VH + 22}`}
        role="img"
        aria-label="cumulative net with the market's trend each session under it"
      >
        <line x1={PAD} x2={VW - PAD} y1={y(0)} y2={y(0)} stroke="var(--chart-grid-strong)" />
        <path d={d} fill="none" stroke="var(--pos)" strokeWidth={1.8} />
        {sessionNets.map(([s], i) => {
          const label = regime.labels[s] ?? "unmeasured";
          return (
            <rect
              key={s}
              x={+(x(i) - w / 2).toFixed(1)}
              y={VH + 6}
              width={+w.toFixed(2)}
              height={12}
              fill={REGIME_FILL[label] ?? REGIME_FILL["unmeasured"]}
              data-regime={label}
            />
          );
        })}
      </svg>
      <div className="pv-legend">
        {REGIME_ORDER.filter((k) => byRegime?.[k] !== undefined).map((k) => {
          const r = byRegime?.[k] as RegimeNet;
          return (
            <span key={k} className="pv-legend-item">
              <span className="pv-swatch" style={{ background: REGIME_FILL[k] }} aria-hidden="true" />
              {k} · {r.sessions} {r.sessions === 1 ? "session" : "sessions"}
              {k === "unmeasured" ? (
                ""
              ) : (
                <>
                  {" "}
                  · <span className={signTone(r.mean)}>{fmtCash(r.mean)}</span> per session
                </>
              )}
            </span>
          );
        })}
      </div>
      <p className="muted pv-note">
        The ribbon is the market&apos;s trend each session (core.marketregime: SPX daily bars before the session, no look-ahead). A
        description of the market, never a gate.
      </p>
      {words !== null && <p className="muted pv-note">{words}; its running net stops before that session.</p>}
    </div>
  );
}

// ------------------------------------------------------------------ tail
/** Session nets binned, the worst sessions the CVaR averages banded, the CVaR marked. On an arm's
 *  page (`armPage`) the worst session is the tiles' and a CVaR still waiting is the waiting line's,
 *  so neither tile is drawn here. */
export function TailCard({
  sessionNets,
  tail,
  cvar,
  armPage = false,
  cvarMin,
}: {
  sessionNets: Array<[string, number]>;
  tail: CvarTail | null | undefined;
  cvar: number | null;
  armPage?: boolean;
  /** The sessions the CVaR waits for (the reading's `cvar_min_sessions`), named in its note while it waits. */
  cvarMin?: number;
}) {
  const values = sessionNets.map(([, v]) => v);
  if (values.length < 2) return <p className="muted">Under two sessions: no distribution yet.</p>;
  const bins = histogramBins(values);
  const lo = bins[0]?.lo ?? 0;
  const hi = bins[bins.length - 1]?.hi ?? 1;
  const top = Math.max(...bins.map((b) => b.count), 1);
  const x = (v: number) => +(PAD + ((VW - 2 * PAD) * (v - lo)) / (hi - lo || 1)).toFixed(1);
  const worst = Math.min(...values);
  const best = Math.max(...values);
  const showCvar = !armPage || cvar !== null;
  // CVaR (unless it waits on an arm's page), the worst session (unless the tiles above carry it), the best.
  const tiles = (showCvar ? 1 : 0) + (armPage ? 0 : 1) + 1;
  const ticks = lo < 0 && hi > 0 ? [lo, 0, hi] : [lo, hi];
  return (
    <div className="pv-card">
      <TileGrid count={tileCount(tiles)}>
        {showCvar && (
          <Tile
            label={tail ? `CVaR, worst ${String(Math.round(tail.quantile * 100))}%` : "CVaR"}
            value={cvar === null ? "—" : fmtCash(cvar)}
            tone={cvar === null ? "dim" : tone(cvar)}
            note={
              tail
                ? `${String(tail.count)} of ${String(tail.of)} sessions, ${fmtCash(tail.cut)} or worse`
                : `shown from ${cvarMin === undefined ? "enough" : String(cvarMin)} sessions; ${String(values.length)} so far`
            }
          />
        )}
        {!armPage && <Tile label="worst session" value={fmtCash(worst)} tone={tone(worst)} />}
        <Tile label="best session" value={fmtCash(best)} tone={tone(best)} />
      </TileGrid>
      <svg
        className="pv-stretch"
        width="100%"
        height={VH}
        preserveAspectRatio="none"
        viewBox={`0 0 ${VW} ${VH}`}
        role="img"
        aria-label="session nets binned, the worst sessions the CVaR averages banded"
      >
        {tail ? (
          <rect
            x={x(lo)}
            y={4}
            width={Math.max(0, x(tail.cut) - x(lo))}
            height={VH - 26}
            fill="var(--chart-orange)"
            fillOpacity={0.16}
            data-tail={tail.count}
          />
        ) : null}
        {bins.map((b) => {
          const h = ((VH - 30) * b.count) / top;
          return b.count === 0 ? null : (
            <rect
              key={b.lo}
              x={x(b.lo) + 1}
              y={+(VH - 22 - h).toFixed(1)}
              width={Math.max(1, x(b.hi) - x(b.lo) - 2)}
              height={+h.toFixed(1)}
              fill={b.lo < 0 ? "var(--neg)" : "var(--chart-neutral)"}
            />
          );
        })}
        <line x1={x(0)} x2={x(0)} y1={4} y2={VH - 20} stroke="var(--chart-grid-strong)" />
        {cvar !== null ? (
          <line
            x1={x(cvar)}
            x2={x(cvar)}
            y1={4}
            y2={VH - 20}
            stroke="var(--chart-orange)"
            strokeWidth={1.5}
            strokeDasharray="4 3"
            data-cvar={cvar}
          />
        ) : null}
      </svg>
      <div className="pv-xaxis muted" aria-hidden="true">
        {ticks.map((v) => (
          <span key={v} style={{ left: `${String(+((x(v) / VW) * 100).toFixed(2))}%` }}>
            {fmtAxisDollars(v)}
          </span>
        ))}
      </div>
      <p className="muted pv-note">
        {cvar === null && armPage
          ? "One bar per range of session nets."
          : "One bar per range of session nets. The shaded band holds the worst sessions the CVaR averages; the dashed line is the CVaR. Report-only: no gate reads it."}
      </p>
    </div>
  );
}

// ------------------------------------------------------------------ MAE against net
/** One quarter in a cell: its MAE bound and how many of its positions closed above zero. */
function quarter(bound: string, q: { positions: number; closed_above: number }): string {
  return `${bound} · ${String(q.closed_above)} of ${String(q.positions)} closed above zero`;
}

/** Each arm's MAE quarters (core's `byTag`), one row per arm, for a module whose arms hold the same lots. */
function MaeQuartersByArm({ byTag }: { byTag: MaeNetResult["byTag"] }) {
  return (
    <div className="table-scroll">
      <table className="data-table">
        <thead>
          <tr>
            <th>arm</th>
            <th className="num">positions</th>
            <th className="num">worst quarter by MAE</th>
            <th className="num">best quarter by MAE</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(byTag)
            .sort(([a], [b]) => a.localeCompare(b))
            .map(([arm, q]) => (
              <tr key={arm}>
                <td>{arm === "" ? "(no arm)" : arm}</td>
                {q === null ? (
                  <td className="muted" colSpan={3}>
                    under four positions: no quarters yet
                  </td>
                ) : (
                  <>
                    <td className="num">{String(q.positions)}</td>
                    <td className="num">{quarter(`${fmtCash(q.worst.mae_at_most)} or worse`, q.worst)}</td>
                    <td className="num">{quarter(`${fmtCash(q.best.mae_at_least)} or better`, q.best)}</td>
                  </>
                )}
              </tr>
            ))}
        </tbody>
      </table>
    </div>
  );
}

/** Core's MAE quartiles over the positions shown, as tiles. */
function MaeQuartileTiles({ q }: { q: MaeQuartiles }) {
  return (
    <TileGrid count={3}>
      <Tile
        label="worst quarter by MAE"
        value={`${String(q.worst.positions)} positions`}
        note={`${fmtCash(q.worst.mae_at_most)} or worse open · ${String(q.worst.closed_above)} closed above zero`}
      />
      <Tile
        label="best quarter by MAE"
        value={`${String(q.best.positions)} positions`}
        note={`${fmtCash(q.best.mae_at_least)} or better open · ${String(q.best.closed_above)} closed above zero`}
      />
      <Tile label="positions" value={String(q.positions)} note="paired with their trades" />
    </TileGrid>
  );
}

/** Each position's worst open loss against its net, with core's MAE quartiles; unmatched said. Where
 *  the result says the arms hold the same lots (`armsShareLots`, ladder) and no arm is picked, the
 *  quarters are each arm's, never pooled: a pooled quarter would count a lot once per arm holding it. */
export function MaeNetCard({ maeNet, tag }: { maeNet: MaeNetResult; tag: string | null }) {
  if (!maeNet.ok) return <p className="muted">{maeNet.error ?? "Could not pair the excursions with their nets."}</p>;
  const pairs = tag === null ? maeNet.pairs : maeNet.pairs.filter((p) => p.tag === tag);
  const perArm = maeNet.armsShareLots === true && tag === null;
  const q = tag === null ? maeNet.quartiles : (maeNet.byTag[tag] ?? null);
  if (pairs.length === 0)
    return (
      <p className="muted">
        {tag === null
          ? "No position carries marks to pair."
          : `No marked position is tagged ${tag}, so there is nothing to pair for this arm.`}
      </p>
    );
  const SH = 220;
  const mLo = Math.min(...pairs.map((p) => p.mae), 0);
  const nLo = Math.min(...pairs.map((p) => p.net), 0);
  const nHi = Math.max(...pairs.map((p) => p.net), 0);
  const x = (v: number) => +(PAD + ((VW - 2 * PAD) * (v - mLo)) / (0 - mLo || 1)).toFixed(1);
  const y = scaleY(nLo, nHi, SH);
  const paired =
    maeNet.unmatched > 0 ? `${String(maeNet.unmatched)} with no matching trade, left out.` : "Every position paired with its trade.";
  return (
    <div className="pv-card">
      {perArm ? (
        <>
          <p className="muted pv-note">{paired}</p>
          <MaeQuartersByArm byTag={maeNet.byTag} />
        </>
      ) : (
        <>
          {q !== null && <MaeQuartileTiles q={q} />}
          <p className="muted pv-note">
            {paired}
            {q === null ? " Under four positions: no quarters yet." : ""}
          </p>
        </>
      )}
      <svg
        className="pv-scatter"
        width="100%"
        viewBox={`0 0 ${VW} ${SH}`}
        role="img"
        aria-label="each position's worst open loss against its net"
      >
        <line x1={PAD} x2={VW - PAD} y1={y(0)} y2={y(0)} stroke="var(--chart-grid-strong)" />
        {pairs.map((p) => (
          <circle
            key={p.id}
            cx={x(p.mae)}
            cy={y(p.net)}
            r={2.4}
            fill={p.net > 0 ? "var(--verdict-pass)" : "var(--chart-orange)"}
            fillOpacity={0.75}
          />
        ))}
      </svg>
      <p className="muted pv-note">
        One dot per position: across, the worst it was marked open (MAE, {fmtCash(mLo)} to $0); up, its net. Blue closed above zero, orange
        below.{perArm ? " A lot several arms hold is one dot per arm, drawn on top of each other." : ""}
      </p>
    </div>
  );
}

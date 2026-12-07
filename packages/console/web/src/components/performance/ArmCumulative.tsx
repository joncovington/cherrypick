import type { MeasurementBreak, ModulePerformanceGroup, RegimeNet, SessionRegime } from "@console/shared";
import { fmtCash, fmtDollarsShort, fmtMoney, plural } from "../../lib/format";
import { signTone } from "../../lib/bridged";
import { REGIME_FILL, REGIME_ORDER } from "./PerformanceViews";
import { dayMonth } from "./SessionCalendar";
import { beforeUnscored, unscoredWords } from "./unscored";

/**
 * An arm's one running-net chart, as its page draws it: the closed net session by session, the arm
 * marked now (`marked.marked`) and its deepest fall below its high (`marked.deepest`) where its module
 * marks its arms, the reference it is read against, the measurement breaks, and the market's trend
 * each session as a ribbon under it. Every figure named is core's; the running line sums the session
 * nets as the cumulative chart does, and stops where the series stops being whole (`firstUnscored`).
 * The SVG stretches to the card, so its labels are HTML placed by share of width and height.
 */

const VW = 640;
const VH = 180;
const PAD = 8;
const RIBBON = 12;

/** Round y-axis steps (1, 2, 2.5 or 5 of a power of ten, about four of them) over [lo, hi], widened to
 *  hold zero: the top tick is the first at or above `hi`, so the line's top sits near the chart's. */
export function niceTicks(lo: number, hi: number): number[] {
  const a = Math.min(0, lo);
  const b = Math.max(0, hi);
  if (b - a === 0) return [0, 1];
  const raw = (b - a) / 4;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = ([1, 2, 2.5, 5, 10].find((m) => m * mag >= raw) ?? 10) * mag;
  const ticks: number[] = [];
  for (let v = Math.floor(a / step) * step; v <= Math.ceil(b / step) * step + step / 2; v += step) ticks.push(+v.toFixed(6));
  return ticks;
}

/** A tick's label: whole dollars, short, signed. */
function tickLabel(v: number): string {
  return `${v < 0 ? "-" : ""}${fmtDollarsShort(v)}`;
}

/** Each of `dates`' running total of `nets` up to and including it. */
function runningAt(dates: string[], nets: Array<[string, number]>): number[] {
  let run = 0;
  let k = 0;
  return dates.map((d) => {
    while (k < nets.length && (nets[k] as [string, number])[0] <= d) run += (nets[k++] as [string, number])[1];
    return run;
  });
}

/** The index of the last of `dates` on or before `day` (the first where none is). */
function indexOn(dates: string[], day: string): number {
  let at = 0;
  dates.forEach((d, i) => {
    if (d <= day) at = i;
  });
  return at;
}

/** `25 Nov 11:44` from an ISO time with its offset, in the offset's own clock (ET). */
function when(iso: string): string {
  return `${dayMonth(iso.slice(0, 10))} ${iso.slice(11, 16)}`;
}

export function ArmCumulative({
  g,
  reference,
  breaks,
  regime,
  byRegime,
}: {
  g: ModulePerformanceGroup;
  /** The arm it is read against, drawn beside it on the same sessions; none for a control. */
  reference?: ModulePerformanceGroup;
  breaks: MeasurementBreak[];
  regime: SessionRegime | undefined;
  byRegime: Record<string, RegimeNet> | undefined;
}) {
  const dates = g.sessionNets.map(([d]) => d);
  if (dates.length === 0) return <p className="muted">No sessions yet.</p>;
  const scored = beforeUnscored(g.sessionNets, g.firstUnscored);
  const closed = runningAt(
    scored.map(([d]) => d),
    scored,
  );
  const ref = reference === undefined ? null : runningAt(dates, beforeUnscored(reference.sessionNets, reference.firstUnscored));
  const m = g.marked;
  const now = m !== undefined && m.marked !== null ? m.marked : null;
  const deep = m?.deepest ?? null;
  // Placed, not stated: the low is drawn at its high less its depth; the label states core's depth.
  const low = deep === null ? null : deep.high + deep.depth;
  const values = [...closed, ...(ref ?? []), ...(now === null ? [] : [now]), ...(deep === null || low === null ? [] : [deep.high, low])];
  const ticks = niceTicks(Math.min(...values), Math.max(...values));
  const lo = ticks[0] as number;
  const hi = ticks[ticks.length - 1] as number;
  const n = dates.length;
  const x = (i: number) => +(PAD + ((VW - 2 * PAD) * i) / Math.max(n - 1, 1)).toFixed(1);
  const y = (v: number) => +(VH - PAD - ((VH - 2 * PAD) * (v - lo)) / (hi - lo || 1)).toFixed(1);
  const path = (vals: number[]) => vals.map((v, i) => `${i === 0 ? "M" : "L"}${x(i)},${y(v)}`).join(" ");
  const H = VH + (regime?.ok === true ? RIBBON + 6 : 0);
  const pctX = (px: number) => `${String(+((px / VW) * 100).toFixed(2))}%`;
  const pctY = (py: number) => `${String(+((py / H) * 100).toFixed(2))}%`;
  const w = (VW - 2 * PAD) / Math.max(n - 1, 1);
  const shownBreaks = breaks.filter((b) => b.date >= (dates[0] as string) && b.date <= (dates[n - 1] as string));
  const deepAt = deep === null ? null : indexOn(dates, deep.at.slice(0, 10));
  const unscored = unscoredWords(g.firstUnscored);
  return (
    <div className="pv-card">
      <div className="ac-chart">
        <div className="ac-yaxis muted" aria-hidden="true">
          {ticks.map((v) => (
            <span key={v} style={{ top: pctY(y(v)) }}>
              {tickLabel(v)}
            </span>
          ))}
        </div>
        <div className="ac-plot">
          <svg
            className="pv-stretch"
            width="100%"
            height={H}
            preserveAspectRatio="none"
            viewBox={`0 0 ${String(VW)} ${String(H)}`}
            role="img"
            aria-label="cumulative net by session, the arm marked now and its deepest fall, with the market's trend each session under it"
          >
            {ticks.map((v) => (
              <line
                key={v}
                x1={PAD}
                x2={VW - PAD}
                y1={y(v)}
                y2={y(v)}
                stroke={v === 0 ? "var(--chart-grid-strong)" : "var(--chart-grid)"}
                vectorEffect="non-scaling-stroke"
              />
            ))}
            {shownBreaks.map((b) => (
              <line
                key={`${b.date}-${b.key}`}
                x1={x(indexOn(dates, b.date))}
                x2={x(indexOn(dates, b.date))}
                y1={PAD}
                y2={VH - PAD}
                stroke="var(--amber-line)"
                strokeDasharray="3 3"
                vectorEffect="non-scaling-stroke"
                data-break={b.date}
              />
            ))}
            {ref !== null && (
              <path d={path(ref)} fill="none" stroke="var(--chart-neutral)" strokeWidth={1.4} vectorEffect="non-scaling-stroke" />
            )}
            {closed.length > 0 && (
              <path d={path(closed)} fill="none" stroke="var(--accent)" strokeWidth={2} vectorEffect="non-scaling-stroke" />
            )}
            {deep !== null && deepAt !== null && low !== null && (
              <line
                x1={x(deepAt)}
                x2={x(deepAt)}
                y1={y(deep.high)}
                y2={y(low)}
                stroke="var(--neg)"
                strokeWidth={1.5}
                strokeDasharray="4 3"
                vectorEffect="non-scaling-stroke"
                data-deepest={deep.depth}
              />
            )}
            {regime?.ok === true &&
              dates.map((s, i) => {
                const label = regime.labels[s] ?? "unmeasured";
                return (
                  <rect
                    key={s}
                    x={+(x(i) - w / 2).toFixed(1)}
                    y={VH + 6}
                    width={+w.toFixed(2)}
                    height={RIBBON}
                    fill={REGIME_FILL[label] ?? REGIME_FILL["unmeasured"]}
                    data-regime={label}
                  />
                );
              })}
          </svg>
          {now !== null && <span className="ac-dot is-now" style={{ left: pctX(x(n - 1)), top: pctY(y(now)) }} aria-hidden="true" />}
          {deep !== null && deepAt !== null && low !== null && (
            <span className="ac-dot is-low" style={{ left: pctX(x(deepAt)), top: pctY(y(low)) }} aria-hidden="true" />
          )}
        </div>
      </div>
      <div className="pv-legend">
        <span className="pv-legend-item">
          <span className="ac-key is-closed" aria-hidden="true" />
          closed net, by session
        </span>
        {now !== null && m !== undefined && (
          <span className="pv-legend-item">
            <span className="ac-key is-now" aria-hidden="true" />
            marked now {fmtMoney(now)}
            {m.open_n > 0 ? ` · ${plural(m.open_n, "position")} open at the ${m.at}` : ""}
          </span>
        )}
        {deep !== null && (
          <span className="pv-legend-item">
            <span className="ac-key is-low" aria-hidden="true" />
            deepest {fmtMoney(deep.depth)} below its high, {when(deep.at)}
          </span>
        )}
        {reference !== undefined && (
          <span className="pv-legend-item">
            <span className="ac-key is-ref" aria-hidden="true" />
            {reference.tag}, read against
          </span>
        )}
        {shownBreaks.length > 0 && (
          <span className="pv-legend-item">
            <span className="ac-key is-break" aria-hidden="true" />
            {plural(shownBreaks.length, "measurement break")}
          </span>
        )}
      </div>
      {regime?.ok === true && (
        <div className="pv-legend">
          {REGIME_ORDER.filter((k) => byRegime?.[k] !== undefined).map((k) => {
            const r = byRegime?.[k] as RegimeNet;
            return (
              <span key={k} className="pv-legend-item">
                <span className="pv-swatch" style={{ background: REGIME_FILL[k] }} aria-hidden="true" />
                {k} · {plural(r.sessions, "session")}
                {k !== "unmeasured" && (
                  <>
                    {" "}
                    · <span className={signTone(r.mean)}>{fmtCash(r.mean)}</span> per session
                  </>
                )}
              </span>
            );
          })}
        </div>
      )}
      <p className="muted pv-note">
        {regime?.ok === true
          ? "The ribbon is the market's trend each session (core.marketregime: SPX daily bars before the session, no look-ahead), a description of the market, never a gate."
          : `No trend ribbon: ${regime?.error ?? "the market regime could not be read"}.`}
        {unscored !== null && ` ${unscored}; the closed line stops before that session.`}
      </p>
    </div>
  );
}

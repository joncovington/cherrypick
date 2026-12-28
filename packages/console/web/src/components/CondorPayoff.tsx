import { fmtUsd } from "./summary/kit";

/** What a made-up iron condor is worth at expiry, in dollars before fees. */
export interface CondorShape {
  best: number;
  worst: number;
  low: number;
  high: number;
  /** Where it neither makes nor loses. */
  even: readonly [number, number];
  corners: ReadonlyArray<readonly [price: number, worth: number]>;
  legs: ReadonlyArray<readonly [strike: number, word: string]>;
}

/** The condor's worth over the price, on MEIC's and earnings' help tabs. `marks` are prices ruled down it, each
 *  with its line's class, its legend key's class and its words. */
export function CondorPayoff({
  c,
  strike,
  marks,
}: {
  c: CondorShape;
  strike: (price: number) => string;
  marks: ReadonlyArray<{ at: number; cls: string; key: string; word: string }>;
}) {
  const { best, worst, low, high, even, corners, legs } = c;
  const [top, bottom] = [best + (best - worst) * 0.24, worst - (best - worst) * 0.16];
  const x = (p: number) => ((p - low) / (high - low)) * 100;
  const y = (v: number) => ((top - v) / (top - bottom)) * 100;
  const at = (points: ReadonlyArray<readonly [number, number]>) =>
    points.map(([p, v]) => `${x(p).toFixed(2)},${y(v).toFixed(2)}`).join(" ");
  const said = `what one condor is worth at the close: it keeps ${fmtUsd(best)} between the strikes sold, and loses at most ${fmtUsd(Math.abs(worst))}`;
  return (
    <div>
      <div className="hg-pay" role="img" aria-label={said}>
        <div className="hg-y" aria-hidden="true">
          {[best, 0, worst].map((v) => (
            <span key={v} style={{ top: `${y(v)}%` }}>
              {v === 0 ? "$0" : `${v > 0 ? "+" : "-"}$${String(Math.abs(v))}`}
            </span>
          ))}
        </div>
        <div className="hg-plot">
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            {[best, 0, worst].map((v) => (
              <line key={v} className={v === 0 ? "is-zero" : undefined} x1="0" x2="100" y1={y(v)} y2={y(v)} />
            ))}
            <polygon className="is-keep" points={at([[even[0], 0], ...corners.slice(2, 4), [even[1], 0]])} />
            <polygon className="is-lose" points={at([[low, 0], ...corners.slice(0, 2), [even[0], 0]])} />
            <polygon className="is-lose" points={at([[even[1], 0], ...corners.slice(4), [high, 0]])} />
            <polyline points={at(corners)} />
          </svg>
          {marks.map((m) => (
            <i key={m.word} className={m.cls || undefined} style={{ left: `${x(m.at)}%` }} />
          ))}
        </div>
        <div className="hg-legs" aria-hidden="true">
          {legs.map(([p, word], i) => (
            <span key={p} className={i % 2 === 0 ? "is-left" : undefined} style={{ left: `${x(p)}%` }}>
              <b>{strike(p)}</b>
              <small>{word}</small>
            </span>
          ))}
        </div>
      </div>
      <ul className="mt-legend">
        <li>
          <i className="is-worthless" />
          keeps money
        </li>
        <li>
          <i className="is-stopped" />
          loses money
        </li>
        {marks.map((m) => (
          <li key={m.word}>
            <i className={m.key} />
            {m.word}
          </li>
        ))}
      </ul>
    </div>
  );
}

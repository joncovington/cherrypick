import { useEffect, useRef, useState } from "react";
import { historyStats, type EarningsHistoryReport, type EarningsHistoryStats } from "@console/shared";
import { useEarningsHistory } from "../../lib/api";
import { CardWait } from "../../components/CardWait";

/**
 * A calendar name's past reports, drawn under its row on the earnings tab: for each report the full
 * straddle as a whisker (the expected move as the broker shows it), the reaction day's close as a bar,
 * its high and low as ticks and its open as a dashed tick, all from the close before the report; the
 * upcoming report's straddle last. Every report is the reader's (`readers/earningsHistory.ts`, from
 * `scripts/fetch_earnings_history.py`); the stats strip sums the reports on screen.
 */

const COUNTS = [8, 12, 0] as const; // 0 = every report held

function pctLabel(v: number | null, signed = true): string {
  if (v === null) return "—";
  return `${signed && v > 0 ? "+" : ""}${v.toFixed(1)}%`;
}

function share(v: number | null, n: number): string {
  return v === null ? "—" : `${Math.round(v * 100)}% · ${Math.round(v * n)} of ${n}`;
}

function shortDay(iso: string): [string, string] {
  const d = new Date(`${iso}T12:00:00Z`);
  const month = d.toLocaleString("en-US", { month: "short", timeZone: "UTC" });
  return [`${month} ${d.getUTCDate()}`, `'${String(d.getUTCFullYear()).slice(2)}`];
}

function Stat({ label, value, sub }: { label: string; value: string; sub: string }) {
  return (
    <div className="er-stat">
      <div className="er-stat-label">{label}</div>
      <div className="er-stat-value">{value}</div>
      <div className="er-stat-sub">{sub}</div>
    </div>
  );
}

export function ReactionStats({ s, upcomingPct }: { s: EarningsHistoryStats; upcomingPct: number | null }) {
  return (
    <div className="er-stats">
      <Stat
        label="avg straddle"
        value={s.avgStraddlePct === null ? "—" : `±${s.avgStraddlePct.toFixed(2)}%`}
        sub={`${s.n} reports with a chain`}
      />
      <Stat label="avg move" value={s.avgMovePct === null ? "—" : `±${s.avgMovePct.toFixed(2)}%`} sub="close to close" />
      <Stat label="median |move| / straddle" value={s.medianRatio === null ? "—" : s.medianRatio.toFixed(2)} sub="above 1 is outside it" />
      <Stat label="closed inside" value={share(s.closedInside, s.n)} sub="the close within the straddle" />
      <Stat label="traded inside" value={share(s.tradedInside, s.n)} sub="the high and the low within it" />
      <Stat
        label="this report"
        value={upcomingPct === null ? "—" : `±${upcomingPct.toFixed(1)}%`}
        sub={
          upcomingPct !== null && s.avgStraddlePct !== null
            ? `${(upcomingPct / s.avgStraddlePct).toFixed(2)}× the average straddle`
            : "no straddle read"
        }
      />
    </div>
  );
}

interface ChartProps {
  reports: EarningsHistoryReport[];
  upcoming: { date: string; pct: number | null };
  selected: number | null;
  onSelect: (i: number) => void;
}

export function ReactionChart({ reports, upcoming, selected, onSelect }: ChartProps) {
  const slots = reports.length + 1;
  const slotW = 64;
  const padL = 44;
  const padT = 34;
  const padB = 40;
  const plotH = 260;
  const W = padL + slots * slotW + 8;
  const H = padT + plotH + padB;
  const extent = Math.max(
    4,
    ...reports.flatMap((r) => [r.straddlePct ?? 0, Math.abs(r.highPct ?? 0), Math.abs(r.lowPct ?? 0), Math.abs(r.closePct ?? 0)]),
    upcoming.pct ?? 0,
  );
  // A gridline every 2% on a quiet name, every 5 or 10 on one that moves a lot: about eight lines either way.
  const step = extent <= 8 ? 2 : extent <= 20 ? 5 : 10;
  const vmax = Math.ceil(extent / step) * step + step / 2;
  const y = (v: number) => padT + ((vmax - v) / (2 * vmax)) * plotH;
  const grid: number[] = [];
  for (let v = -Math.floor(vmax / step) * step; v <= vmax; v += step) grid.push(v);
  const bw = 26;
  const cap = 13;
  const tick = 18;
  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      // Fills the row, never narrower than its own width (the row scrolls on a phone) nor wider than 1.5x.
      style={{ width: "100%", minWidth: W, maxWidth: W * 1.5, height: "auto" }}
      className="er-chart"
      role="img"
      aria-label="Each past report: the straddle, and the reaction day's open, high, low and close, from the close before the report"
    >
      {grid.map((v) => (
        <g key={v}>
          <line x1={padL} x2={W - 8} y1={y(v)} y2={y(v)} stroke={v === 0 ? "var(--chart-grid-strong)" : "var(--chart-grid-mid)"} />
          <text x={padL - 6} y={y(v) + 4} textAnchor="end" className="er-axis">
            {v === 0 ? "0%" : `${v > 0 ? "+" : ""}${v}%`}
          </text>
        </g>
      ))}
      {reports.map((r, i) => {
        const cx = padL + slotW * (i + 0.5);
        const [d1, d2] = shortDay(r.date);
        const has = r.closePct !== null;
        const close = r.closePct ?? 0;
        return (
          <g
            key={r.date}
            role="button"
            tabIndex={0}
            aria-label={`${r.date}: close ${pctLabel(r.closePct)}, straddle ${r.straddlePct === null ? "none" : `±${r.straddlePct.toFixed(1)}%`}`}
            className="er-slot"
            onClick={() => onSelect(i)}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") onSelect(i);
            }}
          >
            <rect
              x={cx - slotW / 2 + 2}
              y={padT}
              width={slotW - 4}
              height={plotH}
              rx={4}
              className={selected === i ? "er-slot-bg is-selected" : "er-slot-bg"}
            />
            {has && (
              <rect
                x={cx - bw / 2}
                y={Math.min(y(close), y(0))}
                width={bw}
                height={Math.max(Math.abs(y(close) - y(0)), 1.5)}
                fill={close >= 0 ? "var(--pos)" : "var(--neg)"}
                opacity={0.85}
              />
            )}
            {r.straddlePct !== null && (
              <g stroke="var(--text)">
                <line x1={cx} x2={cx} y1={y(r.straddlePct)} y2={y(-r.straddlePct)} strokeWidth={1.6} />
                <line x1={cx - cap} x2={cx + cap} y1={y(r.straddlePct)} y2={y(r.straddlePct)} strokeWidth={1.8} />
                <line x1={cx - cap} x2={cx + cap} y1={y(-r.straddlePct)} y2={y(-r.straddlePct)} strokeWidth={1.8} />
              </g>
            )}
            {r.highPct !== null && (
              <line x1={cx - tick} x2={cx + tick} y1={y(r.highPct)} y2={y(r.highPct)} stroke="var(--text-muted)" strokeWidth={2.6} />
            )}
            {r.lowPct !== null && (
              <line x1={cx - tick} x2={cx + tick} y1={y(r.lowPct)} y2={y(r.lowPct)} stroke="var(--text-muted)" strokeWidth={2.6} />
            )}
            {r.openPct !== null && (
              <line
                x1={cx - tick}
                x2={cx + tick}
                y1={y(r.openPct)}
                y2={y(r.openPct)}
                stroke="var(--amber-line)"
                strokeWidth={2}
                strokeDasharray="4 3"
              />
            )}
            {!has && (
              <text x={cx} y={y(0) - 8} textAnchor="middle" className="er-axis">
                {r.skipped ?? "no prices"}
              </text>
            )}
            {has && r.straddlePct === null && (
              <text x={cx} y={padT + 12} textAnchor="middle" className="er-axis">
                no chain
              </text>
            )}
            <text x={cx} y={H - padB + 16} textAnchor="middle" className="er-label">
              {d1}
            </text>
            <text x={cx} y={H - padB + 30} textAnchor="middle" className="er-axis">
              {d2}
              {r.source === "yahoo" ? " *" : ""}
            </text>
          </g>
        );
      })}
      {(() => {
        const cx = padL + slotW * (reports.length + 0.5);
        const [d1, d2] = shortDay(upcoming.date);
        const p = upcoming.pct;
        return (
          <g>
            {p !== null && (
              <g stroke="var(--chart-special)">
                <line x1={cx} x2={cx} y1={y(p)} y2={y(-p)} strokeWidth={2.4} />
                <line x1={cx - cap - 2} x2={cx + cap + 2} y1={y(p)} y2={y(p)} strokeWidth={2.6} />
                <line x1={cx - cap - 2} x2={cx + cap + 2} y1={y(-p)} y2={y(-p)} strokeWidth={2.6} />
              </g>
            )}
            <text x={cx} y={p === null ? y(0) - 8 : y(p) - 10} textAnchor="middle" className="er-upcoming">
              {p === null ? "no straddle" : `±${p.toFixed(1)}%`}
            </text>
            <text x={cx} y={H - padB + 16} textAnchor="middle" className="er-upcoming">
              {d1}
            </text>
            <text x={cx} y={H - padB + 30} textAnchor="middle" className="er-upcoming">
              {d2} · next
            </text>
          </g>
        );
      })()}
    </svg>
  );
}

function Legend() {
  return (
    <div className="er-legend">
      <span>
        <svg width="22" height="12" aria-hidden="true">
          <line x1="11" x2="11" y1="1" y2="11" stroke="var(--text)" strokeWidth="1.6" />
          <line x1="5" x2="17" y1="1" y2="1" stroke="var(--text)" strokeWidth="1.8" />
          <line x1="5" x2="17" y1="11" y2="11" stroke="var(--text)" strokeWidth="1.8" />
        </svg>
        straddle (expected move)
      </span>
      <span>
        <svg width="22" height="12" aria-hidden="true">
          <line x1="11" x2="11" y1="1" y2="11" stroke="var(--chart-special)" strokeWidth="2.4" />
        </svg>
        this report's straddle
      </span>
      <span>
        <svg width="22" height="12" aria-hidden="true">
          <rect x="3" y="1" width="7" height="10" fill="var(--pos)" />
          <rect x="12" y="1" width="7" height="10" fill="var(--neg)" />
        </svg>
        close
      </span>
      <span>
        <svg width="22" height="12" aria-hidden="true">
          <line x1="2" x2="20" y1="6" y2="6" stroke="var(--text-muted)" strokeWidth="2.6" />
        </svg>
        high / low
      </span>
      <span>
        <svg width="22" height="12" aria-hidden="true">
          <line x1="2" x2="20" y1="6" y2="6" stroke="var(--amber-line)" strokeWidth="2" strokeDasharray="4 3" />
        </svg>
        open
      </span>
    </div>
  );
}

function SelectedReport({ r }: { r: EarningsHistoryReport }) {
  return (
    <div className="er-selected num">
      <b>
        {r.date} {r.timing === "bmo" ? "BMO" : r.timing === "amc" ? "AMC" : ""}
      </b>
      <span>
        straddle {r.straddlePct === null ? "—" : `±${r.straddlePct.toFixed(1)}%`}
        {r.expiration ? ` to ${r.expiration}` : ""}
      </span>
      <span>open {pctLabel(r.openPct)}</span>
      <span>high {pctLabel(r.highPct)}</span>
      <span>low {pctLabel(r.lowPct)}</span>
      <span>close {pctLabel(r.closePct)}</span>
      {r.closePct !== null && r.straddlePct ? <span>|close| / straddle {(Math.abs(r.closePct) / r.straddlePct).toFixed(2)}</span> : null}
      {r.source === "yahoo" ? <span>date from Yahoo</span> : null}
    </div>
  );
}

/** The opened row's chart: fetches the name's history only when shown. `upcomingPct` is this report's
 *  full straddle as a share of the price. */
export function EarningsReaction({ symbol, reportDate, upcomingPct }: { symbol: string; reportDate: string; upcomingPct: number | null }) {
  const { data, isLoading, isError } = useEarningsHistory(symbol);
  const [count, setCount] = useState<number>(12);
  const [selected, setSelected] = useState<number | null>(null);
  // On a narrow screen the chart scrolls inside the row: open it at the right end, on the latest
  // reports and the one coming, not on the oldest.
  const scroller = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = scroller.current;
    if (el) el.scrollLeft = el.scrollWidth;
  }, [data, count]);
  if (isLoading) return <CardWait shape="chart" />;
  if (isError || data === undefined) return <p className="muted">Could not read {symbol}'s past reports.</p>;
  if (!data.present)
    return (
      <p className="muted">No past reports held for {symbol} yet: the history job runs after the calendar, at 19:20 ET on trading days.</p>
    );
  const past = data.reports.filter((r) => r.date < reportDate);
  const shown = count === 0 ? past : past.slice(-count);
  const pick = selected !== null && selected < shown.length ? selected : shown.length > 0 ? shown.length - 1 : null;
  const picked = pick === null ? null : shown[pick];
  return (
    <div className="er">
      <div className="er-head">
        <span className="er-title">{symbol} · reaction, report by report</span>
        <div className="mode-toggle" role="group" aria-label="reports shown">
          {COUNTS.map((c) => (
            <button
              key={c}
              type="button"
              className={count === c ? "mode-btn active" : "mode-btn"}
              aria-pressed={count === c}
              onClick={() => setCount(c)}
            >
              {c === 0 ? `all ${past.length}` : c}
            </button>
          ))}
        </div>
      </div>
      <ReactionStats s={historyStats(shown)} upcomingPct={upcomingPct} />
      <div className="er-scroll" ref={scroller}>
        <ReactionChart reports={shown} upcoming={{ date: reportDate, pct: upcomingPct }} selected={pick} onSelect={setSelected} />
      </div>
      <Legend />
      {picked ? <SelectedReport r={picked} /> : null}
      <p className="muted er-note">
        Expected move = the full ATM straddle, as the broker shows it: for a past report, on the first expiry on or after the reaction day
        from Dolt's chains (monthlies, so it can carry days or weeks past the report); for this report, the calendar's own straddle. The
        screens use 85% of it. Closed inside: the close within the straddle; traded inside: the high and the low both within it. Moves run
        from the close before the report; prices are Dolt's.
        {past.some((r) => r.source === "yahoo") ? " * date from Yahoo, filling a report Dolt's calendar lacks." : ""} The stats read the
        reports shown that have a chain.
      </p>
    </div>
  );
}

/** Small parts earnings' own tabs share: words for days and prices, the money column, the move bar, the net
 *  bars. Every dollar arrives computed. */
import type { ReactNode } from "react";
import type { EarningsMove, EarningsToday as Today } from "@console/shared";
import { fmtCount, plural } from "../../lib/format";
import { etClock } from "../../lib/etTime";
import { armWords, clock12, spread } from "../../lib/earningsToday";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { fmtUsd } from "../../components/summary/kit";
import { Cash, Cost, dayLabel } from "../Meic/SummarySlide";

type Move = Pick<EarningsMove, "expectedPct" | "movedPct">;

export const NR = <span className="muted">n/r</span>;
/** "Dec 18". */
export const shortDay = (iso: string) =>
  dayLabel(iso)
    .replace(/^\w+, /, "")
    .replace(/, \d{4}$/, "");
export const whole = (v: number) => `${v < 0 ? "-" : v > 0 ? "+" : ""}$${Math.round(Math.abs(v)).toLocaleString("en-US")}`;
export const signedPct = (v: number) => `${v < 0 ? "-" : v > 0 ? "+" : ""}${Math.abs(v).toFixed(1)}%`;
export const at12 = (iso: string) => clock12(etClock(iso));

export const help = (title: string, parts: Array<[string, ReactNode]>): CardHelpContent => ({
  title,
  body: (
    <>
      {parts.map(([h, words]) => (
        <HelpSection key={h} title={h}>
          <p>{words}</p>
        </HelpSection>
      ))}
    </>
  ),
});

export type Row = {
  label: string;
  value: ReactNode;
  total?: boolean;
  /** One part of the row above, already inside its figure. */
  part?: boolean;
  /** Where two rows can share a label. */
  id?: string;
};
export function Rows({ rows }: { rows: Row[] }) {
  return (
    <dl className="lt-sums mt-sums">
      {rows.map((r) => (
        <div key={r.id ?? r.label} className={r.total ? "is-total" : r.part ? "is-part" : undefined}>
          <dt>{r.label}</dt>
          <dd>{r.value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Legend({ items }: { items: Array<[string, string]> }) {
  return (
    <ul className="mt-legend ey-legend" aria-label="legend">
      {items.map(([cls, words]) => (
        <li key={words}>
          <i className={cls} />
          {words}
        </li>
      ))}
    </ul>
  );
}

/** Rows shown before the rest are asked for. */
export const ROWS = 8;
export function ShowAll({ all, n, onToggle }: { all: boolean; n: number; onToggle: () => void }) {
  return n <= ROWS ? null : (
    <button type="button" className="pf-more" aria-expanded={all} onClick={onToggle}>
      {all ? "Fewer" : `All ${fmtCount(n)}`}
    </button>
  );
}

/** A stamp as its time today, or its date and time. */
export function stamp(iso: string, today: string): string {
  const day = new Date(iso).toLocaleDateString("en-CA", { timeZone: "America/New_York" });
  return day === today ? at12(iso) : `${shortDay(day)}, ${at12(iso)}`;
}

export function Money({ v, cls, cost = false }: { v: number | null; cls: string; cost?: boolean }) {
  return <span className={`ey-n ${cls}`}>{cost ? <Cost v={v} /> : <Cash v={v} />}</span>;
}

/** A set of trades from entries to net, each cost on its own line; the rows add up to the cent. */
export function moneyRows(m: {
  entry: number | null;
  exit: number | null;
  gross: number | null;
  fees: number | null;
  settlement: number | null;
  slippage: number | null;
  net: number | null;
}): Row[] {
  return [
    { label: "Entries", value: <Cash v={m.entry} /> },
    { label: "Exits", value: <Cash v={m.exit} /> },
    { label: "Gross", value: <Cash v={m.gross} />, total: true },
    { label: "Fees", value: <Cost v={m.fees} /> },
    { label: "Settlement fees", value: <Cost v={m.settlement} /> },
    { label: "Slippage", value: <Cost v={m.slippage} /> },
    { label: "Net", value: <Cash v={m.net} />, total: true },
  ];
}

/** Whether a report moved more than its options priced in. */
export const outside = (m: Move) => m.expectedPct !== null && m.movedPct !== null && Math.abs(m.movedPct) > m.expectedPct;

export function MoveBar({ m, axis }: { m: Move & { symbol: string }; axis: number }) {
  const px = (v: number) => `${(((v + axis) / (2 * axis)) * 100).toFixed(1)}%`;
  const said = `${m.symbol}: expected ${m.expectedPct === null ? "not recorded" : `${m.expectedPct.toFixed(1)}% either way`}, moved ${m.movedPct === null ? "not recorded" : signedPct(m.movedPct)}`;
  return (
    <span className="ey-move" role="img" aria-label={said}>
      {m.expectedPct !== null && (
        <i className="ey-expected" style={{ left: px(-m.expectedPct), width: `${((m.expectedPct / axis) * 100).toFixed(1)}%` }} />
      )}
      <i className="ey-zero" />
      {m.movedPct !== null && <i className={`ey-moved ${outside(m) ? "is-out" : ""}`} style={{ left: px(m.movedPct) }} />}
    </span>
  );
}

/** A line for each set-apart arm, and one for the ended trials together. */
export function apartRows({ apart, trials }: Pick<Today["era"], "apart" | "trials">): Row[] {
  const rest = apart.filter((a) => a.group !== "advised").map((a) => ({ label: armWords(a.arm), value: <Cash v={a.net} /> }));
  return trials.arms === 0 ? rest : [...rest, { label: plural(trials.arms, "ended trial"), value: <Cash v={trials.net} /> }];
}

/** Net over time: a bar each, up or down from zero on one scale, its words on the bar. */
export function NetBars({ bars, what }: { bars: Array<{ day: string; net: number; trades: number; said: string }>; what: string }) {
  const max = Math.max(1, ...bars.map((b) => Math.abs(b.net)));
  const axis = whole(max).slice(1);
  return (
    <div className="ey-weeks">
      <div className="ey-plot">
        <span className="ey-axis ey-n" aria-hidden="true">
          <span>+{axis}</span>
          <span>$0</span>
          <span>-{axis}</span>
        </span>
        <ul aria-label={what}>
          {bars.map((b) => {
            const said = `${b.said}: ${b.trades === 0 ? "nothing closed" : `${fmtUsd(b.net)} on ${plural(b.trades, "trade")}`}`;
            return (
              <li key={b.day} title={said} aria-label={said}>
                <span>{b.net > 0 && <i className="ey-kept" style={{ height: `${((b.net / max) * 100).toFixed(1)}%` }} />}</span>
                <span>{b.net < 0 && <i className="ey-lost" style={{ height: `${((-b.net / max) * 100).toFixed(1)}%` }} />}</span>
              </li>
            );
          })}
        </ul>
      </div>
      <div className="ey-x ey-n" aria-hidden="true">
        {spread(bars.length, 4).map((i) => (
          <span key={i}>{shortDay(bars[i]!.day)}</span>
        ))}
      </div>
      <Legend
        items={[
          ["ey-kept", "made money"],
          ["ey-lost", "lost money"],
        ]}
      />
    </div>
  );
}

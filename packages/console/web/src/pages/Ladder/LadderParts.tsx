/** Parts the ladder's tabs share: a fund's lots on one price scale, and its session against the prices the
 *  lots buy and sell at. Every price, mark and level arrives computed (`cli day`). */
import { Fragment, type ReactNode } from "react";
import { LADDER_HOSPITAL_DAYS, type LadderDayFill, type LadderDayFund, type LadderDayOpenLot, type LadderDayStep } from "@console/shared";
import { WarnChip } from "../../components/WarnChip";
import { etToday } from "../../lib/etTime";
import { clock12 } from "../../lib/earningsToday";
import { priceTicks, waitWords } from "../../lib/ladderWords";
import { plural } from "../../lib/format";
import { Legend, NR, shortDay } from "../Earnings/EarningsParts";
import { Cash } from "../Meic/SummarySlide";

const p2 = (v: number) => v.toFixed(2);
const pc = (v: number) => `${v.toFixed(2)}%`;

/* ---------------------------------------------------------------- lots on one price scale */

/** How far the bid is from the lot's sell price, as a share of the bid. */
const toGo = (l: LadderDayOpenLot) => (l.bid === null || l.target === null || l.bid <= 0 ? null : (l.target / l.bid - 1) * 100);

/** The lot nearest its sell price; null when none has a bid. */
export function nextSale(lots: readonly LadderDayOpenLot[]): string | null {
  const near = lots.filter((l) => toGo(l) !== null).sort((a, b) => toGo(a)! - toGo(b)!)[0];
  return near?.position_id ?? null;
}

function LotBar({ l, at }: { l: LadderDayOpenLot; at: (v: number) => number }) {
  const said = [`paid ${p2(l.cost)}`, l.bid === null ? "bid n/r" : `bid ${p2(l.bid)}`, l.target === null ? "" : `sells at ${p2(l.target)}`];
  return (
    <span className="ly-bar" role="img" aria-label={said.filter(Boolean).join(", ")}>
      {l.bid !== null && (
        <i
          className={l.bid >= l.cost ? "ey-kept" : "ey-lost"}
          style={{ left: pc(Math.min(at(l.bid), at(l.cost))), width: pc(Math.abs(at(l.bid) - at(l.cost))) }}
        />
      )}
      <i className="ly-paid" style={{ left: pc(at(l.cost)) }} />
      {l.target !== null && <i className="ly-target" style={{ left: pc(at(l.target)) }} />}
      {l.bid !== null && <i className="ly-bid" style={{ left: pc(at(l.bid)) }} />}
    </span>
  );
}

/** Open lots, a fund at a time, each fund's on one price scale with its ends labeled. */
export function LotRows({ lots, day }: { lots: readonly LadderDayOpenLot[]; day: string }) {
  const funds = [...new Set(lots.map((l) => l.symbol))];
  const next = nextSale(lots);
  return (
    <>
      {funds.map((fund) => {
        const mine = lots.filter((l) => l.symbol === fund);
        const ticks = priceTicks(mine.flatMap((l) => [l.cost, l.bid, l.target]).filter((v): v is number => v !== null));
        const lo = ticks[0]!;
        const span = ticks.at(-1)! - lo;
        const at = (v: number) => ((v - lo) / span) * 100;
        return (
          <Fragment key={fund}>
            <div className="ly-lots-cols" aria-hidden="true">
              <span>Lot</span>
              <span className="ly-scale ey-n">
                {ticks.map((t, i) => (
                  <span
                    key={t}
                    className={i === 0 ? "is-first" : i === ticks.length - 1 ? "is-last" : undefined}
                    style={{ left: pc(at(t)) }}
                  >
                    {p2(t)}
                  </span>
                ))}
              </span>
              <span>To its sale</span>
              <span>At the bid</span>
            </div>
            <ul className="ey-rows ly-lots">
              {mine.map((l) => {
                const go = toGo(l);
                return (
                  <li key={l.position_id}>
                    <span className="ey-two">
                      <b className="ey-id">
                        {l.shares} {l.symbol}
                      </b>
                      <small>
                        {l.bought_session === day
                          ? `${day === etToday() ? "Today" : shortDay(day)}${l.bought_time === null ? "" : `, ${clock12(l.bought_time)}`}`
                          : `${shortDay(l.bought_session)}, ${plural(l.days, "day")}`}
                      </small>
                    </span>
                    <span className="ly-where">
                      <LotBar l={l} at={at} />
                      <span className="ly-ends ey-n">
                        paid {p2(l.cost)} · {l.target === null ? "sell price n/r" : `sells at ${p2(l.target)}`}
                      </span>
                    </span>
                    <span className="ly-go">
                      <span>
                        {go === null ? (
                          NR
                        ) : go <= 0 ? (
                          <b>at its price</b>
                        ) : (
                          <>
                            <b className="ey-n">{go.toFixed(1)}%</b> <small>to go</small>
                          </>
                        )}
                      </span>
                      {l.position_id === next && <span className="chip">next sale</span>}
                      {l.days > LADDER_HOSPITAL_DAYS && (
                        <WarnChip tone="plain" label="old" title="Held a long time">
                          <p>
                            Held more than {LADDER_HOSPITAL_DAYS} days, the mark the group that trades this rule uses. Nothing acts on it.
                          </p>
                        </WarnChip>
                      )}
                    </span>
                    <b className="ey-n">{l.mark === null ? NR : <Cash v={l.mark} />}</b>
                  </li>
                );
              })}
            </ul>
          </Fragment>
        );
      })}
      <Legend
        items={[
          ["ey-kept", "above paid"],
          ["ey-lost", "below paid"],
          ["ly-key-paid", "paid"],
          ["ly-key-target", "sells here"],
          ["ly-key-bid", "bid"],
        ]}
      />
    </>
  );
}

/* ---------------------------------------------------------------- the session's price */

export const PLOT_PX = 208;
/** The least room between two price labels. */
const LABEL_PX = 17;

export type LineKind = "target" | "close" | "bought" | "next";
export interface PriceModel {
  points: string;
  lines: Array<{ kind: LineKind; price: number; y: number; labelY: number }>;
  dots: Array<{ kind: "buy" | "sell" | "low" | "last"; x: number; y: number }>;
  gaps: Array<{ x: number; w: number }>;
  ticks: Array<{ hm: string; x: number }>;
  /** Sell prices too far above the session to share its scale. */
  above: number[];
}

const minuteOf = (hm: string) => Number(hm.slice(0, 2)) * 60 + Number(hm.slice(3, 5));

/** Labels pushed apart to `gap`, kept inside the plot. `ys` ascending. Pure. */
export function spreadLabels(ys: readonly number[], height: number = PLOT_PX, gap: number = LABEL_PX): number[] {
  const at: number[] = [];
  for (const y of ys) at.push(Math.max(y, at.length === 0 ? 7 : at.at(-1)! + gap));
  for (let i = at.length - 1; i >= 0; i--) at[i] = Math.min(at[i]!, height - 7 - (at.length - 1 - i) * gap);
  return at;
}

/**
 * A fund's session on one scale. The scale holds the price, the close before and every fill; a sell price
 * joins it only when near enough (half the session's range past either end), so a lot bought much higher
 * does not flatten the day. The others are named above the chart. x is a percentage, y pixels. Pure.
 */
export function priceModel({
  hours,
  fund,
  fills,
  targets,
  next,
}: {
  hours: { start: string; end: string };
  fund: LadderDayFund;
  fills: readonly LadderDayFill[];
  targets: readonly number[];
  next: number | null;
}): PriceModel {
  const t0 = minuteOf(hours.start);
  const t1 = minuteOf(hours.end);
  const x = (hm: string) => Math.min(100, Math.max(0, ((minuteOf(hm) - t0) / (t1 - t0)) * 100));
  const once = (xs: readonly number[]) => [...new Set(xs.map((v) => Math.round(v * 100) / 100))];
  const bought = once(fills.filter((f) => f.side === "buy").map((f) => f.price));
  const base = [
    ...fund.path.map(([, mid]) => mid),
    ...fills.map((f) => f.price),
    ...(fund.low_ask === null ? [] : [fund.low_ask]),
    ...(fund.ref_close === null ? [] : [fund.ref_close]),
  ];
  const lo0 = base.length === 0 ? 0 : Math.min(...base);
  const hi0 = base.length === 0 ? 1 : Math.max(...base);
  const room = Math.max(hi0 - lo0, hi0 * 0.01) / 2;
  const near = (v: number) => v >= lo0 - room && v <= hi0 + room;
  const drawn = once(targets).filter(near);
  const step = next !== null && near(next) && !bought.includes(next) ? [next] : [];
  const all = [...base, ...drawn, ...step];
  const lo1 = all.length === 0 ? 0 : Math.min(...all);
  const hi1 = all.length === 0 ? 1 : Math.max(...all);
  const pad = Math.max(hi1 - lo1, hi1 * 0.01) * 0.06;
  const y = (v: number) => ((hi1 + pad - v) / (hi1 - lo1 + 2 * pad)) * PLOT_PX;
  const lines = [
    ...drawn.map((price) => ({ kind: "target" as const, price })),
    ...(fund.ref_close === null ? [] : [{ kind: "close" as const, price: fund.ref_close }]),
    ...bought.map((price) => ({ kind: "bought" as const, price })),
    ...step.map((price) => ({ kind: "next" as const, price })),
  ].sort((a, b) => b.price - a.price);
  const labels = spreadLabels(lines.map((l) => y(l.price)));
  const last = fund.path.at(-1);
  const noon = ["12:00", "16:00"].filter((hm) => minuteOf(hm) > t0 && minuteOf(hm) < t1);
  return {
    points: fund.path.map(([hm, mid]) => `${(x(hm) * 10).toFixed(1)},${y(mid).toFixed(1)}`).join(" "),
    lines: lines.map((l, i) => ({ ...l, y: y(l.price), labelY: labels[i]! })),
    dots: [
      ...fills.filter((f) => f.time !== null).map((f) => ({ kind: f.side, x: x(f.time!), y: y(f.price) })),
      ...(fund.low_ask === null || fund.low_at === null ? [] : [{ kind: "low" as const, x: x(fund.low_at), y: y(fund.low_ask) }]),
      ...(last === undefined ? [] : [{ kind: "last" as const, x: x(last[0]), y: y(last[1]) }]),
    ],
    gaps: fund.gaps.map((g) => ({ x: x(g.start), w: Math.max(0.4, x(g.end) - x(g.start)) })),
    ticks: [hours.start, ...noon, hours.end].map((hm) => ({ hm, x: x(hm) })),
    above: once(targets).filter((v) => !near(v)),
  };
}

const LINE_WORDS: Record<LineKind, string> = { target: "target", close: "close", bought: "bought at", next: "next buy" };
/** "12:00" reads "12 PM"; a time off the hour keeps its minutes. The AM or PM gives way on a phone. */
function axisWords(hm: string): ReactNode {
  const [time, half] = clock12(hm).split(" ");
  return (
    <>
      {time!.replace(/:00$/, "")}
      <em> {half}</em>
    </>
  );
}

export function PriceChart({
  symbol,
  hours,
  fund,
  fills,
  targets,
  next,
  children,
}: {
  symbol: string;
  hours: { start: string; end: string };
  fund: LadderDayFund;
  fills: readonly LadderDayFill[];
  targets: readonly number[];
  next: number | null;
  /** The next buys, under the chart. */
  children?: ReactNode;
}) {
  const m = priceModel({ hours, fund, fills, targets, next });
  const has = (kind: string) => m.lines.some((l) => l.kind === kind) || m.dots.some((d) => d.kind === kind);
  const facts: string[] = [];
  if (fund.low_ask !== null) facts.push(`low ${p2(fund.low_ask)}${fund.low_at === null ? "" : ` at ${clock12(fund.low_at)}`}`);
  if (fund.last_bid !== null && fund.ref_close !== null && fund.ref_close > 0) {
    const off = (fund.last_bid / fund.ref_close - 1) * 100;
    const far = Math.abs(off).toFixed(1);
    facts.push(far === "0.0" ? "at the close before" : `${far}% ${off < 0 ? "under" : "over"} the close before`);
  }
  const legend: Array<[string, string]> = [
    ...(m.points === "" ? [] : [["ly-key-price", "price"] as [string, string]]),
    ...(has("close") ? [["ly-key-close", "the close before"] as [string, string]] : []),
    ...(has("bought") || has("next") ? [["ly-key-step", "buy step"] as [string, string]] : []),
    ...(has("target") ? [["ly-key-line", "lot target"] as [string, string]] : []),
    ...(has("buy") ? [["ly-key-buy", "bought"] as [string, string]] : []),
    ...(has("sell") ? [["ly-key-sell", "sold"] as [string, string]] : []),
    ...(has("low") ? [["ly-key-low", "the day's low"] as [string, string]] : []),
    ...(m.gaps.length > 0 ? [["ly-key-gap", "no quotes"] as [string, string]] : []),
  ];
  return (
    <div className="ly-fund">
      <div className="ly-fund-head">
        <b className="ey-id">{symbol}</b>
        <span>
          {fund.last_bid === null ? (
            "no quote recorded"
          ) : (
            <>
              bid <b>{p2(fund.last_bid)}</b>
              {fund.last_at === null ? "" : ` at ${clock12(fund.last_at)}`}
            </>
          )}
          {facts.map((f) => ` · ${f}`)}
        </span>
      </div>
      {m.above.length > 0 && <p className="ly-above">Above the chart: {m.above.map((v) => `target ${p2(v)}`).join(", ")}</p>}
      <div className="ly-plotrow">
        <div
          className="ly-plot"
          style={{ height: `${PLOT_PX}px` }}
          role="img"
          aria-label={`${symbol} through the session: ${facts.join(", ") || "no quote recorded"}`}
        >
          <svg viewBox={`0 0 1000 ${PLOT_PX}`} preserveAspectRatio="none" aria-hidden="true">
            {m.gaps.map((g) => (
              <rect key={g.x} className="ly-gap" x={g.x * 10} y={0} width={g.w * 10} height={PLOT_PX} />
            ))}
            {m.lines.map((l) => (
              <line key={`${l.kind}${l.price}`} className={`is-${l.kind}`} x1={0} x2={1000} y1={l.y} y2={l.y} />
            ))}
            {m.points !== "" && <polyline points={m.points} />}
          </svg>
          {m.dots.map((d) => (
            <i key={`${d.kind}${d.x}-${d.y}`} className={`is-${d.kind}`} style={{ left: pc(d.x), top: `${d.y.toFixed(1)}px` }} />
          ))}
        </div>
        <div className="ly-labels ey-n">
          {m.lines.map((l) => (
            <span key={`${l.kind}${l.price}`} className={`is-${l.kind}`} style={{ top: `${l.labelY.toFixed(0)}px` }}>
              <em>{LINE_WORDS[l.kind]} </em>
              <b>{p2(l.price)}</b>
            </span>
          ))}
        </div>
      </div>
      <div className="ly-axis ey-n" aria-hidden="true">
        {m.ticks.map((t, i) => (
          <span key={t.hm} className={i === 0 ? "is-first" : i === m.ticks.length - 1 ? "is-last" : undefined} style={{ left: pc(t.x) }}>
            {axisWords(t.hm)}
          </span>
        ))}
      </div>
      {children}
      <Legend items={legend} />
    </div>
  );
}

const STEP_NAMES = ["Next buy", "The step after"];

/** Where the next lots buy, each with what keeps it from buying there. `none` is said when there is none. */
export function NextBuys({
  steps,
  bid,
  head,
  none,
}: {
  steps: readonly LadderDayStep[];
  bid: number | null;
  head: ReactNode;
  none: string;
}) {
  return (
    <div className="ly-next">
      <span className="ly-next-head">{head}</span>
      {steps.length === 0 ? (
        <p>{none}</p>
      ) : (
        <ul>
          {steps.map((s, i) => {
            const [chip, why] = s.waits === null ? [null, ""] : waitWords(s.waits);
            const under = bid === null || bid <= 0 ? null : (1 - s.price / bid) * 100;
            return (
              <li key={s.price}>
                <span>
                  {STEP_NAMES[i] ?? "Then"} <b className="ey-n">{p2(s.price)}</b>
                </span>
                <span className="ey-n muted">
                  {under === null ? "" : under > 0 ? `${under.toFixed(1)}% under the bid` : "at or over the bid"}
                </span>
                {s.resting === true ? (
                  <WarnChip tone="plain" label="resting" title="At the broker">
                    <p>A buy for {plural(s.shares, "share")} waits at the broker at this price.</p>
                  </WarnChip>
                ) : chip !== null ? (
                  <WarnChip label={chip}>
                    <p>{why}</p>
                  </WarnChip>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

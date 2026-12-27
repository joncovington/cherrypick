/**
 * Earnings' positions tab: what is held now and what closing it would make, where the risk sits, each trade's
 * price against its strikes, what would end it, and what the set-apart copies are doing. With nothing held it
 * says what closed last and when something can open.
 *
 * One read (`/api/earnings/positions`, server/src/readers/earningsPositions.ts), so the name and the strategy
 * picked narrow every card. Sums are the strategies' own trades; a copy is in none.
 */
import { useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import type {
  EarningsHeldEvent,
  EarningsPosition,
  EarningsPositionDetail,
  EarningsPositions as Positions,
  EarningsRiskRow,
} from "@console/shared";
import { useEarningsPosition, useEarningsPositions } from "../../lib/api";
import { fmtCount, plural } from "../../lib/format";
import { clock12, reasonWords, strategyWords, trackOf } from "../../lib/earningsToday";
import {
  boxOf,
  copyWords,
  endWords,
  expiryNote,
  logWords,
  loopWords,
  nearestWords,
  placeOf,
  runsOf,
  sessionWords,
  strikeWords,
  whenWords,
  type PathBox,
} from "../../lib/earningsPositions";
import { etClock } from "../../lib/etTime";
import { CardWait } from "../../components/CardWait";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { fmtUsd } from "../../components/summary/kit";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Cost, Fig, Foot, IntegrityChip, More, dayLabel } from "../Meic/SummarySlide";
import { Legend, NR, Rows, help, shortDay, signedPct, stamp, whole } from "./EarningsParts";

const dollars = (v: number | null) => (v === null ? NR : `$${Math.round(v).toLocaleString("en-US")}`);
const cash = (v: number | null) => (v === null ? NR : <Cash v={v} />);

/* --- the head card --------------------------------------------------------------------- */

const HEAD_HELP = help("Which trades these are", [
  ["Open means now", "There is no date to pick. A trade that has closed is on History."],
  ["Every card", "The name and the strategy chosen here narrow every card on the page."],
  ["Paper only", "These are the paper loop's trades. No order is ever sent for one."],
]);

export interface EarningsPositionsProps {
  integrity?: ReactNode;
  integrityAttention?: boolean;
}

type Picked = { symbol: string | null; strategy: string | null };

function Head({
  p,
  x,
  picked,
  onPick,
}: {
  p: EarningsPositionsProps;
  x: Positions | undefined;
  picked: Picked;
  onPick: (c: Partial<Picked>) => void;
}) {
  const [open, setOpen] = useState(false);
  const pick = (key: keyof Picked, all: string, label: string, list: string[], words: (v: string) => string) => {
    const value = picked[key];
    // A choice from the address stays listed once its trade has closed.
    const shown = value === null || list.includes(value) ? list : [value, ...list];
    return (
      <select
        className={`chip review-session-select ${value === null ? "" : "scope-select-off-default"}`}
        aria-label={label}
        value={value ?? ""}
        onChange={(e) => onPick({ [key]: e.target.value === "" ? null : e.target.value })}
      >
        <option value="">{all}</option>
        {shown.map((v) => (
          <option key={v} value={v}>
            {words(v)}
          </option>
        ))}
      </select>
    );
  };
  return (
    <Card
      title="Earnings"
      collapseKey="earnings-positions-head"
      className="is-head lv-12 mt-head"
      help={HEAD_HELP}
      controls={
        <>
          {pick("symbol", "every name", "name", x?.options.names ?? [], (v) => v)}
          {pick("strategy", "every strategy", "strategy", x?.options.strategies ?? [], strategyWords)}
        </>
      }
      warnings={
        <>
          <span className="chip">open means now, so no date</span>
          <IntegrityChip p={p} open={open} onToggle={() => setOpen((v) => !v)} />
        </>
      }
    >
      {open ? <div className="mt-integrity-body">{p.integrity}</div> : null}
    </Card>
  );
}

/* --- what it is worth ------------------------------------------------------------------- */

const NOW_HELP = help("If everything closed now", [
  [
    "Close now",
    "What closing would cost or bring at the middle of the last quotes the loop could use. It is not an offer: a real close pays part of the spread.",
  ],
  ["Net", "Entries and closing cash, less what entering cost. The cost of closing is not in it, because it has not been paid."],
  [
    "Most they can lose",
    "Each trade's own worst case, added up. Two trades on one name cannot always both lose the most, so the real worst can be smaller.",
  ],
  ["First dated end", "The first time the clock would close one of them: at its session limit, or on its expiration day."],
]);

export function NowCard({ x }: { x: Positions }) {
  const h = x.held;
  const n = h.trades.length;
  const end = h.firstEnd;
  return (
    <Card
      title="If everything closed now"
      collapseKey="earnings-positions-now"
      className="lv-12 ss-card"
      help={NOW_HELP}
      warnings={
        <>
          {h.unmarked > 0 && (
            <WarnChip label={`${fmtCount(h.unmarked)} not priced`} title="No price">
              <p>{plural(h.unmarked, "trade")} here has had no usable price yet, so no total is given.</p>
            </WarnChip>
          )}
          {h.oldestMark !== null && <span className="chip">priced {stamp(h.oldestMark, x.today)}</span>}
          <span className="chip">closing costs not in it</span>
        </>
      }
    >
      <div className="ep-two">
        <div>
          <Lead value={cash(h.net)} unit="net">
            {plural(n, "trade")} open, at the middle price, after entry costs
          </Lead>
          <dl className="mt-figs ey-figs ep-figs">
            <Fig label="Most they can lose">{dollars(h.atRisk)}</Fig>
            <Fig label="Names">{fmtCount(h.names)}</Fig>
            <Fig label="Held back from closing">{fmtCount(h.blocked)}</Fig>
            <Fig label="First dated end">{end === null ? NR : whenWords(end.day, end.time, x.today)}</Fig>
          </dl>
        </div>
        <Rows
          rows={[
            { label: "Entries", value: cash(h.entry) },
            { label: "Close now, at the middle price", value: cash(h.closeNow) },
            { label: "Gross", value: cash(h.gross), total: true },
            { label: "Entry fees", value: <Cost v={h.entryFees} /> },
            // Nothing held has settled.
            { label: "Settlement fees", value: <Cost v={0} /> },
            { label: "Entry slippage", value: <Cost v={h.entrySlippage} /> },
            { label: "Net", value: cash(h.net), total: true },
          ]}
        />
      </div>
      <Foot>
        <More to="/earnings/summary">Today</More>
        <More to="/earnings/decisions">Decisions</More>
      </Foot>
    </Card>
  );
}

/* --- where the risk is ------------------------------------------------------------------- */

const RISK_HELP = help("Where the risk is", [
  ["Most to lose", "Each trade's own worst case, added up trade by trade. It does not net a call spread against a put spread on one name."],
  ["One report", "Trades on one name are read by the same report, so they win or lose together more often than trades on different names."],
  ["Set-apart copies", "The filtered and exit arms repeat these trades. They are in no figure here."],
]);

function RiskBars({ rows, head, words }: { rows: EarningsRiskRow[]; head: string; words: (r: EarningsRiskRow) => ReactNode }) {
  const max = Math.max(1, ...rows.map((r) => r.atRisk ?? 0));
  return (
    <>
      <div className="ey-cols ep-risk" aria-hidden="true">
        <span>{head}</span>
        <span />
        <span>Most to lose</span>
        <span>Net now</span>
      </div>
      <ul className="ey-rows">
        {rows.map((r) => (
          <li key={r.key} className="ep-risk">
            <span className="ey-two">
              <b className="ey-id">{words(r)}</b>
              <small>{plural(r.trades, "trade")}</small>
            </span>
            <i className="ep-bar" aria-hidden="true">
              <i style={{ width: `${(((r.atRisk ?? 0) / max) * 100).toFixed(1)}%` }} />
            </i>
            <b className="ey-n">{dollars(r.atRisk)}</b>
            <b className="ey-n">{cash(r.net)}</b>
          </li>
        ))}
      </ul>
    </>
  );
}

export function NameCard({ x }: { x: Positions }) {
  const top = x.byName[0]!;
  const share = x.held.atRisk === null || x.held.atRisk <= 0 || top.atRisk === null ? null : (top.atRisk / x.held.atRisk) * 100;
  return (
    <Card
      title="By name"
      collapseKey="earnings-positions-names"
      className="fl-w6 ss-card"
      help={RISK_HELP}
      warnings={<span className="chip">added trade by trade</span>}
    >
      <Lead value={share === null ? NR : `${share.toFixed(0)}%`} unit={`of it is on ${top.key}`}>
        {plural(top.trades, "trade")} on one report
      </Lead>
      <RiskBars rows={x.byName} head="Name" words={(r) => r.key} />
    </Card>
  );
}

export function ExpiryCard({ x }: { x: Positions }) {
  const n = x.byExpiry.length;
  return (
    <Card title="By expiration" collapseKey="earnings-positions-expiry" className="fl-w6 ss-card" help={RISK_HELP}>
      <Lead value={fmtCount(n)} unit={n === 1 ? "expiration date" : "expiration dates"}>
        {expiryNote(x) ?? "nothing is carried past its own date"}
      </Lead>
      <RiskBars rows={x.byExpiry} head="Expires" words={(r) => (r.key === "" ? "n/r" : dayLabel(r.key, x.today))} />
    </Card>
  );
}

/* --- each trade against its strikes --------------------------------------------------------- */

const LIST_HELP = help("Every open trade", [
  ["The ruler", "One price scale for each name, so its trades line up. The gold marks are strikes sold, the gray ones strikes bought."],
  [
    "Nearest sold strike",
    "How far the price is from it, in percent of the price. Past it, the option sold is in the money. A butterfly is measured to its middle strike, where it makes the most.",
  ],
  ["Expected move", "The move the options priced in at entry, either way from the price then."],
  ["Held", "A rule said close and the quotes were too wide. The loop waits up to the minutes shown in one session, then closes anyway."],
  [
    "The path",
    "The best and the worst are after entry costs, over every saved price. That includes the first minutes of a session, shaded, when nothing can close.",
  ],
]);

function Ruler({ e, t }: { e: EarningsHeldEvent; t: EarningsPosition }) {
  if (e.scale === null || t.legs.length === 0) return <span className="muted">strikes n/r</span>;
  const at = (v: number) => `${placeOf(v, e.scale!).toFixed(2)}%`;
  const wide = (a: number, b: number) => `${(placeOf(b, e.scale!) - placeOf(a, e.scale!)).toFixed(2)}%`;
  const strikes = t.legs.map((l) => l.strike);
  const [lo, hi] = [Math.min(...strikes), Math.max(...strikes)];
  const move = e.priceEntry === null || e.expectedPct === null ? null : (e.priceEntry * e.expectedPct) / 100;
  const said = `${t.symbol} at ${e.priceNow?.toFixed(2) ?? "no price"}: ${t.legs.map((l) => `${l.action === "sell" ? "sold" : "bought"} ${l.strike} ${l.kind}`).join(", ")}`;
  return (
    <span className="ep-ruler" role="img" aria-label={said} title={said}>
      {move !== null && (
        <i className="ep-move" style={{ left: at(e.priceEntry! - move), width: wide(e.priceEntry! - move, e.priceEntry! + move) }} />
      )}
      <i className="ep-span" style={{ left: at(lo), width: wide(lo, hi) }} />
      {t.legs.map((l, i) => (
        <i key={i} className={l.action === "sell" ? "ep-sold" : "ep-bought"} style={{ left: at(l.strike) }} />
      ))}
      {e.priceEntry !== null && <i className="ep-was" style={{ left: at(e.priceEntry) }} />}
      {e.priceNow !== null && <i className="ep-now" style={{ left: at(e.priceNow) }} />}
    </span>
  );
}

function Chart({
  title,
  said,
  box,
  points,
  lines,
  dots,
  start,
}: {
  title: string;
  said: string;
  box: PathBox;
  points: Array<{ day: string; time: string; v: number }>;
  lines: Array<{ v: number; cls: string; words: string }>;
  dots: Array<{ x: number; v: number; cls: string }>;
  start: { x: number; v: number } | null;
}) {
  const all = [...points.map((p) => p.v), ...lines.map((l) => l.v), ...(start === null ? [] : [start.v])];
  const [min, max] = [Math.min(...all), Math.max(...all)];
  const pad = (max - min || 1) * 0.12;
  const [lo, hi] = [min - pad, max + pad];
  const y = (v: number) => `${(((hi - v) / (hi - lo)) * 100).toFixed(2)}%`;
  return (
    <div className="ep-chart">
      <h4>{title}</h4>
      <div className="ep-plot" role="img" aria-label={said}>
        <i className="ep-shut" style={{ left: 0, width: "8%" }} />
        {box.shut.map((s) => (
          <i key={s.left} className="ep-shut" style={{ left: `${s.left.toFixed(2)}%`, width: `${s.width.toFixed(2)}%` }} />
        ))}
        {lines.map((l) => (
          <span key={l.words} className={`ep-line ${l.cls}`} style={{ top: y(l.v) }}>
            <em>{l.words}</em>
          </span>
        ))}
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          {runsOf(points, box, lo, hi).map((r) => (
            <polyline key={r} points={r} />
          ))}
        </svg>
        {start !== null && <i className="ep-pt is-start" style={{ left: `${start.x}%`, top: y(start.v) }} />}
        {dots.map((d) => (
          <i key={d.cls} className={`ep-pt ${d.cls}`} style={{ left: `${d.x.toFixed(2)}%`, top: y(d.v) }} />
        ))}
      </div>
      <div className="ep-x" aria-hidden="true">
        {box.marks.map((m) => (
          <span key={m.words} className={m.last ? "is-last" : undefined} style={{ left: `${m.x.toFixed(2)}%` }}>
            {m.words}
          </span>
        ))}
      </div>
    </div>
  );
}

function Charts({ t, d, exits, today }: { t: EarningsPosition; d: EarningsPositionDetail; exits: string; today: string }) {
  if (d.path.length === 0) return <p className="ts-empty">no price has been saved for it yet</p>;
  const box = boxOf(d, exits);
  const spots = d.path.flatMap((p) => (p.spot === null ? [] : [{ day: p.day, time: p.time, v: p.spot }]));
  const nets = d.path.map((p) => ({ day: p.day, time: p.time, v: p.net }));
  const last = nets.at(-1)!;
  const entry = d.enteredAt === null || d.sessions[0] === undefined ? 0 : box.x(d.sessions[0].day, d.enteredAt);
  const [best, worst] = [d.best!, d.worst!];
  const spot = spots.at(-1);
  return (
    <>
      <div className="ep-charts">
        {spot !== undefined && (
          <Chart
            title="Share price"
            said={`${t.symbol} from ${d.priceEntry?.toFixed(2) ?? "n/r"} at entry to ${spot.v.toFixed(2)}`}
            box={box}
            points={spots}
            lines={d.sold.map((s) => ({ v: s.strike, cls: "is-sold", words: `${s.strike} ${s.kind} sold` }))}
            dots={[{ x: box.x(spot.day, spot.time), v: spot.v, cls: "is-now" }]}
            start={d.priceEntry === null ? null : { x: entry, v: d.priceEntry }}
          />
        )}
        <Chart
          title="This trade, net"
          said={`net from ${d.start === null ? "n/r" : fmtUsd(d.start)} at entry to ${fmtUsd(last.v)}; best ${fmtUsd(best.net)}, worst ${fmtUsd(worst.net)}`}
          box={box}
          points={nets}
          lines={[
            ...(d.target === null ? [] : [{ v: d.target, cls: "is-target", words: `target ${fmtUsd(d.target)}` }]),
            { v: 0, cls: "is-zero", words: "$0" },
            ...(d.stop === null ? [] : [{ v: d.stop, cls: "is-stop", words: `stop ${fmtUsd(d.stop)}` }]),
          ]}
          dots={[
            { x: box.x(best.day, best.time), v: best.net, cls: "is-best" },
            { x: box.x(worst.day, worst.time), v: worst.net, cls: "is-worst" },
            { x: box.x(last.day, last.time), v: last.v, cls: "is-now" },
          ]}
          start={d.start === null ? null : { x: entry, v: d.start }}
        />
      </div>
      <Legend
        items={[
          ["ep-k-path", "path"],
          ["ep-k-sold", "sold strike"],
          ...(d.target === null ? [] : [["ep-k-target", "target"] as [string, string]]),
          ...(d.stop === null ? [] : [["ep-k-stop", "stop"] as [string, string]]),
          ["ep-k-best", `best ${fmtUsd(best.net)} at ${whenWords(best.day, best.time, today)}`],
          ["ep-k-worst", `worst ${fmtUsd(worst.net)} at ${whenWords(worst.day, worst.time, today)}`],
          ["ep-k-shut", "loop cannot close"],
        ]}
      />
    </>
  );
}

function Opened({ t, x }: { t: EarningsPosition; x: Positions }) {
  const q = useEarningsPosition(t.orderId);
  const d = q.data;
  if (q.isError) return <p className="ts-empty">the read failed: {q.error instanceof Error ? q.error.message : "unknown error"}</p>;
  if (d === undefined) return <CardWait shape="lines" />;
  const e = d.ends;
  const when = (v: { day: string; time: string } | null) => (v === null ? NR : whenWords(v.day, v.time, x.today));
  const ends = [
    { label: "Target, net", value: cash(d.target) },
    { label: "Stop, net", value: t.sessionCap === null ? "none" : cash(d.stop) },
    ...(d.firstCheck === null
      ? []
      : [
          {
            label: `Behind at ${whenWords(d.firstCheck.day, d.firstCheck.time, x.today)}`,
            value: { ahead: "closes", owed: "closes when it can", done: "no, passed" }[d.firstCheck.state],
          },
        ]),
    ...(e.sessions === null
      ? []
      : [{ label: "Session limit", value: e.sessions.day === null ? "after expiry" : shortDay(e.sessions.day) }]),
    ...(e.pin === null || d.sold.length === 0 ? [] : [{ label: "Price near a sold strike", value: <>from {when(e.pin)}</> }]),
    // One the session limit closes first has none.
    ...(e.expiry === null && t.expiration !== null ? [] : [{ label: "Expiry close", value: when(e.expiry) }]),
    { label: "Early assignment", value: d.assignment ? "after entry day" : "not checked" },
  ];
  return (
    <div className="ep-open">
      <Charts t={t} d={d} exits={x.clock.exits} today={x.today} />
      <div className="ep-parts">
        <div>
          <h4>Its legs, at entry</h4>
          <Rows
            rows={[
              ...d.legs.map((l) => ({
                label: `${l.action === "sell" ? "Sold" : "Bought"} ${l.contracts} ${l.kind} ${l.strike}`,
                value: cash(l.cash),
              })),
              ...(d.difference === null || d.difference === 0 ? [] : [{ label: "Off the leg middles", value: cash(d.difference) }]),
              { label: "Entry", value: cash(t.entryCash), total: true },
            ]}
          />
        </div>
        <div>
          <h4>If closed now</h4>
          <Rows
            rows={[
              { label: "Entry", value: cash(t.entryCash) },
              { label: "Close now", value: cash(t.closeNow) },
              { label: "Gross", value: cash(t.gross), total: true },
              { label: "Entry fees", value: <Cost v={t.entryFees} /> },
              // Nothing held has settled.
              { label: "Settlement fees", value: <Cost v={0} /> },
              { label: "Entry slippage", value: <Cost v={t.entrySlippage} /> },
              { label: "Net", value: cash(t.net), total: true },
            ]}
          />
        </div>
        <div>
          <h4>What would end it</h4>
          <Rows rows={ends} />
        </div>
        <div>
          <h4>What the loop decided</h4>
          {d.log.length === 0 ? (
            <p className="ts-empty">no check has been saved</p>
          ) : (
            <ol className="ey-clock ep-log">
              {d.log.map((l, i) => (
                <li key={`${l.day}${l.time}${i}`} className={i === 0 ? "is-now" : "is-done"}>
                  <i aria-hidden="true" />
                  <span className="ey-n">{whenWords(l.day, l.time, x.today)}</span>
                  <span>{logWords(l.loop)}</span>
                </li>
              ))}
            </ol>
          )}
        </div>
      </div>
    </div>
  );
}

export function ListCard({ x, opened, onOpen }: { x: Positions; opened: string | null; onOpen: (id: string | null) => void }) {
  const missing = x.events.filter((e) => e.expectedPct === null).length;
  const blocked = x.held.blocked;
  return (
    <Card
      title="Every open trade"
      collapseKey="earnings-positions-list"
      className="lv-12 ss-card"
      help={LIST_HELP}
      warnings={
        <>
          {blocked > 0 && (
            <WarnChip label={`${fmtCount(blocked)} held back`} title="An exit is waiting">
              <p>A rule said to close and the loop could not. The row says why.</p>
            </WarnChip>
          )}
          {missing > 0 && <span className="chip">{fmtCount(missing)} expected move n/r</span>}
        </>
      }
    >
      <div className="ep-row ep-head" aria-hidden="true">
        <span>Trade</span>
        <span>Strikes against the share price</span>
        <span className="ep-near">Nearest sold strike</span>
        <span>The loop is</span>
        <span>Net now</span>
      </div>
      {x.events.map((e) => (
        <div key={`${e.symbol}${e.entered ?? ""}`} className="ep-event">
          <p>
            <b className="ey-id">{e.symbol}</b>
            <span>
              at entry <b>{e.priceEntry?.toFixed(2) ?? "n/r"}</b>
            </span>
            <span>
              now <b>{e.priceNow?.toFixed(2) ?? "n/r"}</b>
            </span>
            <span>
              moved <b>{e.movedPct === null ? "n/r" : signedPct(e.movedPct)}</b>
            </span>
            <span>
              expected <b>{e.expectedPct === null ? "n/r" : `±${e.expectedPct.toFixed(1)}%`}</b>
            </span>
          </p>
          <ul>
            {e.trades.map((t) => {
              const loop = loopWords(t.loop);
              const isOpen = opened === t.orderId;
              return (
                <li key={t.orderId}>
                  <button type="button" className="ep-row" aria-expanded={isOpen} onClick={() => onOpen(isOpen ? null : t.orderId)}>
                    <span className="ey-two">
                      <b>{strategyWords(t.strategy)}</b>
                      <small>{sessionWords(t)}</small>
                    </span>
                    <span className="ep-strikes">
                      <Ruler e={e} t={t} />
                      <small className="ey-n">{strikeWords(t.legs)}</small>
                    </span>
                    <span className="ep-near ey-n">{nearestWords(t.nearest) ?? NR}</span>
                    <span className="ep-loop">
                      <span className={`chip ${loop.warn ? "chip-warn" : ""}`}>{loop.chip}</span>
                      <small>{loop.words}</small>
                    </span>
                    <b className="ey-n">{cash(t.net)}</b>
                  </button>
                  {isOpen && <Opened t={t} x={x} />}
                </li>
              );
            })}
          </ul>
        </div>
      ))}
      <Legend
        items={[
          ["ep-k-soldmark", "sold"],
          ["ep-k-bought", "bought"],
          ["ep-k-now", "price now"],
          ["ep-k-was", "price at entry"],
          ["ey-expected", "expected move"],
        ]}
      />
    </Card>
  );
}

/* --- what would end them ------------------------------------------------------------------- */

const ENDS_HELP = help("What would end them", [
  [
    "On the calendar",
    "The closes only the clock makes. A target, a stop, a losing first morning or an assignment risk can close a trade sooner.",
  ],
  [
    "Wide quotes",
    "Once wide quotes have held a close for its full wait, the loop closes at the middle price anyway, if the rule still says so.",
  ],
  [
    "On price",
    "Where each trade stands between its stop and its target. The rules read the gross result, before any cost, so these figures are gross. The butterfly has no stop; its bar starts at the most it can lose.",
  ],
]);

export function CalendarCard({ x }: { x: Positions }) {
  return (
    <Card
      title="On the calendar"
      collapseKey="earnings-positions-calendar"
      className="fl-w6 ss-card"
      help={ENDS_HELP}
      warnings={<span className="chip">if no price rule acts first</span>}
    >
      {x.calendar.length === 0 ? (
        <p className="ts-empty">no dated end is known</p>
      ) : (
        <ol className="ey-clock ep-dates">
          {x.calendar.map((e) => (
            <li key={`${e.day}${e.time}${e.kind}`} className={e.day === x.today ? "is-now" : undefined}>
              <i aria-hidden="true" />
              <span className="ey-n">{whenWords(e.day, e.time, x.today)}</span>
              <span>{endWords(e)}</span>
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

export function PriceCard({ x }: { x: Positions }) {
  const all = x.events.flatMap((e) => e.trades);
  return (
    <Card
      title={`On price, any check from ${clock12(x.clock.exits)}`}
      collapseKey="earnings-positions-price"
      className="fl-w6 ss-card"
      help={ENDS_HELP}
      warnings={
        <>
          <span className="chip">rules use gross</span>
          {all.some((t) => t.sessionCap === null) && <span className="chip">butterfly has no stop</span>}
        </>
      }
    >
      <div className="ey-cols ep-price" aria-hidden="true">
        <span>Trade</span>
        <span>Stop to target</span>
        <span>Gross now</span>
      </div>
      <ul className="ey-rows">
        {all.map((t) => {
          const k = trackOf(t);
          return (
            <li key={t.orderId} className="ep-price">
              <span className="ey-two">
                <b className="ey-id">{t.symbol}</b>
                <small>{strategyWords(t.strategy)}</small>
              </span>
              {k === null ? (
                <span className="muted">stop or target n/r</span>
              ) : (
                <span>
                  <span
                    className="ey-track"
                    role="img"
                    aria-label={`between ${k.isStop ? "stop" : "most it can lose"} ${fmtUsd(k.floor)} and target ${fmtUsd(k.target)}`}
                  >
                    {k.at !== null && (
                      <i
                        className={k.at >= k.zero ? "ey-kept" : "ey-lost"}
                        style={{ left: `${Math.min(k.at, k.zero).toFixed(1)}%`, width: `${Math.abs(k.at - k.zero).toFixed(1)}%` }}
                      />
                    )}
                    <i className="ey-zero" style={{ left: `${k.zero.toFixed(1)}%` }} />
                    {k.at !== null && <i className="ey-dot" style={{ left: `${k.at.toFixed(1)}%` }} />}
                  </span>
                  <span className="ey-ends">
                    <span>
                      {whole(k.floor)}
                      {k.isStop ? "" : " most"}
                    </span>
                    <span>{whole(k.target)}</span>
                  </span>
                </span>
              )}
              <b className="ey-n">{cash(t.gross)}</b>
            </li>
          );
        })}
      </ul>
      <Legend
        items={[
          ["ey-kept", "ahead"],
          ["ey-lost", "behind"],
          ["ey-tick", "entry"],
        ]}
      />
    </Card>
  );
}

/* --- the copies ------------------------------------------------------------------------------ */

const COPY_HELP = help("The set-apart copies", [
  [
    "What they are",
    "A copy opens the same legs as a strategy's own trade, with one rule changed, to see whether the change would help. The changes tab judges them.",
  ],
  ["In no total", "They repeat trades already counted, so no figure on this page holds one, the money at risk included."],
  ["Armed", "The breakeven copy closes on a fall back to breakeven only once it has been halfway to its target."],
]);

export function CopiesCard({ x }: { x: Positions }) {
  const n = x.copies.length;
  return (
    <Card
      title="Copies, each against its original"
      collapseKey="earnings-positions-copies"
      className="lv-12 ss-card"
      help={COPY_HELP}
      warnings={<span className="chip">set apart</span>}
    >
      <Lead value={fmtCount(n)} unit={n === 1 ? "copy open" : "copies open"}>
        the same legs as an original, with one rule changed; in no total on this page
      </Lead>
      <div className="ey-cols ep-copy" aria-hidden="true">
        <span>Trade</span>
        <span>Copy</span>
        <span>Now</span>
        <span>Original, net</span>
        <span>Copy, net</span>
      </div>
      <ul className="ey-rows">
        {x.copies.map((c) => {
          const w = copyWords(c);
          const o = c.original;
          return (
            <li key={c.orderId} className="ep-copy">
              <span className="ey-two">
                <b className="ey-id">{c.symbol}</b>
                <small>{strategyWords(c.strategy)}</small>
              </span>
              <span className="ey-two ep-rule">
                <b>{w.name}</b>
                <small>{w.rule}</small>
              </span>
              <span className="ep-state">{w.now}</span>
              <span className="ey-n">
                <em>original </em>
                {o === null ? (
                  NR
                ) : (
                  <>
                    {cash(o.net)}
                    {o.closedAt !== null && <small>closed {stamp(o.closedAt, x.today)}</small>}
                  </>
                )}
              </span>
              <b className="ey-n">
                <em>copy </em>
                {cash(c.net)}
              </b>
            </li>
          );
        })}
      </ul>
      <Foot>
        <More to="/earnings/changes">Changes</More>
        <More to="/earnings/decisions">Decisions</More>
      </Foot>
    </Card>
  );
}

/* --- nothing held ------------------------------------------------------------------------------ */

const IDLE_HELP = help("With nothing open", [
  ["Checked", "The last time the loop ran. With nothing held it has nothing to price."],
  [
    "When something can open",
    "Names are screened and entered once a day, near the close, for reports due before the next session's open. A half day has no entries.",
  ],
]);

export function NothingCard({ x, narrowed }: { x: Positions; narrowed: boolean }) {
  const day = x.idle?.day ?? null;
  return (
    <Card
      title="If everything closed now"
      collapseKey="earnings-positions-now"
      className="lv-12 ss-card"
      help={IDLE_HELP}
      warnings={x.held.loopAt === null ? undefined : <span className="chip">checked {stamp(x.held.loopAt, x.today)}</span>}
    >
      <div className="ey-none">
        <b>{narrowed ? "None open like this" : "Nothing is open"}</b>
        <p>
          {narrowed ? "No open trade matches what is picked above." : "No money is at risk."}
          {day !== null && ` The last ${narrowed ? "to match" : "trades"} closed on ${dayLabel(day, x.today)}.`}
        </p>
      </div>
      <Foot>
        <More to="/earnings/history">Every closed trade</More>
      </Foot>
    </Card>
  );
}

export function LastCard({ x }: { x: Positions }) {
  const idle = x.idle!;
  return (
    <Card title="Last to close" collapseKey="earnings-positions-last" className="fl-w6 ss-card" help={IDLE_HELP}>
      {idle.rows.length === 0 ? (
        <p className="ts-empty">nothing has closed yet</p>
      ) : (
        <>
          <div className="ey-cols ep-price" aria-hidden="true">
            <span>Trade</span>
            <span>Why it closed</span>
            <span>Net</span>
          </div>
          <ul className="ey-rows">
            {idle.rows.map((t) => (
              <li key={t.orderId} className="ep-price">
                <span className="ey-two">
                  <b className="ey-id">{t.symbol}</b>
                  <small>{strategyWords(t.strategy)}</small>
                </span>
                <span>
                  {reasonWords(t.exitReason)}{" "}
                  <small className="ey-n">{t.closedAt === null ? "" : whenWords(idle.day!, etClock(t.closedAt), x.today)}</small>
                </span>
                <b className="ey-n">{cash(t.net)}</b>
              </li>
            ))}
          </ul>
        </>
      )}
      <Foot>
        <More to="/earnings/history">History</More>
      </Foot>
    </Card>
  );
}

export function NextCard({ x, narrowed = false }: { x: Positions; narrowed?: boolean }) {
  const next = x.idle!.nextEntry;
  const ran = x.held.loopAt;
  const shut = x.tradingDay === true && x.halfDay && x.clock.now < x.clock.close;
  const steps: Array<[string, string, boolean]> = [
    ...(ran === null
      ? []
      : [
          [stamp(ran, x.today), narrowed ? "The loop last ran." : "The loop last ran. It had nothing to price.", true] as [
            string,
            string,
            boolean,
          ],
        ]),
    ...(shut ? [[clock12(x.clock.close), "The market closes early. No entries today.", false] as [string, string, boolean]] : []),
    ...(next === null
      ? []
      : ([
          [whenWords(next, x.clock.scan ?? "15:35", x.today), "Names are screened and entered.", false],
          [whenWords(next, x.clock.lastEntry ?? "15:55", x.today), "No entry scan starts after this.", false],
        ] as Array<[string, string, boolean]>)),
  ];
  return (
    <Card
      title="When something can open"
      collapseKey="earnings-positions-next"
      className="fl-w6 ss-card"
      help={IDLE_HELP}
      warnings={x.halfDay ? <span className="chip chip-warn">half day, no entries</span> : undefined}
    >
      {next === null && <p className="ts-empty">the market calendar could not be read</p>}
      <ol className="ey-clock ep-dates">
        {steps.map(([at, words, now]) => (
          <li key={words} className={now ? "is-now" : undefined}>
            <i aria-hidden="true" />
            <span className="ey-n">{at}</span>
            <span>{words}</span>
          </li>
        ))}
      </ol>
      <Foot>
        <More to="/earnings/screening">Screening</More>
      </Foot>
    </Card>
  );
}

/* --- the tab ------------------------------------------------------------------------------------ */

export function EarningsPositions(p: EarningsPositionsProps) {
  const [params, setParams] = useSearchParams();
  const get = (k: string) => {
    const v = params.get(k);
    return v === null || v === "" ? null : v;
  };
  const picked: Picked = { symbol: get("symbol"), strategy: get("strategy") };
  const q = useEarningsPositions(picked);
  const x = q.data;
  const set = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      if (v === null) next.delete(k);
      else next.set(k, v);
    }
    setParams(next, { replace: true });
  };
  const trades = x?.events.flatMap((e) => e.trades) ?? [];
  // The first trade opens by itself. One that has since closed gives way to it; "none" is a reader's own choice.
  const asked = get("trade");
  const opened = asked === "none" ? null : (trades.find((t) => t.orderId === asked)?.orderId ?? trades[0]?.orderId ?? null);
  const narrowed = picked.symbol !== null || picked.strategy !== null;
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">
      <Section concept="stand" tag={null} question="Which trades are these?">
        <Head p={p} x={x} picked={picked} onPick={(c) => set({ ...c, trade: null })} />
      </Section>
      {q.isError && <p className="ts-empty">the read failed: {q.error instanceof Error ? q.error.message : "unknown error"}</p>}
      {q.isLoading && <CardWait shape="page" />}
      {x !== undefined && !q.isError && x.idle !== null && (
        <>
          <Section concept="stand" tag={null} question="What is open now?">
            <NothingCard x={x} narrowed={narrowed} />
          </Section>
          <Section concept="hist" tag={null} question="What closed last, and what comes next?">
            <LastCard x={x} />
            <NextCard x={x} narrowed={narrowed} />
          </Section>
        </>
      )}
      {x !== undefined && !q.isError && x.idle === null && (
        <>
          <Section concept="stand" tag={null} question="What is open, and what is it worth now?">
            <NowCard x={x} />
          </Section>
          <Section concept="stand" tag={null} question="Where is the risk?">
            <NameCard x={x} />
            <ExpiryCard x={x} />
          </Section>
          <Section concept="stand" tag={null} question="Where is each price against its strikes?">
            <ListCard x={x} opened={opened} onOpen={(id) => set({ trade: id ?? "none" })} />
          </Section>
          <Section concept="stand" tag={null} question="What would end them, and when?">
            <CalendarCard x={x} />
            <PriceCard x={x} />
          </Section>
        </>
      )}
      {x !== undefined && !q.isError && x.copies.length > 0 && (
        <Section concept="stand" tag={null} question="What are the set-apart copies doing?">
          <CopiesCard x={x} />
        </Section>
      )}
    </div>
  );
}

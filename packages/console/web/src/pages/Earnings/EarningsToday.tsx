/**
 * Earnings' today tab. Its head card holds every control; under it the net and what costs took of it, the
 * reports and strategies that made it, what is held and what would end each trade, what closed and why,
 * what comes next, and the era by week. A session with nothing closed says so and points at the last one
 * that did.
 *
 * One read (`/api/earnings/today`, server/src/readers/earningsToday.ts), so no two cards can hold
 * different windows. Pooled figures are the strategy arms' alone; a set-apart arm is a row, never a sum.
 */
import { useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import type {
  EarningsArmDay,
  EarningsHeld,
  EarningsHeldTrade,
  EarningsMove,
  EarningsToday as Today,
  EarningsTradeRow,
} from "@console/shared";
import { useEarningsLive, useEarningsToday } from "../../lib/api";
import { fmtCount, plural } from "../../lib/format";
import { etClock, etToday } from "../../lib/etTime";
import {
  armWords,
  clock12,
  clockSteps,
  costShare,
  reasonWords,
  refusalWords,
  spread,
  strategyWords,
  trackOf,
  waitingWords,
} from "../../lib/earningsToday";
import { Section } from "../../components/Section";
import { Card } from "../../components/DataTable";
import { CardWait } from "../../components/CardWait";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { WarnChip } from "../../components/WarnChip";
import { armHref } from "../../components/armpage/ModuleArmPage";
import { RANGES, fmtUsd, fmtUsdPlain } from "../../components/summary/kit";
import { Lead } from "../Live/PortfolioCards";
import {
  Cash,
  Cost,
  Fig,
  Foot,
  IntegrityChip,
  More,
  Pick,
  ZeroBar,
  dayLabel,
  oneDay,
  useUrlRange,
  windowWords,
} from "../Meic/SummarySlide";

const NR = <span className="muted">n/r</span>;
/** "Dec 18". */
const shortDay = (iso: string) =>
  dayLabel(iso)
    .replace(/^\w+, /, "")
    .replace(/, \d{4}$/, "");
const whole = (v: number) => `${v < 0 ? "-" : v > 0 ? "+" : ""}$${Math.round(Math.abs(v)).toLocaleString("en-US")}`;
const signedPct = (v: number) => `${v < 0 ? "-" : v > 0 ? "+" : ""}${Math.abs(v).toFixed(1)}%`;
const at12 = (iso: string) => clock12(etClock(iso));

const help = (title: string, parts: Array<[string, ReactNode]>): CardHelpContent => ({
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

type Row = { label: string; value: ReactNode; total?: boolean };
function Rows({ rows }: { rows: Row[] }) {
  return (
    <dl className="lt-sums mt-sums">
      {rows.map((r) => (
        <div key={r.label} className={r.total ? "is-total" : undefined}>
          <dt>{r.label}</dt>
          <dd>{r.value}</dd>
        </div>
      ))}
    </dl>
  );
}

function Legend({ items }: { items: Array<[string, string]> }) {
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
const ROWS = 8;
function ShowAll({ all, n, onToggle }: { all: boolean; n: number; onToggle: () => void }) {
  return n <= ROWS ? null : (
    <button type="button" className="pf-more" aria-expanded={all} onClick={onToggle}>
      {all ? "Fewer" : `All ${fmtCount(n)}`}
    </button>
  );
}

/* --------------------------------------------------------------------------- The head card */

const HEAD_HELP = help("What this page reads", [
  [
    "One window",
    "Every figure reads the range, session and era chosen here. A trade belongs to the day it closed. The arrows step through the days with a close, and today.",
  ],
  [
    "Set-apart arms",
    "The filtered and exit arms copy trades the strategies already made, so they are in no total here. Each has a row of its own. So do the ended trials.",
  ],
]);

export interface EarningsTodayProps {
  era: string | null;
  pickers?: ReactNode;
  integrity?: ReactNode;
  integrityAttention?: boolean;
}

/** The session in the address (`?day=2026-12-18`); none is today. */
function useUrlDay(): [string | null, (day: string | null) => void] {
  const [params, setParams] = useSearchParams();
  const stated = params.get("day");
  return [
    stated !== null && /^\d{4}-\d{2}-\d{2}$/.test(stated) ? stated : null,
    (day) => {
      const next = new URLSearchParams(params);
      if (day === null) next.delete("day");
      else next.set("day", day);
      setParams(next, { replace: true });
    },
  ];
}

function Head({
  p,
  t,
  day,
  onDay,
  range,
  onRange,
}: {
  p: EarningsTodayProps;
  t: Today | null;
  day: string | null;
  onDay: (day: string | null) => void;
  range: (typeof RANGES)[number];
  onRange: (r: (typeof RANGES)[number]) => void;
}) {
  const [open, setOpen] = useState(false);
  const at = day ?? t?.today ?? etToday();
  const go = (d: string | null) => onDay(d === t?.today ? null : d);
  const isDay = range === "day";
  const days = [...new Set([at, ...(t?.sessions ?? [])])].sort().reverse();
  const picker = (
    <select
      className={isDay ? undefined : "is-pick"}
      aria-label="session"
      value={at}
      onChange={(e) => go(e.target.value)}
      title={isDay ? "The session read" : `The session whose ${range} this reads`}
    >
      {days.map((d) => (
        <option key={d} value={d}>
          {dayLabel(d)}
        </option>
      ))}
    </select>
  );
  return (
    <Card
      title="Earnings"
      collapseKey="earnings-today-head"
      className="is-head lv-12 mt-head"
      help={HEAD_HELP}
      controls={
        <>
          <Pick label="range" options={RANGES} value={range} onPick={onRange} />
          <span className="mt-day">
            {isDay ? (
              <>
                <button type="button" aria-label="previous day" disabled={t?.prev == null} onClick={() => go(t!.prev)}>
                  ‹
                </button>
                {picker}
                <button type="button" aria-label="next day" disabled={t?.next == null} onClick={() => go(t!.next)}>
                  ›
                </button>
              </>
            ) : (
              <>
                <b>{t === null ? "…" : windowWords(t.window.label)}</b>
                {range === "all" ? null : picker}
              </>
            )}
          </span>
        </>
      }
      warnings={
        <>
          {t !== null && t.current && t.halfDay && (
            <WarnChip label="half day, no entries" title="The market closes early">
              <p>Trading stops at 1:00 PM ET. Nothing is entered, and trades expiring today close three hours earlier than usual.</p>
            </WarnChip>
          )}
          <IntegrityChip p={p} open={open} onToggle={() => setOpen((v) => !v)} />
        </>
      }
    >
      {p.pickers === undefined ? null : <div className="mt-pickers">{p.pickers}</div>}
      {open ? <div className="mt-integrity-body">{p.integrity}</div> : null}
    </Card>
  );
}

/* --------------------------------------------------------------------------- Net and costs */

const NET_HELP = help("How the net is reached", [
  [
    "The column",
    "What was taken in or paid at entry, and what closing cost or brought, make the gross. Less fees, settlement fees and slippage, it is the net. The rows add up to the cent.",
  ],
  [
    "Slippage",
    "Paper trades are filled at the middle price, then charged for the part of the spread a real order would give up. It has its own line because it is an estimate.",
  ],
  ["Return on risk", "The net over the most these trades could have lost together."],
]);

/** What costs took of a gain, or what they added to a loss. */
function CostBar({ m }: { m: Today["money"] }) {
  const share = costShare(m);
  const fees = m.fees + (m.settlement ?? 0);
  if (share === null)
    return (
      <div className="mt-line-head">
        <span>{m.gross === 0 ? "Costs, on no gross" : "Costs added to the loss"}</span>
        <b>{fmtUsdPlain(m.costs)}</b>
      </div>
    );
  const kept = Math.max(m.net, 0);
  const words = `costs took ${share.toFixed(0)}% of the gross`;
  return (
    <>
      <div className="mt-line-head">
        <span>Costs took</span>
        <b>{share.toFixed(0)}% of the gross</b>
      </div>
      <div className="mt-stack ey-costs" role="img" aria-label={words}>
        {kept > 0 && <i className="ey-kept" style={{ flexGrow: kept }} />}
        {(m.slippage ?? 0) > 0 && <i className="ey-slip" style={{ flexGrow: m.slippage! }} />}
        {fees > 0 && <i className="ey-fees" style={{ flexGrow: fees }} />}
      </div>
      <Legend items={[...(kept > 0 ? [["ey-kept", "kept"] as [string, string]] : []), ["ey-slip", "slippage"], ["ey-fees", "fees"]]} />
    </>
  );
}

const lastCloseLink = (day: string) => `/earnings/summary?day=${day}`;

/** Said in place of the sum when nothing closed. */
function NothingClosed({ t, full }: { t: Today; full: boolean }) {
  const day = oneDay(t);
  const isToday = day && t.day === t.today;
  return (
    <Card title="Net and costs" collapseKey="earnings-today-net" className={`${full ? "lv-12" : "fl-w6"} pf-cq`} help={NET_HELP}>
      <div className="ey-none">
        <b>{isToday ? "Nothing closed today" : day ? `Nothing closed on ${dayLabel(t.day)}` : "Nothing closed in this window"}</b>
        <p>
          {t.lastClose === null ? "No trade closed before it in this era either." : `The last trades closed on ${dayLabel(t.lastClose)}.`}
        </p>
      </div>
      <Foot>
        {t.lastClose !== null && (
          <Link className="pf-more" to={lastCloseLink(t.lastClose)}>
            Go to {shortDay(t.lastClose)} <span aria-hidden="true">›</span>
          </Link>
        )}
        <More to="/earnings/history">Every closed trade</More>
      </Foot>
    </Card>
  );
}

function NetCard({ t }: { t: Today }) {
  const m = t.money;
  const apart = t.arms.some((a) => a.group !== null);
  return (
    <Card
      title="Net and costs"
      collapseKey="earnings-today-net"
      className="lv-12 pf-cq"
      help={NET_HELP}
      warnings={
        apart ? (
          <WarnChip tone="plain" label="set-apart trades left out" title="Set apart">
            <p>
              The filtered and exit arms and the ended trials repeat trades the strategies made, so they are not in these figures. By
              strategy lists them.
            </p>
          </WarnChip>
        ) : undefined
      }
    >
      <div className="mt-net">
        <div>
          <Lead value={<Cash v={m.net} />} unit="net">
            {fmtCount(m.wins)} of {plural(m.trades, "trade")} won, after every cost
          </Lead>
          <dl className="mt-figs ey-figs">
            {t.open !== null && <Fig label="Still open">{t.open.trades.length === 0 ? "none" : fmtCount(t.open.trades.length)}</Fig>}
            <Fig
              label="Return on risk"
              title={m.atRisk === null ? "a trade has no risk recorded" : `net over ${fmtUsdPlain(m.atRisk)} at risk`}
            >
              {m.atRisk === null || m.atRisk <= 0 ? "n/r" : `${((m.net / m.atRisk) * 100).toFixed(1)}%`}
            </Fig>
            <Fig label="Best">{m.best === null ? "n/r" : whole(m.best)}</Fig>
            <Fig label="Worst">{m.worst === null ? "n/r" : whole(m.worst)}</Fig>
          </dl>
          <CostBar m={m} />
        </div>
        <Rows
          rows={[
            { label: "Entries", value: <Cash v={m.entry} /> },
            { label: "Exits", value: <Cash v={m.exit} /> },
            { label: "Gross", value: <Cash v={m.gross} />, total: true },
            { label: "Fees", value: <Cost v={m.fees} /> },
            { label: "Settlement fees", value: <Cost v={m.settlement} /> },
            { label: "Slippage", value: <Cost v={m.slippage} /> },
            { label: "Net", value: <Cash v={m.net} />, total: true },
          ]}
        />
      </div>
      <Foot>
        <More to="/earnings/history">Every closed trade</More>
        <More to="/earnings/costs">Costs</More>
      </Foot>
    </Card>
  );
}

/* --------------------------------------------------------------------------- Expected move against the real one */

const MOVE_HELP = help("What the options priced in, and what happened", [
  [
    "Expected",
    "The move the options priced in when the trades were entered, up or down. The blue bar is that range; the marker is where the stock was the next morning.",
  ],
  ["Moved", "From the price at entry to the first price saved in the next session. A stock that keeps going after that is not in it."],
  ["n/r", "The expected move or a price was not saved. That report is left out of the count."],
]);

const outside = (m: EarningsMove) => m.expectedPct !== null && m.movedPct !== null && Math.abs(m.movedPct) > m.expectedPct;

function MoveBar({ m, axis }: { m: EarningsMove; axis: number }) {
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

function MovesCard({ t, className }: { t: Today; className: string }) {
  const [all, setAll] = useState(false);
  const known = t.moves.filter((m) => m.expectedPct !== null && m.movedPct !== null);
  const missing = t.moves.length - known.length;
  const axis = Math.max(1, ...t.moves.flatMap((m) => [m.expectedPct ?? 0, Math.abs(m.movedPct ?? 0)])) * 1.15;
  const one = oneDay(t);
  const shown = all ? t.moves : t.moves.slice(0, ROWS);
  return (
    <Card
      title="Expected move against the real one"
      collapseKey="earnings-today-moves"
      className={`pf-cq ${className}`}
      help={MOVE_HELP}
      warnings={missing > 0 ? <span className="chip">{plural(missing, "move")} n/r</span> : undefined}
    >
      {t.moves.length === 0 ? (
        <p className="muted">no report was read in this window</p>
      ) : (
        <>
          <Lead value={`${fmtCount(known.filter(outside).length)} of ${fmtCount(known.length)}`} unit="moved more than expected">
            from the price at entry to the first price {one && t.day === t.today ? "this morning" : "the next morning"}
          </Lead>
          <div className="ey-cols ey-moves-cols" aria-hidden="true">
            <span>Name</span>
            <span />
            <span>Expected</span>
            <span>Moved</span>
            <span>Closed net</span>
          </div>
          <ul className="ey-rows ey-moves">
            {shown.map((m) => (
              <li key={`${m.symbol}|${m.entered}`}>
                <b className="ey-id">
                  {m.symbol}
                  {!one && <small>{shortDay(m.entered)}</small>}
                </b>
                <MoveBar m={m} axis={axis} />
                <span className="ey-n muted">{m.expectedPct === null ? "n/r" : `±${m.expectedPct.toFixed(1)}%`}</span>
                <b className="ey-n">{m.movedPct === null ? NR : signedPct(m.movedPct)}</b>
                <b className="ey-n">
                  {m.net === null ? <span className="muted">{m.open > 0 ? "open" : "another day"}</span> : <Cash v={m.net} />}
                </b>
              </li>
            ))}
          </ul>
          <Legend
            items={[
              ["ey-expected", "expected"],
              ["ey-moved", "moved, inside"],
              ["ey-moved is-out", "moved, outside"],
            ]}
          />
        </>
      )}
      <Foot>
        <ShowAll all={all} n={t.moves.length} onToggle={() => setAll((v) => !v)} />
        <More to="/earnings/screening">Screening</More>
      </Foot>
    </Card>
  );
}

/* --------------------------------------------------------------------------- By strategy */

const ARM_HELP = help("Each strategy over this window", [
  [
    "The rows",
    "How many trades closed, how many are held now, and the net of the closed ones. The bars share one scale, with zero in the middle.",
  ],
  [
    "Set apart",
    "The filtered arm copies only the trades its filter would keep. The exit arms copy a strategy's trades and close them by one different rule. None of them is in any total on this page.",
  ],
]);

function ArmsCard({ arms, className }: { arms: EarningsArmDay[]; className: string }) {
  const own = arms.filter((a) => a.group === null);
  const max = Math.max(...own.map((a) => Math.abs(a.net)), 1);
  return (
    <Card title="By strategy" collapseKey="earnings-today-arms" className={`pf-cq ${className}`} help={ARM_HELP}>
      {arms.length === 0 ? (
        <p className="muted">no trades in this window</p>
      ) : (
        <>
          <div className="ey-cols ey-arms-cols" aria-hidden="true">
            <span>Strategy</span>
            <span>Closed</span>
            <span>Open</span>
            <span />
            <span>Closed net</span>
          </div>
          <ul className="ey-rows ey-arms">
            {arms.map((a) => (
              <li key={a.arm} className={a.group === null ? undefined : "is-apart"}>
                <Link to={armHref("earnings", a.arm)}>{armWords(a.arm)}</Link>
                <span className="ey-n" aria-label={`${a.closed} closed`}>
                  {fmtCount(a.closed)}
                </span>
                <span className="ey-n" aria-label={a.open === null ? "open now is not part of this window" : `${a.open} open`}>
                  {a.open === null ? <span className="muted">–</span> : fmtCount(a.open)}
                </span>
                {a.group === null ? (
                  <ZeroBar v={a.closed === 0 ? null : a.net} max={max} />
                ) : (
                  <span>
                    <span className="chip">{a.group === "advised" ? "ended trial" : "set apart"}</span>
                  </span>
                )}
                <b className="ey-n">{a.closed === 0 ? <span className="muted">none</span> : <Cash v={a.net} />}</b>
              </li>
            ))}
          </ul>
        </>
      )}
      <Foot>
        <More to="/earnings/performance">Performance</More>
      </Foot>
    </Card>
  );
}

/* --------------------------------------------------------------------------- Held now */

const HELD_HELP = help("What is held, and what would end it", [
  [
    "Net at the last price",
    "What closing at the middle price would bring, with what entering brought, less the costs of entering. Closing would cost fees and slippage too, and they are not taken off here.",
  ],
  [
    "Stop to target",
    "The strategy closes the trade at either end of the line. Both ends are before costs, so the marker reads entry and close together and the net beside it is a little lower. The butterfly has no stop: its left end is the most it can lose.",
  ],
  [
    "Session",
    "How many trading sessions it has been held, out of the most a trade may be carried. The butterfly has no such limit and is held until its expiration day.",
  ],
  [
    "A waiting exit",
    "The loop has decided to close the trade and could not yet, most often because its quotes were too wide apart to trade on.",
  ],
]);

function Track({ x }: { x: EarningsHeldTrade }) {
  const k = trackOf(x);
  if (k === null) return <span className="muted">stop or target n/r</span>;
  const said = `between ${k.isStop ? "stop" : "most it can lose"} ${fmtUsd(k.floor)} and target ${fmtUsd(k.target)}`;
  const up = k.at !== null && k.at >= k.zero;
  return (
    <>
      <span className="ey-track" role="img" aria-label={said} title={said}>
        {k.at !== null && (
          <i
            className={up ? "ey-kept" : "ey-lost"}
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
    </>
  );
}

function sessionWords(x: EarningsHeldTrade): [string, string] {
  const since = x.entered === null ? "entry n/r" : x.sessionsHeld === 0 ? "entered today" : `since ${shortDay(x.entered)}`;
  if (x.sessionsHeld === null) return ["n/r", since];
  if (x.sessionCap !== null) return [`${x.sessionsHeld} of ${x.sessionCap}`, since];
  return [String(x.sessionsHeld), x.expiration === null ? since : `until ${shortDay(x.expiration)}`];
}

function expiryWords(date: string, t: Today): string {
  if (date === t.today) return "Expire today";
  const tomorrow = new Date(Date.parse(`${t.today}T00:00:00Z`) + 86_400_000).toISOString().slice(0, 10);
  return date === tomorrow ? "Expire tomorrow" : `Expire ${shortDay(date)}`;
}

/** "3:20 PM Fri"; the day itself once it is a week off. */
function closeByWords(e: NonNullable<EarningsHeld["nextExpiry"]>, today: string): string {
  if (e.date === today) return clock12(e.closeBy);
  return `${clock12(e.closeBy)} ${dayLabel(e.date).slice(0, 3)}`;
}

function HeldCard({ t, open, full }: { t: Today; open: EarningsHeld; full: boolean }) {
  const foot = (
    <Foot>
      <More to="/earnings/positions">Every position</More>
      {open.trades.length > 0 && <More to="/earnings/decisions">Decisions</More>}
    </Foot>
  );
  if (open.trades.length === 0)
    return (
      <Card
        title="Held now"
        collapseKey="earnings-today-held"
        className={`${full ? "lv-12" : "fl-w6"} pf-cq`}
        help={HELD_HELP}
        warnings={open.loopAt === null ? undefined : <span className="chip">checked {stamp(open.loopAt, t.today)}</span>}
      >
        <div className="ey-none">
          <b>Nothing is open</b>
          <p>No money is at risk.</p>
        </div>
        {foot}
      </Card>
    );
  const e = open.nextExpiry;
  return (
    <Card
      title="Held now"
      collapseKey="earnings-today-held"
      className="lv-12 pf-cq"
      help={HELD_HELP}
      warnings={
        <>
          {open.unmarked > 0 && (
            <WarnChip label={`${open.unmarked} not priced`} title="No price">
              <p>
                {plural(open.unmarked, "trade")} of {open.trades.length} has no usable price yet, so the net and the cost of closing are
                n/r.
              </p>
            </WarnChip>
          )}
          {open.oldestMark !== null && <span className="chip">priced {stamp(open.oldestMark, t.today)}</span>}
        </>
      }
    >
      <div className="mt-net">
        <div>
          <Lead value={<Cash v={open.net} />} unit="net at the last price">
            {plural(open.trades.length, "trade")} open, before the cost of closing {open.trades.length === 1 ? "it" : "them"}
          </Lead>
          <dl className="mt-figs ey-figs">
            <Fig label="Names">{fmtCount(open.names)}</Fig>
            <Fig label="Money at risk">{open.atRisk === null ? "n/r" : `$${Math.round(open.atRisk).toLocaleString("en-US")}`}</Fig>
            {e !== null && (
              <>
                <Fig label={expiryWords(e.date, t)}>{fmtCount(e.trades)}</Fig>
                <Fig label="Those close by">{closeByWords(e, t.today)}</Fig>
              </>
            )}
          </dl>
        </div>
        <Rows
          rows={[
            { label: "Entries", value: <Cash v={open.entry} /> },
            { label: "Close now, at the middle price", value: <Cash v={open.closeNow} /> },
            { label: "Entry fees", value: <Cost v={open.entryFees} /> },
            { label: "Entry slippage", value: <Cost v={open.entrySlippage} /> },
            { label: "Net at the last price", value: <Cash v={open.net} />, total: true },
          ]}
        />
      </div>
      <div className="ey-cols ey-held-cols" aria-hidden="true">
        <span>Trade</span>
        <span>Session</span>
        <span>Stop to target</span>
        <span>Entry</span>
        <span>Close now</span>
        <span>Entry costs</span>
        <span>Net now</span>
      </div>
      <ul className="ey-rows ey-held">
        {open.trades.map((x) => {
          const [held, since] = sessionWords(x);
          return (
            <li key={x.orderId}>
              <span className="ey-two">
                <b className="ey-id">{x.symbol}</b>
                <small>{strategyWords(x.strategy)}</small>
              </span>
              <span className="ey-two ey-session">
                <span className="ey-n">{held}</span>
                <small>{since}</small>
              </span>
              <span className="ey-ladder">
                <Track x={x} />
                {x.waiting !== null && <span className="chip chip-warn">{waitingWords(x.waiting)}</span>}
              </span>
              <span className="ey-n ey-wide">
                <Cash v={x.entryCash} />
              </span>
              <span className="ey-n ey-wide">
                <Cash v={x.closeNow} />
              </span>
              <span className="ey-n ey-wide">
                <Cost v={x.entryCost} />
              </span>
              <b className="ey-n">
                <Cash v={x.net} />
              </b>
            </li>
          );
        })}
      </ul>
      <Legend
        items={[
          ["ey-kept", "profit so far"],
          ["ey-lost", "loss so far"],
          ["ey-tick", "entry"],
        ]}
      />
      {foot}
    </Card>
  );
}

/** A stamp as its time today, or its date and time. */
function stamp(iso: string, today: string): string {
  const day = new Date(iso).toLocaleDateString("en-CA", { timeZone: "America/New_York" });
  return day === today ? at12(iso) : `${shortDay(day)}, ${at12(iso)}`;
}

/* --------------------------------------------------------------------------- What closed */

const CLOSED_HELP = help("What closed, and why", [
  [
    "Reading a row",
    "Entry and exit make the gross; less the three costs it is the net. A trade is listed under the day it closed, with the others on its name.",
  ],
  [
    "Why it closed",
    "At target and at stop are the strategy's own rules. Session limit is a winner carried as long as it may be. First-morning loser is a trade closed for losing at the first check after its report.",
  ],
]);

function ClosedCard({ t }: { t: Today }) {
  const { rows, total, reasons } = t.closed;
  const m = t.money;
  const one = oneDay(t);
  const dayOf = (r: EarningsTradeRow) => (r.closedAt ?? "").slice(0, 10);
  const leads = (i: number) => i === 0 || rows[i - 1]!.symbol !== rows[i]!.symbol || dayOf(rows[i - 1]!) !== dayOf(rows[i]!);
  return (
    <Card
      title={one && t.day === t.today ? "Closed today" : one ? `Closed on ${dayLabel(t.day)}` : "Closed in this window"}
      collapseKey="earnings-today-closed"
      className="lv-12 pf-cq"
      help={CLOSED_HELP}
      warnings={
        <>
          {rows.length < total && <span className="chip">newest {rows.length} shown</span>}
          {reasons.slice(0, 3).map((r) => (
            <span className="chip" key={r.reason ?? ""}>
              {fmtCount(r.trades)} {r.reason === null ? "with no reason" : reasonWords(r.reason)}
            </span>
          ))}
        </>
      }
    >
      <div className="ey-cols ey-closed-cols" aria-hidden="true">
        <span>Trade</span>
        <span>Why it closed</span>
        <span className="ey-wide">Entry</span>
        <span className="ey-wide">Exit</span>
        <span className="ey-mid">Gross</span>
        <span className="ey-mid">Fees</span>
        <span className="ey-mid">Settlement</span>
        <span className="ey-mid">Slippage</span>
        <span>Net</span>
      </div>
      <ul className="ey-rows ey-closed">
        {rows.map((r, i) => (
          <li key={r.orderId} className={leads(i) ? "is-lead" : undefined}>
            <span className="ey-two">
              {leads(i) && <b className="ey-id">{r.symbol}</b>}
              <small>{strategyWords(r.strategy)}</small>
            </span>
            <span className="ey-why">
              {reasonWords(r.exitReason)}{" "}
              <small className="ey-n">
                {r.closedAt === null ? "" : one ? at12(r.closedAt) : `${shortDay(dayOf(r))}, ${at12(r.closedAt)}`}
              </small>
            </span>
            <Money v={r.entryCash} cls="ey-wide" />
            <Money v={r.exitCash} cls="ey-wide" />
            <Money v={r.gross} cls="ey-mid" />
            <Money v={r.fees} cls="ey-mid" cost />
            <Money v={r.settlementFees} cls="ey-mid" cost />
            <Money v={r.slippage} cls="ey-mid" cost />
            <b className="ey-n">
              <Cash v={r.net} />
            </b>
          </li>
        ))}
        <li className="is-total">
          <b>All {fmtCount(total)}</b>
          <span />
          <Money v={m.entry} cls="ey-wide" />
          <Money v={m.exit} cls="ey-wide" />
          <Money v={m.gross} cls="ey-mid" />
          <Money v={m.fees} cls="ey-mid" cost />
          <Money v={m.settlement} cls="ey-mid" cost />
          <Money v={m.slippage} cls="ey-mid" cost />
          <b className="ey-n">
            <Cash v={m.net} />
          </b>
        </li>
      </ul>
      <Foot>
        <More to="/earnings/history">Every closed trade</More>
      </Foot>
    </Card>
  );
}

function Money({ v, cls, cost = false }: { v: number | null; cls: string; cost?: boolean }) {
  return <span className={`ey-n ${cls}`}>{cost ? <Cost v={v} /> : <Cash v={v} />}</span>;
}

/* --------------------------------------------------------------------------- What is coming */

const CLOCK_HELP = help("When the paper loop acts", [
  ["Exits", "Trades are priced from the open. Exits start ten minutes later, once quotes have settled."],
  ["Expiring today", "Nothing is held through its expiration: whatever expires today is closed forty minutes before the market is."],
  [
    "Entries",
    "Names are screened again on live prices in the afternoon, and what passes is entered before the close. A half day enters nothing.",
  ],
]);

function ClockCard({ t }: { t: Today }) {
  const steps = t.clock === null ? [] : clockSteps(t.clock);
  const over = t.clock === null || t.clock.now >= t.clock.close;
  return (
    <Card
      title="Today's clock"
      collapseKey="earnings-today-clock"
      className="pf-cq fl-w6"
      help={CLOCK_HELP}
      warnings={
        over && t.nextSession !== null ? (
          <span className="chip">next session {dayLabel(t.nextSession)}</span>
        ) : over ? undefined : (
          <span className="chip">checks every minute</span>
        )
      }
    >
      {t.clock === null ? (
        <div className="ey-none">
          <b>{t.tradingDay === null ? "The market calendar could not be read" : "The market is closed today"}</b>
          <p>{t.tradingDay === null ? "Times are not shown without it." : "Nothing is priced, closed or entered."}</p>
        </div>
      ) : (
        <ol className="ey-clock">
          {steps.map((s) => (
            <li key={s.at} className={`is-${s.state}`} aria-current={s.state === "now" ? "step" : undefined}>
              <i aria-hidden="true" />
              <span className="ey-n">{clock12(s.at)}</span>
              <span>{s.words}</span>
              {s.state === "now" && <span className="chip">running</span>}
            </li>
          ))}
        </ol>
      )}
      <Foot>
        <More to="/earnings/decisions">Decisions</More>
      </Foot>
    </Card>
  );
}

const TONIGHT_HELP = help("Names that could be traded next", [
  [
    "The morning check",
    "Each morning the names due to report are checked on their options and prices. Names too thin to trade are dropped before this list, so the count is of those kept. Passing is not a trade: they are screened again in the afternoon.",
  ],
  [
    "Which reports",
    "Those due after the close of the day of entry, or before the next open. A trade is entered in the last half hour before its report.",
  ],
  ["IV to usual move", "How much the options price in against how much the stock has been moving. Higher means the options are dearer."],
  [
    "After the afternoon scan",
    "The card counts every name the scan looked at, those it entered, and the first reason it turned most of the others away.",
  ],
]);

const TIER: Record<NonNullable<Today["tonight"]>["names"][number]["tier"], [string, string]> = {
  recommended: ["passes", ""],
  near_miss: ["just misses", "chip-warn"],
  fail: ["fails", ""],
  unknown: ["not judged", ""],
};

function whenWords(n: { when: string; date: string }, entryDay: string, today: string): string {
  const same = entryDay === today;
  if (n.when === "before") return `before ${dayLabel(n.date).slice(0, 3)}'s open`;
  const after = same ? "after today's close" : `after ${dayLabel(n.date).slice(0, 3)}'s close`;
  return n.when === "after" ? after : `${after}, time not given`;
}

function TonightCard({ t }: { t: Today }) {
  const n = t.tonight!;
  const [all, setAll] = useState(false);
  const passed = n.names.filter((x) => x.tier === "recommended").length;
  const checkedDay = n.checkedAt === null ? null : new Date(n.checkedAt).toLocaleDateString("en-CA", { timeZone: "America/New_York" });
  const late = t.tradingDay === true && checkedDay !== t.today;
  const max = Math.max(1, ...(n.scan?.reasons.map((r) => r.names) ?? []));
  const later = n.scanning
    ? "being screened again on live prices now"
    : t.halfDay
      ? "a half day opens nothing either way"
      : n.entryDay === t.today && t.clock?.scan != null
        ? `screened again on live prices at ${clock12(t.clock.scan)}, so none is certain`
        : "screened again on live prices that afternoon, so none is certain";
  return (
    <Card
      title={n.entryDay === t.today ? "Reporting before the next open" : `Reporting around ${dayLabel(n.entryDay)}`}
      collapseKey="earnings-today-tonight"
      className="pf-cq fl-w6"
      help={TONIGHT_HELP}
      warnings={
        n.scanning ? (
          <span className="chip">screening now</span>
        ) : n.checking !== null ? (
          <span className="chip">
            checking, {n.checking.done} of {n.checking.total}
          </span>
        ) : n.checkedAt === null ? (
          <span className="chip chip-warn">never checked</span>
        ) : (
          <span className={`chip ${late ? "chip-warn" : ""}`}>checked {stamp(n.checkedAt, t.today)}</span>
        )
      }
    >
      {n.scan !== null ? (
        <>
          <Lead value={`${n.scan.entered.length} of ${n.scan.names}`} unit="screened names entered">
            {n.scan.entered.length === 0 ? "nothing was entered this afternoon" : n.scan.entered.join(", ")}
          </Lead>
          {n.scan.reasons.length > 0 && (
            <ul className="mt-refused ey-reasons">
              {n.scan.reasons.map((r) => (
                <li key={r.reason}>
                  <span>{refusalWords(r.reason)}</span>
                  <span className="pa-track">
                    <span style={{ left: 0, width: `${((r.names / max) * 100).toFixed(1)}%` }} />
                  </span>
                  <b>{fmtCount(r.names)}</b>
                </li>
              ))}
            </ul>
          )}
        </>
      ) : n.names.length === 0 ? (
        <div className="ey-none">
          <b>No name is on the list</b>
          <p>
            {n.checkedAt === null
              ? "The morning check has not run."
              : `The last morning check kept none that ${n.entryDay === t.today ? "report before the next open" : "report around that session"}.`}
          </p>
        </div>
      ) : (
        <>
          <Lead value={`${passed} of ${n.names.length}`} unit="passed the morning check">
            {later}
          </Lead>
          <div className="ey-cols ey-names-cols" aria-hidden="true">
            <span>Name</span>
            <span>Reports</span>
            <span>Expected</span>
            <span>IV to usual move</span>
            <span />
          </div>
          <ul className="ey-rows ey-names">
            {(all ? n.names : n.names.slice(0, ROWS)).map((x) => (
              <li key={x.symbol}>
                <b className="ey-id">{x.symbol}</b>
                <span className="muted">{whenWords(x, n.entryDay, t.today)}</span>
                <span className="ey-n">{x.expectedPct === null ? "n/r" : `±${x.expectedPct.toFixed(1)}%`}</span>
                <span className="ey-n">{x.ivRv === null ? "n/r" : x.ivRv.toFixed(2)}</span>
                <span>
                  <span className={`chip ${TIER[x.tier][1]}`} title={x.reasons.join("; ") || undefined}>
                    {TIER[x.tier][0]}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
      <Foot>
        {n.scan === null && <ShowAll all={all} n={n.names.length} onToggle={() => setAll((v) => !v)} />}
        <More to="/earnings/screening">Screening</More>
      </Foot>
    </Card>
  );
}

/* --------------------------------------------------------------------------- The era */

const ERA_HELP = help("The era so far", [
  [
    "The era",
    "Every trade entered since the era began, whatever day is picked above. The era picker widens it to all history, which ran under other rules.",
  ],
  ["Net by week", "Each bar is what the trades closed in that week came to, after every cost. A week with no close has no bar."],
  [
    "Set apart",
    "The filtered and exit arms and the ended trials repeat trades the strategies made. They are listed here and are in none of the other figures.",
  ],
]);

/** The weeks the chart draws. */
const WEEKS = 26;

function apartRows({ apart, trials }: Today["era"]): Row[] {
  const rest = apart.filter((a) => a.group !== "advised").map((a) => ({ label: armWords(a.arm), value: <Cash v={a.net} /> }));
  return trials.arms === 0 ? rest : [...rest, { label: plural(trials.arms, "ended trial"), value: <Cash v={trials.net} /> }];
}

function Weeks({ weeks }: { weeks: Today["era"]["weeks"] }) {
  const shown = weeks.slice(-WEEKS);
  const max = Math.max(1, ...shown.map((w) => Math.abs(w.net)));
  const axis = whole(max).slice(1);
  return (
    <div className="ey-weeks">
      <div className="ey-plot">
        <span className="ey-axis ey-n" aria-hidden="true">
          <span>+{axis}</span>
          <span>$0</span>
          <span>-{axis}</span>
        </span>
        <ul aria-label="net by week">
          {shown.map((w) => {
            const said = `week of ${shortDay(w.week)}: ${w.trades === 0 ? "nothing closed" : `${fmtUsd(w.net)} on ${plural(w.trades, "trade")}`}`;
            return (
              <li key={w.week} title={said} aria-label={said}>
                <span>{w.net > 0 && <i className="ey-kept" style={{ height: `${((w.net / max) * 100).toFixed(1)}%` }} />}</span>
                <span>{w.net < 0 && <i className="ey-lost" style={{ height: `${((-w.net / max) * 100).toFixed(1)}%` }} />}</span>
              </li>
            );
          })}
        </ul>
      </div>
      <div className="ey-x ey-n" aria-hidden="true">
        {spread(shown.length, 4).map((i) => (
          <span key={i}>{shortDay(shown[i]!.week)}</span>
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

function EraCard({ t }: { t: Today }) {
  const e = t.era;
  const traded = e.weeks.filter((w) => w.trades > 0);
  const apart = apartRows(e);
  return (
    <Card
      title="Net by week"
      collapseKey="earnings-today-era"
      className="lv-12 pf-cq"
      help={ERA_HELP}
      warnings={
        <>
          {e.weeks.length > WEEKS && <span className="chip">last {WEEKS} weeks drawn</span>}
          {e.strategies > 0 && (
            <span className="chip">
              {e.strategies === 1 ? "1 strategy" : `${e.strategies} strategies`}
              {e.retired > 0 && `, ${e.retired} retired`}
            </span>
          )}
          <span className="chip">{e.from === null ? "all history" : `since ${dayLabel(e.from).replace(/^\w+, /, "")}`}</span>
        </>
      }
    >
      {e.trades === 0 ? (
        <p className="muted">nothing has closed in this era yet</p>
      ) : (
        <div className="mt-net">
          <div>
            <Lead value={<Cash v={e.net} />} unit="net">
              {traded.filter((w) => w.net > 0).length} of {plural(traded.length, "week")} made money, after every cost
            </Lead>
            <Rows
              rows={[
                { label: "Trades closed", value: fmtCount(e.trades) },
                { label: "Net a trade", value: <Cash v={e.perTrade} /> },
                { label: "Trades that made money", value: `${((e.wins / e.trades) * 100).toFixed(0)}%` },
                { label: "Sessions with a close", value: fmtCount(e.sessions) },
              ]}
            />
            {apart.length > 0 && (
              <>
                <p className="ey-apart">Set apart, not in the figures here</p>
                <Rows rows={apart} />
              </>
            )}
          </div>
          <Weeks weeks={e.weeks} />
        </div>
      )}
      <Foot>
        <More to="/earnings/performance">Performance</More>
        <More to="/earnings/costs">Costs</More>
      </Foot>
    </Card>
  );
}

/* --------------------------------------------------------------------------- The tab */

/** Minutes without a tick, in a session, before the loop is called idle: it ticks every minute, and an
 *  entry scan may hold it for twenty-five. */
const IDLE_MINUTES = 30;

/** Whether the paper loop is running, in the page's title row. */
export function EarningsLoopPill() {
  const ranAt = useEarningsLive("paper").data?.loop?.ranAt ?? null;
  const clock = useEarningsToday({ range: "day", day: null, era: null }).data;
  if (clock === undefined) return null;
  if (ranAt === null) return <span className="chip chip-warn">no loop data</span>;
  const c = clock.clock;
  const minutes = (Date.now() - Date.parse(ranAt)) / 60_000;
  const last = `last tick ${stamp(ranAt, clock.today)} ET`;
  if (clock.tradingDay === null)
    return (
      <span className="chip chip-warn" title={last}>
        market calendar unread
      </span>
    );
  const inSession = c !== null && c.now >= "09:35" && c.now < c.close;
  if (!inSession)
    return (
      <span className="chip" title={last}>
        {c === null ? "loop off, market closed" : c.now >= c.close ? "loop done for the day" : "loop starts at the open"}
      </span>
    );
  const ago =
    minutes < 1.5
      ? `${Math.max(0, Math.round(minutes * 60))}s ago`
      : minutes < 90
        ? `${Math.round(minutes)}m ago`
        : `${Math.round(minutes / 60)}h ago`;
  return (
    <span className={`chip ${minutes > IDLE_MINUTES ? "chip-warn" : ""}`} title={last}>
      {minutes > IDLE_MINUTES ? `loop idle, last ran ${ago}` : `loop ran ${ago}`}
    </span>
  );
}

/** The cards for one answer. */
export function EarningsTodayCards({ t }: { t: Today }) {
  const closed = t.money.trades > 0;
  const held = (t.open?.trades.length ?? 0) > 0;
  const quiet = !closed && !held;
  const split = t.moves.length > 0 || t.arms.length > 0;
  return (
    <>
      <Section
        concept="stand"
        tag={null}
        question={quiet ? (t.current && oneDay(t) ? "What happened today?" : "What happened?") : "How did it go?"}
      >
        {closed ? <NetCard t={t} /> : <NothingClosed t={t} full={!quiet || t.open === null} />}
        {quiet && t.open !== null && <HeldCard t={t} open={t.open} full={false} />}
      </Section>
      {split && (
        <Section concept="edge" tag={null} question="Which reports and strategies made it?">
          {t.moves.length > 0 && <MovesCard t={t} className={t.arms.length > 0 ? "fl-w6" : "lv-12"} />}
          {t.arms.length > 0 && <ArmsCard arms={t.arms} className={t.moves.length > 0 ? "fl-w6" : "lv-12"} />}
        </Section>
      )}
      {!quiet && t.open !== null && (
        <Section concept="dir" tag={null} question="What is still open, and what would end it?">
          <HeldCard t={t} open={t.open} full />
        </Section>
      )}
      {closed && (
        <Section concept="hist" tag={null} question="What closed, and why?">
          <ClosedCard t={t} />
        </Section>
      )}
      {t.tonight !== null && (
        <Section concept="dir" tag={null} question={t.clock !== null && !t.halfDay ? "What is coming tonight?" : "What is coming?"}>
          <ClockCard t={t} />
          <TonightCard t={t} />
        </Section>
      )}
      <Section concept="hist" tag={null} question={t.era.from === null ? "How has it all gone?" : "How has this era gone?"}>
        <EraCard t={t} />
      </Section>
    </>
  );
}

export function EarningsToday(p: EarningsTodayProps) {
  const [range, setRange] = useUrlRange("day");
  const [day, setDay] = useUrlDay();
  const q = useEarningsToday({ range, day, era: p.era });
  const t = q.isError ? null : (q.data ?? null);
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">
      <Section concept="stand" tag={null} question="Which session is this?">
        <Head p={p} t={t} day={day} onDay={setDay} range={range} onRange={setRange} />
      </Section>
      {q.isError && <p className="ts-empty">the read failed: {q.error instanceof Error ? q.error.message : "unknown error"}</p>}
      {q.isLoading && <CardWait shape="page" />}
      {t !== null && <EarningsTodayCards t={t} />}
    </div>
  );
}

/**
 * Earnings' history tab. Its head card holds every control; under it what the closed trades made, how they
 * ended, which days made it, and every one of them grouped by the report it was entered on. A trade opens
 * to its price while it was open, its legs, and the expected move against the real one.
 *
 * One read (`/api/earnings/closed`, server/src/readers/earningsClosed.ts), so a filter narrows every card.
 * Pooled figures are the strategy arms' alone; a set-apart trade is a row in its report and in no sum.
 */
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import {
  EARNINGS_REPORT_SORTS,
  type EarningsClosed,
  type EarningsClosedReport,
  type EarningsReportSort,
  type EarningsTradeDetail,
  type EarningsTradeRef,
} from "@console/shared";
import { useEarningsClosed, useEarningsTrade } from "../../lib/api";
import { fmtCount, plural } from "../../lib/format";
import { armWords, legWords, pathOf, reasonWords, spread, strategyWords } from "../../lib/earningsToday";
import { Section } from "../../components/Section";
import { Card } from "../../components/DataTable";
import { CardWait } from "../../components/CardWait";
import { WarnChip } from "../../components/WarnChip";
import { DateRangePicker } from "../../components/table/DatePicker";
import { etToday, presetRange, useUrlDateRange } from "../../components/table/DateRange";
import { fmtUsd, fmtUsdPlain } from "../../components/summary/kit";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Fig, Foot, IntegrityChip, More, Pick, ZeroBar, dayLabel } from "../Meic/SummarySlide";
import {
  Legend,
  Money,
  MoveBar,
  NR,
  NetBars,
  Rows,
  apartRows,
  at12,
  help,
  moneyRows,
  outside,
  shortDay,
  signedPct,
  whole,
} from "./EarningsParts";

export const SPANS = ["week", "month", "year", "all"] as const;
type Span = (typeof SPANS)[number];
export const spanRange = (s: Span, today: string): [string | null, string | null] =>
  s === "all" ? [null, null] : s === "year" ? [`${today.slice(0, 4)}-01-01`, today] : presetRange(s, today);

/** Which span the address's dates are; null for a range picked by hand. */
export const spanOf = (from: string | null, to: string | null, today: string): Span | null =>
  SPANS.find((s) => {
    const [f, t] = spanRange(s, today);
    return f === from && t === to;
  }) ?? null;

/** What the head card narrows by, kept in the address so a view can be linked to. */
const FILTERS = ["strategy", "symbol", "reason"] as const;
type Filter = (typeof FILTERS)[number];

function useFilters() {
  const [params, setParams] = useSearchParams();
  const get = (k: string) => {
    const v = params.get(k);
    return v === null || v === "" ? null : v;
  };
  const set = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      if (v === null) next.delete(k);
      else next.set(k, v);
    }
    setParams(next, { replace: true });
  };
  return { strategy: get("strategy"), symbol: get("symbol"), reason: get("reason"), trade: get("trade"), set };
}

/* --------------------------------------------------------------------------- The head card */

const HEAD_HELP = help("Which trades these are", [
  [
    "By the day it closed",
    "A trade belongs to the day it closed, so the range and the days below read closing days. An open trade is on Positions.",
  ],
  ["Every card", "The range, strategy, name, reason and era chosen here narrow every card on the page."],
  [
    "Set-apart arms",
    "The filtered and exit arms and the ended trials repeat trades the strategies made. They are listed in their report and are in no total.",
  ],
]);

export interface EarningsHistoryProps {
  era: string | null;
  pickers?: ReactNode;
  integrity?: ReactNode;
  integrityAttention?: boolean;
}

const FILTER_WORDS: Record<Filter, { all: string; of: (v: string) => string }> = {
  strategy: { all: "all strategies", of: strategyWords },
  symbol: { all: "all names", of: (v) => v },
  reason: { all: "every reason", of: (v) => (v === "none" ? "no reason saved" : reasonWords(v)) },
};

function Head({
  p,
  t,
  picked,
  onFilter,
}: {
  p: EarningsHistoryProps;
  t: EarningsClosed | null;
  picked: Record<Filter, string | null>;
  onFilter: (changes: Partial<Record<Filter, string | null>>) => void;
}) {
  const [open, setOpen] = useState(false);
  const { from, to, setRange } = useUrlDateRange();
  const today = t?.today ?? etToday();
  const choices: Record<Filter, string[]> = {
    strategy: t?.options.strategies ?? [],
    symbol: t?.options.symbols ?? [],
    reason: (t?.options.reasons ?? []).map((r) => (r === "" ? "none" : r)),
  };
  return (
    <Card
      title="Earnings"
      collapseKey="earnings-history-head"
      className="is-head lv-12 mt-head"
      help={HEAD_HELP}
      controls={
        <>
          <Pick label="range" options={SPANS} value={spanOf(from, to, today)} onPick={(s) => setRange(...spanRange(s, today))} />
          <DateRangePicker from={from} to={to} today={today} onChange={setRange} />
        </>
      }
      warnings={
        <>
          <span className="chip">by the day a trade closed</span>
          <IntegrityChip p={p} open={open} onToggle={() => setOpen((v) => !v)} />
        </>
      }
    >
      <div className="mt-pickers">
        {FILTERS.map((k) => {
          const value = picked[k];
          // A choice from the address stays listed when the range holds none of it.
          const list = value === null || choices[k].includes(value) ? choices[k] : [value, ...choices[k]];
          return (
            <select
              key={k}
              className={`chip review-session-select ${value === null ? "" : "scope-select-off-default"}`}
              aria-label={k === "symbol" ? "name" : k}
              value={value ?? ""}
              onChange={(e) => onFilter({ [k]: e.target.value === "" ? null : e.target.value })}
            >
              <option value="">{FILTER_WORDS[k].all}</option>
              {list.map((v) => (
                <option key={v} value={v}>
                  {FILTER_WORDS[k].of(v)}
                </option>
              ))}
            </select>
          );
        })}
        {p.pickers}
        {FILTERS.some((k) => picked[k] !== null) && (
          <button type="button" className="link-button" onClick={() => onFilter({ strategy: null, symbol: null, reason: null })}>
            Clear filters
          </button>
        )}
      </div>
      {open ? <div className="mt-integrity-body">{p.integrity}</div> : null}
    </Card>
  );
}

/* --------------------------------------------------------------------------- What they made */

const MADE_HELP = help("How the net is reached", [
  [
    "The column",
    "What was taken in or paid at entry, and what closing cost or brought, make the gross. Less fees, settlement fees and slippage, it is the net. The rows add up to the cent.",
  ],
  [
    "Flagged and retired",
    "A flagged trade records a fault in the loop rather than a decision. It is counted here and left out on Performance. A retired strategy opens nothing new, and its closed trades still count.",
  ],
]);

export function MadeCard({ t }: { t: EarningsClosed }) {
  const m = t.money;
  const apart = apartRows({ apart: t.apart, trials: t.trials });
  return (
    <Card
      title="What they made"
      collapseKey="earnings-history-made"
      className="fl-w6 pf-cq"
      help={MADE_HELP}
      warnings={
        <>
          {t.flagged === null && (
            <WarnChip label="flags not read" title="Flagged trades">
              <p>The rules that mark a trade as a fault could not be read, so none is marked here.</p>
            </WarnChip>
          )}
          {t.flagged !== null && t.flagged.trades > 0 && (
            <WarnChip label={`${fmtCount(t.flagged.trades)} flagged`} title="Flagged trades">
              <p>
                {plural(t.flagged.trades, "trade")} {t.flagged.trades === 1 ? "records" : "record"} a fault, not a decision. Counted here,{" "}
                {fmtUsd(t.flagged.net)} in all. Performance leaves {t.flagged.trades === 1 ? "it" : "them"} out.
              </p>
            </WarnChip>
          )}
          {t.retired.length > 0 && (
            <WarnChip tone="plain" label={`${t.retired.length} retired`} title="Retired strategies">
              <p>{t.retired.map(strategyWords).join(", ")}: retired, so nothing new is opened. The closed trades are counted here.</p>
            </WarnChip>
          )}
        </>
      }
    >
      {m.trades === 0 ? (
        <Lead value="None" unit="of the strategies' own">
          only set-apart trades closed here
        </Lead>
      ) : (
        <>
          <Lead value={<Cash v={m.net} />} unit="net">
            {fmtCount(m.wins)} of {plural(m.trades, "trade")} made money, after every cost
          </Lead>
          <Rows rows={moneyRows(m)} />
        </>
      )}
      {apart.length > 0 && (
        <>
          <p className="ey-apart">Set apart, not in the figures here</p>
          <Rows rows={apart} />
        </>
      )}
      <Foot>
        <More to="/earnings/costs">Costs</More>
        <More to="/earnings/performance">Performance</More>
      </Foot>
    </Card>
  );
}

/* --------------------------------------------------------------------------- How they ended */

const ENDED_HELP = help("Why each trade closed", [
  [
    "The reasons",
    "At target and at stop are the strategy's own rules. Time limit and session limit close a trade that has been held long enough. Closed on expiry day is a trade not carried through its expiration.",
  ],
  ["Narrowing the page", "Press a reason to read only its trades, on every card. Press it again, or clear the filters, to see them all."],
]);

/** One color per place in the list, so a slice and its row match. */
const SLICES = ["is-worthless", "is-stopped", "is-settled", "eh-s4", "eh-s5", "eh-s6"];

export function EndedCard({
  t,
  picked,
  onReason,
  onShow,
}: {
  t: EarningsClosed;
  picked: string | null;
  onReason: (reason: string | null) => void;
  onShow: (orderId: string) => void;
}) {
  const other = t.otherEndings;
  const max = Math.max(1, ...[...t.endings, ...(other === null ? [] : [other])].map((e) => Math.abs(e.net)));
  const word = (r: string | null) => {
    const w = r === null ? "no reason saved" : reasonWords(r);
    return w.charAt(0).toUpperCase() + w.slice(1);
  };
  const said = [
    ...t.endings.map((e) => `${e.trades} ${word(e.reason).toLowerCase()}`),
    ...(other === null ? [] : [`${other.trades} other`]),
  ];
  const ref = (label: string, r: EarningsTradeRef | null) =>
    r === null ? null : (
      <div>
        <dt>
          <button type="button" className="link-button" onClick={() => onShow(r.orderId)}>
            {label}, {r.symbol} {strategyWords(r.strategy).toLowerCase()}, {shortDay(r.closedOn)} ›
          </button>
        </dt>
        <dd>
          <Cash v={r.net} />
        </dd>
      </div>
    );
  return (
    <Card title="How they ended" collapseKey="earnings-history-ended" className="fl-w6 pf-cq" help={ENDED_HELP}>
      <div className="mt-stack" role="img" aria-label={said.join(", ")}>
        {t.endings.map((e, i) => (
          <i key={e.reason ?? ""} className={SLICES[i]} style={{ flexGrow: e.trades }} />
        ))}
        {other !== null && <i className="eh-s6" style={{ flexGrow: other.trades }} />}
      </div>
      <table className="ct-ends">
        <thead>
          <tr>
            <th scope="col">Why</th>
            <th scope="col">Trades</th>
            <th aria-hidden="true" />
            <th scope="col">Net</th>
          </tr>
        </thead>
        <tbody>
          {t.endings.map((e, i) => {
            const key = e.reason ?? "none";
            return (
              <tr key={key} className={picked === key ? "is-picked" : undefined}>
                <th scope="row">
                  <button type="button" aria-pressed={picked === key} onClick={() => onReason(picked === key ? null : key)}>
                    <i className={`ct-dot ${SLICES[i]!}`} />
                    {word(e.reason)}
                  </button>
                </th>
                <td>{fmtCount(e.trades)}</td>
                <td>
                  <ZeroBar v={e.net} max={max} />
                </td>
                <td>
                  <Cash v={e.net} />
                </td>
              </tr>
            );
          })}
          {other !== null && (
            <tr>
              <th scope="row">
                <span className="eh-other">
                  <i className="ct-dot eh-s6" />
                  {other.reasons} other reasons
                </span>
              </th>
              <td>{fmtCount(other.trades)}</td>
              <td>
                <ZeroBar v={other.net} max={max} />
              </td>
              <td>
                <Cash v={other.net} />
              </td>
            </tr>
          )}
        </tbody>
      </table>
      <dl className="lt-sums ct-refs">
        {t.money.trades > 1 && ref("Best trade", t.best)}
        {t.money.trades > 1 && ref("Worst trade", t.worst)}
        <div>
          <dt>Average per trade</dt>
          <dd>
            <Cash v={t.perTrade} />
          </dd>
        </div>
      </dl>
      <Foot>
        <More to="/earnings/decisions">Decisions</More>
      </Foot>
    </Card>
  );
}

/* --------------------------------------------------------------------------- By day */

const DAYS_HELP = help("Which days made it", [
  ["Each bar", "The net of the strategies' trades that closed that day, after every cost. A day with no close has no bar."],
]);

function DaysCard({ t }: { t: EarningsClosed }) {
  return (
    <Card title="Net by the day they closed" collapseKey="earnings-history-days" className="lv-12 pf-cq" help={DAYS_HELP}>
      <dl className="mt-figs ey-figs eh-days">
        <Fig label="Days with a close">{fmtCount(t.days.length)}</Fig>
        <Fig label="Days that made money">{fmtCount(t.days.filter((d) => d.net > 0).length)}</Fig>
        <Fig label="Best day">
          <Cash v={t.bestDay} />
        </Fig>
        <Fig label="Worst day">
          <Cash v={t.worstDay} />
        </Fig>
      </dl>
      <NetBars what="net by the day they closed" bars={t.days.map((d) => ({ ...d, said: dayLabel(d.day) }))} />
    </Card>
  );
}

/* --------------------------------------------------------------------------- One trade opened */

/** The price path in percent of its box, so it stretches with the card; its words sit beside it. */
export function PathChart({ d }: { d: EarningsTradeDetail }) {
  const p = pathOf(d);
  if (p === null)
    return (
      <div className="ey-none">
        <b>No price path recorded</b>
        <p>No price was saved while it was open.</p>
      </div>
    );
  const days = spread(p.sessions.length, 3).map((i) => p.sessions[i]!);
  const lines = p.lines.filter((l) => l.key === "zero" || Math.abs(l.y - p.zero) >= 8);
  return (
    <>
      <div className="eh-path">
        <svg
          viewBox="0 0 100 100"
          preserveAspectRatio="none"
          role="img"
          aria-label={`before costs, between ${fmtUsd(d.low!)} and ${fmtUsd(d.high!)}`}
        >
          {p.sessions.slice(1).map((s) => (
            <line key={s.day} className="eh-cut" x1={s.x} x2={s.x} y1="0" y2="100" />
          ))}
          {p.lines.map((l) => (
            <line key={l.key} className={`eh-line is-${l.key}`} x1="0" x2="100" y1={l.y} y2={l.y} />
          ))}
          {p.runs.map((r) => (
            <polyline key={r} points={r} />
          ))}
        </svg>
        <i className={`eh-end ${p.last.gross >= 0 ? "ey-kept" : "ey-lost"}`} style={{ left: "100%", top: `${p.last.y}%` }} />
        <span className="eh-ys ey-n" aria-hidden="true">
          {lines.map((l) => (
            <span key={l.key} style={{ top: `${l.y}%` }}>
              {l.key === "zero" ? "$0" : whole(l.value)}
            </span>
          ))}
        </span>
      </div>
      <div className="ey-x ey-n eh-x" aria-hidden="true">
        {days.map((s) => (
          <span key={s.day}>{shortDay(s.day)}</span>
        ))}
      </div>
      <Legend
        items={[
          ["eh-key is-path", d.atMid ? "before costs, at the middle price" : "before costs, at the price to close"],
          ...(d.target === null ? [] : [["eh-key is-target", "target"] as [string, string]]),
          ...(d.stop === null ? [] : [["eh-key is-stop", "stop"] as [string, string]]),
        ]}
      />
    </>
  );
}

const price = (v: number | null) => (v === null ? NR : v.toFixed(2));

export function LegsTable({ d }: { d: EarningsTradeDetail }) {
  const mixed = new Set(d.legs.map((l) => l.expiration)).size > 1;
  return (
    <>
      <div className="eh-legs is-head" aria-hidden="true">
        <span>Leg</span>
        <span>At entry</span>
        <span>At close</span>
      </div>
      <ul className="ey-rows">
        {d.legs.map((l) => (
          <li key={`${l.kind}${l.strike}${l.expiration}`} className="eh-legs">
            <span>
              {legWords(l)}
              {mixed && <small> {shortDay(l.expiration)}</small>}
            </span>
            <b className="ey-n">{price(l.entryMid)}</b>
            <b className="ey-n">{price(l.exitMid)}</b>
          </li>
        ))}
        <li className="eh-legs is-total">
          <span>Price filled, a share</span>
          <b className="ey-n">{price(d.entryPrice)}</b>
          <b className="ey-n">{price(d.exitPrice)}</b>
        </li>
      </ul>
    </>
  );
}

function MoveBlock({ symbol, d }: { symbol: string; d: EarningsTradeDetail }) {
  const m = d.move;
  const moved = m?.movedPct ?? null;
  const expected = m?.expectedPct ?? null;
  const axis = Math.max(1, expected ?? 0, Math.abs(moved ?? 0)) * 1.3;
  const got = { symbol, expectedPct: expected, movedPct: moved };
  return (
    <>
      <p className="eh-move">
        <b className="ey-n">{moved === null ? NR : signedPct(moved)}</b> moved,{" "}
        {expected === null ? "expected n/r" : `±${expected.toFixed(1)}% expected`}
      </p>
      <MoveBar m={got} axis={axis} />
      <Legend
        items={[
          ...(expected === null ? [] : [["ey-expected", "expected"] as [string, string]]),
          ...(moved === null
            ? []
            : [
                [
                  `ey-moved ${outside(got) ? "is-out" : ""}`,
                  expected === null ? "moved" : outside(got) ? "moved, outside" : "moved, inside",
                ] as [string, string],
              ]),
        ]}
      />
    </>
  );
}

const vol = (v: number | null) => (v === null ? NR : `${v.toFixed(0)}%`);

function TradeDetail({ r, row }: { r: EarningsClosedReport; row: EarningsClosedReport["rows"][number] }) {
  const q = useEarningsTrade(row.orderId);
  const d = q.data;
  return (
    <div className="eh-detail">
      <div className="eh-money">
        <Rows
          rows={moneyRows({
            entry: row.entryCash,
            exit: row.exitCash,
            gross: row.gross,
            fees: row.fees,
            settlement: row.settlementFees,
            slippage: row.slippage,
            net: row.net,
          })}
        />
      </div>
      {q.isError ? (
        <p className="muted">this trade could not be read</p>
      ) : d === undefined ? (
        <CardWait shape="table" />
      ) : (
        <div className="eh-three">
          <section>
            <h4>Price while it was open</h4>
            <PathChart d={d} />
            <Rows
              rows={[
                { label: "Highest seen", value: <Cash v={d.high} /> },
                { label: "Lowest seen", value: <Cash v={d.low} /> },
                { label: "Sessions held", value: d.sessionsHeld ?? NR },
              ]}
            />
          </section>
          <section>
            <h4>Legs, at the middle of the quote</h4>
            <LegsTable d={d} />
            <Rows
              rows={[
                { label: "Most it could lose", value: d.maxLoss === null ? NR : fmtUsdPlain(d.maxLoss) },
                { label: "Expires", value: d.expiration === null ? NR : dayLabel(d.expiration) },
                { label: "Contracts", value: d.contracts ?? NR },
              ]}
            />
            {!d.atMid && (
              <WarnChip tone="plain" label="closed at the quote" title="How this trade was priced">
                <p>
                  Trades entered before Oct 26 were marked and closed at the bid or the ask, not the middle. So the legs&apos; middles above
                  do not add up to the price it closed at.
                </p>
              </WarnChip>
            )}
          </section>
          <section>
            <h4>Expected move against the real one</h4>
            <MoveBlock symbol={r.symbol} d={d} />
            <Rows
              rows={[
                { label: "Price at entry", value: price(d.move?.before ?? null) },
                { label: "First price next session", value: price(d.move?.after ?? null) },
                { label: "Implied volatility at entry", value: vol(d.ivEntry) },
                { label: "At close", value: vol(d.ivExit) },
              ]}
            />
            <More to="/earnings/screening">Screening</More>
          </section>
        </div>
      )}
    </div>
  );
}

/* --------------------------------------------------------------------------- Every trade, by report */

const LIST_HELP = help("Every closed trade, by report", [
  [
    "A report",
    "One name and the session its trades were entered, the last one before it reported. Its net is the strategies' trades below it that closed in the range.",
  ],
  [
    "Expected and moved",
    "The blue bar is the move the options priced in, up or down. The marker is where the stock was at the first price of the next session, amber when it went further.",
  ],
  [
    "Opening a trade",
    "Press a strategy to see its price while it was open, its legs, and the volatility at each end. The stop and target are where today's settings would put them; they may have been elsewhere for an old trade.",
  ],
]);

const SORT_WORDS: Record<EarningsReportSort, string> = {
  newest: "newest report first",
  oldest: "oldest report first",
  best: "best net first",
  worst: "worst net first",
};
const WHEN = { after: "reported after the close", before: "reported before the next open", unknown: "report time n/r" };

function ReportHead({ r, axis }: { r: EarningsClosedReport; axis: number }) {
  return (
    <li className="eh-report">
      <span className="eh-who">
        <b className="ey-id">{r.symbol}</b>
        <small>
          {r.entered === null ? "entry n/r" : `entered ${dayLabel(r.entered)}`}, {WHEN[r.when]}
        </small>
      </span>
      <span className="eh-moved">
        <MoveBar m={r} axis={axis} />
        <small className="ey-n">
          {r.expectedPct === null ? "n/r" : `±${r.expectedPct.toFixed(1)}%`} expected, moved{" "}
          {r.movedPct === null ? "n/r" : signedPct(r.movedPct)}
        </small>
      </span>
      <span className="eh-open">{r.open > 0 && <More to="/earnings/positions">{fmtCount(r.open)} still open</More>}</span>
      <span className="eh-net">
        <small>{r.trades === 0 ? "set apart only" : plural(r.trades, "trade")}</small>
        <b className="ey-n">{r.net === null ? <span className="muted">–</span> : <Cash v={r.net} />}</b>
      </span>
    </li>
  );
}

function TradeRow({
  r,
  row,
  open,
  onToggle,
}: {
  r: EarningsClosedReport;
  row: EarningsClosedReport["rows"][number];
  open: boolean;
  onToggle: () => void;
}) {
  const day = row.closedAt === null ? null : row.closedAt.slice(0, 10);
  const id = `trade-${row.orderId}`;
  return (
    <>
      <li id={id} className={`eh-row ${row.apart ? "is-apart" : ""} ${open ? "is-open" : ""}`}>
        <span className="eh-name">
          <button type="button" aria-expanded={open} aria-controls={open ? `${id}-detail` : undefined} onClick={onToggle}>
            <i aria-hidden="true">{open ? "▾" : "▸"}</i>
            {row.apart ? armWords(row.arm!) : strategyWords(row.strategy)}
          </button>
          {row.apart && <span className="chip">{row.arm!.startsWith("advised") ? "ended trial" : "set apart"}</span>}
          {row.flag !== null && (
            <span
              className="chip chip-warn"
              title={`A fault in the loop, not a decision. ${row.apart ? "Set apart, so it is in no total." : "Counted here; Performance leaves it out."}`}
            >
              flagged
            </span>
          )}
        </span>
        <span className="ey-why">
          {reasonWords(row.exitReason)} <small className="ey-n">{day === null ? "" : `${shortDay(day)}, ${at12(row.closedAt!)}`}</small>
        </span>
        <Money v={row.entryCash} cls="ey-wide" />
        <Money v={row.exitCash} cls="ey-wide" />
        <Money v={row.gross} cls="ey-mid" />
        <Money v={row.fees} cls="ey-mid" cost />
        <Money v={row.settlementFees} cls="ey-mid" cost />
        <Money v={row.slippage} cls="ey-mid" cost />
        <b className="ey-n">
          <Cash v={row.net} />
        </b>
      </li>
      {open && (
        <li id={`${id}-detail`} className="eh-opened">
          <TradeDetail r={r} row={row} />
        </li>
      )}
    </>
  );
}

export function ReportsCard({
  t,
  sort,
  onSort,
  opened,
  onOpen,
  onPage,
  narrowed,
  onClear,
}: {
  t: EarningsClosed;
  sort: EarningsReportSort;
  onSort: (s: EarningsReportSort) => void;
  opened: string | null;
  onOpen: (orderId: string | null) => void;
  onPage: (offset: number) => void;
  narrowed: boolean;
  onClear: () => void;
}) {
  const { rows, total, offset, limit } = t.reports;
  const axis = Math.max(1, ...rows.flatMap((r) => [r.expectedPct ?? 0, Math.abs(r.movedPct ?? 0)])) * 1.15;
  if (total === 0)
    return (
      <Card title="Every closed trade, by report" collapseKey="earnings-history-list" className="lv-12 pf-cq" help={LIST_HELP}>
        <div className="ey-none">
          <b>{narrowed ? "Nothing closed matches these filters" : "Nothing has closed in this era yet"}</b>
          <p>{narrowed ? "Widen the range, or clear a filter." : "The era picker widens it to all history."}</p>
        </div>
        {narrowed && (
          <Foot>
            <button type="button" className="pf-more" onClick={onClear}>
              Clear filters <span aria-hidden="true">›</span>
            </button>
          </Foot>
        )}
      </Card>
    );
  return (
    <Card title="Every closed trade, by report" collapseKey="earnings-history-list" className="lv-12 pf-cq" help={LIST_HELP}>
      <div className="mt-pickers eh-sort">
        <select
          className={`chip review-session-select ${sort === "newest" ? "" : "scope-select-off-default"}`}
          aria-label="order"
          value={sort}
          onChange={(e) => onSort(e.target.value as EarningsReportSort)}
        >
          {EARNINGS_REPORT_SORTS.map((s) => (
            <option key={s} value={s}>
              {SORT_WORDS[s]}
            </option>
          ))}
        </select>
      </div>
      <div className="ey-cols eh-cols" aria-hidden="true">
        <span>Strategy</span>
        <span>Why it closed</span>
        <span className="ey-wide">Entry</span>
        <span className="ey-wide">Exit</span>
        <span className="ey-mid">Gross</span>
        <span className="ey-mid">Fees</span>
        <span className="ey-mid">Settlement</span>
        <span className="ey-mid">Slippage</span>
        <span>Net</span>
      </div>
      <ul className="ey-rows eh-list">
        {rows.flatMap((r) => [
          <ReportHead key={`${r.symbol}|${r.entered}`} r={r} axis={axis} />,
          ...r.rows.map((row) => (
            <TradeRow
              key={row.orderId}
              r={r}
              row={row}
              open={opened === row.orderId}
              onToggle={() => onOpen(opened === row.orderId ? null : row.orderId)}
            />
          )),
        ])}
      </ul>
      <div className="pf-mores pf-push eh-pager">
        <span className="muted">
          {fmtCount(offset + 1)}–{fmtCount(offset + rows.length)} of {plural(total, "report")}
        </span>
        {total > limit && (
          <span>
            <button type="button" className="pf-more" disabled={offset === 0} onClick={() => onPage(Math.max(0, offset - limit))}>
              <span aria-hidden="true">‹</span> Previous
            </button>
            <button type="button" className="pf-more" disabled={offset + limit >= total} onClick={() => onPage(offset + limit)}>
              Next <span aria-hidden="true">›</span>
            </button>
          </span>
        )}
      </div>
    </Card>
  );
}

/* --------------------------------------------------------------------------- The tab */

export function EarningsHistory(p: EarningsHistoryProps) {
  const f = useFilters();
  const { from, to } = useUrlDateRange();
  // A link may name the order to open in ("?sort=worst").
  const asked = useSearchParams()[0].get("sort");
  const [sort, setSort] = useState<EarningsReportSort>(EARNINGS_REPORT_SORTS.find((s) => s === asked) ?? "newest");
  const [offset, setOffset] = useState(0);
  // The trade a link asked for is scrolled to once its page is in.
  const wanted = useRef<string | null>(f.trade);
  const scope = [p.era, from, to, f.strategy, f.symbol, f.reason, sort].join("|");
  const [was, setWas] = useState(scope);
  if (was !== scope) {
    setWas(scope);
    setOffset(0);
  }
  const q = useEarningsClosed({
    era: p.era,
    from,
    to,
    strategy: f.strategy,
    symbol: f.symbol,
    reason: f.reason,
    sort,
    offset: was === scope ? offset : 0,
    at: f.trade,
  });
  const t = q.isError ? null : (q.data ?? null);
  const shown = t?.reports.rows.some((r) => r.rows.some((x) => x.orderId === f.trade)) === true;
  useEffect(() => {
    if (!shown || wanted.current === null || wanted.current !== f.trade) return;
    wanted.current = null;
    document.getElementById(`trade-${f.trade}`)?.scrollIntoView({ block: "center" });
  }, [shown, f.trade]);
  // A new range or era closes the opened trade too, or the list would stay on its page.
  const read = useRef(scope);
  useEffect(() => {
    if (read.current === scope) return;
    read.current = scope;
    if (f.trade !== null) f.set({ trade: null });
  });
  // A filter closes the opened trade: it may not be among what is left.
  const filter = (changes: Partial<Record<Filter, string | null>>) => f.set({ ...changes, trade: null });
  const narrowed = from !== null || to !== null || FILTERS.some((k) => f[k] !== null);
  const open = (orderId: string | null) => {
    // Closing a trade leaves the reader on the page it was on.
    if (t !== null) setOffset(t.reports.offset);
    f.set({ trade: orderId });
  };
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">
      <Section concept="stand" tag={null} question="Which trades are these?">
        <Head p={p} t={t} picked={{ strategy: f.strategy, symbol: f.symbol, reason: f.reason }} onFilter={filter} />
      </Section>
      {q.isError && <p className="ts-empty">the read failed: {q.error instanceof Error ? q.error.message : "unknown error"}</p>}
      {q.isLoading && <CardWait shape="page" />}
      {t !== null && (t.money.trades > 0 || t.apart.length > 0) && (
        <Section concept="stand" tag={null} question="What did they add up to?">
          <MadeCard t={t} />
          {t.money.trades > 0 && (
            <EndedCard
              t={t}
              picked={f.reason}
              onReason={(reason) => filter({ reason })}
              onShow={(id) => {
                wanted.current = id;
                f.set({ trade: id });
              }}
            />
          )}
        </Section>
      )}
      {t !== null && t.days.length > 1 && (
        <Section concept="hist" tag={null} question="Which days made it?">
          <DaysCard t={t} />
        </Section>
      )}
      {t !== null && (
        <Section concept="hist" tag={null} question="What happened on each report?">
          <ReportsCard
            t={t}
            sort={sort}
            onSort={(s) => {
              f.set({ trade: null });
              setSort(s);
            }}
            opened={f.trade}
            onOpen={open}
            onPage={(n) => {
              f.set({ trade: null });
              setOffset(n);
            }}
            narrowed={narrowed}
            onClear={() => f.set({ strategy: null, symbol: null, reason: null, trade: null, from: null, to: null })}
          />
        </Section>
      )}
    </div>
  );
}

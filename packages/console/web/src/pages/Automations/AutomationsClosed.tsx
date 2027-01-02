/**
 * Automations › history: every closed trade. What they made after every cost, how they ended, which days made it, and
 * each trade under the day it closed, opened in place for its two graphs, its legs and the cycles of a rolled long.
 *
 * The sums are the server's over the ledger's own rows (`/api/automations/closed`) and an opened trade is the module's
 * (`cli trade`, `/api/automations/trade`); this page words and places them. `?from=` and `?to=`, `?auto=`, `?symbol=`
 * and `?how=` narrow every card at once, and `?trade=` is the trade opened.
 */
import { useEffect, useRef, useState, type ReactNode } from "react";
import type {
  AutomationClosedRow,
  AutomationCycle,
  AutomationsClosed,
  AutomationsPayload,
  AutomationTally,
  AutomationTrade,
  AutomationTradeRef,
  ModelledKind,
} from "@console/shared";
import { MODELLED_KINDS } from "@console/shared";
import { CardHelpButton } from "../../components/CardHelp";
import { CardWait } from "../../components/CardWait";
import { Card } from "../../components/DataTable";
import { ExperimentalChip } from "../../components/ExperimentalChip";
import { MeasurementBreaks } from "../../components/MeasurementBreaks";
import { MODELLED_WORDS } from "../../components/ModelledMark";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { DateRangePicker } from "../../components/table/DatePicker";
import { etToday, presetRange, useUrlDateRange } from "../../components/table/DateRange";
import { useAutomationsClosed, useAutomationTrade } from "../../lib/api";
import { capital, endedClass, endedWords, reach } from "../../lib/automationsClosed";
import { strikeWords } from "../../lib/automationsOpen";
import { clock12 } from "../../lib/earningsToday";
import { fmtCount, fmtPrice, plural } from "../../lib/format";
import { fmtUsd } from "../../components/summary/kit";
import { TESTED_STATUS } from "../../lib/testedStatus";
import { Money, NR, NetBars, Rows, help, shortDay, type Row } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Cost, Foot, IntegrityChip, More, Pick, ZeroBar, dayLabel } from "../Meic/SummarySlide";
import { Empty } from "../Screeners/IncomeParts";
import { useParamState } from "../Screeners/ScreenerParts";
import { Legs } from "./AutomationDayPick";
import { LoopChip } from "./AutomationsDay";
import { OpenGraphs } from "./OpenGraphs";
import { automationHref } from "./automationsModels";

/* --- the header ----------------------------------------------------------------------------- */

const PAGE_HELP = help("Automations history", [
  ["Paper only", TESTED_STATUS["automations"]!.words],
  ["What is here", "Every trade the automations have closed. Open trades are on the positions tab."],
]);

export function AutomationsHistoryHead() {
  return (
    <>
      <span className="pf-plain">
        <CardHelpButton cardTitle="Automations history" help={PAGE_HELP} />
      </span>
      <span className="chip">paper</span>
      <ExperimentalChip id="automations" />
      <div className="mf-controls ly-head">
        <LoopChip />
      </div>
    </>
  );
}

/* --- the filters ---------------------------------------------------------------------------- */

const SPANS = ["week", "month", "30 days", "all"] as const;
type Span = (typeof SPANS)[number];
const spanRange = (s: Span, today: string): [string | null, string | null] =>
  s === "all" ? [null, null] : presetRange(s === "30 days" ? "30d" : s, today);
const spanOf = (from: string | null, to: string | null, today: string): Span | null =>
  SPANS.find((s) => {
    const [f, t] = spanRange(s, today);
    return f === from && t === to;
  }) ?? null;

const FILTERS = ["auto", "symbol", "how"] as const;
type Filter = (typeof FILTERS)[number];
type Picked = Record<Filter, string | null>;

const FILTER: Record<Filter, { name: string; all: string; of: (v: string) => string }> = {
  auto: { name: "automation", all: "every automation", of: (v) => v },
  symbol: { name: "symbol", all: "every symbol", of: (v) => v },
  how: { name: "ending", all: "every ending", of: endedWords },
};
const NONE: Picked = { auto: null, symbol: null, how: null };

function FilterRow({
  t,
  picked,
  onFilter,
  breaks,
}: {
  t: AutomationsClosed | null;
  picked: Picked;
  onFilter: (changes: Partial<Picked>) => void;
  breaks: AutomationsPayload["measurementBreaks"];
}) {
  const [open, setOpen] = useState(false);
  const { from, to, setRange } = useUrlDateRange();
  const today = t?.today ?? etToday();
  const choices: Record<Filter, string[]> = {
    auto: t?.options.automations ?? [],
    symbol: t?.options.symbols ?? [],
    how: (t?.options.endings ?? []).map((e) => (e === "" ? "none" : e)),
  };
  return (
    <div className="card mt-head ac-filters" role="group" aria-label="Which trades">
      <div className="ac-filter-row">
        <Pick label="range" options={SPANS} value={spanOf(from, to, today)} onPick={(s) => setRange(...spanRange(s, today))} />
        <DateRangePicker from={from} to={to} today={today} onChange={setRange} />
        {FILTERS.map((k) => {
          const value = picked[k];
          // A choice from the address stays listed when the range holds none of it.
          const list = value === null || choices[k].includes(value) ? choices[k] : [value, ...choices[k]];
          return (
            <select
              key={k}
              className={`review-session-select ${value === null ? "" : "scope-select-off-default"}`}
              aria-label={FILTER[k].name}
              value={value ?? ""}
              onChange={(e) => onFilter({ [k]: e.target.value === "" ? null : e.target.value })}
            >
              <option value="">{FILTER[k].all}</option>
              {list.map((v) => (
                <option key={v} value={v}>
                  {FILTER[k].of(v)}
                </option>
              ))}
            </select>
          );
        })}
        {FILTERS.some((k) => picked[k] !== null) && (
          <button type="button" className="link-button" onClick={() => onFilter(NONE)}>
            Clear filters
          </button>
        )}
        <span className="ac-filter-chips">
          <span className="chip" title="A trade that expired counts on the day its settlement is booked, usually the next morning.">
            by the day a trade closed
          </span>
          {breaks.length > 0 ? <IntegrityChip p={{ integrity: true }} open={open} onToggle={() => setOpen((v) => !v)} /> : null}
        </span>
      </div>
      {open ? (
        <div className="mt-integrity-body">
          <MeasurementBreaks breaks={breaks} />
        </div>
      ) : null}
    </div>
  );
}

/* --- what they made ------------------------------------------------------------------------- */

const MADE_HELP = help("What they made", [
  ["The rows", "What was paid and taken in to open and to close make the gross. Less fees, settlement fees and slippage, it is the net."],
  ["Which trades", "Every closed trade the filters leave, whatever its automation is set to now. Open trades are on the positions tab."],
]);

/** What was paid and taken in, each cost on its own row, and the net; the rows add up to the cent. */
function moneyRows(
  m: {
    entry: number | null;
    exit: number | null;
    gross: number | null;
    fees: number | null;
    settlement: number | null;
    slippage: number | null;
    net: number | null;
  },
  opened = "Paid and taken in to open",
  closed = "Paid and taken in to close",
): Row[] {
  return [
    { label: opened, value: <Cash v={m.entry} /> },
    { label: closed, value: <Cash v={m.exit} /> },
    { label: "Gross", value: <Cash v={m.gross} />, total: true },
    { label: "Fees", value: <Cost v={m.fees} /> },
    { label: "Settlement fees", value: <Cost v={m.settlement} /> },
    { label: "Slippage", value: <Cost v={m.slippage} /> },
    { label: "Net", value: <Cash v={m.net} />, total: true },
  ];
}

function ModelledChips({ t }: { t: AutomationsClosed }) {
  return MODELLED_KINDS.flatMap((k) => {
    const n = t.modelled[k] ?? 0;
    if (n === 0) return [];
    const floor = k === "floor_settled";
    return [
      <WarnChip key={k} label={floor ? `${n} at a floor value` : `${n} ${MODELLED_WORDS[k].chip}`} title="Modelled, not measured">
        <p>
          {plural(n, "trade")} {MODELLED_WORDS[k].many}: {MODELLED_WORDS[k].why}.
        </p>
        {floor ? (
          <p>
            {t.netWithoutFloor === null
              ? "No other trade is here."
              : `Without ${n === 1 ? "it" : "them"} the net is ${fmtUsd(t.netWithoutFloor)}.`}
          </p>
        ) : null}
      </WarnChip>,
    ];
  });
}

const sideOf = (x: AutomationTally, what: string) => (x.trades === 0 ? `None ${what}` : `The ${fmtCount(x.trades)} that ${what}`);

function MadeCard({ t }: { t: AutomationsClosed }) {
  const m = t.money;
  return (
    <Card
      title="What they made"
      collapseKey="automations-closed-made"
      className="fl-w6 pf-cq"
      help={MADE_HELP}
      warnings={
        <>
          <ModelledChips t={t} />
          {t.noNet > 0 ? (
            <span className="chip chip-warn" title="The ledger holds no net for them, so they are in no figure and not in the list.">
              {t.noNet} with no net, not counted
            </span>
          ) : null}
        </>
      }
    >
      <Lead value={<Cash v={m.net} />} unit="net">
        {fmtCount(t.won.trades)} of {plural(m.trades, "trade")} made money, after every cost
      </Lead>
      <div className="ac-made">
        <Rows rows={moneyRows(m)} />
        <h3>Winners and losers</h3>
        <Rows
          rows={[
            { id: "won", label: sideOf(t.won, "made money"), value: <Cash v={t.won.net} /> },
            { id: "lost", label: sideOf(t.lost, "lost"), value: <Cash v={t.lost.net} /> },
          ]}
        />
      </div>
      <Foot>
        <More to="/automations/costs">Costs</More>
        <More to="/automations/performance">Performance</More>
      </Foot>
    </Card>
  );
}

/* --- how they ended ------------------------------------------------------------------------- */

const ENDED_HELP = help("How they ended", [
  ["Held to expiry", "Nothing closed it, so it settled at the official closing price."],
  ["On its closing day", "Its own rule closes it a set time before it expires."],
  ["Rolled", "The short was bought back and a new one sold. The long carried on, and the trade after it starts there."],
  ["Narrowing the page", "Press an ending to read only its trades, on every card. Press it again to see them all."],
]);

function EndedCard({
  t,
  picked,
  onEnding,
  onShow,
}: {
  t: AutomationsClosed;
  picked: string | null;
  onEnding: (ending: string | null) => void;
  onShow: (id: string) => void;
}) {
  const other = t.otherEndings;
  const max = Math.max(1, ...t.endings.map((e) => Math.abs(e.net)), Math.abs(other?.net ?? 0));
  const said = [...t.endings.map((e) => `${e.trades} ${endedWords(e.ending)}`), ...(other === null ? [] : [`${other.trades} other`])];
  const ref = (label: string, r: AutomationTradeRef | null) =>
    r === null ? null : (
      <div>
        <dt>
          <button type="button" className="link-button" onClick={() => onShow(r.positionId)}>
            {label}, {r.automation}, {shortDay(r.closedOn)} ›
          </button>
        </dt>
        <dd>
          <Cash v={r.net} />
        </dd>
      </div>
    );
  return (
    <Card title="How they ended" collapseKey="automations-closed-ended" className="fl-w6 pf-cq" help={ENDED_HELP}>
      <div className="mt-stack ac-stack" role="img" aria-label={said.join(", ")}>
        {t.endings.map((e) => (
          <i key={e.ending ?? ""} className={endedClass(e.ending)} style={{ flexGrow: e.trades }} />
        ))}
        {other !== null && <i className="ac-other" style={{ flexGrow: other.trades }} />}
      </div>
      <table className="ct-ends">
        <thead>
          <tr>
            <th scope="col">Ending</th>
            <th scope="col">Trades</th>
            <th aria-hidden="true" />
            <th scope="col">Net</th>
          </tr>
        </thead>
        <tbody>
          {t.endings.map((e) => {
            const key = e.ending ?? "none";
            return (
              <tr key={key} className={picked === key ? "is-picked" : undefined}>
                <th scope="row">
                  <button type="button" aria-pressed={picked === key} onClick={() => onEnding(picked === key ? null : key)}>
                    <i className={`ct-dot ${endedClass(e.ending)}`} />
                    {capital(endedWords(e.ending))}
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
                  <i className="ct-dot ac-other" />
                  {other.endings} other endings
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
        {t.money.trades > 1 && ref("Best", t.best)}
        {t.money.trades > 1 && ref("Worst", t.worst)}
        <div>
          <dt>Net per trade</dt>
          <dd>
            <Cash v={t.perTrade} />
          </dd>
        </div>
      </dl>
      <Foot>
        <More to="/automations/decisions">Decisions</More>
      </Foot>
    </Card>
  );
}

/* --- by day --------------------------------------------------------------------------------- */

const DAYS_HELP = help("Net by the day they closed", [
  ["Each bar", "The net of the trades that closed that day, after every cost. An empty place is a trading day on which nothing closed."],
]);

/** Past this many days the bars stand side by side with no space between them. */
const MANY_DAYS = 90;

function DayFig({ label, value, note }: { label: string; value: ReactNode; note: string | null }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{value}</dd>
      {note === null ? null : <dd className="ac-note">{note}</dd>}
    </div>
  );
}

function DaysCard({ t }: { t: AutomationsClosed }) {
  const closed = t.days.filter((d) => d.trades > 0);
  return (
    <Card title="Net by the day they closed" collapseKey="automations-closed-days" className="lv-12 pf-cq" help={DAYS_HELP}>
      <dl className="ac-figs">
        <DayFig
          label="Days with a close"
          value={fmtCount(closed.length)}
          note={t.tradingDays === null ? null : `of ${plural(t.tradingDays, "trading day")}`}
        />
        <DayFig
          label="Days that made money"
          value={fmtCount(closed.filter((d) => d.net > 0).length)}
          note={`of ${fmtCount(closed.length)}`}
        />
        <DayFig label="Best day" value={<Cash v={t.bestDay!.net} />} note={shortDay(t.bestDay!.day)} />
        <DayFig label="Worst day" value={<Cash v={t.worstDay!.net} />} note={shortDay(t.worstDay!.day)} />
      </dl>
      <div className={t.days.length > MANY_DAYS ? "ac-bars is-many" : "ac-bars"}>
        <NetBars what="net by the day they closed" bars={t.days.map((d) => ({ ...d, said: dayLabel(d.day) }))} />
      </div>
    </Card>
  );
}

/* --- one trade opened ----------------------------------------------------------------------- */

const overAs = (reason: string | null) => (reason === "roll" ? "rolled" : reason === "settlement" ? "expired" : "closed");

/** Every cycle of a long that was rolled, each a link to its own trade, and the sum of the ones that have ended. */
function Chain({ d, onCycle }: { d: AutomationTrade; onCycle: (c: AutomationCycle) => void }) {
  if (d.chain.length < 2) return null;
  const ended = d.chain.filter((c) => c.closedOn !== null).length;
  const rolls = d.chain.length - 1;
  return (
    <section>
      <h4>One long, rolled {rolls === 1 ? "once" : rolls === 2 ? "twice" : `${rolls} times`}</h4>
      <ul className="ac-chain">
        {d.chain.map((c) => {
          const here = c.positionId === d.positionId;
          if (c.closedOn === null)
            return (
              <li key={c.positionId}>
                <More to={`/automations/positions?trade=${encodeURIComponent(c.positionId)}`}>
                  <small>since {shortDay(c.from)}</small>
                  <b>still open</b>
                </More>
              </li>
            );
          return (
            <li key={c.positionId}>
              <button type="button" className={here ? "is-here" : undefined} aria-current={here || undefined} onClick={() => onCycle(c)}>
                <small>until {shortDay(c.closedOn)}</small>
                <b>
                  <Cash v={c.net} />
                </b>
              </button>
            </li>
          );
        })}
      </ul>
      {ended > 1 ? (
        <Rows rows={[{ label: `The ${ended} that have ended, together`, value: <Cash v={d.together} />, total: true }]} />
      ) : null}
    </section>
  );
}

const openedLabel = (r: AutomationClosedRow, rolled: boolean) =>
  rolled ? "Value when it began, from a roll" : (r.entryCash ?? -1) >= 0 ? "Taken in to open" : "Paid to open";
function closedLabel(r: AutomationClosedRow): string {
  if (r.exitReason === "roll") return "Worth when it rolled";
  if (r.exitReason === "settlement") return "Worth at expiry";
  return (r.exitCash ?? 0) < 0 ? "Paid to close" : "Taken in to close";
}

function TradeDetail({ row, onCycle }: { row: AutomationClosedRow; onCycle: (c: AutomationCycle) => void }) {
  const q = useAutomationTrade(row.positionId);
  const d = q.data;
  const foot = (
    <Foot>
      <More to={automationHref(row.arm)}>Its page</More>
      <More to={`/automations/summary?date=${row.exitSession ?? row.closedOn}&auto=${encodeURIComponent(row.arm)}`}>
        What it did that day
      </More>
    </Foot>
  );
  const money = (
    <section className="ac-money">
      <h4>What it made</h4>
      <Rows
        rows={moneyRows(
          {
            entry: row.entryCash,
            exit: row.exitCash,
            gross: row.grossPnl,
            fees: row.fees,
            settlement: row.settlementFees,
            slippage: row.slippage,
            net: row.net,
          },
          openedLabel(row, d?.rolled === true),
          closedLabel(row),
        )}
      />
    </section>
  );
  if (d === undefined && !q.isError)
    return (
      <div className="ac-opened">
        <CardWait shape="chart" />
      </div>
    );
  if (d === undefined || !d.found)
    return (
      <div className="ac-opened">
        <WarnChip tone="bad" label="its prices could not be read" title="The automations module did not answer">
          <p>{d?.error ?? "It gave no reason."} The money is the ledger&apos;s own.</p>
        </WarnChip>
        <div className="is-shown">{money}</div>
        {foot}
      </div>
    );
  return (
    <div className="ac-opened">
      <div className="ac-two">
        <div>
          <OpenGraphs t={{ ...d, net: row.net }} over={overAs(row.exitReason)} />
          {d.priced ? null : <p className="muted ad-nopath">No price was recorded between the two ends.</p>}
        </div>
        <div>
          <Chain d={d} onCycle={onCycle} />
          <section>
            <h4>What it held</h4>
            <Legs v={d} />
            <Rows
              rows={[
                { label: "Price per share, opened", value: d.entryPrice === null ? NR : fmtPrice(d.entryPrice) },
                { label: "Price per share, closed", value: d.exitPrice === null ? NR : fmtPrice(d.exitPrice) },
              ]}
            />
          </section>
          <section>
            <h4>How it went</h4>
            <Rows
              rows={[
                { label: "Best, at a recorded price", value: <Cash v={d.best} /> },
                { label: "Worst, at a recorded price", value: <Cash v={d.worst} /> },
                { label: "Held", value: plural(d.sessionsHeld, "session") },
                { label: "Most it could lose", value: d.maxLoss === null ? NR : `$${Math.round(d.maxLoss).toLocaleString("en-US")}` },
              ]}
            />
          </section>
          {money}
        </div>
      </div>
      {foot}
    </div>
  );
}

/* --- every trade, by day -------------------------------------------------------------------- */

const LIST_HELP = help("Closed trades", [
  ["The order", "Newest first, under the day each one closed. A day's net is the trades listed below it."],
  ["Entry and exit", "Whole-position dollars at the middle price: paid is a minus, taken in a plus. The spread given up is in slippage."],
  [
    "Opening a trade",
    "Press it to see its price and its net while it was open. The net follows each recorded price after entry costs, and its last point is the net above, with the closing costs in it.",
  ],
]);

/** Less than most of a year ago, so the day says enough without its year. */
const within = (day: string, today: string) => Date.parse(today) - Date.parse(day) < 300 * 86_400_000;

const rowChip = (k: ModelledKind) => (
  <span key={k} className="chip chip-warn" title={`${capital(MODELLED_WORDS[k].one)}: ${MODELLED_WORDS[k].why}.`}>
    {k === "floor_settled" ? "at a floor value" : MODELLED_WORDS[k].chip}
  </span>
);

function TradeRow({
  r,
  open,
  onToggle,
  onCycle,
}: {
  r: AutomationClosedRow;
  open: boolean;
  onToggle: () => void;
  onCycle: (c: AutomationCycle) => void;
}) {
  const id = `trade-${r.positionId}`;
  const when =
    r.exitReason === "settlement" ? `expired ${shortDay(r.exitSession ?? r.expiration)}` : r.closedAt === null ? null : clock12(r.closedAt);
  return (
    <li id={id} className={open ? "is-open" : undefined}>
      <button type="button" className="ac-row" aria-expanded={open} aria-controls={open ? `${id}-detail` : undefined} onClick={onToggle}>
        <i aria-hidden="true">{open ? "▾" : "▸"}</i>
        <span className="ac-name">
          <b>{r.arm}</b>
          <small>
            {r.symbol}, {strikeWords(r.legs)}
          </small>
        </span>
        <span className="ac-from">{shortDay(r.entrySession)}</span>
        <span className="ac-how">
          {endedWords(r.exitReason)}
          {when === null ? null : <small>{when}</small>}
        </span>
        <Money v={r.entryCash} cls="ac-c1" />
        <Money v={r.exitCash} cls="ac-c1" />
        <Money v={r.grossPnl} cls="ac-c2" />
        <Money v={r.fees} cls="ac-c2" cost />
        <Money v={r.settlementFees} cls="ac-c2" cost />
        <Money v={r.slippage} cls="ac-c2" cost />
        <b className="ey-n">
          <Cash v={r.net} />
        </b>
      </button>
      {r.modelled.length > 0 ? <div className="ac-row-chips">{r.modelled.map(rowChip)}</div> : null}
      {open ? (
        <div id={`${id}-detail`}>
          <TradeDetail row={r} onCycle={onCycle} />
        </div>
      ) : null}
    </li>
  );
}

function ListCard({
  t,
  opened,
  onToggle,
  onCycle,
  onOlder,
}: {
  t: AutomationsClosed;
  opened: string | null;
  onToggle: (id: string) => void;
  onCycle: (c: AutomationCycle) => void;
  onOlder: () => void;
}) {
  return (
    <Card title="Closed trades" collapseKey="automations-closed-list" className="lv-12 pf-cq" help={LIST_HELP}>
      <div className="ac-row ac-cols" aria-hidden="true">
        <span />
        <span>Trade</span>
        <span>Opened</span>
        <span>Ended</span>
        <span className="ac-c1">Entry</span>
        <span className="ac-c1">Exit</span>
        <span className="ac-c2">Gross</span>
        <span className="ac-c2">Fees</span>
        <span className="ac-c2">Settlement</span>
        <span className="ac-c2">Slippage</span>
        <span>Net</span>
      </div>
      {t.list.days.map((d) => (
        <section key={d.day} className="ac-day">
          <h3>
            <span>{dayLabel(d.day, within(d.day, t.today) ? d.day : t.today)}</span>
            <small>{plural(d.trades, "trade")}</small>
            <b className="ey-n">
              <Cash v={d.net} />
            </b>
          </h3>
          <ul>
            {d.rows.map((r) => (
              <TradeRow key={r.positionId} r={r} open={opened === r.positionId} onToggle={() => onToggle(r.positionId)} onCycle={onCycle} />
            ))}
          </ul>
        </section>
      ))}
      <div className="pf-mores pf-push ac-foot">
        <span className="muted">
          {fmtCount(t.list.trades)} of {plural(t.money.trades, "trade")}
        </span>
        {t.list.trades < t.money.trades ? (
          <button type="button" className="pf-more" onClick={onOlder}>
            Older <span aria-hidden="true">›</span>
          </button>
        ) : null}
      </div>
    </Card>
  );
}

/* --- the page ------------------------------------------------------------------------------- */

const scrollToTrade = (id: string) => document.getElementById(`trade-${id}`)?.scrollIntoView({ block: "start" });

/** How many more trades Older asks for. */
const MORE = 20;

export function AutomationsClosedView({ breaks }: { breaks: AutomationsPayload["measurementBreaks"] }) {
  const { params, set } = useParamState();
  const get = (k: string) => params.get(k) || null;
  const { from, to } = useUrlDateRange();
  const picked: Picked = { auto: get("auto"), symbol: get("symbol"), how: get("how") };
  const trade = get("trade");
  const scope = [from, to, picked.auto, picked.symbol, picked.how].join("|");
  const [shown, setShown] = useState<{ scope: string; n: number | null }>({ scope, n: null });
  const show = shown.scope === scope ? shown.n : null;
  const q = useAutomationsClosed({ from, to, ...picked, show, at: trade });
  const t = q.isError ? null : (q.data ?? null);

  /** The trade a link or a cycle asked for, until it is listed. */
  const wanted = useRef<string | null>(trade);
  // New dates close the opened trade, or the list would still run back to it. This runs before the
  // scroll below, which forgets what was asked for: a view already in hand lists it in the same pass.
  const read = useRef(scope);
  useEffect(() => {
    if (read.current === scope) return;
    read.current = scope;
    if (trade !== null && wanted.current === null) set("trade", null);
  });
  // It is scrolled to once it is listed.
  const listed = t?.list.days.some((d) => d.rows.some((r) => r.positionId === trade)) === true;
  useEffect(() => {
    if (!listed || wanted.current === null || wanted.current !== trade) return;
    wanted.current = null;
    scrollToTrade(trade);
  }, [listed, trade]);
  // One the filters leave out is not waited for, so that the next change of filters closes it.
  const answered = q.data !== undefined && !q.isPlaceholderData;
  useEffect(() => {
    if (answered && !listed) wanted.current = null;
  }, [answered, listed]);

  const filter = (changes: Partial<Picked>) => set({ ...changes, trade: null });
  const narrowed = scope !== "||||";
  /** Keep the list as long as it is now: closing a trade far down must not fold it away. */
  const keep = () => {
    if (t !== null) setShown({ scope, n: t.list.trades });
  };
  const toggle = (id: string) => {
    keep();
    set("trade", trade === id ? null : id);
  };
  /** Open a trade and go to it, with any filter that would hide it taken off. */
  const go = (id: string, off: Record<string, null> = {}) => {
    // Already open: nothing changes, so go there now.
    if (id === trade && listed) return scrollToTrade(id);
    keep();
    wanted.current = id;
    const here = t?.list.days.some((d) => d.rows.some((r) => r.positionId === id)) === true;
    set({ ...(here ? {} : off), trade: id });
  };
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">
      <div className="ad-layout ac-layout">
        <FilterRow t={t} picked={picked} onFilter={filter} breaks={breaks} />
        {q.isError ? (
          <Empty title="The closed trades could not be read">The console did not answer. It tries again by itself.</Empty>
        ) : null}
        {q.isLoading ? <CardWait shape="page" /> : null}
        {t !== null && !t.dbPresent ? (
          <Empty title="The closed trades could not be read">The automations ledger did not open. It tries again by itself.</Empty>
        ) : null}
        {t !== null && t.dbPresent && t.money.trades === 0 ? (
          <Section concept="hist" tag={null} question="How did each trade go?">
            <Card title="Closed trades" collapseKey="automations-closed-list" className="lv-12" help={LIST_HELP}>
              <Empty title={narrowed ? "Nothing closed matches these filters" : "Nothing has closed yet"}>
                {t.noNet > 0
                  ? `${plural(t.noNet, "trade")} closed with no net recorded.`
                  : narrowed
                    ? "Widen the dates, or clear a filter."
                    : "A trade shows here the day it closes."}
              </Empty>
              {narrowed ? (
                <Foot>
                  <button type="button" className="pf-more" onClick={() => set({ ...NONE, from: null, to: null, trade: null })}>
                    Show every trade <span aria-hidden="true">›</span>
                  </button>
                </Foot>
              ) : null}
            </Card>
          </Section>
        ) : null}
        {t !== null && t.money.trades > 0 ? (
          <>
            <Section concept="stand" tag={null} question="What did they add up to?">
              <MadeCard t={t} />
              <EndedCard t={t} picked={picked.how} onEnding={(how) => filter({ how })} onShow={go} />
            </Section>
            {t.list.days.length > 1 || t.days.length > 1 ? (
              <Section concept="hist" tag={null} question="Which days made it?">
                <DaysCard t={t} />
              </Section>
            ) : null}
            <Section concept="hist" tag={null} question="How did each trade go?">
              <ListCard
                t={t}
                opened={trade}
                onToggle={toggle}
                onCycle={(c) => go(c.positionId, reach(c, { from, to, how: picked.how }))}
                onOlder={() => setShown({ scope, n: t.list.trades + MORE })}
              />
            </Section>
          </>
        ) : null}
      </div>
    </div>
  );
}

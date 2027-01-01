/**
 * The ladder's history tab: every lot sold, what an arm's sold and open lots come to together, and how long a
 * lot takes to sell. Paper opens on live's paper twin, one arm at a time or every arm's lots with no total,
 * since the arms share fills; live is the live ledger. Every dollar, day and band is the module's (`cli sold`).
 */
import { useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import type {
  BridgedResult,
  LadderSold,
  LadderSoldArm,
  LadderSoldLot,
  LadderSoldMoney,
  LadderSoldPath,
  TradingMode,
} from "@console/shared";
import { LADDER_HOSPITAL_DAYS } from "@console/shared";
import { useLadder, useLadderLive, useLadderSold, useLadderSoldLot } from "../../lib/api";
import { useLadderLogin } from "../../lib/ladderLogin";
import { clock12 } from "../../lib/earningsToday";
import { fmtCash, fmtCount, plural } from "../../lib/format";
import { armWords, byArmOrder } from "../../lib/ladderWords";
import { Card } from "../../components/DataTable";
import { CardWait } from "../../components/CardWait";
import { MeasurementBreaks } from "../../components/MeasurementBreaks";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { DateRangePicker } from "../../components/table/DatePicker";
import { useUrlDateRange } from "../../components/table/DateRange";
import { fmtUsdPlain } from "../../components/summary/kit";
import { SPANS, spanOf, spanRange } from "../Earnings/EarningsHistory";
import { Legend, NR, ROWS, Rows, ShowAll, help, moneyRows, shortDay, type Row } from "../Earnings/EarningsParts";
import { Cash, Foot, IntegrityChip, More, Pick } from "../Meic/SummarySlide";
import { LadderHead, Unread } from "./LadderHead";
import { spreadLabels } from "./LadderParts";

const PAGE_HELP = help("Ladder history", [
  ["Every lot sold", "Each lot bought and since sold, with what it cost and made. Lots still held are on the open lots tab."],
  [
    "Read it beside the open lots",
    "A lot is sold only when its price is reached, so a list of sold lots always looks good. What is still open, and for how long, is the other half.",
  ],
  [
    "Paper and Live",
    "Paper is the practice record of every arm. Live is the real account, which follows one arm's rule. The two are never added together.",
  ],
]);

export function LadderSoldHead({ mode, onMode }: { mode: TradingMode; onMode: (m: TradingMode) => void }) {
  return <LadderHead title="Ladder history" help={PAGE_HELP} mode={mode} onMode={onMode} />;
}

const ranged = (t: Pick<LadderSold, "from" | "to">) => t.from !== null || t.to !== null;

/* ---------------------------------------------------------------- which lots */

const WHICH_HELP = help("Which lots these are", [
  ["By the day it sold", "A lot belongs to the day it sold, so the range reads sale days."],
  [
    "A range and the open lots",
    "Open lots are as they are now and belong to no past week or month. So a range shows what its sold lots made, and only All shows sold and open together.",
  ],
]);

function WhichCard({ t, onFund }: { t: LadderSold; onFund: (fund: string | null) => void }) {
  const [open, setOpen] = useState(false);
  const { from, to, setRange } = useUrlDateRange();
  const breaks = t.breaks.map((b) => ({ date: b.break_date, key: b.key, note: b.note }));
  const p = { integrity: breaks.length === 0 ? undefined : <MeasurementBreaks breaks={breaks} />, integrityAttention: breaks.length > 0 };
  return (
    <Card
      title="Ladder"
      collapseKey="ladder-history-head"
      className="is-head lv-12 mt-head"
      help={WHICH_HELP}
      controls={
        <>
          <Pick label="range" options={SPANS} value={spanOf(from, to, t.date)} onPick={(s) => setRange(...spanRange(s, t.date))} />
          <DateRangePicker from={from} to={to} today={t.date} onChange={setRange} />
          {(t.funds.length > 1 || t.fund !== null) && (
            <select
              className={`chip review-session-select ${t.fund === null ? "" : "scope-select-off-default"}`}
              aria-label="fund"
              value={t.fund ?? ""}
              onChange={(e) => onFund(e.target.value === "" ? null : e.target.value)}
            >
              <option value="">every fund</option>
              {[...new Set([...t.funds, ...(t.fund === null ? [] : [t.fund])])].map((f) => (
                <option key={f} value={f}>
                  {f}
                </option>
              ))}
            </select>
          )}
        </>
      }
      warnings={
        <>
          <span className="chip">by the day a lot sold</span>
          <IntegrityChip p={p} open={open} onToggle={() => setOpen((v) => !v)} />
        </>
      }
    >
      {open ? <div className="mt-integrity-body">{p.integrity}</div> : null}
    </Card>
  );
}

/* ---------------------------------------------------------------- which arm */

const SHARED = (
  <WarnChip tone="plain" label="arms share fills" title="Never added together">
    <p>
      Two arms often buy and sell the same shares at the same price. Adding them would count one trade several times, so there is no total
      across arms.
    </p>
  </WarnChip>
);

/** The arm the page reads: the one picked, else live's twin, else the first; null is every arm's lots. */
export function soldArm(t: LadderSold, picked: string | null, all: boolean): LadderSoldArm | null {
  if (all) return null;
  const at = (name: string | null) => t.arms.find((a) => a.arm === name);
  return at(picked) ?? at(t.twin_arm) ?? t.arms[0] ?? null;
}

function ArmsCard({ t, shown, onArm, onAll }: { t: LadderSold; shown: string | null; onArm: (arm: string) => void; onAll: () => void }) {
  const some = ranged(t);
  return (
    <Card
      title="Which arm?"
      collapseKey="ladder-history-arms"
      className="fl-w6 pf-cq"
      help={help("Which arm", [
        ["The rows", "Press an arm to read its lots on the cards below. The arms are listed in one order and never ranked."],
        [
          "Total, sold and open",
          "What the arm's sold lots made plus what its open lots would make sold at the bid now, all after fees. During the session it is the today tab's total; outside it, an open lot may be at a newer overnight bid.",
        ],
      ])}
      warnings={SHARED}
    >
      <div className="ly-arms-cols ls-arms-cols" aria-hidden="true">
        <span>Arm</span>
        <span>Sold</span>
        <span>{some ? "" : "Open"}</span>
        <span>{some ? "Net of the lots sold" : "Total, sold and open"}</span>
      </div>
      <ul className="ey-rows ly-arms ls-arms">
        <li className={shown === null ? "is-on" : undefined}>
          <span>
            <button type="button" aria-pressed={shown === null} onClick={onAll}>
              All arms
            </button>
          </span>
          <span className="muted ls-none">lots only, no total</span>
        </li>
        {byArmOrder(t.arms).map((a) => (
          <li key={a.arm} className={a.arm === shown ? "is-on" : undefined}>
            <span>
              <button type="button" aria-pressed={a.arm === shown} onClick={() => onArm(a.arm)}>
                {armWords(a.arm)}
              </button>
              {!a.enabled && <span className="chip">switched off</span>}
            </span>
            <span className="ey-n muted">
              {fmtCount(a.sold.lots)}
              <em> sold</em>
            </span>
            <span className="ey-n muted">
              {a.open !== null && (
                <>
                  {a.open.open}
                  <em> open</em>
                </>
              )}
            </span>
            <b className="ey-n">
              <Cash v={some ? a.sold.net : a.total} />
            </b>
          </li>
        ))}
      </ul>
      <Foot>
        <More to="/ladder/arms">Arms</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- what they add up to */

const SUM_HELP = help("Sold, and still open", [
  [
    "Lots sold",
    "What the shares cost and what they sold for make the gross. Less fees, settlement fees and slippage, it is the net. The rows add up to the cent.",
  ],
  [
    "Lots still open, now",
    "What the open lots would make if sold at the bid now, less what buying and selling them costs by the fee schedule. It moves with the price.",
  ],
  [
    "The total",
    "Sold and open together. A lot that keeps falling is never sold, so the net of the sold lots alone always looks better than the rule is doing.",
  ],
]);

const cost = (v: number | null) => (v === null ? null : -v);
/** The module's costs are signed cash; the shared column takes a cost as a positive figure. */
const soldRows = (m: LadderSoldMoney): Row[] =>
  moneyRows({ ...m, fees: cost(m.fees), settlement: cost(m.settlement), slippage: cost(m.slippage) });

export function FeeChip({ a }: { a: Pick<LadderSoldArm, "sold"> }) {
  const n = a.sold.on_schedule_fee;
  return n === 0 ? null : (
    <WarnChip label={`${plural(n, "lot")} on the schedule fee`} title="Whose fee it is">
      <p>
        {n} of {plural(a.sold.lots, "sold lot")} {n === 1 ? "carries" : "carry"} the fee schedule&apos;s figure. The rest carry what the
        broker charged.
      </p>
    </WarnChip>
  );
}

function SumCard({ t, a, live }: { t: LadderSold; a: LadderSoldArm; live: boolean }) {
  const { sold, open } = a;
  const foot = (
    <Foot>
      <More to="/ladder/costs">Costs</More>
      <More to="/ladder/performance">Performance</More>
    </Foot>
  );
  const chips = live && <FeeChip a={a} />;
  if (open === null)
    return (
      <Card title="Sold in this range" collapseKey="ladder-history-sum" className="fl-w6 pf-cq" help={SUM_HELP} warnings={chips}>
        {sold.lots === 0 ? (
          <div className="ey-none">
            <b>No lot sold in this range</b>
            <p>All shows every sold lot, and the open ones.</p>
          </div>
        ) : (
          <>
            <div className="ls-total">
              <Rows rows={[{ label: `Net of ${plural(sold.lots, "lot")} sold`, value: <Cash v={sold.net} />, total: true }]} />
            </div>
            <h4 className="ls-h">Lots sold</h4>
            <Rows rows={soldRows(sold)} />
          </>
        )}
        {foot}
      </Card>
    );
  const some = open.unmarked > 0;
  return (
    <Card
      title="Sold, and still open"
      collapseKey="ladder-history-sum"
      className="fl-w6 pf-cq"
      help={SUM_HELP}
      warnings={
        <>
          {some && (
            <WarnChip label={`${plural(open.unmarked, "open lot")} n/r`} title="No price">
              <p>
                {plural(open.unmarked, "open lot")}, cost {fmtUsdPlain(-open.unmarked_cost)}, {open.unmarked === 1 ? "has" : "have"} no bid
                on record, so the total is n/r.
              </p>
            </WarnChip>
          )}
          {chips}
          <span className="chip">
            {open.overnight === null
              ? "open lots are as of now"
              : `open lots at the overnight bid, ${stampOf(open.overnight.date, open.overnight.time)}`}
          </span>
        </>
      }
    >
      <div className="ls-total">
        <Rows
          rows={[
            { label: `Net of ${plural(sold.lots, "lot")} sold`, value: <Cash v={sold.net} /> },
            { label: `${plural(open.open, "open lot")}, after fees`, value: <Cash v={some ? null : open.net} /> },
            { label: "Total, sold and open", value: <Cash v={a.total} />, total: true },
          ]}
        />
      </div>
      <div className="ls-two">
        <div>
          <h4 className="ls-h">Lots sold</h4>
          <Rows rows={soldRows(sold)} />
        </div>
        <div>
          <h4 className="ls-h">Lots still open, now</h4>
          {open.open === 0 ? (
            <p className="muted ls-flat">No lot is open.</p>
          ) : (
            <Rows
              rows={[
                { label: some ? "Cost, with a price" : "Cost", value: open.cost === null ? NR : fmtCash(open.cost) },
                { label: "Worth at the bid", value: open.worth === null ? NR : fmtUsdPlain(open.worth) },
                { label: "Up or down at the bid", value: <Cash v={open.mark} />, total: true },
                { label: "Fees, buying and selling, estimated", value: <Cash v={open.fees} /> },
                { label: some ? "After fees, lots with a price" : "After fees", value: <Cash v={open.net} />, total: true },
              ]}
            />
          )}
          <More to="/ladder/positions">See the open lots</More>
        </div>
      </div>
      {foot}
    </Card>
  );
}

function NoTotal() {
  return (
    <Card title="No total across arms" collapseKey="ladder-history-sum" className="fl-w6 pf-cq" help={SUM_HELP}>
      <div className="ey-none">
        <b>Pick an arm to see what it adds up to</b>
        <p>Arms share fills, so a total would count the same shares several times. The list shows each arm&apos;s own.</p>
      </div>
    </Card>
  );
}

/* ---------------------------------------------------------------- how long */

const BANDS = ["Same day", "1 to 4 days", `5 to ${LADDER_HOSPITAL_DAYS} days`, `Over ${LADDER_HOSPITAL_DAYS} days`];

/** How long an arm's lots took to sell. The arm's own page gives it a title, a lead and its own links. */
export function HoldCard({
  a,
  className,
  title = "How long lots took to sell",
  collapseKey = "ladder-history-hold",
  lead,
  chips,
  foot,
}: {
  a: Pick<LadderSoldArm, "sold" | "open">;
  className: string;
  title?: string;
  collapseKey?: string;
  lead?: ReactNode;
  chips?: ReactNode;
  foot?: ReactNode;
}) {
  const { sold, open } = a;
  const most = Math.max(1, ...sold.bands, ...(open?.bands ?? []));
  const bar = (n: number, cls: string) => (
    <span className="ls-bar">
      <i aria-hidden="true">
        <i className={cls} style={{ width: `${((n / most) * 100).toFixed(1)}%` }} />
      </i>
      <b className="ey-n">{n}</b>
    </span>
  );
  const days = (n: number | null) => (n === null ? NR : n === 0 ? "same day" : plural(n, "day"));
  return (
    <Card
      title={title}
      collapseKey={collapseKey}
      className={`${className} pf-cq`}
      help={help(title, [
        ["Days held", "Calendar days from the day bought, weekends included. Same day means bought and sold on one date."],
        ["Sold", "How long each sold lot was held, from its buy to its sale."],
        ["Still open", "How old each open lot is now. It has not sold, so its days are still counting."],
        [`Over ${LADDER_HOSPITAL_DAYS} days`, "The mark of the group whose rule this is. Nothing acts on it."],
      ])}
      warnings={
        <>
          {chips}
          <span className="chip">calendar days</span>
        </>
      }
    >
      {lead}
      <div className={`ls-hold is-head ${open === null ? "is-one" : ""}`} aria-hidden="true">
        <span>Days held</span>
        <span>Sold, {fmtCount(sold.lots)}</span>
        {open !== null && <span>Still open, {open.open}</span>}
      </div>
      <ul className="ey-rows" aria-label="lots by days held">
        {BANDS.map((b, i) => (
          <li key={b} className={`ls-hold ${open === null ? "is-one" : ""}`}>
            <span>{b}</span>
            {bar(sold.bands[i]!, "ey-kept")}
            {open !== null && bar(open.bands[i]!, "ls-waits")}
          </li>
        ))}
      </ul>
      <Legend
        items={[["ey-kept", "days from buy to sale"], ...(open === null ? [] : [["ls-waits", "age so far, not sold"] as [string, string]])]}
      />
      <Rows
        rows={[
          { label: "Longest a sale took", value: sold.lots === 0 ? "none sold" : days(sold.longest_days) },
          ...(open === null ? [] : [{ label: "Oldest still open", value: open.open === 0 ? "none open" : days(open.oldest_days) }]),
        ]}
      />
      {foot}
    </Card>
  );
}

/* ---------------------------------------------------------------- one lot opened */

const REASONS: Record<string, [target: string, why: string]> = {
  target_gain: ["Target, gain over cost", "gain target"],
  target_breakeven: ["Target, breakeven after fees", "breakeven target"],
  target_floor: ["Target, 95% of cost", "95% of cost target"],
};
const why = (r: string | null): [string, ReactNode] => (r === null ? ["Target", NR] : (REASONS[r] ?? ["Target", r.replace(/_/g, " ")]));
const p2 = (v: number) => v.toFixed(2);
const PLOT = 148;

/** Where each price sits in the plot, in pixels from its top, and the line through the bids in percent. Pure. */
export function heldPath(path: Pick<LadderSoldPath, "points">, l: Pick<LadderSoldLot, "buy_price" | "sell_price" | "target">) {
  const all = [...path.points.map((p) => p.bid), l.buy_price, l.sell_price, ...(l.target === null ? [] : [l.target])];
  const lo = Math.min(...all);
  const span = Math.max(...all) - lo || 1;
  const y = (v: number) => 6 + (1 - (v - lo) / span) * (PLOT - 12);
  const n = path.points.length;
  return {
    y,
    line: path.points.map((p, i) => `${(((i + 0.5) / n) * 100).toFixed(2)},${((y(p.bid) / PLOT) * 100).toFixed(2)}`).join(" "),
  };
}

function PathChart({ path, l }: { path: LadderSoldPath; l: LadderSoldLot }) {
  if (path.points.length === 0)
    return (
      <div className="ey-none">
        <b>No price recorded</b>
        <p>The paper loop recorded no bid while this lot was held.</p>
      </div>
    );
  const { y, line } = heldPath(path, l);
  const marks = [...new Set([l.buy_price, l.target ?? l.sell_price])].sort((a, b) => b - a);
  const ys = spreadLabels(marks.map(y), PLOT);
  const at = (v: number) => `${((y(v) / PLOT) * 100).toFixed(2)}`;
  return (
    <>
      <div className="eh-path ls-path">
        <svg
          viewBox="0 0 100 100"
          preserveAspectRatio="none"
          role="img"
          aria-label={`bought at ${p2(l.buy_price)}, lowest bid ${p2(path.low!.price)}, sold at ${p2(l.sell_price)}`}
        >
          {l.target !== null && <line className="eh-line is-target" x1="0" x2="100" y1={at(l.target)} y2={at(l.target)} />}
          <line className="eh-line" x1="0" x2="100" y1={at(l.buy_price)} y2={at(l.buy_price)} />
          <polyline points={line} />
        </svg>
        <i className="eh-end ls-buy pulse-dot" style={{ left: "0%", top: `${at(l.buy_price)}%` }} />
        <i className="eh-end ls-sell pulse-dot is-second" style={{ left: "100%", top: `${at(l.sell_price)}%` }} />
        <span className="eh-ys ey-n" aria-hidden="true">
          {marks.map((v, i) => (
            <span key={v} style={{ top: ys[i] }}>
              {p2(v)}
            </span>
          ))}
        </span>
      </div>
      <div className="ey-x ey-n eh-x" aria-hidden="true">
        <span>{shortDay(path.split ?? l.bought_session)}</span>
        {l.sold_session !== l.bought_session && <span>{shortDay(l.sold_session)}</span>}
      </div>
      <Legend
        items={[
          ["eh-key", "bid"],
          ...(l.target === null ? [] : [["eh-key is-target", "target"] as [string, string]]),
          ["eh-key ls-buy", "bought at"],
        ]}
      />
    </>
  );
}

export const stampOf = (day: string, time: string | null) => `${shortDay(day)}${time === null ? "" : `, ${clock12(time)}`}`;

export function LotDetail({
  l,
  res,
  live,
  money,
  shared,
}: {
  l: LadderSoldLot;
  res: BridgedResult<LadderSoldPath> | undefined;
  live: boolean;
  money: ReactNode;
  /** The arms' lots of one pair of trades: only what they all have in common is shown as the lot's. */
  shared?: LadderSoldLot[];
}) {
  const same = (k: "buy_level" | "target" | "reason") => (shared ?? []).every((o) => o[k] === l[k]);
  const [target, reason] = same("reason") ? why(l.reason) : ["Target", "differs by arm"];
  const path = res?.data ?? null;
  const low = path?.low ?? null;
  return (
    <div className="eh-three ls-three">
      <section>
        <h4>
          Price while it was held
          {live && (
            <WarnChip tone="plain" label="prices the paper loop recorded" title="Whose prices">
              <p>Live records no price. This is the bid the paper loop recorded each minute over the same hours.</p>
            </WarnChip>
          )}
        </h4>
        {res === undefined ? (
          <CardWait shape="table" />
        ) : path === null ? (
          <WarnChip tone="bad" label="the prices could not be read" title="The ladder did not answer">
            <p>{res.error ?? "It gave no reason."}</p>
          </WarnChip>
        ) : (
          <>
            <PathChart path={path} l={l} />
            {path.split !== null && <p className="lo-after">It split on {shortDay(path.split)}; the prices start there.</p>}
            <Rows
              rows={[
                { label: "Lowest bid seen", value: low === null ? NR : `${p2(low.price)}, ${stampOf(low.date, low.time)}` },
                // Dollars depend on the shares, which the arms size for themselves.
                ...(shared === undefined ? [{ label: "The lot then, before fees", value: <Cash v={low?.mark ?? null} /> }] : []),
                { label: "Held", value: heldWords(l.days) },
              ]}
            />
          </>
        )}
      </section>
      <section>
        <h4>The buy and the sale</h4>
        <Rows
          rows={[
            ...(l.ref_close === null ? [] : [{ label: "Previous close", value: p2(l.ref_close) }]),
            { label: "Buy level", value: same("buy_level") ? p2(l.buy_level) : "differs by arm" },
            { label: "Filled at", value: p2(l.buy_price) },
            { label: target, value: !same("target") ? "differs by arm" : l.target === null ? NR : p2(l.target) },
            { label: "Sold at", value: p2(l.sell_price) },
            { label: "Why it sold", value: reason },
          ]}
        />
      </section>
      <section>{money}</section>
    </div>
  );
}

function LotMoney({ l, children }: { l: LadderSoldLot; children?: ReactNode }) {
  const [bought, soldAt, ...rest] = soldRows(l);
  const rows = [{ ...bought!, label: "Entry" }, { ...soldAt!, label: "Exit" }, ...rest];
  if (l.buy_fees !== null && l.sell_fees !== null)
    rows.splice(
      4,
      0,
      { label: "of it, the buy", value: <Cash v={l.buy_fees} />, part: true },
      { label: "of it, the sale", value: <Cash v={l.sell_fees} />, part: true },
    );
  return (
    <>
      <h4>What it cost and made</h4>
      <Rows
        rows={[...rows, { label: "Net over cost", value: l.net_pct === null ? NR : `${l.net_pct > 0 ? "+" : ""}${l.net_pct.toFixed(2)}%` }]}
      />
      {children}
    </>
  );
}

function OpenedLot({ l, live, money, shared }: { l: LadderSoldLot; live: boolean; money: ReactNode; shared?: LadderSoldLot[] }) {
  return <LotDetail l={l} res={useLadderSoldLot(live ? "live" : "paper", l.position_id).data} live={live} money={money} shared={shared} />;
}

/* ---------------------------------------------------------------- every sold lot */

const heldWords = (d: number | null) => (d === null ? NR : d === 0 ? "same day" : plural(d, "day"));

const LIST_HELP = help("Every sold lot", [
  ["The money", "Whole lot, money out as a minus. Entry and exit make the gross; less fees, settlement and slippage it is the net."],
  ["Settlement and slippage", "Zero for shares: nothing settles, and a lot fills at its resting price or better."],
  ["Opening a lot", "Press a lot to see the bid while it was held, the prices it was bought and sold on, and its costs."],
]);

function When({ day, time, price, cls }: { day: string; time: string | null; price: number; cls: string }) {
  return (
    <span className={cls}>
      {shortDay(day)} <small className="ey-n">{time === null ? "" : clock12(time)}</small> <b className="ey-n">{p2(price)}</b>
    </span>
  );
}

function LotRow({
  l,
  name,
  open,
  onToggle,
  opened,
  children,
}: {
  l: LadderSoldLot;
  name: ReactNode;
  open: boolean;
  onToggle: () => void;
  opened: ReactNode;
  children: ReactNode;
}) {
  const id = `sold-${l.position_id}`;
  return (
    <>
      <li className={`ls-row ${open ? "is-open" : ""}`}>
        <span className="eh-name">
          <button type="button" aria-expanded={open} aria-controls={open ? id : undefined} onClick={onToggle}>
            <i aria-hidden="true">{open ? "▾" : "▸"}</i>
            {name}
          </button>
        </span>
        <When day={l.bought_session} time={l.bought_time} price={l.buy_price} cls="ls-when ey-wide" />
        <When day={l.sold_session} time={l.sold_time} price={l.sell_price} cls="ls-when ls-sold" />
        <span className="muted ey-wide">{heldWords(l.days)}</span>
        {children}
      </li>
      {open && (
        <li id={id} className="ls-opened">
          {opened}
        </li>
      )}
    </>
  );
}

const Nothing = ({ t }: { t: LadderSold }) => (
  <div className="ey-none">
    <b>{ranged(t) || t.fund !== null ? "No lot sold in what is picked" : "No lot has sold yet"}</b>
    <p>{ranged(t) || t.fund !== null ? "Widen the range or pick every fund." : "A lot appears here once it reaches its sell price."}</p>
  </div>
);

const MONEY = ["entry", "exit", "gross", "fees", "settlement", "slippage"] as const;
const WIDTH: Record<(typeof MONEY)[number], string> = {
  entry: "ey-wide",
  exit: "ey-wide",
  gross: "ey-mid",
  fees: "ey-mid",
  settlement: "ey-mid",
  slippage: "ey-mid",
};

export function LotsCard({
  t,
  lots,
  live,
  onArm,
  initiallyOpen = null,
}: {
  t: LadderSold;
  lots: LadderSoldLot[];
  live: boolean;
  onArm: (arm: string) => void;
  /** Only seeds the opened row, for a test that renders on the server. */
  initiallyOpen?: string | null;
}) {
  const [opened, setOpened] = useState<string | null>(initiallyOpen);
  const [all, setAll] = useState(false);
  const shown = all ? lots : lots.slice(0, ROWS);
  const also = (l: LadderSoldLot) => {
    const arms = [...new Set(t.lots.filter((o) => o.fill === l.fill && o.arm !== l.arm).map((o) => o.arm))];
    return byArmOrder(arms.map((arm) => ({ arm })));
  };
  return (
    <Card title="Every sold lot" collapseKey="ladder-history-lots" className="lv-12 pf-cq" help={LIST_HELP}>
      {lots.length === 0 ? (
        <Nothing t={t} />
      ) : (
        <>
          <div className="ey-cols ls-cols" aria-hidden="true">
            <span>Lot</span>
            <span className="ey-wide">Bought</span>
            <span>Sold</span>
            <span className="ey-wide">Held</span>
            {MONEY.map((k) => (
              <span key={k} className={WIDTH[k]}>
                {k.charAt(0).toUpperCase() + k.slice(1)}
              </span>
            ))}
            <span>Net</span>
          </div>
          <ul className="ey-rows ls-list">
            {shown.map((l) => (
              <LotRow
                key={l.position_id}
                l={l}
                name={
                  <>
                    {l.symbol} ×{l.shares}
                    {l.fees_source === "modeled" && <span className="chip">schedule fee</span>}
                  </>
                }
                open={opened === l.position_id}
                onToggle={() => setOpened(opened === l.position_id ? null : l.position_id)}
                opened={
                  <OpenedLot
                    l={l}
                    live={live}
                    money={
                      <LotMoney l={l}>
                        {also(l).length > 0 && (
                          <p className="lo-after ls-also">
                            Same buy and sale in
                            {also(l).map((a) => (
                              <button key={a.arm} type="button" className="link-button" onClick={() => onArm(a.arm)}>
                                {armWords(a.arm)}
                              </button>
                            ))}
                          </p>
                        )}
                        {l.fees_source === "modeled" && (
                          <p className="lo-after">Fees from the schedule: the broker&apos;s are not in yet.</p>
                        )}
                      </LotMoney>
                    }
                  />
                }
              >
                {MONEY.map((k) => (
                  <span key={k} className={`ey-n ${WIDTH[k]}`}>
                    <Cash v={l[k]} />
                  </span>
                ))}
                <b className="ey-n">
                  <Cash v={l.net} />
                </b>
              </LotRow>
            ))}
          </ul>
          <Count n={shown.length} of={lots.length} what="lot">
            <ShowAll all={all} n={lots.length} onToggle={() => setAll((v) => !v)} />
          </Count>
        </>
      )}
    </Card>
  );
}

function Count({ n, of, what, children }: { n: number; of: number; what: string; children: ReactNode }) {
  return (
    <div className="pf-mores pf-push ls-foot">
      <span className="muted">
        {fmtCount(n)} of {plural(of, what)}, newest sale first
      </span>
      {children}
    </div>
  );
}

/** Every arm's lots, one row for each pair of trades: the arms that shared it, each with its own net. */
export function FillsCard({ t, initiallyOpen = null }: { t: LadderSold; initiallyOpen?: string | null }) {
  const [opened, setOpened] = useState<string | null>(initiallyOpen);
  const [all, setAll] = useState(false);
  const byFill = new Map<string, LadderSoldLot[]>();
  for (const l of t.lots) byFill.set(l.fill, [...(byFill.get(l.fill) ?? []), l]);
  const fills = [...byFill].map(([key, lots]) => [key, byArmOrder(lots)] as const);
  const shown = all ? fills : fills.slice(0, ROWS);
  return (
    <Card title="Every sold lot, all arms" collapseKey="ladder-history-lots" className="lv-12 pf-cq" help={LIST_HELP} warnings={SHARED}>
      {fills.length === 0 ? (
        <Nothing t={t} />
      ) : (
        <>
          <div className="ey-cols ls-cols is-all" aria-hidden="true">
            <span>Fund</span>
            <span className="ey-wide">Bought</span>
            <span>Sold</span>
            <span className="ey-wide">Held</span>
            <span>Each arm that sold it, its own net</span>
          </div>
          <ul className="ey-rows ls-list is-all">
            {shown.map(([key, lots]) => (
              <LotRow
                key={key}
                l={lots[0]!}
                name={lots[0]!.symbol}
                open={opened === key}
                onToggle={() => setOpened(opened === key ? null : key)}
                opened={
                  <OpenedLot
                    l={lots[0]!}
                    shared={lots}
                    live={false}
                    money={
                      <>
                        <h4>Each arm, its own net</h4>
                        <Rows
                          rows={lots.map((l) => ({
                            id: l.position_id,
                            label: `${armWords(l.arm)}, ${plural(l.shares, "share")}`,
                            value: <Cash v={l.net} />,
                          }))}
                        />
                      </>
                    }
                  />
                }
              >
                <span className="ls-who">
                  {lots.map((l) => (
                    <span key={l.position_id} className="chip">
                      {armWords(l.arm)}{" "}
                      <b className="ey-n">
                        <Cash v={l.net} />
                      </b>
                    </span>
                  ))}
                </span>
              </LotRow>
            ))}
          </ul>
          <Count n={shown.length} of={fills.length} what="sale">
            <ShowAll all={all} n={fills.length} onToggle={() => setAll((v) => !v)} />
          </Count>
        </>
      )}
    </Card>
  );
}

/* ---------------------------------------------------------------- the tab */

const Layout = ({ children }: { children: ReactNode }) => (
  <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">{children}</div>
);

export function LadderSoldBody({
  res,
  live,
  arm,
  all = false,
  absent = false,
  onArm,
  onAll,
  onFund,
}: {
  res: BridgedResult<LadderSold> | undefined;
  live: boolean;
  arm: string | null;
  /** Every arm's lots, with no total. */
  all?: boolean;
  absent?: boolean;
  onArm: (arm: string) => void;
  onAll: () => void;
  onFund: (fund: string | null) => void;
}) {
  if (absent)
    return (
      <Layout>
        <div className="ey-none">
          <b>{live ? "Live" : "The ladder"} has not run on this machine</b>
          <p>Its record starts the first time the {live ? "live" : "paper"} loop runs.</p>
        </div>
      </Layout>
    );
  if (res === undefined) return <CardWait shape="page" />;
  if (!res.ok || res.data === null) return <Unread error={res.error} what="the sold lots" />;
  const t = res.data;
  const a = soldArm(t, arm, all && !live);
  return (
    <Layout>
      <Section concept="stand" tag={null} question="Which lots are these?">
        <WhichCard t={t} onFund={onFund} />
      </Section>
      {live && a !== null ? (
        <Section concept="edge" tag={null} question="What did the live lots add up to, and how long did they take?">
          <SumCard t={t} a={a} live />
          <HoldCard a={a} className="fl-w6" />
        </Section>
      ) : (
        <Section concept="edge" tag={null} question="What did they add up to?">
          <ArmsCard t={t} shown={a?.arm ?? null} onArm={onArm} onAll={onAll} />
          {a === null ? <NoTotal /> : <SumCard t={t} a={a} live={false} />}
        </Section>
      )}
      {!live && a !== null && (
        <Section concept="dir" tag={null} question="How long did a lot take to sell?">
          <HoldCard a={a} className="lv-12" />
        </Section>
      )}
      <Section concept="hist" tag={null} question={live ? "Which live lots were sold?" : "Which lots were sold?"}>
        {live ? (
          <LotsCard t={t} lots={t.lots} live onArm={onArm} />
        ) : a === null ? (
          <FillsCard t={t} />
        ) : (
          <LotsCard key={a.arm} t={t} lots={t.lots.filter((l) => l.arm === a.arm)} live={false} onArm={onArm} />
        )}
      </Section>
    </Layout>
  );
}

const FUND = /^[A-Z]{1,6}$/;

export function LadderSoldTab({ mode, arm, onArm }: { mode: TradingMode; arm: string | null; onArm: (arm: string) => void }) {
  const live = mode === "live";
  const [params, setParams] = useSearchParams();
  const login = useLadderLogin();
  const { from, to } = useUrlDateRange();
  const asked = params.get("fund");
  const fund = asked !== null && FUND.test(asked) ? asked : null;
  const res = useLadderSold(mode, { from, to, fund }).data;
  const paperAbsent = useLadder().data?.dbPresent === false;
  const liveAbsent = useLadderLive().data?.ledger === "absent";
  const set = (key: string, v: string | null) => {
    const next = new URLSearchParams(params);
    if (v === null) next.delete(key);
    else next.set(key, v);
    setParams(next, { replace: true });
  };
  return (
    <LadderSoldBody
      key={`${mode}|${login ?? "main"}`}
      res={res}
      live={live}
      arm={arm}
      all={params.get("arms") === "all"}
      absent={live ? liveAbsent : paperAbsent}
      onArm={(a) => {
        set("arms", null);
        onArm(a);
      }}
      onAll={() => set("arms", "all")}
      onFund={(f) => set("fund", f)}
    />
  );
}

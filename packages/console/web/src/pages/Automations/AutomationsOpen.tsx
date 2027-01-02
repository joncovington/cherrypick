/**
 * Automations › positions: everything held now. What it is worth after entry costs, each price against the strikes its
 * trade sold, the picked trade since it opened and what would end it, then the most they can lose by automation and by
 * closing day.
 *
 * Every figure is the automations module's (`cli open`, read through `/api/automations/open`); this page words and
 * places them. `?auto=` narrows the list to one automation, `?order=` sorts it and `?trade=` is the trade picked. The
 * other cards always cover everything held.
 */
import { Link } from "react-router-dom";
import type { AutomationOpenShare, AutomationOpenTrade, AutomationsOpen } from "@console/shared";
import { CardHelpButton } from "../../components/CardHelp";
import { CardWait } from "../../components/CardWait";
import { Card } from "../../components/DataTable";
import { ExperimentalChip } from "../../components/ExperimentalChip";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { useAutomationsDay, useAutomationsOpen } from "../../lib/api";
import { nextUp } from "../../lib/automationsDay";
import {
  ORDERS,
  comesDue,
  ended,
  nearWords,
  ordered,
  priceScales,
  sidePhrase,
  strikeWords,
  toPlace,
  unplaced,
  type Order,
  type Scale,
} from "../../lib/automationsOpen";
import { clock12 } from "../../lib/earningsToday";
import { fmtGrouped, plural } from "../../lib/format";
import { TESTED_STATUS } from "../../lib/testedStatus";
import { Legend, NR, Rows, help, shortDay, type Row } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Cost, Foot, More } from "../Meic/SummarySlide";
import { Empty, Layout } from "../Screeners/IncomeParts";
import { useParamState } from "../Screeners/ScreenerParts";
import { Legs, strikeText } from "./AutomationDayPick";
import { LoopChip, usePickJump } from "./AutomationsDay";
import { OpenGraphs } from "./OpenGraphs";
import { automationHref } from "./automationsModels";

/* --- the header ----------------------------------------------------------------------------- */

const PAGE_HELP = help("Automations positions", [
  ["Paper only", TESTED_STATUS["automations"]!.words],
  ["What is here", "Every trade the automations hold now, from the minute it opens until it closes or expires."],
]);

export function AutomationsPositionsHead() {
  return (
    <>
      <span className="pf-plain">
        <CardHelpButton cardTitle="Automations positions" help={PAGE_HELP} />
      </span>
      <span className="chip">paper</span>
      <ExperimentalChip id="automations" />
      <div className="mf-controls ly-head">
        <LoopChip />
      </div>
    </>
  );
}

/* --- what is open --------------------------------------------------------------------------- */

const dollars = (v: number | null) => (v === null ? NR : `$${Math.round(v).toLocaleString("en-US")}`);
const when = (session: string, time: string | null) => `${shortDay(session)}${time === null ? "" : `, ${clock12(time)}`}`;

const TOTAL_HELP = help("Everything open", [
  ["Net", "What every open trade has made since it opened, less its entry fees and entry slippage. Closing costs are not known yet."],
  ["Since they opened", "The same before those entry costs. The today tab shows this one, from that day's prices only."],
  ["Most they can lose", "Every trade at its worst at once, at the price it opened."],
  [
    "A rolled trade",
    "Counts from its last roll: the long it kept, at its price then, and the new short. What came before is in closed trades.",
  ],
]);

/** What was paid or taken in, what it is worth, and the costs already spent, down to the net; the rows add up. */
function moneyRows(
  m: {
    entryValue: number | null;
    worth: number | null;
    since: number | null;
    entryFees: number | null;
    entrySlippage: number | null;
    net: number | null;
  },
  since: string,
  rolled: boolean,
): Row[] {
  return [
    {
      label: rolled ? "Value when it rolled" : (m.entryValue ?? -1) >= 0 ? "Taken in to open" : "Paid to open",
      value: <Cash v={m.entryValue} />,
    },
    { label: `${(m.worth ?? 1) < 0 ? "Cost to close" : "Worth"} now, at the middle price`, value: <Cash v={m.worth} /> },
    { label: since, value: <Cash v={m.since} />, total: true },
    { label: "Entry fees", value: <Cost v={m.entryFees} /> },
    { label: "Entry slippage", value: <Cost v={m.entrySlippage} /> },
    { label: "Net", value: <Cash v={m.net} />, total: true },
  ];
}

const LATE =
  "The time its own rule set has passed and it is still open. It closes or rolls once the loop is running and can price it; a roll also needs a new short it may sell.";

function TotalChips({ doc }: { doc: AutomationsOpen }) {
  const { total, expired, priced } = doc;
  const late = doc.trades.filter((t) => t.nextExit.overdue).length;
  return (
    <>
      {late > 0 ? (
        <span className="chip chip-warn" title={LATE}>
          {late} late to close or roll
        </span>
      ) : null}
      {expired.length > 0 ? (
        <WarnChip tone="plain" label={`${expired.length} expired, not counted`} title="Waiting for the settlement price">
          {expired.map((e, i) => (
            <p key={`${e.automation}${i}`}>
              {e.automation} expired {shortDay(e.expiration)}.
            </p>
          ))}
          <p>Each is booked when the official close posts, usually the next morning. Until then the today tab estimates it.</p>
        </WarnChip>
      ) : null}
      {total.unpriced > 0 ? (
        <WarnChip label={`${total.unpriced} not priced, not counted`} title="No price recorded yet">
          <p>The money here leaves {total.unpriced === 1 ? "it" : "them"} out. What the trades can lose counts every one.</p>
        </WarnChip>
      ) : null}
      {total.rolled > 0 ? (
        <span className="chip" title="A rolled trade counts from its last roll. What it made before that is in closed trades.">
          {total.rolled} rolled
        </span>
      ) : null}
      {priced !== null && priced.older > 0 ? (
        <span className="chip chip-warn" title="Their last price is well behind the newest one. Each says when it was priced.">
          {priced.older} on an older price
        </span>
      ) : null}
      {priced === null ? null : (
        <span className="chip" title="The last minute the loop recorded prices.">
          priced{" "}
          {priced.session === doc.today ? (priced.time === null ? "today" : clock12(priced.time)) : when(priced.session, priced.time)}
        </span>
      )}
    </>
  );
}

const NEXT_LABEL = { close: "Next to close", roll: "Next to roll", settle: "Next to expire" } as const;

function NothingOpen({ doc }: { doc: AutomationsOpen }) {
  const day = useAutomationsDay(null).data;
  const next = day?.ok ? nextUp(day) : null;
  const may = next?.list.items.filter((i) => i.kind === "due" && i.full !== true) ?? [];
  const first = may.find((i) => i.time !== null)?.time;
  return (
    <Card
      title="Everything open"
      collapseKey="automations-open-total"
      className="ad-card lv-12"
      help={TOTAL_HELP}
      warnings={<TotalChips doc={doc} />}
    >
      <Lead value="none" unit="open now">
        {next === null || may.length === 0
          ? doc.expired.length > 0
            ? "only expired trades, waiting to settle"
            : "nothing is held"
          : `${plural(may.length, "automation")} may enter ${next.today ? "later today" : `on ${shortDay(next.list.session)}`}${first ? `, the first at ${clock12(first)}` : ""}`}
      </Lead>
      <p className="ao-none">A trade shows here from the minute it opens until it closes or expires.</p>
      <Foot>
        <More to="/automations/summary">What happens next</More>
        <More to="/automations/history">Closed trades</More>
      </Foot>
    </Card>
  );
}

function TotalCard({ doc }: { doc: AutomationsOpen }) {
  const { total } = doc;
  // One past its time is late, not next.
  const first = doc.trades.find((t) => !t.nextExit.overdue);
  const counted = total.open - total.unpriced;
  return (
    <Card
      title="Everything open"
      collapseKey="automations-open-total"
      className="ad-card lv-12"
      help={TOTAL_HELP}
      warnings={<TotalChips doc={doc} />}
    >
      <div className="ao-two">
        <div>
          <Lead value={<Cash v={total.net} />} unit="net, if all closed now">
            {plural(counted, "trade")} at the middle price, after entry costs
          </Lead>
          <dl className="ao-facts">
            <div>
              <dt>Most they can lose</dt>
              <dd>{dollars(total.maxLoss)}</dd>
              <dd>every trade at its worst</dd>
            </div>
            {first === undefined ? null : (
              <div>
                <dt>{NEXT_LABEL[first.nextExit.how]}</dt>
                <dd>{shortDay(first.nextExit.session)}</dd>
                <dd>
                  {first.automation}, {clock12(first.nextExit.time)}
                </dd>
              </div>
            )}
          </dl>
        </div>
        <Rows rows={moneyRows(total, "Since they opened", false)} />
      </div>
      <Foot>
        <More to="/automations/summary">Today</More>
        <More to="/automations/history">Closed trades</More>
      </Foot>
    </Card>
  );
}

/* --- each price against its strikes --------------------------------------------------------- */

const LIST_HELP = help("Open trades", [
  ["The line", "Trades on the same symbol share one scale, so the price lines up from row to row. Gold marks are strikes sold."],
  ["Nearest sold", "How far the price is from the closest strike it sold, in percent of the price. Past it ends nothing by itself."],
  ["Closes", "The day its own dated rule acts. A profit target, a stop or an event can end it sooner."],
  ["Net now", "After entry fees and entry slippage, before the cost of closing."],
]);

function Ruler({ t, scale, price }: { t: AutomationOpenTrade; scale: Scale | undefined; price: number | null }) {
  const words = strikeWords(t.legs);
  const strikes = t.legs.flatMap((l) => (l.strike === null ? [] : [{ at: l.strike, sold: (l.side ?? 0) < 0 }]));
  if (scale === undefined || strikes.length === 0) return <span className="ao-strikes">{words}</span>;
  const at = (v: number) => `${toPlace(v, scale).toFixed(2)}%`;
  const lo = Math.min(...strikes.map((s) => s.at));
  const hi = Math.max(...strikes.map((s) => s.at));
  const sold = new Set(strikes.filter((s) => s.sold).map((s) => s.at));
  const bought = new Set(strikes.filter((s) => !s.sold && !sold.has(s.at)).map((s) => s.at));
  const said = `${words}; ${t.symbol} ${price === null ? "has no price" : `is at ${fmtGrouped(price)}`}`;
  return (
    <span className="ao-strikes">
      <span className="ao-ruler" role="img" aria-label={said} title={said}>
        <i className="ao-span" style={{ left: at(lo), width: `${(toPlace(hi, scale) - toPlace(lo, scale)).toFixed(2)}%` }} />
        {[...sold].map((k) => (
          <i key={`s${k}`} className="ao-sold" style={{ left: at(k) }} />
        ))}
        {[...bought].map((k) => (
          <i key={`b${k}`} className="ao-bought" style={{ left: at(k) }} />
        ))}
        {t.entrySpot === null ? null : <i className="ao-was" style={{ left: at(t.entrySpot) }} />}
        {price === null ? null : <i className="ao-now" style={{ left: at(price) }} />}
      </span>
      <small>{words}</small>
    </span>
  );
}

/** When an older mark is from: its time in the session the newest is from, else its day. */
const pricedAt = (m: { session: string; time: string | null }, doc: AutomationsOpen) =>
  m.session === doc.priced?.session && m.time !== null ? clock12(m.time) : shortDay(m.session);

const HOW = { close: null, roll: "rolls", settle: "expires" } as const;

function TradeRow({
  t,
  doc,
  scale,
  on,
  onPick,
}: {
  t: AutomationOpenTrade;
  doc: AutomationsOpen;
  scale: Scale | undefined;
  on: boolean;
  onPick: () => void;
}) {
  const how = HOW[t.nextExit.how];
  const opened = t.entrySession === doc.today ? "today" : shortDay(t.entrySession);
  return (
    <li className={on ? "is-on" : undefined}>
      <button type="button" className="pk-row" aria-pressed={on} onClick={onPick}>
        <span className="ao-name">
          <b>{t.automation}</b>
          <small>
            {t.symbol}, {t.rolled ? "rolled" : "opened"} {opened}
          </small>
        </span>
        <Ruler t={t} scale={scale} price={doc.prices[t.symbol]?.spot ?? null} />
        <span className={t.near?.past ? "ao-near is-past" : "ao-near"}>{nearWords(t)}</span>
        <span className="ao-when">
          <em>{how ?? "closes"} </em>
          {shortDay(t.nextExit.session)}
          {how === null ? null : <small>{how}</small>}
        </span>
        <b>
          <Cash v={t.net} />
          {t.mark?.older ? <small>priced {pricedAt(t.mark, doc)}</small> : null}
        </b>
      </button>
    </li>
  );
}

function ListCard({
  doc,
  trades,
  picked,
  auto,
  order,
  onPick,
}: {
  doc: AutomationsOpen;
  trades: AutomationOpenTrade[];
  picked: string;
  auto: string | null;
  order: Order;
  onPick: (id: string) => void;
}) {
  const { set } = useParamState();
  const scales = priceScales(doc);
  const past = trades.filter((t) => t.near?.past).length;
  const unknown = trades.filter(unplaced).length;
  const anyBought = trades.some((t) =>
    t.legs.some((l) => (l.side ?? 0) > 0 && !t.legs.some((s) => (s.side ?? 0) < 0 && s.strike === l.strike)),
  );
  return (
    <Card
      title="Open trades"
      collapseKey="automations-open-list"
      className="ad-card pk-names"
      help={LIST_HELP}
      warnings={
        <>
          {unknown > 0 ? (
            <span
              className="chip chip-warn"
              title="Their symbol has no recorded price yet, so how near a sold strike they are is not known."
            >
              {unknown} with no price to place
            </span>
          ) : null}
          {past > 0 ? (
            <span className="chip chip-warn" title="The price has gone beyond a strike it sold. That alone ends nothing; its rules decide.">
              {past} past a sold strike
            </span>
          ) : unknown > 0 ? null : (
            <span className="chip" title="No price has gone beyond a strike these trades sold.">
              none past a sold strike
            </span>
          )}
        </>
      }
    >
      <div className="pk-controls ao-controls">
        <select
          className="pk-sort"
          aria-label="Automation"
          value={auto ?? ""}
          onChange={(e) => set({ auto: e.target.value || null, trade: null })}
        >
          <option value="">every automation</option>
          {[...doc.byAutomation]
            .sort((a, b) => a.name.localeCompare(b.name))
            .map((a) => (
              <option key={a.name} value={a.name}>
                {a.name} ({a.open})
              </option>
            ))}
        </select>
        <select
          className="pk-sort"
          aria-label="Order"
          value={order}
          onChange={(e) => set("order", e.target.value === "soonest" ? null : e.target.value)}
        >
          {ORDERS.map((o) => (
            <option key={o.id} value={o.id}>
              {o.label}
            </option>
          ))}
        </select>
      </div>
      <div className="pk-list ao-list">
        <div className="pk-row pk-row-head" aria-hidden="true">
          <span>Trade</span>
          <span>Its strikes and the price</span>
          <span>Nearest sold</span>
          <span>Closes</span>
          <span>Net now</span>
        </div>
        <ul>
          {trades.map((t) => (
            <TradeRow
              key={t.positionId}
              t={t}
              doc={doc}
              scale={scales[t.symbol]}
              on={t.positionId === picked}
              onPick={() => onPick(t.positionId)}
            />
          ))}
        </ul>
      </div>
      <Legend
        items={[
          ["ao-key is-sold", "sold"],
          ...(anyBought ? [["ao-key is-bought", "bought"] as [string, string]] : []),
          ["ao-key is-now", "price now"],
          ["ao-key is-was", "price at entry"],
        ]}
      />
      <Foot>
        <More to="/automations/decisions">Why others did not enter</More>
      </Foot>
    </Card>
  );
}

/* --- the picked trade ----------------------------------------------------------------------- */

const PICK_HELP = help("One trade", [
  ["The graphs", "Both come from the prices the loop recorded while it held the trade, one day after another with the nights left out."],
  ["Best and worst", "The highest and lowest net at any recorded price, after entry costs."],
  ["Target and stop", "Each is a move since it opened, before entry costs. A roll starts the count again."],
  ["Most it can lose", "At the price it opened, before costs."],
]);

const DATED = { close: "Its rule closes it", roll: "Its rule rolls the short", settle: "It expires" } as const;

function endRows(t: AutomationOpenTrade): Row[] {
  return [
    { label: DATED[t.nextExit.how], value: when(t.nextExit.session, t.nextExit.time) },
    ...t.ends.map((e): Row =>
      e.kind === "other"
        ? { label: e.label, value: e.said }
        : {
            label: `${e.kind === "target" ? "Profit target" : "Stop"}${e.basis === null ? "" : `, ${e.basis}`}`,
            value: e.at === null ? "none set" : <Cash v={e.at} />,
          },
    ),
    { label: "Most it can lose", value: dollars(t.maxLoss) },
  ];
}

function PickCard({ t, doc }: { t: AutomationOpenTrade; doc: AutomationsOpen }) {
  const price = doc.prices[t.symbol]?.spot ?? null;
  const day = t.entrySession === doc.today ? "today" : shortDay(t.entrySession);
  return (
    <Card
      title={t.automation}
      collapseKey="automations-open-pick"
      className="ad-card pk-trade"
      help={PICK_HELP}
      warnings={
        <>
          {t.closing ? (
            <span className="chip chip-warn" title="A person asked for it to close. The loop closes it at its next price.">
              closing, asked for by hand
            </span>
          ) : null}
          {t.nextExit.overdue ? (
            <span className="chip chip-warn" title={LATE}>
              late to {t.nextExit.how === "roll" ? "roll" : "close"}
            </span>
          ) : null}
          {t.mark?.older ? (
            <span className="chip chip-warn" title="Its last recorded price. The newest of the other trades is well after it.">
              priced {t.mark.session === doc.today ? pricedAt(t.mark, doc) : when(t.mark.session, t.mark.time)}
            </span>
          ) : null}
          <span
            className="chip"
            title={`${t.entryTime === null ? "" : `${clock12(t.entryTime)}, `}with ${t.symbol} at ${t.entrySpot === null ? "n/r" : fmtGrouped(t.entrySpot)}.${t.rolled ? " The long was kept and a new short sold." : ""}`}
          >
            {t.rolled ? "rolled" : "opened"} {day}
          </span>
        </>
      }
    >
      <div className="pk-two">
        <Lead value={<Cash v={t.net} />} unit="net now">
          {t.best === null || t.worst === null ? (
            "no price recorded yet"
          ) : (
            <>
              best <Cash v={t.best} />, worst <Cash v={t.worst} />
            </>
          )}
        </Lead>
        {t.near === null || price === null ? null : (
          <Lead value={`${Math.abs(t.near.pct).toFixed(1)}%`} unit={sidePhrase(t.near)}>
            {t.symbol} {fmtGrouped(price)}, the {t.near.right === "P" ? "put" : "call"} is {strikeText(t.near.strike)}
          </Lead>
        )}
      </div>
      <OpenGraphs t={t} />
      <section className="ad-trade">
        <h4>What it holds</h4>
        <Legs v={t} />
      </section>
      <section className="ad-trade">
        <h4>If it closed now</h4>
        <Rows rows={moneyRows({ ...t, worth: t.mark?.value ?? null }, t.rolled ? "Since it rolled" : "Since it opened", t.rolled)} />
      </section>
      <section className="ad-trade">
        <h4>What would end it</h4>
        <Rows rows={endRows(t)} />
      </section>
      <Foot>
        <More to={automationHref(t.automation)}>Its page</More>
        <More to={`/automations/groups?group=${encodeURIComponent(t.group ?? "_none")}&automation=${encodeURIComponent(t.automation)}`}>
          Its group
        </More>
      </Foot>
    </Card>
  );
}

/* --- what they can lose --------------------------------------------------------------------- */

interface RiskRow extends AutomationOpenShare {
  id: string;
  title: string;
  href?: string;
  note: string;
}

function RiskList({ rows, head }: { rows: RiskRow[]; head: string }) {
  const most = Math.max(1, ...rows.map((r) => r.maxLoss ?? 0));
  return (
    <div className="ao-risks">
      <div className="ao-risk ao-risk-head" aria-hidden="true">
        <span>{head}</span>
        <span />
        <span>Can lose</span>
        <span>Net now</span>
      </div>
      <ul>
        {rows.map((r) => (
          <li key={r.id} className="ao-risk">
            <span className="ao-name">
              {r.href === undefined ? <b>{r.title}</b> : <Link to={r.href}>{r.title}</Link>}
              <small>
                {r.note}
                {r.unpriced > 0 ? `, ${r.unpriced} not priced` : ""}
              </small>
            </span>
            <span className="ep-bar" aria-hidden="true">
              <i style={{ width: `${((100 * (r.maxLoss ?? 0)) / most).toFixed(1)}%` }} />
            </span>
            <span className="ad-n">{dollars(r.maxLoss)}</span>
            <b>
              <Cash v={r.net} />
            </b>
          </li>
        ))}
      </ul>
    </div>
  );
}

function ByAutomation({ doc }: { doc: AutomationsOpen }) {
  const top = doc.byAutomation[0]!;
  const all = doc.total.maxLoss;
  const share = all === null || all <= 0 || top.maxLoss === null ? null : (100 * top.maxLoss) / all;
  return (
    <Card
      title="Most they can lose, by automation"
      collapseKey="automations-open-risk"
      className="ad-card pk-dropped"
      help={help("By automation", [
        ["Can lose", "The most each automation's open trades can lose, added trade by trade, at the prices they opened."],
      ])}
    >
      <Lead value={share === null ? NR : `${share.toFixed(0)}%`} unit={`of it is in ${top.name}`}>
        {dollars(top.maxLoss)} of {dollars(all)}
      </Lead>
      <RiskList
        head="Automation"
        rows={doc.byAutomation.map((a) => ({
          ...a,
          id: a.name,
          title: a.name,
          href: automationHref(a.name),
          note: a.maxOpen === null ? `${a.open} open` : `${a.open} of ${a.maxOpen} it may hold`,
        }))}
      />
      <Foot>
        <More to="/automations/groups">Groups and budgets</More>
      </Foot>
    </Card>
  );
}

function ByDay({ doc }: { doc: AutomationsOpen }) {
  const { week, total } = doc;
  const closes = doc.byDay.every((d) => d.hows.every((h) => h === "close"));
  return (
    <Card
      title={`Most they can lose, by ${closes ? "closing day" : "the day it ends"}`}
      collapseKey="automations-open-days"
      className="ad-card lv-12"
      help={help("By day", [
        ["The day", "When each trade's own dated rule closes it or rolls its short, or when it expires."],
        ["Sooner", "A profit target, a stop or an event can end one before its day."],
      ])}
    >
      <Lead value={`${week.open} of ${total.open}`} unit={`${comesDue(week.hows)} ${week.next ? "next" : "this"} week`}>
        {week.open === 0 ? "the first is after that" : <>{dollars(week.maxLoss)} of what they can lose</>}
      </Lead>
      <RiskList
        head={closes ? "Closes" : "Day"}
        rows={doc.byDay.map((d) => ({
          ...d,
          id: d.session,
          title: ended(d.session),
          note: `${d.automations.join(", ")}${d.hows.every((h) => h === "close") ? "" : `: ${comesDue(d.hows, d.open)}`}`,
        }))}
      />
      <Foot>
        <More to="/automations/summary">What happens next</More>
      </Foot>
    </Card>
  );
}

/* --- the page ------------------------------------------------------------------------------- */

export function AutomationsOpenView() {
  const q = useAutomationsOpen();
  if (q.data === undefined)
    return (
      <Layout>
        {q.isError ? (
          <Empty title="The open trades could not be read">The console did not answer. It tries again by itself.</Empty>
        ) : (
          <CardWait shape="page" />
        )}
      </Layout>
    );
  return <OpenView doc={q.data} />;
}

/** The page drawn from the module's document. */
export function OpenView({ doc }: { doc: AutomationsOpen }) {
  const { params, set } = useParamState();
  const jump = usePickJump();
  if (!doc.ok)
    return (
      <Layout>
        <WarnChip tone="bad" label="the open trades could not be read" title="The automations module did not answer" initiallyOpen>
          <p>{doc.error ?? "It gave no reason."}</p>
        </WarnChip>
      </Layout>
    );
  // An automation that holds nothing any more is no filter.
  const asked = params.get("auto");
  const auto = doc.byAutomation.some((a) => a.name === asked) ? asked : null;
  const order = ORDERS.find((o) => o.id === params.get("order"))?.id ?? "soonest";
  const trades = ordered(
    doc.trades.filter((t) => auto === null || t.automation === auto),
    order,
  );
  const picked = trades.find((t) => t.positionId === params.get("trade")) ?? trades[0];
  return (
    <Layout>
      <div className="ad-layout ao-layout">
        <Section concept="stand" tag={null} question="What is open, and what is it worth now?">
          {picked === undefined ? <NothingOpen doc={doc} /> : <TotalCard doc={doc} />}
        </Section>
        {picked === undefined ? null : (
          <>
            <Section concept="live" tag={null} question="Where is each price against its strikes?">
              <ListCard
                doc={doc}
                trades={trades}
                picked={picked.positionId}
                auto={auto}
                order={order}
                onPick={(id) => {
                  set("trade", id);
                  jump();
                }}
              />
              <PickCard t={picked} doc={doc} />
              <ByAutomation doc={doc} />
            </Section>
            <Section concept="add" tag={null} question="When does each one end?">
              <ByDay doc={doc} />
            </Section>
          </>
        )}
      </div>
    </Layout>
  );
}

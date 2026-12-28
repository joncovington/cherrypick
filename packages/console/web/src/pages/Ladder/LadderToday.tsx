/**
 * The ladder's today tab: one session, paper or live. Paper opens with every arm on one line, then the open
 * lots, price and next buys of the arm picked (live's paper twin until one is). Live opens with what the
 * session did and whether live is ready, then the same two cards, then live beside its twin.
 *
 * Every figure but the "Ready and armed" card belongs to the session shown (`cli day`), so a past day holds
 * the lots, marks and total it had then. That card is about now, and says so on a past day. Read only:
 * arming stays on the Live page.
 */
import { useId, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import type {
  BridgedResult,
  LadderDay,
  LadderDayArm,
  LadderDayBook,
  LadderDayFill,
  LadderDayFund,
  LadderDayLimits,
  LadderDayOpenLot,
  LadderDayStep,
  LadderLiveDay,
  LadderLivePayload,
  LadderLiveStatus,
  TradingMode,
} from "@console/shared";
import { useLadder, useLadderDay, useLadderLive, useLadderLiveDay, useLadderLiveStatus } from "../../lib/api";
import { clock12 } from "../../lib/earningsToday";
import { etTimeOfDay, etToday } from "../../lib/etTime";
import { plural } from "../../lib/format";
import { armWords, byArmOrder, skipChip } from "../../lib/ladderWords";
import { Card } from "../../components/DataTable";
import { CardHelpButton } from "../../components/CardHelp";
import { CardWait } from "../../components/CardWait";
import { ModalShell } from "../../components/ModalShell";
import { ModeToggle } from "../../components/ModeToggle";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { fmtUsdPlain } from "../../components/summary/kit";
import { Lead } from "../Live/PortfolioCards";
import { NR, Rows, help, shortDay, type Row } from "../Earnings/EarningsParts";
import { Cash, Fig, Foot, More, dayLabel } from "../Meic/SummarySlide";
import { DayCalendar, DayStepper, useDayParam } from "./LadderDay";
import { LotRows, NextBuys, PriceChart } from "./LadderParts";
import { armedWords, blockWords, focalArm, gateState, isSelfDisarm, sharedGaps, standingSince } from "./ladderDayWords";

const p2 = (v: number) => v.toFixed(2);
/** "today" while the session shown is today's, else its date. */
const onDay = (date: string) => (date === etToday() ? "today" : `on ${shortDay(date)}`);

const priceAsk = (date: string) => `Where ${date === etToday() ? "is" : "was"} the price, and where would it buy next?`;

/* ---------------------------------------------------------------- the header */

const PAGE_HELP = help("Ladder today", [
  [
    "One session",
    "Every figure belongs to the session named in the header. The arrows step through the sessions, and the date opens a calendar.",
  ],
  [
    "Paper and Live",
    "Paper is the practice record of every arm. Live is the real account, which follows one arm's rule. The two are never added together.",
  ],
  ["No stop", "A lot is sold only at its sell price. A lot that keeps falling is kept."],
]);

/** The red chip only on the module's own word that orders are real; a status that did not answer says so. */
function LiveChips({ status }: { status: LadderLiveStatus | undefined }) {
  if (status === undefined) return null;
  const mode = status.ok ? status.mode : null;
  return (
    <>
      {mode === "live" ? (
        <span className="chip chip-bad">live, real money</span>
      ) : mode === "dry-run" ? (
        <WarnChip label="live, practice run" title="No order is sent">
          <p>The live loop reads the account and writes down the orders it would send. It sends none.</p>
        </WarnChip>
      ) : (
        <WarnChip label="live, state unknown" title="The status could not be read">
          <p>Whether the live loop sends orders is not known. {status.error}</p>
        </WarnChip>
      )}
      {status.account !== null && <span className="chip">{status.account}</span>}
    </>
  );
}

/** The tab's header beside its title: the ledger, the session and what the rule's own test said. */
export function LadderTodayHead({ mode, onMode, arm }: { mode: TradingMode; onMode: (m: TradingMode) => void; arm: string | null }) {
  const date = useDayParam();
  return (
    <>
      <span className="pf-plain">
        <CardHelpButton cardTitle="Ladder today" help={PAGE_HELP} />
      </span>
      <ModeToggle mode={mode} onChange={onMode} underlined />
      <div className="mf-controls ly-head">
        {mode === "live" ? <LiveStepper date={date} /> : <PaperStepper date={date} arm={arm} />}
        {mode === "live" ? <LiveHeadChips /> : <PaperHeadChips />}
        <WarnChip label="history test failed" title="Not a tested edge">
          <p>The rule was judged on years of past prices and failed. No lot has a stop. Nothing here says it has an edge.</p>
        </WarnChip>
      </div>
    </>
  );
}

function PaperStepper({ date, arm }: { date: string | null; arm: string | null }) {
  const day = useLadderDay(date).data?.data ?? null;
  if (day === null) return null;
  const shown = focalArm(day, arm)?.arm ?? null;
  return (
    <DayStepper
      sessions={day.sessions}
      date={day.date}
      calendar={(close) => <DayCalendar arm={shown} date={day.date} latest={day.sessions.latest} close={close} />}
    />
  );
}

function LiveStepper({ date }: { date: string | null }) {
  const day = useLadderLiveDay(date).data?.data ?? null;
  if (day === null) return null;
  return (
    <DayStepper
      sessions={day.sessions}
      date={day.date}
      calendar={(close) => <DayCalendar arm={day.arm} date={day.date} latest={day.sessions.latest} close={close} mode="live" />}
    />
  );
}

/** Whether the paper loop should be running and is not: a weekday, inside its hours, no tick for five minutes. */
export function loopQuiet(ageSeconds: number | null, hours: { start: string; end: string }, now: number = Date.now()): boolean {
  const weekday = new Date(`${etToday(new Date(now))}T12:00:00Z`).getUTCDay() % 6 !== 0;
  const t = etTimeOfDay(now).slice(0, 5);
  // The first five minutes have no tick to miss yet.
  const from = etTimeOfDay(now - 300_000).slice(0, 5);
  return weekday && from >= hours.start && t < hours.end && (ageSeconds === null || ageSeconds >= 300);
}

function PaperHeadChips() {
  const tick = useLadder().data;
  const hours = useLadderDay(useDayParam()).data?.data?.hours;
  const age = tick?.lastIteration?.ageSeconds ?? null;
  return (
    <>
      <span className="chip">paper</span>
      {tick !== undefined && hours !== undefined && loopQuiet(age, hours) && (
        <WarnChip label="loop not running" title="The paper loop">
          <p>It last ran {age === null ? "never" : agoWords(age)}. It buys and sells nothing until it runs again.</p>
        </WarnChip>
      )}
    </>
  );
}

function LiveHeadChips() {
  return <LiveChips status={useLadderLiveStatus().data} />;
}

/* ---------------------------------------------------------------- open lots */

const LOTS_HELP = help("What is open, and what it is worth", [
  [
    "At the bid",
    "What the open lots would sell for at the last bid the paper loop recorded that session, less what they cost, before any fee.",
  ],
  [
    "Total, sold and open",
    "The net of every lot sold so far, plus the open lots at the bid, less the fees on them: what buying and selling them costs by the fee schedule. The rows add up to the cent.",
  ],
  ["n/r", "The fund had no bid recorded that session, so its lot has no worth and neither has the total. It is never counted as zero."],
  ["To its sale", "How far the bid must rise to reach the lot's sell price."],
]);

function bookRows(b: LadderDayBook): Row[] {
  return [
    { label: b.sold === 0 ? "No lot sold yet" : `Net of all ${plural(b.sold, "lot")} sold`, value: <Cash v={b.sold_net} /> },
    { label: "Open lots at the bid", value: <Cash v={b.mark} /> },
    { label: "Fees on the open lots, estimated", value: <Cash v={b.open_fees} /> },
    { label: "Total, sold and open", value: <Cash v={b.total} />, total: true },
  ];
}

/** Whether no fund can take another lot until one sells. */
export function atCap(steps: Record<string, LadderDayStep[]>): boolean {
  const first = Object.values(steps).map((s) => s[0]?.waits ?? "");
  return first.length > 0 && first.every((w) => /_cap_full$|^dollar_ceiling$/.test(w));
}

function LotsCard({
  title,
  book,
  lots,
  limits,
  date,
  bidAt,
  latest,
  steps,
}: {
  title: string;
  book: LadderDayBook;
  lots: readonly LadderDayOpenLot[];
  /** Today's limits; null on a past day, which may have had others. */
  limits: LadderDayLimits | null;
  date: string;
  bidAt: string | null;
  /** Whether this is the newest session on record: over a weekend, still what is held now. */
  latest: boolean;
  /** Per fund, the next buys: "at its cap" is every fund's first one waiting on a full limit. */
  steps: Record<string, LadderDayStep[]>;
}) {
  const cost = fmtUsdPlain(-book.open_value);
  const held =
    limits === null
      ? `${plural(book.open, "lot")}, ${cost} held.`
      : `${book.open} of ${plural(limits.lots, "lot")}, ${limits.dollars === null ? cost : `${cost} of $${limits.dollars.toLocaleString("en-US")}`} held.`;
  const full = limits !== null && book.open > 0 && atCap(steps);
  return (
    <Card
      title={title}
      collapseKey="ladder-today-lots"
      className="lv-12 pf-cq"
      help={LOTS_HELP}
      warnings={
        <>
          {book.unmarked > 0 && (
            <WarnChip label={`${plural(book.unmarked, "lot")} n/r`} title="No price">
              <p>
                {plural(book.unmarked, "lot")} of {book.open} has no bid recorded this session, so the open lots and the total are n/r.
              </p>
            </WarnChip>
          )}
          {full && (
            <WarnChip label="at its cap" title="No room for another lot">
              <p>Another lot would break a limit, so no buy rests until one sells.</p>
            </WarnChip>
          )}
        </>
      }
    >
      <div className="mt-net">
        {book.open === 0 ? (
          <div className="ey-none">
            <b>{latest ? "No lot is open" : "No lot was open"}</b>
            <p>{limits === null ? "Nothing was held at the close." : `There is room for ${plural(limits.lots, "lot")}.`}</p>
          </div>
        ) : (
          <Lead value={<Cash v={book.mark} />} unit="open lots at the bid">
            {held}
            {bidAt === null ? " No bid recorded." : ` Bid at ${clock12(bidAt)}, before fees.`}
          </Lead>
        )}
        <Rows rows={bookRows(book)} />
      </div>
      {lots.length > 0 && <LotRows lots={lots} day={date} />}
      <Foot>
        <More to="/ladder/positions">Open lots</More>
        <More to="/ladder/history" n={book.sold}>
          Every sold lot
        </More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- price and next buys */

const PRICE_HELP = help("The price, and where the next lots buy", [
  [
    "The line",
    "The middle of bid and ask every five minutes, as the paper loop recorded it. Live keeps no prices of its own, so both views read these.",
  ],
  [
    "Next buys",
    "Each step is 7% under the one before. The first is priced from the last close, or from the last lot bought for the arm that works that way.",
  ],
  ["Waits for a sale", "The lots before that step would fill the limit. The step buys only once a lot has sold."],
  ["Resting", "In Live, a buy at that price is waiting at the broker."],
]);

interface Ahead {
  date: string;
  half_day: boolean;
  steps: Record<string, LadderDayStep[]>;
}

function noStep(next: Ahead | null, why: string | null): string {
  if (why !== null) return why;
  return next === null ? "No buy step: no close to price one from." : "No buy step yet: that close has not posted.";
}

function PriceCard({
  hours,
  funds,
  fills,
  lots,
  steps,
  next,
  gaps,
  held,
  latest,
  why = null,
}: {
  hours: { start: string; end: string };
  funds: Array<[string, LadderDayFund]>;
  fills: readonly LadderDayFill[];
  lots: readonly LadderDayOpenLot[];
  steps: Record<string, LadderDayStep[]>;
  /** The next session's steps, once this one is over and its close has posted. */
  next: Ahead | null;
  gaps: string[];
  /** What held buys back this session, other than a full cap. */
  held: string[];
  /** Only the newest session's steps say what they wait for: the limits are today's, and an older one may
   *  have had others. */
  latest: boolean;
  /** Why there is no step at all, where the arm's rule says. */
  why?: string | null;
}) {
  return (
    <Card
      title="Price against the ladder"
      collapseKey="ladder-today-price"
      className="lv-12 pf-cq"
      help={PRICE_HELP}
      warnings={
        <>
          {held.length > 0 && (
            <WarnChip label="buys held back" title="What stopped buys this session">
              {held.map((h) => (
                <p key={h}>{h}</p>
              ))}
            </WarnChip>
          )}
          {gaps.length > 0 && (
            <WarnChip label="quotes missing" title="No quotes recorded">
              {gaps.map((g) => (
                <p key={g}>{g}</p>
              ))}
            </WarnChip>
          )}
          <WarnChip tone="plain" label="paper loop's quotes" title="Where the prices come from">
            <p>Prices the paper loop recorded, one a minute.</p>
          </WarnChip>
        </>
      }
    >
      <div className="ly-funds">
        {funds.map(([symbol, fund]) => {
          const listed = (next === null ? steps : next.steps)[symbol] ?? [];
          const shown = latest ? listed : listed.map((s) => ({ ...s, waits: null }));
          return (
            <PriceChart
              key={symbol}
              symbol={symbol}
              hours={hours}
              fund={fund}
              fills={fills.filter((f) => f.symbol === symbol)}
              targets={lots.flatMap((l) => (l.symbol === symbol && l.target !== null ? [l.target] : []))}
              next={next === null ? (shown[0]?.price ?? null) : null}
            >
              <NextBuys
                steps={shown}
                bid={fund.last_bid}
                head={next === null ? "Next buys" : `Next buys, ${dayLabel(next.date)}${next.half_day ? ", a half day" : ""}`}
                none={noStep(next, why)}
              />
            </PriceChart>
          );
        })}
        {funds.length === 0 && <p className="muted">No price was recorded this session.</p>}
      </div>
    </Card>
  );
}

/** The next session's steps, only once this session is over: until then its own steps still buy. */
export function stepsAhead<T extends { date: string }>(
  day: { date: string; hours?: { end: string } },
  next: T | null | undefined,
  now: number = Date.now(),
): T | null {
  if (next == null) return null;
  const today = etToday(new Date(now));
  const over = day.date < today || (day.date === today && etTimeOfDay(now).slice(0, 5) >= (day.hours?.end ?? "20:00"));
  return over ? next : null;
}

const lastBidAt = (funds: Record<string, LadderDayFund>, symbols: readonly string[]): string | null =>
  symbols
    .map((s) => funds[s]?.last_at ?? null)
    .filter((t): t is string => t !== null)
    .sort()
    .at(-1) ?? null;

const span = (g: { start: string; end: string }) => `${clock12(g.start)} to ${clock12(g.end)}`;

/* ---------------------------------------------------------------- paper */

const ARMS_HELP = help("What each arm did", [
  [
    "The rows",
    "The lots each arm bought and sold this session, and the net of the ones it sold, after fees. Press an arm to read its lots and prices below.",
  ],
  ["Never added together", "The arms trade the same prices with their own money, so one fill can be in several of them."],
  ["No buy", "A chip names the fund and what kept the arm from buying a step the price reached."],
]);

/** Lots that filled together: "6 SEMX at 37.20", "12 SEMX in 2 lots at 37.20". */
function lotWords(symbol: string, price: number, shares: readonly number[]): string {
  const n = shares.reduce((a, b) => a + b, 0);
  return `${n} ${symbol}${shares.length > 1 ? ` in ${shares.length} lots` : ""} at ${p2(price)}`;
}

function boughtWords(day: LadderDay, arm: string): string {
  const buys = day.fills
    .filter((f) => f.side === "buy" && f.lots.some((l) => l.arm === arm))
    .map((f) =>
      lotWords(
        f.symbol,
        f.price,
        f.lots.filter((l) => l.arm === arm).map((l) => l.shares),
      ),
    );
  if (buys.length === 0) return "no buy";
  return buys.length <= 2 ? buys.join(", ") : `${buys.slice(0, 2).join(", ")} and ${buys.length - 2} more`;
}

function ArmsCard({ day, shown, onArm }: { day: LadderDay; shown: string | null; onArm: (arm: string) => void }) {
  const skips = (arm: string) => [...new Set(day.skipped.filter((s) => s.arms.includes(arm)).map((s) => skipChip(s.symbol, s.reason)))];
  return (
    <Card
      title={`Every arm ${onDay(day.date)}`}
      collapseKey="ladder-today-arms"
      className="lv-12 pf-cq"
      help={ARMS_HELP}
      warnings={
        <WarnChip tone="plain" label="never added together" title="The arms share fills">
          <p>One fill can be in several of them.</p>
        </WarnChip>
      }
    >
      <div className="ly-arms-cols" aria-hidden="true">
        <span>Arm</span>
        <span>Bought</span>
        <span>Lots sold</span>
        <span>Net of lots sold</span>
      </div>
      <ul className="ey-rows ly-arms">
        {byArmOrder(day.arms).map((a) => (
          <li key={a.arm} className={a.arm === shown ? "is-on" : undefined}>
            <span>
              <button type="button" aria-pressed={a.arm === shown} onClick={() => onArm(a.arm)}>
                {armWords(a.arm)}
              </button>
              {!a.enabled && <span className="chip">switched off</span>}
            </span>
            <span className="ly-bought">
              <span className="ey-n">{boughtWords(day, a.arm)}</span>
              {skips(a.arm).map((s) => (
                <span className="chip" key={s}>
                  {s}
                </span>
              ))}
            </span>
            <span className="ey-n">
              {a.sold}
              <em> sold</em>
            </span>
            <b className="ey-n">
              <Cash v={a.net_pnl} />
            </b>
          </li>
        ))}
      </ul>
      <Foot>
        <More to="/ladder/arms">Every arm</More>
        <More to="/ladder/decisions">Decisions</More>
        <More to="/ladder/performance">Performance</More>
      </Foot>
    </Card>
  );
}

const armFills = (day: LadderDay, arm: string) => day.fills.filter((f) => f.lots.some((l) => l.arm === arm));

/** The funds an arm buys or holds: the ones it has steps on, then any it traded this session or still holds. */
function armFunds(day: LadderDay, a: LadderDayArm): Array<[string, LadderDayFund]> {
  const mine = new Set([...Object.keys(a.steps), ...a.open_lots.map((l) => l.symbol), ...armFills(day, a.arm).map((f) => f.symbol)]);
  return Object.entries(day.funds).filter(([s]) => mine.has(s));
}

const isLatest = (day: { date: string; sessions: { latest: string | null } }) => day.date === day.sessions.latest;

function Unread({ error, what }: { error: string | null; what: string }) {
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">
      <WarnChip tone="bad" label={`${what} could not be read`} title="The ladder did not answer">
        <p>{error ?? "It gave no reason."}</p>
      </WarnChip>
    </div>
  );
}

/** Paper's session. `arm` null shows live's paper twin, else the arm live follows. */
export function LadderPaperToday({
  res,
  arm,
  onArm,
  absent = false,
}: {
  res: BridgedResult<LadderDay> | undefined;
  /** The paper loop has no ledger on this machine. */
  absent?: boolean;
  arm: string | null;
  onArm: (arm: string) => void;
}) {
  if (absent)
    return (
      <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">
        <div className="ey-none">
          <b>The ladder has not run on this machine</b>
          <p>Its record starts the first time the paper loop runs.</p>
        </div>
      </div>
    );
  if (res === undefined) return <CardWait shape="page" />;
  if (!res.ok || res.data === null) return <Unread error={res.error} what="the session" />;
  const day = res.data;
  const a = focalArm(day, arm);
  const ahead = stepsAhead(day, day.next_session);
  const funds = a === null ? [] : armFunds(day, a);
  const names = new Set(funds.map(([s]) => s));
  const gaps = sharedGaps(day)
    .filter((g) => g.funds.some((f) => names.has(f)))
    .map((g) => `${span(g.gap)}, ${g.funds.filter((f) => names.has(f)).join(" and ")}: no buy or sale could be checked.`);
  const word = day.date === etToday() ? "today" : "that day";
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">
      <Section concept="stand" tag={null} question={`What did each arm do ${word}?`}>
        <ArmsCard day={day} shown={a?.arm ?? null} onArm={onArm} />
      </Section>
      {a !== null && (
        <>
          <Section
            concept="live"
            tag={null}
            question={isLatest(day) ? "What is open, and what is it worth?" : "What was open, and what was it worth?"}
          >
            <LotsCard
              title={`Open lots, ${armWords(a.arm)}`}
              book={a.book}
              lots={a.open_lots}
              limits={isLatest(day) ? a.limits : null}
              date={day.date}
              bidAt={lastBidAt(
                day.funds,
                a.open_lots.map((l) => l.symbol),
              )}
              latest={isLatest(day)}
              steps={a.steps}
            />
          </Section>
          <Section concept="dir" tag={null} question={priceAsk(day.date)}>
            <PriceCard
              hours={day.hours}
              funds={funds}
              fills={armFills(day, a.arm)}
              lots={a.open_lots}
              steps={a.steps}
              next={ahead === null ? null : { ...ahead, steps: ahead.steps[a.arm] ?? {} }}
              gaps={gaps}
              held={[]}
              latest={isLatest(day)}
              why={
                !a.enabled
                  ? "This arm is switched off, so it buys nothing."
                  : a.once_done && ahead === null
                    ? "It has bought its one lot for the session."
                    : null
              }
            />
          </Section>
        </>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- live: the session */

const SESSION_HELP = help("What the session did", [
  ["Paid", "What the lots bought this session cost, before fees."],
  ["Net of lots sold", "What the lots sold this session made, after fees."],
  [
    "Open lots moved",
    "How much the lots still open changed in worth: from the last bid of the session before, or from the purchase for a lot bought this session. Before fees.",
  ],
]);

/** Whether the session was a practice run. The config says only what live does now, so an older session goes
 *  by its own record: it wrote down orders it would have sent, and sent none. */
export function wasPractice(day: LadderLiveDay): boolean {
  if (day.orders.length > 0 || day.fills.length > 0 || day.book.open > 0) return false;
  return day.intents.length > 0 || (day.dry_run && isLatest(day));
}

/** The session's lots in a sentence: "Bought 6 SEMX at 37.20, 10:12 AM." */
export function fillWords(day: LadderLiveDay): string {
  const say = (side: "buy" | "sell", verb: string): string | null => {
    const all = day.fills.filter((f) => f.side === side);
    if (all.length === 0) return null;
    const words = all.slice(0, 2).map((f) => {
      const lots = lotWords(
        f.symbol,
        f.price,
        f.lots.map((l) => l.shares),
      );
      return `${lots}${f.time === null ? "" : `, ${clock12(f.time)}`}`;
    });
    return `${verb} ${words.join("; ")}${all.length > 2 ? `; and ${all.length - 2} more` : ""}.`;
  };
  const said = [say("buy", "Bought"), say("sell", "Sold")].filter((s) => s !== null);
  if (said.length > 0) return said.join(" ");
  return wasPractice(day) ? "A practice run sends no order, so it buys and sells nothing." : "Nothing bought or sold.";
}

const stateWords = (o: LadderLiveDay["orders"][number]): string => {
  if (o.working === 1) return "waiting";
  if ((o.filled_shares ?? 0) >= o.shares) return o.fill_price === null ? "filled" : `filled at ${p2(o.fill_price)}`;
  if ((o.filled_shares ?? 0) > 0) return `${o.filled_shares} of ${o.shares} filled`;
  return o.state.toLowerCase().replace(/_/g, " ");
};

/** The session's orders, or in a practice run the ones it would have sent. */
function OrdersDialog({ day, onClose }: { day: LadderLiveDay; onClose: () => void }) {
  const id = useId();
  const would = day.intents.map((i) => ({
    key: `${i.client_id}${i.kind}`,
    time: i.from,
    what: `${i.kind === "place" ? "" : "Cancel "}${i.side === "buy" ? "Buy" : "Sell"} ${i.shares ?? "?"} ${i.symbol}${i.limit === null ? "" : ` at ${p2(i.limit)}`}`,
    end: i.validated === null ? "not checked" : i.validated ? "broker would accept" : "broker would refuse",
  }));
  const sent = day.orders.map((o) => ({
    key: o.client_id,
    time: o.placed_at === null ? null : o.placed_at.slice(0, 10) === day.date ? o.placed_at.slice(11, 16) : o.placed_at.slice(0, 10),
    what: `${o.side === "buy" ? "Buy" : "Sell"} ${o.shares} ${o.symbol} at ${p2(o.limit_price)}`,
    end: stateWords(o),
  }));
  const list = (rows: typeof sent) => (
    <ul className="ey-rows ly-orders">
      {rows.map((r) => (
        <li key={r.key}>
          <span className="ey-n muted">{r.time === null ? "n/r" : r.time.length === 5 ? clock12(r.time) : shortDay(r.time)}</span>
          <span className="ey-n">{r.what}</span>
          <span>{r.end}</span>
        </li>
      ))}
    </ul>
  );
  return (
    <ModalShell wrap="help-wrap" scrim="help-scrim" className="help-box" labelledBy={id} onClose={onClose}>
      <div className="help-head">
        <div>
          <div className="help-kick">Ladder · live</div>
          <h3 id={id} className="help-title">
            {sent.length === 0 && would.length > 0 ? "Orders it would have sent" : "Orders"}, {dayLabel(day.date)}
          </h3>
        </div>
        <button type="button" className="help-x" aria-label="Close" onClick={onClose}>
          ×
        </button>
      </div>
      <div className="help-body">
        {sent.length + would.length === 0 && <p>None on record for this session.</p>}
        {sent.length > 0 && list(sent)}
        {sent.length > 0 && would.length > 0 && <h4>Orders it would have sent, in a practice run</h4>}
        {would.length > 0 && list(would)}
      </div>
      <div className="help-foot">Esc closes</div>
    </ModalShell>
  );
}

function SessionCard({ day, status }: { day: LadderLiveDay; status: LadderLiveStatus | undefined }) {
  const [orders, setOrders] = useState(false);
  const n = day.net;
  const past = day.date !== etToday();
  const w = past ? "" : " today";
  const since = standingSince(status);
  const armed = day.armed.armed_at !== null || (since !== null && day.date >= since);
  // A standing arm shows only in the status: with that unread, a session with no arm of its own is unknown.
  const known = armed || status?.ok === true;
  // Today's arm is the next card's, but only this session's record says when and how it was ended.
  const endedToday = !past && day.armed.disarmed_at !== null && status?.armedToday !== true;
  return (
    <Card
      title="This session"
      collapseKey="ladder-today-session"
      className="fl-w6 pf-cq"
      help={SESSION_HELP}
      warnings={
        <>
          {day.alerts.length > 0 && (
            <WarnChip label={plural(day.alerts.length, "alert")} title="What the live loop reported">
              {day.alerts.map((a, i) => (
                <p key={`${a.reason}${i}`}>
                  {a.from === null ? "" : `${clock12(a.from)}: `}
                  {a.symbol === "-" ? "" : `${a.symbol}, `}
                  {a.reason}
                </p>
              ))}
            </WarnChip>
          )}
          {(past || endedToday) && (
            <WarnChip
              tone="plain"
              label={endedToday ? "disarmed" : !known ? "arm not known" : armed ? "armed" : "not armed"}
              title={past ? "That session's arm" : "This session's arm"}
            >
              <p>
                {known || endedToday ? armedWords(day, since) : "Live's status could not be read, so a standing arm cannot be ruled out."}
              </p>
            </WarnChip>
          )}
        </>
      }
    >
      <Lead value={`${n.bought} bought, ${n.sold} sold`} unit="">
        {fillWords(day)}
      </Lead>
      <dl className="mt-figs ey-figs ly-figs">
        <Fig label={n.bought === 1 ? "Paid for the lot bought" : "Paid for lots bought"}>
          <Cash v={n.bought_value} />
        </Fig>
        <Fig label={`Net of lots sold${w}`}>
          <Cash v={n.net_pnl} />
        </Fig>
        <Fig label={`Open lots moved${w}`} title="Since the last bid of the session before, or since the purchase. Before fees.">
          {n.open_at_close === 0 ? "none open" : n.marked_change == null ? NR : <Cash v={n.marked_change} />}
        </Fig>
      </dl>
      <Foot>
        <button type="button" className="pf-more" aria-haspopup="dialog" onClick={() => setOrders(true)}>
          {past ? "Its orders" : "Today's orders"} <span aria-hidden="true">›</span>
        </button>
        <More to="/ladder/decisions">Decisions</More>
        <More to="/ladder/history">History</More>
      </Foot>
      {orders && <OrdersDialog day={day} onClose={() => setOrders(false)} />}
    </Card>
  );
}

/* ---------------------------------------------------------------- live: ready and armed */

const READY_HELP = help("Is live ready to trade?", [
  ["The checks", "The live loop reads these itself before every order. All of them must pass before it sends anything."],
  [
    "Armed",
    "Live buys only while a person has armed it. An arm lasts one session, or until it is switched off when it was given that way. Nothing on this page arms or disarms.",
  ],
  ["Shares", "What the broker says the account holds in the ladder's funds, beside what the ladder's own record says."],
]);

const GATE_WORDS: Record<string, string> = {
  "live.enabled": "Live trading is switched on",
  "live.gate0_confirmed": "A person has signed off on going live",
  "modules.ladder.enabled": "Ladder is switched on for the suite",
  "arm.record": "Armed",
  "account.designated": "An account is chosen",
  "halt.flag": "No halt flag",
  "session.half_day": "Not a half day",
  "live.arm": "The rule it follows is a running paper arm",
  "live.symbols": "The funds are valid",
  "live.limits": "Lot size, limits and hours are valid",
};
export const gateWords = (name: string): string => GATE_WORDS[name] ?? name;

export interface ReadyWords {
  head: string;
  unit: string;
  sub: string;
  tone: "ok" | "wait" | "bad";
}

/** Whether live can trade, from the module's own status alone. A failed read is unknown, never ready. Pure. */
export function readyWords(status: LadderLiveStatus, ended: boolean): ReadyWords {
  if (!status.ok) return { head: "Not known", unit: "", sub: status.error ?? "The status could not be read.", tone: "bad" };
  const tones = status.gates.map((g) => gateState(g, status, ended));
  // A half day or a halt stops new buys only: open lots can still sell, so it is not a failed check.
  const buysOnly = status.gates.filter((g, i) => tones[i] === "bad" && g.blocks === "new_buys");
  const bad = tones.filter((t) => t === "bad").length - buysOnly.length;
  const n = status.gates.length;
  const armed = status.armedToday === true;
  const rest = tones.includes("rest");
  const checks =
    bad > 0
      ? `${bad} of ${n} checks ${bad === 1 ? "does" : "do"} not pass.`
      : buysOnly.length > 0
        ? `No new buys: ${buysOnly.map((g) => g.reason).join(", ")}. Open lots can still sell.`
        : tones.every((t) => t === "ok")
          ? `All ${n} checks pass.`
          : "Every other check passes.";
  if (status.armedToday === null) return { head: "Not known", unit: "whether it is armed", sub: checks, tone: "bad" };
  if (!armed) {
    const sub =
      bad > 0
        ? checks
        : ended
          ? "This session's arm has ended, as it does every day."
          : tones.includes("wait")
            ? `${checks} It buys nothing until a person arms it.`
            : checks;
    return { head: "Not armed", unit: "", sub, tone: bad > 0 ? "bad" : "wait" };
  }
  const orders =
    status.mode === "live"
      ? status.newBuysAllowed === true
        ? "Orders are real."
        : ""
      : status.mode === "dry-run"
        ? "A practice run: it sends no order."
        : "Whether its orders are real is not known.";
  return {
    head: "Armed",
    unit: status.standing === true ? "until you switch it off" : "for today",
    sub:
      rest && bad === 0
        ? `This session's buys are over. ${status.mode === "live" ? "It buys" : "The practice run starts"} again next session.`
        : [checks, orders].filter(Boolean).join(" "),
    tone: bad > 0 ? "bad" : rest || buysOnly.length > 0 ? "wait" : "ok",
  };
}

/** What the last tick found that stops buys, in the module's words. */
function problems(status: LadderLiveStatus): string[] {
  const c = status.checks;
  return [
    ...(status.haltFlag === true ? ["The halt flag is up: no new buys. Open lots keep their sells."] : []),
    ...(c?.splitProblems ?? []).map((p) => `Splits: ${p}`),
    ...(c?.positionsReadable === false ? ["The broker's shares could not be read, so nothing is bought."] : []),
    ...(c?.blocked ?? []).map((b) => `${b.fund}: ${b.reason}`),
    ...(c?.funds ?? []).filter((f) => f.suspectedSplit !== null).map((f) => `${f.fund} looks like a ${f.suspectedSplit} split.`),
  ];
}

function sharesCell(status: LadderLiveStatus): ReactNode {
  const c = status.checks;
  if (c === null) return <span className="muted">not checked yet</span>;
  if (c.positionsReadable === false) return <span className="ly-warn">not read</span>;
  if (c.funds.length === 0) return <span className="muted">none to check</span>;
  // Each fund on its own: shares of different funds do not add.
  const pair = (f: (typeof c.funds)[number]) => `${f.broker ?? "n/r"} / ${f.ledger ?? "n/r"}`;
  const words = c.funds.length === 1 ? pair(c.funds[0]!) : c.funds.map((f) => `${f.fund} ${pair(f)}`).join(", ");
  const same = c.funds.every((f) => f.status === "match");
  return same ? words : <span className="ly-warn">{words}</span>;
}

/** "24 seconds ago", "3 minutes ago", "2 hours ago". */
export function agoWords(seconds: number): string {
  if (seconds < 90) return `${plural(Math.max(0, Math.round(seconds)), "second")} ago`;
  if (seconds < 5400) return `${plural(Math.round(seconds / 60), "minute")} ago`;
  if (seconds < 172_800) return `${plural(Math.round(seconds / 3600), "hour")} ago`;
  return `${plural(Math.round(seconds / 86_400), "day")} ago`;
}

function ReadyCard({
  status,
  live,
  day,
}: {
  status: LadderLiveStatus | undefined;
  live: LadderLivePayload | undefined;
  day: LadderLiveDay | null;
}) {
  const [all, setAll] = useState(false);
  if (status === undefined)
    return (
      <Card title="Ready and armed" collapseKey="ladder-today-ready" className="fl-w6 pf-cq" help={READY_HELP}>
        <CardWait shape="lines" rows={4} />
      </Card>
    );
  // The checks are now's: only today's own disarm explains today's arm record.
  const ended = day !== null && day.date === etToday() && isSelfDisarm(day.armed.disarm_reason);
  const w = readyWords(status, ended);
  const stops = status.ok ? problems(status) : [];
  const waiting = status.held.unresolved.length + status.held.unrecorded;
  const tick = live?.lastIteration ?? null;
  const orphans = live?.orphans.count ?? 0;
  const past = day !== null && day.date !== etToday() && !isLatest(day);
  return (
    <Card
      title="Ready and armed"
      collapseKey="ladder-today-ready"
      className="fl-w6 pf-cq"
      help={READY_HELP}
      warnings={
        <>
          {stops.length > 0 && (
            <WarnChip label="buys stopped" title="What is stopping buys">
              {stops.map((s) => (
                <p key={s}>{s}</p>
              ))}
            </WarnChip>
          )}
          {status.standing === true && (
            <WarnChip tone="plain" label="standing arm" title="Armed every trading day">
              <p>
                {status.armedSince == null ? "" : `Given ${dayLabel(status.armedSince)}. `}It stays armed every trading day until a person
                disarms it.
              </p>
            </WarnChip>
          )}
          {past && <span className="chip">now, not {shortDay(day.date)}</span>}
        </>
      }
    >
      <Lead value={<span className={w.tone === "bad" ? "ly-warn" : undefined}>{w.head}</span>} unit={w.unit}>
        {w.sub}
      </Lead>
      {status.ok && (
        <>
          <div className="ly-ready">
            <Rows
              rows={[
                { label: "Shares at the broker / in the ledger", value: sharesCell(status) },
                {
                  label: "Loop last ran",
                  value:
                    live === undefined ? (
                      "…"
                    ) : tick !== null ? (
                      agoWords(tick.ageSeconds)
                    ) : live.ledger === "failed" ? (
                      <span className="ly-warn">not read</span>
                    ) : (
                      <span className="muted">never</span>
                    ),
                },
                ...(day === null ? [] : [{ label: "Follows the paper arm", value: armWords(day.arm) }]),
                {
                  label: "Orders sent but not confirmed",
                  value: waiting === 0 ? "none" : <span className="ly-warn">{waiting}</span>,
                },
                ...(orphans > 0
                  ? [{ label: "Orders at the broker it did not record", value: <span className="ly-warn">{orphans}</span> }]
                  : []),
                {
                  label: "Arm or disarm",
                  value: (
                    <Link className="ly-link" to="/live">
                      on the Live page <span aria-hidden="true">›</span>
                    </Link>
                  ),
                },
              ]}
            />
          </div>
          <Foot>
            <button type="button" className="pf-more" aria-expanded={all} onClick={() => setAll((v) => !v)}>
              {all ? "Hide the checks" : `Show all ${status.gates.length} checks`}
            </button>
          </Foot>
          {all && (
            <ul className="ey-rows ly-gates">
              {status.gates.map((g) => {
                const t = gateState(g, status, ended);
                return (
                  <li key={g.name} title={g.name}>
                    <i className={`is-${t === "bad" && g.blocks === "new_buys" ? "stop" : t}`} />
                    <span>{gateWords(g.name)}</span>
                    <small>
                      {t === "rest"
                        ? "stands, session over"
                        : t === "end"
                          ? "ended for the day"
                          : t === "wait"
                            ? "not yet"
                            : g.reason || (g.ok ? "passes" : "fails")}
                    </small>
                  </li>
                );
              })}
            </ul>
          )}
        </>
      )}
    </Card>
  );
}

/* ---------------------------------------------------------------- live beside its twin */

const TWIN_HELP = help("Live beside its paper twin", [
  [
    "The twin",
    "A paper arm that follows live's rule, funds, lot size and limits. It trades every session, armed or not. It is a comparison, not more money.",
  ],
  [
    "Same lots",
    "Live and the twin bought, sold and hold the same number of shares in the same funds. Their prices can differ by a cent or two, and their fees by a little.",
  ],
]);

export function twinWords(day: LadderLiveDay): { head: string; sub: string } {
  const t = day.paper_twin;
  const [b, s, o] = [day.net.bought, day.net.sold, day.net.open_at_close];
  if (wasPractice(day)) return { head: "Practice run", sub: "Live sends no order, so only paper buys and sells." };
  if (!t.same.lots)
    return { head: "Not the same lots", sub: "They bought, sold or hold different lots. The rows show where the counts differ." };
  if (b + s + o === 0) return { head: "Same", sub: "Neither bought or sold a lot, and neither holds one." };
  const did =
    b === 0 && s === 0
      ? "Neither bought or sold"
      : `Both bought ${b === 0 ? "nothing" : plural(b, "lot")} and sold ${s === 0 ? "nothing" : plural(s, "lot")}`;
  const hold = o === 0 ? "neither holds one" : `they hold the same ${plural(o, "lot")}`;
  return { head: "Same lots", sub: `${did}, and ${hold}. ${t.same.prices ? "Every price matches." : "Some prices differ."}` };
}

function TwinCard({ day }: { day: LadderLiveDay }) {
  const [search] = useSearchParams();
  const t = day.paper_twin;
  const w = twinWords(day);
  const date = search.get("day");
  const rows: Array<[string, ReactNode, ReactNode]> = [
    ["Lots bought", day.net.bought, t.bought],
    ["Lots sold", day.net.sold, t.sold],
    ["Net of lots sold", <Cash v={day.net.net_pnl} />, <Cash v={t.net_pnl} />],
    ["Open lots", day.book.open, t.book.open],
    ["Open lots at the bid, before fees", <Cash v={day.book.mark} />, <Cash v={t.book.mark} />],
  ];
  return (
    <Card
      title="Live and its paper twin"
      collapseKey="ladder-today-twin"
      className="lv-12 pf-cq"
      help={TWIN_HELP}
      warnings={
        <WarnChip tone="plain" label="never added together" title="A comparison">
          <p>The twin fills on paper by live's rule. It is not more money.</p>
        </WarnChip>
      }
    >
      <div className="mt-net">
        <Lead value={w.head} unit={w.head.startsWith("Same") ? onDay(day.date) : ""}>
          {w.sub}
        </Lead>
        <table className="ly-twin">
          <thead>
            <tr>
              <th scope="col">{day.date === etToday() ? "Today" : dayLabel(day.date)}</th>
              <th scope="col">Live</th>
              <th scope="col">{t.arm === day.arm ? "Paper" : "Paper twin"}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([label, mine, theirs]) => (
              <tr key={label}>
                <th scope="row">{label}</th>
                <td>{mine}</td>
                <td>{theirs}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Foot>
        <More to="/ladder/performance">Performance</More>
        <Link className="pf-more" to={`/ladder/summary?mode=paper${date === null ? "" : `&day=${date}`}`}>
          Paper, {day.date === etToday() ? "today" : shortDay(day.date)} <span aria-hidden="true">›</span>
        </Link>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- live */

/** Live's session. `status` and `live` are now's (the checks, the loop's last run); the rest is the session's. */
export function LadderLiveToday({
  res,
  live,
  status,
}: {
  res: BridgedResult<LadderLiveDay> | undefined;
  live: LadderLivePayload | undefined;
  status: LadderLiveStatus | undefined;
}) {
  const day = res?.ok === true ? res.data : null;
  const absent = live?.ledger === "absent";
  const now = day === null || day.date === etToday();
  const ready = <ReadyCard status={status} live={live} day={day} />;
  if (day === null)
    return (
      <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">
        <Section concept="live" tag={null} question="Is live ready?">
          {absent || (res !== undefined && live !== undefined) ? (
            <Card title="This session" collapseKey="ladder-today-session" className="fl-w6 pf-cq">
              <div className="ey-none">
                <b>{absent ? "Live has not run on this machine" : "The session could not be read"}</b>
                <p>{absent ? "Its record starts the first time the live loop runs." : (res?.error ?? "The ladder gave no reason.")}</p>
              </div>
            </Card>
          ) : (
            <Card title="This session" collapseKey="ladder-today-session" className="fl-w6 pf-cq">
              <CardWait shape="lines" rows={4} />
            </Card>
          )}
          {ready}
        </Section>
      </div>
    );
  const funds = day.fund_days ?? {};
  const lots = day.open_lots ?? [];
  const gaps = Object.entries(funds).flatMap(([s, f]) => f.gaps.map((g) => `${span(g)}, ${s}: no price was recorded.`));
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">
      <Section
        concept="stand"
        tag={null}
        question={now ? "What happened today, and is live ready?" : "What happened that day, and is live ready now?"}
      >
        <SessionCard day={day} status={status} />
        {ready}
      </Section>
      <Section
        concept="live"
        tag={null}
        question={isLatest(day) ? "What is open, and what is it worth?" : "What was open, and what was it worth?"}
      >
        <LotsCard
          title="Open lots"
          book={day.book}
          lots={lots}
          limits={isLatest(day) ? day.limits : null}
          date={day.date}
          bidAt={lastBidAt(
            funds,
            lots.map((l) => l.symbol),
          )}
          latest={isLatest(day)}
          steps={day.steps}
        />
      </Section>
      <Section concept="dir" tag={null} question={priceAsk(day.date)}>
        <PriceCard
          hours={day.hours ?? { start: "08:15", end: "20:00" }}
          funds={Object.entries(funds)}
          fills={day.fills}
          lots={lots}
          steps={day.steps}
          next={stepsAhead(day, day.next_session)}
          gaps={gaps}
          held={blockWords(day)}
          latest={isLatest(day)}
          why={day.limits === null ? "Live's settings do not add up to a rule, so no step can be worked out." : null}
        />
      </Section>
      <Section concept="add" tag={null} question={now ? "Did paper do the same today?" : "Did paper do the same that day?"}>
        <TwinCard day={day} />
      </Section>
    </div>
  );
}

/* ---------------------------------------------------------------- the tab */

export function LadderTodayTab({ mode, arm, onArm }: { mode: TradingMode; arm: string | null; onArm: (arm: string) => void }) {
  return mode === "live" ? <LiveTab /> : <PaperTab arm={arm} onArm={onArm} />;
}

function PaperTab({ arm, onArm }: { arm: string | null; onArm: (arm: string) => void }) {
  const res = useLadderDay(useDayParam()).data;
  return <LadderPaperToday res={res} arm={arm} onArm={onArm} absent={useLadder().data?.dbPresent === false} />;
}

function LiveTab() {
  const res = useLadderLiveDay(useDayParam()).data;
  return <LadderLiveToday res={res} live={useLadderLive().data} status={useLadderLiveStatus().data} />;
}

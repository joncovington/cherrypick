/**
 * The ladder's arms tab: how the arms differ, what each holds and has made, and what it waits for; under Live,
 * live's own rule and limits, its lots' sales, and its book beside its paper twin's. The arms are grouped by
 * rule and never ranked or added. Every price, limit and dollar is the module's (`cli arms`); the page places
 * and words them, and nothing on it arms or disarms.
 */
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import type {
  BridgedResult,
  LadderArms,
  LadderArmsFund,
  LadderArmsRow,
  LadderArmsSession,
  LadderBesideSide,
  LadderHeldLot,
  LadderHeldRoom,
  LadderLevel,
  LadderLevels,
  LadderLiveArms,
  LadderLiveStatus,
  LadderRule,
  TradingMode,
} from "@console/shared";
import { useLadder, useLadderArms, useLadderLive, useLadderLiveArms, useLadderLiveStatus } from "../../lib/api";
import { clock12 } from "../../lib/earningsToday";
import { plural } from "../../lib/format";
import { armWords, byArmOrder, pct, ruleSide, waitWords } from "../../lib/ladderWords";
import { Card } from "../../components/DataTable";
import { CardWait } from "../../components/CardWait";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { armHref } from "../../components/armpage/ModuleArmPage";
import { fmtUsdPlain } from "../../components/summary/kit";
import { Lead } from "../Live/PortfolioCards";
import { Legend, NR, Rows, help, shortDay, type Row } from "../Earnings/EarningsParts";
import { Cash, Foot, More } from "../Meic/SummarySlide";
import { LadderHead, Unread } from "./LadderHead";
import { ArmedChip, Meter, lotSize } from "./LadderLots";
import { stampOf } from "./LadderSold";

const p2 = (v: number) => v.toFixed(2);
const at = (v: number) => `${v.toFixed(2)}%`;
const WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"];
const count = (n: number) => WORDS[n] ?? String(n);
/** The one value they all share, or null when they differ (or there are none). */
const only = <T extends string | number>(vs: readonly T[]): T | null => (new Set(vs).size === 1 ? vs[0]! : null);

/** "$1,000 lots": whole dollars without their cents. */
const sizeWords = (room: LadderHeldRoom) => `${lotSize(room).replace(/\.00\b/g, "")} lots`;

const PAGE_HELP = help("Ladder arms", [
  [
    "An arm",
    "One way of running the ladder: when it buys, how much, and when it sells. Every arm trades the same prices with its own money.",
  ],
  [
    "Paper and Live",
    "Paper is the practice record of every arm. Live is the real account, which follows one arm's rule. The two are never added together.",
  ],
  ["No ranking", "The arms are listed by their rule. The performance tab compares them over time."],
]);

export function LadderArmsHead({ mode, onMode }: { mode: TradingMode; onMode: (m: TradingMode) => void }) {
  return <LadderHead title="Ladder arms" help={PAGE_HELP} mode={mode} onMode={onMode} />;
}

const Layout = ({ children }: { children: ReactNode }) => (
  <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">{children}</div>
);

const ArmLink = ({ arm }: { arm: string }) => (
  <Link className="lr-arm" to={armHref("ladder", arm)} title={arm}>
    {armWords(arm)}
  </Link>
);

/* ---------------------------------------------------------------- the rules, by what makes an arm buy */

const RULES: Record<string, { name: string; words: (drop: string) => string }> = {
  session: {
    name: "Every session",
    words: (d) => `Starts again from yesterday's close each day. Each further lot is one ${d} step lower.`,
  },
  once: { name: "One lot a session", words: (d) => `At most one buy a day in each fund, ${d} under yesterday's close.` },
  chain: {
    name: "From the last lot",
    words: (d) => `${d} under the last lot bought in that fund, on any day, while a lot is open. With none open, under yesterday's close.`,
  },
  close_reset: {
    name: "Every close",
    words: (d) => `The same steps, ${d} apart, from the latest 4 PM close. The levels move at 4 PM, not overnight.`,
  },
};
const RULE_ORDER = Object.keys(RULES);
const NO_WORDS = "This rule has no words here yet. Its arm's own page has its settings.";

type Running = LadderArmsRow & { rule: LadderRule };
const running = (rows: readonly LadderArmsRow[]): Running[] => rows.filter((a): a is Running => a.rule !== null);

export interface RuleRow {
  key: string;
  entry: string;
  drop: number;
  /** The funds its arms buy where they list them, and those at a step of their own: "TQQQ only", "TQQQ: 4% under". */
  own: string[];
  arms: Running[];
  /** The fund drawn as the example, and the arm whose levels are drawn: the longest of the row's. */
  symbol: string | null;
  levels: LadderLevels | null;
}

/** The running arms folded by buy rule: one row holds only arms with the same rule, step and starting price. */
export function ruleRows(t: Pick<LadderArms, "arms" | "funds" | "live_funds">): RuleRow[] {
  const rank = (e: string) => (RULE_ORDER.includes(e) ? RULE_ORDER.indexOf(e) : RULE_ORDER.length);
  const rows = new Map<string, RuleRow>();
  for (const a of byArmOrder(running(t.arms))) {
    const mine = t.funds.map((f) => f.symbol).filter((s) => a.levels[s] !== undefined);
    // A rule that prices from a lot is best shown on a fund where it holds one; the rest share live's fund.
    const symbol = mine.find((s) => a.levels[s]!.from_last_lot) ?? mine.find((s) => t.live_funds.includes(s)) ?? mine[0] ?? null;
    const levels = symbol === null ? null : a.levels[symbol]!;
    const { flat: drop, own: steps } = ruleSide(a.rule, "drop");
    // Of the funds it lists, those switched on: it buys no other.
    const own = [...(a.rule.symbols && mine.length > 0 ? [`${mine.join(" and ")} only`] : []), ...steps];
    const key = [a.rule.entry, drop, own.join(), levels?.from_last_lot ? `${symbol} ${String(levels.start)}` : ""].join("|");
    const row = rows.get(key);
    if (row === undefined) rows.set(key, { key, entry: a.rule.entry, drop, own, arms: [a], symbol, levels });
    else {
      row.arms.push(a);
      if (symbol === row.symbol && (levels?.steps.length ?? 0) > (row.levels?.steps.length ?? 0)) row.levels = levels;
    }
  }
  return [...rows.values()].sort((a, b) => rank(a.entry) - rank(b.entry));
}

const stepClass = (s: LadderLevel) => (s.reached ? "lr-step is-hit" : "lr-step");

function Steps({ symbol, levels }: { symbol: string | null; levels: LadderLevels | null }) {
  if (symbol === null || levels === null || levels.start === null) return <span className="muted">no close to price from yet</span>;
  const from = levels.from_last_lot ? "last lot" : "close";
  const said = `${symbol}: ${from} ${p2(levels.start)}, then ${levels.steps.map((s) => `${p2(s.price)}${s.reached ? " reached" : ""}`).join(", ")}`;
  return (
    <span className="lr-steps" role="img" aria-label={said}>
      <small>{symbol}</small>
      {levels.from_last_lot && <small>last lot</small>}
      <b className="lr-step is-start">{p2(levels.start)}</b>
      {levels.steps.map((s) => (
        <span key={s.price}>
          <i>›</i>
          <b className={stepClass(s)}>{p2(s.price)}</b>
        </span>
      ))}
    </span>
  );
}

const levelsHead = (session: LadderArmsSession, today: string) =>
  session.date === today ? "Today's buy levels" : `Buy levels, ${shortDay(session.date)}`;

const HalfDay = ({ session }: { session: LadderArmsSession }) => {
  const [label, words] = waitWords("half_day_no_entries");
  return session.half_day ? (
    <WarnChip label={label} title={shortDay(session.date)}>
      <p>{words}</p>
    </WarnChip>
  ) : null;
};

/** What the rule arms share, as chips; where they differ, the chip says so and its card lists each. */
function SizeChips({ t }: { t: LadderArms }) {
  const own = running(t.arms).filter((a) => a.arm !== t.twin_arm && a.room !== null);
  if (own.length === 0) return null;
  const twin = t.twin_arm === null ? "" : " Live's paper twin takes live's sizes.";
  const size = (a: Running) => sizeWords(a.room!);
  const cap = (a: Running) => {
    const per = only(a.room!.per_fund.map((f) => f.lots));
    return per === null ? `${a.room!.lots} in all` : `${per} per fund, ${a.room!.lots} in all`;
  };
  const one = (of: (a: Running) => string, differ: string, title: string, words: string) => {
    const same = only(own.map(of));
    return (
      <WarnChip tone="plain" label={same ?? differ} title={title}>
        <p>
          {words}
          {twin}
        </p>
        {same === null &&
          own.map((a) => (
            <p key={a.arm}>
              {armWords(a.arm)}: {of(a)}
            </p>
          ))}
      </WarnChip>
    );
  };
  return (
    <>
      {one(size, "lot sizes differ", "Dollars per lot", "The most one lot may cost, in whole shares.")}
      {one(cap, "caps differ", "The most lots held", "The most lots one paper arm holds at once.")}
    </>
  );
}

const BUY_HELP = help("When they buy", [
  ["The levels", "Each price at which an arm's next lots would buy, from the price it starts from. A buy rests at the next one."],
  [
    "Reached",
    "The lowest ask since the levels started was at or under that price. An arm with no room for another lot does not buy there.",
  ],
  [
    "One fund as the example",
    "An arm works its funds by one rule. A fund it buys at a step of its own is named under the rule. The last card has every fund's next buy.",
  ],
]);

function BuyCard({ t }: { t: LadderArms }) {
  const lows = t.funds.flatMap((f) => (f.low === null ? [] : [`${f.symbol} ${p2(f.low.price)}`]));
  return (
    <Card
      title="When they buy"
      collapseKey="ladder-arms-buy"
      className="lv-12 pf-cq"
      help={BUY_HELP}
      warnings={
        <>
          <HalfDay session={t.session} />
          <SizeChips t={t} />
          <WarnChip tone="plain" label={`${clock12(t.hours.start)} to ${clock12(t.hours.end)} ET`} title="The hours">
            <p>The hours in which the paper loop buys and sells.</p>
          </WarnChip>
        </>
      }
    >
      <div className="lr-buy-cols" aria-hidden="true">
        <span>Rule</span>
        <span>{levelsHead(t.session, t.date)}</span>
        <span>Arms</span>
      </div>
      <ul className="ey-rows lr-buy">
        {ruleRows(t).map((r) => (
          <li key={r.key}>
            <div className="lr-rule">
              <b>{RULES[r.entry]?.name ?? r.entry.replace(/_/g, " ")}</b>
              <p>{RULES[r.entry]?.words(pct(r.drop)) ?? NO_WORDS}</p>
              {r.own.length > 0 && <p>{r.own.join("; ")}</p>}
            </div>
            <Steps symbol={r.symbol} levels={r.levels} />
            <div className="lr-who">
              {r.arms.map((a) => (
                <span key={a.arm}>
                  <ArmLink arm={a.arm} />
                  {a.arm === t.live_arm && (
                    <WarnChip tone="bad" label="live's rule" title="Live follows this arm">
                      <p>
                        Live trades this arm&apos;s rule{t.live_funds.length > 0 && `, on ${t.live_funds.join(" and ")} only`}, with its own
                        lot size and limits.
                      </p>
                    </WarnChip>
                  )}
                </span>
              ))}
            </div>
          </li>
        ))}
      </ul>
      <div className="lr-key">
        <Legend
          items={[
            ["lr-key-start", "starting price"],
            ["lr-key-hit", "reached"],
            ["lr-key-no", "not reached"],
          ]}
        />
        {lows.length > 0 && (
          <span>
            {t.session.date === t.date ? "Today's low" : `Low, ${shortDay(t.session.date)}`}: {lows.join(", ")}
          </span>
        )}
      </div>
      <Foot>
        <More to="/ladder/summary">Today&apos;s levels on a chart</More>
        <More to="/ladder/positions">Open lots</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- when they sell */

type Targets = LadderRule["target"];

/** A falling target's words, from its own days: "4% over cost to day 30, breakeven after fees to day 120, …". */
const fallWords = (x: Targets) =>
  `${pct(x.gain)} over cost to day ${String(x.hold_days)}, breakeven after fees to day ${String(x.breakeven_days)}, then ${pct(x.floor ?? 0)} of cost.`;
const falls = (x: Targets) => x.hold_days !== null && x.breakeven_days !== null && x.floor !== null;
const targetWords = (x: Targets) => (falls(x) ? fallWords(x) : `${pct(x.gain)} over what the lot cost, however long that takes.`);

const PLOT = { w: 1000, h: 170 };

/** Both targets against days held, in percent of cost. Breakeven is drawn at cost; the fees on top are cents. */
function TargetGraph({ fixed, falling }: { fixed: Targets | null; falling: Targets | null }) {
  const gain = Math.max(fixed?.gain ?? 0, falling?.gain ?? 0);
  const low = falling === null ? 0 : (falling.floor ?? 1) - 1;
  const days = falling === null ? 150 : Math.ceil((falling.breakeven_days! * 1.25) / 10) * 10;
  const span = gain - low;
  const x = (d: number) => (d / days) * 100;
  const y = (v: number) => ((gain + span * 0.15 - v) / (span * 1.3)) * 100;
  const px = (d: number, v: number, off = 0) => `${(x(d) * PLOT.w) / 100},${(y(v) * PLOT.h) / 100 + off}`;
  const both = fixed !== null && falling !== null && fixed.gain === falling.gain;
  const marks: Array<[number, string]> = [
    [gain, `+${pct(gain)}`],
    [0, "cost"],
    ...(low < 0 ? [[low, `-${pct(-low)}`] as [number, string]] : []),
  ];
  const ticks = falling === null ? [0, days] : [0, falling.hold_days!, falling.breakeven_days!, days];
  const said = [fixed && `The fixed target stays ${pct(fixed.gain)} over cost.`, falling && `The falling target is ${fallWords(falling)}`]
    .filter(Boolean)
    .join(" ");
  return (
    <div className="lr-graph">
      <div className="lr-ys" aria-hidden="true">
        {marks.map(([v, words]) => (
          <span key={words} style={{ top: at(y(v)) }}>
            {words}
          </span>
        ))}
      </div>
      <svg viewBox={`0 0 ${PLOT.w} ${PLOT.h}`} preserveAspectRatio="none" role="img" aria-label={said}>
        {marks.map(([v, words]) => (
          <line key={words} x1="0" x2={PLOT.w} y1={(y(v) * PLOT.h) / 100} y2={(y(v) * PLOT.h) / 100} />
        ))}
        {fixed !== null && (
          <polyline className="is-fixed" points={`${px(0, fixed.gain, both ? -1.5 : 0)} ${px(days, fixed.gain, both ? -1.5 : 0)}`} />
        )}
        {falling !== null && (
          <polyline
            className="is-falling"
            points={[
              px(0, falling.gain, both ? 1.5 : 0),
              px(falling.hold_days!, falling.gain, both ? 1.5 : 0),
              px(falling.hold_days!, 0),
              px(falling.breakeven_days!, 0),
              px(falling.breakeven_days!, low),
              px(days, low),
            ].join(" ")}
          />
        )}
      </svg>
      <div className="lr-xs" aria-hidden="true">
        {ticks.map((d) => (
          <span key={d} style={{ left: at(x(d)) }}>
            {d}
          </span>
        ))}
      </div>
      <Legend
        items={[
          ...(fixed === null ? [] : [["lr-key-fixed", "fixed target"] as [string, string]]),
          ...(falling === null ? [] : [["lr-key-falling", "falling target"] as [string, string]]),
        ]}
      />
      <span className="lr-xunit">days held</span>
    </div>
  );
}

/** How many lots a falling target has already lowered. Exported for its tests. */
export function fallenWords(rows: readonly LadderArmsRow[], x: Targets): string {
  const n = (k: "breakeven" | "floor") => rows.reduce((sum, a) => sum + a.stages[k], 0);
  const past = n("breakeven") + n("floor");
  if (past === 0) return `Now: no lot is past day ${String(x.hold_days)}.`;
  const even = n("breakeven");
  const wait =
    even === 0
      ? ""
      : `${plural(even, "lot")} ${even === 1 ? "is" : "are"} past day ${String(x.hold_days)} and ${even === 1 ? "waits" : "wait"} at breakeven. `;
  const last = n("floor");
  return `Now: ${wait}${last === 0 ? "None is" : `${plural(last, "lot")} ${last === 1 ? "is" : "are"}`} past day ${String(x.breakeven_days)}.`;
}

const SELL_HELP = help("When they sell", [
  ["Each lot on its own", "A lot is sold when the bid reaches its own sell price. Lots are never averaged together."],
  ["Falling", "The sell price steps down as the lot ages, so an old lot is let go for less, in the end at a loss."],
  ["No stop", "No arm sells because a price fell. A lot that has not reached its price stays open."],
  ["The count", "Each arm keeps its own lots, so a lot two arms both bought is counted in each."],
]);

function SellCard({ t }: { t: LadderArms }) {
  const groups = new Map<string, Running[]>();
  const target = (a: Running): Targets => ({ ...a.rule.target, gain: ruleSide(a.rule, "gain").flat });
  for (const a of byArmOrder(running(t.arms))) {
    const key = JSON.stringify([target(a), ruleSide(a.rule, "gain").own]);
    groups.set(key, [...(groups.get(key) ?? []), a]);
  }
  const list = [...groups.values()].sort((a, b) => Number(falls(a[0]!.rule.target)) - Number(falls(b[0]!.rule.target)));
  const first = (f: boolean) => {
    const g = list.find((rows) => falls(rows[0]!.rule.target) === f);
    return g === undefined ? null : target(g[0]!);
  };
  return (
    <Card
      title="When they sell"
      collapseKey="ladder-arms-sell"
      className="lv-12 pf-cq"
      help={SELL_HELP}
      warnings={
        <>
          <WarnChip label="no stop, no time limit" title="A losing lot is kept">
            <p>Each lot is sold on its own, at its price. A lot that never reaches it stays open, however far it falls.</p>
          </WarnChip>
          <WarnChip tone="plain" label="calendar days" title="How days are counted">
            <p>From the day the lot was bought, weekends and holidays included.</p>
          </WarnChip>
        </>
      }
    >
      <div className="lr-sell">
        {list.map((g) => {
          const x = target(g[0]!);
          const { own } = ruleSide(g[0]!.rule, "gain");
          return (
            <section key={g[0]!.arm}>
              <h4>{falls(x) ? "Falling" : "Fixed"}</h4>
              <p className="muted">{targetWords(x)}</p>
              {own.length > 0 && <p className="muted">{own.join("; ")}</p>}
              <div className="lr-who">
                {g.map((a) => (
                  <ArmLink key={a.arm} arm={a.arm} />
                ))}
              </div>
              {falls(x) && <p>{fallenWords(g, x)}</p>}
            </section>
          );
        })}
        <TargetGraph fixed={first(false)} falling={first(true)} />
      </div>
      <Foot>
        <More to="/ladder/positions">Open lots and their targets</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- holdings and results */

const HOLD_HELP = help("Holdings and results", [
  ["Net of sold lots", "What the arm's sold lots made after every fee."],
  ["Open lots, at the bid", "What its open lots would sell for at the bid now, less what they cost, before any fee."],
  ["Fees, est.", "Buying and selling those open lots, by the fee schedule."],
  ["Total, sold and open", "The three together, and the history tab's own total. The performance tab has it day by day."],
  [
    "Why both halves",
    "A lot sells only once its price is reached, so sold lots nearly always show a gain. The open ones are where a loss sits.",
  ],
]);

const STEP = [1, 2, 5];
/** The bars' scale: round ends around every figure, zero always inside. Exported for its tests. */
export function dollarEnds(values: readonly number[]): [number, number] {
  const lo = Math.min(0, ...values);
  const hi = Math.max(0, ...values);
  const span = hi - lo || 1;
  for (let mag = 10 ** Math.floor(Math.log10(span / 10)); ; mag *= 10)
    for (const s of STEP) {
      const step = s * mag;
      if (Math.ceil(hi / step) - Math.floor(lo / step) <= 8) return [Math.floor(lo / step) * step + 0, Math.ceil(hi / step) * step + 0];
    }
}

const tone = (v: number) => (v < 0 ? "is-neg" : "is-pos");

/** The sold lots' net from zero, then the open lots': the other way from zero, or on the end when both go one way. */
function TotalBar({ a, ends: [lo, hi] }: { a: LadderArmsRow; ends: [number, number] }) {
  const x = (v: number) => ((v - lo) / (hi - lo || 1)) * 100;
  const sold = a.sold.net ?? 0;
  const open = a.total === null ? 0 : (a.open?.net ?? 0);
  const from = sold !== 0 && Math.sign(sold) === Math.sign(open) ? sold : 0;
  const bar = (p: number, q: number) => ({ left: at(Math.min(x(p), x(q))), width: at(Math.abs(x(q) - x(p))) });
  return (
    <span className="lr-bar" aria-hidden="true">
      <i className="is-zero" style={{ left: at(x(0)) }} />
      <i className={`is-sold ${tone(sold)}`} style={bar(0, sold)} />
      <i className={`is-open ${tone(open)}`} style={bar(from, from + open)} />
      {a.total !== null && <i className="is-total" style={{ left: at(x(a.total)) }} />}
    </span>
  );
}

function Slots({ a, funds }: { a: LadderArmsRow; funds: readonly LadderArmsFund[] }) {
  return (
    <span className="lr-slots">
      {funds.map(({ symbol }) => {
        const n = a.held[symbol] ?? 0;
        const cap = a.room?.per_fund.find((f) => f.symbol === symbol)?.lots ?? 0;
        const of = Math.max(n, cap);
        if (of === 0)
          return (
            <span key={symbol}>
              <small>{symbol}</small> <small className="muted">{a.enabled ? "not traded" : "none"}</small>
            </span>
          );
        return (
          <span key={symbol}>
            <small>{symbol}</small>
            <span className="lr-sq" role="img" aria-label={cap === 0 ? `${n} open` : `${n} of ${cap} open`}>
              {Array.from({ length: of }, (_, i) => (
                <i key={i} className={i < n ? "is-on" : undefined} />
              ))}
            </span>
          </span>
        );
      })}
      <small className="lr-old">
        {a.open === null || a.open.oldest_days === null
          ? "none open"
          : a.open.oldest_days === 0
            ? "bought today"
            : `oldest ${plural(a.open.oldest_days, "day")}`}
      </small>
    </span>
  );
}

/** The arms by buy rule, the first of each rule marked; an arm that runs no more goes last. */
function byRule(rows: readonly LadderArmsRow[]): Array<LadderArmsRow & { first: boolean }> {
  const rank = (a: LadderArmsRow) => {
    const i = RULE_ORDER.indexOf(a.rule?.entry ?? "");
    return a.rule === null ? RULE_ORDER.length + 1 : i < 0 ? RULE_ORDER.length : i;
  };
  const sorted = byArmOrder(rows).sort((a, b) => rank(a) - rank(b));
  return sorted.map((a, i) => ({ ...a, first: i === 0 || rank(a) !== rank(sorted[i - 1]!) }));
}

function DownLead({ rows }: { rows: readonly LadderArmsRow[] }) {
  const holding = rows.filter((a) => (a.open?.open ?? 0) > 0);
  if (holding.length === 0)
    return (
      <Lead value="No lot" unit="is open in any arm">
        So each total is the net of its sold lots.
      </Lead>
    );
  const priced = holding.filter((a) => a.open!.unmarked === 0 && a.open!.mark !== null);
  if (priced.length === 0)
    return (
      <Lead value="n/r" unit="every arm with open lots holds one with no bid on record">
        So those arms have no total.
      </Lead>
    );
  const down = priced.filter((a) => a.open!.mark! < 0).length;
  return (
    <Lead
      value={`${down} of ${priced.length}`}
      unit={`${priced.length === rows.length ? "arms are" : `${priced.length === 1 ? "arm" : "arms"} with ${priced.length < holding.length ? "priced " : ""}open lots ${priced.length === 1 ? "is" : "are"}`} down on ${priced.length === 1 ? "its" : "their"} open lots`}
    >
      Net of sold lots alone leaves that out.
    </Lead>
  );
}

const usd0 = (v: number) => `${v < 0 ? "-" : v > 0 ? "+" : ""}$${Math.abs(v).toLocaleString("en-US")}`;

function HoldCard({ t }: { t: LadderArms }) {
  const rows = byRule(t.arms);
  const values = rows
    .flatMap((a) => [a.sold.net, a.total, a.total === null ? null : (a.open?.net ?? null)])
    .filter((v): v is number => v !== null);
  const ends = dollarEnds(values);
  const zero = at(((0 - ends[0]) / (ends[1] - ends[0] || 1)) * 100);
  const axis = (cls: string) => (
    <span className={`lr-axis ${cls}`} aria-hidden="true">
      {ends[0] < 0 && <em>{usd0(ends[0])}</em>}
      <em style={{ left: zero }} className={ends[0] < 0 ? "is-mid" : undefined}>
        $0
      </em>
      {ends[1] > 0 && <em className="is-end">{usd0(ends[1])}</em>}
    </span>
  );
  const starts = rows.map((a) => a.since).filter((d): d is string => d !== null);
  const since = starts.length === 0 ? null : [...starts].sort()[0]!;
  const unmarked = rows.filter((a) => (a.open?.unmarked ?? 0) > 0);
  return (
    <Card
      title="Holdings and results"
      collapseKey="ladder-arms-hold"
      className="lv-12 pf-cq"
      help={HOLD_HELP}
      warnings={
        <>
          {unmarked.length > 0 && (
            <WarnChip label="a lot n/r" title="No price">
              {unmarked.map((a) => (
                <p key={a.arm}>
                  {armWords(a.arm)}: {plural(a.open!.unmarked, "open lot")} with no bid on record, so its total is n/r.
                </p>
              ))}
            </WarnChip>
          )}
          {since !== null && (
            <WarnChip tone="plain" label={`since ${shortDay(since)}`} title="Each arm's first day">
              {rows.map((a) => (
                <p key={a.arm}>
                  {armWords(a.arm)}: {a.since === null ? "no lot yet" : shortDay(a.since)}
                </p>
              ))}
              {only(starts) === null && <p>Arms that started on different days traded different prices.</p>}
            </WarnChip>
          )}
          <WarnChip label="open lots counted" title="Sold and open together">
            <p>Open lots are at the fund&apos;s bid. The total takes off what buying and selling them costs, by the fee schedule.</p>
          </WarnChip>
          <WarnChip tone="plain" label="arms never added" title="The arms share fills">
            <p>One fill can be in several of them. Each is its own book, so there is no total across arms.</p>
          </WarnChip>
        </>
      }
    >
      <DownLead rows={rows} />
      <div className="lr-hold-cols" aria-hidden="true">
        <span>Arm</span>
        <span>Open lots</span>
        <span>Lots sold</span>
        <span>Net of sold lots</span>
        <span>Open lots, at the bid</span>
        <span>Fees, est.</span>
        <span>Total, sold and open</span>
        {axis("")}
      </div>
      <ul className="ey-rows lr-hold">
        {rows.map((a) => (
          <li key={a.arm} className={a.first ? "is-first" : undefined}>
            <span className="lr-name">
              <ArmLink arm={a.arm} />
              {a.arm === t.twin_arm && a.room !== null && (
                <WarnChip tone="plain" label={sizeWords(a.room)} title="Live's sizes">
                  <p>
                    It takes live&apos;s lot size, funds and limits: at most {plural(a.room.lots, "lot")} open. The other arms take their
                    own.
                  </p>
                </WarnChip>
              )}
              {!a.enabled && <span className="chip">switched off</span>}
            </span>
            <Slots a={a} funds={t.funds} />
            <span className="ey-n lr-sold">
              <em>Lots sold</em>
              {a.sold.lots}
            </span>
            <span className="ey-n">
              <em>Net of {a.sold.lots} sold</em>
              <Cash v={a.sold.net} />
            </span>
            <span className="ey-n">
              <em>Open, at the bid</em>
              <Cash v={(a.open?.unmarked ?? 0) > 0 ? null : (a.open?.mark ?? null)} />
            </span>
            <span className="ey-n">
              <em>Fees, est.</em>
              <Cash v={(a.open?.unmarked ?? 0) > 0 ? null : (a.open?.fees ?? null)} />
            </span>
            <b className="ey-n">
              <em>Total, sold and open</em>
              <Cash v={a.total} />
            </b>
            <TotalBar a={a} ends={ends} />
          </li>
        ))}
      </ul>
      {axis("is-foot")}
      <Legend
        items={[
          ["lr-key-sold", "net of sold lots"],
          ["lr-key-open", "open lots, after fees"],
          ["lr-key-total", "total"],
          ["lr-key-slot", "open lot"],
          ["lr-key-free", "free place"],
        ]}
      />
      <Foot>
        <More to="/ladder/positions">Every open lot</More>
        <More to="/ladder/performance">Performance over time</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- what each waits for */

const WAIT_HELP = help("Next buy and next sale", [
  ["Next buy", "The next price at which the arm buys that fund, and how far under the bid it is."],
  ["Full", "The arm holds the most lots it may, so no buy rests until one sells."],
  ["Nearest sale", "The open lot whose sell price is closest to its fund's bid."],
]);

const CAP = /_cap_full$|^dollar_ceiling$|^over_cap$/;

/** Why an arm has no buy resting on a fund: a chip and the words beside it. Null when one rests. */
export function stopped(a: LadderArmsRow, symbol: string, live: readonly string[]): [string, string] | null {
  const levels = a.levels[symbol];
  if (levels === undefined) {
    if (!a.enabled) return ["switched off", "it buys nothing"];
    const mine = a.rule?.symbols ? Object.keys(a.levels) : null;
    return [
      "not traded",
      mine !== null
        ? mine.length > 0
          ? `it buys ${mine.join(" and ")} only`
          : "none of its funds is on"
        : live.length > 0
          ? `live buys ${live.join(" and ")} only`
          : "",
    ];
  }
  const fund = a.room?.per_fund.find((f) => f.symbol === symbol);
  const next = a.next_buys[symbol] ?? null;
  const full = fund !== undefined && fund.taken >= fund.lots ? `full, ${fund.taken} of ${fund.lots}` : null;
  if (next === null) {
    if (levels.start === null) return ["no close yet", "nothing to price from"];
    return full === null ? ["bought today", "one a day per fund"] : [full, "and bought today"];
  }
  if (next.waits === null) return null;
  if (!CAP.test(next.waits)) return [waitWords(next.waits)[0], ""];
  if (next.waits === "arm_cap_full" && a.room !== null) return [`full, ${a.room.taken} of ${a.room.lots}`, "needs a sale first"];
  return [next.waits === "dollar_ceiling" ? "at its dollar limit" : (full ?? "full"), "needs a sale first"];
}

/** A step under the bid in words, or that the bid is already at it. */
const belowWords = (pctBelow: number | null) =>
  pctBelow === null ? "no bid on record" : pctBelow <= 0 ? "the bid is at or under it" : `${pctBelow.toFixed(1)}% below`;

function BuyCell({ a, symbol, live }: { a: LadderArmsRow; symbol: string; live: readonly string[] }) {
  const stop = stopped(a, symbol, live);
  if (stop !== null)
    return (
      <span className="lr-wait">
        <span className="chip">{stop[0]}</span>
        <small>{stop[1]}</small>
      </span>
    );
  const next = a.next_buys[symbol]!;
  const levels = a.levels[symbol]!;
  return (
    <span className="lr-wait">
      <b className="ey-n">{p2(next.price)}</b>
      <small>
        {belowWords(next.below_pct)}
        {levels.from_last_lot && levels.start !== null && `, from ${p2(levels.start)}`}
      </small>
    </span>
  );
}

interface Nearest {
  arms: string[];
  symbol: string;
  price: number;
  below: number;
}

/** The buy the price is closest to, of those that rest, and every arm waiting at it. Exported for its tests. */
export function nearestBuy(t: Pick<LadderArms, "arms">): Nearest | null {
  let best: Nearest | null = null;
  for (const a of byArmOrder(t.arms))
    for (const [symbol, n] of Object.entries(a.next_buys)) {
      if (n === null || n.waits !== null || n.below_pct === null) continue;
      if (best === null || n.below_pct < best.below) best = { arms: [a.arm], symbol, price: n.price, below: n.below_pct };
      else if (best.symbol === symbol && best.price === n.price) best.arms.push(a.arm);
    }
  return best;
}

/** The bids behind the distances: one chip, each fund's own in its card. */
export function BidChip({ funds, today }: { funds: readonly LadderArmsFund[]; today: string }) {
  const bids = funds.flatMap((f) => (f.bid === null ? [] : [{ symbol: f.symbol, ...f.bid }]));
  const newest = [...bids].sort((a, b) => `${a.date ?? ""}${a.time ?? ""}`.localeCompare(`${b.date ?? ""}${b.time ?? ""}`)).at(-1);
  if (newest === undefined || newest.date === null)
    return (
      <WarnChip label="no bid on record" title="The bids">
        <p>No distance can be worked out.</p>
      </WarnChip>
    );
  const when = newest.date === today && newest.time !== null ? clock12(newest.time) : stampOf(newest.date, newest.time);
  const overnight = bids.some((b) => b.source === "overnight");
  return (
    <WarnChip tone="plain" label={overnight ? `overnight bid, ${when}` : `as of ${when}`} title="The bids">
      {bids.map((b) => (
        <p key={b.symbol}>
          {b.symbol} {p2(b.bid)}, {b.source === "overnight" ? "overnight, " : ""}
          {b.date === null ? "time not known" : stampOf(b.date, b.time)}
        </p>
      ))}
    </WarnChip>
  );
}

function WaitCard({ t }: { t: LadderArms }) {
  const near = nearestBuy(t);
  const low = t.funds.find((f) => f.symbol === near?.symbol)?.low ?? null;
  const who = near === null ? "" : near.arms.length === 1 ? armWords(near.arms[0]!) : `${plural(near.arms.length, "arm")} wait`;
  const cols = { "--lr-funds": t.funds.length } as React.CSSProperties;
  return (
    <Card
      title="Next buy and next sale"
      collapseKey="ladder-arms-wait"
      className="lv-12 pf-cq"
      help={WAIT_HELP}
      warnings={
        <>
          <HalfDay session={t.session} />
          <BidChip funds={t.funds} today={t.date} />
          {running(t.arms).some((a) => a.rule.entry === "close_reset") && (
            <WarnChip tone="plain" label="Every close moves at 4 PM" title="Every close">
              <p>At the close that arm&apos;s levels move to steps under the new close. On a half day the close is at 1 PM.</p>
            </WarnChip>
          )}
        </>
      }
    >
      {near === null ? (
        <Lead value="No buy" unit="is waiting for a price">
          No arm has a buy that can fill now. The rows say what stops each.
        </Lead>
      ) : (
        <Lead
          value={near.below <= 0 ? "At the price" : `${near.below.toFixed(1)}% lower`}
          unit={near.below <= 0 ? "of the nearest buy" : "to the nearest buy"}
        >
          {who}, on {near.symbol} at {p2(near.price)}.
          {low !== null && ` ${t.session.date === t.date ? "Today's low" : `The low on ${shortDay(t.session.date)}`} was ${p2(low.price)}.`}
        </Lead>
      )}
      <div className="lr-wait-cols" style={cols} aria-hidden="true">
        <span>Arm</span>
        {t.funds.map((f) => (
          <span key={f.symbol}>
            Next {f.symbol} buy
            <small className="ey-n">bid {f.bid === null ? "n/r" : p2(f.bid.bid)}</small>
          </span>
        ))}
        <span>Nearest sale</span>
      </div>
      <ul className="ey-rows lr-waits" style={cols}>
        {byRule(t.arms).map((a) => (
          <li key={a.arm} className={a.first ? "is-first" : undefined}>
            <span className="lr-name">
              <ArmLink arm={a.arm} />
            </span>
            {t.funds.map((f) => (
              <span key={f.symbol}>
                <em>{f.symbol} buy</em>
                <BuyCell a={a} symbol={f.symbol} live={t.live_funds} />
              </span>
            ))}
            <span>
              <em>Nearest sale</em>
              {a.next_sale === null ? (
                <span className="lr-wait">
                  <small>{(a.open?.open ?? 0) > 0 ? "no bid on record" : "no open lot"}</small>
                </span>
              ) : (
                <span className="lr-wait">
                  <b className="ey-n">{p2(a.next_sale.price)}</b>
                  <small>
                    {a.next_sale.symbol}, {a.next_sale.to_go_pct <= 0 ? "the bid is at it" : `${a.next_sale.to_go_pct.toFixed(1)}% above`}
                  </small>
                </span>
              )}
            </span>
          </li>
        ))}
      </ul>
      <Foot>
        <More to="/ladder/summary">Today&apos;s levels</More>
        <More to="/ladder/decisions">Decisions</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- paper */

export function LadderPaperArms({ res, absent = false }: { res: BridgedResult<LadderArms> | undefined; absent?: boolean }) {
  if (absent)
    return (
      <Layout>
        <div className="ey-none">
          <b>The paper ladder has not run on this machine</b>
          <p>Its record starts the first time the paper loop runs.</p>
        </div>
      </Layout>
    );
  if (res === undefined) return <CardWait shape="page" />;
  if (!res.ok || res.data === null) return <Unread error={res.error} what="the arms" />;
  const t = res.data;
  const n = running(t.arms).length;
  const stops = t.arms.some((a) => a.enabled && Object.keys(a.levels).some((s) => stopped(a, s, t.live_funds) !== null));
  return (
    <Layout>
      <Section concept="dir" tag={null} question={n === 1 ? "What does the arm do?" : `How do the ${count(n)} arms differ?`}>
        {n === 0 ? (
          <div className="ey-none">
            <b>No arm is switched on</b>
            <p>The paper loop buys nothing until one is.</p>
          </div>
        ) : (
          <>
            <BuyCard t={t} />
            <SellCard t={t} />
          </>
        )}
      </Section>
      {t.arms.length > 0 && (
        <>
          <Section concept="edge" tag={null} question="What does each hold, and what has it made?">
            <HoldCard t={t} />
          </Section>
          <Section
            concept="add"
            tag={null}
            question={stops ? "Why can't each buy now, and what is it waiting for?" : "What is each waiting for?"}
          >
            <WaitCard t={t} />
          </Section>
        </>
      )}
    </Layout>
  );
}

/* ---------------------------------------------------------------- live: the rule */

const RULE_HELP = help("The rule, and its next buys", [
  [
    "The steps",
    "Each price at which live's next lots would buy, from the price they start from. The practice arm of the same name works the same steps.",
  ],
  ["Waits for a sale", "The lots before that step fill a limit, so no buy rests there until one sells."],
  ["Where to see orders", "The today tab has each order at the broker. This card has the rule."],
]);

function StepState({ s, next }: { s: LadderLevel; next: number | null }) {
  if (s.bought_date !== null) return <span className="chip">bought {s.bought_time === null ? "" : clock12(s.bought_time)}</span>;
  if (s.waits !== null) {
    const [label, words] = waitWords(s.waits);
    return (
      <WarnChip tone="plain" label={label} title="No buy rests here">
        <p>{words}</p>
      </WarnChip>
    );
  }
  return next === null ? null : <span className="muted">{next > 0 ? `${belowWords(next)} the bid` : belowWords(next)}</span>;
}

const heldWords = (open: number, most: number) =>
  open === 0
    ? `It holds no lot and may hold ${most}.`
    : open >= most
      ? `It holds ${plural(open, "lot")}, the most it may.`
      : `It holds ${open} of the ${plural(most, "lot")} it may.`;

function RuleCard({ t, stops }: { t: LadderLiveArms; stops: boolean }) {
  const title = stops ? "The rule, and why it cannot buy now" : "The rule, and where it buys next";
  if (t.rule === null)
    return (
      <Card title={title} collapseKey="ladder-arms-live-rule" className="fl-w6 pf-cq" help={RULE_HELP}>
        <div className="ey-none">
          <b>No rule to show</b>
          <p>Live&apos;s settings do not add up to a rule, so it buys nothing.</p>
        </div>
      </Card>
    );
  const { rule, room } = t;
  const full = room !== null && room.open >= room.lots;
  return (
    <Card
      title={title}
      collapseKey="ladder-arms-live-rule"
      className="fl-w6 pf-cq"
      help={RULE_HELP}
      warnings={
        <>
          <HalfDay session={t.session} />
          {full && (
            <WarnChip label="at its cap" title="Every lot place is held">
              <p>No new buy rests until a lot sells.</p>
            </WarnChip>
          )}
          {t.session.date !== t.date && <span className="chip">steps for {shortDay(t.session.date)}</span>}
        </>
      }
    >
      <Lead value={armWords(t.arm)} unit="">
        Live follows this arm&apos;s rule, on {t.funds.map((f) => f.symbol).join(" and ")} only.{" "}
        {room !== null && heldWords(room.open, room.lots)}
      </Lead>
      {t.funds.map(({ symbol }) => {
        const l = t.levels[symbol];
        const firstNext = l?.steps.findIndex((s) => s.bought_date === null) ?? -1;
        return (
          <div key={symbol}>
            {t.funds.length > 1 && <h4 className="ls-h">{symbol}</h4>}
            {l === undefined || l.start === null ? (
              <p className="muted ls-flat">No step yet: there is no close to price from.</p>
            ) : (
              <ul className="ey-rows lr-live-steps">
                <li>
                  <b className="lr-step is-start">{p2(l.start)}</b>
                  <span>{l.from_last_lot ? "The last lot bought" : "The last close"}</span>
                  <span />
                </li>
                {l.steps.map((s, i) => (
                  <li key={s.price}>
                    <b className={stepClass(s)}>{p2(s.price)}</b>
                    <span>
                      Step {i + 1}
                      {i === 0 && `, ${pct(rule.drop)} under`}
                    </span>
                    <StepState s={s} next={i === firstNext ? (t.next_buys[symbol]?.below_pct ?? null) : null} />
                  </li>
                ))}
              </ul>
            )}
          </div>
        );
      })}
      <Rows
        rows={[
          { label: "Each lot sells at", value: falls(rule.target) ? fallWords(rule.target) : `${pct(rule.target.gain)} over its cost` },
          { label: "Stop or time limit", value: "none" },
        ]}
      />
      <Foot>
        <More to={armHref("ladder", t.arm)}>This arm&apos;s own page</More>
        <More to="/ladder/summary">Today</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- live: the limits */

const LIMITS_HELP = help("Its limits", [
  ["The ceiling", "The most the open lots may cost. Once one more lot would pass it, every resting buy is cancelled until a lot sells."],
  ["Armed", "Live buys only while a person has armed it. Nothing on this page arms or disarms."],
]);

/** The arm in a row's words; a status that did not answer is not known, never armed or not. */
export function armRow(status: LadderLiveStatus | undefined): string {
  if (status === undefined || !status.ok || status.armedToday === null) return "not known";
  if (!status.armedToday) return "not armed";
  return status.standing === true ? "standing until disarmed" : "for today only";
}

function LimitsCard({ t, status }: { t: LadderLiveArms; status: LadderLiveStatus | undefined }) {
  const { room } = t;
  const chips = <ArmedChip status={status} />;
  const foot = (
    <Foot>
      <More to="/ladder/decisions">Decisions</More>
    </Foot>
  );
  if (room === null)
    return (
      <Card title="Its limits" collapseKey="ladder-arms-live-limits" className="fl-w6 pf-cq" help={LIMITS_HELP} warnings={chips}>
        <div className="ey-none">
          <b>No limits to show</b>
          <p>Live&apos;s settings do not add up to a rule.</p>
        </div>
        {foot}
      </Card>
    );
  const rows: Row[] = [
    { label: "Open lots", value: `${room.open} of ${room.lots}` },
    ...(room.resting_buys > 0
      ? [{ label: `${plural(room.resting_buys, "buy")} resting, at their prices`, value: fmtUsdPlain(room.resting_dollars) }]
      : []),
    { label: "Dollars per lot", value: `${lotSize(room)}, whole shares` },
    { label: t.funds.length === 1 ? "Fund" : "Funds", value: t.funds.map((f) => f.symbol).join(", ") },
    { label: "Buys between", value: `${clock12(t.hours.start)} and ${clock12(t.hours.end)} ET` },
    { label: "Arm", value: armRow(status) },
  ];
  return (
    <Card title="Its limits" collapseKey="ladder-arms-live-limits" className="fl-w6 pf-cq" help={LIMITS_HELP} warnings={chips}>
      {room.dollars === null ? (
        <Lead value={`${room.open} of ${room.lots}`} unit="lots open" />
      ) : (
        <>
          <Lead value={fmtUsdPlain(room.used_dollars)} unit={`used, of a ${fmtUsdPlain(room.dollars)} ceiling`}>
            The cost of the lots held now.
          </Lead>
          <div className="lr-meter">
            <Meter
              label="Dollar ceiling"
              used={room.used_dollars}
              of={room.dollars}
              words={`${fmtUsdPlain(room.used_dollars)} of ${fmtUsdPlain(room.dollars)}`}
            />
          </div>
        </>
      )}
      <Rows rows={rows} />
      {foot}
    </Card>
  );
}

/* ---------------------------------------------------------------- live: the lots, and the twin */

function LiveLot({ l, today }: { l: LadderHeldLot; today: string }) {
  return (
    <li>
      <span className="lr-lot">
        <b>
          {l.symbol}, {l.bought_session === today ? "today" : shortDay(l.bought_session)} at {p2(l.price)}
        </b>
        <small>{plural(l.shares, "share")}</small>
        {l.apart != null && <span className="chip chip-warn">{l.apart === "review" ? "waits for a person" : "another arm's lot"}</span>}
      </span>
      <span className="lr-lot">
        <b className="ey-n">{l.target === null ? NR : p2(l.target)}</b>
        <small>
          sells at{l.to_go_pct === null ? "" : l.to_go_pct <= 0 ? ", and the bid is at it" : `, ${l.to_go_pct.toFixed(1)}% above the bid`}
        </small>
      </span>
    </li>
  );
}

function LiveLotsCard({ t }: { t: LadderLiveArms }) {
  const next = Object.entries(t.next_buys).find(([, n]) => n !== null && n.waits === null);
  return (
    <Card
      title="The live lots"
      collapseKey="ladder-arms-live-lots"
      className="fl-w6 pf-cq"
      help={help("The live lots", [
        ["Sells at", "Each lot's own sell price, and how far the bid must rise to reach it."],
        ["What each is worth", "The open lots tab has each lot's worth and the lowest price it has seen."],
      ])}
      warnings={<BidChip funds={t.funds} today={t.date} />}
    >
      {t.lots.length === 0 ? (
        <div className="ey-none">
          <b>No live lot is held</b>
          <p>
            {next === undefined
              ? "No buy is waiting for a price."
              : `The next buy is ${next[0]} at ${p2(next[1]!.price)}${next[1]!.below_pct !== null && next[1]!.below_pct > 0 ? `, ${next[1]!.below_pct.toFixed(1)}% below the bid` : ""}.`}
          </p>
        </div>
      ) : (
        <ul className="ey-rows lr-lots">
          {t.lots.map((l) => (
            <LiveLot key={l.position_id} l={l} today={t.date} />
          ))}
        </ul>
      )}
      <Foot>
        <More to="/ladder/positions">Live open lots</More>
      </Foot>
    </Card>
  );
}

/** `follows` is null before there is a comparison: whether the twin takes live's sizes is not known yet. */
export const besideHelp = (follows: boolean | null) =>
  help("Live beside its paper twin", [
    [
      "The twin",
      follows
        ? "A paper arm that follows live's rule, funds, lot size and limits. It is a comparison, not more money."
        : follows === null
          ? "A paper arm with live's rule. It is a comparison, not more money."
          : "The paper arm with live's rule. It takes its own lot size and limits, so its dollars are not live's. It is a comparison, not more money.",
    ],
    [
      "The same days",
      "Both are counted from the later of their two first days. Lots either one sold before that are left out here and named under the table. A lot still open counts whenever it was bought.",
    ],
    [
      "Why they can differ",
      "Paper fills at the quote on record. Live fills at the broker, needs settled cash, is held back by its loss limit, and buys only while armed.",
    ],
  ]);

const longDay = (iso: string) => `${shortDay(iso)}, ${iso.slice(0, 4)}`;

export function leftOut(who: string, s: LadderBesideSide): ReactNode {
  const { days, net } = s.left_out;
  if (days.length === 0) return null;
  const when = days.length <= 3 ? [...new Set(days)].map(shortDay).join(" and ") : `${shortDay(days[0]!)} to ${shortDay(days.at(-1)!)}`;
  return (
    <p className="lr-left">
      Left out: {who} {plural(days.length, "sale")} before then ({when}, <Cash v={net} />
      ).
    </p>
  );
}

function BesideCard({ t }: { t: LadderLiveArms }) {
  const title = "Live beside its paper twin";
  const follows = t.beside?.follows ?? null;
  const chips = (
    <>
      {follows === false && (
        <WarnChip label="sizes differ" title="Not live's lot size">
          <p>No paper arm follows live&apos;s sizes, so this one buys its own. Compare the lots, not the dollars.</p>
        </WarnChip>
      )}
      <WarnChip tone="plain" label="two books, never added" title="Real money and practice">
        <p>Live is real money. The twin is paper, on the same rule{follows && " and sizes"}.</p>
      </WarnChip>
    </>
  );
  const foot = (
    <Foot>
      <More to="/ladder/history">Live history</More>
      <More to="/ladder/performance">Performance over time</More>
    </Foot>
  );
  if (t.beside === null)
    return (
      <Card title={title} collapseKey="ladder-arms-live-twin" className="fl-w6 pf-cq" help={besideHelp(follows)} warnings={chips}>
        <div className="ey-none">
          <b>Nothing to compare yet</b>
          <p>It starts once live has sent an order and its paper twin has run.</p>
        </div>
        {foot}
      </Card>
    );
  const { live, twin, from } = t.beside;
  const none = (s: LadderBesideSide) => s.open.unmarked > 0;
  const line = (label: string, of: (s: LadderBesideSide) => ReactNode, cls?: string) => (
    <li className={cls}>
      <span>{label}</span>
      <b className="ey-n">{of(live)}</b>
      <b className="ey-n">{of(twin)}</b>
    </li>
  );
  const same = live.total !== null && live.total === twin.total;
  return (
    <Card
      title={title}
      collapseKey="ladder-arms-live-twin"
      className="fl-w6 pf-cq"
      help={besideHelp(follows)}
      warnings={
        <>
          {(none(live) || none(twin)) && (
            <WarnChip label="a lot n/r" title="No price">
              <p>An open lot has no bid on record, so its book&apos;s total is n/r.</p>
            </WarnChip>
          )}
          {chips}
        </>
      }
    >
      <Lead value={<Cash v={live.total} />} unit={`live: total, sold and open.${same ? " The twin's is the same." : ""}`}>
        Net of {plural(live.sold.lots, "sold lot")}
        {live.open.open > 0 && `, plus ${plural(live.open.open, "open lot")} at the bid less the estimated fees`}.
      </Lead>
      <div className="lr-beside">
        <div className="lr-beside-cols" aria-hidden="true">
          <span />
          <span>Live</span>
          <span>Twin, paper</span>
        </div>
        <ul className="ey-rows">
          {line("Started", (s) => longDay(s.since))}
          {line(`Lots sold since ${shortDay(from)}`, (s) => s.sold.lots)}
          {line("Net of sold lots", (s) => (
            <Cash v={s.sold.net} />
          ))}
          {line("Open lots", (s) => s.open.open)}
          {line("Open lots, at the bid", (s) => (
            <Cash v={none(s) ? null : s.open.mark} />
          ))}
          {line("Fees on the open lots, est.", (s) => (
            <Cash v={none(s) ? null : s.open.fees} />
          ))}
          {line(
            "Total, sold and open",
            (s) => (
              <Cash v={s.total} />
            ),
            "is-total",
          )}
        </ul>
        {leftOut("the twin's", twin)}
        {leftOut("live's", live)}
      </div>
      {foot}
    </Card>
  );
}

/** Whether no fund of live's has a buy that can fill, and a limit is what stops it. Exported for its tests. */
export function liveStopped(t: Pick<LadderLiveArms, "next_buys">): boolean {
  const next = Object.values(t.next_buys);
  return next.length > 0 && next.every((n) => n !== null && n.waits !== null);
}

export function LadderLiveArmsView({
  res,
  status,
  absent = false,
}: {
  res: BridgedResult<LadderLiveArms> | undefined;
  status: LadderLiveStatus | undefined;
  absent?: boolean;
}) {
  if (absent)
    return (
      <Layout>
        <div className="ey-none">
          <b>Live has not run on this machine</b>
          <p>Its record starts the first time the live loop runs.</p>
        </div>
      </Layout>
    );
  if (res === undefined) return <CardWait shape="page" />;
  if (!res.ok || res.data === null) return <Unread error={res.error} what="live's rule" />;
  const t = res.data;
  const stops = liveStopped(t);
  return (
    <Layout>
      <Section
        concept="live"
        tag={null}
        question={stops ? "What rule does live trade, and why can't it buy now?" : "What rule does live trade, and where does it buy next?"}
      >
        <RuleCard t={t} stops={stops} />
        <LimitsCard t={t} status={status} />
      </Section>
      <Section concept="edge" tag={null} question="What is it waiting for, and what has it made?">
        <LiveLotsCard t={t} />
        <BesideCard t={t} />
      </Section>
    </Layout>
  );
}

/* ---------------------------------------------------------------- the tab */

export function LadderArmsTab({ mode }: { mode: TradingMode }) {
  return mode === "live" ? <LiveTab /> : <PaperTab />;
}

function PaperTab() {
  return <LadderPaperArms res={useLadderArms().data} absent={useLadder().data?.dbPresent === false} />;
}

function LiveTab() {
  return (
    <LadderLiveArmsView
      res={useLadderLiveArms().data}
      status={useLadderLiveStatus().data}
      absent={useLadderLive().data?.ledger === "absent"}
    />
  );
}

/**
 * One paper ladder arm's page: its rule, what it has made with everything counted, its ladder of sales and buys,
 * whether its one change helps (or, for live's paper twin, whether live does the same), and how long its lots take.
 * Every dollar, percent and reading is the module's own from the ladder's other tabs; the page places and words them.
 */
import { useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import type {
  BridgedResult,
  LadderArms,
  LadderArmsRow,
  LadderChange,
  LadderChanges,
  LadderCosts,
  LadderDecisions,
  LadderPerformance,
  LadderPerformanceArm,
} from "@console/shared";
import { LADDER_HOSPITAL_DAYS } from "@console/shared";
import {
  useLadderArms,
  useLadderChanges,
  useLadderCosts,
  useLadderDecisions,
  useLadderLivePerformance,
  useLadderPerformance,
} from "../../lib/api";
import { clock12 } from "../../lib/earningsToday";
import { ordinal, plural } from "../../lib/format";
import { armWords, byArmOrder } from "../../lib/ladderWords";
import { roundAxis } from "../../lib/meicRecord";
import { armHref } from "../../components/armpage/ModuleArmPage";
import { Card } from "../../components/DataTable";
import { CardWait } from "../../components/CardWait";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { fmtUsd } from "../../components/summary/kit";
import { Lead } from "../Live/PortfolioCards";
import { Legend, NR, Rows, help, shortDay } from "../Earnings/EarningsParts";
import { AxisWords } from "../Meic/MeicRecord";
import { Cash, Foot, More } from "../Meic/SummarySlide";
import { BidChip } from "./LadderArmsTab";
import { GapBar, LeftOut, LotRows, changeWords, ruleChangeWords, stateWords, whyWords } from "./LadderChangesTab";
import { ListDialog, MoreButton } from "./LadderDecisionsTab";
import { LadderHead } from "./LadderHead";
import {
  CLOSES,
  FALL_HELP,
  FallLine,
  NoPrice,
  PairCard,
  PathChart,
  TIED_HELP,
  TOTAL_HELP,
  UnpricedChip,
  apartWords,
  bridge,
  dayWords,
  dollars,
  pathLabel,
  readings,
  startWords,
  useLiveAbsent,
} from "./LadderPerformanceTab";
import { HoldCard } from "./LadderSold";
import {
  bidOf,
  LADDER_PX,
  buySaid,
  changesOf,
  fundsOf,
  gapWord,
  lotSaid,
  measuredAgainst,
  nearestSale,
  placed,
  roomSaid,
  ruleSaid,
  rungsOf,
  scaleOf,
  selling,
  type Scale,
} from "./ladderArmWords";
import { reasonWords } from "./ladderDecisionWords";

type Read<T> = BridgedResult<T> | undefined;

const PAGE_HELP = help("One ladder arm", [
  ["An arm", "One version of the ladder's rule, run on paper beside the others. The first picker opens another arm's page."],
  [
    "Paper only",
    "No order is sent for an arm. Live's own record is on every other ladder tab, under Live; its paper twin's page compares the two.",
  ],
]);

export function LadderArmHead({ name }: { name: string }) {
  return (
    <LadderHead title="One ladder arm" help={PAGE_HELP} mode="paper">
      {armWords(name) !== name && <span className="chip">{name}</span>}
    </LadderHead>
  );
}

const Layout = ({ children }: { children: ReactNode }) => (
  <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">{children}</div>
);
const p2 = (v: number) => v.toFixed(2);
/** A ladder tab on its paper side, whatever side the console opens on. */
const tab = (id: string) => `/ladder/${id}?mode=paper`;
/** Nothing to show: a read still out, or a figure that does not apply. Not on record is `NR`. */
const DASH = <span className="muted">–</span>;
const None = ({ head, children }: { head: string; children: ReactNode }) => (
  <div className="ey-none">
    <b>{head}</b>
    <p>{children}</p>
  </div>
);

/** What stands in a card whose read is out or failed; null once it has answered. */
function waits(res: Read<unknown>, what: string): ReactNode {
  if (res === undefined) return <CardWait />;
  if (res.ok && res.data !== null) return null;
  return (
    <WarnChip tone="bad" label={`${what} could not be read`} title="The ladder did not answer">
      <p>{res.error ?? "It gave no reason."}</p>
    </WarnChip>
  );
}

/* ---------------------------------------------------------------- its rule */

function RuleCard({
  t,
  name,
  a,
  p,
  since,
  onSince,
}: {
  t: LadderArms;
  name: string;
  a: LadderArmsRow | undefined;
  p: LadderPerformance | null;
  since: string | null;
  onSince: (since: string | null) => void;
}) {
  const navigate = useNavigate();
  const arms = byArmOrder(t.arms).map((x) => x.arm);
  const said = a === undefined ? null : ruleSaid(a);
  const own = a?.since ?? null;
  // The days it can be counted from start with its own first one: before it there is nothing to count.
  const starts = own === null || p === null ? [] : p.starts.filter((s) => s.date >= own);
  const part = (head: string, [first, more]: [string, string]) => (
    <div>
      <small>{head}</small>
      <b>{first}</b>
      <span>{more}</span>
    </div>
  );
  return (
    <section className="card lv-12 pf-cq" aria-label="its rule">
      <div className="lap-rule">
        <div className="lap-pick">
          <select
            className="chip review-session-select"
            aria-label="arm"
            value={name}
            onChange={(e) => navigate(armHref("ladder", e.target.value))}
          >
            {(arms.includes(name) ? arms : [...arms, name]).map((n) => (
              <option key={n} value={n}>
                {armWords(n)}
              </option>
            ))}
          </select>
          {starts.length > 0 && (
            <select
              className={`chip review-session-select ${since === null ? "" : "scope-select-off-default"}`}
              aria-label="count from"
              value={since ?? starts[0]!.date}
              onChange={(e) => onSince(e.target.value === starts[0]!.date ? null : e.target.value)}
            >
              {starts.map((s, i) => (
                <option key={s.date} value={s.date}>
                  {startWords(s, i === 0)}
                </option>
              ))}
            </select>
          )}
        </div>
        {said !== null && (
          <>
            {part("Buys", said.buys)}
            {part("Sells", said.sells)}
            {part("Room", said.room)}
          </>
        )}
        {a !== undefined && said === null && part("Switched off", ["It buys nothing now", "the page keeps its record"])}
      </div>
    </section>
  );
}

/* ---------------------------------------------------------------- its record */

const RECORD_HELP = help("Its record", [
  ...TOTAL_HELP,
  ["Net per lot sold", "The net of the lots sold over how many there were. Open lots are not in it."],
  ...FALL_HELP,
  TIED_HELP[0]!,
]);

/** The first day the figures count from, off the read itself, so it never runs ahead of them. Said once it is past the arm's own. */
const SinceChip = ({ a, since }: { a: LadderPerformanceArm; since: string }) =>
  a.since === null || since <= a.since ? null : <span className="chip">since {shortDay(since)}</span>;

export function RecordCard({ a, p }: { a: LadderPerformanceArm; p: Pick<LadderPerformance, "at" | "since"> }) {
  const name = armWords(a.arm);
  const lowest = Math.min(0, a.fall?.deepest ?? 0);
  const [sold, open] = bridge(a);
  const f = a.fall;
  return (
    <Card
      title="Its record"
      collapseKey="ladder-arm-record"
      className="lv-12 pf-cq"
      help={RECORD_HELP}
      warnings={
        <>
          <WarnChip label="sold lots alone always climb" title="Why open lots are counted">
            <p>A lot is sold only when its price is reached, so any loss sits in the open lots. The total counts both.</p>
          </WarnChip>
          {CLOSES}
          <NoPrice b={a} />
          <UnpricedChip n={a.unpriced} />
          <SinceChip a={a} since={p.since} />
          <WarnChip tone="plain" label={plural(a.sessions, "session")} title="The days counted">
            <p>
              The sessions counted, from its first day or the day picked
              {p.at === null ? "" : `, up to ${shortDay(p.at.date)}${p.at.time === "" ? "" : ` at ${clock12(p.at.time)}`}`}.
            </p>
          </WarnChip>
        </>
      }
    >
      <div className="lp-two is-live">
        <div>
          <Lead value={<Cash v={a.total} />} unit="total, sold and open">
            {plural(a.sold.lots, "lot")} sold, {a.open.open} still open
          </Lead>
          <Rows rows={[...sold, ...open]} />
          <Rows
            rows={[
              { label: "Net per lot sold", value: a.sold.lots === 0 ? "none sold" : <Cash v={a.sold.per_lot} /> },
              {
                label: f === null || f.deepest === 0 ? "Deepest fall" : `Deepest fall, ${dayWords(f)}`,
                value: f === null ? NR : f.deepest === 0 ? "none" : <Cash v={f.deepest} />,
              },
              {
                label: "Below its best now",
                value: f === null || f.below_now === null ? NR : f.below_now === 0 ? "at its best" : <Cash v={f.below_now} />,
              },
              { label: "Money tied up, average", value: a.tied_up.average === null ? NR : dollars(a.tied_up.average) },
              {
                label: a.room?.dollars == null ? "Most tied up" : `Most, of the ${dollars(a.room.dollars)} ceiling`,
                value: a.tied_up.most === null ? NR : dollars(a.tied_up.most),
              },
            ]}
          />
        </div>
        <div>
          <PathChart points={a.points} label={pathLabel(name, a)} />
          <div className="rc-plot lap-fall">
            <div className="rc-y" aria-hidden="true">
              <span style={{ top: 0 }}>$0</span>
              {lowest < 0 && <span style={{ top: "96%" }}>-{dollars(-lowest)}</span>}
            </div>
            <FallLine b={a} axis={readings([a])} lowest={lowest} tall />
          </div>
          <Legend items={[["lp-key-fall", "below its best total"]]} />
        </div>
      </div>
      <Foot>
        <More to={tab("history")}>Every lot sold</More>
        <More to={tab("performance")}>Performance</More>
        <More to={tab("costs")}>Costs</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- its ladder */

const LADDER_HELP = help("Its ladder now", [
  ["Height", "How far the price must move from the bid, in percent. Every fund is on the same scale, so the distances compare."],
  [
    "Green rungs",
    "The price each open lot sells at. A lot of an arm that is off, or of a fund the ladder dropped, has none: it is not being sold.",
  ],
  ["Dashed rung", "The next price at which the arm buys. None is drawn while a limit stops it."],
  ["Slots", "The lots open in each fund, out of the most it may hold."],
  [`Old`, `Held more than ${String(LADDER_HOSPITAL_DAYS)} days: the mark of the group whose rule this is. Nothing acts on it.`],
]);

const pctSaid = (v: number) => `${v > 0 ? "+" : v < 0 ? "-" : ""}${Math.abs(v).toFixed(1)}%`;

function FundLadder({ a, t, symbol, scale }: { a: LadderArmsRow; t: LadderArms; symbol: string; scale: Scale }) {
  const rungs = rungsOf(a, t.funds, symbol);
  const at = placed(rungs, scale);
  const held = a.held[symbol] ?? 0;
  const cap = a.room?.per_fund.find((f) => f.symbol === symbol)?.lots ?? 0;
  const y = (v: number) => `${(((scale.hi - v) / (scale.hi - scale.lo)) * LADDER_PX).toFixed(1)}px`;
  const said = rungs.map((r) => `${r.words} ${p2(r.price)}${r.kind === "bid" ? "" : `, ${pctSaid(r.at)}`}`).join("; ");
  return (
    <div>
      <div className="lap-fund">
        <b className="ey-id">{symbol}</b>
        <span className="lr-sq" aria-hidden="true">
          {Array.from({ length: Math.max(held, cap) }, (_, i) => (
            <i key={i} className={i < held ? "is-on" : undefined} />
          ))}
        </span>
        <small>{cap === 0 ? `${String(held)} open` : `${String(held)} of ${String(cap)} open`}</small>
      </div>
      {rungs.length === 0 ? (
        <p className="muted">No bid on record, so no distance can be worked out.</p>
      ) : (
        <div className="lap-ladder" style={{ height: `${String(LADDER_PX)}px` }} role="img" aria-label={`${symbol}: ${said}`}>
          {scale.marks.map((v) => (
            <em key={v} className="lap-mark ey-n" style={{ top: y(v) }}>
              {v > 0 ? "+" : ""}
              {v}%
            </em>
          ))}
          <i className="lap-poles" />
          <svg aria-hidden="true" viewBox={`0 0 14 ${String(LADDER_PX)}`} preserveAspectRatio="none">
            {rungs.map((r, i) => (
              <path key={r.key} d={`M0 ${at[i]!.y.toFixed(1)} L14 ${at[i]!.label.toFixed(1)}`} />
            ))}
          </svg>
          {rungs.map((r, i) => (
            <i key={r.key} className={`lap-rung is-${r.kind}`} style={{ top: `${at[i]!.y.toFixed(1)}px` }} />
          ))}
          {rungs.map((r, i) => (
            <span key={r.key} className={`lap-label is-${r.kind}`} style={{ top: `${at[i]!.label.toFixed(1)}px` }}>
              <b className="ey-n">{p2(r.price)}</b>
              <span>{r.words}</span>
              <small>{r.more}</small>
              {r.kind !== "bid" && <em className="ey-n">{pctSaid(r.at)}</em>}
            </span>
          ))}
        </div>
      )}
      <p className="lap-room">{roomSaid(a, t.funds, symbol, t.live_funds)}</p>
    </div>
  );
}

function Lots({ a, funds }: { a: LadderArmsRow; funds: LadderArms["funds"] }) {
  const o = a.open;
  if (a.lots.length === 0)
    return (
      <None head="No lot is open">
        {a.rule === null ? "It is switched off, so it buys no other." : "It holds nothing until the price reaches its next step."}
      </None>
    );
  const part = (o?.unmarked ?? 0) > 0;
  return (
    <div>
      <div className="lap-lots-cols" aria-hidden="true">
        <span>Lot</span>
        <span>Paid</span>
        <span>Sells at</span>
        <span>At the bid</span>
      </div>
      <ul className="ey-rows lap-lots" aria-label="its open lots">
        {[...a.lots]
          .sort((x, y) => y.days - x.days)
          .map((l) => (
            <li key={l.position_id}>
              <span>
                <b>
                  {l.shares} {l.symbol}
                </b>
                <small>
                  {shortDay(l.bought_session)}, {l.days === 0 ? "today" : plural(l.days, "day")}
                  {l.old && <em title={`Held more than ${String(LADDER_HOSPITAL_DAYS)} days. Nothing acts on it.`}> old</em>}
                </small>
              </span>
              <span className="ey-n">{p2(l.price)}</span>
              <span className="ey-n">{!selling(a, funds, l.symbol) ? DASH : l.target === null ? NR : p2(l.target)}</span>
              <span className="ey-n">
                <Cash v={l.mark} />
              </span>
            </li>
          ))}
      </ul>
      {o !== null && (
        <Rows
          rows={[
            { label: `${plural(o.open, "open lot")} at the bid`, value: <Cash v={part ? null : o.mark} /> },
            { label: "Buying and selling them, estimated", value: <Cash v={part ? null : o.fees} /> },
            { label: "Open lots, after fees", value: <Cash v={part ? null : o.net} />, total: true },
          ]}
        />
      )}
    </div>
  );
}

export function LadderCard({ a, t }: { a: LadderArmsRow; t: LadderArms }) {
  const funds = fundsOf(a, t.funds);
  const all = funds.flatMap((s) => rungsOf(a, t.funds, s));
  const scale = scaleOf(all.map((r) => r.at));
  const has = (kind: string) => all.some((r) => r.kind === kind);
  const known = t.funds.filter((f) => funds.includes(f.symbol));
  const stale = funds.filter((s) => !known.some((f) => f.symbol === s) && bidOf(a, t.funds, s) !== null);
  const next = nearestSale(a, t.funds);
  const sells = a.lots.filter((l) => selling(a, t.funds, l.symbol));
  const past = sells.filter((l) => l.stage !== "gain").length;
  const kept = a.lots.length - sells.length;
  const slots = funds.map((s) => [a.held[s] ?? 0, a.room?.per_fund.find((f) => f.symbol === s)?.lots ?? 0] as const);
  const legend: Array<[string, string]> = [
    ...(has("sale") ? [["lap-key-sale", "sells a lot"] as [string, string]] : []),
    ...(has("bid") ? [["lap-key-bid", all.some((r) => r.words === "bid now") ? "bid now" : "last bid read"] as [string, string]] : []),
    ...(has("buy") ? [["lap-key-buy", "buys a lot"] as [string, string]] : []),
    ...(slots.some(([n]) => n > 0) ? [["lr-key-slot", "open lot"] as [string, string]] : []),
    ...(slots.some(([n, cap]) => cap > n) ? [["lr-key-free", "free slot"] as [string, string]] : []),
  ];
  return (
    <Card
      title="Its ladder now"
      collapseKey="ladder-arm-ladder"
      className="lv-12 pf-cq"
      help={LADDER_HELP}
      warnings={
        <>
          {a.open !== null && <NoPrice b={{ open: a.open }} />}
          {past > 0 && (
            <WarnChip label={`${plural(past, "lot")} past its full gain`} title="A falling target">
              <p>Held so long that the arm now asks breakeven, or less than it paid, instead of its full gain.</p>
            </WarnChip>
          )}
          {kept > 0 && (
            <WarnChip label={`${plural(kept, "lot")} not being sold`} title="Held, with no sale waiting">
              <p>The loop sells only for an arm that runs, on a fund the ladder still trades. Any other lot stays open at any price.</p>
            </WarnChip>
          )}
          <span className="chip">distance from the bid</span>
          {known.length > 0 && <BidChip funds={known} today={t.date} />}
          {stale.length > 0 && (
            <WarnChip label={`${stale.join(", ")}: old bid`} title="A fund no longer read">
              <p>The ladder stopped reading this price when it dropped the fund. It is the last one a lot was marked at.</p>
            </WarnChip>
          )}
        </>
      }
    >
      {a.lots.length === 0 ? (
        <Lead value="No lot" unit="is open">
          {buySaid(a)}
        </Lead>
      ) : sells.length === 0 ? (
        <Lead value={plural(a.lots.length, "lot")} unit="held, and not being sold">
          {buySaid(a)}
        </Lead>
      ) : next === null ? (
        <Lead value={NR} unit="to its nearest sale">
          No open lot has a bid. {buySaid(a)}
        </Lead>
      ) : (
        <Lead
          value={next.to_go_pct <= 0 ? "At its price" : `${next.to_go_pct.toFixed(1)}% to go`}
          unit={
            next.to_go_pct <= 0 ? `${next.symbol} sells at ${p2(next.price)}` : `to its nearest sale, ${next.symbol} at ${p2(next.price)}`
          }
        >
          {buySaid(a)}
        </Lead>
      )}
      <div className={funds.length < 2 ? "lap-now is-one" : "lap-now"}>
        <div className="lap-ladders">
          {funds.map((s) => (
            <FundLadder key={s} a={a} t={t} symbol={s} scale={scale} />
          ))}
        </div>
        <Lots a={a} funds={t.funds} />
      </div>
      {legend.length > 0 && <Legend items={legend} />}
      <Foot>
        <More to={tab("positions")}>Every open lot</More>
        <More to={tab("summary")}>Today&apos;s levels</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- its one change */

const GAP_HELP = help("What its change is worth", [
  ["What is compared", "This arm and the one it changes a rule of, over only the lots bought since the later of the two began."],
  [
    "The bar",
    "How much more this arm's total moved than the other's in a session, on average, with its 95% range. A range that holds zero can be chance.",
  ],
  ["Ahead or behind", "Said only after 10 shared sessions, with the whole range on one side of zero."],
  ["Not proof of an edge", "An arm can be ahead of another and still lose money. The rule itself failed its tests on past prices."],
]);

export function GapCard({ c, least }: { c: LadderChange; least: number }) {
  const { tone } = stateWords(c, least);
  const left = c.left_out.own + c.left_out.against;
  const range = c.range;
  return (
    <Card
      title={`Against ${armWords(c.against)}`}
      collapseKey="ladder-arm-gap"
      className="fl-w6 pf-cq"
      help={GAP_HELP}
      warnings={
        <>
          {c.unpriced > 0 && <UnpricedChip n={c.unpriced} />}
          {left > 0 && c.since !== null && (
            <WarnChip
              tone="plain"
              label={`${plural(left, "earlier lot")} left out`}
              title={c.restarted ? "Bought before a rule changed" : "Bought before both ran"}
            >
              <LeftOut c={c} />
            </WarnChip>
          )}
          <span className="chip">{c.differs.length > 1 ? `${String(c.differs.length)} rules differ` : "one rule differs"}</span>
          {c.to !== null && <span className="chip">to {shortDay(c.to)}&apos;s close</span>}
        </>
      }
    >
      <Lead
        value={<span className={tone === "" ? undefined : `is-${tone}`}>{gapWord(c, least)}</span>}
        unit={`against ${armWords(c.against)}`}
      >
        {whyWords(c, least)}
      </Lead>
      {range !== null && (
        <div className="lap-gap">
          <GapBar c={c} axis={roundAxis(range)} />
          <AxisWords axis={roundAxis(range)} />
          <Legend
            items={[
              c.state !== "ready"
                ? ["rg-gray", range[0] <= 0 && range[1] >= 0 ? "95% range, holds zero" : "95% range"]
                : c.direction === "better"
                  ? ["is-worthless", "95% range, above zero"]
                  : ["is-stopped", "95% range, under zero"],
              ["ldc-key-mark", "average"],
            ]}
          />
        </div>
      )}
      <Rows
        rows={[
          { label: "What it does differently", value: <span className="lap-said">{changeWords(c)}</span> },
          { label: "Sessions both ran", value: String(c.sessions) },
          { label: "Gap, sold and open", value: <Cash v={c.gap} /> },
          { label: "Gap per session", value: c.mean === null ? NR : <Cash v={c.mean} /> },
          { label: "95% range", value: range === null ? NR : `${fmtUsd(range[0])} to ${fmtUsd(range[1])}` },
        ]}
      />
      <Foot>
        <More to={tab("changes")}>Every change</More>
        <More to={armHref("ladder", c.against)}>{armWords(c.against)}</More>
      </Foot>
    </Card>
  );
}

const APART_HELP = help("The lots behind the gap", [
  ["What is listed", "Each buy only one of the two made, or that came out differently, the biggest differences first."],
  ["The figure", "What this arm made on the lot less what the other did. A sold lot is net; an open one is at the bid, before fees."],
  ["Adding up", "The lots and the open lots' fees come to the gap in the card beside this one."],
]);

export function ApartCard({ c }: { c: LadderChange }) {
  const [all, setAll] = useState(false);
  const t = c.lots;
  const differ = t === null || c.gap === null ? 0 : t.differ;
  return (
    <Card
      title="The lots behind the gap"
      collapseKey="ladder-arm-lots"
      className="fl-w6 pf-cq"
      help={APART_HELP}
      warnings={
        differ > 0 && t !== null ? (
          <WarnChip tone="plain" label={differ === 1 ? "1 lot differs" : `${String(differ)} lots differ`} title="The others came out alike">
            <p>{plural(t.alike.sold + t.alike.open, "other lot")} came out the same in both arms.</p>
          </WarnChip>
        ) : undefined
      }
    >
      {t === null || c.gap === null || t.differ + t.alike.sold + t.alike.open === 0 ? (
        <None head="Nothing to set side by side yet">
          Only lots bought since both arms began, or since a rule last changed, are listed.
        </None>
      ) : t.differ === 0 ? (
        <None head="Both arms made the same trades">No lot came out differently, so there is no gap.</None>
      ) : (
        <>
          <ul className="ey-rows lap-apart">
            {t.rows.slice(0, t.differ - t.more.lots).map((r, i) => (
              <li key={`${r.symbol} ${r.bought} ${r.time ?? ""} ${String(i)}`}>
                <span>
                  <b>{r.symbol}</b>
                  <small>bought {shortDay(r.bought)}</small>
                </span>
                <span>{lotSaid(r)}</span>
                <b className="ey-n">
                  <Cash v={r.diff} />
                </b>
              </li>
            ))}
          </ul>
          <Rows
            rows={[
              ...(t.more.lots > 0
                ? [
                    {
                      label: `The other ${plural(t.more.lots, "lot")} that ${t.more.lots === 1 ? "differs" : "differ"}`,
                      value: <Cash v={t.more.diff} />,
                    },
                  ]
                : []),
              { label: "Gap in the open lots' fees, estimated", value: <Cash v={t.fees} /> },
              { label: "Gap, sold and open", value: <Cash v={c.gap} />, total: true },
            ]}
          />
          <Foot>
            <MoreButton n={t.differ} onOpen={() => setAll(true)}>
              {t.differ === 1 ? "The two sides" : "Every lot that differs"}
            </MoreButton>
          </Foot>
          {all && (
            <ListDialog
              kick="paper"
              title={`${armWords(c.arm)}, against ${armWords(c.against)}: every lot that differs`}
              wide
              onClose={() => setAll(false)}
            >
              <div className="lx-cq">
                <LotRows c={c} rows={t.rows} />
              </div>
            </ListDialog>
          )}
        </>
      )}
    </Card>
  );
}

const AGAINST_HELP = help("Arms measured against it", [
  [
    "Why they are here",
    "Each of these arms trades by this one's rule but for what its line says. The gap is that arm's total less this one's.",
  ],
  ["The words", "Ahead or behind is said only after 10 shared sessions, with the whole 95% range on one side of zero."],
]);

export function MeasuredCard({ rows, least }: { rows: LadderChange[]; least: number }) {
  return (
    <Card title="Arms measured against it" collapseKey="ladder-arm-against" className="lv-12 pf-cq" help={AGAINST_HELP}>
      <ul className="ey-rows lap-against">
        {rows.map((c) => {
          const { word, tone } = stateWords(c, least);
          return (
            <li key={c.arm}>
              <span>
                <Link className="lr-arm" to={armHref("ladder", c.arm)}>
                  {armWords(c.arm)}
                </Link>
                <small>{changeWords(c)}</small>
              </span>
              <span>
                <b className="ey-n">
                  <Cash v={c.gap} />
                </b>
                <small>gap, {plural(c.sessions, "session")}</small>
              </span>
              <span>
                <span className={tone === "" ? "chip" : `chip chip-${tone}`}>{word}</span>
              </span>
            </li>
          );
        })}
      </ul>
      <Foot>
        <More to={tab("changes")}>Every change</More>
      </Foot>
    </Card>
  );
}

/** Its change, the arms that change a rule of it, or nothing where it is neither. */
export function ChangeSections({ arm, res }: { arm: string; res: Read<LadderChanges> }) {
  const out = waits(res, "changes");
  if (out !== null)
    return (
      <Section concept="edge" tag={null} question="What is it measured against?">
        <Card title="Its place among the changes" collapseKey="ladder-arm-gap" className="lv-12 pf-cq">
          {out}
        </Card>
      </Section>
    );
  const t = res!.data!;
  const c = t.changes.find((x) => x.arm === arm);
  const against = measuredAgainst(t, arm);
  return (
    <>
      {c !== undefined && (
        <Section concept="edge" tag={null} question={c.differs.length > 1 ? "Are its changes helping?" : "Is its one change helping?"}>
          <GapCard c={c} least={t.min_sessions} />
          <ApartCard c={c} />
        </Section>
      )}
      {against.length > 0 && (
        <Section concept="edge" tag={null} question="Which changes are measured against it?">
          <MeasuredCard rows={against} least={t.min_sessions} />
        </Section>
      )}
    </>
  );
}

/** Live's own reads are asked for on its twin's page alone. */
function TwinSection() {
  return (
    <Section concept="live" tag={null} question="Is live doing the same?">
      <PairCard res={useLadderLivePerformance(null).data} absent={useLiveAbsent()} live={false} />
    </Section>
  );
}

/* ---------------------------------------------------------------- how long, and what it missed */

export function HoldTimes({ a, since }: { a: LadderPerformanceArm; since: string }) {
  const n = a.sold.bands.reduce((x, y) => x + y, 0);
  return (
    <HoldCard
      a={a}
      className="fl-w6"
      title="How long its lots take to sell"
      collapseKey="ladder-arm-hold"
      chips={<SinceChip a={a} since={since} />}
      lead={
        n === 0 ? undefined : (
          <div className="lap-lead">
            <Lead value={`${String(a.sold.bands[0] + a.sold.bands[1])} of ${String(n)}`} unit="sold within 4 days" />
          </div>
        )
      }
      foot={
        <Foot>
          <More to={tab("history")}>Every lot sold</More>
        </Foot>
      }
    />
  );
}

const MISSED_HELP = help("Buys it missed, and rule changes", [
  [
    "A missed buy",
    "The price reached the arm's step and a limit stopped the buy: once for each fund on each day, with the first limit that stopped it.",
  ],
  ["The days", "Every full session since the arm began. Half days are left out."],
  ["Rule changes", "The changes on record that touched this arm since it began."],
]);

export function MissedCard({
  arm,
  since,
  decisions,
  changes,
}: {
  arm: string;
  since: string | null;
  decisions: Read<LadderDecisions>;
  changes: Read<LadderChanges>;
}) {
  const d = decisions?.data?.arms.find((x) => x.arm === arm);
  const skips = Object.entries(d?.skips ?? {});
  const total = skips.reduce((n, [, v]) => n + v, 0);
  const rules = changes?.data ? changesOf(changes.data.rules, arm, since) : [];
  return (
    <Card
      title="Buys it missed, and rule changes"
      collapseKey="ladder-arm-missed"
      className="fl-w6 pf-cq"
      help={MISSED_HELP}
      warnings={<span className="chip">once per fund per day</span>}
    >
      {waits(decisions, "decisions") ??
        (d === undefined ? (
          <None head="Not counted while it is off">Missed buys are listed for the arms that run.</None>
        ) : (
          <>
            <Lead value={String(total)} unit={total === 1 ? "buy skipped" : "buys skipped"}>
              {total === 0
                ? `No limit held one back in ${plural(d.sessions, "full session")}.`
                : `In ${plural(d.sessions, "full session")}.`}
            </Lead>
            <Rows rows={skips.map(([why, n]) => ({ label: reasonWords(why), value: String(n) }))} />
          </>
        ))}
      <h4 className="lap-sub">Rules that changed</h4>
      {waits(changes, "rule changes") ??
        (rules.length === 0 ? (
          <p className="muted">None on record since it began.</p>
        ) : (
          <ul className="ey-rows lap-rules">
            {rules.map((r) => {
              const { title, now } = ruleChangeWords(r, false);
              return (
                <li key={`${r.date} ${r.key}`}>
                  <span className="ey-n">{shortDay(r.date)}</span>
                  <span>
                    <b>{title}</b>
                    {now !== null && now !== "" && <small>{now}</small>}
                  </span>
                </li>
              );
            })}
          </ul>
        ))}
      <Foot>
        <More to={tab("decisions")}>Decisions</More>
        <More to={tab("changes")}>Every rule change</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- the rest */

const REST_HELP = help("Everything else about it", [
  [
    "The figures",
    "Each is over the arm's whole record, whatever day the page counts from, except the buys in Decisions: those are one session's.",
  ],
  [
    "The tabs",
    "Lots sold, open lots, performance and decisions open with this arm picked. For an arm that is off, Open lots lists it only while it holds one, and Decisions only on a day it acted. Costs and arms list every arm.",
  ],
]);

type RestRow = [to: string, label: string, asks: string, figure: ReactNode, words: string];

export function restRows({
  a,
  t,
  p,
  decisions,
  costs,
}: {
  a: LadderArmsRow;
  t: LadderArms;
  p: LadderPerformance;
  /** Undefined until read; null where it could not be. */
  decisions: LadderDecisions | null | undefined;
  costs: LadderCosts | null | undefined;
}): RestRow[] {
  const own = p.arms.find((x) => x.arm === a.arm);
  const ranked = p.arms.filter((x) => x.rank !== null).length;
  const d = decisions?.arms.find((x) => x.arm === a.arm);
  const bought = d === undefined ? null : Object.values(d.steps).reduce((n, s) => n + s.bought, 0);
  const share = costs?.arms.find((x) => x.arm === a.arm)?.share_pct ?? null;
  const on = !decisions ? "" : decisions.date === decisions.today.date ? " today" : ` on ${shortDay(decisions.date)}`;
  return [
    [tab("history"), "Lots sold", "What did each sale make?", a.sold.lots, a.sold.lots === 1 ? "lot" : "lots"],
    [tab("positions"), "Open lots", "How far is each from its sale?", a.lots.length, a.lots.length === 1 ? "lot" : "lots"],
    [
      tab("performance"),
      "Performance",
      "Where does it stand among the arms?",
      own?.rank == null ? "not ranked" : `${ordinal(own.rank)} of ${String(ranked)}`,
      own === undefined ? "" : own.rank !== null ? "by total" : own.apart === "twin" ? "its lots are live's size" : apartWords(own),
    ],
    costs === null
      ? [tab("costs"), "Costs", "What did fees take?", NR, "could not be read"]
      : [
          tab("costs"),
          "Costs",
          "What did fees take?",
          share === null ? DASH : `${share.toFixed(2)}%`,
          costs !== undefined && share === null ? "no gross to take it from" : "of its gross",
        ],
    decisions !== undefined && decisions !== null && d === undefined
      ? [tab("decisions"), "Decisions", "What did the loop do?", DASH, "not listed while it is off"]
      : decisions === null
        ? [tab("decisions"), "Decisions", "What did the loop do?", NR, "could not be read"]
        : [tab("decisions"), "Decisions", "What did the loop do?", bought ?? DASH, `${bought === 1 ? "buy" : "buys"}${on}`],
    [tab("arms"), "Every arm", "How do their rules differ?", t.arms.length, t.arms.length === 1 ? "arm" : "arms"],
  ];
}

function RestCard({ rows, picks }: { rows: RestRow[]; picks: boolean }) {
  return (
    <Card
      title="Everything else about it"
      collapseKey="ladder-arm-rest"
      className="lv-12 ss-card"
      help={REST_HELP}
      warnings={picks ? <span className="chip">opens on this arm</span> : undefined}
    >
      <ul className="ap-rest">
        {rows.map(([to, label, asks, figure, words]) => (
          <li key={label}>
            <Link to={to}>
              <span>
                <b>{label}</b>
                <small>{asks}</small>
              </span>
              <span>
                <b>{figure}</b>
                <small>{words}</small>
              </span>
              <i aria-hidden="true">›</i>
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/* ---------------------------------------------------------------- the page */

export interface ArmReads {
  arms: Read<LadderArms>;
  /** Counted from the day picked, and over the whole record. */
  performance: Read<LadderPerformance>;
  whole: Read<LadderPerformance>;
  changes: Read<LadderChanges>;
  decisions: Read<LadderDecisions>;
  costs: Read<LadderCosts>;
}

export function LadderArmView({
  name,
  reads,
  since,
  onSince,
  twin = <TwinSection />,
}: {
  name: string;
  reads: ArmReads;
  since: string | null;
  onSince: (since: string | null) => void;
  /** Live beside its twin: drawn on the twin's page alone. */
  twin?: ReactNode;
}) {
  const { arms, performance, whole, changes, decisions, costs } = reads;
  if (arms === undefined) return <CardWait shape="page" />;
  if (!arms.ok || arms.data === null) return <Layout>{waits(arms, "this arm")}</Layout>;
  const t = arms.data;
  const a = t.arms.find((x) => x.arm === name);
  const rule = <RuleCard t={t} name={name} a={a} p={whole?.data ?? null} since={since} onSince={onSince} />;
  if (a === undefined)
    return (
      <Layout>
        <Section concept="stand" tag={null} question="Which arm is this?">
          {rule}
          <Card title="Its record" collapseKey="ladder-arm-record" className="lv-12 pf-cq">
            <None head={`No record of an arm called ${name}`}>It may be switched off with no lot ever bought. Pick another above.</None>
          </Card>
        </Section>
      </Layout>
    );
  const p = performance?.data ?? null;
  const own = p?.arms.find((x) => x.arm === name);
  const out = waits(performance, "its record");
  return (
    <Layout>
      <Section concept="stand" tag={null} question="What is its rule?">
        {rule}
      </Section>
      <Section concept="hist" tag={null} question="What has it made, with everything counted?">
        {out !== null || p === null || own === undefined || own.since === null ? (
          <Card title="Its record" collapseKey="ladder-arm-record" className="lv-12 pf-cq">
            {out ?? <None head="No lot yet">Its record starts with the first lot it buys.</None>}
          </Card>
        ) : (
          <RecordCard a={own} p={p} />
        )}
      </Section>
      <Section concept="risk" tag={null} question="What does it hold, and what is it waiting for?">
        <LadderCard a={a} t={t} />
      </Section>
      {name === t.twin_arm ? twin : <ChangeSections arm={name} res={changes} />}
      <Section concept="room" tag={null} question="How long do its lots take, and what did it miss?">
        {own !== undefined && p !== null && <HoldTimes a={own} since={p.since} />}
        <MissedCard arm={name} since={a.since} decisions={decisions} changes={changes} />
      </Section>
      {whole?.data && (
        <Section concept="hist" tag={null} question="Where is the rest?">
          <RestCard
            picks={a.rule !== null || a.lots.length > 0}
            rows={restRows({ a, t, p: whole.data, decisions: decisions?.data, costs: costs?.data })}
          />
        </Section>
      )}
    </Layout>
  );
}

export function LadderArmPage({ name }: { name: string }) {
  const [since, setSince] = useState<string | null>(null);
  const reads: ArmReads = {
    arms: useLadderArms().data,
    performance: useLadderPerformance(since).data,
    whole: useLadderPerformance(null).data,
    changes: useLadderChanges().data,
    decisions: useLadderDecisions(null).data,
    costs: useLadderCosts().data,
  };
  return <LadderArmView name={name} reads={reads} since={since} onSince={setSince} />;
}

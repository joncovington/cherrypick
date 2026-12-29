/**
 * The ladder's open lots tab: every lot held now, how far each is from its sale and how low it has been, and
 * how much more may be bought. Paper opens on live's paper twin, one arm at a time, since the arms share fills;
 * live is the live ledger. Every dollar, limit and count is the module's (`cli held`).
 */
import { useId, type ReactNode } from "react";
import type {
  BridgedResult,
  LadderHeld,
  LadderHeldArm,
  LadderHeldBook,
  LadderHeldFund,
  LadderHeldLot,
  LadderHeldRoom,
  LadderLiveHeld,
  LadderLiveStatus,
  TradingMode,
} from "@console/shared";
import { LADDER_HOSPITAL_DAYS } from "@console/shared";
import { useLadder, useLadderHeld, useLadderLive, useLadderLiveHeld, useLadderLiveStatus } from "../../lib/api";
import { clock12 } from "../../lib/earningsToday";
import { fmtCash, plural } from "../../lib/format";
import { armWords, priceTicks } from "../../lib/ladderWords";
import { Card } from "../../components/DataTable";
import { CardWait } from "../../components/CardWait";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { fmtUsdPlain } from "../../components/summary/kit";
import { Lead } from "../Live/PortfolioCards";
import { Legend, NR, Rows, help, shortDay, type Row } from "../Earnings/EarningsParts";
import { Cash, Fig, Foot, More } from "../Meic/SummarySlide";
import { LadderHead, Unread } from "./LadderHead";

const p2 = (v: number) => v.toFixed(2);
const pc = (v: number) => `${v.toFixed(2)}%`;

const LOTS_PAGE_HELP = help("Ladder open lots", [
  ["Every lot held now", "Each lot bought and not yet sold, at its fund's bid. Lots already sold are on the history tab."],
  [
    "Paper and Live",
    "Paper is the practice record of every arm. Live is the real account, which follows one arm's rule. The two are never added together.",
  ],
  ["No stop", "A lot is sold only at its sell price. A lot that keeps falling is kept."],
]);

export function LadderLotsHead({ mode, onMode }: { mode: TradingMode; onMode: (m: TradingMode) => void }) {
  return <LadderHead title="Ladder open lots" help={LOTS_PAGE_HELP} mode={mode} onMode={onMode} />;
}

/* ---------------------------------------------------------------- paper: whose lots */

const RULES: Record<string, string> = {
  once: "One lot a session",
  session: "Every session",
  chain: "From the last lot",
  close_reset: "Every close",
};

/** The arms by what makes them buy, never ranked; a rule with no words here keeps its own name, last. */
export function byRule(arms: readonly LadderHeldArm[]): Array<[string, LadderHeldArm[]]> {
  const known = Object.keys(RULES);
  const entries = [...new Set(arms.map((a) => a.entry))].sort(
    (a, b) => ((known.indexOf(a) + known.length + 1) % (known.length + 1)) - ((known.indexOf(b) + known.length + 1) % (known.length + 1)),
  );
  return entries.map((e) => [RULES[e] ?? e.replace(/_/g, " "), arms.filter((a) => a.entry === e)]);
}

/** The arm the page reads: the one picked, else live's twin, else the first. */
export function shownArm(held: LadderHeld, picked: string | null): LadderHeldArm | null {
  const at = (name: string | null) => held.arms.find((a) => a.arm === name);
  return at(picked) ?? at(held.twin_arm) ?? held.arms[0] ?? null;
}

function ArmPick({ held, shown, onArm }: { held: LadderHeld; shown: string; onArm: (arm: string) => void }) {
  const most = Math.max(...held.arms.map((a) => Math.abs(a.book.mark ?? 0)), 0);
  return (
    <Card
      title="Pick an arm"
      collapseKey="ladder-lots-arms"
      className="lv-12 pf-cq"
      help={help("Pick an arm", [
        ["The rows", "Each arm's open lots and what they are up or down at the bid, before fees. Press an arm to read its lots below."],
        ["The order", "Arms are grouped by what makes them buy. Nothing here ranks them."],
      ])}
      warnings={
        <WarnChip tone="plain" label="never added together" title="The arms share fills">
          <p>One lot can be in several of them.</p>
        </WarnChip>
      }
    >
      <div className="lo-arms-cols" aria-hidden="true">
        <span>Arm</span>
        <span>Open</span>
        <span>Over {LADDER_HOSPITAL_DAYS} days</span>
        <span />
        <span>Up or down at the bid</span>
      </div>
      {byRule(held.arms).map(([rule, arms]) => (
        <div key={rule} className="lo-rule">
          <h4>{rule}</h4>
          <ul className="ey-rows ly-arms lo-arms">
            {arms.map((a) => (
              <li key={a.arm} className={a.arm === shown ? "is-on" : undefined}>
                <span>
                  <button type="button" aria-pressed={a.arm === shown} onClick={() => onArm(a.arm)}>
                    {armWords(a.arm)}
                  </button>
                  {!a.enabled && <span className="chip">switched off</span>}
                </span>
                <span className="ey-n">
                  {a.book.open}
                  <em> open</em>
                </span>
                <span className="ey-n muted">
                  {a.book.over_18}
                  <em> over {LADDER_HOSPITAL_DAYS} days</em>
                </span>
                <i className="lo-size" aria-hidden="true">
                  {a.book.mark !== null && a.book.mark !== 0 && (
                    <i className={a.book.mark < 0 ? "ey-lost" : "ey-kept"} style={{ width: pc((Math.abs(a.book.mark) / most) * 100) }} />
                  )}
                </i>
                <b className="ey-n">
                  {a.book.open === 0 ? <span className="muted">no lot</span> : <Cash v={a.book.mark} />}
                  {a.book.unmarked > 0 && a.book.mark !== null && <small> {a.book.unmarked} n/r</small>}
                </b>
              </li>
            ))}
          </ul>
        </div>
      ))}
      <Foot>
        <More to="/ladder/arms">Every arm</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- what is held, and its worth */

const WORTH_HELP = help("Open lots, at the bid", [
  [
    "At the bid",
    "What the open lots would sell for at the bid, less what they cost, before any fee. The paper loop records the bid each minute; outside its hours a fresher overnight bid is used where there is one, and says so.",
  ],
  [
    "After fees",
    "The same less what buying and selling them costs by the fee schedule. The today tab's “Total, sold and open” counts the open lots this way.",
  ],
  ["n/r", "A lot whose fund has no bid on record has no worth. It is left out of the sums and named, never counted as a loss."],
  ["Nearest sale", "The least any lot's bid must rise to reach its sell price."],
]);

const and = (xs: readonly string[]) => (xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs.at(-1)!}`);

function WorthCard({ book, funds, arm, none }: { book: LadderHeldBook; funds: LadderHeldFund[]; arm: string | null; none: ReactNode }) {
  const chip = arm === null ? null : <span className="chip">{armWords(arm)}</span>;
  const foot = (
    <Foot>
      <More to="/ladder/history">Lots already sold</More>
      <More to="/ladder/performance">Performance</More>
    </Foot>
  );
  if (book.open === 0)
    return (
      <Card title="Open lots, at the bid" collapseKey="ladder-lots-worth" className="lv-12 pf-cq" help={WORTH_HELP} warnings={chip}>
        <div className="ey-none">{none}</div>
        {foot}
      </Card>
    );
  const some = book.unmarked > 0;
  const rows: Row[] = [
    { label: some ? "Paid for the lots with a price" : "Paid for the lots", value: book.cost === null ? NR : fmtCash(book.cost) },
    { label: "Worth at the bid", value: book.worth === null ? NR : fmtUsdPlain(book.worth) },
    { label: "Up or down at the bid", value: <Cash v={book.mark} /> },
    { label: "Fees, buying and selling, estimated", value: <Cash v={book.fees} /> },
    { label: "After fees", value: <Cash v={book.net} />, total: true },
  ];
  return (
    <Card title="Open lots, at the bid" collapseKey="ladder-lots-worth" className="lv-12 pf-cq" help={WORTH_HELP} warnings={chip}>
      <div className="lo-worth">
        <div>
          <Lead value={<Cash v={book.mark} />} unit="at the bid">
            {plural(book.open, "lot")} open on {and(funds.map((f) => f.symbol))}, before fees.
          </Lead>
          {some && (
            <p className="lo-after ly-warn">
              {plural(book.unmarked, "lot")} n/r, cost {fmtUsdPlain(-book.unmarked_cost)}, left out.
            </p>
          )}
        </div>
        <dl className="mt-figs ey-figs lo-figs">
          <Fig label="Nearest sale">
            {book.nearest_pct === null ? NR : book.nearest_pct <= 0 ? "at its price" : `${book.nearest_pct.toFixed(1)}% up`}
          </Fig>
          <Fig label="Oldest lot">{book.oldest_days === null ? NR : plural(book.oldest_days, "day")}</Fig>
          <Fig label={`Over ${LADDER_HOSPITAL_DAYS} days`}>{book.over_18}</Fig>
          <Fig label="In loss">{book.in_loss}</Fig>
        </dl>
        <Rows rows={rows} />
      </div>
      {foot}
    </Card>
  );
}

/* ---------------------------------------------------------------- every lot on its fund's price */

const LADDER_HELP = help("Every lot on its fund's price", [
  ["One scale for each fund", "Every lot on a fund is drawn against the same prices, so a lot further right cost more."],
  ["The bar", "From the price paid to the bid, then on to the sell price: how far it has moved, and how far it still has to rise."],
  ["Worth, and up or down", "At the bid, before fees. The card above takes the fees off, for all the lots together."],
  [
    "Lowest since bought",
    "The lowest bid on record while the lot was held. Live records no prices, so its lots use the ones the paper loop recorded.",
  ],
  ["A falling sell price", "Some arms lower a lot's sell price as it ages. The next price and the day it starts are named under the bar."],
]);

const STAGES: Record<string, string> = { breakeven: " (at breakeven)", floor: " (at its lowest)" };

function LotRung({
  l,
  at,
  today,
  live,
  sends,
}: {
  l: LadderHeldLot;
  at: (v: number) => number;
  today: string;
  live: boolean;
  sends: boolean;
}) {
  const from = l.bid === null ? l.price : Math.max(l.bid, l.price);
  const lowAt =
    l.low === null
      ? ""
      : l.low.date === today
        ? `today ${l.low.time === null ? "" : clock12(l.low.time)}`
        : l.low.date === null
          ? ""
          : shortDay(l.low.date);
  const said = [
    `paid ${p2(l.price)}`,
    l.bid === null ? "bid n/r" : `bid ${p2(l.bid)}`,
    l.target === null ? "" : `sells at ${p2(l.target)}`,
    l.low === null ? "" : `lowest ${p2(l.low.price)}`,
  ];
  return (
    <li>
      <span className="ey-two">
        <b className="ey-id">
          {l.shares} at {p2(l.price)}
        </b>
        <small>
          {l.bought_session === today ? "Today" : shortDay(l.bought_session)}
          {l.bought_time === null ? "" : `, ${clock12(l.bought_time)}`}
        </small>
        <small>{l.days === 0 ? "bought today" : `held ${plural(l.days, "day")}`}</small>
      </span>
      <span className="lo-where">
        <span className="ly-bar lo-bar" role="img" aria-label={said.filter(Boolean).join(", ")}>
          {l.target !== null && l.target > from && (
            <i className="lo-togo" style={{ left: pc(at(from)), width: pc(at(l.target) - at(from)) }} />
          )}
          {l.bid !== null && (
            <i
              className={l.bid >= l.price ? "ey-kept" : "ey-lost"}
              style={{ left: pc(Math.min(at(l.bid), at(l.price))), width: pc(Math.abs(at(l.bid) - at(l.price))) }}
            />
          )}
          {l.low !== null && <i className="lo-low" style={{ left: pc(at(l.low.price)) }} />}
          {l.next_target !== null && <i className="lo-next" style={{ left: pc(at(l.next_target.price)) }} />}
          <i className="ly-paid" style={{ left: pc(at(l.price)) }} />
          {l.target !== null && <i className="ly-target" style={{ left: pc(at(l.target)) }} />}
          {l.bid !== null && <i className="ly-bid" style={{ left: pc(at(l.bid)) }} />}
        </span>
        <span className="lo-words ey-n">
          <span>{l.target === null ? "sell price n/r" : `sells at ${p2(l.target)}${STAGES[l.stage] ?? ""}`}</span>
          {l.low !== null && (
            <span>
              low {p2(l.low.price)}
              {lowAt === "" ? "" : `, ${lowAt.trim()}`}
            </span>
          )}
          {l.next_target !== null && (
            <span>
              then {p2(l.next_target.price)} from {shortDay(l.next_target.from)}
            </span>
          )}
        </span>
        <span className="lo-chips">
          {l.old && (
            <WarnChip label={`over ${LADDER_HOSPITAL_DAYS} days`} title="Held a long time">
              <p>Held more than {LADDER_HOSPITAL_DAYS} days, the mark the group that trades this rule uses. Nothing acts on it.</p>
            </WarnChip>
          )}
          {live && l.sell != null && (
            <span className="lo-sell">
              <i /> sell resting at the broker
              {l.target !== null && Math.abs(l.sell.limit - l.target) > 0.004 ? ` at ${p2(l.sell.limit)}` : ""}
            </span>
          )}
          {live && l.apart != null && (
            <WarnChip label={l.apart === "review" ? "waits for a person" : "another arm's lot"} title="The loop leaves this lot alone">
              <p>
                {l.apart === "review"
                  ? "Part of it was sold, so a person looks at it first. The live loop plans nothing for it and no limit counts it."
                  : "Live follows another arm now. The live loop plans nothing for this lot and no limit counts it."}
              </p>
            </WarnChip>
          )}
          {live && l.sell == null && l.apart == null && sends && (
            <WarnChip label="no sell at the broker" title="No sell order is working">
              <p>The live loop&apos;s record holds no working sell for this lot. The decisions tab says what the loop did about it.</p>
            </WarnChip>
          )}
        </span>
      </span>
      <span className="lo-go">
        {l.to_go_pct === null ? NR : l.to_go_pct <= 0 ? <b>at its price</b> : <b className="ey-n">{l.to_go_pct.toFixed(1)}%</b>}
        <small>to its sale</small>
      </span>
      <Money label="Cost" className="is-cost">
        {fmtCash(l.cost)}
      </Money>
      <Money label="Worth">{l.worth === null ? NR : fmtUsdPlain(l.worth)}</Money>
      <Money label="Up or down">
        <b>
          <Cash v={l.mark} />
        </b>
      </Money>
    </li>
  );
}

function Money({ label, className = "", children }: { label: string; className?: string; children: ReactNode }) {
  return (
    <span className={`lo-money ey-n ${className}`}>
      <small>{label}</small>
      {children}
    </span>
  );
}

/** "bid 37.65 at 2:40 PM", "overnight bid 37.70 at 9:30 PM", "bid 38.36, Dec 24 5:01 PM". */
export function bidWords(f: LadderHeldFund, today: string): string {
  if (f.bid === null) return "bid n/r";
  const when = f.bid_time === null ? "" : clock12(f.bid_time);
  const at = f.bid_date === null || f.bid_date === today ? when && ` at ${when}` : `, ${shortDay(f.bid_date)} ${when}`.trimEnd();
  return `${f.source === "overnight" ? "overnight bid" : "bid"} ${p2(f.bid)}${at}`;
}

function FundLots({ f, today, live, sends }: { f: LadderHeldFund; today: string; live: boolean; sends: boolean }) {
  const id = useId();
  const all = f.lots.flatMap((l) => [l.price, l.bid, l.target, l.low?.price ?? null, l.next_target?.price ?? null]);
  const ticks = priceTicks([...all, f.bid].filter((v): v is number => v !== null));
  const lo = ticks[0]!;
  const span = ticks.at(-1)! - lo;
  const at = (v: number) => ((v - lo) / span) * 100;
  return (
    <section aria-labelledby={id} className="lo-fund">
      <h4 id={id}>
        <b className="ey-id">{f.symbol}</b> <span className="ey-n">{bidWords(f, today)}</span>
        <small>
          {plural(f.open, "lot")}
          {f.open > 1 ? ", highest price paid first" : ""}
        </small>
      </h4>
      <div className="lo-cols" aria-hidden="true">
        <span>Lot</span>
        <span className="ly-scale ey-n">
          {f.bid !== null && (
            <span className={`lo-now ${at(f.bid) < 6 ? "is-first" : at(f.bid) > 94 ? "is-last" : ""}`} style={{ left: pc(at(f.bid)) }}>
              now {p2(f.bid)}
            </span>
          )}
          {ticks.map((t, i) => (
            <span key={t} className={i === 0 ? "is-first" : i === ticks.length - 1 ? "is-last" : undefined} style={{ left: pc(at(t)) }}>
              {p2(t)}
            </span>
          ))}
        </span>
        <span>To go</span>
        <span>Cost</span>
        <span>Worth</span>
        <span>Up or down</span>
      </div>
      <ul className="ey-rows lo-lots">
        {f.lots.map((l) => (
          <LotRung key={l.position_id} l={l} at={at} today={today} live={live} sends={sends} />
        ))}
        {f.open > 1 && (
          <li className="is-total">
            <b>
              {f.unmarked > 0
                ? `${f.open - f.unmarked} of ${f.open} lots, with a price, before fees`
                : `All ${f.open} on ${f.symbol}, before fees`}
            </b>
            <Money label="Cost" className="is-cost">
              {f.cost === null ? NR : fmtCash(f.cost)}
            </Money>
            <Money label="Worth">{f.worth === null ? NR : fmtUsdPlain(f.worth)}</Money>
            <Money label="Up or down">
              <b>
                <Cash v={f.mark} />
              </b>
            </Money>
          </li>
        )}
      </ul>
    </section>
  );
}

function RungsCard({ funds, today, live, sends = false }: { funds: LadderHeldFund[]; today: string; live: boolean; sends?: boolean }) {
  const falls = funds.some((f) => f.lots.some((l) => l.next_target !== null));
  return (
    <Card
      title="Every lot on its fund's price"
      collapseKey="ladder-lots-rungs"
      className="lv-12 pf-cq"
      help={LADDER_HELP}
      warnings={
        live && (
          <WarnChip tone="plain" label="paper loop's quotes" title="Where the prices come from">
            <p>Live records no prices. The bid and the lowest price are the ones the paper loop recorded.</p>
          </WarnChip>
        )
      }
    >
      {funds.map((f) => (
        <FundLots key={f.symbol} f={f} today={today} live={live} sends={sends} />
      ))}
      <Legend
        items={[
          ["ly-key-paid", "paid"],
          ["ey-lost", "below paid"],
          ["ey-kept", "above paid"],
          ["lo-togo", "still to rise"],
          ["ly-key-target", "sells here"],
          ["ly-key-bid", "bid"],
          ["lo-key-low", "lowest since bought"],
          ...(falls ? ([["lo-key-next", "next lower sell price"]] as Array<[string, string]>) : []),
        ]}
      />
      <Foot>
        <More to="/ladder/decisions">Decisions</More>
        {live ? <More to="/live/positions">Live positions</More> : <More to="/ladder/arms">Every arm&apos;s settings</More>}
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- room left */

const ROOM_HELP = help("Room left", [
  ["Lots", "The most lots that may be open at once. On live a buy resting at the broker counts as if it had filled."],
  ["Dollar ceiling", "The most the open lots and resting buys may cost together."],
  [
    "Loss limit",
    "Live only. New buys stop while the open lots are down this much at the bid. Resting sells stay. The live loop judges it each minute at its own quote; the figure here is at the bid on record.",
  ],
]);

/** `full` where the limit stops buying: a buy still resting fills the bar but stops nothing. */
export function Meter({
  label,
  used,
  of,
  words,
  full = used >= of,
}: {
  label: string;
  used: number;
  of: number;
  words: ReactNode;
  full?: boolean;
}) {
  const share = of <= 0 ? 0 : Math.min(100, Math.max(0, (used / of) * 100));
  return (
    <div className="lo-meter">
      <div>
        <span>{label}</span>
        <b className="ey-n">{words}</b>
      </div>
      <span className="lo-track" aria-hidden="true">
        <i className={full ? "is-full" : undefined} style={{ width: pc(share) }} />
      </span>
    </div>
  );
}

/** What an arm may still buy, in a sentence. */
export function roomWords(room: LadderHeldRoom, live: boolean): string {
  if (live && room.resting_buys > 0)
    return `${plural(room.resting_buys, "buy")} ${room.resting_buys === 1 ? "is" : "are"} resting below the price.`;
  if (room.open >= room.lots) return "At its cap until a lot sells.";
  if (room.binds === "lots") return "Its lot limits allow no other until one sells.";
  if (room.binds === "dollars") return "The dollar ceiling has no room for a full-size lot.";
  return live ? "No buy is resting now." : `This arm can still buy ${room.more} more.`;
}

export const lotSize = (room: LadderHeldRoom): string => {
  const sizes = [...new Set(room.per_fund.map((f) => f.lot_dollars))];
  return sizes.length === 1 ? fmtUsdPlain(sizes[0]!) : room.per_fund.map((f) => `${f.symbol} ${fmtUsdPlain(f.lot_dollars)}`).join(", ");
};

function RoomCard({
  room,
  loss = null,
  live = false,
  chips = null,
  none,
}: {
  room: LadderHeldRoom | null;
  loss?: LadderLiveHeld["loss"];
  live?: boolean;
  chips?: ReactNode;
  none: string;
}) {
  const foot = (
    <Foot>
      <More to="/ladder/summary">Today&apos;s buy prices</More>
      <More to="/ladder/arms">Arms</More>
    </Foot>
  );
  if (room === null)
    return (
      <Card title="Room left" collapseKey="ladder-lots-room" className="lv-12 pf-cq" help={ROOM_HELP} warnings={chips}>
        <div className="ey-none">
          <b>No room to show</b>
          <p>{none}</p>
        </div>
        {foot}
      </Card>
    );
  const { taken, used_dollars: used } = room;
  const rows: Row[] = [
    ...(live ? [{ label: "Buys resting, at their prices", value: fmtUsdPlain(room.resting_dollars) }] : []),
    { label: "Most a lot may cost", value: lotSize(room) },
    ...(room.dollars === null ? [{ label: "Dollar ceiling", value: <span className="muted">none on this arm</span> }] : []),
    ...(live ? [] : [{ label: "Loss limit", value: <span className="muted">live only</span> }]),
  ];
  return (
    <Card
      title="Room left"
      collapseKey="ladder-lots-room"
      className="lv-12 pf-cq"
      help={ROOM_HELP}
      warnings={
        <>
          {loss?.past === true && (
            <WarnChip label="past its loss limit" title="The loss limit">
              <p>
                The open lots are down by the limit or more at the bid on record. The live loop judges it each minute at its own quote; when
                that agrees, it places no new buy and cancels the ones resting. Resting sells stay.
              </p>
            </WarnChip>
          )}
          {loss !== null && loss.down === null && (
            <WarnChip label="loss limit n/r" title="The loss limit">
              <p>
                A held lot has no bid on record, so the limit cannot be judged here. The live loop places no new buy while its own quote is
                missing.
              </p>
            </WarnChip>
          )}
          {chips}
          {room.open >= room.lots && (
            <WarnChip label="at its cap" title="Every lot place is held">
              <p>No new buy rests until a lot sells.</p>
            </WarnChip>
          )}
        </>
      }
    >
      <Lead value={`${room.open} of ${room.lots}`} unit="lots open">
        {roomWords(room, live)}
      </Lead>
      <div className="lo-meters">
        <Meter
          label={live ? "Lots held or being bought" : "Lots held"}
          full={room.open >= room.lots}
          used={taken}
          of={room.lots}
          words={`${taken} of ${room.lots}`}
        />
        {room.per_fund.length > 1 &&
          room.per_fund.map((f) => (
            <Meter key={f.symbol} full={f.open >= f.lots} label={f.symbol} used={f.taken} of={f.lots} words={`${f.taken} of ${f.lots}`} />
          ))}
        {room.dollars !== null && (
          <Meter label="Dollar ceiling" used={used} of={room.dollars} words={`${fmtUsdPlain(used)} of ${fmtUsdPlain(room.dollars)}`} />
        )}
        {loss !== null && (
          <Meter
            label="Loss limit"
            used={loss.down ?? 0}
            of={loss.limit}
            words={
              loss.down === null ? (
                <>
                  {NR} of {fmtUsdPlain(loss.limit)}
                </>
              ) : (
                `${fmtUsdPlain(loss.down)} down of ${fmtUsdPlain(loss.limit)}`
              )
            }
          />
        )}
      </div>
      <Rows rows={rows} />
      {foot}
    </Card>
  );
}

/* ---------------------------------------------------------------- the two ledgers */

const Layout = ({ children }: { children: ReactNode }) => (
  <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">{children}</div>
);

export function LadderPaperLots({
  res,
  arm,
  onArm,
  absent = false,
}: {
  res: BridgedResult<LadderHeld> | undefined;
  arm: string | null;
  onArm: (arm: string) => void;
  absent?: boolean;
}) {
  if (absent)
    return (
      <Layout>
        <div className="ey-none">
          <b>The ladder has not run on this machine</b>
          <p>Its record starts the first time the paper loop runs.</p>
        </div>
      </Layout>
    );
  if (res === undefined) return <CardWait shape="page" />;
  if (!res.ok || res.data === null) return <Unread error={res.error} what="the open lots" />;
  const held = res.data;
  const a = shownArm(held, arm);
  if (a === null)
    return (
      <Layout>
        <div className="ey-none">
          <b>No arm runs and none holds a lot</b>
          <p>An arm appears here once it is switched on in Config.</p>
        </div>
      </Layout>
    );
  return (
    <Layout>
      <Section concept="stand" tag={null} question="Whose lots are these?">
        <ArmPick held={held} shown={a.arm} onArm={onArm} />
      </Section>
      <Section concept="live" tag={null} question="What does this arm hold, and what is it worth now?">
        <WorthCard
          book={a.book}
          funds={a.funds}
          arm={a.arm}
          none={
            <>
              <b>This arm holds no lot</b>
              <p>Nothing it bought is still open.</p>
            </>
          }
        />
      </Section>
      {a.book.open > 0 && (
        <Section concept="dir" tag={null} question="How far is each lot from its sale, and how low has it been?">
          <RungsCard funds={a.funds} today={held.date} live={false} />
        </Section>
      )}
      <Section concept="add" tag={null} question="How much more can this arm buy?">
        <RoomCard room={a.room} none="This arm is switched off, so it buys nothing. Its open lots still wait for their sales." />
      </Section>
    </Layout>
  );
}

/** Whether live is armed, in a chip; a status that did not answer is unknown, never armed or not. */
export function ArmedChip({ status }: { status: LadderLiveStatus | undefined }) {
  if (status === undefined) return null;
  if (!status.ok || status.armedToday === null) return <span className="chip chip-warn">arm not known</span>;
  if (!status.armedToday) return <span className="chip">not armed</span>;
  return (
    <WarnChip tone="plain" label={status.standing === true ? "standing arm" : "armed"} title="Live is armed">
      <p>{status.standing === true ? "It stays armed every trading day until a person disarms it." : "For today only."}</p>
    </WarnChip>
  );
}

export function LadderLiveLots({
  res,
  status,
  absent = false,
}: {
  res: BridgedResult<LadderLiveHeld> | undefined;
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
  if (!res.ok || res.data === null) return <Unread error={res.error} what="the live lots" />;
  const held = res.data;
  const resting = held.room?.resting_buys ?? 0;
  return (
    <Layout>
      <Section concept="live" tag={null} question="What is held live, and what is it worth now?">
        <WorthCard
          book={held.book}
          funds={held.funds}
          arm={null}
          none={
            <>
              <b>No live lot is held</b>
              <p>No money is in a lot.{resting > 0 ? ` ${plural(resting, "buy")} ${resting === 1 ? "is" : "are"} resting.` : ""}</p>
            </>
          }
        />
      </Section>
      {held.book.open > 0 && (
        <Section concept="dir" tag={null} question="How far is each lot from its sale, and how low has it been?">
          <RungsCard funds={held.funds} today={held.date} live sends={!held.dry_run} />
        </Section>
      )}
      <Section concept="add" tag={null} question="How much more can live buy?">
        <RoomCard
          room={held.room}
          loss={held.loss}
          live
          chips={<ArmedChip status={status} />}
          none="Live's settings do not add up to a rule, so its limits cannot be worked out."
        />
      </Section>
    </Layout>
  );
}

/* ---------------------------------------------------------------- the tab */

export function LadderLotsTab({ mode, arm, onArm }: { mode: TradingMode; arm: string | null; onArm: (arm: string) => void }) {
  return mode === "live" ? <LiveTab /> : <PaperTab arm={arm} onArm={onArm} />;
}

function PaperTab({ arm, onArm }: { arm: string | null; onArm: (arm: string) => void }) {
  return <LadderPaperLots res={useLadderHeld().data} arm={arm} onArm={onArm} absent={useLadder().data?.dbPresent === false} />;
}

function LiveTab() {
  return (
    <LadderLiveLots res={useLadderLiveHeld().data} status={useLadderLiveStatus().data} absent={useLadderLive().data?.ledger === "absent"} />
  );
}

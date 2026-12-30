/**
 * The ladder's costs tab: what fees took, and whether paper fills like live. Paper is every arm's money and the
 * quote at each of live's twin's fills; live is its own fees by source and side, and its fills beside the twin's,
 * lot by lot. Every dollar, share and gap is the module's (`cli costs`); the page places and words them.
 */
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type {
  BridgedResult,
  LadderCosts,
  LadderCostsArm,
  LadderFeeSides,
  LadderFillGap,
  LadderFillPair,
  LadderFills,
  LadderFillSide,
  LadderLiveCosts,
  LadderQuoteLot,
  LadderSoldOpen,
  LadderWidth,
  TradingMode,
} from "@console/shared";
import { useLadderCosts, useLadderLive, useLadderLiveCosts } from "../../lib/api";
import { clock12 } from "../../lib/earningsToday";
import { plural } from "../../lib/format";
import { armWords, byArmOrder } from "../../lib/ladderWords";
import { Card } from "../../components/DataTable";
import { CardWait } from "../../components/CardWait";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { fmtUsd } from "../../components/summary/kit";
import { Lead } from "../Live/PortfolioCards";
import { NR, Rows, help, shortDay } from "../Earnings/EarningsParts";
import { Cash, Foot, More } from "../Meic/SummarySlide";
import { ListDialog, MoreButton } from "./LadderDecisionsTab";
import { LadderHead, Unread } from "./LadderHead";
import { useBreaks } from "./LadderPerformanceTab";
import { FeeChip } from "./LadderSold";

/** Rows a card lists before its dialog has the rest. */
export const SHOWN = 6;

const PAGE_HELP = help("Ladder costs", [
  [
    "Two questions",
    "What fees took from the lots sold, and whether the prices paper fills at are the prices live gets. Paper's record is only worth reading if they are close.",
  ],
  [
    "Paper and Live",
    "Paper is the practice record of every arm. Live is the real account, which follows one arm's rule. The two are never added together.",
  ],
]);

export function LadderCostsHead({ mode, onMode }: { mode: TradingMode; onMode: (m: TradingMode) => void }) {
  return <LadderHead title="Ladder costs" help={PAGE_HELP} mode={mode} onMode={onMode} />;
}

const Layout = ({ children }: { children: ReactNode }) => (
  <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">{children}</div>
);

const pct = (v: number) => `${v.toFixed(2)}%`;
const wide = (w: LadderWidth) => (w.low === w.high ? w.low.toFixed(2) : `${w.low.toFixed(2)} to ${w.high.toFixed(2)}`);
/** A price to the cent, or as far as an order's average goes under one. */
export const priceWords = (v: number): string => v.toFixed(4).replace(/0{1,2}$/, "");
/** An average under a cent, kept to a tenth of one. */
export const cents = (v: number): string => `${v < 0 ? "-" : ""}${Math.abs(v * 100).toFixed(1)}¢`;
/** The open lots' figure, or n/r while any of them has no price. */
const openNet = (o: LadderSoldOpen) => <Cash v={o.unmarked > 0 ? null : o.net} />;

const UnmarkedChip = ({ n }: { n: number }) =>
  n === 0 ? null : (
    <WarnChip label={`${plural(n, "open lot")} n/r`} title="No price">
      <p>An open lot has no bid on record, so the open lots and the total are n/r.</p>
    </WarnChip>
  );

/* ---------------------------------------------------------------- live: what the fees were */

const MONEY_HELP: Array<[string, ReactNode]> = [
  [
    "Gross to total",
    "Gross is what the lots sold for less what they cost. Fees, settlement fees and slippage each come off once, which leaves the net. The rows add up to the cent.",
  ],
  ["Open lots, after fees", "What the open lots would make if sold at the bid now, less what buying and selling them costs."],
];

const FEES_HELP = help("Fees on lots sold", [
  ...MONEY_HELP,
  ["Whose figure", "A fee starts as the fee schedule's estimate. The broker's own charge replaces it once its record can be read."],
  [
    "Buys and sales",
    "Each side's fee is often under a cent, and a lot's fee is recorded to the cent. The buys are rounded once and the sales are the rest of the recorded fee, so the two always add up. The sales carry the rounding of every lot: up to about half a cent for each.",
  ],
]);

const SOURCE: Record<string, string> = { broker: "Broker", schedule: "Estimate" };

function SideRow({ label, s, cls }: { label: string; s: LadderFeeSides; cls?: string }) {
  return (
    <li className={cls}>
      <span>{label}</span>
      {(["buys", "sales", "both"] as const).map((k) => (
        <b key={k} className="ey-n">
          <Cash v={s[k]} />
        </b>
      ))}
    </li>
  );
}

export function LiveFees({ t }: { t: LadderLiveCosts }) {
  const { sold, open, fees } = t;
  const { chip, body } = useBreaks({ breaks: t.breaks, since: t.since ?? "" });
  return (
    <Card
      title="Fees on lots sold"
      collapseKey="ladder-costs-fees"
      className="lv-12 pf-cq"
      help={FEES_HELP}
      warnings={
        <>
          <FeeChip a={{ sold }} />
          <UnmarkedChip n={open.unmarked} />
          {chip}
        </>
      }
    >
      {body}
      {sold.lots === 0 ? (
        <div className="ey-none">
          <b>No lot sold yet</b>
          <p>A lot&apos;s fees are counted when it sells.</p>
        </div>
      ) : (
        <div className="lx-two">
          <div>
            <Lead value={sold.fees === null ? NR : fmtUsd(sold.fees)} unit="fees">
              {plural(sold.lots, "lot")} sold.{t.share_pct !== null && ` ${pct(t.share_pct)} of the gross.`}
            </Lead>
            <Rows
              rows={[
                { label: "Gross", value: <Cash v={sold.gross} />, total: true },
                { label: "Fees", value: <Cash v={sold.fees} /> },
                { label: "Settlement fees", value: <Cash v={sold.settlement} /> },
                { label: "Slippage", value: <Cash v={sold.slippage} /> },
                { label: "Net of lots sold", value: <Cash v={sold.net} />, total: true },
                { label: "Open lots, after fees", value: openNet(open) },
                { label: "Total, sold and open", value: <Cash v={t.total} />, total: true },
              ]}
            />
          </div>
          <div>
            <div className="lx-sides-cols" aria-hidden="true">
              <span>Fee from</span>
              <span>Buys</span>
              <span>Sales</span>
              <span>Both</span>
            </div>
            <ul className="ey-rows lx-sides">
              {fees.sources.map((s) => (
                <SideRow
                  key={s.source ?? "none"}
                  label={`${s.source === null ? "Source n/r" : SOURCE[s.source]}, ${plural(s.lots, "lot")}`}
                  s={s}
                />
              ))}
              {fees.sources.length > 1 && <SideRow label={`All ${plural(fees.all.lots, "lot")}`} s={fees.all} cls="is-sum" />}
              {fees.each !== null && (
                <li>
                  <span>Per lot, on average</span>
                  {(["buys", "sales", "both"] as const).map((k) => (
                    <b key={k} className="ey-n">
                      {cents(fees.each![k])}
                    </b>
                  ))}
                </li>
              )}
            </ul>
          </div>
        </div>
      )}
      <Foot>
        <More to="/ladder/history">Every sold lot</More>
        <More to="/ladder/positions">Open lots</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- a lot and its prices */

const at = (day: string, time: string | null) => `${shortDay(day)}${time === null ? "" : `, ${clock12(time)}`}`;
const soldAt = (s: LadderFillSide) => (s.sold_session === null ? "still open" : `sold ${at(s.sold_session, s.sold_time)}`);

function LotName({ symbol, bought, s, children }: { symbol: string; bought: string; s: LadderFillSide; children?: ReactNode }) {
  return (
    <span className="lx-name">
      <b>
        {symbol}, {plural(s.shares, "share")}
      </b>
      <small>bought {at(bought, s.bought_time)}</small>
      <small>{soldAt(s)}</small>
      {children}
    </span>
  );
}

/** One figure of a row, named for a reader who cannot see its column. */
function Cell({ cls, name, children }: { cls: string; name: string; children: ReactNode }) {
  return (
    <span className={`ey-n ${cls}`}>
      <span className="visually-hidden">{name} </span>
      {children}
    </span>
  );
}

const Quiet = ({ children }: { children: string }) => <span className="muted">{children}</span>;
const width = (v: number | null, filled: boolean) => (!filled ? <Quiet>open</Quiet> : v === null ? NR : v.toFixed(2));

/* ---------------------------------------------------------------- live beside its twin */

const signed = (v: number) => `${v > 0 ? "+" : "-"}${priceWords(Math.abs(v))}`;

export function FillRow({ r }: { r: LadderFillPair }) {
  const own = r.live ?? r.twin!;
  const price = (s: LadderFillSide | null, k: "buy_price" | "sell_price") =>
    s === null ? <Quiet>none</Quiet> : s[k] === null ? <Quiet>open</Quiet> : priceWords(s[k]!);
  const pair = (k: "buy_price" | "sell_price", gap: LadderFillGap | null, side: "buy" | "sale", said: string) => {
    const off = gap !== null && gap.gap !== 0 ? "is-off" : "";
    const later = k === "sell_price" && r.live?.sold_session != null && r.twin?.sold_session != null;
    return (
      <>
        <Cell cls={`lx-live is-${side} ${off}`} name={`${said}, live`}>
          {price(r.live, k)}
          {off !== "" && <small>{signed(gap!.gap)}</small>}
        </Cell>
        <Cell cls={`lx-twin is-${side} ${off}`} name={`${said}, paper`}>
          {price(r.twin, k)}
          {later && r.twin!.sold_session !== r.live!.sold_session && <small>{shortDay(r.twin!.sold_session!)}</small>}
        </Cell>
      </>
    );
  };
  return (
    <li>
      <LotName symbol={r.symbol} bought={r.bought_session} s={own}>
        {r.live === null && <small className="is-warn">paper only</small>}
        {r.twin === null && <small className="is-warn">live only</small>}
        {r.split && <small className="is-warn">split since, not compared</small>}
        {r.live !== null && r.twin !== null && !r.split && r.live.shares !== r.twin.shares && (
          <small>paper: {plural(r.twin.shares, "share")}</small>
        )}
      </LotName>
      {pair("buy_price", r.buy, "buy", "paid")}
      {pair("sell_price", r.sale, "sale", "sold")}
      <Cell cls="lx-width is-buy" name="quote width at the buy">
        {r.twin === null ? <Quiet>none</Quiet> : width(r.buy_width, true)}
      </Cell>
      <Cell cls="lx-width is-sale" name="quote width at the sale">
        {r.twin === null ? <Quiet>none</Quiet> : width(r.sell_width, r.twin.sell_price !== null)}
      </Cell>
      <Cell cls="lx-worth" name="worth to live">
        {r.worth === null ? <Quiet>none</Quiet> : <Cash v={r.worth} />}
      </Cell>
      <i className="lx-l is-live">Live</i>
      <i className="lx-l is-twin">Paper</i>
      <i className="lx-l is-width">Quote width</i>
      <i className="lx-l is-worth">Worth to live</i>
    </li>
  );
}

/** Two steps can be bought in one minute at one price, so a row's key holds its step. Exported for the tests. */
export const fillKey = (r: LadderFillPair): string =>
  `${r.symbol} ${r.bought_session} ${r.step} ${(r.live ?? r.twin)!.bought_time ?? ""} ${r.live === null}`;
export const quoteKey = (l: LadderQuoteLot): string => `${l.symbol} ${l.bought_session} ${l.step} ${l.bought_time ?? ""}`;

const FillRows = ({ lots }: { lots: LadderFillPair[] }) => (
  <>
    <div className="lx-fills-top" aria-hidden="true">
      <span />
      <span>Paid per share</span>
      <span>Sold per share</span>
      <span>Quote width per share</span>
      <span />
    </div>
    <div className="lx-fills-cols" aria-hidden="true">
      <span>Lot</span>
      <span>Live</span>
      <span>Paper</span>
      <span>Live</span>
      <span>Paper</span>
      <span>At buy</span>
      <span>At sale</span>
      <span>Worth to live</span>
    </div>
    <PhoneCols />
    <ul className="ey-rows lx-fills">
      {lots.map((r) => (
        <FillRow key={fillKey(r)} r={r} />
      ))}
    </ul>
  </>
);

const PhoneCols = () => (
  <div className="lx-phone-cols" aria-hidden="true">
    <span />
    <span>Buy</span>
    <span>Sale</span>
  </div>
);

const FILLS_HELP = help("Live beside its paper twin, lot by lot", [
  [
    "The twin",
    "The paper arm that follows live's rule, funds, lot size and limits. Where none does, it is the arm live trades by, and a chip says the sizes differ. Lots are matched by fund, day and step, so a lot is set beside the one paper bought at the same step.",
  ],
  [
    "The same price",
    "Live's price is the average of its order, so it can carry part of a cent. A figure under live's price is how far it was from paper's, per share. A day under paper's is the day it sold, where that was another day.",
  ],
  [
    "Worth to live",
    "Live's cash on the lot less what the same shares come to at paper's prices. Paying less or selling for more is above zero. It is part of live's net already, not extra money.",
  ],
  [
    "Why they can differ",
    "Paper fills at the quote on record, read once a minute. Live fills at the broker the moment its price is met, and can get a better one at an open. One side can also buy the same step later, after a limit or a halt held it back, or read another reference close.",
  ],
  ["Quote width", "The gap between bid and ask on the quote paper filled at. Live records no quote."],
]);

/** What the fills at another price came to, in words. Exported for its tests. */
export function worthWords(f: Pick<LadderFills, "compared" | "same" | "worth">): string {
  const n = f.compared - f.same;
  if (n === 0) return "";
  const which = f.same === 0 ? (n === 1 ? "It" : `All ${n}`) : n === 1 ? "The other one" : `The other ${n}`;
  if (f.worth === 0) return `${which} came to the same dollars as paper's prices.`;
  return `${which} came to ${fmtUsd(Math.abs(f.worth)).replace("+", "")} ${f.worth > 0 ? "more" : "less"} for live than at paper's prices.`;
}

/** How many lots one side has alone, and which, in words. Exported for its tests. */
export function oneSide(f: Pick<LadderFills, "live_only" | "twin_only">): { n: number; said: string } {
  const lines: Array<[number, string]> = [
    [f.live_only, "bought by live only"],
    [f.twin_only, "bought by paper only"],
  ];
  const some = lines.filter(([k]) => k > 0);
  return { n: some.reduce((s, [k]) => s + k, 0), said: some.map(([k, said]) => `${plural(k, "lot")} ${said}`).join("; ") };
}

function OneSideChip({ f }: { f: LadderFills }) {
  const { n, said } = oneSide(f);
  return n === 0 ? null : (
    <WarnChip label={`${plural(n, "lot")} on one side only`} title="Nothing to compare">
      <p>{said}. These fills are in no count here.</p>
    </WarnChip>
  );
}

function OneSoldChip({ n }: { n: number }) {
  return n === 0 ? null : (
    <WarnChip label={`${plural(n, "lot")} sold on one side`} title="Still open on the other">
      <p>Both bought {n === 1 ? "it" : "them"}, so the buys are compared. The sales wait until both have sold.</p>
    </WarnChip>
  );
}

function EarlierChip({ f }: { f: LadderFills }) {
  const { live, twin } = f.earlier;
  const n = live + twin;
  const who = live === 0 ? "earlier paper lot" : twin === 0 ? "earlier live lot" : "earlier lot";
  return n === 0 ? null : (
    <WarnChip tone="plain" label={`${plural(n, who)} left out`} title="Before both ran">
      <p>
        {live > 0 && twin > 0 ? `${live} of live's and ${twin} of paper's` : plural(n, "lot")} bought before {shortDay(f.from)}, the first
        day both ran.
      </p>
    </WarnChip>
  );
}

export function FillsCard({ f }: { f: LadderFills | null }) {
  const [all, setAll] = useState(false);
  const title = "Live beside its paper twin, lot by lot";
  const foot = (
    <Foot>
      {f !== null && f.lots.length > SHOWN && (
        <MoreButton n={f.lots.length} onOpen={() => setAll(true)}>
          All lots
        </MoreButton>
      )}
      <More to="/ladder/performance">Live and its twin, by day sold</More>
      <More to="/ladder/decisions">Buys live skipped</More>
    </Foot>
  );
  if (f === null || f.lots.length === 0)
    return (
      <Card
        title={title}
        collapseKey="ladder-costs-fills"
        className="lv-12 pf-cq"
        help={FILLS_HELP}
        warnings={f !== null && <EarlierChip f={f} />}
      >
        <div className="ey-none">
          <b>Nothing to compare yet</b>
          <p>It starts with the first lot live or its paper twin buys once both are running.</p>
        </div>
        {foot}
      </Card>
    );
  const other = worthWords(f);
  return (
    <Card
      title={title}
      collapseKey="ladder-costs-fills"
      className="lv-12 pf-cq"
      help={FILLS_HELP}
      warnings={
        <>
          <OneSideChip f={f} />
          <OneSoldChip n={f.one_sold} />
          {f.split > 0 && (
            <WarnChip label={`${plural(f.split, "lot")} split`} title="Not on the same terms">
              <p>The fund split while live held it, so live&apos;s price and shares were restated. Its fills are not compared.</p>
            </WarnChip>
          )}
          {!f.follows && (
            <WarnChip label="sizes differ" title="Not live's lot size">
              <p>No paper arm follows live&apos;s sizes, so this one buys its own. Prices compare; shares do not.</p>
            </WarnChip>
          )}
          <EarlierChip f={f} />
          <WarnChip tone="plain" label="paper's quotes" title="Whose quote width">
            <p>Live records no quote. Each width is the one the paper loop read when the twin filled.</p>
          </WarnChip>
        </>
      }
    >
      {f.compared === 0 ? (
        <Lead value="0" unit="fills on both sides so far" />
      ) : (
        <Lead value={`${f.same} of ${f.compared}`} unit="fills at the same price as paper">
          {plural(f.buys, "buy")} and {plural(f.sales, "sale")}.{other !== "" && ` ${other}`}
          {f.width !== null && ` The quote was ${wide(f.width)} wide per share.`}
        </Lead>
      )}
      <FillRows lots={f.lots.slice(0, SHOWN)} />
      {foot}
      {all && (
        <ListDialog kick="live" title="Every lot beside its paper twin" wide onClose={() => setAll(false)}>
          <div className="lx-cq">
            <FillRows lots={f.lots} />
          </div>
        </ListDialog>
      )}
    </Card>
  );
}

/* ---------------------------------------------------------------- paper: fees by arm */

function ArmRow({ a, twin }: { a: LadderCostsArm; twin: boolean }) {
  const cell = (name: string, v: ReactNode, cls = "") => (
    <span className={`ey-n ${cls}`}>
      <em>{name}</em>
      {v}
    </span>
  );
  const none = a.sold.lots === 0;
  const since = a.since === null ? "no lot yet" : `from ${shortDay(a.since)}`;
  return (
    <li className={twin ? "is-twin" : undefined}>
      <span>
        <Link to={`/ladder/arm/${encodeURIComponent(a.arm)}`}>{armWords(a.arm)}</Link>
        <small>{a.enabled ? since : `${since}, switched off`}</small>
      </span>
      {cell("Lots sold", a.sold.lots)}
      {cell("Gross", <Cash v={a.sold.gross} />)}
      {cell(
        "Fees",
        <>
          <Cash v={a.sold.fees} />
          {!none && <small>{a.share_pct === null ? "no share" : pct(a.share_pct)}</small>}
        </>,
      )}
      {cell("Settlement fees", <Cash v={a.sold.settlement} />)}
      {cell("Slippage", <Cash v={a.sold.slippage} />)}
      {cell("Net sold", <Cash v={a.sold.net} />, "is-strong")}
      {cell("Open lots, after fees", openNet(a.open))}
      {cell("Total, sold and open", <Cash v={a.total} />, "is-strong")}
    </li>
  );
}

const ARMS_HELP = help("Fees in each arm", [
  ...MONEY_HELP,
  ["Share of gross", "Under each fee is the part of the arm's gross it took. An arm whose sold lots made no gross has no share."],
  ["The fee", "Paper pays what the broker's fee schedule says a buy and a sale of that size cost. It is one figure for each lot."],
  ["Slippage", "Every order waits at its price, and paper fills it there or better, so there is none to charge."],
]);

/** Which arm the share is said against, in words. Exported for its tests. */
export function shareWords(t: Pick<LadderCosts, "highest">, a: LadderCostsArm | undefined): string {
  const h = t.highest;
  if (h === null) return "";
  const own = a === undefined || a.share_pct === null ? "" : `${pct(a.share_pct)} of its gross`;
  if (own !== "" && h.arms.includes(a!.arm)) return `${own}, the highest share of any arm.`;
  const who = `${armWords(h.arms[0]!)}${h.arms.length > 1 ? ` and ${h.arms.length - 1} more` : ""}`;
  return `${own === "" ? "" : `${own}. `}The highest share of any arm is ${pct(h.share_pct)}, ${who}.`;
}

export function ArmFees({ t }: { t: LadderCosts }) {
  const arms = byArmOrder(t.arms);
  const twin = arms.find((a) => a.arm === t.twin_arm);
  const unpriced = arms.filter((a) => a.open.unmarked > 0).length;
  const { chip, body } = useBreaks({ breaks: t.breaks, since: t.since ?? "" });
  return (
    <Card
      title="Fees in each arm"
      collapseKey="ladder-costs-arms"
      className="lv-12 pf-cq"
      help={ARMS_HELP}
      warnings={
        <>
          {unpriced > 0 && (
            <WarnChip label={`${plural(unpriced, "arm")} with a lot n/r`} title="No price">
              <p>An open lot there has no bid on record, so the arm&apos;s open lots and total are n/r.</p>
            </WarnChip>
          )}
          {t.since !== null && <span className="chip">since {shortDay(t.since)}</span>}
          <WarnChip tone="plain" label="no sum across arms" title="Never added together">
            <p>Two arms often share the same buy and sale. Adding them would count one trade several times.</p>
          </WarnChip>
          <WarnChip tone="plain" label="fee schedule" title="Whose fee it is">
            <p>No real order was sent. Each fee is what the broker&apos;s fee schedule charges, one figure for each lot.</p>
          </WarnChip>
          {chip}
        </>
      }
    >
      {body}
      {t.highest === null && arms.every((a) => a.sold.lots === 0) ? (
        <div className="ey-none">
          <b>No lot sold yet</b>
          <p>A lot&apos;s fees are counted when it sells.</p>
        </div>
      ) : twin !== undefined ? (
        <Lead value={twin.sold.fees === null ? NR : fmtUsd(twin.sold.fees)} unit="fees on Live's paper twin">
          {shareWords(t, twin)}
        </Lead>
      ) : (
        t.highest !== null && (
          <Lead value={pct(t.highest.share_pct)} unit="of gross went to fees, at most">
            {shareWords(t, undefined)}
          </Lead>
        )
      )}
      <div className="lx-arms-cols" aria-hidden="true">
        <span>Arm</span>
        <span>Lots sold</span>
        <span>Gross</span>
        <span>Fees</span>
        <span>Settle&shy;ment fees</span>
        <span>Slippage</span>
        <span>Net sold</span>
        <span>Open lots, after fees</span>
        <span>Total, sold and open</span>
      </div>
      <ul className="ey-rows lx-arms">
        {arms.map((a) => (
          <ArmRow key={a.arm} a={a} twin={a.arm === t.twin_arm} />
        ))}
      </ul>
      <Foot>
        <More to="/ladder/arms">Arms</More>
        <More to="/ladder/performance">Performance</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- paper: the quote at each fill */

const QuoteRows = ({ lots }: { lots: LadderQuoteLot[] }) => (
  <>
    <div className="lx-quotes-cols" aria-hidden="true">
      <span>Lot</span>
      <span>Paid per share</span>
      <span>Sold per share</span>
      <span>Width at buy</span>
      <span>Width at sale</span>
    </div>
    <PhoneCols />
    <ul className="ey-rows lx-quotes">
      {lots.map((l) => (
        <li key={quoteKey(l)}>
          <LotName symbol={l.symbol} bought={l.bought_session} s={l} />
          <Cell cls="lx-live is-buy" name="paid">
            {l.buy_price.toFixed(2)}
          </Cell>
          <Cell cls="lx-live is-sale" name="sold">
            {l.sell_price === null ? <Quiet>open</Quiet> : l.sell_price.toFixed(2)}
          </Cell>
          <Cell cls="lx-width is-buy" name="quote width at the buy">
            {width(l.buy_width, true)}
          </Cell>
          <Cell cls="lx-width is-sale" name="quote width at the sale">
            {width(l.sell_width, l.sell_price !== null)}
          </Cell>
          <i className="lx-l is-live">Fill</i>
          <i className="lx-l is-width">Quote width</i>
        </li>
      ))}
    </ul>
  </>
);

const QUOTES_HELP = help("The quote at each fill", [
  ["Quote width", "The gap between bid and ask, per share, on the quote paper filled at. A fill is only as sure as its quote is narrow."],
  [
    "How paper fills",
    "Paper checks the quote once a minute. A buy fills when the ask reaches its price and a sale when the bid does, at that price or better, so it is charged none of the width.",
  ],
  ["What it leaves out", "Its place in the queue, orders filled in part, and a price touched for less than a minute."],
]);

export function QuotesCard({ t }: { t: LadderCosts }) {
  const [all, setAll] = useState(false);
  const { arm, width: w, lots } = t.quotes;
  const twin = arm === t.twin_arm;
  return (
    <Card
      title={twin ? "The quote at each of the twin's fills" : `The quote at each fill, ${armWords(arm)}`}
      collapseKey="ladder-costs-quotes"
      className="lv-12 pf-cq"
      help={QUOTES_HELP}
      warnings={
        <WarnChip label="queue not modeled" title="What paper leaves out">
          <p>Paper does not model its place in the queue, orders filled in part, or a price touched for less than a minute.</p>
        </WarnChip>
      }
    >
      {lots.length === 0 ? (
        <div className="ey-none">
          <b>No fill yet</b>
          <p>{armWords(arm)} has bought no lot.</p>
        </div>
      ) : (
        <>
          <Lead value={w === null ? NR : wide(w)} unit="quote width per share">
            Paper fills at the order&apos;s price or better and is charged none of this width.
          </Lead>
          <QuoteRows lots={lots.slice(0, SHOWN)} />
        </>
      )}
      <Foot>
        {lots.length > SHOWN && (
          <MoreButton n={lots.length} onOpen={() => setAll(true)}>
            All lots
          </MoreButton>
        )}
        <More to="/ladder/costs?mode=live">Compare with live fills</More>
      </Foot>
      {all && (
        <ListDialog kick="paper" title={`Every fill, ${armWords(arm)}`} wide onClose={() => setAll(false)}>
          <div className="lx-cq">
            <QuoteRows lots={lots} />
          </div>
        </ListDialog>
      )}
    </Card>
  );
}

/* ---------------------------------------------------------------- the tab */

export function LadderPaperCosts({ res }: { res: BridgedResult<LadderCosts> | undefined }) {
  if (res === undefined) return <CardWait shape="page" />;
  if (!res.ok || res.data === null) return <Unread error={res.error} what="costs" />;
  return (
    <Layout>
      <Section concept="risk" tag={null} question="What did fees take?">
        <ArmFees t={res.data} />
      </Section>
      <Section concept="live" tag={null} question="Does paper fill like live?">
        <QuotesCard t={res.data} />
      </Section>
    </Layout>
  );
}

export function LadderLiveCostsView({ res, absent }: { res: BridgedResult<LadderLiveCosts> | undefined; absent: boolean }) {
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
  if (!res.ok || res.data === null) return <Unread error={res.error} what="live's costs" />;
  return (
    <Layout>
      <Section concept="risk" tag={null} question="What did fees take?">
        <LiveFees t={res.data} />
      </Section>
      <Section concept="live" tag={null} question="Does paper fill like live?">
        <FillsCard f={res.data.fills} />
      </Section>
    </Layout>
  );
}

export function LadderCostsTab({ mode }: { mode: TradingMode }) {
  return mode === "live" ? <LiveTab /> : <PaperTab />;
}

const PaperTab = () => <LadderPaperCosts res={useLadderCosts().data} />;
const LiveTab = () => <LadderLiveCostsView res={useLadderLiveCosts().data} absent={useLadderLive().data?.ledger === "absent"} />;

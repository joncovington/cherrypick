import { ACCOUNT_PARAM } from "./accountParam";
import { EvidenceTag } from "../../components/EvidenceTag";
import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import type { ManageAccount, ManageLevel, ManagePayload, ManageTrade } from "@console/shared";
import { Card } from "../../components/DataTable";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Cells, HeadRow, useColumns, type Column } from "../../components/columns";
import { TileGrid, tileCount } from "../../components/performance/TileGrid";
import { useOverview, getJson } from "../../lib/api";
import { parseSuiteTs } from "../../lib/etTime";
import { fmtCash, fmtMoney } from "../../lib/format";
import { Tile } from "../Flies/PerformanceTab";
import { ActionChip, DetailCard, Kv, Money, Signed, Upside, VerdictsHeld, ageText, etStamp, tone } from "./manageParts";
import { PortfolioBoxes, type Box } from "./PortfolioBox";
import { PortfolioLayout } from "./PortfolioLayout";
import { Section } from "../../components/Section";
import { LiveBoxes, StateLine } from "./liveParts";
import { BoxButton } from "./portfolioBoxContext";
import { PmccCards, notPmccBox, notPmccSpreads, pmccHasContent } from "./PmccCards";
import { WheelCards } from "./WheelCards";
import { PositionCards } from "./PositionCards";
import { pricingBox } from "./PricingBox";
import { accountTitle } from "./accountTitle";
import { LiveMarksContext, LiveStatus, liveMarks, useManageLive } from "./LiveMarks";
import { WarnChip } from "../../components/WarnChip";
import { GuideLink } from "../../components/GuideLink";
import { shapeOrder } from "../../lib/legShape";

/**
 * The daily position evaluation (packages/manage), read-only. Every trade in the live account judged
 * against the configured ruleset: what to do, which rule says so, on what evidence, and the levels
 * a held trade is waiting on. The verdicts are the package's -- this page only shows them -- and it
 * holds no path that touches an order: the closing order listed is what a person would enter.
 */
export function useManage(session: string | undefined) {
  return useQuery<ManagePayload>({
    queryKey: ["manage", session ?? "latest"],
    queryFn: async () => {
      return getJson<ManagePayload>(`/api/manage${session ? `?session=${session}` : ""}`);
    },
    // Manage re-evaluates every 30 minutes, 10:00-16:35 ET; a minute's poll sees each run and keeps
    // the snapshot's age current, and polling harder would only re-read the same file.
    refetchInterval: 60_000,
  });
}

/** A per-share option price: no cr/db, because the side is the order leg's, not the price's. */
function px(v: number | null): string {
  return v === null ? "—" : v.toFixed(2);
}

/** An earnings trade's chip: amber while it holds for the call, red once the report is out and it closes. */
function EarningsChip({ et, label }: { et: NonNullable<ManageTrade["earningsTrade"]>; label: string }) {
  const report = `${et.report}${et.timeOfDay ? ` ${et.timeOfDay}` : ""}`;
  return (
    <span
      className={`chip ${et.passed ? "chip-bad" : "chip-warn"}`}
      title={
        et.passed
          ? `earnings trade: the ${report} report is out, close it`
          : `earnings trade: holding through the ${report} report, close after the call`
      }
    >
      {label}
    </span>
  );
}

function pct(v: number | null): string {
  return v === null ? "—" : `${v >= 0 ? "+" : ""}${(v * 100).toFixed(0)}%`;
}

/** A net price as the suite writes it: `1.25 cr` / `0.40 db`. */
function net(price: number | null, side: "cr" | "db" | null): string {
  return price === null || side === null ? "—" : `${price.toFixed(2)} ${side}`;
}

// A stop set from the max loss rather than the premium. The share is the ruleset's, not this page's.
function levelText(l: ManageLevel | null): string {
  if (!l) return "—";
  return `${net(l.netPrice, l.netSide)} (${fmtMoney(l.closeValue)})${l.basis === "max_loss" ? " · from max loss" : ""}`;
}

/** ` (3d)`, or nothing where the evaluation did not count the days. */
function daysText(d: number | null): string {
  return d === null ? "" : ` (${d}d)`;
}

/** An earnings trade before its call: its take profit and stop wait, and it closes after the call. */
function heldForCall(t: ManageTrade): boolean {
  return t.earningsTrade !== null && !t.earningsTrade.passed;
}

// manage's own ranking (evaluate.PRIORITY), so the action column sorts by urgency, not alphabet.
export const ACTION_PRIORITY: Record<string, number> = {
  ROLL_FOR_CREDIT: 0,
  CLOSE: 1,
  TAKE_PROFIT: 2,
  ROLL_OR_CLOSE: 3,
  CLOSE_LEGS: 4,
  REVIEW: 5,
  SETTLES: 6,
  HOLD: 7,
  LADDER: 8,
};

/**
 * The expanded trade: the plain-English verdict as a lead, then the facts behind it as a row of
 * cards (opened, exit levels, the closing order, what the model says it can still do, the rules, and
 * an earnings trade's report where it is one), then the legs. Every figure is packages/manage's;
 * this only lays them out.
 */
export function TradeDetail({ t }: { t: ManageTrade }) {
  const et = t.earningsTrade;
  const held = heldForCall(t);
  // Entry + close at mid = gross; gross − fees = net. Fees are a cost, shown positive and subtracted once.
  const fees = t.fees === null ? null : Math.abs(t.fees);
  const cashLabel = (v: number | null) => (v !== null && v < 0 ? "net paid in" : "net taken in");
  const legCols = useColumns(LEG_COLUMNS);
  return (
    <div className="md-detail">
      {t.explanation && <p className="md-lead">{t.explanation}</p>}
      <div className="md-cards">
        <DetailCard
          title="opened"
          aside={
            t.chain && t.chain.rolls > 0 ? (
              <span className="chip">
                {t.chain.rolls} roll{t.chain.rolls === 1 ? "" : "s"}
              </span>
            ) : null
          }
        >
          {t.chain && t.chain.orders.length > 0 ? (
            <>
              <ul className="md-orders">
                {t.chain.orders.map((o, i) => (
                  <li key={i}>
                    <span className="md-order-head">
                      {o.date} · {i === 0 ? "open" : o.role}
                      <span className="md-price">{net(o.netPrice, o.netSide)}</span>
                    </span>
                    <span className="md-sub">{o.legs.join(" · ")}</span>
                  </li>
                ))}
              </ul>
              <Kv
                rows={[
                  [cashLabel(t.chain.cash), fmtCash(t.chain.cash)],
                  ["close at mid", fmtCash(t.value)],
                  ["P&L gross", <Signed key="g" v={t.pnlGross} />],
                  ["fees paid", fmtMoney(fees)],
                  ["P&L net of fees", <Signed key="n" v={t.pnlNet} />],
                ]}
              />
            </>
          ) : t.opening ? (
            <>
              <Kv
                rows={[
                  ["opened for", `${net(t.opening.netPrice, t.opening.netSide)} (${fmtCash(t.opening.net)})`],
                  ["close at mid", fmtCash(t.value)],
                  ["P&L gross", <Signed key="g" v={t.pnlGross} />],
                ]}
              />
            </>
          ) : (
            <p className="md-note">no opening record</p>
          )}
        </DetailCard>

        {et && (
          <DetailCard
            title="earnings trade"
            aside={<EarningsChip et={et} label={et.passed ? "report out: close" : "holding for the call"} />}
          >
            <Kv
              rows={[
                ["report", `${et.report}${et.timeOfDay ? ` ${et.timeOfDay}` : ""}`],
                ["put on", et.leadDays === null ? "—" : `${et.leadDays} day${et.leadDays === 1 ? "" : "s"} before`],
              ]}
            />
            {t.heldForEarnings.length > 0 && (
              <>
                <p className="md-subhead">waiting for the call</p>
                <ul className="md-rules">
                  {t.heldForEarnings.map((f, i) => (
                    <li key={i}>
                      <ActionChip action={f.action} /> <code>{f.rule}</code>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </DetailCard>
        )}

        <DetailCard title="exit levels">
          <Kv
            rows={[
              ["take profit", levelText(t.takeProfit) + (held ? " · waits for the call" : "")],
              ["stop", levelText(t.stop) + (held ? " · waits for the call" : "")],
              ["time exit", t.timeExit ? `${t.timeExit}${et ? " · after the call" : ""}` : "—"],
              ...(t.earnings
                ? ([
                    ["earnings", `${t.earnings.date}${t.earnings.timeOfDay ? ` ${t.earnings.timeOfDay}` : ""}${daysText(t.earnings.days)}`],
                  ] as Array<[string, ReactNode]>)
                : []),
              ...(t.exDividend
                ? ([["ex-dividend", `${t.exDividend.date}${daysText(t.exDividend.days)}`]] as Array<[string, ReactNode]>)
                : []),
            ]}
          />
        </DetailCard>

        {t.order && (
          <DetailCard
            title="closing order"
            aside={
              <>
                <WarnChip tone="plain" label="at mid" title="A mid is not a fill">
                  <p>The order is priced at each leg's mid; a fill can be worse.</p>
                </WarnChip>
                <span className="md-price">{net(t.order.netPrice, t.order.netSide)}</span>
              </>
            }
          >
            <ul className="md-orders">
              {shapeOrder(t.order.legs, (l) => ({ action: l.side, text: l.leg })).map((l, i) => (
                <li key={i}>
                  <span className="md-order-head">
                    {l.side} {l.quantity} × {l.leg}
                    <span className="md-price">{px(l.mid)}</span>
                  </span>
                </li>
              ))}
            </ul>
            <Kv rows={[["at mid", <Signed key="c" v={t.order.net} />]]} />
          </DetailCard>
        )}

        {t.roll && (
          <DetailCard
            title="proposed roll"
            aside={
              <>
                <WarnChip tone="plain" label="modelled" title="Modelled from today's IV">
                  <p>The credit is modelled from today's IV, not quoted. Send the roll only for a net credit.</p>
                </WarnChip>
                <span className="md-price">{t.roll.credit === null ? "—" : `${t.roll.credit.toFixed(2)} cr`}</span>
              </>
            }
          >
            <ul className="md-orders">
              {shapeOrder(t.roll.legs, (l) => ({ action: /^[BS]T[OC](?=\s)/.exec(l)?.[0] ?? null, text: l })).map((l, i) => (
                <li key={i}>
                  <span className="md-order-head">{l}</span>
                </li>
              ))}
            </ul>
            <Kv rows={[["modelled", <Signed key="r" v={t.roll.net} />]]} />
          </DetailCard>
        )}

        {t.profile && (
          <DetailCard
            title="what it can still do"
            aside={
              <WarnChip tone="plain" label={`modelled at ${t.profile.horizon ?? "—"}`} title="Modelled, not a tradable price">
                <p>Black-Scholes at each leg's own IV, at {t.profile.horizon ?? "—"}.</p>
              </WarnChip>
            }
          >
            <Kv
              rows={[
                ["max loss from open", t.profile.unboundedLow ? "unbounded" : <Money key="m" v={t.profile.maxLossFromOpen} />],
                ["left to win", <Upside key="w" v={t.profile.upsideFromNow} />],
                ["left to lose", <Money key="l" v={t.profile.downsideFromNow} />],
              ]}
            />
          </DetailCard>
        )}

        <DetailCard title="rules" aside={<span className="muted">{t.fired.length} fired</span>}>
          {t.fired.length === 0 ? (
            <p className="md-note">
              {t.heldForEarnings.length > 0 ? `none acting today: ${t.heldForEarnings.length} waiting for the earnings call` : "none fired"}
            </p>
          ) : (
            <ul className="md-rules">
              {t.fired.map((f, i) => (
                <li key={i}>
                  <span className="md-rule-head">
                    <ActionChip action={f.action} /> <code>{f.rule}</code> <EvidenceTag evidence={f.evidence} confidence={f.confidence} />
                  </span>
                  <span className="md-sub">
                    {f.reason}
                    {f.legs && f.legs.length > 0 ? ` [${f.legs.join(", ")}]` : ""}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </DetailCard>
      </div>
      <div className="table-scroll">
        <table className="data-table num-from-2">
          <thead>
            <HeadRow cols={legCols} />
          </thead>
          <tbody>
            {shapeOrder(t.legs, (l) => ({ action: null, text: `${l.expiration ?? ""} ${l.label}` })).map((l, i) => (
              <tr key={i}>
                <Cells cols={legCols} row={l} />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

type Leg = ManageTrade["legs"][number];

/** An expanded trade's legs: strike, time, mid and delta are what a roll or close turns on; the
 *  open price, each leg's capture and its IV are the model's working, in the detail view. */
const LEG_COLUMNS: Column<Leg>[] = [
  { key: "leg", label: "leg", td: (l) => <td>{l.label}</td> },
  { key: "dte", label: "dte", td: (l) => <td>{l.dte ?? "—"}</td> },
  { key: "open", label: "open", detailOnly: true, td: (l) => <td>{px(l.openPrice)}</td> },
  { key: "mid", label: "mid", td: (l) => <td>{px(l.mid)}</td> },
  { key: "capture", label: "capture / return", detailOnly: true, td: (l) => <td className={tone(l.capture)}>{pct(l.capture)}</td> },
  { key: "delta", label: "delta", td: (l) => <td>{l.delta === null ? "—" : l.delta.toFixed(2)}</td> },
  {
    key: "iv",
    label: "iv",
    detailOnly: true,
    td: (l) => (
      <td>
        <IvCell l={l} />
      </td>
    ),
  },
];

const IV_TITLE = {
  broker:
    "the broker's IV: this leg's quote is wide, so an IV solved from its mid would be the midpoint of a market nobody quoted seriously; the broker's is used because it reprices the leg inside its quote",
  wide: "a wide quote, solved from its own mid anyway: the broker had no IV for it, or none that reprices it inside the quote",
  unpriceable:
    "no volatility prices this mid under the model (the mid sits under the model's least possible value), so the leg is left unmodelled: no delta, theta or stress figure is taken from it",
} as const;

/** The dividend yield a leg was modelled at, for its IV's tooltip; empty on an evaluation without it. */
export function yieldNote(l: Pick<Leg, "divYield" | "divSource">): string {
  if (l.divYield === null) return "";
  if (l.divSource === "none") return "; no dividend record for the name, so modelled at a 0% yield";
  return `; modelled at the name's ${(l.divYield * 100).toFixed(2)}% dividend yield`;
}

/** A leg's IV with where it came from (packages/manage `_legs`): a broker IV beside a mid IV is
 *  marked, and a leg no IV prices says so rather than showing a blank. */
export function IvCell({ l }: { l: ManageTrade["legs"][number] }) {
  const note = yieldNote(l);
  if (l.ivSource === "unpriceable") {
    return (
      <span className="muted" title={IV_TITLE.unpriceable + note}>
        — unpriceable
      </span>
    );
  }
  if (l.iv === null) return <>—</>;
  const v = `${(l.iv * 100).toFixed(0)}%`;
  if (l.ivSource === "broker") {
    return (
      <span title={IV_TITLE.broker + note}>
        {v} <span className="muted">broker</span>
      </span>
    );
  }
  if (l.wide === true) {
    return (
      <span title={IV_TITLE.wide + note}>
        {v} <span className="muted">wide</span>
      </span>
    );
  }
  return note ? <span title={`solved from this leg's own mid${note}`}>{v}</span> : <>{v}</>;
}

/** Actions that ask a person to do nothing today: a hold waits on its levels, a settling trade on the print. */
const PASSIVE = new Set(["HOLD", "SETTLES", "LADDER"]);

/** The ruleset's `risk.oversize_multiple`: how many budgets of modelled downside flag a trade. */
function oversizeMultiple(rules: Record<string, unknown> | null | undefined): number | null {
  const risk = rules?.["risk"];
  const m = risk && typeof risk === "object" ? (risk as Record<string, unknown>)["oversize_multiple"] : null;
  return typeof m === "number" && Number.isFinite(m) ? m : null;
}

/** The 0DTE legs the greeks, the stress and the P&L leave out, as a chip: the account's net liq and buying
 *  power still count them. Null when none is held; legs already expired are not a position. */
export function zeroDteChip(accounts: ManageAccount[]): ReactNode {
  const held = accounts
    .flatMap((a) => a.excluded)
    .map((e) => ({ underlying: e.underlying, legs: e.legs - (e.expired ?? 0) }))
    .filter((e) => e.legs > 0);
  if (held.length === 0) return null;
  const by = new Map<string, number>();
  for (const e of held) by.set(e.underlying, (by.get(e.underlying) ?? 0) + e.legs);
  const n = [...by.values()].reduce((s, x) => s + x, 0);
  const each = [...by].map(([name, legs]) => `${legs} ${name}`).join(" and ");
  return (
    <WarnChip tone="plain" label={`${each} 0DTE leg${n === 1 ? "" : "s"} left out of the greeks`} title="0DTE is read apart">
      Delta, theta, the stress and the names leave these out: they settle today. Net liq and buying power are the whole account&apos;s, so
      they count them.
    </WarnChip>
  );
}

/** The account strip both tabs open with: the book's size and what today asks of it. `named` puts the account
 *  in the net liq label, for a strip with no title or account picker to say whose it is. */
export function AccountTiles({
  a,
  oversize,
  named = true,
  whole = false,
}: {
  a: ManageAccount;
  oversize: number | null;
  named?: boolean;
  /** Say the net liq is the whole account's, beside cards that leave its 0DTE out. */
  whole?: boolean;
}) {
  const acting = a.trades.filter((t) => !PASSIVE.has(t.action)).length;
  const flagAt = a.riskBudget !== null && oversize !== null ? a.riskBudget * oversize : null;
  // The budget and its review line are the ruleset's working, in the detail view. No "holding" count:
  // it is the holding table's row count. The P&L stays gross because the evaluation writes no
  // account net (the tables' P&L is each trade's net); the label and hover say so.
  const tiles = useColumns([
    {
      key: "liq",
      node: (
        <Tile
          key="liq"
          label={`net liq${whole ? ", whole account" : ""}${named ? ` · ${accountTitle(a)}` : ""}`}
          value={fmtMoney(a.netLiq)}
        />
      ),
    },
    {
      key: "budget",
      detailOnly: true,
      node: (
        <Tile
          key="budget"
          label="per-trade budget"
          value={fmtMoney(a.riskBudget)}
          title="risk.max_risk_pct of net liq: the unit a trade's modelled downside from here is measured in"
        />
      ),
    },
    {
      key: "review",
      detailOnly: true,
      node: (
        <Tile
          key="review"
          label={oversize === null ? "review over" : `review over (${oversize}×)`}
          value={fmtMoney(flagAt)}
          title="risk.oversize: a trade is flagged REVIEW when its modelled downside from today's marks exceeds this many budgets"
        />
      ),
    },
    {
      key: "pnl",
      node: (
        <Tile
          key="pnl"
          label="mark P&L (gross, before fees)"
          value={fmtCash(a.pnlGross)}
          tone={a.pnlGross === null || a.pnlGross === 0 ? "dim" : a.pnlGross > 0 ? "pos" : "neg"}
          title="every trade's mark P&L at mid, before fees: the evaluation writes no account-wide net. Each trade's net is in the tables."
        />
      ),
    },
    { key: "acting", node: <Tile key="acting" label="action needed" value={`${acting} of ${a.trades.length}`} /> },
  ]);
  return <TileGrid count={tileCount(tiles.length)}>{tiles.map((t) => t.node)}</TileGrid>;
}

const POSITIONS_HELP: CardHelpContent = {
  title: "Reading the board",
  body: (
    <>
      <HelpSection title="A card">
        <p>
          Each trade&apos;s action from the ruleset, its net P&amp;L, its capture before fees, the days to its nearest short and its order
          chain. Opening a card shows the whole chain and the evaluation.
        </p>
      </HelpSection>
      <HelpSection title="Sorts">
        <p>
          P&amp;L by default; then days to the nearest short, capture, needs action first, and downside. Never credit or yield: nothing
          tested says either ranks a trade.
        </p>
      </HelpSection>
      <GuideLink to="/help/live#positions" />
    </>
  ),
};

/** What the evaluation left out, as the state line under the board says it; null when it left nothing out. */
export function notEvaluatedWords(excluded: ManageAccount["excluded"]): string | null {
  if (excluded.length === 0) return null;
  return `not evaluated: ${excluded.map((e) => `${e.underlying} (${e.legs} leg${e.legs === 1 ? "" : "s"}, ${e.reason})`).join("; ")}`;
}

/** Positions: a card per trade with its broker order chain (PositionCards), sorted by P&L. The account's
 *  figures are in the evaluation card when it is the only account drawn; with several, each has its own. */
function PositionsAccount({
  a,
  loading,
  oversize,
  alone,
}: {
  a: ManageAccount;
  loading: boolean;
  oversize: number | null;
  alone: boolean;
}) {
  // The watchdog's word on the session: out of it, each card shows the last session's close.
  const inSession = useOverview().data?.watchdog?.inSession ?? true;
  const left = notEvaluatedWords(a.excluded);
  return (
    <div className="pf-layout pf-plain">
      {alone ? null : (
        <div className="pf-row">
          <Card title={accountTitle(a)} collapseKey={`positions-account-${a.account ?? "?"}`} className="lv-12">
            <AccountTiles a={a} oversize={oversize} named={false} />
          </Card>
        </div>
      )}
      {a.error ? (
        <StateLine tone="warn">
          {a.account ?? "this account"} could not be read: {a.error}
        </StateLine>
      ) : null}
      <Section tag={null} concept="dir" question="What does each trade need?">
        <Card title="Positions" collapseKey={`positions-board-${a.account ?? "?"}`} className="lv-12" help={POSITIONS_HELP}>
          <PositionCards trades={a.trades} loading={loading} inSession={inSession} detail={(t) => <TradeDetail t={t} />} />
          {left !== null && <StateLine tone="warn">{left}</StateLine>}
        </Card>
      </Section>
    </div>
  );
}

/** Portfolio: the account read as one book -- its size, its greeks against their bands, how it
 *  behaves if the market moves, and the trades sized to fit it. */
function PortfolioAccount({
  a,
  oversize,
  rules,
  alone,
}: {
  a: ManageAccount;
  oversize: number | null;
  rules: Record<string, unknown> | null | undefined;
  /** The only account drawn: its figures are in the evaluation card. */
  alone: boolean;
}) {
  return (
    <PortfolioBoxes a={a} rules={rules}>
      {alone ? null : (
        <div className="pf-layout pf-plain">
          <div className="pf-row">
            <Card
              title={accountTitle(a)}
              collapseKey={`portfolio-account-${a.account ?? "?"}`}
              className="lv-12"
              warnings={zeroDteChip([a]) ?? undefined}
            >
              <AccountTiles a={a} oversize={oversize} named={false} whole />
            </Card>
          </div>
        </div>
      )}
      {a.portfolio ? (
        <PortfolioLayout a={a} />
      ) : (
        <p className="muted" style={{ margin: 0 }}>
          no portfolio reading for this account in this evaluation
        </p>
      )}
    </PortfolioBoxes>
  );
}

/** An earnings date the position's nearest short expiry reaches: the one case the column matters. */
export function earningsInLife(t: ManageTrade): boolean {
  const days = t.earnings?.days ?? null;
  return days !== null && days >= 0 && (t.nearestShortDte === null || days <= t.nearestShortDte);
}

/** Live → positions: each trade's action, rule and levels, actions first. */
export function PositionsPage() {
  return <EvaluationPage view="positions" />;
}

/** Live → portfolio: the account as one book, from the same evaluation. */
export function PortfolioPage() {
  return <EvaluationPage view="portfolio" />;
}

/** Live → wheel (2026-10-20): each wheel cycle on the account, from the same evaluation. */
export function WheelPage() {
  return <EvaluationPage view="wheel" />;
}

/** Live → pmcc (2026-10-20): each PMCC on the account, from the same evaluation. */
export function PmccPage() {
  return <EvaluationPage view="pmcc" />;
}

const VIEW_TITLE = { positions: "position evaluation", portfolio: "portfolio", wheel: "wheel", pmcc: "pmcc" } as const;

/** What each tab's money is, for the header: the tabs do not share one P&L figure. */
const VIEW_MONEY: Record<keyof typeof VIEW_TITLE, string> = {
  positions: "table P&L is net of fees (the account's mark P&L is gross)",
  portfolio: "mark P&L is gross; the stress and income figures are modelled",
  wheel: "a cycle's P&L net is after fees; its option and stock P&L are gross",
  pmcc: "P&L if assigned is shown gross and net of fees; the skate yield is net",
};

/** Manage snapshots every 30 minutes, 10:00-16:35 ET (`manage.also_at`); past this the newest is late. */
export const LATE_AFTER_MIN = 45;

/**
 * Minutes the newest snapshot has gone without a successor, when that is late: on a trading day
 * (the watchdog's word; unknown is not taken as a holiday), a weekday in ET, between 10:45 and 17:20
 * ET (the first run's slot plus the allowance, to the last run's plus the allowance), and more than
 * LATE_AFTER_MIN old. Null otherwise. Presentation only: nothing here asks for a run.
 */
export function snapshotLate(snapMs: number | null, nowMs: number, tradingDay: boolean | null): number | null {
  if (snapMs === null || tradingDay === false) return null;
  const wall = new Date(nowMs).toLocaleString("sv-SE", { timeZone: "America/New_York" });
  const [day, clock] = wall.split(" ");
  const weekday = new Date(`${day}T12:00:00Z`).getUTCDay();
  if (weekday === 0 || weekday === 6 || clock === undefined) return null;
  const [h, m] = clock.split(":").map(Number);
  const minute = (h ?? 0) * 60 + (m ?? 0);
  if (minute < 10 * 60 + LATE_AFTER_MIN || minute > 16 * 60 + 35 + LATE_AFTER_MIN) return null;
  const age = Math.floor((nowMs - snapMs) / 60_000);
  return age > LATE_AFTER_MIN ? age : null;
}

/** The tabs in the plain look: the evaluation header sits under its question. */
const PLAIN_VIEWS: ReadonlyArray<string> = ["positions", "portfolio", "wheel", "pmcc"];
/** The plain tabs whose evaluation card is a head alone, with no account figures under it. */
const HEAD_ONLY: ReadonlyArray<string> = ["wheel", "pmcc"];

/** The evaluation header, under its question on the plain tabs (the other tabs draw it bare). */
function EvalHead({ card, wrap }: { card: ReactNode; wrap: boolean }) {
  if (!wrap) return <>{card}</>;
  return (
    <div className="pf-layout pf-plain">
      <Section tag={null} concept="stand" question="Is the reading current?">
        {card}
      </Section>
    </div>
  );
}

function evalHelp(view: keyof typeof VIEW_TITLE, data: ManagePayload | undefined): CardHelpContent {
  return {
    title: "Reading the evaluation",
    body: (
      <>
        <HelpSection title="This reading">
          <p>
            Session {data?.session ?? "—"}, snapshot {etStamp(data?.snapshotGeneratedAt ?? null) ?? data?.snapshotGeneratedAt ?? "—"},
            ruleset {data?.ruleset ?? "—"} ({data?.rulesSource ?? "shipped default"}).
          </p>
          <p>
            Live marks re-price the newest evaluation from the stream on its own basis and levels; the verdicts stay the evaluation&apos;s.
            The head shows a chip at its top right only when something qualifies the reading: a late snapshot, legs not streaming, closing
            marks, a default ruleset or a rule warning. Hover or tap a chip for the full text.
          </p>
        </HelpSection>
        <HelpSection title="What this is">
          <p>
            Manage&apos;s evaluation of every trade in the account against the ruleset, every 30 minutes from 10:00 to 16:35 ET. Advice
            only: marks are mids, and nothing here places an order.
          </p>
        </HelpSection>
        <HelpSection title="The money">
          <p>{VIEW_MONEY[view][0]!.toUpperCase() + VIEW_MONEY[view].slice(1)}.</p>
        </HelpSection>
        <HelpSection title="Marks and the model">
          <p>
            Values and P&amp;L are the broker&apos;s mids. Payoffs, price stops, roll costs and greeks are modelled from each leg&apos;s own
            implied volatility, at the ruleset&apos;s interest rate and the name&apos;s dividend yield.
            {view === "positions" ? " The pricing link on the card has the method and the yield each name was modelled at." : ""}
          </p>
        </HelpSection>
      </>
    ),
  };
}

/** The ruleset as a lightbox (Live → positions): each setting on a line, then the raw JSON. */
function flattenRules(v: unknown, path = ""): Array<[string, string]> {
  if (v !== null && typeof v === "object" && !Array.isArray(v)) {
    return Object.entries(v as Record<string, unknown>).flatMap(([k, x]) => flattenRules(x, path === "" ? k : `${path}.${k}`));
  }
  return [[path, Array.isArray(v) ? JSON.stringify(v) : String(v)]];
}

export function rulesetBox(ruleset: string | null | undefined, rules: Record<string, unknown> | null | undefined): Box {
  return {
    id: "ruleset",
    kicker: "position evaluation ›",
    title: `Ruleset ${ruleset ?? "—"}`,
    tabs: [
      { id: "rules", label: "rules" },
      { id: "raw", label: "raw" },
    ],
    body: (tab) =>
      !rules ? (
        <p className="muted">—</p>
      ) : tab === "raw" ? (
        <pre className="pf-ruleset">{JSON.stringify(rules, null, 2)}</pre>
      ) : (
        <table className="data-table lv-rules">
          <thead>
            <tr>
              <th>setting</th>
              <th>value</th>
            </tr>
          </thead>
          <tbody>
            {flattenRules(rules).map(([k, x]) => (
              <tr key={k}>
                <td>{k}</td>
                <td>{x}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ),
  };
}

export { ACCOUNT_PARAM };
export const ALL_ACCOUNTS = "all";

const accountKey = (a: Pick<ManageAccount, "account">) => a.account ?? "?";

/**
 * Which account the tabs draw: the one the query names when the evaluation has it, every account
 * when asked for `all`, and otherwise the first (the main login's). With one account there is no
 * select and that account is the page; null only when there is none.
 */
export function pickAccount(names: string[], asked: string | null): string | null {
  if (names.length === 0) return null;
  if (names.length === 1) return names[0]!;
  if (asked === ALL_ACCOUNTS) return ALL_ACCOUNTS;
  return asked !== null && names.includes(asked) ? asked : names[0]!;
}

/**
 * The four tabs read one evaluation file (2026-10-18: split from the single `manage` tab, whose dozen
 * account cards had buried the action list; 2026-10-20: the wheel, then the PMCCs). Each keeps the
 * evaluation header, because its caveats -- missing order chains, missing earnings dates, an
 * unapplied rule -- qualify all.
 */
function EvaluationPage({ view }: { view: keyof typeof VIEW_TITLE }) {
  const title = VIEW_TITLE[view];
  const plain = PLAIN_VIEWS.includes(view);
  const [session, setSession] = useState<string | undefined>(undefined);
  const { data, isLoading, isError } = useManage(session);
  const tradingDay = useOverview().data?.watchdog?.isTradingDay ?? null;
  const sessions = data?.sessions ?? [];
  const snapMs = parseSuiteTs(data?.snapshotGeneratedAt ?? null);
  const nowMs = Date.now();
  const newest = data?.session !== null && data?.session !== undefined && data.session === sessions[sessions.length - 1];
  const late = newest ? snapshotLate(snapMs, nowMs, tradingDay) : null;
  // Live marks only beside the newest evaluation, and only on the views that show marks or greeks.
  const wantLive = newest && (view === "positions" || view === "portfolio" || view === "wheel" || view === "pmcc");
  const live = liveMarks(useManageLive(wantLive).data);
  const accounts = data?.accounts ?? [];
  const [params, setParams] = useSearchParams();
  const chosen = pickAccount(accounts.map(accountKey), params.get(ACCOUNT_PARAM));
  const shown = chosen === ALL_ACCOUNTS ? accounts : accounts.filter((a) => accountKey(a) === chosen);
  const alone = shown.length === 1 ? shown[0]! : null;
  // Several accounts and no PMCC in any: the one explanation, once, under no account's name.
  const withPmcc = view === "pmcc" ? shown.filter(pmccHasContent) : [];
  const drawn = view !== "pmcc" || alone !== null ? shown : withPmcc.length > 0 ? withPmcc : shown.slice(0, 1);
  const oversize = oversizeMultiple(data?.rules);
  const accountPicker =
    accounts.length > 1 ? (
      <select
        className="chip review-session-select"
        value={chosen ?? ""}
        onChange={(e) => {
          const next = new URLSearchParams(params);
          next.set(ACCOUNT_PARAM, e.target.value);
          setParams(next, { replace: true });
        }}
        aria-label="account"
      >
        {accounts.map((a) => (
          <option key={accountKey(a)} value={accountKey(a)}>
            {accountTitle(a)}
          </option>
        ))}
        <option value={ALL_ACCOUNTS}>all accounts</option>
      </select>
    ) : null;
  const notPmccs = view === "pmcc" ? notPmccBox(shown) : null;
  const notPmcc = notPmccs ? [notPmccs] : [];
  const picker =
    sessions.length > 1 ? (
      <select
        className="chip review-session-select"
        value={data?.session ?? ""}
        onChange={(e) => setSession(e.target.value)}
        aria-label="session"
      >
        {[...sessions].reverse().map((s) => (
          <option key={s} value={s}>
            {s}
          </option>
        ))}
      </select>
    ) : null;

  if (data && data.session === null) {
    return (
      <Card title={title} isError={isError}>
        <p className="muted">
          No evaluation has been written yet. It runs every 30 minutes from 10:00 to 16:35 ET on trading days once{" "}
          <code>manage.enabled</code> is true in the orchestrator config (then re-run <code>install</code>), or by hand with{" "}
          <code>run.py manage</code>. The ruleset is <code>~/.cherrypick/config/manage.json</code>.
        </p>
      </Card>
    );
  }

  return (
    <LiveMarksContext.Provider value={wantLive && live?.payload.session === data?.session ? live : null}>
      <LiveBoxes boxes={view === "positions" ? [rulesetBox(data?.ruleset, data?.rules), pricingBox(data)] : view === "pmcc" ? notPmcc : []}>
        <div className="view-fade" style={{ display: "grid", gap: "1rem" }}>
          {/* The card's "as of" is the snapshot's time, not the browser's last poll: the poll re-reads
          the same file every minute, and its clock said nothing about how old the marks were. */}
          <EvalHead
            wrap={plain}
            card={
              <Card
                title={
                  view === "positions"
                    ? "Position evaluation"
                    : view === "portfolio"
                      ? "Portfolio"
                      : view === "wheel"
                        ? "Wheel"
                        : view === "pmcc"
                          ? "PMCC"
                          : title
                }
                collapseKey={view === "positions" ? "positions-evaluation" : title}
                className={plain ? (HEAD_ONLY.includes(view) ? "lv-12 is-head" : "lv-12") : undefined}
                updatedAt={snapMs ?? undefined}
                isError={isError}
                help={evalHelp(view, data)}
                controls={
                  <>
                    {accountPicker ??
                      (HEAD_ONLY.includes(view) && alone !== null ? <span className="muted wh-alone">{accountTitle(alone)}</span> : null)}
                    {picker}
                    <BoxButton id="notpmcc">
                      Not PMCCs <span className="pf-more-k">{notPmccSpreads(shown).length}</span>
                    </BoxButton>
                  </>
                }
                warnings={
                  <>
                    {view === "portfolio" && alone !== null ? zeroDteChip([alone]) : null}
                    {data && !data.rulesSource && (
                      <WarnChip label="default ruleset" title="The shipped ruleset">
                        ruleset {data.ruleset ?? "—"}: the shipped default (no <code>manage.json</code>)
                      </WarnChip>
                    )}
                    {late !== null && (
                      <WarnChip tone="bad" label={`snapshot ${ageText(late * 60_000)} old`} title="A run looks missed">
                        <p>
                          the newest snapshot is {ageText(late * 60_000)} old: a 30-minute run looks to have been missed, so every mark,
                          greek and verdict here is older than the schedule says
                        </p>
                        <p className="muted">
                          manage snapshots every 30 minutes, 10:00-16:35 ET; this only reads the file's time, and asks for no run
                        </p>
                      </WarnChip>
                    )}
                    <LiveStatus
                      accounts={chosen === ALL_ACCOUNTS || chosen === null ? null : [chosen]}
                      day={view === "positions" || view === "portfolio"}
                    />
                    {data?.error && (
                      <WarnChip tone="bad" label="evaluation error" title="Evaluation error">
                        {data.error}
                      </WarnChip>
                    )}
                    {data?.snapshotStale && (
                      <WarnChip tone="bad" label="snapshot older than the code" title="Snapshot older than the code">
                        <p>{data.snapshotStale}</p>
                        <p className="muted">the watchdog's manage.snapshot_version check; no broker read is made to fix it</p>
                      </WarnChip>
                    )}
                    {data?.preOpen && (
                      <WarnChip tone="bad" label="before the open" title="Taken before the open">
                        taken {data.preOpen.takenAt ?? "—"} ET, before the open: spot and marks are the last session's close, so every
                        delta, theta and stress figure reads off it
                        {data.preOpen.expiringUnpriced.length
                          ? ` · options expiring today have no quote and are left unpriced (${data.preOpen.expiringUnpriced.join(", ")})`
                          : ""}{" "}
                        · a run after 09:30 reprices
                      </WarnChip>
                    )}
                    {data?.early && (
                      <WarnChip label="opening half hour" title="Marks from the opening half hour">
                        marks from {data.early.takenAt ?? "—"} ET, the opening half hour: prices, P&amp;L and needs-a-look stand; every
                        verdict is held until {data.early.verdictsFrom ?? "10:00"} ET, when the quotes have settled
                      </WarnChip>
                    )}
                    {data?.metricsError && (
                      <WarnChip label="no earnings dates" title="Earnings and dividend dates unavailable">
                        earnings and dividend dates unavailable ({data.metricsError}); price rules still ran
                      </WarnChip>
                    )}
                    {data?.transactionsError && (
                      <WarnChip label="no order chains" title="Order chains unavailable">
                        order chains unavailable ({data.transactionsError}): every trade is priced from its open legs, so a rolled trade's
                        earlier credits are not in its basis
                      </WarnChip>
                    )}
                    {(data?.ruleWarnings ?? []).map((w) => (
                      <WarnChip key={w} tone="bad" label="rules" title="A rule could not be read">
                        rules: {w}
                      </WarnChip>
                    ))}
                  </>
                }
              >
                {plain && !HEAD_ONLY.includes(view) && alone !== null ? (
                  <AccountTiles a={alone} oversize={oversize} named={accounts.length === 1} whole={view === "portfolio"} />
                ) : null}
                {view === "positions" ? (
                  <div className="lt-foot pe-foot">
                    <BoxButton id="ruleset">Ruleset</BoxButton>
                    <BoxButton id="pricing">Pricing</BoxButton>
                  </div>
                ) : null}
              </Card>
            }
          />
          <VerdictsHeld.Provider value={data?.early ? (data.early.verdictsFrom ?? "10:00") : null}>
            {drawn.map((a) =>
              view === "positions" ? (
                <PositionsAccount key={a.account ?? "?"} a={a} loading={isLoading} oversize={oversize} alone={alone !== null} />
              ) : view === "portfolio" ? (
                <PortfolioAccount key={a.account ?? "?"} a={a} oversize={oversize} rules={data?.rules} alone={alone !== null} />
              ) : view === "wheel" ? (
                <WheelCards key={a.account ?? "?"} a={a} named={alone === null} />
              ) : (
                <PmccCards key={a.account ?? "?"} a={a} rules={data?.rules} named={alone === null && withPmcc.length > 0} />
              ),
            )}
          </VerdictsHeld.Provider>
        </div>
      </LiveBoxes>
    </LiveMarksContext.Provider>
  );
}

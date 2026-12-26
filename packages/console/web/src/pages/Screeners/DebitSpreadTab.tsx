import type { DebitSpreadAccount, DebitSpreadPayload, DebitSpreadRow, DebitSpreadWidth } from "@console/shared";
import { HelpSection, HelpWarn, type CardHelpContent } from "../../components/CardHelp";
import { FilterGroup, FilterSwitch, SortSection, sortRows, useSortChoice, type SortOption } from "../../components/FilterSort";
import { GuideLink } from "../../components/GuideLink";
import { Pager, usePage } from "../../components/ScopeBar";
import { Section } from "../../components/Section";
import { useViewChoice } from "../../components/ViewSwitch";
import { WarnChip } from "../../components/WarnChip";
import { useDebitSpreadList } from "../../lib/api";
import { fmtGrouped } from "../../lib/format";
import { chartHref } from "../Chart/chartRoute";
import { TradeCard, TradeCards, dayMonth, type TradeCardModel } from "../Live/TradeCard";
import { earningsText, fairText } from "./OwnListTab";
import {
  BoxOpenButton,
  PanelChoice,
  ScreenerCard,
  ScreenerLayout,
  SessionSelect,
  SymbolSearch,
  noRowLine,
  useParamState,
  useScreenerBoxes,
  type ScreenerBox,
} from "./ScreenerParts";
import { CardWait } from "../../components/CardWait";

/**
 * The debit-spread list (`packages/technicals` `debitspreads.py`): the chart setups' fresh entries bought
 * as verticals, on names whose own IV rank is low. A row carries every width that pays the reward floor;
 * this shows the widest whose debit is within what manage says one debit spread may cost on the account
 * (`debit_spread_budget`). No percentage is worked out here, and nothing is ranked: rows are by symbol.
 *
 * NO TESTED EDGE. Warnings are chips; the other widths and the leg quotes open from the blue chip.
 */

const PAGE_SIZES = [24, 48, 96, 192] as const;

export type Sizing = "fits" | "too-big" | "not-sized";
export type EarningsFilter = "without" | "with" | "any";

/** The width a row leads with. Sized: the widest passing one within the budget. Otherwise the narrowest
 *  passing one, marked too big or not sized. A list from before the leg bars has no verdict to fail. */
export function lead(r: DebitSpreadRow, dollars: number | null): { width: DebitSpreadWidth; sizing: Sizing } | null {
  const ok = r.widths.filter((w) => w.passes !== false);
  const narrowest = ok[0];
  if (narrowest === undefined) return null;
  if (dollars === null) return { width: narrowest, sizing: "not-sized" };
  const fitting = ok.filter((w) => w.maxLoss <= dollars);
  const widest = fitting[fitting.length - 1];
  return widest === undefined ? { width: narrowest, sizing: "too-big" } : { width: widest, sizing: "fits" };
}

export interface DebitFilters {
  dollars: number | null;
  allSizes: boolean;
  earnings: EarningsFilter;
  side: "both" | "call" | "put";
  q: string;
}

function earningsHides(r: DebitSpreadRow, f: EarningsFilter): boolean {
  if (f === "any") return false;
  return f === "with" ? r.earnings !== "in-trade" : r.earnings === "in-trade";
}

/** Each hidden row counted once, under the first filter that hides it. */
export function applyFilters(all: DebitSpreadRow[], f: DebitFilters) {
  const hidden = { side: 0, tooBig: 0, earnings: 0, unmatched: 0 };
  const shown: DebitSpreadRow[] = [];
  for (const r of all) {
    const l = lead(r, f.dollars);
    if (l === null) continue;
    if (f.side !== "both" && r.spread !== f.side) hidden.side++;
    else if (!f.allSizes && l.sizing === "too-big") hidden.tooBig++;
    else if (earningsHides(r, f.earnings)) hidden.earnings++;
    else if (f.q !== "" && !r.symbol.includes(f.q)) hidden.unmatched++;
    else shown.push(r);
  }
  return { shown, hidden };
}

/** Whole dollars, with cents only where there are some, so max loss and max profit add up to the width. */
function money(v: number): string {
  const cents = Math.round(v * 100) % 100 !== 0 ? 2 : 0;
  return `$${v.toLocaleString("en-US", { minimumFractionDigits: cents, maximumFractionDigits: cents })}`;
}

/** Per share: cents, and the half or quarter cent the working price can land on, never rounded away. */
function price(v: number): string {
  const units = Math.round(v * 10_000);
  return v.toFixed(units % 100 === 0 ? 2 : units % 10 === 0 ? 3 : 4);
}

function pct(v: number | null): string {
  return v === null ? "—" : `${(v * 100).toFixed(0)}%`;
}

function quote(bid: number | null, ask: number | null): string {
  return `${bid === null ? "—" : bid.toFixed(2)} / ${ask === null ? "—" : ask.toFixed(2)}`;
}

function boxId(r: DebitSpreadRow): string {
  return `ds-${r.symbol}-${r.spread}`;
}

function budgetText(a: DebitSpreadAccount): string {
  const share = a.capPct === null ? "" : ` (${(a.capPct * 100).toFixed(1).replace(/\.0$/, "")}% of net liq)`;
  return a.dollars === null ? "no amount: net liq or buying power is unknown" : `${money(a.dollars)}${share}`;
}

export function spreadModel(
  r: DebitSpreadRow,
  account: DebitSpreadAccount | null,
  open: ((id: string) => void) | null,
  showWindow = true,
): TradeCardModel | null {
  const l = lead(r, account?.dollars ?? null);
  if (l === null) return null;
  const { width: w, sizing } = l;
  const right = r.spread === "call" ? "C" : "P";
  const rank = `IV rank ${r.ivRank.toFixed(0)}`;
  return {
    key: boxId(r),
    symbol: r.symbol,
    symbolHref: chartHref(r.symbol, "1d"),
    spot: fmtGrouped(r.spot),
    shape: `buy ${r.long.strike}/${w.short.strike}${right} · ${r.dte} d · ${dayMonth(r.expiry)}`,
    chips: (
      <>
        <span className={`chip ${r.spread === "call" ? "chip-ok" : "chip-hold"}`}>{r.spread} spread</span>
        {sizing === "too-big" && account ? (
          <WarnChip label="too big" title="No width fits the account">
            One debit spread may cost {budgetText(account)}. The narrowest width shown costs {money(w.maxLoss)}.
          </WarnChip>
        ) : null}
        {sizing === "not-sized" ? (
          <WarnChip tone="plain" label="not sized" title="Not sized to an account">
            This session has no amount for the account, so this is the narrowest width, not one that fits.
          </WarnChip>
        ) : null}
        {r.earnings === "in-trade" ? (
          <WarnChip label="earnings" title="Earnings in the cycle">
            {earningsText(r)}
          </WarnChip>
        ) : null}
        {r.earnings === "unknown" ? (
          <WarnChip tone="plain" label="earnings unknown" title="Earnings date unknown">
            {earningsText(r)}
          </WarnChip>
        ) : null}
        {r.conflict ? (
          <WarnChip label="conflict" title="Setups both ways">
            The name has a fresh long setup and a fresh short one, so it has a call spread and a put spread here.
          </WarnChip>
        ) : null}
        {r.exDividend === "in-trade" ? (
          <WarnChip label="ex-div" title="Ex-dividend before expiry">
            Ex-dividend {r.exDividendDate ? dayMonth(r.exDividendDate) : "before expiry"}: a short call in the money can be assigned early.
          </WarnChip>
        ) : null}
        {showWindow && r.window !== null && r.window !== "30-45" ? (
          <WarnChip label={r.window} title={`${r.window} day monthly`}>
            No standard monthly fell 30-45 days out, so this is the latest monthly {r.window} days out.
          </WarnChip>
        ) : null}
        {r.leveraged ? (
          <WarnChip tone="plain" label={r.leveraged} title="Daily-reset fund">
            A daily-reset fund: it decays and gaps in ways its delta does not price.
          </WarnChip>
        ) : null}
      </>
    ),
    cash: -w.maxLoss,
    side: [`max profit ${money(w.maxProfitDollars)}`, `${w.rewardRisk.toFixed(1)}× the debit`],
    bar: null,
    hideBar: true,
    barTitle: "",
    label: `${rank} · breakeven ${w.breakeven.toFixed(2)}`,
    open: { date: "proposed", price: `${price(w.debit)} db` },
    legs: [
      { buy: true, text: `1 ${r.expiry} ${r.long.strike}${right}`, quote: quote(r.long.bid, r.long.ask) },
      { buy: false, text: `1 ${r.expiry} ${w.short.strike}${right}`, quote: quote(w.short.bid, w.short.ask) },
    ],
    after: [`${r.setups.join(", ")} setup · IV ${pct(r.ivIndex)}, realized ${pct(r.hv30)}`],
    foot: [earningsText(r), fairText(r.fair)],
    extra: open ? (
      <BoxOpenButton onOpen={() => open(boxId(r))}>
        {r.symbol} · {r.widths.length === 1 ? "quotes" : `all ${r.widths.length} widths`}
      </BoxOpenButton>
    ) : undefined,
  };
}

/** The lightbox: the card, then every width of the row, the shown one marked. */
export function WidthsBody({ r, account }: { r: DebitSpreadRow; account: DebitSpreadAccount | null }) {
  const m = spreadModel(r, account, null);
  const l = lead(r, account?.dollars ?? null);
  const right = r.spread === "call" ? "C" : "P";
  const dollars = account?.dollars ?? null;
  const mark = (w: DebitSpreadWidth) => {
    if (w === l?.width) return <span className="chip chip-ok">shown</span>;
    if (w.passes === false) return <span className="chip">thin</span>;
    return dollars !== null && w.maxLoss > dollars ? <span className="chip">too big</span> : null;
  };
  return (
    <>
      {m ? <TradeCard m={m} /> : null}
      <div style={{ overflowX: "auto", marginTop: 12 }}>
        <table className="data-table" aria-label={`${r.symbol} widths`}>
          <thead>
            <tr>
              <th>sell</th>
              <th className="num">debit</th>
              <th className="num">max loss</th>
              <th className="num">max profit</th>
              <th className="num">reward</th>
              <th className="num">mid</th>
              <th className="num">natural</th>
            </tr>
          </thead>
          <tbody>
            {r.widths.map((w) => (
              <tr key={w.short.strike}>
                <th>
                  {`${w.short.strike}${right}`} {mark(w)}
                </th>
                <td className="num">{price(w.debit)}</td>
                <td className="num">{money(w.maxLoss)}</td>
                <td className="num">{money(w.maxProfitDollars)}</td>
                <td className="num">{w.rewardRisk.toFixed(1)}×</td>
                <td className="num muted">{w.debitMid === null ? "—" : price(w.debitMid)}</td>
                <td className="num muted">{w.debitNatural === null ? "—" : price(w.debitNatural)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

/** Never by reward or max profit: an order by either would read as one by edge. */
export function debitSorts(dollars: number | null): SortOption<DebitSpreadRow>[] {
  return [
    { id: "symbol", label: "symbol", hint: "A to Z", key: (r) => r.symbol },
    { id: "max-loss", label: "max loss", hint: "smallest first", key: (r) => lead(r, dollars)?.width.maxLoss ?? null },
    { id: "expiry", label: "expiry", hint: "soonest first", key: (r) => r.dte },
  ];
}

export function debitHelp(d: DebitSpreadPayload | undefined): CardHelpContent {
  const dropped = Object.entries(d?.dropped ?? {});
  return {
    title: "Where these come from",
    body: (
      <>
        <HelpWarn title="No tested edge">
          <p>
            Item 17 tested these chart setups as credit spreads and none passed. Item 172 tests them as debit spreads by IV rank. These are
            trades the rule finds, not recommendations.
          </p>
        </HelpWarn>
        <HelpSection title="The rule">
          <p>
            A chart setup entered in the last {d?.rule.recentSessions ?? 5} sessions, on a tradable name whose own IV rank is under{" "}
            {d?.rule.ivRankMax ?? 20}. A long setup buys a call spread, a short one a put spread. The bought option is the one nearest{" "}
            {(d?.rule.longDelta ?? 0.45).toFixed(2)} delta on the standard monthly 30–45 days out. The sold option runs out to the strike
            nearest {(d?.rule.shortDelta ?? 0.25).toFixed(2)} delta, and a width is listed when its max profit is at least{" "}
            {d?.rule.minReward ?? 1}× the debit.
          </p>
        </HelpSection>
        <HelpSection title="The size">
          <p>
            One contract, the widest listed that fits: at most {d?.account ? budgetText(d.account) : "manage's per-trade share of net liq"},
            and never more than the buying power available. How full the account already is is not judged here.
          </p>
        </HelpSection>
        <HelpSection title="Money">
          <p>
            The debit is per share at the working price, halfway between the mid and the natural fill. Max loss and max profit are whole
            dollars for one contract. All are before fees.
          </p>
        </HelpSection>
        {dropped.length > 0 ? (
          <HelpSection title="Left out">
            <p>No row for: {dropped.map(([k, v]) => `${v} (${k})`).join(", ")}.</p>
          </HelpSection>
        ) : null}
        <GuideLink to="/help/screeners#the-income-lists" />
      </>
    ),
  };
}

export function DebitSpreadTab() {
  const { params, set, clear } = useParamState();
  const { data, isLoading, isError } = useDebitSpreadList(params.get("day"));
  const [sort, setSort] = useSortChoice("debit-spreads", "symbol");
  const [view, setView] = useViewChoice("debit-spreads");
  const sideParam = params.get("side");
  const side = sideParam === "call" || sideParam === "put" ? sideParam : "both";
  const erParam = params.get("earnings");
  const earnings: EarningsFilter = erParam === "with" || erParam === "any" ? erParam : "without";
  const allSizes = params.get("size") === "all";
  const q = (params.get("q") ?? "").trim().toUpperCase();

  const account = data?.account ?? null;
  const dollars = account?.dollars ?? null;
  const all = data?.rows ?? [];
  const { shown, hidden } = applyFilters(all, { dollars, allSizes, earnings, side, q });
  // One fallback window across every row is said once, at the top, not on each card.
  const windows = new Set(all.map((r) => r.window ?? "30-45"));
  const oneWindow = windows.size === 1 ? [...windows][0] : null;
  const sharedWindow = oneWindow !== null && oneWindow !== "30-45" ? oneWindow : null;
  const sorts = debitSorts(dollars);
  const sorted = sortRows(
    shown,
    sorts.find((s) => s.id === sort.id),
    sort.reversed,
  );
  const { page, setOffset, setLimit } = usePage([data?.day, side, allSizes, earnings, q, sort.id, sort.reversed], 48);
  const rows = sorted.slice(page.offset, page.offset + page.limit);
  const latest = data?.days[0] ?? null;

  const boxes: ScreenerBox[] = sorted.map((r) => ({
    id: boxId(r),
    kicker: "debit spreads ›",
    title: `${r.symbol} · ${r.spread} spread widths`,
    tabs: [{ id: "widths", label: "widths" }],
    body: () => <WidthsBody r={r} account={account} />,
  }));
  const box = useScreenerBoxes(boxes);

  const sortChanged = sort.id !== "symbol" || sort.reversed;
  const changed =
    (sortChanged ? 1 : 0) + (side !== "both" ? 1 : 0) + (allSizes ? 1 : 0) + (earnings !== "without" ? 1 : 0) + (q !== "" ? 1 : 0);
  const reset = () => {
    void setSort({ id: "symbol", reversed: false });
    clear(["side", "size", "earnings", "q"]);
  };
  const hiddenParts = [
    hidden.side > 0 ? `${hidden.side} other side` : "",
    hidden.tooBig > 0 ? `${hidden.tooBig} too big` : "",
    hidden.earnings > 0 ? `${hidden.earnings} ${earnings === "with" ? "without earnings" : "earnings"}` : "",
    hidden.unmatched > 0 ? `${hidden.unmatched} not “${q}”` : "",
  ].filter(Boolean);
  const quoted = data?.chainTakenAt
    ? new Date(data.chainTakenAt).toLocaleTimeString("en-US", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit" })
    : null;
  const halfDay = (data?.dropped ?? {})["half-day session"];
  const sizedTo = account !== null && dollars !== null ? `sized to ${account.name ?? "the account"} · ${money(dollars)}` : "not sized";

  return (
    <ScreenerLayout>
      <Section concept="income" tag="debit" question="Which bought spreads fit the account while vol is low?">
        <ScreenerCard
          title="debit spreads"
          help={debitHelp(data)}
          flag="no tested edge"
          extra={
            data ? <SessionSelect days={data.days} day={data.day} latest={latest} label="Session" onChange={(d) => set("day", d)} /> : null
          }
          view={{ value: view, onChange: setView }}
          filter={{
            changed,
            parts: [
              side === "both" ? "both sides" : `${side} spreads`,
              `by ${sorts.find((s) => s.id === sort.id)?.label ?? sort.id}${sort.reversed ? ", reversed" : ""}`,
              sizedTo,
              ...(quoted ? [`quoted ${quoted} ET`] : []),
              ...(hiddenParts.length > 0 ? [`hidden: ${hiddenParts.join(" · ")}`] : []),
            ],
            note: `${shown.length} of ${all.length}`,
            onReset: reset,
            panel: (
              <>
                <FilterGroup title="side">
                  <PanelChoice
                    label="Side"
                    value={side}
                    options={[
                      { id: "both", label: "both" },
                      { id: "call", label: "call spreads" },
                      { id: "put", label: "put spreads" },
                    ]}
                    onChange={(s) => set("side", s === "both" ? null : s)}
                  />
                </FilterGroup>
                <FilterGroup title="earnings in the cycle">
                  <PanelChoice
                    label="Earnings in the cycle"
                    value={earnings}
                    options={[
                      { id: "without", label: "without", title: "No report due before this spread expires. An unknown date stays shown." },
                      { id: "with", label: "with", title: "Only names with a report due before this spread expires." },
                      { id: "any", label: "any" },
                    ]}
                    onChange={(s) => set("earnings", s === "without" ? null : s)}
                  />
                </FilterGroup>
                <FilterGroup title="filters">
                  <FilterSwitch
                    label="Fits the account"
                    description={
                      account && dollars !== null
                        ? `Hide a name whose narrowest width costs more than ${budgetText(account)}, from the ${data?.day ?? ""} evaluation.`
                        : "No amount for the account this session, so nothing is hidden for size."
                    }
                    on={!allSizes}
                    onChange={(on) => set("size", on ? null : "all")}
                  />
                </FilterGroup>
                <SortSection sorts={sorts} choice={sort} fallback="symbol" onChange={setSort} />
                <FilterGroup title="symbol">
                  <SymbolSearch value={params.get("q") ?? ""} onChange={(v) => set("q", v === "" ? null : v)} />
                </FilterGroup>
              </>
            ),
          }}
        >
          {data?.chainComplete === false || halfDay || sharedWindow ? (
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginBottom: 8 }}>
              {data?.chainComplete === false ? (
                <WarnChip label="incomplete reading" title="Incomplete reading">
                  The afternoon reading did not finish{data.chainProblem ? ` (${data.chainProblem})` : ""}, so some names are missing.
                </WarnChip>
              ) : null}
              {sharedWindow ? (
                <WarnChip label={sharedWindow} title={`${sharedWindow} day monthly`}>
                  No standard monthly fell 30-45 days out for any name, so every row is on the latest monthly {sharedWindow} days out.
                </WarnChip>
              ) : null}
              {halfDay ? (
                <WarnChip label="half day" title="Half-day session">
                  An early-close session builds no rows: half days are not traded. Pick the last full session.
                </WarnChip>
              ) : null}
            </div>
          ) : null}
          {isError && <p className="muted">Could not read the list.</p>}
          {isLoading && <CardWait shape="table" rows={8} />}
          {data && data.day === null && <p className="muted">No list built yet: it is built at 15:10 ET on a trading day.</p>}
          {data && data.day !== null && !data.built && (
            <p className="muted">No debit-spread list for this session: it was built before the list existed.</p>
          )}
          <TradeCards
            models={rows
              .map((r) => spreadModel(r, account, box.open, sharedWindow === null))
              .filter((m): m is TradeCardModel => m !== null)}
          />
          {shown.length > PAGE_SIZES[0] && (
            <Pager
              offset={page.offset}
              limit={page.limit}
              total={shown.length}
              pageSizes={PAGE_SIZES}
              onOffset={setOffset}
              onLimit={setLimit}
            />
          )}
          {data && data.built && all.length > 0 && shown.length === 0 && <p className="muted">Nothing matches these filters.</p>}
          {data && data.built && all.length === 0 && !halfDay && <p className="muted">{noRowLine(data.dropped)}</p>}
        </ScreenerCard>
      </Section>
      {box.node}
    </ScreenerLayout>
  );
}

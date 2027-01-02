import type { ReactNode } from "react";
import type { DebitSpreadAccount, DebitSpreadPayload, DebitSpreadRow } from "@console/shared";
import { CardHelpButton, HelpSection, HelpWarn, type CardHelpContent } from "../../components/CardHelp";
import { sortRows, useSortChoice } from "../../components/FilterSort";
import { Card } from "../../components/DataTable";
import { CardWait } from "../../components/CardWait";
import { GuideLink } from "../../components/GuideLink";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { useDebitSpreadList } from "../../lib/api";
import { fmtCount, fmtGrouped, plural } from "../../lib/format";
import { Legend, help, shortDay } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Pick, dayLabel } from "../Meic/SummarySlide";
import { PricedChips } from "./CreditSpreadTab";
import { setupWords } from "./CreditTrade";
import { DebitTrade, amount, spreadName, strikes } from "./DebitTrade";
import {
  accountLater,
  DayStep,
  Drops,
  Empty,
  FindName,
  FunnelBody,
  Layout,
  stepDays,
  Switch,
  useTradeJump,
  type Reason,
} from "./IncomeParts";
import { useParamState } from "./ScreenerParts";
import { DEBIT_SORTS, applyFilters, costOf, madeOf, rowId, type DebitFilters, type HiddenBy, type Spread } from "./debitRows";

/**
 * The debit-spread list (`packages/technicals` `debitspreads.py`): the chart setups' fresh entries bought as
 * verticals, on names whose own IV rank is low. A row carries every width that pays the reward floor; this shows
 * the widest whose cost after its opening fee is within what manage says one may cost on the account
 * (`debit_spread_budget`). Every figure is theirs; this filters and places them, and ranks nothing.
 *
 * NO TESTED EDGE: items 17 and 172 both failed, so the amber chip stays while the tab shows.
 *
 * Three cards: what each filter hides, with its switch beside the count; the spreads left beside the one picked
 * (`?pick=`, `?width=`); and why the rest of the names have no row. Many days have none that fits, so that page
 * names every spread the switches hide, and the last session one fit.
 */

const SIDES = ["both", "calls", "puts"] as const;
const HALF_DAY = "half-day session";

/** The tab's header beside its title: the ?, and the standing word that nothing here has an edge. */
export function DebitHead() {
  const { params } = useParamState();
  const { data } = useDebitSpreadList(params.get("day"));
  return (
    <>
      <span className="pf-plain">
        <CardHelpButton cardTitle="debit spreads" help={debitHelp(data)} />
      </span>
      <div className="mf-controls ly-head">
        <WarnChip label="no tested edge" title="No tested edge">
          <p>We tested buying these spreads on past prices, on the days options were cheap for the name. They failed.</p>
          <p>Use the list to price a trade you already want. It is never ordered by what a spread can make.</p>
        </WarnChip>
      </div>
    </>
  );
}

const share = (a: DebitSpreadAccount) => (a.capPct === null ? null : `${(a.capPct * 100).toFixed(1).replace(/\.0$/, "")}%`);

/** Whether the day's list was built before the opening fee was counted, so nothing on it may say it was. */
const beforeFees = (rows: readonly DebitSpreadRow[]): boolean => rows.some((r) => r.widths.some((w) => w.trade === null));

export function debitHelp(d: DebitSpreadPayload | undefined): CardHelpContent {
  const rule = d?.rule;
  return {
    title: "Where these come from",
    body: (
      <>
        <HelpWarn title="No tested edge">
          <p>
            Item 17 tested these chart setups as credit spreads and none passed. Item 172 tested them as debit spreads on names with a low
            IV rank, at three strikes to buy, and all three failed. These are trades the rule finds, not recommendations.
          </p>
        </HelpWarn>
        <HelpSection title="The rule">
          <p>
            A chart setup that started on one of the last {rule?.recentSessions ?? 5} closes, on a name whose own IV rank is under{" "}
            {rule?.ivRankMax ?? 20}: its options are cheap against their own past year. One that points up is a call spread, one that points
            down is a put spread.
          </p>
        </HelpSection>
        <HelpSection title="The spread">
          <p>
            On the monthly 30–45 days out, else 28–63. The bought strike is the one nearest {(rule?.longDelta ?? 0.45).toFixed(2)} delta.
            The sold one goes no further out than the strike nearest {(rule?.shortDelta ?? 0.25).toFixed(2)} delta. Before fees, each width
            can make at least {rule?.minReward ?? 1}× what it costs.
          </p>
        </HelpSection>
        <HelpSection title="The size">
          <p>
            One contract, the widest the account can spend on
            {d !== undefined && beforeFees(d.rows) ? ", before fees" : " after the opening fee"}:{" "}
            {d?.account?.dollars != null ? `${amount(d.account.dollars)} that day` : "a set share of net liq"}, and never more than its free
            buying power. How full the account already is is not judged here.
          </p>
        </HelpSection>
        <GuideLink to="/help/screeners#the-income-lists" />
      </>
    ),
  };
}

/* --- what is left, and why --------------------------------------------------------------- */

const FUNNEL_HELP = help("What is left, and why", [
  ["The bar", "Every spread on the day’s list, on the side picked: the ones shown, then the ones each reason hides."],
  [
    "The switches",
    "Turn one off to bring those spreads back, marked with the reason. A spread that a second switch also hides stays hidden.",
  ],
  ["Counted once", "A spread that fails for two reasons is counted under the first one, from the top."],
  ["Fits", "Within the account’s limit with its opening fee, and no report before expiry."],
  ["What one may cost", "The account’s own limit for one trade, from that day’s reading of it. It is not set here."],
]);

function AccountChip({ account }: { account: DebitSpreadAccount | null }) {
  if (account === null || account.dollars === null)
    return (
      <WarnChip label="not sized" title="No amount for the account">
        <p>
          {account === null
            ? "No reading of the account was kept for this day"
            : "The account’s value or buying power was not known that day"}
          , so nothing is hidden for its cost and each name shows its narrowest spread.
        </p>
      </WarnChip>
    );
  const of = share(account);
  return (
    <span
      className="chip"
      title={`${of === null ? "The limit for one trade" : `${of} of the value`} of account ${account.name ?? "****"}, and never more than its free buying power.`}
    >
      up to {amount(account.dollars)} per spread
    </span>
  );
}

/* --- the spreads ------------------------------------------------------------------------- */

/** Rows drawn before the rest are asked for. */
const ROWS = 12;

function RowChips({ s, dollars, mixed, refreshed }: { s: Spread; dollars: number | null; mixed: boolean; refreshed: boolean }) {
  const { row: r, width: w } = s;
  const chip = (cls: string, words: string, title: string) => (
    <span key={words} className={`chip ${cls}`} title={title}>
      {words}
    </span>
  );
  const chips = [
    s.sizing === "too-big" && dollars !== null
      ? chip("chip-warn", "over budget", `Even its narrowest spread costs more than ${amount(dollars)}.`)
      : null,
    s.sizing === "not-sized" && !refreshed
      ? chip("", "not sized", "No amount for the account that day, so this is the narrowest spread, not one that fits.")
      : null,
    w.passes === false
      ? chip("chip-warn", "thin", "As one order, it costs too much to trade or a leg has too little open interest.")
      : null,
    r.earnings === "in-trade"
      ? chip(
          "chip-warn",
          `earnings ${r.earningsDate ? shortDay(r.earningsDate) : "inside"}`,
          "The company reports while the trade is open.",
        )
      : null,
    r.earnings === "unknown" ? chip("chip-warn", "earnings date?", "The next date is not posted, so it may fall inside the trade.") : null,
    r.exDividend === "in-trade"
      ? chip(
          "chip-warn",
          `ex-dividend ${r.exDividendDate ? shortDay(r.exDividendDate) : "inside"}`,
          "A call sold can be assigned early, the day before.",
        )
      : null,
    r.conflict ? chip("chip-warn", "setups both ways", "This name has a setup pointing up and one pointing down.") : null,
    r.leveraged ? chip("chip-warn", `${r.leveraged} fund`, "Resets daily: it can move in ways its delta does not price.") : null,
    mixed && r.window !== null && r.window !== "30-45" ? chip("", "later monthly", "No monthly was listed 30 to 45 days out.") : null,
  ].filter((c) => c !== null);
  return chips.length === 0 ? null : <div className="pk-chips">{chips}</div>;
}

function BeforeFees() {
  return (
    <WarnChip label="before fees" title="An older list">
      <p>This day’s list was built before the opening fee was counted, so its costs and profits are before fees.</p>
    </WarnChip>
  );
}

function Spreads({
  rows,
  picked,
  dollars,
  sorted,
  fits,
  later,
  refreshed,
  onPick,
}: {
  rows: Spread[];
  picked: Spread;
  dollars: number | null;
  sorted: string;
  fits: boolean;
  /** Every spread on the day's list is on a later monthly, said once at the top. */
  later: boolean;
  /** Nothing has sized any of them yet, said once at the top. */
  refreshed: boolean;
  onPick: (id: string) => void;
}) {
  const { params, set } = useParamState();
  // The picked spread is always in view: a link to one past the fold opens the whole list.
  const all = params.get("names") === "all" || rows.indexOf(picked) >= ROWS;
  const most = dollars !== null && dollars > 0 ? dollars : Math.max(1, ...rows.map((s) => costOf(s.width)));
  const expiries = [...new Set(rows.map((s) => s.row.expiry))];
  const paid = beforeFees(rows.map((s) => s.row)) ? "The price before fees" : "The price and the opening fee";
  return (
    <Card
      title={`Spreads that ${fits ? "fit" : "are left"}`}
      collapseKey="debit-names"
      className="ss-card pk-names"
      help={help("Debit spreads", [
        [
          "Each row",
          "One contract: the widest the account can spend on, or the narrowest when it can spend on none. Pick a row to see more.",
        ],
        [
          "C and P",
          "C is a call spread, for a setup that points up. P is a put spread, for one that points down. The first strike is bought.",
        ],
        [
          "Costs",
          dollars === null
            ? `${paid}, which is also the most it can lose. The bar is measured against the largest here.`
            : `${paid}, which is also the most it can lose. The bar is that against the account’s limit.`,
        ],
        ["IV rank", "Where the name’s volatility sits in its own past year, from 0 to 100. Low means its options are cheap for it."],
      ])}
      warnings={
        <>
          {rows.some((s) => s.width.trade === null) ? <BeforeFees /> : null}
          <span className="chip" title="Never ordered by what a spread can make: no test found that the bigger ones pay.">
            {sorted}
          </span>
          {expiries.length === 1 ? (
            <span className="chip" title="Every spread here is on this monthly.">
              {shortDay(expiries[0]!)}, {plural(picked.row.dte, "day")}
            </span>
          ) : null}
        </>
      }
    >
      <div className="pk-list is-spread is-debit">
        <div className="pk-row pk-row-head" aria-hidden="true">
          <span>Name</span>
          <span>Spread</span>
          <span className="pk-rank">IV rank</span>
          <span>
            Costs<i>{dollars === null ? "" : `, of ${amount(dollars)}`}</i>
          </span>
          <span>Can make</span>
        </div>
        <ul>
          {(all ? rows : rows.slice(0, ROWS)).map((s) => {
            const { row: r, width: w } = s;
            const id = rowId(r);
            const on = s === picked;
            const why = setupWords(r);
            return (
              <li key={id} className={on ? "is-on" : undefined}>
                <button
                  type="button"
                  className="pk-row"
                  aria-pressed={on}
                  aria-label={`${r.symbol}: ${spreadName(r, w)}`}
                  onClick={() => onPick(id)}
                >
                  <span>
                    <b>{r.symbol}</b>
                    <small>{fmtGrouped(r.spot)}</small>
                  </span>
                  <span className="pk-spread">
                    {strikes(r, w)}
                    <small title={why.join("; ") || undefined}>
                      {why[0] ?? "setup not recorded"}
                      {why.length > 1 ? `, +${why.length - 1}` : ""}
                      {expiries.length > 1 ? ` · ${shortDay(r.expiry)}` : ""}
                    </small>
                  </span>
                  <span className="pk-rank">{r.ivRank.toFixed(0)}</span>
                  <span className="pk-far">
                    <i>
                      <i style={{ width: `${Math.min(100, (costOf(w) / most) * 100)}%` }} />
                    </i>
                    <Cash v={-costOf(w)} />
                  </span>
                  <b>
                    <Cash v={madeOf(w)} />
                  </b>
                </button>
                <RowChips s={s} dollars={dollars} mixed={!later} refreshed={refreshed} />
              </li>
            );
          })}
        </ul>
      </div>
      {rows.length > ROWS ? (
        <div className="pf-mores pf-push">
          <button
            type="button"
            className="pf-more"
            aria-expanded={all}
            onClick={() => {
              if (all && rows.indexOf(picked) >= ROWS) set({ names: null, pick: null, width: null });
              else set("names", all ? null : "all");
            }}
          >
            {all ? "Fewer" : `All ${fmtCount(rows.length)}`}
          </button>
        </div>
      ) : null}
    </Card>
  );
}

/* --- a day with none left ---------------------------------------------------------------- */

const WHY: Record<HiddenBy, (s: Spread) => string> = {
  cost: () => "costs more than the limit",
  earnings: (s) => (s.row.earningsDate ? `reports ${shortDay(s.row.earningsDate)}` : "reports before expiry"),
  leveraged: (s) => `${s.row.leveraged} fund`,
  search: () => "not the name searched for",
};

/** Every spread the switches hide, its cost against the account's limit, and why it is hidden. */
function Hidden({ hidden, dollars, onAll }: { hidden: Array<Spread & { by: HiddenBy }>; dollars: number | null; onAll: () => void }) {
  const rows = [...hidden].sort((a, b) => rowId(a.row).localeCompare(rowId(b.row)));
  const most = 1.15 * Math.max(dollars ?? 0, ...rows.map((s) => costOf(s.width)));
  const x = (v: number) => `${(v / most) * 100}%`;
  return (
    <Card
      title="Listed, but hidden"
      collapseKey="debit-hidden"
      className="ss-card lv-6"
      help={help("Listed, but hidden", [
        ["Each row", "The widest spread the account can pay for, or the narrowest when it can pay for none. One contract."],
        ["The reason", "The first filter above that hides it. Another can hide it too."],
      ])}
      warnings={
        <>
          {rows.some((s) => s.width.trade === null) ? <BeforeFees /> : null}
          <span className="chip" title="Not ordered by cost, or by what a spread can make.">
            A to Z
          </span>
        </>
      }
    >
      <div className="pk-near-head is-debit" aria-hidden="true">
        <span>Name</span>
        <span>Spread, and why it is hidden</span>
        <span />
        <span>Costs</span>
      </div>
      <ul className="pk-near-list is-debit">
        {rows.map((s) => (
          <li key={rowId(s.row)}>
            <b>{s.row.symbol}</b>
            <span className="pk-spread">
              {strikes(s.row, s.width)}
              <small>{WHY[s.by](s)}</small>
            </span>
            <span className="pk-gap" aria-hidden="true">
              <i className="is-reach" style={{ width: x(costOf(s.width)) }} />
              {dollars === null ? null : <i className="is-rule" style={{ left: x(dollars) }} />}
              <i className="is-at" style={{ left: x(costOf(s.width)) }} />
            </span>
            <b>
              <Cash v={-costOf(s.width)} />
            </b>
          </li>
        ))}
      </ul>
      <Legend
        items={[
          ["pk-key is-shown", "what one spread costs"],
          ...(dollars === null ? [] : [["pk-key is-rule", `${amount(dollars)}, the most for one`] as [string, string]]),
        ]}
      />
      <div className="pk-buttons">
        <button type="button" className="btn" onClick={onAll}>
          {rows.length === 1 ? "Show it anyway" : `Show all ${fmtCount(rows.length)} anyway`}
        </button>
      </div>
    </Card>
  );
}

/* --- the names with no row --------------------------------------------------------------- */

const DROPPED: Record<string, string> = {
  "not tradable by the liquidity verdict": "Options trade too little",
  "no chain": "No options read that day",
  "no fresh setup entry": "No new setup",
  "no 30-45 or 28-63 day monthly": "No monthly in range",
  "no IV rank": "No IV rank",
  "IV rank 20 or over": "Options not cheap",
  "no long within the delta tolerance": "No strike near 45 delta",
  "no priced option out of the money": "No option with a price",
  "no short near 0.25 delta or over": "No strike to sell in range",
  "no width pays the reward floor": "No width can make its cost",
  "no width passes the leg bars": "No width trades enough",
  [HALF_DAY]: "Half day, no list built",
};

function NeverListed({ data, cls }: { data: DebitSpreadPayload; cls: string }) {
  const listed = new Set(data.rows.map((r) => r.symbol)).size;
  return (
    <Card
      title="Names that never made the list"
      collapseKey="debit-dropped"
      className={`ss-card pk-dropped ${cls}`}
      help={help("Names that never made the list", [
        ["The names", "Every stock and fund with weekly options and $100M a day in the shares."],
        ["The reasons", "A name is counted under the first test it did not pass. One with setups both ways can be counted for each."],
        ["Options not cheap", `The name’s IV rank is ${data.rule.ivRankMax ?? 20} or over.`],
      ])}
    >
      <Lead value={`${fmtCount(listed)} of ${fmtCount(data.names)}`} unit="names listed">
        every stock and fund with weekly options and $100M traded per day
      </Lead>
      <Drops dropped={data.dropped} words={DROPPED} />
      <div className="pf-mores pf-push">
        <GuideLink to="/help/screeners#the-income-lists" />
      </div>
    </Card>
  );
}

/* --- the tab ----------------------------------------------------------------------------- */

const QUESTION = "Which debit spreads fit?";

function Unread({ children }: { children: ReactNode }) {
  return (
    <Section concept="income" tag={null} question={QUESTION}>
      <Card title="What is left, and why" collapseKey="debit-funnel" className="lv-12 ss-card" help={FUNNEL_HELP}>
        {children}
      </Card>
    </Section>
  );
}

export function DebitSpreadTab() {
  const { params, set, clear } = useParamState();
  const { data, isLoading, isError } = useDebitSpreadList(params.get("day"));
  const [sort, setSort] = useSortChoice("debit-spreads", "symbol");
  const pick = params.get("pick");
  const jump = useTradeJump(pick);
  const sideParam = params.get("side");
  const side = sideParam === "put" ? "puts" : sideParam === "call" ? "calls" : "both";
  const sides = (
    <Pick
      label="side"
      options={SIDES}
      value={side}
      onPick={(s) => set({ side: s === "puts" ? "put" : s === "calls" ? "call" : null, pick: null, width: null, names: null })}
    />
  );
  const day = data?.day ?? null;
  if (data === undefined || day === null)
    return (
      <Layout>
        <div className="pk-controls">{sides}</div>
        <Unread>
          {data === undefined ? (
            isError ? (
              <Empty title="The list could not be read">The console asks again on its own.</Empty>
            ) : isLoading ? (
              <CardWait shape="table" rows={6} />
            ) : null
          ) : (
            <Empty title="No list built yet">
              The afternoon chains are read at 14:45 ET on a trading day (market_report.income) and the list is built from them at 15:10.
            </Empty>
          )}
        </Unread>
      </Layout>
    );

  const dollars = data.account?.dollars ?? null;
  const all = data.rows.filter((r) => side === "both" || r.spread === (side === "puts" ? "put" : "call"));
  const f: DebitFilters = {
    dollars,
    allSizes: params.get("size") === "all",
    allEarnings: params.get("earnings") === "all",
    hideLeveraged: params.get("leveraged") === "hide",
    q: (params.get("q") ?? "").trim().toUpperCase(),
  };
  const { shown, hidden } = applyFilters(all, f);
  const by = DEBIT_SORTS.find((s) => s.id === sort.id) ?? DEBIT_SORTS[0]!;
  const rows = sortRows(shown, by, false);
  const picked = rows.find((s) => rowId(s.row) === pick) ?? rows[0] ?? null;
  // A width belongs to the spread it was picked on, never to the row that takes its place once that one is hidden.
  const byHand =
    picked === null || rowId(picked.row) !== pick
      ? undefined
      : picked.row.widths.find((w) => String(w.short.strike) === params.get("width"));
  const count = (test: (s: Spread) => boolean) => shown.filter(test).length;
  const gone = (why: HiddenBy) => hidden.filter((s) => s.by === why).length;
  const flip = (key: string) => (on: boolean) => set(key, on ? null : "all");
  // Said to fit only when it was checked: an amount known, the cost within it with the fee counted, and no report
  // before expiry. A search or the fund switch hides spreads that fit, so the count is then only of those shown.
  const fits =
    dollars !== null &&
    f.q === "" &&
    !f.hideLeveraged &&
    shown.every((s) => s.sizing === "fits" && s.width.trade !== null && s.row.earnings !== "in-trade");
  const later = data.rows.every((r) => (r.window ?? "30-45") !== "30-45");
  const halfDay = (data.dropped[HALF_DAY] ?? 0) > 0;
  const costs = dollars === null ? "" : `Costs more than ${amount(dollars)}`;

  const reasons: Reason[] = [
    ...(dollars === null
      ? []
      : [
          {
            id: "cost",
            label: costs,
            why: `Even its narrowest spread that trades enough does, ${beforeFees(data.rows) ? "before fees" : "with its opening fee"}.`,
            hidden: gone("cost"),
            marked: count((s) => s.sizing === "too-big"),
            on: !f.allSizes,
            control: <Switch label={costs.toLowerCase()} on={!f.allSizes} onChange={flip("size")} />,
          },
        ]),
    {
      id: "earnings",
      label: "Earnings before expiry",
      why: "The company reports while the trade is open. A name with no date posted stays, marked.",
      hidden: gone("earnings"),
      marked: count((s) => s.row.earnings === "in-trade"),
      on: !f.allEarnings,
      control: <Switch label="earnings before expiry" on={!f.allEarnings} onChange={flip("earnings")} />,
    },
    {
      id: "leveraged",
      label: "Leveraged funds",
      why: "Funds that reset daily: leveraged, inverse and volatility.",
      hidden: gone("leveraged"),
      marked: count((s) => s.row.leveraged !== null),
      on: f.hideLeveraged,
      control: <Switch label="leveraged funds" on={f.hideLeveraged} onChange={(on) => set("leveraged", on ? "hide" : null)} />,
    },
    ...(f.q === ""
      ? []
      : [
          {
            id: "search",
            label: `Not matching “${f.q}”`,
            why: "The name search above.",
            hidden: gone("search"),
            marked: 0,
            on: true,
            control: (
              <button type="button" className="pf-more" onClick={() => clear(["q"])}>
                Clear
              </button>
            ),
          },
        ]),
  ];
  // A name search that finds only hidden spreads names those, never the ones it does not match.
  const near = f.q === "" ? hidden : hidden.filter((s) => s.row.symbol.includes(f.q));
  const kind = side === "both" ? "" : side === "puts" ? "put " : "call ";
  const noneListed = halfDay
    ? { title: "No list on a half day", words: "The market closed early, and half days are not traded." }
    : side === "both" || data.rows.length === 0
      ? { title: "No spread on this day’s list", words: "The card beside this one says why each name has no row." }
      : {
          title: `No ${kind}spread on this day’s list`,
          words: "Every spread that day pointed the other way.",
        };

  return (
    <Layout>
      <div className="pk-controls">
        {sides}
        <DayStep days={stepDays(data)} day={day} onDay={(d) => set({ day: d, width: null })} />
        <FindName value={params.get("q") ?? ""} onChange={(v) => set("q", v === "" ? null : v)} />
        <span className="pk-ends">
          <select className="pk-sort" aria-label="order" value={by.id} onChange={(e) => setSort({ id: e.target.value, reversed: false })}>
            {DEBIT_SORTS.map((s) => (
              <option key={s.id} value={s.id}>
                {s.label}
              </option>
            ))}
          </select>
        </span>
      </div>
      {!data.built ? (
        <Unread>
          <Empty title="No debit-spread list for this day">
            It was built before the list existed, or without the history store the setups are read from.
          </Empty>
        </Unread>
      ) : (
        <>
          <Section concept="income" tag={null} question={QUESTION}>
            <Card
              title="What is left, and why"
              collapseKey="debit-funnel"
              className="lv-12 ss-card"
              help={FUNNEL_HELP}
              warnings={
                <>
                  {data.refresh?.shown ? null : <AccountChip account={data.account} />}
                  <PricedChips
                    data={data}
                    later="What fits your account is checked then. Until then each name shows its narrowest spread."
                  />
                </>
              }
            >
              <FunnelBody
                shown={shown.length}
                total={all.length}
                noun="Spreads"
                reasons={reasons}
                lead={
                  <Lead value={`${fmtCount(shown.length)} of ${fmtCount(all.length)}`} unit={fits ? "spreads fit" : "spreads shown"}>
                    {fits
                      ? shown.length === 0
                        ? `the account spends ${amount(dollars)} at most on one`
                        : `each costs ${amount(dollars)} or less, and that is all it can lose`
                      : all.length === 0
                        ? "nothing was listed"
                        : shown.length === 0
                          ? "the filters beside this hide every one"
                          : data.refresh?.shown
                            ? accountLater(data.refresh)
                            : "one contract each"}
                  </Lead>
                }
              >
                {shown.length === 0 && data.lastFit !== null ? (
                  <div className="pk-buttons">
                    <button
                      type="button"
                      className="btn"
                      onClick={() =>
                        set({
                          day: data.lastFit,
                          side: null,
                          size: null,
                          earnings: null,
                          leveraged: null,
                          q: null,
                          pick: null,
                          width: null,
                        })
                      }
                    >
                      Go to {dayLabel(data.lastFit)},{" "}
                      {day === data.days[0] ? "the last day one fit" : "the last day before this that one fit"}
                    </button>
                  </div>
                ) : null}
              </FunnelBody>
            </Card>
          </Section>
          <Section
            concept="income"
            tag={null}
            question={
              picked !== null ? "Which one, and what could it do?" : near.length > 0 ? "What was hidden, and why?" : "Why is there none?"
            }
          >
            {picked !== null ? (
              <>
                <Spreads
                  rows={rows}
                  picked={picked}
                  dollars={dollars}
                  sorted={by.label}
                  fits={fits}
                  later={later}
                  refreshed={data.refresh?.shown === true}
                  onPick={(id) => {
                    jump();
                    set({ pick: id, width: null });
                  }}
                />
                <DebitTrade
                  key={rowId(picked.row)}
                  r={picked.row}
                  w={byHand ?? picked.width}
                  rule={{ width: picked.width, fits: picked.sizing === "fits" && picked.row.earnings !== "in-trade" }}
                  day={day}
                  dollars={dollars}
                  account={data.planAccount}
                  rankMax={data.rule.ivRankMax}
                  onWidth={(w) => set({ pick: rowId(picked.row), width: w === picked.width ? null : String(w.short.strike) })}
                />
              </>
            ) : near.length > 0 ? (
              <Hidden
                hidden={near}
                dollars={dollars}
                onAll={() => set({ size: "all", earnings: "all", leveraged: null, pick: null, width: null })}
              />
            ) : (
              <Card title="Debit spreads" collapseKey="debit-names" className="ss-card lv-6">
                {all.length === 0 ? (
                  <Empty title={noneListed.title}>{noneListed.words}</Empty>
                ) : (
                  <Empty title={`No ${kind}spread on “${f.q}”`}>No {kind}spread on this day’s list matches the search.</Empty>
                )}
              </Card>
            )}
            <NeverListed data={data} cls={picked === null ? "lv-6" : ""} />
          </Section>
        </>
      )}
    </Layout>
  );
}

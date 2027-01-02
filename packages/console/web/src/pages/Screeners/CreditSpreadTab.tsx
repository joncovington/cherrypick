import type { ReactNode } from "react";
import type { CreditSpreadPayload } from "@console/shared";
import { CardHelpButton, HelpSection, HelpWarn, type CardHelpContent } from "../../components/CardHelp";
import { sortRows, useSortChoice } from "../../components/FilterSort";
import { Card } from "../../components/DataTable";
import { CardWait } from "../../components/CardWait";
import { GuideLink } from "../../components/GuideLink";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { useCreditSpreadList } from "../../lib/api";
import { fmtCount, fmtGrouped, plural } from "../../lib/format";
import { getPref, usePrefsVersion, writePref } from "../../lib/prefs";
import { at12, help, shortDay } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Pick } from "../Meic/SummarySlide";
import { CreditTrade, setupWords, sharePct, spreadName, strikes } from "./CreditTrade";
import {
  DayStep,
  Drops,
  Empty,
  FindName,
  FunnelBody,
  Layout,
  PricedChip,
  RefreshChip,
  stepDays,
  Switch,
  useTradeJump,
  type Reason,
} from "./IncomeParts";
import { FAIR_TITLE } from "./OwnListTab";
import { useParamState } from "./ScreenerParts";
import {
  CREDIT_SORTS,
  DEFAULT_SELECTION,
  LOSS_STEPS,
  applyFilters,
  creditOf,
  lossLimit,
  lossOf,
  rowId,
  rowsFor,
  widthsOf,
  type CreditSpreadFilters,
  type Setup,
} from "./creditRows";

/**
 * Our own credit-spread list: the chart setups' fresh entries as spreads on the 30-45 day monthly, from
 * `packages/technicals` `income-lists` (`creditspreads.py`). A long setup is a put spread, its short mirror
 * a call spread. Every figure is the builder's; this filters and places them, and ranks nothing -- rows are
 * by name.
 *
 * NO TESTED EDGE: item 17 found no setup, side, short or width that passed after costs, so the amber chip
 * stays while the tab shows. The rule menu reads the rows by the credit-share rule or by one of the study's
 * least-bad mean-reversion put cells (`rowsFor`).
 *
 * Three cards, as on puts & calls: what each filter hides, with its switch beside the count; the setups left
 * beside the one picked (`?pick=`, `?width=`); and why the rest of the names have no row. The loss limit
 * is the reader's own, remembered; the list's is where it starts.
 */

const LIMIT_PREF = "maxLoss.credit-spreads";
const SIDES = ["both", "puts", "calls"] as const;
const money = (v: number) => `$${Math.round(v).toLocaleString("en-US")}`;
const band = (share: [number, number]) => `${Math.round(share[0] * 100)}–${Math.round(share[1] * 100)}%`;

/** The tab's header beside its title: the ?, and the standing word that nothing here has an edge. */
export function CreditHead() {
  const { params } = useParamState();
  const { data } = useCreditSpreadList(params.get("day"));
  return (
    <>
      <span className="pf-plain">
        <CardHelpButton cardTitle="credit spreads" help={creditHelp(data)} />
      </span>
      <div className="mf-controls ly-head">
        <WarnChip label="no tested edge" title="No tested edge">
          <p>We tested every setup, side, short strike and width on past prices, and none made money after costs.</p>
          <p>Use the list to price a trade you already want. It is in name order on purpose: a bigger credit means more risk.</p>
        </WarnChip>
      </div>
    </>
  );
}

export function creditHelp(data: CreditSpreadPayload | undefined): CardHelpContent {
  const rule = data?.rule;
  const share = band(rule?.creditShare ?? [0.3, 0.4]);
  return {
    title: "Where these come from",
    body: (
      <>
        <HelpWarn title="No tested edge">
          <p>
            Item 17 of the edge-hypotheses plan tested every setup, side, short and width on 2020–2025 and none passed after costs. The
            rules in the menu are ways to read the list, not recommendations: the {share} credit rule, and the two mean-reversion put cells
            the study found least bad.
          </p>
        </HelpWarn>
        <HelpSection title="The setups">
          <p>
            A setup is a chart pattern that started on one of the last {rule?.recentSessions ?? 5} closes and is still open: trend,
            pullback, mean reversion or breakout. One that points up is a put spread; one that points down is a call spread. A name can have
            both.
          </p>
        </HelpSection>
        <HelpSection title="The spread">
          <p>
            On the monthly 30–45 days out, else 28–63. The sold strike is the one nearest {rule?.shortDelta ?? 0.4} delta. The bought one is
            the widest whose credit is {share} of the width, before fees. Prices are the afternoon reading’s, a little under the middle of
            the quote: get a new one before sending.
          </p>
        </HelpSection>
        <HelpSection title="The loss limit">
          <p>
            The most one contract may lose at expiry, after its opening fee. It starts at the list’s own figure and remembers where you
            leave it. It filters this page only.
          </p>
        </HelpSection>
        <HelpSection title="Fair value">
          <p>{FAIR_TITLE} A dagger marks a flag from the builder.</p>
        </HelpSection>
        <GuideLink to="/help/screeners#the-income-lists" />
      </>
    ),
  };
}

/* --- what is left, and why --------------------------------------------------------------- */

const FUNNEL_HELP = help("What is left, and why", [
  ["The bar", "Every setup on the day’s list: the ones shown, then the ones each reason hides."],
  ["The switches", "Turn one off to bring those setups back. They return marked with the reason."],
  ["Counted once", "A setup that fails for two reasons is counted under the first one, from the top."],
  ["Loss limit", "The most one contract may lose at expiry, after its opening fee. Remembered for next time."],
  [
    "A narrower width",
    "The widest one under your limit that still pays the rule’s smallest share. It can pay more than the rule’s largest.",
  ],
]);

/** What the reader must know about the day's prices, for either list of spreads on the setups. */
export function PricedChips({
  data,
  later,
}: {
  data: Pick<CreditSpreadPayload, "day" | "days" | "chainTakenAt" | "chainComplete" | "chainProblem" | "refresh"> & {
    rows: Array<{ window: string | null }>;
  };
  /** What the recorded list adds to this tab, said on a refreshed one. */
  later: string;
}) {
  const window = data.rows[0]?.window ?? "30-45";
  const late = data.rows.length > 0 && data.rows.every((r) => (r.window ?? "30-45") !== "30-45");
  return (
    <>
      {data.chainComplete === false ? (
        <WarnChip label="reading cut short" title="Some names are missing">
          <p>The afternoon reading did not finish{data.chainProblem ? ` (${data.chainProblem})` : ""}.</p>
        </WarnChip>
      ) : null}
      {late ? (
        <WarnChip label="later monthly" title="Outside the days the study tested">
          <p>No monthly fell 30–45 days out, so these are on the one {window.replace("-", "–")} days out. The study did not test it.</p>
        </WarnChip>
      ) : null}
      <RefreshChip data={data} later={later} />
      <PricedChip data={data} />
    </>
  );
}

/* --- the setups -------------------------------------------------------------------------- */

/** Rows drawn before the rest are asked for. */
const ROWS = 12;

function RowChips({ s, limit, mixed }: { s: Setup; limit: number | null; mixed: boolean }) {
  const { row: r, price: p } = s;
  const chip = (cls: string, words: string, title: string) => (
    <span key={words} className={`chip ${cls}`} title={title}>
      {words}
    </span>
  );
  const chips = [
    s.source === "narrower"
      ? chip("", "narrower width", "The rule’s own width can lose more than your limit; this narrower one does not.")
      : null,
    s.source === "nearest" && p !== null
      ? chip("chip-warn", `pays ${sharePct(p) ?? "n/r"}`, "No width pays the rule’s share. This is the closest one, not a pick.")
      : null,
    p === null ? chip("chip-warn", "no spread priced", "The reading had no strike to buy against the one sold.") : null,
    p !== null && limit !== null && lossOf(p) > limit
      ? chip("chip-warn", "over limit", `One contract can lose more than your ${money(limit)} limit.`)
      : null,
    p?.passes === false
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
    r.conflict ? chip("", "both sides", "This name has a setup pointing up and one pointing down.") : null,
    r.leveraged ? chip("chip-warn", `${r.leveraged} fund`, "Resets daily: it can move in ways its delta does not price.") : null,
    mixed && r.window !== "30-45" ? chip("", "later monthly", "No monthly was listed 30 to 45 days out.") : null,
  ].filter((c) => c !== null);
  return chips.length === 0 ? null : <div className="pk-chips">{chips}</div>;
}

function Setups({
  rows,
  picked,
  limit,
  sorted,
  fits,
  later,
  onPick,
}: {
  rows: Setup[];
  picked: Setup;
  limit: number | null;
  sorted: string;
  fits: boolean;
  /** Every setup on the day's list is on a later monthly, said once at the top. */
  later: boolean;
  onPick: (id: string) => void;
}) {
  const { params, set } = useParamState();
  // The picked setup is always in view: a link to one past the fold opens the whole list.
  const all = params.get("names") === "all" || rows.indexOf(picked) >= ROWS;
  const most = limit ?? Math.max(1, ...rows.map((s) => (s.price === null ? 0 : lossOf(s.price))));
  const expiries = [...new Set(rows.map((s) => s.row.expiry))];
  const gross = rows.some((s) => s.price !== null && s.price.trade === null);
  return (
    <Card
      title={`Spreads that ${fits ? "fit" : "are left"}`}
      collapseKey="credit-names"
      className="ss-card pk-names"
      help={help("Credit spreads", [
        ["Each row", "One contract. The first strike is sold, the second bought. Pick a row to see what it could make or lose."],
        ["P and C", "P is a put spread, for a setup that points up. C is a call spread, for one that points down."],
        ["Most it can lose", limit === null ? "The bar is measured against the largest here." : "The bar is measured against your limit."],
        ["Credit", "For the whole contract, after the opening fee. A day built before fees were counted says so."],
      ])}
      warnings={
        <>
          {gross ? (
            <WarnChip label="before fees" title="An older list">
              <p>This day’s list was built before the opening fee was counted, so its credits and losses are before fees.</p>
            </WarnChip>
          ) : null}
          <span className="chip" title="Never ordered by credit or return: no test found that the bigger ones pay.">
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
      <div className="pk-list is-spread">
        <div className="pk-row pk-row-head" aria-hidden="true">
          <span>Name</span>
          <span>
            Spread<i> and setup</i>
          </span>
          <span>
            <i>Most it can lose{limit === null ? "" : `, of ${money(limit)}`}</i>
            <em>Can lose</em>
          </span>
          <span>Credit</span>
        </div>
        <ul>
          {(all ? rows : rows.slice(0, ROWS)).map((s) => {
            const { row: r, price: p } = s;
            const id = rowId(r);
            const on = s === picked;
            const why = setupWords(r);
            return (
              <li key={id} className={on ? "is-on" : undefined}>
                <button
                  type="button"
                  className="pk-row"
                  aria-pressed={on}
                  aria-label={`${r.symbol}: ${p === null ? strikes(r, null) : spreadName(r, p)}`}
                  onClick={() => onPick(id)}
                >
                  <span>
                    <b>{r.symbol}</b>
                    <small>{fmtGrouped(r.spot)}</small>
                  </span>
                  <span className="pk-spread">
                    {strikes(r, p)}
                    <small title={why.join("; ") || undefined}>
                      {why[0] ?? "setup not recorded"}
                      {why.length > 1 ? `, +${why.length - 1}` : ""}
                      {expiries.length > 1 ? ` · ${shortDay(r.expiry)}` : ""}
                    </small>
                  </span>
                  <span className="pk-far">
                    <i>
                      <i style={{ width: `${p === null ? 0 : Math.min(100, (lossOf(p) / most) * 100)}%` }} />
                    </i>
                    {p === null ? <span className="muted">none</span> : <Cash v={-lossOf(p)} />}
                  </span>
                  <b>{p === null ? <span className="muted">none</span> : <Cash v={creditOf(p)} />}</b>
                </button>
                <RowChips s={s} limit={limit} mixed={!later} />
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

/* --- the names with no row --------------------------------------------------------------- */

const DROPPED: Record<string, string> = {
  "not tradable by the liquidity verdict": "Options trade too little",
  "no chain": "No options read that day",
  "no fresh setup entry": "No new setup",
  "no 30-45 or 28-63 day monthly": "No monthly in range",
  "no 30-45 or 45-60 day monthly": "No monthly in range",
  "no short within the delta tolerance": "No strike near 40 delta",
  "no priced option out of the money": "No option with a price",
  "no width passes the leg bars": "No width trades enough",
};

function NeverListed({ data, wide }: { data: CreditSpreadPayload; wide: boolean }) {
  const listed = new Set(data.rows.map((r) => r.symbol)).size;
  return (
    <Card
      title="Names that never made the list"
      collapseKey="credit-dropped"
      className={`ss-card pk-dropped ${wide ? "lv-12" : ""}`}
      help={help("Names that never made the list", [
        ["The names", "Every stock and fund with weekly options and $100M a day in the shares."],
        ["The reasons", "A name is counted under the first test it did not pass. One with setups on both sides can be counted for each."],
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

function Unread({ children }: { children: ReactNode }) {
  return (
    <Section concept="income" tag={null} question="Which credit spreads fit?">
      <Card title="What is left, and why" collapseKey="credit-funnel" className="lv-12 ss-card" help={FUNNEL_HELP}>
        {children}
      </Card>
    </Section>
  );
}

export function CreditSpreadTab() {
  const { params, set, clear } = useParamState();
  const { data, isLoading, isError } = useCreditSpreadList(params.get("day"));
  const [sort, setSort] = useSortChoice("credit-spreads", "symbol");
  usePrefsVersion();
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

  const selections = data.rule.selections;
  const selection = selections.some((s) => s.id === params.get("selection")) ? params.get("selection")! : DEFAULT_SELECTION;
  const byShare = selection === DEFAULT_SELECTION;
  const share = data.rule.creditShare ?? ([0.3, 0.4] as [number, number]);
  const limit = lossLimit(params.get("loss"), getPref(LIMIT_PREF), data.rule.maxLoss);
  const all = rowsFor(data.rows, selection).filter((r) => side === "both" || r.spread === (side === "puts" ? "put" : "call"));
  const f: CreditSpreadFilters = {
    allTrades: params.get("trade") === "all",
    allEarnings: params.get("earnings") === "all",
    allWidths: params.get("widths") === "all",
    allRisk: params.get("risk") === "all",
    limit,
    narrow: byShare && params.get("narrow") === "show",
    hideLeveraged: params.get("leveraged") === "hide",
    q: (params.get("q") ?? "").trim().toUpperCase(),
  };
  const { shown, hidden, over } = applyFilters(all, f, share);
  const by = CREDIT_SORTS.find((s) => s.id === sort.id) ?? CREDIT_SORTS[0]!;
  const rows = sortRows(shown, by, false);
  const picked = rows.find((s) => rowId(s.row) === pick) ?? rows[0] ?? null;
  // A width belongs to the setup it was picked on, never to the row that takes its place once that one is hidden.
  const byHand =
    picked === null || rowId(picked.row) !== pick ? undefined : widthsOf(picked.row).find((p) => String(p.long) === params.get("width"));
  const count = (test: (s: Setup) => boolean) => shown.filter(test).length;
  const flip = (key: string) => (on: boolean) => set(key, on ? null : "all");
  // Setups the button would bring back by a narrower width, past every other switch.
  const narrower = byShare && !f.narrow && !f.allRisk ? applyFilters(all, { ...f, narrow: true }, share).shown.length - shown.length : 0;
  const narrowed = count((s) => s.source === "narrower");
  // Said to fit only while the limit and the rule both hold for everything shown.
  const fits = limit !== null && !f.allRisk && shown.every((s) => s.source !== "nearest");
  const later = data.rows.every((r) => r.window !== "30-45");

  const reasons: Reason[] = [
    {
      id: "thin",
      label: "Too thin to trade",
      why: "The rule’s spread as one order: a leg has too little open interest, or it costs too much to trade.",
      hidden: hidden.thin,
      marked: count((s) => s.row.pick?.passes === false),
      on: !f.allTrades,
      control: <Switch label="too thin to trade" on={!f.allTrades} onChange={flip("trade")} />,
    },
    {
      id: "earnings",
      label: "Earnings before expiry",
      why: "The company reports while the trade is open. A name with no date posted stays, marked.",
      hidden: hidden.inTrade,
      marked: count((s) => s.row.earnings === "in-trade"),
      on: !f.allEarnings,
      control: <Switch label="earnings before expiry" on={!f.allEarnings} onChange={flip("earnings")} />,
    },
    ...(byShare
      ? [
          {
            id: "widths",
            label: `No width pays ${band(share)}`,
            why: "No strike to buy gives a credit inside that share of the width. Turned off, each shows the width that comes closest.",
            hidden: hidden.unpicked,
            marked: count((s) => s.source === "nearest"),
            on: !f.allWidths,
            control: <Switch label={`no width pays ${band(share)}`} on={!f.allWidths} onChange={flip("widths")} />,
          },
        ]
      : []),
    ...(limit === null
      ? []
      : [
          {
            id: "risk",
            label: `Can lose more than ${money(limit)}`,
            why: "The rule’s spread, one contract at expiry after its opening fee.",
            hidden: hidden.over,
            marked: count((s) => s.source === "rule" && lossOf(s.price!) > limit),
            on: !f.allRisk,
            control: <Switch label={`can lose more than ${money(limit)}`} on={!f.allRisk} onChange={flip("risk")} />,
          },
        ]),
    {
      id: "leveraged",
      label: "Leveraged funds",
      why: "Funds that reset daily: leveraged, inverse and volatility.",
      hidden: hidden.leveraged,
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
            hidden: hidden.unmatched,
            marked: 0,
            on: true,
            control: (
              <button type="button" className="pf-more" onClick={() => clear(["q"])}>
                Clear
              </button>
            ),
          },
        ]),
    {
      id: "limit",
      label: "Loss limit",
      off: limit === null ? "none" : money(limit),
      why: "The most one contract may lose at expiry, after its opening fee. Remembered for next time.",
      hidden: 0,
      marked: 0,
      on: false,
      control: (
        <input
          type="range"
          className="pk-slide"
          aria-label="Loss limit per contract"
          aria-valuetext={limit === null ? "no limit" : money(limit)}
          min={0}
          max={LOSS_STEPS.length - 1}
          step={1}
          value={LOSS_STEPS.indexOf(limit ?? 0)}
          onChange={(e) => {
            const v = LOSS_STEPS[Number(e.target.value)] ?? 0;
            void writePref(LIMIT_PREF, v);
            set("loss", null);
          }}
        />
      ),
    },
  ];

  const nearest = [...over].sort((a, b) => lossOf(a.price!) - lossOf(b.price!))[0] ?? null;
  const showAll = () => {
    set({ trade: "all", earnings: "all", widths: "all", risk: "all", narrow: null, leveraged: null, q: null });
  };
  return (
    <Layout>
      <div className="pk-controls">
        {sides}
        <DayStep days={stepDays(data)} day={day} onDay={(d) => set({ day: d, width: null })} />
        <FindName value={params.get("q") ?? ""} onChange={(v) => set("q", v === "" ? null : v)} />
        <span className="pk-ends">
          {selections.length > 1 ? (
            <select
              className="pk-sort"
              aria-label="rule"
              value={selection}
              onChange={(e) => set({ selection: e.target.value === DEFAULT_SELECTION ? null : e.target.value, pick: null, width: null })}
            >
              {selections.map((s) => (
                <option key={s.id} value={s.id} title={s.rule}>
                  {s.label}
                </option>
              ))}
            </select>
          ) : null}
          <select className="pk-sort" aria-label="order" value={by.id} onChange={(e) => setSort({ id: e.target.value, reversed: false })}>
            {CREDIT_SORTS.map((s) => (
              <option key={s.id} value={s.id}>
                {s.label}
              </option>
            ))}
          </select>
        </span>
      </div>
      {!data.built ? (
        <Unread>
          <Empty title="No credit-spread list for this day">
            It was built before the list existed, or without the history store the setups are read from.
          </Empty>
        </Unread>
      ) : (
        <>
          <Section concept="income" tag={null} question="Which credit spreads fit?">
            <Card
              title="What is left, and why"
              collapseKey="credit-funnel"
              className="lv-12 ss-card"
              help={FUNNEL_HELP}
              warnings={<PricedChips data={data} later="Exit plans come with it." />}
            >
              <FunnelBody
                shown={shown.length}
                total={all.length}
                noun="Setups"
                reasons={reasons}
                lead={
                  <Lead value={`${fmtCount(shown.length)} of ${fmtCount(all.length)}`} unit={fits ? "setups fit" : "setups shown"}>
                    {fits ? `one contract each, losing ${money(limit)} at most` : "one contract each"}
                  </Lead>
                }
              >
                {narrower > 0 || (f.narrow && narrowed > 0) ? (
                  <div className="pk-buttons">
                    <button type="button" className="btn" onClick={() => set({ narrow: f.narrow ? null : "show", width: null })}>
                      {f.narrow
                        ? `Hide the ${fmtCount(narrowed)} on a narrower width`
                        : `Show ${fmtCount(narrower)} that ${narrower === 1 ? "fits" : "fit"} with a narrower width`}
                    </button>
                  </div>
                ) : null}
              </FunnelBody>
            </Card>
          </Section>
          <Section concept="income" tag={null} question="Which one, and what could it do?">
            {picked === null ? (
              <Card title="Spreads that fit" collapseKey="credit-names" className="lv-12 ss-card">
                {all.length === 0 ? (
                  <Empty
                    title={
                      side === "both" ? "No setup on this day’s list" : `No ${side === "puts" ? "put" : "call"} spread on this day’s list`
                    }
                  >
                    {data.rows.length === 0
                      ? "The card below says why each name has no row."
                      : byShare
                        ? "Every setup that day pointed the other way."
                        : "This rule reads only mean-reversion setups that point up."}
                  </Empty>
                ) : (
                  <>
                    <Empty title="No setup fits">
                      {nearest !== null && limit !== null
                        ? `${nearest.row.symbol} comes closest to your limit: its spread can lose ${money(lossOf(nearest.price!))}, over ${money(limit)}.`
                        : "The switches above say why each one is hidden."}
                    </Empty>
                    <div className="pk-buttons">
                      {over.length > 0 && over.length < all.length ? (
                        <button type="button" className="btn" onClick={() => set("risk", "all")}>
                          Show the {fmtCount(over.length)} over your limit
                        </button>
                      ) : null}
                      <button type="button" className="btn" onClick={showAll}>
                        {all.length === 1 ? "Show it anyway" : `Show all ${fmtCount(all.length)}`}
                      </button>
                    </div>
                  </>
                )}
              </Card>
            ) : (
              <>
                <Setups
                  rows={rows}
                  picked={picked}
                  limit={limit}
                  sorted={by.label}
                  fits={fits}
                  later={later}
                  onPick={(id) => {
                    jump();
                    set({ pick: id, width: null });
                  }}
                />
                <CreditTrade
                  key={rowId(picked.row)}
                  r={picked.row}
                  p={byHand ?? picked.price}
                  source={byHand === undefined || byHand.long === picked.price?.long ? picked.source : null}
                  day={day}
                  limit={limit}
                  account={data.planAccount}
                  share={band(share)}
                  onWidth={(p) => set({ pick: rowId(picked.row), width: p.long === picked.price?.long ? null : String(p.long) })}
                />
              </>
            )}
            <NeverListed data={data} wide={picked === null} />
          </Section>
        </>
      )}
    </Layout>
  );
}

import type { ReactNode } from "react";
import type { JadeLizardPayload } from "@console/shared";
import { CardHelpButton, HelpSection, HelpWarn, type CardHelpContent } from "../../components/CardHelp";
import { CardWait } from "../../components/CardWait";
import { Card } from "../../components/DataTable";
import { sortRows, useSortChoice } from "../../components/FilterSort";
import { GuideLink } from "../../components/GuideLink";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { useJadeLizardList } from "../../lib/api";
import { fmtCount, fmtGrouped, plural } from "../../lib/format";
import { at12, help, shortDay } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Pick } from "../Meic/SummarySlide";
import {
  accountLater,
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
import { FORM, JadeTrade, THIN_ABOVE, cents, dollars, lizardStrikes } from "./JadeTrade";
import { FAIR_TITLE } from "./OwnListTab";
import { useParamState } from "./ScreenerParts";
import {
  LEAST_STEPS,
  LIZARD_SORTS,
  aboveOf,
  applyFilters,
  closest,
  creditOf,
  fitsAll,
  holdOf,
  leastKept,
  losesAbove,
  lossOf,
  nameOf,
  noFormFits,
  opens,
  readAs,
  type FormFilter,
  type Lizard,
  type LizardFilters,
  type Miss,
} from "./jadeRows";

/**
 * Our own jade lizard list (`packages/technicals` `income-lists`, `jadelizards.py`): a short put near 0.25 delta
 * and a one-strike call spread whose credit covers the call width. One row a name, in the form manage says the
 * account takes. Every figure is the builder's; this filters and places them, and ranks nothing -- rows are by
 * name.
 *
 * NO TESTED EDGE: item 140 (an SLV jade lizard) failed, so the amber chip stays while the tab shows. The builder's
 * gate reads the credit before fees, so one that only just covers its calls loses the fee above them: hidden here,
 * and counted.
 */

const FORMS = ["all", "put spread", "cash-secured"] as const;
const HALF_DAY = "half-day session";

/** The tab's header beside its title: the ?, and the standing word that nothing here has an edge. */
export function JadeHead() {
  const { params } = useParamState();
  const { data } = useJadeLizardList(params.get("day"));
  return (
    <>
      <span className="pf-plain">
        <CardHelpButton cardTitle="jade lizards" help={lizardHelp(data)} />
      </span>
      <div className="mf-controls ly-head">
        <WarnChip label="no tested edge" title="No tested edge">
          <p>We tested a weekly jade lizard on one fund’s past prices, and it did not make money after costs.</p>
          <p>Use the list to price a trade you already want. It is in name order on purpose: a bigger credit means more risk.</p>
        </WarnChip>
      </div>
    </>
  );
}

export function lizardHelp(data: JadeLizardPayload | undefined): CardHelpContent {
  const cap = data?.rule.maxLoss ?? 350;
  return {
    title: "Where these come from",
    body: (
      <>
        <HelpWarn title="No tested edge">
          <p>
            Item 140 of the edge-hypotheses plan tested a jade lizard on SLV and it failed. These are trades the rule finds, not
            recommendations.
          </p>
        </HelpWarn>
        <HelpSection title="The trade">
          <p>
            Sell the put nearest {data?.rule.putDelta ?? 0.25} delta, and a call spread one strike wide: the farthest one whose total
            credit, before fees, still covers its width. On the monthly 30–45 days out, else 28–63. Prices are that day’s reading’s, a
            little under the middle of the quotes: get new ones before sending.
          </p>
        </HelpSection>
        <HelpSection title="The two forms">
          <p>
            Cash-secured holds the cash to buy the shares. The put spread also buys a lower put, the farthest that keeps the loss within{" "}
            {dollars(cap)} before fees. A margin account takes the put spread. A cash account or IRA takes the cash-secured one when it has
            the buying power, else the put spread.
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
  ["The bar", "Every name on the day’s list: the ones shown, then the ones each reason hides."],
  ["The switches", "Turn one off to bring those names back. They return marked with the reason."],
  ["Counted once", "A name that fails for two reasons is counted under the first one, from the top."],
  ["Above the calls", "The credit has to cover the call spread and the opening fee, or a jump in the share loses money."],
  ["Least kept above", "What one contract must still keep after fees if the share jumps. More leaves room for a worse fill."],
]);

function PricedChips({ data, later }: { data: JadeLizardPayload; later: boolean }) {
  return (
    <>
      {data.chainComplete === false ? (
        <WarnChip label="reading cut short" title="Some names are missing">
          <p>The afternoon reading did not finish{data.chainProblem ? ` (${data.chainProblem})` : ""}.</p>
        </WarnChip>
      ) : null}
      {later ? (
        <WarnChip label="later monthly" title="Outside the usual days">
          <p>No monthly fell 30–45 days out, so these are on the one {data.rows[0]!.window!.replace("-", "–")} days out.</p>
        </WarnChip>
      ) : null}
      {data.refresh?.shown ? null : data.account === null ? (
        <WarnChip label="not sized" title="No account to size to">
          <p>That day’s reading of the account is missing, so nothing here says which form it takes. Names show cash-secured.</p>
        </WarnChip>
      ) : (
        <span className="chip" title="The account the forms are chosen for.">
          account {data.account.name ?? "not named"}
        </span>
      )}
      <RefreshChip data={data} later="What fits your account is checked then. Until then names show cash-secured." />
      <PricedChip data={data} />
    </>
  );
}

/* --- the names --------------------------------------------------------------------------- */

/** Rows drawn before the rest are asked for. */
const ROWS = 12;

function RowChips({ l, available, sized, mixed }: { l: Lizard; available: number | null; sized: boolean; mixed: boolean }) {
  const { row: r, form: f } = l;
  const above = aboveOf(f);
  const chip = (cls: string, words: string, title: string) => (
    <span key={words} className={`chip ${cls}`} title={title}>
      {words}
    </span>
  );
  const chips = [
    noFormFits(l, available)
      ? chip(
          "chip-warn",
          `needs ${dollars(holdOf(r, f))}`,
          nameOf(f) === r.accountForm
            ? "More buying power than the account has free."
            : "The account takes the put spread, and the list has none.",
        )
      : null,
    sized && r.accountForm === null ? chip("", "not sized", "The account was never read against this name.") : null,
    r.earnings === "in-trade"
      ? chip(
          "chip-warn",
          `earnings ${r.earningsDate ? shortDay(r.earningsDate) : "inside"}`,
          "The company reports while the trade is open.",
        )
      : null,
    r.earnings === "unknown" ? chip("chip-warn", "earnings date?", "The next date is not posted, so it may fall inside the trade.") : null,
    f.passes === false
      ? chip("chip-warn", "thin", "As one order, it costs too much to trade or a leg has too little open interest.")
      : null,
    losesAbove(f)
      ? chip("chip-warn", `loses ${cents(above)} above`, "If the share ends over both calls, the credit does not cover the opening fee.")
      : f.trade !== null && above < THIN_ABOVE
        ? chip("chip-warn", `keeps only ${cents(above)} above`, "A slightly worse fill would lose money if the share ends over both calls.")
        : null,
    r.leveraged ? chip("chip-warn", `${r.leveraged} fund`, "Resets daily: it can move in ways its delta does not price.") : null,
    mixed && r.window !== null && r.window !== "30-45" ? chip("", "later monthly", "No monthly was listed 30 to 45 days out.") : null,
  ].filter((c) => c !== null);
  return chips.length === 0 ? null : <div className="pk-chips">{chips}</div>;
}

function Names({
  rows,
  picked,
  sorted,
  fits,
  available,
  sized,
  later,
  onPick,
}: {
  rows: Lizard[];
  picked: Lizard;
  sorted: string;
  fits: boolean;
  available: number | null;
  /** The day's list was read against an account. */
  sized: boolean;
  /** Every name on the day's list is on a later monthly, said once at the top. */
  later: boolean;
  onPick: (symbol: string) => void;
}) {
  const { params, set } = useParamState();
  // The picked name is always in view: a link to one past the fold opens the whole list.
  const far = rows.indexOf(picked) >= ROWS;
  const all = params.get("names") === "all" || far;
  const expiries = [...new Set(rows.map((l) => l.row.expiry))];
  return (
    <Card
      title={`Jade lizards that ${fits ? "fit" : "are left"}`}
      collapseKey="jade-names"
      className="ss-card pk-names"
      help={help("Jade lizards", [
        [
          "Each row",
          "One contract, in the form your account takes, or cash-secured where that was not checked. Pick a row to see what it could make or lose.",
        ],
        ["The strikes", "P is the put side, C the call side. Of two strikes, the first is sold and the second bought."],
        ["Kept above", "What is left of the credit if the share jumps past both calls."],
        ["Credit", "For the whole contract, after the opening fee. A day built before fees were counted says so."],
      ])}
      warnings={
        <>
          {rows.some((l) => l.form.trade === null) ? (
            <WarnChip label="before fees" title="An older list">
              <p>
                This day’s list was built before the opening fee was counted. The fee can turn a small amount kept above the calls into a
                loss, and this list cannot say which.
              </p>
            </WarnChip>
          ) : null}
          <span className="chip" title="Never ordered by credit or return: no test found that the bigger ones pay.">
            {sorted}
          </span>
          {expiries.length === 1 ? (
            <span className="chip" title="Every trade here is on this monthly.">
              {shortDay(expiries[0]!)}, {plural(picked.row.dte, "day")}
            </span>
          ) : null}
        </>
      }
    >
      <div className="pk-list is-lizard">
        <div className="pk-row pk-row-head" aria-hidden="true">
          <span>Name</span>
          <span>Trade</span>
          <span>Can lose</span>
          <span className="pk-kept">Kept above</span>
          <span>Credit</span>
        </div>
        <ul>
          {(all ? rows : rows.slice(0, ROWS)).map((l) => {
            const { row: r, form: f } = l;
            const on = l === picked;
            return (
              <li key={r.symbol} className={on ? "is-on" : undefined}>
                <button
                  type="button"
                  className="pk-row"
                  aria-pressed={on}
                  aria-label={`${r.symbol}: ${lizardStrikes(r, f)}, ${FORM[nameOf(f)]}`}
                  onClick={() => onPick(r.symbol)}
                >
                  <span>
                    <b>{r.symbol}</b>
                    <small>{fmtGrouped(r.spot)}</small>
                  </span>
                  <span className="pk-spread">
                    {lizardStrikes(r, f)}
                    <small>
                      {FORM[nameOf(f)]}
                      {expiries.length > 1 ? ` · ${shortDay(r.expiry)}` : ""}
                    </small>
                  </span>
                  <span>
                    <Cash v={-lossOf(f)} />
                  </span>
                  <span className="pk-kept">
                    <Cash v={aboveOf(f)} />
                  </span>
                  <b>
                    <Cash v={creditOf(f)} />
                  </b>
                </button>
                <RowChips l={l} available={available} sized={sized} mixed={!later} />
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
              if (all && far) set({ names: null, pick: null, way: null });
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
  "no 30-45 or 28-63 day monthly": "No monthly in range",
  "no 30-45 or 45-60 day monthly": "No monthly in range",
  "no call spread clears its width": "Credit never covers the calls",
  "no put within the delta tolerance": "No strike near 25 delta",
  "no priced put out of the money": "No put with a price",
  [HALF_DAY]: "Half day, not traded",
};

function NeverListed({ data, wide }: { data: JadeLizardPayload; wide: boolean }) {
  return (
    <Card
      title="Names that never made the list"
      collapseKey="jade-dropped"
      className={`ss-card pk-dropped ${wide ? "lv-12" : ""}`}
      help={help("Names that never made the list", [
        ["The names", "Every stock and fund with weekly options and $100M a day in the shares."],
        ["The reasons", "A name is counted under the first test it did not pass."],
      ])}
    >
      <Lead value={`${fmtCount(data.rows.length)} of ${fmtCount(data.names)}`} unit="names listed">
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

/** Why the closest name is not on the list, in words. */
function missWords({ row: r, form: f }: Lizard, miss: Miss, least: number): string {
  const above = aboveOf(f);
  if (miss === "above" || (miss === "least" && above < 0))
    return `it would lose ${cents(above)} if the share ends above ${f.callLong}, after opening fees`;
  if (miss === "least") return `it keeps ${cents(above)} if the share ends above ${f.callLong}, under your ${dollars(least)}`;
  if (miss === "thin") return "it trades too little to open as one order";
  if (miss === "earnings") return `the company reports before expiry${r.earningsDate ? `, on ${shortDay(r.earningsDate)}` : ""}`;
  return nameOf(f) === r.accountForm
    ? `${r.accountForm === "classic" ? "cash-secured" : "as a put spread"} it uses ${dollars(holdOf(r, f))} of buying power, more than the account has free`
    : `the account takes the put spread, which the list does not have for it, and cash-secured it needs ${dollars(holdOf(r, f))}`;
}

function Unread({ children }: { children: ReactNode }) {
  return (
    <Section concept="income" tag={null} question="Which jade lizards fit?">
      <Card title="What is left, and why" collapseKey="jade-funnel" className="lv-12 ss-card" help={FUNNEL_HELP}>
        {children}
      </Card>
    </Section>
  );
}

export function JadeLizardTab() {
  const { params, set, clear } = useParamState();
  const { data, isLoading, isError } = useJadeLizardList(params.get("day"));
  const [sort, setSort] = useSortChoice("jade-lizards", "symbol");
  const pick = params.get("pick");
  const jump = useTradeJump(pick);
  const formParam = params.get("form");
  const want: FormFilter = formParam === "classic" || formParam === "defined" ? formParam : "all";
  const forms = (
    <Pick
      label="form"
      options={FORMS}
      value={want === "all" ? "all" : FORM[want]}
      onPick={(s) =>
        set({ form: s === "put spread" ? "defined" : s === "cash-secured" ? "classic" : null, pick: null, way: null, names: null })
      }
    />
  );
  const day = data?.day ?? null;
  if (data === undefined || day === null)
    return (
      <Layout>
        <div className="pk-controls">{forms}</div>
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

  const all = readAs(data.rows, want);
  const f: LizardFilters = {
    available: data.account?.availableBp ?? null,
    allSizes: params.get("size") === "all",
    allEarnings: params.get("earnings") === "all",
    allTrades: params.get("trade") === "all",
    allAbove: params.get("above") === "all",
    hideLeveraged: params.get("leveraged") === "hide",
    least: leastKept(params.get("least")),
    q: (params.get("q") ?? "").trim().toUpperCase(),
  };
  const { shown, hidden } = applyFilters(all, f);
  const by = LIZARD_SORTS.find((s) => s.id === sort.id) ?? LIZARD_SORTS[0]!;
  const rows = sortRows(shown, by, false);
  const picked = rows.find((l) => l.row.symbol === pick) ?? rows[0] ?? null;
  // A form picked by hand belongs to its name, never to the row that takes its place once that one is hidden.
  const way = picked !== null && picked.row.symbol === pick ? params.get("way") : null;
  const form =
    picked === null ? null : way === "classic" ? picked.row.classic : way === "defined" ? (picked.row.defined ?? picked.form) : picked.form;
  const count = (test: (l: Lizard) => boolean) => shown.filter(test).length;
  const flip = (key: string) => (on: boolean) => set(key, on ? null : "all");
  // After fees is the only place one can lose above, so an older day has nothing to judge.
  const priced = all.some((l) => l.form.trade !== null);
  const sized = data.account !== null;
  // Said to fit only when each one shown was read against the account after fees and no switch let one in.
  const fits = sized && f.available !== null && priced && f.q === "" && shown.every((l) => fitsAll(l, f.available));
  const later = data.rows.length > 0 && data.rows.every((r) => r.window !== null && r.window !== "30-45");
  const near = shown.length === 0 ? closest(all, f) : null;

  const reasons: Reason[] = [
    // Nothing has judged a refreshed list, so there is nothing to hide for the account.
    ...(data.refresh?.shown
      ? []
      : [
          {
            id: "fit",
            label: "No form fits the account",
            why: "The form the account takes is not on the list, or uses more buying power than it has free. A name never sized stays, marked.",
            hidden: hidden.fit,
            marked: count((l) => noFormFits(l, f.available)),
            on: !f.allSizes,
            control: <Switch label="no form fits the account" on={!f.allSizes} onChange={flip("size")} />,
          },
        ]),
    {
      id: "earnings",
      label: "Earnings before expiry",
      why: "The company reports while the trade is open. A name with no date posted stays, marked.",
      hidden: hidden.earnings,
      marked: count((l) => l.row.earnings === "in-trade"),
      on: !f.allEarnings,
      control: <Switch label="earnings before expiry" on={!f.allEarnings} onChange={flip("earnings")} />,
    },
    {
      id: "thin",
      label: "Too thin to trade",
      why: "As one order: a leg has too little open interest, or it costs too much to trade.",
      hidden: hidden.thin,
      marked: count((l) => l.form.passes === false),
      on: !f.allTrades,
      control: <Switch label="too thin to trade" on={!f.allTrades} onChange={flip("trade")} />,
    },
    ...(priced
      ? [
          {
            id: "above",
            label: "Loses money above the calls",
            why: "After the opening fee, if the share ends over both calls.",
            hidden: hidden.above,
            marked: count((l) => losesAbove(l.form)),
            on: !f.allAbove,
            control: <Switch label="loses money above the calls" on={!f.allAbove} onChange={flip("above")} />,
          },
        ]
      : []),
    {
      id: "leveraged",
      label: "Leveraged funds",
      why: "Funds that reset daily: leveraged, inverse and volatility.",
      hidden: hidden.leveraged,
      marked: count((l) => l.row.leveraged !== null),
      on: f.hideLeveraged,
      control: <Switch label="leveraged funds" on={f.hideLeveraged} onChange={(on) => set("leveraged", on ? "hide" : null)} />,
    },
    {
      id: "least",
      label: f.least > 0 ? `Keeps under ${dollars(f.least)} above` : "Least kept above",
      off: "$0",
      why: `What one contract must keep if the share ends over both calls, ${priced ? "after" : "before"} its opening fee.`,
      hidden: hidden.least,
      marked: 0,
      on: f.least > 0,
      control: (
        <input
          type="range"
          className="pk-slide"
          aria-label="Least kept above the calls per contract"
          aria-valuetext={dollars(f.least)}
          min={0}
          max={LEAST_STEPS.length - 1}
          step={1}
          value={LEAST_STEPS.indexOf(f.least)}
          onChange={(e) => {
            const v = LEAST_STEPS[Number(e.target.value)] ?? 0;
            set("least", v === 0 ? null : String(v));
          }}
        />
      ),
    },
    ...(f.q === ""
      ? []
      : [
          {
            id: "search",
            label: `Not matching “${f.q}”`,
            why: "The name search above.",
            hidden: hidden.search,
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

  const showAll = () => set({ size: "all", earnings: "all", trade: "all", above: "all", leveraged: null, least: null, q: null });
  const safe = shown.length > 0 && shown.every((l) => l.form.trade !== null && !losesAbove(l.form));
  const none =
    (data.dropped[HALF_DAY] ?? 0) > 0
      ? { title: "Half day, no list", words: "An early close builds no jade lizards: half days are not traded. Pick another session." }
      : { title: "No jade lizard on this day’s list", words: "The card below says why each name has no row." };
  return (
    <Layout>
      <div className="pk-controls">
        {forms}
        <DayStep days={stepDays(data)} day={day} onDay={(d) => set({ day: d, way: null })} />
        <FindName value={params.get("q") ?? ""} onChange={(v) => set("q", v === "" ? null : v)} />
        <span className="pk-ends">
          <select className="pk-sort" aria-label="order" value={by.id} onChange={(e) => setSort({ id: e.target.value, reversed: false })}>
            {LIZARD_SORTS.map((s) => (
              <option key={s.id} value={s.id}>
                {s.label}
              </option>
            ))}
          </select>
        </span>
      </div>
      {!data.built ? (
        <Unread>
          <Empty title="No jade lizard list for this day">It was built before the list existed.</Empty>
        </Unread>
      ) : (
        <>
          {data.rows.length > 0 ? (
            <Section concept="income" tag={null} question="Which jade lizards fit?">
              <Card
                title="What is left, and why"
                collapseKey="jade-funnel"
                className="lv-12 ss-card"
                help={FUNNEL_HELP}
                warnings={<PricedChips data={data} later={later} />}
              >
                <FunnelBody
                  shown={shown.length}
                  total={all.length}
                  noun="Names"
                  reasons={reasons}
                  lead={
                    <Lead value={`${fmtCount(shown.length)} of ${fmtCount(all.length)}`} unit={fits ? "names fit" : "names shown"}>
                      {data.refresh?.shown && shown.length > 0
                        ? accountLater(data.refresh)
                        : safe
                          ? "none loses money if the share jumps"
                          : shown.length === 0
                            ? "each is hidden by the first reason it meets"
                            : priced
                              ? "one contract each"
                              : "one contract each, before fees"}
                    </Lead>
                  }
                />
              </Card>
            </Section>
          ) : null}
          <Section concept="income" tag={null} question="Which one, and what could it do?">
            {picked === null || form === null ? (
              <Card
                title={fits ? "Jade lizards that fit" : "Jade lizards"}
                collapseKey="jade-names"
                className="lv-12 ss-card"
                warnings={data.rows.length === 0 && data.refresh ? <PricedChips data={data} later={false} /> : undefined}
              >
                {data.rows.length === 0 ? (
                  <Empty title={none.title}>{none.words}</Empty>
                ) : all.length === 0 ? (
                  <Empty title={`No ${want === "all" ? "" : `${FORM[want]} `}jade lizard on this day’s list`}>
                    Every name that day is read in the other form.
                  </Empty>
                ) : (
                  <>
                    <Empty title={fits ? "No name fits" : "No name left"}>
                      {near === null
                        ? "The switches above say why each one is hidden."
                        : `${near.lizard.row.symbol} comes closest: ${missWords(near.lizard, near.miss, f.least)}.`}
                    </Empty>
                    <div className="pk-buttons">
                      {near !== null ? (
                        <button
                          type="button"
                          className="btn"
                          onClick={() => set({ ...opens(near.lizard, near.miss, f.least), pick: near.lizard.row.symbol, way: null })}
                        >
                          Show {near.lizard.row.symbol} anyway
                        </button>
                      ) : null}
                      {all.length > 1 || near === null ? (
                        <button type="button" className="btn" onClick={showAll}>
                          Show all {fmtCount(all.length)}
                        </button>
                      ) : null}
                    </div>
                  </>
                )}
              </Card>
            ) : (
              <>
                <Names
                  rows={rows}
                  picked={picked}
                  sorted={by.label}
                  fits={fits}
                  available={f.available}
                  sized={sized}
                  later={later}
                  onPick={(symbol) => {
                    jump();
                    set({ pick: symbol, way: null });
                  }}
                />
                <JadeTrade
                  key={picked.row.symbol}
                  r={picked.row}
                  f={form}
                  day={day}
                  fits={!noFormFits(picked, f.available)}
                  basis={data.account?.basis ?? null}
                  account={data.planAccount}
                  onForm={(x) => set({ pick: picked.row.symbol, way: x === picked.form ? null : nameOf(x) })}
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

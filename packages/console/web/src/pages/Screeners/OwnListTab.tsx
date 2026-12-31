import { useEffect, useRef, type ReactNode } from "react";
import { useLocation, useSearchParams } from "react-router-dom";
import type { FairValueFields, IncomeList, IncomeListPayload, IncomeListRow, SkateBand } from "@console/shared";
import { CardHelpButton, HelpSection, HelpWarn, type CardHelpContent } from "../../components/CardHelp";
import { sortRows, useSortChoice, type SortOption } from "../../components/FilterSort";
import { PREMIUM_STEPS, useMinPremium } from "../../components/PremiumSlider";
import { Card } from "../../components/DataTable";
import { CardWait } from "../../components/CardWait";
import { GuideLink } from "../../components/GuideLink";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { useIncomeList, useSkate } from "../../lib/api";
import { fmtCount, fmtGrouped, plural } from "../../lib/format";
import { writePref } from "../../lib/prefs";
import { at12, help, shortDay } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Pick, dayLabel } from "../Meic/SummarySlide";
import { IncomeTrade, tradeName } from "./IncomeTrade";
import { useParamState } from "./ScreenerParts";
import { sameSessionRun, skateLens, type SkateLens } from "./skateRows";

/**
 * Our own short-put and covered-call lists: one row a name from the suite's universe, the strike nearest
 * 16 delta, priced at the working price. Every figure is `packages/technicals` `income-lists`', and what
 * fits the account is manage's; this formats and filters, and ranks nothing -- rows are by name, because
 * the rule has no tested edge and a credit order would read as one. The amber chip saying so stays while
 * the list shows.
 *
 * Three cards: what each filter hides, with its switch beside the count; the names left beside the one
 * picked (`?pick=`), with what that trade makes or loses; and why the rest of the names have no row.
 */

const TITLE: Record<IncomeList, string> = { "short-puts": "Short puts", "covered-calls": "Covered calls" };

const NOTE: Record<IncomeList, string> = {
  "short-puts":
    "In the history study (52 names, 2020–2026, at this working price, after costs) a 16-delta put on " +
    "the 45–60 day monthly earned about what its market exposure earned and close to nothing beyond it; buying it " +
    "back at half the credit did a little better, about +1% a year at the median. It is the least-bad rule tested, " +
    "not an edge. Checked again on full option history (2025–26 and 2022, 2026-10-23): still no tested edge; what " +
    "gain there was came from the rising year.",
  "covered-calls":
    "In the history study (16 names, 2020–2026, after costs) writing a call against the shares lost " +
    "to simply holding them on most names, worse at higher deltas and on 45–60 day expiries; a 16-delta call on the " +
    "30–45 day monthly lost least, and SPY was the only name with a consistent gain. On full option history " +
    "(2025–26 and 2022, 2026-10-23) that call passed the declared test, but 2022 carried it and 2025–26 was a coin " +
    "flip: the overlay pays in falling years by giving up the upside. Read it as not refuted, not as an edge.",
};

const HEAD: Record<IncomeList, string> = { "short-puts": "No tested edge", "covered-calls": "Not refuted, not an edge" };
const FLAG: Record<IncomeList, string> = { "short-puts": "no tested edge", "covered-calls": "not refuted, not an edge" };

function signedPct(v: number): string {
  return `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v * 100).toFixed(1)}%`;
}

function shortDate(iso: string | null): string {
  if (iso === null || iso === "") return "—";
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
}

/** The next announcement against the trade's own expiry, in words; shared with the credit-spread tab. */
export function earningsText(r: Pick<IncomeListRow, "earnings" | "earningsDate" | "earningsEstimated">): string {
  if (r.earnings === "none") return "a fund: no earnings";
  const when = r.earningsDate ? `${shortDate(r.earningsDate)}${r.earningsEstimated ? " (est.)" : ""}` : "";
  if (r.earnings === "in-trade") return `earnings in the trade · ${when}`;
  if (r.earnings === "clear") return `earnings after expiry · ${when}`;
  // A date before the session is the report just made: the broker has not posted the next one yet.
  if (r.earningsDate) return `earnings past · ${shortDate(r.earningsDate)}, next not posted`;
  return "earnings date unknown";
}

export const FAIR_TITLE =
  "The session's DCF estimate of the share's value (cherrypick.core.valuation on Dolt's annual statements): the price " +
  "against it, with the model's low-high range. A model estimate, tested 2018–26: no edge, never a ranking.";

const FAIR_STATE: Record<string, string> = {
  "not-applicable": "a fund, a bank or a REIT: no fair value",
  "no-statements": "no annual statements by the session",
  refused: "the model refused this name",
  unbuilt: "no fair-value file for the session",
  unlisted: "not in the fair-value file",
};

/** The fair-value gap in words: the price against the model's value, `†` where the builder flagged it;
 *  shared with the credit-spread tab. */
export function fairText(fair: FairValueFields | null | undefined): string {
  if (fair === null || fair === undefined) return "no fair value";
  if (fair.fairState !== "valued" || fair.fairGap === null || fair.fairValue === null)
    return FAIR_STATE[fair.fairState ?? "unbuilt"] ?? "no fair value";
  return `vs fair ${signedPct(fair.fairGap)}${fair.fairFlags.length > 0 ? " †" : ""}`;
}

/** One contract's credit: after the opening fee where the list carries it, else before fees (a list built
 *  before version 6). `beforeFees` names which. */
export const creditOf = (r: IncomeListRow): number | null => r.trade?.netCredit ?? r.premium;
export const beforeFees = (r: IncomeListRow): boolean => r.trade === null && r.premium !== null;

/** The income sorts: name (the default; no tested edge, so never by credit or yield), timing, how far
 *  out the strike sits, delta. */
export const INCOME_LIST_SORTS: SortOption<IncomeListRow>[] = [
  { id: "symbol", label: "A to Z", hint: "", key: (r) => r.symbol },
  { id: "expiry", label: "Soonest expiry", hint: "", key: (r) => r.dte },
  { id: "distance", label: "Farthest strike", hint: "", key: (r) => -Math.abs(r.distanceFraction) },
  { id: "delta", label: "Lowest delta", hint: "", key: (r) => Math.abs(r.delta) },
];

export interface OwnListFilters {
  allTrades: boolean;
  allEarnings: boolean;
  allFit: boolean;
  /** Whole-contract dollars; 0 is off. */
  minPremium: number;
  /** Upper-cased symbol search; "" is off. */
  q: string;
  /** Hide the declared leveraged, inverse and volatility funds (`leveraged` set). Off unless asked. */
  hideLeveraged?: boolean;
}

/**
 * The rows shown, and why each hidden row is hidden. The counts are layered in the order the filters
 * sit on the page -- too thin, earnings, fit, leveraged funds, smallest credit, then the name search -- so a row failing
 * several is counted once, under the first, and the parts always add up to all less shown.
 */
export function applyFilters(all: IncomeListRow[], f: OwnListFilters) {
  const tradeOk = (r: IncomeListRow) => f.allTrades || r.passes !== false;
  const earningsOk = (r: IncomeListRow) => f.allEarnings || r.earnings !== "in-trade";
  // An unjudged row (no evaluation for the session, or a strike manage did not price) stays shown.
  const fitOk = (r: IncomeListRow) => f.allFit || r.fit !== false;
  // An unquoted row has no credit to compare, so it stays shown, marked, as it does under the others.
  const premiumOk = (r: IncomeListRow) => f.minPremium === 0 || creditOf(r) === null || creditOf(r)! >= f.minPremium;
  const leveragedOk = (r: IncomeListRow) => !f.hideLeveraged || r.leveraged === null;
  const matches = (r: IncomeListRow) => f.q === "" || r.symbol.includes(f.q);
  const hidden = { thin: 0, inTrade: 0, unfit: 0, small: 0, leveraged: 0, unmatched: 0 };
  const shown: IncomeListRow[] = [];
  for (const r of all) {
    if (!tradeOk(r)) hidden.thin += 1;
    else if (!earningsOk(r)) hidden.inTrade += 1;
    else if (!fitOk(r)) hidden.unfit += 1;
    else if (!leveragedOk(r)) hidden.leveraged += 1;
    else if (!premiumOk(r)) hidden.small += 1;
    else if (!matches(r)) hidden.unmatched += 1;
    else shown.push(r);
  }
  return { shown, hidden };
}

/** `?list=calls` or `?list=puts`, else the list an old tab's address names (`/screeners/covered-calls`). */
export function incomeListFrom(param: string | null, path: string): IncomeList {
  if (param === "calls") return "covered-calls";
  if (param === "puts") return "short-puts";
  return path.endsWith("/covered-calls") ? "covered-calls" : "short-puts";
}

function useIncomeChoice(): IncomeList {
  const [params] = useSearchParams();
  const { pathname } = useLocation();
  return incomeListFrom(params.get("list"), pathname);
}

/** The tab's header beside its title: the ?, and the standing word that nothing here has an edge. */
export function IncomeHead() {
  const list = useIncomeChoice();
  return (
    <>
      <span className="pf-plain">
        <CardHelpButton cardTitle="puts & calls" help={incomeHelp(list)} />
      </span>
      <div className="mf-controls ly-head">
        <WarnChip label={FLAG[list]} title={HEAD[list]}>
          <p>{NOTE[list]}</p>
          <p>
            Use the list to find a fair strike on a name you already want. It is in name order on purpose: a bigger credit means more risk.
          </p>
        </WarnChip>
      </div>
    </>
  );
}

/** Both income lists on one tab. The list rides `?list=`, and the two old tabs' addresses still open
 *  their own list. */
export function IncomeListsTab() {
  const list = useIncomeChoice();
  return <OwnListTab key={list} list={list} />;
}

/** The ? behind the list: the study that found no edge, where the names come from, and how hiding counts. */
export function incomeHelp(list: IncomeList): CardHelpContent {
  const calls = list === "covered-calls";
  return {
    title: "Where these come from",
    body: (
      <>
        <HelpWarn title={HEAD[list]}>
          <p>{NOTE[list]}</p>
        </HelpWarn>
        <HelpSection title="The names">
          <p>
            Every stock and fund with weekly options and $100M a day in the shares.{" "}
            {calls
              ? "The call nearest 16 delta above the price, on the monthly 30-45 days out (else the cycle monthly), for shares you hold."
              : "The put nearest 16 delta below the price, on the cycle monthly (45-60 days out, else 28-63)."}{" "}
            Priced from the afternoon reading, a little under the middle of the quote: get a new price before sending.
          </p>
        </HelpSection>
        <HelpSection title="Counting what is hidden">
          <p>
            Each hidden name is counted once, under the first reason that hides it, from the top: too thin, earnings,{" "}
            {calls ? "no free lot" : "cash or margin"}, leveraged funds, smallest credit.
          </p>
        </HelpSection>
        <HelpSection title="Skate">
          <p>
            A chip marks a name the same day’s skate run also has a passing strike for. The picked trade shows that strike and how often
            past days held it. It is not a tested edge either, and it changes nothing about this list.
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
  ["Smallest credit", "One contract, after its opening fee (before it, on a day marked before fees). Remembered for each list."],
]);

interface Reason {
  id: string;
  label: string;
  why: string;
  hidden: number;
  /** Names it would hide that are showing: said while its switch is off. */
  marked: number;
  on: boolean;
  /** Said in place of that count, for a reason that is no switch. */
  off?: string;
  control: ReactNode;
}

function Switch({ label, on, onChange }: { label: string; on: boolean; onChange: (on: boolean) => void }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={`hide: ${label}`} className="fs-switch" onClick={() => onChange(!on)}>
      <span className="fs-track" aria-hidden="true" />
    </button>
  );
}

function Funnel({
  data,
  shown,
  unjudged,
  reasons,
  fitOn,
}: {
  data: IncomeListPayload;
  shown: number;
  /** Of those, the ones nothing checked against the account. */
  unjudged: number;
  reasons: Reason[];
  fitOn: boolean;
}) {
  const calls = data.list === "covered-calls";
  const word = calls ? "calls" : "puts";
  const basis = data.fitBasis;
  const lots = data.rows.filter((r) => r.fit === true).length;
  // An evaluation that judged none of these names says nothing about what fits.
  const judged = basis !== null && data.rows.some((r) => r.fit !== null);
  const unchecked = basis !== null && unjudged > 0 ? `, ${judged ? fmtCount(unjudged) : "none"} ${judged ? "not checked" : "checked"}` : "";
  // Only what was checked and passed is said to fit; an unchecked name stays on the list, marked.
  const fits = judged && fitOn ? shown - unjudged : shown;
  const sub =
    basis === null
      ? "nothing has checked this day against your account"
      : calls
        ? lots === 0
          ? judged
            ? "you hold no free lot of 100 shares in a name checked here"
            : "your shares were not read"
          : `you hold a free lot of 100 shares in ${plural(lots, "name")}`
        : basis.availableBp === null
          ? "the account’s free cash was not read"
          : `${dollars(basis.availableBp)} ${basis.basis === "cash" ? "free in the account" : "of buying power free"}`;
  return (
    <Card
      title="What is left, and why"
      collapseKey="income-funnel"
      className="lv-12 ss-card"
      help={FUNNEL_HELP}
      warnings={
        <>
          {basis?.account ? <span className="chip">account {basis.account}</span> : null}
          {data.chainComplete === false ? (
            <WarnChip label="reading cut short" title="Some names are missing">
              <p>The afternoon reading did not finish{data.chainProblem ? ` (${data.chainProblem})` : ""}.</p>
            </WarnChip>
          ) : null}
          {data.chainTakenAt ? (
            <WarnChip label={`priced ${shortDay(data.day!)}, ${at12(data.chainTakenAt)}`} title="Not a live price">
              <p>These are the afternoon reading’s prices. Get a new one before you send an order.</p>
            </WarnChip>
          ) : null}
        </>
      }
    >
      <div className="pk-funnel">
        <div>
          <Lead value={`${fmtCount(fits)} of ${fmtCount(data.rows.length)}`} unit={judged && fitOn ? `${word} fit` : `${word} shown`}>
            {sub}
            {unchecked}
          </Lead>
          <div className="pk-bar" role="img" aria-label={`${shown} of ${data.rows.length} shown`}>
            {shown > 0 ? <i className="is-shown" style={{ flexGrow: shown }} /> : null}
            {reasons.map((r, i) =>
              r.hidden > 0 ? (
                <i key={r.id} className={`is-r${i}`} style={{ flexGrow: r.hidden }} title={`${r.label}: ${r.hidden}`} />
              ) : null,
            )}
          </div>
          <ul className="mt-legend" aria-label="legend">
            <li>
              <i className="pk-key is-shown" />
              shown
            </li>
            <li>
              <i className="pk-key is-r1" />
              hidden, by the reason beside it
            </li>
          </ul>
        </div>
        <div>
          <div className="pk-why-head" aria-hidden="true">
            <span />
            <span>Hidden because</span>
            <span>Names</span>
            <span>Hide</span>
          </div>
          <ul className="pk-why">
            {reasons.map((r, i) => (
              <li key={r.id}>
                <i className={`pk-key ${r.on ? `is-r${i}` : "is-off"}`} />
                <span title={r.why}>{r.label}</span>
                <span className={`pk-n ${r.on ? "" : "muted"}`}>
                  {r.on ? fmtCount(r.hidden) : (r.off ?? `${fmtCount(r.marked)} shown`)}
                </span>
                {r.control}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </Card>
  );
}

/* --- the names --------------------------------------------------------------------------- */

/** Rows drawn before the rest are asked for. */
const ROWS = 12;

/** A margin account ties up buying power, not cash. */
export const isCash = (b: IncomeListPayload["fitBasis"]) => b === null || b.basis === "cash";
export const tooMuch = (b: IncomeListPayload["fitBasis"]) => (isCash(b) ? "too much cash" : "too much margin");
const needed = (b: IncomeListPayload["fitBasis"]) => (isCash(b) ? "Cash needed" : "Margin");

const dollars = (v: number) => `$${Math.round(v).toLocaleString("en-US")}`;

/** A chip every row would carry is said once, in the card's head. */
interface Shared {
  unfit: boolean;
  unchecked: boolean;
  later: boolean;
}

function RowChips({
  r,
  calls,
  basis,
  skate,
  shared,
}: {
  r: IncomeListRow;
  calls: boolean;
  basis: IncomeListPayload["fitBasis"];
  skate: SkateLens | undefined;
  shared: Shared;
}) {
  const chip = (cls: string, words: string, title: string) => (
    <span key={words} className={`chip ${cls}`} title={title}>
      {words}
    </span>
  );
  const ex = r.exDividend ?? (r.exDividendInTrade ? "in-trade" : null);
  const chips = [
    skate?.kind === "pick" && skate.view.pick.soft.all
      ? chip(
          "chip-ok",
          "skate passes",
          "The same day’s skate run has a strike for this name that passes all its limits. Not a tested edge.",
        )
      : null,
    r.earnings === "in-trade"
      ? chip(
          "chip-warn",
          `earnings ${r.earningsDate ? shortDay(r.earningsDate) : "inside"}`,
          "The company reports while the trade is open.",
        )
      : null,
    r.earnings === "unknown" ? chip("chip-warn", "earnings date?", "The next date is not posted, so it may fall inside the trade.") : null,
    calls && ex === "in-trade"
      ? chip(
          "chip-warn",
          `ex-dividend ${r.exDividendDate ? shortDay(r.exDividendDate) : "inside"}`,
          "The shares can be called away early, the day before.",
        )
      : null,
    r.fit === false && !shared.unfit
      ? chip(
          "chip-warn",
          calls ? "no free lot" : tooMuch(basis),
          calls ? "You hold no 100 shares free of another call." : "It needs more than the account has free.",
        )
      : null,
    basis !== null && r.fit === null && !shared.unchecked ? chip("", "not checked", "Nothing checked this one against the account.") : null,
    r.passes === false
      ? chip("chip-warn", "thin", `Open interest ${r.openInterest ?? "not read"}, volume ${r.volume ?? "not read"}: hard to get out of.`)
      : null,
    r.passes === null ? chip("", "no quote", "The reading had no quote to judge.") : null,
    r.leveraged ? chip("chip-warn", `${r.leveraged} fund`, "Resets daily: it can move in ways its delta does not price.") : null,
    calls && r.window === "cycle" && !shared.later ? chip("", "later monthly", "No monthly was listed 30 to 45 days out.") : null,
  ].filter((c) => c !== null);
  return chips.length === 0 ? null : <div className="pk-chips">{chips}</div>;
}

function Names({
  rows,
  data,
  picked,
  sorted,
  lens,
  onPick,
}: {
  rows: IncomeListRow[];
  data: IncomeListPayload;
  picked: IncomeListRow | null;
  sorted: string;
  lens: Map<string, SkateLens> | null;
  onPick: (symbol: string) => void;
}) {
  const calls = data.list === "covered-calls";
  const { params, set } = useParamState();
  // The picked name is always in view: a link to one past the fold opens the whole list.
  const all = params.get("names") === "all" || rows.findIndex((r) => r.symbol === picked?.symbol) >= ROWS;
  const farthest = Math.max(0, ...rows.map((r) => Math.abs(r.distanceFraction)));
  const cash = !calls && data.fitBasis !== null;
  const expiries = [...new Set(rows.map((r) => r.expiry))];
  const gross = rows.some(beforeFees);
  const shared: Shared = {
    unfit: rows.filter((r) => r.fit === false).length > 1 && rows.every((r) => r.fit !== true),
    unchecked: rows.length > 1 && rows.every((r) => r.fit === null),
    later: calls && rows.length > 1 && rows.every((r) => r.window === "cycle"),
  };
  return (
    <Card
      title={`${TITLE[data.list]} that ${rows.every((r) => r.fit === true) ? "fit" : "are left"}`}
      collapseKey="income-names"
      className="ss-card pk-names"
      help={help(TITLE[data.list], [
        ["Each row", "One contract, at the strike nearest 16 delta. Pick a row to see what it could make or lose."],
        [calls ? "Rise to the strike" : "Fall to the strike", "How far the share must move before it reaches the strike."],
        ...(calls
          ? []
          : ([
              [
                needed(data.fitBasis),
                "What one put ties up in the account it was checked against. The credit, at the middle of the quote, already counts toward it.",
              ],
            ] as Array<[string, ReactNode]>)),
        ["Credit", "For the whole contract, after the opening fee. A day built before fees were counted says so."],
      ])}
      warnings={
        <>
          {gross ? (
            <WarnChip label="before fees" title="An older list">
              <p>This day’s list was built before the opening fee was counted, so its credits are before fees.</p>
            </WarnChip>
          ) : null}
          {shared.unfit ? (
            <WarnChip label={calls ? "no free lot for any" : `${tooMuch(data.fitBasis)}, all`} title="None of these fit">
              <p>
                {calls
                  ? "You hold no 100 shares free of another call for any name checked here."
                  : "Each one checked needs more than the account has free."}
              </p>
            </WarnChip>
          ) : null}
          {shared.unchecked && data.fitBasis !== null ? (
            <WarnChip label="none checked" title="Not checked against the account">
              <p>That day’s account reading judged none of these, so nothing here is said to fit.</p>
            </WarnChip>
          ) : null}
          <span className="chip" title="Never ordered by credit or return: no test found that the bigger ones pay.">
            {sorted}
          </span>
          {expiries.length === 1 && rows[0] ? (
            <span
              className="chip"
              title={`Every ${calls ? "call" : "put"} here is on this monthly.${shared.later ? " No monthly was listed 30 to 45 days out." : ""}`}
            >
              {shortDay(expiries[0]!)}, {plural(rows[0].dte, "day")}
            </span>
          ) : null}
        </>
      }
    >
      <div className={cash ? "pk-list" : "pk-list is-nocash"}>
        <div className="pk-row pk-row-head" aria-hidden="true">
          <span>Name</span>
          <span>Strike</span>
          <span>{calls ? "Rise to the strike" : "Fall to the strike"}</span>
          {cash ? <span className="pk-cash">{needed(data.fitBasis)}</span> : null}
          <span>Credit</span>
        </div>
        <ul>
          {(all ? rows : rows.slice(0, ROWS)).map((r) => {
            const on = r.symbol === picked?.symbol;
            const far = Math.abs(r.distanceFraction);
            const credit = creditOf(r);
            return (
              <li key={r.symbol} className={on ? "is-on" : undefined}>
                <button
                  type="button"
                  className="pk-row"
                  aria-pressed={on}
                  aria-label={`${r.symbol}: ${tradeName(r)}`}
                  onClick={() => onPick(r.symbol)}
                >
                  <span>
                    <b>{r.symbol}</b>
                    <small>{fmtGrouped(r.spot)}</small>
                  </span>
                  <span>
                    {r.strike}
                    {calls ? "C" : "P"}
                    {expiries.length > 1 ? <small>{shortDay(r.expiry)}</small> : null}
                  </span>
                  <span className="pk-far">
                    <i>
                      <i style={{ width: `${farthest > 0 ? (far / farthest) * 100 : 0}%` }} />
                    </i>
                    {(far * 100).toFixed(1)}%
                  </span>
                  {cash ? (
                    <span className="pk-cash">
                      {r.cashNeeded === null ? (
                        <span className="muted" title="This strike was not checked against the account.">
                          n/r
                        </span>
                      ) : (
                        dollars(r.cashNeeded)
                      )}
                    </span>
                  ) : null}
                  <b>{credit === null ? <span className="muted">no quote</span> : <Cash v={credit} />}</b>
                </button>
                <RowChips r={r} calls={calls} basis={data.fitBasis} skate={lens?.get(r.symbol)} shared={shared} />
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
              if (all && picked !== null && rows.indexOf(picked) >= ROWS) set({ names: null, pick: null });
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

/** The builder's reasons in plain words; one it adds later shows as it wrote it. */
const DROPPED: Record<string, string> = {
  "not tradable by the liquidity verdict": "Options trade too little",
  "no chain": "No options read that day",
  "no strike within the delta tolerance": "No strike near 16 delta",
  "the put fails the leg bars": "This put trades too little",
  "the call fails the leg bars": "This call trades too little",
  "no priced put out of the money": "No put with a price",
  "no priced call out of the money": "No call with a price",
};

function NeverListed({ data, wide }: { data: IncomeListPayload; wide: boolean }) {
  const dropped = Object.entries(data.dropped).sort((a, b) => b[1] - a[1]);
  const most = dropped[0]?.[1] ?? 0;
  return (
    <Card
      title="Names that never made the list"
      collapseKey="income-dropped"
      className={`ss-card pk-dropped ${wide ? "lv-12" : ""}`}
      help={help("Names that never made the list", [
        ["The names", "Every stock and fund with weekly options and $100M a day in the shares."],
        [
          "The reasons",
          "A name is counted once, under the first test it did not pass. No switch brings these back: there was no fair trade to show.",
        ],
      ])}
    >
      <Lead value={`${fmtCount(data.rows.length)} of ${fmtCount(data.names)}`} unit="names listed">
        every stock and fund with weekly options and $100M traded per day
      </Lead>
      {dropped.length > 0 ? (
        <ul className="pk-drops">
          {dropped.map(([why, n]) => (
            <li key={why}>
              <span>{DROPPED[why] ?? why}</span>
              <i>
                <i style={{ width: `${Math.max(1, (n / most) * 100)}%` }} />
              </i>
              <b>{fmtCount(n)}</b>
            </li>
          ))}
        </ul>
      ) : null}
      <div className="pf-mores pf-push">
        <GuideLink to="/help/screeners#the-income-lists" />
      </div>
    </Card>
  );
}

/* --- the tab ----------------------------------------------------------------------------- */

const LISTS = ["short puts", "covered calls"] as const;

function Layout({ children }: { children: ReactNode }) {
  return <div className="pf-layout pf-plain pa-layout mt-layout pk-layout">{children}</div>;
}

export function OwnListTab({ list }: { list: IncomeList }) {
  const { params, set, clear } = useParamState();
  const { data, isLoading, isError } = useIncomeList(list, params.get("day"));
  const [sort, setSort] = useSortChoice(`income-${list}`, "symbol");
  const minPremium = useMinPremium(list, params.get("premium"));
  const calls = list === "covered-calls";
  const word = calls ? "calls" : "puts";
  const day = data?.day ?? null;
  const band: SkateBand = params.get("skate") === "by-expiry" ? "byExpiry" : "fixed";
  const skate = useSkate(day, day !== null);
  const run = sameSessionRun(skate.data, day);
  const lens = run === null ? null : skateLens(run.rows, calls ? "C" : "P", band);
  const jump = useRef(false);
  const pick = params.get("pick");
  // Where the trade sits under the list (a phone), a press on a row brings it into view.
  useEffect(() => {
    if (!jump.current) return;
    jump.current = false;
    const el = document.querySelector(".pk-trade");
    if (el && el.getBoundingClientRect().top > window.innerHeight * 0.6) el.scrollIntoView({ block: "start" });
  }, [pick]);

  const choose = (
    <Pick
      label="income list"
      options={LISTS}
      value={calls ? "covered calls" : "short puts"}
      onPick={(l) => set({ list: l === "covered calls" ? "calls" : "puts", pick: null, names: null })}
    />
  );
  if (data === undefined || day === null)
    return (
      <Layout>
        <div className="pk-controls">{choose}</div>
        <Section concept="income" tag={null} question={`Which ${calls ? "covered calls" : "short puts"} fit?`}>
          <Card title="What is left, and why" collapseKey="income-funnel" className="lv-12 ss-card" help={FUNNEL_HELP}>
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
          </Card>
        </Section>
      </Layout>
    );

  const allTrades = params.get("trade") === "all";
  const allEarnings = params.get("earnings") === "all";
  const allFit = params.get("fit") === "all";
  const hideLeveraged = params.get("leveraged") === "hide";
  const q = (params.get("q") ?? "").trim().toUpperCase();
  const { shown, hidden } = applyFilters(data.rows, { allTrades, allEarnings, allFit, minPremium, q, hideLeveraged });
  const by = INCOME_LIST_SORTS.find((s) => s.id === sort.id) ?? INCOME_LIST_SORTS[0]!;
  const rows = sortRows(shown, by, false);
  const picked = rows.find((r) => r.symbol === pick) ?? rows[0] ?? null;
  const count = (test: (r: IncomeListRow) => boolean) => shown.filter(test).length;
  const flip = (key: string, off: string) => (on: boolean) => set(key, on ? null : off);
  const at = data.days.indexOf(day);

  const reasons: Reason[] = [
    {
      id: "thin",
      label: "Too thin to trade",
      why: "Fails the spread or open-interest limit in the afternoon reading.",
      hidden: hidden.thin,
      marked: count((r) => r.passes === false),
      on: !allTrades,
      control: <Switch label="too thin to trade" on={!allTrades} onChange={flip("trade", "all")} />,
    },
    {
      id: "earnings",
      label: "Earnings before expiry",
      why: "The company reports while the trade is open. A name with no date posted stays, marked.",
      hidden: hidden.inTrade,
      marked: count((r) => r.earnings === "in-trade"),
      on: !allEarnings,
      control: <Switch label="earnings before expiry" on={!allEarnings} onChange={flip("earnings", "all")} />,
    },
    ...(data.fitBasis === null
      ? []
      : [
          {
            id: "fit",
            label: calls ? "No free lot of 100 shares" : `Needs more ${isCash(data.fitBasis) ? "cash" : "margin"} than you have`,
            why: calls
              ? "A covered call needs 100 shares with no call sold against them."
              : "One put ties up more than the account has free.",
            hidden: hidden.unfit,
            marked: count((r) => r.fit === false),
            on: !allFit,
            control: (
              <Switch
                label={calls ? "no free lot of 100 shares" : `needs more ${isCash(data.fitBasis) ? "cash" : "margin"} than you have`}
                on={!allFit}
                onChange={flip("fit", "all")}
              />
            ),
          },
        ]),
    {
      id: "leveraged",
      label: "Leveraged funds",
      why: "Funds that reset daily: leveraged, inverse and volatility.",
      hidden: hidden.leveraged,
      marked: count((r) => r.leveraged !== null),
      on: hideLeveraged,
      control: <Switch label="leveraged funds" on={hideLeveraged} onChange={(on) => set("leveraged", on ? "hide" : null)} />,
    },
    {
      id: "small",
      label: minPremium === 0 ? "Smallest credit" : `Credit under $${minPremium.toLocaleString("en-US")}`,
      off: "any",
      why: "One contract, after its opening fee (before it, on a day marked before fees). Remembered for next time.",
      hidden: hidden.small,
      marked: 0,
      on: minPremium > 0,
      control: (
        <input
          type="range"
          className="pk-slide"
          aria-label="Smallest credit per contract"
          aria-valuetext={minPremium === 0 ? "any" : `$${minPremium}`}
          min={0}
          max={PREMIUM_STEPS.length - 1}
          step={1}
          value={PREMIUM_STEPS.indexOf(minPremium)}
          onChange={(e) => {
            const v = PREMIUM_STEPS[Number(e.target.value)] ?? 0;
            void writePref(`minPremium.${list}`, v);
            set("premium", v === 0 ? null : String(v));
          }}
        />
      ),
    },
    ...(q === ""
      ? []
      : [
          {
            id: "search",
            label: `Not matching “${q}”`,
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
  ];

  // What the button brings back: the filters below the lot check still apply to it.
  const anyway = applyFilters(data.rows, { allTrades, allEarnings, allFit: true, minPremium, q, hideLeveraged }).shown.length;
  // Manage judges a call unfit only for want of a free 100-share lot, so when it checked some and passed none
  // there is none in any name it checked.
  const noLot =
    calls && !allFit && anyway > 0 && hidden.unfit > 0 && data.rows.every((r) => r.fit !== true) && shown.every((r) => r.fit === null);
  return (
    <Layout>
      <div className="pk-controls">
        {choose}
        <span className="mt-day">
          <button
            type="button"
            aria-label="previous session"
            disabled={at >= data.days.length - 1}
            onClick={() => set("day", data.days[at + 1]!)}
          >
            ‹
          </button>
          <select aria-label="session" value={day} onChange={(e) => set("day", e.target.value === data.days[0] ? null : e.target.value)}>
            {data.days.map((d) => (
              <option key={d} value={d}>
                {dayLabel(d)}
              </option>
            ))}
          </select>
          <button
            type="button"
            aria-label="next session"
            disabled={at <= 0}
            onClick={() => set("day", at - 1 === 0 ? null : data.days[at - 1]!)}
          >
            ›
          </button>
        </span>
        <input
          className="pk-find"
          type="search"
          placeholder="Find a name"
          aria-label="Find a name"
          value={params.get("q") ?? ""}
          onChange={(e) => set("q", e.target.value === "" ? null : e.target.value)}
        />
        <select className="pk-sort" aria-label="order" value={by.id} onChange={(e) => setSort({ id: e.target.value, reversed: false })}>
          {INCOME_LIST_SORTS.map((s) => (
            <option key={s.id} value={s.id}>
              {s.label}
            </option>
          ))}
        </select>
      </div>
      <Section concept="income" tag={null} question={`Which ${calls ? "covered calls" : "short puts"} fit?`}>
        <Funnel data={data} shown={shown.length} unjudged={count((r) => r.fit === null)} reasons={reasons} fitOn={!allFit} />
      </Section>
      <Section concept="income" tag={null} question="Which one, and what could it do?">
        {picked === null || noLot ? (
          <Card title={`${TITLE[list]} that fit`} collapseKey="income-names" className="lv-12 ss-card">
            {data.rows.length === 0 ? (
              <Empty title={`No ${word} on this day’s list`}>The card below says why each name has no row.</Empty>
            ) : noLot ? (
              <>
                <Empty title="No free lot of 100 shares">
                  A covered call needs 100 shares with no call already sold against them. You hold none in any name checked here.
                </Empty>
                <div className="pk-buttons">
                  <button type="button" className="btn" onClick={() => set("fit", "all")}>
                    Show the {fmtCount(anyway)} anyway
                  </button>
                  <button type="button" className="btn" onClick={() => set({ list: "puts", pick: null, names: null })}>
                    See short puts
                  </button>
                </div>
              </>
            ) : (
              <Empty title={`No ${calls ? "call" : "put"} is left`}>Turn a switch off above to bring names back.</Empty>
            )}
          </Card>
        ) : (
          <>
            <Names
              rows={rows}
              data={data}
              picked={picked}
              sorted={by.label}
              lens={lens}
              onPick={(s) => {
                jump.current = true;
                set("pick", s);
              }}
            />
            <IncomeTrade
              key={picked.symbol}
              r={picked}
              day={day}
              basis={data.fitBasis}
              skate={{
                lens: lens?.get(picked.symbol),
                band,
                run: run !== null,
                cut: run?.complete === false,
                failed: skate.isError,
                waiting: skate.data === undefined,
              }}
              onBand={(b) => set("skate", b === "byExpiry" ? "by-expiry" : null)}
            />
          </>
        )}
        <NeverListed data={data} wide={picked === null || noLot} />
      </Section>
    </Layout>
  );
}

function Empty({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="po-none">
      <b>{title}</b>
      <p>{children}</p>
    </div>
  );
}

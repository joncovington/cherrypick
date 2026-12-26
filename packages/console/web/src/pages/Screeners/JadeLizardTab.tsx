import type { JadeLizardForm, JadeLizardFormName, JadeLizardPayload, JadeLizardRow } from "@console/shared";
import { HelpSection, HelpWarn, type CardHelpContent } from "../../components/CardHelp";
import { FilterGroup, FilterSwitch, SortSection, sortRows, useSortChoice, type SortOption } from "../../components/FilterSort";
import { Pager, usePage } from "../../components/ScopeBar";
import { useViewChoice } from "../../components/ViewSwitch";
import { useJadeLizardList } from "../../lib/api";
import { TradeCard, TradeCards, dayMonth, type TradeCardModel } from "../Live/TradeCard";
import { earningsText, fairText } from "./OwnListTab";
import {
  BoxOpenButton,
  PanelChoice,
  ScreenerCard,
  ScreenerLayout,
  SessionSelect,
  SymbolSearch,
  useParamState,
  useScreenerBoxes,
  type ScreenerBox,
  noRowLine,
} from "./ScreenerParts";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { GuideLink } from "../../components/GuideLink";
import { chartHref } from "../Chart/chartRoute";
import { fmtGrouped } from "../../lib/format";
import { CardWait } from "../../components/CardWait";

/**
 * The jade lizard list (`packages/technicals` `income-lists` version 4, `jadelizards.py`): a short put
 * near 0.25 delta and a one-strike call spread whose whole credit covers the call width, so no upside
 * risk, on the 30-45 day monthly. Two forms a row: `classic` (the put cash-secured) and `defined` (a
 * put spread, max loss within the list's cap). manage picks the form for the sized account
 * (`candidates.lizard_fit`); a row it did not judge shows both, unmarked. Every figure is the
 * builder's; this formats and filters, and ranks nothing -- rows are by symbol.
 *
 * NO TESTED EDGE: item 140 (an SLV jade lizard) failed. Warnings are chips; the other form and the
 * leg quotes open in a lightbox from the blue chip.
 */

const PAGE_SIZES = [24, 48, 96, 192] as const;

export type FormFilter = "both" | "classic" | "defined";

const FORM_LABEL: Record<JadeLizardFormName, string> = { classic: "cash-secured", defined: "put spread" };

export const LIZARD_SORTS: SortOption<JadeLizardRow>[] = [
  { id: "symbol", label: "symbol", hint: "A to Z", key: (r) => r.symbol },
  { id: "max-loss", label: "max loss", hint: "smallest first", key: (r) => shownForm(r).maxLoss },
  { id: "capital", label: "capital required", hint: "smallest first", key: (r) => capital(r, shownForm(r)) },
  { id: "expiry", label: "expiry", hint: "soonest first", key: (r) => r.dte },
];

/** The form the card leads with: the account's, else the cash-secured one. */
export function shownForm(r: JadeLizardRow): JadeLizardForm {
  return r.accountForm === "defined" && r.defined !== null ? r.defined : r.classic;
}

function formName(r: JadeLizardRow, f: JadeLizardForm): JadeLizardFormName {
  return f.putLong === null ? "classic" : "defined";
}

/** One contract's capital: the put-spread form holds its max loss; the cash-secured form the put's
 *  cash net of the credit plus the call width (the broker's IRA hold). A list from before that
 *  figure falls back to the strike x 100. */
export function capital(r: JadeLizardRow, f: JadeLizardForm): number {
  if (f.putLong !== null) return f.maxLoss;
  return f.cashRequired ?? r.accountBp ?? f.cashSecured ?? f.maxLoss;
}

/** Credit over capital, simple, not annualized. */
export function returnOnCapital(r: JadeLizardRow, f: JadeLizardForm): number | null {
  const c = capital(r, f);
  return c > 0 ? (f.credit * 100) / c : null;
}

/** The account needs the put-spread form and the chain has none within the cap: no form fits. */
export function tooLarge(r: JadeLizardRow): boolean {
  return r.accountForm === "defined" && r.defined === null;
}

export interface LizardFilters {
  form: FormFilter;
  allSizes: boolean;
  allEarnings: boolean;
  allTrades: boolean;
  q: string;
  /** The least the credit may clear the call width by, per share; 0 is off. */
  cushion?: number;
}

/** The cushions the filter offers, per share: what a fill may slip before the call side carries risk. */
export const CUSHIONS = [0.05, 0.1] as const;

export function applyFilters(all: JadeLizardRow[], f: LizardFilters) {
  const hidden = { form: 0, tooLarge: 0, inTrade: 0, thin: 0, cushion: 0, unmatched: 0 };
  const cushion = f.cushion ?? 0;
  const shown: JadeLizardRow[] = [];
  for (const r of all) {
    // Each hidden row counted once, under the first filter that hides it.
    const offForm =
      f.form === "defined" ? r.defined === null || r.accountForm === "classic" : f.form === "classic" ? r.accountForm === "defined" : false;
    if (offForm) hidden.form++;
    else if (!f.allSizes && tooLarge(r)) hidden.tooLarge++;
    else if (!f.allEarnings && r.earnings === "in-trade") hidden.inTrade++;
    else if (!f.allTrades && shownForm(r).passes === false) hidden.thin++;
    else if (cushion > 0 && shownForm(r).credit - shownForm(r).callWidth < cushion - 1e-9) hidden.cushion++;
    else if (f.q !== "" && !r.symbol.includes(f.q)) hidden.unmatched++;
    else shown.push(r);
  }
  return { shown, hidden };
}

function money(v: number): string {
  return `$${v.toLocaleString("en-US", { maximumFractionDigits: 0 })}`;
}

function pct(v: number | null): string {
  return v === null ? "—" : `${(v * 100).toFixed(v < 0.1 ? 1 : 0)}%`;
}

function legsText(f: JadeLizardForm, put: number): string {
  const p = f.putLong === null ? `put ${put}P` : `put spread ${put}/${f.putLong}P`;
  return `${p} · call ${f.callShort}/${f.callLong}C`;
}

/** The figures of one form, as label/value pairs: the lightbox and the card's after-lines read them. */
export function formFigures(r: JadeLizardRow, f: JadeLizardForm): [string, string][] {
  return [
    ["credit / call width", `${f.credit.toFixed(2)} / ${f.callWidth.toFixed(2)}`],
    ["put width", f.putWidth === null ? "—" : f.putWidth.toFixed(2)],
    ["max loss", money(f.maxLoss)],
    ["capital required", money(capital(r, f))],
    ["return on capital", pct(returnOnCapital(r, f))],
    ["breakeven low", f.breakevenLow.toFixed(2)],
    ["breakeven high", "none"],
  ];
}

function boxId(r: JadeLizardRow): string {
  return `jl-${r.symbol}`;
}

/** The chip that opens a row's other form: the put-spread form is the "put spread variant". */
export function variantLabel(r: JadeLizardRow, f: JadeLizardForm): string {
  return formName(r, f) === "defined" ? "Put spread variant" : "Cash-secured variant";
}

/** The form the card's chip opens: the one the card does not lead with. */
export function otherForm(r: JadeLizardRow): JadeLizardForm | null {
  return shownForm(r).putLong === null ? r.defined : r.classic;
}

export function lizardModel(
  r: JadeLizardRow,
  account: string | null,
  open: ((id: string) => void) | null,
  lead?: JadeLizardForm,
  showWindow = true,
): TradeCardModel {
  const f = lead ?? shownForm(r);
  const name = formName(r, f);
  const other = name === "classic" ? r.defined : r.classic;
  const unjudged = r.accountForm === null;
  return {
    key: boxId(r),
    symbol: r.symbol,
    symbolHref: chartHref(r.symbol, "1d"),
    spot: fmtGrouped(r.spot),
    shape: `${legsText(f, r.shortPut.strike)} · ${r.dte} d · ${dayMonth(r.expiry)}`,
    chips: (
      <>
        <span className={`chip ${name === "classic" ? "chip-ok" : "chip-hold"}`}>{FORM_LABEL[name]}</span>
        {unjudged ? (
          <WarnChip tone="plain" label="unmarked" title="No account sizing">
            No evaluation judged this row for an account, so both forms are shown: the cash-secured one here, the put spread behind the blue
            chip.
          </WarnChip>
        ) : (
          <WarnChip tone="plain" label={account ?? "account"} title="Sized to">
            {r.accountForm === "classic"
              ? "The cash-secured hold (the put's cash net of the credit, plus the call width) is within the buying power available."
              : "A margin account always takes the put-spread form; a cash account or IRA takes it when the cash-secured hold is more than the buying power available."}
          </WarnChip>
        )}
        {tooLarge(r) ? (
          <WarnChip label="too large" title="No form fits the account">
            The account takes the put-spread form (margin, or a cash-secured hold larger than the buying power) and no long put keeps it
            within the cap.
          </WarnChip>
        ) : null}
        {showWindow && r.window && r.window !== "30-45" ? (
          <WarnChip label={r.window} title={`${r.window} day monthly`}>
            No standard monthly fell 30-45 days out, so this is the latest monthly {r.window} days out.
          </WarnChip>
        ) : null}
        {f.passes === false ? (
          <WarnChip label="thin" title="Thin">
            The order fails the liquidity bars as one order: every leg two-sided with its open interest, and its cost to trade within the
            bars.
          </WarnChip>
        ) : null}
        {r.earnings === "in-trade" ? (
          <WarnChip label="earnings" title="Earnings in the trade">
            {earningsText({ ...r, earningsEstimated: null })}
          </WarnChip>
        ) : null}
        {r.leveraged ? (
          <WarnChip tone="plain" label={r.leveraged} title="Daily-reset fund">
            A daily-reset fund: it decays and gaps in ways its delta does not price.
          </WarnChip>
        ) : null}
      </>
    ),
    cash: f.credit * 100,
    side: [`max loss ${money(f.maxLoss)}`, `capital ${money(capital(r, f))}`],
    bar: null,
    hideBar: true,
    barTitle: "",
    label: `return on capital ${pct(returnOnCapital(r, f))} · breakeven ${f.breakevenLow.toFixed(2)}, none above`,
    open: { date: "proposed", price: `${f.credit.toFixed(2)} cr` },
    legs: f.legs.map((l) => ({
      buy: l.qty > 0,
      text: `1 ${r.expiry} ${l.strike}${l.right}`,
      quote: `${l.bid === null ? "—" : l.bid.toFixed(2)} / ${l.ask === null ? "—" : l.ask.toFixed(2)}`,
    })),
    after: unjudged && other ? [`put spread: ${legsText(other, r.shortPut.strike)} · max loss ${money(other.maxLoss)}`] : [],
    foot: [earningsText({ ...r, earningsEstimated: null }), fairText(null)],
    extra:
      open && other ? (
        <BoxOpenButton onOpen={() => open(boxId(r))}>
          {r.symbol} · {variantLabel(r, other)}
        </BoxOpenButton>
      ) : undefined,
  };
}

/** A form in the lightbox: the same card, its order as the chain, then its figures and leg quotes. */
export function FormBody({ r, f, account }: { r: JadeLizardRow; f: JadeLizardForm; account: string | null }) {
  return (
    <>
      <TradeCard m={lizardModel(r, account, null, f)} />
      <FormTable r={r} f={f} />
    </>
  );
}

function FormTable({ r, f }: { r: JadeLizardRow; f: JadeLizardForm }) {
  return (
    <table className="data-table" aria-label={`${r.symbol} ${FORM_LABEL[formName(r, f)]} form`}>
      <tbody>
        {formFigures(r, f).map(([k, v]) => (
          <tr key={k}>
            <th>{k}</th>
            <td className="num">{v}</td>
          </tr>
        ))}
        {f.legs.map((l) => (
          <tr key={`${l.strike}${l.right}${l.qty}`}>
            <th>{`${l.qty > 0 ? "buy" : "sell"} ${l.strike}${l.right}`}</th>
            <td className="num">{`${l.bid === null ? "—" : l.bid.toFixed(2)} / ${l.ask === null ? "—" : l.ask.toFixed(2)}`}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function lizardHelp(d: JadeLizardPayload | undefined): CardHelpContent {
  const dropped = Object.entries(d?.dropped ?? {});
  const cap = d?.rule.maxLoss ?? 350;
  return {
    title: "Where these come from",
    body: (
      <>
        <HelpWarn title="No tested edge">
          <p>Item 140 tested a jade lizard on SLV and it failed. These are trades the rule finds, not recommendations.</p>
        </HelpWarn>
        <HelpSection title="The rule">
          <p>
            A short put nearest 0.25 delta and a call spread one listed strike wide, the farthest whose total credit still covers the call
            width: no loss above. On the standard monthly 30–45 days out. The put-spread form adds the widest long put that keeps the max
            loss within {money(cap)}.
          </p>
        </HelpSection>
        <HelpSection title="Money">
          <p>
            Credits are per share at the working price, before fees. Max loss and capital are per contract: the cash-secured form holds the
            put&apos;s cash net of the credit plus the call width, the put-spread form its max loss. Return on capital is credit over
            capital, not annualized, and never a sort. The form follows the account: a margin account always takes the put spread; a cash
            account or IRA takes the cash-secured form when its hold is within the buying power available.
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

export function JadeLizardTab() {
  const { params, set, clear } = useParamState();
  const { data, isLoading, isError } = useJadeLizardList(params.get("day"));
  const [sort, setSort] = useSortChoice("jade-lizards", "symbol");
  const [view, setView] = useViewChoice("jade-lizards");
  const formParam = params.get("form");
  const form: FormFilter = formParam === "classic" || formParam === "defined" ? formParam : "both";
  const allEarnings = params.get("earnings") === "all";
  const allTrades = params.get("trade") === "all";
  const allSizes = params.get("size") === "all";
  const q = (params.get("q") ?? "").trim().toUpperCase();
  const cushionParam = Number(params.get("cushion"));
  const cushion = (CUSHIONS as readonly number[]).includes(cushionParam) ? cushionParam : 0;

  const all = data?.rows ?? [];
  const { shown, hidden } = applyFilters(all, { form, allSizes, allEarnings, allTrades, q, cushion });
  // One fallback window across every row is said once, at the top, not on each card.
  const windows = new Set(all.map((r) => r.window ?? "30-45"));
  const oneWindow = windows.size === 1 ? [...windows][0] : null;
  const sharedWindow = oneWindow !== null && oneWindow !== "30-45" ? oneWindow : null;
  const sorted = sortRows(
    shown,
    LIZARD_SORTS.find((s) => s.id === sort.id),
    sort.reversed,
  );
  const { page, setOffset, setLimit } = usePage(
    [data?.day, form, allSizes, allEarnings, allTrades, cushion, q, sort.id, sort.reversed],
    48,
  );
  const rows = sorted.slice(page.offset, page.offset + page.limit);
  const latest = data?.days[0] ?? null;
  const account = data?.account?.name ?? null;

  const boxes: ScreenerBox[] = sorted.map((r) => {
    // The lightbox opens on its first tab: the form the card's chip names, so the put spread variant
    // opens on the put spread.
    const both = [{ id: "classic", label: "cash-secured" }, ...(r.defined ? [{ id: "defined", label: "put spread" }] : [])];
    const first = otherForm(r)?.putLong != null ? "defined" : "classic";
    const tabs = [...both.filter((t) => t.id === first), ...both.filter((t) => t.id !== first)];
    return {
      id: boxId(r),
      kicker: "jade lizards ›",
      title: `${r.symbol} · both forms`,
      tabs,
      body: (tab) => <FormBody r={r} f={tab === "defined" && r.defined ? r.defined : r.classic} account={account} />,
    };
  });
  const box = useScreenerBoxes(boxes);

  const sortChanged = sort.id !== "symbol" || sort.reversed;
  const changed =
    (sortChanged ? 1 : 0) +
    (form !== "both" ? 1 : 0) +
    (allSizes ? 1 : 0) +
    (allEarnings ? 1 : 0) +
    (allTrades ? 1 : 0) +
    (cushion > 0 ? 1 : 0) +
    (q !== "" ? 1 : 0);
  const reset = () => {
    void setSort({ id: "symbol", reversed: false });
    clear(["form", "size", "earnings", "trade", "cushion", "q"]);
  };
  const sortLabel = LIZARD_SORTS.find((s) => s.id === sort.id)?.label ?? sort.id;
  const hiddenParts = [
    hidden.form > 0 ? `${hidden.form} other form` : "",
    hidden.tooLarge > 0 ? `${hidden.tooLarge} too large` : "",
    hidden.inTrade > 0 ? `${hidden.inTrade} earnings` : "",
    hidden.thin > 0 ? `${hidden.thin} thin` : "",
    hidden.cushion > 0 ? `${hidden.cushion} under ${cushion.toFixed(2)} cushion` : "",
    hidden.unmatched > 0 ? `${hidden.unmatched} not “${q}”` : "",
  ].filter(Boolean);
  const quoted = data?.chainTakenAt
    ? new Date(data.chainTakenAt).toLocaleTimeString("en-US", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit" })
    : null;
  const halfDay = (data?.dropped ?? {})["half-day session"];

  return (
    <ScreenerLayout>
      <Section concept="income" tag="income" question="Which lizards fit the account with no upside risk?">
        <ScreenerCard
          title="jade lizards"
          help={lizardHelp(data)}
          flag="no tested edge"
          extra={
            data ? <SessionSelect days={data.days} day={data.day} latest={latest} label="Session" onChange={(d) => set("day", d)} /> : null
          }
          view={{ value: view, onChange: setView }}
          filter={{
            changed,
            parts: [
              form === "both" ? "both forms" : FORM_LABEL[form],
              `by ${sortLabel}${sort.reversed ? ", reversed" : ""}`,
              account ? `sized to ${account}` : "unmarked",
              ...(quoted ? [`quoted ${quoted} ET`] : []),
              ...(hiddenParts.length > 0 ? [`hidden: ${hiddenParts.join(" · ")}`] : []),
            ],
            note: `${shown.length} of ${all.length}`,
            onReset: reset,
            panel: (
              <>
                <FilterGroup title="form">
                  <PanelChoice
                    label="Form"
                    value={form}
                    options={[
                      { id: "both", label: "both" },
                      { id: "classic", label: "cash-secured" },
                      { id: "defined", label: "put spread" },
                    ]}
                    onChange={(s) => set("form", s === "both" ? null : s)}
                  />
                </FilterGroup>
                <FilterGroup title="filters">
                  <FilterSwitch
                    label="Fits the account"
                    description="Hide a name whose cash-secured put is too large for the buying power available and that has no put-spread form within the cap. Unjudged rows stay shown."
                    on={!allSizes}
                    onChange={(on) => set("size", on ? null : "all")}
                  />
                  <FilterSwitch
                    label="No earnings in the trade"
                    description="Hide names with an announcement between today and expiry. An unknown date stays shown, marked unknown."
                    on={!allEarnings}
                    onChange={(on) => set("earnings", on ? null : "all")}
                  />
                  <FilterSwitch
                    label="Liquid trade"
                    description="Hide a trade that fails the leg bars as one order."
                    on={!allTrades}
                    onChange={(on) => set("trade", on ? null : "all")}
                  />
                </FilterGroup>
                <FilterGroup title="credit cushion">
                  <PanelChoice
                    label="Credit over the call width"
                    value={cushion === 0 ? "any" : cushion.toFixed(2)}
                    options={[{ id: "any", label: "any" }, ...CUSHIONS.map((c) => ({ id: c.toFixed(2), label: `≥ ${c.toFixed(2)}` }))]}
                    onChange={(s) => set("cushion", s === "any" ? null : s)}
                  />
                </FilterGroup>
                <SortSection sorts={LIZARD_SORTS} choice={sort} fallback="symbol" onChange={setSort} />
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
                  An early-close session builds no lizard rows: half days are not traded. Pick the last full session.
                </WarnChip>
              ) : null}
            </div>
          ) : null}
          {isError && <p className="muted">Could not read the list.</p>}
          {isLoading && <CardWait shape="table" rows={8} />}
          {data && data.day === null && <p className="muted">No list built yet: it is built at 15:10 ET on a trading day.</p>}
          {data && data.day !== null && !data.built && (
            <p className="muted">No jade lizard list for this session: it was built before the list existed.</p>
          )}
          <TradeCards models={rows.map((r) => lizardModel(r, account, box.open, undefined, sharedWindow === null))} />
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

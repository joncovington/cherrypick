import { useRef, useState } from "react";
import type { ManageBpLevel, ManageCandidate, ManageCandidates, ManageTimeSpreads, TimeSpreadStructure } from "@console/shared";
import { WarnChip } from "../../components/WarnChip";
import { Card } from "../../components/DataTable";
import { PremiumSlider, defaultFloor, useMinPremium } from "../../components/PremiumSlider";
import {
  FilterGroup,
  FilterSortButton,
  FilterSortPanel,
  FilterSummary,
  FilterSwitch,
  SortSection,
  sortRows,
  useSortChoice,
  type SortChoice,
  type SortOption,
} from "../../components/FilterSort";
import { writePref } from "../../lib/prefs";
import { ListViewContext } from "../../components/ViewSwitch";
import { fmtMoney, fmtFrac } from "../../lib/format";
import { TimeSpreadsBody, timeSpreadsHelp } from "./TimeSpreadsCard";
import { HelpSection, HelpWarn, type CardHelpContent } from "../../components/CardHelp";
import { TradeCards, candidateModel } from "./TradeCard";
import { GuideLink } from "../../components/GuideLink";

/**
 * Income trades from our own universe, sized to the account (packages/manage `candidates.py`): the
 * ones that fit, with their quantity and the cap the next unit would break, and the ones that do not,
 * with the cap that stopped them and the narrowed version where one fits. Every figure is the
 * package's, in its order: by symbol from 2026-10-22, since no structure has a tested edge and a
 * ranking would read as one. Each spread shows its odds (chance of a loss, of the max loss, the
 * break-even, what getting in costs), the reward-against-risk read the studies left the user with.
 * Money follows the suite layout: a credit received is +, whole-position dollars,
 * the one per-share figure is the net price and says so. Priced at mid from the income reading's afternoon
 * quotes, and the card says to re-quote before sending.
 */

const KIND: Record<string, string> = {
  short_put: "short put",
  put_spread: "put credit spread",
  call_spread: "call credit spread",
  covered_call: "covered call",
};

const BASIS: Record<string, string> = {
  cash: "a cash account or IRA (puts cash-secured)",
  margin: "a margin account (Reg T)",
  portfolio_margin: "portfolio margin (buying power not modelled)",
};

/** A cap from the evaluation's ruleset as the caption states it (` 25%`), or nothing where the
 *  evaluation embeds no ruleset: a caption naming a number the account is not held to is worse than
 *  one naming none. */
function capPct(v: number | null | undefined): string {
  return v === null || v === undefined ? "" : ` ${Math.round(v * 1000) / 10}%`;
}

/** The shapes with their own per-trade cap, after the shared one: " (debit spread 1%)". */
function shapeCaps(caps: ManageCandidates["caps"] | undefined): string {
  const own = Object.entries(caps?.riskByShape ?? {}).map(([shape, share]) => `${shape}${capPct(share)}`);
  return own.length === 0 ? "" : ` (${own.join(", ")})`;
}

/** The underlying, badged when it is a declared daily-reset fund (the Screeners tabs' own badge). */
function Name({ c, chipsOnly = false }: { c: ManageCandidate; chipsOnly?: boolean }) {
  return (
    <>
      {chipsOnly ? null : c.underlying}
      {c.leveraged ? (
        <span className="chip" title="A daily-reset fund: it decays and gaps in ways its delta does not price">
          {c.leveraged}
        </span>
      ) : null}
      {c.heldSameExpiry ? (
        <span
          className="chip"
          title="The account already holds an option on this name with this expiry: they settle together, and an opposite side makes one structure (a strangle, an iron fly) no rule judged"
        >
          held · same expiry
        </span>
      ) : null}
      {c.earningsUnknown ? (
        <span
          className="chip chip-warn"
          title="No earnings date was found for this name, so nothing checked that a report falls outside the trade. Check before sending."
        >
          earnings unknown
        </span>
      ) : null}
    </>
  );
}

function legs(c: ManageCandidate): string {
  return c.legs.map((l) => `${l.quantity > 0 ? "+" : "−"}${l.strike}${l.right}`).join(" / ");
}

function price(v: number | null): string {
  return v === null ? "—" : `${Math.abs(v).toFixed(2)} ${v >= 0 ? "cr" : "db"}`;
}

/**
 * The per-share net price the cash column is: one unit's cash over the 100 multiplier, to the
 * places it takes (`0.095 cr` beside `+$9.50`). Manage rounds `credit` to the cent but writes `cash`
 * from the unrounded mid, so a half-cent mid once read "0.10 cr" beside "+$9.50". Falls back to the
 * credit where a row carries no cash.
 */
export function netPrice(c: ManageCandidate): string {
  const cash = c.perUnit.cash;
  if (cash === null) return price(c.perUnit.credit);
  const v = cash / 100;
  const three = Math.abs(v).toFixed(3);
  return `${three.endsWith("0") ? Math.abs(v).toFixed(2) : three} ${v >= 0 ? "cr" : "db"}`;
}

function times(n: number, v: number | null): number | null {
  return v === null ? null : n * v;
}

/** The loss the per-trade cap was applied to: a short put's stress loss, a spread's max loss (the
 *  package records it as both). A covered call's risk is the shares already held. */
function risk(c: ManageCandidate, n: number): string {
  return c.kind === "covered_call" ? "covered" : fmtMoney(times(n, c.perUnit.stressLoss));
}

/** What an alternative row is. A spread fitted from a spread is narrower (manage offers one only when
 *  it is, from 2026-10-22); one fitted from a short put is that put with a long bought under it. */
function narrowed(c: ManageCandidate): string | null {
  if (!c.alternativeTo) return null;
  if (c.alternativeTo === c.kind) return "narrowed to fit";
  if (c.alternativeTo === "short_put") return "the short put, with a long bought under it to fit";
  return `fitted from the ${KIND[c.alternativeTo] ?? c.alternativeTo}`;
}

function width(c: ManageCandidate): number | null {
  return c.legs.length === 2 ? Math.abs(c.legs[0]!.strike - c.legs[1]!.strike) : null;
}

/** The verb for a too-big row's alternative, from the two structures' own strikes: an evaluation
 *  written before manage stopped offering them could carry a WIDER spread as "the version that fits". */
function altVerb(c: ManageCandidate, alt: ManageCandidate): string {
  if (c.kind === "short_put") return "as a spread";
  const a = width(alt);
  const b = width(c);
  return a !== null && b !== null && a > b ? "widened to" : "narrowed to";
}

/** A row's per-trade cap in dollars, from the share it was sized under. */
type CapFor = (own: number | null | undefined) => number | null;

/** The trades that fit, each as a position-style card (2026-11-06: they were a table's rows). */
function FitCards({ rows, capFor }: { rows: ManageCandidate[]; capFor: CapFor }) {
  return (
    <TradeCards
      models={rows.map((c) =>
        candidateModel(
          c,
          capFor(c.riskCapPct),
          <>
            <span className="chip chip-ok" title={`contracts that fit; the next stops at ${c.binding ?? "max contracts"}`}>
              fits ×{c.units}
            </span>
            <Name c={c} chipsOnly />
          </>,
          { price: netPrice(c), narrowed: narrowed(c) },
        ),
      )}
    />
  );
}

const BP_CHIP: Record<ManageBpLevel, string> = { ok: "chip chip-ok", over: "chip chip-warn", far_over: "chip chip-bad" };

const BP_WORD: Record<ManageBpLevel, string> = { ok: "under the cap", over: "over the cap", far_over: "far over the cap" };

/** What the waiting list is and how its chips are graded. */
function waitingWords(c: ManageCandidates): string {
  if (c.stressHold)
    return "the account is over its stress limit, so every new idea is held back until the loss is back inside. Each is sized as if there were room, and its chip is the stress loss with it added. Let trades expire or close some to make the room. Hedges and delta ideas are not held.";
  const warn = c.bpWarnOver === null ? "" : ` (amber within ${fmtFrac(c.bpWarnOver, 0)} of it, red past that)`;
  return `buying power used ${fmtFrac(c.bpUsedPct, 0)} · cap ${fmtFrac(c.bpCapPct, 0)} at today's VIX${warn}. Each is sized as if the book had room; the chip is where taking it today would leave you. They are stopped only by buying power, the theta ceiling or the expiry's concentration. Close positions to make the room, or take one knowing it runs the book past its cap.`;
}

/** Trades stopped only by how full the book is, sized as if there were room. The chip is where
 *  taking one TODAY would leave buying power against the VIX-scaled cap, graded by the package. */
function WaitingCards({ c, capFor, captions }: { c: ManageCandidates; capFor: CapFor; captions: boolean }) {
  if (c.waiting.length === 0) return null;
  return (
    <>
      {captions ? (
        <>
          <div className="card-subhead">
            {c.stressHold
              ? `waiting for the stress limit: ${c.waitingTotal} held back until the stress is back inside`
              : `waiting for room: ${c.waitingTotal} stopped only by buying power, the theta ceiling or the expiry's concentration`}
          </div>
          <p className="muted pf-caption" style={{ marginTop: 0 }}>
            {waitingWords(c)}
          </p>
        </>
      ) : (
        <h4 className="pa-cols">{c.stressHold ? "Waiting for the stress limit" : "Waiting for room"}</h4>
      )}
      <TradeCards
        models={c.waiting.map((w) => {
          const room = w.ifRoom;
          const level = room?.bpLevel ?? null;
          return candidateModel(
            w,
            capFor(w.riskCapPct),
            <>
              {c.stressHold && w.stressAfterPct != null ? (
                <span className="chip chip-warn" title="the account's stress loss, as a share of net liq, with this trade added">
                  stress after {fmtFrac(Math.max(0, -w.stressAfterPct), 1)}
                </span>
              ) : null}
              {/* Over the stress limit that is what it waits on: buying power is said only where it is over too. */}
              {level && !(c.stressHold && level === "ok") ? (
                <span className={BP_CHIP[level]} title={`buying power after taking it today: ${BP_WORD[level]}`}>
                  buying power after {fmtFrac(room?.bpAfterPct ?? null, 0)}
                </span>
              ) : null}
              {room?.thetaOver ? (
                <span
                  className="chip chip-warn"
                  title={`book theta after it ${fmtFrac(room.thetaAfterPct, 2)} of net liq, over the ${fmtFrac(room.thetaCeilingPct, 1)} ceiling`}
                >
                  θ over
                </span>
              ) : null}
              <Name c={w} chipsOnly />
            </>,
            {
              price: netPrice(w),
              narrowed: narrowed(w),
              units: room?.units ?? 0,
              binding: room?.binding ?? null,
              waiting: c.stressHold ? "the stress limit" : "room",
            },
          );
        })}
      />
      {c.waitingTotal > c.waiting.length && (
        <p className="muted pf-caption">
          the first {c.waiting.length} of {c.waitingTotal} waiting, by symbol
        </p>
      )}
    </>
  );
}

function TooBig({ rows, total }: { rows: ManageCandidate[]; total: number }) {
  // A row waiting for room is in the table above; this list keeps what a cap on the trade itself stops.
  const own = rows.filter((r) => r.ifRoom === null);
  if (own.length === 0) return null;
  return (
    <details className="pf-too-big">
      <summary>
        {own.length === rows.length
          ? `${total} that do not fit at even one contract${total > rows.length ? ` (the first ${rows.length} by symbol shown)` : ""}`
          : `${own.length} more stopped by a cap on the trade itself${total > rows.length ? " (of the first shown by symbol)" : ""}`}
      </summary>
      <ul>
        {own.map((c, i) => (
          <li key={`${c.underlying}-${c.kind}-${i}`}>
            <strong>
              <Name c={c} />
            </strong>{" "}
            {KIND[c.kind] ?? c.kind} {legs(c)} · stopped by <em>{c.binding ?? "—"}</em>
            <span className="muted">
              {" "}
              (one ties up {fmtMoney(c.perUnit.buyingPower)}, risks {risk(c, 1)})
            </span>
            {c.alternative && (
              <span>
                {" "}
                → {altVerb(c, c.alternative)} {legs(c.alternative)}:{" "}
                {c.alternative.units > 0 ? `fits ${c.alternative.units}` : `still stopped by ${c.alternative.binding ?? "—"}`}
              </span>
            )}
          </li>
        ))}
      </ul>
    </details>
  );
}

/** The checkbox that swaps in manage's ex-earnings list: the same candidates sized as if the earnings
 *  trades' buying power were already free. Shown only where manage wrote one; a refused one is
 *  disabled with manage's reason. */
function ExEarningsToggle({ c, on, set }: { c: ManageCandidates; on: boolean; set: (v: boolean) => void }) {
  const ex = c.exEarnings;
  if (!ex) return null;
  const title = ex.list
    ? `size as if the buying power of ${ex.trades.join(", ")} (${fmtMoney(ex.dollars)}, each one's defined-risk max loss) were free: they close after the call. Their theta and delta still count.`
    : (ex.error ?? "no ex-earnings list");
  return (
    <label className="muted lbl" title={title}>
      <input type="checkbox" checked={on && ex.list !== null} disabled={ex.list === null} onChange={(e) => set(e.target.checked)} /> ex
      earnings buying power
    </label>
  );
}

/** A candidate at or over the premium floor: one contract's credit, the cash column's per-unit figure.
 *  An unpriced one has nothing to compare, so it stays, as on the Screeners lists. */
const premiumOk = (floor: number) => (r: ManageCandidate) => floor === 0 || r.perUnit.cash === null || r.perUnit.cash >= floor;

/** The income list as shown: the whole book's or manage's ex-earnings one, cut to the premium floor.
 *  The totals are manage's and count past the rows it wrote, so a cut list states only what it shows. */
function useIncomeList(whole: ManageCandidates | null) {
  const [exOn, setExOn] = useState(false);
  const minPremium = useMinPremium("live-income");
  if (!whole) return null;
  const listed = exOn && whole.exEarnings?.list ? whole.exEarnings.list : whole;
  const ok = premiumOk(minPremium);
  const cut = (rows: ManageCandidate[]) => rows.filter(ok);
  const c: ManageCandidates =
    minPremium === 0
      ? listed
      : {
          ...listed,
          fits: cut(listed.fits),
          fitsTotal: cut(listed.fits).length,
          waiting: cut(listed.waiting),
          waitingTotal: cut(listed.waiting).length,
          tooBig: cut(listed.tooBig),
          tooBigTotal: cut(listed.tooBig).length,
        };
  const hidden = listed.fits.length + listed.waiting.length + listed.tooBig.length - c.fits.length - c.waiting.length - c.tooBig.length;
  return { whole, listed, c, hidden, exOn, setExOn, minPremium };
}

type IncomeList = NonNullable<ReturnType<typeof useIncomeList>>;

function IncomeControls({ l }: { l: IncomeList }) {
  return (
    <>
      <PremiumSlider
        list="live-income"
        value={l.minPremium}
        title="Hide a trade whose credit for one contract is under this. An unpriced one stays shown. Remembered for next time."
        hidden={l.hidden}
      />
      <ExEarningsToggle c={l.whole} on={l.exOn} set={l.setExOn} />
    </>
  );
}

/** The per-trade cap in dollars: the share the row was sized under (`own`), else the ruleset's shared
 *  one, of net liq, where both are known. */
export function perTradeCap(caps: ManageCandidates["caps"] | undefined, netLiq: number | null, own?: number | null): number | null {
  const share = own ?? caps?.perTradeRiskPct ?? null;
  return share === null || netLiq === null ? null : share * netLiq;
}

/** The income list. `captions` false where the card's ? holds the explanation (`incomeHelp`); the
 *  ex-earnings line still shows, since it says what today's list is. */
function IncomeBody({ l, netLiq, captions = true }: { l: IncomeList; netLiq: number | null; captions?: boolean }) {
  const { c, listed, whole } = l;
  const ex = whole.exEarnings;
  const excluded = Object.entries(c.excluded)
    .map(([why, n]) => `${n} ${why}`)
    .join(", ");
  return (
    <>
      {c.error ? (
        <p className="muted">{c.error}</p>
      ) : (
        <>
          {captions ? (
            <>
              <p className="muted pf-caption" style={{ marginTop: 0 }}>
                from our own universe ({c.names ?? "—"} tradable names) on the cycle monthly, priced at mid from the{" "}
                {c.sourceSession ?? "—"} afternoon quotes: re-quote before sending · sized for{" "}
                {BASIS[c.accountBasis ?? ""] ?? "an account of unknown kind"}
                {excluded ? ` · left out: ${excluded}` : ""}
                {listed !== whole && ex
                  ? ` · ex earnings: ${fmtMoney(ex.dollars)} of buying power treated as free (${ex.trades.join(", ")})`
                  : ""}
              </p>
              <p className="muted pf-caption" style={{ marginTop: 0 }}>
                <strong>No tested edge.</strong> The 2026-10 credit-spread studies found no short strike, direction signal or exit that
                earns after costs; a put spread short near 0.20 delta, long near 0.10, held to expiry was the least bad, and closing at half
                the credit did worse than holding. Listed by symbol, never ranked. Call spreads are off: short delta comes from the hedge
                when the book needs it.
              </p>
            </>
          ) : listed !== whole && ex ? (
            <p className="muted pf-caption" style={{ marginTop: 0 }}>
              ex earnings: {fmtMoney(ex.dollars)} of buying power treated as free ({ex.trades.join(", ")})
            </p>
          ) : null}
          {c.fits.length > 0 ? (
            <FitCards rows={c.fits} capFor={(own) => perTradeCap(c.caps, netLiq, own)} />
          ) : (
            <p className="muted">
              {c.stressHold
                ? `held back: the account is over its stress limit${c.waitingTotal > 0 ? `, and ${c.waitingTotal} ${c.waitingTotal === 1 ? "waits" : "wait"} on it below` : ""}`
                : c.waitingTotal > 0
                  ? `nothing fits today: ${c.waitingTotal} ${c.waitingTotal === 1 ? "is" : "are"} waiting for room below`
                  : "nothing fits today: every candidate is stopped by a cap below"}
            </p>
          )}
          {c.fitsTotal > c.fits.length && (
            <p className="muted pf-caption">
              the first {c.fits.length} of {c.fitsTotal} that fit, by symbol
            </p>
          )}
          <WaitingCards c={c} capFor={(own) => perTradeCap(c.caps, netLiq, own)} captions={captions} />
          <TooBig rows={c.tooBig} total={c.tooBigTotal} />
        </>
      )}
      {captions ? (
        <p className="muted pf-caption">
          caps: one trade's risk{capPct(c.caps?.perTradeRiskPct)} of net liq{shapeCaps(c.caps)} · a short put's strike
          {capPct(c.caps?.notionalPerNamePct)} of net liq ({c.accountBasis === "cash" ? "cash" : "margin"}) · buying power under the VIX cap
          · delta in band · theta under its ceiling · no name over{capPct(c.caps?.maxNameThetaShare) || " its share"} of the theta the
          account may carry. Retail heuristics, modelled at mid: nothing here is placed.
        </p>
      ) : null}
    </>
  );
}

export function IncomeCard({ c: whole, netLiq = null }: { c: ManageCandidates | null; netLiq?: number | null }) {
  const l = useIncomeList(whole);
  if (!l) return null;
  return (
    <Card title="income trades, sized to the account" controls={<IncomeControls l={l} />}>
      <IncomeBody l={l} netLiq={netLiq} />
    </Card>
  );
}

/**
 * Adding trades (2026-11-06): the income candidates and the time spreads in one card, a tab each,
 * every trade that fits a row that opens its card in place. The income tab keeps its premium floor
 * and ex-earnings toggle.
 */
export function AddingTradesCard({ c, t, netLiq }: { c: ManageCandidates | null; t: ManageTimeSpreads | null; netLiq: number | null }) {
  const l = useIncomeList(c);
  // It opens on income whenever there is an income list (2026-11-06: the user's choice).
  const [tab, setTab] = useState<"income" | "spreads">(c ? "income" : "spreads");
  const [incomeSort, setIncomeSort] = useSortChoice("adding-income", "symbol");
  const [spreadSort, setSpreadSort] = useSortChoice("adding-spreads", "ratio");
  const [panel, setPanel] = useState(false);
  const anchor = useRef<HTMLButtonElement>(null);
  if (!c && !t) return null;
  const onIncome = tab === "income" && l !== null;
  const income = onIncome && l ? sortedIncome(l, incomeSort) : null;
  const spreads = !onIncome && t ? sortedSpreads(t, spreadSort) : null;
  const floorDefault = defaultFloor("live-income");
  const changed =
    onIncome && l
      ? (incomeSort.id !== "symbol" || incomeSort.reversed ? 1 : 0) + (l.minPremium !== floorDefault ? 1 : 0) + (l.exOn ? 1 : 0)
      : spreadSort.id !== "ratio" || spreadSort.reversed
        ? 1
        : 0;
  const reset = () => {
    if (onIncome && l) {
      setIncomeSort({ id: "symbol", reversed: false });
      void writePref("minPremium.live-income", undefined);
      l.setExOn(false);
    } else setSpreadSort({ id: "ratio", reversed: false });
  };
  const sortWords = (sorts: Array<{ id: string; label: string }>, ch: SortChoice) =>
    `by ${sorts.find((s) => s.id === ch.id)?.label ?? ch.id}${ch.reversed ? ", reversed" : ""}`;
  const btn = (id: "income" | "spreads", label: string, n: number | null) => (
    <button type="button" className={tab === id ? "mode-btn active" : "mode-btn"} aria-pressed={tab === id} onClick={() => setTab(id)}>
      {label}
      {n !== null ? ` ${n}` : ""}
    </button>
  );
  return (
    <Card
      title="Adding trades"
      collapseKey="adding trades"
      className="pa-add"
      help={onIncome && l ? incomeHelp(l.c) : t ? timeSpreadsHelp(t) : undefined}
      flag="no tested edge"
      warnings={
        c?.stressHold || t?.stressHold ? (
          <WarnChip label="over stress limit" title="New ideas are held back">
            The account&apos;s stress loss is over its limit, so no income trade or time spread is sized until it is back inside. Hedges and
            delta ideas are not held, and nothing you hold is closed.
          </WarnChip>
        ) : undefined
      }
    >
      <div className="pos-controls">
        <span className="mode-toggle" role="group" aria-label="list">
          {c ? btn("income", "income", l ? l.c.fits.length + l.c.waiting.length : null) : null}
          {t ? btn("spreads", "time spreads", t.fits.length) : null}
        </span>
        <span className="pos-tools">
          <FilterSortButton changed={changed} open={panel} onOpen={() => setPanel(!panel)} anchor={anchor} />
        </span>
      </div>
      <ListViewContext.Provider value="rows">
        {onIncome && l && income ? (
          <>
            <FilterSummary
              parts={[
                l.minPremium === 0 ? "any premium" : `≥ $${l.minPremium.toLocaleString()}`,
                sortWords(INCOME_SORTS, incomeSort),
                ...(l.exOn ? ["ex earnings"] : []),
              ]}
              note={l.hidden > 0 ? `${l.hidden} hidden by the floor` : "none hidden"}
              changed={changed}
              onOpen={() => setPanel(true)}
              onReset={reset}
            />
            <IncomeBody l={income} netLiq={netLiq} captions={false} />
          </>
        ) : spreads ? (
          <>
            <FilterSummary parts={[sortWords(SPREAD_SORTS, spreadSort)]} changed={changed} onOpen={() => setPanel(true)} onReset={reset} />
            <TimeSpreadsBody t={spreads} capFor={(own) => perTradeCap(c?.caps, netLiq, own)} captions={false} />
          </>
        ) : null}
      </ListViewContext.Provider>
      <FilterSortPanel open={panel} onClose={() => setPanel(false)} onReset={reset} anchor={anchor}>
        {onIncome && l ? (
          <>
            <SortSection sorts={INCOME_SORTS} choice={incomeSort} fallback="symbol" onChange={setIncomeSort} />
            <FilterGroup title="premium floor" note="one contract's credit">
              <PremiumSlider
                list="live-income"
                value={l.minPremium}
                title="Hide a trade whose credit for one contract is under this. An unpriced one stays shown. Remembered for next time."
                hidden={l.hidden}
              />
            </FilterGroup>
            {l.whole.exEarnings ? (
              <FilterGroup title="buying power">
                <FilterSwitch
                  label="Ex earnings buying power"
                  description="Size as if the earnings trades' buying power were already free: they close after the call."
                  on={l.exOn && l.whole.exEarnings.list !== null}
                  disabled={l.whole.exEarnings.list === null}
                  title={l.whole.exEarnings.list ? undefined : (l.whole.exEarnings.error ?? "no ex-earnings list")}
                  onChange={l.setExOn}
                />
              </FilterGroup>
            ) : null}
          </>
        ) : (
          <SortSection sorts={SPREAD_SORTS} choice={spreadSort} fallback="ratio" onChange={setSpreadSort} />
        )}
      </FilterSortPanel>
    </Card>
  );
}

/** A candidate's size: what fits today, or what it would take once there is room. */
function sizeOf(c: ManageCandidate): number {
  return c.units > 0 ? c.units : (c.ifRoom?.units ?? 0);
}

/** The income sorts: size, timing and fit, never credit or yield (no tested edge). */
export const INCOME_SORTS: SortOption<ManageCandidate>[] = [
  { id: "symbol", label: "symbol", hint: "A to Z", key: (c) => c.underlying },
  { id: "expiry", label: "expiry", hint: "soonest first", key: (c) => c.dte },
  {
    id: "maxloss",
    label: "max loss",
    hint: "largest risk first",
    key: (c) => (c.kind === "covered_call" || c.perUnit.stressLoss === null ? null : -Math.abs(c.perUnit.stressLoss) * sizeOf(c)),
  },
  { id: "delta", label: "delta it adds", hint: "most first", key: (c) => (c.perUnit.bwd === null ? null : -c.perUnit.bwd * sizeOf(c)) },
  { id: "bpafter", label: "buying power after", hint: "least first (waiting trades)", key: (c) => c.ifRoom?.bpAfterPct ?? null },
];

/** The time-spread sorts; the scan's own order (the front/back IV ratio, untested) is the default. */
export const SPREAD_SORTS: SortOption<TimeSpreadStructure>[] = [
  { id: "ratio", label: "IV ratio (untested)", hint: "the scan's order", key: () => 0 },
  { id: "symbol", label: "symbol", hint: "A to Z", key: (s) => s.underlying },
  { id: "front", label: "front expiry", hint: "soonest first", key: (s) => s.front },
  { id: "debit", label: "debit", hint: "smallest first", key: (s) => s.debitMid },
  {
    id: "maxloss",
    label: "max loss",
    hint: "largest risk first",
    key: (s) => (s.maxLoss === null ? null : -Math.abs(s.maxLoss) * (s.units ?? 1)),
  },
];

function sortedIncome(l: IncomeList, ch: SortChoice): IncomeList {
  const opt = INCOME_SORTS.find((s) => s.id === ch.id);
  return { ...l, c: { ...l.c, fits: sortRows(l.c.fits, opt, ch.reversed), waiting: sortRows(l.c.waiting, opt, ch.reversed) } };
}

function sortedSpreads(t: ManageTimeSpreads, ch: SortChoice): ManageTimeSpreads {
  const opt = SPREAD_SORTS.find((s) => s.id === ch.id);
  return { ...t, fits: sortRows(t.fits, opt, ch.reversed) };
}

function capitalised(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** The income list's explanation, behind the adding-trades card's ? on its income tab. */
export function incomeHelp(c: ManageCandidates): CardHelpContent {
  const left = Object.entries(c.excluded).map(([why, n]) => `${n} ${why}`);
  return {
    title: "Where these trades come from",
    body: (
      <>
        <HelpWarn title="No tested edge">
          <p>
            The 2026-10 credit-spread studies found no short strike, direction signal or exit that earns after costs. A put spread short
            near 0.20 delta, long near 0.10, held to expiry was the least bad, and closing at half the credit did worse than holding.
          </p>
        </HelpWarn>
        <HelpSection title="Where they come from">
          <p>
            Our own universe ({c.names ?? "—"} tradable names) on the cycle monthly, priced at mid from the {c.sourceSession ?? "—"}{" "}
            afternoon quotes. Re-quote before sending.
          </p>
        </HelpSection>
        <HelpSection title="Sized for">
          <p>{capitalised(BASIS[c.accountBasis ?? ""] ?? "an account of unknown kind")}.</p>
        </HelpSection>
        {left.length > 0 ? (
          <HelpSection title="Left out">
            <ul>
              {left.map((x) => (
                <li key={x}>{x}</li>
              ))}
            </ul>
          </HelpSection>
        ) : null}
        <HelpSection title="Caps">
          <p>
            One trade's risk{capPct(c.caps?.perTradeRiskPct)} of net liq{shapeCaps(c.caps)}, a short put's strike
            {capPct(c.caps?.notionalPerNamePct)} of net liq, buying power under the VIX cap, delta in band, theta under its ceiling, and no
            name over
            {capPct(c.caps?.maxNameThetaShare) || " its share"} of the theta the account may carry. Retail heuristics, modelled at mid:
            nothing here is placed.
          </p>
        </HelpSection>
        {c.waiting.length > 0 ? (
          <HelpSection title={c.stressHold ? "Waiting for the stress limit" : "Waiting for room"}>
            <p>{capitalised(waitingWords(c))}</p>
          </HelpSection>
        ) : null}
        <HelpSection title="How they are listed">
          <p>By symbol, never ranked. Call spreads are off: short delta comes from the hedge when the book needs it.</p>
        </HelpSection>
        <GuideLink to="/help/income-trades#step-2-selling-the-put" />
      </>
    ),
  };
}

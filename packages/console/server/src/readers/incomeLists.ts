/**
 * Our own short-put and covered-call lists: `packages/technicals` `income-lists` writes one file a
 * session (`technicals/income-lists/<session>.json`); this renames its rows and decides nothing. The
 * strike, delta, working price, return, liquidity verdict and earnings state are all the builder's.
 * A `*.trial.json` is never read.
 *
 * With no day asked for, a list refreshed during the day is shown while it is newer than every recorded one
 * (`listRefresh.ts`). Manage judges only the recorded lists, so a refreshed one carries no fit, no amount for
 * an account and no exit plan, whatever that day's evaluation holds.
 */
import path from "node:path";
import type {
  CreditSpreadPayload,
  CreditSpreadPrice,
  CreditSpreadRow,
  CreditSpreadSelectionPick,
  CreditSpreadShort,
  CreditSpreadSignal,
  CreditSpreadTerms,
  CreditSpreadWidth,
  DebitSpreadAccount,
  DebitSpreadLeg,
  DebitSpreadPayload,
  DebitSpreadRow,
  DebitSpreadTerms,
  DebitSpreadWidth,
  FairValueFields,
  IncomeEarnings,
  IncomeExDividend,
  IncomeList,
  IncomeListPayload,
  IncomeListRow,
  IncomeTradeTerms,
  JadeLizardForm,
  JadeLizardFormName,
  JadeLizardLeg,
  JadeLizardPayload,
  JadeLizardRow,
  JadeLizardTerms,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { num, str, obj as rec, readJsonObject as readJson } from "./db.js";
import { readEvalDoc } from "./evalDoc.js";
import { accountName } from "./accountName.js";
import { planAccount, readExitPlans, type PlanLookup } from "./exitPlans.js";
import { pickList, type ListClock } from "./listRefresh.js";

/** Now, on a calendar with no early close: what a caller that has read none gets. */
const CLOCK = (): ListClock => ({ now: Date.now(), earlyCloses: [] });

export const INCOME_LISTS: readonly IncomeList[] = ["short-puts", "covered-calls"];
const EARNINGS: readonly IncomeEarnings[] = ["in-trade", "clear", "unknown", "none"];
const EX_DIVIDEND: readonly IncomeExDividend[] = ["in-trade", "after", "past", "unknown"];

function bool(v: unknown): boolean | null {
  return typeof v === "boolean" ? v : null;
}

const FAIR_STATES: readonly string[] = ["valued", "not-applicable", "no-statements", "refused", "unbuilt", "unlisted"];

/** The six fair-value fields a version-3 row carries; null for a row from before them. */
function fairOf(r: Record<string, unknown>): FairValueFields | null {
  if (!("fair_state" in r)) return null;
  const state = str(r["fair_state"]);
  return {
    fairValue: num(r["fair_value"]),
    fairLow: num(r["fair_low"]),
    fairHigh: num(r["fair_high"]),
    fairGap: num(r["fair_gap"]),
    fairState: state !== null && FAIR_STATES.includes(state) ? (state as FairValueFields["fairState"]) : null,
    fairFlags: Array.isArray(r["fair_flags"]) ? r["fair_flags"].filter((f): f is string => typeof f === "string") : [],
  };
}

/** The trade after its opening fee, whole or not at all: a file from before version 6 has none. */
function tradeOf(v: unknown): IncomeTradeTerms | null {
  const t = rec(v);
  const [feeOpen, netCredit, maxProfit, breakeven, downFraction, downPrice, downNet, zeroNet] = [
    num(t["fee_open"]),
    num(t["net_credit"]),
    num(t["max_profit"]),
    num(t["breakeven"]),
    num(t["down_fraction"]),
    num(t["down_price"]),
    num(t["down_net"]),
    num(t["zero_net"]),
  ];
  if (feeOpen === null || netCredit === null || maxProfit === null || breakeven === null) return null;
  if (downFraction === null || downPrice === null || downNet === null || zeroNet === null) return null;
  return {
    feeOpen,
    netCredit,
    netReturn: num(t["net_return"]),
    maxProfit,
    breakeven,
    downFraction,
    downPrice,
    downNet,
    zeroNet,
    probPastStrike: num(t["prob_past_strike"]),
  };
}

function toRow(v: unknown, list: IncomeList, plans: PlanLookup): IncomeListRow | null {
  const r = rec(v);
  const symbol = str(r["symbol"]);
  const spot = num(r["spot"]);
  const strike = num(r["strike"]);
  const delta = num(r["delta"]);
  if (symbol === null || spot === null || strike === null || delta === null) return null;
  const earnings = str(r["earnings"]) as IncomeEarnings | null;
  return {
    symbol,
    type: str(r["type"]),
    spot,
    expiry: str(r["expiry"]) ?? "",
    dte: num(r["dte"]) ?? 0,
    window: str(r["window"]),
    strike,
    delta,
    iv: num(r["iv"]) ?? 0,
    bid: num(r["bid"]),
    ask: num(r["ask"]),
    mid: num(r["mid"]) ?? 0,
    working: num(r["working"]),
    premium: num(r["premium"]),
    returnFraction: num(r["return"]),
    annualFraction: num(r["annual"]),
    distanceFraction: num(r["distance"]) ?? 0,
    openInterest: num(r["open_interest"]),
    volume: num(r["volume"]),
    passes: bool(r["passes"]),
    quiet: bool(r["quiet"]),
    // An unknown spelling is unknown, never clear.
    earnings: earnings !== null && EARNINGS.includes(earnings) ? earnings : "unknown",
    earningsDate: str(r["earnings_date"]),
    earningsEstimated: bool(r["earnings_estimated"]),
    exDividendInTrade: bool(r["ex_dividend_in_trade"]),
    // A list built before the state existed has none: null, and the page reads the old flag.
    exDividend: EX_DIVIDEND.includes(str(r["ex_dividend"]) as IncomeExDividend) ? (str(r["ex_dividend"]) as IncomeExDividend) : null,
    exDividendDate: str(r["ex_dividend_date"]),
    leveraged: str(r["leveraged"]),
    fit: null, // joined from manage's evaluation in readIncomeList, with cashNeeded
    cashNeeded: null,
    trade: tradeOf(r["trade"]),
    exitPlan: plans(list, [str(r["option"])]),
    fair: fairOf(r),
  };
}

/** manage's account judgement of the Screeners trades for `day` (`candidates.screen_fit`), from that
 *  session's evaluation; null when there is none. The lists stay account-blind: the rule that decides
 *  a fit is manage's, and this only looks it up. */
function screenFit(config: ConsoleConfig, day: string) {
  const dir = config.paths.manageDir;
  const doc = dir ? readEvalDoc(dir, day) : null;
  const acct = rec(Array.isArray(doc?.["accounts"]) ? (doc!["accounts"] as unknown[])[0] : null);
  const cands = rec(rec(acct["portfolio"])["candidates"]);
  if (!("screen_fit" in cands)) return null;
  return {
    basis: { session: day, availableBp: num(cands["available_bp"]), basis: str(cands["account_basis"]), account: accountName(acct) },
    fit: rec(cands["screen_fit"]),
  };
}

function fitOf(list: IncomeList, row: IncomeListRow, fit: Record<string, unknown>): Pick<IncomeListRow, "fit" | "cashNeeded"> {
  const name = rec(fit[row.symbol]);
  if (list === "covered-calls") {
    const n = num(name["covered_call"]);
    return { fit: n === null ? null : n >= 1, cashNeeded: null };
  }
  // Keyed as manage writes a strike (`f"{strike:g}"`): 40 -> "40", 37.5 -> "37.5".
  const f = rec(rec(name["short_put"])[String(row.strike)]);
  return { fit: bool(f["fits"]), cashNeeded: num(f["bp"]) };
}

export function readIncomeList(
  config: ConsoleConfig,
  list: IncomeList,
  dayParam: string | null,
  clock: ListClock = CLOCK(),
): IncomeListPayload {
  const { all, day, doc, refresh } = pickList(config, list, dayParam, clock);
  const refreshed = refresh?.shown === true;
  const empty: IncomeListPayload = {
    list,
    day: null,
    days: all,
    refresh,
    builtAt: null,
    chainTakenAt: null,
    chainComplete: null,
    chainProblem: null,
    names: 0,
    dropped: {},
    targetDelta: null,
    rows: [],
    fitBasis: null,
  };
  if (day === null) return empty;
  if (doc === null) return { ...empty, day };
  const rule = rec(doc["rule"]);
  const dropped: Record<string, number> = {};
  for (const [k, v] of Object.entries(rec(rec(doc["dropped"])[list]))) {
    const n = num(v);
    if (n !== null) dropped[k] = n;
  }
  const rawRows = rec(doc["lists"])[list];
  const judged = refreshed ? null : screenFit(config, day);
  const plans = readExitPlans(config, day, str(doc["built_at"]));
  const rows = (Array.isArray(rawRows) ? rawRows : []).map((v) => toRow(v, list, plans)).filter((r): r is IncomeListRow => r !== null);
  return {
    list,
    day,
    days: all,
    refresh,
    builtAt: str(doc["built_at"]),
    chainTakenAt: str(doc["chain_taken_at"]),
    chainComplete: bool(doc["chain_complete"]),
    chainProblem: str(doc["chain_problem"]),
    names: num(doc["names"]) ?? 0,
    dropped,
    targetDelta: num(rule[list === "short-puts" ? "short_put_delta" : "covered_call_delta"]),
    rows: judged === null ? rows : rows.map((r) => ({ ...r, ...fitOf(list, r, judged.fit) })),
    fitBasis: judged?.basis ?? null,
    planAccount: refreshed ? null : planAccount(config, day),
  };
}

// --- our credit-spread list (income-lists version 2, 2026-10-24) -------------------------------

export const CREDIT_SPREADS = "credit-spreads";

/** A contract's terms after its opening fee, whole or not at all: a file from before version 7 has none. */
function spreadTerms(v: unknown): CreditSpreadTerms | null {
  const t = rec(v);
  const feeOpen = num(t["fee_open"]);
  const netCredit = num(t["net_credit"]);
  const maxLoss = num(t["max_loss"]);
  const margin = num(t["margin"]);
  const breakeven = num(t["breakeven"]);
  if (feeOpen === null || netCredit === null || maxLoss === null || margin === null || breakeven === null) return null;
  return { feeOpen, netCredit, maxLoss, margin, breakeven, riskPerCredit: num(t["risk_per_credit"]) };
}

const contract = (perShare: number) => Math.round(perShare * 10000) / 100;

function toPrice(v: unknown, sold: unknown, plans: PlanLookup): CreditSpreadPrice | null {
  const p = rec(v);
  const long = num(p["long"]);
  const width = num(p["width"]);
  const credit = num(p["credit"]);
  if (long === null || width === null || credit === null) return null;
  return {
    long,
    longDelta: num(p["long_delta"]) ?? 0,
    width,
    credit,
    creditMid: num(p["credit_mid"]) ?? credit,
    creditWidth: num(p["credit_width"]),
    maxLoss: num(p["max_loss"]) ?? width - credit,
    creditMaxLoss: num(p["credit_max_loss"]),
    passes: bool(p["passes"]),
    grossCredit: contract(credit),
    grossLoss: contract(num(p["max_loss"]) ?? width - credit),
    trade: spreadTerms(p["trade"]),
    exitPlan: plans(CREDIT_SPREADS, [str(rec(sold)["option"]), str(p["long_option"])]),
  };
}

function toWidth(v: unknown, sold: unknown, plans: PlanLookup): CreditSpreadWidth | null {
  const w = rec(v);
  const unit = str(w["unit"]);
  const size = num(w["size"]);
  if ((unit !== "strikes" && unit !== "move") || size === null) return null;
  // The builder writes a width's figures flat beside its unit; one the chain does not reach has none.
  return { unit, size, price: toPrice(w, sold, plans) };
}

function toShort(v: unknown): CreditSpreadShort | null {
  const s = rec(v);
  const strike = num(s["strike"]);
  if (strike === null) return null;
  return {
    strike,
    delta: num(s["delta"]) ?? 0,
    iv: num(s["iv"]) ?? 0,
    bid: num(s["bid"]),
    ask: num(s["ask"]),
    probPast: num(s["prob_past"]),
  };
}

function toSelections(v: unknown, plans: PlanLookup): Record<string, CreditSpreadSelectionPick | null> | undefined {
  if (v === undefined || v === null) return undefined;
  const out: Record<string, CreditSpreadSelectionPick | null> = {};
  for (const [k, x] of Object.entries(rec(v))) {
    const short = toShort(rec(x)["short"]);
    const price = toPrice(x, rec(x)["short"], plans);
    out[k] = short !== null && price !== null ? { short, price } : null;
  }
  return out;
}

function signalsOf(v: unknown): CreditSpreadSignal[] {
  return (Array.isArray(v) ? v : []).map(rec).flatMap((s) => {
    const setup = str(s["setup"]);
    const date = str(s["date"]);
    return setup === null || date === null ? [] : [{ setup, date, ago: num(s["ago"]) ?? 0 }];
  });
}

function toSpread(v: unknown, plans: PlanLookup): CreditSpreadRow | null {
  const r = rec(v);
  const symbol = str(r["symbol"]);
  const spot = num(r["spot"]);
  const spread = str(r["spread"]);
  const short = toShort(r["short"]);
  if (symbol === null || spot === null || (spread !== "put" && spread !== "call") || short === null) return null;
  const earnings = str(r["earnings"]) as IncomeEarnings | null;
  const ex = str(r["ex_dividend"]) as IncomeExDividend | null;
  return {
    symbol,
    type: str(r["type"]),
    spread,
    setups: (Array.isArray(r["setups"]) ? r["setups"] : []).map(str).filter((s): s is string => s !== null),
    signals: signalsOf(r["signals"]),
    conflict: r["conflict"] === true,
    spot,
    expiry: str(r["expiry"]) ?? "",
    dte: num(r["dte"]) ?? 0,
    move: num(r["move"]),
    short,
    pick: toPrice(r["pick"], r["short"], plans),
    window: r["window"] === "28-63" || r["window"] === "45-60" ? r["window"] : "30-45",
    selections: toSelections(r["selections"], plans),
    widths: (Array.isArray(r["widths"]) ? r["widths"] : [])
      .map((w) => toWidth(w, r["short"], plans))
      .filter((w): w is CreditSpreadWidth => w !== null),
    // An unknown spelling is unknown, never clear.
    earnings: earnings !== null && EARNINGS.includes(earnings) ? earnings : "unknown",
    earningsDate: str(r["earnings_date"]),
    earningsEstimated: bool(r["earnings_estimated"]),
    exDividend: spread === "call" ? (ex !== null && EX_DIVIDEND.includes(ex) ? ex : "unknown") : null,
    exDividendDate: str(r["ex_dividend_date"]),
    leveraged: str(r["leveraged"]),
    fair: fairOf(r),
  };
}

/** The credit-spread list for `dayParam` (else the newest session). A session built before the list
 *  existed, or without the history store, has no `credit-spreads` key: `built` false, never an empty
 *  list that would read as "no signals today". */
export function readCreditSpreadList(config: ConsoleConfig, dayParam: string | null, clock: ListClock = CLOCK()): CreditSpreadPayload {
  const { all, day, doc, refresh } = pickList(config, CREDIT_SPREADS, dayParam, clock);
  const refreshed = refresh?.shown === true;
  const empty: CreditSpreadPayload = {
    day: null,
    days: all,
    refresh,
    builtAt: null,
    chainTakenAt: null,
    chainComplete: null,
    chainProblem: null,
    names: 0,
    dropped: {},
    built: false,
    rule: { shortDelta: null, creditShare: null, recentSessions: null, tested: null, maxLoss: null, selections: [] },
    rows: [],
  };
  if (day === null) return empty;
  if (doc === null) return { ...empty, day };
  const lists = rec(doc["lists"]);
  const rules = rec(doc["rule"]);
  const rule = rec(rules["credit_spreads"]);
  const share = Array.isArray(rule["credit_share"]) ? (rule["credit_share"] as unknown[]).map(num) : [];
  const [lo, hi] = [share[0] ?? null, share[1] ?? null];
  const dropped: Record<string, number> = {};
  for (const [k, v] of Object.entries(rec(rec(doc["dropped"])[CREDIT_SPREADS]))) {
    const n = num(v);
    if (n !== null) dropped[k] = n;
  }
  const raw = lists[CREDIT_SPREADS];
  const plans = readExitPlans(config, day, str(doc["built_at"]));
  return {
    day,
    days: all,
    refresh,
    builtAt: str(doc["built_at"]),
    chainTakenAt: str(doc["chain_taken_at"]),
    chainComplete: bool(doc["chain_complete"]),
    chainProblem: str(doc["chain_problem"]),
    names: num(doc["names"]) ?? 0,
    dropped,
    built: Array.isArray(raw),
    planAccount: refreshed ? null : planAccount(config, day),
    rule: {
      shortDelta: num(rule["short_delta"]),
      creditShare: share.length === 2 && lo !== null && hi !== null ? [lo, hi] : null,
      recentSessions: num(rule["recent_sessions"]),
      tested: str(rule["tested"]),
      // Named here from version 7; before it, the one cap the file states is the jade lizards', the same rule.
      maxLoss: num(rule["max_loss"]) ?? num(rec(rules["jade_lizards"])["max_loss"]),
      selections: Object.entries(rec(rule["selections"])).map(([id, s]) => ({
        id,
        label: str(rec(s)["label"]) ?? id,
        rule: str(rec(s)["rule"]) ?? "",
      })),
    },
    rows: (Array.isArray(raw) ? raw : []).map((v) => toSpread(v, plans)).filter((r): r is CreditSpreadRow => r !== null),
  };
}

export const JADE_LIZARDS = "jade-lizards";

function toLeg(v: unknown): JadeLizardLeg | null {
  const r = rec(v);
  const strike = num(r["strike"]);
  const right = str(r["right"]);
  const qty = num(r["qty"]);
  if (strike === null || (right !== "P" && right !== "C") || qty === null) return null;
  return { option: str(r["option"]), strike, right, qty, bid: num(r["bid"]), ask: num(r["ask"]) };
}

/** A contract's terms after its opening fee, whole or not at all: a file from before version 8 has none. */
function lizardTerms(v: unknown): JadeLizardTerms | null {
  const t = rec(v);
  const feeOpen = num(t["fee_open"]);
  const netCredit = num(t["net_credit"]);
  const maxLoss = num(t["max_loss"]);
  const hold = num(t["hold"]);
  const keptAbove = num(t["kept_above"]);
  const breakeven = num(t["breakeven"]);
  const points = (Array.isArray(t["points"]) ? t["points"] : []).flatMap((p): Array<[number, number]> => {
    const [price, value] = Array.isArray(p) ? [num(p[0]), num(p[1])] : [null, null];
    return price === null || value === null ? [] : [[price, value]];
  });
  if (feeOpen === null || netCredit === null || maxLoss === null || hold === null || keptAbove === null || breakeven === null) return null;
  if (points.length !== 4) return null;
  return { feeOpen, netCredit, maxLoss, hold, keptAbove, breakeven, breakevenHigh: num(t["breakeven_high"]), points };
}

function toForm(v: unknown, plans: PlanLookup): JadeLizardForm | null {
  const r = rec(v);
  const callShort = num(r["call_short"]);
  const callLong = num(r["call_long"]);
  const credit = num(r["credit"]);
  const maxLoss = num(r["max_loss"]);
  const low = num(r["breakeven_low"]);
  if (callShort === null || callLong === null || credit === null || maxLoss === null || low === null) return null;
  const callWidth = num(r["call_width"]) ?? callLong - callShort;
  const legs = (Array.isArray(r["legs"]) ? r["legs"] : []).map(toLeg).filter((l): l is JadeLizardLeg => l !== null);
  return {
    putLong: num(r["put_long"]),
    putWidth: num(r["put_width"]),
    callShort,
    callLong,
    callWidth,
    credit,
    creditMid: num(r["credit_mid"]),
    creditNatural: num(r["credit_natural"]),
    maxLoss,
    cashSecured: num(r["cash_secured"]),
    cashRequired: num(r["cash_required"]),
    breakevenLow: low,
    breakevenHigh: num(r["breakeven_high"]),
    passes: bool(r["passes"]),
    legs,
    grossCredit: contract(credit),
    grossAbove: contract(credit - callWidth),
    trade: lizardTerms(r["trade"]),
    exitPlan: plans(
      JADE_LIZARDS,
      legs.map((l) => l.option),
    ),
  };
}

function toLizard(v: unknown, fit: Record<string, unknown> | null, plans: PlanLookup): JadeLizardRow | null {
  const r = rec(v);
  const symbol = str(r["symbol"]);
  const spot = num(r["spot"]);
  const sp = rec(r["short_put"]);
  const strike = num(sp["strike"]);
  const classic = toForm(r["classic"], plans);
  if (symbol === null || spot === null || strike === null || classic === null) return null;
  const earnings = str(r["earnings"]) as IncomeEarnings | null;
  // Keyed as manage writes a strike (`f"{strike:g}"`).
  const judged = fit ? rec(rec(rec(fit[symbol])["jade_lizard"])[String(strike)]) : {};
  const form = str(judged["form"]);
  return {
    symbol,
    type: str(r["type"]),
    spot,
    expiry: str(r["expiry"]) ?? "",
    dte: num(r["dte"]) ?? 0,
    window: str(r["window"]),
    shortPut: {
      strike,
      option: str(sp["option"]),
      delta: num(sp["delta"]) ?? 0,
      bid: num(sp["bid"]),
      ask: num(sp["ask"]),
      iv: num(sp["iv"]),
      probPast: num(sp["prob_past"]),
    },
    classic,
    defined: toForm(r["defined"], plans),
    earnings: earnings !== null && EARNINGS.includes(earnings) ? earnings : "unknown",
    earningsDate: str(r["earnings_date"]),
    earningsEstimated: bool(r["earnings_estimated"]),
    fair: fairOf(r),
    leveraged: str(r["leveraged"]),
    accountForm: form === "classic" || form === "defined" ? (form as JadeLizardFormName) : null,
    accountBp: num(judged["bp"]),
  };
}

/** The jade lizard list for `dayParam` (else the newest session), each row joined to manage's form
 *  for the account (`candidates.lizard_fit`). A session built before the list has no key: `built`
 *  false. With no evaluation, or one from before the entry, every row is unjudged (both forms). */
export function readJadeLizardList(config: ConsoleConfig, dayParam: string | null, clock: ListClock = CLOCK()): JadeLizardPayload {
  const { all, day, doc, refresh } = pickList(config, JADE_LIZARDS, dayParam, clock);
  const refreshed = refresh?.shown === true;
  const empty: JadeLizardPayload = {
    day: null,
    days: all,
    refresh,
    builtAt: null,
    chainTakenAt: null,
    chainComplete: null,
    chainProblem: null,
    names: 0,
    dropped: {},
    built: false,
    account: null,
    rule: { putDelta: null, maxLoss: null, tested: null },
    rows: [],
  };
  if (day === null) return empty;
  if (doc === null) return { ...empty, day };
  const rule = rec(rec(doc["rule"])["jade_lizards"]);
  const dropped: Record<string, number> = {};
  for (const [k, v] of Object.entries(rec(rec(doc["dropped"])[JADE_LIZARDS]))) {
    const n = num(v);
    if (n !== null) dropped[k] = n;
  }
  const judged = refreshed ? null : screenFit(config, day);
  const plans = readExitPlans(config, day, str(doc["built_at"]));
  const evalDir = config.paths.manageDir;
  const evalDoc = judged && evalDir ? readEvalDoc(evalDir, day) : null;
  const acct = rec(Array.isArray(evalDoc?.["accounts"]) ? (evalDoc!["accounts"] as unknown[])[0] : null);
  const raw = rec(doc["lists"])[JADE_LIZARDS];
  return {
    day,
    days: all,
    refresh,
    builtAt: str(doc["built_at"]),
    chainTakenAt: str(doc["chain_taken_at"]),
    chainComplete: bool(doc["chain_complete"]),
    chainProblem: str(doc["chain_problem"]),
    names: num(doc["names"]) ?? 0,
    dropped,
    built: Array.isArray(raw),
    planAccount: refreshed ? null : planAccount(config, day),
    account: judged ? { name: accountName(acct), basis: judged.basis.basis, availableBp: judged.basis.availableBp } : null,
    rule: { putDelta: num(rule["put_delta"]), maxLoss: num(rule["max_loss"]), tested: str(rule["tested"]) },
    rows: (Array.isArray(raw) ? raw : [])
      .map((r) => toLizard(r, judged ? judged.fit : null, plans))
      .filter((r): r is JadeLizardRow => r !== null),
  };
}

export const DEBIT_SPREADS = "debit-spreads";

function toDebitLeg(v: unknown): DebitSpreadLeg | null {
  const r = rec(v);
  const strike = num(r["strike"]);
  const delta = num(r["delta"]);
  return strike === null || delta === null ? null : { strike, delta, bid: num(r["bid"]), ask: num(r["ask"]) };
}

/** Null unless every figure is there: a part of a trade's money is never shown as the whole. */
function debitTerms(v: unknown): DebitSpreadTerms | null {
  const t = rec(v);
  const feeOpen = num(t["fee_open"]);
  const cost = num(t["cost"]);
  const maxProfit = num(t["max_profit"]);
  const profitPerDollar = num(t["profit_per_dollar"]);
  const breakeven = num(t["breakeven"]);
  const move = num(t["move"]);
  if (feeOpen === null || cost === null || maxProfit === null || profitPerDollar === null || breakeven === null || move === null)
    return null;
  return { feeOpen, cost, maxProfit, profitPerDollar, breakeven, move, probPast: num(t["prob_past"]) };
}

function toDebitWidth(v: unknown, bought: unknown, plans: PlanLookup): DebitSpreadWidth | null {
  const r = rec(v);
  const short = toDebitLeg(r["short"]);
  const width = num(r["width"]);
  const debit = num(r["debit"]);
  const rewardRisk = num(r["reward_risk"]);
  const breakeven = num(r["breakeven"]);
  const maxLoss = num(r["max_loss"]);
  const maxProfitDollars = num(r["max_profit_dollars"]);
  if (short === null || width === null || debit === null || rewardRisk === null) return null;
  if (breakeven === null || maxLoss === null || maxProfitDollars === null) return null;
  return {
    short,
    width,
    debit,
    debitMid: num(r["debit_mid"]),
    debitNatural: num(r["debit_natural"]),
    rewardRisk,
    breakeven,
    maxLoss,
    maxProfitDollars,
    passes: bool(r["passes"]),
    trade: debitTerms(r["trade"]),
    exitPlan: plans(DEBIT_SPREADS, [str(rec(bought)["option"]), str(rec(r["short"])["option"])]),
  };
}

function toDebitSpread(v: unknown, plans: PlanLookup): DebitSpreadRow | null {
  const r = rec(v);
  const symbol = str(r["symbol"]);
  const spot = num(r["spot"]);
  const spread = str(r["spread"]);
  const ivRank = num(r["iv_rank"]);
  const long = toDebitLeg(r["long"]);
  const widths = (Array.isArray(r["widths"]) ? r["widths"] : [])
    .map((w) => toDebitWidth(w, r["long"], plans))
    .filter((w): w is DebitSpreadWidth => w !== null);
  if (symbol === null || spot === null || ivRank === null || long === null || widths.length === 0) return null;
  if (spread !== "call" && spread !== "put") return null;
  const earnings = str(r["earnings"]) as IncomeEarnings | null;
  const ex = str(r["ex_dividend"]) as IncomeExDividend | null;
  return {
    symbol,
    type: str(r["type"]),
    spread,
    setups: (Array.isArray(r["setups"]) ? r["setups"] : []).map(str).filter((s): s is string => s !== null),
    signals: signalsOf(r["signals"]),
    conflict: r["conflict"] === true,
    spot,
    expiry: str(r["expiry"]) ?? "",
    dte: num(r["dte"]) ?? 0,
    window: str(r["window"]),
    ivRank,
    ivRankSource: str(r["iv_rank_source"]),
    ivRankDate: str(r["iv_rank_date"]),
    ivIndex: num(r["iv_index"]),
    hv30: num(r["hv_30"]),
    long,
    widths,
    // An unknown spelling is unknown, never clear.
    earnings: earnings !== null && EARNINGS.includes(earnings) ? earnings : "unknown",
    earningsDate: str(r["earnings_date"]),
    earningsEstimated: bool(r["earnings_estimated"]),
    exDividend: spread === "call" ? (ex !== null && EX_DIVIDEND.includes(ex) ? ex : "unknown") : null,
    exDividendDate: str(r["ex_dividend_date"]),
    leveraged: str(r["leveraged"]),
    fair: fairOf(r),
  };
}

/** What manage says one debit spread may cost on the evaluation's first account, the account the jade
 *  lizard list is sized to; null when the session has no evaluation or one from before the budget. */
function debitBudget(config: ConsoleConfig, day: string): DebitSpreadAccount | null {
  const dir = config.paths.manageDir;
  const doc = dir ? readEvalDoc(dir, day) : null;
  const acct = rec(Array.isArray(doc?.["accounts"]) ? (doc!["accounts"] as unknown[])[0] : null);
  const cands = rec(rec(acct["portfolio"])["candidates"]);
  if (!("debit_spread_budget" in cands)) return null;
  const b = rec(cands["debit_spread_budget"]);
  return { name: accountName(acct), capPct: num(b["cap_pct"]), availableBp: num(b["available_bp"]), dollars: num(b["dollars"]) };
}

const debitRows = (raw: unknown, plans: PlanLookup = () => null): DebitSpreadRow[] =>
  (Array.isArray(raw) ? raw : []).map((v) => toDebitSpread(v, plans)).filter((r): r is DebitSpreadRow => r !== null);

/** Whether any spread could be bought on its session: a width that trades, within the account's amount after
 *  its fee, with no report before expiry; a list from before the fee was counted cannot say. What the page shows with its switches as they start. */
function anyFits(rows: DebitSpreadRow[], account: DebitSpreadAccount | null): boolean {
  const dollars = account?.dollars ?? null;
  if (dollars === null) return false;
  return rows.some(
    (r) => r.earnings !== "in-trade" && r.widths.some((w) => w.passes !== false && w.trade !== null && w.trade.cost <= dollars),
  );
}

/** How many earlier sessions are looked through for one that had a spread that fit. */
const LOOK_BACK = 30;

function lastFit(config: ConsoleConfig, dir: string, earlier: string[]): string | null {
  for (const day of earlier.slice(0, LOOK_BACK)) {
    const raw = rec(readJson(path.join(dir, `${day}.json`))?.["lists"])[DEBIT_SPREADS];
    // Before the list existed there is nothing further back to find.
    if (!Array.isArray(raw)) return null;
    if (raw.length > 0 && anyFits(debitRows(raw), debitBudget(config, day))) return day;
  }
  return null;
}

/** The debit-spread list for `dayParam` (else the newest session), every width as written, beside the
 *  account's budget: the page picks the width. A session built before the list has no key: `built`
 *  false, never an empty list. */
export function readDebitSpreadList(config: ConsoleConfig, dayParam: string | null, clock: ListClock = CLOCK()): DebitSpreadPayload {
  const { all, day, doc, refresh } = pickList(config, DEBIT_SPREADS, dayParam, clock);
  const refreshed = refresh?.shown === true;
  const empty: DebitSpreadPayload = {
    day: null,
    days: all,
    refresh,
    builtAt: null,
    chainTakenAt: null,
    chainComplete: null,
    chainProblem: null,
    names: 0,
    dropped: {},
    built: false,
    account: null,
    lastFit: null,
    rule: { recentSessions: null, ivRankMax: null, longDelta: null, shortDelta: null, minReward: null, tested: null },
    rows: [],
  };
  if (day === null) return empty;
  if (doc === null) return { ...empty, day };
  const rule = rec(rec(doc["rule"])["debit_spreads"]);
  const dropped: Record<string, number> = {};
  for (const [k, v] of Object.entries(rec(rec(doc["dropped"])[DEBIT_SPREADS]))) {
    const n = num(v);
    if (n !== null) dropped[k] = n;
  }
  const raw = rec(doc["lists"])[DEBIT_SPREADS];
  const rows = debitRows(raw, readExitPlans(config, day, str(doc["built_at"])));
  const account = refreshed ? null : debitBudget(config, day);
  return {
    day,
    days: all,
    refresh,
    builtAt: str(doc["built_at"]),
    chainTakenAt: str(doc["chain_taken_at"]),
    chainComplete: bool(doc["chain_complete"]),
    chainProblem: str(doc["chain_problem"]),
    names: num(doc["names"]) ?? 0,
    dropped,
    built: Array.isArray(raw),
    account,
    planAccount: refreshed ? null : planAccount(config, day),
    lastFit:
      refreshed || anyFits(rows, account)
        ? null
        : lastFit(config, path.join(config.paths.technicalsDir, "income-lists"), all.slice(all.indexOf(day) + 1)),
    rule: {
      recentSessions: num(rule["recent_sessions"]),
      ivRankMax: num(rule["iv_rank_max"]),
      longDelta: num(rule["long_delta"]),
      shortDelta: num(rule["short_delta"]),
      minReward: num(rule["min_reward"]),
      tested: str(rule["tested"]),
    },
    rows,
  };
}

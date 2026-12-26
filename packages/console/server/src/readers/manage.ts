/**
 * The daily position-management evaluation: read packages/manage's `eval-<session>.json`, shape it
 * for the page, derive nothing. The verdicts, exit levels and evidence grades are the package's; a
 * console that recomputed any of them would be a second ruleset waiting to disagree with the first.
 *
 * Fields are read defensively -- the artifact is versioned and will gain fields -- and an absent
 * number stays null, never zero.
 */

import fs from "node:fs";
import path from "node:path";
import type {
  ManageIntentAsk,
  ManageAccount,
  ManageBand,
  ManageBandsHistoryPayload,
  ManageBandsSession,
  ManageBpLevel,
  ManageBrokerCheck,
  ManageCandidate,
  ManageCandidateRoom,
  ManageCandidates,
  ManageDeltaIdea,
  ManageDeltaIdeas,
  ManageExEarnings,
  ManageChainOrder,
  ManageHedges,
  ManageIntentCandidate,
  ManageVerdictBrief,
  ManageLadder,
  ManageScenarios,
  ManageMatrixHorizon,
  ManageIdea,
  ManageHedgeSuggestion,
  ManagePortfolio,
  ManagePremium,
  ManageAction,
  ManageLadderHolding,
  ManageFired,
  ManageDriverKind,
  ManageGuidance,
  ManageLeg,
  ManageLevel,
  ManageOrder,
  ManagePayload,
  ManageTrade,
  ManageWheel,
  ManageWheelCheck,
  ManageWheelCycle,
  ManageWheelNextLeg,
  ManageWheelNote,
  ManageWheelQuote,
  ManageWheelRoll,
  ManageWheelRolls,
  ManagePmcc,
  ManagePmccLong,
  ManagePmccNote,
  ManagePmccPosition,
  ManagePmccShort,
  ManageWheelBand,
  ManageWheelRollCheck,
  ManageLedger,
  ManageLedgerBucket,
  ManageLedgerWindow,
  ManageAttention,
  ManageAttentionIntent,
  ManageAttentionLeg,
  ManageCostCall,
  ManageCostCallRow,
  ManagePayoff,
  ManagePayoffName,
  ManageLimits,
  ManageMoney,
  ManageNormalDay,
  ManagePnlPeriod,
  ManagePnlSource,
  ManageStressBand,
} from "@console/shared";
import { LEDGER_WINDOWS } from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { accountName } from "./accountName.js";
import { num, readJson, obj as rec } from "./db.js";
import { evalFile, evalStamp, parseEvalDoc, readEvalDoc } from "./evalDoc.js";
import { manageTimeSpreads } from "./timeSpreads.js";

function arr(v: unknown): unknown[] {
  return Array.isArray(v) ? v : [];
}

function str(v: unknown): string | null {
  return typeof v === "string" ? v : null;
}

function strs(v: unknown): string[] {
  return arr(v).filter((x): x is string => typeof x === "string");
}

const ACTIONS: readonly ManageAction[] = [
  "ROLL_FOR_CREDIT",
  "CLOSE",
  "TAKE_PROFIT",
  "ROLL_OR_CLOSE",
  "CLOSE_LEGS",
  "REVIEW",
  "SETTLES",
  "HOLD",
  "LADDER",
];

function action(v: unknown): ManageAction {
  return ACTIONS.includes(v as ManageAction) ? (v as ManageAction) : "REVIEW";
}

function side(v: unknown): "cr" | "db" | null {
  return v === "cr" || v === "db" ? v : null;
}

export function listSessions(config: ConsoleConfig): string[] {
  try {
    return fs
      .readdirSync(config.paths.manageDir)
      .filter((f) => f.startsWith("eval-") && f.endsWith(".json"))
      .map((f) => f.slice(5, -5))
      .sort();
  } catch {
    return [];
  }
}

function level(v: unknown): ManageLevel | null {
  const l = rec(v);
  if (Object.keys(l).length === 0) return null;
  return {
    closeValue: num(l["close_value"]),
    netPrice: num(l["net_price"]),
    netSide: side(l["net_side"]),
    basis: str(l["basis"]),
  };
}

function order(v: unknown): ManageOrder | null {
  const o = rec(v);
  if (Object.keys(o).length === 0) return null;
  return {
    legs: arr(o["legs"]).map((raw) => {
      const r = rec(raw);
      return { side: str(r["side"]) ?? "?", quantity: num(r["quantity"]) ?? 0, leg: str(r["leg"]) ?? "?", mid: num(r["mid"]) };
    }),
    net: num(o["net"]),
    netPrice: num(o["net_price"]),
    netSide: side(o["net_side"]),
  };
}

function opening(v: unknown): ManageTrade["opening"] {
  const o = rec(v);
  if (Object.keys(o).length === 0) return null;
  return { net: num(o["net"]), netPrice: num(o["net_price"]), netSide: side(o["net_side"]) };
}

function chain(v: unknown): ManageTrade["chain"] {
  const c = rec(v);
  if (Object.keys(c).length === 0) return null;
  const orders: ManageChainOrder[] = arr(c["orders"]).map((raw) => {
    const o = rec(raw);
    return {
      date: str(o["date"]) ?? "?",
      role: str(o["role"]) ?? "?",
      net: num(o["net"]),
      netPrice: num(o["net_price"]),
      netSide: side(o["net_side"]),
      fees: num(o["fees"]),
      legs: strs(o["legs"]),
    };
  });
  return { orders, cash: num(c["cash"]), fees: num(c["fees"]), rolls: num(c["rolls"]) ?? 0 };
}

function roll(v: unknown): ManageTrade["roll"] {
  const r = rec(v);
  if (Object.keys(r).length === 0) return null;
  return {
    expiration: str(r["expiration"]) ?? "?",
    strike: num(r["strike"]) ?? 0,
    credit: num(r["credit"]),
    net: num(r["net"]),
    legs: strs(r["legs"]),
  };
}

function leg(v: unknown): ManageLeg {
  const l = rec(v);
  return {
    label: str(l["label"]) ?? str(l["symbol"]) ?? "?",
    quantity: num(l["quantity"]) ?? 0,
    expiration: str(l["expiration"]),
    dte: num(l["dte"]),
    openPrice: num(l["open_price"]),
    mid: num(l["mid"]),
    capture: num(l["capture"]),
    delta: num(l["delta"]),
    iv: num(l["iv"]),
    ivSource: IV_SOURCES.find((s) => s === l["iv_source"]) ?? null,
    divYield: num(l["div_yield"]),
    divSource: DIV_SOURCES.find((s) => s === l["div_source"]) ?? null,
    wide: flag(l["wide"]),
  };
}

const IV_SOURCES = ["mid", "broker", "unpriceable"] as const;
const DIV_SOURCES = ["history", "none"] as const;

function fired(v: unknown): ManageFired {
  const f = rec(v);
  return {
    rule: str(f["rule"]) ?? "?",
    action: action(f["action"]),
    confidence: num(f["confidence"]),
    evidence: str(f["evidence"]),
    reason: str(f["reason"]) ?? "",
    legs: Array.isArray(f["legs"]) ? strs(f["legs"]) : null,
  };
}

/** The ladder's lots on a trade (ladderlots.py); null on any other trade. */
function ladderHolding(v: unknown): ManageLadderHolding | null {
  const l = rec(v);
  if (!Array.isArray(l["lots"])) return null;
  return {
    lots: arr(l["lots"]).map((raw) => {
      const r = rec(raw);
      const sell = rec(r["sell"]);
      return {
        positionId: str(r["position_id"]),
        bought: str(r["bought"]),
        shares: num(r["shares"]),
        cost: num(r["cost"]),
        target: num(r["target"]),
        sell: Object.keys(sell).length ? { limitPrice: num(sell["limit_price"]), state: str(sell["state"]) } : null,
        pnl: num(r["pnl"]),
        toTarget: num(r["to_target"]),
      };
    }),
    shares: num(l["shares"]),
    cost: num(l["cost"]),
    pnl: num(l["pnl"]),
    mark: num(l["mark"]),
    markSource: str(l["mark_source"]),
    markAt: str(l["mark_at"]),
    nextTarget: num(l["next_target"]),
    toNext: num(l["to_next"]),
    brokerShares: num(l["broker_shares"]),
    mismatch: str(l["mismatch"]),
  };
}

function trade(v: unknown): ManageTrade {
  const t = rec(v);
  const r = rec(t["recommendation"]);
  const levels = rec(t["exit_levels"]);
  const er = rec(t["earnings"]);
  const xd = rec(t["ex_dividend"]);
  const pf = rec(t["profile"]);
  const kinds = ["credit", "debit", "directional", "risk-judged"] as const;
  const kind = kinds.find((k) => k === t["kind"]) ?? null;
  return {
    tradeId: str(t["trade_id"]) ?? str(t["underlying"]) ?? "?",
    tradeIdProvisional: t["trade_id_provisional"] === true,
    mergedIds: strs(t["merged_ids"]),
    underlying: str(t["underlying"]) ?? "?",
    spot: num(t["spot"]),
    kind,
    shape: str(t["shape"]),
    intent: str(t["intent"]),
    intentAsk: intentAsk(t["intent_ask"]),
    note: str(t["note"]),
    cost: num(t["cost"]),
    value: num(t["value"]),
    pnlGross: num(t["pnl_gross"]),
    pnlNet: num(t["pnl_net"]),
    fees: num(t["fees"]),
    basis: t["basis"] === "order_chain" || t["basis"] === "open_legs" || t["basis"] === "ladder" ? t["basis"] : null,
    chain: chain(t["chain"]),
    ladder: ladderHolding(t["ladder"]),
    ladderMismatch: str(t["ladder_mismatch"]),
    capture: num(t["capture"]),
    nearestShortExpiry: str(t["nearest_short_expiry"]),
    nearestShortDte: num(t["nearest_short_dte"]),
    action: action(r["action"]),
    confidence: num(r["confidence"]),
    evidence: str(r["evidence"]),
    rule: str(r["rule"]),
    reason: str(r["reason"]) ?? "",
    explanation: str(t["explanation"]),
    agreeing: strs(r["agreeing"]),
    conflicts: strs(r["conflicts"]),
    replaces: strs(r["replaces"]),
    roll: roll(t["roll"]),
    fired: arr(t["fired"]).map(fired),
    legs: arr(t["legs"]).map(leg),
    opening: opening(t["opening"]),
    order: order(t["order"]),
    takeProfit: level(levels["take_profit"]),
    stop: level(levels["stop"]),
    timeExit: str(rec(levels["time_exit"])["date"]),
    earnings: str(er["date"])
      ? {
          date: str(er["date"]) as string,
          days: num(er["days"]),
          timeOfDay: str(er["time_of_day"]),
          beforeNearestShortExpiry: er["before_nearest_short_expiry"] === true,
        }
      : null,
    exDividend: str(xd["date"]) ? { date: str(xd["date"]) as string, days: num(xd["days"]) } : null,
    profile:
      Object.keys(pf).length === 0
        ? null
        : {
            horizon: str(pf["horizon"]),
            maxLossFromOpen: num(pf["max_loss_from_open"]),
            downsideFromNow: num(pf["downside_from_now"]),
            upsideFromNow: num(pf["upside_from_now"]),
            unboundedLow: pf["unbounded_low"] === true,
          },
    earningsTrade: str(rec(t["earnings_trade"])["report"])
      ? {
          report: str(rec(t["earnings_trade"])["report"]) as string,
          timeOfDay: str(rec(t["earnings_trade"])["time_of_day"]),
          leadDays: num(rec(t["earnings_trade"])["lead_days"]),
          passed: rec(t["earnings_trade"])["passed"] === true,
        }
      : null,
    heldForEarnings: arr(t["held_for_earnings"]).map(fired),
    wheel: Array.isArray(t["wheel"]) ? t["wheel"].map(wheelNote) : null,
    pmcc: pmccNote(t["pmcc"]),
  };
}

/* ------------------------------------------------------------------ the PMCC view (pmcc.py) */

/** A possible two-order roll, whole or not at all. */
function possibleRollOf(v: unknown): { symbol: string; leg: string; closed: string } | null {
  if (v === null || v === undefined || typeof v !== "object") return null;
  const r = rec(v);
  const symbol = str(r["symbol"]);
  const leg = str(r["leg"]);
  const closed = str(r["closed"]);
  return symbol && leg && closed ? { symbol, leg, closed } : null;
}

/** manage's three-way recognition; anything else (an evaluation written before it) is null. */
function recognitionOf(v: unknown): "pmcc" | "diagonal" | "unknown" | null {
  return v === "pmcc" || v === "diagonal" || v === "unknown" ? v : null;
}

function pmccNote(v: unknown): ManagePmccNote | null {
  if (v === null || v === undefined) return null;
  const n = rec(v);
  return {
    underlying: str(n["underlying"]),
    long: str(n["long"]),
    short: str(n["short"]),
    recognized: flag(n["recognized"]),
    recognizedBy: str(n["recognized_by"]),
    reconciled: flag(n["reconciled"]),
    widthPasses: flag(n["width_passes"]),
    pnlIfAssigned: num(n["pnl_if_assigned"]),
    assignmentExposed: flag(n["assignment_exposed"]),
    rollLong: strs(n["roll_long"]),
    error: str(n["error"]),
  };
}

function wheelBand(v: unknown): ManageWheelBand | null {
  if (v === null || v === undefined) return null;
  const b = rec(v);
  return { day: str(b["day"]), shift: num(b["shift"]), fixed: num(b["fixed"]), byExpiry: num(b["by_expiry"]) };
}

function beyondBand(v: unknown): { fixed: boolean | null; byExpiry: boolean | null } | null {
  if (v === null || v === undefined) return null;
  const b = rec(v);
  return { fixed: flag(b["fixed"]), byExpiry: flag(b["by_expiry"]) };
}

function pmccLong(v: unknown): ManagePmccLong {
  const l = rec(v);
  return {
    symbol: str(l["symbol"]) ?? "?",
    leg: str(l["leg"]) ?? str(l["symbol"]) ?? "?",
    strike: num(l["strike"]),
    expiration: str(l["expiration"]),
    dte: num(l["dte"]),
    quantity: num(l["quantity"]),
    mid: num(l["mid"]),
    opened: str(l["opened"]),
    daysAtEntry: num(l["days_at_entry"]),
    deltaAtEntry: num(l["delta_at_entry"]),
    deltaAtEntryWhy: str(l["delta_at_entry_why"]),
    entryFills: arr(l["entry_fills"]).map((raw) => {
      const f = rec(raw);
      return {
        date: str(f["date"]),
        price: num(f["price"]),
        close: num(f["close"]),
        divYield: num(f["div_yield"]),
        iv: num(f["iv"]),
        delta: num(f["delta"]),
        basis: f["basis"] === "recorded" || f["basis"] === "close" ? f["basis"] : null,
        gapSeconds: num(f["gap_seconds"]),
        deltaLow: num(f["delta_low"]),
        deltaHigh: num(f["delta_high"]),
      };
    }),
    delta: num(l["delta"]),
    intrinsic: num(l["intrinsic"]),
    extrinsic: num(l["extrinsic"]),
    extrinsicShare: num(l["extrinsic_share"]),
    roll: strs(l["roll"]),
    rollDeltaUnknown: flag(l["roll_delta_unknown"]),
  };
}

function pmccShort(v: unknown): ManagePmccShort {
  const s = rec(v);
  const a = rec(s["assignment"]);
  const e = rec(s["earnings"]);
  return {
    symbol: str(s["symbol"]) ?? "?",
    leg: str(s["leg"]) ?? str(s["symbol"]) ?? "?",
    strike: num(s["strike"]),
    expiration: str(s["expiration"]),
    dte: num(s["dte"]),
    quantity: num(s["quantity"]),
    mid: num(s["mid"]),
    openPrice: num(s["open_price"]),
    tested: flag(s["tested"]),
    intrinsic: num(s["intrinsic"]),
    extrinsic: num(s["extrinsic"]),
    probItm: num(s["prob_itm"]),
    band: wheelBand(s["band"]),
    bandMissing: str(s["band_missing"]),
    beyondBand: beyondBand(s["beyond_band"]),
    assignment: {
      nearZero: flag(a["near_zero"]),
      dividend: flag(a["dividend"]),
      exposed: flag(a["exposed"]),
      why: str(a["why"]),
      exDividendDate: str(a["ex_dividend_date"]),
      dividendAmount: num(a["dividend_amount"]),
    },
    earnings: { date: str(e["date"]), inside: flag(e["inside"]), past: flag(e["past"]), why: str(e["why"]) },
  };
}

/** A PMCC's net to date on the given marks: the linked orders' cash and fees, plus what both legs are worth.
 *  The orders are those manage's called-away figure rests on, so a short sold and closed earlier counts in
 *  both; a trade's own net misses it, since a short sold after the last one ended starts its own chain. */
export function pmccNet(p: Record<string, unknown>, longMid: number | null, shortMid: number | null): number | null {
  const cash = num(p["net_cash"]);
  const fees = num(p["fees"]);
  const quantity = num(rec(p["long"])["quantity"]);
  if (p["reconciled"] !== true || cash === null || fees === null || quantity === null || longMid === null || shortMid === null) return null;
  return cash + fees + (longMid - shortMid) * 100 * Math.abs(quantity);
}

function pmccPosition(v: unknown): ManagePmccPosition {
  const p = rec(v);
  const w = rec(p["width"]);
  const y = p["skate_yield"] === null || p["skate_yield"] === undefined ? null : rec(p["skate_yield"]);
  const r = p["rolls"] === null || p["rolls"] === undefined ? null : rec(p["rolls"]);
  return {
    underlying: str(p["underlying"]) ?? "?",
    recognized: flag(p["recognized"]),
    recognition: recognitionOf(p["recognition"]),
    structure: p["structure"] === "calendar" || p["structure"] === "diagonal" ? p["structure"] : null,
    recognizedBy: str(p["recognized_by"]),
    intent: str(p["intent"]),
    intentSource: p["intent_source"] === "contract" || p["intent_source"] === "symbol" ? p["intent_source"] : null,
    intentKey: str(p["intent_key"]),
    reconciled: flag(p["reconciled"]),
    problems: strs(p["problems"]),
    spot: num(p["spot"]),
    long: pmccLong(p["long"]),
    short: pmccShort(p["short"]),
    width: {
      width: num(w["width"]),
      netCost: num(w["net_cost"]),
      netCostPerShare: num(w["net_cost_per_share"]),
      basis: str(w["basis"]),
      passes: flag(w["passes"]),
      costShare: num(w["cost_share"]),
      warnShare: num(w["warn_share"]),
      thin: flag(w["thin"]),
      pnlIfAssigned: num(w["pnl_if_assigned"]),
      pnlIfAssignedNet: num(w["pnl_if_assigned_net"]),
      assumes: str(w["assumes"]),
    },
    shorts: arr(p["shorts"]).map((raw) => {
      const s = rec(raw);
      return {
        symbol: str(s["symbol"]) ?? "?",
        leg: str(s["leg"]) ?? str(s["symbol"]) ?? "?",
        sold: str(s["sold"]),
        soldPrice: num(s["sold_price"]),
        cash: num(s["cash"]),
        fees: num(s["fees"]),
        status: str(s["status"]),
      };
    }),
    orders: arr(p["orders"])
      .map(ident)
      .filter((x): x is string => x !== null),
    chainSince: str(p["chain_since"]),
    continued: strs(p["continued"]),
    possibleRoll: possibleRollOf(p["possible_roll"]),
    net: pmccNet(p, num(rec(p["long"])["mid"]), num(rec(p["short"])["mid"])),
    netCash: num(p["net_cash"]),
    fees: num(p["fees"]),
    longCost: num(p["long_cost"]),
    premiums: num(p["premiums"]),
    skateYield: y ? { value: num(y["value"]), capped: flag(y["capped"]), basis: str(y["basis"]) } : null,
    rolls: r
      ? {
          candidates: arr(r["candidates"]).map((raw) => {
            const c = rec(raw);
            return {
              expiration: str(c["expiration"]),
              open: quote(c["open"]),
              delta: num(c["delta"]),
              closePrice: num(c["close_price"]),
              net: num(c["net"]),
              legs: strs(c["legs"]),
              check: rollCheck(c["check"]),
              checkError: str(c["check_error"]),
            };
          }),
          why: str(r["why"]),
          quotedExpiries: strs(r["quoted_expiries"]),
          quotedAt: str(r["quoted_at"]),
          chainsTakenAt: str(r["chains_taken_at"]),
        }
      : null,
    tradeIds: strs(p["trade_ids"]),
  };
}

/** The account's PMCC view, passed through. Null when the evaluation carries no `pmcc` key. The
 *  recognition limits are the evaluation's own ruleset's (`pmcc.recognize`), so the empty state names
 *  the numbers the account was judged by. */
function pmcc(v: unknown, rules: Record<string, unknown> = {}): ManagePmcc | null {
  if (v === null || v === undefined) return null;
  const p = rec(v);
  const rc = rec(rec(rules["pmcc"])["recognize"]);
  return {
    positions: arr(p["positions"]).map(pmccPosition),
    underlyingHistoryError: str(p["underlying_history_error"]),
    bandsMissing: str(p["bands_missing"]),
    error: str(p["error"]),
    recognize:
      Object.keys(rc).length === 0
        ? null
        : { entryMinDelta: num(rc["entry_min_delta"]), minLongDays: num(rc["min_long_days"]), maxShortDays: num(rc["max_short_days"]) },
  };
}

/* ------------------------------------------------------------------ the wheel view (wheel.py) */

/** A boolean flag manage set, or null where it set none: never a guessed false. */
function flag(v: unknown): boolean | null {
  return typeof v === "boolean" ? v : null;
}

/** An id the broker may write as a number or a string. */
function ident(v: unknown): string | null {
  return typeof v === "number" && Number.isFinite(v) ? String(v) : str(v);
}

function quote(v: unknown): ManageWheelQuote | null {
  if (v === null || v === undefined) return null;
  const q = rec(v);
  return { strike: num(q["strike"]), bid: num(q["bid"]), ask: num(q["ask"]), mid: num(q["mid"]) };
}

/** check-roll's verdict on a roll, as `rollcheck.check` wrote it; null where none was run. */
function rollCheck(v: unknown): ManageWheelRollCheck | null {
  if (v === null || v === undefined) return null;
  const c = rec(v);
  return {
    verdict: str(c["verdict"]),
    credit: num(c["credit"]),
    maxLossBefore: num(c["max_loss_before"]),
    maxLossAfter: num(c["max_loss_after"]),
    shapeBefore: str(c["shape_before"]),
    shapeAfter: str(c["shape_after"]),
    problems: strs(c["problems"]),
    notes: strs(c["notes"]),
    after: strs(c["after"]),
  };
}

function wheelRoll(v: unknown): ManageWheelRoll | null {
  if (v === null || v === undefined) return null;
  const r = rec(v);
  return {
    closePrice: num(r["close_price"]),
    open: quote(r["open"]),
    net: num(r["net"]),
    expiration: str(r["expiration"]),
    legs: strs(r["legs"]),
    check: rollCheck(r["check"]),
    checkError: str(r["check_error"]),
  };
}

function wheelRolls(v: unknown): ManageWheelRolls {
  const r = rec(v);
  return {
    leg: str(r["leg"]) ?? "?",
    expiration: str(r["expiration"]),
    quotedAt: str(r["quoted_at"]),
    source: str(r["source"]),
    considered: arr(r["considered"]).map((raw) => {
      const c = rec(raw);
      return { expiration: str(c["expiration"]), netZero: flag(c["net_zero"]) };
    }),
    why: str(r["why"]),
    netZero: wheelRoll(r["net_zero"]),
    netZeroWhy: str(r["net_zero_why"]),
    premiumGambit: wheelRoll(r["premium_gambit"]),
    premiumGambitWhy: str(r["premium_gambit_why"]),
  };
}

function nextLeg(v: unknown): ManageWheelNextLeg | null {
  if (v === null || v === undefined) return null;
  const n = rec(v);
  return {
    strike: num(n["strike"]),
    band: num(n["band"]),
    bandKind: str(n["band_kind"]),
    expiration: str(n["expiration"]),
    why: str(n["why"]),
    quote: quote(n["quote"]),
    quotedAt: str(n["quoted_at"]),
    contracts: num(n["contracts"]),
    belowWheelBasis: flag(n["below_wheel_basis"]),
  };
}

function wheelNote(v: unknown): ManageWheelNote {
  const n = rec(v);
  return {
    underlying: str(n["underlying"]) ?? "?",
    start: str(n["start"]),
    status: str(n["status"]),
    problems: Array.isArray(n["problems"]) ? strs(n["problems"]) : null,
    takeProfit: Array.isArray(n["take_profit"])
      ? n["take_profit"].map((raw) => {
          const t = rec(raw);
          return {
            leg: str(t["leg"]) ?? "?",
            mid: num(t["mid"]),
            btcPrice: num(t["btc_price"]),
            source: str(t["source"]),
            hit: flag(t["hit"]),
          };
        })
      : null,
    rolls: Array.isArray(n["rolls"]) ? n["rolls"].map(wheelRolls) : null,
    nextLeg: nextLeg(n["next_leg"]),
  };
}

function wheelCheck(v: unknown): ManageWheelCheck {
  const c = rec(v);
  const band = c["band"] === null || c["band"] === undefined ? null : rec(c["band"]);
  const beyond = c["beyond_band"] === null || c["beyond_band"] === undefined ? null : rec(c["beyond_band"]);
  return {
    leg: str(c["leg"]) ?? str(c["symbol"]) ?? "?",
    symbol: str(c["symbol"]) ?? "?",
    right: str(c["right"]),
    strike: num(c["strike"]),
    expiration: str(c["expiration"]),
    dte: num(c["dte"]),
    quantity: num(c["quantity"]),
    spot: num(c["spot"]),
    mid: num(c["mid"]),
    openPrice: num(c["open_price"]),
    wide: flag(c["wide"]),
    tested: flag(c["tested"]),
    intrinsic: num(c["intrinsic"]),
    extrinsic: num(c["extrinsic"]),
    extrinsicDollars: num(c["extrinsic_dollars"]),
    band: band ? { day: str(band["day"]), shift: num(band["shift"]), fixed: num(band["fixed"]), byExpiry: num(band["by_expiry"]) } : null,
    bandMissing: str(c["band_missing"]),
    beyondBand: beyond ? { fixed: flag(beyond["fixed"]), byExpiry: flag(beyond["by_expiry"]) } : null,
    restingBtc: arr(c["resting_btc"]).map((raw) => {
      const r = rec(raw);
      return {
        orderId: ident(r["order_id"]),
        status: str(r["status"]),
        price: num(r["price"]),
        quantity: num(r["quantity"]),
        timeInForce: str(r["time_in_force"]),
        legs: num(r["legs"]),
      };
    }),
    btcPrice: num(c["btc_price"]),
    markAtOrUnderBtc: flag(c["mark_at_or_under_btc"]),
  };
}

function pnlPair(v: unknown): { realised: number | null; unrealised: number | null } {
  const p = rec(v);
  return { realised: num(p["realised"]), unrealised: num(p["unrealised"]) };
}

function wheelCycle(v: unknown): ManageWheelCycle {
  const c = rec(v);
  const be = c["breakeven"] === null || c["breakeven"] === undefined ? null : rec(c["breakeven"]);
  const y = c["skate_yield"] === null || c["skate_yield"] === undefined ? null : rec(c["skate_yield"]);
  return {
    underlying: str(c["underlying"]) ?? "?",
    status: str(c["status"]) ?? "?",
    reconciled: flag(c["reconciled"]),
    problems: strs(c["problems"]),
    flat: flag(c["flat"]),
    start: str(c["start"]),
    startKnown: flag(c["start_known"]),
    end: str(c["end"]),
    days: num(c["days"]),
    assignments: num(c["assignments"]),
    calledAway: num(c["called_away"]),
    shares: num(c["shares"]),
    basisKnown: flag(c["basis_known"]),
    lots: arr(c["lots"]).map((raw) => {
      const l = rec(raw);
      return { date: str(l["date"]), shares: num(l["shares"]), price: num(l["price"]), source: str(l["source"]) };
    }),
    openOptions: arr(c["open_options"]).map((raw) => {
      const o = rec(raw);
      return { symbol: str(o["symbol"]) ?? "?", leg: str(o["leg"]) ?? str(o["symbol"]) ?? "?", quantity: num(o["quantity"]) };
    }),
    contracts: strs(c["contracts"]),
    credits: num(c["credits"]),
    debits: num(c["debits"]),
    netCash: num(c["net_cash"]),
    fees: num(c["fees"]),
    netPremium: num(c["net_premium"]),
    dividends: num(c["dividends"]),
    taxBasis: num(c["tax_basis"]),
    wheelBasis: num(c["wheel_basis"]),
    breakeven: be ? { price: num(be["price"]), basis: str(be["basis"]) } : null,
    optionPnl: pnlPair(c["option_pnl"]),
    stockPnl: pnlPair(c["stock_pnl"]),
    pnlNet: num(c["pnl_net"]),
    skateYield: y ? { value: num(y["value"]), capped: flag(y["capped"]), capital: num(y["capital"]), basis: str(y["basis"]) } : null,
    events: arr(c["events"]).map((raw) => {
      const e = rec(raw);
      return { date: str(e["date"]), what: str(e["what"]) ?? "?", legs: strs(e["legs"]), cash: num(e["cash"]), fees: num(e["fees"]) };
    }),
    today: arr(c["today"]).map(wheelCheck),
    tradeIds: strs(c["trade_ids"]),
  };
}

/** The account's wheel view, passed through. Null when the evaluation carries no `wheel` key. */
function wheel(v: unknown): ManageWheel | null {
  if (v === null || v === undefined) return null;
  const w = rec(v);
  const outside: Record<string, string[]> = {};
  for (const [k, rows] of Object.entries(rec(w["outside"]))) outside[k] = strs(rows);
  return {
    cycles: arr(w["cycles"]).map(wheelCycle),
    flagged: arr(w["flagged"]).map((raw) => {
      const f = rec(raw);
      return { underlying: str(f["underlying"]) ?? "?", date: str(f["date"]), kind: str(f["kind"]) ?? "?", row: str(f["row"]) };
    }),
    outside,
    leftOut: strs(w["left_out"]),
    names: Array.isArray(w["names"]) ? strs(w["names"]) : null,
    bandsDay: str(w["bands_day"]),
    bandsMissing: str(w["bands_missing"]),
    intentCandidates: arr(w["intent_candidates"]).map(intentCandidate),
    error: str(w["error"]),
  };
}

/** A trade's question about its intent, passed through (manage's `intent_ask`); null when it has none. */
function intentAsk(v: unknown): ManageIntentAsk | null {
  const a = rec(v);
  const kind = a["kind"] === "wheel" || a["kind"] === "pmcc" ? a["kind"] : null;
  const scope = a["scope"] === "trade" || a["scope"] === "name" || a["scope"] === "contract" ? a["scope"] : null;
  if (kind === null || scope === null) return null;
  const verdicts = rec(a["verdicts"]);
  return {
    kind,
    asked: flag(a["asked"]) === true,
    current: str(a["current"]),
    options: strs(a["options"]),
    verdicts: Object.fromEntries(Object.keys(verdicts).map((k) => [k, verdictBrief(verdicts[k])])),
    suggested: str(a["suggested"]),
    evidence: strs(a["evidence"]),
    note: str(a["note"]),
    key: str(a["key"]) ?? "",
    scope,
  };
}

function verdictBrief(v: unknown): ManageVerdictBrief {
  const r = rec(v);
  return { action: str(r["action"]), rule: str(r["rule"]), reason: str(r["reason"]) };
}

/** One "is this a wheel?" row, passed through (manage's `wheel.intent_candidates`). */
function intentCandidate(v: unknown): ManageIntentCandidate {
  const c = rec(v);
  const h = rec(c["history"]);
  return {
    tradeId: str(c["trade_id"]),
    underlying: str(c["underlying"]) ?? "?",
    legs: strs(c["legs"]),
    contracts: num(c["contracts"]),
    strikes: arr(c["strikes"])
      .map((s) => num(s))
      .filter((s): s is number => s !== null),
    expiration: str(c["expiration"]),
    dte: num(c["dte"]),
    cashSecured: num(c["cash_secured"]),
    netIfAssigned: num(c["net_if_assigned"]),
    earnings: str(c["earnings"]),
    history: { cyclesComplete: num(h["cycles_complete"]) ?? 0, assignments: num(h["assignments"]) ?? 0 },
    wheelPath: flag(c["wheel_path"]) === true,
    now: verdictBrief(c["now"]),
    asWheel: verdictBrief(c["as_wheel"]),
    changes: flag(c["changes"]) === true,
    suggested: str(c["suggested"]),
    evidence: strs(c["evidence"]),
    note: str(c["note"]),
    key: str(c["key"]) ?? "",
  };
}

function band(v: unknown): ManageBand {
  const b = rec(v);
  return {
    low: num(b["low"]),
    high: num(b["high"]),
    value: num(b["value"]),
    inside: typeof b["inside"] === "boolean" ? b["inside"] : null,
  };
}

function deltaIdea(raw: unknown): ManageDeltaIdea {
  const i = rec(raw);
  return {
    kind: str(i["kind"]) ?? "?",
    tradeId: str(i["trade_id"]),
    underlying: str(i["underlying"]) ?? "?",
    shape: str(i["shape"]),
    header: str(i["header"]) ?? "",
    explanation: str(i["explanation"]) ?? "",
    legs: arr(i["legs"]).map((l) => {
      const leg = rec(l);
      return {
        action: str(leg["action"]) ?? "?",
        quantity: num(leg["quantity"]) ?? 0,
        label: str(leg["label"]) ?? "?",
        mid: num(leg["mid"]),
        bid: num(leg["bid"]),
        ask: num(leg["ask"]),
        delta: num(leg["delta"]),
      };
    }),
    price: num(i["price"]),
    natural: num(i["natural"]),
    cash: num(i["cash"]),
    bwdChange: num(i["bwd_change"]),
    afterBwd: num(i["after_bwd"]),
    inBandAfter: typeof i["in_band_after"] === "boolean" ? i["in_band_after"] : null,
    thetaChange: num(i["theta_change"]),
    buyingPowerChange: num(i["buying_power_change"]),
    plainBwdChange: num(i["plain_bwd_change"]),
    newExpiry: str(i["new_expiry"]),
    flags: arr(i["flags"]).map((f) => ({ key: str(rec(f)["key"]) ?? "?", text: str(rec(f)["text"]) ?? "" })),
  };
}

/** The direction card's ideas, passed through. Null when the evaluation carries none. */
function deltaIdeas(v: unknown): ManageDeltaIdeas | null {
  if (v === null || v === undefined) return null;
  const d = rec(v);
  const [low, high] = arr(d["band"]).map(num);
  const together = rec(d["together"]);
  const sum = (x: unknown) => {
    if (x === null || x === undefined) return null;
    const t = rec(x);
    return { ideas: num(t["ideas"]) ?? 0, bwdChange: num(t["bwd_change"]), afterBwd: num(t["after_bwd"]), cash: num(t["cash"]) };
  };
  return {
    bwd: num(d["bwd"]),
    benchmark: str(d["benchmark"]),
    band: typeof low === "number" && typeof high === "number" ? [low, high] : null,
    inside: d["inside"] === true,
    drivers: arr(d["drivers"]).map((raw) => {
      const r = rec(raw);
      return {
        tradeId: str(r["trade_id"]),
        underlying: str(r["underlying"]) ?? "?",
        shape: str(r["shape"]),
        bwd: num(r["bwd"]),
        pmcc: r["pmcc"] === true,
        reason: str(r["reason"]) ?? "",
      };
    }),
    add: arr(d["add"]).map(deltaIdea),
    cut: arr(d["cut"]).map(deltaIdea),
    together: { add: sum(together["add"]), cut: sum(together["cut"]) },
    unquoted: arr(d["unquoted"]).map((raw) => {
      const r = rec(raw);
      return { tradeId: str(r["trade_id"]), underlying: str(r["underlying"]) ?? "?", why: str(r["why"]) ?? "" };
    }),
    error: str(d["error"]),
  };
}

function hedges(v: unknown): ManageHedges | null {
  if (v === null || v === undefined) return null;
  const h = rec(v);
  return {
    target: num(h["target"]),
    need: num(h["need"]),
    root: str(h["root"]),
    expiration: str(h["expiration"]),
    dte: num(h["dte"]),
    error: str(h["error"]),
    suggestions: arr(h["suggestions"]).map((raw): ManageHedgeSuggestion => {
      const s = rec(raw);
      const after = rec(s["after"]);
      const be = rec(after["breakeven"]);
      return {
        kind: str(s["kind"]) ?? "?",
        structure: str(s["structure"]),
        error: str(s["error"]),
        units: num(s["units"]),
        legs: arr(s["legs"]).map((l) => {
          const leg = rec(l);
          return {
            label: str(leg["label"]) ?? "?",
            quantity: num(leg["quantity"]) ?? 0,
            bid: num(leg["bid"]),
            ask: num(leg["ask"]),
            mid: num(leg["mid"]),
            delta: num(leg["delta"]),
          };
        }),
        priceLabel: str(s["price_label"]),
        natural: num(s["natural"]),
        cash: num(s["cash"]),
        maxLoss: num(s["max_loss"]),
        bwdChange: num(s["bwd_change"]),
        thetaChange: num(s["theta_change"]),
        pastCap: s["past_cap"] === true,
        after: Object.keys(after).length
          ? {
              bwd: num(after["bwd"]),
              inBand: typeof after["in_band"] === "boolean" ? after["in_band"] : null,
              theta: num(after["theta"]),
              thetaPctNetLiq: num(after["theta_pct_net_liq"]),
              breakevenPct: num(be["pct"]),
              buyingPowerUsedPct: num(after["buying_power_used_pct"]),
            }
          : null,
      };
    }),
  };
}

/**
 * Which figures each guidance rule's drivers carry (packages/manage `portfolio.guidance`), chosen per
 * rule so a figure is never stated in another's unit: theta drivers carry `theta` ($/day), delta
 * drivers `bwd` (benchmark shares), and concentration drivers BOTH shares, since the rule fires on
 * whichever is larger and taking the first key once showed the smaller theta share as "+0.3".
 */
const DRIVER_FIGURES: Record<string, readonly ManageDriverKind[]> = {
  "portfolio.theta": ["theta"],
  "portfolio.delta": ["bwd"],
  "portfolio.concentration": ["bwd_share", "theta_share"],
  "portfolio.vol_expansion": ["vega_30"],
  "portfolio.dispersion": ["pnl"],
  "portfolio.name_day": ["pnl"],
};
const DRIVER_KINDS: readonly ManageDriverKind[] = ["bwd", "theta", "bwd_share", "theta_share", "vega_30", "pnl"];

/** One driver row with its figures by kind. A rule this reader does not know keeps every figure it
 *  recognises; a key it does not know is dropped rather than shown in a guessed unit. */
function drivers(rule: string | null, row: Record<string, unknown>): ManageGuidance["drivers"][number] {
  const kinds = DRIVER_FIGURES[rule ?? ""] ?? DRIVER_KINDS.filter((k) => k in row);
  return { underlying: str(row["underlying"]) ?? "?", figures: kinds.map((kind) => ({ kind, value: num(row[kind]) })) };
}

const PORTFOLIO_RULES = [
  "theta",
  "delta",
  "breakeven",
  "buying_power",
  "concentration",
  "vol_expansion",
  "dispersion",
  "name_day",
] as const;

/** The range of confidences the evaluation's own ruleset gives the portfolio rules; null when the
 *  evaluation embeds no ruleset (the caption then names no number rather than a stale one). */
function ruleConfidence(rules: Record<string, unknown>): ManagePortfolio["ruleConfidence"] {
  const cfg = rec(rules["portfolio"]);
  const all = PORTFOLIO_RULES.map((r) => num(rec(cfg[r])["confidence"])).filter((c): c is number => c !== null);
  return all.length ? { low: Math.min(...all), high: Math.max(...all) } : null;
}

/** The evidence grades the evaluation's own ruleset gives the portfolio rules, each once, in rule
 *  order; empty before grades. */
function ruleEvidence(rules: Record<string, unknown>): string[] {
  const cfg = rec(rules["portfolio"]);
  const all = PORTFOLIO_RULES.map((r) => str(rec(cfg[r])["evidence"])).filter((g): g is string => g !== null);
  return [...new Set(all)];
}

/** The candidates' sizing caps from the evaluation's ruleset. The notional cap follows
 *  `candidates.size`: the cash figure for a cash basis, the margin figure for any other. */
function candidateCaps(rules: Record<string, unknown>, basis: string | null): ManageCandidates["caps"] {
  const cfg = rec(rec(rules["portfolio"])["candidates"]);
  if (Object.keys(cfg).length === 0) return null;
  const riskByShape: Record<string, number> = {};
  for (const [shape, v] of Object.entries(rec(cfg["per_trade_risk_pct_by_shape"]))) {
    const share = num(v);
    if (share !== null) riskByShape[shape] = share;
  }
  return {
    perTradeRiskPct: num(cfg["per_trade_risk_pct"]),
    riskByShape,
    notionalPerNamePct: num(rec(cfg["notional_per_name_pct"])[basis === "cash" ? "cash" : "margin"]),
    maxNameThetaShare: num(cfg["max_name_theta_share"]),
  };
}

function bpBasis(v: unknown): "cash" | "vix" | null {
  return v === "cash" || v === "vix" ? v : null;
}

function stressBand(v: unknown): ManageStressBand {
  const s = rec(v);
  return {
    ...band(s),
    move: num(s["move"]),
    ivShift: num(s["iv_shift"]),
    pnl: num(s["pnl"]),
    leftOut: strs(s["left_out"]),
    modelled: num(s["modeled"]),
    estimated: num(s["estimated"]),
    trades: arr(s["trades"]).map((raw) => {
      const t = rec(raw);
      return {
        tradeId: str(t["trade_id"]) ?? "?",
        underlying: str(t["underlying"]) ?? "?",
        shape: str(t["shape"]),
        expiration: str(t["expiration"]),
        pnl: num(t["pnl"]),
        estimated: t["estimated"] === true,
        notPriced: strs(t["not_priced"]),
      };
    }),
    notPriced: strs(s["not_priced"]),
    after: arr(s["after"]).map((raw) => {
      const x = rec(raw);
      return {
        expiration: str(x["expiration"]) ?? "?",
        pnl: num(x["pnl"]),
        value: num(x["value"]),
        trades: num(x["trades"]),
        inside: typeof x["inside"] === "boolean" ? x["inside"] : null,
      };
    }),
  };
}

function normalDay(v: unknown): ManageNormalDay | null {
  if (v === null || v === undefined) return null;
  const d = rec(v);
  return {
    movePct: num(d["move_pct"]),
    side: d["side"] === "up" || d["side"] === "down" ? d["side"] : null,
    dollars: num(d["dollars"]),
    pctNetLiq: num(d["pct_net_liq"]),
    partial: d["partial"] === true,
  };
}

/** The portfolio reading, passed through. Absent on an evaluation written before it existed. */
function portfolio(v: unknown, rules: Record<string, unknown>, lev: Leveraged = NO_LEVERAGED): ManagePortfolio | null {
  const p = rec(v);
  if (Object.keys(p).length === 0) return null;
  const kind = rec(p["account_type"]);
  const be = rec(p["breakeven"]);
  const bands = rec(p["bands"]);
  return {
    benchmark: str(p["benchmark"]),
    benchmarkSpot: num(p["benchmark_spot"]),
    complete: p["complete"] === true,
    unmodelledLegs: strs(p["unmodelled_legs"]),
    noBeta: strs(p["no_beta"]),
    accountKind: { marginOrCash: str(kind["margin_or_cash"]), typeName: str(kind["type_name"]) },
    netLiq: num(p["net_liq"]),
    bwd: num(p["bwd"]),
    bwdDollarsPer1pct: num(p["bwd_dollars_per_1pct"]),
    leverage: num(p["leverage"]),
    theta: num(p["theta"]),
    thetaPctNetLiq: num(p["theta_pct_net_liq"]),
    thetaExFront: num(p["theta_ex_front"]),
    frontDte: num(p["front_dte"]),
    vega30: num(p["vega_30"]),
    breakeven:
      be["kind"] === "short_gamma" || be["kind"] === "long_gamma"
        ? { kind: be["kind"], points: num(be["points"]), pct: num(be["pct"]) }
        : null,
    expectedMovePct: num(p["expected_move_pct"]),
    expectedMove: num(p["expected_move"]),
    realisedMove: num(p["realised_move"]),
    buyingPowerUsed: num(p["buying_power_used"]),
    buyingPowerUsedPct: num(p["buying_power_used_pct"]),
    stress: arr(p["stress"]).map((raw) => {
      const s = rec(raw);
      return { shock: num(s["shock"]) ?? 0, pnl: num(s["pnl"]), pctNetLiq: num(s["pct_net_liq"]), leftOut: strs(s["left_out"]) };
    }),
    volExpansion: p["vol_expansion"]
      ? (() => {
          const x = rec(p["vol_expansion"]);
          return { move: num(x["move"]), ivShift: num(x["iv_shift"]), pnl: num(x["pnl"]), pctNetLiq: num(x["pct_net_liq"]) };
        })()
      : null,
    dispersion: p["dispersion"]
      ? (() => {
          const x = rec(p["dispersion"]);
          return {
            sigmas: num(x["sigmas"]),
            horizonDays: num(x["horizon_days"]),
            pnl: num(x["pnl"]),
            pctNetLiq: num(x["pct_net_liq"]),
            names: arr(x["names"]).map((raw) => {
              const n = rec(raw);
              const side = n["side"] === "up" || n["side"] === "down" ? n["side"] : null;
              return { underlying: str(n["underlying"]) ?? "?", movePct: num(n["move_pct"]), side, pnl: num(n["pnl"]) };
            }),
            leftOut: strs(x["left_out"]),
          };
        })()
      : null,
    bands: Object.keys(bands).length
      ? {
          delta: {
            ...band(bands["delta"]),
            basis: str(rec(bands["delta"])["basis"]),
            leverage: num(rec(bands["delta"])["leverage"]),
            leverageLow: num(rec(bands["delta"])["leverage_low"]),
            leverageHigh: num(rec(bands["delta"])["leverage_high"]),
          },
          dispersion: bands["dispersion"] ? band(bands["dispersion"]) : null,
          theta: band(bands["theta"]),
          buyingPower: bands["buying_power"]
            ? {
                ...band(bands["buying_power"]),
                vix: num(rec(bands["buying_power"])["vix"]),
                basis: bpBasis(rec(bands["buying_power"])["basis"]),
              }
            : null,
          stockExposure: bands["stock_exposure"]
            ? {
                ...band(bands["stock_exposure"]),
                puts: num(rec(bands["stock_exposure"])["puts"]),
                shares: num(rec(bands["stock_exposure"])["shares"]),
              }
            : null,
          spreadRisk: bands["spread_risk"] ? { ...band(bands["spread_risk"]), dollars: num(rec(bands["spread_risk"])["dollars"]) } : null,
          cashStress: bands["stress"] ? stressBand(bands["stress"]) : null,
          nameDay: bands["name_day"]
            ? {
                ...band(bands["name_day"]),
                underlying: str(rec(bands["name_day"])["underlying"]),
                over: strs(rec(bands["name_day"])["over"]),
                leftOut: strs(rec(bands["name_day"])["left_out"]),
              }
            : null,
        }
      : null,
    guidance: arr(p["guidance"]).map((raw) => {
      const g = rec(raw);
      return {
        rule: str(g["rule"]) ?? "?",
        confidence: num(g["confidence"]),
        evidence: str(g["evidence"]),
        reason: str(g["reason"]) ?? "",
        drivers: arr(g["drivers"]).map((d) => drivers(str(g["rule"]), rec(d))),
      };
    }),
    ruleConfidence: ruleConfidence(rules),
    ruleEvidence: ruleEvidence(rules),
    underlyings: arr(p["underlyings"]).map((raw) => {
      const u = rec(raw);
      return {
        underlying: str(u["underlying"]) ?? "?",
        beta: num(u["beta"]),
        bwd: num(u["bwd"]),
        theta: num(u["theta"]),
        vega30: num(u["vega_30"]),
        bwdShare: num(u["bwd_share"]),
        thetaShare: num(u["theta_share"]),
        betaDoubt: str(u["beta_doubt"]),
        normalDay: normalDay(u["normal_day"]),
      };
    }),
    hedges: hedges(p["hedges"]),
    deltaIdeas: deltaIdeas(p["delta_ideas"]),
    vix: num(p["vix"]),
    scenarios: scenarios(p["scenarios"]),
    ideas: arr(p["ideas"]).map(idea),
    ladder: ladder(p["ladder"]),
    candidates: candidates(p["candidates"], rules, lev),
    timeSpreads: manageTimeSpreads(p["time_spreads"]),
    brokerCheck: brokerCheck(p["broker_check"]),
  };
}

/** The check against the broker's greeks, passed through; null where the snapshot carried none. */
function brokerCheck(v: unknown): ManageBrokerCheck | null {
  const c = rec(v);
  if (c["available"] !== true) return null;
  return {
    legsCompared: num(c["legs_compared"]) ?? 0,
    legsLeftOut: strs(c["legs_left_out"]),
    bwdOurs: num(c["bwd_ours"]),
    bwdBroker: num(c["bwd_broker"]),
    bwdGap: num(c["bwd_gap"]),
    thetaOurs: num(c["theta_ours"]),
    thetaBroker: num(c["theta_broker"]),
    thetaGap: num(c["theta_gap"]),
    underlyings: arr(c["underlyings"]).map((raw) => {
      const u = rec(raw);
      return {
        underlying: str(u["underlying"]) ?? "?",
        legs: num(u["legs"]) ?? 0,
        bwdGap: num(u["bwd_gap"]),
        thetaGap: num(u["theta_gap"]),
      };
    }),
    legsOnBrokerIv: num(c["legs_on_broker_iv"]),
    expiring: c["expiring"]
      ? (() => {
          const e = rec(c["expiring"]);
          return {
            legs: strs(e["legs"]),
            bwdOurs: num(e["bwd_ours"]),
            bwdBroker: num(e["bwd_broker"]),
            bwdGap: num(e["bwd_gap"]),
            thetaOurs: num(e["theta_ours"]),
            thetaBroker: num(e["theta_broker"]),
            thetaGap: num(e["theta_gap"]),
          };
        })()
      : null,
  };
}

function candidate(v: unknown, lev: Leveraged = NO_LEVERAGED): ManageCandidate {
  const c = rec(v);
  const pu = rec(c["per_unit"]);
  return {
    underlying: str(c["underlying"]) ?? "?",
    kind: str(c["kind"]) ?? "?",
    alternativeTo: str(c["alternative_to"]),
    expiry: str(c["expiry"]),
    dte: num(c["dte"]),
    legs: arr(c["legs"]).map((raw) => {
      const l = rec(raw);
      return {
        strike: num(l["strike"]) ?? 0,
        right: str(l["right"]) ?? "?",
        quantity: num(l["quantity"]) ?? 0,
        bid: num(l["bid"]),
        ask: num(l["ask"]),
        delta: num(l["delta"]),
      };
    }),
    units: num(c["units"]) ?? 0,
    binding: str(c["binding"]),
    riskCapPct: num(c["risk_cap_pct"]),
    perUnit: {
      credit: num(pu["credit"]),
      natural: num(pu["natural"]),
      cash: num(pu["cash"]),
      maxLoss: num(pu["max_loss"]),
      buyingPower: num(pu["buying_power"]),
      stressLoss: num(pu["stress_loss"]),
      theta: num(pu["theta"]),
      bwd: num(pu["bwd"]),
    },
    thetaPerBp: num(c["theta_per_bp"]),
    earningsDate: str(c["earnings_date"]),
    earningsUnknown: c["earnings_unknown"] === true,
    alternative: c["alternative"] ? candidate(c["alternative"], lev) : null,
    leveraged: lev.get(str(c["underlying"]) ?? "") ?? null,
    heldSameExpiry: c["held_same_expiry"] === true,
    stressAfterPct: num(c["stress_after_pct"]),
    odds: c["odds"]
      ? {
          pLoss: num(rec(c["odds"])["p_loss"]),
          pMaxLoss: num(rec(c["odds"])["p_max_loss"]),
          breakEven: num(rec(c["odds"])["break_even"]),
          entryCost: num(rec(c["odds"])["entry_cost"]),
          entryCostShare: num(rec(c["odds"])["entry_cost_share"]),
        }
      : null,
    ifRoom: c["if_room"] ? candidateRoom(c["if_room"]) : null,
  };
}

const BP_LEVELS: ReadonlySet<string> = new Set(["ok", "over", "far_over"]);

function candidateRoom(v: unknown): ManageCandidateRoom {
  const r = rec(v);
  const level = str(r["bp_level"]);
  return {
    units: num(r["units"]) ?? 0,
    binding: str(r["binding"]),
    bpAfterPct: num(r["bp_after_pct"]),
    bpCapPct: num(r["bp_cap_pct"]),
    bpLevel: level !== null && BP_LEVELS.has(level) ? (level as ManageBpLevel) : null,
    thetaAfterPct: num(r["theta_after_pct"]),
    thetaCeilingPct: num(r["theta_ceiling_pct"]),
    thetaOver: r["theta_over"] === true,
  };
}

function candidates(v: unknown, rules: Record<string, unknown>, lev: Leveraged = NO_LEVERAGED): ManageCandidates | null {
  if (v === null || v === undefined) return null;
  const c = rec(v);
  const excluded: Record<string, number> = {};
  for (const [k, n] of Object.entries(rec(c["excluded"]))) {
    const x = num(n);
    if (x !== null) excluded[k] = x;
  }
  return {
    sourceSession: str(c["source_session"]),
    takenAt: str(c["taken_at"]),
    accountBasis: str(c["account_basis"]),
    names: num(c["names"]),
    excluded,
    stressHold: c["stress_hold"] === true,
    fits: arr(c["fits"]).map((x) => candidate(x, lev)),
    fitsTotal: num(c["fits_total"]) ?? 0,
    tooBig: arr(c["too_big"]).map((x) => candidate(x, lev)),
    tooBigTotal: num(c["too_big_total"]) ?? 0,
    waiting: arr(c["waiting"]).map((x) => candidate(x, lev)),
    waitingTotal: num(c["waiting_total"]) ?? 0,
    bpUsedPct: num(c["bp_used_pct"]),
    bpCapPct: num(c["bp_cap_pct"]),
    bpWarnOver: num(c["bp_warn_over"]),
    error: str(c["error"]),
    caps: candidateCaps(rules, str(c["account_basis"])),
    exEarnings: exEarnings(c["ex_earnings"], rules, lev),
  };
}

function exEarnings(v: unknown, rules: Record<string, unknown>, lev: Leveraged): ManageExEarnings | null {
  if (v === null || v === undefined) return null;
  const e = rec(v);
  const error = str(e["error"]);
  return {
    trades: arr(e["trades"]).map((x) => String(x)),
    unpriced: arr(e["unpriced"]).map((x) => String(x)),
    dollars: num(e["dollars"]),
    error,
    // Manage writes the list's own fields beside the totals; a refused one has none.
    list: error === null && "fits" in e ? { ...candidates({ ...e, ex_earnings: null }, rules, lev)!, exEarnings: null } : null,
  };
}

function nums(v: unknown): Array<number | null> {
  return arr(v).map((x) => num(x));
}

function matrixRows(v: unknown): Array<{ ivShift: number; pnl: Array<number | null> }> {
  return arr(v).map((raw) => {
    const row = rec(raw);
    return { ivShift: num(row["iv_shift"]) ?? 0, pnl: nums(row["pnl"]) };
  });
}

function horizon(raw: unknown): ManageMatrixHorizon {
  const h = rec(raw);
  const r = h["realistic"] === null || h["realistic"] === undefined ? null : rec(h["realistic"]);
  return {
    horizonDays: num(h["horizon_days"]) ?? 0,
    windowDays: num(h["window_days"]),
    matrix: matrixRows(h["matrix"]),
    realistic: r
      ? { ivShift: nums(r["iv_shift"]), vixMultiple: nums(r["vix_multiple"]), windows: nums(r["windows"]), pnl: nums(r["pnl"]) }
      : null,
  };
}

function idea(raw: unknown): ManageIdea {
  const i = rec(raw);
  const e = i["effect"] === null || i["effect"] === undefined ? null : rec(i["effect"]);
  return {
    key: str(i["key"]) ?? "",
    header: str(i["header"]) ?? "",
    subheader: str(i["subheader"]) ?? "",
    explanation: str(i["explanation"]) ?? "",
    trades: strs(i["trades"]),
    effect: e
      ? {
          change: str(e["change"]) ?? "",
          basis: str(e["basis"]) ?? "iv_held",
          moves: nums(e["moves"]).filter((x): x is number => x !== null),
          before: nums(e["before"]),
          after: nums(e["after"]),
          worstBefore: num(e["worst_before"]),
          worstAfter: num(e["worst_after"]),
          thetaBefore: num(e["theta_before"]),
          thetaAfter: num(e["theta_after"]),
        }
      : null,
  };
}

function scenarios(v: unknown): ManageScenarios | null {
  const s = rec(v);
  if (Object.keys(s).length === 0) return null;
  const graph = rec(s["graph"]);
  const real = s["realistic"] === null || s["realistic"] === undefined ? null : rec(s["realistic"]);
  return {
    moves: nums(s["moves"]).filter((x): x is number => x !== null),
    ivShiftWeighting: str(s["iv_shift_weighting"]),
    matrix: matrixRows(s["matrix"]),
    horizons: arr(s["horizons"]).map(horizon),
    realistic: real
      ? {
          enabled: real["enabled"] === true,
          source: str(real["source"]),
          since: str(real["since"]),
          through: str(real["through"]),
          vix: num(real["vix"]),
          error: str(real["error"]),
        }
      : null,
    graph: {
      moves: nums(graph["moves"]).filter((x): x is number => x !== null),
      curves: arr(graph["curves"]).map((raw) => {
        const c = rec(raw);
        return { horizonDays: num(c["horizon_days"]) ?? 0, pnl: nums(c["pnl"]) };
      }),
    },
    leftOut: strs(s["left_out"]),
  };
}

function ladder(v: unknown): ManageLadder | null {
  const l = rec(v);
  if (Object.keys(l).length === 0) return null;
  const e = rec(l["earnings"]);
  return {
    expiries: arr(l["expiries"]).map((raw) => {
      const x = rec(raw);
      return {
        expiration: str(x["expiration"]) ?? "?",
        trades: strs(x["trades"]),
        downside: num(x["downside"]),
        downsideUnknown: num(x["downside_unknown"]) ?? 0,
        theta: num(x["theta"]),
      };
    }),
    earnings: {
      trades: strs(e["trades"]),
      theta: num(e["theta"]),
      thetaShare: num(e["theta_share"]),
      downside: num(e["downside"]),
      byDate: arr(e["by_date"]).map((raw) => {
        const d = rec(raw);
        return { date: str(d["date"]) ?? "?", trades: strs(d["trades"]), downside: num(d["downside"]) };
      }),
      reports: arr(e["reports"]).map((raw) => {
        const r = rec(raw);
        return {
          tradeId: str(r["trade_id"]) ?? "?",
          underlying: str(r["underlying"]) ?? "?",
          date: str(r["date"]) ?? "?",
          timeOfDay: str(r["time_of_day"]),
          expiration: str(r["expiration"]),
          downside: num(r["downside"]),
        };
      }),
    },
  };
}

/** One side's money; null when any column is unread, never a zero. */
function sourceMoney(v: unknown): ManageMoney | null {
  if (v === null || v === undefined) return null;
  const m = rec(v);
  const [gross, fees, settlement, net] = [num(m["gross"]), num(m["fees"]), num(m["settlement"]), num(m["net"])];
  return gross === null || fees === null || settlement === null || net === null ? null : { gross, fees, settlement, net };
}

function pnlPeriod(v: unknown): ManagePnlPeriod {
  const p = rec(v);
  return {
    id: str(p["id"]) ?? str(p["month"]) ?? "?",
    partial: p["partial"] === true,
    from: str(p["from"]),
    to: str(p["to"]),
    positions: sourceMoney(p["positions"]),
    zeroDte: sourceMoney(p["zero_dte"]),
    byName: arr(p["by_name"]).flatMap((raw) => {
      const m = sourceMoney(raw);
      return m ? [{ underlying: str(rec(raw)["underlying"]) ?? "?", ...m }] : [];
    }),
    byDay: arr(p["by_day"]).flatMap((raw) => {
      const m = sourceMoney(raw);
      return m ? [{ day: str(rec(raw)["day"]) ?? "?", underlying: str(rec(raw)["underlying"]) ?? "?", ...m }] : [];
    }),
    netLiqChange: num(p["net_liq_change"]),
    deposits: num(p["deposits"]),
    income: num(p["income"]),
    unexplained: num(p["unexplained"]),
    error: str(p["error"]),
  };
}

/** Where the P&L came from, passed through; null where the evaluation carries none. */
function pnlSource(v: unknown): ManagePnlSource | null {
  if (v === null || v === undefined) return null;
  const s = rec(v);
  return {
    periods: arr(s["periods"]).map(pnlPeriod),
    months: arr(s["months"]).map(pnlPeriod),
    zeroDteUnderlyings: strs(s["zero_dte_underlyings"]),
    error: str(s["error"]),
  };
}

function account(v: unknown, rules: Record<string, unknown>, lev: Leveraged = NO_LEVERAGED): ManageAccount {
  const a = rec(v);
  const counts: Partial<Record<ManageAction, number>> = {};
  for (const [k, n] of Object.entries(rec(a["counts"]))) {
    const c = num(n);
    if (c !== null && ACTIONS.includes(k as ManageAction)) counts[k as ManageAction] = c;
  }
  return {
    account: accountName(a),
    login: str(a["login"]) ?? "main",
    loginLabel: str(a["login_label"]),
    accountKey: str(a["account_key"]),
    role: str(a["role"]),
    error: str(a["error"]),
    netLiq: num(a["net_liq"]),
    maintenance: num(a["maintenance"]),
    buyingPower: num(a["buying_power"]),
    riskBudget: num(a["risk_budget"]),
    pnlGross: num(a["pnl_gross"]),
    counts,
    trades: arr(a["trades"]).map(trade),
    excluded: arr(a["excluded"]).map((raw) => {
      const e = rec(raw);
      return {
        underlying: str(e["underlying"]) ?? "?",
        legs: num(e["legs"]) ?? 0,
        reason: str(e["reason"]) ?? "",
        expired: num(e["expired"]) ?? 0,
      };
    }),
    pnlSource: pnlSource(a["pnl_source"]),
    portfolio: portfolio(a["portfolio"], rules, lev),
    wheel: wheel(a["wheel"]),
    pmcc: pmcc(a["pmcc"], rules),
    premium: premium(a["premium"]),
    ledger: ledger(a["ledger"]),
    attention: attention(a["attention"]),
    payoff: payoff(a["payoff"]),
    limits: limits(a["limits"]),
  };
}

/** Your limits beside the book, passed through; null on an evaluation from before them. */
function limits(v: unknown): ManageLimits | null {
  if (v === null || v === undefined) return null;
  const l = rec(v);
  const d = rec(l["day_loss"]);
  return {
    rows: arr(l["rows"]).map((raw) => {
      const r = rec(raw);
      return {
        id: str(r["id"]) ?? "?",
        label: str(r["label"]) ?? "?",
        unit: str(r["unit"]) ?? "",
        value: num(r["value"]),
        low: num(r["low"]),
        high: num(r["high"]),
        source: str(r["source"]) ?? "none",
        state: str(r["state"]) ?? "unknown",
      };
    }),
    unknownNames: strs(l["unknown_names"]),
    dayLoss: { pnl: num(d["pnl"]), alert: num(d["alert"]), crossed: flag(d["crossed"]), why: str(d["why"]) },
  };
}

/** A list of numbers, or null when any entry is not one: a point is never filled in as zero. */
function allNums(v: unknown): number[] | null {
  const out = arr(v).map((x) => num(x));
  return out.every((x): x is number => x !== null) ? out : null;
}

/** Each held name's payoff, passed through; null when the evaluation carries none (before 2026-11-04).
 *  A curve with an unreadable point reads as not drawn, as manage writes a curve it cannot draw. */
function payoff(v: unknown): ManagePayoff | null {
  if (v === null || v === undefined) return null;
  return {
    names: arr(rec(v)["names"]).map((raw): ManagePayoffName => {
      const n = rec(raw);
      const grid = allNums(n["grid"]) ?? [];
      return {
        underlying: str(n["underlying"]) ?? "?",
        spot: num(n["spot"]),
        model: str(n["model"]) ?? "?",
        divYield: num(n["div_yield"]),
        yieldSource: str(n["yield_source"]),
        why: str(n["why"]),
        rate: num(n["rate"]),
        cost: num(n["cost"]),
        pnlNow: num(n["pnl_now"]),
        grid,
        curves: arr(n["curves"]).map((c) => {
          const x = rec(c);
          const pnl = allNums(x["pnl"]);
          return {
            label: str(x["label"]) ?? "",
            date: str(x["date"]) ?? "",
            days: num(x["days"]) ?? 0,
            expiry: x["expiry"] === true,
            pnl: pnl !== null && pnl.length === grid.length && grid.length > 0 ? pnl : null,
          };
        }),
        breakevens: allNums(n["breakevens"]) ?? [],
        legs: arr(n["legs"]).map((l) => {
          const x = rec(l);
          return { leg: str(x["leg"]) ?? "?", quantity: num(x["quantity"]), mid: num(x["mid"]), iv: num(x["iv"]) };
        }),
      };
    }),
  };
}

function attentionLeg(v: unknown): ManageAttentionLeg {
  const x = rec(v);
  return {
    underlying: str(x["underlying"]) ?? "?",
    symbol: str(x["symbol"]),
    leg: str(x["leg"]) ?? "?",
    right: str(x["right"]) ?? "?",
    strike: num(x["strike"]),
    expiration: str(x["expiration"]) ?? "",
    dte: num(x["dte"]) ?? 0,
    quantity: num(x["quantity"]) ?? 0,
    spot: num(x["spot"]),
    distance: num(x["distance"]),
    mid: num(x["mid"]),
    extrinsic: num(x["extrinsic"]),
  };
}

/** Needs a look, passed through; null when the evaluation carries none (before 2026-11-04). */
function attention(v: unknown): ManageAttention | null {
  if (v === null || v === undefined) return null;
  const a = rec(v);
  return {
    nearPct: num(a["near_pct"]),
    expiringDays: num(a["expiring_days"]),
    items: arr(a["items"]).map((raw) => {
      const x = rec(raw);
      return { ...attentionLeg(raw), level: str(x["level"]) ?? "?", why: str(x["why"]) ?? "" };
    }),
    expiring: arr(a["expiring"]).map(attentionLeg),
    costCall: costCall(a["cost_call"]),
    intent: arr(a["intent"]).flatMap(attentionIntent),
  };
}

/** One trade asked what it is for, passed through; an item with no known kind or scope is left out. */
function attentionIntent(v: unknown): ManageAttentionIntent[] {
  const x = rec(v);
  const kind = x["kind"] === "wheel" || x["kind"] === "pmcc" ? x["kind"] : null;
  const scope = x["scope"] === "trade" || x["scope"] === "name" || x["scope"] === "contract" ? x["scope"] : null;
  // A put is answered on its trade or its name, a diagonal on its long's contract: a pairing manage never writes
  // otherwise is not a question this page can put.
  if (kind === null || scope === null || (kind === "pmcc") !== (scope === "contract")) return [];
  return [
    {
      tradeId: str(x["trade_id"]),
      underlying: str(x["underlying"]) ?? "?",
      kind,
      shape: str(x["shape"]),
      legs: strs(x["legs"]),
      scope,
      suggested: str(x["suggested"]),
      evidence: strs(x["evidence"]),
      note: str(x["note"]),
    },
  ];
}

const COST_CALL_STATUS: readonly ManageCostCallRow["status"][] = ["pays", "below", "no quote"];

/** The cost-strike call reading, passed through; null when the evaluation carries none. A status
 *  manage did not write reads as "no quote": a row is never shown as under the bar on a guess. */
function costCall(v: unknown): ManageCostCall | null {
  if (v === null || v === undefined) return null;
  const c = rec(v);
  return {
    enabled: c["enabled"] === true,
    minBidPct: num(c["min_bid_pct"]) ?? 0,
    takenAt: str(c["taken_at"]),
    rows: arr(c["rows"]).map((raw) => {
      const r = rec(raw);
      const status = COST_CALL_STATUS.find((s) => s === r["status"]) ?? "no quote";
      return {
        underlying: str(r["underlying"]) ?? "?",
        shares: num(r["shares"]) ?? 0,
        contracts: num(r["contracts"]) ?? 0,
        effectiveCost: num(r["effective_cost"]) ?? 0,
        spot: num(r["spot"]),
        minBidPct: num(r["min_bid_pct"]) ?? 0,
        expiration: str(r["expiration"]),
        dte: num(r["dte"]),
        window: str(r["window"]),
        strike: num(r["strike"]),
        bid: num(r["bid"]),
        ask: num(r["ask"]),
        bidPct: num(r["bid_pct"]),
        credit: num(r["credit"]),
        source: str(r["source"]),
        status,
        why: str(r["why"]),
      };
    }),
  };
}

function ledgerBucket(v: unknown): ManageLedgerBucket {
  const b = rec(v);
  return {
    puts: num(b["puts"]) ?? 0,
    calls: num(b["calls"]) ?? 0,
    shares: num(b["shares"]) ?? 0,
    dividends: num(b["dividends"]) ?? 0,
    fees: num(b["fees"]) ?? 0,
    net: num(b["net"]) ?? 0,
    legs: num(b["legs"]) ?? 0,
  };
}

function ledgerWindows(v: unknown): Partial<Record<ManageLedgerWindow, ManageLedgerBucket>> {
  const w = rec(v);
  const out: Partial<Record<ManageLedgerWindow, ManageLedgerBucket>> = {};
  for (const k of LEDGER_WINDOWS) if (w[k] !== undefined) out[k] = ledgerBucket(w[k]);
  return out;
}

/** The ledger, passed through; null when the evaluation carries none (before 2026-11-04). */
function ledger(v: unknown): ManageLedger | null {
  if (v === null || v === undefined) return null;
  const l = rec(v);
  const ex = rec(l["excluded"]);
  const z = rec(ex["zero_dte"]);
  const u = rec(ex["unmatched"]);
  const o = rec(ex["outside_wheel"]);
  return {
    error: str(l["error"]),
    scope: Array.isArray(l["scope"]) ? strs(l["scope"]) : null,
    historyFrom: str(l["history_from"]),
    rows: num(l["rows"]),
    windows: ledgerWindows(l["windows"]),
    months: arr(l["months"]).map((raw) => {
      const m = rec(raw);
      const b = ledgerBucket(m);
      return {
        month: str(m["month"]) ?? "",
        puts: b.puts,
        calls: b.calls,
        shares: b.shares,
        dividends: b.dividends,
        fees: b.fees,
        net: b.net,
      };
    }),
    names: arr(l["names"]).map((raw) => {
      const n = rec(raw);
      return { underlying: str(n["underlying"]) ?? "?", windows: ledgerWindows(n["windows"]) };
    }),
    lots: arr(l["lots"]).map((raw) => {
      const x = rec(raw);
      return {
        underlying: str(x["underlying"]) ?? "?",
        symbol: str(x["symbol"]) ?? "?",
        right: str(x["right"]) ?? "?",
        opened: str(x["opened"]),
        closed: str(x["closed"]) ?? "",
        how: str(x["how"]) ?? "",
        net: num(x["net"]) ?? 0,
        fees: num(x["fees"]) ?? 0,
      };
    }),
    open: arr(l["open"]).map((raw) => {
      const x = rec(raw);
      return {
        underlying: str(x["underlying"]) ?? "?",
        symbol: str(x["symbol"]) ?? "?",
        right: str(x["right"]) ?? "?",
        opened: str(x["opened"]),
        quantity: num(x["quantity"]),
        net: num(x["net"]) ?? 0,
      };
    }),
    excluded: {
      zeroDte: { legs: num(z["legs"]) ?? 0, net: num(z["net"]) ?? 0, underlyings: strs(z["underlyings"]) },
      unmatched: { legs: num(u["legs"]) ?? 0, net: num(u["net"]) ?? 0 },
      outsideWheel: { legs: num(o["legs"]) ?? 0, net: num(o["net"]) ?? 0, underlyings: strs(o["underlyings"]) },
    },
  };
}

function premium(v: unknown): ManagePremium | null {
  if (v === null || v === undefined) return null;
  const p = rec(v);
  const t = rec(p["target"]);
  const w = p["week"] ? rec(p["week"]) : null;
  const u = p["unmatched"] ? rec(p["unmatched"]) : null;
  const z = p["zero_dte"] ? rec(p["zero_dte"]) : null;
  return {
    target: { pctNlv: num(t["pct_nlv"]), dollars: num(t["dollars"]), theta: num(t["theta"]), ratio: num(t["ratio"]) },
    error: str(p["error"]),
    historyFrom: str(p["history_from"]),
    months: arr(p["months"]).map((raw) => {
      const m = rec(raw);
      return {
        month: str(m["month"]) ?? "",
        collected: num(m["collected"]),
        orders: num(m["orders"]) ?? 0,
        kept: num(m["kept"]),
        closed: num(m["closed"]) ?? 0,
      };
    }),
    week: w
      ? {
          from: str(w["from"]),
          collected: num(w["collected"]),
          orders: num(w["orders"]) ?? 0,
          kept: num(w["kept"]),
          closed: num(w["closed"]) ?? 0,
        }
      : null,
    unmatched: u ? { legs: num(u["legs"]) ?? 0, net: num(u["net"]) } : null,
    zeroDte: z ? { legs: num(z["legs"]) ?? 0, net: num(z["net"]), underlyings: strs(z["underlyings"]) } : null,
  };
}

/** The watchdog's word on the newest snapshot's version (`watchdog._check_manage_snapshot`): its WARN
 *  message, or null. Read from the watchdog's last run rather than judged here, so the tab and the
 *  alert cannot disagree -- only the watchdog runs the code that knows the version it takes. */
function snapshotStale(config: ConsoleConfig): string | null {
  const findings = arr(rec(readJson(config.paths.watchdogLast))["findings"]);
  const f = findings.map(rec).find((x) => x["key"] === "manage.snapshot_version");
  return f && f["status"] === "WARN" ? str(f["message"]) : null;
}

/** {symbol: leveraged | inverse | volatility}: the badge technicals' income lists carry from the
 *  declared fund list (`leveraged_funds.json`), for the session's own lists. A candidate is badged
 *  from the same declaration the Screeners tabs show, never a second list. Empty when the session
 *  has no lists, or they were built before the badge. */
type Leveraged = ReadonlyMap<string, string>;
const NO_LEVERAGED: Leveraged = new Map();

function leveragedFor(config: ConsoleConfig, session: string): Leveraged {
  const doc = rec(readJson(path.join(config.paths.technicalsDir ?? "", "income-lists", `${session}.json`)));
  const out = new Map<string, string>();
  for (const rows of Object.values(rec(doc["lists"]))) {
    for (const r of arr(rows).map(rec)) {
      const sym = str(r["symbol"]);
      const kind = str(r["leveraged"]);
      if (sym !== null && kind !== null) out.set(sym, kind);
    }
  }
  return out;
}

/**
 * The bands across every stored evaluation, oldest first: each session's own bounds and reading, as
 * that day's evaluation stated them. Sessions before the reading carried bands are left out, and an
 * unreadable file is skipped rather than drawn as a gap at zero.
 */
/** One stored evaluation's bands, per account, kept against the file's stamp. The history walks every
 *  evaluation on each poll; only today's changes, so an old one is read once and its summary kept (the
 *  summary, not the megabyte document). */
const bandsBySession = new Map<string, { stamp: string; rows: { account: string; row: ManageBandsSession }[] }>();

function bandsOf(file: string, session: string): { account: string; row: ManageBandsSession }[] | null {
  const stamp = evalStamp(file);
  if (stamp === null) {
    bandsBySession.delete(file);
    return null;
  }
  const hit = bandsBySession.get(file);
  if (hit !== undefined && hit.stamp === stamp) return hit.rows;
  const doc = parseEvalDoc(file);
  if (doc === null) {
    bandsBySession.delete(file);
    return null;
  }
  const rows: { account: string; row: ManageBandsSession }[] = [];
  for (const a of arr(doc["accounts"])) {
    const p = rec(rec(a)["portfolio"]);
    const bands = rec(p["bands"]);
    if (Object.keys(bands).length === 0) continue;
    rows.push({
      account: accountName(rec(a)) ?? "account",
      row: {
        session,
        netLiq: num(p["net_liq"]),
        theta: num(p["theta_ex_front"]) ?? num(p["theta"]),
        delta: bands["delta"] ? band(bands["delta"]) : null,
        thetaPct: bands["theta"] ? band(bands["theta"]) : null,
        buyingPower: bands["buying_power"] ? band(bands["buying_power"]) : null,
        stress: bands["stress"] ? band(bands["stress"]) : null,
      },
    });
  }
  bandsBySession.set(file, { stamp, rows });
  return rows;
}

export function readManageBandsHistory(config: ConsoleConfig): ManageBandsHistoryPayload {
  const byAccount = new Map<string, ManageBandsSession[]>();
  for (const session of listSessions(config)) {
    const rows = bandsOf(evalFile(config.paths.manageDir, session), session);
    if (rows === null) continue;
    for (const { account, row } of rows) byAccount.set(account, [...(byAccount.get(account) ?? []), row]);
  }
  return { accounts: [...byAccount].map(([account, sessions]) => ({ account, sessions })) };
}

export function readManage(config: ConsoleConfig, session?: string): ManagePayload {
  const sessions = listSessions(config);
  const wanted = session && sessions.includes(session) ? session : sessions[sessions.length - 1];
  const newest = wanted !== undefined && wanted === sessions[sessions.length - 1];
  const empty: ManagePayload = {
    session: null,
    sessions,
    snapshotGeneratedAt: null,
    ok: false,
    error: null,
    metricsError: null,
    transactionsError: null,
    ruleset: null,
    rulesSource: null,
    ruleWarnings: [],
    rules: null,
    accounts: [],
    snapshotStale: null,
    preOpen: null,
    early: null,
  };
  if (!wanted) return empty;
  const doc = readEvalDoc(config.paths.manageDir, wanted);
  if (doc === null) {
    return { ...empty, session: wanted, error: `eval-${wanted}.json is unreadable` };
  }
  return {
    session: wanted,
    sessions,
    snapshotGeneratedAt: str(doc["snapshot_generated_at"]),
    ok: doc["ok"] === true,
    error: str(doc["error"]),
    metricsError: str(doc["metrics_error"]),
    transactionsError: str(doc["transactions_error"]),
    ruleset: str(doc["ruleset"]),
    rulesSource: str(doc["rules_source"]),
    ruleWarnings: strs(doc["rule_warnings"]),
    rules: Object.keys(rec(doc["rules"])).length ? rec(doc["rules"]) : null,
    accounts: arr(doc["accounts"]).map((a) => account(a, rec(doc["rules"]), leveragedFor(config, wanted))),
    snapshotStale: newest ? snapshotStale(config) : null,
    preOpen: doc["pre_open"]
      ? { takenAt: str(rec(doc["pre_open"])["taken_at"]), expiringUnpriced: strs(rec(doc["pre_open"])["expiring_unpriced"]) }
      : null,
    early: doc["early"] ? { takenAt: str(rec(doc["early"])["taken_at"]), verdictsFrom: str(rec(doc["early"])["verdicts_from"]) } : null,
  };
}

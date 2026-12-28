import type {
  LadderDay,
  LadderDayFill,
  LadderDayGap,
  LadderDayNextBuy,
  LadderDaySkip,
  LadderLiveDay,
  LadderLiveGate,
  LadderLiveStatus,
} from "@console/shared";
import { fmtCash, fmtMoney } from "../../lib/format";
import { price } from "./ladderModels";

/**
 * The words of the ladder's today tab, from the module's own day read (`cli day`). Pure: every fold,
 * figure and level is the module's; this file joins them into sentences and picks what a row says.
 * Nothing here adds arms together: they trade the same fills.
 */

const p2 = (v: number | null | undefined): string => price(v ?? null);
export { price };

/** A signed money figure, the console's own spelling (`fmtCash`): `+$39.13`, `-$21.90`, `$0.00`. */
export const signed = (v: number | null | undefined): string => fmtCash(v ?? null);

const plural = (n: number, one: string, many = `${one}s`) => `${String(n)} ${n === 1 ? one : many}`;

/** The loop disarmed itself at the end of its day (`past_disarm_at`, `past_disarm_at_gates_unmet`,
 *  core's `past_disarm_time`), as opposed to a person or another stop. */
export const isSelfDisarm = (reason: string | null | undefined): boolean => typeof reason === "string" && reason.startsWith("past_disarm");

/** An arm's drop as the page says it: `7%`. The config's figure, 7% when the read has none. */
export const dropText = (drop: number | undefined): string => `${String(Math.round((drop ?? 0.07) * 1000) / 10)}%`;

export function longDate(iso: string): string {
  const d = new Date(`${iso}T12:00:00Z`);
  return d.toLocaleDateString("en-US", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });
}

/** The gaps every fund shared, merged: one row per stretch, naming the funds it covered. */
export function sharedGaps(day: LadderDay): { gap: LadderDayGap; funds: string[] }[] {
  const out = new Map<string, { gap: LadderDayGap; funds: string[] }>();
  for (const [symbol, f] of Object.entries(day.funds)) {
    for (const g of f.gaps) {
      const key = `${g.start}|${g.end}|${g.kind}`;
      const hit = out.get(key) ?? { gap: g, funds: [] };
      hit.funds.push(symbol);
      out.set(key, hit);
    }
  }
  return [...out.values()].sort((a, b) => a.gap.start.localeCompare(b.gap.start));
}

/** The highest level an arm rests at next for a fund: the one the price meets first. */
export function nearestLevel(rows: LadderDayNextBuy[] | undefined): LadderDayNextBuy | null {
  const priced = (rows ?? []).filter((r) => r.price !== null);
  return priced.length === 0 ? null : priced.reduce((a, b) => ((a.price ?? 0) >= (b.price ?? 0) ? a : b));
}

export interface Closest {
  symbol: string;
  lowAsk: number;
  lowAt: string | null;
  level: number;
  pct: number;
}

/** Per fund, how far the session's lowest ask stayed above the nearest buy level, closest first. */
export function closest(day: LadderDay): Closest[] {
  const out: Closest[] = [];
  for (const [symbol, f] of Object.entries(day.funds)) {
    const lvl = nearestLevel(day.next_buys[symbol]);
    if (f.low_ask === null || lvl?.price == null) continue;
    out.push({ symbol, lowAsk: f.low_ask, lowAt: f.low_at, level: lvl.price, pct: ((f.low_ask - lvl.price) / f.low_ask) * 100 });
  }
  return out.sort((a, b) => a.pct - b.pct);
}

function lotCount(fills: LadderDayFill[]): number {
  return fills.reduce((n, f) => n + f.lots.length, 0);
}

export interface DayTile {
  k: string;
  v: string;
  s: string;
  tone?: "pos" | "neg" | "warn" | "dim";
}

export interface PaperStory {
  headline: string;
  sub: string;
  /** The session's quotes tile: the strip carries it. */
  quotes: DayTile;
}

export interface LiveStory {
  headline: string;
  /** The headline after its armed sentence, for a line that states the arm its own way. */
  rest: string;
  tiles: DayTile[];
}

/** The session in a sentence, a line under it, and its quotes tile (the strip leads with it). */
export function paperStory(day: LadderDay): PaperStory {
  const buys = day.fills.filter((f) => f.side === "buy");
  const sells = day.fills.filter((f) => f.side === "sell");
  const gaps = sharedGaps(day).filter((g) => g.gap.kind === "no_quotes" || g.gap.kind === "no_ticks");
  const first = gaps[0];
  const opening = first !== undefined && first.gap.start === day.hours.start ? first : undefined;
  const near = closest(day);
  const ticks = Object.values(day.funds).reduce((n, f) => n + f.ticks, 0);
  const parts: string[] = [];
  if (ticks === 0) parts.push("The loop recorded no quote this session.");
  else if (opening !== undefined) parts.push(`No quotes until ${opening.gap.end}.`);
  if (buys.length === 0 && sells.length === 0) {
    if (ticks > 0)
      parts.push(
        opening !== undefined
          ? "After that, no buy level or target was reached."
          : "A quiet day: no buy level or target was reached. Nothing bought, nothing sold.",
      );
  } else {
    const b = buys.length === 0 ? "Nothing bought" : `${plural(lotCount(buys), "lot")} bought on ${plural(buys.length, "fill")}`;
    const s = sells.length === 0 ? "nothing sold" : `${plural(lotCount(sells), "lot")} sold on ${plural(sells.length, "fill")}`;
    parts.push(`${b}, ${s}.`);
  }
  const headline = parts.join(" ");

  let sub = "";
  if (buys.length === 0 && near.length > 0) {
    sub =
      near
        .map(
          (c, i) =>
            `${i === 0 ? `${c.symbol} came closest` : c.symbol} at ${c.lowAt ?? "?"}: ${p2(c.lowAsk)} against a buy at ${p2(c.level)}`,
        )
        .join("; ") + ".";
  } else if (buys.length > 0) {
    const lows = Object.entries(day.funds)
      .filter(([, f]) => f.low_ask !== null)
      .map(([s, f]) => `${s} fell to ${p2(f.low_ask)} at ${f.low_at ?? "?"}`);
    sub = lows.length > 0 ? `${lows.join("; ")}.` : "";
  }
  if (day.skipped.length > 0) {
    const arms = [...new Set(day.skipped.flatMap((s) => s.arms))];
    sub += `${sub ? " " : ""}${arms.join(" and ")} passed on levels ${arms.length === 1 ? "it" : "they"} reached, at a cap.`;
  }

  const anyGap = gaps.length > 0;
  const firstAt =
    Object.values(day.funds)
      .map((f) => f.first_at)
      .filter((x): x is string => x !== null)
      .sort()[0] ?? null;
  const lastAt =
    Object.values(day.funds)
      .map((f) => f.last_at)
      .filter((x): x is string => x !== null)
      .sort()
      .pop() ?? null;
  const quotes: DayTile =
    ticks === 0
      ? { k: "Quotes", v: "none", s: "nothing recorded", tone: "warn" }
      : anyGap
        ? {
            k: "Quotes",
            v: opening !== undefined ? `from ${opening.gap.end}` : plural(gaps.length, "gap"),
            s: gaps.map((g) => `${g.gap.start}–${g.gap.end}`).join(", "),
            tone: "warn",
          }
        : {
            k: "Quotes",
            v: "full day",
            s: `${firstAt ?? "?"}–${lastAt ?? "?"} · ${plural(Math.max(0, ...Object.values(day.funds).map((f) => f.ticks)), "tick")}, none missing`,
            tone: "pos",
          };
  return { headline, sub, quotes };
}

/** The arm the page leads with: the one picked in the header, else live's paper twin (it trades what
 *  live trades), else the live arm, else the first. */
export function focalArm(day: LadderDay, picked: string | null): LadderDay["arms"][number] | null {
  return (
    day.arms.find((a) => a.arm === picked) ?? day.arms.find((a) => a.twin === true) ?? day.arms.find((a) => a.live) ?? day.arms[0] ?? null
  );
}

/** An arm's open lots, by fund and cost: `SOXL ×22, ×24 at 40.86 · TQQQ ×20 at 49.91`. */
export function openLotsText(lots: LadderDay["arms"][number]["open_lots"]): string {
  const groups = new Map<string, number[]>();
  for (const l of lots) {
    const key = `${l.symbol}|${p2(l.cost)}`;
    groups.set(key, [...(groups.get(key) ?? []), l.shares]);
  }
  return [...groups.entries()]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([key, shares]) => {
      const [symbol, cost] = key.split("|");
      return `${symbol ?? ""} ${shares.map((n) => `×${String(n)}`).join(", ")} at ${cost ?? ""}`;
    })
    .join(" · ");
}

/** A fund's next-buy rows folded by level: one line per price with every arm that rests there, highest
 *  first. Rows with no price (an arm that bought its one lot, or is at a cap) are left out. */
export function foldLevels(rows: LadderDayNextBuy[] | undefined): { price: number; arms: string[] }[] {
  const out = new Map<number, string[]>();
  for (const r of rows ?? []) {
    if (r.price === null) continue;
    out.set(r.price, [...new Set([...(out.get(r.price) ?? []), ...r.arms])]);
  }
  return [...out.entries()].sort(([a], [b]) => b - a).map(([price, arms]) => ({ price, arms }));
}

/** The arms with no next level this session for want of one, once for every fund: `once and decay
 *  bought their one lot this session.` Empty when none. */
export function restingWords(day: LadderDay): string {
  const why = new Map<string, Set<string>>();
  for (const rows of Object.values(day.next_buys))
    for (const r of rows) {
      if (r.price !== null) continue;
      const w = nextWhy(r, day.drops);
      why.set(w, new Set([...(why.get(w) ?? []), ...r.arms]));
    }
  return [...why.entries()]
    .map(([w, arms]) => {
      const names = [...arms];
      const who = names.length === 1 ? names[0]! : `${names.slice(0, -1).join(", ")} and ${names.at(-1)!}`;
      return `${who}: ${w}.`;
    })
    .join(" ");
}

/** The strip at the head of the day: the arm's net, its marked change, its open lots, the session's
 *  quotes and where it buys next (the next session's level once its reference close has posted, else
 *  this close's). The arm's own figures only: arms are never added. */
export function paperStrip(day: LadderDay, arm: LadderDay["arms"][number] | null, story: PaperStory = paperStory(day)): DayTile[] {
  const { quotes } = story;
  if (arm === null) return [quotes];
  const name = arm.live && arm.twin !== true ? "live arm" : arm.arm;
  const held = arm.open_at_close;
  const tone = (v: number | null): DayTile["tone"] => (v === null || v === 0 ? "dim" : v > 0 ? "pos" : "neg");
  const following = day.next_session ?? null;
  const book = following?.buys ?? day.next_buys;
  const levels = Object.entries(book)
    .map(([symbol, rows]) => ({ symbol, row: rows.find((r) => r.arms.includes(arm.arm)) }))
    .filter((x): x is { symbol: string; row: LadderDayNextBuy } => x.row !== undefined);
  const priced = levels.filter((x) => x.row.price !== null);
  const lead = priced[0];
  const next: DayTile =
    lead === undefined
      ? { k: "next buy", v: "none", s: levels[0] !== undefined ? nextWhy(levels[0].row, day.drops) : "no level", tone: "dim" }
      : {
          k: following !== null ? `next buy · ${longDate(following.date)}` : "next buy · at this close",
          v: `${lead.symbol} ${p2(lead.row.price)}`,
          s: [
            ...priced.slice(1).map((x) => `${x.symbol} ${p2(x.row.price)}`),
            lead.row.basis === "prev_close"
              ? `${dropText(day.drops?.[arm.arm])} under ${following !== null ? `the ${longDate(day.date)} close` : "the previous close"}`
              : nextWhy(lead.row, day.drops),
          ].join(" · "),
          tone: "warn",
        };
  return [
    {
      k: `net, ${name}`,
      v: signed(arm.net_pnl),
      s: arm.sold === 0 ? "nothing sold" : `${plural(arm.sold, "lot")} sold · after fees`,
      tone: tone(arm.net_pnl),
    },
    {
      k: "marked change",
      v: held === 0 ? "—" : arm.marked_change === null ? "n/r" : signed(arm.marked_change),
      s:
        held === 0
          ? "nothing held at the close"
          : arm.marked_change === null
            ? `${plural(arm.unmarked, "lot")} with no bid`
            : `${plural(held, "lot")} held, at the bid, gross`,
      tone: held === 0 ? "dim" : tone(arm.marked_change),
    },
    { k: "open lots", v: String(held), s: held === 0 ? "none held" : openLotsText(arm.open_lots), tone: held === 0 ? "dim" : undefined },
    { ...quotes, k: "quotes" },
    next,
  ];
}

/** "32–33 sh" where the lots that shared a fill differ in size. */
export function sharesText(f: LadderDayFill): string {
  const s = f.lots.map((l) => l.shares);
  const lo = Math.min(...s);
  const hi = Math.max(...s);
  return lo === hi ? `${String(lo)} sh` : `${String(lo)}–${String(hi)} sh`;
}

function distinct<T>(xs: T[]): T[] {
  return [...new Set(xs)];
}

/** Why a fill is where it is, in a sentence. */
export function fillWhy(f: LadderDayFill, drops: Record<string, number> = {}): string {
  if (f.side === "buy") {
    // The level most of the fill's lots rested at leads; an arm at another is named beside it.
    const counts = new Map<number, number>();
    for (const l of f.lots) if (l.level !== undefined) counts.set(l.level, (counts.get(l.level) ?? 0) + 1);
    const main = [...counts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? null;
    const others = f.lots.filter((l) => l.level !== undefined && l.level !== main).map((l) => `${l.arm} ${p2(l.level)}`);
    const lv = `Level ${p2(main)}${others.length > 0 ? ` (${distinct(others).join(", ")})` : ""}`;
    if (f.how === "gap") return `${lv}. The fund was already under it, so the buy filled at the ask.`;
    const lot = f.lots[0];
    const d = dropText(lot ? drops[lot.arm] : undefined);
    if (lot?.basis === "last_lot") return `${lv}: ${d} under the last lot bought, ${p2(lot.anchor)}.`;
    if (lot?.basis === "session_step") return `${lv}: the session's step ${String(lot.step ?? "?")}, ${d} under the step before.`;
    return `${lv}: ${d} under the previous close${lot?.ref_close != null ? `, ${p2(lot.ref_close)}` : ""}.`;
  }
  const targets = distinct(f.lots.map((l) => l.target ?? null).filter((x): x is number => x !== null));
  const t = `Target ${targets.map(p2).join(" / ") || "—"}`;
  const bought = distinct(f.lots.map((l) => `${l.bought_session ?? "?"} at ${p2(l.bought_price)}`));
  const held = distinct(f.lots.map((l) => l.hold_days).filter((d): d is number => d !== null && d !== undefined));
  const from = `Bought ${bought.join(", ")}${held.length === 1 && held[0]! > 0 ? `, held ${plural(held[0]!, "day")}` : held.length === 1 ? ", the same day" : ""}.`;
  if (f.how === "gap") return `${t}. The bid was already above it, so the lot sold at the bid. ${from}`;
  return `${t}, reached. ${from}`;
}

/** The arms on a fill, a lot each: `session ×2` where one arm sold two lots at once. */
export function fillArms(f: LadderDayFill): string[] {
  const n = new Map<string, number>();
  for (const l of f.lots) n.set(l.arm, (n.get(l.arm) ?? 0) + 1);
  return [...n.entries()].map(([arm, c]) => (c > 1 ? `${arm} ×${String(c)}` : arm));
}

/** A sale's net, per lot: one figure when every lot netted the same, else each distinct figure. */
export function fillNet(f: LadderDayFill): string {
  if (f.side !== "sell") return "";
  const nets = distinct(f.lots.map((l) => l.net_pnl ?? null).filter((x): x is number => x !== null));
  if (nets.length === 0) return "";
  if (nets.length === 1) return f.lots.length > 1 ? `${signed(nets[0]!)} per lot` : signed(nets[0]!);
  return nets.map(signed).join(" / ");
}

const SKIP_WHY: Record<string, (s: LadderDaySkip) => string> = {
  name_cap_full: (s) =>
    `${s.held ?? "?"} ${s.symbol} lots already held${s.cap !== null ? `, the cap for one fund (${String(s.cap)})` : ", the cap for one fund"}.`,
  arm_cap_full: (s) => `The arm already held ${s.held ?? "its"} lots across funds, its cap${s.cap !== null ? ` (${String(s.cap)})` : ""}.`,
  group_cap_full: (s) =>
    s.held !== null
      ? `${String(s.held)} lots already held across ${s.group ?? "a correlated group"}, the cap for one group${s.cap !== null ? ` (${String(s.cap)})` : ""}.`
      : `The arm already held its lots across ${s.group ?? "a correlated group"}, the cap for one group${s.cap !== null ? ` (${String(s.cap)})` : ""}.`,
  dollar_ceiling: (s) =>
    `Another lot would take the open lots past the dollar ceiling${s.cap !== null ? ` (${fmtMoney(s.cap)})` : ""}${
      s.open_cost != null ? `: ${fmtMoney(s.open_cost)} already open` : ""
    }.`,
  lot_too_small: () => "A lot at this price came to fewer shares than the minimum.",
  half_day_no_entries: () => "An early close: no new lot all day, by rule. Held lots are still sold.",
  no_reference_close: () => "No previous close was posted, so there was no level to buy at.",
};

export function skipWhy(s: LadderDaySkip): string {
  return (SKIP_WHY[s.reason] ?? (() => s.reason))(s);
}

export function skipWhat(s: LadderDaySkip): string {
  if (s.reason === "half_day_no_entries") return `${s.symbol}: no buys today`;
  if (s.reason === "no_reference_close") return `${s.symbol}: no level`;
  return `${s.symbol} ${p2(s.level)} reached`;
}

/** Where an arm buys next, in words, at this session's close. */
export function nextWhy(r: LadderDayNextBuy, drops: Record<string, number> = {}): string {
  const d = dropText(drops[r.arms[0] ?? ""]);
  switch (r.basis) {
    case "prev_close":
      return `${d} under the previous close`;
    case "last_lot":
      return `chain buys ${d} under its last lot (${p2(r.anchor)}) while it still holds one${r.oldest_open != null ? `; its ${p2(r.oldest_open)} lot from ${r.oldest_open_session ?? "?"} is open` : ""}`;
    case "session_step":
      return `the session's step ${String(r.step ?? "?")}: ${d} under the step before`;
    case "once_done":
      return "bought its one lot this session";
    case "name_cap_full":
      return `${String(r.held)} lots held: the cap${r.cap !== undefined ? ` of ${String(r.cap)}` : ""}, until one sells`;
    case "arm_cap_full":
      return "the arm's cap across funds is full";
    case "no_reference_close":
      return "no previous close posted";
  }
}

// --------------------------------------------------------------------------- live
export interface LiveRow {
  time: string;
  kind: string;
  tone: "buy" | "sell" | "plain" | "warn";
  what: string;
  why: string;
  end: string;
}

const BLOCK_WORDS: Record<string, string> = {
  name_cap_full: "The live limit for one fund is reached, and a resting buy counts as one.",
  total_cap_full: "The live limit across funds is reached.",
  group_cap_full: "The correlated group's limit is reached.",
  dollar_ceiling: "The dollar ceiling on open lots and resting buys is reached.",
  settled_cash_short: "Not enough settled cash for the buy.",
  halted: "The halt flag is up: no new buys.",
  half_day_no_entries: "An early close: no new lot all day.",
  drawdown_breaker: "The drawdown breaker is tripped: open lots are down past the limit, so no new buys.",
  breaker_no_mark: "No recent bid for a held fund, so no new buys until one arrives. Not a loss.",
  lot_too_small: "A lot at this price is under the minimum shares.",
};

const SKIP_BLOCKS = new Set(["after_disarm_at", "before_session_start", "outside_hours"]);

/** The live session as rows, in time order: the arm, each intent or fill, each block, the disarm. */
export function liveRows(day: LadderLiveDay): LiveRow[] {
  const rows: LiveRow[] = [];
  const a = day.armed;
  if (a.armed_at !== null) {
    rows.push({
      time: a.armed_at,
      kind: "ARMED",
      tone: "buy",
      what: `Armed for ${longDate(day.date)}`,
      why: day.dry_run ? "Dry-run, so no order can be sent." : "Live: with every gate held, orders go to the broker.",
      end: "",
    });
  }
  for (const it of day.intents) {
    const verb = it.kind === "place" ? "WOULD REST" : "WOULD CANCEL";
    const low = day.paper_lows[it.symbol];
    let end = "";
    if (it.side === "buy" && it.kind === "place" && it.limit !== null && low?.low_ask != null) {
      end =
        low.low_ask <= it.limit
          ? `reached · low ask ${p2(low.low_ask)} at ${low.low_at ?? "?"}`
          : `not reached · low ask ${p2(low.low_ask)} at ${low.low_at ?? "?"}`;
    }
    const tif = it.tif === "Ext" ? "extended hours, day" : it.tif === "GTC Ext" ? "good till cancelled, extended hours" : (it.tif ?? "");
    const checked =
      it.validated === true
        ? " The broker's own dry run accepted the order."
        : it.validated === false
          ? " The broker's dry run refused it."
          : "";
    rows.push({
      time: it.from ?? "",
      kind: verb,
      tone: "plain",
      what: `${it.side === "buy" ? "Buy" : "Sell"} ${it.shares ?? "?"} ${it.symbol} at ${p2(it.limit)}${tif ? ` · ${tif}` : ""}`,
      why: `${it.why ? `${it.why.charAt(0).toUpperCase()}${it.why.slice(1)}.` : ""}${checked}`.trim(),
      end,
    });
  }
  for (const f of day.fills) {
    rows.push({
      time: f.time ?? "",
      kind: f.side === "buy" ? "BOUGHT" : "SOLD",
      tone: f.side === "buy" ? "buy" : "sell",
      what: `${f.symbol} ${sharesText(f)} at ${p2(f.price)}`,
      why: fillWhy(f),
      end: fillNet(f),
    });
  }
  for (const b of day.blocked) {
    if (SKIP_BLOCKS.has(b.reason)) continue;
    rows.push({
      time: b.from && b.to && b.from !== b.to ? `${b.from}–${b.to}` : (b.from ?? ""),
      kind: "SKIP",
      tone: "plain",
      what: b.reason === "name_cap_full" ? `A second ${b.symbol} buy` : `${b.symbol === "-" ? "New buys" : b.symbol}`,
      why: BLOCK_WORDS[b.reason] ?? b.reason,
      end: "",
    });
  }
  for (const x of day.alerts) {
    rows.push({
      time: x.from ?? "",
      kind: x.mode === "refused" ? "REFUSED" : "ALERT",
      tone: "warn",
      what: x.symbol === "-" ? "The loop" : x.symbol,
      why: x.reason,
      end: "",
    });
  }
  if (a.disarmed_at !== null) {
    const normal = isSelfDisarm(a.disarm_reason);
    rows.push({
      time: a.disarmed_at,
      kind: "DISARMED",
      tone: "plain",
      what: normal ? "Self-disarmed at the end of the day" : "Disarmed",
      why: normal
        ? "Resting buys end with the day; held lots keep their sells."
        : `By ${a.disarmed_by ?? "?"}${a.disarm_reason ? ` (${a.disarm_reason})` : ""}.`,
      end: `${plural(day.net.open_at_close, "lot")} open`,
    });
  }
  return rows.sort((x, y) => x.time.localeCompare(y.time));
}

/**
 * Paper's twin arm beside the live book. A dry-run book fills nothing, so there the comparison is the
 * buys live would have rested and reached against the lots paper bought; live compares lots.
 */
function againstPaper(day: LadderLiveDay, reached: number): DayTile {
  const twin = day.paper_twin;
  const s = `paper's ${twin.arm}: ${plural(twin.bought, "lot")} bought, ${plural(twin.sold, "lot")} sold`;
  const same = day.dry_run ? twin.bought === reached : twin.bought === day.net.bought && twin.sold === day.net.sold;
  return { k: "Against paper", v: same ? "same" : "differs", s, tone: same ? "pos" : "warn" };
}

/** The day a standing arm covering this session was given: it writes no arm row on the sessions after
 *  its own, and says nothing about the ones before it. */
function standingArm(day: LadderLiveDay, since: string | null): string | null {
  return day.armed.armed_at === null && since !== null && day.date >= since ? since : null;
}

export function liveStory(day: LadderLiveDay, standingSince: string | null = null): LiveStory {
  const a = day.armed;
  const standing = standingArm(day, standingSince);
  const placing = day.intents.filter((i) => i.kind === "place" && i.side === "buy");
  const reached = placing.filter((i) => {
    const low = day.paper_lows[i.symbol];
    return i.limit !== null && low?.low_ask != null && low.low_ask <= i.limit;
  });
  const parts: string[] = [];
  if (standing !== null) parts.push(`Armed by the standing arm given ${standing}${day.dry_run ? "; the loop is in dry-run" : ""}.`);
  else if (a.armed_at === null) parts.push("Not armed this session.");
  else
    parts.push(
      `Armed ${a.disarmed_at !== null ? `${a.armed_at}–${a.disarmed_at}` : `from ${a.armed_at}`}${day.dry_run ? " in dry-run" : ""}.`,
    );
  if (day.fills.length > 0) {
    parts.push(`${plural(day.net.bought, "lot")} bought and ${plural(day.net.sold, "lot")} sold.`);
  } else if (placing.length > 0) {
    const list = placing.map((i) => `${i.shares ?? "?"} ${i.symbol} at ${p2(i.limit)}`).join(", ");
    parts.push(
      `It would have rested ${plural(placing.length, "buy")}, ${list}, and the price ${reached.length > 0 ? "reached it" : "never came near it"}.`,
    );
    if (day.dry_run) parts.push("No orders sent, no fills.");
  } else if (day.orders.length > 0) {
    // Fills are lots: a sell that ended part filled moved shares and leaves its lot open.
    const some = day.orders.some((o) => Number(o.filled_shares ?? 0) > 0);
    parts.push(`${plural(day.orders.length, "order")}, ${some ? "some shares filled but no lot bought or sold in full" : "none filled"}.`);
  } else if (a.armed_at !== null || standing !== null) {
    // A refused placement saves no order, so a live day says only what is on record.
    parts.push(day.dry_run ? "It planned no buy." : "No order on record.");
  }
  const pos = day.checks?.positions;
  const mismatch = Object.values(pos?.funds ?? {}).filter((f) => f.status !== "match");
  const twin = day.paper_twin;
  const tiles: DayTile[] = [
    {
      k: "Net today",
      v: signed(day.net.net_pnl),
      s:
        day.net.sold === 0
          ? day.net.bought === 0
            ? "no fills"
            : `${plural(day.net.bought, "lot")} bought, none sold`
          : `gross ${signed(day.net.gross_pnl)} − fees ${p2(day.net.fees)}`,
      tone: day.net.net_pnl > 0 ? "pos" : day.net.net_pnl < 0 ? "neg" : "dim",
    },
    {
      k: day.dry_run ? "Would rest" : "Orders",
      v: day.dry_run ? plural(placing.length, "buy") : plural(day.orders.length, "order"),
      s: placing[0]
        ? `${placing[0].symbol} ${p2(placing[0].limit)}${day.paper_lows[placing[0].symbol]?.low_ask != null ? ` · low ask ${p2(day.paper_lows[placing[0].symbol]!.low_ask)}` : ""}`
        : "none planned",
    },
    pos === undefined
      ? { k: "Broker checks", v: "—", s: "no check recorded this session", tone: "dim" }
      : pos.readable === false
        ? { k: "Broker checks", v: "not read", s: "the broker's positions could not be read", tone: "warn" }
        : mismatch.length > 0
          ? {
              k: "Broker checks",
              v: "mismatch",
              s: mismatch.map((f) => `ledger ${String(f.ledger)} · broker ${String(f.broker)}`).join("; "),
              tone: "neg",
            }
          : {
              k: "Broker checks",
              v: "all clear",
              s:
                Object.entries(pos.funds ?? {})
                  .map(([s, f]) => `${s} shares match (${String(f.ledger)} = ${String(f.broker)})`)
                  .join(" · ") || "shares match",
              tone: "pos",
            },
    againstPaper(day, reached.length),
    ...liveMarkTiles(day),
  ];
  return { headline: parts.join(" "), rest: parts.slice(1).join(" "), tiles };
}

/** The marked change and the open lots, at the paper loop's recorded bids, gross, on the paper strip's
 *  basis. None from an older module that sends no marks: no tile rather than a zero. */
function liveMarkTiles(day: LadderLiveDay): DayTile[] {
  if (day.net.marked_change === undefined) return [];
  const held = day.net.open_at_close;
  const mc = day.net.marked_change;
  const lots = day.open_lots ?? [];
  return [
    {
      k: "Marked change",
      v: held === 0 ? "—" : mc === null ? "n/r" : signed(mc),
      s:
        held === 0
          ? "nothing held at the close"
          : mc === null
            ? `${plural(day.net.unmarked ?? 0, "lot")} with no recorded bid`
            : `${plural(held, "lot")} held, at the recorded bid, gross`,
      tone: held === 0 || mc === null || mc === 0 ? "dim" : mc > 0 ? "pos" : "neg",
    },
    { k: "Open lots", v: String(held), s: held === 0 ? "none held" : openLotsText(lots), tone: held === 0 ? "dim" : undefined },
  ];
}

// --------------------------------------------------------------------------- live status
/** The loop is not armed and the day's arm record is the only gate unmet: how each day starts, a wait
 *  and never a fault. An unknown arm state (`armedToday` null) does not count. */
export function onlyArmRecordUnmet(status: LadderLiveStatus | undefined): boolean {
  return status?.armedToday === false && status.unmetGates.length > 0 && status.unmetGates.every((g) => g === "arm.record");
}

/** A standing arm whose session is over: the module fails the arm record's gate after `disarm_at`
 *  (the hours a standing arm keeps), while the arm itself stands for the next session. */
export function standingSessionOver(status: LadderLiveStatus | undefined): boolean {
  return status?.ok === true && status.standing === true && status.armedToday === true && status.unmetGates.includes("arm.record");
}

/** One gate's state: it holds (`ok`); the arm record after today's own self-disarm (`end`, the day
 *  ending); a standing arm's record after its session's `disarm_at` (`rest`, standing until the next
 *  session); the arm record not yet written with every other gate holding (`wait`); otherwise `bad`. */
export function gateState(
  gate: LadderLiveGate,
  status: LadderLiveStatus | undefined,
  ended: boolean,
): "ok" | "wait" | "end" | "rest" | "bad" {
  if (gate.ok) return "ok";
  if (gate.name !== "arm.record") return "bad";
  if (standingSessionOver(status)) return "rest";
  return ended ? "end" : onlyArmRecordUnmet(status) ? "wait" : "bad";
}

export interface LiveStatusWords {
  /** `wait` is the day's ordinary state (no arm record yet, nothing else unmet): never a fault. */
  tone: "ok" | "wait" | "bad";
  head: string;
  facts: string[];
}

/**
 * The live loop's state in one line, from the module's own status (`live_loop --status`) and its last
 * tick. A missing arm record with every other gate holding is how each day starts, so it reads as
 * waiting, not as a failure: after the session (`closed`) it arms the next one when a record is
 * written. Any other unmet gate is named. Pure.
 */
export function liveStatusWords(
  status: LadderLiveStatus | undefined,
  context: { arm?: string | null; funds?: string[]; closed: boolean | null; orphans?: number | null; loop?: string | null },
): LiveStatusWords {
  if (status === undefined) return { tone: "wait", head: "Reading the live status…", facts: [] };
  if (!status.ok) return { tone: "bad", head: "The live status could not be read.", facts: status.error !== null ? [status.error] : [] };
  const unmet = status.unmetGates;
  const held = status.held.unresolved.length + status.held.unrecorded;
  const facts = [
    status.account ?? "no account",
    ...(context.arm ? [`${context.arm} arm${context.funds && context.funds.length > 0 ? `, ${context.funds.join("/")}` : ""}`] : []),
    status.haltFlag === true ? "halt flag set" : "no halt",
    held === 0 ? "nothing held" : `${plural(held, "submission")} held`,
    ...(context.orphans != null && context.orphans > 0 ? [plural(context.orphans, "orphan")] : []),
    ...(context.loop ? [`loop ${context.loop}`] : []),
  ];
  if (status.armedToday === true) {
    if (standingSessionOver(status) && unmet.every((g) => g === "arm.record")) {
      return {
        tone: "wait",
        head: "Armed until switched off; this session's buys are over.",
        facts: ["buys again next session", ...facts],
      };
    }
    return unmet.length === 0
      ? {
          tone: "ok",
          head: status.standing === true ? "Armed until switched off; every gate holds." : "Armed for today; every gate holds.",
          facts,
        }
      : { tone: "bad", head: `Armed, but not ready: ${unmet.join(", ")}.`, facts };
  }
  if (onlyArmRecordUnmet(status)) {
    // `closed` null is a day not yet read: the loop's own state is known, the clock's is not.
    const head = context.closed === null ? "Not armed." : context.closed ? "Session closed." : "Not armed today.";
    const when =
      context.closed === null
        ? "arms when a record is written"
        : context.closed
          ? "arms the next session when a record is written"
          : "arms when today's record is written";
    return { tone: "wait", head, facts: [when, ...facts] };
  }
  if (unmet.length === 0) {
    // Nothing is unmet and the loop is not armed: ready, never a fault.
    return {
      tone: "wait",
      head:
        status.armedToday === false ? "Not armed today; every gate holds." : "Every gate holds; whether it is armed today is not known.",
      facts,
    };
  }
  const others = unmet.filter((g) => g !== "arm.record");
  return { tone: "bad", head: `Not ready: ${(others.length > 0 ? others : unmet).join(", ") || "a gate"}.`, facts };
}

/** The day a standing arm was given, while one stands; null for a per-day arm or none. */
export function standingSince(status: LadderLiveStatus | undefined): string | null {
  return status?.ok === true && status.standing === true ? (status.armedSince ?? null) : null;
}

/** When the loop was armed against the window it trades: an arm before the window opens is the
 *  arm record being written (`live-ladder-start`), the loop working only inside its hours. */
export function armedWords(day: LadderLiveDay, standingSince: string | null = null): string {
  const a = day.armed;
  const start = day.hours?.start ?? "08:15";
  const end = day.hours?.end ?? "20:00";
  const standing = standingArm(day, standingSince);
  if (standing !== null) return `Armed by the standing arm given ${standing} · still armed.`;
  if (a.armed_at === null) return "Not armed this session.";
  const until =
    a.disarmed_at !== null ? ` · ${isSelfDisarm(a.disarm_reason) ? "self-disarmed" : "disarmed"} at ${a.disarmed_at}` : " · still armed";
  const early =
    a.armed_at < start
      ? `, when ${a.armed_by ?? "the arm command"} wrote the day's record; the loop trades ${start}–${end} (extended hours) and waits until then`
      : "";
  return `Armed at ${a.armed_at}${early}${until}.`;
}

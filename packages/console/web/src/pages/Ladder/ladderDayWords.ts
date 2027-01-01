import type {
  LadderDay,
  LadderDayFill,
  LadderDayGap,
  LadderDaySkip,
  LadderLiveDay,
  LadderLiveGate,
  LadderLiveStatus,
} from "@console/shared";
import { fmtCash, fmtMoney } from "../../lib/format";
import { clock12 } from "../../lib/earningsToday";
import { pct } from "../../lib/ladderWords";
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

/** The arm the page leads with: the one picked in the header, else live's paper twin (it trades what
 *  live trades), else the live arm, else the first. */
export function focalArm(day: LadderDay, picked: string | null): LadderDay["arms"][number] | null {
  return (
    day.arms.find((a) => a.arm === picked) ?? day.arms.find((a) => a.twin === true) ?? day.arms.find((a) => a.live) ?? day.arms[0] ?? null
  );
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

/** Why a fill is where it is, in a sentence. The drop is the arm's own for that fund, else the arm's; left out where
 *  the read has neither. */
export function fillWhy(f: LadderDayFill, { drops, levels }: Pick<LadderDay, "drops" | "levels"> = {}): string {
  if (f.side === "buy") {
    // The level most of the fill's lots rested at leads; an arm at another is named beside it.
    const counts = new Map<number, number>();
    for (const l of f.lots) if (l.level !== undefined) counts.set(l.level, (counts.get(l.level) ?? 0) + 1);
    const main = [...counts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? null;
    const others = f.lots.filter((l) => l.level !== undefined && l.level !== main).map((l) => `${l.arm} ${p2(l.level)}`);
    const lv = `Level ${p2(main)}${others.length > 0 ? ` (${distinct(others).join(", ")})` : ""}`;
    if (f.how === "gap") return `${lv}. The fund was already under it, so the buy filled at the ask.`;
    const lot = f.lots[0];
    const drop = lot === undefined ? undefined : (levels?.[lot.arm]?.[f.symbol]?.drop ?? drops?.[lot.arm]);
    const d = drop === undefined ? "" : `${pct(drop)} `;
    if (lot?.basis === "last_lot") return `${lv}: ${d}under the last lot bought, ${p2(lot.anchor)}.`;
    if (lot?.basis === "session_step") return `${lv}: the session's step ${String(lot.step ?? "?")}, ${d}under the step before.`;
    return `${lv}: ${d}under the previous close${lot?.ref_close != null ? `, ${p2(lot.ref_close)}` : ""}.`;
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
  dollar_ceiling: "The dollar ceiling on open lots is reached.",
  over_cap: "The account has no room for another lot, so its resting buys are cancelled until one sells.",
  ladder_off: "This fund's live ladder is switched off: no buys, and its lots keep their sells.",
  settled_cash_short: "Not enough settled cash for the buy.",
  halted: "The halt flag is up: no new buys.",
  on_halt_invalid: "The halt setting doesn't read, so no new buys. Fix live.on_halt in the ladder's config.",
  disarming: "It was being switched off: resting buys are cancelled and none placed.",
  half_day_no_entries: "An early close: no new lot all day.",
  drawdown_breaker: "The drawdown breaker is tripped: open lots are down past the limit, so no new buys.",
  breaker_no_mark: "No recent bid for a held fund, so no new buys until one arrives. Not a loss.",
  lot_too_small: "A lot at this price is under the minimum shares.",
};

const SKIP_BLOCKS = new Set(["after_disarm_at", "before_session_start", "outside_hours"]);

/** The full caps say themselves on the next buys, so only what else held buys back is named here. */
const FULL_CAPS = new Set(["name_cap_full", "total_cap_full", "group_cap_full", "dollar_ceiling", "over_cap"]);

/** What held live's buys back this session, other than a full limit or the clock. */
export function blockWords(day: LadderLiveDay): string[] {
  return distinct(
    day.blocked
      .filter((b) => !SKIP_BLOCKS.has(b.reason) && !FULL_CAPS.has(b.reason))
      .map((b) => `${b.symbol === "-" ? "" : `${b.symbol}: `}${BLOCK_WORDS[b.reason] ?? b.reason.replace(/_/g, " ")}`),
  );
}

/** The live session as rows, in time order: the arm, each intent or fill, each block, the disarm. */
export function liveRows(day: LadderLiveDay): LiveRow[] {
  const rows: LiveRow[] = [];
  const a = day.armed;
  if (a.armed_at !== null && a.armed_on === day.date) {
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
  if (a.disarmed_at !== null && a.disarmed_on === day.date) {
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

/** The session's arm in a sentence. An arm given before the loop's hours waits until they start. */
export function armedWords(day: LadderLiveDay): string {
  const a = day.armed;
  if (a.armed_at === null) return "Not armed this session.";
  const until = a.disarmed_at === null ? "still armed" : endWords(a, day.date, a.disarmed_at);
  if (a.armed_on !== null && a.armed_on < day.date) return `Armed by the standing arm given ${longDate(a.armed_on)}; ${until}.`;
  const start = day.hours?.start ?? "08:15";
  const end = day.hours?.end ?? "20:00";
  const outside =
    a.armed_at < start
      ? `, before the loop's hours start at ${clock12(start)}`
      : a.armed_at >= end
        ? `, after the loop's hours end at ${clock12(end)}`
        : "";
  return `Armed at ${clock12(a.armed_at)}${outside}; ${until}.`;
}

/** "it disarmed itself at 8:00 PM", "disarmed by x (gate off) on Tue, Dec 8 at 2:20 PM". */
function endWords(a: LadderLiveDay["armed"], date: string, at: string): string {
  const who = a.disarmed_by === null ? "" : ` by ${a.disarmed_by}`;
  const why = a.disarm_reason === null ? "" : ` (${a.disarm_reason.replace(/_/g, " ")})`;
  const on = a.disarmed_on === null || a.disarmed_on === date ? "" : ` on ${longDate(a.disarmed_on)}`;
  return `${isSelfDisarm(a.disarm_reason) ? "it disarmed itself" : `disarmed${who}${why}`}${on} at ${clock12(at)}`;
}

import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import type { ManageAttention, ManageAttentionItem, ManageAttentionLeg, ManageCostCallRow, ManageIntentCandidate } from "@console/shared";
import { Card } from "../../components/DataTable";
import { HelpSection } from "../../components/CardHelp";
import { fmtCash, fmtFrac } from "../../lib/format";
import { IntentChip, WAITS, answerAt, candidateFor, candidateKey } from "./IntentChoice";

/**
 * Live → wheel's "needs a look": one list, a line per short, of what manage flags. First its `attention`
 * items (a short near its strike, breached, or likely exercised early), worst first; then a leg expiring
 * within the ruleset's days that is not already a line; then a cycle holding assigned shares with no call
 * written; then a short put with no intent. The level, the distance and the why are manage's; the meter
 * only draws the distance against the alert threshold (full at the strike or through it). It decides
 * nothing. The chip says "breached" where manage's level is "in the money".
 */

/** What the chip reads for manage's level; a level it has no word for is shown as manage wrote it. */
export function levelLabel(level: string): string {
  return level === "in the money" ? "breached" : level;
}

const LEVEL_CLASS: Record<string, string> = {
  "early exercise": "chip chip-bad",
  "in the money": "chip chip-bad",
  near: "chip chip-warn",
};

/** The distance in words: "1.2% away", or "3.0% in the money" through the strike. */
export function distanceWords(distance: number | null): string {
  if (distance === null) return "no price";
  if (distance === 0) return "at the strike";
  return distance < 0 ? `${fmtFrac(-distance, 1)} in the money` : `${fmtFrac(distance, 1)} away`;
}

/** How full the meter is: 100% at or through the strike, 0% at the alert distance. */
export function meterFill(distance: number | null, nearPct: number | null): number {
  if (distance === null || nearPct === null || nearPct <= 0) return 0;
  if (distance <= 0) return 100;
  return Math.max(0, Math.min(100, (1 - distance / nearPct) * 100));
}

/** A contract symbol with its padding collapsed ("XYZ   261218C00060000" -> "XYZ 261218C00060000"),
 *  as manage's wheel writes it. */
export function contractKey(symbol: string | null | undefined): string {
  return (symbol ?? "").split(/\s+/).filter(Boolean).join(" ");
}

/** Manage's list kept to `scope` (names) and `held` (contract symbols, padding collapsed); null keeps
 *  all. The wheel tab passes `held`: a leg on a wheel name that belongs to another trade (a PMCC's
 *  short call) is not the wheel's. */
export function scoped(all: ManageAttention, scope: string[] | null, held: ReadonlySet<string> | null = null): ManageAttention {
  const keep = (x: { underlying: string; symbol?: string | null }) =>
    (scope === null || scope.includes(x.underlying)) && (held === null || held.has(contractKey(x.symbol)));
  return { ...all, items: all.items.filter(keep), expiring: all.expiring.filter(keep) };
}

/** Manage's cost-strike rows kept to `scope` (names); null keeps all; none for an evaluation without them. */
export function costCallRows(a: ManageAttention, scope: string[] | null = null): ManageCostCallRow[] {
  const rows = a.costCall?.enabled ? a.costCall.rows : [];
  return rows.filter((r) => scope === null || scope.includes(r.underlying));
}

const COST_CHIP: Record<ManageCostCallRow["status"], string> = {
  pays: "chip chip-ok",
  below: "chip muted",
  "no quote": "chip muted",
};

const days = (n: number) => `${n} day${n === 1 ? "" : "s"}`;

/** "2026-12-18 50C, 38 days": the expiry and strike the cost-strike call is read at. */
function callWords(r: ManageCostCallRow): string {
  if (r.expiration === null || r.strike === null) return "no call";
  return `${r.expiration} ${r.strike}C${r.dte === null ? "" : `, ${days(r.dte)}`}${r.window === "fallback" ? " (nearest monthly)" : ""}`;
}

/** What a cost-strike call would collect: its bid as a share of the price against the ruleset's bar. */
function bidWords(r: ManageCostCallRow): string {
  if (r.bid === null) return r.why ?? "no quote";
  const bid = `bid ${r.bid.toFixed(2)} on ${r.spot === null ? "—" : r.spot.toFixed(2)}, ${fmtFrac(r.bidPct, 1)} of a ${fmtFrac(r.minBidPct, 0)} bar`;
  const credit = r.credit === null ? "" : `, ${fmtCash(r.credit)} for ${r.contracts} contract${r.contracts === 1 ? "" : "s"}`;
  return `${bid}${credit}${r.source === null ? "" : `, ${r.source}`}`;
}

const LEVEL_WHY: Record<string, string> = { near: "near its strike", "in the money": "in the money" };

/** One line of the list. */
interface LookLine {
  key: string;
  name: string;
  why: string;
  title?: string;
  /** The meter's fill, 0 to 100, and whether it is red; null draws no meter. */
  meter: { fill: number; bad: boolean; label: string } | null;
  figures: string;
  chip: ReactNode;
}

export function expiryWords(dte: number | null): string {
  return dte === null ? "expiring" : dte === 0 ? "expires today" : `expires in ${days(dte)}`;
}

/** The lines, in the list's order. A leg manage both flags and lists as expiring is one line saying both. */
export function lookLines(
  all: ManageAttention | null,
  {
    scope = null,
    held = null,
    cands = [],
    account = null,
  }: { scope?: string[] | null; held?: ReadonlySet<string> | null; cands?: ManageIntentCandidate[]; account?: string | null } = {},
): LookLine[] {
  const a = all ? scoped(all, scope, held) : null;
  const id = (x: ManageAttentionLeg) => `${contractKey(x.symbol) || x.leg}|${x.underlying}`;
  const expiring = new Map((a?.expiring ?? []).map((e) => [id(e), e]));
  const asked = new Set<string>();
  const level = new Map((a?.items ?? []).map((i) => [id(i), i]));
  const lines: LookLine[] = [];
  for (const leg of [...(a?.items ?? []), ...(a?.expiring ?? []).filter((e) => !level.has(id(e)))]) {
    const item: ManageAttentionItem | undefined = level.get(id(leg));
    const c = candidateFor(cands, leg);
    if (c !== null) asked.add(candidateKey(c));
    const size = Math.abs(leg.quantity) === 1 ? "" : ` ×${Math.abs(leg.quantity)}`;
    const says = [
      leg.quantity > 0 ? "held long" : null,
      item ? (LEVEL_WHY[item.level] ?? item.why) : null,
      expiring.has(id(leg)) ? expiryWords(leg.dte) : null,
    ].filter((x) => x !== null);
    const fill = meterFill(leg.distance, a?.nearPct ?? null);
    const spot = item?.spot ?? null;
    lines.push({
      key: id(leg),
      name: `${leg.underlying} ${leg.leg}${size}`,
      why: says.join(", "),
      title: item?.why,
      meter:
        leg.distance === null || leg.quantity > 0
          ? null
          : {
              fill,
              bad: item ? item.level !== "near" : leg.distance <= 0,
              label: `${distanceWords(leg.distance)}, the strike at the right`,
            },
      figures: [
        spot === null ? null : `${spot.toFixed(2)} now`,
        distanceWords(leg.distance),
        item && item.extrinsic !== null ? `time value ${item.extrinsic.toFixed(2)}` : null,
      ]
        .filter((x) => x !== null)
        .join(", "),
      chip: (
        <>
          {item ? <span className={LEVEL_CLASS[item.level] ?? "chip"}>{levelLabel(item.level)}</span> : null}
          {c === null ? null : <IntentChip c={c} account={account} />}
        </>
      ),
    });
  }
  for (const r of all ? costCallRows(all, scope) : [])
    lines.push({
      key: `cost-${r.underlying}`,
      name: `${r.underlying} ${r.shares} shares`,
      why: `no call written, cost ${r.effectiveCost.toFixed(2)} a share`,
      title: r.why ?? undefined,
      meter: null,
      figures: `${callWords(r)}: ${bidWords(r)}`,
      chip: <span className={COST_CHIP[r.status]}>{r.status === "pays" ? `bids ${fmtFrac(r.bidPct, 1)}` : r.status}</span>,
    });
  for (const c of cands) {
    if (asked.has(candidateKey(c))) continue;
    const at = answerAt(c, account);
    const done = c.history.cyclesComplete;
    lines.push({
      key: `intent-${candidateKey(c)}`,
      name: `${c.underlying} ${c.legs.map((l) => l.replace(/^-(\d+) (.*)$/, (_, n, leg) => (n === "1" ? leg : `${leg} ×${n}`))).join(", ")}`,
      why: "no intent yet",
      meter: null,
      figures: [
        at === null ? WAITS : null,
        `${c.cashSecured === null ? "—" : `$${Math.round(c.cashSecured).toLocaleString("en-US")}`} cash secured`,
        c.dte === null ? null : `${days(c.dte)} left`,
        done > 0 ? `${done} cycle${done === 1 ? "" : "s"} done` : null,
      ]
        .filter((x) => x !== null)
        .join(", "),
      chip:
        at === null ? null : (
          <Link to={at.to} className="pf-more" aria-label={`${c.underlying}: ${at.where}`} title={at.where}>
            Answer <span aria-hidden="true">›</span>
          </Link>
        ),
    });
  }
  return lines;
}

function lookHelp(a: ManageAttention | null) {
  return {
    title: "Needs a look",
    body: (
      <>
        <HelpSection title="Which shorts">
          <p>
            A short the wheel holds within {fmtFrac(a?.nearPct ?? null, 0)} of its strike, breached (in the money), or likely exercised
            early, worst first as manage orders them; then a leg expiring in the next {a?.expiringDays ?? "?"} days.
          </p>
        </HelpSection>
        <HelpSection title="The meter">
          <p>Empty at the alert distance, full at the strike. The chip is manage's level: near, breached, or early exercise.</p>
        </HelpSection>
        <HelpSection title="No call written">
          <p>
            A cycle holding shares an assignment delivered, with no call written: the lowest listed call at or above what the shares have
            cost (the wheel basis), on the standard monthly 30 to 45 days out, else the nearest monthly up to 60. The chip is green when
            that call's bid is at least {fmtFrac(a?.costCall?.minBidPct ?? null, 0)} of the stock's price. A call with no quote says so and
            why, which is not the same as not paying. Nothing is placed.
          </p>
        </HelpSection>
        <HelpSection title="No intent yet">
          <p>
            A short put alone with no intent of its own. A name's intent counts only for the trades it describes: a name marked pmcc for its
            diagonal does not answer for a put on the same name. Until you choose, a put keeps its stop and its breached-strike close. The
            link opens the trade's intent tab, which shows the verdict under each answer and saves the one you pick, for this trade alone.
          </p>
        </HelpSection>
      </>
    ),
  };
}

/** The list as one card; nothing at all when no line has anything to say. */
export function NeedsLookCard({ a, ...of }: { a: ManageAttention | null } & NonNullable<Parameters<typeof lookLines>[1]>) {
  const lines = lookLines(a, of);
  if (lines.length === 0) return null;
  return (
    <Card title="Needs a look" collapseKey="wheel-look" className="wh-wide pf-cq" help={lookHelp(a)}>
      <table className="wh-look">
        <thead>
          <tr>
            <th scope="col">Position</th>
            <th scope="col">Why</th>
            <th scope="col">How close to the strike</th>
            <th scope="col">
              <span className="visually-hidden">State</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {lines.map((l) => (
            <tr key={l.key} title={l.title}>
              <th scope="row">{l.name}</th>
              <td className="wh-look-why">{l.why}</td>
              <td className="wh-look-near">
                {l.meter ? (
                  <span className="wh-meter" role="img" aria-label={l.meter.label}>
                    <span className={l.meter.bad ? "is-bad" : undefined} style={{ width: `${l.meter.fill.toFixed(0)}%` }} />
                  </span>
                ) : null}
                <small>{l.figures}</small>
              </td>
              <td className="wh-look-chip">{l.chip}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

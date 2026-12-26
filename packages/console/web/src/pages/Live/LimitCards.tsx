import { useState, type ReactNode } from "react";
import { Link, useInRouterContext } from "react-router-dom";
import type {
  ManageBand,
  ManageLimits,
  ManageMoney,
  ManagePnlPeriod,
  ManagePnlSource,
  ManagePortfolio,
  ManagePortfolioUnderlying,
  ManageStressBand,
  ManageStressTrade,
} from "@console/shared";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Card } from "../../components/DataTable";
import { GuideLink } from "../../components/GuideLink";
import { WarnChip } from "../../components/WarnChip";
import { fmtCash, fmtFrac } from "../../lib/format";
import { BandLine, Lead, asPercent, guidanceChips, guidanceItems, placesApart, roomRows } from "./PortfolioCards";
import { dayMonth } from "./TradeCard";
import { BoxButton, BoxButtons } from "./portfolioBoxContext";

/**
 * The portfolio tab's limits: the five at a glance, the stress limit with the trades that make it up,
 * one name's normal day, the reports due before a short expires, and where the P&L came from. Every
 * figure, and every "over", is packages/manage's; nothing here works out a limit.
 */

/** Whole dollars, signed. The modeled figures: cents would claim precision. */
function whole(v: number | null): string {
  if (v === null) return "—";
  const r = Math.round(v);
  return `${r < 0 ? "-" : r > 0 ? "+" : ""}$${Math.abs(r).toLocaleString("en-US")}`;
}

function dollars(v: number): string {
  return `$${Math.abs(Math.round(v)).toLocaleString("en-US")}`;
}

function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

/** A page this card leads to, drawn as its lightbox links are. */
function PageLink({ to, children }: { to: string; children: ReactNode }) {
  const routed = useInRouterContext();
  const body = (
    <>
      {children} <span aria-hidden="true">›</span>
    </>
  );
  return routed ? (
    <Link className="pf-more" to={to}>
      {body}
    </Link>
  ) : (
    <a className="pf-more" href={to}>
      {body}
    </a>
  );
}

/* ---------------------------------------------------------------- am I inside my limits? */

interface LimitTile {
  id: string;
  /** The class of the card the tile leads to. */
  at: string;
  label: string;
  value: string;
  limit: string;
  /** How much of the limit is used, 0 to 1 and past it. */
  used: number;
  inside: boolean | null;
  /** The limit has one side, so past it is "over". */
  cap: boolean;
}

function usedOf(value: number | null, bound: number | null): number {
  if (value === null || bound === null || bound === 0) return 0;
  return Math.max(0, value / bound);
}

/** The bands as tiles, in the order they are asked about; one the account has no reading for is left out. */
export function limitTiles(p: ManagePortfolio): LimitTile[] {
  const b = p.bands;
  if (!b) return [];
  const out: LimitTile[] = [];
  const stress = b.cashStress;
  if (stress) {
    const l = stressLine(stress);
    out.push({
      id: "stress",
      at: "pa-at-stress",
      label: "Stress loss",
      value: l.value === null ? "—" : l.gain ? `gain ${l.gain}` : l.pct(l.value),
      limit: l.high === null ? "no limit set" : `limit ${l.pct(l.high, true)}`,
      used: usedOf(l.value, l.high),
      inside: stress.inside,
      cap: true,
    });
  }
  const name = b.nameDay ?? null;
  if (name) {
    const pc = asPercent(name);
    const d = placesApart(pc.value, [pc.high]);
    out.push({
      id: "name_day",
      at: "pa-at-name",
      label: name.underlying ? `Largest name, ${name.underlying}` : "Largest name",
      value: pc.value === null ? "—" : `${pc.value.toFixed(d)}%`,
      limit: pc.high === null ? "no limit set" : `limit ${pc.high.toFixed(d)}%`,
      used: usedOf(pc.value, pc.high),
      inside: name.inside,
      cap: true,
    });
  }
  {
    const { low, high, value, inside } = b.delta;
    const d = placesApart(value, [low, high], 1);
    const say = (v: number) => `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(d)}`;
    out.push({
      id: "delta",
      at: "pa-at-direction",
      label: "Delta",
      value: value === null ? "—" : `${say(value)} sh`,
      limit: low === null || high === null ? "no band" : `${say(low)} to ${say(high)}`,
      used: usedOf(value, value !== null && value < 0 ? low : high),
      inside,
      cap: false,
    });
  }
  {
    const pc = asPercent(b.theta);
    const d = placesApart(pc.value, [pc.low, pc.high]);
    out.push({
      cap: !pc.low,
      id: "theta",
      at: "pa-at-income",
      label: "Theta per day",
      value: pc.value === null ? "—" : `${pc.value.toFixed(d)}%`,
      limit: pc.high === null ? "no band" : pc.low ? `${pc.low.toFixed(d)}% to ${pc.high.toFixed(d)}%` : `ceiling ${pc.high.toFixed(d)}%`,
      used: usedOf(pc.value, pc.high),
      inside: pc.inside,
    });
  }
  if (b.buyingPower) {
    const pc = asPercent(b.buyingPower);
    const d = placesApart(pc.value, [pc.high], 0);
    out.push({
      cap: true,
      id: "buying_power",
      at: "pa-at-room",
      label: "Buying power",
      value: pc.value === null ? "—" : `${pc.value.toFixed(d)}%`,
      limit: pc.high === null ? "no cap" : `cap ${pc.high.toFixed(d)}%`,
      used: usedOf(pc.value, pc.high),
      inside: pc.inside,
    });
  }
  return out;
}

const OTHER_NAMES: Record<string, string> = { stock_exposure: "stock exposure", spread_risk: "spread risk" };

/** One more tile while a limit the others do not show is past; null when none is. A limit is shown already
 *  where its tile judges it by the same band, or where the tile is past its own. */
function otherTile(p: ManagePortfolio, limits: ManageLimits | null, tiles: LimitTile[]): LimitTile | null {
  const past = roomRows(p, limits).filter((r) => {
    if (!r.past) return false;
    const tile = tiles.find((t) => t.id === r.id);
    return !tile || (r.yours && tile.inside !== false);
  });
  const [first] = past;
  if (!first) return null;
  const name = (r: (typeof past)[number]) => {
    const base = OTHER_NAMES[r.id] ?? r.label;
    return tiles.some((t) => t.id === r.id) ? `your limit: ${base}` : base;
  };
  const base = { id: "other", at: "pa-at-room", used: 1, inside: false, cap: true };
  if (past.length === 1) return { ...base, label: capital(name(first)), value: first.now, limit: first.allowed };
  const names = past.map(name);
  return {
    ...base,
    label: "Other limits",
    value: `${past.length} over`,
    limit: `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`,
  };
}

/** The limits at a glance. A tile moves the page to the card that explains it. */
export function LimitTiles({ p, limits = null }: { p: ManagePortfolio; limits?: ManageLimits | null }) {
  const tiles = limitTiles(p);
  const other = otherTile(p, limits, tiles);
  const all = other ? [...tiles, other] : tiles;
  return (
    <div className={all.length > 5 ? "pa-gls is-six" : "pa-gls"}>
      {all.map((t) => {
        const over = t.inside === false;
        return (
          <button
            key={t.id}
            type="button"
            className={over ? "pa-gl is-over" : "pa-gl"}
            title="go to its card"
            onClick={(e) =>
              e.currentTarget.closest(".pf-layout")?.querySelector(`.${t.at}`)?.scrollIntoView({ behavior: "smooth", block: "start" })
            }
          >
            <span className="pa-gl-label">{t.label}</span>
            <span className="pa-gl-value">{t.value}</span>
            <span className="pa-gl-bar" aria-hidden="true">
              <span style={{ width: `${Math.min(100, t.used * 100).toFixed(1)}%` }} />
            </span>
            <span className="pa-gl-limit">{t.limit}</span>
            {t.inside === null ? (
              <span className="chip muted">no reading</span>
            ) : (
              <span className={over ? "chip chip-warn" : "chip chip-ok"}>{!over ? "inside" : t.cap ? "over" : "outside"}</span>
            )}
          </button>
        );
      })}
    </div>
  );
}

/* ---------------------------------------------------------------- the stress limit */

/** What the shock would add, for a book that gains on it; null on a loss. */
function stressGain(v: number | null): string | null {
  return v !== null && v > 0 ? `${(v * 100).toFixed(1)}%` : null;
}

/** The stress as a loss: manage signs it (a loss is below zero, `low` the cap), the card says how much. */
function stressLine(s: ManageStressBand): ManageBand & { gain: string | null; pct: (v: number, bound?: boolean) => string } {
  const loss = (v: number | null) => (v === null ? null : Math.max(0, -v) * 100);
  const [value, high] = [loss(s.value), loss(s.low)];
  const d = placesApart(value, [high], 1);
  return {
    low: 0,
    high,
    value,
    inside: s.inside,
    gain: stressGain(s.value),
    pct: (v, bound = false) => `${bound && Number.isInteger(v) ? v : v.toFixed(d)}%`,
  };
}

/** The scale's top: a multiple of five clear of the figure and the limit both. */
function stressReach(value: number | null, high: number | null): number {
  return Math.max(5, Math.ceil((Math.max(value ?? 0, high ?? 0) * 1.2) / 5) * 5);
}

function stressShock(s: ManageStressBand, bench: string): { fall: string; full: string } {
  const move = s.move === null ? null : Math.abs(Math.round(s.move * 100));
  const way = (s.move ?? -1) > 0 ? "rises" : "falls";
  return {
    fall: move === null ? "in the shock" : `if ${bench} ${way} ${move}%`,
    full: `${bench} ${(s.move ?? -1) > 0 ? "+" : "−"}${move ?? "—"}%${s.ivShift === null ? "" : `, IV +${Math.round(s.ivShift * 100)}`}`,
  };
}

const STRESS_ROWS = 6;

function capital(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1);
}

function StressRow({ t, most }: { t: ManageStressTrade; most: number }) {
  const what = [t.shape ? capital(t.shape) : null, t.expiration ? dayMonth(t.expiration) : null].filter(Boolean).join(", ");
  const part = t.pnl !== null && t.notPriced.length > 0;
  return (
    <li title={t.notPriced.length ? `${t.tradeId}: not priced ${t.notPriced.join(", ")}` : t.tradeId}>
      <span className="pa-st-name">
        <b>{t.underlying}</b> <small>{what}</small>
      </span>
      <span className="pa-track is-loss" aria-hidden="true">
        {t.pnl !== null && t.pnl < 0 ? (
          <span className={t.estimated ? "is-est" : undefined} style={{ left: 0, width: `${((-t.pnl / most) * 100).toFixed(1)}%` }} />
        ) : null}
      </span>
      <span className="pa-st-flag">
        {t.pnl === null ? (
          <span className="chip chip-warn">not priced</span>
        ) : part ? (
          <span className="chip chip-warn">in part</span>
        ) : t.estimated ? (
          <span className="chip chip-warn" title="our model has no price for it: priced from the broker's own greeks">
            estimated
          </span>
        ) : null}
      </span>
      <span className={`pa-bars-num ${t.pnl !== null && Math.round(t.pnl) < 0 ? "pnl-neg" : "muted"}`}>{whole(t.pnl)}</span>
    </li>
  );
}

/** The trades behind the stress, worst first, and their total. Past `limit` the rest are one row, except
 *  the ones a caveat hangs on (estimated, or not priced), which keep their own. */
export function StressTrades({ s, limit = STRESS_ROWS }: { s: ManageStressBand; limit?: number | null }) {
  const flagged = (t: ManageStressTrade) => t.estimated || t.notPriced.length > 0;
  const top = limit === null ? s.trades : s.trades.slice(0, limit);
  const past = limit === null ? [] : s.trades.slice(limit);
  const others = past.filter((t) => !flagged(t));
  const own = [...past.filter(flagged)];
  const rest = others.length === 1 ? null : others;
  if (others.length === 1) own.unshift(others[0]!);
  const sum = (rest ?? []).reduce((n, t) => n + (t.pnl ?? 0), 0);
  const most = Math.max(1, -sum, ...s.trades.map((t) => -(t.pnl ?? 0)));
  return (
    <ul className="pa-bars pa-st">
      {top.map((t) => (
        <StressRow key={t.tradeId} t={t} most={most} />
      ))}
      {rest && rest.length > 0 ? (
        <li title={rest.map((t) => t.tradeId).join(", ")}>
          <span className="pa-st-name">
            <b>{rest.length} others</b>
          </span>
          <span className="pa-track is-loss" aria-hidden="true">
            {sum < 0 ? <span style={{ left: 0, width: `${((-sum / most) * 100).toFixed(1)}%` }} /> : null}
          </span>
          <span className="pa-st-flag" />
          <span className={`pa-bars-num ${Math.round(sum) < 0 ? "pnl-neg" : "muted"}`}>{whole(sum)}</span>
        </li>
      ) : null}
      {own.map((t) => (
        <StressRow key={t.tradeId} t={t} most={most} />
      ))}
      <li className="pa-st-total">
        <span className="pa-st-name">
          <b>Total</b>
        </span>
        <span />
        <span className="pa-st-flag" />
        <span className={`pa-bars-num ${s.pnl !== null && Math.round(s.pnl) < 0 ? "pnl-neg" : "muted"}`}>{whole(s.pnl)}</span>
      </li>
    </ul>
  );
}

function StressStep({
  label,
  value,
  inside,
  trades,
  high,
  reach,
}: {
  label: string;
  value: number | null;
  inside: boolean | null;
  trades: number | null;
  high: number | null;
  reach: number;
}) {
  const loss = value === null ? null : Math.max(0, -value) * 100;
  const gain = stressGain(value);
  const at = (v: number) => `${Math.min(100, (v / reach) * 100).toFixed(1)}%`;
  return (
    <div className={inside === false ? "is-over" : undefined}>
      <dt>{label}</dt>
      <dd>{loss === null ? "—" : gain ? `gain ${gain}` : `${loss.toFixed(placesApart(loss, [high], 1))}%`}</dd>
      <span className="pa-step-bar" aria-hidden="true">
        <span style={{ width: at(loss ?? 0) }} />
        {high === null ? null : <i style={{ left: at(high) }} />}
      </span>
      <small>{trades === null ? "" : trades === 0 ? "no trades" : plural(trades, "trade")}</small>
    </div>
  );
}

/**
 * The stress limit (a cash account or IRA): the loss at the shock against its cap, what is left of it as
 * the next two expiries go, and the trades that make it up. Null on margin, whose cap is the VIX table's.
 */
export function StressLimitCard({ p }: { p: ManagePortfolio }) {
  const s = p.bands?.cashStress ?? null;
  if (!s) return null;
  const bench = p.benchmark ?? "SPY";
  const line = stressLine(s);
  const reach = stressReach(line.value, line.high);
  const shock = stressShock(s, bench);
  const cap = line.high === null ? null : line.pct(line.high, true);
  const apart = s.pnl !== null && s.low !== null && p.netLiq !== null ? Math.abs(s.pnl - s.low * p.netLiq) : null;
  const rule = guidanceItems(p, "stressLimit");
  const held = Boolean(p.candidates?.stressHold || p.timeSpreads?.stressHold);
  const unpriced = s.trades.filter((t) => t.notPriced.length > 0);
  const chips = [
    ...(unpriced.length || s.leftOut.length
      ? [
          <WarnChip key="unpriced" label={`${unpriced.length || s.leftOut.length} not priced`} title="Left out of the loss">
            <ul className="pf-guide-drivers">
              {unpriced.map((t) => (
                <li key={t.tradeId}>
                  <span>{t.tradeId}</span>
                  <span>{t.notPriced.join(", ")}</span>
                </li>
              ))}
            </ul>
            {s.leftOut.length ? <p>No beta: {s.leftOut.join(", ")}.</p> : null}
            <p>Nothing could price these, so the true loss may be larger.</p>
          </WarnChip>,
        ]
      : []),
    ...(rule.length
      ? [
          <WarnChip key="over" label="over limit" title="Over the stress limit">
            {rule}
            {held ? <span className="warn-card-note">New ideas are held back until this is back inside.</span> : null}
          </WarnChip>,
        ]
      : s.inside === false
        ? [
            <span key="over" className="chip chip-warn">
              over limit
            </span>,
          ]
        : []),
  ];
  const split = s.trades.length > 0;
  return (
    <Card
      title="Stress limit"
      collapseKey="stress limit"
      className="pf-cq pa-at-stress"
      help={STRESS_LIMIT_HELP}
      warnings={chips.length ? chips : undefined}
    >
      <div className={split ? "pa-two" : undefined}>
        <div>
          <Lead
            value={line.value === null ? "—" : line.gain ? `+${line.gain}` : `${line.value > 0 ? "−" : ""}${line.pct(line.value)}`}
            unit={`of net liq ${shock.fall}`}
          >
            {cap === null || s.inside === null
              ? "not judged against a limit"
              : `${s.inside ? "inside" : "over"} the ${cap} limit${apart === null ? "" : ` by ${dollars(apart)}`}`}
          </Lead>
          <BandLine
            band={line}
            label="stress loss, percent of net liq"
            signedScale={false}
            reach={reach}
            fmt={(v) => line.pct(v)}
            tick={(v) => line.pct(v, true)}
            highTick={cap === null ? undefined : `${cap} limit`}
          />
          {s.after.length ? (
            <>
              <h4 className="pa-cols">If nothing replaces what expires</h4>
              <dl className="pa-steps">
                <StressStep label="Now" value={s.value} inside={s.inside} trades={s.trades.length} high={line.high} reach={reach} />
                {s.after.map((a) => (
                  <StressStep
                    key={a.expiration}
                    label={`After ${dayMonth(a.expiration)}`}
                    value={a.value}
                    inside={a.inside}
                    trades={a.trades}
                    high={line.high}
                    reach={reach}
                  />
                ))}
              </dl>
            </>
          ) : null}
        </div>
        {split ? (
          <div>
            <div className="pa-cols">
              <span>Trades that make up the loss</span>
              <span>{shock.full}</span>
            </div>
            <StressTrades s={s} />
          </div>
        ) : null}
      </div>
      <BoxButtons>
        <BoxButton id="stressAll">Every trade</BoxButton>
        <BoxButton id="overTime">Over time</BoxButton>
        <PageLink to="/config/rules">Change the limit</PageLink>
      </BoxButtons>
    </Card>
  );
}

export const STRESS_LIMIT_HELP: CardHelpContent = {
  title: "Reading the stress limit",
  body: (
    <>
      <HelpSection title="The loss">
        <p>
          Every trade repriced at one bad fall: each name moves by its beta and volatility rises, with time held still. It is a model of one
          shock, not the most you can lose.
        </p>
      </HelpSection>
      <HelpSection title="Over the limit">
        <p>
          New ideas are held back, income trades and time spreads both, until the loss is back inside. Nothing you hold is closed, no order
          is placed, and hedges and delta ideas stay.
        </p>
      </HelpSection>
      <HelpSection title="If nothing replaces what expires">
        <p>The same shock without the trades expiring by each of the next two dates, with no assignment taken and nothing new opened.</p>
      </HelpSection>
      <HelpSection title="Estimated and not priced">
        <p>
          A trade our model has no price for is estimated from the broker&apos;s own greeks and marked. One nothing can price is named and
          left out, so the true loss may be larger.
        </p>
      </HelpSection>
      <GuideLink to="/help/live#portfolio" />
    </>
  ),
};

/* ---------------------------------------------------------------- one name, one normal day */

const NAME_ROWS = 6;

type NamedDay = ManagePortfolioUnderlying & { normalDay: NonNullable<ManagePortfolioUnderlying["normalDay"]> };

/** Every name with a normal day to read, largest first. */
export function nameDays(p: ManagePortfolio): NamedDay[] {
  return p.underlyings
    .filter((u): u is NamedDay => (u.normalDay?.dollars ?? null) !== null)
    .sort((a, b) => (b.normalDay.dollars ?? 0) - (a.normalDay.dollars ?? 0));
}

export function NameDayRows({ p, limit = NAME_ROWS }: { p: ManagePortfolio; limit?: number | null }) {
  const band = p.bands?.nameDay ?? null;
  const all = nameDays(p);
  const rows = limit === null ? all : all.slice(0, limit);
  const rest = all.slice(rows.length);
  if (all.length === 0) return <p className="muted">no name could be read</p>;
  const line = band?.high != null && p.netLiq !== null ? band.high * p.netLiq : null;
  const reach = Math.max(1, line ?? 0, all[0]!.normalDay.dollars ?? 0) * 1.12;
  const at = (v: number) => `${((v / reach) * 100).toFixed(1)}%`;
  const places = placesApart(band?.value == null ? null : band.value * 100, [band?.high == null ? null : band.high * 100]);
  return (
    <>
      <div className="pa-cols pa-nm-cols" aria-hidden="true">
        <span>Name</span>
        <span>If it moves against you</span>
        <span>Of net liq</span>
        <span className="pa-nm-wide">{p.benchmark ?? "SPY"} delta</span>
      </div>
      <ul className="pa-bars pa-nm">
        {rows.map((u) => {
          const n = u.normalDay;
          return (
            <li
              key={u.underlying}
              className={band?.over.includes(u.underlying) ? "is-over" : undefined}
              title={`${u.underlying} ${n.side ?? "either way"} ${fmtFrac(n.movePct, 1)}${n.partial ? " · some of its legs could not be read" : ""}`}
            >
              <span className="pa-bars-name">
                {u.underlying}
                {n.partial ? <span className="pa-doubt"> *</span> : null}
              </span>
              <span className="pa-track" aria-hidden="true">
                <span style={{ left: 0, width: at(n.dollars ?? 0) }} />
                {line === null ? null : <i className="pa-limit-tick" style={{ left: at(line) }} />}
              </span>
              <span className="pa-bars-num">{whole(-(n.dollars ?? 0))}</span>
              <span className="pa-bars-num pa-quiet">{n.pctNetLiq === null ? "—" : `${(n.pctNetLiq * 100).toFixed(places)}%`}</span>
              <span className="pa-bars-num pa-quiet pa-nm-wide">
                {u.bwd === null ? "—" : `${u.bwd >= 0 ? "+" : "−"}${Math.abs(u.bwd).toFixed(1)} sh`}
              </span>
            </li>
          );
        })}
      </ul>
      <p className="pa-legend">
        {line === null ? null : (
          <span>
            <i aria-hidden="true" /> Limit, {fmtFrac(band?.high, 2)} of net liq, {dollars(line)}
          </span>
        )}
        {rest.length ? (
          <span>
            {plural(rest.length, "more name")}, {rest.length === 1 ? "" : "each "}
            {dollars(rest[0]!.normalDay.dollars ?? 0)} or less
          </span>
        ) : null}
      </p>
    </>
  );
}

/** What each name loses on an ordinary day against its position, one name at a time. A warning only. */
export function NameDayCard({ p }: { p: ManagePortfolio }) {
  const band = p.bands?.nameDay ?? null;
  if (!band) return null;
  const rule = guidanceItems(p, "nameDay");
  const [first, ...more] = band.over;
  const overLabel = first ? `${first}${more.length ? ` +${more.length}` : ""} over` : "over limit";
  const chips = [
    ...(band.leftOut.length
      ? [
          <WarnChip key="unread" label={`${band.leftOut.length} not read`} title="No figure for these">
            {band.leftOut.join(", ")}: no price or no volatility to read a normal day from.
          </WarnChip>,
        ]
      : []),
    ...(rule.length
      ? [
          <WarnChip key="over" label={overLabel} title="Over one normal day">
            {rule}
            <span className="warn-card-note">A warning only: it holds nothing back.</span>
          </WarnChip>,
        ]
      : band.inside === false
        ? [
            <span key="over" className="chip chip-warn">
              {overLabel}
            </span>,
          ]
        : []),
  ];
  return (
    <Card
      title="One name, one normal day"
      collapseKey="one name, one normal day"
      className="pa-at-name"
      help={NAME_DAY_HELP}
      warnings={chips.length ? chips : undefined}
    >
      <NameDayRows p={p} />
      <BoxButtons>
        <BoxButton id="nameAll">Every name</BoxButton>
        <BoxButton id="deltaIdeas">Ideas</BoxButton>
      </BoxButtons>
    </Card>
  );
}

export const NAME_DAY_HELP: CardHelpContent = {
  title: "Reading one name's normal day",
  body: (
    <>
      <HelpSection title="Each bar">
        <p>
          What the name&apos;s delta loses on one ordinary day against you: its delta in shares, times its price, times its own implied
          one-day move. Delta alone, so it sizes the position and does not forecast the day.
        </p>
      </HelpSection>
      <HelpSection title="Over the line">
        <p>
          A warning only. Nothing is held back. Cut the name&apos;s delta by rolling or closing part of it, or keep it knowing one name now
          decides your day.
        </p>
      </HelpSection>
      <HelpSection title="Why not beta-weighted delta">
        <p>Beta-weighted delta says how a name moves with the market. It says little about the day the name moves on its own.</p>
      </HelpSection>
      <GuideLink to="/help/live#portfolio" />
    </>
  ),
};

/* ---------------------------------------------------------------- reports before it expires */

const REPORT_TIME: Record<string, string> = { BTO: "before the open", BMO: "before the open", AMC: "after the close" };

/** How long after its report a trade's short expires, in words. */
export function expiresAfter(report: string, expiration: string | null): string {
  if (!expiration) return "";
  const days = Math.round((Date.parse(`${expiration}T00:00:00Z`) - Date.parse(`${report}T00:00:00Z`)) / 86_400_000);
  if (!Number.isFinite(days)) return "";
  return days <= 0 ? "expires the same day" : days === 1 ? "expires the next day" : `expires ${days} days later`;
}

/** The trades whose name reports before their nearest short expires, soonest first. */
export function ReportsCard({ p }: { p: ManagePortfolio }) {
  const e = p.ladder?.earnings;
  if (!e) return null;
  // An evaluation from before the reports were listed one by one has them by date.
  const rows =
    e.reports && e.reports.length > 0
      ? e.reports.map((r) => ({
          key: r.tradeId,
          name: r.underlying,
          date: r.date,
          time: r.timeOfDay,
          expiration: r.expiration,
          loss: r.downside,
        }))
      : e.byDate.map((d) => ({
          key: d.date,
          name: [...new Set(d.trades.map((t) => t.replace(/-\d{6}-\d+$/, "")))].join(", "),
          date: d.date,
          time: null,
          expiration: null,
          loss: d.downside,
        }));
  const n = e.trades.length;
  const rule = guidanceItems(p, "reports");
  const chip =
    n > 0 ? (
      <WarnChip label={`${n} to decide`} title="Reports before the short expires">
        <p>
          {plural(n, "trade")} {n === 1 ? "reports" : "report"} before the short expires:{" "}
          {e.thetaShare === null ? "—" : `${Math.round(e.thetaShare * 100)}%`} of theta, {whole(e.downside)} of downside. Decide before each
          report whether to hold through it.
        </p>
        {rule}
      </WarnChip>
    ) : undefined;
  return (
    <Card title="Reports before it expires" collapseKey="reports before it expires" help={REPORTS_HELP} warnings={chip}>
      {rows.length === 0 ? (
        <p className="muted">no held name reports before its short expires</p>
      ) : (
        <>
          <div className="pa-cols" aria-hidden="true">
            <span>Name and report</span>
            <span>Most it can lose</span>
          </div>
          <ul className="pa-bars pa-reports">
            {rows.map((r) => (
              <li key={r.key}>
                <span className="pa-bars-name">
                  <b>{r.name}</b>
                  <small>
                    {dayMonth(r.date)}
                    {r.time ? `, ${REPORT_TIME[r.time] ?? "time not known"}` : ""}
                  </small>
                </span>
                <span className="pa-rep-when">{expiresAfter(r.date, r.expiration)}</span>
                <span className={`pa-bars-num ${r.loss !== null && Math.round(r.loss) < 0 ? "pnl-neg" : "muted"}`}>{whole(r.loss)}</span>
              </li>
            ))}
          </ul>
        </>
      )}
      <BoxButtons>{rows.length ? <PageLink to="/live/positions">Positions</PageLink> : null}</BoxButtons>
    </Card>
  );
}

export const REPORTS_HELP: CardHelpContent = {
  title: "Reading reports before it expires",
  body: (
    <>
      <HelpSection title="What is listed">
        <p>Each trade whose name reports earnings before its nearest short expires, soonest first, with what it can still lose.</p>
      </HelpSection>
      <HelpSection title="What to decide">
        <p>
          A normal day&apos;s move does not cover a report. Close or shrink the trade before it, or hold it on purpose. A trade opened for
          the report itself is listed too.
        </p>
      </HelpSection>
      <GuideLink to="/help/live#portfolio" />
    </>
  ),
};

/* ---------------------------------------------------------------- where the P&L came from */

const PERIOD: Record<string, string> = { week: "week", month: "month", quarter: "3 months" };

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** The gap a chip points at: under a dollar it is rounding, and its row still says it. */
const GAP_CHIP = 1;

function Net({ v }: { v: number | null }) {
  return <b className={v === null || v === 0 ? undefined : v > 0 ? "pnl-pos" : "pnl-neg"}>{fmtCash(v)}</b>;
}

/** A cost as the table signs it: what it took off. */
const cost = (v: number) => fmtCash(v === 0 ? 0 : -v);

function MoneyCells({ m, net }: { m: Omit<ManageMoney, "net"> | null; net: number | null }) {
  return (
    <>
      <td data-l="Gross">{m ? fmtCash(m.gross) : "—"}</td>
      <td data-l="Fees">{m ? cost(m.fees) : "—"}</td>
      <td data-l="Settlement">{m ? cost(m.settlement) : "—"}</td>
      <td data-l="Net">
        <Net v={net} />
      </td>
    </>
  );
}

function SourceHead({ first }: { first: string }) {
  return (
    <thead>
      <tr>
        <th scope="col">{first}</th>
        <th scope="col">Gross</th>
        <th scope="col">Fees</th>
        <th scope="col">Settlement</th>
        <th scope="col">Net</th>
      </tr>
    </thead>
  );
}

function SourceTable({ x }: { x: ManagePnlPeriod }) {
  if (x.error || !x.positions || !x.zeroDte) return <p className="muted">{x.error ?? "not read"}</p>;
  const [a, b] = [x.positions, x.zeroDte];
  const both = { gross: a.gross + b.gross, fees: a.fees + b.fees, settlement: a.settlement + b.settlement };
  // Income and what is not explained are no trade's, so they have a net and no costs: the trades then total first.
  const apart = Boolean(x.income || x.unexplained);
  const extra = (label: string, sub: string, v: number | null) =>
    v === null || v === 0 ? null : (
      <tr>
        <th scope="row">
          {label}
          <small>{sub}</small>
        </th>
        <MoneyCells m={null} net={v} />
      </tr>
    );
  return (
    <table className="pa-src">
      <SourceHead first="Source" />
      <tbody>
        <tr>
          <th scope="row">
            Positions<small>closed, and open at mark</small>
          </th>
          <MoneyCells m={a} net={a.net} />
        </tr>
        <tr>
          <th scope="row">
            0DTE<small>opened and settled the same day</small>
          </th>
          <MoneyCells m={b} net={b.net} />
        </tr>
        {apart ? (
          <tr>
            <th scope="row">Both sides</th>
            <MoneyCells m={both} net={a.net + b.net} />
          </tr>
        ) : null}
        {extra("Dividends and interest", "and other cash that is no trade's", x.income)}
        {extra("Not explained", "the part of the change the rows above do not reach", x.unexplained)}
        <tr className="pa-src-total">
          <th scope="row">
            Net liq change
            <small>{x.deposits ? `without ${fmtCash(x.deposits)} of deposits and withdrawals` : "no deposits or withdrawals"}</small>
          </th>
          <MoneyCells m={apart ? null : both} net={x.netLiqChange} />
        </tr>
      </tbody>
    </table>
  );
}

function MonthBar({ v, most }: { v: number | null; most: number }) {
  const w = v === null ? 0 : (Math.abs(v) / most) * 50;
  return (
    <span className="pa-mb" aria-hidden="true">
      {v ? <span className={v > 0 ? "is-up" : "is-down"} style={{ [v > 0 ? "left" : "right"]: "50%", width: `${w.toFixed(1)}%` }} /> : null}
    </span>
  );
}

function SourceMonths({ months }: { months: ManagePnlPeriod[] }) {
  const most = Math.max(1, ...months.flatMap((m) => [Math.abs(m.positions?.net ?? 0), Math.abs(m.zeroDte?.net ?? 0)]));
  return (
    <div>
      <div className="pa-cols pa-mos-cols" aria-hidden="true">
        <span>Month</span>
        <span>Positions</span>
        <span>0DTE</span>
      </div>
      <ul className="pa-bars pa-mos">
        {[...months].reverse().map((m) => (
          <li
            key={m.id}
            title={m.error ?? (m.partial ? `measured from ${m.from ?? "—"}, when the record starts` : `${m.from ?? "—"} to ${m.to ?? "—"}`)}
          >
            <span>
              {MONTHS[Number(m.id.slice(5, 7)) - 1] ?? m.id}
              {m.partial ? "*" : ""}
            </span>
            <MonthBar v={m.positions?.net ?? null} most={most} />
            <Net v={m.positions?.net ?? null} />
            <MonthBar v={m.zeroDte?.net ?? null} most={most} />
            <Net v={m.zeroDte?.net ?? null} />
          </li>
        ))}
      </ul>
    </div>
  );
}

/** The account's P&L over a period by where it came from, adding up to the change in net liq. */
export function SourceCard({ s }: { s: ManagePnlSource | null | undefined }) {
  const [chosen, setChosen] = useState("quarter");
  if (!s) return null;
  const x = s.periods.find((q) => q.id === chosen) ?? s.periods[0] ?? null;
  const names = s.zeroDteUnderlyings.join(" and ");
  const gap = x && !x.error ? x.unexplained : null;
  return (
    <Card
      title="P&L by source"
      collapseKey="p&l by source"
      className="pf-cq pa-wide"
      help={sourceHelp(names)}
      warnings={[
        ...(x?.partial && !x.error
          ? [
              <WarnChip key="partial" label={`from ${x.from ? dayMonth(x.from) : "—"}`} title="Shorter than the period">
                The stored record starts {x.from ?? "later"}, after the period does, so this measures from there.
              </WarnChip>,
            ]
          : []),
        ...(gap !== null && Math.abs(gap) >= GAP_CHIP
          ? [
              <WarnChip key="gap" label={`${fmtCash(gap)} not explained`} title="The rows do not reach net liq">
                The broker&apos;s net liq moved by {fmtCash(gap)} more than the trades and cash on its own record add up to. The usual cause
                is a net liq struck at other marks than the positions beside it.
              </WarnChip>,
            ]
          : []),
        s.periods.length > 1 ? (
          <span key="period" className="mode-toggle" role="group" aria-label="period">
            {s.periods.map((q) => (
              <button
                key={q.id}
                type="button"
                className={q === x ? "mode-btn active" : "mode-btn"}
                aria-pressed={q === x}
                onClick={() => setChosen(q.id)}
              >
                {PERIOD[q.id] ?? q.id}
              </button>
            ))}
          </span>
        ) : null,
      ]}
    >
      {s.error || !x ? (
        <p className="muted">{s.error ?? "no period to read"}</p>
      ) : (
        <div className="pa-two">
          <SourceTable x={x} />
          {s.months.length ? <SourceMonths months={s.months} /> : null}
        </div>
      )}
      <BoxButtons>
        <BoxButton id="sourceNames">Every name</BoxButton>
        <BoxButton id="sourceDays">Every 0DTE day</BoxButton>
      </BoxButtons>
    </Card>
  );
}

/** One period's parts, by name or by 0DTE day, adding up to that side's row on the card. */
export function SourceList({ x, by }: { x: ManagePnlPeriod; by: "name" | "day" }) {
  const side = by === "name" ? x.positions : x.zeroDte;
  if (x.error || !side) return <p className="muted">{x.error ?? "not read"}</p>;
  const rows =
    by === "name"
      ? x.byName.map((r) => ({ key: r.underlying, label: r.underlying, m: r }))
      : x.byDay.map((r) => ({ key: `${r.day}-${r.underlying}`, label: `${dayMonth(r.day)}, ${r.underlying}`, m: r }));
  if (rows.length === 0) return <p className="muted">nothing in this period</p>;
  return (
    <table className="pa-src">
      <SourceHead first={by === "name" ? "Name" : "Day"} />
      <tbody>
        {rows.map((r) => (
          <tr key={r.key}>
            <th scope="row">{r.label}</th>
            <MoneyCells m={r.m} net={r.m.net} />
          </tr>
        ))}
        <tr className="pa-src-total">
          <th scope="row">Total</th>
          <MoneyCells m={side} net={side.net} />
        </tr>
      </tbody>
    </table>
  );
}

export function periodLabel(id: string): string {
  return PERIOD[id] ?? id;
}

function sourceHelp(names: string): CardHelpContent {
  return {
    title: "Reading P&L by source",
    body: (
      <>
        <HelpSection title="The two sides">
          <p>
            0DTE is every {names || "index"} option first traded on the day it expires. Positions is everything else: what closed in the
            period, and the change in the mark of what is still open.
          </p>
        </HelpSection>
        <HelpSection title="Adding up">
          <p>
            Net is gross less fees less settlement. The rows add up to the change in the broker&apos;s net liq, without deposits and
            withdrawals. What they do not reach is its own row, not explained, and is never shared out.
          </p>
        </HelpSection>
        <HelpSection title="Months">
          <p>Each month alone, from the last evaluation before it to its own last. A * marks one the stored record only covers in part.</p>
        </HelpSection>
        <GuideLink to="/help/live#portfolio" />
      </>
    ),
  };
}

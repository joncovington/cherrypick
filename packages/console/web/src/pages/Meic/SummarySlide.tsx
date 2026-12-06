/**
 * MEIC's today tab (#1739): one window of the ledger, its range picked by the segments and its session
 * by the day arrows. One read-window line at the top says what is read; the session's five figures sit
 * in one strip, with the cost line under it that adds up to the net and the rates in one collapsed
 * statistics line; then the trades, how they were built and why the rest were refused; the entries
 * table behind a fold. A window with nothing closed or held says so in one waiting line instead of a
 * card per empty slice.
 *
 * The slide reads `useMeicSummary`, the one-read endpoint (`/api/meic/summary`, readers/meic.ts "The
 * summary slide's one read"). Every figure arrives computed; the slide derives nothing beyond
 * presentation arithmetic (a percentage of a figure the payload carries, a bar's width from a max it
 * carries). Money is the suite's one layout, computed server-side: gross − fees − settlement = net,
 * signed cash flow, whole-position dollars. Tone is sign-only, never a verdict.
 *
 * The scope is the PAGE's (the manifest header's symbol/arm/era selects): one scope per MEIC page, so
 * the slide cannot disagree with the tabs beside it. "day" scopes to the page's resolved session; the
 * other ranges widen from it, ET-anchored server-side.
 *
 * The `.ts-` class names are the trade-summary block of styles.css, pinned by the tests.
 */
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMeicSummary } from "../../lib/api";
import { fmtCount, fmtDollarsShort, plural } from "../../lib/format";
import { etClock } from "../../lib/etTime";
import { feeDragPct, meicSetApartGroup, type MeicSummarySlice } from "@console/shared";
import type { TradingMode } from "@console/shared";
import type { MeicScope } from "./MeicTables";
import { Section } from "../../components/Section";
import { tone } from "../../components/performance/ArmStrip";
import { Tile } from "../../components/performance/Tile";
import { TileGrid } from "../../components/performance/TileGrid";
import { TESTED_STATUS } from "../../lib/testedStatus";
import { etToday } from "../../components/table/DateRange";
import { SortTh, sortRows, useSort } from "../../components/DataTable";
import {
  RANGES,
  type Range,
  fmtUsd,
  fmtUsdPlain,
  intervalLine,
  sessionLabel,
  TsCard,
  TsEmpty,
  FaceSwitch,
  useFace,
} from "../../components/summary/kit";

export interface MeicSummaryProps {
  /** The page's mode (the PaperLiveBadge toggle) and scope, from the manifest header. Defaults
   *  to every arm and symbol together; the header narrows. One scope per MEIC page. */
  mode: TradingMode;
  scope?: Partial<MeicScope>;
  /** The page's session (the header's day select) — "day" scopes to it. Null = latest session. */
  day: string | null;
  /** Step the page's session back/forward a day (the header's select follows). Null when the
   *  manifest carries no day list, in which case the arrows sit disabled. */
  onDayStep: (delta: -1 | 1) => void;
  /** Whether the arrows can move at all (the manifest has a session list to step through). */
  canStepDay: boolean;
}

/* ---------------------------------------------------------------------------
 * The session: five figures in one strip, the cost line under it, the rates folded away
 * ------------------------------------------------------------------------- */

/**
 * What the pooled figures left out, in words (#1738): each set-apart group's net and trades over the
 * window, from the reader's own lines, which the by-arm card's rows foot to.
 */
export function setApartWords(lines: NonNullable<MeicSummarySlice["setApart"]>): string[] {
  return lines.map((l) => {
    const who = l.group === "control" ? "control" : plural(l.arms, "past advisor arm");
    return `${who} ${l.net === null ? "n/r" : fmtUsd(l.net)} on ${l.trades.toLocaleString("en-US")} trade${l.trades === 1 ? "" : "s"}`;
  });
}

/** The set-apart line under the strip: what every figure on the slide but the by-arm card leaves out. */
function SetApartLine({ s }: { s: MeicSummarySlice }) {
  const words = setApartWords(s.setApart ?? []);
  if (words.length === 0) return null;
  return (
    <p className="muted ts-setapart">
      Left out of every figure here, and on its own row in by arm: {words.join(" · ")}. Pick one in the arm picker to read it alone.
    </p>
  );
}

/** The window's rates in one line, each with what it is over: the figures the three gauges drew. */
function statisticsLine(s: MeicSummarySlice): string {
  const h = s.hero;
  const r = s.returnOnRisk;
  // The recorded fees alone would understate the drag while any went unrecorded.
  const drag = h.net === null ? null : feeDragPct(h.fees, h.credit);
  return [
    `premium capture ${s.captureRawPct === null ? "n/r" : `${s.captureRawPct.toFixed(1)}%`}`,
    r.rorRawPct === null || r.capitalAtRisk === null
      ? `return on risk n/r: ${h.net === null ? "fees not recorded on every condor" : "no capital at risk recorded"}`
      : `return on risk ${r.rorRawPct.toFixed(1)}% of ${fmtUsdPlain(r.capitalAtRisk)} at risk (${r.coverage ?? "n/r"} settled rows)`,
    `fee drag ${drag === null ? "n/r" : `${drag.toFixed(1)}%`}`,
    `open risk ${fmtUsdPlain(h.openRisk)}`,
  ].join(" · ");
}

/**
 * The session's strip: closed net, what is held, net per condor with its interval, condors won, and
 * evaluations filled. Each figure appears once on the slide. A net over condors whose fees were never
 * recorded is n/r (the reader counts those fees at $0). While the window reaches today and something is
 * held, the reader marks it (`hero.openMark`, the Live page's MEIC mark): the open tile shows the mark
 * and the third tile the marked net, closed plus open before closing costs, in place of net per
 * condor. A held condor it could not mark makes both n/r, and the tile says how many. Held in a past
 * window, it is counted with its risk and not marked.
 */
function SessionCard({ s }: { s: MeicSummarySlice }) {
  const h = s.hero;
  const noCloses = h.trades === 0;
  const mean = h.shape?.mean ?? null;
  const ev = s.evaluations;
  const settlement = h.settlement === null ? "n/r" : fmtUsdPlain(h.settlement);
  // Marked only while something is held and the window reaches today (the reader's rule).
  const mark = h.openMark ?? null;
  const markedNet = mark === null || mark.value === null || h.net === null ? null : Math.round((h.net + mark.value) * 100) / 100;
  const netNote = noCloses
    ? "nothing settled in this window"
    : h.feesMissing > 0
      ? `fees not recorded on ${h.feesMissing} of ${plural(h.trades, "condor")}`
      : `${plural(h.trades, "condor")} · after every cost`;
  return (
    <TsCard title="net and costs" className="lv-12">
      <TileGrid count={5}>
        <Tile
          label="closed net"
          value={noCloses ? "no closes" : h.net === null ? "n/r" : fmtUsd(h.net)}
          tone={noCloses ? "dim" : tone(h.net)}
          note={netNote}
        />
        {mark === null ? (
          <>
            <Tile
              label="open"
              value={h.openTrades === 0 ? "none" : `${h.openTrades} held`}
              tone="dim"
              note={h.openTrades === 0 ? "nothing held" : `open risk ${fmtUsdPlain(h.openRisk)} · not marked here`}
            />
            <Tile
              label="net per condor"
              value={mean === null ? "—" : fmtUsd(mean)}
              tone={tone(mean)}
              note={intervalLine(h.shape) ?? (noCloses ? "no closed condors" : "too few to state an interval")}
            />
          </>
        ) : (
          <>
            <Tile
              label="open, marked"
              value={mark.value === null ? "n/r" : fmtUsd(mark.value)}
              tone={mark.value === null ? "dim" : tone(mark.value)}
              note={
                mark.value === null
                  ? `${mark.unmarked} of ${plural(h.openTrades, "condor")} held could not be marked or have no fees recorded`
                  : `${plural(h.openTrades, "condor")} held · marked ${etClock(mark.at)}`
              }
            />
            <Tile
              label="marked net"
              value={markedNet === null ? "n/r" : fmtUsd(markedNet)}
              tone={markedNet === null ? "dim" : tone(markedNet)}
              note="closed + open, before closing costs"
            />
          </>
        )}
        <Tile
          label="won"
          value={noCloses ? "—" : h.net === null ? "n/r" : `${h.wins} of ${h.trades}`}
          tone="dim"
          note={
            noCloses
              ? "no closed condors"
              : h.net === null || h.winPct === null
                ? "fees not recorded on every condor"
                : `${Math.round(h.winPct)}% of condors · ${h.daysWon} of ${plural(h.sessions, "session")}`
          }
        />
        <Tile
          label="filled"
          value={ev.evaluated === 0 ? "—" : `${fmtCount(ev.filled)} of ${fmtCount(ev.evaluated)}`}
          tone="dim"
          note={ev.evaluated === 0 ? "no evaluations recorded" : `${fmtCount(ev.refused)} evaluations refused`}
        />
      </TileGrid>
      {!noCloses && (
        <p className="ts-num ts-costline">
          <span>gross {fmtUsd(h.gross)}</span> <span>− fees {h.net === null ? "n/r" : fmtUsdPlain(h.fees)}</span>{" "}
          <span>− settlement {settlement}</span> <span>= net {h.net === null ? "n/r" : fmtUsd(h.net)}</span>{" "}
          <span className="ts-muted">slippage {fmtUsdPlain(h.slippage)}, already in the fills</span>
        </p>
      )}
      <p className="ts-muted ts-costline">
        <Link to="/meic/history">the closed trades</Link> · <Link to="/meic/positions">every position</Link> ·{" "}
        <Link to="/meic/attempts">every attempt</Link>
      </p>
      <details className="ts-stats">
        <summary>
          statistics <span className="ts-muted">· {statisticsLine(s)}</span>
        </summary>
        <p className="ts-muted">
          Premium capture is net over premium sold; return on risk is net over the wings&apos; capital at risk; fee drag is fees over
          premium sold.
        </p>
      </details>
    </TsCard>
  );
}

/* ---------------------------------------------------------------------------
 * Leg outcomes — `ic_spread_legs` per side: credit the wing SOLD (per-side net is not a ledger
 * fact), the leg state counts, and the stop cost the wing charged. The header carries the
 * leg-pair identity the module's margin read is built on; the footer line, the fee bar.
 * ------------------------------------------------------------------------- */

function BySide({ s, className }: { s: MeicSummarySlice; className?: string }) {
  const known = s.legs.filter((l) => l.credit > 0 || l.expired + l.stopped + l.settled + l.other > 0);
  if (s.pairs.trades === 0 && known.length === 0) return <TsEmpty what="leg outcomes" className={className} />;
  const max = Math.max(...s.legs.map((l) => l.credit), 1);
  const p = s.pairs;
  return (
    <TsCard
      title="leg outcomes"
      className={className}
      aside={
        <span className="ts-muted">
          {p.trades} pairs · clean {p.cleanPct === null ? "n/r" : `${p.cleanPct.toFixed(1)}%`} · double-stop{" "}
          {p.doubleStopPct === null ? "n/r" : `${p.doubleStopPct.toFixed(1)}%`}
        </span>
      }
    >
      {s.legs.map((l) => (
        <div className="ts-side" key={l.side}>
          <div className="ts-side-head">
            <span>{l.side}</span>
            <span className="ts-num ts-pos">credit {fmtUsd(l.credit)}</span>
          </div>
          <div className="ts-hbar">
            <div className="ts-hbar-fill ts-pos" style={{ width: `${((l.credit / max) * 100).toFixed(1)}%` }} />
          </div>
          <div className="ts-side-sub">
            {l.expired} expired · {l.stopped} stopped · {l.settled} settled{l.other > 0 ? ` · ${l.other} other` : ""} · stop debits −
            {fmtUsd(l.stopCost).slice(1)}
          </div>
        </div>
      ))}
      <div className="ts-side-sub">
        fee bar {p.breakevenBarPct === null ? "n/r" : `${p.breakevenBarPct.toFixed(1)}%`} of credit — avg fee over avg credit sold, the
        module's breakeven identity
      </div>
    </TsCard>
  );
}

/* ---------------------------------------------------------------------------
 * By entry time — two stacked bar rows on one shared hour axis, because "where we trade most"
 * and "where the trade pays" are different questions the old single bar conflated: total net
 * scales with opportunity, so a busy-but-thin hour out-towered the hour that actually pays.
 *
 *   performance row — avg net per trade, tone by sign, losses as short markers;
 *   evidence row — a slim muted bar per hour, scaled on ITS OWN scale: activity at a glance,
 *   and thin buckets read thin twice (an average without its n is a coincidence, not a finding).
 *
 * Win % and the bucket's total net travel in the tooltip, verbatim — a number, never a tint:
 * colour carries sign, never a verdict, and nobody distinguishes 83% from 87% of green.
 * ------------------------------------------------------------------------- */

/** The MEIC breakdowns' faces: per trade by default (an edge question), total (what the bucket
 *  contributed). A total is the payload's own (entry time) or avg × trades (weekday, wing, delta),
 *  presentation arithmetic over figures the payload carries. */
const PER_FACES = ["per trade", "total"] as const;

function ByEntryTime({ s, className }: { s: MeicSummarySlice; className?: string }) {
  const [face, , setFace] = useFace("breakdown:by entry time", PER_FACES);
  const rows = s.entryTime;
  if (rows.length === 0) return <TsEmpty what="by entry time" className={className} />;
  // An hour whose net is n/r (a condor there has no fees recorded) draws no bar.
  const valueOf = (b: (typeof rows)[number]) => (b.net === null ? null : face === "total" ? b.net : (b.avg ?? 0));
  const maxAvg = Math.max(...rows.map((b) => Math.abs(valueOf(b) ?? 0)), 1);
  const maxCount = Math.max(...rows.map((b) => b.count), 1);
  return (
    <TsCard
      title="by entry time"
      className={className}
      aside={
        <span className="ts-muted">
          entries beneath <FaceSwitch faces={PER_FACES} face={face} onFace={setFace} />
        </span>
      }
    >
      <div className="ts-times">
        {rows.map((b) => {
          const avg = valueOf(b);
          const h = `${((Math.abs(avg ?? 0) / maxAvg) * 100).toFixed(1)}%`;
          const evidence = `${((b.count / maxCount) * 100).toFixed(1)}%`;
          const tip = [
            b.label + (b.offSession ? " (off-session)" : ""),
            b.net === null ? "n/r: fees not recorded on a condor here" : `avg ${fmtUsd(b.avg ?? 0)}/trade`,
            `${b.count} ${b.count === 1 ? "entry" : "entries"}`,
            ...(b.net === null ? [] : [b.winPct === null ? "nothing settled" : `win ${b.winPct.toFixed(1)}%`, `total ${fmtUsd(b.net)}`]),
          ].join(" · ");
          return (
            <div className="ts-time" key={b.hour} title={tip}>
              <div className="ts-time-area">
                {avg === null ? (
                  <span className="ts-muted">n/r</span>
                ) : avg >= 0 ? (
                  <div className="ts-vbar ts-pos" style={{ height: h }} />
                ) : (
                  <div className="ts-vbar ts-neg ts-marker" style={{ height: h }} />
                )}
              </div>
              <div className="ts-evidence">
                <div className="ts-evidence-fill" style={{ width: evidence }} />
                <span className="ts-evidence-n">{b.count}</span>
              </div>
              <div className={`ts-time-label${b.offSession ? " ts-off" : ""}`}>{b.hour}h</div>
            </div>
          );
        })}
      </div>
      <div className="ts-timescale">
        <span className="ts-muted">
          Above the line: net {face === "total" ? "in total" : "per condor"} entered in that hour. Below it, in gray: how many condors were
          entered, with the count under each bar (most {maxCount}).
        </span>
      </div>
    </TsCard>
  );
}

/* ---------------------------------------------------------------------------
 * Entries table — the trade-table standard's columns, cut to what a window summary shows. The
 * rows come from the same reader the session/history tables use, so they cannot disagree.
 * ------------------------------------------------------------------------- */

function EntriesTable({ s, onPage }: { s: MeicSummarySlice; onPage: (p: number) => void }) {
  if (s.entries.rows.length === 0) return <TsEmpty what="entries" />;
  const multi = s.entries.pages > 1;
  // The pager reads the PAYLOAD's resolved page — the reader clamped the URL's ask onto
  // 1..pages, and the card says what it shows. The URL is the request, not the display.
  const p = s.entries.page;
  return (
    <TsCard
      title="entries"
      aside={
        <span className="ts-muted">
          {multi ? (
            <span className="ts-pager">
              <button aria-label="previous page" disabled={p <= 1} onClick={() => onPage(p - 1)} title="newer entries">
                ‹
              </button>
              page {p} of {s.entries.pages}
              <button aria-label="next page" disabled={p >= s.entries.pages} onClick={() => onPage(p + 1)} title="older entries">
                ›
              </button>
            </span>
          ) : null}
          {s.entries.total} filled in window
        </span>
      }
    >
      <div className="table-scroll">
        <table className="ts-table">
          <thead>
            <tr>
              <th>time</th>
              <th>arm</th>
              <th>sym</th>
              <th className="num">credit</th>
              <th>structure</th>
              <th className="num">net</th>
            </tr>
          </thead>
          <tbody>
            {s.entries.rows.map((e, i) => (
              <tr key={`p${s.entries.page}-${e.time ?? "?"}-${e.arm}-${i}`}>
                <td>{e.time ?? "—"}</td>
                <td>{e.arm}</td>
                <td>{e.symbol}</td>
                <td className="num ts-pos">{fmtUsd(e.credit)}</td>
                <td className="ts-muted">{e.structure}</td>
                <td className="num">
                  {e.net === null ? (
                    <span className="ts-muted" title="fees not recorded">
                      n/r
                    </span>
                  ) : (
                    <span className={e.net >= 0 ? "ts-pos" : "ts-neg"}>{fmtUsd(e.net)}</span>
                  )}
                  {e.provisional && <span className="ts-badge ts-badge-warn">provisional</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </TsCard>
  );
}

/* ---------------------------------------------------------------------------
 * Evaluations — the refusal ledger, told twice. A thin funnel bar for the top line (filled share
 * is a proportion of a whole: a bar, not a gauge), then one horizontal bar per
 * `entry_attempts.outcome`, the payload's order (the taxonomy's own order, count-descending
 * inside), each labelled with its dominant `block_detail`. Bars are NEUTRAL — no tone — because
 * a refusal count has no sign: standing aside is a decision, not a loss. The market line carries
 * the ledger's other half, aggregated server-side over exactly the refused rows the outcomes
 * count: is a gate refusing the regime it was built to refuse?
 * ------------------------------------------------------------------------- */

function Evaluations({ s, className }: { s: MeicSummarySlice; className?: string }) {
  const ev = s.evaluations;
  if (ev.evaluated === 0) return <TsEmpty what="evaluations" className={className} />;
  const maxN = Math.max(...ev.outcomes.map((r) => r.n), 1);
  const passPct = (ev.filled / ev.evaluated) * 100;
  const m = ev.market;
  const marketBits = [
    m.gexNegPct !== null ? `GEX− ${m.gexNegPct.toFixed(0)}% of refusals` : null,
    m.medianIvRank !== null ? `median IV rank ${m.medianIvRank.toFixed(2)}` : null,
    m.quality !== null ? `session quality ${m.quality}` : null,
  ].filter((x) => x !== null);
  return (
    <TsCard title="evaluations" className={className}>
      <div className="ts-funnel-head">
        <span>
          <strong className="ts-num">{ev.filled.toLocaleString("en-US")}</strong> filled of{" "}
          <strong className="ts-num">{ev.evaluated.toLocaleString("en-US")}</strong> evaluated
        </span>
        <span className="ts-muted">{ev.refused.toLocaleString("en-US")} refused</span>
      </div>
      <div className="ts-hbar ts-funnel">
        <div className="ts-funnel-fill" style={{ width: `${passPct.toFixed(2)}%` }} />
      </div>
      <div className="ts-refusal-bars">
        {ev.outcomes.map((r) => (
          <div className="ts-refusal" key={r.outcome} title={r.dominantDetail ?? r.outcome}>
            <div className="ts-refusal-head">
              <span>{r.outcome.replace(/_/g, " ")}</span>
              <span className="ts-num">{r.n.toLocaleString("en-US")}</span>
            </div>
            <div className="ts-hbar">
              <div className="ts-hbar-fill ts-neutral" style={{ width: `${((r.n / maxN) * 100).toFixed(1)}%` }} />
            </div>
            {r.dominantDetail && <div className="ts-side-sub">{r.dominantDetail}</div>}
          </div>
        ))}
      </div>
      <p className="ts-muted ts-market">
        {marketBits.length > 0 ? `at refusal: ${marketBits.join(" · ")}` : "at refusal: no context recorded"}
      </p>
    </TsCard>
  );
}

/* ---------------------------------------------------------------------------
 * By weekday — the week as a calendar, not a sorted list: Mon→Fri, every day present, a bar
 * per day of avg net per trade. The axis is a real ZERO baseline, so a danger day DROPS
 * beneath it (tone by sign only — red is where a number is negative, not a verdict the card
 * invented); the trade count and the win % ride as small pills beside the day label, numbers
 * first. Volume is deliberately NOT the bar: a 303-trade Friday would flatten Monday's −$406
 * into invisibility, and volume has its own honest row in the entry-time card.
 * ------------------------------------------------------------------------- */

/** A weekday column's figure at $1,000 or more, short enough for a narrow card's column: whole
 *  dollars (`-$1,235`), exact to the dollar since a phone has no hover to read the title by, and
 *  from $100,000 thousands (`+$124K`). Null below $1,000, where the full figure fits. */
export function weekdayShort(v: number): string | null {
  const a = Math.abs(v);
  if (a < 1000) return null;
  const sign = v < 0 ? "-" : "+";
  return a < 100_000 ? `${sign}$${Math.round(a).toLocaleString("en-US")}` : `${sign}${fmtDollarsShort(v)}`;
}

/** The figure under a weekday column: in full, and where it has a short form, that too, which a
 *  narrow card shows in its place (`.ts-wday-short`). */
function WeekdayFigure({ v }: { v: number }) {
  const short = weekdayShort(v);
  if (short === null) return <>{fmtUsd(v)}</>;
  return (
    <>
      <span className="ts-wday-full">{fmtUsd(v)}</span>
      <span className="ts-wday-short">{short}</span>
    </>
  );
}

/** The window is one session: its by-wing, by-delta and by-weekday splits say nothing yet. */
export function oneDay(s: Pick<MeicSummarySlice, "window">): boolean {
  return s.window.from !== null && s.window.from === s.window.to;
}

function ByWeekday({ s, windowLabel, className }: { s: MeicSummarySlice; windowLabel: string; className?: string }) {
  const [face, , setFace] = useFace("breakdown:by weekday", PER_FACES);
  const rows = s.weekday;
  if (rows.length === 0) return <TsEmpty what="by weekday" className={className} />;
  // A day that traded with no average has a condor without fees: n/r, no bar. A day that did not trade is $0.
  const unrecorded = (r: (typeof rows)[number]) => r.trades > 0 && r.avgNet === null;
  const valueOf = (r: (typeof rows)[number]) => (unrecorded(r) ? null : face === "total" ? (r.avgNet ?? 0) * r.trades : (r.avgNet ?? 0));
  const max = Math.max(...rows.map((r) => Math.abs(valueOf(r) ?? 0)), 1);
  return (
    <TsCard
      title="by weekday"
      className={className}
      aside={
        <span className="ts-muted">
          {windowLabel} <FaceSwitch faces={PER_FACES} face={face} onFace={setFace} />
        </span>
      }
    >
      <div className="ts-week-box">
        <div className="ts-week">
          {rows.map((r) => {
            const v = valueOf(r);
            const h = `${((Math.abs(v ?? 0) / max) * 100).toFixed(1)}%`;
            const tip = [
              r.bucket,
              ...(v === null
                ? ["n/r: fees not recorded on a condor here"]
                : [`avg ${fmtUsd(r.avgNet ?? 0)}/trade`, `total ${fmtUsd((r.avgNet ?? 0) * r.trades)}`]),
              `${r.trades} ${r.trades === 1 ? "trade" : "trades"}`,
              r.winPct === null ? "nothing settled" : `win ${r.winPct.toFixed(1)}%`,
            ].join(" · ");
            return (
              <div className="ts-wday" key={r.bucket} title={tip}>
                {/* Fixed half-height in px; the bar is a percentage of it, up or down from zero. */}
                <div className="ts-wday-axis" style={{ height: "90px" }}>
                  {v === null ? null : v >= 0 ? (
                    <div className="ts-vbar ts-pos" style={{ height: h }} />
                  ) : (
                    <div className="ts-vbar ts-neg" style={{ height: h }} />
                  )}
                </div>
                <div className="ts-wday-label">
                  <span className="ts-wday-day">{r.bucket}</span>
                  <span className="ts-wday-pill">{r.trades}</span>
                  <span className={`ts-wday-pill ${r.winPct === null ? "" : r.winPct >= 50 ? "ts-wday-win" : "ts-wday-lose"}`}>
                    {r.winPct === null ? "n/r" : `${Math.round(r.winPct)}%`}
                  </span>
                </div>
                <div className="ts-wday-sub">{v === null ? "n/r" : <WeekdayFigure v={v} />}</div>
              </div>
            );
          })}
        </div>
      </div>
    </TsCard>
  );
}

/* ---------------------------------------------------------------------------
 * Signal breakdown — meic/sessions' deep-analytics block in the summary's bar style. The
 * module's own buckets, the module's own measures (trades, win %, avg net), rendered as one
 * horizontal bar per bucket, scaled by trades, with the money measure beside it. Window-scoped
 * (the toolbar's range), said on the card; a too-thin window would make every band a coin toss,
 * which is why the range label travels with the numbers.
 * ------------------------------------------------------------------------- */

function SignalBreakdown({
  title,
  rows,
  windowLabel,
  className,
}: {
  title: string;
  rows: MeicSummarySlice["delta"];
  windowLabel: string;
  className?: string;
}) {
  const [face, , setFace] = useFace(`breakdown:${title}`, PER_FACES);
  if (rows.length === 0) return <TsEmpty what={title} className={className} />;
  const valueOf = (r: (typeof rows)[number]) => (r.avgNet === null ? null : face === "total" ? r.avgNet * r.trades : r.avgNet);
  const max = Math.max(...rows.map((r) => Math.abs(valueOf(r) ?? 0)), 1);
  return (
    <TsCard
      title={title}
      className={className}
      aside={
        <span className="ts-muted">
          {windowLabel} <FaceSwitch faces={PER_FACES} face={face} onFace={setFace} />
        </span>
      }
    >
      {rows.map((r) => {
        const v = valueOf(r);
        return (
          <div className="ts-side" key={r.bucket} title={`avg net per trade ${r.avgNet === null ? "n/r" : fmtUsd(r.avgNet)}`}>
            <div className="ts-side-head">
              <span className="ts-num">{r.bucket}</span>
              <span className={`ts-num ${v === null ? "ts-muted" : v >= 0 ? "ts-pos" : "ts-neg"}`}>
                {v === null ? "n/r" : `${fmtUsd(v)}${face === "per trade" ? "/trade" : ""}`}
              </span>
            </div>
            <div className="ts-hbar">
              <div
                className={`ts-hbar-fill ${v === null ? "ts-neutral" : v >= 0 ? "ts-pos" : "ts-neg"}`}
                style={{ width: `${((Math.abs(v ?? 0) / max) * 100).toFixed(1)}%` }}
              />
            </div>
            <div className="ts-side-sub">
              {r.trades} trades · win {r.winPct === null ? "n/r" : `${r.winPct.toFixed(1)}%`}
              {face === "total" && r.avgNet !== null ? ` · avg ${fmtUsd(r.avgNet)}/trade` : ""}
            </div>
          </div>
        );
      })}
    </TsCard>
  );
}

/* ---------------------------------------------------------------------------
 * By arm — one row per arm, its own window across the slide's other cards. The hero is one row
 * of this table. The comparison card does NOT narrow when an arm is selected — comparing one arm
 * to itself is meaningless — and says so.
 * ------------------------------------------------------------------------- */

function ByArm({ s, className }: { s: MeicSummarySlice; className?: string }) {
  const sort = useSort();
  if (s.arms.length === 0) return <TsEmpty what="by arm" className={className} />;
  const arms = sortRows(s.arms, sort, {
    arm: (a) => a.arm,
    sym: (a) => a.symbol,
    eval: (a) => a.evaluated,
    filled: (a) => a.filled,
    net: (a) => a.net,
  });
  return (
    <TsCard title="by arm" className={className} aside={<span className="ts-muted">every arm — the comparison card does not narrow</span>}>
      <div className="table-scroll">
        <table className="ts-table">
          <thead>
            <tr>
              <SortTh label="arm" k="arm" sort={sort} />
              <SortTh label="sym" k="sym" sort={sort} />
              <SortTh label="eval" k="eval" sort={sort} className="num" />
              <SortTh label="filled" k="filled" sort={sort} className="num" />
              <th>dominant refusal</th>
              <SortTh label="net" k="net" sort={sort} className="num" />
            </tr>
          </thead>
          <tbody>
            {arms.map((a) => (
              <tr key={`${a.arm}|${a.symbol}`}>
                <td>
                  {a.arm}
                  {meicSetApartGroup(a.arm) !== null && <span className="ts-muted"> · set apart</span>}
                </td>
                <td>{a.symbol}</td>
                <td className="num">{a.evaluated.toLocaleString("en-US")}</td>
                <td className="num">{a.filled}</td>
                <td className="ts-muted">{a.dominant === null ? "—" : a.dominant.replace(/_/g, " ")}</td>
                <td className="num">
                  {a.net === null ? (
                    <span className="ts-muted">n/r</span>
                  ) : (
                    <span className={a.net >= 0 ? "ts-pos" : "ts-neg"}>{fmtUsd(a.net)}</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {s.arms.some((a) => a.net === null) && <p className="ts-muted">n/r: fees not recorded on one of that row's condors.</p>}
    </TsCard>
  );
}

/* ---------------------------------------------------------------------------
 * Toolbar: the range segments and day arrows drive the read; the read-window line under them says
 * what is read, in one sentence.
 * ------------------------------------------------------------------------- */

/**
 * What the read line says of the window's open trades. "Settling at the close" is true only while that
 * close is still ahead, i.e. the window reaches today's session; on a past day an open row is one a
 * settle missed, and the wording says so.
 */
export function openSuffix(openTrades: number, windowEnd: string | null, today: string = etToday()): string {
  const live = windowEnd === null || windowEnd >= today;
  return live ? `${openTrades} open, settling at the close` : `${openTrades} still open`;
}

/**
 * The read-window line: mode, the arm (or the arms), the symbol, the era, then what the window holds
 * that the figures alone do not say: that it is the latest session rather than today, and what is
 * still open. MEIC's tested status follows it.
 */
export function readLine(s: MeicSummarySlice, scope: Partial<MeicScope> | undefined, lastTraded: string | null): string {
  const era = s.era ?? scope?.era ?? null;
  const parts = [
    s.mode === "live" ? "Live" : "Paper",
    scope?.profile ?? "the arms",
    ...(scope?.symbol ? [scope.symbol] : []),
    era === null || era === "ALL" ? "every era" : `era ${era}`,
  ];
  const notes = [
    ...(lastTraded !== null ? [`Nothing traded today; ${sessionLabel(lastTraded)} is the latest session.`] : []),
    ...(s.hero.openTrades > 0 ? [`${openSuffix(s.hero.openTrades, s.window.to ?? s.window.from)}.`] : []),
    ...(TESTED_STATUS["meic"] ? [TESTED_STATUS["meic"].words] : []),
  ];
  return `${parts.join(" · ")}. ${notes.join(" ")}`.trim();
}

function Toolbar({
  range,
  onRange,
  label,
  canStepDay,
  onDayStep,
}: {
  range: Range;
  onRange: (r: Range) => void;
  label: string;
  canStepDay: boolean;
  onDayStep: (delta: -1 | 1) => void;
}) {
  return (
    <div className="ts-toolbar">
      <div className="ts-seg" role="tablist" aria-label="range">
        {RANGES.map((r) => (
          <button key={r} role="tab" aria-selected={range === r} className={range === r ? "ts-seg-on" : ""} onClick={() => onRange(r)}>
            {r}
          </button>
        ))}
      </div>
      <div className="ts-daynav">
        <button
          aria-label="previous day"
          disabled={!canStepDay || range !== "day"}
          onClick={() => onDayStep(-1)}
          title={range !== "day" ? "day stepping applies to the day range" : undefined}
        >
          ‹
        </button>
        <span>{label}</span>
        <button
          aria-label="next day"
          disabled={!canStepDay || range !== "day"}
          onClick={() => onDayStep(1)}
          title={range !== "day" ? "day stepping applies to the day range" : undefined}
        >
          ›
        </button>
      </div>
    </div>
  );
}

/**
 * The today tab. One fetch, one payload; loading and error are stated, never faked: an error page must
 * not look like an empty window, and an empty window must not look like a loading page.
 */
export function MeicSummary({ mode, scope, day, onDayStep, canStepDay }: MeicSummaryProps) {
  // The range rides the URL (?range=week): a link to a page is a link to the range it names, the
  // console's own convention for mode. Anything unstated or unrecognised falls through to the day,
  // like the header's day select.
  const [params, setParams] = useSearchParams();
  // The entries fold opens on a link to a page past the first, then is the reader's: paging back to
  // the first page must not shut it under them.
  const [entriesOpen, setEntriesOpen] = useState(() => /^[1-9][0-9]*$/.test(params.get("page") ?? "") && params.get("page") !== "1");
  const stated = params.get("range");
  const range: Range = (RANGES as readonly string[]).includes(stated ?? "") ? (stated as Range) : "day";
  const setRange = (r: Range) => {
    const next = new URLSearchParams(params);
    if (r === "day") next.delete("range");
    else next.set("range", r);
    // A new window restarts the entries at page 1: page 3 of the old window means nothing there.
    next.delete("page");
    setParams(next, { replace: true });
  };
  // The page rides the URL beside the range (?page=2), unstated = first, non-numeric falls through
  // to the first the same way an unknown range falls through to the day.
  const page = /^[1-9][0-9]*$/.test(params.get("page") ?? "") ? Number(params.get("page")) : 1;
  const setPage = (p: number) => {
    const next = new URLSearchParams(params);
    if (p <= 1) next.delete("page");
    else next.set("page", String(p));
    setParams(next, { replace: true });
  };
  const q = useMeicSummary({
    mode,
    symbol: scope?.symbol ?? null,
    profile: scope?.profile ?? null,
    era: scope?.era ?? null,
    day,
    range,
    page,
  });
  if (q.isError) {
    return (
      <div className="ts-root">
        <p className="ts-empty">the summary read failed — {q.error instanceof Error ? q.error.message : "unknown error"}</p>
      </div>
    );
  }
  const s = q.data ?? null;
  const lastTraded =
    s !== null && (day ?? null) === null && s.window.label === "day" && s.window.from !== null && s.window.from < etToday()
      ? s.window.from
      : null;
  const held = s !== null && (s.hero.trades > 0 || s.hero.openTrades > 0);
  // The by-arm card also stands when only the set-apart arms traded: the set-apart line points to it.
  const armsShown = held || (s?.setApart?.length ?? 0) > 0;
  const waitingFor = ["leg outcomes", ...(armsShown ? [] : ["by arm"]), "by entry time"];
  const waitingOn = `${waitingFor.join(", ")} and the entries`;
  const closeAhead = s !== null && (s.window.to ?? s.window.from ?? etToday()) >= etToday();
  const windowLabel =
    s === null
      ? "…"
      : `${s.window.label === "day" && s.window.from !== null ? sessionLabel(s.window.from) : s.window.label}${held ? "" : " · no closes"}`;
  return (
    <div className="ts-root">
      <Toolbar range={range} onRange={setRange} label={windowLabel} canStepDay={canStepDay} onDayStep={onDayStep} />
      {q.isLoading && <p className="ts-empty">reading the ledger…</p>}
      {/* No payload at all (a scope with no ledger rows): one statement, not a wall of empty cards
          or, worse, a wall of zeros. */}
      {s === null && !q.isLoading && <p className="ts-empty">no rows in this window</p>}
      {s !== null && (
        <div className="pf-layout">
          <p className="ts-muted ts-status" role="note">
            {readLine(s, scope, lastTraded)}
          </p>
          <Section concept="stand" tag="the session" question="How did it go?">
            <SessionCard s={s} />
          </Section>
          <SetApartLine s={s} />
          {!held && (
            <p className="ts-waiting">
              {closeAhead
                ? `Waiting on a close: ${waitingOn} fill in when ${scope?.profile ?? "an arm"} settles a condor in this window.`
                : `Nothing closed in this window: ${waitingOn} have nothing to show.`}
            </p>
          )}
          <Section concept="edge" tag="the trades" question="How were they built, and why were the rest refused?">
            {held && <BySide s={s} className="fl-w6" />}
            <Evaluations s={s} className={held ? "fl-w6" : "lv-12"} />
            {armsShown && <ByArm s={s} className={held ? "fl-w6" : "lv-12"} />}
            {held && <ByEntryTime s={s} className="fl-w6" />}
            {held && !oneDay(s) && (
              <>
                <SignalBreakdown title="by wing width" rows={s.wing} windowLabel={s.window.label} className="fl-w6" />
                <SignalBreakdown title="by short-call delta" rows={s.delta} windowLabel={s.window.label} className="fl-w6" />
                <ByWeekday s={s} windowLabel={s.window.label} className="lv-12" />
              </>
            )}
          </Section>
          {held && oneDay(s) && (
            // One session's split by wing, delta or weekday is one day's noise (and one weekday): those
            // read over the whole era, on the sessions tab and each arm's page.
            <p className="muted ts-oneday">
              By wing width, short-call delta and weekday read over the whole era, on the <Link to="/meic/sessions">sessions</Link> tab and
              each arm&apos;s page; widen the window above to see them here.
            </p>
          )}
          {held && (
            <details className="ts-fold" open={entriesOpen} onToggle={(e) => setEntriesOpen(e.currentTarget.open)}>
              <summary>
                entries · {plural(s.entries.total, "condor")}
                {s.entries.pages > 1 ? `, ${s.entries.pages} pages` : ""} <span className="ts-muted">· show the table</span>
              </summary>
              <EntriesTable s={s} onPage={setPage} />
            </details>
          )}
        </div>
      )}
    </div>
  );
}

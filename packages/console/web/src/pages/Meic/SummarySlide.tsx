/**
 * MEIC's today tab (#1739): one window of the ledger. Its head card holds every control of the tab (the
 * ledger, the range, the session and the pickers) in place of the module header's; under it the money
 * from premium sold down to the net, the arms and entry hours that made it, how the legs ended and why
 * the rest were refused. A range wider than a day adds the wing, delta and weekday splits.
 *
 * The slide reads `useMeicSummary`, the one-read endpoint (`/api/meic/summary`, readers/meic.ts "The
 * summary slide's one read"). Every figure arrives computed; the slide derives nothing beyond
 * presentation arithmetic (a percentage of a figure the payload carries, a bar's width from a max it
 * carries). Money is the suite's one layout, computed server-side: gross − fees − settlement = net,
 * signed cash flow, whole-position dollars. Tone is sign-only, never a verdict.
 *
 * The scope is the PAGE's (the manifest's symbol/arm/era selects): one scope per MEIC page, so the
 * slide cannot disagree with the tabs beside it. "day" scopes to the page's resolved session; the
 * other ranges widen from it, ET-anchored server-side.
 */
import { Fragment, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMeicSummary } from "../../lib/api";
import { ofLogin, useLadderLogin } from "../../lib/ladderLogin";
import { fmtCash, fmtCount, fmtDollarsShort, plural } from "../../lib/format";
import { etClock } from "../../lib/etTime";
import { feeDragPct, meicSetApartGroup, type MeicSummarySlice } from "@console/shared";
import type { TradingMode } from "@console/shared";
import type { MeicScope } from "./MeicTables";
import { Section } from "../../components/Section";
import { Card } from "../../components/DataTable";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { WarnChip } from "../../components/WarnChip";
import { ModeToggle } from "../../components/ModeToggle";
import { Lead } from "../Live/PortfolioCards";
import { Signed } from "../Live/manageParts";
import { TESTED_STATUS } from "../../lib/testedStatus";
import { etToday } from "../../components/table/DateRange";
import { OUTCOME_LABEL_OF } from "../../components/chart/tokens";
import { RANGES, type Range, fmtUsd, fmtUsdPlain, useFace } from "../../components/summary/kit";
import { CardWait } from "../../components/CardWait";

/** What a head card needs to hold the module header's controls: the today and history tabs each draw one. */
export interface MeicHeadProps {
  mode: TradingMode;
  onMode: (mode: TradingMode) => void;
  /** The page's session: "day" scopes to it. Null = latest session. */
  day: string | null;
  onDay: (day: string | null) => void;
  /** The sessions the day picker offers, newest first, and the session a null `day` resolves to. */
  sessions: readonly string[];
  session: string | null;
  /** Step the page's session back/forward a day. */
  onDayStep: (delta: -1 | 1) => void;
  /** The symbol, arm and era pickers, shared with the module's other tabs. */
  pickers?: ReactNode;
  /** The measurement-integrity strip, opened from the head card. */
  integrity?: ReactNode;
  integrityAttention?: boolean;
}

export interface MeicSummaryProps extends MeicHeadProps {
  /** The page's scope. Defaults to every arm and symbol together; the pickers narrow. */
  scope?: Partial<MeicScope>;
}

/* ---------------------------------------------------------------------------
 * Words
 * ------------------------------------------------------------------------- */

/** What the pooled figures left out, in words (#1738): each set-apart group's net and trades over the
 *  window, from the reader's own lines, which the by-arm card's rows foot to. */
export function setApartWords(lines: NonNullable<MeicSummarySlice["setApart"]>): string[] {
  return lines.map((l) => {
    const who = l.group === "control" ? "control" : plural(l.arms, "past advisor arm");
    return `${who} ${l.net === null ? "n/r" : fmtUsd(l.net)} on ${l.trades.toLocaleString("en-US")} trade${l.trades === 1 ? "" : "s"}`;
  });
}

/** The window is one session: its by-wing, by-delta and by-weekday splits say nothing yet. */
export function oneDay(s: { window: { from: string | null; to: string | null } }): boolean {
  return s.window.from !== null && s.window.from === s.window.to;
}

/**
 * What is said of the window's open trades. "Settling at the close" is true only while that close is
 * still ahead, i.e. the window reaches today's session; on a past day an open row is one a settle
 * missed, and the wording says so.
 */
export function openSuffix(openTrades: number, windowEnd: string | null, today: string = etToday()): string {
  const live = windowEnd === null || windowEnd >= today;
  return live ? `${openTrades} open, settling at the close` : `${openTrades} still open`;
}

/** "Tue, Dec 22", with the year once it is not this one. */
export function dayLabel(iso: string, today: string = etToday()): string {
  return new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    ...(iso.slice(0, 4) === today.slice(0, 4) ? {} : { year: "numeric" }),
    timeZone: "UTC",
  });
}

/** The reader's window label with its date in words: "week of 2026-10-05" → "Week of Oct 5",
 *  "month of 2026-10" → "October 2026". */
export function windowWords(label: string): string {
  const words = label
    .replace(/\d{4}-\d{2}-\d{2}/, (iso) => dayLabel(iso).replace(/^\w+, /, ""))
    .replace(/^month of (\d{4}-\d{2})$/, (_, month: string) =>
      new Date(`${month}-15T12:00:00Z`).toLocaleDateString("en-US", { month: "long", year: "numeric", timeZone: "UTC" }),
    );
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** A refusal by its outcome, in the words the attempts tab uses for what each one collects. */
export const REFUSAL_WORDS: Record<string, string> = {
  window_blocked: "Outside the entry window",
  cadence_blocked: "Waiting between entries",
  sign_rule_blocked: "Sign rule conflict",
  gate_blocked: "Stopped by a gate",
  no_candidate: "No candidate to enter",
  no_fill: "Not filled",
};
/** Details the outcome's own words already say. */
const SAID = new Set([
  "outside_entry_window",
  "entry_cadence_wait",
  "entry_spacing_wait",
  "sign_rule_conflict",
  "no_candidate_cleared_all_gates",
]);
export const plain = (code: string) => code.replace(/_/g, " ");

export const condors = (n: number) => `${fmtCount(n)} condor${n === 1 ? "" : "s"}`;

/** A column's figure for a narrow card, where the full one does not fit. Up to five columns it is exact
 *  to the dollar; with more it is in thousands from $1,000. */
export function columnShort(v: number, columns: number): string {
  const a = Math.abs(v);
  const sign = v < 0 ? "-" : v > 0 ? "+" : "";
  // Whole dollars would print a small loss as "-$0".
  if (a > 0 && a < 1) return fmtCash(v);
  if (a >= 100_000 || (columns > 5 && Math.round(a) >= 1000)) return `${sign}${fmtDollarsShort(v)}`;
  return `${sign}$${Math.round(a).toLocaleString("en-US")}`;
}

/* ---------------------------------------------------------------------------
 * Small parts
 * ------------------------------------------------------------------------- */

const NR = <span className="muted">n/r</span>;

/** Signed cash, or n/r. */
export function Cash({ v }: { v: number | null }) {
  return v === null ? NR : <Signed v={v} />;
}

/** A cost, held as a positive figure, as the cash that left. */
export function Cost({ v }: { v: number | null }) {
  return v === null ? NR : <Signed v={v === 0 ? 0 : -v} />;
}

export function Pick<F extends string>({
  label,
  options,
  value,
  onPick,
}: {
  label: string;
  options: readonly F[];
  /** Null where none of them is what is read. */
  value: F | null;
  onPick: (f: F) => void;
}) {
  return (
    <div className="mode-toggle mt-pick" role="group" aria-label={label}>
      {options.map((o) => (
        <button
          key={o}
          type="button"
          className={o === value ? "mode-btn active" : "mode-btn"}
          aria-pressed={o === value}
          onClick={() => onPick(o)}
        >
          {o}
        </button>
      ))}
    </div>
  );
}

/** A link to another page of the module that stays on the ledger the address names: without it a card on the
 *  live ledger opened the paper one. A link that states its own ledger keeps it. A ladder link to a live tab
 *  stays on the account too. */
export function useMeicHref(): (to: string) => string {
  const mode = useSearchParams()[0].get("mode");
  const login = useLadderLogin();
  return (to) => {
    const out = mode === null || to.includes("mode=") ? to : `${to}?mode=${mode}`;
    return out.startsWith("/ladder/") && !out.includes("mode=paper") ? ofLogin(out, login) : out;
  };
}

export function More({ to, n, onClick, children }: { to: string; n?: number; onClick?: () => void; children: ReactNode }) {
  const href = useMeicHref();
  return (
    <Link className="pf-more" to={href(to)} onClick={onClick}>
      {children} {n === undefined ? null : <span className="pf-more-k">{fmtCount(n)}</span>} <span aria-hidden="true">›</span>
    </Link>
  );
}

export function Foot({ children }: { children: ReactNode }) {
  return <div className="pf-mores pf-push">{children}</div>;
}

/** The breakdowns' faces: per condor by default (an edge question), total (what the bucket contributed).
 *  A total is the payload's own (entry time) or avg × trades (weekday, wing, delta), presentation
 *  arithmetic over figures the payload carries. */
const FACES = ["per condor", "total"] as const;

/** One bar of a chart: `value` null is n/r (a condor there has no fees recorded), which draws no bar. */
interface Bar {
  key: string;
  label: string;
  notes: string[];
  value: number | null;
  /** What stands in the figure's place when there is none. */
  blank?: string;
  tip: string;
}

/** The column chart's bars share this many pixels between the tallest one up and the tallest one down. */
const BARS_PX = 118;
/** Room for the figure on a bar's end. */
const FIGURE_PX = 28;

/** Net as columns over and under one zero line, on one scale: a losing hour drops as far as it lost. */
function Columns({ bars, label }: { bars: Bar[]; label: string }) {
  const up = Math.max(0, ...bars.map((b) => b.value ?? 0));
  const down = Math.max(0, ...bars.map((b) => -(b.value ?? 0)));
  const px = (v: number) => Math.round((v / (up + down || 1)) * BARS_PX);
  const zone = (v: number) => (v > 0 ? px(v) + FIGURE_PX : 0);
  const rows = `${Math.max(zone(up), FIGURE_PX)}px ${zone(down)}px`;
  const figure = (v: number) => (
    <span className={`mt-col-v ${v > 0 ? "pnl-pos" : v < 0 ? "pnl-neg" : ""}`}>
      <span className="mt-full">{fmtCash(v)}</span>
      <span className="mt-short">{columnShort(v, bars.length)}</span>
    </span>
  );
  return (
    <ul className={`mt-cols ${bars.length > 5 ? "is-many" : ""}`} aria-label={label}>
      {bars.map((b) => (
        <li key={b.key} title={b.tip}>
          <div className="mt-col" style={{ gridTemplateRows: rows }}>
            <div className="mt-col-up">
              {b.value === null ? <span className="mt-col-v muted">{b.blank ?? "n/r"}</span> : null}
              {b.value !== null && b.value >= 0 ? (
                <>
                  {figure(b.value)}
                  <i style={{ height: `${px(b.value)}px` }} />
                </>
              ) : null}
            </div>
            <div className="mt-col-down">
              {b.value !== null && b.value < 0 ? (
                <>
                  <i style={{ height: `${px(-b.value)}px` }} />
                  {figure(b.value)}
                </>
              ) : null}
            </div>
          </div>
          <b>{b.label}</b>
          {b.notes.map((n) => (
            <small key={n}>{n}</small>
          ))}
        </li>
      ))}
    </ul>
  );
}

/** A bar out from the middle of its track: right for a gain, left for a loss, `max` filling half. */
export function ZeroBar({ v, max }: { v: number | null; max: number }) {
  if (v === null || v === 0) return <span className="mt-zero" />;
  const width = `${((Math.abs(v) / max) * 50).toFixed(1)}%`;
  return (
    <span className="mt-zero">
      <i className={v > 0 ? "is-pos" : "is-neg"} style={v > 0 ? { left: "50%", width } : { right: "50%", width }} />
    </span>
  );
}

/** The mean's 95% interval on one line: the interval as a zone, the mean as a marker, zero ticked where
 *  it does not run into an end. Blue, not green: a range is not a gain. */
export function IntervalLine({ mean, lo, hi, what = "net per condor" }: { mean: number; lo: number; hi: number; what?: string }) {
  const a = Math.min(lo, 0);
  const b = Math.max(hi, 0);
  const pad = (b - a || 1) * 0.12;
  const at = (v: number) => ((v - a + pad) / (b - a + 2 * pad)) * 100;
  const pc = (v: number) => `${at(v).toFixed(2)}%`;
  const whole = (v: number) => `${v < 0 ? "-" : v > 0 ? "+" : ""}$${Math.round(Math.abs(v)).toLocaleString("en-US")}`;
  const said = `${what} ${fmtUsd(mean)}, 95% interval ${fmtUsd(lo)} to ${fmtUsd(hi)}`;
  const zero = Math.abs(at(0) - at(lo)) >= 12 && Math.abs(at(0) - at(hi)) >= 12;
  // Two ends too close to print apart share one label.
  const together = at(hi) - at(lo) < 24;
  return (
    <div className="pa-line mt-interval" role="img" aria-label={said} title={said}>
      <span className="pa-line-zone" style={{ left: pc(lo), width: `${(at(hi) - at(lo)).toFixed(2)}%` }} />
      <span className="pa-line-mark" style={{ left: pc(mean) }} />
      {together ? (
        <span className="pa-tick" style={{ left: `${Math.min(82, Math.max(18, (at(lo) + at(hi)) / 2)).toFixed(2)}%` }}>
          {whole(lo)} to {whole(hi)}
        </span>
      ) : (
        <>
          <span className="pa-tick" style={{ left: pc(lo) }}>
            {whole(lo)}
          </span>
          <span className="pa-tick" style={{ left: pc(hi) }}>
            {whole(hi)}
          </span>
        </>
      )}
      {zero && (
        <span className="pa-tick" style={{ left: pc(0) }}>
          0
        </span>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------------------
 * The head card: every control of the tab
 * ------------------------------------------------------------------------- */

const HEAD_HELP: CardHelpContent = {
  title: "What this page reads",
  body: (
    <>
      <HelpSection title="One window">
        <p>
          Every figure below reads the ledger, range, session, symbol, arm and era chosen here. The arrows step a session at a time; a week,
          month or year is the one that holds the session.
        </p>
      </HelpSection>
      <HelpSection title="Which arms">
        <p>
          With no arm picked, the figures are the arms&apos; alone. The control arm and past advisor arms trade far more often, so they are
          set apart: each has its row in By arm, and picking one reads it alone.
        </p>
      </HelpSection>
      <HelpSection title="Wing width, delta and weekday">
        <p>
          One session cannot say anything about these, so they show for a week or longer. The <Link to="/meic/sessions">sessions</Link> tab
          and each arm&apos;s page read them over the whole era.
        </p>
      </HelpSection>
    </>
  ),
};

/** The session a tab reads: a step either way, and the sessions there are between them. */
export function SessionStep({ p, latest }: { p: MeicHeadProps; latest: string | null }) {
  const canStep = p.sessions.length > 0;
  return (
    <>
      <button type="button" aria-label="previous day" disabled={!canStep} onClick={() => p.onDayStep(-1)}>
        ‹
      </button>
      {canStep ? <SessionPick p={p} latest={latest} /> : <b>{latest === null ? "no session yet" : dayLabel(latest)}</b>}
      <button type="button" aria-label="next day" disabled={!canStep} onClick={() => p.onDayStep(1)}>
        ›
      </button>
    </>
  );
}

function SessionPick({
  p,
  latest,
  className,
  title = "The session every MEIC tab reads",
}: {
  p: MeicHeadProps;
  latest: string | null;
  className?: string;
  title?: string;
}) {
  return (
    <select
      className={className}
      aria-label="session"
      value={p.day ?? ""}
      onChange={(e) => p.onDay(e.target.value === "" ? null : e.target.value)}
      title={title}
    >
      <option value="">{latest === null ? "latest session" : dayLabel(latest)}</option>
      {p.sessions
        .filter((d) => d !== latest)
        .map((d) => (
          <option key={d} value={d}>
            {dayLabel(d)}
          </option>
        ))}
    </select>
  );
}

/** The chip that opens the measurement-integrity strip in the head card's body. */
export function IntegrityChip({
  p,
  open,
  onToggle,
}: {
  p: { integrity?: ReactNode; integrityAttention?: boolean };
  open: boolean;
  onToggle: () => void;
}) {
  if (p.integrity === undefined) return null;
  return (
    <button
      type="button"
      className={`chip mt-integrity ${p.integrityAttention === true ? "chip-warn" : ""}`}
      aria-expanded={open}
      onClick={onToggle}
    >
      measurement integrity
    </button>
  );
}

/** The range in the address (`?range=week`): a link to a page is a link to the range it names. Anything
 *  unstated or unrecognized is the tab's own `fallback`. */
export function useUrlRange(fallback: Range): [Range, (r: Range) => void] {
  const [params, setParams] = useSearchParams();
  const stated = params.get("range");
  const range: Range = (RANGES as readonly string[]).includes(stated ?? "") ? (stated as Range) : fallback;
  return [
    range,
    (r) => {
      const next = new URLSearchParams(params);
      if (r === fallback) next.delete("range");
      else next.set("range", r);
      setParams(next, { replace: true });
    },
  ];
}

/** The head card of a tab that reads a range: the ledger, the range, the session it is around and the pickers. */
export function RangeHead({
  p,
  range,
  onRange,
  win,
  chips,
  help = HEAD_HELP,
  collapseKey = "meic-today-head",
}: {
  p: MeicHeadProps;
  range: Range;
  onRange: (r: Range) => void;
  /** The window read; null until it is. */
  win: { from: string | null; label: string } | null;
  /** The tab's own chips, ahead of the integrity one. */
  chips?: ReactNode;
  help?: CardHelpContent;
  collapseKey?: string;
}) {
  const [integrityOpen, setIntegrityOpen] = useState(false);
  const isDay = range === "day";
  const latest = p.day === null ? (p.session ?? win?.from ?? null) : null;
  return (
    <Card
      title="MEIC"
      collapseKey={collapseKey}
      className="is-head lv-12 mt-head"
      help={help}
      controls={
        <>
          <ModeToggle mode={p.mode} onChange={p.onMode} underlined />
          <Pick label="range" options={RANGES} value={range} onPick={onRange} />
          <span className="mt-day">
            {!isDay && <b>{win === null ? "…" : windowWords(win.label)}</b>}
            {isDay ? <SessionStep p={p} latest={latest} /> : null}
            {/* A week, month or year is the one holding the session, so the session is picked there too. */}
            {!isDay && range !== "all" && p.sessions.length > 0 ? (
              <SessionPick p={p} latest={latest} className="is-pick" title={`The session whose ${range} this reads`} />
            ) : null}
          </span>
        </>
      }
      warnings={
        <>
          {chips}
          <IntegrityChip p={p} open={integrityOpen} onToggle={() => setIntegrityOpen((v) => !v)} />
        </>
      }
    >
      {p.pickers === undefined ? null : <div className="mt-pickers">{p.pickers}</div>}
      {integrityOpen ? <div className="mt-integrity-body">{p.integrity}</div> : null}
    </Card>
  );
}

/* ---------------------------------------------------------------------------
 * Net and costs: the net, how sure it is, and the column from premium sold down to it
 * ------------------------------------------------------------------------- */

const NET_HELP: CardHelpContent = {
  title: "How the net is reached",
  body: (
    <>
      <HelpSection title="The column">
        <p>
          Premium sold, less what stopped legs cost to buy back and what legs in the money cost when they settled, is the gross. Less
          trading fees and settlement fees, it is the net. The rows add up to the cent.
        </p>
        <p>
          <strong>Closed early</strong> shows only when a condor was closed before the bell without a stop, such as before a Fed decision.
          The ledger keeps what such a condor made, not what each side cost, so that cost has its own line. A few old rows that never split
          their exits by side are in it too.
        </p>
      </HelpSection>
      <HelpSection title="The interval">
        <p>
          The mean net per condor and its 95% interval. It treats condors as independent; those opened in one session share a market, so the
          true range is wider.
        </p>
      </HelpSection>
      <HelpSection title="The rates">
        <p>
          Return on risk is the net over the wings&apos; capital at risk. Premium kept is the net over premium sold. Fee drag is trading
          fees over premium sold; settlement fees are outside it.
        </p>
      </HelpSection>
      <HelpSection title="Open condors">
        <p>
          Held condors are marked at the middle of their quotes, less fees so far, and before closing costs. The marked net adds that to the
          closed net. One that cannot be marked makes both n/r.
        </p>
      </HelpSection>
    </>
  ),
};

const pct = (v: number | null) => (v === null ? "n/r" : `${v.toFixed(1)}%`);

export function Fig({ label, title, children }: { label: string; title?: string; children: ReactNode }) {
  return (
    <div title={title}>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

/** The chips of what is still held: what it is waiting on, and its mark or why it has none. */
function OpenChips({ s }: { s: MeicSummarySlice }) {
  const h = s.hero;
  if (h.openTrades === 0) return null;
  const words = openSuffix(h.openTrades, s.window.to ?? s.window.from);
  const missed = words.endsWith("still open");
  const mark = h.openMark ?? null;
  return (
    <>
      <WarnChip tone={missed ? "warn" : "plain"} label={words} title={missed ? "Past their close" : "Still held"}>
        <p>
          {missed
            ? "These condors' session is over and nothing settled them in the ledger. Their result is in none of the figures here."
            : "These condors settle at today's close. Until then the closed net has only what a stopped side of one came to."}
        </p>
      </WarnChip>
      {mark !== null && mark.value !== null && (
        <WarnChip tone="plain" label={`marked ${etClock(mark.at)}`} title="The open mark">
          <p>
            The oldest quote behind it is from {etClock(mark.at)} ET. It is before closing costs, and a condor with one side stopped is
            marked whole.
          </p>
        </WarnChip>
      )}
      {mark !== null && mark.value === null && (
        <WarnChip label={`${mark.unmarked} not marked`} title="No mark">
          <p>
            {mark.unmarked} of {condors(h.openTrades)} held could not be marked or have no fees recorded, so the open mark and the marked
            net are n/r.
          </p>
        </WarnChip>
      )}
    </>
  );
}

function NetCard({ s, waiting }: { s: MeicSummarySlice; waiting: string | null }) {
  const h = s.hero;
  const e = s.exits;
  const r = s.returnOnRisk;
  const none = h.trades === 0;
  // Those tabs read one session, so a wider window's count is not what they list.
  const day = oneDay(s);
  const mean = h.shape?.mean ?? null;
  const ci = h.shape?.ci95 ?? null;
  const mark = h.openMark ?? null;
  // A stopped side is in the closed net and in the mark of the condor it came off: counted once.
  const markedNet =
    mark === null || mark.value === null || h.net === null ? null : Math.round((h.net + mark.value - (mark.booked ?? 0)) * 100) / 100;
  const days = h.sessions > 1 && h.daysWon !== null ? `; ${h.daysWon} of ${h.sessions} sessions up` : "";
  const rows: Array<{ label: string; value: ReactNode; total?: boolean; title?: string } | null> = [
    ...(e === undefined
      ? []
      : [
          { label: "Premium sold", value: <Cash v={e.premium} /> },
          { label: "Stopped legs bought back", value: <Cost v={e.stops} /> },
          { label: "Settled in the money", value: <Cost v={e.settled} /> },
          e.early === 0 && e.earlyTrades === 0
            ? null
            : { label: "Closed early", value: <Cost v={e.early} />, title: `${condors(e.earlyTrades)} closed before the bell` },
        ]),
    { label: "Gross", value: <Cash v={h.gross} />, total: true },
    {
      label: h.net !== null && h.settlement === null ? "Fees, settlement included" : "Fees",
      // A partial fee sum is never shown as the total.
      value: <Cost v={h.net === null ? null : h.fees} />,
    },
    { label: "Settlement fees", value: <Cost v={h.net === null ? null : h.settlement} /> },
    { label: "Net", value: <Cash v={h.net} />, total: true },
  ];
  const figures = (
    <dl className="mt-figs">
      <Fig label="Still open">{h.openTrades === 0 ? "none" : fmtCount(h.openTrades)}</Fig>
      {h.openTrades > 0 && mark === null && <Fig label="Open risk">{fmtUsdPlain(h.openRisk)}</Fig>}
      {mark !== null && (
        <>
          <Fig label="Open, marked">
            <Cash v={mark.value} />
          </Fig>
          <Fig label="Marked net" title="closed plus open, before closing costs">
            <Cash v={markedNet} />
          </Fig>
        </>
      )}
      {!none && (
        <>
          <Fig
            label="Return on risk"
            title={
              r.capitalAtRisk === null
                ? "no capital at risk recorded"
                : `net over ${fmtUsdPlain(r.capitalAtRisk)} at risk, ${r.coverage ?? "n/r"} condors with it recorded`
            }
          >
            {pct(r.rorRawPct)}
          </Fig>
          <Fig label="Premium kept">{pct(s.captureRawPct)}</Fig>
          {/* The recorded fees alone would understate it while any went unrecorded. */}
          <Fig label="Fee drag">{pct(h.net === null ? null : feeDragPct(h.fees, h.credit))}</Fig>
        </>
      )}
    </dl>
  );
  return (
    <Card
      title="Net and costs"
      collapseKey="meic-today-net"
      className="lv-12 pf-cq"
      help={NET_HELP}
      warnings={
        <>
          <OpenChips s={s} />
          {!none && <span className="chip">slippage {fmtUsdPlain(h.slippage)}, in the fills</span>}
        </>
      }
    >
      {none ? (
        <div className="mt-net-none">
          <Lead value="No closes" unit="">
            {waiting}
          </Lead>
          {figures}
        </div>
      ) : (
        <div className="mt-net">
          <div>
            <Lead value={<Cash v={h.net} />} unit="net">
              {h.net === null
                ? `fees not recorded on ${h.feesMissing} of ${condors(h.trades)}`
                : `${fmtCount(h.wins)} of ${condors(h.trades)} won, after every cost${days}`}
            </Lead>
            <div className="mt-line-head">
              <span>Net per condor{ci === null ? "" : ", 95% interval"}</span>
              <b>
                <Cash v={mean} />
              </b>
            </div>
            {ci !== null && mean !== null ? (
              <IntervalLine mean={mean} lo={ci[0]} hi={ci[1]} />
            ) : (
              <p className="pa-sub mt-no-interval">
                {h.net === null ? "No interval without every fee" : "Too few condors for an interval"}
              </p>
            )}
            {figures}
          </div>
          <dl className="lt-sums mt-sums">
            {rows.map((x) =>
              x === null ? null : (
                <div key={x.label} className={x.total ? "is-total" : undefined} title={x.title}>
                  <dt>{x.label}</dt>
                  <dd>{x.value}</dd>
                </div>
              ),
            )}
          </dl>
        </div>
      )}
      <Foot>
        <More to="/meic/history" n={day ? h.trades : undefined}>
          Closed trades
        </More>
        <More to="/meic/positions">Every position</More>
        <More to="/meic/attempts" n={day ? s.evaluations.evaluated : undefined}>
          Every attempt
        </More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------------------
 * By arm and by entry time
 * ------------------------------------------------------------------------- */

const ARM_HELP: CardHelpContent = {
  title: "Each arm over this window",
  body: (
    <>
      <HelpSection title="The rows">
        <p>
          Condors filled out of the times the arm was evaluated, the refusal it met most often, and its net. The bars share one scale, with
          zero in the middle. This card lists every arm even when one is picked, so there is something to compare it with.
        </p>
      </HelpSection>
      <HelpSection title="Set apart">
        <p>Control and past advisor arms are in none of the other figures on this page. They keep a row here, without a bar.</p>
      </HelpSection>
      <HelpSection title="n/r">
        <p>One of that arm&apos;s condors has no fees recorded, so its net is not known.</p>
      </HelpSection>
    </>
  ),
};

/** Rows shown before the rest are asked for. */
const ARM_ROWS = 8;

type ArmRow = MeicSummarySlice["arms"][number];

/** The rows of a long list worth showing first: the arms that moved the net most, whichever way, and
 *  `control`, and the arm picked, in the list's own order. A cut from the top would show the gains and hide the losses. */
export function leadingArms(rows: ArmRow[], picked: string | null = null, keep: number = ARM_ROWS): ArmRow[] {
  if (rows.length <= keep) return rows;
  const size = (a: ArmRow) => (a.net === null ? Infinity : Math.abs(a.net));
  const control = rows.filter((a) => meicSetApartGroup(a.arm) === "control").slice(0, 1);
  const own = rows.filter((a) => meicSetApartGroup(a.arm) === null).sort((a, b) => (size(a) === size(b) ? 0 : size(b) - size(a)));
  const kept = new Set([...control, ...own.slice(0, keep - control.length), ...rows.filter((a) => a.arm === picked)]);
  return rows.filter((a) => kept.has(a));
}

function ByArm({ s, picked, className }: { s: MeicSummarySlice; picked: string | null; className: string }) {
  const [all, setAll] = useState(false);
  const own = s.arms.filter((a) => meicSetApartGroup(a.arm) === null);
  const rows = [...own, ...s.arms.filter((a) => meicSetApartGroup(a.arm) !== null)];
  const max = Math.max(...own.map((a) => Math.abs(a.net ?? 0)), 1);
  const symbols = new Set(rows.map((a) => a.symbol)).size > 1;
  const groups = setApartWords(s.setApart ?? []);
  const shown = all ? rows : leadingArms(rows, picked);
  const href = useMeicHref();
  return (
    <Card title="By arm" collapseKey="meic-today-arms" className={`pf-cq ${className}`} help={ARM_HELP}>
      {rows.length === 0 ? (
        <p className="muted">no rows in this window</p>
      ) : (
        <table className="mt-arms">
          <thead>
            <tr>
              <th scope="col">Arm</th>
              <th scope="col">Filled</th>
              <th scope="col">Main refusal</th>
              <th aria-hidden="true" />
              <th scope="col">Net</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((a) => {
              const apart = meicSetApartGroup(a.arm) !== null;
              return (
                <tr key={`${a.arm}|${a.symbol}`} className={apart ? "is-apart" : undefined}>
                  <th scope="row">
                    <Link to={href(`/meic/arm/${encodeURIComponent(a.arm)}`)}>{a.arm}</Link>
                    {symbols && <small> {a.symbol}</small>}
                  </th>
                  <td className="mt-arm-filled">
                    <b>{fmtCount(a.filled)}</b> of {fmtCount(a.evaluated)}
                  </td>
                  <td className="mt-arm-why">{a.dominant === null ? "—" : (OUTCOME_LABEL_OF[a.dominant] ?? plain(a.dominant))}</td>
                  <td className="mt-arm-bar">
                    {apart ? (
                      <WarnChip tone="plain" label="set apart" title="In none of the other figures">
                        {groups.length > 0 ? <p>{groups.join("; ")}.</p> : null}
                        <p>Pick it in the arm picker to read it alone.</p>
                      </WarnChip>
                    ) : (
                      <ZeroBar v={a.net} max={max} />
                    )}
                  </td>
                  <td className="mt-arm-net">
                    <Cash v={a.net} />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      <Foot>
        {(all || shown.length < rows.length) && rows.length > ARM_ROWS && (
          <button type="button" className="pf-more" aria-expanded={all} onClick={() => setAll((v) => !v)}>
            {all ? "Fewer rows" : `${rows.length - shown.length} more rows`}
          </button>
        )}
        <More to="/meic/arms">Every arm</More>
        <More to="/meic/forest">Forest</More>
      </Foot>
    </Card>
  );
}

const TIME_HELP: CardHelpContent = {
  title: "When the condors were entered",
  body: (
    <HelpSection title="The columns">
      <p>
        Net of the condors entered in each hour (ET), above the line for a gain and below it for a loss, on one scale. Per condor says where
        a trade pays; total says how much the hour brought, which grows with how many were entered. The count under each hour includes
        condors still open.
      </p>
    </HelpSection>
  ),
};

function ByEntryTime({ s }: { s: MeicSummarySlice }) {
  const [face, , setFace] = useFace("breakdown:by entry time", FACES);
  const bars = s.entryTime.map((b): Bar => {
    // Entered and not yet closed: $0.00 would read as broke even.
    const allOpen = b.net !== null && b.winPct === null;
    const value = b.net === null || allOpen ? null : face === "total" ? b.net : (b.avg ?? 0);
    return {
      key: b.hour,
      label: `${b.hour.padStart(2, "0")}:00`,
      notes: [condors(b.count), ...(b.offSession ? ["off session"] : [])],
      value,
      ...(allOpen ? { blank: "open" } : {}),
      tip: [
        b.label,
        b.net === null
          ? "n/r: fees not recorded on a condor here"
          : b.winPct === null
            ? "nothing closed yet"
            : `${fmtUsd(b.avg ?? 0)} a condor, ${fmtUsd(b.net)} in total, ${b.winPct.toFixed(0)}% won`,
        condors(b.count),
      ].join(" · "),
    };
  });
  return (
    <Card
      title="By entry time"
      collapseKey="meic-today-hours"
      className="pf-cq fl-w6"
      help={TIME_HELP}
      controls={<Pick label="by entry time" options={FACES} value={face} onPick={setFace} />}
    >
      {bars.length === 0 ? (
        <p className="muted">no rows in this window</p>
      ) : (
        <Columns bars={bars} label={`net ${face} by the hour entered`} />
      )}
    </Card>
  );
}

/* ---------------------------------------------------------------------------
 * Wing width, delta and weekday, over a range wider than a day
 * ------------------------------------------------------------------------- */

type Bucket = MeicSummarySlice["delta"][number];

/** A bucket's figure on a face. One that traded with no average has a condor without fees: n/r. */
const faceOf = (r: Bucket, face: string) =>
  r.trades > 0 && r.avgNet === null ? null : face === "total" ? (r.avgNet ?? 0) * r.trades : (r.avgNet ?? 0);

const wonWords = (r: Bucket) => (r.winPct === null ? "" : `${Math.round(r.winPct)}% won`);

/** The buckets as sizes: "2-wide" before "10-wide". */
const bySize = (rows: Bucket[]) => [...rows].sort((a, b) => (parseFloat(a.bucket) || 0) - (parseFloat(b.bucket) || 0));

function Split({ title, rows, help }: { title: string; rows: Bucket[]; help: CardHelpContent }) {
  const [face, , setFace] = useFace(`breakdown:${title.toLowerCase()}`, FACES);
  const max = Math.max(...rows.map((r) => Math.abs(faceOf(r, face) ?? 0)), 1);
  return (
    <Card
      title={title}
      collapseKey={`meic-today-${title}`}
      className="pf-cq fl-w6"
      help={help}
      controls={<Pick label={title.toLowerCase()} options={FACES} value={face} onPick={setFace} />}
    >
      {rows.length === 0 ? (
        <p className="muted">no rows in this window</p>
      ) : (
        <ul className="mt-split">
          {bySize(rows).map((r) => {
            const v = faceOf(r, face);
            return (
              <li key={r.bucket}>
                <span className="mt-split-name">
                  {r.bucket}
                  <small>{[condors(r.trades), wonWords(r)].filter(Boolean).join(", ")}</small>
                </span>
                <ZeroBar v={v} max={max} />
                <span className="mt-split-net">
                  <Cash v={v} />
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

function ByWeekday({ s }: { s: MeicSummarySlice }) {
  const [face, , setFace] = useFace("breakdown:by weekday", FACES);
  const bars = s.weekday.map((r): Bar => {
    const value = r.trades === 0 ? null : faceOf(r, face);
    return {
      key: r.bucket,
      label: r.bucket,
      notes: [condors(r.trades), ...(r.winPct === null ? [] : [wonWords(r)])],
      value,
      ...(r.trades === 0 ? { blank: "—" } : {}),
      tip: [
        r.bucket,
        r.trades === 0
          ? "none entered"
          : value === null
            ? "n/r: fees not recorded on a condor here"
            : `${fmtUsd(r.avgNet ?? 0)} a condor, ${fmtUsd((r.avgNet ?? 0) * r.trades)} in total`,
        condors(r.trades),
      ].join(" · "),
    };
  });
  return (
    <Card
      title="By weekday"
      collapseKey="meic-today-weekday"
      className="pf-cq lv-12"
      help={splitHelp("The weekday the condors were entered", "A holiday week has a day with no condors.")}
      controls={<Pick label="by weekday" options={FACES} value={face} onPick={setFace} />}
    >
      {bars.length === 0 ? <p className="muted">no rows in this window</p> : <Columns bars={bars} label={`net ${face} by weekday`} />}
    </Card>
  );
}

function splitHelp(title: string, what: string): CardHelpContent {
  return {
    title,
    body: (
      <HelpSection title="Reading it">
        <p>
          {what} Per condor says where a trade pays; total says how much each group brought. A group of a few condors is noise, so read the
          count beside it first.
        </p>
      </HelpSection>
    ),
  };
}

/* ---------------------------------------------------------------------------
 * How the legs ended
 * ------------------------------------------------------------------------- */

function legHelp(s: MeicSummarySlice): CardHelpContent {
  const p = s.pairs;
  return {
    title: "How each side ended",
    body: (
      <>
        <HelpSection title="The endings">
          <p>
            A side <strong>expired worthless</strong> when it reached the close out of the money, was <strong>stopped</strong> when it was
            bought back at its stop, and <strong>settled in the money</strong> when it reached the close past its short strike. That last
            one costs the difference in cash, up to the width of the wing. A side <strong>closed early</strong> was closed before the bell
            without a stop.
          </p>
        </HelpSection>
        <HelpSection title="Paid back">
          <p>
            What the side&apos;s stops and settlements cost together. A result per side is not on record: the ledger books a condor whole.
          </p>
        </HelpSection>
        {p.trades > 0 && (
          <HelpSection title="Both sides together">
            <p>
              Of {condors(p.trades)}, {pct(p.cleanPct)} had both sides expire worthless and {pct(p.doubleStopPct)} had both stopped. Fees
              are {pct(p.breakevenBarPct)} of the premium of an average one, which is what it must keep to break even.
            </p>
          </HelpSection>
        )}
      </>
    ),
  };
}

const ENDINGS = [
  { key: "expired", cls: "is-worthless", legend: "expired worthless", word: "worthless" },
  { key: "stopped", cls: "is-stopped", legend: "stopped", word: "stopped" },
  { key: "settled", cls: "is-settled", legend: "settled in the money", word: "settled" },
  { key: "other", cls: "is-other", legend: "closed early", word: "closed early" },
] as const;

function LegOutcomes({ s }: { s: MeicSummarySlice }) {
  const legs = s.legs.filter((l) => l.credit > 0 || l.expired + l.stopped + l.settled + l.other > 0);
  const legend = ENDINGS.filter((e) => e.key !== "other" || legs.some((l) => l.other > 0));
  return (
    <Card title="Leg outcomes" collapseKey="meic-today-legs" className="pf-cq fl-w6" help={legHelp(s)}>
      {legs.length === 0 ? (
        <p className="muted">no rows in this window</p>
      ) : (
        <>
          <ul className="mt-legend" aria-label="legend">
            {legend.map((e) => (
              <li key={e.key}>
                <i className={e.cls} />
                {e.legend}
              </li>
            ))}
          </ul>
          {legs.map((l) => {
            const parts = ENDINGS.filter((e) => l[e.key] > 0);
            const words = parts.map((e) => `${fmtCount(l[e.key])} ${e.word}`).join(", ");
            const name = l.side === "put" ? "Put side" : "Call side";
            return (
              <div className="mt-side" key={l.side}>
                <p className="mt-side-head">
                  <b>{name}</b> {words}
                </p>
                <div className="mt-stack" role="img" aria-label={`${name}: ${words || "no legs recorded"}`}>
                  {parts.map((e) => (
                    <i key={e.key} className={e.cls} style={{ flexGrow: l[e.key] }} />
                  ))}
                </div>
                <dl className="lt-sums mt-side-sums">
                  <div>
                    <dt>Premium sold</dt>
                    <dd>
                      <Cash v={l.credit} />
                    </dd>
                  </div>
                  <div
                    title={
                      l.settleCost === undefined
                        ? undefined
                        : `stops ${fmtUsdPlain(l.stopCost)}, settled in the money ${fmtUsdPlain(l.settleCost)}`
                    }
                  >
                    {/* What closing early cost is on record for the condor, not for the side. */}
                    <dt>{l.other > 0 ? "Paid back at stops and settlement" : "Paid back"}</dt>
                    <dd>
                      <Cost v={l.paidBack ?? null} />
                    </dd>
                  </div>
                </dl>
              </div>
            );
          })}
        </>
      )}
      <Foot>
        <More to="/meic/exits">Exits</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------------------
 * Entries refused: one neutral bar per outcome. A refusal count has no sign: standing aside is a
 * decision, not a loss. The market figures are aggregated server-side over exactly the refused rows.
 * ------------------------------------------------------------------------- */

const REFUSED_HELP: CardHelpContent = {
  title: "Why a check did not become a condor",
  body: (
    <>
      <HelpSection title="An evaluation">
        <p>
          Each arm is checked on every tick of the loop, so one quiet hour is hundreds of refusals. Most are the clock: outside its entry
          times, on a no-entry day, at an entry limit, or too soon after its last entry.
        </p>
      </HelpSection>
      <HelpSection title="The market when refused">
        <p>
          The share of refusals made with dealer gamma negative, and the middle IV rank among them. They show whether a gate refuses the
          market it was built to refuse.
        </p>
      </HelpSection>
    </>
  ),
};

function Refused({ s, className }: { s: MeicSummarySlice; className: string }) {
  const ev = s.evaluations;
  const outcomes = [...ev.outcomes].sort((a, b) => b.n - a.n);
  const max = Math.max(...outcomes.map((r) => r.n), 1);
  const m = ev.market;
  const facts: Array<[string, string]> = [
    ...(m.gexNegPct === null ? [] : [["Negative gamma at refusal", `${m.gexNegPct.toFixed(0)}%`] as [string, string]]),
    ...(m.medianIvRank === null ? [] : [["Median IV rank at refusal", m.medianIvRank.toFixed(2)] as [string, string]]),
    ...(m.quality === null ? [] : [["Session quality", plain(m.quality)] as [string, string]]),
  ];
  return (
    <Card title="Entries refused" collapseKey="meic-today-refused" className={`pf-cq ${className}`} help={REFUSED_HELP}>
      {ev.evaluated === 0 ? (
        <p className="muted">no evaluations recorded in this window</p>
      ) : (
        <>
          <Lead value={fmtCount(ev.refused)} unit="refused">
            {fmtCount(ev.filled)} of {fmtCount(ev.evaluated)} evaluations filled
          </Lead>
          <ul className="mt-refused">
            {outcomes.map((r) => (
              <li key={r.outcome}>
                <span>
                  {REFUSAL_WORDS[r.outcome] ?? plain(r.outcome)}
                  {r.dominantDetail !== null && !SAID.has(r.dominantDetail) && <small>mostly {plain(r.dominantDetail)}</small>}
                </span>
                <span className="pa-track">
                  <span style={{ left: 0, width: `${((r.n / max) * 100).toFixed(1)}%` }} />
                </span>
                <b>{fmtCount(r.n)}</b>
              </li>
            ))}
          </ul>
          {facts.length > 0 && (
            <dl className="lt-sums mt-facts">
              {facts.map(([k, v]) => (
                <Fragment key={k}>
                  <div>
                    <dt>{k}</dt>
                    <dd>{v}</dd>
                  </div>
                </Fragment>
              ))}
            </dl>
          )}
        </>
      )}
      <Foot>
        <More to="/meic/attempts">Every attempt</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------------------
 * The tab
 * ------------------------------------------------------------------------- */

/**
 * One fetch, one payload; loading and error are stated, never faked: an error page must not look like an
 * empty window, and an empty window must not look like a loading page. The head card stands in every
 * state, so a window that reads nothing can be left again.
 */
export function MeicSummary(p: MeicSummaryProps) {
  const [range, setRange] = useUrlRange("day");
  const tested = TESTED_STATUS["meic"];
  const q = useMeicSummary({
    mode: p.mode,
    symbol: p.scope?.symbol ?? null,
    profile: p.scope?.profile ?? null,
    era: p.scope?.era ?? null,
    day: p.day,
    range,
  });
  const s = q.isError ? null : (q.data ?? null);
  const lastTraded =
    s !== null && p.day === null && s.window.label === "day" && s.window.from !== null && s.window.from < etToday() ? s.window.from : null;
  const held = s !== null && (s.hero.trades > 0 || s.hero.openTrades > 0);
  // The by-arm card also stands when only the set-apart arms traded.
  const armsShown = held || (s?.setApart?.length ?? 0) > 0;
  const closeAhead = s !== null && (s.window.to ?? s.window.from ?? etToday()) >= etToday();
  const who = p.scope?.profile ?? "an arm";
  const waiting = closeAhead ? `The figures fill in when ${who} settles a condor.` : "Nothing closed in this window.";
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout">
      <Section concept="stand" tag={null} question="Which session is this?">
        <RangeHead
          p={p}
          range={range}
          onRange={setRange}
          win={s?.window ?? null}
          chips={
            <>
              {lastTraded !== null && (
                <WarnChip tone="plain" label="latest session" title="Nothing traded today">
                  <p>{dayLabel(lastTraded)} is the latest session with a trade, so the page reads it until one opens today.</p>
                </WarnChip>
              )}
              {tested && (
                <WarnChip label="no tested edge" title="What history says">
                  <p>{tested.words}</p>
                </WarnChip>
              )}
            </>
          }
        />
      </Section>
      {q.isError && <p className="ts-empty">the summary read failed: {q.error instanceof Error ? q.error.message : "unknown error"}</p>}
      {q.isLoading && <CardWait shape="page" />}
      {/* No payload at all (a scope with no ledger rows): one statement, not a wall of zeros. */}
      {s === null && !q.isLoading && !q.isError && <p className="ts-empty">no rows in this window</p>}
      {s !== null && (
        <>
          <Section concept="stand" tag={null} question="How did it go?">
            <NetCard s={s} waiting={waiting} />
          </Section>
          {armsShown && (
            <Section concept="edge" tag={null} question={held ? "Which arms and hours made it?" : "What did the arms do?"}>
              <ByArm s={s} picked={p.scope?.profile ?? null} className={held ? "fl-w6" : "lv-12"} />
              {held && <ByEntryTime s={s} />}
            </Section>
          )}
          {held && !oneDay(s) && (
            <Section concept="edge" tag={null} question="Which condors paid?">
              <Split
                title="By wing width"
                rows={s.wing}
                help={splitHelp("The width of the wings", "How far each long strike sits from its short.")}
              />
              <Split
                title="By short-call delta"
                rows={s.delta}
                help={splitHelp("The short call's delta at entry", "A higher delta sells a call closer to the market.")}
              />
              <ByWeekday s={s} />
            </Section>
          )}
          <Section
            concept="hist"
            tag={null}
            question={held ? "How did the legs end, and why were the rest refused?" : "Why were the entries refused?"}
          >
            {held && <LegOutcomes s={s} />}
            <Refused s={s} className={held ? "fl-w6" : "lv-12"} />
          </Section>
        </>
      )}
    </div>
  );
}

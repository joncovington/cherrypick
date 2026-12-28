import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import type { BridgedResult, LadderDay, LadderDayFund, LadderLiveDay, LadderLiveStatus, TradingMode } from "@console/shared";
import { Card } from "../../components/DataTable";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { TabLink } from "../Flies/FliesFilter";
import { etToday } from "../../lib/etTime";
import { usePopover } from "../../lib/useModalDialog";
import { useModulePerformance } from "../../lib/api";
import { SessionCalendar } from "../../components/performance/SessionCalendar";
import {
  armedWords,
  standingSince,
  fillArms,
  isSelfDisarm,
  fillNet,
  fillWhy,
  focalArm,
  foldLevels,
  gateState,
  liveRows,
  liveStory,
  longDate,
  nearestLevel,
  paperStory,
  paperStrip,
  price,
  restingWords,
  sharedGaps,
  sharesText,
  signed,
  skipWhat,
  skipWhy,
  type DayTile,
  type LiveRow,
} from "./ladderDayWords";
import { CardWait } from "../../components/CardWait";

/**
 * The ladder's today tab, told as what happened (`cli day`, the module's `day.py`): the session in a
 * sentence beside the day stepper (its date opens a calendar of the arm's sessions), a strip of five
 * for the arm the page leads with (picked in the header, else the live arm), each fund's price through
 * the session against its levels with each next-buy level once, every fill (the arms that shared one
 * on one line), and each arm's money. Every figure, fold and level is the module's; the page draws
 * and words them, and adds no arm to another.
 */

function note(title: string, text: string): CardHelpContent {
  return {
    title,
    body: (
      <HelpSection title="How to read it">
        <p>{text}</p>
      </HelpSection>
    ),
  };
}

/** The session the tab shows: `?day=` when it names one, else the latest the module holds. */
export function useDayParam(): string | null {
  const [params] = useSearchParams();
  const raw = params.get("day");
  return raw !== null && /^\d{4}-\d{2}-\d{2}$/.test(raw) ? raw : null;
}

/** The same page at another session: `?day=` set (or dropped for the latest), every other query kept. */
function dayHref(search: string, d: string | null): string {
  const next = new URLSearchParams(search);
  if (d === null) next.delete("day");
  else next.set("day", d);
  const q = next.toString();
  return q === "" ? "?" : `?${q}`;
}

/** Two links and the date: stepping changes only which session the page reads. Where a `calendar` is
 *  given, the date is a button that opens it (a session picked there is the page's `?day=`). */
export function DayStepper({
  sessions,
  date,
  calendar,
}: {
  sessions: { prev: string | null; next: string | null; latest: string | null } | undefined;
  date: string | null;
  calendar?: (close: () => void) => ReactNode;
}) {
  const { search } = useLocation();
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const pop = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  // The popover joins the layer stack: Esc closes it alone and hands focus back to the date, a press
  // outside it (and not on a dialog opened over it) closes it, and the j/k shortcuts stand aside.
  usePopover(wrap, open, () => setOpen(false), { returnTo: trigger });
  useEffect(() => {
    if (open) pop.current?.focus();
  }, [open]);
  // The close button and a pick are not Esc: they hand focus back to the date themselves.
  const dismiss = () => {
    setOpen(false);
    trigger.current?.focus();
  };
  const prev = sessions?.prev ?? null;
  const next = sessions?.next ?? null;
  const step = (to: string | null, label: string, glyph: string) =>
    to === null ? (
      <span className="ld-step ld-step-off" aria-disabled="true" aria-label={label}>
        {glyph}
      </span>
    ) : (
      <Link className="ld-step" to={dayHref(search, to === sessions?.latest ? null : to)} replace aria-label={label}>
        {glyph}
      </Link>
    );
  const day = (
    <>
      <span className="ld-step-label">
        {date === null ? "—" : longDate(date)}
        {calendar !== undefined && " ▾"}
      </span>
      <span className="ld-step-iso mono">{date ?? ""}</span>
    </>
  );
  return (
    <div className="ld-stepper-wrap" ref={wrap}>
      <nav className="ld-stepper" aria-label="session">
        {step(prev, "Previous session", "‹")}
        {calendar === undefined ? (
          <div className="ld-step-day">{day}</div>
        ) : (
          <button
            type="button"
            ref={trigger}
            className="ld-step-day ld-step-pick"
            aria-expanded={open}
            aria-haspopup="dialog"
            aria-label="Pick a session"
            onClick={() => setOpen((o) => !o)}
          >
            {day}
          </button>
        )}
        {step(next, "Next session", "›")}
      </nav>
      {open && calendar !== undefined && (
        <div className="ld-cal-pop" role="dialog" aria-label="Pick a session" ref={pop} tabIndex={-1}>
          {calendar(dismiss)}
        </div>
      )}
    </div>
  );
}

/** The arm's sessions as a calendar to pick a day from: its closed net per session (core's own
 *  `calendar`, the arm page's), this day ringed. A session picked becomes `?day=`. */
export function DayCalendar({
  arm,
  date,
  latest,
  close,
  mode = "paper",
}: {
  arm: string | null;
  date: string;
  latest: string | null;
  close: () => void;
  /** Which ledger's sessions: the live arm's under Live, never paper's. */
  mode?: TradingMode;
}) {
  const perf = useModulePerformance("ladder", "current", mode);
  const navigate = useNavigate();
  const { search } = useLocation();
  const group = arm === null ? undefined : perf.data?.groups.find((g) => g.tag === arm);
  return (
    <>
      <div className="ld-cal-head">
        <strong>Sessions · {arm ?? "no arm"}</strong>
        <span className="muted ld-small">closed net</span>
        <button type="button" className="btn btn-quiet ld-cal-close" aria-label="Close" onClick={close}>
          ×
        </button>
      </div>
      {perf.data === undefined ? (
        <CardWait shape="lines" rows={2} />
      ) : group?.calendar === undefined ? (
        <p className="muted ld-small">No calendar for this arm: step with the arrows.</p>
      ) : (
        <SessionCalendar
          days={group.calendar}
          weeks={8}
          current={date}
          onPick={(d) => {
            close();
            void navigate(dayHref(search, d === latest ? null : d), { replace: true });
          }}
        />
      )}
    </>
  );
}

function Tiles({ tiles }: { tiles: DayTile[] }) {
  return (
    <div className={`ld-tiles ld-tiles-${String(tiles.length)}`}>
      {tiles.map((t) => (
        <div key={t.k} className="ld-tile">
          <span className="ld-tile-k">{t.k}</span>
          <span
            className={`ld-tile-v mono ${t.tone === "pos" ? "pnl-pos" : t.tone === "neg" ? "pnl-neg" : t.tone === "warn" ? "ld-warn" : t.tone === "dim" ? "muted" : ""}`}
          >
            {t.v}
          </span>
          <span className="ld-tile-s">{t.s}</span>
        </div>
      ))}
    </div>
  );
}

// --------------------------------------------------------------------------- the chart
const W = 640;
const H = 150;
const PAD = 6;

function minuteOf(hm: string): number {
  const [h, m] = hm.split(":");
  return Number(h) * 60 + Number(m);
}

export interface ChartModel {
  points: string;
  ref: { y: number; price: number } | null;
  /** The levels the session bought at, each once: the legend names them. */
  bought: { y: number; price: number }[];
  /** The nearest next-buy level, drawn only: the levels line under the chart names it with its arms. */
  next: { y: number; price: number } | null;
  marks: { x: number; y: number; kind: "buy" | "sell" | "low" }[];
  gaps: { x: number; w: number }[];
  ticks: { label: string; left: number }[];
}

/** The fund's session on one scale: the path, the previous close, the nearest levels and every fill. Pure. */
/** An axis label at `left` percent: centred on its tick, except at an edge, where it is pinned inside the
 *  axis rather than spilling past it. Every label centred keeps neighbours apart on a narrow page. */
export function axisLabelStyle(left: number): { left: string; transform: string } {
  const shift = left <= 0 ? "0" : left >= 100 ? "-100%" : "-50%";
  return { left: `${String(left)}%`, transform: `translateX(${shift})` };
}

/** What a fund's chart reads from a day: its hours, its fills and the next levels (none under Live). */
type ChartDay = Pick<LadderDay, "hours" | "fills" | "next_buys">;

export function chartModel(day: ChartDay, symbol: string, f: LadderDayFund): ChartModel {
  const t0 = minuteOf(day.hours.start);
  const t1 = minuteOf(day.hours.end);
  const x = (hm: string) => Math.round((PAD + ((W - 2 * PAD) * (minuteOf(hm) - t0)) / (t1 - t0)) * 10) / 10;
  const fills = day.fills.filter((fl) => fl.symbol === symbol);
  const near = nearestLevel(day.next_buys[symbol]);
  const same = (a: number, b: number) => Math.abs(a - b) < 0.005;
  const bought: number[] = [];
  for (const fl of fills) {
    const p = fl.side === "buy" ? fl.lots[0]?.level : undefined;
    if (p != null && !bought.some((b) => same(b, p))) bought.push(p);
  }
  const next = near?.price != null && !bought.some((b) => same(b, near.price!)) ? near.price : null;
  const values = [
    ...f.path.map((p) => p[1]),
    ...fills.map((fl) => fl.price),
    ...bought,
    ...(next !== null ? [next] : []),
    ...(f.ref_close !== null ? [f.ref_close] : []),
  ];
  let lo = Math.min(...values);
  let hi = Math.max(...values);
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) {
    lo = 0;
    hi = 1;
  }
  const span = hi - lo || 1;
  lo -= span * 0.06;
  hi += span * 0.06;
  const y = (p: number) => Math.round((PAD + ((H - 2 * PAD) * (hi - p)) / (hi - lo)) * 10) / 10;
  const marks: ChartModel["marks"] = fills
    .filter((fl) => fl.time !== null)
    .map((fl) => ({ x: x(fl.time!), y: y(fl.price), kind: fl.side }));
  if (fills.length === 0 && f.low_ask !== null && f.low_at !== null) marks.push({ x: x(f.low_at), y: y(f.low_ask), kind: "low" });
  const gaps = f.gaps.map((g) => ({ x: x(g.start), w: Math.max(2, x(g.end) - x(g.start)) }));
  const ticks: ChartModel["ticks"] = [];
  for (let m = Math.ceil(t0 / 120) * 120; m <= t1; m += 120)
    ticks.push({ label: `${String(Math.floor(m / 60)).padStart(2, "0")}:00`, left: ((m - t0) / (t1 - t0)) * 100 });
  return {
    points: f.path.map(([hm, mid]) => `${String(x(hm))},${String(y(mid))}`).join(" "),
    ref: f.ref_close === null ? null : { y: y(f.ref_close), price: f.ref_close },
    bought: bought.map((p) => ({ price: p, y: y(p) })),
    next: next === null ? null : { price: next, y: y(next) },
    marks,
    gaps,
    ticks,
  };
}

/** A fund's next-buy levels, each once with every arm that rests there: this close's, then the next
 *  session's once its reference close has posted. */
function FundLevels({ day, symbol }: { day: LadderDay; symbol: string }) {
  const now = foldLevels(day.next_buys[symbol]);
  const following = day.next_session ?? null;
  const ahead = following?.buys[symbol];
  const ref = following?.ref_closes[symbol];
  const line = (levels: { price: number; arms: string[] }[]) =>
    levels.map((l, i) => (
      <span key={l.price}>
        {i > 0 && "; "}
        <span className="mono">{price(l.price)}</span> · {l.arms.join(", ")}
      </span>
    ));
  return (
    <div className="ld-levels ld-small">
      {now.length > 0 && (
        <span>
          <i className="ld-key ld-key-lvl" aria-hidden="true" />
          next buy {line(now)}
        </span>
      )}
      {following === null ? (
        <span className="muted">next session: its levels show once this session&apos;s close posts</span>
      ) : ahead !== undefined && ref !== undefined ? (
        <span className="muted">
          next session, {longDate(following.date)}, from the {price(ref)} close
          {following.half_day ? " (a half day: the ladder takes no new lot, so these never rest)" : ""}: {line(foldLevels(ahead))}
        </span>
      ) : (
        <span className="muted">next session, {longDate(following.date)}: no level for this fund</span>
      )}
    </div>
  );
}

function FundChart({ day, symbol, f, levels = null }: { day: ChartDay; symbol: string; f: LadderDayFund; levels?: ReactNode }) {
  const m = chartModel(day, symbol, f);
  const hasBuy = m.marks.some((k) => k.kind === "buy");
  const hasSell = m.marks.some((k) => k.kind === "sell");
  const hasLow = m.marks.some((k) => k.kind === "low");
  const range =
    f.ticks === 0
      ? "no quote recorded"
      : `low ${price(f.low_ask)} at ${f.low_at ?? "?"} · high ${price(f.high_bid)} at ${f.high_at ?? "?"} · last ${price(f.last_bid)}`;
  return (
    <div className="ld-fund">
      <div className="ld-fund-head">
        <span className="mono ld-fund-sym">{symbol}</span>
        <span className="muted ld-small">{range}</span>
      </div>
      <svg
        viewBox={`0 0 ${String(W)} ${String(H)}`}
        className="ld-chart"
        role="img"
        aria-label={`${symbol} through the session against its previous close and buy levels`}
      >
        {m.gaps.map((g) => (
          <rect key={`${String(g.x)}-${String(g.w)}`} className="ld-gap" x={g.x} y={0} width={g.w} height={H} />
        ))}
        {m.ref !== null && <line className="ld-ref" x1={PAD} x2={W - PAD} y1={m.ref.y} y2={m.ref.y} />}
        {[...m.bought, ...(m.next !== null ? [m.next] : [])].map((l) => (
          <line key={l.price} className="ld-lvl" x1={PAD} x2={W - PAD} y1={l.y} y2={l.y} />
        ))}
        {m.points !== "" && <polyline className="ld-path" points={m.points} />}
        {m.marks.map((k, i) => (
          <circle key={`${k.kind}-${String(i)}`} className={`ld-mk-${k.kind}`} cx={k.x} cy={k.y} r={5.5} />
        ))}
      </svg>
      <div className="ld-axis mono" aria-hidden="true">
        {m.ticks.map((t) => (
          <span key={t.label} style={axisLabelStyle(t.left)}>
            {t.label}
          </span>
        ))}
      </div>
      <div className="ld-legend">
        {m.ref !== null && (
          <span>
            <i className="ld-key ld-key-ref" aria-hidden="true" />
            previous close <span className="mono">{price(m.ref.price)}</span>
          </span>
        )}
        {/* The next buy level is named once, with its arms, in the levels line under the chart. */}
        {m.bought.map((l) => (
          <span key={l.price}>
            <i className="ld-key ld-key-lvl" aria-hidden="true" />
            bought at <span className="mono">{price(l.price)}</span>
          </span>
        ))}
        {hasBuy && (
          <span>
            <i className="ld-dot ld-dot-buy" aria-hidden="true" />
            bought
          </span>
        )}
        {hasSell && (
          <span>
            <i className="ld-dot ld-dot-sell" aria-hidden="true" />
            sold
          </span>
        )}
        {hasLow && (
          <span>
            <i className="ld-dot ld-dot-low" aria-hidden="true" />
            the day's low
          </span>
        )}
        {m.gaps.length > 0 && (
          <span className="ld-warn">
            <i className="ld-key ld-key-gap" aria-hidden="true" />
            no quotes
          </span>
        )}
      </div>
      {levels}
    </div>
  );
}

// --------------------------------------------------------------------------- rows
interface Row {
  key: string;
  time: string;
  kind: string;
  tone: "buy" | "sell" | "plain" | "warn";
  what: string;
  why: string;
  arms: string[];
  live?: string | null;
  end: string;
}

function DayRows({ rows, liveArm, empty }: { rows: Row[]; liveArm: string | null; empty: { title: string; text: string } }) {
  if (rows.length === 0) {
    return (
      <div className="ld-empty">
        <strong>{empty.title}</strong>
        <span className="muted">{empty.text}</span>
      </div>
    );
  }
  return (
    <ul className="ld-rows">
      {rows.map((r) => (
        <li key={r.key} className="ld-row">
          <span className="ld-row-time mono">{r.time}</span>
          <span className={`ld-chip ld-chip-${r.tone} mono`}>{r.kind}</span>
          <div className="ld-row-main">
            <span className="ld-row-what mono">{r.what}</span>
            <span className="ld-row-why">{r.why}</span>
          </div>
          <div className="ld-row-end">
            {r.arms.map((a) => (
              <span
                key={a}
                className={`ld-arm mono ${liveArm !== null && (a === liveArm || a.startsWith(`${liveArm} `)) ? "ld-arm-live" : ""}`}
              >
                {a}
              </span>
            ))}
            {r.end !== "" && (
              <span className={`ld-row-net mono ${r.end.startsWith("+") ? "pnl-pos" : r.end.startsWith("-") ? "pnl-neg" : "muted"}`}>
                {r.end}
              </span>
            )}
          </div>
        </li>
      ))}
    </ul>
  );
}

function paperRows(day: LadderDay): Row[] {
  const rows: Row[] = [];
  for (const g of sharedGaps(day)) {
    rows.push({
      key: `gap-${g.gap.start}-${g.gap.kind}`,
      time: `${g.gap.start}–${g.gap.end}`,
      kind: g.gap.kind === "no_quotes" ? "NO QUOTES" : "NO TICKS",
      tone: "warn",
      what: g.gap.kind === "no_quotes" ? "No quotes" : "Nothing recorded",
      why: `${g.funds.join(", ")}: no buy or sale could be checked.`,
      arms: [],
      end: "",
    });
  }
  for (const f of day.fills) {
    rows.push({
      key: `${f.side}-${f.at}-${f.symbol}-${String(f.price)}`,
      time: f.time ?? "",
      kind: f.side === "buy" ? "BUY" : "SELL",
      tone: f.side,
      what: `${f.symbol} ${sharesText(f)} at ${price(f.price)}`,
      why: fillWhy(f, day.drops),
      arms: fillArms(f),
      end: fillNet(f),
    });
  }
  for (const s of day.skipped) {
    rows.push({
      key: `skip-${s.symbol}-${s.reason}-${s.from ?? ""}-${String(s.level)}-${String(s.held)}-${s.arms.join(",")}`,
      time: s.from !== null && s.to !== null && s.from !== s.to ? `${s.from}–${s.to}` : (s.from ?? ""),
      kind: "SKIP",
      tone: "plain",
      what: skipWhat(s),
      why: skipWhy(s),
      arms: s.arms,
      end: "",
    });
  }
  return rows.sort((a, b) => a.time.localeCompare(b.time));
}

// --------------------------------------------------------------------------- the net
/** Each arm's money for the session, live arm first. Marked change is gross at the closing bid, the
 *  strip's basis. Each cell carries its label, so below 480 px a row stacks as a card. */
function ArmsNet({ day }: { day: LadderDay }) {
  const tone = (v: number | null) => (v === null || v === 0 ? "muted" : v > 0 ? "pnl-pos" : "pnl-neg");
  return (
    <div className="ld-table-wrap">
      <table className="ld-table ld-stack">
        <thead>
          <tr>
            <th scope="col">Arm</th>
            <th scope="col">Bought</th>
            <th scope="col">Sold</th>
            <th scope="col">Realized net</th>
            <th scope="col">Marked change</th>
            <th scope="col">Held at close</th>
          </tr>
        </thead>
        <tbody>
          {day.arms.map((a) => {
            const none = a.open_at_close === 0;
            return (
              <tr key={a.arm}>
                <td>
                  <span className="mono ld-strong">{a.arm}</span>
                  {a.twin === true && <span className="ld-livechip">LIVE TWIN</span>}
                  {a.live && <span className="ld-livechip">LIVE ARM</span>}
                  {!a.enabled && <span className="muted ld-small"> history</span>}
                </td>
                <td className="mono" data-l="bought">
                  {a.bought}
                </td>
                <td className="mono" data-l="sold">
                  {a.sold}
                </td>
                <td className="mono" data-l="realized net">
                  <div className={`ld-strong ${tone(a.net_pnl)}`}>{signed(a.net_pnl)}</div>
                  <div className="ld-small muted">
                    {a.sold === 0 ? "nothing sold" : `gross ${a.gross_pnl.toFixed(2)} − fees ${a.fees.toFixed(2)}`}
                  </div>
                </td>
                <td className={`mono ${none ? "muted" : tone(a.marked_change)}`} data-l="marked change">
                  {none ? "—" : a.marked_change === null ? "n/r" : signed(a.marked_change)}
                </td>
                <td className="mono" data-l="held at close">
                  {a.open_at_close}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

// --------------------------------------------------------------------------- paper
export function LadderPaperDay({
  res,
  arm = null,
  live = null,
}: {
  res: BridgedResult<LadderDay> | undefined;
  /** The arm picked in the header; null leads with the live arm. */
  arm?: string | null;
  /** The live loop's section, where the module has one. */
  live?: ReactNode;
}) {
  if (res === undefined) return <CardWait shape="page" />;
  if (!res.ok || res.data === null)
    return (
      <p>
        <WarnChip tone="bad" label="day read unavailable" title="The ladder's day read">
          {res.error ?? "The ladder's day read is unavailable."}
        </WarnChip>
      </p>
    );
  const day = res.data;
  const story = paperStory(day);
  const focal = focalArm(day, arm);
  const strip = paperStrip(day, focal, story);
  const rows = paperRows(day);
  const resting = restingWords(day);
  const lastAt = Object.values(day.funds).reduce<string | null>(
    (at, f) => (f.last_at !== null && (at === null || f.last_at > at) ? f.last_at : at),
    null,
  );
  return (
    <>
      <div className="ld-dayhead">
        <div className="ld-dayhead-story">
          <span className="ld-tile-k">the session</span>
          <p className="ld-headline">{story.headline}</p>
          {story.sub !== "" && <p className="ld-sub">{story.sub}</p>}
        </div>
        <DayStepper
          sessions={day.sessions}
          date={day.date}
          calendar={(close) => <DayCalendar arm={focal?.arm ?? null} date={day.date} latest={day.sessions.latest} close={close} />}
        />
      </div>
      <Section
        concept="stand"
        tag="the day"
        question={
          focal === null
            ? "What happened?"
            : focal.twin === true
              ? "How did live's paper twin do?"
              : focal.live
                ? "How did the live arm do?"
                : `How did ${focal.arm} do?`
        }
      >
        <Card
          title={
            focal === null
              ? "the session"
              : `${focal.arm}${focal.twin === true ? " · live's paper twin" : focal.live ? " · the live arm" : ""}`
          }
          collapseKey="ladder-day-story"
          className="wh-wide ld-card"
          help={note(
            "The strip",
            "The arm the page leads with: the one picked in the header, else live's paper twin (the follower, which trades the live block's funds, lot size and caps by the live arm's rule), else the live arm. Its net is the lots it sold this session, after fees. Marked change is what its lots open at the close moved through the session, gross at the closing bid, before the cost of selling: the basis the arm strip and the open lots use. Quotes say whether the loop read prices all session. Next buy is where the arm rests next: the next session's level once this session's close has posted, else this close's. The arms share fills, so no figure adds them.",
          )}
          warnings={
            lastAt === null ? (
              <WarnChip label="no quotes" title="No quote read">
                No quote was read this session.
              </WarnChip>
            ) : (
              <WarnChip tone="plain" label={`bid ${lastAt}`} title="Marked at the last bid">
                Marked at the {lastAt} bid, before closing costs.
              </WarnChip>
            )
          }
        >
          <Tiles tiles={strip} />
        </Card>
        <Card
          title="each fund through the day"
          collapseKey="ladder-day-funds"
          className="wh-wide ld-card"
          help={note(
            "Each fund",
            "Each chart is the fund's mid through the session, its previous close, the nearest buy levels and every fill. Under it, each arm's next buy level, once per level with the arms that rest there.",
          )}
          warnings={
            resting !== "" ? (
              <WarnChip label="no resting buy" title="Why an arm rests no buy">
                {resting}
              </WarnChip>
            ) : undefined
          }
        >
          <div className="ld-funds">
            {Object.entries(day.funds).map(([symbol, f]) => (
              <FundChart key={symbol} day={day} symbol={symbol} f={f} levels={<FundLevels day={day} symbol={symbol} />} />
            ))}
          </div>
        </Card>
      </Section>
      <Section concept="add" tag="fills" question="What did it buy and sell?">
        <Card
          title="fills"
          collapseKey="ladder-day-fills"
          className="wh-wide ld-card"
          help={note(
            "Fills",
            "One line per fill. Arms that bought or sold at the same minute, fund and price share a line, each with its own lot. A buy under its level met a market already through it and filled at the ask; a sale above its target sold at the bid. A skip is a level an arm reached and did not buy, because of a cap.",
          )}
        >
          <DayRows
            rows={rows}
            liveArm={day.live_arm}
            empty={{ title: "No fills this session.", text: story.sub || "No buy level or target was reached." }}
          />
        </Card>
      </Section>
      <Section concept="hist" tag="the arms" question="How did each arm do today?">
        <Card
          title="net per arm"
          collapseKey="ladder-day-net"
          className="wh-wide ld-card"
          help={note(
            "Each arm",
            "The arms share fills, so their nets are never added together; live's paper twin is listed first, then the live arm. Realized net is gross less fees on the lots sold this session; settlement and slippage are zero for shares. Marked change is what the lots open at the close moved through the session, gross at the closing bid, before the cost of selling, as the strip and the open lots mark them.",
          )}
        >
          <ArmsNet day={day} />
          <div className="pf-mores">
            <TabLink to="/ladder/positions">Open lots</TabLink>
            <TabLink to="/ladder/history">History</TabLink>
            <TabLink to="/ladder/decisions">Every decision</TabLink>
          </div>
        </Card>
      </Section>
      {live}
    </>
  );
}

// --------------------------------------------------------------------------- live
/** A marked change, or "n/r" where a held lot has no recorded bid. */
function markCell(v: number | null | undefined): string {
  return v === null || v === undefined ? "n/r" : signed(v);
}

function ArmedStrip({ day, since }: { day: LadderLiveDay; since: string | null }) {
  const a = day.armed;
  const pct = (hm: string) => (minuteOf(hm) / (24 * 60)) * 100;
  // An older module sends no hours: the shipped window, as before it did.
  const start = day.hours?.start ?? "08:15";
  const end = day.hours?.end ?? "20:00";
  return (
    <div className="ld-strip-wrap">
      <div className="ld-strip" aria-hidden="true">
        {a.armed_at !== null && (
          <div
            className="ld-strip-armed"
            style={{ left: `${String(pct(a.armed_at))}%`, width: `${String(pct(a.disarmed_at ?? end) - pct(a.armed_at))}%` }}
          />
        )}
        <div className="ld-strip-session" style={{ left: `${String(pct(start))}%`, width: `${String(pct(end) - pct(start))}%` }}>
          <span className="mono">
            {start}–{end}
          </span>
        </div>
      </div>
      <div className="ld-axis mono" aria-hidden="true">
        {["04:00", "08:00", "12:00", "16:00", "20:00"].map((t) => (
          <span key={t} style={axisLabelStyle(pct(t))}>
            {t}
          </span>
        ))}
      </div>
      <span className="muted ld-small">{armedWords(day, since)}</span>
    </div>
  );
}

/** The gates in one line: each holds, or one that failed. An arm record that ended with a normal
 *  self-disarm is the day ending, not a failure, and reads so; one not yet written, with every other
 *  gate holding and the loop not armed, is how each day starts and waits (neutral, never red). */
export function gateChips(
  status: LadderLiveStatus | undefined,
  day: LadderLiveDay | null,
  today: string = etToday(),
): { name: string; tone: "ok" | "end" | "wait" | "rest" | "bad" }[] {
  // The gates are today's: only today's own self-disarm explains today's arm record.
  const ended = day !== null && day.date === today && isSelfDisarm(day.armed.disarm_reason);
  return (status?.gates ?? []).map((g) => {
    const tone = gateState(g, status, ended);
    const name =
      tone === "end" ? `today's arm: ended ${day?.armed.disarmed_at ?? ""}` : tone === "rest" ? "standing arm: session over" : g.name;
    return { name, tone };
  });
}

export function LadderLiveDayView({
  res,
  status,
  detail,
}: {
  res: BridgedResult<LadderLiveDay> | undefined;
  status: LadderLiveStatus | undefined;
  detail: ReactNode;
}) {
  if (res === undefined) {
    return (
      <>
        <CardWait shape="page" />
        {detail}
      </>
    );
  }
  if (!res.ok || res.data === null) {
    return (
      <>
        <p className="muted" role="note">
          {res.error ?? "The live day read is unavailable."}
        </p>
        {detail}
      </>
    );
  }
  const day = res.data;
  const story = liveStory(day, standingSince(status));
  const rows: Row[] = liveRows(day).map((r: LiveRow, i) => ({ ...r, key: `${r.time}-${r.kind}-${String(i)}`, arms: [] }));
  const chips = gateChips(status, day);
  const holding = chips.filter((c) => c.tone === "ok").length;
  const bad = chips.filter((c) => c.tone === "bad");
  const ended = chips.some((c) => c.tone === "end");
  const waits = chips.some((c) => c.tone === "wait");
  const start = day.hours?.start ?? "08:15";
  const end = day.hours?.end ?? "20:00";
  // An older module sends no marks: no column rather than a zero.
  const marked = day.net.marked_change !== undefined;
  return (
    <>
      <DayStepper
        sessions={day.sessions}
        date={day.date}
        calendar={(close) => <DayCalendar arm={day.arm} date={day.date} latest={day.sessions.latest} close={close} mode="live" />}
      />
      <Section concept="stand" tag="the day" question="What happened?">
        <Card
          title="the session"
          collapseKey="ladder-live-day-story"
          className="wh-wide ld-card"
          help={note(
            "The live session",
            "When the loop was armed, what it would have sent or sent, and how the account and paper's twin arm compare. A dry-run loop reads the broker and writes down the orders it would send; it sends none.",
          )}
        >
          <p className="ld-headline">{story.headline}</p>
          <ArmedStrip day={day} since={standingSince(status)} />
          <Tiles tiles={story.tiles} />
        </Card>
        {day.fund_days !== undefined && Object.keys(day.fund_days).length > 0 && (
          <Card
            title="each fund through the day"
            collapseKey="ladder-live-day-funds"
            className="wh-wide ld-card"
            help={note(
              "Each fund",
              "Each chart is the fund's mid through the session as the paper loop recorded it (the live loop stores no quotes), its previous close, the nearest buy levels and every live fill.",
            )}
          >
            <div className="ld-funds">
              {Object.entries(day.fund_days).map(([symbol, f]) => (
                <FundChart key={symbol} day={{ hours: { start, end }, fills: day.fills, next_buys: {} }} symbol={symbol} f={f} />
              ))}
            </div>
          </Card>
        )}
      </Section>
      <Section concept="add" tag="orders" question={day.dry_run ? "What would it have sent?" : "What did it send?"}>
        <Card title="orders" collapseKey="ladder-live-day-orders" className="wh-wide ld-card">
          <DayRows
            rows={rows}
            liveArm={null}
            empty={{ title: "Nothing this session.", text: "The live loop journaled nothing for this session." }}
          />
        </Card>
      </Section>
      <Section concept="hist" tag="net" question="What did it make, next to paper?">
        <Card title="live and paper" collapseKey="ladder-live-day-net" className="wh-wide ld-card">
          <div className="ld-table-wrap">
            <table className="ld-table">
              <thead>
                <tr>
                  <th scope="col">Book</th>
                  <th scope="col">Bought</th>
                  <th scope="col">Sold</th>
                  <th scope="col">Realized net</th>
                  {marked && <th scope="col">Marked change</th>}
                  <th scope="col">Open at close</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>
                    <span className="ld-strong">Live</span>{" "}
                    <span className="mono muted ld-small">{`${day.arm} · ${day.funds.join("/")}${status?.account ? ` · ${status.account}` : ""}`}</span>
                  </td>
                  <td className="mono">{day.net.bought}</td>
                  <td className="mono">{day.net.sold}</td>
                  <td className="mono">{signed(day.net.net_pnl)}</td>
                  {marked && <td className="mono">{markCell(day.net.marked_change)}</td>}
                  <td className="mono">{day.net.open_at_close}</td>
                </tr>
                <tr>
                  <td>
                    <span className="ld-strong">Paper</span>{" "}
                    <span className="mono muted ld-small">{`${day.paper_twin.arm} · ${day.funds.join("/")}`}</span>
                  </td>
                  <td className="mono">{day.paper_twin.bought}</td>
                  <td className="mono">{day.paper_twin.sold}</td>
                  <td className="mono">{signed(day.paper_twin.net_pnl)}</td>
                  {marked && <td className="mono">{markCell(day.paper_twin.marked_change)}</td>}
                  <td className="mono muted">—</td>
                </tr>
              </tbody>
            </table>
          </div>
        </Card>
      </Section>
      <Section concept="add" tag="next" question="Ready for the next session?">
        <Card title="readiness" collapseKey="ladder-live-day-next" className="wh-wide ld-card">
          <p className="ld-ready">
            {status === undefined || !status.ok
              ? "The module's status could not be read, so readiness is not known."
              : bad.length === 0
                ? `${String(holding)} of ${String(chips.length)} gates hold.${chips.some((c) => c.tone === "rest") ? " The standing arm holds; this session's buys are over, and it buys again next session." : ended ? ` Today's arm ended at ${day.armed.disarmed_at ?? "the disarm time"}, as it does every day: arm again from the Live page before the next session.` : waits ? " The arm record waits for the session's own: it arms when one is written, from the Live page." : ""}`
                : `${String(holding)} of ${String(chips.length)} gates hold. Unmet: ${bad.map((c) => c.name).join(", ")}.`}
          </p>
          <div className="ld-gates">
            {chips.map((c) => (
              <span key={c.name} className={`ld-gate ld-gate-${c.tone} mono`}>
                {c.name}
              </span>
            ))}
          </div>
        </Card>
      </Section>
      {detail}
    </>
  );
}

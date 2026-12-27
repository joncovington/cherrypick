/**
 * MEIC's arms tab: every arm on one page. The books' payoffs drawn together, a line for each arm (this
 * session beside its record since the evidence window opened), and why the checks that did not enter were
 * refused. A line opens the arm's page.
 *
 * Three reads other tabs already make: the forest and the attempts, under the page's scope, and the
 * performance read, which takes the mode only, so a record is every symbol's whatever is picked above.
 * Control and the past advisor arms (`meicSetApartGroup`) keep a line, in no sum and on no shared scale.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, Navigate, useLocation, useSearchParams } from "react-router-dom";
import type { ModulePerformanceResult, TradingMode } from "@console/shared";
import { armParamTarget } from "../../components/armpage/ModuleArmPage";
import { useAttempts, type AttemptsScope } from "../../components/Attempts";
import { CardWait } from "../../components/CardWait";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Card, SortTh, sortRows, type SortState } from "../../components/DataTable";
import { ModeToggle } from "../../components/ModeToggle";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { useMarketHolidays, useMeicAttemptDays, useModulePerformance } from "../../lib/api";
import { etToday } from "../../lib/etTime";
import { fmtCash, fmtCount, plural } from "../../lib/format";
import {
  armLines,
  boardSum,
  dayReasons,
  mainReason,
  marketDaysTo,
  oneReason,
  payoffWindow,
  sessionNet,
  type ArmLine,
  type ArmPerf,
  type DayReasons,
  type PayoffWindow,
  type StripDay,
} from "../../lib/meicArms";
import { reasonShort, reasonWords } from "../../lib/meicReasons";
import { Lead } from "../Live/PortfolioCards";
import { meicArmHref } from "../../lib/meicArms";
import { PayoffPlot, fmtPrice } from "./PayoffPlot";
import { useMeicForest, type ForestArm, type MeicForest } from "./MeicForestCard";
import type { MeicScope } from "./MeicTables";
import { Cash, Foot, IntegrityChip, More, SessionStep, ZeroBar, dayLabel, plain, type MeicHeadProps } from "./SummarySlide";

const NR = <span className="muted">n/r</span>;
const DASH = <span className="muted">–</span>;

const shortDay = (iso: string) => dayLabel(iso).replace(/^\w+, /, "");

/** The arms' line colors: none of them the green or red that means a gain or a loss. */
const LINES = Array.from({ length: 7 }, (_, i) => `var(--arm-${i + 1})`);

/** Each arm's color, by its place among the arms' own names: a new sort never moves one. */
export function lineColours(lines: Array<Pick<ArmLine, "arm" | "apart">>): Map<string, string> {
  const own = lines
    .filter((l) => !l.apart)
    .map((l) => l.arm)
    .sort();
  return new Map(lines.map((l) => [l.arm, l.apart ? "var(--chart-neutral)" : LINES[own.indexOf(l.arm) % LINES.length]!]));
}

/** The records' state from the performance read. A switch of mode keeps the last answer until the next
 *  arrives (`isPlaceholderData`): that is the other mode's record, so it reads as loading. */
export function perfStatus(q: { data?: ModulePerformanceResult; isError: boolean; isPlaceholderData?: boolean }): ArmPerf {
  if (q.data === undefined || q.isPlaceholderData === true) return { status: q.isError ? "failed" : "loading" };
  return q.data.ok ? { status: "ok", groups: q.data.groups, from: q.data.era.from } : { status: "failed" };
}

/* --- the head card ----------------------------------------------------------- */

const HEAD_HELP: CardHelpContent = {
  title: "What this page reads",
  body: (
    <>
      <HelpSection title="One session, and the record">
        <p>
          The session, symbol and era picked here choose the books, this session&apos;s figures and the entry checks. Each arm&apos;s record
          is every symbol&apos;s, over the suite&apos;s evidence window; with a past session picked, it stops there.
        </p>
      </HelpSection>
      <HelpSection title="Which arms">
        <p>
          Every arm that entered or checked an entry this session. The control arm and past advisor arms trade far more often, so they keep
          a line but are in no sum.
        </p>
      </HelpSection>
    </>
  ),
};

export function HeadCard({
  p,
  apart,
  stale,
  help = HEAD_HELP,
  collapseKey = "meic-arms-head",
}: {
  p: MeicHeadProps;
  apart: boolean;
  stale: boolean;
  help?: CardHelpContent;
  collapseKey?: string;
}) {
  const [open, setOpen] = useState(false);
  return (
    <Card
      title="MEIC"
      collapseKey={collapseKey}
      className="is-head lv-12 mt-head"
      help={help}
      controls={
        <>
          <ModeToggle mode={p.mode} onChange={p.onMode} underlined />
          <span className="mt-day">
            <SessionStep p={p} latest={p.day === null ? p.session : null} />
          </span>
        </>
      }
      warnings={
        <>
          {stale && (
            <WarnChip label="not refreshed" title="The last read failed">
              <p>Some of these figures are from the read before it. The page keeps trying.</p>
            </WarnChip>
          )}
          {apart && (
            <WarnChip tone="plain" label="control set apart" title="Left out of the sums">
              <p>
                The control arm and past advisor arms trade hundreds of condors a session, so they are not added in. Each has its line in
                Every arm.
              </p>
            </WarnChip>
          )}
          <IntegrityChip p={p} open={open} onToggle={() => setOpen((v) => !v)} />
        </>
      }
    >
      {p.pickers === undefined ? null : <div className="mt-pickers">{p.pickers}</div>}
      {open ? <div className="mt-integrity-body">{p.integrity}</div> : null}
    </Card>
  );
}

/* --- the books --------------------------------------------------------------- */

const BOOK_HELP: CardHelpContent = {
  title: "Every arm's book",
  body: (
    <>
      <HelpSection title="The lines">
        <p>
          What each arm&apos;s condors pay if the index settles at that price, before fees. While condors are open it is the book as it
          stands; after the close it is the day&apos;s book as entered, as if nothing had been stopped. It is never a mark.
        </p>
      </HelpSection>
      <HelpSection title="The net">
        <p>
          What the arms have realized this session, after every cost. A condor that is still open adds nothing until it closes, so before
          the close this is mostly what the stops cost. Control and past advisor arms are left out.
        </p>
      </HelpSection>
    </>
  ),
};

/** What a chart of books shows, for a reader who cannot see it. */
export function payoffLabel(
  symbol: string | null,
  prices: number[],
  w: PayoffWindow,
  books: Array<Pick<ForestArm, "arm" | "pnl">>,
): string {
  return `${symbol ?? ""} payoff at expiry from ${fmtPrice(prices[w.from]!)} to ${fmtPrice(prices[w.to]!)}, ${plural(books.length, "arm")}: ${books
    .map((b) => `${b.arm} ${fmtCash(Math.min(...b.pnl))} to ${fmtCash(Math.max(...b.pnl))}`)
    .join(", ")}`;
}

export function BookChart({
  books,
  colours,
  spot,
  symbol,
  done = [],
}: {
  books: ForestArm[];
  colours: Map<string, string>;
  spot: number | null;
  symbol: string | null;
  /** Arms that entered this symbol and hold none of it now, so the book as it stands has no line of theirs. */
  done?: string[];
}) {
  const prices = books[0]?.prices ?? [];
  const drawn = books.filter((b) => b.pnl.length === prices.length);
  const w = payoffWindow(
    prices,
    drawn.map((b) => b.pnl),
    spot,
  );
  if (w === null) return <p className="muted">no book to draw</p>;
  return (
    <>
      <PayoffPlot
        prices={prices}
        lines={drawn.map((b) => ({ key: b.arm, pnl: b.pnl, colour: colours.get(b.arm)! }))}
        w={w}
        spot={spot}
        symbol={symbol}
        label={payoffLabel(symbol, prices, w, drawn)}
      />
      <ul className="mt-legend abd-legend">
        {drawn.map((b) => (
          <li key={b.arm}>
            <i style={{ background: colours.get(b.arm) }} />
            {b.arm}
          </li>
        ))}
        {done.length > 0 && <li className="muted">nothing open: {done.join(", ")}</li>}
      </ul>
    </>
  );
}

/** Why no arm entered, in a sentence. `apart` are the arms left out of the sums that did enter. */
export function noEntryWords(
  date: string | null,
  today: string,
  why: { holiday: boolean; half: boolean },
  apart: string[] = [],
): { title: string; body: string } {
  if (date === null) return { title: "No session yet", body: "No arm has entered or checked an entry in this scope." };
  if (apart.length > 0)
    return {
      title: `Only ${apart.join(" and ")} entered ${date === today ? "so far today" : `on ${shortDay(date)}`}`,
      body: "Control and past advisor arms are in no sum here, so there is no book to draw. Each has its line below.",
    };
  if (date === today && !why.half && !why.holiday)
    return { title: "No arm has entered yet today", body: "The entry checks below say what each arm is waiting on." };
  return {
    title: `No arm entered on ${shortDay(date)}`,
    body: why.half
      ? "A half day: MEIC does not trade it. The records below run to the last session that closed."
      : why.holiday
        ? "The market was closed."
        : "Every check was refused or did not fill; the entry checks below say why.",
  };
}

export function BookCard({
  forest,
  lines,
  colours,
  none,
  before,
  onDay,
}: {
  forest: MeicForest;
  lines: ArmLine[];
  colours: Map<string, string>;
  none: { title: string; body: string };
  /** The session before this one, to open instead. */
  before: string | null;
  onDay: (day: string) => void;
}) {
  const t = boardSum(lines);
  const own = lines.filter((l) => !l.apart);
  const asItStands = forest.arms.some((a) => !lines.some((l) => l.arm === a.arm && l.apart));
  const order = new Map(own.map((l, i) => [l.arm, i]));
  const books = (asItStands ? forest.arms : forest.asEntered)
    .filter((a) => order.has(a.arm))
    .sort((a, b) => order.get(a.arm)! - order.get(b.arm)!);
  const others = forest.armSymbols.filter((s) => s !== forest.symbol);
  const done = asItStands ? forest.asEntered.filter((a) => order.has(a.arm) && !books.some((b) => b.arm === a.arm)).map((a) => a.arm) : [];
  if (t.entered === 0) {
    return (
      <Card title="Every arm's book" collapseKey="meic-arms-book" className="lv-12 ss-card" help={BOOK_HELP}>
        <div className="abd-none">
          <b>{none.title}</b>
          <p>{none.body}</p>
          {before !== null && (
            <button type="button" onClick={() => onDay(before)}>
              Open {dayLabel(before)}
            </button>
          )}
        </div>
      </Card>
    );
  }
  const onStops = t.expired + t.settled + t.early === 0;
  return (
    <Card
      title="Every arm's book"
      collapseKey="meic-arms-book"
      className="lv-12 ss-card"
      help={BOOK_HELP}
      warnings={
        <>
          <span className="chip">payoff at expiry</span>
          <span className="chip">{asItStands ? "book as it stands" : "book as entered"}</span>
          {others.length > 0 && (
            <WarnChip tone="plain" label={`${forest.symbol ?? ""} only`} title="One symbol a chart">
              <p>
                The chart draws the symbol with the most condors. The figures also count {others.join(" and ")}; pick a symbol to draw it.
              </p>
            </WarnChip>
          )}
        </>
      }
    >
      <div className="abd-book">
        <div>
          <Lead value={t.net === null ? DASH : <Cash v={t.net === "n/r" ? null : t.net} />} unit="net">
            {t.net === "n/r"
              ? "a condor's fees are not recorded"
              : t.net === null
                ? "nothing closed yet"
                : t.open > 0
                  ? `realized so far${onStops ? ", on stopped sides" : ""}`
                  : `${plural(t.arms, "arm")} entered, after every cost`}
          </Lead>
          <dl className="lt-sums mt-sums abd-sums">
            {(
              [
                ["Condors", fmtCount(t.entered)],
                ["Expired worthless", fmtCount(t.expired)],
                ["Settled in the money", fmtCount(t.settled)],
                ["Stopped", fmtCount(t.stopped)],
                t.early > 0 ? ["Closed early", fmtCount(t.early)] : null,
                ["Still open", fmtCount(t.open)],
                own.length > 1 ? ["Arms with no entry", `${fmtCount(own.length - t.arms)} of ${fmtCount(own.length)}`] : null,
              ] as Array<[string, string] | null>
            ).map((r) =>
              r === null ? null : (
                <div key={r[0]}>
                  <dt>{r[0]}</dt>
                  <dd>{r[1]}</dd>
                </div>
              ),
            )}
          </dl>
        </div>
        <div>
          <BookChart books={books} colours={colours} spot={forest.lastSpot} symbol={forest.symbol} done={done} />
        </div>
      </div>
      <Foot>
        <More to="/meic/forest">Forest</More>
        <More to="/meic/positions">Every position</More>
      </Foot>
    </Card>
  );
}

/* --- a line each --------------------------------------------------------------- */

const ARMS_HELP: CardHelpContent = {
  title: "A line for each arm",
  body: (
    <>
      <HelpSection title="This session">
        <p>
          The arm&apos;s realized net and how its condors ended: worthless at the close, settled in the money, stopped, or closed early. An
          arm holding condors with none closed has no net yet; one that entered nothing has none at all, and the commonest reason its checks
          were refused is under it.
        </p>
      </HelpSection>
      <HelpSection title="Last 10 sessions">
        <p>
          The same ten market days on every line, a bar for each day&apos;s net, up for a gain and down for a loss. A short dash is a day
          the arm closed nothing. A day with a condor whose fees are not recorded is n/r, and so are the days after it while more than one
          is. Point at a day for its net, or for why the arm entered nothing. Each strip is drawn on its own scale, so it compares an
          arm&apos;s days with each other, not arms.
        </p>
      </HelpSection>
      <HelpSection title="The record">
        <p>
          The net of every close since the date shown, on one bar scale for every arm but control and the past advisor arms. Sessions are
          the ones with a close, and per session is the net divided by them. The symbol and era pickers do not change it.
        </p>
      </HelpSection>
    </>
  ),
};

type BoardSort = Omit<SortState, "toggle">;

const SORTS: Record<string, (l: ArmLine) => number | string | null> = {
  arm: (l) => l.arm,
  today: (l) => {
    const v = sessionNet(l.session);
    return v === "n/r" ? null : v;
  },
  sessions: (l) => l.record?.sessions ?? null,
  net: (l) => l.record?.net ?? null,
  each: (l) => l.record?.perSession ?? null,
};

/** The table's order: control and the past advisor arms last whatever the sort, and where a column says
 *  nothing of an arm, the ones that entered first, then by record. */
export function boardOrder(lines: ArmLine[], by: BoardSort): ArmLine[] {
  const byRecord = [...lines].sort(
    (a, b) => Number(b.session !== null) - Number(a.session !== null) || (b.record?.net ?? -Infinity) - (a.record?.net ?? -Infinity) || 0,
  );
  const sorted = sortRows(byRecord, { ...by, toggle: () => undefined }, SORTS);
  return [...sorted.filter((l) => !l.apart), ...sorted.filter((l) => l.apart)];
}

const DASHES = [
  { net: "nothing", cls: "abd-dash", legend: "nothing closed that session" },
  { net: 0, cls: "abd-dash is-flat", legend: "closed at $0" },
  { net: "n/r", cls: "abd-dash is-nr", legend: "n/r, fees not recorded" },
] as const;

export function Strip({
  arm,
  days,
  why,
  initiallyOver = null,
}: {
  arm: string;
  days: StripDay[];
  why: DayReasons;
  /** Only seeds the day pointed at, for a test that renders on the server. */
  initiallyOver?: number | null;
}) {
  const [over, setOver] = useState<number | null>(initiallyOver);
  const box = useRef<HTMLSpanElement>(null);
  const shown = over !== null;
  // A touch leaves as the finger lifts, so a tapped day stays until the next tap somewhere else.
  useEffect(() => {
    if (!shown) return;
    const onDown = (e: PointerEvent) => {
      if (!(e.target instanceof Node) || box.current?.contains(e.target) !== true) setOver(null);
    };
    document.addEventListener("pointerdown", onDown);
    return () => document.removeEventListener("pointerdown", onDown);
  }, [shown]);
  const max = Math.max(...days.map((d) => (typeof d.net === "number" ? Math.abs(d.net) : 0)), 0.01);
  const words = (d: StripDay) =>
    typeof d.net === "number" ? fmtCash(d.net) : d.net === "n/r" ? "n/r" : (why(arm, d.date) ?? "nothing closed");
  const said = days.map((d) => `${shortDay(d.date)} ${words(d)}`).join(", ");
  const day = over === null ? undefined : days[over];
  return (
    <span className="abd-strip" ref={box} onPointerLeave={(e) => e.pointerType !== "touch" && setOver(null)}>
      <span className="abd-bars" role="img" aria-label={`${arm}, last ${plural(days.length, "session")}: ${said}`}>
        {days.map(({ date, net }, i) => (
          <span key={date} className={i === over ? "is-over" : undefined} onPointerEnter={() => setOver(i)}>
            {net === "n/r" ? (
              <i className="is-nr" />
            ) : net === "nothing" ? (
              <i className="is-gap" />
            ) : net === 0 ? (
              <i className="is-flat" />
            ) : (
              // A small day keeps a sliver, so it does not read as an empty one.
              <i className={net > 0 ? "is-up" : "is-down"} style={{ height: `${Math.max(4, (Math.abs(net) / max) * 50).toFixed(0)}%` }} />
            )}
          </span>
        ))}
      </span>
      {day !== undefined && (
        <span
          className="abd-tip"
          aria-hidden="true"
          // Opens toward the strip's middle, so neither end runs off a phone.
          style={
            over! < days.length / 2
              ? { left: `${((over! / days.length) * 100).toFixed(0)}%` }
              : { right: `${(((days.length - 1 - over!) / days.length) * 100).toFixed(0)}%` }
          }
        >
          <b>{dayLabel(day.date)}</b>
          <span>{typeof day.net === "number" ? <Cash v={day.net} /> : day.net === "n/r" ? "n/r, fees not recorded" : words(day)}</span>
        </span>
      )}
    </span>
  );
}

/** How a condor ended, in the colors and the order the other MEIC tabs use. */
const ENDS = [
  { key: "expired", cls: "is-worthless", word: "worthless", legend: "expired worthless" },
  { key: "settled", cls: "is-settled", word: "settled", legend: "settled in the money" },
  { key: "stopped", cls: "is-stopped", word: "stopped", legend: "stopped" },
  { key: "early", cls: "is-other", word: "closed early", legend: "closed early" },
  { key: "open", cls: "abd-open", word: "open", legend: "still open" },
] as const;

function SessionCells({ l }: { l: ArmLine }) {
  const s = l.session;
  if (s === null) {
    const why = l.checks === null ? null : mainReason(l.checks);
    return (
      <>
        <td className="abd-today">{DASH}</td>
        <td className="abd-ended">
          <span className="abd-idle">no entry</span>
          {why !== null && <small title={reasonWords(why)}>{reasonShort(why)}</small>}
        </td>
      </>
    );
  }
  const net = sessionNet(s);
  const ends = [...ENDS.map((e) => ({ n: s[e.key], cls: e.cls, word: e.word }))].filter((e) => e.n > 0);
  const said = ends.map((e) => `${fmtCount(e.n)} ${e.word}`).join(", ");
  return (
    <>
      <td className="abd-today">{net === null ? <span className="abd-idle">none closed</span> : net === "n/r" ? NR : <Cash v={net} />}</td>
      <td className="abd-ended">
        <div>
          <b>{fmtCount(s.entered)}</b>
          <span className="mt-stack" role="img" aria-label={said} title={said}>
            {ends.map((e) => (
              <i key={e.word} className={e.cls} style={{ flexGrow: e.n }} />
            ))}
          </span>
          <small aria-hidden="true">{said}</small>
        </div>
      </td>
    </>
  );
}

export function ArmsTable({
  lines,
  colours,
  perf,
  href,
  why = () => null,
}: {
  lines: ArmLine[];
  colours: Map<string, string>;
  perf: ArmPerf;
  href: (arm: string) => string;
  why?: DayReasons;
}) {
  const [picked, setPicked] = useState<BoardSort | null>(null);
  // With nothing entered, the session says nothing of any arm: the record orders them.
  const by: BoardSort = picked ?? { key: lines.some((l) => l.session !== null && !l.apart) ? "today" : "net", dir: "desc" };
  const sort: SortState = { ...by, toggle: (key) => setPicked({ key, dir: by.key === key && by.dir === "desc" ? "asc" : "desc" }) };
  const rows = boardOrder(lines, by);
  const max = Math.max(...lines.filter((l) => !l.apart).map((l) => Math.abs(l.record?.net ?? 0)), 1);
  const since = perf.status === "ok" ? (perf.from === null ? "All time" : `Since ${shortDay(perf.from)}`) : "Record";
  const legend: Array<[string, string]> = [
    ...ENDS.filter((e) => lines.some((l) => l.session !== null && l.session[e.key] > 0)).map((e): [string, string] => [e.cls, e.legend]),
    ...DASHES.filter((d) => lines.some((l) => l.strip.some((s) => s.net === d.net))).map((d): [string, string] => [d.cls, d.legend]),
  ];
  return (
    <Card
      title="Every arm"
      collapseKey="meic-arms-table"
      className="lv-12 ss-card"
      help={ARMS_HELP}
      warnings={
        perf.status === "failed" ? (
          <WarnChip label="records not read" title="The arms' records did not load">
            <p>This session&apos;s figures are right. The strips and the records come back when the performance read does.</p>
          </WarnChip>
        ) : undefined
      }
    >
      <table className="abd-table">
        <colgroup>
          {Array.from({ length: 9 }, (_, i) => (
            <col key={i} />
          ))}
        </colgroup>
        <thead>
          <tr className="abd-groups">
            <td />
            <th scope="colgroup" colSpan={2}>
              <span>This session</span>
            </th>
            <td />
            <th scope="colgroup" colSpan={4}>
              <span>{since}, every symbol</span>
            </th>
          </tr>
          <tr>
            <SortTh label="Arm" k="arm" sort={sort} />
            <SortTh label="Net" k="today" sort={sort} />
            <th scope="col" className="abd-ended">
              Condors
            </th>
            <th scope="col" className="abd-days">
              Last 10 sessions
            </th>
            <SortTh label="Sessions" k="sessions" sort={sort} className="abd-wide" />
            <th aria-hidden="true" className="abd-wide" />
            <SortTh label="Net" k="net" sort={sort} />
            <SortTh label="Per session" k="each" sort={sort} />
            <th aria-hidden="true" className="abd-wide" />
          </tr>
        </thead>
        <tbody>
          {rows.map((l) => {
            const r = l.record;
            const wait = perf.status === "loading" ? <span className="muted">…</span> : DASH;
            return (
              <tr
                key={l.arm}
                className={[l.apart ? "is-apart" : "", l.session === null ? "is-idle" : ""].filter(Boolean).join(" ") || undefined}
              >
                <th scope="row">
                  <i style={{ background: colours.get(l.arm) }} />
                  <Link to={href(l.arm)}>{l.arm}</Link>
                  {l.apart && <small className="abd-narrow">set apart</small>}
                </th>
                <SessionCells l={l} />
                <td className="abd-days">{l.strip.length > 0 ? <Strip arm={l.arm} days={l.strip} why={why} /> : wait}</td>
                <td className="abd-sessions">
                  {r === null ? (
                    <>
                      <span className="abd-wide">{wait}</span>
                      <span className="abd-word">
                        {perf.status === "loading"
                          ? "reading its record"
                          : perf.status === "failed"
                            ? "record not read"
                            : "no close on record"}
                      </span>
                    </>
                  ) : (
                    <>
                      <span className="abd-word">{since.charAt(0).toLowerCase() + since.slice(1)}, </span>
                      {fmtCount(r.sessions)}
                      <span className="abd-word"> {r.sessions === 1 ? "session" : "sessions"}</span>
                    </>
                  )}
                </td>
                <td className="abd-wide">
                  {l.apart ? <span className="chip">set apart, own scale</span> : <ZeroBar v={r?.net ?? null} max={max} />}
                </td>
                <td className="abd-net">{r === null ? wait : <Cash v={r.net} />}</td>
                <td className="abd-each">{r === null ? wait : <Cash v={r.perSession} />}</td>
                <td className="abd-wide" aria-hidden="true">
                  ›
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <ul className="mt-legend abd-legend">
        {legend.map(([cls, word]) => (
          <li key={word}>
            <i className={cls} />
            {word}
          </li>
        ))}
        {lines.some((l) => l.strip.length > 0) && <li>each strip on its own scale</li>}
      </ul>
      <Foot>
        <More to="/meic/performance">Performance</More>
        <More to="/meic/changes">Changes</More>
      </Foot>
    </Card>
  );
}

/* --- the entry checks ------------------------------------------------------------ */

/** What each color of the bar holds. The main refusal beside it names the rule itself. */
const GROUP: Record<string, string> = {
  window_blocked: "no-entry day or at a limit",
  cadence_blocked: "too soon after its last entry",
  sign_rule_blocked: "a strike already held",
  gate_blocked: "credit, delta or another gate",
  duplicate_blocked: "same structure already held",
  no_candidate: "no candidate cleared every gate",
};
const groupOf = (key: string) => GROUP[key] ?? plain(key);
const groupClass = (key: string) => (key in GROUP ? `abd-r-${key}` : "abd-r-other");

const CHECKS_HELP: CardHelpContent = {
  title: "Why the rest were refused",
  body: (
    <>
      <HelpSection title="A check">
        <p>
          Each time the loop runs, every arm is asked whether it may enter. Only the checks inside an arm&apos;s own entry times count here.
          Filled is how many of them became a condor.
        </p>
      </HelpSection>
      <HelpSection title="The reasons">
        <p>
          The bar is every refusal, grouped by the kind of rule. The main refusal is the one rule that refused most often, and the share is
          its part of them all.
        </p>
      </HelpSection>
      <HelpSection title="Not filled">
        <p>An entry that cleared every rule and did not fill was refused by none of them, so it is in neither the bar nor the share.</p>
      </HelpSection>
    </>
  ),
};

export function ChecksCard({ lines }: { lines: ArmLine[] }) {
  const rows = lines.flatMap((l) => (l.checks === null ? [] : [{ arm: l.arm, c: l.checks }]));
  const only = oneReason(rows.map((r) => r.c));
  const most = Math.max(...rows.map((r) => r.c.checks), 0);
  const upTo = `${rows.every((r) => r.c.checks === most) ? "" : "up to "}${plural(most, "check")} an arm`;
  const keys = [...new Set(rows.flatMap((r) => r.c.parts.map((p) => p.key)))].sort((a, b) => {
    const order = Object.keys(GROUP);
    return (order.indexOf(a) + 1 || 99) - (order.indexOf(b) + 1 || 99);
  });
  return (
    <Card title="Entry checks" collapseKey="meic-arms-checks" className="lv-12 ss-card" help={CHECKS_HELP}>
      {rows.length === 0 ? (
        <p className="muted">no entry check is recorded for this session</p>
      ) : only !== null && rows.length > 1 ? (
        <div className="abd-none is-small">
          <b>Every check was refused for the same reason</b>
          <p>
            {only === "half_day_no_entries"
              ? `A half day: MEIC takes no entries on it. The loop still ran, ${upTo}.`
              : most === 0
                ? "No arm was checked inside its entry times."
                : `Inside their entry times, ${upTo}, each refused: ${reasonWords(only)}.`}
          </p>
        </div>
      ) : (
        <>
          <table className="abd-checks">
            <thead>
              <tr>
                <th scope="col">Arm</th>
                <th scope="col">Filled</th>
                <th scope="col">Why the rest were refused</th>
                <th scope="col">Main refusal</th>
                <th scope="col">Share</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(({ arm, c }) => {
                const said = c.parts.map((p) => `${fmtCount(p.n)} ${groupOf(p.key)}`).join(", ");
                const why = mainReason(c);
                return (
                  <tr key={arm}>
                    <th scope="row">{arm}</th>
                    <td title={c.unfilled > 0 ? `${fmtCount(c.unfilled)} more cleared every rule and did not fill` : undefined}>
                      <b>{fmtCount(c.fills)}</b> of {fmtCount(c.checks)}
                    </td>
                    <td className="abd-why">
                      {c.parts.length > 0 ? (
                        <span className="mt-stack" role="img" aria-label={said} title={said}>
                          {c.parts.map((p) => (
                            <i key={p.key} className={groupClass(p.key)} style={{ flexGrow: p.n }} />
                          ))}
                        </span>
                      ) : null}
                    </td>
                    <td className="abd-main">{why === null ? "none refused" : reasonWords(why)}</td>
                    <td className="abd-share">{c.top === null ? "–" : `${Math.round(c.top.share * 100)}%`}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <ul className="mt-legend abd-legend">
            {keys.map((k) => (
              <li key={k}>
                <i className={groupClass(k)} />
                {groupOf(k)}
              </li>
            ))}
          </ul>
        </>
      )}
      <Foot>
        <More to="/meic/attempts">Attempts</More>
      </Foot>
    </Card>
  );
}

/* --- the tab ------------------------------------------------------------------------ */

type ArmsTabProps = MeicHeadProps & { scope: MeicScope; attemptsScope: AttemptsScope };

/** The arms tab: an old `?arm=` link goes to that arm's page before anything is read. */
export function MeicArmsTab(p: ArmsTabProps) {
  const [params] = useSearchParams();
  const target = armParamTarget(params, meicArmHref);
  return target !== null ? <Navigate to={target} replace /> : <Board {...p} />;
}

/** The forest on the arms' own symbol. The read draws the one with the most condors, control's among them.
 *  Where that is not the arms' own, it is read again on theirs; the second read has the first's key while
 *  the two agree. */
export function useArmsForest(mode: TradingMode, scope: MeicScope) {
  const whole = useMeicForest(mode, scope, null);
  const theirs = whole.data?.armSymbols[0] ?? null;
  return useMeicForest(mode, scope, theirs === whole.data?.symbol ? null : theirs);
}

function Board(p: ArmsTabProps) {
  const { mode, scope } = p;
  const { search } = useLocation();
  const forest = useArmsForest(mode, scope);
  const attempts = useAttempts("meic", mode, scope.day, p.attemptsScope);
  const perfRead = useModulePerformance("meic", "current", mode);
  const market = useMarketHolidays();
  const today = etToday();
  const perf = perfStatus(perfRead);
  const f = forest.data;
  const date = scope.day ?? attempts.data?.tradeDate ?? f?.tradeDate ?? null;
  const marks = perf.status === "ok" ? perf.groups.flatMap((g) => g.calendar ?? []) : [];
  const holidays = new Set([...marks.filter((d) => d.holiday === true).map((d) => d.date), ...(market.data?.holidays ?? [])]);
  const half =
    date !== null && (marks.some((d) => d.date === date && d.early_close === true) || (market.data?.earlyCloses ?? []).includes(date));
  const from = perf.status === "ok" ? perf.from : null;
  const strip = date === null ? [] : marketDaysTo(date, holidays, from);
  const dayChecks = useMeicAttemptDays(mode, strip[0] ?? null, strip.at(-1) ?? null);
  const why = useMemo(() => dayReasons(dayChecks.data), [dayChecks.data]);
  const lines = useMemo(
    () => armLines(f?.session ?? [], attempts.data?.arms ?? [], perf, strip, scope.day, scope.profile === null ? [] : [scope.profile]),
    // The perf and holiday values are built afresh each render from these reads.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [f, attempts.data, perfRead.data, perfRead.isError, perfRead.isPlaceholderData, market.data, date, scope.day, scope.profile],
  );
  const colours = lineColours(lines);
  const ranked = boardOrder(lines, { key: "today", dir: "desc" });
  const failed = [forest, attempts].find((q) => q.isError && q.data === undefined);
  const before = date === null ? null : (p.sessions.find((d) => d < date) ?? null);
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout">
      <Section concept="stand" tag={null} question="Which session is this?">
        <HeadCard
          p={p}
          apart={lines.some((l) => l.apart)}
          stale={[forest, attempts, perfRead].some((q) => q.isError && q.data !== undefined)}
        />
      </Section>
      {failed !== undefined ? (
        <p className="ts-empty">the ledger could not be read: {failed.error instanceof Error ? failed.error.message : "unknown error"}</p>
      ) : f === undefined || attempts.data === undefined ? (
        <CardWait shape="page" />
      ) : lines.length === 0 ? (
        <p className="ts-empty">no arm entered or checked an entry on this session</p>
      ) : (
        <>
          <Section concept="dir" tag={null} question="What does every arm's book pay?">
            <BookCard
              forest={f}
              lines={ranked}
              colours={colours}
              none={noEntryWords(
                date,
                today,
                { half, holiday: date !== null && holidays.has(date) },
                lines.filter((l) => l.apart && l.session !== null).map((l) => l.arm),
              )}
              before={before}
              onDay={p.onDay}
            />
          </Section>
          <Section concept="stand" tag={null} question="How is each arm doing?">
            <ArmsTable key={mode} lines={lines} colours={colours} perf={perf} href={(arm) => `${meicArmHref(arm)}${search}`} why={why} />
          </Section>
          <Section concept="hist" tag={null} question="Why did they not enter more?">
            <ChecksCard lines={ranked} />
          </Section>
        </>
      )}
    </div>
  );
}

/**
 * MEIC's arms tab: every arm on one page. The books' payoffs drawn together, a line for each arm (this
 * session beside its record since the evidence window opened), and why the checks that did not enter were
 * refused. A line opens the arm's page.
 *
 * Three reads other tabs already make: the forest and the attempts, under the page's scope, and the
 * performance read, which takes the mode only, so a record is every symbol's whatever is picked above.
 * Control and the past advisor arms (`meicSetApartGroup`) keep a line, in no sum and on no shared scale.
 */
import { useMemo, useState } from "react";
import { Link, Navigate, useLocation, useSearchParams } from "react-router-dom";
import type { ModulePerformanceResult } from "@console/shared";
import { armParamTarget } from "../../components/armpage/ModuleArmPage";
import { useAttempts, type AttemptsScope } from "../../components/Attempts";
import { OUTCOME_REASON_OF } from "../../components/chart/tokens";
import { CardWait } from "../../components/CardWait";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Card, SortTh, sortRows, type SortState } from "../../components/DataTable";
import { ModeToggle } from "../../components/ModeToggle";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { useMarketHolidays, useModulePerformance } from "../../lib/api";
import { etToday } from "../../lib/etTime";
import { fmtCash, fmtCount, fmtDollarsShort, plural } from "../../lib/format";
import {
  armLines,
  boardSum,
  labelAtTop,
  marketDaysTo,
  oneReason,
  payoffWindow,
  sessionNet,
  type ArmLine,
  type ArmPerf,
  type StripDay,
} from "../../lib/meicArms";
import { Lead } from "../Live/PortfolioCards";
import { meicArmHref } from "./MeicArmPage";
import { useMeicForest, type ForestArm, type MeicForest } from "./MeicForestCard";
import type { MeicScope } from "./MeicTables";
import { Cash, Foot, IntegrityChip, More, SessionStep, ZeroBar, dayLabel, plain, type MeicHeadProps } from "./SummarySlide";

const NR = <span className="muted">n/r</span>;
const DASH = <span className="muted">–</span>;

const shortDay = (iso: string) => dayLabel(iso).replace(/^\w+, /, "");

/** The arms' line colors: none of them the green or red that means a gain or a loss. */
const LINES = Array.from({ length: 7 }, (_, i) => `var(--arm-${i + 1})`);

/** Each arm's color, by its place among the arms' own names: a new sort never moves one. */
export function lineColours(lines: ArmLine[]): Map<string, string> {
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

function HeadCard({ p, apart, stale }: { p: MeicHeadProps; apart: boolean; stale: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <Card
      title="MEIC"
      collapseKey="meic-arms-head"
      className="is-head lv-12 mt-head"
      help={HEAD_HELP}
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

const axisMoney = (v: number) => (v === 0 ? "$0" : `${v < 0 ? "-" : "+"}${fmtDollarsShort(v).replace(/\.0(?=K)/, "")}`);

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
  const [lo, hi] = [prices[w.from]!, prices[w.to]!];
  const x = (v: number) => ((v - lo) / (hi - lo)) * 100;
  const y = (v: number) => ((w.top - v) / (w.top - w.bottom)) * 100;
  const pc = (v: number) => `${v.toFixed(2)}%`;
  const at = spot !== null && spot >= lo && spot <= hi ? x(spot) : null;
  const late = at !== null && at > 70;
  const lifted =
    at !== null &&
    labelAtTop(
      prices,
      drawn.map((b) => b.pnl),
      w,
      spot!,
      late,
    );
  const price = (v: number) => v.toLocaleString("en-US", { maximumFractionDigits: 2 });
  return (
    <>
      <div
        className="abd-chart"
        role="img"
        aria-label={`${symbol ?? ""} payoff at expiry from ${price(lo)} to ${price(hi)}, ${plural(drawn.length, "arm")}: ${drawn
          .map((b) => `${b.arm} ${fmtCash(Math.min(...b.pnl))} to ${fmtCash(Math.max(...b.pnl))}`)
          .join(", ")}`}
      >
        <div className="abd-plot">
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            {w.dollars.map((t) => (
              <line
                key={t}
                x1={0}
                x2={100}
                y1={y(t)}
                y2={y(t)}
                className={t === 0 ? "abd-zero" : "abd-grid"}
                vectorEffect="non-scaling-stroke"
              />
            ))}
            {drawn.map((b) => (
              <polyline
                key={b.arm}
                points={b.pnl
                  .slice(w.from, w.to + 1)
                  .map((v, i) => `${x(prices[w.from + i]!).toFixed(2)},${y(v).toFixed(2)}`)
                  .join(" ")}
                fill="none"
                stroke={colours.get(b.arm)}
                strokeWidth={1.75}
                strokeLinejoin="round"
                vectorEffect="non-scaling-stroke"
              />
            ))}
          </svg>
          {w.dollars.map((t) => (
            <span key={t} className="abd-y" style={{ top: pc(y(t)) }}>
              {axisMoney(t)}
            </span>
          ))}
          {w.strikes.map((t) => (
            <span key={t} className="abd-x" style={{ left: pc(x(t)) }}>
              {price(t)}
            </span>
          ))}
          {at !== null && (
            <span
              className={["abd-spot", late ? "is-late" : "", lifted ? "is-lifted" : ""].filter(Boolean).join(" ")}
              style={{ left: pc(at) }}
            >
              <b>
                {symbol} {price(spot!)}
              </b>
            </span>
          )}
        </div>
      </div>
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
          arm holding condors with none closed has no net yet; one that entered nothing has none at all.
        </p>
      </HelpSection>
      <HelpSection title="Last 10 sessions">
        <p>
          The same ten market days on every line, a bar for each day&apos;s net, up for a gain and down for a loss. A short dash is a day
          the arm closed nothing. A day with a condor whose fees are not recorded is n/r, and so are the days after it while more than one
          is. Each strip is drawn on its own scale, so it compares an arm&apos;s days with each other, not arms.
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

function Strip({ arm, days }: { arm: string; days: StripDay[] }) {
  const max = Math.max(...days.map((d) => (typeof d.net === "number" ? Math.abs(d.net) : 0)), 0.01);
  const said = days
    .map((d) => `${shortDay(d.date)} ${typeof d.net === "number" ? fmtCash(d.net) : d.net === "n/r" ? "n/r" : "nothing closed"}`)
    .join(", ");
  return (
    <span className="abd-strip" role="img" aria-label={`${arm}, last ${plural(days.length, "session")}: ${said}`} title={said}>
      {days.map(({ date, net }) => (
        <span key={date}>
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
    return (
      <>
        <td className="abd-today">{DASH}</td>
        <td className="abd-ended">
          <span className="abd-idle">no entry</span>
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
}: {
  lines: ArmLine[];
  colours: Map<string, string>;
  perf: ArmPerf;
  href: (arm: string) => string;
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
                <td className="abd-days">{l.strip.length > 0 ? <Strip arm={l.arm} days={l.strip} /> : wait}</td>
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

/** A refusal in the few words a table has room for; the card's help gives the whole of each. */
const REASON: Record<string, string> = {
  window_blocked: "outside its entry times",
  cadence_blocked: "too soon after its last entry",
  sign_rule_blocked: "sign rule or strike held",
  gate_blocked: "an entry gate or a wait",
  duplicate_blocked: "same structure already held",
  no_candidate: "no candidate it could enter",
};
const reasonOf = (key: string) => REASON[key] ?? plain(key);
const reasonClass = (key: string) => (key in REASON ? `abd-r-${key}` : "abd-r-other");

const CHECKS_HELP: CardHelpContent = {
  title: "Why the rest were refused",
  body: (
    <>
      <HelpSection title="A check">
        <p>
          Each time the loop runs, every arm is asked whether it may enter. Filled is how many of those checks became a condor. The bar is
          every refusal by its reason, and the share is the commonest one&apos;s part of them.
        </p>
      </HelpSection>
      <HelpSection title="The reasons">
        {Object.entries(REASON).map(([k, short]) => (
          <p key={k}>
            <strong>{short}</strong>: {OUTCOME_REASON_OF[k]}
          </p>
        ))}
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
  const even = rows.every((r) => r.c.checks === most);
  const keys = [...new Set(rows.flatMap((r) => r.c.parts.map((p) => p.key)))].sort((a, b) => {
    const order = Object.keys(REASON);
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
            {even ? "" : "Up to "}
            {plural(most, "check")} an arm, each {OUTCOME_REASON_OF[only] ?? reasonOf(only)}.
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
                const said = c.parts.map((p) => `${fmtCount(p.n)} ${reasonOf(p.key)}`).join(", ");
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
                            <i key={p.key} className={reasonClass(p.key)} style={{ flexGrow: p.n }} />
                          ))}
                        </span>
                      ) : null}
                    </td>
                    <td className="abd-main">{c.top === null ? "none refused" : reasonOf(c.top.key)}</td>
                    <td className="abd-share">{c.top === null ? "–" : `${Math.round(c.top.share * 100)}%`}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <ul className="mt-legend abd-legend">
            {keys.map((k) => (
              <li key={k}>
                <i className={reasonClass(k)} />
                {reasonOf(k)}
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

function Board(p: ArmsTabProps) {
  const { mode, scope } = p;
  const { search } = useLocation();
  // The read draws the symbol with the most condors, control's among them. Where that is not the arms'
  // own, it is read again on theirs; the second read has the first's key while the two agree.
  const whole = useMeicForest(mode, scope, null);
  const theirs = whole.data?.armSymbols[0] ?? null;
  const forest = useMeicForest(mode, scope, theirs === whole.data?.symbol ? null : theirs);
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
  const lines = useMemo(
    () =>
      armLines(
        f?.session ?? [],
        attempts.data?.arms ?? [],
        perf,
        date === null ? [] : marketDaysTo(date, holidays, from),
        scope.day,
        scope.profile === null ? [] : [scope.profile],
      ),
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
            <ArmsTable key={mode} lines={lines} colours={colours} perf={perf} href={(arm) => `${meicArmHref(arm)}${search}`} />
          </Section>
          <Section concept="hist" tag={null} question="Why did they not enter more?">
            <ChecksCard lines={ranked} />
          </Section>
        </>
      )}
    </div>
  );
}

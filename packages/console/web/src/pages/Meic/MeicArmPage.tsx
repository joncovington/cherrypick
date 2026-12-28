/**
 * One MEIC arm's page (`/meic/arm/<name>`): what it has made beside the arm its settings read it against,
 * whether that gap can be read yet, whether it trades as its backtest did, what moved its money, what it did
 * last and what is coming. Every other tab holds the rest and is linked with this arm picked.
 *
 * It works out no figure of its own: each card reads what the tab it links to reads, over the symbol and era
 * picked. An arm that has not begun shows what it will test instead.
 */
import { useMemo, useState, type CSSProperties, type PointerEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type {
  ArmBacktestReading,
  AttributionArmResult,
  MeicChange,
  MeicChanges,
  MeicGuideArm,
  MeicOpenBook,
  MeicRecord,
  MeicReport,
  MeicSessionRow,
  RegimeCutsPayload,
  SessionDay,
  SessionsAhead,
} from "@console/shared";
import { useAttempts, type AttemptsPayload } from "../../components/Attempts";
import { CardWait } from "../../components/CardWait";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { calendarWeeks } from "../../components/performance/SessionCalendar";
import { fmtUsd } from "../../components/summary/kit";
import { useArmAttribution, useArmReading, useMarketHolidays, useRegimeCuts, useSessionsAhead } from "../../lib/api";
import { etTimeOfDay, etToday } from "../../lib/etTime";
import { fmtCount } from "../../lib/format";
import { aheadOf, aheadWords, moneySteps, pairOf, type PairDay } from "../../lib/meicArmPage";
import { MANY_SETTINGS, axisOf, progressOf, readingOf } from "../../lib/meicChanges";
import { changesOn, pathFacts, pathOf, tickWord, ticksOf } from "../../lib/meicRecord";
import { armCuts, armNeeds } from "../../lib/meicRegime";
import { addSessions, marketDay } from "../../lib/meicSessions";
import { scopedSessionDays } from "../../lib/sessionDays";
import { Lead } from "../Live/PortfolioCards";
import { lineColours } from "./MeicArms";
import { LANE, reasonRows } from "./MeicAttempts";
import { GapBar, Unscored, toneChip, useMeicChanges } from "./MeicChanges";
import { ENDING_NAME } from "./MeicClosedTrades";
import { useMeicGuide } from "./MeicHelp";
import { useMeicOpen } from "./MeicPositions";
import { AxisWords, EVERY, Facts, RecordHead, Whose, answered, armName, count, shortDay, useRecord, why } from "./MeicRecord";
import { DayCell, Two, WEEKDAYS, addDays, useSessions, type OpenDay } from "./MeicSessions";
import type { MeicScope } from "./MeicTables";
import { Cash, Foot, More, condors, useMeicHref, type MeicHeadProps } from "./SummarySlide";

const NONE = <span className="muted">–</span>;
const NR = <span className="muted">n/r</span>;
const OTHER = "var(--text-dim)";
const plainDay = (iso: string) => shortDay(iso).replace(/, \d{4}$/, "");
const monthOf = (iso: string) =>
  new Date(`${iso.slice(0, 10)}T12:00:00Z`).toLocaleDateString("en-US", { month: "short", year: "numeric", timeZone: "UTC" });
const share = (n: number, of: number) => (of === 0 ? "–" : `${((n / of) * 100).toFixed(0)}%`);

/** A read that a card waits on: its answer, or why there is none. */
interface Got<T> {
  data: T | undefined;
  failed: string | null;
}
const got = <T,>(q: { data?: T; isError: boolean; error: unknown; isPlaceholderData?: boolean }): Got<T> => {
  const data = q.isPlaceholderData === true ? undefined : q.data;
  return { data, failed: q.isError && data === undefined ? why(q.error) : null };
};

function Waiting({ failed, rows = 6 }: { failed: string | null; rows?: number }) {
  return failed === null ? <CardWait rows={rows} /> : <p className="ts-empty">it could not be read: {failed}</p>;
}

/* --- a chart of nets --------------------------------------------------------------------- */

/** Moving along a chart: the point under the pointer, and the handlers that find it. */
function useAlong(n: number) {
  const [over, setOver] = useState<number | null>(null);
  const move = (e: PointerEvent<HTMLElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    if (box.width > 0) setOver(Math.max(0, Math.min(n - 1, Math.round(((e.clientX - box.left) / box.width) * (n - 1)))));
  };
  return {
    at: Math.min(over ?? n - 1, n - 1),
    hold: {
      onPointerMove: move,
      onPointerDown: move,
      onPointerLeave: (e: PointerEvent<HTMLElement>) => {
        if (e.pointerType === "mouse") setOver(null);
      },
    },
  };
}

interface Line {
  values: ReadonlyArray<number | null>;
  colour: string;
  dashed?: boolean;
}

function NetPlot({
  n,
  at,
  hold,
  label,
  lines,
  band = null,
  dot = null,
  marks = null,
  words,
}: {
  n: number;
  at: number;
  hold: ReturnType<typeof useAlong>["hold"];
  label: string;
  lines: Line[];
  band?: Array<[low: number, high: number]> | null;
  /** The line's own figure under the pointer. */
  dot?: { v: number; colour: string } | null;
  marks?: ((x: (i: number) => number) => ReactNode) | null;
  /** Named points under the chart. */
  words: Array<{ i: number; word: string }>;
}) {
  const all = [...lines.flatMap((l) => l.values.filter((v) => v !== null)), ...(band ?? []).flat()];
  const ticks = ticksOf(Math.min(...all), Math.max(...all));
  const [lo, hi] = [ticks[0]!, ticks.at(-1)!];
  const x = (i: number) => (n === 1 ? 50 : (i / (n - 1)) * 100);
  const y = (v: number) => ((hi - v) / (hi - lo)) * 100;
  const dots = (vs: ReadonlyArray<number | null>) =>
    vs.flatMap((v, i) => (v === null ? [] : [`${x(i).toFixed(2)},${y(v).toFixed(2)}`])).join(" ");
  const edge =
    band === null
      ? ""
      : `${dots(band.map((b) => b[1]))} ${dots(band.map((b) => b[0]))
          .split(" ")
          .reverse()
          .join(" ")}`;
  // From the last one back, so the end is always named and none runs into the next on a phone.
  const kept = words.reduceRight<typeof words>((out, w) => (out[0] === undefined || x(out[0].i) - x(w.i) > 18 ? [w, ...out] : out), []);
  return (
    <>
      <div className="rc-plot">
        <div className="rc-y" aria-hidden="true">
          {ticks.map((t) => (
            <span key={t} style={{ top: `${y(t)}%` }}>
              {tickWord(t)}
            </span>
          ))}
        </div>
        <div className="rc-area ap-area" role="img" aria-label={label} {...hold}>
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            {ticks.map((t) => (
              <line key={t} className={t === 0 ? "is-zero" : undefined} x1="0" x2="100" y1={y(t)} y2={y(t)} />
            ))}
            {band !== null && <polygon points={edge} />}
            {lines.map((l) => (
              <polyline
                key={l.colour}
                points={dots(l.values)}
                className={l.dashed === true ? "is-dashed" : undefined}
                style={{ stroke: l.colour }}
              />
            ))}
          </svg>
          {marks?.(x)}
          <i className="rc-cursor" style={{ left: `${x(at)}%` }} />
          {dot !== null && <i className="rc-dot" style={{ left: `${x(at)}%`, top: `${y(dot.v)}%`, background: dot.colour }} />}
        </div>
      </div>
      <div className="rc-x ap-x" aria-hidden="true">
        {kept.map((w) => (
          <span key={w.i} style={{ left: `${x(w.i)}%` }} className={n > 1 && x(w.i) < 4 ? "is-first" : x(w.i) > 95 ? "is-last" : undefined}>
            {w.word}
          </span>
        ))}
      </div>
    </>
  );
}

/* --- its record ----------------------------------------------------------------------------- */

const RECORD_HELP: CardHelpContent = {
  title: "Its record",
  body: (
    <>
      <HelpSection title="The figures">
        <p>
          Every closed condor of this arm in the ledger, symbol and era picked above. Fees are trading and settlement fees together.
          Slippage is already in the figure before them.
        </p>
      </HelpSection>
      <HelpSection title="The other line">
        <p>
          The arm its settings read it against, from this arm&apos;s first session. It is left out where that arm sold more than five times
          as many condors, since its total would only flatten this one. The gap per condor below is the fair comparison.
        </p>
      </HelpSection>
      <HelpSection title="Furthest below its high">
        <p>The most the net so far has fallen from its best point.</p>
      </HelpSection>
    </>
  ),
};

function RecordChart({
  days,
  name,
  against,
  colour,
  changes,
}: {
  days: PairDay[];
  name: string;
  against: string | null;
  colour: string;
  changes: MeicRecord["own"]["changes"];
}) {
  const { at, hold } = useAlong(days.length);
  const now = days[at]!;
  const marks = changesOn(days, changes);
  const months = days.flatMap((d, i) =>
    i === 0 || d.date.slice(0, 7) !== days[i - 1]!.date.slice(0, 7) ? [{ i, word: plainDay(d.date) }] : [],
  );
  const end = days.length - 1;
  const words =
    months.length > 2
      ? months
      : days
          .map((d, i) => ({ i, word: plainDay(d.date) }))
          .filter((w) => w.i % Math.ceil(days.length / 4) === 0 && (w.i === 0 || end - w.i > end / 8));
  const here = marks.find((m) => m.i === at);
  return (
    <div>
      <p className="at-read rc-read">
        <b>{shortDay(now.date)}</b>
        <span>
          {armName(name)}{" "}
          <b>
            <Cash v={now.own} />
          </b>
        </span>
        {against !== null && now.other !== null && (
          <span>
            {armName(against)}{" "}
            <b>
              <Cash v={now.other} />
            </b>
          </span>
        )}
        {here !== undefined && <span>{here.all}</span>}
      </p>
      <NetPlot
        n={days.length}
        at={at}
        hold={hold}
        label={`${armName(name)}: net so far ${fmtUsd(days[end]!.own)} after ${count(days.length, "session")}${against !== null && days[end]!.other !== null ? `, beside ${armName(against)} at ${fmtUsd(days[end]!.other!)}` : ""}`}
        lines={[
          ...(against === null ? [] : [{ values: days.map((d) => d.other), colour: OTHER }]),
          { values: days.map((d) => d.own), colour },
        ]}
        dot={{ v: now.own, colour }}
        marks={(x) =>
          marks.map((m, k) => (
            <span
              key={m.i}
              className={`rc-change ${x(m.i) > 50 ? "is-left" : ""}`}
              style={{ left: `${x(m.i)}%`, "--rc-up": k % 4 } as CSSProperties}
              title={`${shortDay(m.date)}, ${m.all}`}
            >
              <small>
                {plainDay(m.date)}, {m.words}
              </small>
            </span>
          ))
        }
        words={words.some((w) => w.i === end) || end === 0 ? words : [...words, { i: end, word: plainDay(days[end]!.date) }]}
      />
      <ul className="mt-legend rc-legend">
        <li>
          <i style={{ background: colour }} />
          {armName(name)}
        </li>
        {against !== null && (
          <li>
            <i style={{ background: OTHER }} />
            {armName(against)}, the arm it is read against
          </li>
        )}
        {marks.length > 0 && (
          <li>
            <i className="rc-dash" />a rule changed
          </li>
        )}
      </ul>
    </div>
  );
}

const LEFT: Record<"none" | "fees" | "size", [label: string, words: string]> = {
  none: [
    "closed nothing in these sessions",
    "It closed no condor between this arm's first session and its last, in the symbol and era picked.",
  ],
  fees: ["has fees missing", "One of its condors has no fees recorded, so its net cannot be added up."],
  size: ["too large to draw", "It sold more than five times as many condors, so its total would flatten this arm's line."],
};

export function RecordCard({
  x,
  name,
  against,
  other,
  colour,
  onArm,
}: {
  x: MeicRecord;
  name: string;
  /** The arm it is read against, or null where there is none. */
  against: string | null;
  /** That arm's sessions; undefined while they load, null where they could not be read. */
  other: MeicSessionRow[] | null | undefined;
  colour: string;
  onArm: () => void;
}) {
  const { own } = x;
  const path = pathOf(own.days);
  const facts = path.length === own.days.length ? pathFacts(path) : null;
  const pair = pairOf(own.days, against === null || other === undefined || other === null ? null : other);
  const drawn = against !== null && pair.left === null && pair.days.some((d) => d.other !== null);
  return (
    <Card
      title="Its record"
      collapseKey="meic-arm-record"
      className="lv-12 ss-card"
      help={RECORD_HELP}
      warnings={
        <>
          {path.length < own.days.length && (
            <WarnChip label="fees missing" title="The chart stops early">
              <p>
                A condor on {shortDay(own.days[path.length]!.date)} has no fees recorded, so nothing from that day on can be added up. The
                figures over the whole record read n/r.
              </p>
            </WarnChip>
          )}
          {against !== null && other === null && <span className="chip">{armName(against)} could not be read</span>}
          {against !== null && pair.left !== null && (
            <WarnChip tone="plain" label={`${armName(against)} ${LEFT[pair.left][0]}`} title={`${armName(against)} is not drawn`}>
              <p>{LEFT[pair.left][1]}</p>
            </WarnChip>
          )}
          <Whose arm={name} colour={colour} />
          {own.days[0] !== undefined && <span className="chip">since {shortDay(own.days[0].date)}</span>}
          {own.oneLot && <span className="chip">one-lot condors</span>}
        </>
      }
    >
      <div className="rc-two">
        <div>
          <Lead value={<Cash v={own.net} />} unit="net">
            {condors(own.condors)} in {count(own.sessions, "session")}, after every cost
          </Lead>
          <Facts
            rows={[
              ["Before fees", <Cash key="g" v={own.gross} />],
              ["Fees", <Cash key="f" v={own.fees === null ? null : own.fees === 0 ? 0 : -own.fees} />],
              ["Net", <Cash key="n" v={own.net} />, true],
            ]}
          />
          <Facts
            rows={[
              ["Net per condor", <Cash key="c" v={own.perCondor} />],
              ["Condors that made money", own.outcomes === null ? NR : share(own.outcomes.wins, own.outcomes.wins + own.outcomes.losses)],
              ["Furthest below its high", <Cash key="d" v={facts?.deepest ?? null} />],
              [
                facts === null ? "Worst session" : `Worst session, ${plainDay(facts.worst.date)}`,
                <Cash key="w" v={facts?.worst.net ?? null} />,
              ],
            ]}
          />
        </div>
        {pair.days.length === 0 ? (
          <p className="ts-empty">no session here can be added up</p>
        ) : (
          <RecordChart
            key={`${pair.days[0]!.date}|${String(pair.days.length)}`}
            days={pair.days}
            name={name}
            against={drawn ? against : null}
            colour={colour}
            changes={own.changes}
          />
        )}
      </div>
      <Foot>
        <More to="/meic/performance" onClick={onArm}>
          Performance
        </More>
        <More to="/meic/history" onClick={onArm}>
          Closed trades
        </More>
      </Foot>
    </Card>
  );
}

/* --- is it working ------------------------------------------------------------------------- */

const AGAINST_HELP: CardHelpContent = {
  title: "Against the other arm",
  body: (
    <>
      <HelpSection title="Gap per condor">
        <p>
          This arm&apos;s net per condor less the other&apos;s, averaged over the sessions both closed one in. The bar is its 95% range.
          Under ten sessions there is no gap to read.
        </p>
      </HelpSection>
      <HelpSection title="Sessions counted">
        <p>
          From the last rule change that touched either arm. The record above counts every session of the era, so the two can cover
          different days.
        </p>
      </HelpSection>
      <HelpSection title="Sessions to a decision">
        <p>How many more it would take at today&apos;s gap and swings. Out of reach is more than anyone would wait for.</p>
      </HelpSection>
    </>
  ),
};

function SettingsRows({ rows, against, name }: { rows: MeicChange["settings"]; against: string; name: string }) {
  const [all, setAll] = useState(false);
  const shown = all ? rows : rows.slice(0, 5);
  return (
    <div className="ap-set">
      <div className="cg-set cg-head">
        <span>Setting</span>
        <span>{armName(against)}</span>
        <span>{armName(name)}</span>
      </div>
      <ul className="cg-list">
        {shown.map((s) => (
          <li key={s.label} className="cg-set">
            <b>{s.label}</b>
            <span>{s.against}</span>
            <span>{s.own}</span>
          </li>
        ))}
      </ul>
      {rows.length > 5 && (
        <button type="button" className="pf-more" aria-expanded={all} onClick={() => setAll((v) => !v)}>
          {all ? "Show fewer" : `${fmtCount(rows.length - 5)} more`}
        </button>
      )}
    </div>
  );
}

function SettingsChip({ n }: { n: number }) {
  if (n === 0) return null;
  return n >= MANY_SETTINGS ? (
    <WarnChip label={`${fmtCount(n)} settings differ`} title="Too many to tell apart">
      <p>A gap between the two arms can say which one did better. It cannot say which of these settings made it.</p>
    </WarnChip>
  ) : (
    <span className="chip">{n === 1 ? "one setting" : `${fmtCount(n)} settings differ`}</span>
  );
}

function AskedChip({ asked }: { asked: string | null }) {
  return asked === null ? null : (
    <WarnChip label="read against control" title="The arm it names is not trading">
      <p>
        Its settings ask to be read against {asked}, which is not another arm trading now. It is read against control until that is put
        right.
      </p>
    </WarnChip>
  );
}

export function AgainstCard({ c, guide, needed, onArm }: { c: MeicChange; guide: MeicGuideArm | null; needed: number; onArm: () => void }) {
  const { word, tone } = readingOf(c);
  const over = c.state === "retired" || c.state === "study";
  const left = progressOf(c, needed).word;
  const read = c.sessions >= needed && c.gap !== null && c.range !== null;
  const axis = axisOf([c], needed);
  const asks = guide?.asks ?? null;
  const explains = asks === null ? null : (guide?.how ?? c.says);
  return (
    <Card
      title={`Against ${armName(c.against)}`}
      collapseKey="meic-arm-against"
      className="fl-w6 ss-card"
      help={AGAINST_HELP}
      warnings={
        <>
          <span className={toneChip(over ? "" : tone)}>{over ? "no longer running" : word}</span>
          <AskedChip asked={c.asked} />
          <SettingsChip n={c.settings.length} />
          <Unscored n={c.unscored} />
        </>
      }
    >
      <p className="hg-asks">
        {asks ?? c.says ?? (over ? "It left the settings, and its question with them." : "Its settings do not say what it is testing.")}
      </p>
      {explains !== null && <p className="hg-how">{explains}</p>}
      <div className="ap-gap">
        <span>Gap per condor</span>
        <b>{read ? <Cash v={c.gap} /> : <span className="muted">{over ? "too few sessions" : "too early"}</span>}</b>
      </div>
      {read && (
        <>
          <GapBar c={c} axis={axis} needed={needed} />
          <AxisWords axis={axis} />
          <ul className="mt-legend rc-legend">
            <li>
              <i className={c.range![0] > 0 ? "is-worthless" : c.range![1] < 0 ? "is-stopped" : "rg-gray"} />
              {c.range![0] > 0
                ? "better, the whole 95% range"
                : c.range![1] < 0
                  ? "worse, the whole 95% range"
                  : "can't tell, the 95% range holds zero"}
            </li>
          </ul>
        </>
      )}
      <Facts
        rows={[
          [c.since === null ? "Sessions counted" : `Sessions counted, since ${plainDay(c.since)}`, fmtCount(c.sessions)],
          over
            ? null
            : [
                "Sessions to a decision",
                c.reading === "ready"
                  ? "enough now"
                  : c.sessions === 0
                    ? `${fmtCount(needed)} at least`
                    : c.toGo === null || c.toGo === 0 || left === "out of reach"
                      ? left
                      : `about ${fmtCount(c.toGo)} more`,
              ],
        ]}
      />
      {c.settings.length > 0 && <SettingsRows rows={c.settings} against={c.against} name={c.arm} />}
      <Foot>
        <More to="/meic/changes" onClick={onArm}>
          Changes
        </More>
      </Foot>
    </Card>
  );
}

const CALENDAR_HELP: CardHelpContent = {
  title: "Net by session",
  body: (
    <>
      <HelpSection title="A day">
        <p>
          The session&apos;s net after every cost, to the dollar. Green for a gain and red for a loss, deeper the larger. Press one to open
          it.
        </p>
      </HelpSection>
      <HelpSection title="Days without a figure">
        <p>
          <strong>—</strong>: it closed nothing. <strong>holiday</strong>: no market. <strong>half day</strong>: MEIC does not trade.{" "}
          <strong>n/r</strong>: a condor&apos;s fees were not recorded.
        </p>
      </HelpSection>
    </>
  ),
};

/** The newest weeks shown: the sessions tab has them all. */
const WEEKS = 8;

export function DaysCard({
  rows,
  marks,
  marksFailed,
  today,
  clock,
  ended,
  alone,
  name,
  colour,
  onOpen,
  onArm,
}: {
  rows: MeicSessionRow[];
  /** The market's holidays and half days; null while they load. */
  marks: SessionDay[] | null;
  marksFailed: boolean;
  today: string;
  clock: string;
  /** No longer trading: the days after its last are not its own. */
  ended: boolean;
  /** No card beside it. */
  alone: boolean;
  name: string;
  colour: string;
  onOpen: OpenDay;
  onArm: () => void;
}) {
  const sum = addSessions(rows);
  const byNet = rows.filter((r) => r.net !== null).sort((a, b) => b.net! - a.net!);
  const sold = new Map(rows.map((r) => [r.date, r.condors]));
  const last = rows[0]?.date ?? today;
  const all =
    marks === null ? [] : calendarWeeks(scopedSessionDays(rows, [marks], ended ? last : today).filter((d) => !ended || d.date <= last));
  // One week past its last trade is enough to show that it stopped selling.
  const until = all.reduce((n, w, i) => (w.cells.some((d) => d !== undefined && sold.has(d.date)) ? i + 2 : n), 1);
  const kept = all.slice(0, until);
  const weeks = kept.slice(-WEEKS);
  const max = Math.max(1, ...weeks.flatMap((w) => w.cells.map((d) => Math.abs(d?.net ?? 0))));
  const open = marketDay(today, clock, marks ?? []).open;
  return (
    <Card
      title="Net by session"
      collapseKey="meic-arm-days"
      className={`${alone ? "lv-12" : "fl-w6"} ss-card`}
      help={CALENDAR_HELP}
      warnings={
        <>
          {kept.length > weeks.length && <span className="chip">newest {WEEKS} weeks</span>}
          {marksFailed && (
            <WarnChip label="days unmarked" title="The market's days did not load">
              <p>Holidays and half days read — here until they do. The nets are right.</p>
            </WarnChip>
          )}
          <Whose arm={name} colour={colour} />
        </>
      }
    >
      <Lead value={sum.up === null ? NR : `${fmtCount(sum.up)} of ${fmtCount(sum.sessions)}`} unit="sessions made money">
        {byNet.length > 1 ? `best ${plainDay(byNet[0]!.date)}, worst ${plainDay(byNet.at(-1)!.date)}` : null}
      </Lead>
      {marks === null ? (
        <CardWait rows={5} />
      ) : (
        <div className="ap-cal">
          <span />
          {WEEKDAYS.map((w) => (
            <span key={w} className="ss-ax">
              {w}
            </span>
          ))}
          <span className="ss-ax ap-week">Week</span>
          {weeks.map((w) => [
            <span key={w.monday} className="ss-ax">
              {plainDay(w.monday)}
            </span>,
            ...w.cells.map((d, i) => {
              const date = addDays(w.monday, i);
              return (
                <DayCell key={date} date={date} d={d} max={max} today={today} open={open} condorsOn={sold.get(date)} onOpen={onOpen} />
              );
            }),
            <span key={`${w.monday}-net`} className="ss-ax is-net ap-week">
              {w.unrecorded ? (
                NR
              ) : w.net === null ? (
                NONE
              ) : (
                <span className={w.net > 0 ? "pnl-pos" : w.net < 0 ? "pnl-neg" : "muted"}>
                  <Two v={w.net} />
                </span>
              )}
            </span>,
          ])}
        </div>
      )}
      <Foot>
        <More to="/meic/sessions" onClick={onArm}>
          Sessions
        </More>
      </Foot>
    </Card>
  );
}

/* --- against its backtest -------------------------------------------------------------------- */

const BACKTEST_HELP: CardHelpContent = {
  title: "Against its backtest",
  body: (
    <>
      <HelpSection title="Which run">
        <p>
          The stored run whose arm has this arm&apos;s settings now. Where several match, the one with the most sessions answers. Where none
          does, nothing stands in for it.
        </p>
      </HelpSection>
      <HelpSection title="Which sessions">
        <p>
          Paper is read from the last change to how MEIC is measured, over every symbol, whatever is picked above. So it can cover fewer
          sessions than the record.
        </p>
      </HelpSection>
      <HelpSection title="The usual range">
        <p>
          Where 8 in 10 of the backtest&apos;s paths stood after the same number of sessions. The usual day is the middle 8 in 10 of its
          single sessions.
        </p>
      </HelpSection>
    </>
  ),
};

const PLACE = { inside: "Inside", below: "Below", above: "Above" } as const;

function BandPlot({ r, colour }: { r: NonNullable<ArmBacktestReading["reading"]>; colour: string }) {
  const band = r.reference.band ?? [];
  const rows = r.paper.rows ?? [];
  const n = Math.max(band.length, rows.length);
  const { at, hold } = useAlong(n);
  // With paper under way the readout opens on its last session, not on the end of the band.
  const [touched, setTouched] = useState(false);
  const here = touched || rows.length === 0 ? at : rows.length - 1;
  if (band.length === 0) return <p className="ts-empty">the run is too short to draw its paths</p>;
  const [own, mid] = [rows[here], band[here]];
  return (
    <div onPointerMove={() => setTouched(true)} onPointerDown={() => setTouched(true)}>
      <p className="at-read rc-read">
        <b>session {fmtCount(mid?.k ?? here + 1)}</b>
        {own !== undefined && (
          <span>
            on paper{" "}
            <b>
              <Cash v={own.running} />
            </b>
          </span>
        )}
        {mid !== undefined && (
          <>
            <span>
              middle backtest path{" "}
              <b>
                <Cash v={mid.p50} />
              </b>
            </span>
            <span>
              8 in 10{" "}
              <b>
                {fmtUsd(mid.p10)} to {fmtUsd(mid.p90)}
              </b>
            </span>
          </>
        )}
      </p>
      <NetPlot
        n={n}
        at={here}
        hold={hold}
        label={
          rows.length === 0
            ? "where 8 in 10 of the backtest's paths ran, with no paper session yet"
            : `on paper ${fmtUsd(rows.at(-1)!.running)} after ${count(rows.length, "session")}, on the backtest's paths`
        }
        band={band.map((b) => [b.p10, b.p90])}
        lines={[
          { values: band.map((b) => b.p50), colour: "var(--mt-settled)", dashed: true },
          ...(rows.length === 0 ? [] : [{ values: rows.map((x) => x.running), colour }]),
        ]}
        dot={own === undefined ? null : { v: own.running, colour }}
        words={[0, Math.floor((n - 1) / 2), n - 1].map((i) => ({ i, word: i === n - 1 ? `${String(i + 1)} sessions` : String(i + 1) }))}
      />
      <ul className="mt-legend rc-legend">
        {rows.length > 0 && (
          <li>
            <i style={{ background: colour }} />
            on paper
          </li>
        )}
        <li>
          <i className="ap-band" />
          where 8 in 10 backtest paths ran
        </li>
        <li>
          <i className="ap-mid" />
          the middle path
        </li>
      </ul>
    </div>
  );
}

function Said({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="abd-none">
      <b>{title}</b>
      <p>{children}</p>
    </div>
  );
}

export function BacktestCard({
  q,
  name,
  colour,
  begun,
  narrowed,
}: {
  q: Got<ArmBacktestReading>;
  name: string;
  colour: string;
  /** It has closed a condor: until then there is no paper to set beside the run. */
  begun: boolean;
  /** A symbol, or an era other than the one it opens on, is picked, which this card cannot follow. */
  narrowed: boolean;
}) {
  const d = q.data;
  const r = d?.reading ?? null;
  const ref = r?.reference;
  const rows = r?.paper.rows ?? [];
  const span = ref?.first != null && ref.last != null ? `${monthOf(ref.first)} to ${monthOf(ref.last)}` : null;
  const place = r === null ? null : r.state === "inside" || r.state === "below" || r.state === "above" ? r.state : null;
  const at = r?.paper.band_at ?? null;
  const covers = ref === undefined ? null : `${fmtCount(ref.trades)} sessions${span === null ? "" : `, ${span}`}`;
  const body = () => {
    if (d === undefined) return <Waiting failed={q.failed} />;
    if (d.error !== null) return <Said title="It could not be read">{d.error}</Said>;
    if (d.chosen === null)
      return (
        <Said title="No backtest has these settings">
          No stored run has tried {armName(name)}&apos;s settings as they are now, so there is nothing to read it against. One appears here
          once a run does.
        </Said>
      );
    if (d.withheld)
      return (
        <Said title="Licensed results are off">
          A backtest with these settings is on file. It read licensed data, and its results show only while licensed results are on.
        </Said>
      );
    if (r === null || ref === undefined) return <Waiting failed={null} />;
    if (r.state === "no_reference")
      return (
        <Said title="The run is too short">
          It has {fmtCount(ref.trades)} sessions, and a comparison needs {fmtCount(ref.min_trades ?? 30)}.
        </Said>
      );
    if (!begun)
      return (
        <Said title="Ready for its first session">
          A backtest with these settings is on file: {covers}. The two are drawn together once it trades.
        </Said>
      );
    return (
      <div className="rc-two" key={d.arm}>
        <div>
          {rows.length === 0 ? (
            <Lead value="0" unit="sessions to compare">
              {d.paper_from === null ? "none closed yet" : `none closed since ${shortDay(d.paper_from)}`}
            </Lead>
          ) : (
            <Lead value={place === null ? "Too early" : PLACE[place]} unit={place === null ? "to say" : "its usual range"}>
              after {count(rows.length, "session")}
              {at === null ? "" : `, 8 in 10 backtest paths ended between ${fmtUsd(at.p10)} and ${fmtUsd(at.p90)}`}
            </Lead>
          )}
          <Facts
            rows={[
              ["Net per session, on paper", rows.length === 0 ? NONE : <Cash key="p" v={r.paper.mean ?? null} />],
              ["Net per session, backtest", <Cash key="b" v={ref.mean ?? null} />],
              rows.length === 0
                ? null
                : ["Sessions inside the usual day", `${fmtCount(r.paper.counts?.inside ?? 0)} of ${fmtCount(rows.length)}`],
            ]}
          />
          <Facts
            rows={[
              ["Backtest covers", span ?? NONE],
              ["Sessions in it", fmtCount(ref.trades)],
              ["Settings", "the same as now"],
            ]}
          />
        </div>
        <BandPlot r={r} colour={colour} />
      </div>
    );
  };
  const run = d?.chosen != null && !d.withheld ? d.chosen.run : null;
  return (
    <Card
      title="Against its backtest"
      collapseKey="meic-arm-backtest"
      className="lv-12 ss-card"
      help={BACKTEST_HELP}
      warnings={
        <>
          {begun && narrowed && r !== null && (
            <WarnChip tone="plain" label="does not follow the pick" title="Its own sessions">
              <p>
                This card reads every symbol{d?.paper_from == null ? "" : `, from ${shortDay(d.paper_from)}`}. The symbol and era picked
                above do not change it.
              </p>
            </WarnChip>
          )}
          <Whose arm={name} colour={colour} />
          {r?.licensed === true && <span className="chip">licensed results on</span>}
        </>
      }
    >
      {body()}
      <Foot>
        {run !== null && (
          <Link className="pf-more" to={`/backtest/runs?run=${encodeURIComponent(run)}`}>
            The backtest run <span aria-hidden="true">›</span>
          </Link>
        )}
      </Foot>
    </Card>
  );
}

/* --- where its money came from ----------------------------------------------------------------- */

const MONEY_HELP: CardHelpContent = {
  title: "What made and lost the money",
  body: (
    <>
      <HelpSection title="The steps">
        <p>
          Each closed condor is priced again along its recorded quotes, about every 15 seconds, and each move in its price is split by what
          caused it. The fills and fees then take it to the net. Each bar starts where the last one ended.
        </p>
      </HelpSection>
      <HelpSection title="Their usual names">
        <p>
          Time passing is theta, volatility is vega, the index moving is delta, big moves is gamma, and time and volatility on a move is
          charm and vanna. Slippage is part of fills.
        </p>
      </HelpSection>
      <HelpSection title="A model">
        <p>Only the fills, fees and net are what happened. The rest is a model of why, and what it misses is on its own line.</p>
      </HelpSection>
    </>
  ),
};

export function MoneyCard({
  q,
  x,
  name,
  colour,
  onArm,
}: {
  q: Got<AttributionArmResult>;
  x: MeicRecord;
  name: string;
  colour: string;
  onArm: () => void;
}) {
  const a = q.data?.data ?? null;
  const t = a?.totals;
  const made = t === undefined || t.trades === 0 ? null : moneySteps(t, x.own);
  const read = t?.trades ?? 0;
  const body = () => {
    if (q.data === undefined) return <Waiting failed={q.failed} rows={9} />;
    if (!q.data.ok) return <Said title="It could not be read">{q.data.error ?? "No reason was given."}</Said>;
    if (t === undefined) return <Said title="Not read for these condors">{q.data.reason ?? "No reason was given."}</Said>;
    if (read === 0)
      return (
        <Said title="Nothing priced yet">
          {t.notPricedYet > 0
            ? "Its closed condors wait for tonight's job, which prices them."
            : "None of its condors here could be priced from recorded quotes."}
        </Said>
      );
    if (made === null)
      return <Said title="It does not add up yet">A condor here has no fees recorded, so the steps have no net to reach.</Said>;
    const ends = made.steps.flatMap((s) => [s.from, s.to]);
    const [lo, hi] = [Math.min(0, ...ends), Math.max(1, ...ends)];
    const left = (v: number) => ((v - lo) / (hi - lo)) * 100;
    return (
      <>
        <div className="ap-step cg-head">
          <span>From</span>
          <span />
          <span>Total</span>
          <span className="ap-per">A condor</span>
        </div>
        <ul className="ap-steps" aria-label="what made and lost the money, down to the net">
          {made.steps.map((s) => {
            const [from, to] = [Math.min(s.from, s.to), Math.max(s.from, s.to)];
            return (
              <li key={s.key} className={`ap-step ${s.key === "net" ? "is-total" : ""}`}>
                <span>
                  <b>{s.name}</b>
                  {s.says !== null && <small>{s.says}</small>}
                </span>
                <span className="mc-track" aria-hidden="true">
                  <i className="mc-zero" style={{ left: `${left(0).toFixed(2)}%` }} />
                  {to > from && (
                    <i
                      className={s.key === "net" ? "ap-net" : s.to > s.from ? "is-gain" : "is-loss"}
                      style={{ left: `${left(from).toFixed(2)}%`, width: `max(${(left(to) - left(from)).toFixed(2)}%, 2px)` }}
                    />
                  )}
                </span>
                <span className="rc-n">
                  <Cash v={s.value} />
                </span>
                <span className="rc-n ap-per">
                  <Cash v={s.value === null ? null : s.value / read} />
                </span>
              </li>
            );
          })}
        </ul>
        <ul className="mt-legend rc-legend">
          <li>
            <i className="is-worthless" />
            added
          </li>
          <li>
            <i className="is-stopped" />
            took away
          </li>
          <li>
            <i className="ap-net" />
            what was left
          </li>
        </ul>
      </>
    );
  };
  return (
    <Card
      title="What made and lost the money"
      collapseKey="meic-arm-money"
      className="lv-12 ss-card"
      help={MONEY_HELP}
      warnings={
        <>
          {t !== undefined && t.lowCoverage > 0 && (
            <WarnChip label={`${fmtCount(t.lowCoverage)} thinly quoted`} title="Quotes with gaps">
              <p>The quotes of {condors(t.lowCoverage)} cover only part of the time held. What happened outside them is in fills.</p>
            </WarnChip>
          )}
          {t !== undefined && t.overBound > 0 && (
            <WarnChip label={`${fmtCount(t.overBound)} poorly explained`} title="The model missed more than it should">
              <p>In {condors(t.overBound)} the part not explained is large beside what moved the price. They stay in the figures.</p>
            </WarnChip>
          )}
          <Whose arm={name} colour={colour} />
          <span className="chip">a model, not fills</span>
          {read > 0 &&
            (read === x.own.condors ? (
              <span className="chip">all {condors(read)} read</span>
            ) : (
              <WarnChip label={`${fmtCount(read)} of ${fmtCount(x.own.condors)} read`} title="Not every condor is in it">
                <p>
                  {t!.notPricedYet > 0 && `${condors(t!.notPricedYet)} wait for the nightly job. `}
                  {Object.entries(t!.notRead)
                    .map(([reason, n]) => `${condors(n)}: ${reason}. `)
                    .join("")}
                  The net here is of those read, so it is not the record&apos;s.
                </p>
              </WarnChip>
            ))}
        </>
      }
    >
      {body()}
      <Foot>
        <More to="/meic/costs" onClick={onArm}>
          Costs
        </More>
      </Foot>
    </Card>
  );
}

/* --- the last session, and the next ones ---------------------------------------------------------- */

const LAST_HELP: CardHelpContent = {
  title: "The last session",
  body: (
    <HelpSection title="A check">
      <p>
        Each minute the loop runs, it asks whether this arm may sell a condor. The bar splits the checks inside its entry times by the
        answer. It is the newest session, whatever session the other tabs are on. For an arm that stopped, it is the last one it closed a
        condor in.
      </p>
    </HelpSection>
  ),
};

/** The one symbol the arm traded that session. The forest draws one symbol, and by itself takes the busiest. */
export function soleSymbol(open: MeicOpenBook | undefined, name: string): string | null {
  const own = (open?.arms ?? []).filter((a) => a.arm === name);
  return own.length === 1 ? own[0]!.symbol : null;
}

export function LastCard({
  q,
  open,
  rows,
  colour,
  name,
  alone,
  past,
  onArm,
  onForest,
}: {
  q: Got<AttemptsPayload>;
  open: MeicOpenBook | undefined;
  /** Its closed sessions, newest first. */
  rows: MeicSessionRow[] | undefined;
  name: string;
  colour: string;
  /** No card beside it. */
  alone: boolean;
  /** It has stopped, so nothing of it can be open. */
  past: boolean;
  onArm: () => void;
  onForest: () => void;
}) {
  const d = q.data;
  const a = d?.arms.find((r) => r.arm === name);
  const day = d?.tradeDate ?? null;
  const held = open === undefined || open.tradeDate !== day ? null : open.condors.length;
  const closed = rows?.find((r) => r.date === day);
  const body = () => {
    if (d === undefined) return <Waiting failed={q.failed} />;
    if (a === undefined || day === null)
      return <Said title="It has not been checked here">No entry check is recorded for it in the symbol and era picked.</Said>;
    const inside = a.attempts - (a.refusalDetails["outside_entry_window"] ?? 0);
    if (a.fills === 0 && inside > 0 && a.refusalDetails["half_day_no_entries"] === inside)
      return (
        <Said title={`Nothing sold on ${shortDay(day)}`}>
          A half day, and MEIC takes no entries on one.{rows?.[0] !== undefined && ` It last closed a condor on ${shortDay(rows[0].date)}.`}
        </Said>
      );
    const reasons = reasonRows(a, d.timeline);
    const traded = rows?.[0]?.date;
    const parts = [
      ...(a.fills > 0 ? [{ words: "sold", cls: LANE.filled.cls, n: a.fills }] : []),
      ...reasons.map((r) => ({ words: r.words, cls: LANE[r.answer].cls, n: r.n })),
    ];
    return (
      <>
        <Lead value={fmtCount(a.fills)} unit={a.fills === 1 ? "condor sold" : "condors sold"}>
          {shortDay(day)}
          {closed !== undefined && (
            <>
              , net <Cash v={closed.net} />
            </>
          )}
        </Lead>
        <div className="ap-checks">
          <span>Checks inside its entry times</span>
          <b>{fmtCount(inside)}</b>
        </div>
        {parts.length > 0 && (
          <>
            <div className="mt-stack ap-stack" role="img" aria-label={parts.map((p) => `${fmtCount(p.n)} ${p.words}`).join(", ")}>
              {parts.map((p) => (
                <i key={p.words} className={p.cls} style={{ flexGrow: p.n }} title={`${p.words}, ${fmtCount(p.n)}`} />
              ))}
            </div>
            <ul className="mt-legend rc-legend">
              {parts.map((p) => (
                <li key={p.words}>
                  <i className={p.cls} />
                  {p.words}, {fmtCount(p.n)}
                </li>
              ))}
            </ul>
          </>
        )}
        <Facts
          rows={[
            past ? null : ["Open now", held === null ? NONE : held === 0 ? "none" : fmtCount(held)],
            closed === undefined
              ? a.fills === 0 && traded !== undefined
                ? ["Last closed a condor", shortDay(traded)]
                : null
              : ["Ended", closed.endings.map((e) => `${fmtCount(e.trades)} ${ENDING_NAME[e.ending].toLowerCase()}`).join(", ")],
          ]}
        />
      </>
    );
  };
  return (
    <Card
      title="The last session"
      collapseKey="meic-arm-last"
      className={`${alone ? "lv-12" : "fl-w6"} ss-card`}
      help={LAST_HELP}
      warnings={
        <>
          <Whose arm={name} colour={colour} />
          {!past && held === 0 && <span className="chip">nothing open</span>}
        </>
      }
    >
      {body()}
      <Foot>
        <More to="/meic/attempts" onClick={onArm}>
          Attempts
        </More>
        <More to="/meic/positions" onClick={onArm}>
          Positions
        </More>
        <More to="/meic/forest" onClick={onForest}>
          Forest
        </More>
      </Foot>
    </Card>
  );
}

const NEXT_HELP: CardHelpContent = {
  title: "The next ten sessions",
  body: (
    <>
      <HelpSection title="What is listed">
        <p>
          Days on which the date alone changes what this arm does: a half day, a Fed decision, a quarterly expiry or triple witching. A
          normal day has none of them. Point at one to read what else it depends on.
        </p>
      </HelpSection>
      <HelpSection title="What is not">
        <p>Rules that read the market at the time, such as a VIX limit, cannot be answered ahead.</p>
      </HelpSection>
    </>
  ),
};

export function NextCard({
  q,
  starts,
}: {
  q: Got<SessionsAhead>;
  /** Its first session, for an arm that has not begun. */ starts: string | null;
}) {
  const d = q.data;
  const listed = d?.sessions ?? [];
  return (
    <Card
      title="The next ten sessions"
      collapseKey="meic-arm-next"
      className={`${starts === null ? "fl-w6" : "lv-12"} ss-card`}
      help={NEXT_HELP}
      warnings={listed.length > 0 && <span className="chip">{aheadWords(listed)}</span>}
    >
      {d === undefined ? (
        <Waiting failed={q.failed} rows={10} />
      ) : d.error !== null ? (
        <Said title="Nothing is coming">{d.error}</Said>
      ) : (
        <ul className="ap-next">
          {listed.map((s) => {
            const { chip, words, depends } = aheadOf(s);
            return (
              <li key={s.session} title={depends ?? undefined}>
                <span>
                  {s.weekday.slice(0, 3)} {plainDay(s.session)}
                </span>
                <span className={words === null && s.session !== starts ? "muted" : undefined}>
                  {s.session === starts && <span className="chip">first session</span>}
                  {words ?? "a normal day"}
                </span>
                {chip !== null && <span className="chip chip-warn">{chip}</span>}
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

/* --- the rest ------------------------------------------------------------------------------------- */

const REST_HELP: CardHelpContent = {
  title: "Everything else about it",
  body: (
    <HelpSection title="Each line">
      <p>
        One figure from the tab it opens, with this arm picked there. Attempts counts every session it was checked in, and regime cuts come
        from last night&apos;s file, whatever era is picked.
      </p>
    </HelpSection>
  ),
};

/** What the regime file says can be read of this arm. */
function regimeFigure(q: Got<RegimeCutsPayload>, name: string): [figure: ReactNode, words: string] {
  if (q.data === undefined) return [NONE, q.failed === null ? "loading" : "could not be read"];
  if (q.data.status !== "ok") return [NONE, "no file last night"];
  const arm = q.data.cuts.arms.find((a) => a.arm === name);
  if (arm === undefined) return [NONE, "not in last night's file"];
  const { read, flat, weak } = armCuts(arm);
  if (read.length > 0) return [`${fmtCount(read.length)} of ${fmtCount(read.length + flat.length + weak.length)}`, "cuts can be read"];
  const needs = armNeeds(arm);
  return ["too early", needs === null ? "no cut can be read" : `${count(needs, "more session")} for the first cut`];
}

function RestLink({ tab, onArm, children }: { tab: string; onArm: () => void; children: ReactNode }) {
  const href = useMeicHref();
  return (
    <Link to={href(`/meic/${tab}`)} onClick={onArm}>
      {children}
    </Link>
  );
}

export function RestCard({
  x,
  report,
  regime,
  attempts,
  name,
  colour,
  onArm,
}: {
  x: MeicRecord;
  report: Got<MeicReport>;
  /** Null on the live ledger, which the file does not cover. */
  regime: Got<RegimeCutsPayload> | null;
  attempts: Got<AttemptsPayload>;
  name: string;
  colour: string;
  onArm: () => void;
}) {
  const { own } = x;
  const a = attempts.data?.arms.find((r) => r.arm === name);
  const worst = report.data?.own.sorted?.worst.share ?? null;
  const rows: Array<[tab: string, name: string, asks: string, figure: ReactNode, words: string]> = [
    [
      "exits",
      "Exits",
      "Does its stop beat holding?",
      own.outcomes === null ? NR : `${fmtCount(own.outcomes.losses)} of ${fmtCount(own.condors)}`,
      "condors lost",
    ],
    ...(regime === null
      ? []
      : [
          ["regime", "Regime cuts", "Which markets suit it?", ...regimeFigure(regime, name)] as [string, string, string, ReactNode, string],
        ]),
    [
      "report",
      "Report",
      "What is behind the losses?",
      worst === null ? NONE : share(worst, 1),
      worst === null && report.failed !== null ? "could not be read" : "of its losses in the worst tenth",
    ],
    [
      "costs",
      "Costs",
      "How much do fees take?",
      own.fees === null || own.condors === 0 ? NR : fmtUsd(own.fees / own.condors).replace("+", ""),
      "a condor",
    ],
    [
      "attempts",
      "Attempts",
      "Why did it not enter more?",
      a === undefined ? NONE : share(a.sessionsWithFills, a.sessionsSeen),
      "of sessions with an entry",
    ],
    ["history", "Closed trades", "What did each condor do?", fmtCount(own.condors), own.condors === 1 ? "condor" : "condors"],
  ];
  return (
    <Card
      title="Everything else about it"
      collapseKey="meic-arm-rest"
      className="lv-12 ss-card"
      help={REST_HELP}
      warnings={<Whose arm={name} colour={colour} />}
    >
      <ul className="ap-rest">
        {rows.map(([tab, label, asks, figure, words]) => (
          <li key={tab}>
            <RestLink tab={tab} onArm={onArm}>
              <span>
                <b>{label}</b>
                <small>{asks}</small>
              </span>
              <span>
                <b>{figure}</b>
                <small>{words}</small>
              </span>
              <i aria-hidden="true">›</i>
            </RestLink>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/* --- an arm that has not begun ---------------------------------------------------------------------- */

const TEST_HELP: CardHelpContent = {
  title: "What it tests",
  body: (
    <HelpSection title="The settings">
      <p>Every setting that differs from the arm it will be read against, as the two stand now.</p>
    </HelpSection>
  ),
};

export function TestCard({ a, colour, onArm }: { a: MeicGuideArm; colour: string; onArm: () => void }) {
  const explains = a.asks === null ? null : (a.how ?? a.says);
  return (
    <Card
      title={`What ${armName(a.arm)} is testing`}
      collapseKey="meic-arm-test"
      className="lv-12 ss-card"
      help={TEST_HELP}
      warnings={
        <>
          <Whose arm={a.arm} colour={colour} />
          <span className="chip">{a.started ? "no condor yet" : "not started"}</span>
          <AskedChip asked={a.asked} />
          <SettingsChip n={a.settings.length} />
        </>
      }
    >
      <div className="rc-two">
        <div>
          <Lead
            value={a.started ? "None" : a.starts === null ? "Later" : plainDay(a.starts)}
            unit={a.started ? "closed yet" : "its first session"}
          >
            nothing to add up yet
          </Lead>
          <div className="ap-asks">
            <p className="hg-asks">{a.asks ?? a.says ?? "Its settings do not say what it is testing."}</p>
            {explains !== null && <p className="hg-how">{explains}</p>}
          </div>
        </div>
        {a.settings.length === 0 || a.against === null ? (
          <p className="ts-empty">it is set as the arm it is read against</p>
        ) : (
          <SettingsRows rows={a.settings} against={a.against} name={a.arm} />
        )}
      </div>
      <Foot>
        <More to="/meic/changes" onClick={onArm}>
          Changes
        </More>
        <More to="/meic/guide" onClick={onArm}>
          Help
        </More>
      </Foot>
    </Card>
  );
}

/* --- the page ------------------------------------------------------------------------------------------ */

/** The arm's own entry in the changes read, running or over, or null where it is read against nothing. */
export function changeOf(x: MeicChanges | undefined, name: string): MeicChange | null {
  return x === undefined ? null : ([...x.changes, ...x.past].find((c) => c.arm === name) ?? null);
}

/** The arm's color where the arms are drawn together, so it keeps it here. One set apart has none of its own. */
export function colourOf(x: MeicRecord | null, name: string): string {
  const mine = x?.arms.find((a) => a.arm === name);
  if (x === null || mine === undefined || mine.group !== null || mine.retired) return EVERY;
  const own = lineColours(x.arms.map((a) => ({ arm: a.arm, apart: a.group !== null || a.retired }))).get(name);
  // The seventh is a gray, which beside the other arm's line would read as the same one.
  return own === undefined || own === "var(--arm-7)" ? EVERY : own;
}

export function MeicArmPage(
  p: MeicHeadProps & {
    name: string;
    /** The ledger's symbol and era picked, with this arm. */
    scope: MeicScope;
    /** Whether `scope.era` is the one the page opens on. */
    usualEra: boolean;
    /** False until the page knows its era: the reads wait. */
    ready: boolean;
    onArm: (arm: string) => void;
    onSymbol: (symbol: string) => void;
    onOpen: OpenDay;
  },
) {
  const { name, mode, scope, ready } = p;
  const paper = mode === "paper";
  const pick = () => p.onArm(name);
  const rec = useRecord<MeicRecord>("record", mode, scope, ready);
  const x = answered(rec);
  const rep = useRecord<MeicReport>("report", mode, scope, ready);
  const guide = useMeicGuide(paper);
  const changes = useMeicChanges("since", scope, ready && paper);
  const mine = useSessions(mode, scope, ready);
  const change = paper ? changeOf(changes.data, name) : null;
  const against = change?.against ?? null;
  const theirs = useSessions(mode, { ...scope, profile: against }, ready && against !== null);
  const reading = useArmReading("meic", name);
  const money = useArmAttribution("meic", name, scope.era, mode, scope.symbol, ready);
  const ahead = useSessionsAhead("meic", name);
  const regime = useRegimeCuts("meic");
  const market = useMarketHolidays();
  const marks = useMemo(
    () =>
      market.isLoading
        ? null
        : [
            ...(market.data?.holidays ?? []).map((date): SessionDay => ({ date, holiday: true })),
            ...(market.data?.earlyCloses ?? []).map((date): SessionDay => ({ date, early_close: true })),
          ],
    [market.isLoading, market.data],
  );
  const unread = !paper ? null : (guide.data?.error ?? (guide.isError && guide.data === undefined ? why(guide.error) : null));
  const entry = paper ? (guide.data?.arms.find((a) => a.arm === name) ?? null) : null;
  const waiting = entry !== null && entry.first === null;
  const past = paper && (guide.data?.past.some((a) => a.arm === name) === true || change?.state === "retired" || change?.state === "study");
  const colour = colourOf(x, name);
  const rows = mine.data?.sessions;
  // The newest session, whatever day the other tabs are on; for an arm that stopped, the last it closed one in.
  const day = past ? (rows?.[0]?.date ?? null) : null;
  const known = ready && (!paper || !guide.isPending) && (!past || rows !== undefined);
  const checks = useAttempts("meic", mode, day, { arm: name, symbol: scope.symbol, era: scope.era, ready: known });
  const open = useMeicOpen(mode, { ...scope, day }, known);
  const title = armName(name);
  // An arm that stopped has no settings now to look a run up by, unless one still matches.
  const backtest = paper && (!past || (reading.data !== undefined && reading.data.chosen !== null)) && (
    <Section
      concept="edge"
      tag={null}
      question={
        waiting ? "Will it trade as its backtest did?" : past ? "Did it trade as its backtest did?" : "Is it trading as its backtest did?"
      }
    >
      <BacktestCard q={got(reading)} name={name} colour={colour} begun={!waiting} narrowed={scope.symbol !== null || !p.usualEra} />
    </Section>
  );
  // The calendar is asked of the paper arms, so an arm only live trades has no answer there.
  const coming = !past && (paper || (ahead.data !== undefined && ahead.data.error === null));
  const next = <NextCard q={got(ahead)} starts={waiting ? (entry.starts ?? "") : null} />;
  const toLast = () => {
    pick();
    // Null is the newest session, which this card reads whatever day the other tabs were on.
    p.onDay(day);
  };
  const lastAsks = coming ? "What did it just do, and what is coming?" : "What did it do last?";
  const last = (
    <LastCard
      q={got(checks)}
      open={open.data}
      rows={rows}
      alone={!coming}
      past={past}
      name={name}
      colour={colour}
      onArm={toLast}
      onForest={() => {
        toLast();
        const symbol = scope.symbol === null ? soleSymbol(open.data, name) : null;
        if (symbol !== null) p.onSymbol(symbol);
      }}
    />
  );
  // Before the guide answers, an arm with no condor could be one that has not begun.
  const loading = x === null || (paper && x.own.condors === 0 && guide.isPending);
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout">
      <Section concept="stand" tag={null} question="Which record is this?">
        <RecordHead p={p} stale={rec.isError && x !== null} apart={false} />
        {unread !== null && (
          <p className="ts-empty">its settings could not be read, so this page cannot say whether it has begun or stopped: {unread}</p>
        )}
      </Section>
      {loading ? (
        rec.isError && x === null ? (
          <p className="ts-empty">the ledger could not be read: {why(rec.error)}</p>
        ) : (
          <CardWait shape="page" />
        )
      ) : waiting ? (
        <>
          <Section concept="stand" tag={null} question={`What will ${title} test?`}>
            <TestCard a={entry} colour={colour} onArm={pick} />
          </Section>
          {backtest}
          <Section concept="hist" tag={null} question="What is coming?">
            {next}
          </Section>
        </>
      ) : x.own.condors === 0 ? (
        <>
          <Section concept="stand" tag={null} question={`How is ${title} doing?`}>
            <Card title="Its record" collapseKey="meic-arm-record" className="lv-12 ss-card">
              <div className="abd-none">
                <b>No closed condor here</b>
                <p>
                  {paper
                    ? `${title} has closed none on paper in the symbol and era picked above.`
                    : `${title} has closed none on the live ledger in the symbol and era picked above.`}
                </p>
                {!paper && (
                  <button type="button" onClick={() => p.onMode("paper")}>
                    Open its paper record
                  </button>
                )}
              </div>
            </Card>
          </Section>
          <Section concept="hist" tag={null} question={lastAsks}>
            {last}
            {coming && next}
          </Section>
        </>
      ) : (
        <>
          <Section concept="stand" tag={null} question={past ? `How did ${title} do?` : `How is ${title} doing?`}>
            <RecordCard
              x={x}
              name={name}
              against={against}
              other={theirs.isError && theirs.data === undefined ? null : theirs.data?.sessions}
              colour={colour}
              onArm={pick}
            />
          </Section>
          <Section
            concept="income"
            tag={null}
            question={
              paper && !changes.isSuccess
                ? "Is it working?"
                : change === null
                  ? "Which days made money?"
                  : past
                    ? "Did it work?"
                    : "Is it working?"
            }
          >
            {paper && !(changes.data !== undefined && changes.data.error === null) && (
              <Card title="Against the other arm" collapseKey="meic-arm-against" className="fl-w6 ss-card">
                <Waiting failed={changes.data?.error ?? (changes.isError ? why(changes.error) : null)} />
              </Card>
            )}
            {change !== null && <AgainstCard c={change} guide={entry} needed={changes.data!.needed} onArm={pick} />}
            {rows === undefined ? (
              <Card title="Net by session" collapseKey="meic-arm-days" className="fl-w6 ss-card">
                <Waiting failed={mine.isError ? why(mine.error) : null} />
              </Card>
            ) : (
              <DaysCard
                rows={rows}
                marks={marks}
                marksFailed={market.isError || market.data?.available === false}
                today={etToday()}
                clock={etTimeOfDay(Date.now())}
                ended={past}
                alone={change === null && (!paper || (changes.data !== undefined && changes.data.error === null))}
                name={name}
                colour={colour}
                onOpen={(day, tab) => {
                  pick();
                  p.onOpen(day, tab);
                }}
                onArm={pick}
              />
            )}
          </Section>
          {backtest}
          <Section concept="live" tag={null} question="Where did its money come from?">
            <MoneyCard q={got(money)} x={x} name={name} colour={colour} onArm={pick} />
          </Section>
          <Section concept="hist" tag={null} question={lastAsks}>
            {last}
            {coming && next}
          </Section>
          <Section concept="edge" tag={null} question="Where is the rest?">
            <RestCard
              x={x}
              report={got(rep)}
              regime={paper ? got(regime) : null}
              attempts={got(checks)}
              name={name}
              colour={colour}
              onArm={pick}
            />
          </Section>
        </>
      )}
    </div>
  );
}

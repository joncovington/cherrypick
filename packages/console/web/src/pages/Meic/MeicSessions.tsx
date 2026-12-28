/**
 * MEIC's sessions tab: every session of the scope, a line each. The totals, the periods, the calendar and
 * the table are all sums of one read's rows (`/api/meic/sessions`, `lib/meicSessions.ts`), so they cannot
 * disagree. Only the cuts by entry, and the live account's value, come from the deep read.
 */
import { useMemo, useState, type CSSProperties, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import type { MeicEnding, MeicSessionRow, MeicSessions, SessionDay, TradingMode } from "@console/shared";
import { getJson, useMarketHolidays, useModulePerformance } from "../../lib/api";
import { fmtCount, plural } from "../../lib/format";
import { etTimeOfDay, etToday } from "../../lib/etTime";
import { addSessions, marketDay, sessionPeriods, type SessionsSum } from "../../lib/meicSessions";
import { foldThinBuckets, powerNote } from "../../lib/power";
import { scopedSessionDays } from "../../lib/sessionDays";
import { Section } from "../../components/Section";
import { Card, SortTh, sortRows, type SortState } from "../../components/DataTable";
import { CardWait } from "../../components/CardWait";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { WarnChip } from "../../components/WarnChip";
import { ModeToggle } from "../../components/ModeToggle";
import { calendarUntil, calendarWeeks } from "../../components/performance/SessionCalendar";
import { useFace } from "../../components/summary/kit";
import { Lead } from "../Live/PortfolioCards";
import type { BreakdownRow } from "./MeicBreakdownsPanel";
import { NLV_HELP, NlvChart, useDeep } from "./MeicDeepCards";
import { ENDING_CLASS, type MeicScope } from "./MeicTables";
import { Cash, Cost, Foot, IntegrityChip, More, Pick, ZeroBar, columnShort, condors, dayLabel, type MeicHeadProps } from "./SummarySlide";

export type OpenDay = (date: string, tab: "summary" | "history") => void;

const NR = <span className="muted">n/r</span>;

/** "Dec 21": a day where its weekday is not the point. */
const shortDay = (iso: string) => dayLabel(iso).replace(/^\w+, /, "");

export function useSessions(mode: TradingMode, scope: MeicScope, ready: boolean) {
  const params = new URLSearchParams({ mode });
  if (scope.symbol !== null) params.set("symbol", scope.symbol);
  if (scope.profile !== null) params.set("profile", scope.profile);
  if (scope.era !== null) params.set("era", scope.era);
  return useQuery<MeicSessions>({
    queryKey: ["meic-sessions", mode, scope.symbol, scope.profile, scope.era],
    queryFn: () => getJson<MeicSessions>(`/api/meic/sessions?${params.toString()}`),
    refetchInterval: 60_000,
    enabled: ready,
  });
}

/* --- the head card -------------------------------------------------------- */

const HEAD_HELP: CardHelpContent = {
  title: "Which sessions these are",
  body: (
    <>
      <HelpSection title="A session">
        <p>A day on which at least one condor closed. Every symbol traded that day is counted together; pick a symbol to read one alone.</p>
      </HelpSection>
      <HelpSection title="Which arms">
        <p>
          With no arm picked, these are the arms&apos; own trades. The control arm and past advisor arms trade far more often, so they are
          left out until one is picked.
        </p>
      </HelpSection>
    </>
  ),
};

function HeadCard({
  p,
  apart,
  stale,
}: {
  p: MeicHeadProps;
  apart: boolean;
  /** The last refresh failed: what is drawn is older. */ stale: boolean;
}) {
  const [open, setOpen] = useState(false);
  return (
    <Card
      title="MEIC"
      collapseKey="meic-sessions-head"
      className="is-head lv-12 mt-head"
      help={HEAD_HELP}
      controls={<ModeToggle mode={p.mode} onChange={p.onMode} underlined />}
      warnings={
        <>
          {stale && (
            <WarnChip label="not refreshed" title="The last read failed">
              <p>These figures are from the read before it. The page tries again every minute.</p>
            </WarnChip>
          )}
          {apart && (
            <WarnChip tone="plain" label="control set apart" title="Left out of these figures">
              <p>
                The control arm and past advisor arms trade hundreds of condors a session, so they are not added in. Pick one in the arm
                picker to read it alone.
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

/* --- what they added up to ------------------------------------------------- */

const MADE_HELP: CardHelpContent = {
  title: "How the net is reached",
  body: (
    <>
      <HelpSection title="The column">
        <p>
          Gross is what the fills made. Less trading fees and settlement fees, it is the net. Where a session never recorded settlement
          apart from its fees, the two are one line here.
        </p>
      </HelpSection>
      <HelpSection title="Sessions up">
        <p>Sessions whose own net is above zero. A day on which nothing closed is not counted, here or in the average.</p>
      </HelpSection>
    </>
  ),
};

export function MadeCard({ rows, onOpen }: { rows: MeicSessionRow[]; onOpen: OpenDay }) {
  const t = addSessions(rows);
  const ranked = sortRows(rows, { key: "net", dir: "desc", toggle: () => undefined }, { net: (r) => r.net }).filter((r) => r.net !== null);
  const best = ranked[0];
  const worst = ranked.at(-1);
  const ref = (label: string, r: MeicSessionRow) => (
    <div>
      <dt>
        <button type="button" className="link-button" onClick={() => onOpen(r.date, "history")}>
          {label}, {shortDay(r.date)} ›
        </button>
      </dt>
      <dd>
        <Cash v={r.net} />
      </dd>
    </div>
  );
  return (
    <Card title="What they made" collapseKey="meic-sessions-made" className="pf-cq fl-w6" help={MADE_HELP}>
      <Lead value={<Cash v={t.net} />} unit="net">
        {t.net === null
          ? `fees not recorded on ${fmtCount(t.feesMissing)} of ${condors(t.condors)}`
          : `${fmtCount(t.up)} of ${plural(t.sessions, "session")} up, after every cost`}
      </Lead>
      <dl className="lt-sums mt-sums ct-made">
        <div>
          <dt>Gross</dt>
          <dd>
            <Cash v={t.gross} />
          </dd>
        </div>
        <div>
          <dt>{t.net !== null && t.settlementFees === null ? "Fees, settlement included" : "Fees"}</dt>
          <dd>
            <Cost v={t.fees} />
          </dd>
        </div>
        <div>
          <dt>Settlement fees</dt>
          <dd>
            <Cost v={t.settlementFees} />
          </dd>
        </div>
        <div className="is-total">
          <dt>Net</dt>
          <dd>
            <Cash v={t.net} />
          </dd>
        </div>
      </dl>
      <dl className="lt-sums ct-refs">
        {best !== undefined && worst !== undefined && ranked.length > 1 && (
          <>
            {ref("Best session", best)}
            {ref("Worst session", worst)}
          </>
        )}
        <div>
          <dt>Average per session</dt>
          <dd>
            <Cash v={t.net === null ? null : Math.round((t.net / t.sessions) * 100) / 100} />
          </dd>
        </div>
      </dl>
      <Foot>
        <More to="/meic/performance">Performance</More>
        <More to="/meic/costs">Costs</More>
      </Foot>
    </Card>
  );
}

const PERIOD_HELP: CardHelpContent = {
  title: "The periods",
  body: (
    <>
      <HelpSection title="Where each one starts">
        <p>
          Weeks start on Monday and months on the 1st, Eastern time. Each is cut to the era picked above, so a month the era began in holds
          only its part of it.
        </p>
      </HelpSection>
      <HelpSection title="Condors won">
        <p>The share of the period&apos;s closed condors whose own net is above zero.</p>
      </HelpSection>
    </>
  ),
};

export function PeriodCard({
  rows,
  today,
  marketClosed,
  whole,
}: {
  rows: MeicSessionRow[];
  today: string;
  marketClosed: boolean;
  /** What the last line is called: the era, or every era. */
  whole: string;
}) {
  const lines: Array<{ name: string; t: SessionsSum }> = [
    ...sessionPeriods(rows, today).map((p) => ({ name: p.name as string, t: addSessions(p.rows) })),
    { name: whole, t: addSessions(rows) },
  ];
  const max = Math.max(...lines.map((l) => Math.abs(l.t.net ?? 0)), 1);
  const none = (name: string) =>
    name === "Today" && marketClosed ? "market closed" : name === "Last month" ? "nothing closed" : "nothing closed yet";
  return (
    <Card title="By period" collapseKey="meic-sessions-periods" className="pf-cq fl-w6" help={PERIOD_HELP}>
      <table className="ss-periods">
        <thead>
          <tr>
            <th scope="col">Period</th>
            <th scope="col">Sessions up</th>
            <th scope="col">Condors won</th>
            <th aria-hidden="true" />
            <th scope="col">Net</th>
          </tr>
        </thead>
        <tbody>
          {lines.map(({ name, t }) =>
            t.sessions === 0 ? (
              <tr key={name} className="is-none">
                <th scope="row">{name}</th>
                <td colSpan={4}>{none(name)}</td>
              </tr>
            ) : (
              <tr key={name}>
                <th scope="row">{name}</th>
                <td className="ss-up">
                  {t.up === null ? NR : `${fmtCount(t.up)} of ${fmtCount(t.sessions)}`}
                  <span className="ss-word"> sessions up</span>
                </td>
                <td className="ss-won">
                  {t.won === null ? NR : `${Math.round((t.won / t.condors) * 100)}%`}
                  <span className="ss-word"> won</span>
                </td>
                <td className="ss-bar">
                  <ZeroBar v={t.net} max={max} />
                </td>
                <td className="ss-net">
                  <Cash v={t.net} />
                </td>
              </tr>
            ),
          )}
        </tbody>
      </table>
    </Card>
  );
}

/* --- the calendar ---------------------------------------------------------- */

export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"];
/** Half a year of weeks, the newest: older sessions are in the table. */
const MAX_WEEKS = 26;
/** From this many weeks the columns close up, and need the widest card to stand side by side. */
const MANY_WEEKS = 18;
/** From this many, a tablet turns the calendar on its side as a phone does. */
const LONG_WEEKS = 10;

const CAL_HELP: CardHelpContent = {
  title: "Reading the calendar",
  body: (
    <>
      <HelpSection title="A cell">
        <p>
          The session&apos;s net after every cost, to the dollar. Green for a gain and red for a loss, deeper the larger. The last line is
          each week&apos;s net. Press a session to open it on the today tab.
        </p>
      </HelpSection>
      <HelpSection title="Days without a figure">
        <p>
          <strong>$0</strong>: the loop ran and closed nothing. <strong>holiday</strong>: no market. <strong>½</strong>: the market closed
          early. <strong>—</strong>: nothing is recorded for the day. <strong>n/r</strong>: a condor&apos;s fees were not recorded, so the
          day and its week have no net. A dashed edge: the loop was down for part of the session.
        </p>
      </HelpSection>
    </>
  ),
};

/** A net for a narrow cell: `+1.1k`, `-33k`, `-128`. */
export function cellShort(v: number): string {
  if (v === 0) return "$0";
  const a = Math.abs(v);
  const sign = v < 0 ? "-" : "+";
  if (a >= 9_950) return `${sign}${Math.round(a / 1000)}k`;
  return a >= 950 ? `${sign}${(a / 1000).toFixed(1)}k` : `${sign}${a < 1 ? "<1" : Math.round(a)}`;
}

const tone = (v: number) => (v > 0 ? "pnl-pos" : v < 0 ? "pnl-neg" : "muted");

/** The two forms a figure has: its cell's width shows one. */
export function Two({ v }: { v: number }) {
  return (
    <>
      <span className="ss-lg">{columnShort(v, 1)}</span>
      <span className="ss-sm">{cellShort(v)}</span>
    </>
  );
}

export const addDays = (iso: string, n: number) => {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
};

export function DayCell({
  date,
  d,
  max,
  today,
  open,
  condorsOn,
  words = "condors",
  onOpen,
}: {
  date: string;
  d: SessionDay | undefined;
  max: number;
  today: string;
  /** The market is open now, so today has not finished. */
  open: boolean;
  condorsOn?: number | undefined;
  /** What the hover says after the net: the condors it closed, or nothing more. */
  words?: "condors" | "net";
  /** Null where a session has no page to open. */
  onOpen: OpenDay | null;
}) {
  const num = <small>{Number(date.slice(8))}</small>;
  if (d === undefined) return <span className="ss-day is-blank">{num}</span>;
  const now = date === today;
  const nothing = d.net === undefined || d.quiet === true;
  if (d.holiday === true) {
    return (
      <span className="ss-day is-off" title={`${dayLabel(date)}: market closed`}>
        {num}
        <b>
          <span className="ss-lg">holiday</span>
          <span className="ss-sm">–</span>
        </b>
      </span>
    );
  }
  let shown: { text: ReactNode; said: string };
  if (d.unrecorded === true) shown = { text: "n/r", said: "a condor's fees are not recorded, so no net" };
  else if (nothing && now && open) shown = { text: "open", said: "open, nothing closed yet" };
  else if (d.net !== undefined && d.quiet !== true)
    shown = {
      text: <Two v={d.net} />,
      said: `${d.net < 0 ? "-" : "+"}$${Math.abs(d.net).toFixed(2)}${words === "net" ? "" : `, ${condors(condorsOn ?? 0)}`}`,
    };
  else if (d.quiet === true) shown = { text: "$0", said: "ran, closed nothing" };
  else if (d.partial !== undefined) shown = { text: "—", said: "nothing closed" };
  else if (d.early_close === true)
    shown = {
      text: (
        <>
          <span className="ss-lg">half day</span>
          <span className="ss-sm">–</span>
        </>
      ),
      said: "no record of this session",
    };
  else shown = { text: "—", said: now ? "nothing closed yet" : "no record of this session" };
  const down = d.partial === undefined ? "" : `; the loop was down ${d.partial.from} to ${d.partial.to} ET`;
  const early = d.early_close === true ? "; the market closed early" : "";
  const style: CSSProperties | undefined =
    d.net === undefined || d.net === 0
      ? undefined
      : ({ "--ss-tint": `${(8 + (Math.abs(d.net) / max) * 30).toFixed(1)}%` } as CSSProperties);
  const cls = [
    "ss-day",
    d.net === undefined || d.net === 0 ? "" : d.net > 0 ? "is-up" : "is-down",
    nothing ? "is-quiet" : "",
    d.partial === undefined ? "" : "is-partial",
    now ? "is-now" : "",
  ]
    .filter(Boolean)
    .join(" ");
  const said = `${dayLabel(date)}: ${shown.said}${down}${early}`;
  const inside = (
    <>
      <small>
        {Number(date.slice(8))}
        {d.early_close === true && " ½"}
      </small>
      <b>{shown.text}</b>
    </>
  );
  // A session the loop ran, or one with a close, has a page to open.
  return onOpen !== null && (d.net !== undefined || d.partial !== undefined || d.unrecorded === true || now) ? (
    <button
      type="button"
      className={cls}
      style={style}
      title={said}
      aria-label={`${said}. Open this session`}
      onClick={() => onOpen(date, "summary")}
    >
      {inside}
    </button>
  ) : (
    <span className={cls} title={said}>
      {inside}
    </span>
  );
}

export function SessionsCalendarCard({
  rows,
  days,
  today,
  open,
  marksFailed,
  onOpen,
}: {
  rows: MeicSessionRow[];
  /** Null while the calendar's marks load: a holiday must not read unknown and then turn. */
  days: SessionDay[] | null;
  today: string;
  open: boolean;
  marksFailed: boolean;
  onOpen: OpenDay;
}) {
  const all = calendarWeeks(days ?? []);
  const weeks = all.slice(-MAX_WEEKS);
  const max = Math.max(...weeks.flatMap((w) => w.cells.map((d) => Math.abs(d?.net ?? 0))), 1);
  const count = new Map(rows.map((r) => [r.date, r.condors]));
  const cls = `ss-cal ${weeks.length >= MANY_WEEKS ? "is-many" : ""} ${weeks.length >= LONG_WEEKS ? "is-long" : ""}`;
  return (
    <Card
      title="Net by session"
      collapseKey="meic-sessions-calendar"
      className="lv-12 ss-card"
      help={CAL_HELP}
      warnings={
        <>
          {all.length > weeks.length && <span className="chip">newest {MAX_WEEKS} weeks</span>}
          {marksFailed && (
            <WarnChip label="days unmarked" title="The market's days did not load">
              <p>Holidays and sessions that closed nothing read — here until they do. The nets are right.</p>
            </WarnChip>
          )}
        </>
      }
    >
      {days === null ? (
        <CardWait shape="chart" height="20rem" />
      ) : (
        <div className={cls} style={{ "--ss-weeks": weeks.length } as CSSProperties}>
          <span className="ss-ax" />
          {WEEKDAYS.map((w) => (
            <span key={w} className="ss-ax">
              {w}
            </span>
          ))}
          <span className="ss-ax">Week</span>
          {weeks.map((w) => [
            <span key={w.monday} className="ss-ax is-week">
              {shortDay(w.monday).replace(/, \d{4}$/, "")}
            </span>,
            ...w.cells.map((d, i) => {
              const date = addDays(w.monday, i);
              return (
                <DayCell key={date} date={date} d={d} max={max} today={today} open={open} condorsOn={count.get(date)} onOpen={onOpen} />
              );
            }),
            <span
              key={`${w.monday}-net`}
              className="ss-ax is-net"
              role="img"
              aria-label={`week of ${shortDay(w.monday)}: ${w.unrecorded ? "n/r" : w.net === null ? "nothing closed" : columnShort(w.net, 1)}`}
            >
              {w.unrecorded ? (
                NR
              ) : w.net === null ? (
                <span className="muted">—</span>
              ) : (
                <span className={tone(w.net)}>
                  <Two v={w.net} />
                </span>
              )}
            </span>,
          ])}
        </div>
      )}
    </Card>
  );
}

/* --- where the net comes from ----------------------------------------------- */

const FACES = ["per condor", "total"] as const;

const CUTS_HELP: CardHelpContent = {
  title: "The same condors, cut by how they were entered",
  body: (
    <>
      <HelpSection title="The figures">
        <p>
          Net each is the average net of a condor in the group; total is what the group added to the net above. Entry hour is Eastern time.
          Short-call delta is the one recorded at entry.
        </p>
      </HelpSection>
      <HelpSection title="Too thin">
        <p>
          A cut with one group has nothing to compare, and a group under 2% of the condors is too small to read beside the others. Both are
          left out and listed on the chip.
        </p>
      </HelpSection>
    </>
  ),
};

/** A ledger bucket in words: `0.10-0.15` → "0.10 to 0.15", `5-wide` → "5 wide", `10:00-11:00` → "10:00". */
export function bucketName(b: string): string {
  return b
    .replace(/ \*$/, "")
    .replace(/^<(.+)$/, "Under $1")
    .replace(/^>=(.+)$/, "$1 or more")
    .replace(/^(\d\d:\d\d)-\d\d:\d\d$/, "$1")
    .replace(/^(0\.\d+)-(0\.\d+)$/, "$1 to $2")
    .replace(/-wide$/, " wide")
    .replace(/^unknown$/, "Not recorded");
}

const faceValue = (r: BreakdownRow, face: string) =>
  r.avgNet === null ? null : Math.round((face === "total" ? r.avgNet * r.trades : r.avgNet) * 100) / 100;

const size = (b: string) => (b.startsWith("<") ? -1 : parseFloat(b.replace(/^>=/, "")) || 0);

export interface EntryCut {
  title: string;
  rows: BreakdownRow[];
}

/** The cuts with groups to compare, and in words the ones too thin to read. */
export function readableCuts(cuts: EntryCut[]): { kept: EntryCut[]; cutsOut: string[]; groupsOut: string[]; thinGroups: number } {
  const kept: EntryCut[] = [];
  const cutsOut: string[] = [];
  const groupsOut: string[] = [];
  let thinGroups = 0;
  for (const c of cuts) {
    if (c.rows.length === 0) continue;
    const f = foldThinBuckets(c.rows);
    const said = (r: BreakdownRow) => `${bucketName(r.bucket)} (${condors(r.trades)} over ${plural(r.sessions, "session")})`;
    const thin = f.thin.map(said);
    if (powerNote(f.kept) === null) {
      kept.push({ title: c.title, rows: f.kept });
      thinGroups += thin.length;
      if (thin.length > 0) groupsOut.push(`${c.title}: ${thin.join(", ")}`);
    } else cutsOut.push(`${c.title}: ${[...f.kept.map(said), ...thin].join(", ")}`);
  }
  return { kept, cutsOut, groupsOut, thinGroups };
}

export function CutsCard({ cuts, loading, failed = false }: { cuts: EntryCut[]; loading: boolean; failed?: boolean }) {
  const [face, , setFace] = useFace("meic-sessions-cuts", FACES);
  const { kept, cutsOut, groupsOut, thinGroups } = readableCuts(cuts);
  const max = Math.max(...kept.flatMap((c) => c.rows.map((r) => Math.abs(faceValue(r, face) ?? 0))), 0.01);
  const label = [cutsOut.length > 0 ? plural(cutsOut.length, "cut") : "", thinGroups > 0 ? plural(thinGroups, "group") : ""]
    .filter(Boolean)
    .join(", ");
  return (
    <Card
      title="By how it was entered"
      collapseKey="meic-sessions-cuts"
      className="lv-12 ss-card"
      help={CUTS_HELP}
      controls={<Pick label="figure" options={FACES} value={face} onPick={setFace} />}
      warnings={
        label === "" ? undefined : (
          <WarnChip tone="plain" label={`${label} too thin`} title="Too thin to read">
            {[...cutsOut, ...groupsOut].map((w) => (
              <p key={w}>{w}</p>
            ))}
          </WarnChip>
        )
      }
    >
      {loading ? (
        <CardWait shape="table" height="20rem" />
      ) : failed && cuts.every((c) => c.rows.length === 0) ? (
        <p className="ts-empty">the cuts could not be read</p>
      ) : kept.length === 0 ? (
        <p className="muted">nothing here has two groups to compare yet</p>
      ) : (
        <div className="ss-cuts">
          {kept.map((c) => (
            <table key={c.title} className="ss-cut">
              <thead>
                <tr>
                  <th scope="col">{c.title}</th>
                  <th scope="col" className="ss-n">
                    Condors
                  </th>
                  <th scope="col">Won</th>
                  <th aria-hidden="true" className="ss-bar" />
                  <th scope="col">{face === "total" ? "Net" : "Net each"}</th>
                </tr>
              </thead>
              <tbody>
                {c.rows.map((r) => {
                  const v = faceValue(r, face);
                  return (
                    <tr key={r.bucket}>
                      <th scope="row">
                        {bucketName(r.bucket)}
                        {r.bucket.endsWith(" *") && (
                          <>
                            {" "}
                            <WarnChip label="*" title="Off-session">
                              Outside 09:00 to 16:00 ET: paper replay or practice, not a session entry.
                            </WarnChip>
                          </>
                        )}
                      </th>
                      <td title={`over ${plural(r.sessions, "session")}`}>{fmtCount(r.trades)}</td>
                      <td className="ss-quiet">{r.winPct === null ? NR : `${Math.round(r.winPct)}%`}</td>
                      <td className="ss-bar">
                        <ZeroBar v={v} max={max} />
                      </td>
                      <td>
                        <Cash v={v} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          ))}
        </div>
      )}
      <Foot>
        <More to="/meic/regime">Regime cuts</More>
        <More to="/meic/arms">Arms</More>
      </Foot>
    </Card>
  );
}

/* --- every session ----------------------------------------------------------- */

const PAGE = 20;

const ENDING_WORDS: Record<MeicEnding, string> = {
  expired: "expired worthless",
  stopped: "stopped",
  settled: "settled in the money",
  early: "closed early",
  part: "one side still held",
};

const TABLE_HELP: CardHelpContent = {
  title: "A line each session",
  body: (
    <>
      <HelpSection title="The money">
        <p>
          Gross less fees and settlement is the net. Won counts the condors whose own net is above zero, so one stopped for less than its
          premium can be won. Press a session to see its trades.
        </p>
      </HelpSection>
      <HelpSection title="Ended">
        <p>
          How the session&apos;s condors ended, by count. Closed early and one side still held share a gray bar; hover it for the numbers.
          Where a session never recorded settlement apart from its fees, settlement reads n/r and is inside the fees.
        </p>
      </HelpSection>
    </>
  ),
};

const SORTS: Record<string, (r: MeicSessionRow) => number | string | null> = {
  date: (r) => r.date,
  condors: (r) => r.condors,
  won: (r) => r.won,
  gross: (r) => r.gross,
  // As the column reads: a cost is cash out.
  fees: (r) => (r.fees === null ? null : -r.fees),
  settlement: (r) => (r.settlementFees === null ? null : -r.settlementFees),
  net: (r) => r.net,
};

/** The page of the sorted rows an offset lands on: every row is ranked, and a scope that shrank ends sooner. */
export function sessionsPage(
  rows: MeicSessionRow[],
  by: Omit<SortState, "toggle">,
  offset: number,
): { at: number; shown: MeicSessionRow[] } {
  const at = Math.min(offset, Math.max(0, Math.ceil(rows.length / PAGE) - 1) * PAGE);
  return { at, shown: sortRows(rows, { ...by, toggle: () => undefined }, SORTS).slice(at, at + PAGE) };
}

export function SessionsTable({ rows, onOpen }: { rows: MeicSessionRow[]; onOpen: OpenDay }) {
  const [by, setBy] = useState<Omit<SortState, "toggle">>({ key: "date", dir: "desc" });
  const [offset, setOffset] = useState(0);
  const sort: SortState = {
    ...by,
    toggle: (key) => {
      setBy({ key, dir: by.key === key && by.dir === "desc" ? "asc" : "desc" });
      setOffset(0);
    },
  };
  const { at, shown } = sessionsPage(rows, by, offset);
  const ended = (["expired", "stopped", "settled", "early", "part"] as const).filter((e) =>
    rows.some((r) => r.endings.some((x) => x.ending === e)),
  );
  const dated = by.key === "date" && by.dir === "desc";
  return (
    <Card title="Every session" collapseKey="meic-sessions-table" className="lv-12 ss-card" help={TABLE_HELP}>
      <ul className="mt-legend">
        {ended.map((e) => (
          <li key={e}>
            <i className={ENDING_CLASS[e]} />
            {ENDING_WORDS[e]}
          </li>
        ))}
      </ul>
      <table className="ss-table">
        <thead>
          <tr>
            <SortTh label="Session" k="date" sort={sort} />
            <SortTh label="Condors" k="condors" sort={sort} className="ss-n" />
            <SortTh label="Won" k="won" sort={sort} />
            <th className="ss-ended">Ended</th>
            <SortTh label="Gross" k="gross" sort={sort} className="ss-part" />
            <SortTh label="Fees" k="fees" sort={sort} className="ss-part" />
            <SortTh label="Settlement" k="settlement" sort={sort} className="ss-part" />
            <SortTh label="Net" k="net" sort={sort} />
          </tr>
        </thead>
        <tbody>
          {shown.map((r) => {
            const said = r.endings.map((e) => `${fmtCount(e.trades)} ${ENDING_WORDS[e.ending]}`).join(", ");
            return (
              <tr key={r.date} onClick={() => onOpen(r.date, "history")}>
                <td className="ss-date">
                  <button
                    type="button"
                    aria-label={`${dayLabel(r.date)}, open its closed trades`}
                    onClick={(e) => {
                      e.stopPropagation();
                      onOpen(r.date, "history");
                    }}
                  >
                    {dayLabel(r.date)}
                  </button>
                </td>
                <td className="ss-n ss-quiet">{fmtCount(r.condors)}</td>
                <td className="ss-wins">
                  {r.won === null ? NR : fmtCount(r.won)}
                  <span className="ss-word"> of {fmtCount(r.condors)} won</span>
                </td>
                <td className="ss-ended">
                  <div className="mt-stack" role="img" aria-label={said} title={said}>
                    {r.endings.map((e) => (
                      <i key={e.ending} className={ENDING_CLASS[e.ending]} style={{ flexGrow: e.trades }} />
                    ))}
                  </div>
                </td>
                <td className="ss-part">
                  <Cash v={r.gross} />
                </td>
                <td className="ss-part ss-cost">
                  <Cost v={r.fees} />
                </td>
                <td className="ss-part ss-cost">
                  <Cost v={r.settlementFees} />
                </td>
                <td className="ss-net">
                  <Cash v={r.net} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <div className="ss-pager">
        <span>
          {fmtCount(at + 1)} to {fmtCount(at + shown.length)} of {fmtCount(rows.length)}
        </span>
        {rows.length > PAGE && (
          <span>
            <button type="button" disabled={at === 0} onClick={() => setOffset(at - PAGE)}>
              ‹ {dated ? "Newer" : "Previous"}
            </button>
            <button type="button" disabled={at + PAGE >= rows.length} onClick={() => setOffset(at + PAGE)}>
              {dated ? "Older" : "Next"} ›
            </button>
          </span>
        )}
      </div>
    </Card>
  );
}

/* --- the tab ------------------------------------------------------------------ */

export function MeicSessionsTab(
  p: MeicHeadProps & {
    scope: MeicScope;
    /** False until the page knows its era: the reads wait. */
    ready: boolean;
    /** Arms this scope leaves out of its figures. */
    apart: boolean;
    onOpen: OpenDay;
  },
) {
  const { mode, scope, onOpen } = p;
  const q = useSessions(mode, scope, p.ready);
  const deep = useDeep(mode, scope.symbol, scope.profile, scope.era, p.ready);
  // Every era: the marks are dates, and the page's era may reach past the current one. Read from the
  // first draw, beside the sessions and not after them: it is the slower of the two.
  const perf = useModulePerformance("meic", "ALL", mode);
  const rows = q.data?.sessions;
  const today = etToday();
  const groups = perf.data?.groups;
  const market = useMarketHolidays();
  // The arms' calendars end at the loop's last run; the market's own days carry on to today.
  const marks = useMemo(
    () => [
      ...(groups ?? []).map((g) => g.calendar ?? []),
      (market.data?.holidays ?? []).map((date): SessionDay => ({ date, holiday: true })),
      (market.data?.earlyCloses ?? []).map((date): SessionDay => ({ date, early_close: true })),
    ],
    [groups, market.data],
  );
  const now = marketDay(today, etTimeOfDay(Date.now()), marks.flat());
  // An arm no longer trading ends at its last day; the others run to today.
  const picked = scope.profile === null ? undefined : groups?.find((g) => g.tag === scope.profile);
  const until = picked === undefined ? null : calendarUntil(picked);
  const days = useMemo(() => {
    const all = scopedSessionDays(rows ?? [], marks, until ?? today);
    return until === null ? all : all.filter((d) => d.date <= until);
  }, [rows, marks, until, today]);
  const d = deep.data;
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout">
      <Section concept="stand" tag={null} question="Which sessions are these?">
        <HeadCard p={p} apart={p.apart} stale={(q.isError && rows !== undefined) || (deep.failed && deep.data !== undefined)} />
      </Section>
      {q.isError && rows === undefined && (
        <p className="ts-empty">the ledger could not be read: {q.error instanceof Error ? q.error.message : "unknown error"}</p>
      )}
      {rows === undefined && !q.isError && <CardWait shape="page" />}
      {rows !== undefined && rows.length === 0 && <p className="ts-empty">no session has closed a trade in this scope</p>}
      {rows !== undefined && rows.length > 0 && (
        <>
          <Section concept="stand" tag={null} question="What did they add up to?">
            <MadeCard rows={rows} onOpen={onOpen} />
            <PeriodCard rows={rows} today={today} marketClosed={now.closed} whole={scope.era === "ALL" ? "Every era" : "Whole era"} />
          </Section>
          <Section concept="hist" tag={null} question="Which days made money?">
            <SessionsCalendarCard
              rows={rows}
              days={perf.isLoading || market.isLoading ? null : days}
              today={today}
              open={now.open}
              marksFailed={perf.isError || market.isError || market.data?.available === false}
              onOpen={onOpen}
            />
          </Section>
          <Section concept="edge" tag={null} question="Where does the net come from?">
            <CutsCard
              loading={deep.loading}
              failed={deep.failed}
              cuts={[
                { title: "Weekday", rows: d?.byWeekday ?? [] },
                { title: "Entry hour", rows: d?.byHour ?? [] },
                { title: "Short-call delta", rows: [...(d?.byDelta ?? [])].sort((a, b) => size(a.bucket) - size(b.bucket)) },
                { title: "Wing width", rows: [...(d?.byWing ?? [])].sort((a, b) => size(a.bucket) - size(b.bucket)) },
                { title: "Symbol", rows: d?.bySymbol ?? [] },
              ]}
            />
          </Section>
        </>
      )}
      {/* The live ledger alone: a paper account has no broker balance to draw. */}
      {mode === "live" && (
        <Section concept="stand" tag={null} question="What is the account worth?">
          <Card
            title="Account value (NLV)"
            collapseKey="meic-sessions-nlv"
            className="lv-12"
            help={NLV_HELP}
            warnings={<span className="chip">whole account</span>}
          >
            {deep.loading ? (
              <CardWait shape="chart" height="10rem" />
            ) : d === undefined ? (
              <p className="ts-empty">the balances could not be read</p>
            ) : (
              <NlvChart points={d.nlv} />
            )}
          </Card>
        </Section>
      )}
      {rows !== undefined && rows.length > 0 && (
        <Section concept="hist" tag={null} question="How did each session end?">
          <SessionsTable key={`${mode}|${scope.symbol ?? ""}|${scope.profile ?? ""}|${scope.era ?? ""}`} rows={rows} onOpen={onOpen} />
        </Section>
      )}
    </div>
  );
}

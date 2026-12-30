/**
 * The ladder's decisions tab: whether a price reached a buy step with no lot bought, what the loop did, and
 * whether it was watching all day; live or paper. Every price, dollar and minute is the module's (`cli
 * decisions`), and so is each skip and each order's ending; the page only counts those rows. The day's cards belong to the session in the header; a "since" card runs from the first order
 * to now. Read only.
 */
import { useId, useState, type ReactNode } from "react";
import type {
  BridgedResult,
  LadderAlertRow,
  LadderArmStep,
  LadderDecisions,
  LadderDecisionsArm,
  LadderLane,
  LadderLiveDecisions,
  LadderLiveStep,
  LadderLogEntry,
  LadderOrderRow,
  LadderWatchGap,
  TradingMode,
} from "@console/shared";
import { useLadder, useLadderDecisions, useLadderLive, useLadderLiveDecisions } from "../../lib/api";
import { clock12 } from "../../lib/earningsToday";
import { plural } from "../../lib/format";
import { armWords, byArmOrder, waitWords } from "../../lib/ladderWords";
import { Card } from "../../components/DataTable";
import { CardWait } from "../../components/CardWait";
import { ModalShell } from "../../components/ModalShell";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { Lead } from "../Live/PortfolioCards";
import { Legend, NR, ROWS, Rows, ShowAll, help, shortDay } from "../Earnings/EarningsParts";
import { Foot, More, dayLabel } from "../Meic/SummarySlide";
import { DayCalendar, DayStepper, useDayParam } from "./LadderDay";
import { LadderHead, Unread } from "./LadderHead";
import {
  alertWords,
  byEnd,
  endWords,
  foldGaps,
  gapWords,
  holdWords,
  logWords,
  lowReached,
  paperSays,
  reasonWords,
  stepWords,
} from "./ladderDecisionWords";

const p2 = (v: number) => v.toFixed(2);
const at12 = (hm: string | null) => (hm === null ? "n/r" : clock12(hm));
const pc = (v: number) => `${v.toFixed(2)}%`;
const toMin = (hm: string) => Number(hm.slice(0, 2)) * 60 + Number(hm.slice(3, 5));
/** "8:15 AM – 9:02 AM". */
const stretch = (g: { from: string; to: string }) => `${clock12(g.from)} – ${clock12(g.to)}`;

/** A day as a card or a question names it: "today", or its date. */
const isToday = (d: { date: string; today: { date: string } }) => d.date === d.today.date;
const onDay = (d: { date: string; today: { date: string } }) => (isToday(d) ? "today" : `on ${shortDay(d.date)}`);

const PAGE_HELP = help("Ladder decisions", [
  ["A buy step", "A price at which the ladder would buy its next lot. Each step is a set percentage under the one before."],
  [
    "A skipped buy",
    "The price reached the next step and no lot was bought there. It counts once for each fund on each day, half days left out.",
  ],
  [
    "One session, or since the start",
    "The arrows and the date pick the session. A card that says since runs from the first order to now, whichever session is shown.",
  ],
]);

/** The tab's header: the shared one, with the session's stepper, and live's alerts. */
export function LadderDecisionsHead({ mode, onMode, arm }: { mode: TradingMode; onMode: (m: TradingMode) => void; arm: string | null }) {
  const date = useDayParam();
  return (
    <LadderHead title="Ladder decisions" help={PAGE_HELP} mode={mode} onMode={onMode}>
      {mode === "live" ? <LiveControls date={date} /> : <PaperControls date={date} arm={arm} />}
    </LadderHead>
  );
}

function PaperControls({ date, arm }: { date: string | null; arm: string | null }) {
  const d = useLadderDecisions(date).data?.data ?? null;
  if (d === null) return null;
  return (
    <DayStepper
      sessions={d.sessions}
      date={d.date}
      calendar={(close) => <DayCalendar arm={pickedArm(d, arm)?.arm ?? null} date={d.date} latest={d.sessions.latest} close={close} />}
    />
  );
}

function LiveControls({ date }: { date: string | null }) {
  const d = useLadderLiveDecisions(date).data?.data ?? null;
  if (d === null) return null;
  return (
    <>
      <DayStepper
        sessions={d.sessions}
        date={d.date}
        calendar={(close) => <DayCalendar arm={d.arm} date={d.date} latest={d.sessions.latest} close={close} mode="live" />}
      />
      {d.alerts.length > 0 && <AlertsChip alerts={d.alerts} today={d.today.date} />}
    </>
  );
}

/* ---------------------------------------------------------------- the dialogs */

export const MoreButton = ({ n, onOpen, children }: { n: number; onOpen: () => void; children: ReactNode }) => (
  <button type="button" className="pf-more" aria-haspopup="dialog" onClick={onOpen}>
    {children} <span className="pf-more-k">{n}</span> <span aria-hidden="true">›</span>
  </button>
);
const ChipButton = ({ tone, onOpen, children }: { tone: "warn" | "bad"; onOpen: () => void; children: ReactNode }) => (
  <button type="button" className={`chip chip-${tone} lc-chip`} aria-haspopup="dialog" onClick={onOpen}>
    {children} <span aria-hidden="true">›</span>
  </button>
);

export function ListDialog({
  kick,
  title,
  wide = false,
  onClose,
  children,
}: {
  kick: string;
  title: string;
  /** For a table of figures. */
  wide?: boolean;
  onClose: () => void;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <ModalShell wrap="help-wrap" scrim="help-scrim" className={wide ? "help-box is-wide" : "help-box"} labelledBy={id} onClose={onClose}>
      <div className="help-head">
        <div>
          <div className="help-kick">Ladder · {kick}</div>
          <h3 id={id} className="help-title">
            {title}
          </h3>
        </div>
        <button type="button" className="help-x" aria-label="Close" onClick={onClose}>
          ×
        </button>
      </div>
      <div className="help-body">{children}</div>
      <div className="help-foot">Esc closes</div>
    </ModalShell>
  );
}

function AlertsChip({ alerts, today }: { alerts: LadderAlertRow[]; today: string }) {
  const [open, setOpen] = useState(false);
  const now = alerts.filter((a) => a.date === today).length;
  const before = alerts.length - now;
  const words =
    now === 0
      ? `${plural(before, "alert")} before today`
      : `${plural(now, "alert")} today${before > 0 ? `, ${String(before)} earlier` : ""}`;
  return (
    <>
      <ChipButton tone={now > 0 ? "bad" : "warn"} onOpen={() => setOpen(true)}>
        {words}
      </ChipButton>
      {open && (
        <ListDialog kick="live" title="Alerts" onClose={() => setOpen(false)}>
          <ul className="ey-rows lc-list">
            {alerts.map((a, i) => (
              <li key={i}>
                <span className="ey-n muted">
                  {shortDay(a.date)}
                  <br />
                  {at12(a.at)}
                </span>
                <span>
                  <b>
                    {a.symbol === null ? "" : `${a.symbol}: `}
                    {alertWords(a.code)}
                  </b>
                  {a.checks > 1 && (
                    <small>
                      {plural(a.checks, "check")}, to {at12(a.to)}
                    </small>
                  )}
                </span>
              </li>
            ))}
          </ul>
        </ListDialog>
      )}
    </>
  );
}

function OrderList({ orders, end }: { orders: readonly LadderOrderRow[]; end: string }) {
  return (
    <ul className="ey-rows lc-list is-orders">
      {orders.map((o, i) => (
        <li key={i}>
          <span className="ey-n muted">
            {o.placed_date === null ? "n/r" : shortDay(o.placed_date)}
            <br />
            {at12(o.placed_at)}
          </span>
          <span className="ey-n">
            {o.side === "sell" ? "Sell" : "Buy"} {o.shares} {o.symbol} at {p2(o.price)}
          </span>
          <span>{endWords(o.end, end)}</span>
        </li>
      ))}
    </ul>
  );
}

/* ---------------------------------------------------------------- the log */

function LogRows({ log, live }: { log: readonly LadderLogEntry[]; live: boolean }) {
  return (
    <ul className="ey-rows lc-log">
      {log.map((e, i) => {
        const w = logWords(e, live);
        return (
          <li key={i}>
            <span className="ey-n muted">{at12(e.at)}</span>
            <span className={`lc-kind is-${w.tone}`}>{w.kind}</span>
            <span>
              <b className="ey-n">{w.what}</b>
              {w.more !== "" && <small>{w.more}</small>}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

/** The log without its daily notes, and without a "no buy" that an alert beside it already says. Exported for its tests. */
export const mainLog = (log: readonly LadderLogEntry[]): LadderLogEntry[] =>
  log.filter(
    (e) =>
      !e.routine && !(e.kind === "no_buy" && log.some((x) => x.kind === "alert" && x.code === e.code && x.at === e.at && x.to === e.to)),
  );

const LOG_HELP = help("The log", [
  [
    "What it lists",
    "Every buy and sale of the session, every order live sent or cancelled, and what kept it from buying. The newest is last. An order placed or cancelled more than once shows the first time and the last.",
  ],
  [
    "Left out here",
    "Notes it writes every day whatever happened: orders cancelled when the hours end, a quote that came late, checks outside the buying hours, and the lot cap live notes for the step past its last one. The full log has them.",
  ],
]);

function LogCard({
  d,
  log,
  live,
  who,
  className,
}: {
  d: LadderDecisions | LadderLiveDecisions;
  log: readonly LadderLogEntry[];
  live: boolean;
  /** The paper arm whose log it is. */
  who?: string;
  className: string;
}) {
  const [all, setAll] = useState(false);
  const main = mainLog(log);
  const day = isToday(d) ? "Today's log" : `Log, ${shortDay(d.date)}`;
  const title = who === undefined ? day : `${day}: ${who}`;
  return (
    <Card
      title={title}
      collapseKey="ladder-decisions-log"
      className={className}
      help={LOG_HELP}
      warnings={<span className="chip">newest last</span>}
    >
      {main.length === 0 ? (
        <Lead value="Nothing" unit="to log">
          {log.length === 0 ? "It bought, sold and noted nothing." : "Only the notes it writes every day."}
        </Lead>
      ) : (
        <LogRows log={main} live={live} />
      )}
      <Foot>
        {log.length > main.length && (
          <MoreButton n={log.length} onOpen={() => setAll(true)}>
            Every entry
          </MoreButton>
        )}
        <More to="/ladder/summary">Today</More>
      </Foot>
      {all && (
        <ListDialog kick={live ? "live" : "paper"} title={`Every entry, ${dayLabel(d.date)}`} onClose={() => setAll(false)}>
          <LogRows log={log} live={live} />
        </ListDialog>
      )}
    </Card>
  );
}

/* ---------------------------------------------------------------- the loop through the day */

const WATCH_HELP = help("The loop through the day", [
  ["A minute checked in full", "The loop ran in that minute and could read everything it needs."],
  [
    "A gap",
    "A stretch with no check, or one where the broker could not be read. Two checks more than two and a half minutes apart leave a gap between them.",
  ],
  [
    "Trouble that came and went",
    "Live records its first minute, its last and how many checks it was on, not which ones. The two minutes are drawn, and the count is then the most that can have been checked in full.",
  ],
  ["When an order rested", "An order placed more than twice in a day shows its first stretch and its last."],
  ["A half day", "The day's hours end at 5:00 PM, when extended trading does."],
]);

interface LaneRow {
  key: string;
  name: string;
  sub: string;
  said: string;
  marks: Array<{ from: string; to: string; cls: string; title: string }>;
  fills?: string[];
}

/** Hours for the axis: every second even hour inside the day. */
const axisHours = (from: number, to: number) => {
  const out: number[] = [];
  for (let h = Math.ceil(from / 120) * 2; h * 60 < to; h += 2) if (h * 60 - from >= 45 && to - h * 60 >= 45) out.push(h);
  return out;
};

function Lanes({ lanes, hours, now }: { lanes: LaneRow[]; hours: { start: string; end: string }; now: string | null }) {
  const [a, z] = [toMin(hours.start), toMin(hours.end)];
  const x = (hm: string) => (Math.min(Math.max(toMin(hm) - a, 0), z - a) / (z - a)) * 100;
  return (
    <div className="lc-lanes">
      {lanes.map((l) => (
        <div key={l.key} className="lc-lane">
          <span className="lc-name">
            <b className="ey-n">{l.name}</b>
            <small>{l.sub}</small>
          </span>
          <span className="lc-line" role="img" aria-label={`${l.name}: ${l.said}`}>
            {l.marks.map((m, i) => (
              <i key={i} className={m.cls} title={m.title} style={{ left: pc(x(m.from)), width: pc(x(m.to) - x(m.from)) }} />
            ))}
            {l.fills?.map((f) => (
              <i key={f} className="is-fill" title={`filled at ${clock12(f)}`} style={{ left: pc(x(f)) }} />
            ))}
            {now !== null && <i className="is-now" style={{ left: pc(x(now)) }} />}
          </span>
        </div>
      ))}
      <div className="lc-lane is-axis" aria-hidden="true">
        <span />
        <span className="lc-line">
          {axisHours(a, z).map((h) => (
            <em key={h} style={{ left: pc(((h * 60 - a) / (z - a)) * 100) }}>
              {(h % 12 || 12).toString()} {h < 12 ? "AM" : "PM"}
            </em>
          ))}
        </span>
      </div>
    </div>
  );
}

/** One lane of checks: the watched time, with what was missed drawn over it. */
function checkLane(key: string, name: string, sub: string, w: { from: string; to: string }, gaps: readonly LadderWatchGap[]): LaneRow {
  return {
    key,
    name,
    sub,
    said: gaps.length === 0 ? "nothing missed" : `missed ${gaps.map(stretch).join(", ")}`,
    marks: [
      ...(w.from === w.to ? [] : [{ from: w.from, to: w.to, cls: "is-checked", title: stretch(w) }]),
      ...gaps.map((g) => ({ from: g.from, to: g.to, cls: "is-missed", title: `${stretch(g)}: ${gapWords(g.kind)}` })),
    ],
  };
}

/** The line at now, only while the day's hours run. */
const nowLine = (d: LadderDecisions | LadderLiveDecisions) => (isToday(d) && d.watch.to < d.watch.until ? d.watch.to : null);

function WatchLead({ d, children }: { d: LadderDecisions | LadderLiveDecisions; children: ReactNode }) {
  const w = d.watch;
  return w.minutes === 0 ? (
    <Lead value="Not started" unit="">
      The day&apos;s hours start at {clock12(d.hours.start)}.
    </Lead>
  ) : (
    <Lead value={`${String(w.full)} of ${String(w.minutes)}`} unit="">
      {children}
    </Lead>
  );
}

const GapsChip = ({ gaps }: { gaps: ReturnType<typeof foldGaps> }) =>
  gaps.length === 0 ? null : (
    <WarnChip label={plural(gaps.length, "gap")} title="Missed">
      {gaps.slice(0, 6).map((g) => (
        <p key={`${g.from}${g.to}`}>
          {stretch(g)}: {g.kinds.map(gapWords).join(" ")}
        </p>
      ))}
      {gaps.length > 6 && <p>And {gaps.length - 6} more.</p>}
    </WarnChip>
  );

const laneSub = (l: LadderLane) => (l.price === null ? (l.side === "buy" ? "any step" : "") : `at ${p2(l.price)}`);

function LiveWatchCard({ d }: { d: LadderLiveDecisions }) {
  const gaps = foldGaps(d.watch.gaps);
  // What the missed stretches already say is not said twice.
  const missed = new Set(d.watch.gaps.map((g) => g.kind));
  const stops = d.log.filter((e) => e.kind === "no_buy" && !e.routine && !missed.has(e.code ?? ""));
  const many = new Set(d.watch.lanes.map((l) => l.symbol)).size > 1;
  let sell = 0;
  const lanes: LaneRow[] = d.watch.lanes.map((l, i) => {
    const which = l.side === "buy" ? "Buy orders" : `Sell, lot ${String((sell += 1))}`;
    return {
      key: `${String(i)}${l.lot ?? l.symbol}`,
      name: which,
      sub: [many ? l.symbol : "", laneSub(l)].filter((x) => x !== "").join(" "),
      said: [
        l.spans.length === 0 ? "" : `resting ${l.spans.map(([a, b]) => stretch({ from: a, to: b })).join(", ")}`,
        l.fills.length === 0 ? "" : `filled ${l.fills.map(clock12).join(", ")}`,
      ]
        .filter((x) => x !== "")
        .join("; "),
      marks: l.spans.map(([from, to]) => ({ from, to, cls: "is-resting", title: `resting ${stretch({ from, to })}` })),
      fills: l.fills,
    };
  });
  const fills = d.watch.lanes.some((l) => l.fills.length > 0);
  return (
    <Card
      title="The loop through the day"
      collapseKey="ladder-decisions-watch"
      className="lv-12 pf-cq"
      help={WATCH_HELP}
      warnings={<GapsChip gaps={gaps} />}
    >
      <WatchLead d={d}>
        minutes checked in full{d.watch.scattered.length > 0 ? " at most" : ""}, {clock12(d.watch.from)} to {clock12(d.watch.to)}
      </WatchLead>
      <Lanes
        lanes={[checkLane("checks", "Loop checks", "one per minute", d.watch, d.watch.gaps), ...lanes]}
        hours={{ start: d.hours.start, end: d.watch.until }}
        now={nowLine(d)}
      />
      <Legend
        items={[
          ["lc-key-checked", "checked"],
          ...(lanes.length > 0 ? ([["lc-key-resting", "order resting"]] as Array<[string, string]>) : []),
          ...(fills ? ([["lc-key-fill", "filled"]] as Array<[string, string]>) : []),
          ...(gaps.length > 0 ? ([["lc-key-missed", "missed"]] as Array<[string, string]>) : []),
        ]}
      />
      {(gaps.length > 0 || stops.length > 0) && (
        <div className="lc-two">
          {gaps.length > 0 && (
            <section>
              <h4>Missed</h4>
              <GapRows gaps={gaps} />
              {d.watch.scattered.length > 0 && (
                <ul className="ey-rows lc-gaps">
                  {d.watch.scattered.map((s) => (
                    <li key={`${s.kind}${s.symbol ?? ""}`}>
                      <span className="ey-n muted">{stretch(s)}</span>
                      <span>
                        {s.symbol === null ? "" : `${s.symbol}: `}
                        {gapWords(s.kind)} <small>On {plural(s.checks, "check")} in this time; which ones is not recorded.</small>
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}
          {stops.length > 0 && (
            <section>
              <h4>What stopped buys</h4>
              <ul className="ey-rows lc-gaps">
                {stops.map((e, i) => {
                  const w = logWords(e, true);
                  return (
                    <li key={i}>
                      <span className="ey-n muted">{at12(e.at)}</span>
                      <span>
                        {w.what} {w.more !== "" && <small>{w.more}</small>}
                      </span>
                    </li>
                  );
                })}
              </ul>
            </section>
          )}
        </div>
      )}
      <Foot>
        <More to="/ladder/summary">Today</More>
      </Foot>
    </Card>
  );
}

function GapRows({ gaps }: { gaps: ReturnType<typeof foldGaps> }) {
  const [all, setAll] = useState(false);
  return (
    <>
      <ul className="ey-rows lc-gaps">
        {(all ? gaps : gaps.slice(0, ROWS)).map((g) => (
          <li key={`${g.from}${g.to}`}>
            <span className="ey-n muted">{stretch(g)}</span>
            <span>{g.kinds.map(gapWords).join(" ")}</span>
          </li>
        ))}
      </ul>
      <ShowAll all={all} n={gaps.length} onToggle={() => setAll((v) => !v)} />
    </>
  );
}

/* ---------------------------------------------------------------- live: the steps */

const STEPS_HELP = help("Buys skipped in the session", [
  ["The steps", "The prices at which live would buy its lots that session, the highest first. The day's low says which ones were reached."],
  ["Skipped", "The price reached the next step and live bought no lot there. Only the first such step counts."],
  ["The price", "The lowest ask and the latest bid the paper loop recorded in live's own hours."],
]);

const STEP_SHOWN = 2;

/** The steps the price got to and the next two, then the rest as one row. Exported for its tests. */
export function shownSteps(steps: readonly LadderLiveStep[], low: number | null): [LadderLiveStep[], LadderLiveStep[]] {
  const far = steps.filter((s) => s.state === "waiting" && !lowReached(low, s.price));
  const rest = far.length > STEP_SHOWN + 1 ? far.slice(STEP_SHOWN) : [];
  return [steps.filter((s) => !rest.includes(s)), rest];
}

type LiveFund = LadderLiveDecisions["funds"][number];

/** The labels that fit under the line without touching: the close first, then the highest step down. */
export function labelled(marks: readonly number[], at: (v: number) => number, apart = 13): number[] {
  const kept: number[] = [];
  for (const v of marks) if (kept.every((k) => Math.abs(at(k) - at(v)) >= apart)) kept.push(v);
  return kept;
}

function PriceLine({ f, steps, now }: { f: LiveFund; steps: readonly LadderLiveStep[]; now: string }) {
  const values = [...steps.map((s) => s.price), f.low, f.ref_close, f.bid].filter((v): v is number => v !== null);
  if (values.length === 0) return null;
  const [lo, hi] = [Math.min(...values), Math.max(...values)];
  const pad = (hi - lo || hi * 0.02) * 0.08;
  const at = (v: number) => ((v - lo + pad) / (hi - lo + 2 * pad)) * 100;
  const names = labelled([...(f.ref_close === null ? [] : [f.ref_close]), ...steps.map((s) => s.price)], at);
  const said = [
    f.ref_close === null ? "" : `last close ${p2(f.ref_close)}`,
    `steps ${steps.map((s) => p2(s.price)).join(", ")}`,
    f.low === null ? "" : `day low ${p2(f.low)}`,
    f.bid === null ? "" : `${now} ${p2(f.bid)}`,
  ].filter((x) => x !== "");
  const [a, b] = f.low === null || f.ref_close === null ? [0, 0] : [Math.min(f.low, f.ref_close), Math.max(f.low, f.ref_close)];
  return (
    <>
      <div className="lc-price" role="img" aria-label={`${f.symbol}: ${said.join(", ")}`}>
        {b > a && <i className="is-range" style={{ left: pc(at(a)), width: pc(at(b) - at(a)) }} />}
        {steps.map((s) => (
          <i
            key={s.step}
            className={s.state !== "waiting" || lowReached(f.low, s.price) ? "is-step is-hit" : "is-step"}
            style={{ left: pc(at(s.price)) }}
          />
        ))}
        {f.ref_close !== null && <i className="is-close" style={{ left: pc(at(f.ref_close)) }} />}
        {f.bid !== null && <i className="is-bid" style={{ left: pc(at(f.bid)) }} />}
        {names.map((v) => (
          <em key={v} style={{ left: pc(at(v)) }}>
            {p2(v)}
          </em>
        ))}
      </div>
      <Legend
        items={[
          ...(b > a ? ([["lc-key-range", "low to last close"]] as Array<[string, string]>) : []),
          ["lc-key-hit", "step reached"],
          ["lc-key-step", f.low === null ? "step" : "not reached"],
          ["lc-key-close", "last close"],
          ["lc-key-bid", now],
        ]}
      />
    </>
  );
}

function StepRows({ f, today }: { f: LiveFund; today: boolean }) {
  const [shown, rest] = shownSteps(f.steps, f.low);
  const next = shown.find((s) => s.state === "waiting" && !lowReached(f.low, s.price));
  return (
    <ul className="ey-rows lc-steps">
      {shown.map((s) => {
        const [state, more] = stepWords(s, f.low, f.steps, today);
        const low = f.low === null ? "" : `day low ${p2(f.low)}, ${(((f.low - s.price) / s.price) * 100).toFixed(1)}% above it`;
        return (
          <li key={s.step}>
            <span className="ey-n muted">Step {s.step}</span>
            <b className="ey-n">{p2(s.price)}</b>
            <span>
              {s.state === "bought" && <b className="lc-pos">Bought</b>}
              {s.state === "skipped" && <b className="lc-warn">Skipped</b>} {state}
            </span>
            <span className="muted">{more !== "" ? more : s === next ? low : ""}</span>
          </li>
        );
      })}
      {rest.length > 0 && (
        <li>
          <span className="ey-n muted">
            {rest[0]!.step}–{rest.at(-1)!.step}
          </span>
          <b className="ey-n">{p2(rest[0]!.price)}</b>
          <span>{f.low === null ? "No price" : "Not reached"}</span>
          <span className="muted">down to {p2(rest.at(-1)!.price)}</span>
        </li>
      )}
    </ul>
  );
}

/** "The price reached 1 step, and a lot was bought there." Exported for its tests. */
export function stepsSaid(d: Pick<LadderLiveDecisions, "funds">): string {
  const reached = d.funds.flatMap((f) => f.steps.filter((s) => s.state !== "waiting" || lowReached(f.low, s.price)));
  const bought = reached.filter((s) => s.state === "bought").length;
  const n = reached.length;
  if (n === 0) return d.funds.every((f) => f.low === null) ? "No price is on record for the session." : "The price reached no step.";
  const head = `The price reached ${plural(n, "step")}`;
  if (bought === n) return `${head}, and a lot was bought ${n === 1 ? "there" : "at each"}.`;
  return `${head}. ${bought === 0 ? "No lot was bought." : `A lot was bought at ${String(bought)} of them.`}`;
}

/** Why the shown session is not one a buy could be skipped in. */
function notCounted(d: LadderLiveDecisions): string {
  if (d.half_day) return "It buys nothing on a half day.";
  if (d.since === null || d.date < d.since) return "Live had sent no order yet.";
  return isToday(d) ? "No check has been able to place an order yet." : "No check in this session could place an order.";
}

function SkippedDayCard({ d }: { d: LadderLiveDecisions }) {
  const n = d.funds.flatMap((f) => f.steps).filter((s) => s.state === "skipped").length;
  const now = isToday(d) ? "bid now" : "last bid";
  const [half, halfSaid] = waitWords("half_day_no_entries");
  return (
    <Card
      title={isToday(d) ? "Buys skipped today" : `Buys skipped, ${shortDay(d.date)}`}
      collapseKey="ladder-decisions-steps"
      className="fl-w6 pf-cq"
      help={STEPS_HELP}
      warnings={
        <>
          {d.half_day && (
            <WarnChip label={half} title={shortDay(d.date)}>
              <p>{halfSaid}</p>
            </WarnChip>
          )}
          {d.funds.length === 1 && <span className="chip">{d.funds[0]!.symbol}</span>}
        </>
      }
    >
      {d.skips_known && !d.counted ? (
        <Lead value="Not counted" unit="">
          {notCounted(d)} {stepsSaid(d)}
        </Lead>
      ) : d.skips_known ? (
        <Lead value={n} unit={n === 1 ? "buy skipped" : "buys skipped"}>
          {stepsSaid(d)}
        </Lead>
      ) : (
        <Lead value="Not known" unit="">
          This rule&apos;s steps move with each lot or close, so a skipped buy cannot be worked out.
        </Lead>
      )}
      {d.funds.map((f) => (
        <div key={f.symbol}>
          {d.funds.length > 1 && <h4 className="lc-fund">{f.symbol}</h4>}
          {f.steps.length === 0 ? (
            <p className="muted">No step on record.</p>
          ) : (
            <>
              <PriceLine f={f} steps={shownSteps(f.steps, f.low)[0]} now={now} />
              <StepRows f={f} today={isToday(d)} />
            </>
          )}
        </div>
      ))}
      <Foot>
        <More to="/ladder/summary">The price through the day</More>
        <More to="/ladder/positions">Open lots</More>
      </Foot>
    </Card>
  );
}

const SINCE_HELP = help("Buys skipped since live began", [
  [
    "Worked out",
    "Live does not record whether the price was at a step. A skipped buy is worked out from its own steps and orders, and the prices the paper loop recorded about once a minute. A step it had no order at is priced by the rule as it is now.",
  ],
  ["The reason", "What live had recorded for that minute: a limit, a missed check, or a buy that rested there and did not fill."],
  ["The sessions counted", "Full sessions since live's first order in which the loop could place an order. Half days are left out."],
]);

function SkippedSinceCard({ d }: { d: LadderLiveDecisions }) {
  const [all, setAll] = useState(false);
  const n = d.skips.length;
  const why = new Map<string, number>();
  for (const s of d.skips) why.set(s.why, (why.get(s.why) ?? 0) + 1);
  const bars = [...why.entries()].sort((a, b) => b[1] - a[1]);
  const most = bars[0]?.[1] ?? 1;
  const many = new Set(d.skips.map((s) => s.symbol)).size > 1;
  const sessions = plural(d.skip_sessions, "session");
  return (
    <Card
      title={d.since === null ? "Buys skipped" : `Buys skipped since ${shortDay(d.since)}`}
      collapseKey="ladder-decisions-skips"
      className="fl-w6 pf-cq"
      help={SINCE_HELP}
      warnings={
        <>
          {d.idle_sessions.length > 0 && (
            <WarnChip label={`${plural(d.idle_sessions.length, "session")} not counted`} title="It could not buy">
              <p>No check in these sessions could place an order: {d.idle_sessions.map(shortDay).join(", ")}.</p>
            </WarnChip>
          )}
          <WarnChip label="worked out from quotes" title="Not recorded by live">
            <p>
              Worked out from live&apos;s steps and orders, and the prices the paper loop recorded about once a minute. A price that lasted
              seconds between two of them is not seen.
            </p>
          </WarnChip>
        </>
      }
    >
      {!d.skips_known ? (
        <Lead value="Not known" unit="">
          This rule&apos;s steps move with each lot or close, so a skipped buy cannot be worked out.
        </Lead>
      ) : d.since === null ? (
        <Lead value="None yet" unit="">
          Live has sent no order.
        </Lead>
      ) : (
        <Lead value={n} unit={n === 1 ? "buy skipped" : "buys skipped"}>
          {n === 0
            ? `In ${sessions}, every step the price reached has a lot.`
            : `The price reached a buy step and no lot was bought, in ${sessions}.`}
        </Lead>
      )}
      {n === 0 && d.skips_known && d.since !== null && (
        <Rows
          rows={[
            { label: "Sessions counted", value: d.skip_sessions },
            { label: "Buy orders filled", value: d.orders.filter((o) => o.side === "buy" && o.end === "filled").length },
          ]}
        />
      )}
      {n > 0 && (
        <>
          <ul className="ey-rows lc-bars">
            {bars.map(([w, k]) => (
              <li key={w}>
                <span>{reasonWords(w)}</span>
                <span className="lc-track">
                  <i className="is-1" style={{ width: pc((k / most) * 100) }} />
                </span>
                <b className="ey-n">{k}</b>
              </li>
            ))}
          </ul>
          <div className="lc-skips-cols" aria-hidden="true">
            <span>Day</span>
            <span>Reached</span>
            <span>Step</span>
            <span>Why no lot</span>
            <span>Day low</span>
          </div>
          <ul className="ey-rows lc-skips">
            {(all ? d.skips : d.skips.slice(0, ROWS)).map((s) => (
              <li key={`${s.date}${s.symbol}`}>
                <b className="ey-n">{shortDay(s.date)}</b>
                <span className="ey-n">{at12(s.at)}</span>
                <span className="ey-n">
                  <em>step </em>
                  {p2(s.price)}
                </span>
                <span>
                  {many ? `${s.symbol}: ` : ""}
                  {reasonWords(s.why)}
                </span>
                <span className="ey-n">
                  <em>low </em>
                  {p2(s.low)}
                </span>
              </li>
            ))}
          </ul>
          <ShowAll all={all} n={n} onToggle={() => setAll((v) => !v)} />
        </>
      )}
    </Card>
  );
}

/* ---------------------------------------------------------------- live: the orders */

const ORDERS_HELP = help("Orders since live began", [
  [
    "Buy orders",
    "Live keeps a buy resting at its next steps through the day. One that does not fill ends the same day, and the next session places new ones.",
  ],
  ["Sell orders", "Each lot has one sell resting at its sell price until it fills."],
  ["One row for each order", "An order placed again on the same day, for the same step and price, is one order with its last ending."],
]);

/** Orders by how they ended; `keyed` where the bar above draws them in the same colors. */
const EndRows = ({ ends, hours, keyed = false }: { ends: Array<[string, number]>; hours: { end: string }; keyed?: boolean }) => (
  <dl className="lt-sums mt-sums">
    {ends.map(([e, n]) => (
      <div key={e}>
        <dt>
          {keyed && <i className={`lc-sq lc-end-${e}`} aria-hidden="true" />}
          {endWords(e, hours.end)}
        </dt>
        <dd>{n}</dd>
      </div>
    ))}
  </dl>
);

function OrdersCard({ d }: { d: LadderLiveDecisions }) {
  const [open, setOpen] = useState<"all" | "refused" | null>(null);
  const buys = d.orders.filter((o) => o.side === "buy");
  const sells = d.orders.filter((o) => o.side === "sell");
  const refused = d.orders.filter((o) => o.end === "cancel_refused");
  const ends = byEnd(buys);
  const filled = ends.find(([e]) => e === "filled")?.[1] ?? 0;
  const since = d.since === null ? "" : ` since ${shortDay(d.since)}`;
  return (
    <Card
      title={`Orders${since}`}
      collapseKey="ladder-decisions-orders"
      className="fl-w6 pf-cq"
      help={ORDERS_HELP}
      warnings={
        refused.length > 0 && (
          <ChipButton tone="warn" onOpen={() => setOpen("refused")}>
            {plural(refused.length, "cancel")} refused
          </ChipButton>
        )
      }
    >
      {d.orders.length === 0 ? (
        <Lead value="None yet" unit="">
          Live has sent no order.
        </Lead>
      ) : (
        <>
          <Lead value={`${String(filled)} of ${String(buys.length)}`} unit="">
            buy orders filled. An unfilled buy ends the same day.
          </Lead>
          {buys.length > 0 && (
            <div className="lc-ends" role="img" aria-label={`${plural(buys.length, "buy order")} by how they ended`}>
              {ends.map(([e, n]) => (
                <i key={e} className={`lc-end-${e}`} style={{ flexGrow: n }} />
              ))}
            </div>
          )}
          <EndRows ends={ends} hours={d.hours} keyed />
          {sells.length > 0 && (
            <>
              <h4 className="lc-fund">Sell orders</h4>
              <EndRows ends={byEnd(sells)} hours={d.hours} />
            </>
          )}
        </>
      )}
      <Foot>
        {d.orders.length > 0 && (
          <MoreButton n={d.orders.length} onOpen={() => setOpen("all")}>
            Every order
          </MoreButton>
        )}
        <More to="/ladder/history">History</More>
      </Foot>
      {open !== null && (
        <ListDialog kick="live" title={open === "all" ? `Every order${since}` : "Cancels the broker refused"} onClose={() => setOpen(null)}>
          {open === "refused" && <p>The broker would not take the cancel, and each of these ended unfilled that day.</p>}
          <OrderList orders={open === "all" ? d.orders : refused} end={d.hours.end} />
        </ListDialog>
      )}
    </Card>
  );
}

const Layout = ({ children }: { children: ReactNode }) => (
  <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">{children}</div>
);
const None = ({ title, children }: { title: string; children: ReactNode }) => (
  <Layout>
    <div className="ey-none">
      <b>{title}</b>
      <p>{children}</p>
    </div>
  </Layout>
);

export function LadderLiveDecisionsView({
  res,
  absent = false,
}: {
  res: BridgedResult<LadderLiveDecisions> | undefined;
  absent?: boolean;
}) {
  if (absent) return <None title="Live has not run on this machine">Its record starts the first time the live loop runs.</None>;
  if (res === undefined) return <CardWait shape="page" />;
  if (!res.ok || res.data === null) return <Unread error={res.error} what="live's decisions" />;
  const d = res.data;
  const since = d.since === null ? "" : `${isToday(d) ? "" : ","} and since ${shortDay(d.since)}`;
  return (
    <Layout>
      <Section concept="live" tag={null} question="Did a price reach a buy step with no lot bought?">
        <SkippedDayCard d={d} />
        <SkippedSinceCard d={d} />
      </Section>
      <Section concept="hist" tag={null} question={`What did it do ${onDay(d)}${since}?`}>
        <LogCard d={d} log={d.log} live className="fl-w6 pf-cq" />
        <OrdersCard d={d} />
      </Section>
      <Section concept="hist" tag={null} question="Was it watching all day?">
        <LiveWatchCard d={d} />
      </Section>
    </Layout>
  );
}

/* ---------------------------------------------------------------- paper */

const PAPER_STEPS_HELP = help("Each arm's next step", [
  ["The step", "The price at which the arm bought that session, skipped a buy, or would buy its next lot."],
  ["Skipped", "The price reached the step and a limit stopped the buy. The arm records it with the limit."],
  ["Holds 2 of 3", "The lots the arm held on that fund at the end of the session (now, for today), and the most it may hold."],
  ["Pick an arm", "Press a row to read that arm's log below."],
]);

/** The arm whose log is read: the one picked, else live's paper twin, else the first. */
export function pickedArm(d: LadderDecisions, arm: string | null): LadderDecisionsArm | null {
  const rows = shownArms(d);
  return rows.find((a) => a.arm === arm) ?? rows.find((a) => a.arm === d.twin_arm) ?? rows[0] ?? null;
}

/** The arms that run, and a stopped one only on a session it has a log for. */
export function shownArms(d: Pick<LadderDecisions, "arms">): LadderDecisionsArm[] {
  return byArmOrder(d.arms.filter((a) => a.enabled || a.log.length > 0));
}

const NOT_TRADED: Record<string, string> = { arm_off: "this arm is off now", not_begun: "no record of this arm yet" };

/** One arm at its step on one fund: its state in words, its tone, and what stands beside it. Exported for its tests. */
export function armStep(s: LadderArmStep, low: number | null): { words: string; tone: string; more: string } {
  const hold = holdWords(s);
  const holds = hold === "" ? "" : `Holds ${hold}`;
  const join = (...xs: string[]) => xs.filter((x) => x !== "").join(". ");
  switch (s.state) {
    case "bought":
      return { words: s.bought > 1 ? `Bought ${String(s.bought)}` : "Bought", tone: "lc-pos", more: join(at12(s.at), holds) };
    case "skipped":
      return {
        words: s.bought > 0 ? `Bought ${String(s.bought)}, then skipped` : "Skipped",
        tone: "lc-warn",
        more: join(at12(s.at), s.why === null ? "" : reasonWords(s.why), holds),
      };
    case "not_traded":
      return { words: "Not traded", tone: "muted", more: NOT_TRADED[s.why ?? ""] ?? "not one of its funds" };
    case "no_step":
      return { words: "No step", tone: "muted", more: holds };
    case "waiting": {
      const lows = low === null ? "" : `Low ${p2(low)}`;
      return lowReached(low, s.price)
        ? { words: "Reached", tone: "lc-warn", more: join(s.why === null ? "No lot on record" : waitWords(s.why)[0], holds) }
        : { words: low === null ? "No price" : "Not reached", tone: "muted", more: join(lows, holds) };
    }
  }
}

function ArmStepsCard({ d, shown, onArm }: { d: LadderDecisions; shown: string | null; onArm: (arm: string) => void }) {
  const cols = { gridTemplateColumns: `minmax(0, 1fr) repeat(${String(d.funds.length)}, minmax(0, 1.5fr))` };
  const [half, halfSaid] = waitWords("half_day_no_entries");
  return (
    <Card
      title={isToday(d) ? "Each arm's step today" : `Each arm's step, ${shortDay(d.date)}`}
      collapseKey="ladder-decisions-arms"
      className="lv-12 pf-cq"
      help={PAPER_STEPS_HELP}
      warnings={
        <>
          {d.half_day && (
            <WarnChip label={half} title={shortDay(d.date)}>
              <p>{halfSaid}</p>
            </WarnChip>
          )}
          <span className="chip">pick an arm for its log</span>
        </>
      }
    >
      <Lead value={d.skipped} unit={d.skipped === 1 ? "buy skipped" : "buys skipped"}>
        {paperSays({ arms: shownArms(d), funds: d.funds })}
      </Lead>
      <div className="lc-arms-cols" style={cols} aria-hidden="true">
        <span>Arm</span>
        {d.funds.map((f) => (
          <span key={f.symbol}>{f.symbol} step</span>
        ))}
      </div>
      <ul className="ey-rows lc-arms">
        {shownArms(d).map((a) => (
          <li key={a.arm} className={a.arm === shown ? "is-on" : undefined} style={cols}>
            <button type="button" aria-pressed={a.arm === shown} onClick={() => onArm(a.arm)}>
              {armWords(a.arm)}
            </button>
            {d.funds.map((f) => {
              const s = a.steps[f.symbol];
              if (s === undefined) return <span key={f.symbol}>{NR}</span>;
              const w = armStep(s, f.low);
              return (
                <span key={f.symbol} className="lc-cell">
                  <em>{f.symbol}</em>
                  <span className="ey-n">{s.price === null ? "–" : p2(s.price)}</span>
                  <b className={w.tone}>{w.words}</b>
                  <small>{w.more}</small>
                </span>
              );
            })}
          </li>
        ))}
      </ul>
      <Foot>
        <More to="/ladder/arms">Every arm</More>
      </Foot>
    </Card>
  );
}

const SKIPS_HELP = help("Buys skipped, by arm", [
  [
    "What counts",
    "The price reached the arm's step and a limit stopped the buy: once for each fund on each day, with the first limit that stopped it.",
  ],
  ["Not a ranking", "The arms began on different days, and each arm's sessions are beside its name. They are never added together."],
]);

function ArmSkipsCard({ d }: { d: LadderDecisions }) {
  const rows = byArmOrder(d.arms.filter((a) => a.enabled || Object.values(a.skips).some((n) => n > 0)));
  const total = (a: LadderDecisionsArm) => Object.values(a.skips).reduce((x, y) => x + y, 0);
  const most = Math.max(1, ...rows.map(total));
  const reasons = [...new Set(rows.flatMap((a) => Object.keys(a.skips)))].filter((w) => rows.some((a) => (a.skips[w] ?? 0) > 0));
  const cls = (w: string) => `is-${String((reasons.indexOf(w) % 5) + 1)}`;
  return (
    <Card
      title="Buys skipped, by arm"
      collapseKey="ladder-decisions-arm-skips"
      className="fl-w6 pf-cq"
      help={SKIPS_HELP}
      warnings={
        <WarnChip tone="plain" label="once per fund per day" title="Since each arm began">
          <p>A skipped buy counts once for each fund on each day, from the arm&apos;s first session to now. Half days are left out.</p>
        </WarnChip>
      }
    >
      <ul className="ey-rows lc-skipped">
        {rows.map((a) => {
          const said = reasons.filter((w) => (a.skips[w] ?? 0) > 0).map((w) => `${String(a.skips[w])} ${reasonWords(w).toLowerCase()}`);
          return (
            <li key={a.arm}>
              <span>
                {armWords(a.arm)}
                <small>
                  {plural(a.sessions, "session")}
                  {a.enabled ? "" : ", stopped"}
                </small>
              </span>
              <span className="lc-track" role="img" aria-label={`${armWords(a.arm)}: ${said.length === 0 ? "none" : said.join(", ")}`}>
                {reasons.map((w) =>
                  (a.skips[w] ?? 0) === 0 ? null : (
                    <i key={w} className={cls(w)} title={reasonWords(w)} style={{ width: pc((a.skips[w]! / most) * 100) }} />
                  ),
                )}
              </span>
              <b className="ey-n">{total(a)}</b>
            </li>
          );
        })}
      </ul>
      {reasons.length > 0 && <Legend items={reasons.map((w) => [`lc-key-${cls(w).slice(3)}`, reasonWords(w).toLowerCase()])} />}
    </Card>
  );
}

function PaperWatchCard({ d }: { d: LadderDecisions }) {
  const w = d.watch;
  const quotes = Object.entries(w.quotes);
  const gaps = foldGaps([...w.gaps, ...quotes.flatMap(([, g]) => g)]);
  const funds = quotes.length === 2 ? "both funds" : quotes.length === 1 ? quotes[0]![0] : "every fund";
  return (
    <Card
      title="The loop through the day"
      collapseKey="ladder-decisions-watch"
      className="lv-12 pf-cq"
      help={WATCH_HELP}
      warnings={
        <>
          <GapsChip gaps={gaps} />
          <span className="chip">one loop, all arms</span>
        </>
      }
    >
      <WatchLead d={d}>
        minutes had a fresh quote for {funds}, {clock12(w.from)} to {clock12(w.to)}. The loop checked{" "}
        {w.checked === w.minutes ? `all ${String(w.minutes)}` : String(w.checked)}.
      </WatchLead>
      <Lanes
        lanes={[
          checkLane("checks", "Loop checks", "one per minute", w, w.gaps),
          ...quotes.map(([f, g]) =>
            checkLane(
              f,
              `${f} quote`,
              "each check",
              w,
              [...g, ...w.gaps].sort((x, y) => x.from.localeCompare(y.from)),
            ),
          ),
        ]}
        hours={{ start: d.hours.start, end: w.until }}
        now={nowLine(d)}
      />
      <Legend
        items={[
          ["lc-key-checked", "checked, quoted"],
          ...(gaps.length > 0 ? ([["lc-key-missed", "missed"]] as Array<[string, string]>) : []),
        ]}
      />
    </Card>
  );
}

export function LadderPaperDecisionsView({
  res,
  absent = false,
  arm,
  onArm,
}: {
  res: BridgedResult<LadderDecisions> | undefined;
  absent?: boolean;
  arm: string | null;
  onArm: (arm: string) => void;
}) {
  if (absent) return <None title="No paper record yet">It starts the first time the paper loop runs.</None>;
  if (res === undefined) return <CardWait shape="page" />;
  if (!res.ok || res.data === null) return <Unread error={res.error} what="the decisions" />;
  const d = res.data;
  const a = pickedArm(d, arm);
  if (a === null) return <None title="No arm is running">An arm shows here once it is switched on.</None>;
  return (
    <Layout>
      <Section concept="dir" tag={null} question="Did a price reach a buy step with no lot bought?">
        <ArmStepsCard d={d} shown={a.arm} onArm={onArm} />
      </Section>
      <Section concept="hist" tag={null} question="How often does each arm skip a buy, and what did the picked arm do?">
        <ArmSkipsCard d={d} />
        <LogCard d={d} log={a.log} live={false} who={armWords(a.arm)} className="fl-w6 pf-cq" />
      </Section>
      <Section concept="hist" tag={null} question="Was it watching all day?">
        <PaperWatchCard d={d} />
      </Section>
    </Layout>
  );
}

/* ---------------------------------------------------------------- the tab */

export function LadderDecisionsTab({ mode, arm, onArm }: { mode: TradingMode; arm: string | null; onArm: (arm: string) => void }) {
  return mode === "live" ? <LiveTab /> : <PaperTab arm={arm} onArm={onArm} />;
}

function PaperTab({ arm, onArm }: { arm: string | null; onArm: (arm: string) => void }) {
  return (
    <LadderPaperDecisionsView
      res={useLadderDecisions(useDayParam()).data}
      absent={useLadder().data?.dbPresent === false}
      arm={arm}
      onArm={onArm}
    />
  );
}

function LiveTab() {
  return <LadderLiveDecisionsView res={useLadderLiveDecisions(useDayParam()).data} absent={useLadderLive().data?.ledger === "absent"} />;
}

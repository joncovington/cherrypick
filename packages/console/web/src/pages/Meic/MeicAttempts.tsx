/**
 * MEIC's attempts tab: one session's entry checks. A lane for each arm draws its day and is how an arm is
 * picked; the one picked is read below by what stopped it and how long it waited between entries. Last, the
 * strikes each arm holds now, against its own strike rule.
 *
 * Counts are the ledger's own. The lanes are drawn from the thinned rows, which hold every entry.
 */
import { useState, type CSSProperties, type PointerEvent } from "react";
import { meicSetApartGroup } from "@console/shared";
import { useAttempts, type ArmRailEntry, type AttemptRow, type AttemptsPayload, type AttemptsScope } from "../../components/Attempts";
import { CardWait } from "../../components/CardWait";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Card } from "../../components/DataTable";
import { useOccupancy, type Occupancy, type StrikeRule } from "../../components/OccupancyMap";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { useMarketHolidays } from "../../lib/api";
import { etMinuteOfDay, etToday, parseSuiteTs } from "../../lib/etTime";
import { fmtCount, plural } from "../../lib/format";
import {
  CLOSE,
  EARLY_CLOSE,
  OPEN,
  answerOf,
  checksByArm,
  clearsIn,
  entryMinutes,
  heldStrikes,
  laneOrder,
  loopGaps,
  oneDetail,
  reasonKey,
  runsOf,
  strikeAxis,
  symbolsOf,
  waitsOf,
  type Answer,
  type Check,
  type Span,
  type Wait,
} from "../../lib/meicAttempts";
import { Lead } from "../Live/PortfolioCards";
import { meicArmHref } from "../../lib/meicArms";
import { MeicAgreement } from "./MeicDivergenceCard";
import { HeadCard, lineColours } from "./MeicArms";
import { fmtPrice } from "./PayoffPlot";
import { Foot, More, Pick, condors, dayLabel, plain, type MeicHeadProps } from "./SummarySlide";

/* --- words ------------------------------------------------------------------------ */

/** What MEIC records when it refuses an entry (`paper.evaluate_entry`), said plainly. */
const REASON: Record<string, string> = {
  outside_entry_window: "outside its entry times",
  late_entry_bias_wait: "waiting for its later start",
  half_day_no_entries: "half day, no entries",
  fomc_blackout: "Fed decision, no entries",
  daily_target_reached: "at its entry limit for the day",
  max_structures_per_day_reached: "at its entry limit for the day",
  max_concurrent_ics_reached: "at its limit of open condors",
  max_open_bp_reached: "at its buying power limit",
  entry_cadence_wait: "too soon after its last entry",
  entry_spacing_wait: "too soon after its last entry",
  sign_rule_conflict: "a strike it needs is held the other way",
  strike_overlap: "a strike it needs is already held",
  short_pair_occupied: "the same short strikes already held",
  credit_below_floor: "credit below the floor",
  credit_below_fee_adjusted_floor: "credit below the floor after fees",
  over_target_credit_below_floor: "credit too low past its daily target",
  non_positive_credit: "no credit to collect",
  call_delta_exceeds_ceiling: "call delta too high",
  call_otm_below_floor: "call too close to the index",
  put_otm_below_floor: "put too close to the index",
  triple_witching_no_new_entries: "triple witching, no entries",
  no_candidate_cleared_all_gates: "no candidate cleared every gate",
  no_fill: "cleared every rule, did not fill",
  dry_run: "dry run, no order sent",
};
export const reasonWords = (key: string) => REASON[key] ?? plain(key);
const upper = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export const LANE: Record<Answer, { cls: string; legend: string; short: string }> = {
  filled: { cls: "at-in", legend: "entered", short: "entered" },
  cadence: { cls: "abd-r-cadence_blocked", legend: "too soon after its last entry", short: "too soon" },
  strike: { cls: "abd-r-sign_rule_blocked", legend: "a strike already held", short: "strike" },
  gate: { cls: "abd-r-gate_blocked", legend: "credit, delta or another gate", short: "gate" },
  no_fill: { cls: "at-unfilled", legend: "did not fill", short: "no fill" },
  out: { cls: "at-out", legend: "outside its entry times or at a limit", short: "at a limit" },
  none: { cls: "at-gap", legend: "no checks ran", short: "no checks" },
};

/** `1:44`, a New York clock time inside the session. */
export const clock = (minute: number) => `${String(((Math.floor(minute / 60) + 11) % 12) + 1)}:${String(minute % 60).padStart(2, "0")}`;
const left = (minute: number) => `${(((minute - OPEN) / (CLOSE - OPEN)) * 100).toFixed(2)}%`;
/** Half a pixel over, so two stretches that meet leave no seam. */
const wide = (s: Span) => `calc(${(((s.to - s.from) / (CLOSE - OPEN)) * 100).toFixed(2)}% + 0.5px)`;
const mins = (seconds: number) => `${String(Math.ceil(seconds / 60))} min`;

/** What an arm's next entry waits on, while the session is open. */
export function nextWords(last: Check | undefined, nowMs: number, nowMinute: number): string {
  if (last === undefined) return "no check yet";
  if (nowMinute - last.minute > 5) return `no check since ${clock(last.minute)}`;
  const wait = clearsIn(last.row, nowMs, parseSuiteTs(last.row.ts));
  if (wait !== null) return wait > 0 ? `in ${mins(wait)}` : "any minute";
  const key = reasonKey(last.row);
  if (last.answer === "filled") return "just entered";
  if (last.answer === "strike") return "strike held";
  if (last.answer === "cadence") return "too soon";
  if (last.answer === "no_fill") return "did not fill";
  if (last.answer === "out") {
    return key === "outside_entry_window" || key === "late_entry_bias_wait"
      ? "outside times"
      : /limit/.test(reasonWords(key))
        ? "at a limit"
        : "no entries";
  }
  return /credit/.test(key) ? "credit low" : "at a gate";
}

/* --- the lanes ---------------------------------------------------------------------- */

const LANES_HELP: CardHelpContent = {
  title: "Every check, by arm",
  body: (
    <>
      <HelpSection title="A check">
        <p>
          Each minute the loop runs, it asks every arm whether it may enter. A lane is that arm&apos;s day: a tall mark is an entry, a color
          is why it was refused, and a thin line is time outside its entry times, a day without entries, or a limit it had reached.
        </p>
      </HelpSection>
      <HelpSection title="Picking an arm">
        <p>Press a lane to read that arm below. Point at a lane to read one check.</p>
      </HelpSection>
      <HelpSection title="Sessions entered">
        <p>
          The sessions with at least one entry, of every session the arm was checked in, over the whole ledger. Many sessions without one is
          an arm doing nothing.
        </p>
      </HelpSection>
      <HelpSection title="Next entry">
        <p>
          While the session is open: the time its last refusal said was left, or what holds it. It is the soonest, not a promise. After the
          close it is the last entry.
        </p>
      </HelpSection>
    </>
  ),
};

const MARKS = ["Every check", "Entries only"] as const;
const HOURS = [600, 660, 720, 780, 840, 900];

export interface Session {
  data: AttemptsPayload;
  arms: ArmRailEntry[];
  checks: Map<string, Check[]>;
  gaps: Span[];
  colours: Map<string, string>;
  close: number;
  /** Minutes and instant now, or null where the session is over. */
  now: { minute: number; ms: number } | null;
}

export function readSession(data: AttemptsPayload, early: boolean, nowMs: number): Session {
  const close = early ? EARLY_CLOSE : CLOSE;
  const minute = Math.floor(etMinuteOfDay(new Date(nowMs).toISOString()) ?? CLOSE);
  const open = data.tradeDate === etToday(new Date(nowMs)) && minute < close;
  const checks = checksByArm(data.timeline, close);
  return {
    data,
    arms: laneOrder(data.arms),
    checks,
    gaps: loopGaps(checks, open ? Math.max(minute, OPEN) : close),
    colours: lineColours(data.arms.map(({ arm }) => ({ arm, apart: meicSetApartGroup(arm) !== null }))),
    close,
    now: open ? { minute, ms: nowMs } : null,
  };
}

function Lane({
  s,
  arm,
  entriesOnly,
  over,
  onOver,
}: {
  s: Session;
  arm: string;
  entriesOnly: boolean;
  over: number | null;
  onOver: (at: { arm: string; minute: number } | null) => void;
}) {
  const checks = s.checks.get(arm) ?? [];
  const move = (e: PointerEvent<HTMLSpanElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    if (r.width === 0 || checks.length === 0) return;
    const at = OPEN + ((e.clientX - r.left) / r.width) * (CLOSE - OPEN);
    const near = checks.reduce((a, c) => (Math.abs(c.minute + 0.5 - at) < Math.abs(a.minute + 0.5 - at) ? c : a));
    onOver({ arm, minute: near.minute });
  };
  return (
    <span className="at-lane" onPointerMove={move} onPointerDown={move} onPointerLeave={(e) => e.pointerType === "mouse" && onOver(null)}>
      {runsOf(checks).map((r) => (
        <i
          key={r.from}
          className={entriesOnly && r.answer !== "filled" ? "at-out" : LANE[r.answer].cls}
          style={{ left: left(r.from), width: wide(r) }}
        />
      ))}
      {s.gaps.map((g) => (
        <i key={`gap-${String(g.from)}`} className="at-gap" style={{ left: left(g.from), width: wide(g) }} />
      ))}
      {s.now !== null && s.now.minute >= OPEN && <i className="at-now" style={{ left: left(s.now.minute) }} />}
      {over !== null && <i className="at-cursor" style={{ left: left(over + 0.5) }} />}
    </span>
  );
}

function Readout({ s, check, arm }: { s: Session; check: Check; arm: string }) {
  const r: AttemptRow = check.row;
  return (
    <p className="at-read">
      <b>{clock(check.minute)}</b>
      <span>
        <i className="fo-key" style={{ background: s.colours.get(arm) }} />
        {arm}
      </span>
      <span>{check.answer === "filled" ? "entered" : reasonWords(reasonKey(r))}</span>
      {r.secondsUntilCadenceClear !== null && check.answer === "cadence" && <span>{mins(r.secondsUntilCadenceClear)} left</span>}
      {r.spot !== null && (
        <span className="at-num">
          {r.symbol} {fmtPrice(r.spot)}
        </span>
      )}
    </p>
  );
}

export function LanesCard({ s, focus, onPick }: { s: Session; focus: string; onPick: (arm: string) => void }) {
  const [marks, setMarks] = useState<(typeof MARKS)[number]>("Every check");
  const [over, setOver] = useState<{ arm: string; minute: number } | null>(null);
  const most = Math.max(0, ...s.arms.map((a) => a.attempts));
  const even = s.arms.every((a) => a.attempts === most);
  const seen = new Set([...s.checks.values()].flatMap((c) => c.map((x) => x.answer)));
  const own = s.checks.get(focus) ?? [];
  const shown =
    (over === null ? undefined : s.checks.get(over.arm)?.find((c) => c.minute === over.minute)) ??
    [...own].reverse().find((c) => c.answer === "filled") ??
    own.at(-1);
  const only = oneDetail(s.arms);
  const entriesOnly = marks === "Entries only";
  const { breaks } = s.data;
  return (
    <Card
      title="Every check, by arm"
      collapseKey="meic-attempts-lanes"
      className="lv-12 ss-card"
      help={LANES_HELP}
      warnings={
        <>
          {breaks.length > 0 && (
            <WarnChip label={plural(breaks.length, "measurement break")} title="This session does not pool with its neighbors">
              {breaks.map((b, i) => (
                <p key={i}>
                  {b.arm !== "*" && <strong>{b.arm}: </strong>}
                  {b.reason}
                </p>
              ))}
            </WarnChip>
          )}
          <span className="chip">
            {even ? "" : "up to "}
            {plural(most, "check")} an arm
          </span>
        </>
      }
    >
      <div className="at-top">
        {shown === undefined ? <span /> : <Readout s={s} check={shown} arm={over !== null && s.checks.has(over.arm) ? over.arm : focus} />}
        <Pick label="marks" options={MARKS} value={marks} onPick={setMarks} />
      </div>
      <div className="at-row at-head">
        <span>Arm</span>
        <span>Entered</span>
        <span>9:30 AM to 4:00 PM ET</span>
        <span>{s.now === null ? "Last entry" : "Next entry"}</span>
        <span>Sessions entered</span>
      </div>
      <ul className="at-rows">
        {s.arms.map((a) => {
          const checks = s.checks.get(a.arm) ?? [];
          const last = entryMinutes(checks).at(-1);
          const when = s.now === null ? (last === undefined ? "none" : clock(last)) : nextWords(checks.at(-1), s.now.ms, s.now.minute);
          return (
            <li key={a.arm} className={meicSetApartGroup(a.arm) !== null ? "is-apart" : undefined}>
              <button
                type="button"
                className="at-row"
                aria-pressed={a.arm === focus}
                aria-label={`${a.arm}: ${a.fills === 1 ? "1 entry" : `${fmtCount(a.fills)} entries`} in ${plural(a.attempts, "check")}, ${
                  s.now === null ? "last entry" : "next entry"
                } ${when}, entered ${fmtCount(a.sessionsWithFills)} of ${plural(a.sessionsSeen, "session")}`}
                onClick={() => onPick(a.arm)}
              >
                <span className="fo-name at-name">
                  <i className="fo-key" style={{ background: s.colours.get(a.arm) }} />
                  <b>{a.arm}</b>
                </span>
                <span className={a.fills === 0 ? "at-n is-none" : "at-n"}>{fmtCount(a.fills)}</span>
                <Lane s={s} arm={a.arm} entriesOnly={entriesOnly} over={over?.arm === a.arm ? over.minute : null} onOver={setOver} />
                <span className="at-when">{when}</span>
                <span className="at-sessions">
                  {fmtCount(a.sessionsWithFills)} of {fmtCount(a.sessionsSeen)}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
      <div className="at-row at-axis" aria-hidden="true">
        <span className="at-lane">
          {HOURS.map((h) => (
            <em key={h} style={{ left: left(h) }}>
              {clock(h)}
            </em>
          ))}
        </span>
      </div>
      <ul className="mt-legend abd-legend">
        {(["filled", "cadence", "strike", "gate", "no_fill", "out"] as const)
          .filter((k) => seen.has(k) && (!entriesOnly || k === "filled"))
          .map((k) => (
            <li key={k}>
              <i className={LANE[k].cls} />
              {k === "out" && only !== null ? reasonWords(only) : LANE[k].legend}
            </li>
          ))}
        {s.gaps.length > 0 && (
          <li>
            <i className="at-gap" />
            no checks ran, {s.gaps.map((g) => `${clock(g.from)} to ${clock(g.to)}`).join(", ")}
          </li>
        )}
      </ul>
      <Foot>
        <More to="/meic/arms">Every arm</More>
        <More to="/meic/history">Closed trades</More>
      </Foot>
    </Card>
  );
}

/* --- the arm picked ------------------------------------------------------------------- */

const ARM_HELP: CardHelpContent = {
  title: "What stopped this arm",
  body: (
    <>
      <HelpSection title="The checks counted">
        <p>
          Its entries are read against the checks inside its own entry times, so an arm that trades for half an hour is not marked down for
          the rest of the day.
        </p>
      </HelpSection>
      <HelpSection title="The reasons">
        <p>
          A check tries several pairs of strikes and records why the last one failed. The others may have failed for another reason, so a
          count says how often a reason had the last word, not how often it applied.
        </p>
      </HelpSection>
      <HelpSection title="Its longest waits">
        <p>
          The stretches inside its entry times with no entry: before the first, between two, and after the last. The bar and the figures
          beside it are the minutes each reason held it.
        </p>
      </HelpSection>
    </>
  ),
};

/** The arm's reasons, commonest first, without the checks outside its entry times. */
export function reasonRows(a: ArmRailEntry, rows: AttemptRow[]): Array<{ words: string; answer: Answer; n: number }> {
  const out = new Map<string, { words: string; answer: Answer; n: number }>();
  for (const [key, n] of Object.entries(a.refusalDetails)) {
    if (key === "outside_entry_window") continue;
    const words = reasonWords(key);
    // Two of MEIC's reasons can share a wording: they are one line.
    const line = out.get(words) ?? { words, answer: answerOf(rows.find((r) => reasonKey(r) === key)?.outcome ?? key), n: 0 };
    line.n += n;
    out.set(words, line);
  }
  return [...out.values()].sort((x, y) => y.n - x.n || x.words.localeCompare(y.words));
}

const waitWords = (w: Wait) =>
  [...w.parts]
    .sort((a, b) => b.n - a.n)
    .map((p) => `${LANE[p.answer].short} ${fmtCount(p.n)}`)
    .join(", ");

export function ArmCard({ s, arm, onPick, onGo }: { s: Session; arm: ArmRailEntry; onPick: (arm: string) => void; onGo: () => void }) {
  const checks = s.checks.get(arm.arm) ?? [];
  const fills = entryMinutes(checks);
  const inside = arm.attempts - (arm.refusalDetails["outside_entry_window"] ?? 0);
  const rows = reasonRows(arm, s.data.timeline);
  const max = Math.max(1, ...rows.map((r) => r.n));
  const waits = waitsOf(checks, s.gaps, s.now?.minute ?? null);
  const longest = Math.max(1, ...waits.map((w) => w.to - w.from));
  const between = fills.slice(1).map((m, i) => m - fills[i]!);
  const facts: Array<[string, string] | null> = [
    s.now === null ? null : ["Next entry", nextWords(checks.at(-1), s.now.ms, s.now.minute)],
    fills.length === 0
      ? null
      : fills.length === 1
        ? ["Its entry", clock(fills[0]!)]
        : ["First and last entry", `${clock(fills[0]!)}, ${clock(fills.at(-1)!)}`],
    between.length === 0 ? null : ["Longest wait between entries", `${fmtCount(Math.max(...between))} min`],
    ["Sessions with an entry", `${fmtCount(arm.sessionsWithFills)} of ${fmtCount(arm.sessionsSeen)}`],
    arm.resolvedToday === null || arm.resolvedToday === 0
      ? null
      : ["Condors stopped on both sides", `${fmtCount(arm.doubleStoppedToday ?? 0)} of ${fmtCount(arm.resolvedToday)}`],
  ];
  const until = (w: Wait) => (w.until === "now" ? "now" : clock(w.to));
  const colour = { background: s.colours.get(arm.arm) };
  return (
    <Card
      title={`What stopped ${arm.arm}`}
      collapseKey="meic-attempts-arm"
      className="lv-12 ss-card"
      help={ARM_HELP}
      warnings={<span className="chip">reason of the last strike pair tried</span>}
    >
      {s.arms.length > 1 && (
        <div className="fo-menu at-menu">
          <div className="fo-arm" aria-hidden="true">
            <i className="fo-key" style={colour} />
            <span className="fo-name">
              <b>{arm.arm}</b>
            </span>
            <span className="fo-val">{fmtCount(arm.fills)}</span>
            <span className="fo-caret" />
          </div>
          <select aria-label="arm" value={arm.arm} onChange={(e) => onPick(e.target.value)}>
            {s.arms.map((a) => (
              <option key={a.arm} value={a.arm}>
                {a.arm}, {a.fills === 1 ? "1 entry" : `${fmtCount(a.fills)} entries`}
              </option>
            ))}
          </select>
        </div>
      )}
      <div className="at-two">
        <div>
          <Lead value={fmtCount(arm.fills)} unit={arm.fills === 1 ? "entry" : "entries"}>
            {inside === 0 ? "no check inside its entry times yet" : `from ${plural(inside, "check")} inside its entry times`}
          </Lead>
          <dl className="lt-sums at-facts">
            {facts.map((f) =>
              f === null ? null : (
                <div key={f[0]}>
                  <dt>{f[0]}</dt>
                  <dd>{f[1]}</dd>
                </div>
              ),
            )}
          </dl>
        </div>
        <div>
          <h4 className="at-sub">Checks that did not enter, by reason</h4>
          {rows.length === 0 ? (
            <p className="muted">none inside its entry times</p>
          ) : (
            <ul className="at-reasons">
              {rows.map((r) => (
                <li key={r.words}>
                  <span>{upper(r.words)}</span>
                  <span className="at-bar" aria-hidden="true">
                    <i className={LANE[r.answer].cls} style={{ width: `${((r.n / max) * 100).toFixed(1)}%` }} />
                  </span>
                  <b>{fmtCount(r.n)}</b>
                </li>
              ))}
            </ul>
          )}
          {waits.length > 0 && (
            <>
              <h4 className="at-sub">Its longest waits</h4>
              <ul className="at-waits">
                {waits.slice(0, 4).map((w) => (
                  <li key={w.from}>
                    <span className="at-num">
                      {clock(w.from)} – {until(w)}
                    </span>
                    <span className="at-num">{fmtCount(w.to - w.from)} min</span>
                    <span className="at-wait" aria-hidden="true">
                      <span className="mt-stack" style={{ width: `${(((w.to - w.from) / longest) * 100).toFixed(1)}%` }}>
                        {w.parts.map((p) => (
                          <i key={p.answer} className={LANE[p.answer].cls} style={{ flexGrow: p.n }} />
                        ))}
                      </span>
                    </span>
                    <span className="at-held">{waitWords(w)}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      </div>
      <Foot>
        <More to="/meic/history" onClick={onGo}>
          Its trades
        </More>
        <More to={meicArmHref(arm.arm)}>Its arm page</More>
      </Foot>
    </Card>
  );
}

/* --- the strikes held ------------------------------------------------------------------ */

const RULE: Record<StrikeRule, string> = {
  sign: "no leg the other way",
  shorts: "not the same short pair",
  all: "no strike twice",
  none: "no strike rule",
};

const STRIKES_HELP: CardHelpContent = {
  title: "Strikes held",
  body: (
    <>
      <HelpSection title="The marks">
        <p>
          The legs of each arm&apos;s open condors, by strike, with how many it holds. Filled is short and hollow is long. A strike held on
          both the put and the call side, or both ways, has a mark for each. A condor with one side stopped keeps both sides here, and one
          with both stopped is off the line, which is how the rule counts them.
        </p>
      </HelpSection>
      <HelpSection title="Each arm's rule">
        <p>
          <strong>No leg the other way</strong>: it may add to a strike but not hold it both long and short.{" "}
          <strong>Not the same short pair</strong>: it may not open the same two short strikes twice. <strong>No strike twice</strong>: any
          strike held refuses a new leg. The rule is the one its config sets now.
        </p>
      </HelpSection>
      <HelpSection title="Which strike refused an entry">
        <p>MEIC records that a held strike refused an entry, not which one.</p>
      </HelpSection>
    </>
  ),
};

export function StrikesCard({
  held,
  symbol,
  others,
  spot,
  colours,
  open,
}: {
  /** Undefined while it is read, null where the read failed. */
  held: Occupancy | null | undefined;
  symbol: string | null;
  /** The other symbols the session checked. */
  others: string[];
  spot: number | null;
  colours: Map<string, string>;
  open: boolean;
}) {
  const legs = held?.legs ?? [];
  const own = heldStrikes(legs, false);
  // A live page reads one arm, and it is never set apart; a paper day may leave only the ones that are.
  const rows = own.length > 0 ? own : heldStrikes(legs, true);
  const left = heldStrikes(legs, true).length - rows.length;
  const axis = strikeAxis(rows, spot);
  const at = (v: number) => `${(((v - axis!.lo) / (axis!.hi - axis!.lo)) * 100).toFixed(2)}%`;
  return (
    <Card
      title="Strikes held"
      collapseKey="meic-attempts-strikes"
      className="lv-12 ss-card"
      help={STRIKES_HELP}
      warnings={
        axis === null ? undefined : (
          <>
            {others.length > 0 && (
              <WarnChip tone="plain" label={`${symbol ?? ""} only`} title="One symbol a chart">
                <p>The session also checked {others.join(" and ")}; pick a symbol above to draw it.</p>
              </WarnChip>
            )}
            {left > 0 && <span className="chip">control set apart</span>}
          </>
        )
      }
    >
      {held === undefined ? (
        <CardWait shape="chart" />
      ) : held === null ? (
        <p className="ts-empty">the open condors could not be read</p>
      ) : axis === null ? (
        <div className="abd-none is-small">
          <b>Nothing is open</b>
          <p>{open ? "No arm holds a condor right now." : "This fills in during a session, from the first entry to the close."}</p>
        </div>
      ) : (
        <>
          <div className="at-held-row at-head">
            <span>Arm, and its strike rule</span>
            <span>Condors open</span>
            <span>Legs by strike</span>
          </div>
          <ul className="at-rows">
            {rows.map((r) => (
              <li key={r.arm} className="at-held-row">
                <span className="fo-name">
                  <b>
                    <i className="fo-key" style={{ background: colours.get(r.arm) }} />
                    {r.arm}
                  </b>
                  {held.rules?.[r.arm] !== undefined && <small>{RULE[held.rules[r.arm]!]}</small>}
                </span>
                <span className="at-num">{fmtCount(r.condors)}</span>
                <span
                  className="at-strikes"
                  role="img"
                  style={{ "--at-mark": `${(axis.step * 86).toFixed(2)}%` } as CSSProperties}
                  aria-label={`${condors(r.condors)}: ${r.strikes
                    .flatMap((s) =>
                      s.legs.map(
                        (l) =>
                          `${l.sign < 0 ? "short" : "long"} ${fmtCount(l.count)} ${fmtPrice(s.strike)} ${l.right === "P" ? "put" : "call"}`,
                      ),
                    )
                    .join(", ")}`}
                >
                  {r.strikes.map((s) => (
                    <span key={s.strike} style={{ left: at(s.strike) }} data-legs={s.legs.length}>
                      {s.legs.map((l) => (
                        <i
                          key={`${l.right}${String(l.sign)}`}
                          className={l.sign < 0 ? "at-short" : "at-long"}
                          title={`${l.sign < 0 ? "short" : "long"} ${fmtCount(l.count)}, ${fmtPrice(s.strike)} ${l.right === "P" ? "put" : "call"}`}
                        >
                          {l.count}
                        </i>
                      ))}
                    </span>
                  ))}
                  {spot !== null && <i className="at-now" style={{ left: at(spot) }} />}
                </span>
              </li>
            ))}
          </ul>
          <div className="at-held-row at-axis" aria-hidden="true">
            <span className="at-lane">
              {axis.ticks.map((t) => (
                <em key={t} style={{ left: at(t) }}>
                  {fmtPrice(t)}
                </em>
              ))}
            </span>
          </div>
          <ul className="mt-legend abd-legend">
            <li>
              <i className="at-short" />
              short
            </li>
            <li>
              <i className="at-long" />
              long
            </li>
            {spot !== null && (
              <li>
                <i className="fo-at" />
                {symbol} {fmtPrice(spot)}
              </li>
            )}
          </ul>
        </>
      )}
      <Foot>
        {axis !== null && <More to="/meic/positions">Every position</More>}
        <More to="/meic/forest">Forest</More>
      </Foot>
    </Card>
  );
}

/* --- the tab ------------------------------------------------------------------------------ */

const HEAD_HELP: CardHelpContent = {
  title: "What this page reads",
  body: (
    <>
      <HelpSection title="One session's checks">
        <p>The session, symbol and era picked here choose the checks. The arm is picked by its lane; in live, above.</p>
      </HelpSection>
      <HelpSection title="Which arms">
        <p>
          Every arm that checked an entry this session. The control arm and past advisor arms trade far more often, so they come last and
          are left out of the strikes held.
        </p>
      </HelpSection>
    </>
  ),
};

export function MeicAttemptsTab(
  p: MeicHeadProps & {
    attemptsScope: AttemptsScope;
    /** The page's arm: the one read first. */
    arm: string | null;
    onArm: (arm: string | null) => void;
  },
) {
  const { mode, attemptsScope } = p;
  const attempts = useAttempts("meic", mode, p.day, attemptsScope);
  const market = useMarketHolidays();
  const [picked, setPicked] = useState<string | null>(null);
  const d = attempts.data;
  const { main, all } = symbolsOf(d?.timeline ?? []);
  const symbol = attemptsScope.symbol ?? main;
  // The day the checks are of, and one symbol: two on one price line would say nothing.
  const held = useOccupancy("meic", mode, d?.tradeDate ?? p.day, {
    ...attemptsScope,
    symbol,
    ready: d !== undefined && d.tradeDate !== null,
  });
  const date = d?.tradeDate ?? null;
  const early = date !== null && (market.data?.earlyCloses ?? []).includes(date);
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout">
      <Section concept="stand" tag={null} question="Which session is this?">
        <HeadCard
          p={p}
          apart={false}
          stale={[attempts, held].some((q) => q.isError && q.data !== undefined)}
          help={HEAD_HELP}
          collapseKey="meic-attempts-head"
        />
      </Section>
      {d === undefined ? (
        attempts.isError ? (
          <p className="ts-empty">
            the ledger could not be read: {attempts.error instanceof Error ? attempts.error.message : "unknown error"}
          </p>
        ) : (
          <CardWait shape="page" />
        )
      ) : d.arms.length === 0 ? (
        <p className="ts-empty">no entry check is recorded for this session</p>
      ) : (
        <AttemptsBody
          s={readSession(d, early, Date.now())}
          picked={picked}
          page={p.arm}
          held={held.data ?? (held.isError ? null : undefined)}
          symbol={symbol}
          others={all.filter((x) => x !== symbol)}
          before={date === null ? null : (p.sessions.find((x) => x < date) ?? null)}
          onDay={p.onDay}
          onPick={setPicked}
          onGo={mode === "live" ? () => undefined : p.onArm}
        />
      )}
      {date !== null && d !== undefined && d.arms.length > 1 && oneDetail(d.arms) === null && <MeicAgreement mode={mode} date={date} />}
    </div>
  );
}

/** The arm read below: the one picked, the page's, else the one with the most entries. */
export function focusArm(arms: ArmRailEntry[], picked: string | null, page: string | null): ArmRailEntry {
  const of = (name: string | null) => arms.find((a) => a.arm === name);
  return of(picked) ?? of(page) ?? arms[0]!;
}

export function AttemptsBody({
  s,
  picked,
  page,
  held,
  symbol,
  others = [],
  before = null,
  onDay = () => undefined,
  onPick,
  onGo,
}: {
  s: Session;
  picked: string | null;
  page: string | null;
  held: Occupancy | null | undefined;
  symbol: string | null;
  others?: string[];
  /** The session before this one, to open where nobody could enter. */
  before?: string | null;
  onDay?: (day: string) => void;
  onPick: (arm: string) => void;
  onGo: (arm: string | null) => void;
}) {
  const only = oneDetail(s.arms);
  const focus = focusArm(s.arms, picked, page);
  const spot = [...s.data.timeline].reverse().find((r) => r.symbol === symbol && r.spot !== null)?.spot ?? null;
  return (
    <>
      <Section concept="add" tag={null} question="When did each arm enter, and what held it back?">
        <LanesCard s={s} focus={focus.arm} onPick={onPick} />
      </Section>
      <Section concept="hist" tag={null} question={only !== null ? "Why did no arm enter?" : "Why did this arm not enter more?"}>
        {only !== null ? (
          <Card title="What stopped them" collapseKey="meic-attempts-arm" className="lv-12 ss-card" help={ARM_HELP}>
            <div className="abd-none">
              <b>Every check had one answer</b>
              <p>
                {only === "half_day_no_entries"
                  ? "A half day: MEIC takes no entries on it. The loop still ran and checked."
                  : `Each was refused: ${reasonWords(only)}.`}
              </p>
              {s.now === null && before !== null && (
                <button type="button" onClick={() => onDay(before)}>
                  Open {dayLabel(before)}
                </button>
              )}
            </div>
          </Card>
        ) : (
          <ArmCard s={s} arm={focus} onPick={onPick} onGo={() => onGo(focus.arm)} />
        )}
      </Section>
      <Section concept="room" tag={null} question="Where would a new leg be refused?">
        <StrikesCard held={held} symbol={symbol} others={others} spot={spot} colours={s.colours} open={s.now !== null} />
      </Section>
    </>
  );
}

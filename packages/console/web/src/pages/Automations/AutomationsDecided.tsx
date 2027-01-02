/**
 * Automations › decisions: what each automation decided on each session it was due. How many entered and what kept the
 * rest out, a square for every decision, and the one picked: each minute it tried, every rule in order, what it
 * opened, that whole day by the clock, and how the rule it turned on read on other days.
 *
 * Every decision, reason and reading is the module's (`cli decided`, `decided-one`, `decided-rule`), through
 * `/api/automations/decided`. `?from=`, `?to=`, `?auto=` and `?symbol=` narrow the page; `?outcome=` and `?why=` light
 * up squares and change no count; `?pick=` and `?date=` are the square picked.
 */
import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode, type RefObject } from "react";
import { Link } from "react-router-dom";
import type {
  AutomationDecidedCell,
  AutomationDecidedOne,
  AutomationDecidedRule,
  AutomationDecisionKind,
  AutomationRuleRead,
  AutomationsDecided,
  AutomationsPayload,
} from "@console/shared";
import { CardHelpButton } from "../../components/CardHelp";
import { CardWait } from "../../components/CardWait";
import { Card } from "../../components/DataTable";
import { ExperimentalChip } from "../../components/ExperimentalChip";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { NARROW_QUERY } from "../../components/shell/railState";
import { etToday, useUrlDateRange } from "../../components/table/DateRange";
import { useAutomationDecidedOne, useAutomationDecidedRule, useAutomationsDecided } from "../../lib/api";
import { capital, endedWords } from "../../lib/automationsClosed";
import {
  KINDS,
  against,
  cellWords,
  dayLog,
  dueWords,
  endWords,
  kindWords,
  lastColumn,
  minuteWords,
  pickedOf,
  ruleScale,
  saidOf,
  spanWords,
  ticksOf,
  tilesOf,
  tryWords,
  type Picked,
  type Tile,
} from "../../lib/automationsDecided";
import { fmtCount, fmtPrice, plural } from "../../lib/format";
import { TESTED_STATUS } from "../../lib/testedStatus";
import { useMedia } from "../../lib/useMedia";
import { useReducedMotion } from "../../lib/useReducedMotion";
import { Legend, NR, Rows, help, shortDay } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Foot, More, dayLabel } from "../Meic/SummarySlide";
import { DayStep, Empty } from "../Screeners/IncomeParts";
import { useParamState } from "../Screeners/ScreenerParts";
import { Legs } from "./AutomationDayPick";
import { AutomationFilters } from "./AutomationFilters";
import { LoopChip } from "./AutomationsDay";
import { automationHref } from "./automationsModels";

/* --- the header ----------------------------------------------------------------------------- */

const PAGE_HELP = help("Automations decisions", [
  ["Paper only", TESTED_STATUS["automations"]!.words],
  ["What is here", "What each automation decided on each session it was due to trade, and the rule or the reading behind it."],
]);

export function AutomationsDecisionsHead() {
  return (
    <>
      <span className="pf-plain">
        <CardHelpButton cardTitle="Automations decisions" help={PAGE_HELP} />
      </span>
      <span className="chip">paper</span>
      <ExperimentalChip id="automations" />
      <div className="mf-controls ly-head">
        <LoopChip />
      </div>
    </>
  );
}

/* --- what lights up ------------------------------------------------------------------------- */

interface Light {
  outcome: string | null;
  why: string | null;
}
const lit = (c: AutomationDecidedCell, l: Light) => (l.outcome === null || c.kind === l.outcome) && (l.why === null || c.out === l.why);

/* --- what they decided ---------------------------------------------------------------------- */

const WHAT_HELP = help("What they decided", [
  ["One decision", "One automation on one session it was due to trade, however many minutes it tried."],
  ["Already full", "It or its group held the most it may. That is not a rule saying no."],
  ["No trade to place", "No expiry or strike fit, a leg had no price, or the trade was too big for its budget."],
  ["No data", "A price or a reading it needs was missing. This is a fault, not a decision."],
  ["Rolls", "A roll opens its next trade by itself, so it is not an entry and not counted as one."],
]);

function WhatCard({ t }: { t: AutomationsDecided }) {
  const kinds = KINDS.flatMap(({ id, words }) => (id === "pending" || t.counts[id] === 0 ? [] : [{ id, words, n: t.counts[id] }]));
  return (
    <Card
      title="What they decided"
      collapseKey="automations-decided-what"
      className="fl-w6 pf-cq"
      help={WHAT_HELP}
      warnings={
        t.pending > 0 ? (
          <span className="chip" title="Their entry time today has not passed yet. They are in no count here.">
            {t.pending} still to decide
          </span>
        ) : null
      }
    >
      <Lead value={`${fmtCount(t.counts.entered)} of ${fmtCount(t.decided)}`} unit="entered">
        {plural(t.sessionsDecided, "session")}, {plural(t.automations, "automation")}, one decision each session it was due
      </Lead>
      <div className="mt-stack dq-stack" role="img" aria-label={kinds.map((k) => `${k.n} ${k.words}`).join(", ")}>
        {kinds.map((k) => (
          <i key={k.id} className={`dq-k is-${k.id}`} style={{ flexGrow: k.n }} />
        ))}
      </div>
      <ul className="mt-legend ey-legend">
        {kinds.map((k) => (
          <li key={k.id}>
            <i className={`dq-k is-${k.id}`} />
            {k.words} <b>{fmtCount(k.n)}</b>
          </li>
        ))}
      </ul>
      <Rows
        rows={[
          { label: "Sessions with at least one entry", value: `${fmtCount(t.sessionsEntered)} of ${fmtCount(t.sessionsDecided)}` },
          { label: "Trades opened by a roll", value: fmtCount(t.rolledInto) },
          { label: "Trades that ended", value: fmtCount(t.trades) },
        ]}
      />
      <Foot>
        <More to="/automations/entries">How often each one enters</More>
      </Foot>
    </Card>
  );
}

/* --- what kept them out --------------------------------------------------------------------- */

const WHY_HELP = help("What kept them out", [
  ["The count", "Once a session, by the last thing that stopped it."],
  ["Pick a reason", "Its squares light up in the grid below. Pick it again to light them all."],
]);

/** Reasons listed before the rest are asked for. */
const REASONS = 6;

function WhyCard({ t, light, onWhy }: { t: AutomationsDecided; light: Light; onWhy: (why: string | null) => void }) {
  const [all, setAll] = useState(false);
  const listed = t.reasons.filter((r) => light.outcome === null || r.kind === light.outcome);
  const most = Math.max(1, ...listed.map((r) => r.count));
  const at = listed.findIndex((r) => r.out === light.why);
  const few = listed.length > REASONS + 1;
  const shown = all || !few ? listed : listed.filter((_, i) => i < REASONS || i === at);
  const rest = listed.length - shown.length;
  const left = listed.reduce((n, r) => n + r.count, 0) - shown.reduce((n, r) => n + r.count, 0);
  return (
    <Card title="What kept them out" collapseKey="automations-decided-why" className="fl-w6 pf-cq" help={WHY_HELP}>
      {listed.length === 0 ? (
        <Empty
          title={
            t.decided === 0
              ? t.pending > 0
                ? "None decided yet"
                : "Nothing was due"
              : t.decided === t.counts.entered
                ? "Nothing kept one out"
                : "No reason of this kind"
          }
        >
          {t.decided === 0
            ? t.pending > 0
              ? "Each one here may still enter today."
              : "Only trades that ended are here."
            : t.decided === t.counts.entered
              ? "Every decision here was an entry."
              : "Pick every outcome to see them all."}
        </Empty>
      ) : (
        <ul className="dq-why">
          {shown.map((r) => (
            <li key={`${r.kind}${r.out}`}>
              <button type="button" aria-pressed={r.out === light.why} onClick={() => onWhy(r.out === light.why ? null : r.out)}>
                <span>
                  {r.out}
                  <small title={r.names.join(", ")}>{r.names.join(", ")}</small>
                </span>
                <span className="dq-bar" aria-hidden="true">
                  <i className={`dq-k is-${r.kind}`} style={{ width: `${(100 * r.count) / most}%` }} />
                </span>
                <b>{fmtCount(r.count)}</b>
              </button>
            </li>
          ))}
        </ul>
      )}
      {few ? (
        <Foot>
          <button type="button" className="pf-more" aria-expanded={all} onClick={() => setAll((v) => !v)}>
            {all ? "Fewer" : `${plural(rest, "other reason")}, ${plural(left, "decision")}`}
          </button>
        </Foot>
      ) : null}
    </Card>
  );
}

/* --- every decision ------------------------------------------------------------------------- */

const GRID_HELP = help("Every decision", [
  ["A square", "One automation on one session. Hover it to read it, and pick it to see why below."],
  ["A dot", "A trade of its own ended that day. A ring: it rolled. An expired trade shows on the day its settlement is booked."],
  ["Order", "The ones switched on first, by the time they decide."],
]);

const mark = (c: AutomationDecidedCell | undefined) =>
  c === undefined || c.ended === 0 ? null : <u className={c.rolled === c.ended ? "is-roll" : undefined} />;

function GridCard({
  t,
  picked,
  light,
  end,
  size,
  onEnd,
  onPick,
}: {
  t: AutomationsDecided;
  picked: Picked | null;
  light: Light;
  end: number;
  size: number;
  onEnd: (end: number) => void;
  onPick: (name: string, date: string) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const start = Math.max(0, end - size);
  const days = t.sessions.slice(start, end);
  // An automation with nothing in the sessions on view is counted below the grid, not drawn as an empty row.
  const rows = t.rows.filter((r) => r.cells.some((c) => days.includes(c.session)));
  const away = t.rows.length - rows.length;
  const isCur = (name: string, day: string) => picked !== null && picked.row.name === name && picked.cell.session === day;
  const inView = picked !== null && days.includes(picked.cell.session);
  const first = rows.flatMap((r) => r.cells.filter((c) => days.includes(c.session)).map((c) => `${r.name}|${c.session}`))[0];
  // One square takes the Tab key; the arrows go between them.
  const stop = (name: string, day: string) => (inView ? isCur(name, day) : `${name}|${day}` === first);
  const move = (e: KeyboardEvent, r: number, c: number) => {
    const by = { ArrowLeft: [0, -1], ArrowRight: [0, 1], ArrowUp: [-1, 0], ArrowDown: [1, 0] }[e.key];
    if (by === undefined) return;
    e.preventDefault();
    for (let [y, x] = [r + by[0]!, c + by[1]!]; y >= 0 && y < rows.length && x >= 0 && x < days.length; y += by[0]!, x += by[1]!) {
      const to = box.current?.querySelector<HTMLButtonElement>(`button[data-at="${y}-${x}"]`);
      if (to) return to.focus();
    }
  };
  const shown = new Set(rows.flatMap((r) => r.cells.filter((c) => days.includes(c.session)).map((c) => c.kind ?? "off")));
  const lighting = light.outcome !== null || light.why !== null;
  return (
    <Card
      title="Every decision"
      collapseKey="automations-decided-grid"
      className="lv-12 pf-cq"
      help={GRID_HELP}
      warnings={
        lighting ? (
          <span className="chip" title="The other squares are dimmed. Every count on the page still covers them all.">
            lit: {light.why === null ? kindWords(light.outcome!) : light.why.toLowerCase()}
          </span>
        ) : null
      }
    >
      <div className="dq-grid" ref={box} role="group" aria-label="Every decision, an automation a row and a session a column">
        <div className="dq-row dq-cols" aria-hidden="true">
          <span>Automation</span>
          <span className="dq-cells" style={{ gridTemplateColumns: `repeat(${size}, minmax(0, 1fr))` }}>
            {days.map((d, i) => (
              <span key={d} title={dayLabel(d)}>
                <small>{i === 0 || d.slice(0, 7) !== days[i - 1]!.slice(0, 7) ? shortDay(d).split(" ")[0] : ""}</small>
                {Number(d.slice(8))}
              </span>
            ))}
          </span>
          <span>Entered</span>
        </div>
        {rows.map((r, y) => (
          <div key={r.name} className="dq-row">
            <span className="dq-name">
              <b>{r.name}</b>
              <small>
                {[r.structure, r.symbol].filter(Boolean).join(", ")}
                {r.on ? "" : ", off now"}
              </small>
            </span>
            <span className="dq-cells" style={{ gridTemplateColumns: `repeat(${size}, minmax(0, 1fr))` }}>
              {days.map((d, x) => {
                const c = r.cells.find((k) => k.session === d);
                if (c === undefined) return <i key={d} className="dq-sq is-none" title={`${dayLabel(d)}: not due`} />;
                const said = `${dayLabel(d)}: ${cellWords(c)}`;
                return (
                  <button
                    key={d}
                    type="button"
                    data-at={`${y}-${x}`}
                    className={`dq-sq ${c.kind === null ? "is-none" : `dq-k is-${c.kind}`} ${lighting && !lit(c, light) ? "is-dim" : ""}`}
                    title={said}
                    aria-label={`${r.name}, ${said}`}
                    aria-pressed={isCur(r.name, d)}
                    tabIndex={stop(r.name, d) ? 0 : -1}
                    onKeyDown={(e) => move(e, y, x)}
                    onClick={() => onPick(r.name, d)}
                  >
                    {mark(c)}
                  </button>
                );
              })}
            </span>
            <span className="dq-count">{r.decided === 0 ? "" : `${fmtCount(r.entered)} of ${fmtCount(r.decided)}`}</span>
          </div>
        ))}
      </div>
      <Legend
        items={[
          ...KINDS.filter((k) => shown.has(k.id)).map((k): [string, string] => [`dq-k is-${k.id}`, k.words]),
          ["dq-key is-none", "not due"],
          ...(rows.some((r) => r.cells.some((c) => c.ended > c.rolled && days.includes(c.session)))
            ? [["dq-key is-end", "a trade ended"] as [string, string]]
            : []),
          ...(rows.some((r) => r.cells.some((c) => c.rolled > 0 && days.includes(c.session)))
            ? [["dq-key is-roll", "a trade rolled"] as [string, string]]
            : []),
        ]}
      />
      {t.sessions.length > size ? (
        <div className="pf-mores pf-push dq-pages">
          <span className="muted">
            {shortDay(days[0]!)} to {shortDay(days.at(-1)!)}, {days.length} of {plural(t.sessions.length, "session")}
            {away > 0 ? `. ${plural(away, "other automation")} had nothing in these.` : ""}
          </span>
          <button type="button" className="pf-more" disabled={start === 0} onClick={() => onEnd(Math.max(size, end - size))}>
            <span aria-hidden="true">‹</span> Earlier
          </button>
          <button
            type="button"
            className="pf-more"
            disabled={end >= t.sessions.length}
            onClick={() => onEnd(Math.min(t.sessions.length, end + size))}
          >
            Later <span aria-hidden="true">›</span>
          </button>
        </div>
      ) : null}
    </Card>
  );
}

/* --- the square picked ---------------------------------------------------------------------- */

const PICK_HELP = help("Why it did that", [
  ["The readings", "The ones the loop recorded when it decided, a minute at a time."],
  ["The rules", "As they stood that session. The first one not met ends the try, so the ones after it were not checked."],
]);

const KIND_TONE: Partial<Record<string, "warn" | "ok" | "bad">> = { rule: "warn", unplaced: "warn", entered: "ok", no_data: "bad" };

const maxLoss = (v: number | null): ReactNode => (v === null ? NR : `$${Math.round(v).toLocaleString("en-US")}`);

function PickLead({ d, tries }: { d: AutomationDecidedOne; tries: number }) {
  const last = d.tries.at(-1);
  const o = d.opened;
  // The ledger counts the tries no record was kept of too.
  const most = Math.max(tries, d.tries.length);
  const waits = d.kind === "pending";
  if (d.kind === "entered")
    return (
      <div className="dq-leads">
        <Lead value={o?.minute == null ? "Entered" : minuteWords(o.minute)} unit={o?.minute == null ? "" : "entered"}>
          {d.tries.length > 0 ? tryWords(most) : "its tries were not recorded"}
        </Lead>
        {o === null || o.price === null || o.cash === null ? null : (
          <Lead value={fmtPrice(o.price)} unit="per share">
            <Cash v={o.cash} /> {o.cash < 0 ? "paid" : "taken in"}, at the middle price
          </Lead>
        )}
      </div>
    );
  if (d.turnedOn !== null && last !== undefined)
    return (
      <div className="dq-leads">
        <Lead value={d.turnedOn.read} unit={`at ${minuteWords(last.minute)}`}>
          {d.turnedOn.label}, {waits ? "so far" : most === 1 ? "its only try" : "its last try"}
        </Lead>
        {d.turnedOn.needs === null ? null : (
          <Lead value={<span className="dq-needs">{d.turnedOn.needs}</span>} unit="">
            {waits ? "needed, and it may still enter" : "needed, so it did not enter"}
          </Lead>
        )}
      </div>
    );
  const tried = last !== undefined || tries === 0 ? null : `It tried ${tries === 1 ? "once" : `${tries} times`} with nothing to read.`;
  return (
    <Lead
      value={<span className="dq-needs">{waits ? "Still to decide" : d.kind === "not_due" ? "Not due that day" : d.out}</span>}
      unit={last === undefined || d.later ? "" : `at ${minuteWords(last.minute)}`}
    >
      {waits && d.window !== null
        ? `It may enter from ${spanWords(...d.window)}.`
        : d.kind === "not_due"
          ? "It had no entry to decide. What ended that day is beside this."
          : [d.words, tried].filter((x) => x !== null).join(" ")}
    </Lead>
  );
}

const TileView = ({ t }: { t: Tile }) => (
  <li className={t.entered ? "is-entered" : undefined}>
    <small>{spanWords(t.from, t.to)}</small>
    <b className={t.read === null ? "is-words" : undefined}>{t.read ?? t.word}</b>
    <small>{[t.read === null ? null : t.word, t.tries > 1 ? `${t.tries} tries` : null].filter((x) => x !== null).join(", ")}</small>
  </li>
);

/** What a rule read: a date as a day, and a yes-or-no rule as its answer. */
function readOf(r: AutomationRuleRead): string {
  if (r.state === "rest") return "not reached";
  if (r.read === null) return r.state === "ok" ? "yes" : "no";
  return /^\d{4}-\d{2}-\d{2}$/.test(r.read) ? shortDay(r.read) : r.read;
}

function RuleList({ d, tries }: { d: AutomationDecidedOne; tries: number }) {
  // Only a rule that held it back before: not the last one it passed.
  const late = d.kind === "entered" && d.turnedOn?.passed === false ? d.turnedOn?.label : undefined;
  return (
    <ol className="dq-rules">
      {d.rules.map((r, i) => {
        const needs = r.check === "due" ? dueWords(d, r.label !== "Due") : r.needs;
        return (
          <li key={`${r.check}${i}`} className={`is-${r.state}`}>
            <i />
            <span>
              {r.label}
              {needs === null ? null : <small>{needs}</small>}
            </span>
            <b>{readOf(r)}</b>
            {r.state === "bad" ? (
              <span className="chip chip-warn" title="The first rule not met ends the try. The ones after it were not checked.">
                {d.kind === "pending" ? "not met yet" : "stopped here"}
              </span>
            ) : r.label === late ? (
              <span className="chip" title="It was not met on the tries before.">
                {tryWords(Math.max(tries, d.tries.length))}
              </span>
            ) : (
              <span />
            )}
          </li>
        );
      })}
    </ol>
  );
}

function Opened({ o }: { o: NonNullable<AutomationDecidedOne["opened"]> }) {
  const how =
    o.reason === "settlement" ? `settled, booked ${shortDay(o.closedOn!)}` : `${endedWords(o.reason)}, ${shortDay(o.closedOn ?? "")}`;
  return (
    <section>
      <h4>What it opened</h4>
      <Legs v={o} />
      <Rows
        rows={[
          { label: "Most it could lose", value: maxLoss(o.maxLoss) },
          o.closedOn === null
            ? { label: "How it ended", value: "still open" }
            : { label: `How it ended: ${how}`, value: <Cash v={o.net} /> },
        ]}
      />
    </section>
  );
}

function PickCard({ p, q }: { p: Picked; q: ReturnType<typeof useAutomationDecidedOne> }) {
  const d = q.data;
  const kind = p.cell.kind;
  const { tiles, before } = tilesOf(d?.tries ?? []);
  const tone = KIND_TONE[kind ?? ""];
  return (
    <Card
      title={`${p.row.name}, ${shortDay(p.cell.session)}`}
      collapseKey="automations-decided-pick"
      className={`dq-pick pf-cq ${d === undefined && !q.isError ? "is-loading" : ""}`}
      help={PICK_HELP}
      warnings={
        <span className={`chip ${tone === undefined ? "" : `chip-${tone === "bad" ? "missing" : tone}`}`}>{saidOf(kind, null)}</span>
      }
    >
      {d === undefined && !q.isError ? <CardWait shape="table" rows={6} /> : null}
      {(d === undefined && q.isError) || d?.ok === false ? (
        <WarnChip tone="bad" label="this decision could not be read" title="The automations module did not answer">
          <p>{d?.error ?? "It gave no reason."} It tries again by itself.</p>
        </WarnChip>
      ) : null}
      {d?.ok === true ? (
        <>
          <PickLead d={d} tries={p.cell.tries} />
          {!d.recorded && kind !== null && kind !== "pending" ? (
            <p className="muted dq-note">No record of each try was kept that session, so only its last reason is known.</p>
          ) : null}
          {d.later ? (
            <p className="muted dq-note">It was stopped again after the last try on record, so its readings then are not known.</p>
          ) : null}
          {tiles.length > 0 ? (
            <section>
              <h4>Each minute it tried</h4>
              <ul className="dq-tries">
                {before > 0 ? (
                  <li>
                    <small>before these</small>
                    <b>{before}</b>
                    <small>earlier tries</small>
                  </li>
                ) : null}
                {tiles.map((t) => (
                  <TileView key={t.from} t={t} />
                ))}
              </ul>
            </section>
          ) : null}
          {d.rules.length > 0 ? (
            <section>
              <h4>Every rule, in the order it checks them</h4>
              <RuleList d={d} tries={p.cell.tries} />
            </section>
          ) : null}
          {d.opened === null ? null : <Opened o={d.opened} />}
        </>
      ) : null}
      <Foot>
        <More to={automationHref(p.row.name)}>Its page</More>
        {d?.opened == null ? (
          <More to={`/automations/entries#${encodeURIComponent(p.row.name)}`}>How often it enters</More>
        ) : (
          <More
            to={`/automations/${d.opened.closedOn === null ? "positions" : "history"}?trade=${encodeURIComponent(d.opened.positionId)}`}
          >
            This trade
          </More>
        )}
      </Foot>
    </Card>
  );
}

/* --- that day, in order --------------------------------------------------------------------- */

const LOG_HELP = help("That day, in order", [
  ["What is listed", "Every entry decision and every trade that ended, by the clock. Pick a decision to open it, or a trade to read it."],
  ["Overnight", "A trade that expired is listed on the day its settlement is booked, before the open."],
  ["The net", "The trades listed that ended, after every cost."],
]);

function LogCard({
  t,
  picked,
  times,
  only,
  onPick,
  onDay,
}: {
  t: AutomationsDecided;
  picked: Picked;
  times: Record<string, number>;
  only: Record<string, string>;
  onPick: (name: string, date: string) => void;
  onDay: (date: string) => void;
}) {
  const day = picked.cell.session;
  const days = [...new Set(t.rows.flatMap((r) => r.cells.map((c) => c.session)))].sort().reverse();
  const end = t.ends.find((e) => e.session === day);
  // Under the same filters, so that its net is the one above.
  const closed = new URLSearchParams({ from: day, to: day, ...only }).toString();
  const when = (at: number) => (at < 0 ? "Overnight" : at > 1440 ? "–" : minuteWords(at));
  return (
    <Card
      title="That day, in order"
      collapseKey="automations-decided-log"
      className="dq-log pf-cq"
      help={LOG_HELP}
      warnings={
        end !== undefined && end.noNet > 0 ? (
          <span className="chip chip-warn" title="The ledger holds no net for them, so they are not in the sum.">
            {end.noNet} with no net, not counted
          </span>
        ) : null
      }
    >
      <DayStep days={days} day={day} onDay={(d) => onDay(d ?? days[0]!)} />
      <ul className="dq-day">
        {dayLog(t, day, times).map((r) =>
          r.kind === "decision" ? (
            <li key={r.row.name} className={r.row.name === picked.row.name ? "is-on" : undefined}>
              <button type="button" aria-pressed={r.row.name === picked.row.name} onClick={() => onPick(r.row.name, day)}>
                <span className="dq-at">{when(r.at)}</span>
                <i className={`dq-k is-${r.cell.kind}`} />
                <span>
                  <b>{r.row.name}</b>
                  <small>
                    {saidOf(r.cell.kind, r.cell.out)}
                    {r.cell.tries > 1 ? <em>{r.cell.tries} tries</em> : null}
                  </small>
                </span>
                <span />
              </button>
            </li>
          ) : (
            <li key={r.trade.positionId}>
              <Link to={`/automations/history?trade=${encodeURIComponent(r.trade.positionId)}`}>
                <span className="dq-at">{when(r.at)}</span>
                <i className={`dq-key ${r.trade.reason === "roll" ? "is-roll" : "is-end"}`} />
                <span>
                  <b>{r.trade.name}</b>
                  <small>{endWords(r.trade, shortDay(r.trade.opened))}</small>
                </span>
                <b>
                  <Cash v={r.trade.net} />
                </b>
              </Link>
            </li>
          ),
        )}
      </ul>
      {end === undefined ? null : (
        <Rows
          rows={[{ label: `${plural(end.trades.length - end.noNet, "trade")} ended, net`, value: <Cash v={end.net} />, total: true }]}
        />
      )}
      <Foot>
        <More to={`/automations/summary?date=${day}`}>The day</More>
        {end === undefined ? null : <More to={`/automations/history?${closed}`}>Closed trades</More>}
      </Foot>
    </Card>
  );
}

/* --- how close it came ---------------------------------------------------------------------- */

const RULE_HELP = help("How close it came", [
  ["Which rule", "The one that decided the square you picked: what stopped it or, where it entered, what it passed last."],
  [
    "Each dot",
    "The last reading on each session it was due. A hollow dot has none: an earlier check ended it, it could not be read, or it was not recorded.",
  ],
  ["Passed", "As the loop judged it that day, by the range it had then. The lines are the range of the square you picked."],
]);

function RuleCard({ name, q }: { name: string; q: ReturnType<typeof useAutomationDecidedRule> }) {
  const r = q.data;
  const ready = r !== undefined && r.ok && r.found;
  return (
    <Card
      title={ready ? `${r.label}, ${name}` : name}
      collapseKey="automations-decided-rule"
      className="lv-12 pf-cq"
      help={RULE_HELP}
      warnings={
        ready ? (
          <>
            {r.changed ? (
              <WarnChip label="its range changed" title="Not one range throughout">
                <p>This rule let through a different range on some of these sessions. Each was judged by the one it had that day.</p>
              </WarnChip>
            ) : null}
            {r.leftOut > 0 ? (
              <span className="chip" title="Narrow the dates to read the others.">
                {plural(r.leftOut, "session")} not read
              </span>
            ) : null}
          </>
        ) : null
      }
    >
      {r === undefined && !q.isError ? <CardWait shape="chart" /> : null}
      {(r === undefined && q.isError) || r?.ok === false ? (
        <WarnChip tone="bad" label="the readings could not be read" title="The automations module did not answer">
          <p>{r?.error ?? "It gave no reason."} It tries again by itself.</p>
        </WarnChip>
      ) : null}
      {ready ? (
        <div className="dq-close">
          <RuleGraph r={r} />
          <Rows
            rows={[
              { label: "Sessions with a reading", value: `${r.reached} of ${r.due}` },
              { label: "Passed", value: fmtCount(r.passed) },
              ...(r.closest === null ? [] : [{ label: `Closest miss, ${shortDay(r.closest.session)}`, value: r.closest.read ?? NR }]),
            ]}
          />
        </div>
      ) : null}
      <Foot>
        <More to={`/automations/entries#${encodeURIComponent(name)}`}>How often it enters</More>
      </Foot>
    </Card>
  );
}

const pointClass = (p: AutomationDecidedRule["points"][number]) =>
  p.value === null ? "is-none" : p.entered ? "is-entered" : p.passed === true ? "is-passed" : "is-missed";

/** Each session's reading on a stem from the end of the range it stood against. */
export function RuleGraph({ r }: { r: AutomationDecidedRule }) {
  const { lo, hi } = ruleScale(r);
  const y = (v: number) => Math.min(100, Math.max(0, (100 * (hi - v)) / (hi - lo)));
  const n = r.points.length;
  const x = (i: number) => (100 * (i + 0.5)) / n;
  const kinds = new Set(r.points.map(pointClass));
  const said = `${r.label}: ${r.reached} of ${plural(r.due, "session")} read it and ${r.passed} passed, ${r.needs ?? ""}`;
  const key: Array<[string, string]> = [
    ["is-entered", "it entered"],
    ["is-passed", "passed, but it did not enter"],
    ["is-missed", "did not pass"],
    ["is-none", "no reading"],
  ];
  return (
    <div>
      <div className="dq-graph">
        <div className="dq-plot" role="img" aria-label={said}>
          {r.bounds.map((b) => (
            <span
              key={b.side}
              className={`dq-line ${r.bounds.length > 1 ? `is-${b.side}` : ""}`}
              style={{ top: `${y(b.value).toFixed(2)}%` }}
            >
              <span>
                <b>{b.read}</b>
                <small>{b.side === "min" ? "or more" : "or less"}</small>
              </span>
            </span>
          ))}
          {r.points.map((p, i) => {
            const why = p.read ?? (p.recorded ? "no reading" : "no minute record");
            const to = p.value === null ? null : against(p.value, r);
            const top = p.value === null ? y(r.bounds[0]?.value ?? lo) : y(p.value);
            return (
              <span key={p.session} title={`${dayLabel(p.session)}: ${why}${p.entered ? ", entered" : ""}`}>
                {to === null ? null : (
                  <i
                    className="dq-stem"
                    style={{
                      left: `${x(i).toFixed(2)}%`,
                      top: `${Math.min(top, y(to)).toFixed(2)}%`,
                      height: `${Math.abs(top - y(to)).toFixed(2)}%`,
                    }}
                  />
                )}
                <i className={`dq-dot ${pointClass(p)}`} style={{ left: `${x(i).toFixed(2)}%`, top: `${top.toFixed(2)}%` }} />
              </span>
            );
          })}
        </div>
        <div className="ad-times" aria-hidden="true">
          {ticksOf(n).map((i) => (
            <span key={i} style={{ left: `${x(i).toFixed(2)}%` }}>
              {shortDay(r.points[i]!.session)}
            </span>
          ))}
        </div>
      </div>
      <Legend items={key.filter(([k]) => kinds.has(k as ReturnType<typeof pointClass>)).map(([k, words]) => [`dq-dot ${k}`, words])} />
    </div>
  );
}

/* --- the page ------------------------------------------------------------------------------- */

/** On a tablet or a phone a press brings what it opened into view; on a desktop nothing moves. Counted, so pressing
 *  the one already picked goes there too. */
function useJump(): () => void {
  const narrow = useMedia(NARROW_QUERY);
  const still = useReducedMotion();
  const [presses, press] = useState(0);
  const seen = useRef(0);
  useEffect(() => {
    if (presses === seen.current) return;
    seen.current = presses;
    if (narrow) document.querySelector(".dq-pick")?.scrollIntoView({ block: "start", behavior: still ? "auto" : "smooth" });
  }, [presses, narrow, still]);
  return () => press((n) => n + 1);
}

function PickedParts({
  t,
  picked,
  only,
  named,
  onPick,
  onDay,
}: {
  t: AutomationsDecided;
  picked: Picked;
  only: Record<string, string>;
  named: RefObject<boolean>;
  onPick: (name: string, date: string) => void;
  onDay: (date: string) => void;
}) {
  const { name } = picked.row;
  const date = picked.cell.session;
  const q = useAutomationDecidedOne(name, date);
  // A link that names a decision lands on it, once it has been read.
  useEffect(() => {
    if (!q.isFetched || !named.current) return;
    named.current = false;
    document.querySelector(".dq-pick")?.scrollIntoView({ block: "start" });
  }, [q.isFetched, named]);
  return (
    <>
      <Section concept="live" tag={null} question="Why did it do that?">
        <PickCard p={picked} q={q} />
        <LogCard t={t} picked={picked} times={q.data?.times ?? {}} only={only} onPick={onPick} onDay={onDay} />
      </Section>
      {q.data?.turnedOn == null ? null : <OtherDays name={name} date={date} />}
    </>
  );
}

function OtherDays({ name, date }: { name: string; date: string }) {
  const { from, to } = useUrlDateRange();
  const q = useAutomationDecidedRule({ name, date, from, to });
  // It turned on no number after all: the ledger moved on between the two reads.
  if (q.data?.ok === true && !q.data.found) return null;
  return (
    <Section concept="hist" tag={null} question="How close did it come on other days?">
      <RuleCard name={name} q={q} />
    </Section>
  );
}

export function AutomationsDecidedView({ breaks }: { breaks: AutomationsPayload["measurementBreaks"] }) {
  const { params, set } = useParamState();
  const get = (k: string) => params.get(k) || null;
  const { from, to } = useUrlDateRange();
  const scope = { auto: get("auto"), symbol: get("symbol") };
  const light: Light = { outcome: get("outcome"), why: get("why") };
  const q = useAutomationsDecided({ from, to, ...scope });
  const t = q.isError ? null : (q.data ?? null);
  const jump = useJump();
  // Only the address the page was opened with: a square pressed here names one too.
  const named = useRef(get("pick") !== null);
  const size = useMedia("(max-width: 599px)") ? 10 : 20;

  const picked = t === null ? null : pickedOf(t, get("pick") ?? scope.auto, get("date"));
  // Where the reader left the columns, for these dates at this width.
  const key = [from, to, size].join("|");
  const [left, setLeft] = useState<{ key: string; end: number } | null>(null);
  const n = t?.sessions.length ?? 0;
  const at = picked === null ? -1 : t!.sessions.indexOf(picked.cell.session);
  const end = lastColumn(n, size, at, left?.key === key ? left.end : null);

  const pick = (name: string, date: string) => {
    setLeft({ key, end });
    set({ pick: name, date });
    jump();
  };
  const day = (date: string) => {
    const i = t!.sessions.indexOf(date);
    setLeft(i >= end - size && i < end ? { key, end } : null);
    set({ pick: picked!.row.name, date });
  };
  const ready = t !== null && t.ok && !t.absent;
  const narrowed = from !== null || to !== null || scope.auto !== null || scope.symbol !== null;
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout ey-layout dq-layout">
      <AutomationFilters
        label="Which decisions"
        today={t?.today ?? etToday()}
        breaks={breaks}
        picked={{ ...scope, outcome: light.outcome }}
        // Another outcome lights its own squares, so a reason picked before is let go.
        onFilter={(c) => set({ ...c, ...("outcome" in c ? { why: null } : {}) })}
        filters={[
          { key: "auto", name: "automation", all: "every automation", choices: t?.options.automations ?? [] },
          { key: "symbol", name: "symbol", all: "every symbol", choices: t?.options.symbols ?? [] },
          {
            key: "outcome",
            name: "outcome",
            all: "every outcome",
            choices: KINDS.filter((k) => k.id !== "pending" || (t?.pending ?? 0) > 0).map((k) => k.id as AutomationDecisionKind),
            of: kindWords,
          },
        ]}
        chips={
          t !== null && t.unrecorded.length > 0 ? (
            <WarnChip label={`${plural(t.unrecorded.length, "session")} without a minute record`} title="No record of each try">
              <p>{t.unrecorded.map(shortDay).join(", ")}: the last reason is known for each decision, with no readings and no minutes.</p>
            </WarnChip>
          ) : null
        }
      />
      {q.isLoading ? <CardWait shape="page" /> : null}
      {q.isError || t?.ok === false ? (
        <Empty title="The decisions could not be read">
          {capital(t?.error ?? "the console did not answer")}. It tries again by itself.
        </Empty>
      ) : null}
      {t !== null && t.ok && (t.absent || picked === null) ? (
        <Section concept="hist" tag={null} question="Which days did each one trade?">
          <Card title="Every decision" collapseKey="automations-decided-grid" className="lv-12" help={GRID_HELP}>
            <Empty title={narrowed ? "No decision matches these filters" : "Nothing has been decided yet"}>
              {narrowed ? "Widen the dates, or clear a filter." : "An automation shows here the first session it is due."}
            </Empty>
            {narrowed ? (
              <Foot>
                <button
                  type="button"
                  className="pf-more"
                  onClick={() => set({ from: null, to: null, auto: null, symbol: null, outcome: null, why: null })}
                >
                  Show every decision <span aria-hidden="true">›</span>
                </button>
              </Foot>
            ) : null}
          </Card>
        </Section>
      ) : null}
      {ready && picked !== null ? (
        <>
          <Section concept="stand" tag={null} question="What did they decide?">
            <WhatCard t={t} />
            <WhyCard t={t} light={light} onWhy={(why) => set("why", why)} />
          </Section>
          <Section concept="hist" tag={null} question="Which days did each one trade?">
            <GridCard t={t} picked={picked} light={light} end={end} size={size} onEnd={(e) => setLeft({ key, end: e })} onPick={pick} />
          </Section>
          <PickedParts
            t={t}
            picked={picked}
            named={named}
            only={{ ...(scope.auto === null ? {} : { auto: scope.auto }), ...(scope.symbol === null ? {} : { symbol: scope.symbol }) }}
            onPick={pick}
            onDay={day}
          />
        </>
      ) : null}
    </div>
  );
}

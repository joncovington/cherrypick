/**
 * Earnings' decisions tab: every exit the loop saw in the range picked, what held each one back and for how
 * long, and what the price did meanwhile; then the same over every exit closed since the rules last changed.
 *
 * One read (`/api/earnings/decisions`, server/src/readers/earningsDecisions.ts), and one more for the trade
 * opened step by step. The effect of a wait is before costs, against a middle price that often could not be
 * traded, and the cards say so.
 */
import { useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import type {
  EarningsBlocker,
  EarningsDecisionSpan,
  EarningsDecisions as Decisions,
  EarningsExitLane,
  EarningsWaitSum,
} from "@console/shared";
import { useEarningsDecision, useEarningsDecisions } from "../../lib/api";
import { fmtCount, plural } from "../../lib/format";
import { armWords, clock12, strategyWords } from "../../lib/earningsToday";
import {
  BLOCKERS,
  RANGE_WORDS,
  STEP_CLS,
  atWords,
  axisOf,
  exitWords,
  headOf,
  heldWords,
  laneName,
  quietWords,
  spanWords,
  stateWords,
  stepWords,
} from "../../lib/earningsDecisions";
import { CardWait } from "../../components/CardWait";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Fig, Foot, IntegrityChip, More, Pick, ZeroBar, dayLabel } from "../Meic/SummarySlide";
import { Legend, Money, NR, Rows, help, shortDay, whole } from "./EarningsParts";

const SPANS = ["day", "week", "month", "year", "all"] as const satisfies readonly EarningsDecisionSpan[];
/** Lanes, and trades that waited, shown before the rest are asked for; and set-apart ones. */
const LANES = 12;
const APART = 2;

export interface EarningsDecisionsProps {
  era?: string | null;
  pickers?: ReactNode;
  integrity?: ReactNode;
  integrityAttention?: boolean;
}

/* --- the head card --------------------------------------------------------------------- */

const HEAD_HELP = help("Which session this is", [
  ["The range", "It narrows the exits seen, what held them and what the wait did. A trade is shown as it stood when the range ended."],
  [
    "The figures since a date",
    "The last three cards read every exit closed since the exit rules last changed, whatever the range. The name and the era narrow them too.",
  ],
  ["Paper only", "These are the paper loop's decisions. No order is ever sent for one."],
]);

function Head({ p, x, symbol, onSet }: { p: EarningsDecisionsProps; x: Decisions | undefined; symbol: string | null; onSet: SetParams }) {
  const [open, setOpen] = useState(false);
  const names = x?.options.names ?? [];
  const list = symbol === null || names.includes(symbol) ? names : [symbol, ...names];
  return (
    <Card
      title="Earnings"
      collapseKey="earnings-decisions-head"
      className="is-head lv-12 mt-head"
      help={HEAD_HELP}
      controls={
        <>
          <Pick
            label="range"
            options={SPANS}
            value={x?.span ?? null}
            onPick={(s) => onSet({ span: s === "day" ? null : s, day: null, trade: null })}
          />
          {x?.span === "day" && (
            <span className="mt-day">
              <button
                type="button"
                aria-label="previous day"
                disabled={x.prev === null}
                onClick={() => onSet({ day: x.prev, trade: null })}
              >
                ‹
              </button>
              <b>{dayLabel(x.to!, x.today)}</b>
              <button type="button" aria-label="next day" disabled={x.next === null} onClick={() => onSet({ day: x.next, trade: null })}>
                ›
              </button>
            </span>
          )}
        </>
      }
      warnings={
        <>
          {x?.halfDay === true && (
            <WarnChip label="half day" title="The market closed early">
              <p>Every exit time moved with the close, and nothing was entered.</p>
            </WarnChip>
          )}
          <IntegrityChip p={p} open={open} onToggle={() => setOpen((v) => !v)} />
        </>
      }
    >
      <div className="mt-pickers">
        {p.pickers}
        <select
          className={`chip review-session-select ${symbol === null ? "" : "scope-select-off-default"}`}
          aria-label="name"
          value={symbol ?? ""}
          onChange={(e) => onSet({ symbol: e.target.value === "" ? null : e.target.value, trade: null })}
        >
          <option value="">all names</option>
          {list.map((v) => (
            <option key={v} value={v}>
              {v}
            </option>
          ))}
        </select>
      </div>
      {open ? <div className="mt-integrity-body">{p.integrity}</div> : null}
    </Card>
  );
}

/* --- what the loop decided ------------------------------------------------------------- */

const SEEN_HELP = help("Exits the loop saw", [
  [
    "An exit seen",
    "A check, once a minute, that found a reason to close a trade: its target, its stop, or one of the time and safety rules.",
  ],
  ["After a wait", "Something held the close back first. The next card says what."],
  ["Reason went away", "The price moved back before the close was allowed, so the trade stayed open."],
  ["Checks", "Every minute the loop looked at one of these trades. A check that found nothing to do is only counted here."],
]);

export function SeenCard({ x, onDay }: { x: Decisions; onDay: (day: string) => void }) {
  const s = x.seen;
  const lastDay = x.quiet?.lastDay ?? null;
  const chips = (
    <>
      {x.quiet !== null && x.quiet.lastCheck !== null && <span className="chip">last check {clock12(x.quiet.lastCheck)}</span>}
      {x.apart.length > 0 && (
        <WarnChip tone="plain" label="set-apart trades left out" title="Set apart">
          <p>
            The filtered and exit arms and the ended trials repeat trades the strategies made. They are listed below and are in no figure
            here.
          </p>
        </WarnChip>
      )}
    </>
  );
  return (
    <Card title="Exits the loop saw" collapseKey="earnings-decisions-seen" className="lv-12 ss-card" help={SEEN_HELP} warnings={chips}>
      {x.quiet !== null ? (
        <div className="ey-none">
          <b>{x.quiet.why === "none" || x.quiet.why === "entered" ? "Nothing to decide" : "Nothing decided"}</b>
          <p>{quietWords(x.quiet, x.running)}</p>
        </div>
      ) : (
        <div className="es-two">
          <div>
            <Lead
              value={s.trades === 0 ? "None" : `${fmtCount(s.closed)} of ${fmtCount(s.trades)}`}
              unit={s.trades === 0 ? "seen" : "closed"}
            >
              {s.trades === 0 ? "no open trade gave the loop a reason to get out" : "trades where the loop saw a reason to get out"}
            </Lead>
            {s.trades > 0 && (
              <dl className="mt-figs ed-figs">
                <Fig label="Taken at once">{s.atOnce}</Fig>
                <Fig label="After a wait">{s.waited}</Fig>
                <Fig label={x.running ? "Waiting now" : "Not closed"}>{s.waiting}</Fig>
                <Fig label="Reason went away">{s.gone}</Fig>
              </dl>
            )}
          </div>
          <Rows
            rows={[
              ...s.reasons.map((r) => ({ label: exitWords(r.reason), value: fmtCount(r.trades) })),
              { label: "Open trades with no exit seen", value: fmtCount(s.none) },
              { label: "Checks, one a minute", value: fmtCount(s.checks) },
            ]}
          />
        </div>
      )}
      <Foot>
        {x.quiet !== null && lastDay !== null && (
          <button type="button" className="pf-more" onClick={() => onDay(lastDay)}>
            Go to {shortDay(lastDay)}
          </button>
        )}
        <More to="/earnings/history">Every closed trade</More>
        {x.quiet === null && <More to="/earnings/positions">Positions</More>}
      </Foot>
    </Card>
  );
}

/* --- the lanes -------------------------------------------------------------------------- */

const lanesHelp = (x: Decisions) =>
  help("Every exit seen, and what held it", [
    [`Before ${clock12(x.exits)}`, "The first minutes' prices are read and not acted on, so an exit seen at the open waits."],
    [
      "Quotes too wide",
      `A leg's bid and ask were too far apart to trade fairly. After ${x.usual.patience} minutes the close is taken on wide quotes anyway.`,
    ],
    [
      "Waiting its turn",
      `One check closes ${x.perCheck} of the strategies' trades at most, so the next ones wait a minute. Each set-apart arm has its own count, and a close on expiration day never waits for one.`,
    ],
    [
      "Held",
      "Only the minutes something held back an exit the loop had seen, added up over every session. Minutes when the reason had gone away, or the loop was not running, are not counted.",
    ],
    ["The line", "The last session in the range an exit was seen on. Press a trade to read it step by step."],
  ]);

function Lane({
  l,
  x,
  axis,
  apart = false,
  on,
  onPick,
}: {
  l: EarningsExitLane;
  x: Decisions;
  axis: ReturnType<typeof axisOf>;
  apart?: boolean;
  on: boolean;
  onPick: (id: string) => void;
}) {
  const at = (m: number) => `${(((m - axis.from) / (axis.to - axis.from)) * 100).toFixed(2)}%`;
  const running = x.running && l.day === x.today;
  const end = stateWords(l, running);
  const dated = x.span !== "day" || l.first.day !== l.day;
  const said = [
    `${l.symbol} ${laneName(l, apart)}, ${exitWords(l.reason).toLowerCase()}`,
    `first seen ${dated ? `${shortDay(l.first.day)}, ` : ""}${atWords(l.first.at)}`,
    l.state === "closed" ? `closed ${end}` : end,
    ...l.runs.map((r) => `${BLOCKERS[r.kind].words(x.exits)} ${spanWords(r.to - r.from)}`),
  ].join(", ");
  const warn = l.state === "waiting" ? " is-wait" : l.state === "gone" ? " muted" : "";
  return (
    <li className={apart ? "is-apart" : undefined}>
      <button
        type="button"
        className={`ed-lane${on ? " is-on" : ""}`}
        aria-pressed={on}
        aria-label={said}
        onClick={() => onPick(l.orderId)}
      >
        <span className="ey-two ed-name">
          <b className="ey-id">{l.symbol}</b>
          <small>{laneName(l, apart)}</small>
        </span>
        <span className="ed-why">
          {exitWords(l.reason)}
          {apart && <span className="chip">set apart</span>}
        </span>
        <span className="ed-line" aria-hidden="true">
          {l.runs.map((r) => (
            <i
              key={`${r.kind}${r.from}`}
              className={BLOCKERS[r.kind].cls}
              style={{ left: at(r.from), width: at(axis.from + r.to - r.from) }}
            />
          ))}
          <i className={`ed-end is-${l.state}`} style={{ left: at(l.at) }} />
        </span>
        <span className="ey-n ed-first">
          {atWords(l.first.at)}
          {dated && <small>{shortDay(l.first.day)}</small>}
        </span>
        <span className={`ey-n ed-out${warn}`}>
          {end}
          {x.span !== "day" && <small>{shortDay(l.day)}</small>}
        </span>
        <b className={`ey-n ed-held${warn === " muted" ? "" : warn}`}>{heldWords(l.held)}</b>
      </button>
    </li>
  );
}

export function LanesCard({ x, on, onPick }: { x: Decisions; on: string | null; onPick: (id: string) => void }) {
  const [all, setAll] = useState(false);
  const [allApart, setAllApart] = useState(false);
  const lanes = all ? x.lanes : x.lanes.slice(0, LANES);
  const apart = allApart ? x.apart : x.apart.slice(0, APART);
  const shown = [...lanes, ...apart];
  const axis = axisOf(shown, x.exits);
  const at = (m: number) => `${(((m - axis.from) / (axis.to - axis.from)) * 100).toFixed(2)}%`;
  const kinds = (["early", "wide", "turn", "other"] as const).filter((k) => shown.some((l) => l.runs.some((r) => r.kind === k)));
  const ends = (["closed", "waiting", "gone"] as const).filter((s) => shown.some((l) => l.state === s));
  const endWords = { closed: "closed", waiting: "still waiting", gone: "reason went away" };
  return (
    <Card
      title="Every exit seen, and what held it"
      collapseKey="earnings-decisions-lanes"
      className="lv-12 ss-card"
      help={lanesHelp(x)}
      warnings={
        <>
          <span className="chip" title="for the strategies together; each set-apart arm has its own count">
            {x.perCheck} closes a minute at most
          </span>
          <span className="chip">{x.seen.waiting > 0 ? "waiting first" : "longest held first"}</span>
        </>
      }
    >
      <div className="ed-lane ed-cols" aria-hidden="true">
        <span>Trade</span>
        <span className="ed-why">Exit seen</span>
        <span className="ed-axis ey-n">
          {axis.ticks.map((m) => (
            <span key={m} className={m === axis.exits ? "is-exits" : undefined} style={{ left: at(m) }}>
              {atWords(m, true)}
            </span>
          ))}
        </span>
        <span className="ed-first">First seen</span>
        <span className="ed-out">Closed</span>
        <span className="ed-held">Held</span>
      </div>
      <ul className="ey-rows ed-lanes">
        {lanes.map((l) => (
          <Lane key={l.orderId} l={l} x={x} axis={axis} on={on === l.orderId} onPick={onPick} />
        ))}
        {apart.map((l) => (
          <Lane key={l.orderId} l={l} x={x} axis={axis} apart on={on === l.orderId} onPick={onPick} />
        ))}
      </ul>
      <Legend
        items={[
          ...kinds.map((k): [string, string] => [BLOCKERS[k].cls, BLOCKERS[k].words(x.exits)]),
          ...ends.map((s): [string, string] => [`ed-end is-${s}`, endWords[s]]),
        ]}
      />
      {(x.lanes.length > LANES || x.apart.length > APART) && (
        <Foot>
          {x.lanes.length > LANES && (
            <button type="button" className="pf-more" aria-expanded={all} onClick={() => setAll((v) => !v)}>
              {all ? "Fewer" : `All ${fmtCount(x.lanes.length)} trades`}
            </button>
          )}
          {x.apart.length > APART && (
            <button type="button" className="pf-more" aria-expanded={allApart} onClick={() => setAllApart((v) => !v)}>
              {allApart ? "Fewer set apart" : `All ${fmtCount(x.apart.length)} set-apart exits`}
            </button>
          )}
        </Foot>
      )}
    </Card>
  );
}

/* --- one trade, step by step --------------------------------------------------------------- */

const STEP_HELP = help("Step by step", [
  ["One line", "Checks in a row that decided the same thing, with the gross at the first and the last of them."],
  [
    "Gross",
    "What the trade had made at the loop's own price, before costs. It judges its target and stop on this. The last line runs from the price it decided on to the one it closed at.",
  ],
  [
    "Widest leg",
    "The gap between the bid and the ask, as a share of the option's price. A leg only a few cents wide passes whatever its share.",
  ],
]);

export function StepCard({ id, to, exits }: { id: string; to: string | null; exits: string }) {
  const q = useEarningsDecision(id, to);
  const d = q.data;
  const title = d === undefined ? "Step by step" : `${d.symbol} ${strategyWords(d.strategy).toLowerCase()}, step by step`;
  const head = d === undefined ? null : headOf(d);
  const price = (v: number | null) => (v === null ? NR : whole(v));
  return (
    <Card
      title={title}
      collapseKey="earnings-decisions-steps"
      className="lv-12 ss-card"
      help={STEP_HELP}
      warnings={
        d !== undefined && (
          <>
            {d.state === "waiting" &&
              (d.running ? <span className="chip chip-warn">waiting</span> : <span className="chip chip-warn">not closed</span>)}
            <span className="chip">{shortDay(d.day)}</span>
          </>
        )
      }
    >
      {q.isError ? (
        <p className="ts-empty">this trade's checks could not be read</p>
      ) : d === undefined ? (
        <CardWait shape="lines" />
      ) : (
        <div className="es-two">
          <div>
            {head !== null && (
              <Lead value={head.value} unit={head.unit}>
                {head.words}
              </Lead>
            )}
            <Rows
              rows={[
                ...(d.limit === null
                  ? []
                  : [{ label: d.reason === "stop_loss" ? "Stop, gross" : "Target, gross", value: <Cash v={d.limit} /> }]),
                { label: "Gross when first seen", value: <Cash v={d.firstGross} /> },
                {
                  label:
                    d.state === "closed" ? "Gross at the close" : d.running ? "Gross at the middle price now" : "Gross at the last check",
                  value: <Cash v={d.gross} />,
                },
                { label: "Held by wide quotes that session", value: spanWords(d.wide) },
                {
                  label: `Widest leg, limit ${Math.round(d.widestLimit)}%`,
                  value: d.widest === null ? "n/r" : `${Math.round(d.widest)}%`,
                },
              ]}
            />
          </div>
          <div>
            <div className="ey-cols ed-step" aria-hidden="true">
              <span>Time</span>
              <span>What the loop decided</span>
              <span>What stopped it</span>
              <span>Gross at start</span>
              <span>At end</span>
            </div>
            <ul className="ey-rows ed-steps">
              {d.earlier > 0 && <li className="ed-more muted">{plural(d.earlier, "earlier step")} not shown</li>}
              {d.steps.map((s, i) => {
                const w = stepWords(s, exits);
                const now = d.running && i === d.steps.length - 1 && s.state !== "closed";
                return (
                  <li key={`${s.from}${s.state}`} className={`ed-step${s.state === "hold" || s.state === "unpriced" ? " muted" : ""}`}>
                    <span className="ey-n">
                      {atWords(s.from, true)}
                      {now ? " – now" : s.to === s.from ? "" : ` – ${atWords(s.to, true)}`}
                    </span>
                    <span>
                      <i className={`ed-sq ${STEP_CLS(s)}`} />
                      {w.did}
                    </span>
                    <span className="muted">{w.why}</span>
                    <span className="ey-n">{price(s.grossFrom)}</span>
                    <span className="ey-n">{price(s.grossTo)}</span>
                  </li>
                );
              })}
            </ul>
          </div>
        </div>
      )}
      <Foot>
        {d?.open === false ? (
          <More to={`/earnings/history?trade=${encodeURIComponent(id)}`}>Its result</More>
        ) : (
          <More to={`/earnings/positions?trade=${encodeURIComponent(id)}`}>Its position</More>
        )}
      </Foot>
    </Card>
  );
}

/* --- what the wait did ------------------------------------------------------------------------ */

const WAIT_HELP = help("What the wait did", [
  [
    "The change",
    "The gross at the close less the gross at the check that first saw a reason to get out. It runs from that check, even if the reason went away for a while.",
  ],
  ["Before costs", "Fees and slippage would have been paid either way, so they are left out."],
  [
    "Not a test",
    "The first price is the loop's own, usually halfway between bid and ask, at a moment the loop would not or could not trade. This says what the price did, not what an earlier close would have made.",
  ],
]);

const NotTradable = () => (
  <WarnChip label="first price often not tradable" title="The price it starts from">
    <p>
      The change starts from the loop&apos;s own price when the exit was first seen. The quotes were often too wide, or the market had just
      opened, so that price could not have been had.
    </p>
  </WarnChip>
);

export function WaitCard({ x }: { x: Decisions }) {
  const [all, setAll] = useState(false);
  const w = x.wait;
  const rows = x.lanes.filter((l) => l.state === "closed" && l.held !== null).sort((a, b) => (b.change ?? 0) - (a.change ?? 0));
  const max = Math.max(1, ...rows.map((r) => Math.abs(r.change ?? 0)));
  const shown = all ? rows : rows.slice(0, LANES);
  return (
    <Card
      title={x.span === "day" && x.to === x.today ? "What the wait did today" : `What the wait did ${RANGE_WORDS[x.span]}`}
      collapseKey="earnings-decisions-wait"
      className="lv-12 ss-card"
      help={WAIT_HELP}
      warnings={
        <>
          <NotTradable />
          <span className="chip">before costs</span>
        </>
      }
    >
      <div className="es-two">
        <Lead value={<Cash v={w.change} />} unit="change while waiting">
          {w.higher === null ? NR : fmtCount(w.higher)} of {fmtCount(w.exits)} closed higher than when first seen
        </Lead>
        <Rows
          rows={[
            { label: `Gross when first seen${w.atMid ? ", at the middle price" : ""}`, value: <Cash v={w.first} /> },
            { label: "Change while waiting", value: <Cash v={w.change} /> },
            { label: "Gross at the close", value: <Cash v={w.close} />, total: true },
            ...(x.seen.atOnce === 0
              ? []
              : [{ label: `Same change on the ${fmtCount(x.seen.atOnce)} taken at once`, value: <Cash v={w.once} /> }]),
          ]}
        />
      </div>
      <div className="ey-cols ed-wait" aria-hidden="true">
        <span>Trade</span>
        <span className="ed-c1">Waited</span>
        <span className="ed-c2">When first seen</span>
        <span className="ed-c2">At the close</span>
        <span />
        <span>Change</span>
      </div>
      <ul className="ey-rows ed-waits">
        {shown.map((l) => (
          <li key={l.orderId} className="ed-wait">
            <span className="ey-two">
              <b className="ey-id">{l.symbol}</b>
              <small>{strategyWords(l.strategy)}</small>
            </span>
            <span className="ey-n ed-c1">
              {atWords(l.first.at)} to {atWords(l.at)}
              {(x.span !== "day" || l.first.day !== l.day) && (
                <small>{l.first.day === l.day ? shortDay(l.day) : `${shortDay(l.first.day)} to ${shortDay(l.day)}`}</small>
              )}
            </span>
            <Money v={l.firstGross} cls="ed-c2" />
            <Money v={l.closeGross} cls="ed-c2" />
            <ZeroBar v={l.change} max={max} />
            <Money v={l.change} cls="ed-sum" />
          </li>
        ))}
      </ul>
      <Legend
        items={[
          ["ey-kept", "closed higher than first seen"],
          ["ey-lost", "closed lower"],
        ]}
      />
      <Foot>
        {rows.length > LANES && (
          <button type="button" className="pf-more" aria-expanded={all} onClick={() => setAll((v) => !v)}>
            {all ? "Fewer" : `All ${fmtCount(rows.length)}`}
          </button>
        )}
        <More to="/earnings/history">Every closed trade</More>
        <More to="/earnings/costs">Costs</More>
      </Foot>
    </Card>
  );
}

/* --- how it usually goes ------------------------------------------------------------------------- */

const USUAL_HELP = help("What held exits back", [
  ["Held longest by", "Each trade is counted once, under whatever held it for the most minutes."],
  ["Usual held", "The middle one of the waits in that row, in minutes an exit was seen and held back."],
  [
    "Closed higher, closed lower",
    "The change while waiting, added up apart for the trades that closed higher than when first seen and those that closed lower.",
  ],
  ["Taken at once", "Nothing held these back. Their change is the difference between the price decided on and the price taken."],
]);

const SinceChip = ({ x }: { x: Decisions }) => (
  <WarnChip tone="plain" label={`since ${shortDay(x.usual.since)}`} title="Which exits these are">
    <p>
      Every exit closed since the exit rules last changed, whatever range is picked above. Exits from before it waited under other rules.
    </p>
  </WarnChip>
);

const apartKey = (a: { key: string; arm: string | null }) =>
  a.arm !== null ? armWords(a.arm) : a.key === "filtered" ? "Filtered condor and fly" : "Ended trials";

function SumRow({ cls = "", name, s }: { cls?: string; name: ReactNode; s: EarningsWaitSum }) {
  const dash = <span className="muted">–</span>;
  return (
    <li className={`ed-sums ${cls}`}>
      <span>{name}</span>
      <span className="ey-n">{fmtCount(s.exits)}</span>
      <span className="ey-n">{s.usual === null ? dash : heldWords(s.usual)}</span>
      <span className="ey-n ed-c2">{s.longest === null ? dash : heldWords(s.longest)}</span>
      <Money v={s.higher} cls="ed-c1" />
      <Money v={s.lower} cls="ed-c1" />
      <Money v={s.change} cls="ed-sum" />
    </li>
  );
}

const Swatch = ({ kind, words }: { kind: EarningsBlocker | null; words: string }) => (
  <>
    <i className={`ed-sq ${kind === null ? "ed-hold" : BLOCKERS[kind].cls}`} />
    {words.charAt(0).toUpperCase() + words.slice(1)}
  </>
);

export function UsualCard({ x }: { x: Decisions }) {
  const u = x.usual;
  return (
    <Card
      title="What held exits back"
      collapseKey="earnings-decisions-usual"
      className="lv-12 ss-card"
      help={USUAL_HELP}
      warnings={
        <>
          <WarnChip label="no reading" title="What this cannot say">
            <p>
              Nothing here tests whether waiting pays. It is what prices did between the first look and the close, and a few large moves
              decide it.
            </p>
          </WarnChip>
          <SinceChip x={x} />
        </>
      }
    >
      {u.closed === 0 ? (
        <p className="ts-empty">no exit has closed since {shortDay(u.since)}</p>
      ) : (
        <>
          <div className="es-two">
            <Lead value={<Cash v={u.waited.change} />} unit="change while waiting">
              {plural(u.waited.exits, "exit")} waited, out of {fmtCount(u.closed)} closed, before costs
            </Lead>
            <Rows
              rows={[
                { label: "Waits that ran into another session", value: fmtCount(u.overnight) },
                { label: `Taken on wide quotes after ${u.patience} minutes`, value: fmtCount(u.tookWide) },
                { label: "Reason went away at least once", value: fmtCount(u.went) },
                { label: "Checks with no price for a trade", value: fmtCount(u.unpriced) },
              ]}
            />
          </div>
          <div className="ey-cols ed-sums" aria-hidden="true">
            <span>Held longest by</span>
            <span>Exits</span>
            <span>Usual held</span>
            <span className="ed-c2">Longest</span>
            <span className="ed-c1">Closed higher</span>
            <span className="ed-c1">Closed lower</span>
            <span>Change</span>
          </div>
          <ul className="ey-rows">
            {u.blockers.map((b) => (
              <SumRow key={b.kind} name={<Swatch kind={b.kind} words={BLOCKERS[b.kind].words(x.exits)} />} s={b} />
            ))}
            {u.blockers.length > 0 && <SumRow cls="is-total" name="All that waited" s={u.waited} />}
            {u.once.exits > 0 && <SumRow cls="muted" name={<Swatch kind={null} words="taken at once" />} s={u.once} />}
          </ul>
          {u.apart.length > 0 && (
            <>
              <div className="es-sub">
                Set apart, not in the figures above <span className="chip">set apart</span>
              </div>
              <ul className="ey-rows">
                {u.apart.map((a) => (
                  <SumRow key={a.key} cls="muted" name={apartKey(a)} s={a} />
                ))}
              </ul>
            </>
          )}
        </>
      )}
      <Foot>
        <More to="/earnings/changes">Changes</More>
        <More to="/earnings/screening">Screening</More>
      </Foot>
    </Card>
  );
}

const BY_HELP = help("By exit", [
  ["Closed on", "The rule that finally closed the trade. It can differ from the one first seen."],
  ["Change", "The gross at the close less the gross when an exit was first seen, on all of them, the ones taken at once included."],
]);

export function ByExitCard({ x }: { x: Decisions }) {
  const u = x.usual;
  return (
    <Card title="By exit" collapseKey="earnings-decisions-by" className="fl-w6 ss-card" help={BY_HELP} warnings={<SinceChip x={x} />}>
      <div className="ey-cols ed-by" aria-hidden="true">
        <span>Closed on</span>
        <span>Closed</span>
        <span>Waited</span>
        <span>Change</span>
      </div>
      <ul className="ey-rows">
        {u.reasons.map((r) => (
          <li key={r.reason} className="ed-by">
            <span>{exitWords(r.reason)}</span>
            <span className="ey-n">{fmtCount(r.closed)}</span>
            <span className="ey-n">{fmtCount(r.waited)}</span>
            <Money v={r.change} cls="ed-sum" />
          </li>
        ))}
        <li className="ed-by is-total">
          <span>All</span>
          <span className="ey-n">{fmtCount(u.closed)}</span>
          <span className="ey-n">{fmtCount(u.waited.exits)}</span>
          <Money v={u.all} cls="ed-sum" />
        </li>
      </ul>
      <Foot>
        <More to="/earnings/performance">Performance</More>
      </Foot>
    </Card>
  );
}

const LONG_HELP = help("How long exits were held", [
  ["The minutes", "Only minutes an exit was seen and something held it back, over every session. Exits taken at once are not here."],
]);
const LENGTHS = ["Up to 10 minutes", "11 to 30 minutes", "Over 30 minutes"];

export function LengthCard({ x }: { x: Decisions }) {
  const u = x.usual;
  const max = Math.max(1, ...u.lengths);
  return (
    <Card
      title="How long exits were held"
      collapseKey="earnings-decisions-long"
      className="fl-w6 ss-card"
      help={LONG_HELP}
      warnings={<SinceChip x={x} />}
    >
      {u.waited.usual === null ? (
        <p className="ts-empty">no exit has been held back since {shortDay(u.since)}</p>
      ) : (
        <>
          <Lead value={heldWords(u.waited.usual)} unit="usual time held">
            minutes an exit was seen and held back
          </Lead>
          <ul className="ed-long">
            {u.lengths.map((v, i) => (
              <li key={LENGTHS[i]}>
                <span>{LENGTHS[i]}</span>
                <span className="es-bar">
                  <i style={{ width: `${(v / max) * 100}%` }} />
                </span>
                <b className="ey-n">{fmtCount(v)}</b>
              </li>
            ))}
          </ul>
        </>
      )}
      <Foot>
        <More to="/earnings/history">History</More>
      </Foot>
    </Card>
  );
}

/* --- the tab --------------------------------------------------------------------------------------- */

type SetParams = (changes: Record<string, string | null>) => void;

export function EarningsDecisions(p: EarningsDecisionsProps) {
  const [params, setParams] = useSearchParams();
  const set: SetParams = (changes) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      if (v === null) next.delete(k);
      else next.set(k, v);
    }
    setParams(next, { replace: true });
  };
  const symbol = params.get("symbol");
  const q = useEarningsDecisions({ span: params.get("span"), day: params.get("day"), symbol, era: p.era ?? null });
  const x = q.data;
  const asked = params.get("trade");
  const lanes = x === undefined ? [] : [...x.lanes, ...x.apart];
  const on = lanes.find((l) => l.orderId === asked)?.orderId ?? lanes[0]?.orderId ?? null;
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">
      <Section concept="stand" tag={null} question="Which session is this?">
        <Head p={p} x={x} symbol={symbol} onSet={set} />
      </Section>
      {q.isError && <p className="ts-empty">the read failed: {q.error instanceof Error ? q.error.message : "unknown error"}</p>}
      {q.isLoading && <CardWait shape="page" />}
      {x !== undefined && !q.isError && (
        <>
          <Section concept="stand" tag={null} question="What did the loop decide?">
            <SeenCard x={x} onDay={(day) => set({ span: null, day, trade: null })} />
          </Section>
          {on !== null && (
            <Section concept="hist" tag={null} question="Which exits were held back, and for how long?">
              <LanesCard x={x} on={on} onPick={(id) => set({ trade: id })} />
              <StepCard key={on} id={on} to={x.to} exits={x.exits} />
            </Section>
          )}
          {x.wait.exits > 0 && (
            <Section concept="hist" tag={null} question="What did waiting cost or save?">
              <WaitCard x={x} />
            </Section>
          )}
          <Section concept="hist" tag={null} question="Is this how it usually goes?">
            <UsualCard x={x} />
          </Section>
          {x.usual.closed > 0 && (
            <Section concept="hist" tag={null} question="Which exits wait, and for how long?">
              <ByExitCard x={x} />
              <LengthCard x={x} />
            </Section>
          )}
        </>
      )}
    </div>
  );
}

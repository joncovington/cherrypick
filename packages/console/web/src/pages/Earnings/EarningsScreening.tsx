/**
 * Earnings' screening tab: which names report soon and how they read this morning, how names thin out from the
 * screen to a trade, how close the turned-away came, and what one session's scan reviewed.
 *
 * Two reads. `/api/earnings/screening` (server/src/readers/earningsScreening.ts) holds the morning scan and the
 * session's reviews; `/api/earnings/screen` holds the module's own counts over the era, which take a second or
 * two, so only their cards wait on them.
 */
import { useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import type {
  EarningsMiss,
  EarningsReviewDay,
  EarningsReviewGroup,
  EarningsScreenBreakdown,
  EarningsScreenCounts,
  EarningsScreening as Screening,
} from "@console/shared";
import { useEarningsScreen, useEarningsScreening } from "../../lib/api";
import { fmtCount, plural } from "../../lib/format";
import { clock12, strategyWords } from "../../lib/earningsToday";
import {
  BANDS,
  KIND_WORDS,
  LIMIT_AT,
  STATES,
  criterionWords,
  inBands,
  meterOf,
  missWords,
  nearOf,
  reportWords,
  stateOf,
  whyWords,
} from "../../lib/earningsScreening";
import { CardWait } from "../../components/CardWait";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { Lead } from "../Live/PortfolioCards";
import { Fig, Foot, IntegrityChip, More, dayLabel } from "../Meic/SummarySlide";
import { Legend, NR, ROWS, help, stamp } from "./EarningsParts";

const pct = (v: number | null, d = 0) => (v === null ? NR : `${v.toFixed(d)}%`);
const weekday = (iso: string) => new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", { weekday: "short", timeZone: "UTC" });

/* --- the head card --------------------------------------------------------------------- */

const HEAD_HELP = help("Which reading this is", [
  ["The era", "It narrows the counts and the sessions you can step back to. The names reporting soon are always this morning's."],
  ["Paper only", "These are the paper loop's screens. No order is ever sent for one."],
]);

export interface EarningsScreeningProps {
  era?: string | null;
  pickers?: ReactNode;
  integrity?: ReactNode;
  integrityAttention?: boolean;
}

export function ScanChip({ x }: { x: Screening }) {
  const s = x.scan;
  if (s.state === "none") return <span className="chip">no morning scan yet</span>;
  const at = stamp(s.at!, x.today);
  if (s.state === "running")
    return (
      <span className="chip">
        scanning, {fmtCount(s.done)} of {fmtCount(s.total)}
      </span>
    );
  if (s.state === "late")
    return (
      <WarnChip label="not scanned today" title="This morning's scan">
        <p>It has not finished today. What is shown is from {at}, and the entry scan ignores a reading from another day.</p>
      </WarnChip>
    );
  return (
    <span className="chip">
      scanned {at}, {s.total === 0 ? "no names" : `${fmtCount(s.done)} of ${fmtCount(s.total)}`}
    </span>
  );
}

function Head({ p, x }: { p: EarningsScreeningProps; x: Screening | undefined }) {
  const [open, setOpen] = useState(false);
  return (
    <Card
      title="Earnings"
      collapseKey="earnings-screening-head"
      className="is-head lv-12 mt-head"
      help={HEAD_HELP}
      warnings={<IntegrityChip p={p} open={open} onToggle={() => setOpen((v) => !v)} />}
    >
      <div className="mt-pickers">
        {p.pickers}
        {x !== undefined && <ScanChip x={x} />}
      </div>
      {open ? <div className="mt-integrity-body">{p.integrity}</div> : null}
    </Card>
  );
}

/* --- who reports soon ---------------------------------------------------------------------- */

const soonTitle = (x: Screening) => (x.scan.reach === 10 ? "Next ten sessions" : `Next ${plural(x.scan.reach, "session")}`);
const soonHelp = (x: Screening) =>
  help(soonTitle(x), [
    [
      "The morning check",
      "Each name is judged once before the open against the loosest limit any strategy uses. It opens nothing: the entry scan judges every name again on live prices.",
    ],
    ["Just misses", "Short of a limit, and inside the band the module calls a near miss."],
    ["May still clear", "Short on a reading that moves during the day, such as implied volatility, so it may pass by the entry scan."],
    ["Fails", "Well short on a reading that does not move much in a day: price, past reports or average volume."],
    ["Not checked", "A reading it is judged on is missing, such as an option chain that could not be read."],
    ["Stayed inside", "The share of past reports where the stock moved less than its options expected."],
    [
      "The days",
      `The scan's own day and the ${x.scan.reach} sessions after it. A report before the open is listed on its own date, and entered the session before.`,
    ],
  ]);

function DayBars({ x }: { x: Screening }) {
  const top = Math.max(1, ...x.days.map((d) => d.names));
  return (
    <div className="es-days">
      <ul>
        {x.days.map((d) => {
          const words = STATES.filter((s) => d.counts[s.state] > 0)
            .map((s) => `${d.counts[s.state]} ${s.label}`)
            .join(", ");
          return (
            <li
              key={d.day}
              role="img"
              title={words || "no names"}
              aria-label={`${dayLabel(d.day, x.today)}: ${plural(d.names, "name")}${words ? `, ${words}` : ""}`}
            >
              <b>{d.names}</b>
              <span className="es-stack">
                {[...STATES]
                  .reverse()
                  .map((s) =>
                    d.counts[s.state] === 0 ? null : (
                      <i key={s.state} className={s.cls} style={{ height: `${(d.counts[s.state] / top) * 104}px` }} />
                    ),
                  )}
              </span>
              <span>
                {d.day === x.today ? "Today" : weekday(d.day)}
                <br />
                <span className="ey-n">{Number(d.day.slice(8))}</span>
              </span>
            </li>
          );
        })}
      </ul>
      <Legend items={STATES.map((s) => [s.cls, s.label])} />
    </div>
  );
}

function Meter({ m }: { m: EarningsMiss }) {
  const at = meterOf(m);
  return at === null ? null : (
    <span className="es-meter" role="img" aria-label={missWords(m)}>
      <i style={{ width: `${at}%` }} />
      <i className="es-limit" style={{ left: `${LIMIT_AT}%` }} />
    </span>
  );
}

export function SoonCard({ x }: { x: Screening }) {
  const [all, setAll] = useState(false);
  const n = x.names.length;
  const rows = all ? x.names : x.names.slice(0, ROWS);
  const at = clock12(x.entryAt);
  const chips = n > 0 && (
    <>
      {x.notAtEntry.length > 0 && (
        <WarnChip tone="plain" label={`${x.notAtEntry.length} not judged at ${at}`} title="Limits the entry scan skips">
          <p>
            {x.notAtEntry.map(criterionWords).join(" and ")} {x.notAtEntry.length === 1 ? "is" : "are"} judged only in the morning. The
            entry scan is set to skip {x.notAtEntry.length === 1 ? "it" : "them"}, so a name that just misses there can still be entered.
          </p>
        </WarnChip>
      )}
      <WarnChip label="morning reading" title="Read before the open">
        <p>
          Implied volatility, open interest and the expected move change during the day, so a name short on those may still pass. One well
          short on price, past reports or average volume is failed now.
        </p>
      </WarnChip>
    </>
  );
  return (
    <Card title={soonTitle(x)} collapseKey="earnings-screening-soon" className="lv-12 ss-card" help={soonHelp(x)} warnings={chips}>
      {n === 0 ? (
        <div className="ey-none">
          <b>{x.scan.state === "none" ? "No morning scan yet" : `No names in the ${soonTitle(x).toLowerCase()}`}</b>
          <p>{emptyWords(x)}</p>
        </div>
      ) : (
        <>
          <div className="es-two">
            <div>
              <Lead
                value={`${fmtCount(x.counts.passes)} of ${fmtCount(n)}`}
                unit={n === 1 ? "passes the morning check" : "pass the morning check"}
              >
                screened again on live prices at {at}, so none is certain
              </Lead>
              <dl className="mt-figs es-figs">
                <Fig label="Pass">{x.counts.passes}</Fig>
                <Fig label="Just miss">{x.counts.near}</Fig>
                <Fig label="May still clear">{x.counts.clears}</Fig>
                <Fig label="Fail">{x.counts.fails}</Fig>
                <Fig label="Not checked">{x.counts.unchecked}</Fig>
              </dl>
            </div>
            {x.days.length === 0 ? <p className="ts-empty">the market calendar could not be read</p> : <DayBars x={x} />}
          </div>
          <NameCols last="What is short" />
          <ul className="ey-rows">
            {rows.map((r) => {
              const first = r.misses[0];
              const s = stateOf(r.state);
              return (
                <li key={`${r.symbol}${r.date}`} className="es-name">
                  <b className="ey-id">{r.symbol}</b>
                  <span className="es-when">{reportWords(r)}</span>
                  <span className="ey-n es-c">{r.expectedPct === null ? NR : <>±{pct(r.expectedPct, 1)}</>}</span>
                  <span className="ey-n es-c">{r.ivRv === null ? NR : r.ivRv.toFixed(2)}</span>
                  <span className="ey-n es-c">{pct(r.insidePct)}</span>
                  <span className="es-short">
                    {first === undefined ? (
                      <span className="muted">{r.state === "passes" ? "clears every limit" : (r.note ?? "no option chain read")}</span>
                    ) : (
                      <>
                        <span title={r.misses.map(missWords).join("; ")}>
                          {missWords(first)}
                          {r.misses.length > 1 && <span className="muted"> and {r.misses.length - 1} more</span>}
                        </span>
                        <Meter m={first} />
                      </>
                    )}
                  </span>
                  <span className="es-state">
                    <span className={s.chip}>{s.label}</span>
                  </span>
                </li>
              );
            })}
          </ul>
          {rows.some((r) => r.misses[0]?.measured != null) && (
            <Legend
              items={[
                ["es-toward", "how far toward the limit"],
                ["es-limit", "the limit"],
              ]}
            />
          )}
          {n > ROWS && (
            <Foot>
              <button type="button" className="pf-more" aria-expanded={all} onClick={() => setAll((v) => !v)}>
                {all ? "Fewer" : `${fmtCount(n - ROWS)} more ${n - ROWS === 1 ? "name" : "names"}`}
              </button>
            </Foot>
          )}
        </>
      )}
    </Card>
  );
}

function emptyWords(x: Screening): string {
  const s = x.scan;
  if (s.state === "none") return "The morning scan writes this list. It has not run here yet.";
  const at = stamp(s.at!, x.today);
  if (s.state === "running") return `The scan is running and has read ${fmtCount(s.done)} of ${fmtCount(s.total)}.`;
  if (s.state === "late") return `Today's scan has not finished. The last reading is from ${at}.`;
  return s.total === 0 ? `Last scanned ${at}. It found none to read.` : `Last scanned ${at}. Every name it read has reported.`;
}

function NameCols({ last }: { last: string }) {
  return (
    <div className="ey-cols es-name" aria-hidden="true">
      <span>Name</span>
      <span>Reports</span>
      <span className="es-c">Expected</span>
      <span className="es-c">IV to usual move</span>
      <span className="es-c">Stayed inside</span>
      <span className="es-short">{last}</span>
      <span />
    </div>
  );
}

/* --- how names thin out ------------------------------------------------------------------------ */

type Metrics = NonNullable<EarningsScreenCounts["metrics"]>;
const share = (v: number, of: number) => (of === 0 ? 0 : (v / of) * 100);

const STEPS_HELP = help("From the screen to a trade", [
  ["One unit", "Each count is one name, for one strategy, on one night. A name screened for four strategies counts four times."],
  ["Passed but did not open", "It cleared every check, and something after the screen stopped it. These rows add up to the difference."],
  ["Not recorded", "Passed before the module kept what happened next."],
]);

export function StepsCard({ m, entryAt }: { m: Metrics; entryAt: string }) {
  const b = m.breakdown;
  const early = m.funnel.prefiltered_symbols;
  const older = m.excluded
    .filter((e) => e.kind === "legacy" || e.kind === "retired" || e.kind === "unknown")
    .reduce((n, e) => n + e.rows, 0);
  const steps: Array<[string, string, number]> = [
    ["Screened", `${clock12(entryAt)}, on live prices`, b.screened],
    ["Passed every check", `${share(b.accepted, b.screened).toFixed(1)}% of screened`, b.accepted],
    ["Opened", `${share(b.opened, b.accepted).toFixed(0)}% of those that passed`, b.opened],
  ];
  const lost = b.accepted - b.opened;
  return (
    <Card
      title="From the screen to a trade"
      collapseKey="earnings-screening-steps"
      className="fl-w6 ss-card"
      help={STEPS_HELP}
      warnings={
        <>
          {older > 0 && (
            <WarnChip tone="plain" label={`${fmtCount(older)} older rows left out`} title="Not counted here">
              <p>Written under rules or strategies the module no longer has. Adding them in would mix two different screens.</p>
            </WarnChip>
          )}
          {early > 0 && (
            <WarnChip tone="plain" label={`${fmtCount(early)} set aside earlier`} title="Dropped before the screen">
              <p>
                {early === 1 ? "A name" : "Names"} dropped on the morning's past reports or average volume. Counted in names, so not part of
                these steps.
              </p>
            </WarnChip>
          )}
        </>
      }
    >
      <Lead value={fmtCount(b.opened)} unit="opened">
        from {fmtCount(b.screened)} screened, one for each name, strategy and night
      </Lead>
      <ul className="ey-rows es-steps">
        {steps.map(([name, note, v]) => (
          <li key={name}>
            <span className="ey-two">
              {name}
              <small>{note}</small>
            </span>
            <span className="es-bar">
              <i className="es-sole" style={{ width: `${v === 0 ? 0 : Math.max(1, share(v, b.screened))}%` }} />
            </span>
            <b className="ey-n">{fmtCount(v)}</b>
          </li>
        ))}
      </ul>
      {lost > 0 && (
        <>
          <div className="es-sub">{fmtCount(lost)} passed but did not open</div>
          <ul className="ey-rows es-drops">
            {b.drops.map((d) => (
              <li key={d.reason}>
                <span>{whyWords(d.reason)}</span>
                <b className="ey-n">{fmtCount(d.count)}</b>
              </li>
            ))}
            {b.unrecorded > 0 && (
              <li>
                <span className="muted">Not recorded</span>
                <b className="ey-n">{fmtCount(b.unrecorded)}</b>
              </li>
            )}
          </ul>
        </>
      )}
      <Foot>
        <More to="/earnings/decisions">Decisions</More>
      </Foot>
    </Card>
  );
}

const WHY_HELP = help("Why names were turned away", [
  ["Failed", "How many failed this check. One name can fail several, so the rows add up to more than were turned away."],
  ["Only this", "Turned away by this check and no other. Only these could be let in by moving its limit."],
  [
    "Checked first",
    "Volume, past reports, IV and whether options are listed need no option chain. When every strategy fails one of them, the module skips the rest to save time, so nobody knows what else would have failed.",
  ],
]);

export function WhyCard({ b }: { b: EarningsScreenBreakdown }) {
  const [all, setAll] = useState(false);
  const alone = b.chain.filter((r) => r.sole > 0);
  const never = b.chain.length - alone.length;
  const rows = all ? b.chain : alone;
  const top1 = Math.max(1, ...b.first.map((r) => r.total));
  const top2 = Math.max(1, ...rows.map((r) => r.total));
  return (
    <Card
      title="Why names were turned away"
      collapseKey="earnings-screening-why"
      className="fl-w6 ss-card"
      help={WHY_HELP}
      warnings={
        b.unmeasured > 0 && (
          <WarnChip label={`${fmtCount(b.unmeasured)} not measured`} title="Refused without a reading">
            <p>A reading was missing, so at least one limit was never judged. The missing readings are not counted as failures below.</p>
          </WarnChip>
        )
      }
    >
      <Lead value={fmtCount(b.rejected)} unit="turned away">
        one name can fail several checks, so the rows do not add up to this
      </Lead>
      {b.first.length > 0 && (
        <>
          <div className="ey-cols es-why">
            <span>Checked first, before the option chain</span>
            <span>Failed</span>
            <span />
          </div>
          <ul className="ey-rows">
            {b.first.map((r) => (
              <li key={r.reason} className="es-why">
                <span>{whyWords(r.reason)}</span>
                <span className="es-bar">
                  <i style={{ width: `${share(r.total, top1)}%` }} />
                </span>
                <b className="ey-n">{fmtCount(r.total)}</b>
                <span />
              </li>
            ))}
          </ul>
        </>
      )}
      {b.chain.length > 0 && (
        <>
          <div className="ey-cols es-why">
            <span>Checked on the option chain</span>
            <span>Failed</span>
            <span>Only this</span>
          </div>
          <ul className="ey-rows">
            {rows.map((r) => (
              <li key={r.reason} className="es-why">
                <span>{whyWords(r.reason)}</span>
                <span className="es-bar">
                  <i style={{ width: `${share(r.total, top2)}%` }} />
                  <i className="es-sole" style={{ width: `${share(r.sole, top2)}%` }} />
                </span>
                <b className="ey-n">{fmtCount(r.total)}</b>
                <b className={`ey-n ${r.sole === 0 ? "muted" : ""}`}>{fmtCount(r.sole)}</b>
              </li>
            ))}
          </ul>
          <Legend
            items={[
              ["es-total", "failed this check"],
              ["es-sole", "turned away by this check alone"],
            ]}
          />
        </>
      )}
      {never > 0 && (
        <Foot>
          <button type="button" className="pf-more" aria-expanded={all} onClick={() => setAll((v) => !v)}>
            {all ? "Fewer" : `${plural(never, "check")} that never acted alone`}
          </button>
        </Foot>
      )}
    </Card>
  );
}

/* --- how close they came -------------------------------------------------------------------------- */

const NEAR_HELP = help("Near misses against each limit", [
  ["Who is here", "Only what one check alone turned away. A name that failed several would still fail the rest."],
  ["The distance", "How far the reading sat from the limit in force that night, as a share of the limit."],
  ["Checked first", "The option checks were not run on most of these, so a looser limit would not let them all in."],
]);

function BandRow({ d }: { d: EarningsScreenBreakdown["distances"][number] }) {
  const words = d.bands.map((v, i) => `${fmtCount(v)} ${BANDS[i]![1]}`).join(", ");
  return (
    <li className="es-near-row">
      <span>{whyWords(d.reason)}</span>
      <span className="es-bands" role="img" aria-label={`${whyWords(d.reason)}: ${words}`} title={words}>
        {d.bands.map((v, i) => (v === 0 ? null : <i key={i} className={BANDS[i]![0]} style={{ flex: v }} />))}
      </span>
      <b className="ey-n">{fmtCount(d.bands[0])}</b>
      <span className="ey-n muted">of {fmtCount(inBands(d.bands))}</span>
    </li>
  );
}

export function NearCard({ b }: { b: EarningsScreenBreakdown }) {
  const near = nearOf(b);
  const chain = b.distances.filter((d) => !d.first);
  const first = b.distances.filter((d) => d.first);
  return (
    <Card
      title="Near misses against each limit"
      collapseKey="earnings-screening-near"
      className="lv-12 ss-card"
      help={NEAR_HELP}
      warnings={
        <>
          <WarnChip label="counts, not profit" title="What this cannot say">
            <p>A name that never traded has no result. This says how many sat near a limit, not what a looser limit would have made.</p>
          </WarnChip>
          <WarnChip tone="plain" label="yes or no checks left out" title="No distance to measure">
            <p>Weekly options, listed options and which side the skew picks are yes or no, so a name cannot be close.</p>
          </WarnChip>
          {b.unread > 0 && (
            <WarnChip tone="plain" label={`${fmtCount(b.unread)} with no reading`} title="Not in these bars">
              <p>Turned away by one check alone, before the module kept the figure it was judged on.</p>
            </WarnChip>
          )}
        </>
      }
    >
      {b.distances.length === 0 ? (
        <p className="ts-empty">nothing was turned away by one measured check alone</p>
      ) : (
        <>
          <Lead value={`${fmtCount(near.close)} of ${fmtCount(near.all)}`} unit="were within a tenth of the limit">
            option-chain checks, turned away by that one check alone
          </Lead>
          {chain.length > 0 && (
            <>
              <div className="ey-cols es-near-row">
                <span>Turned away by this check alone</span>
                <span>Within a tenth</span>
              </div>
              <ul className="ey-rows">
                {chain.map((d) => (
                  <BandRow key={d.reason} d={d} />
                ))}
              </ul>
            </>
          )}
          {first.length > 0 && (
            <>
              <div className="ey-cols es-near-row">
                <span>Checked first, mostly with no option chain read</span>
                <span />
              </div>
              <ul className="ey-rows">
                {first.map((d) => (
                  <BandRow key={d.reason} d={d} />
                ))}
              </ul>
            </>
          )}
          <Legend items={BANDS.map(([cls, words]) => [cls, words])} />
        </>
      )}
    </Card>
  );
}

/* --- one session's reviews ----------------------------------------------------------------------------- */

const REVIEW_HELP = help("Reviewed at the entry window", [
  [
    "Which names",
    "Every name the entry scan reached, reporting after that session's close or before the next open. One set aside earlier, on the morning's readings, is not listed.",
  ],
  ["Expected, IV to usual move, Stayed inside", "As read by the entry scan that afternoon, not that morning."],
  [
    "Why the others did not open",
    "Each name is listed once: under what stopped it after it passed, or under the check most strategies failed.",
  ],
]);

function Group({ g }: { g: EarningsReviewGroup }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="es-group">
      <b className="ey-n">{g.names.length}</b>
      <span className="ey-two">
        {whyWords(g.reason)}
        <small>{KIND_WORDS[g.kind]}</small>
      </span>
      <button type="button" className="es-names-btn" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        {open ? "hide" : g.names.length === 1 ? "name" : "names"}
      </button>
      {open && (
        <ul className="es-names">
          {g.names.map((n) => (
            <li key={n.symbol} title={reportWords(n)}>
              {n.symbol}
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

export function ReviewCard({ r, today, onDay }: { r: EarningsReviewDay | null; today: string; onDay: (day: string) => void }) {
  const others = r === null ? 0 : r.names - r.opened.length;
  return (
    <Card
      title="Reviewed at the entry window"
      collapseKey="earnings-screening-review"
      className="lv-12 ss-card"
      help={REVIEW_HELP}
      controls={
        r === null ? undefined : (
          <span className="mt-day">
            <button type="button" aria-label="previous day" disabled={r.prev === null} onClick={() => onDay(r.prev!)}>
              ‹
            </button>
            <b>{dayLabel(r.day, today)}</b>
            <button type="button" aria-label="next day" disabled={r.next === null} onClick={() => onDay(r.next!)}>
              ›
            </button>
          </span>
        )
      }
      warnings={
        r !== null &&
        r.assumed > 0 && (
          <WarnChip label={`${plural(r.assumed, "report time")} assumed`} title="No time on the calendar">
            <p>
              The calendar gave no report time for {r.assumed === 1 ? "this name" : "these names"}.{" "}
              {r.assumed === 1 ? "It was" : "They were"} taken as after the close.
            </p>
          </WarnChip>
        )
      }
    >
      {r === null ? (
        <p className="ts-empty">no entry scan is recorded in this era</p>
      ) : r.names === 0 ? (
        <div className="ey-none">
          <b>{r.empty?.startsWith("no earnings") ? "No earnings on the calendar for this session" : "No name reached the screen"}</b>
          <p>
            {r.empty === null || r.empty.startsWith("no earnings")
              ? "The entry scan ran and had nothing to review."
              : "The entry scan ran. Every name was set aside on the morning's readings."}
          </p>
        </div>
      ) : (
        <>
          <Lead value={`${fmtCount(r.opened.length)} of ${fmtCount(r.names)}`} unit="names opened at least one trade">
            reports after that close or before the next open
          </Lead>
          {r.opened.length > 0 && (
            <>
              <NameCols last="What opened" />
              <ul className="ey-rows">
                {r.opened.map((n) => (
                  <li key={n.symbol} className="es-name">
                    <b className="ey-id">{n.symbol}</b>
                    <span className="es-when">
                      {reportWords(n)}
                      {n.assumed && <span className="chip">time assumed</span>}
                    </span>
                    <span className="ey-n es-c">{n.expectedPct === null ? NR : <>±{pct(n.expectedPct, 1)}</>}</span>
                    <span className="ey-n es-c">{n.ivRv === null ? NR : n.ivRv.toFixed(2)}</span>
                    <span className="ey-n es-c">{pct(n.insidePct)}</span>
                    <span className="es-short ey-two">
                      {n.opened.map((s, i) => (i === 0 ? strategyWords(s) : strategyWords(s).toLowerCase())).join(", ")}
                      {n.others !== null && <small>others: {whyWords(n.others).toLowerCase()}</small>}
                    </span>
                    <span className="es-state">
                      <span className="chip chip-ok">opened</span>
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )}
          {others > 0 && (
            <>
              <div className="es-sub">
                {r.opened.length === 0 ? `${plural(others, "name")}, by why` : `The other ${plural(others, "name")}, by why`}
              </div>
              <ul className="ey-rows">
                {r.groups.map((g) => (
                  <Group key={`${g.kind}${g.reason ?? ""}`} g={g} />
                ))}
              </ul>
            </>
          )}
        </>
      )}
      <Foot>
        {r !== null && r.lastWithNames !== null && (
          <button type="button" className="pf-more" onClick={() => onDay(r.lastWithNames!)}>
            Go to the last day with names
          </button>
        )}
        <More to="/earnings/decisions">Decisions</More>
        <More to="/earnings/history">Every position</More>
      </Foot>
    </Card>
  );
}

/* --- the tab -------------------------------------------------------------------------------------------- */

export function EarningsScreening(p: EarningsScreeningProps) {
  const [params, setParams] = useSearchParams();
  const era = p.era ?? null;
  const q = useEarningsScreening({ day: params.get("day"), era });
  const counts = useEarningsScreen(era);
  const x = q.data;
  const m = counts.data?.ok === true ? counts.data.metrics : null;
  const onDay = (day: string) => {
    const next = new URLSearchParams(params);
    next.set("day", day);
    setParams(next, { replace: true });
  };
  const failed = counts.isError || (counts.data !== undefined && m === null);
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">
      <Section concept="stand" tag={null} question="Which reading is this?">
        <Head p={p} x={x} />
      </Section>
      {q.isError && <p className="ts-empty">the read failed: {q.error instanceof Error ? q.error.message : "unknown error"}</p>}
      {q.isLoading && <CardWait shape="page" />}
      {x !== undefined && !q.isError && (
        <>
          <Section concept="stand" tag={null} question="Who reports soon, and who passes?">
            <SoonCard x={x} />
          </Section>
          {failed ? (
            <Section concept="hist" tag={null} question="How do names thin out to a trade?">
              <Card title="From the screen to a trade" collapseKey="earnings-screening-steps" className="lv-12 ss-card">
                <p className="ts-empty">{counts.data?.error ?? "the module's own counts could not be read"}</p>
              </Card>
            </Section>
          ) : m === null ? (
            <Section concept="hist" tag={null} question="How do names thin out to a trade?">
              <Card title="From the screen to a trade" collapseKey="earnings-screening-steps" className="fl-w6 ss-card">
                <CardWait shape="lines" />
              </Card>
              <Card title="Why names were turned away" collapseKey="earnings-screening-why" className="fl-w6 ss-card">
                <CardWait shape="lines" />
              </Card>
            </Section>
          ) : m.breakdown.screened === 0 ? (
            <Section concept="hist" tag={null} question="How do names thin out to a trade?">
              <Card title="From the screen to a trade" collapseKey="earnings-screening-steps" className="lv-12 ss-card">
                <p className="ts-empty">no name has been screened in this era</p>
              </Card>
            </Section>
          ) : (
            <>
              <Section concept="hist" tag={null} question="How do names thin out to a trade?">
                <StepsCard m={m} entryAt={x.entryAt} />
                <WhyCard b={m.breakdown} />
              </Section>
              <Section concept="hist" tag={null} question="How close did the turned-away come?">
                <NearCard b={m.breakdown} />
              </Section>
            </>
          )}
          <Section concept="hist" tag={null} question="What was reviewed, and why was it taken or not?">
            <ReviewCard r={x.review} today={x.today} onDay={onDay} />
          </Section>
        </>
      )}
    </div>
  );
}

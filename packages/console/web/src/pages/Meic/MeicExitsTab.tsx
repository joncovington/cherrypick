/**
 * MEIC's exits tab: how each arm's condors ended over a range, whether its stops cost less than holding the
 * same sides to the settlement would have, and what became of a side once the index reached its short strike.
 * One read serves every card (`/api/meic/exits`); pressing an arm reads the rest of the tab for it alone.
 */
import { useState, type CSSProperties, type PointerEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { isAdvisedArm, type MeicEnding, type MeicExitArm, type MeicExits, type MeicStop } from "@console/shared";
import { CardWait } from "../../components/CardWait";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { getJson } from "../../lib/api";
import { etClock } from "../../lib/etTime";
import { fmtCount } from "../../lib/format";
import { byHour, extremes, noReading, stopBars, touchSum, type TouchSum } from "../../lib/meicExits";
import { Lead } from "../Live/PortfolioCards";
import { lineColours } from "./MeicArms";
import { ENDING_CLASS, type MeicScope } from "./MeicTables";
import { Cash, Foot, IntervalLine, More, RangeHead, columnShort, condors, dayLabel, useUrlRange, type MeicHeadProps } from "./SummarySlide";

const upper = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
/** "Dec 9": the weekday is not the point here. */
const shortDay = (iso: string) => dayLabel(iso).replace(/^\w+, /, "");
const count = (n: number, one: string) => `${fmtCount(n)} ${one}${n === 1 ? "" : "s"}`;
const share = (n: number, of: number) => (n === 0 ? <span className="muted">–</span> : `${Math.round((n / of) * 100)}%`);
const armName = (arm: string) => (isAdvisedArm(arm) ? arm.slice(arm.indexOf(":") + 1) : arm);

function useExits(p: MeicHeadProps, scope: MeicScope, range: string, ready: boolean) {
  const params = new URLSearchParams({ mode: p.mode, range });
  if (scope.symbol !== null) params.set("symbol", scope.symbol);
  if (scope.era !== null) params.set("era", scope.era);
  if (p.day !== null) params.set("date", p.day);
  const rest = params.toString();
  if (scope.profile !== null) params.set("profile", scope.profile);
  const q = useQuery<MeicExits>({
    queryKey: ["meic-exits", rest, scope.profile],
    queryFn: () => getJson<MeicExits>(`/api/meic/exits?${params.toString()}`),
    refetchInterval: 60_000,
    enabled: ready,
    // Pressing an arm changes everything but the list it was pressed in, so that list alone stands.
    placeholderData: (last, from) => (from?.queryKey[1] === rest ? last : undefined),
  });
  return { ...q, x: q.data };
}

/* --- how they ended ------------------------------------------------------------------- */

const ENDS_HELP: CardHelpContent = {
  title: "How each arm's condors ended",
  body: (
    <>
      <HelpSection title="One ending a condor">
        <p>
          <strong>Worthless</strong>: both sides reached the close out of the money. <strong>In the money</strong>: a side held to the close
          finished past its short strike. <strong>Stopped</strong>: a side was bought back at its stop. <strong>Closed early</strong>: the
          loop closed it before the bell without a stop, before a Fed decision or an expiry event.
        </p>
      </HelpSection>
      <HelpSection title="Reading one arm">
        <p>Press an arm to read the rest of this tab for it alone, and again to read every arm.</p>
      </HelpSection>
      <HelpSection title="Set apart">
        <p>
          The control arm and past studies trade far more often, so they are in none of the other figures on this tab until one is pressed.
          Arms with different rules hold at different times, so compare the shape of the bars before the net.
        </p>
      </HelpSection>
    </>
  ),
};

const ENDINGS: Array<{ key: MeicEnding; legend: string }> = [
  { key: "expired", legend: "expired worthless" },
  { key: "settled", legend: "settled in the money" },
  { key: "stopped", legend: "stopped" },
  { key: "early", legend: "closed early" },
];
const endedAt = (a: MeicExitArm, key: MeicEnding) => a.endings.find((e) => e.ending === key)?.trades ?? 0;

export function EndsCard({
  x,
  colours,
  picked,
  onPick,
}: {
  x: MeicExits;
  colours: Map<string, string>;
  picked: string | null;
  /** Null where one arm is all there is to read. */
  onPick: ((arm: string) => void) | null;
}) {
  const [all, setAll] = useState(false);
  const studies = x.arms.filter((a) => a.group === "advised");
  const shown = x.arms.filter((a) => a.group !== "advised" || all || a.arm === picked);
  const cells = (a: MeicExitArm) => (
    <>
      <span className="fo-name at-name">
        <i className="fo-key" style={{ background: colours.get(a.arm) }} />
        <b>{armName(a.arm)}</b>
      </span>
      <span className="at-n">{fmtCount(a.condors)}</span>
      <span className="mt-stack">
        {ENDINGS.filter((e) => endedAt(a, e.key) > 0).map((e) => (
          <i key={e.key} className={ENDING_CLASS[e.key]} style={{ flexGrow: endedAt(a, e.key) }} />
        ))}
      </span>
      <span className="xt-share">{share(endedAt(a, "expired"), a.condors)}</span>
      <span className="xt-share">{share(endedAt(a, "settled"), a.condors)}</span>
      <span className="xt-share is-kept">{share(endedAt(a, "stopped"), a.condors)}</span>
      <span className="xt-net">
        <Cash v={a.net === null ? null : Math.round((a.net / a.condors) * 100) / 100} />
      </span>
    </>
  );
  const said = (a: MeicExitArm) =>
    `${a.arm}: ${condors(a.condors)}, ${ENDINGS.filter((e) => endedAt(a, e.key) > 0)
      .map((e) => `${fmtCount(endedAt(a, e.key))} ${e.legend}`)
      .join(", ")}`;
  return (
    <Card
      title="How they ended, by arm"
      collapseKey="meic-exits-ends"
      className="lv-12 ss-card"
      help={ENDS_HELP}
      warnings={x.open > 0 ? <span className="chip">{fmtCount(x.open)} still open</span> : undefined}
    >
      {x.arms.length === 0 ? (
        <p className="ts-empty">no condor has closed in this window</p>
      ) : (
        <>
          <div className="at-row at-head xt-row">
            <span>Arm</span>
            <span>Condors</span>
            <span>Share of its condors</span>
            <span className="xt-share">Worthless</span>
            <span className="xt-share">In the money</span>
            <span className="xt-share is-kept">Stopped</span>
            <span className="xt-net">Net per condor</span>
          </div>
          <ul className="at-rows">
            {shown.map((a) => (
              <li key={a.arm} className={a.group === null ? undefined : "is-apart"}>
                {onPick === null ? (
                  <div className="at-row xt-row is-still" role="group" aria-label={said(a)}>
                    {cells(a)}
                  </div>
                ) : (
                  <button
                    type="button"
                    className="at-row xt-row"
                    aria-pressed={picked === a.arm}
                    aria-label={said(a)}
                    title={picked === a.arm ? "read every arm below" : "read only this arm below"}
                    onClick={() => onPick(a.arm)}
                  >
                    {cells(a)}
                  </button>
                )}
              </li>
            ))}
          </ul>
          <ul className="mt-legend xt-legend">
            {ENDINGS.filter((e) => shown.some((a) => endedAt(a, e.key) > 0)).map((e) => (
              <li key={e.key}>
                <i className={ENDING_CLASS[e.key]} />
                {e.legend}
              </li>
            ))}
          </ul>
        </>
      )}
      <Foot>
        {studies.length > 0 && (
          <button type="button" className="pf-more" aria-expanded={all} onClick={() => setAll((v) => !v)}>
            {all ? "Hide past studies" : `${fmtCount(studies.length)} past ${studies.length === 1 ? "study" : "studies"}`}
          </button>
        )}
        <More to="/meic/history">Closed trades</More>
        <More to="/meic/arms">Every arm</More>
      </Foot>
    </Card>
  );
}

/* --- a stop against holding ------------------------------------------------------------ */

const STOPS_HELP: CardHelpContent = {
  title: "Did the stops pay?",
  body: (
    <>
      <HelpSection title="The comparison">
        <p>
          What each stop paid to buy a side back, against what that same side cost at the settlement. Above zero, the stop was the cheaper
          of the two. The ledger records both for every stopped side.
        </p>
      </HelpSection>
      <HelpSection title="Before fees">
        <p>
          Neither side has its fees here. A side held to settlement in the money can also owe a settlement fee, so holding cost a little
          more than this shows.
        </p>
      </HelpSection>
      <HelpSection title="The interval">
        <p>
          Stops in one session answer to the same move, so the 95% interval is taken between sessions. While it holds zero, or there are
          fewer than five sessions, there is no reading yet.
        </p>
      </HelpSection>
      <HelpSection title="Left out">
        <p>
          A side stopped today, until the close settles it, and one on a condor closed before the bell. A stop also frees room for a later
          entry, which this does not count.
        </p>
      </HelpSection>
    </>
  ),
};

const CHART_PX = 150;
const price = (v: number) => v.toFixed(2);

function StopChart({ stops, colours }: { stops: MeicStop[]; colours: Map<string, string> }) {
  const [at, setAt] = useState<number | null>(null);
  const bars = stopBars(stops);
  const up = Math.max(0, ...bars.map((b) => b.diff));
  const down = Math.max(0, ...bars.map((b) => -b.diff));
  const px = (v: number) => Math.max(v === 0 ? 1 : 2, (Math.abs(v) / (up + down || 1)) * CHART_PX);
  const zero = (up / (up + down || 1)) * CHART_PX;
  const move = (e: PointerEvent<HTMLElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    if (box.width > 0) setAt(Math.min(bars.length - 1, Math.max(0, Math.floor(((e.clientX - box.left) / box.width) * bars.length))));
  };
  const bar = bars[at ?? 0]!;
  const one = bar.stops[0]!;
  const width = 100 / bars.length;
  const saved = stops.filter((s) => s.diff > 0).length;
  return (
    <div>
      <p className="at-read xt-read">
        {bar.stops.length === 1 ? (
          <>
            <b>{shortDay(one.tradeDate)}</b>
            <span>
              <i className="fo-key" style={{ background: colours.get(one.arm) }} />
              {armName(one.arm)}, {one.side} side
            </span>
            <span>
              paid <b>{price(one.paid)}</b>
            </span>
            <span>
              held <b>{price(one.held)}</b>
            </span>
          </>
        ) : (
          <span>average of {fmtCount(bar.stops.length)} stops</span>
        )}
        <b>
          <Cash v={Math.round(bar.diff * 100) / 100} />
        </b>
      </p>
      <div
        className="xt-chart"
        style={{ height: CHART_PX }}
        role="img"
        aria-label={`${fmtCount(saved)} of ${count(stops.length, "stop")} cost less than holding would have, from ${columnShort(stops[0]!.diff, 1)} to ${columnShort(stops[stops.length - 1]!.diff, 1)}`}
        onPointerMove={move}
        onPointerDown={move}
        onPointerLeave={(e) => e.pointerType === "mouse" && setAt(null)}
      >
        <i className="xt-zero" style={{ top: zero }} />
        {bars.map((b, i) => (
          <i
            key={i}
            className={`${b.diff > 0 ? "is-worthless" : "is-stopped"} ${i === at ? "is-at" : ""}`}
            style={{
              left: `${(i * width).toFixed(3)}%`,
              width: `calc(${width.toFixed(3)}% - ${bars.length > 45 ? 1 : 3}px)`,
              top: b.diff > 0 ? zero - px(b.diff) : zero,
              height: px(b.diff),
            }}
          />
        ))}
        {up > 0 && <em className="is-up">most saved {columnShort(stops[0]!.diff, 1)}</em>}
        {down > 0 && <em className="is-down">most lost {columnShort(stops[stops.length - 1]!.diff, 1)}</em>}
      </div>
      <ul className="mt-legend xt-legend">
        <li>
          <i className="is-worthless" />
          the stop saved money
        </li>
        <li>
          <i className="is-stopped" />
          holding would have been better
        </li>
      </ul>
    </div>
  );
}

function StopArms({ x, colours }: { x: MeicExits; colours: Map<string, string> }) {
  return (
    <table className="xt-table">
      <thead>
        <tr>
          <th scope="col">Arm</th>
          <th scope="col">Stops</th>
          <th scope="col">Saved money</th>
          <th scope="col">Paid</th>
          <th scope="col">If held</th>
          <th scope="col">Difference</th>
        </tr>
      </thead>
      <tbody>
        {x.stopArms.map((a) => (
          <tr key={a.arm} className={a.group === null ? undefined : "is-apart"}>
            <th scope="row" title={a.arm}>
              <i className="fo-key" style={{ background: colours.get(a.arm) }} />
              <b>{armName(a.arm)}</b>
              {a.group !== null && <span className="chip">{a.group === "advised" ? "past study, set apart" : "set apart"}</span>}
            </th>
            <td>{fmtCount(a.stops)}</td>
            <td>{fmtCount(a.saved)}</td>
            <td>
              <Cash v={a.paid} />
            </td>
            <td>
              <Cash v={a.held} />
            </td>
            <td>
              <Cash v={a.diff} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** What to say where no stop can be compared. */
export function noStopsWords(x: Pick<MeicExits, "waiting" | "unsettled">): { title: string; words: string } {
  if (x.waiting > 0)
    return {
      title: `${count(x.waiting, "side")} stopped today`,
      words: "The comparison comes at the close, once the settlement says what holding would have cost.",
    };
  if (x.unsettled > 0)
    return {
      title: "Nothing to compare with",
      words: `${count(x.unsettled, "side")} stopped here, with no settlement on record to set the cost against.`,
    };
  return {
    title: "No side was stopped",
    words: "An arm with a stop shows here once one closes a side. The arms that hold to settlement have none.",
  };
}

/** The history tab on exactly these days: the window can run past the first and last stop. */
function useStopLinks(stops: readonly MeicStop[]) {
  const mode = useSearchParams()[0].get("mode");
  const to = (from: string, until: string, more: Record<string, string>) =>
    `/meic/history?${new URLSearchParams({ ...(mode === null ? {} : { mode }), from, to: until, ...more }).toString()}`;
  const days = stops.map((s) => s.tradeDate).sort();
  return {
    all: days.length === 0 ? null : to(days[0]!, days[days.length - 1]!, { ending: "stopped" }),
    one: (s: MeicStop) => to(s.tradeDate, s.tradeDate, { trade: s.id }),
  };
}

export function StopsCard({ x, colours }: { x: MeicExits; colours: Map<string, string> }) {
  const t = x.total;
  const links = useStopLinks(x.stops);
  const none = noStopsWords(x);
  const left = x.waiting + x.unsettled;
  return (
    <Card
      title="Stopping against holding"
      collapseKey="meic-exits-stops"
      className="lv-12 ss-card"
      help={STOPS_HELP}
      warnings={
        t.stops === 0 ? undefined : (
          <>
            {noReading(x.perStop) && (
              <WarnChip label="no reading yet" title="Too soon to say">
                <p>
                  {x.perStop === null
                    ? "Fewer than five sessions had a stop, so there is no interval."
                    : "The interval still holds zero: over these sessions the stops could as well have cost money as saved it."}
                </p>
              </WarnChip>
            )}
            {left > 0 && (
              <WarnChip tone="plain" label={`${fmtCount(left)} left out`} title="Stops with nothing to compare">
                {x.waiting > 0 && <p>{count(x.waiting, "side")} stopped today: the close has yet to settle them.</p>}
                {x.unsettled > 0 && (
                  <p>{count(x.unsettled, "side")} with no settlement on record, or on a condor closed before the bell.</p>
                )}
              </WarnChip>
            )}
            <span className="chip">{count(t.sessions, "session")}</span>
          </>
        )
      }
    >
      {t.stops === 0 ? (
        <div className="abd-none">
          <b>{none.title}</b>
          <p>{none.words}</p>
        </div>
      ) : (
        <div className="at-two xt-two">
          <div>
            <Lead value={<Cash v={t.diff} />} unit="against holding">
              {fmtCount(t.saved)} of {count(t.stops, "stop")} cost less than the settlement would have
            </Lead>
            <div className="mt-line-head">
              <span>Per stop{x.perStop === null ? "" : ", 95% interval"}</span>
              <b>
                <Cash v={x.perStop?.mean ?? Math.round((t.diff / t.stops) * 100) / 100} />
              </b>
            </div>
            {x.perStop === null ? (
              <p className="pa-sub mt-no-interval">Too few sessions for an interval</p>
            ) : (
              <IntervalLine mean={x.perStop.mean} lo={x.perStop.ci95[0]} hi={x.perStop.ci95[1]} what="against holding, per stop" />
            )}
            <dl className="lt-sums mt-sums">
              <div>
                <dt>Paid at the stops</dt>
                <dd>
                  <Cash v={t.paid} />
                </dd>
              </div>
              <div>
                <dt>Holding them would have cost</dt>
                <dd>
                  <Cash v={t.held} />
                </dd>
              </div>
              <div className="is-total">
                <dt>Difference, before fees</dt>
                <dd>
                  <Cash v={t.diff} />
                </dd>
              </div>
            </dl>
          </div>
          <StopChart stops={x.stops} colours={colours} />
        </div>
      )}
      {x.stopArms.length > 0 && <StopArms x={x} colours={colours} />}
      <Foot>
        {links.all !== null && (
          <Link className="pf-more" to={links.all}>
            The stopped trades <span aria-hidden="true">›</span>
          </Link>
        )}
        <More to="/meic/changes">Changes</More>
      </Foot>
    </Card>
  );
}

/* --- after a touch --------------------------------------------------------------------- */

const TOUCH_HELP: CardHelpContent = {
  title: "Once a short strike is reached",
  body: (
    <>
      <HelpSection title="A touch">
        <p>
          The index reached the side&apos;s short strike at least once, as the loop saw it on its own checks. The sides of a condor count
          apart. A side still held has no ending yet, so it is not counted.
        </p>
      </HelpSection>
      <HelpSection title="Two kinds of arm">
        <p>
          An arm with a stop buys a side back at a set cost, whether or not the strike was reached. One without holds every side to the
          settlement. An arm that has stopped nothing is read by today&apos;s config.
        </p>
      </HelpSection>
    </>
  ),
};

const FATES: Array<{ key: Exclude<keyof TouchSum, "sides">; words: string; legend: string; ending: MeicEnding }> = [
  { key: "worthless", words: "Came back, ended worthless", legend: "worthless", ending: "expired" },
  { key: "settled", words: "Settled in the money", legend: "in the money", ending: "settled" },
  { key: "stopped", words: "Stopped", legend: "stopped", ending: "stopped" },
  { key: "early", words: "Closed early", legend: "closed early", ending: "early" },
];

export function TouchCard({ x }: { x: MeicExits }) {
  const kinds = [
    { name: "Arms that hold", t: touchSum(x.touches, false) },
    { name: "Arms with a stop", t: touchSum(x.touches, true) },
  ].filter((k) => k.t.sides > 0);
  return (
    <Card title="After a short is touched" collapseKey="meic-exits-touch" className="pf-cq fl-w6" help={TOUCH_HELP}>
      {kinds.length === 0 ? (
        <p className="muted">no short strike was reached</p>
      ) : (
        <>
          {kinds.map(({ name, t }) => {
            const fates = FATES.filter((f) => t[f.key] > 0);
            return (
              <div key={name}>
                <p className="mt-side-head">
                  <b>{name}</b>
                  {count(t.sides, "side")} touched
                </p>
                <div
                  className="mt-stack"
                  role="img"
                  aria-label={`${name}: ${fates.map((f) => `${fmtCount(t[f.key])} ${f.legend}`).join(", ")}`}
                >
                  {fates.map((f) => (
                    <i key={f.key} className={ENDING_CLASS[f.ending]} style={{ flexGrow: t[f.key] }} />
                  ))}
                </div>
                <dl className="lt-sums mt-side-sums">
                  {fates.map((f) => (
                    <div key={f.key}>
                      <dt>{f.words}</dt>
                      <dd title={count(t[f.key], "side")}>{((t[f.key] / t.sides) * 100).toFixed(0)}%</dd>
                    </div>
                  ))}
                </dl>
              </div>
            );
          })}
          <ul className="mt-legend xt-legend">
            {FATES.filter((f) => kinds.some((k) => k.t[f.key] > 0)).map((f) => (
              <li key={f.key}>
                <i className={ENDING_CLASS[f.ending]} />
                {f.legend}
              </li>
            ))}
          </ul>
        </>
      )}
    </Card>
  );
}

const WHEN_HELP: CardHelpContent = {
  title: "When it happens",
  body: (
    <HelpSection title="The columns">
      <p>
        The hour (ET) each side&apos;s short strike was first reached, and the hour each stop closed a side. The last hour holds the ones
        first seen at the close itself. Entries run through the day, so a later hour also has more condors to touch.
      </p>
    </HelpSection>
  ),
};

function HourColumns({ rows, title, cls }: { rows: Array<{ hour: number; n: number }>; title: string; cls: string }) {
  const max = Math.max(...rows.map((r) => r.n), 1);
  const name = (h: number) => `${String(((h + 11) % 12) + 1)}:00`;
  return (
    <>
      <h4 className="xt-when">{title}</h4>
      <ul className="xt-hours" aria-label={title} style={{ "--xt-n": rows.length } as CSSProperties}>
        {rows.map((r) => (
          <li key={r.hour}>
            <b>{r.n === 0 ? "" : fmtCount(r.n)}</b>
            <i className={cls} style={{ height: r.n === 0 ? 0 : Math.max(2, Math.round((r.n / max) * 64)) }} />
            <small>{name(r.hour)}</small>
          </li>
        ))}
      </ul>
    </>
  );
}

export function WhenCard({ x }: { x: MeicExits }) {
  const hours = byHour(x);
  const stopped = hours.some((h) => h.stopped > 0);
  return (
    <Card
      title="When it happens"
      collapseKey="meic-exits-when"
      className="pf-cq fl-w6"
      help={WHEN_HELP}
      warnings={<span className="chip">ET, hour starting</span>}
    >
      {hours.length === 0 ? (
        <p className="muted">no short strike was reached</p>
      ) : (
        <>
          <HourColumns title="Shorts first touched" cls="xt-touch" rows={hours.map((h) => ({ hour: h.hour, n: h.touched }))} />
          {stopped && <HourColumns title="Sides stopped" cls="is-stopped" rows={hours.map((h) => ({ hour: h.hour, n: h.stopped }))} />}
        </>
      )}
      <Foot>
        <More to="/meic/sessions">Sessions</More>
      </Foot>
    </Card>
  );
}

/* --- the stops at the ends --------------------------------------------------------------- */

const MOST_HELP: CardHelpContent = {
  title: "The stops at either end",
  body: (
    <HelpSection title="The figures">
      <p>
        Paid and if held are prices a share; the difference is the whole position&apos;s, before fees. A few large ones often decide the
        total, so read these before trusting it. Press one to open its trade.
      </p>
    </HelpSection>
  ),
};

export function MostCard({ x, colours }: { x: MeicExits; colours: Map<string, string> }) {
  const rows = extremes(x.stops);
  const links = useStopLinks(x.stops);
  return (
    <Card
      title="The stops that mattered most"
      collapseKey="meic-exits-most"
      className="lv-12 ss-card"
      help={MOST_HELP}
      warnings={rows.length < x.stops.length ? <span className="chip">3 best, 3 worst</span> : undefined}
    >
      <div className="at-row at-head xt-most">
        <span>Session</span>
        <span>Arm</span>
        <span>Side</span>
        <span>Paid</span>
        <span>If held</span>
        <span>Difference</span>
      </div>
      <ul className="at-rows">
        {rows.map((s) => (
          <li key={`${s.id}|${s.side}`}>
            <Link className="at-row xt-most" to={links.one(s)} title="open this trade">
              <span className="xt-day">{shortDay(s.tradeDate)}</span>
              <span className="xt-arm">
                <i className="fo-key" style={{ background: colours.get(s.arm) }} />
                {armName(s.arm)}
              </span>
              <span className="xt-side">
                {upper(s.side)} side{s.at === null ? "" : `, stopped ${etClock(s.at)}`}
              </span>
              <span className="xt-price">{price(s.paid)}</span>
              <span className="xt-price">{price(s.held)}</span>
              <span className="xt-net">
                <Cash v={s.diff} />
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/* --- the tab ----------------------------------------------------------------------------- */

const HEAD_HELP: CardHelpContent = {
  title: "Which exits these are",
  body: (
    <>
      <HelpSection title="A range">
        <p>
          Every condor entered in the range picked here that has closed. It opens on the whole era: stops are few, and one session of them
          says little. A week, month or year is the one that holds the session.
        </p>
      </HelpSection>
      <HelpSection title="Which arms">
        <p>
          Every arm of its own together, until one is pressed below. The control arm and past studies are left out of the sums. In live, the
          arm picked above.
        </p>
      </HelpSection>
    </>
  ),
};

export function ExitsBody({
  x,
  arm,
  onArm,
  loading = false,
}: {
  x: MeicExits;
  arm: string | null;
  onArm: ((arm: string | null) => void) | null;
  /** `x` is the last arm's answer, while the one picked loads: only the list of arms is true of both. */
  loading?: boolean;
}) {
  const names = new Set([...x.arms, ...x.stopArms].map((a) => a.arm));
  const apart = new Set([...x.arms, ...x.stopArms].filter((a) => a.group !== null).map((a) => a.arm));
  const colours = lineColours([...names].map((name) => ({ arm: name, apart: apart.has(name) })));
  const whose = arm === null ? null : `${armName(arm)}'s`;
  return (
    <>
      <Section concept="stand" tag={null} question="How do the condors end?">
        <EndsCard x={x} colours={colours} picked={arm} onPick={onArm === null ? null : (a) => onArm(a === arm ? null : a)} />
      </Section>
      {loading && <CardWait shape="page" />}
      {!loading && x.arms.length > 0 && (
        <>
          <Section concept="edge" tag={null} question={whose === null ? "Did the stops pay?" : `Did ${whose} stops pay?`}>
            <StopsCard x={x} colours={colours} />
          </Section>
          <Section concept="hist" tag={null} question={`What happens once ${whose === null ? "a short" : `${whose} short`} is touched?`}>
            <TouchCard x={x} />
            <WhenCard x={x} />
          </Section>
        </>
      )}
      {!loading && x.stops.length > 1 && (
        <Section concept="hist" tag={null} question="Which stops made the difference?">
          <MostCard x={x} colours={colours} />
        </Section>
      )}
    </>
  );
}

export function MeicExitsTab(p: MeicHeadProps & { scope: MeicScope; onArm: (arm: string | null) => void; ready: boolean }) {
  const [range, setRange] = useUrlRange("all");
  const q = useExits(p, p.scope, range, p.ready);
  const { x } = q;
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout">
      <Section concept="stand" tag={null} question="Which exits are these?">
        <RangeHead
          p={p}
          range={range}
          onRange={setRange}
          win={x?.window ?? null}
          help={HEAD_HELP}
          collapseKey="meic-exits-head"
          chips={
            q.isError && x !== undefined ? (
              <WarnChip label="not refreshed" title="The last read failed">
                <p>These figures are from the read before it. The page tries again every minute.</p>
              </WarnChip>
            ) : undefined
          }
        />
      </Section>
      {x === undefined ? (
        q.isError ? (
          <p className="ts-empty">the ledger could not be read: {q.error instanceof Error ? q.error.message : "unknown error"}</p>
        ) : (
          <CardWait shape="page" />
        )
      ) : (
        <ExitsBody x={x} arm={p.scope.profile} onArm={p.mode === "live" ? null : p.onArm} loading={q.isPlaceholderData} />
      )}
    </div>
  );
}

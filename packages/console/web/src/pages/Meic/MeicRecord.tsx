/**
 * MEIC's performance tab: whether any arm is clearly making money after every cost, what the one picked went
 * through to get there, whether it wins often enough, and when it does better. The arm list always shows
 * every arm, since it is where one is picked; every other card reads the ledger, symbol, era and arm the page
 * is on (`/api/meic/record`, and `/record/market` for what core has to work out).
 */
import { useState, type CSSProperties, type PointerEvent, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  isAdvisedArm,
  type MeicCut,
  type MeicEntryTime,
  type MeicQuartiles,
  type MeicRecord,
  type MeicRecordArm,
  type MeicRecordMarket,
  type MeicSign,
  type MeicTrend,
} from "@console/shared";
import { CardWait } from "../../components/CardWait";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Card } from "../../components/DataTable";
import { ModeToggle } from "../../components/ModeToggle";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { fmtUsd } from "../../components/summary/kit";
import { getJson } from "../../lib/api";
import { fmtCount } from "../../lib/format";
import {
  changesOn,
  countedArms,
  pathFacts,
  pathOf,
  periodsOf,
  roundAxis,
  ticksOf,
  tickWord,
  type PathPoint,
  type Span,
} from "../../lib/meicRecord";
import { dimWords } from "../../lib/meicRegime";
import { Lead } from "../Live/PortfolioCards";
import { meicArmHref } from "../../lib/meicArms";
import { lineColours } from "./MeicArms";
import type { MeicScope } from "./MeicTables";
import { Cash, Foot, IntegrityChip, More, Pick, columnShort, condors, dayLabel, type MeicHeadProps } from "./SummarySlide";

export const count = (n: number, one: string) => `${fmtCount(n)} ${one}${n === 1 ? "" : "s"}`;
export const armName = (arm: string) => (isAdvisedArm(arm) ? arm.slice(arm.indexOf(":") + 1) : arm);
/** "Dec 9": the weekday is not the point here. */
export const shortDay = (iso: string) => dayLabel(iso).replace(/^\w+, /, "");
export const EVERY = "var(--accent-text)";

/** What one of the page's reads asks for: every filter, in its address and in the name it is kept under. */
type Read = "record" | "record/market" | "report" | "report/trend" | "cost-record";
export function recordRead(what: Read, mode: string, scope: MeicScope) {
  const params = new URLSearchParams({ mode });
  if (scope.symbol !== null) params.set("symbol", scope.symbol);
  if (scope.era !== null) params.set("era", scope.era);
  const rest = params.toString();
  if (scope.profile !== null) params.set("profile", scope.profile);
  return { url: `/api/meic/${what}?${params.toString()}`, key: ["meic-record", what, rest, scope.profile] as const };
}

export function useRecord<T>(what: Read, mode: string, scope: MeicScope, ready: boolean) {
  const { url, key } = recordRead(what, mode, scope);
  return useQuery<T>({
    queryKey: key,
    queryFn: () => getJson<T>(url),
    refetchInterval: 60_000,
    enabled: ready,
    // Pressing an arm changes everything but the list it was pressed in, so that list alone stands.
    placeholderData: (last, from) => (from?.queryKey[2] === key[2] ? last : undefined),
  });
}

/** The answer to what was asked. While another arm loads the last one's stands in its place, and an arm's
 *  prices and trend never stand under another's name. */
export function answered<T>(q: { data?: T; isPlaceholderData: boolean }): T | null {
  return q.isPlaceholderData ? null : (q.data ?? null);
}

/* --- small parts ----------------------------------------------------------------------- */

/** The arm a card reads, on every card below the list. */
export function Whose({ arm, colour }: { arm: string | null; colour: string }) {
  return (
    <span className="chip rc-whose">
      <i className="fo-key" style={{ background: colour }} />
      {arm === null ? "all arms" : armName(arm)}
    </span>
  );
}

const SIGN_CLASS: Partial<Record<MeicSign, string>> = { up: "is-worthless", down: "is-stopped" };
export const rangeSaid = (c: Pick<MeicCut, "perCondor" | "range" | "sign">) =>
  c.perCondor === null
    ? "net per condor not recorded"
    : `net per condor ${fmtUsd(c.perCondor)}, ${c.range === null ? "too few sessions for a range" : `90% range ${fmtUsd(c.range[0])} to ${fmtUsd(c.range[1])}`}`;

export function RangeBar({ c, axis, name }: { c: Pick<MeicCut, "perCondor" | "range" | "sign">; axis: number; name: string }) {
  const at = (v: number) => ((Math.max(-axis, Math.min(axis, v)) + axis) / (2 * axis)) * 100;
  return (
    <span className="rg-line rc-line" role="img" aria-label={`${name}: ${rangeSaid(c)}`} title={rangeSaid(c)}>
      <i className="rg-zero" />
      {c.range !== null && (
        <i
          className={`rg-range ${(c.sign !== null && SIGN_CLASS[c.sign]) || ""}`}
          style={{
            left: `${((at(c.range[0]) + at(c.range[1])) / 2).toFixed(2)}%`,
            width: `${(at(c.range[1]) - at(c.range[0])).toFixed(2)}%`,
          }}
        />
      )}
      {c.perCondor !== null && <i className="rg-mark" style={{ left: `${at(c.perCondor).toFixed(2)}%` }} />}
    </span>
  );
}

export function AxisWords({ axis }: { axis: number }) {
  return (
    <span className="rc-axis" aria-hidden="true">
      {[-1, 0, 1].map((k) => (
        <em key={k}>{k === 0 ? "0" : columnShort(k * axis, 1)}</em>
      ))}
    </span>
  );
}

export function RangeLegend() {
  return (
    <ul className="mt-legend rc-legend">
      <li>
        <i className="is-worthless" />
        made money
      </li>
      <li>
        <i className="is-stopped" />
        lost money
      </li>
      <li>
        <i className="rg-gray" />
        can&apos;t tell, the 90% range holds zero
      </li>
    </ul>
  );
}

export function Facts({ rows }: { rows: Array<[label: string, value: ReactNode, total?: boolean] | null> }) {
  return (
    <dl className="lt-sums mt-sums rc-facts">
      {rows.map((r) =>
        r === null ? null : (
          <div key={r[0]} className={r[2] === true ? "is-total" : undefined}>
            <dt>{r[0]}</dt>
            <dd>{r[1]}</dd>
          </div>
        ),
      )}
    </dl>
  );
}

/* --- the head card --------------------------------------------------------------------- */

const HEAD_HELP: CardHelpContent = {
  title: "What this page reads",
  body: (
    <>
      <HelpSection title="The record picked">
        <p>
          Every closed condor of the ledger, symbol and era picked here. Each card below reads that and the arm pressed in the list. The
          list itself always shows every arm, so another can be picked.
        </p>
      </HelpSection>
      <HelpSection title="Set apart">
        <p>
          The control arm samples far more condors than any other, and past studies are over. Neither is in a figure that adds arms
          together. Press one to read it alone. Live is read one arm at a time.
        </p>
      </HelpSection>
    </>
  ),
};

export function RecordHead({ p, stale, apart }: { p: MeicHeadProps; stale: boolean; apart: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <Card
      title="MEIC"
      collapseKey="meic-record-head"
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
          {apart && <span className="chip">control set apart</span>}
          <IntegrityChip p={p} open={open} onToggle={() => setOpen((v) => !v)} />
        </>
      }
    >
      {p.pickers === undefined ? null : <div className="mt-pickers">{p.pickers}</div>}
      {open ? <div className="mt-integrity-body">{p.integrity}</div> : null}
    </Card>
  );
}

/* --- every arm ------------------------------------------------------------------------- */

const ARMS_HELP: CardHelpContent = {
  title: "Every arm, after every cost",
  body: (
    <>
      <HelpSection title="Net per condor">
        <p>
          What one condor made on average after trading and settlement fees, so an arm that trades more is not ranked higher for its size.
          The total stands beside it.
        </p>
      </HelpSection>
      <HelpSection title="The bar">
        <p>
          The 90% range of that average, taken between sessions, since condors of one session answer to the same move. An arm is clearly
          making money only when the whole range is above zero. Under ten sessions there is no range.
        </p>
      </HelpSection>
      <HelpSection title="Against control">
        <p>
          The arm&apos;s net per condor less the control arm&apos;s, averaged over the sessions both closed one in. It is not the two
          averages subtracted: control has sessions the arm never saw. It is worked out for the symbol and era picked, so it can differ from
          the reading on the changes tab.
        </p>
      </HelpSection>
      <HelpSection title="The best one">
        <p>With several arms, the best of them looks good by luck alone more often than one would. Read its range, not its place.</p>
      </HelpSection>
    </>
  ),
};

const VS_WORD: Record<MeicSign, string> = { up: "ahead", down: "behind", unclear: "can't tell", few: "too early" };
const VS_CLASS: Partial<Record<MeicSign, string>> = { up: "chip-ok", down: "chip-bad" };

function Against({ v }: { v: MeicRecordArm["vsControl"] }) {
  if (v === null) return <span className="muted rc-novs">–</span>;
  const said = `over ${count(v.sessions, "shared session")}${v.range === null ? "" : `, 90% range ${fmtUsd(v.range[0])} to ${fmtUsd(v.range[1])}`}`;
  return (
    <>
      <span title={said}>
        <Cash v={v.diff} />
      </span>
      <span className={`chip ${VS_CLASS[v.sign] ?? ""}`} title={said}>
        {VS_WORD[v.sign]}
      </span>
    </>
  );
}

/** What the list says, in one line: how many are clear of zero, and what of the rest. */
export function verdict(arms: readonly MeicRecordArm[]): { up: number; of: number; rest: string } {
  const up = arms.filter((a) => a.sign === "up").length;
  const down = arms.filter((a) => a.sign === "down").length;
  const left = arms.length - up - down;
  const rest = [
    down === 0 ? null : `${fmtCount(down)} clearly losing`,
    left === 0 ? null : up + down === 0 ? "none can be told yet" : `${down === 0 ? "the other " : ""}${fmtCount(left)} can't be told yet`,
  ].filter((s) => s !== null);
  return { up, of: arms.length, rest: rest.join(", ") };
}

const ONE_SAYS: Record<MeicSign, string> = {
  up: "clearly making money: its whole 90% range is above zero",
  down: "clearly losing: its whole 90% range is below zero",
  unclear: "can't be told yet: its 90% range holds zero",
  few: "too few sessions to tell",
};

export function ArmsCard({
  x,
  colours,
  picked,
  onPick,
  onPaper,
}: {
  x: MeicRecord;
  colours: Map<string, string>;
  picked: string | null;
  /** Null where one arm is all there is to read. */
  onPick: ((arm: string | null) => void) | null;
  /** Opens the paper record, offered where the live one is empty. */
  onPaper?: () => void;
}) {
  const [studies, setStudies] = useState(false);
  const [gone, setGone] = useState(false);
  const { counted, retired } = countedArms(x.arms);
  const past = x.arms.filter((a) => a.group === "advised");
  const control = x.arms.filter((a) => a.group === "control");
  const shown = [
    ...counted,
    ...retired.filter((a) => gone || a.arm === picked),
    ...control,
    ...past.filter((a) => studies || a.arm === picked),
  ];
  const v = verdict(counted);
  const axis = roundAxis([...(onPick === null ? [] : [x.pool]), ...shown].flatMap((a) => [...(a.range ?? []), a.perCondor ?? 0]));
  const cells = (name: ReactNode, a: MeicCut, vs: MeicRecordArm["vsControl"], said: string) => (
    <>
      <span className="fo-name at-name">{name}</span>
      <span className="rc-n rc-ses">{fmtCount(a.sessions)}</span>
      <span className="rc-n rc-con">{fmtCount(a.condors)}</span>
      <RangeBar c={a} axis={axis} name={said} />
      <b className="rc-n rc-per">
        <Cash v={a.perCondor} />
      </b>
      <span className="rc-n rc-net">
        <Cash v={a.net} />
      </span>
      <span className="rc-n rc-vs">{onPick === null ? null : <Against v={vs} />}</span>
    </>
  );
  const row = (arm: string | null, inner: ReactNode, said: string) =>
    onPick === null ? (
      <div className="at-row rc-row is-still" role="group" aria-label={said}>
        {inner}
      </div>
    ) : (
      <button
        type="button"
        className="at-row rc-row"
        aria-pressed={picked === arm}
        aria-label={said}
        title={arm === null || picked === arm ? "read every arm below" : "read only this arm below"}
        onClick={() => onPick(picked === arm ? null : arm)}
      >
        {inner}
      </button>
    );
  const said = (name: string, a: MeicCut) => `${name}: ${condors(a.condors)} in ${count(a.sessions, "session")}, ${rangeSaid(a)}`;
  if (x.arms.length === 0) {
    return (
      <Card title="Every arm, after every cost" collapseKey="meic-record-arms" className="lv-12 ss-card" help={ARMS_HELP}>
        <div className="po-none">
          <b>{x.mode === "live" ? "No live condor has closed here yet" : "No condor has closed here yet"}</b>
          <p>The record starts with the first one that does, for the symbol, arm and era picked above.</p>
        </div>
        {onPaper !== undefined && (
          <button type="button" className="mode-btn rc-open" onClick={onPaper}>
            Open the paper record
          </button>
        )}
      </Card>
    );
  }
  return (
    <Card
      title={onPick === null ? "After every cost" : "Every arm, after every cost"}
      collapseKey="meic-record-arms"
      className="lv-12 ss-card"
      help={ARMS_HELP}
      warnings={
        <>
          {x.since !== null && <span className="chip">since {shortDay(x.since)}</span>}
          {counted.length > 1 && <span className="chip">best of {fmtCount(counted.length)} looks good by luck too</span>}
        </>
      }
    >
      {onPick === null ? (
        <Lead value={<Cash v={x.own.perCondor} />} unit="net per condor">
          {x.own.sign === null ? "a condor in it has no fees recorded" : ONE_SAYS[x.own.sign]}
        </Lead>
      ) : counted.length === 0 ? null : (
        <Lead value={`${fmtCount(v.up)} of ${fmtCount(v.of)}`} unit="arms clearly making money">
          {v.rest === "" ? null : v.rest}
        </Lead>
      )}
      <div className="at-row at-head rc-row rc-head">
        <span>Arm</span>
        <span className="rc-ses">Sessions</span>
        <span className="rc-con">Condors</span>
        <span />
        <span className="rc-per">Net per condor{onPick === null ? "" : " ↓"}</span>
        <span className="rc-net">Net</span>
        <span className="rc-vs">{onPick === null ? "" : "Against control"}</span>
      </div>
      <ul className="at-rows">
        {onPick !== null && counted.length + retired.length > 1 && (
          <li>
            {row(
              null,
              cells(
                <>
                  <b>all {fmtCount(counted.length)} arms</b>
                  {retired.length > 0 && <small>and {fmtCount(retired.length)} retired</small>}
                </>,
                x.pool,
                null,
                "all arms",
              ),
              said("all arms", x.pool),
            )}
          </li>
        )}
        {shown.map((a) => (
          <li key={a.arm} className={a.group === null ? undefined : "is-apart"}>
            {row(
              a.arm,
              cells(
                <>
                  <i className="fo-key" style={{ background: colours.get(a.arm) }} />
                  <b title={a.arm}>{armName(a.arm)}</b>
                  {a.retired && onPick !== null && <small>retired</small>}
                </>,
                a,
                a.vsControl,
                armName(a.arm),
              ),
              said(a.arm, a),
            )}
          </li>
        ))}
      </ul>
      <div className="rc-row rc-axisrow">
        <AxisWords axis={axis} />
      </div>
      <RangeLegend />
      <Foot>
        <More to="/meic/changes">Changes</More>
        <More to="/meic/arms">Arms</More>
        {onPick !== null && past.length > 0 && (
          <button type="button" className="pf-more" aria-expanded={studies} onClick={() => setStudies((s) => !s)}>
            {studies ? "Hide past studies" : `${fmtCount(past.length)} past ${past.length === 1 ? "study" : "studies"}`}
          </button>
        )}
        {onPick !== null && retired.length > 0 && (
          <button type="button" className="pf-more" aria-expanded={gone} onClick={() => setGone((s) => !s)}>
            {gone ? "Hide retired arms" : count(retired.length, "retired arm")}
          </button>
        )}
      </Foot>
    </Card>
  );
}

/* --- how it got there ------------------------------------------------------------------ */

const PATH_HELP: CardHelpContent = {
  title: "How it got there",
  body: (
    <>
      <HelpSection title="The two charts">
        <p>
          The first adds up each session&apos;s net, after every cost. The one under it is how far that total sat below its highest point so
          far, which is what holding on through it took. Move along either to read a session.
        </p>
      </HelpSection>
      <HelpSection title="A rule changed">
        <p>
          A dashed line is the first session after a change to how the arm trades. The two sides of one are not the same strategy. An outage
          or an arm joining is not marked; the measurement integrity chip lists every one.
        </p>
      </HelpSection>
      <HelpSection title="The worst tenth">
        <p>The average of the worst tenth of sessions: what a bad day costs, rather than the single worst.</p>
      </HelpSection>
    </>
  ),
};

export function PathChart({ path, changes, colour }: { path: PathPoint[]; changes: MeicRecord["own"]["changes"]; colour: string }) {
  const [over, setOver] = useState<number | null>(null);
  const facts = pathFacts(path)!;
  const at = Math.min(over ?? facts.at, path.length - 1);
  const now = path[at]!;
  const nets = path.map((p) => p.soFar);
  const ticks = ticksOf(Math.min(...nets), Math.max(...nets));
  const [lo, hi] = [ticks[0]!, ticks[ticks.length - 1]!];
  const x = (i: number) => (path.length === 1 ? 50 : (i / (path.length - 1)) * 100);
  const y = (v: number) => ((hi - v) / (hi - lo)) * 100;
  const down = (v: number) => (facts.deepest === 0 ? 0 : (v / facts.deepest) * 96);
  const line = (f: (p: PathPoint) => number) => path.map((p, i) => `${x(i).toFixed(2)},${f(p).toFixed(2)}`).join(" ");
  const marks = changesOn(path, changes);
  const here = marks.find((m) => m.i === at);
  const months = path.flatMap((p, i) => (i === 0 || p.date.slice(0, 7) !== path[i - 1]!.date.slice(0, 7) ? [{ i, date: p.date }] : []));
  const kept = months.filter((m, k) => k === 0 || x(m.i) - x(months[k - 1]!.i) > 9);
  const move = (e: PointerEvent<HTMLElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    if (box.width > 0)
      setOver(Math.min(path.length - 1, Math.max(0, Math.round(((e.clientX - box.left) / box.width) * (path.length - 1)))));
  };
  const hold = {
    onPointerMove: move,
    onPointerDown: move,
    onPointerLeave: (e: PointerEvent<HTMLElement>) => e.pointerType === "mouse" && setOver(null),
  };
  const cursor = <i className="rc-cursor" style={{ left: `${x(at)}%` }} />;
  return (
    <div>
      <p className="at-read rc-read">
        <b>{shortDay(now.date)}</b>
        <span>
          net so far{" "}
          <b>
            <Cash v={now.soFar} />
          </b>
        </span>
        <span>
          below its high{" "}
          <b>
            <Cash v={now.below} />
          </b>
        </span>
        {here !== undefined && <span>{here.all}</span>}
      </p>
      <div className="rc-plot">
        <div className="rc-y" aria-hidden="true">
          {ticks.map((t) => (
            <span key={t} style={{ top: `${y(t)}%` }}>
              {tickWord(t)}
            </span>
          ))}
        </div>
        <div
          className="rc-area"
          role="img"
          aria-label={`net so far, ${fmtUsd(path[path.length - 1]!.soFar)} after ${count(path.length, "session")}`}
          {...hold}
        >
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            {ticks.map((t) => (
              <line key={t} className={t === 0 ? "is-zero" : undefined} x1="0" x2="100" y1={y(t)} y2={y(t)} />
            ))}
            <polyline className="rc-net-line" points={line((p) => y(p.soFar))} style={{ stroke: colour }} />
          </svg>
          {marks.map((m, k) => (
            <span
              key={m.i}
              className={`rc-change ${x(m.i) > 50 ? "is-left" : ""}`}
              style={{ left: `${x(m.i)}%`, "--rc-up": k % 4 } as CSSProperties}
              title={`${shortDay(m.date)}, ${m.all}`}
            >
              <small>
                {shortDay(m.date)}, {m.words}
              </small>
            </span>
          ))}
          {cursor}
          <i className="rc-dot" style={{ left: `${x(at)}%`, top: `${y(now.soFar)}%`, background: colour }} />
        </div>
      </div>
      <div className="rc-plot rc-under">
        <div className="rc-y" aria-hidden="true">
          <span style={{ top: 0 }}>$0</span>
          {facts.deepest < 0 && (
            <span style={{ top: "96%" }}>
              {tickWord(Math.abs(facts.deepest) >= 1000 ? Math.round(facts.deepest / 100) * 100 : Math.round(facts.deepest))}
            </span>
          )}
        </div>
        <div
          className="rc-area"
          role="img"
          aria-label={`how far below its high, furthest ${fmtUsd(facts.deepest)} on ${shortDay(path[facts.at]!.date)}`}
          {...hold}
        >
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            <line className="is-zero" x1="0" x2="100" y1="0" y2="0" />
            <polygon points={`${x(0)},0 ${line((p) => down(p.below))} ${x(path.length - 1)},0`} />
            <polyline className="rc-under-line" points={line((p) => down(p.below))} />
          </svg>
          {cursor}
        </div>
      </div>
      <div className="rc-x" aria-hidden="true">
        {kept.map((m) => (
          <span key={m.date} style={{ left: `${x(m.i)}%` }} className={x(m.i) < 4 ? "is-first" : x(m.i) > 95 ? "is-last" : undefined}>
            {shortDay(m.date)}
          </span>
        ))}
      </div>
      <ul className="mt-legend rc-legend">
        <li>
          <i style={{ background: colour }} />
          net so far
        </li>
        <li>
          <i className="is-stopped" />
          below its high
        </li>
        {marks.length > 0 && (
          <li>
            <i className="rc-dash" />a rule changed
          </li>
        )}
      </ul>
    </div>
  );
}

export function PathCard({ x, arm, colour }: { x: MeicRecord; arm: string | null; colour: string }) {
  const { own } = x;
  const path = pathOf(own.days);
  const facts = pathFacts(path);
  // The path stops at a day without a net, and figures over a part would read as the whole's.
  const whole = facts !== null && path.length === own.days.length ? facts : null;
  return (
    <Card
      title="How it got there"
      collapseKey="meic-record-path"
      className="lv-12 ss-card"
      help={PATH_HELP}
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
          {own.oneLot && <span className="chip">one-lot condors</span>}
          <Whose arm={arm} colour={colour} />
        </>
      }
    >
      <div className="rc-two">
        <div>
          <Lead value={<Cash v={own.net} />} unit="net">
            {condors(own.condors)} in {count(own.sessions, "session")}
          </Lead>
          <Facts
            rows={[
              ["Gross", <Cash key="g" v={own.gross} />],
              ["Fees", <Cash key="f" v={own.fees === null ? null : own.fees === 0 ? 0 : -own.fees} />],
              ["Net", <Cash key="n" v={own.net} />, true],
            ]}
          />
          <Facts
            rows={[
              ["Furthest below its high", <Cash key="d" v={whole?.deepest ?? null} />],
              ["Sessions since that high", whole === null ? "n/r" : whole.since === 0 ? "at its high" : fmtCount(whole.since)],
              [
                whole === null ? "Worst session" : `Worst session, ${shortDay(whole.worst.date)}`,
                <Cash key="w" v={whole?.worst.net ?? null} />,
              ],
              ["Average of the worst tenth", <Cash key="t" v={whole?.worstTenth ?? null} />],
            ]}
          />
        </div>
        {path.length === 0 ? (
          <p className="ts-empty">no session here can be added up</p>
        ) : (
          <PathChart key={`${path[0]!.date}|${String(path.length)}`} path={path} changes={own.changes} colour={colour} />
        )}
      </div>
      <Foot>
        <More to="/meic/sessions">Sessions</More>
        {arm !== null && <More to={meicArmHref(arm)}>{armName(arm)}&apos;s own page</More>}
      </Foot>
    </Card>
  );
}

/* --- wins against losses --------------------------------------------------------------- */

const WINS_HELP: CardHelpContent = {
  title: "Wins against losses",
  body: (
    <>
      <HelpSection title="The bar">
        <p>
          The share of condors that made money after every cost. The mark is the share that would have to, at this average win and loss, for
          the net to be zero. A condor that lost only its fees counts as a loss.
        </p>
      </HelpSection>
      <HelpSection title="Made for each $1 lost">
        <p>What the winners made over what the losers lost, also called the profit factor. Under $1.00 loses money.</p>
      </HelpSection>
      <HelpSection title="Every ratio">
        <p>
          <b>Sharpe</b> is the average session over how much sessions vary, scaled to a year. <b>Sortino</b> counts only the losing sessions
          as variation. <b>Calmar</b> is a year&apos;s net over the deepest fall below a high, and <b>recovery</b> is the whole net over it.
          Under 30 sessions they swing on a single day, so they are grayed.
        </p>
      </HelpSection>
    </>
  ),
};

export function WinsCard({ x, arm, colour }: { x: MeicRecord; arm: string | null; colour: string }) {
  const [every, setEvery] = useState(false);
  const { outcomes: o, ratios: r } = x.own;
  const ratio = (v: number | null) => {
    const said = v === null ? "–" : v.toFixed(2);
    return r.thin || v === null ? (
      <span className="muted" title={r.thin ? `only ${count(r.sessions, "session")}` : undefined}>
        {said}
      </span>
    ) : (
      said
    );
  };
  const won = o === null ? null : (o.wins / (o.wins + o.losses)) * 100;
  const needs = o?.breakEvenPct ?? null;
  return (
    <Card
      title="Wins against losses"
      collapseKey="meic-record-wins"
      className="pf-cq fl-w6"
      help={WINS_HELP}
      warnings={<Whose arm={arm} colour={colour} />}
    >
      {o === null || won === null ? (
        <p className="ts-empty">a condor here has no fees recorded, so a win cannot be told from a loss</p>
      ) : (
        <>
          <Lead value={`${won.toFixed(1)}%`} unit="of condors won">
            {needs === null ? (o.losses === 0 ? "none has lost yet" : "none has won yet") : `it takes ${needs.toFixed(1)}% to break even`}
          </Lead>
          <div
            className="rc-won"
            role="img"
            aria-label={`won ${won.toFixed(1)}%${needs === null ? "" : `, needs ${needs.toFixed(1)}% to break even`}`}
          >
            <i className={needs === null || won >= needs ? "is-worthless" : "is-stopped"} style={{ width: `${won.toFixed(1)}%` }} />
            {needs !== null && <b style={{ left: `${needs.toFixed(1)}%` }} />}
          </div>
          <div className="rc-wonx" aria-hidden="true">
            <span>0%</span>
            {needs !== null && needs > 14 && needs < 86 && <em style={{ left: `${needs.toFixed(1)}%` }}>needs {needs.toFixed(0)}%</em>}
            <span>100%</span>
          </div>
          <Facts
            rows={[
              ["Average win", o.avgWin === null ? "–" : <Cash v={o.avgWin} />],
              ["Average loss", o.avgLoss === null ? "–" : <Cash v={o.avgLoss} />],
              ["Made for each $1 lost", o.profitFactor === null ? "–" : `$${o.profitFactor.toFixed(2)}`],
              ["Sharpe, a year", ratio(r.sharpe)],
              every ? ["Sortino, a year", ratio(r.sortino)] : null,
              every ? ["Calmar", ratio(r.calmar)] : null,
              every ? ["Recovery", ratio(r.recovery)] : null,
            ]}
          />
        </>
      )}
      <Foot>
        <More to="/meic/exits">Exits</More>
        {o !== null && (
          <button type="button" className="pf-more" aria-expanded={every} onClick={() => setEvery((v) => !v)}>
            {every ? "Fewer ratios" : "Every ratio"}
          </button>
        )}
      </Foot>
    </Card>
  );
}

/* --- before the end -------------------------------------------------------------------- */

const MOVES_HELP: CardHelpContent = {
  title: "Before the end",
  body: (
    <>
      <HelpSection title="The bars">
        <p>
          How far condors moved between entry and close, at the middle of the quotes and before fees. Winners are read at their worst moment
          and losers at their best. The bar is the middle half of them and the mark is the middle one.
        </p>
      </HelpSection>
      <HelpSection title="Why it matters">
        <p>
          Losers that were often well ahead say an earlier exit might have kept something. Winners that were deep under water first say a
          tight stop would have thrown them away.
        </p>
      </HelpSection>
      <HelpSection title="No usable prices">
        <p>A condor with too few quotes on file between its entry and its close is left out and counted. Quotes are priced overnight.</p>
      </HelpSection>
    </>
  ),
};

function Moved({ name, of, m, axis, cls }: { name: string; of: string; m: MeicQuartiles; axis: number; cls: string }) {
  const at = (v: number) => ((v + axis) / (2 * axis)) * 100;
  const [lo, mid, hi] = m.q;
  return (
    <div className="rc-moved">
      <p>
        <span>
          <b>{name}</b> {condors(m.n)}, {of}
        </span>
        <b>
          <Cash v={mid} />
        </b>
      </p>
      <div
        className="rg-line rc-line"
        role="img"
        aria-label={`${name} ${of}: half between ${fmtUsd(lo)} and ${fmtUsd(hi)}, the middle one ${fmtUsd(mid)}`}
      >
        <i className="rg-zero" />
        <i
          className={`rg-range ${cls}`}
          style={{ left: `${((at(lo) + at(hi)) / 2).toFixed(2)}%`, width: `${(at(hi) - at(lo)).toFixed(2)}%` }}
        />
        <i className="rg-mark" style={{ left: `${at(mid).toFixed(2)}%` }} />
      </div>
    </div>
  );
}

export function MovesCard({ m, arm, colour }: { m: MeicRecordMarket["moves"]; arm: string | null; colour: string }) {
  const axis = roundAxis([...(m.winners?.q ?? []), ...(m.losers?.q ?? [])]);
  return (
    <Card
      title="Before the end"
      collapseKey="meic-record-moves"
      className="pf-cq fl-w6"
      help={MOVES_HELP}
      warnings={<Whose arm={arm} colour={colour} />}
    >
      {m.error !== null ? (
        <p className="ts-empty">the prices could not be read: {m.error}</p>
      ) : m.priced === 0 ? (
        <div className="po-none">
          <b>No prices for these condors</b>
          <p>None of these {condors(m.unpriced)} has enough quotes on file between its entry and its close.</p>
        </div>
      ) : (
        <>
          {m.winners !== null && <Moved name="Winners" of="at their worst" m={m.winners} axis={axis} cls="is-stopped" />}
          {m.losers !== null && <Moved name="Losers" of="at their best" m={m.losers} axis={axis} cls="is-worthless" />}
          <div className="rc-axis is-moves" aria-hidden="true">
            <em>{columnShort(-axis, 1)}</em>
            <em>entry</em>
            <em>{columnShort(axis, 1)}</em>
          </div>
          <Facts
            rows={[
              m.losers === null
                ? null
                : ["Losers once ahead by half their credit", `${Math.round((m.losersAhead / m.losers.n) * 100).toFixed(0)}%`],
              ["Condors with no usable prices", fmtCount(m.unpriced)],
            ]}
          />
          <ul className="mt-legend rc-legend">
            <li>
              <i className="rg-gray" />
              bar: the middle half
            </li>
            <li>
              <i className="rc-middle" />
              the middle condor
            </li>
          </ul>
        </>
      )}
      <Foot>
        <More to="/meic/history">Closed trades</More>
      </Foot>
    </Card>
  );
}

/* --- net by week ----------------------------------------------------------------------- */

const SPANS = ["day", "week", "month"] as const;
const SPAN_WORD: Record<Span, string> = { day: "session", week: "week", month: "month" };
const spanName = (span: Span, start: string) =>
  span === "month"
    ? new Date(`${start}T12:00:00Z`).toLocaleDateString("en-US", { month: "short", year: "numeric", timeZone: "UTC" })
    : `${span === "week" ? "week of " : ""}${shortDay(start)}`;

const WHEN_HELP: CardHelpContent = {
  title: "Net by day, week or month",
  body: (
    <HelpSection title="The bars">
      <p>
        Each one is the net of the condors entered in it, after every cost. A week starts on Monday. Move along them to read one. A few
        large ones often make the whole result, so look for one bar that the rest cannot make up.
      </p>
    </HelpSection>
  ),
};

export function PeriodsCard({ x, arm, colour }: { x: MeicRecord; arm: string | null; colour: string }) {
  const [span, setSpan] = useState<Span>("week");
  const [over, setOver] = useState<number | null>(null);
  const all = periodsOf(x.own.days, span);
  const nets = all.flatMap((p) => (p.net === null ? [] : [p.net]));
  const whole = nets.length === all.length && nets.length > 0;
  const most = Math.max(1, ...nets.map(Math.abs));
  const worst = all.findIndex((p) => p.net === Math.min(...nets));
  const at = Math.min(over ?? Math.max(0, worst), all.length - 1);
  const now = all[at];
  const every = Math.max(1, Math.ceil(all.length / 4));
  const word = SPAN_WORD[span];
  const good = nets.filter((n) => n > 0).length;
  const move = (e: PointerEvent<HTMLElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    if (box.width > 0) setOver(Math.min(all.length - 1, Math.max(0, Math.floor(((e.clientX - box.left) / box.width) * all.length))));
  };
  return (
    <Card
      title={`Net by ${span}`}
      collapseKey="meic-record-periods"
      className="pf-cq fl-w6"
      help={WHEN_HELP}
      warnings={
        <>
          <Pick
            label="net by"
            options={SPANS}
            value={span}
            onPick={(s) => {
              setSpan(s);
              setOver(null);
            }}
          />
          <Whose arm={arm} colour={colour} />
        </>
      }
    >
      {now !== undefined && (
        <>
          <p className="at-read rc-read">
            <b>{spanName(span, now.start)}</b>
            <span>{condors(now.condors)}</span>
            <span>
              net{" "}
              <b>
                <Cash v={now.net} />
              </b>
            </span>
          </p>
          <div
            className={`rc-bars ${all.length > 30 ? "is-many" : ""}`}
            role="img"
            aria-label={`net by ${span}: ${fmtCount(good)} of ${count(all.length, word)} made money`}
            onPointerMove={move}
            onPointerDown={move}
            onPointerLeave={(e) => e.pointerType === "mouse" && setOver(null)}
          >
            {all.map((p, i) => (
              <span key={p.start} className={i === at ? "is-at" : undefined}>
                {p.net !== null && p.net !== 0 && (
                  <i
                    className={p.net > 0 ? "is-worthless" : "is-stopped"}
                    style={{ height: `${Math.max(1, (Math.abs(p.net) / most) * 48)}%` }}
                  />
                )}
              </span>
            ))}
          </div>
          <div className="rc-barx" aria-hidden="true">
            {all.map((p, i) => (
              <span key={p.start}>
                {i % every === 0 && i <= all.length - Math.max(1, every / 2) ? spanName(span, p.start).replace("week of ", "") : ""}
              </span>
            ))}
          </div>
          <Facts
            rows={[
              [
                `${word.charAt(0).toUpperCase()}${word.slice(1)}s that made money`,
                whole ? `${fmtCount(good)} of ${fmtCount(all.length)}` : "n/r",
              ],
              [`Best ${word}`, <Cash key="b" v={whole ? Math.max(...nets) : null} />],
              [`Worst ${word}`, <Cash key="w" v={whole ? Math.min(...nets) : null} />],
            ]}
          />
        </>
      )}
      <Foot>
        <More to="/meic/sessions">Sessions</More>
      </Foot>
    </Card>
  );
}

/* --- by time and trend ----------------------------------------------------------------- */

const CUTS_HELP: CardHelpContent = {
  title: "By time and trend",
  body: (
    <>
      <HelpSection title="Time of entry">
        <p>When the condor was opened, Eastern time.</p>
      </HelpSection>
      <HelpSection title="SPX trend">
        <p>
          Whether SPX was trending up, down or sideways, read from its daily bars before that session opened, so it was known at the time.
          It is SPX&apos;s for every symbol.
        </p>
      </HelpSection>
      <HelpSection title="The bars">
        <p>
          The 90% range of the net per condor, taken between sessions. Green or red only where all of it is on one side of zero. Under ten
          sessions there is none. The rows of each part add up to the record above.
        </p>
      </HelpSection>
    </>
  ),
};

const TIME_WORD: Record<MeicEntryTime, string> = {
  early: "before 11:00",
  middle: "11:00 to 1:00",
  late: "after 1:00",
  none: "not recorded",
};
const TREND_WORD: Record<MeicTrend, string> = { uptrend: "uptrend", range: "sideways", downtrend: "downtrend", none: "not read" };

function CutRows({ name, rows, axis }: { name: string; rows: Array<MeicCut & { word: string }>; axis: number }) {
  return (
    <>
      <div className="rc-cut rc-cuthead">
        <b>{name}</b>
        <span className="rc-ses">Sessions</span>
        <span />
        <span>Net per condor</span>
      </div>
      <ul className="rc-cuts">
        {rows.map((c) => (
          <li key={c.word} className="rc-cut" title={`${condors(c.condors)}, ${rangeSaid(c)}`}>
            <span>{c.word}</span>
            <span className="rc-n rc-ses">{fmtCount(c.sessions)}</span>
            <RangeBar c={c} axis={axis} name={`${name}, ${c.word}`} />
            <b className="rc-n">
              <Cash v={c.perCondor} />
            </b>
          </li>
        ))}
      </ul>
    </>
  );
}

export function CutsCard({
  x,
  trend,
  arm,
  colour,
}: {
  x: MeicRecord;
  /** Null until core has answered. */
  trend: MeicRecordMarket["trend"] | null;
  arm: string | null;
  colour: string;
}) {
  const times = x.own.byEntry.map((c) => ({ ...c, word: TIME_WORD[c.key] }));
  const trends = (trend?.cuts ?? []).map((c) => ({ ...c, word: TREND_WORD[c.key] }));
  const axis = roundAxis([...times, ...trends].flatMap((c) => [...(c.range ?? []), c.perCondor ?? 0]));
  const { unread } = x.own;
  return (
    <Card
      title="By time and trend"
      collapseKey="meic-record-cuts"
      className="pf-cq fl-w6"
      help={CUTS_HELP}
      warnings={
        <>
          {unread.length > 0 && (
            <WarnChip label="readings missing" title="Some condors were entered without a market reading">
              <ul>
                {unread.map((u) => (
                  <li key={u.reading}>
                    {dimWords(u.reading).name}: {condors(u.condors)}
                  </li>
                ))}
              </ul>
              <p>The regime cuts leave those out.</p>
            </WarnChip>
          )}
          <Whose arm={arm} colour={colour} />
        </>
      }
    >
      <CutRows name="Time of entry" rows={times} axis={axis} />
      {trend === null ? (
        <CardWait rows={3} />
      ) : trend.error !== null ? (
        <p className="ts-empty">the SPX trend could not be read: {trend.error}</p>
      ) : (
        <CutRows name="SPX trend that day" rows={trends} axis={axis} />
      )}
      <div className="rc-cut">
        <AxisWords axis={axis} />
      </div>
      <RangeLegend />
      <Foot>
        <More to="/meic/regime">Regime cuts</More>
      </Foot>
    </Card>
  );
}

/* --- the tab --------------------------------------------------------------------------- */

export function RecordBody({
  x,
  market,
  marketError = null,
  arm,
  onArm,
  onPaper,
  loading = false,
}: {
  x: MeicRecord;
  /** Null until core has answered for this very scope. */
  market: MeicRecordMarket | null;
  marketError?: string | null;
  arm: string | null;
  onArm: ((arm: string | null) => void) | null;
  onPaper?: () => void;
  /** `x` is the last arm's answer, while the one picked loads: only the list of arms is true of both. */
  loading?: boolean;
}) {
  // Retired arms are gray like the set-apart ones, which leaves a color to each that still trades.
  const lone = countedArms(x.arms).retired.length === 0;
  const colours = lineColours(x.arms.map((a) => ({ arm: a.arm, apart: a.group !== null || (a.retired && !lone) })));
  const colour = arm === null ? EVERY : (colours.get(arm) ?? EVERY);
  const who = arm === null ? "the arms" : armName(arm);
  const failed = market === null && marketError !== null;
  const trend = market?.trend ?? (failed ? { error: marketError, cuts: [] } : null);
  const moves = failed
    ? { error: marketError, priced: 0, unpriced: 0, winners: null, losers: null, losersAhead: 0 }
    : (market?.moves ?? null);
  return (
    <>
      <Section concept="stand" tag={null} question={onArm === null ? "Is it clearly making money?" : "Is any arm clearly making money?"}>
        <ArmsCard x={x} colours={colours} picked={arm} onPick={onArm} onPaper={onPaper} />
      </Section>
      {loading && <CardWait shape="page" />}
      {!loading && x.own.condors > 0 && (
        <>
          <Section concept="hist" tag={null} question={`What did ${who} go through to get there?`}>
            <PathCard x={x} arm={arm} colour={colour} />
          </Section>
          <Section concept="edge" tag={null} question={arm === null ? "Do they win often enough?" : "Does it win often enough?"}>
            <WinsCard x={x} arm={arm} colour={colour} />
            {moves === null ? (
              <Card
                title="Before the end"
                collapseKey="meic-record-moves"
                className="pf-cq fl-w6"
                warnings={<Whose arm={arm} colour={colour} />}
              >
                <CardWait rows={6} />
              </Card>
            ) : (
              <MovesCard m={moves} arm={arm} colour={colour} />
            )}
          </Section>
          <Section concept="hist" tag={null} question={arm === null ? "When do they do better?" : "When does it do better?"}>
            <PeriodsCard key={arm ?? ""} x={x} arm={arm} colour={colour} />
            <CutsCard x={x} trend={trend} arm={arm} colour={colour} />
          </Section>
        </>
      )}
    </>
  );
}

export const why = (e: unknown) => (e instanceof Error ? e.message : "unknown error");

export function MeicRecordTab(p: MeicHeadProps & { scope: MeicScope; onArm: (arm: string | null) => void; ready: boolean }) {
  const q = useRecord<MeicRecord>("record", p.mode, p.scope, p.ready);
  const m = useRecord<MeicRecordMarket>("record/market", p.mode, p.scope, p.ready);
  const x = q.data;
  const market = answered(m);
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout">
      <Section concept="stand" tag={null} question="Which record is this?">
        <RecordHead
          p={p}
          stale={(q.isError && x !== undefined) || (m.isError && market !== null)}
          apart={x?.arms.some((a) => a.group === "control") ?? false}
        />
      </Section>
      {x === undefined ? (
        q.isError ? (
          <p className="ts-empty">the ledger could not be read: {why(q.error)}</p>
        ) : (
          <CardWait shape="page" />
        )
      ) : (
        <RecordBody
          x={x}
          market={market}
          marketError={m.isError ? why(m.error) : null}
          arm={p.scope.profile}
          onArm={p.mode === "live" ? null : p.onArm}
          onPaper={p.mode === "live" ? () => p.onMode("paper") : undefined}
          loading={q.isPlaceholderData}
        />
      )}
    </div>
  );
}

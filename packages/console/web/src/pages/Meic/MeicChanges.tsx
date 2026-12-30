/**
 * MEIC's changes tab: whether any change is ready to decide, what the one pressed changes and whether it
 * helped, which rule changes restarted a count, and what was tried before. Every arm is always listed, since
 * the list is where one is picked. Paper only (`/api/meic/changes`).
 */
import { useRef, useState, type PointerEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import type { MeicChange, MeicChangeScope, MeicChanges, MeicRuleChange } from "@console/shared";
import { CardWait } from "../../components/CardWait";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { fmtUsd } from "../../components/summary/kit";
import { getJson } from "../../lib/api";
import { fmtCount } from "../../lib/format";
import {
  MANY_SETTINGS,
  axisOf,
  between,
  endedAs,
  kindWord,
  monthsIn,
  pastInOrder,
  pathLabels,
  pathScale,
  progressOf,
  readingOf,
  restOf,
  type Tone,
} from "../../lib/meicChanges";
import { tickWord } from "../../lib/meicRecord";
import { Lead } from "../Live/PortfolioCards";
import { meicArmHref } from "../../lib/meicArms";
import { lineColours } from "./MeicArms";
import { AxisWords, Facts, Whose, armName, count, shortDay, why } from "./MeicRecord";
import type { MeicScope } from "./MeicTables";
import { Cash, Foot, IntegrityChip, More, condors, type MeicHeadProps } from "./SummarySlide";

const NONE = <span className="muted">–</span>;
const NEUTRAL = "var(--chart-neutral)";
const SHOWN = 5;

type Colours = Map<string, string>;
const colourIn = (colours: Colours, arm: string) => colours.get(arm) ?? NEUTRAL;

/* --- small parts ----------------------------------------------------------------------- */

function Key({ arm, colours }: { arm: string; colours: Colours }) {
  return <i className="fo-key" style={{ background: colourIn(colours, arm) }} />;
}

export const toneChip = (tone: Tone) => `chip ${tone === "" ? "" : `chip-${tone}`}`;

export function GapBar({ c, axis, needed }: { c: MeicChange; axis: number; needed: number }) {
  if (c.sessions < needed || c.range === null || c.gap === null)
    return <span className="cg-few">{c.sessions > 0 && <span className="chip">under {needed} sessions</span>}</span>;
  const [lo, hi] = c.range;
  const at = (v: number) => ((Math.max(-axis, Math.min(axis, v)) + axis) / (2 * axis)) * 100;
  const said = `${armName(c.arm)}: gap per condor ${fmtUsd(c.gap)}, 95% range ${fmtUsd(lo)} to ${fmtUsd(hi)}`;
  return (
    <span className="rg-line rc-line" role="img" aria-label={said} title={said}>
      <i className="rg-zero" />
      <i
        className={`rg-range ${lo > 0 ? "is-worthless" : hi < 0 ? "is-stopped" : ""}`}
        style={{ left: `${((at(lo) + at(hi)) / 2).toFixed(2)}%`, width: `${(at(hi) - at(lo)).toFixed(2)}%` }}
      />
      <i className="rg-mark" style={{ left: `${at(c.gap).toFixed(2)}%` }} />
    </span>
  );
}

function Scale({ axis }: { axis: number }) {
  return (
    <>
      <div className="cg-row cg-scale">
        <AxisWords axis={axis} />
      </div>
      <ul className="mt-legend rc-legend">
        <li>
          <i className="is-worthless" />
          better
        </li>
        <li>
          <i className="is-stopped" />
          worse
        </li>
        <li>
          <i className="rg-gray" />
          can&apos;t tell, the 95% range holds zero
        </li>
      </ul>
    </>
  );
}

/** Condors of either side that no net was recorded for. */
export function Unscored({ n }: { n: number }) {
  return n === 0 ? null : (
    <WarnChip label={`${fmtCount(n)} with no net`} title="Left out of the gap">
      <p>{condors(n)} counted here closed with no net recorded. The gap is taken without them.</p>
    </WarnChip>
  );
}

/* --- the head card --------------------------------------------------------------------- */

const HEAD_HELP: CardHelpContent = {
  title: "What this page reads",
  body: (
    <>
      <HelpSection title="A change under test">
        <p>
          Each arm beside the one arm it is read against. That is control, unless the arm&apos;s own settings name another. The page reads
          the paper record only.
        </p>
      </HelpSection>
      <HelpSection title="Since a rule changed">
        <p>
          Each pair is counted from the last rule change that touched either arm. A change that never reached an arm does not restart it: a
          new rule for the stop leaves an arm that holds to the close alone. The log does not say which arms a change to the whole book
          reached, so that is judged by the settings each arm has now.
        </p>
      </HelpSection>
      <HelpSection title="Whole era">
        <p>Counts every session of the era picked, across every rule change. The two sides of one are not the same strategy.</p>
      </HelpSection>
    </>
  ),
};

const COUNTS: Array<[MeicChangeScope, string]> = [
  ["since", "Since a rule changed"],
  ["all", "Whole era"],
];

function ChangesHead({
  p,
  count: on,
  onCount,
  stale,
  open,
  onOpen,
}: {
  p: MeicHeadProps;
  count: MeicChangeScope;
  onCount: (c: MeicChangeScope) => void;
  stale: boolean;
  open: boolean;
  onOpen: (open: boolean) => void;
}) {
  return (
    <Card
      title="MEIC"
      collapseKey="meic-changes-head"
      className="is-head lv-12 mt-head"
      help={HEAD_HELP}
      controls={
        <div className="mode-toggle" role="group" aria-label="sessions counted">
          {COUNTS.map(([key, name]) => (
            <button
              key={key}
              type="button"
              className={on === key ? "mode-btn active" : "mode-btn"}
              aria-pressed={on === key}
              onClick={() => onCount(key)}
            >
              {name}
            </button>
          ))}
        </div>
      }
      warnings={
        <>
          {stale && (
            <WarnChip label="not refreshed" title="The last read failed">
              <p>These figures are from the read before it. The page tries again every few minutes.</p>
            </WarnChip>
          )}
          <IntegrityChip p={p} open={open} onToggle={() => onOpen(!open)} />
        </>
      }
    >
      {p.pickers === undefined ? null : <div className="mt-pickers">{p.pickers}</div>}
      {open ? <div className="mt-integrity-body">{p.integrity}</div> : null}
    </Card>
  );
}

/* --- every change ---------------------------------------------------------------------- */

const EVERY_HELP: CardHelpContent = {
  title: "Every change under test",
  body: (
    <>
      <HelpSection title="Gap per condor">
        <p>
          The arm&apos;s net per condor less the other arm&apos;s, session by session, averaged over the sessions both closed one in. So an
          arm that trades more is not read as better for its size.
        </p>
      </HelpSection>
      <HelpSection title="Ready">
        <p>
          At least ten sessions, and the whole 95% range on one side of zero. The performance tab uses a 90% range, so an arm can look clear
          there and not be ready here. Leaning means the gap would be decided within as many sessions again, if it keeps its size.
        </p>
      </HelpSection>
      <HelpSection title="Sessions to go">
        <p>
          How many more it would take at today&apos;s gap and today&apos;s swings. Close means the gap is big enough but its range still
          touches zero.
        </p>
      </HelpSection>
      <HelpSection title="Not a verdict">
        <p>With several changes under test, one can look ready by luck. Read it with what was declared before it started.</p>
      </HelpSection>
    </>
  ),
};

function Progress({ c, needed }: { c: MeicChange; needed: number }) {
  if (c.state === "later") return <span className="cg-prog is-later">starts {c.starts === null ? "later" : shortDay(c.starts)}</span>;
  const { word, share } = progressOf(c, needed);
  return (
    <span className="cg-prog">
      <span className="cg-bar" aria-hidden="true">
        <i className={share === 1 ? "is-done" : undefined} style={{ width: `${(share * 100).toFixed(0)}%` }} />
      </span>
      <span>
        <b>{fmtCount(c.sessions)}</b>
        <small>{word}</small>
      </span>
    </span>
  );
}

export function EveryChangeCard({
  x,
  colours,
  picked,
  onPick,
}: {
  x: MeicChanges;
  colours: Colours;
  picked: string | null;
  onPick: (arm: string) => void;
}) {
  const ready = x.changes.filter((c) => c.reading === "ready").length;
  const axis = axisOf(x.changes, x.needed);
  return (
    <Card
      title="Every change under test"
      collapseKey="meic-changes-every"
      className="lv-12 ss-card"
      help={EVERY_HELP}
      warnings={
        <>
          <span className="chip">paper only</span>
          <Unscored n={x.unscored.changes} />
        </>
      }
    >
      {x.changes.length === 0 ? (
        <p className="ts-empty">no arm but control is trading now, so nothing is under test</p>
      ) : (
        <>
          <Lead value={`${fmtCount(ready)} of ${fmtCount(x.changes.length)}`} unit="ready to decide">
            {restOf(x.changes)}
          </Lead>
          <div className="cg-row cg-head">
            <span>Change</span>
            <span className="cg-against">Against</span>
            <span />
            <span>Gap per condor</span>
            <span className="cg-left">Sessions</span>
            <span>Reading</span>
          </div>
          <ul className="cg-list">
            {x.changes.map((c) => {
              const { word, tone } = readingOf(c);
              return (
                <li key={c.arm}>
                  <button type="button" className="cg-row" aria-pressed={c.arm === picked} onClick={() => onPick(c.arm)}>
                    <span className="cg-what">
                      <b>
                        <Key arm={c.arm} colours={colours} />
                        {c.arm}
                      </b>
                      {c.says !== null && <small title={c.says}>{c.says}</small>}
                    </span>
                    <span className="cg-against">{c.against}</span>
                    <GapBar c={c} axis={axis} needed={x.needed} />
                    <b className="cg-gap">{c.sessions < x.needed || c.gap === null ? NONE : <Cash v={c.gap} />}</b>
                    <Progress c={c} needed={x.needed} />
                    <span className="cg-word">
                      <span className={toneChip(tone)}>{word}</span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
          <Scale axis={axis} />
        </>
      )}
      <Foot>
        <More to="/meic/performance">Performance</More>
        <More to="/meic/arms">Arms</More>
      </Foot>
    </Card>
  );
}

/* --- the one picked -------------------------------------------------------------------- */

const ONE_HELP: CardHelpContent = {
  title: "One change",
  body: (
    <>
      <HelpSection title="The chart">
        <p>
          The average gap as sessions add up, with its 95% range, from the third session on. A range that narrows around zero says there is
          little to find; one that leaves zero after ten sessions is ready. The widest early ranges run off the scale. Move along it to read
          a session.
        </p>
      </HelpSection>
      <HelpSection title="Without its best and worst session">
        <p>The same average less one session at each end. If that turns it round, one day made the gap.</p>
      </HelpSection>
      <HelpSection title="What it changes">
        <p>
          Every setting the two arms do not share, as they stand now. From three up, the gap can say which arm did better and not which
          setting did it.
        </p>
      </HelpSection>
    </>
  ),
};

/** The mean gap and its 95% range as sessions add up. `per` is what the gap is counted by. */
export function PathOf({
  c,
  colour,
  needed,
  per = "condor",
  none = "the chart starts once both have closed a condor in four sessions",
}: {
  c: Pick<MeicChange, "path" | "sessions" | "gap">;
  colour: string;
  needed: number;
  per?: string;
  none?: string;
}) {
  const [over, setOver] = useState<number | null>(null);
  const { path } = c;
  if (path.length < 2) return <p className="ts-empty">{none}</p>;
  const from = c.sessions - path.length + 1;
  const ticks = pathScale(path);
  const [lo, hi] = [ticks[0]!, ticks[ticks.length - 1]!];
  const x = (i: number) => (i / (path.length - 1)) * 100;
  const y = (v: number) => ((hi - Math.max(lo, Math.min(hi, v))) / (hi - lo)) * 100;
  const along = (k: 1 | 2 | 3) => path.map((p, i) => `${x(i).toFixed(2)},${y(p[k]).toFixed(2)}`);
  const at = Math.min(over ?? path.length - 1, path.length - 1);
  const now = path[at]!;
  const move = (e: PointerEvent<HTMLElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    if (box.width > 0)
      setOver(Math.max(0, Math.min(path.length - 1, Math.round(((e.clientX - box.left) / box.width) * (path.length - 1)))));
  };
  const least = needed - from;
  return (
    <div>
      <p className="at-read rc-read">
        <b>
          {shortDay(now[0])}, session {from + at}
        </b>
        <span>
          gap per {per}{" "}
          <b>
            <Cash v={now[1]} />
          </b>
        </span>
        <span>
          95% range{" "}
          <b>
            {fmtUsd(now[2])} to {fmtUsd(now[3])}
          </b>
        </span>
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
          className="rc-area cg-area"
          role="img"
          aria-label={`average gap per ${per} over ${count(c.sessions, "session")}, now ${fmtUsd(c.gap ?? 0)}`}
          onPointerMove={move}
          onPointerDown={move}
          onPointerLeave={(e) => e.pointerType === "mouse" && setOver(null)}
        >
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            {ticks.map((t) => (
              <line key={t} className={t === 0 ? "is-zero" : undefined} x1="0" x2="100" y1={y(t)} y2={y(t)} />
            ))}
            <polygon points={[...along(3), ...along(2).reverse()].join(" ")} style={{ fill: colour }} />
            <polyline points={along(1).join(" ")} style={{ stroke: colour }} />
          </svg>
          {least >= 0 && least < path.length && <span className="rc-change" style={{ left: `${x(least)}%` }} />}
          <i className="rc-cursor" style={{ left: `${x(at)}%` }} />
          <i className="rc-dot" style={{ left: `${x(at)}%`, top: `${y(now[1])}%`, background: colour }} />
        </div>
      </div>
      <div className="rc-x" aria-hidden="true">
        {pathLabels(from, c.sessions).map((n) => (
          <span key={n} style={{ left: `${x(n - from)}%` }} className={n === from ? "is-first" : n === c.sessions ? "is-last" : undefined}>
            {n}
            {n === c.sessions && <small className="cg-unit"> sessions</small>}
          </span>
        ))}
      </div>
      <ul className="mt-legend rc-legend">
        <li>
          <i style={{ background: colour }} />
          average gap so far
        </li>
        <li>
          <i className="cg-band" style={{ background: colour }} />
          95% range
        </li>
        {least >= 0 && least < path.length && (
          <li>
            <i className="rc-dash" />
            {needed} sessions, the least to read
          </li>
        )}
      </ul>
    </div>
  );
}

function SettingsOf({ c }: { c: MeicChange }) {
  const [all, setAll] = useState(false);
  if (c.settings.length === 0) return <p className="ts-empty">the two arms have the same settings now</p>;
  const shown = all ? c.settings : c.settings.slice(0, SHOWN);
  const more = c.settings.length - SHOWN;
  return (
    <div className="cg-settings">
      <div className="cg-set cg-head">
        <span>Setting</span>
        <span>{c.against}</span>
        <span>{c.arm}</span>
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
      {more > 0 && (
        <button type="button" className="pf-more" aria-expanded={all} onClick={() => setAll((v) => !v)}>
          {all ? "Show fewer" : `${fmtCount(more)} more ${more === 1 ? "setting" : "settings"}`}
        </button>
      )}
    </div>
  );
}

export function OneChangeCard({ c, colours, needed }: { c: MeicChange; colours: Colours; needed: number }) {
  const colour = colourIn(colours, c.arm);
  const { word } = progressOf(c, needed);
  const [head, unit, said] =
    c.state === "later"
      ? [c.starts === null ? "Later" : shortDay(c.starts), "its first session", `nothing to read against ${c.against} until then`]
      : c.sessions === 0 || c.gap === null
        ? ["0", "sessions paired", c.since === null ? "it closed no condor in what is picked" : `since ${shortDay(c.since)}`]
        : [
            <Cash key="g" v={c.gap} />,
            "a condor",
            `${c.direction === "even" ? "level with" : `${c.direction ?? ""} than`} ${c.against}, ${count(c.sessions, "session")} paired${
              c.since === null ? "" : ` since ${shortDay(c.since)}`
            }${c.sessions < needed ? ", too few to read" : ""}`,
          ];
  const togo =
    c.reading === "ready"
      ? "enough now"
      : c.toGo === null || word === "out of reach" || c.toGo === 0
        ? word
        : `about ${fmtCount(c.toGo)} more`;
  const n = c.settings.length;
  return (
    <Card
      title={`${c.arm} against ${c.against}`}
      collapseKey="meic-changes-one"
      className="lv-12 ss-card"
      help={ONE_HELP}
      warnings={
        <>
          <Whose arm={c.arm} colour={colour} />
          {c.asked !== null && (
            <WarnChip label="read against control" title="The arm it names is not trading">
              <p>
                Its settings ask to be read against {c.asked}, which is not another arm trading now. It is read against control until that
                is put right.
              </p>
            </WarnChip>
          )}
          {n >= MANY_SETTINGS ? (
            <WarnChip label={`${fmtCount(n)} settings differ`} title="More than one change at once">
              <p>
                {c.arm} differs from {c.against} in {n} settings, so the gap can say which did better and not why.
              </p>
            </WarnChip>
          ) : (
            n > 0 && <span className="chip">{n === 1 ? "one setting" : "2 settings differ"}</span>
          )}
          <Unscored n={c.unscored} />
        </>
      }
    >
      <div className="rc-two">
        <div>
          <Lead value={head} unit={unit}>
            {said}
          </Lead>
          {c.sessions > 0 && (
            <Facts
              rows={[
                ["Sessions it did better", `${fmtCount(c.better)} of ${fmtCount(c.sessions)}`],
                ["Without its best and worst session", c.trimmed === null ? NONE : <Cash key="t" v={c.trimmed} />],
                ["Sessions to a decision", togo],
              ]}
            />
          )}
        </div>
        {c.state === "later" ? (
          <p className="ts-empty">the chart starts with its sessions</p>
        ) : (
          <PathOf key={c.arm} c={c} colour={colour} needed={needed} />
        )}
      </div>
      <SettingsOf key={c.arm} c={c} />
      <Foot>
        <More to={meicArmHref(c.arm)}>{c.arm}&apos;s own page</More>
        <More to="/meic/history">Closed trades</More>
      </Foot>
    </Card>
  );
}

/* --- what restarted the count ---------------------------------------------------------- */

const COVERS_HELP: CardHelpContent = {
  title: "What each count covers",
  body: (
    <HelpSection title="Counted since">
      <p>
        The later of two days: the first session both arms had, and the last rule change that touched either one. Whole era leaves the rule
        changes out of it.
      </p>
    </HelpSection>
  ),
};

export function CoversCard({ x, colours, picked, onLog }: { x: MeicChanges; colours: Colours; picked: string | null; onLog: () => void }) {
  const from = x.changes.reduce<string | null>((d, c) => (c.first !== null && (d === null || c.first < d) ? c.first : d), null);
  const to = x.last;
  const at = (day: string) => (from === null || to === null ? 0 : between(day, from, to) * 100);
  const months = from === null || to === null ? [] : monthsIn(from, to).filter((m, i, all) => i === 0 || m.at - all[i - 1]!.at > 0.12);
  return (
    <Card title="What each count covers" collapseKey="meic-changes-covers" className="lv-6 ss-card" help={COVERS_HELP}>
      <div className="cg-lane cg-head">
        <span>Change</span>
        <span />
        <span>Counted since</span>
      </div>
      <ul className="cg-list">
        {x.changes.map((c) => {
          const since = c.since === null ? null : at(c.since);
          return (
            <li key={c.arm} className={`cg-lane ${c.arm === picked ? "is-on" : ""}`}>
              <b>
                <Key arm={c.arm} colours={colours} />
                <span>{c.arm}</span>
              </b>
              {since === null || c.first === null ? (
                <span className="cg-none">
                  <span className="chip">{c.state === "later" ? "not started" : "no condor"}</span>
                </span>
              ) : (
                <span className="cg-time" role="img" aria-label={`${c.arm}: counted since ${shortDay(c.since!)}`}>
                  {since > at(c.first) && <i className="is-before" style={{ left: `${at(c.first)}%`, width: `${since - at(c.first)}%` }} />}
                  <i className="is-counted" style={{ left: `min(${since}%, 100% - 6px)`, width: `max(${100 - since}%, 6px)` }} />
                </span>
              )}
              <span>{c.since !== null ? shortDay(c.since) : c.starts === null ? NONE : shortDay(c.starts)}</span>
            </li>
          );
        })}
      </ul>
      {months.length > 0 && (
        <div className="cg-lane cg-months" aria-hidden="true">
          <span>
            {months.map((m) => (
              <em key={m.day} style={{ left: `${m.at * 100}%` }}>
                {shortDay(m.day)}
              </em>
            ))}
          </span>
        </div>
      )}
      <ul className="mt-legend rc-legend">
        <li>
          <i className="cg-counted" />
          counted
        </li>
        {x.changes.some((c) => c.since !== null && c.first !== null && c.since > c.first) && (
          <li>
            <i className="cg-before" />
            not counted
          </li>
        )}
      </ul>
      <LogFoot onLog={onLog} />
    </Card>
  );
}

function LogFoot({ onLog, more }: { onLog: () => void; more?: { n: number; all: boolean; onAll: () => void } }) {
  return (
    <Foot>
      <button type="button" className="pf-more" onClick={onLog}>
        Measurement log <span aria-hidden="true">›</span>
      </button>
      {more !== undefined && more.n > 0 && (
        <button type="button" className="pf-more" aria-expanded={more.all} onClick={more.onAll}>
          {more.all ? "Show fewer" : `${fmtCount(more.n)} more`}
        </button>
      )}
    </Foot>
  );
}

const RULES_HELP: CardHelpContent = {
  title: "Rule changes",
  body: (
    <>
      <HelpSection title="What is listed">
        <p>
          Every change to how an arm trades that reached an arm already trading, newest first, in the words of the measurement log. An
          outage or an arm that left is not one.
        </p>
      </HelpSection>
      <HelpSection title="The arms under it">
        <p>
          Those it touched. A pair is counted again from that day if either arm is among them. A Stop rule change touches only arms that
          stop each side; any other change to the whole book is taken to touch every arm.
        </p>
      </HelpSection>
    </>
  ),
};
const RULES_SHOWN = 4;

function Rule({ r, colours }: { r: MeicRuleChange; colours: Colours }) {
  const [full, setFull] = useState(false);
  return (
    <li>
      <span className="cg-date">{shortDay(r.date)}</span>
      <span>
        <b>{kindWord(r.kind)}</b>
        <button type="button" className={full ? "is-full" : undefined} aria-expanded={full} onClick={() => setFull((v) => !v)}>
          {r.reason}
        </button>
        <span className="cg-arms">
          {r.arms.map((a) => (
            <span key={a}>
              <Key arm={a} colours={colours} />
              {a}
            </span>
          ))}
        </span>
      </span>
      <span className="cg-after">
        {fmtCount(r.sessions)}
        <small>{r.sessions === 1 ? "session since" : "sessions since"}</small>
      </span>
    </li>
  );
}

export function RulesCard({ x, colours, onLog }: { x: MeicChanges; colours: Colours; onLog: () => void }) {
  const [all, setAll] = useState(false);
  return (
    <Card
      title="Rule changes"
      collapseKey="meic-changes-rules"
      className="lv-6 ss-card"
      help={RULES_HELP}
      warnings={<span className="chip">{x.scope === "since" ? "restarts only what it touched" : "none restarts a count here"}</span>}
    >
      {x.rules.length === 0 ? (
        <p className="ts-empty">no rule changed while an arm here was trading</p>
      ) : (
        <ul className="cg-rules">
          {(all ? x.rules : x.rules.slice(0, RULES_SHOWN)).map((r) => (
            <Rule key={`${r.date} ${r.kind} ${r.reason}`} r={r} colours={colours} />
          ))}
        </ul>
      )}
      <LogFoot onLog={onLog} more={{ n: x.rules.length - RULES_SHOWN, all, onAll: () => setAll((v) => !v) }} />
    </Card>
  );
}

/* --- what was tried before ------------------------------------------------------------- */

const PAST_HELP: CardHelpContent = {
  title: "Changes no longer running",
  body: (
    <>
      <HelpSection title="Past studies and retired arms">
        <p>
          Each read to its last session, against the arm its settings name or control. As for a change still running, the count starts at
          the last rule change that touched either arm, and Whole era counts all of it. Those with enough sessions to read come first.
        </p>
      </HelpSection>
      <HelpSection title="Ended early">
        <p>It stopped with fewer than ten sessions paired in the count, so its gap is not read.</p>
      </HelpSection>
      <HelpSection title="Not the verdict it was closed on">
        <p>A study was closed on its own test, in the register. This is the paper record beside it.</p>
      </HelpSection>
    </>
  ),
};

const dates = (c: MeicChange) => {
  const [a, b] = [c.pairedFirst, c.pairedLast];
  return a === null || b === null ? "no session paired" : a === b ? shortDay(a) : `${shortDay(a)} to ${shortDay(b)}`;
};

export function PastCard({ x }: { x: MeicChanges }) {
  const [all, setAll] = useState(false);
  const past = pastInOrder(x);
  const studies = past.filter((c) => c.state === "study").length;
  const retired = past.length - studies;
  const more = past.length - SHOWN;
  const axis = axisOf(past, x.needed);
  return (
    <Card
      title="Changes no longer running"
      collapseKey="meic-changes-past"
      className="lv-12 ss-card"
      help={PAST_HELP}
      warnings={
        <>
          {studies > 0 && <span className="chip">{studies === 1 ? "1 past study" : `${fmtCount(studies)} past studies`}</span>}
          {retired > 0 && <span className="chip">{count(retired, "retired arm")}</span>}
          <Unscored n={x.unscored.past} />
        </>
      }
    >
      {past.length === 0 ? (
        <p className="ts-empty">nothing tried here has ended yet</p>
      ) : (
        <>
          <div className="cg-row cg-head">
            <span>Change</span>
            <span className="cg-against">Against</span>
            <span />
            <span>Gap per condor</span>
            <span className="cg-left">Sessions</span>
            <span>Ended as</span>
          </div>
          <ul className="cg-list">
            {(all ? past : past.slice(0, SHOWN)).map((c) => {
              const { word, tone } = endedAs(c, x.needed);
              return (
                <li key={c.arm} className="cg-row">
                  <span className="cg-what is-plain">
                    <b title={c.arm}>{armName(c.arm)}</b>
                    <small title={c.says ?? undefined}>{c.says ?? "past study"}</small>
                  </span>
                  <span className="cg-against">{c.against}</span>
                  <GapBar c={c} axis={axis} needed={x.needed} />
                  <b className="cg-gap">{c.sessions < x.needed || c.gap === null ? NONE : <Cash v={c.gap} />}</b>
                  <span className="cg-prog is-past">
                    <b>{fmtCount(c.sessions)}</b>
                    <small>{dates(c)}</small>
                  </span>
                  <span className="cg-word">
                    <span className={toneChip(tone)}>{word}</span>
                  </span>
                </li>
              );
            })}
          </ul>
          <Scale axis={axis} />
        </>
      )}
      <Foot>
        {more > 0 && (
          <button type="button" className="pf-more" aria-expanded={all} onClick={() => setAll((v) => !v)}>
            {all ? "Show fewer" : `${fmtCount(more)} more`}
          </button>
        )}
        <More to="/backtest">Backtest</More>
      </Foot>
    </Card>
  );
}

/* --- the page -------------------------------------------------------------------------- */

export function ChangesBody({
  x,
  arm,
  onArm,
  onLog,
}: {
  x: MeicChanges;
  arm: string | null;
  onArm: (arm: string) => void;
  onLog: () => void;
}) {
  // By name among the arms trading with a condor here, as every other tab colors them.
  const colours = lineColours(x.changes.filter((c) => c.first !== null).map((c) => ({ arm: c.arm, apart: false })));
  // An arm picked on another tab that is no change here (control, a past study) opens the first one.
  const c = x.changes.find((k) => k.arm === arm) ?? x.changes[0] ?? null;
  const picked = c?.arm ?? null;
  return (
    <>
      <Section concept="income" tag={null} question="Is any change ready to decide?">
        <EveryChangeCard x={x} colours={colours} picked={picked} onPick={onArm} />
      </Section>
      {c !== null && (
        <Section concept="income" tag={null} question={`What does ${c.arm} change, and did it help?`}>
          <OneChangeCard c={c} colours={colours} needed={x.needed} />
        </Section>
      )}
      <Section concept="income" tag={null} question="What restarted the count?">
        <CoversCard x={x} colours={colours} picked={picked} onLog={onLog} />
        <RulesCard x={x} colours={colours} onLog={onLog} />
      </Section>
      <Section concept="income" tag={null} question="What was tried before?">
        <PastCard x={x} />
      </Section>
    </>
  );
}

/** Every filter the page's read asks for; the arm is picked out of the answer. */
export function changesRead(on: MeicChangeScope, scope: Pick<MeicScope, "symbol" | "era">) {
  const params = new URLSearchParams({ count: on });
  if (scope.symbol !== null) params.set("symbol", scope.symbol);
  if (scope.era !== null) params.set("era", scope.era);
  return `/api/meic/changes?${params.toString()}`;
}

export function useMeicChanges(on: MeicChangeScope, scope: Pick<MeicScope, "symbol" | "era">, ready: boolean) {
  const url = changesRead(on, scope);
  return useQuery<MeicChanges>({
    queryKey: ["meic-changes", url],
    queryFn: async () => {
      const x = await getJson<MeicChanges>(url);
      if (x.error !== null) throw new Error(x.error);
      return x;
    },
    refetchInterval: 300_000,
    enabled: ready,
  });
}

export function MeicChangesTab(p: MeicHeadProps & { scope: MeicScope; onArm: (arm: string | null) => void; ready: boolean }) {
  const [on, setOn] = useState<MeicChangeScope>("since");
  const [open, setOpen] = useState(false);
  // The page only holds an arm its ledger has: one that has not started is held here.
  const [waiting, setWaiting] = useState<string | null>(null);
  const top = useRef<HTMLDivElement>(null);
  const q = useMeicChanges(on, p.scope, p.ready);
  const x = q.data;
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout" ref={top}>
      <Section concept="stand" tag={null} question="Which record is this?">
        <ChangesHead p={p} count={on} onCount={setOn} stale={q.isError && x !== undefined} open={open} onOpen={setOpen} />
      </Section>
      {x !== undefined ? (
        <ChangesBody
          x={x}
          arm={waiting ?? p.scope.profile}
          onArm={(arm) => {
            const begun = x.changes.some((c) => c.arm === arm && c.first !== null);
            setWaiting(begun ? null : arm);
            if (begun) p.onArm(arm);
          }}
          onLog={() => {
            setOpen(true);
            top.current?.scrollIntoView({ block: "start" });
          }}
        />
      ) : q.isError ? (
        <p className="ts-empty">the changes could not be read: {why(q.error)}</p>
      ) : (
        <CardWait shape="page" />
      )}
    </div>
  );
}

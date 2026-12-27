/**
 * MEIC's help tab: what a condor is, how the arms differ, what the one pressed is testing, which tab
 * answers what, what the words mean, and why the arms that stopped did (`/api/meic/guide`). It holds no
 * result: how an arm is doing belongs to the tabs it points at.
 */
import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import type { MeicGuide, MeicGuideArm, MeicGuideColumn, MeicGuidePastArm } from "@console/shared";
import { CardWait } from "../../components/CardWait";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Card } from "../../components/DataTable";
import type { GuidePath } from "../../components/GuideLink";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { fmtUsd } from "../../components/summary/kit";
import { getJson } from "../../lib/api";
import { fmtCount } from "../../lib/format";
import { MANY_SETTINGS } from "../../lib/meicChanges";
import { CONDOR, WORDS, across, clockWord, hourOf, openedArm, stateWord, tabsByGroup } from "../../lib/meicGuide";
import { Lead } from "../Live/PortfolioCards";
import { meicArmHref } from "./MeicArmPage";
import { lineColours } from "./MeicArms";
import { Facts, Whose, armName, shortDay, why } from "./MeicRecord";
import { Foot, More, useMeicHref } from "./SummarySlide";

const NONE = <span className="muted">–</span>;
const NEUTRAL = "var(--chart-neutral)";
const SHOWN = 5;

type Colours = Map<string, string>;

function Key({ arm, colours }: { arm: string; colours: Colours }) {
  return <i className="fo-key" style={{ background: colours.get(arm) ?? NEUTRAL }} />;
}

/** A link into the user guide, drawn as the cards' other links are. */
function Guide({ to, children }: { to: GuidePath; children: ReactNode }) {
  return (
    <Link className="pf-more" to={to}>
      {children} <span aria-hidden="true">›</span>
    </Link>
  );
}

/* --- one condor ------------------------------------------------------------------------ */

const CONDOR_HELP: CardHelpContent = {
  title: "One iron condor",
  body: (
    <>
      <HelpSection title="The picture">
        <p>
          What one condor is worth at the close for each price the index could end at, before fees. The prices are made up, and the shape is
          the same for every one MEIC sells.
        </p>
      </HelpSection>
      <HelpSection title="What it needs">
        <p>
          The index to end between the two strikes it sold. Past one of them it gives back the credit and then loses, down to the strike it
          bought, which stops the loss there.
        </p>
      </HelpSection>
    </>
  ),
};

const STEPS: ReadonlyArray<[step: string, does: string]> = [
  ["Check", "Every tick, each arm asks whether its rules let it sell another condor."],
  ["Sell", "It sells a call and a put away from the price, and buys one further out on each side. The credit is paid at once."],
  ["Hold or stop", "Some arms hold to the close. Others buy a side back when it costs a set multiple of the credit."],
  ["Settle", "What is left is settled in cash at the close, and the net is what remains after fees."],
];

function Payoff() {
  const { best, worst, low, high, even, corners, legs, soldAt } = CONDOR;
  const [top, bottom] = [best + 240, worst - 160];
  const x = (p: number) => ((p - low) / (high - low)) * 100;
  const y = (v: number) => ((top - v) / (top - bottom)) * 100;
  const at = (points: ReadonlyArray<readonly [number, number]>) =>
    points.map(([p, v]) => `${x(p).toFixed(2)},${y(v).toFixed(2)}`).join(" ");
  const said = `what one condor is worth at the close: it keeps ${fmtUsd(best)} between the strikes sold, and loses at most ${fmtUsd(Math.abs(worst))}`;
  return (
    <div>
      <div className="hg-pay" role="img" aria-label={said}>
        <div className="hg-y" aria-hidden="true">
          {[best, 0, worst].map((v) => (
            <span key={v} style={{ top: `${y(v)}%` }}>
              {v === 0 ? "$0" : `${v > 0 ? "+" : "-"}$${String(Math.abs(v))}`}
            </span>
          ))}
        </div>
        <div className="hg-plot">
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            {[best, 0, worst].map((v) => (
              <line key={v} className={v === 0 ? "is-zero" : undefined} x1="0" x2="100" y1={y(v)} y2={y(v)} />
            ))}
            <polygon className="is-keep" points={at([[even[0], 0], ...corners.slice(2, 4), [even[1], 0]])} />
            <polygon className="is-lose" points={at([[low, 0], ...corners.slice(0, 2), [even[0], 0]])} />
            <polygon className="is-lose" points={at([[even[1], 0], ...corners.slice(4), [high, 0]])} />
            <polyline points={at(corners)} />
          </svg>
          <i style={{ left: `${x(soldAt)}%` }} />
        </div>
        <div className="hg-legs" aria-hidden="true">
          {legs.map(([p, word], i) => (
            <span key={p} className={i % 2 === 0 ? "is-left" : undefined} style={{ left: `${x(p)}%` }}>
              <b>{fmtCount(p)}</b>
              <small>{word}</small>
            </span>
          ))}
        </div>
      </div>
      <ul className="mt-legend">
        <li>
          <i className="is-worthless" />
          keeps money
        </li>
        <li>
          <i className="is-stopped" />
          loses money
        </li>
        <li>
          <i className="rc-dash" />
          the index when it was sold
        </li>
      </ul>
    </div>
  );
}

export function CondorCard() {
  return (
    <Card
      title="One iron condor, start to finish"
      collapseKey="meic-help-condor"
      className="lv-12 ss-card"
      help={CONDOR_HELP}
      warnings={
        <>
          <span className="chip">made-up prices</span>
          <span className="chip">expires the same day</span>
        </>
      }
    >
      <div className="hg-two">
        <div>
          <Lead value={`$${String(CONDOR.best)}`} unit="collected, and the most it can make">
            Before fees. The most it can lose is ${Math.abs(CONDOR.worst)}. It keeps the credit if the index closes between the two strikes
            it sold.
          </Lead>
          <ol className="hg-steps">
            {STEPS.map(([step, does]) => (
              <li key={step}>
                <b>{step}</b>
                {does}
              </li>
            ))}
          </ol>
        </div>
        <Payoff />
      </div>
      <Foot>
        <Guide to="/help/strategy-pages#meic-meic">Read the MEIC guide</Guide>
        <More to="/meic/summary">Today&apos;s condors</More>
      </Foot>
    </Card>
  );
}

/* --- every arm ------------------------------------------------------------------------- */

const ARMS_HELP: CardHelpContent = {
  title: "Every arm, side by side",
  body: (
    <>
      <HelpSection title="Bright and gray">
        <p>
          A bright setting is unlike the arm it is read against. A gray one is the same, so it cannot be why the two did differently.
          Control is read against nothing.
        </p>
      </HelpSection>
      <HelpSection title="Also">
        <p>Settings that differ and have no column here. Press the arm to see every one.</p>
      </HelpSection>
      <HelpSection title="Short delta by VIX">
        <p>The arm sells nearer or further from the price as VIX moves between bands, where another holds one delta.</p>
      </HelpSection>
      <HelpSection title="Read against">
        <p>Control, unless the arm&apos;s own settings name another. The changes tab pairs them the same way.</p>
      </HelpSection>
    </>
  ),
};

const COLUMNS: ReadonlyArray<[Exclude<MeicGuideColumn, "when">, string]> = [
  ["a_day", "Condors a day"],
  ["delta", "Short delta"],
  ["wings", "Wings"],
  ["stop", "Stop"],
  ["buying_power", "Buying power"],
];
const HOURS: ReadonlyArray<[hour: number, word: string]> = [
  [10, "10:00"],
  [12, "noon"],
  [14, "2:00"],
  [16, "4:00"],
];

function Row({ a, colours }: { a: MeicGuideArm; colours: Colours }) {
  const same = (c: MeicGuideColumn) => a.against !== null && !a.differs.includes(c);
  const [from, to] = a.cells.when;
  const left = across(hourOf(from));
  const said = `may enter ${clockWord(from)} to ${clockWord(to)}`;
  return (
    <>
      <span className="cg-what">
        <b>
          <Key arm={a.arm} colours={colours} />
          {a.arm}
        </b>
        {a.says !== null && <small title={a.says}>{a.says}</small>}
      </span>
      <span className="hg-against">{a.against ?? "–"}</span>
      <span className={`hg-when ${same("when") ? "is-same" : ""}`} role="img" aria-label={said} title={said}>
        <i style={{ left: `${left}%`, width: `${Math.max(1, across(hourOf(to)) - left)}%` }} />
      </span>
      {COLUMNS.map(([c, label]) => (
        <span key={c} className={`hg-cell ${same(c) ? "is-same" : ""}`} data-label={label}>
          {a.cells[c] ?? NONE}
        </span>
      ))}
      <span className={`hg-cell ${a.also === 0 ? "is-same" : ""}`} data-label="Also">
        {a.also === 0 ? "–" : `${fmtCount(a.also)} more`}
      </span>
    </>
  );
}

export function ArmsCard({
  arms,
  colours,
  picked,
  onPick,
}: {
  arms: readonly MeicGuideArm[];
  colours: Colours;
  picked: string | null;
  onPick: (arm: string) => void;
}) {
  const waiting = arms.filter((a) => !a.started).length;
  return (
    <Card
      title="Every arm, side by side"
      collapseKey="meic-help-arms"
      className="lv-12 ss-card"
      help={ARMS_HELP}
      warnings={
        <>
          <span className="chip">{fmtCount(arms.length - waiting)} running</span>
          {waiting > 0 && <span className="chip">{fmtCount(waiting)} not started</span>}
        </>
      }
    >
      <div className="hg-row hg-head">
        <span>Arm</span>
        <span className="hg-against">Read against</span>
        <span>May enter</span>
        {COLUMNS.map(([c, label]) => (
          <span key={c}>{label}</span>
        ))}
        <span>Also</span>
      </div>
      <ul className="cg-list">
        {arms.map((a) =>
          a.against === null ? (
            <li key={a.arm} className="hg-row is-control">
              <Row a={a} colours={colours} />
            </li>
          ) : (
            <li key={a.arm}>
              <button type="button" className="hg-row" aria-pressed={a.arm === picked} onClick={() => onPick(a.arm)}>
                <Row a={a} colours={colours} />
              </button>
            </li>
          ),
        )}
      </ul>
      <div className="hg-row hg-hours" aria-hidden="true">
        <span>
          {HOURS.map(([hour, word]) => (
            <em key={hour} style={{ left: `${across(hour)}%` }}>
              {word}
            </em>
          ))}
        </span>
      </div>
      <ul className="mt-legend">
        <li>
          <i className="hg-unlike" />
          set unlike the arm it is read against
        </li>
        <li>
          <i className="hg-same" />
          the same
        </li>
      </ul>
      <Foot>
        <More to="/meic/arms">How each is doing</More>
        <Guide to="/help/experimenting-with-arms#adding-or-changing-an-arm">Add or change an arm</Guide>
      </Foot>
    </Card>
  );
}

/* --- the one pressed ------------------------------------------------------------------- */

const ONE_HELP: CardHelpContent = {
  title: "What an arm is testing",
  body: (
    <>
      <HelpSection title="The question">
        <p>The arm&apos;s own, from the note called _asks in its settings. An arm without one shows its summary.</p>
      </HelpSection>
      <HelpSection title="The settings">
        <p>
          Every setting it does not share with the arm it is read against, as both stand now. From {MANY_SETTINGS} up, a gap between them
          can say which did better and not which setting did it.
        </p>
      </HelpSection>
    </>
  ),
};

export function OneArmCard({ a, colours }: { a: MeicGuideArm; colours: Colours }) {
  const [noted, setNoted] = useState(false);
  const against = a.against ?? "control";
  const n = a.settings.length;
  const explains = a.asks === null ? null : (a.how ?? a.says);
  return (
    <Card
      title={`What ${a.arm} is testing`}
      collapseKey="meic-help-one"
      className="lv-12 ss-card"
      help={ONE_HELP}
      warnings={
        <>
          <Whose arm={a.arm} colour={colours.get(a.arm) ?? NEUTRAL} />
          {!a.started && <span className="chip">not started</span>}
          {a.asked !== null && (
            <WarnChip label="read against control" title="The arm it names is not trading">
              <p>
                Its settings ask to be read against {a.asked}, which is not another arm trading now. It is read against control until that
                is put right.
              </p>
            </WarnChip>
          )}
          {n >= MANY_SETTINGS ? (
            <WarnChip label={`${fmtCount(n)} settings differ`} title="Too many to tell apart">
              <p>A gap between the two arms can say which one did better. It cannot say which of these settings made it.</p>
            </WarnChip>
          ) : (
            n > 0 && <span className="chip">{n === 1 ? "one setting" : `${fmtCount(n)} settings differ`}</span>
          )}
        </>
      }
    >
      <div className="hg-two">
        <div>
          <p className="hg-asks">{a.asks ?? a.says ?? "Its settings do not say what it is testing."}</p>
          {explains !== null && <p className="hg-how">{explains}</p>}
          <Facts
            rows={[
              ["Read against", against],
              a.first !== null
                ? ["Trading since", shortDay(a.first)]
                : [
                    a.started ? "Trading since" : "First session",
                    a.started ? "no condor yet" : a.starts === null ? NONE : shortDay(a.starts),
                  ],
              ["Symbol", a.symbols.length === 0 ? NONE : a.symbols.join(", ")],
            ]}
          />
        </div>
        {n === 0 ? (
          <p className="ts-empty">the two arms have the same settings now</p>
        ) : (
          <div>
            <div className="cg-set cg-head">
              <span>Setting</span>
              <span>{against}</span>
              <span>{a.arm}</span>
            </div>
            <ul className="cg-list">
              {a.settings.map((s) => (
                <li key={s.label} className="cg-set">
                  <b>{s.label}</b>
                  <span>{s.against}</span>
                  <span>{s.own}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
      {noted && <p className="hg-note">{a.note}</p>}
      <Foot>
        <More to="/meic/changes">Is it working?</More>
        <More to={meicArmHref(a.arm)}>{a.arm}&apos;s own page</More>
        {a.note !== null && (
          <button type="button" className="pf-more" aria-expanded={noted} onClick={() => setNoted((v) => !v)}>
            {noted ? "Hide its own note" : "Its own note"}
          </button>
        )}
      </Foot>
    </Card>
  );
}

/* --- where to look, and the words ------------------------------------------------------ */

const TABS_HELP: CardHelpContent = {
  title: "Every tab",
  body: (
    <HelpSection title="Simple and detail">
      <p>The simple view keeps the tabs read most days in the menu. Every tab opens from here in either view.</p>
    </HelpSection>
  ),
};

export function TabsCard() {
  const href = useMeicHref();
  return (
    <Card title="Every tab, by the question it answers" collapseKey="meic-help-tabs" className="lv-12 ss-card" help={TABS_HELP}>
      <div className="hg-tabs">
        {tabsByGroup().map((g) => (
          <section key={g.group}>
            <h4>{g.group}</h4>
            <ul>
              {g.tabs.map((t) => (
                <li key={t.id}>
                  <Link to={href(`/meic/${t.id}`)}>
                    <b>{t.label}</b>
                    {t.answers}
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </Card>
  );
}

export function WordsCard() {
  return (
    <Card title="Words used here" collapseKey="meic-help-words" className="lv-6 ss-card">
      <dl className="hg-words">
        {WORDS.map(([word, means]) => (
          <div key={word}>
            <dt>{word}</dt>
            <dd>{means}</dd>
          </div>
        ))}
      </dl>
      <Foot>
        <Guide to="/help/reading-results">Reading results</Guide>
      </Foot>
    </Card>
  );
}

/* --- what stopped ---------------------------------------------------------------------- */

const PAST_HELP: CardHelpContent = {
  title: "Arms no longer running",
  body: (
    <>
      <HelpSection title="Why it stopped">
        <p>In the words of its settings, written when it was switched off. Press the text to read all of it.</p>
      </HelpSection>
      <HelpSection title="With dates only">
        <p>A past study, or an arm taken out of the settings. Its condors are still in the record and no reason was kept with them.</p>
      </HelpSection>
      <HelpSection title="Live only">
        <p>The arm live trades. It is off in paper, where the arm that follows live stands in for it.</p>
      </HelpSection>
    </>
  ),
};

function PastRow({ p }: { p: MeicGuidePastArm }) {
  const [full, setFull] = useState(false);
  const days =
    p.first === null || p.last === null
      ? p.ended === null
        ? null
        : `never traded, ended ${shortDay(p.ended)}`
      : p.first === p.last
        ? shortDay(p.first)
        : `${shortDay(p.first)} to ${shortDay(p.last)}`;
  return (
    <li>
      <span>
        <b title={p.arm}>{armName(p.arm)}</b>
        {p.says !== null && <small>{p.says}</small>}
      </span>
      <span className="hg-ended">
        <span className="chip">{stateWord(p)}</span>
        {days !== null && <small>{days}</small>}
      </span>
      {p.why !== null && (
        <button type="button" className={full ? "is-full" : undefined} aria-expanded={full} onClick={() => setFull((v) => !v)}>
          {p.why}
        </button>
      )}
    </li>
  );
}

export function PastArmsCard({ past }: { past: readonly MeicGuidePastArm[] }) {
  const [all, setAll] = useState(false);
  const more = past.length - SHOWN;
  return (
    <Card title="Arms no longer running" collapseKey="meic-help-past" className="lv-6 ss-card" help={PAST_HELP}>
      {past.length === 0 ? (
        <p className="ts-empty">no arm has stopped yet</p>
      ) : (
        <ul className="hg-past">
          {(all ? past : past.slice(0, SHOWN)).map((p) => (
            <PastRow key={p.arm} p={p} />
          ))}
        </ul>
      )}
      <Foot>
        {more > 0 && (
          <button type="button" className="pf-more" aria-expanded={all} onClick={() => setAll((v) => !v)}>
            {all ? "Show fewer" : `${fmtCount(more)} more`}
          </button>
        )}
        <More to="/meic/changes">How they did</More>
      </Foot>
    </Card>
  );
}

/* --- the page -------------------------------------------------------------------------- */

function ArmsPart({ x, arm, onArm }: { x: MeicGuide; arm: string | null; onArm: (arm: string) => void }) {
  // By name among the arms trading with a condor here, as every other tab colors them.
  const colours = lineColours(x.arms.filter((a) => a.against !== null && a.first !== null).map((a) => ({ arm: a.arm, apart: false })));
  const one = openedArm(x, arm);
  return (
    <>
      <Section concept="income" tag={null} question="How do the arms differ?">
        <ArmsCard arms={x.arms} colours={colours} picked={one?.arm ?? null} onPick={onArm} />
      </Section>
      {one !== null && (
        <Section concept="income" tag={null} question={`What is ${one.arm} testing?`}>
          <OneArmCard key={one.arm} a={one} colours={colours} />
        </Section>
      )}
    </>
  );
}

/** The page over whatever the read holds: what does not come from it is drawn while it loads or fails. */
export function HelpBody({
  x,
  failed,
  arm,
  onArm,
}: {
  x: MeicGuide | undefined;
  failed: string | null;
  arm: string | null;
  onArm: (arm: string) => void;
}) {
  return (
    <>
      <Section concept="stand" tag={null} question="What does MEIC trade?">
        <CondorCard />
      </Section>
      {x !== undefined ? (
        <ArmsPart x={x} arm={arm} onArm={onArm} />
      ) : failed !== null ? (
        <p className="ts-empty">the arms could not be read: {failed}</p>
      ) : (
        <CardWait shape="table" />
      )}
      <Section concept="income" tag={null} question="Where do I look?">
        <TabsCard />
      </Section>
      <Section concept="income" tag={null} question="What do the words mean, and what ended?">
        <WordsCard />
        {x !== undefined && <PastArmsCard past={x.past} />}
      </Section>
    </>
  );
}

export function MeicHelpTab({ arm, onArm }: { arm: string | null; onArm: (arm: string) => void }) {
  // The page only holds an arm its ledger has: one that has not started is held here.
  const [waiting, setWaiting] = useState<string | null>(null);
  const q = useQuery<MeicGuide>({
    queryKey: ["meic-guide"],
    queryFn: async () => {
      const x = await getJson<MeicGuide>("/api/meic/guide");
      if (x.error !== null) throw new Error(x.error);
      return x;
    },
    // Settings and dates: they move when someone edits an arm, not on a timer.
    staleTime: 60_000,
  });
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout">
      <HelpBody
        x={q.data}
        failed={q.isError ? why(q.error) : null}
        arm={waiting ?? arm}
        onArm={(next) => {
          const begun = q.data?.arms.some((a) => a.arm === next && a.first !== null) ?? false;
          setWaiting(begun ? null : next);
          if (begun) onArm(next);
        }}
      />
    </div>
  );
}

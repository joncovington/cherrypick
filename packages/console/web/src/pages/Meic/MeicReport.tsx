/**
 * MEIC's report tab: where the money of the condors picked went, what the worst of them shared, which groups
 * did better or worse, and whether any of that is worth a test. The arm list always shows every arm, since it
 * is where one is picked; every other card reads the ledger, symbol, era and arm the page is on
 * (`/api/meic/report`, and `/report/trend` for the split core works out).
 */
import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import type { MeicReport, MeicReportRules, MeicReportStudies, MeicReportTrend, MeicSplit, MeicSplitKey } from "@console/shared";
import { CardWait } from "../../components/CardWait";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { getJson } from "../../lib/api";
import { fmtCount } from "../../lib/format";
import { countedArms, roundAxis, tickWord, ticksOf } from "../../lib/meicRecord";
import {
  ENDED,
  SPLIT_NAME,
  clearIn,
  groupWord,
  inOrder,
  leadsOf,
  lossesHref,
  luckWords,
  standingOf,
  stepsOf,
  tradeHref,
  traitsOf,
} from "../../lib/meicReport";
import { useOpenParam } from "../Backtest/CardLightbox";
import { BoxOpen, FliesBoxHost } from "../Flies/FliesBoxes";
import { Lead } from "../Live/PortfolioCards";
import { lineColours } from "./MeicArms";
import {
  AxisWords,
  EVERY,
  Facts,
  RangeBar,
  RangeLegend,
  RecordHead,
  Whose,
  answered,
  armName,
  count,
  shortDay,
  useRecord,
  why,
} from "./MeicRecord";
import type { MeicScope } from "./MeicTables";
import { Cash, Foot, More, condors, type MeicHeadProps } from "./SummarySlide";

/* --- the two lists --------------------------------------------------------------------- */

interface RailLine {
  key: string;
  name: string;
  colour?: string;
  chip?: string;
  value: ReactNode;
  apart?: boolean;
  note?: string;
}

/** A list to pick from, beside what it picks. */
export function Rail({
  heads,
  lines,
  on,
  onPick,
  children,
}: {
  heads: [string, string];
  lines: RailLine[];
  on: string;
  onPick: (key: string) => void;
  children?: ReactNode;
}) {
  return (
    <div className="mr-rail">
      <div className="mr-rail-head">
        <span>{heads[0]}</span>
        <span>{heads[1]}</span>
      </div>
      <ul role="group" aria-label={heads[0]}>
        {lines.map((l) => (
          <li key={l.key} className={l.apart === true ? "is-apart" : undefined}>
            <button type="button" aria-pressed={l.key === on} onClick={() => onPick(l.key)}>
              {l.colour !== undefined && <i className="fo-key" style={{ background: l.colour }} />}
              <b title={l.name}>{l.name}</b>
              {l.note !== undefined && <small>{l.note}</small>}
              {l.chip !== undefined && <span className="chip">{l.chip}</span>}
              <span className="rc-n">{l.value}</span>
            </button>
          </li>
        ))}
      </ul>
      {children}
    </div>
  );
}

export function ArmRail({
  x,
  colours,
  picked,
  onPick,
}: {
  x: Pick<MeicReport, "arms" | "pooled" | "needed">;
  colours: Map<string, string>;
  picked: string | null;
  onPick: (arm: string | null) => void;
}) {
  const [studies, setStudies] = useState(false);
  const [gone, setGone] = useState(false);
  const { counted, retired } = countedArms(x.arms);
  const past = x.arms.filter((a) => a.group === "advised");
  const line = (a: MeicReport["arms"][number]): RailLine => ({
    key: a.arm,
    name: armName(a.arm),
    colour: colours.get(a.arm),
    chip: a.condors < x.needed ? "too few" : undefined,
    value: fmtCount(a.condors),
    apart: a.group !== null,
    note: a.retired ? "retired" : undefined,
  });
  const lines = [
    ...(counted.length + retired.length > 1
      ? [
          {
            key: "",
            name: counted.length > 1 ? `all ${fmtCount(counted.length)} arms` : count(counted.length, "arm"),
            value: fmtCount(x.pooled),
            note: retired.length > 0 ? `and ${fmtCount(retired.length)} retired` : undefined,
          },
        ]
      : []),
    ...counted.map(line),
    ...retired.filter((a) => gone || a.arm === picked).map(line),
    ...x.arms.filter((a) => a.group === "control").map(line),
    ...past.filter((a) => studies || a.arm === picked).map(line),
  ];
  return (
    <Rail heads={["Arm", "Condors"]} lines={lines} on={picked ?? ""} onPick={(k) => onPick(k === "" || k === picked ? null : k)}>
      {(retired.length > 0 || past.length > 0) && (
        <div className="mr-rail-more">
          {retired.length > 0 && (
            <button type="button" className="pf-more" aria-expanded={gone} onClick={() => setGone((v) => !v)}>
              {gone ? "Hide retired arms" : count(retired.length, "retired arm")}
            </button>
          )}
          {past.length > 0 && (
            <button type="button" className="pf-more" aria-expanded={studies} onClick={() => setStudies((v) => !v)}>
              {studies ? "Hide past studies" : `${fmtCount(past.length)} past ${past.length === 1 ? "study" : "studies"}`}
            </button>
          )}
        </div>
      )}
    </Rail>
  );
}

/* --- worst to best --------------------------------------------------------------------- */

const SORTED_HELP: CardHelpContent = {
  title: "Every condor, worst to best",
  body: (
    <>
      <HelpSection title="The chart">
        <p>
          Each closed condor of the arm picked, after every cost, from the largest loss to the largest win. The shaded part is the worst
          tenth of them. When it holds most of what was lost, a few bad condors decide the result.
        </p>
      </HelpSection>
      <HelpSection title="Three largest, of every loss">
        <p>The three largest losses as a share of all the money the losers lost.</p>
      </HelpSection>
      <HelpSection title="If no loss passed its credit">
        <p>
          The net had every loser stopped at a loss equal to the credit it was sold for. It is a size for the problem, not a rule: no stop
          fills exactly there, and one that tight would also have closed some winners.
        </p>
      </HelpSection>
      <HelpSection title="A rule changed">
        <p>An arm is read over the whole era, so the condors before and after a change to its rules stand together here.</p>
      </HelpSection>
    </>
  ),
};

type Sorted = NonNullable<MeicReport["own"]["sorted"]>;

function SortedChart({ s, n }: { s: Sorted; n: number }) {
  const nets = s.curve.map(([, net]) => net);
  const ticks = ticksOf(Math.min(...nets), Math.max(...nets));
  const [lo, hi] = [ticks[0]!, ticks[ticks.length - 1]!];
  const y = (v: number) => ((hi - v) / (hi - lo)) * 100;
  return (
    <div>
      <p className="at-read rc-read">
        <b>worst tenth</b>
        <span>{condors(s.worst.condors)}</span>
        <span>
          net{" "}
          <b>
            <Cash v={s.worst.net} />
          </b>
        </span>
        {s.worst.share !== null && (
          <span>
            of every loss <b>{(s.worst.share * 100).toFixed(0)}%</b>
          </span>
        )}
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
          className="rc-area mr-area"
          role="img"
          aria-label={`the net of ${condors(n)} from worst to best: ${fmtCount(s.lost.condors)} lost and ${fmtCount(s.won.condors)} won`}
        >
          <i className="mr-tenth" style={{ width: `${((s.worst.condors / n) * 100).toFixed(2)}%` }} />
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            {ticks.map((t) => (
              <line key={t} className={t === 0 ? "is-zero" : undefined} x1="0" x2="100" y1={y(t)} y2={y(t)} />
            ))}
            <polygon className="is-stopped" points={stepsOf(s.curve, n, y, true)} />
            <polygon className="is-worthless" points={stepsOf(s.curve, n, y, false)} />
          </svg>
        </div>
      </div>
      <div className="rc-x" aria-hidden="true">
        <span className="is-first" style={{ left: 0 }}>
          worst
        </span>
        <span className="is-last" style={{ left: "100%" }}>
          best
        </span>
      </div>
      <ul className="mt-legend rc-legend">
        <li>
          <i className="is-stopped" />
          lost, {condors(s.lost.condors)}
        </li>
        <li>
          <i className="is-worthless" />
          won, {condors(s.won.condors)}
        </li>
        <li>
          <i className="mr-tenth-key" />
          the worst tenth
        </li>
      </ul>
    </div>
  );
}

export function SortedCard({
  x,
  rules,
  colours,
  colour,
  arm,
  onPick,
}: {
  x: MeicReport;
  rules: MeicReportRules | null;
  colours: Map<string, string>;
  colour: string;
  arm: string | null;
  /** Null where one arm is all there is to read. */
  onPick: ((arm: string | null) => void) | null;
}) {
  const lb = useOpenParam("fills");
  const { own } = x;
  const s = own.sorted;
  const mean = (p: { condors: number; net: number }) => (p.condors === 0 ? "–" : <Cash v={p.net / p.condors} />);
  const main = (
    <div>
      <Lead value={<Cash v={own.net} />} unit="net">
        {condors(own.condors)} in {count(own.sessions, "session")}
      </Lead>
      {s === null ? (
        <p className="ts-empty">
          {own.condors === 0 ? "no condor has closed here yet" : "a condor here has no fees recorded, so they cannot be put in order"}
        </p>
      ) : (
        <div className="mr-sorted">
          <SortedChart s={s} n={own.condors} />
          <div>
            <Facts
              rows={[
                ["Won", <Cash key="w" v={s.won.net} />],
                ["Lost", <Cash key="l" v={s.lost.net} />],
                ["Net", <Cash key="n" v={own.net} />, true],
              ]}
            />
            <Facts
              rows={[
                ["Average win", mean(s.won)],
                ["Average loss", mean(s.lost)],
                ["Three largest, of every loss", s.topThree === null ? "–" : `${(s.topThree * 100).toFixed(1)}%`],
              ]}
            />
            <Facts rows={[["If no loss passed its credit", <Cash key="c" v={s.capped} />]]} />
          </div>
        </div>
      )}
    </div>
  );
  return (
    <Card
      title="Every condor, worst to best"
      collapseKey="meic-report-sorted"
      className="lv-12 ss-card"
      help={SORTED_HELP}
      warnings={
        <>
          <Whose arm={arm} colour={colour} />
          {own.last !== null && <span className="chip">as of {shortDay(own.last)}</span>}
          {own.changes.length > 0 && (
            <WarnChip
              tone="plain"
              label={`${count(own.changes.length, "rule change")}`}
              title={`Since ${own.first === null ? "the start" : shortDay(own.first)}`}
            >
              <ul>
                {own.changes.map((c) => (
                  <li key={`${c.date}${c.key}`}>
                    {shortDay(c.date)}, {c.key.replace(/_/g, " ")}
                  </li>
                ))}
              </ul>
              <p>The two sides of a change are not the same strategy, and stand together here.</p>
            </WarnChip>
          )}
          {x.mode === "paper" && rules !== null && rules.caveat !== null && (
            <WarnChip label="paper fills run optimistic" title="Modeled fills">
              <p>{rules.caveat}</p>
            </WarnChip>
          )}
        </>
      }
    >
      {onPick === null ? (
        main
      ) : (
        <div className="mr-two">
          <ArmRail x={x} colours={colours} picked={arm} onPick={onPick} />
          {main}
        </div>
      )}
      <Foot>
        <More to="/meic/history">Closed trades</More>
        <More to="/meic/performance">Performance</More>
        {rules !== null && (
          <BoxOpen lb={lb} id="rules">
            Rules and fills
          </BoxOpen>
        )}
      </Foot>
      {rules !== null && (
        <FliesBoxHost
          lb={lb}
          boxes={[{ id: "rules", kicker: "MEIC report", title: "Rules and fills", tabs: [], body: () => <Rules r={rules} /> }]}
        />
      )}
    </Card>
  );
}

export function Rules({ r, only }: { r: MeicReportRules; only?: "fills" }) {
  if (r.reason !== null) return <p className="ts-empty">{r.reason}</p>;
  const part = (name: string, lines: string[]) => (
    <section className="mr-rules">
      <h3>{name}</h3>
      <ul>
        {lines.map((l) => (
          <li key={l}>{l}</li>
        ))}
      </ul>
    </section>
  );
  return (
    <>
      {only === undefined && part("The rules", r.rules)}
      {part("How fills and fees are counted", [...r.fills, ...(r.caveat === null ? [] : [r.caveat])])}
    </>
  );
}

/* --- the worst losses ------------------------------------------------------------------ */

const LARGEST_HELP: CardHelpContent = {
  title: "The largest losses",
  body: (
    <>
      <HelpSection title="Times its credit">
        <p>
          The loss after every cost over the credit the condor was sold for. A condor that ran to the end of its wing loses several times
          it.
        </p>
      </HelpSection>
      <HelpSection title="Opening one">
        <p>
          Press a line to open that condor in the closed trades. Several arms can hold the same strikes, so one bad hour can fill the list.
        </p>
      </HelpSection>
    </>
  ),
};

/** "11:36", Eastern, from the ledger's own words. */
const clock = (entry: string | null) => {
  const at = /(?:^|[T ])(\d{2}):(\d{2})/.exec(entry ?? "");
  return at === null ? null : `${String(((Number(at[1]) + 11) % 12) + 1)}:${at[2]!}`;
};

export function LargestCard({
  x,
  colours,
  arm,
  colour,
  wide,
}: {
  x: MeicReport;
  colours: Map<string, string>;
  arm: string | null;
  colour: string;
  wide: boolean;
}) {
  const { own, mode } = x;
  const rows = own.sorted?.largest ?? [];
  const symbols = new Set(rows.map((r) => r.symbol)).size > 1;
  return (
    <Card
      title="The largest losses"
      collapseKey="meic-report-largest"
      className={wide ? "lv-12 pf-cq" : "pf-cq fl-w6"}
      help={LARGEST_HELP}
      warnings={<Whose arm={arm} colour={colour} />}
    >
      {rows.length === 0 ? (
        <p className="ts-empty">{own.sorted === null ? "the losses cannot be put in order" : "none has lost yet"}</p>
      ) : (
        <>
          <div className="mr-loss mr-head">
            <span>Condor</span>
            <span>Times its credit</span>
            <span>Net</span>
          </div>
          <ul className="mr-list">
            {rows.map((r) => (
              <li key={r.id}>
                <Link className="mr-loss" to={tradeHref(mode, r.day, r.id)}>
                  <span>
                    <b>{[shortDay(r.day), clock(r.entryTime), symbols ? r.symbol : null].filter((w) => w !== null).join(", ")}</b>
                    <small>
                      <i className="fo-key" style={{ background: colours.get(r.arm) }} />
                      {armName(r.arm)}
                      {r.ending === null ? "" : `, ${ENDED[r.ending]}`}
                    </small>
                  </span>
                  <span className="rc-n mr-times">{r.timesCredit === null ? "n/r" : `${r.timesCredit.toFixed(1)}×`}</span>
                  <b className="rc-n">
                    <Cash v={r.net} />
                  </b>
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}
      <Foot>
        {own.sorted !== null && own.first !== null && own.last !== null && own.sorted.lost.condors > 0 && (
          <Link className="pf-more" to={lossesHref(mode, own.first, own.last)}>
            Every loss <span className="pf-more-k">{fmtCount(own.sorted.lost.condors)}</span> <span aria-hidden="true">›</span>
          </Link>
        )}
      </Foot>
    </Card>
  );
}

const TRAITS_HELP: CardHelpContent = {
  title: "More common in the worst tenth",
  body: (
    <>
      <HelpSection title="The two shares">
        <p>
          How much of the worst tenth of condors had this reading at entry, beside how much of all of them did. The five with the widest gap
          are listed.
        </p>
      </HelpSection>
      <HelpSection title="Read the sessions first">
        <p>
          Condors of one session lose together, so a few bad days can put any reading of theirs on this list. The chip says how many
          sessions the worst tenth came from.
        </p>
      </HelpSection>
      <HelpSection title="Left out">
        <p>How a condor ended, since a loss always ended badly, and wing width, since a wider wing always loses more dollars.</p>
      </HelpSection>
    </>
  ),
};

/** Shown where core could not read the market's trend, on each card that would have held it. */
function TrendUnread({ splits }: { splits: MeicSplit[] }) {
  const why = splits.find((s) => s.key === "trend")?.error ?? null;
  return why === null ? null : (
    <WarnChip label="SPX trend not read" title="Left out">
      <p>{why}</p>
    </WarnChip>
  );
}

export function TraitsCard({ x, splits, arm, colour }: { x: MeicReport; splits: MeicSplit[] | null; arm: string | null; colour: string }) {
  const { worst } = x.own.sorted!;
  const traits = splits === null ? [] : traitsOf(splits, x.own.condors, worst.condors);
  return (
    <Card
      title="More common in the worst tenth"
      collapseKey="meic-report-traits"
      className="pf-cq fl-w6"
      help={TRAITS_HELP}
      warnings={
        <>
          {splits !== null && <TrendUnread splits={splits} />}
          <Whose arm={arm} colour={colour} />
          <span className="chip">{count(worst.sessions, "session")}</span>
        </>
      }
    >
      {splits === null ? (
        <CardWait rows={6} />
      ) : traits.length === 0 ? (
        <p className="ts-empty">nothing stands out: the worst tenth looks like the rest</p>
      ) : (
        <>
          <div className="mr-trait mr-head">
            <span>Share of condors</span>
            <span>Worst tenth</span>
            <span>All</span>
          </div>
          <ul className="mr-list">
            {traits.map((t) => (
              <li key={`${t.split}${t.key}`} className="mr-trait">
                <span>
                  <b>{groupWord(t.split, t.key)}</b>
                  <small>{SPLIT_NAME[t.split]}</small>
                </span>
                <b className="rc-n">{t.worst.toFixed(0)}%</b>
                <span className="rc-n">{t.all.toFixed(0)}%</span>
                <span
                  className="mr-gap"
                  role="img"
                  aria-label={`${SPLIT_NAME[t.split]} ${groupWord(t.split, t.key)}: ${t.worst.toFixed(0)}% of the worst tenth, ${t.all.toFixed(0)}% of all`}
                >
                  <i className="mr-gap-line" style={{ left: `${t.all.toFixed(1)}%`, width: `${(t.worst - t.all).toFixed(1)}%` }} />
                  <i className="mr-dot" style={{ left: `${t.all.toFixed(1)}%` }} />
                  <i className="mr-dot is-worst" style={{ left: `${t.worst.toFixed(1)}%` }} />
                </span>
              </li>
            ))}
          </ul>
          <ul className="mt-legend rc-legend">
            <li>
              <i className="mr-dot-key is-worst" />
              worst tenth
            </li>
            <li>
              <i className="mr-dot-key" />
              all condors
            </li>
          </ul>
        </>
      )}
      <Foot>
        <More to="/meic/regime">Regime cuts</More>
      </Foot>
    </Card>
  );
}

/* --- every group ----------------------------------------------------------------------- */

const GROUPS_HELP: CardHelpContent = {
  title: "Every group",
  body: (
    <>
      <HelpSection title="Split by">
        <p>
          The same condors divided one way at a time, so the groups of each split add up to all of them. The number beside a split is how
          many of its groups are clear of zero.
        </p>
      </HelpSection>
      <HelpSection title="The bar">
        <p>
          The 90% range of the net per condor, taken between sessions, since condors of one session answer to the same move. A group is
          clear when the whole range is on one side of zero. Under ten sessions there is no range.
        </p>
      </HelpSection>
      <HelpSection title="What each split reads">
        <p>
          VIX is its last close before the session, in the bands MEIC&apos;s own delta rule uses. The SPX trend is the one the days before
          the session made, so it was known at the open; it is not what SPX did that day. Dealer gamma, IV percentile and the larger of the
          two short deltas are as recorded at entry.
        </p>
      </HelpSection>
      <HelpSection title="Known after">
        <p>
          How a condor ended is not known when it is opened, so no rule can use it. It can be read here and is never suggested as a test.
        </p>
      </HelpSection>
    </>
  ),
};

function RangeCell({ c, axis, name }: { c: Parameters<typeof RangeBar>[0]["c"]; axis: number; name: string }) {
  return c.sign === "few" ? (
    <span className="mr-few">
      <span className="chip">too few sessions</span>
    </span>
  ) : (
    <RangeBar c={c} axis={axis} name={name} />
  );
}

export function GroupsCard({
  x,
  splits,
  trendWaits,
  arm,
  colour,
  everyArm,
  onEvery,
}: {
  x: MeicReport;
  splits: MeicSplit[];
  /** Core has not answered for the trend yet. */
  trendWaits: boolean;
  arm: string | null;
  colour: string;
  /** What the button that widens a small record says; null with nowhere wider to go. */
  everyArm: string | null;
  onEvery?: () => void;
}) {
  const [on, setOn] = useState<MeicSplitKey>("vix");
  const { own, needed } = x;
  const card = (body: ReactNode, foot: ReactNode) => (
    <Card
      title="Every group"
      collapseKey="meic-report-groups"
      className="lv-12 ss-card"
      help={GROUPS_HELP}
      warnings={
        <>
          <TrendUnread splits={splits} />
          <Whose arm={arm} colour={colour} />
        </>
      }
    >
      {body}
      {foot}
    </Card>
  );
  if (own.condors < needed) {
    return card(
      <>
        <div className="po-none">
          <b>
            {fmtCount(own.condors)} of {fmtCount(needed)} condors
          </b>
          <p>
            {arm === null ? "This record" : armName(arm)} needs {fmtCount(needed - own.condors)} more before its groups are compared.
          </p>
        </div>
        {everyArm !== null && (
          <button type="button" className="btn mr-open" onClick={onEvery}>
            {everyArm}
          </button>
        )}
      </>,
      null,
    );
  }
  const shown = splits.find((s) => s.key === on);
  const lines = inOrder(trendWaits ? [...splits, { key: "trend", after: false, error: null, groups: [] }] : splits).map((s) => {
    const { clear, of } = clearIn(s);
    const waits = s.key === "trend" && trendWaits;
    return {
      key: s.key,
      name: SPLIT_NAME[s.key],
      chip: s.after ? "known after" : undefined,
      value: waits ? "…" : s.error !== null ? "not read" : `${fmtCount(clear)} of ${fmtCount(of)}`,
    };
  });
  const all = { ...own, key: "all" };
  const axis = roundAxis([...(shown?.groups ?? []), all].flatMap((g) => g.range ?? []));
  const row = (name: string, g: typeof all | MeicSplit["groups"][number], total = false) => (
    <li key={g.key} className={`mr-group ${total ? "is-total" : ""}`}>
      <b>{name}</b>
      <span className="rc-n mr-ses">{fmtCount(g.sessions)}</span>
      <span className="rc-n mr-con">{fmtCount(g.condors)}</span>
      <RangeCell c={g} axis={axis} name={name} />
      <b className="rc-n">
        <Cash v={g.perCondor} />
      </b>
      <span className="rc-n mr-net">
        <Cash v={g.net} />
      </span>
    </li>
  );
  return card(
    <div className="mr-two">
      <Rail heads={["Split by", "Clear"]} lines={lines} on={on} onPick={(k) => setOn(k as MeicSplitKey)} />
      <div>
        {shown === undefined ? (
          <CardWait rows={4} />
        ) : shown.error !== null ? (
          <p className="ts-empty">
            {SPLIT_NAME[shown.key]} could not be read: {shown.error}
          </p>
        ) : (
          <>
            <div className="mr-group mr-head">
              <span>{SPLIT_NAME[shown.key]}</span>
              <span className="mr-ses">Sessions</span>
              <span className="mr-con">Condors</span>
              <span />
              <span>Net per condor</span>
              <span className="mr-net">Net</span>
            </div>
            <ul className="mr-list">
              {shown.groups.map((g) => row(groupWord(shown.key, g.key), g))}
              {row("All", all, true)}
            </ul>
            <div className="mr-group mr-axis">
              <AxisWords axis={axis} />
            </div>
            <RangeLegend />
          </>
        )}
      </div>
    </div>,
    <Foot>
      <More to="/meic/regime">Regime cuts</More>
      <More to="/meic/exits">Exits</More>
    </Foot>,
  );
}

/* --- worth testing --------------------------------------------------------------------- */

const LEADS_HELP: CardHelpContent = {
  title: "Groups clear of zero",
  body: (
    <>
      <HelpSection title="What is listed">
        <p>
          A group whose reading was known before the condor was opened, seen on at least ten sessions, with its whole 90% range on one side
          of zero. That is the performance tab&apos;s own test of an arm.
        </p>
      </HelpSection>
      <HelpSection title="By luck alone">
        <p>
          One group in ten passes a 90% test when nothing is there. The figure is a tenth of the groups tested. The splits overlap, since
          they divide the same condors, so luck tends to come in clumps.
        </p>
      </HelpSection>
      <HelpSection title="Standing">
        <p>
          The newest study in the register that tried a rule on this reading, and its result. It may have tried other values than this
          group&apos;s, so open the chip to see what each one asked. No study listed means none is matched to this split here.
        </p>
      </HelpSection>
      <HelpSection title="A lead, not a finding">
        <p>These condors suggested the rule, so they cannot also prove it. A test needs sessions this page has not read.</p>
      </HelpSection>
    </>
  ),
};

export function LeadsCard({
  splits,
  studies,
  arm,
  colour,
}: {
  /** Null while the trend is still being read: a count without it would change under the reader. */
  splits: MeicSplit[] | null;
  /** Null until the register has answered. */
  studies: MeicReportStudies | null;
  arm: string | null;
  colour: string;
}) {
  const { leads, of, byLuck } = leadsOf(splits ?? []);
  const axis = roundAxis(leads.flatMap(({ g }) => g.range ?? []));
  const standing = (split: MeicSplitKey) => {
    if (studies === null) return <span className="chip">reading</span>;
    if (studies.error !== null)
      return (
        <span className="chip" title={studies.error}>
          not read
        </span>
      );
    const s = standingOf(split, studies.studies);
    if (s === null) return <span className="chip">no study listed</span>;
    return (
      <WarnChip tone={s.tone} label={s.word} title={`Studies on ${SPLIT_NAME[split]}`}>
        <ul>
          {s.all.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      </WarnChip>
    );
  };
  return (
    <Card
      title="Groups clear of zero"
      collapseKey="meic-report-leads"
      className="lv-12 ss-card"
      help={LEADS_HELP}
      warnings={
        <>
          {splits !== null && <TrendUnread splits={splits} />}
          <Whose arm={arm} colour={colour} />
          <span className="chip">a lead, not a finding</span>
        </>
      }
    >
      {splits === null ? (
        <CardWait rows={4} />
      ) : of === 0 ? (
        <p className="ts-empty">no group has ten sessions yet</p>
      ) : (
        <>
          <Lead value={`${fmtCount(leads.length)} of ${fmtCount(of)}`} unit="groups clear of zero">
            {luckWords(byLuck)}
          </Lead>
          {leads.length > 0 && (
            <>
              <div className="mr-lead mr-head">
                <span>Group</span>
                <span className="mr-do">To test</span>
                <span className="mr-ses">Sessions</span>
                <span />
                <span>Net per condor</span>
                <span>Standing</span>
              </div>
              <ul className="mr-list">
                {leads.map(({ split, g }) => (
                  <li key={`${split}${g.key}`} className="mr-lead">
                    <span>
                      <b>{groupWord(split, g.key)}</b>
                      <small>{SPLIT_NAME[split]}</small>
                    </span>
                    <span className="mr-do">{g.sign === "up" ? "trade only then" : "skip then"}</span>
                    <span className="rc-n mr-ses">{fmtCount(g.sessions)}</span>
                    <RangeBar c={g} axis={axis} name={`${SPLIT_NAME[split]} ${groupWord(split, g.key)}`} />
                    <b className="rc-n">
                      <Cash v={g.perCondor} />
                    </b>
                    <span className="mr-stand">{standing(split)}</span>
                  </li>
                ))}
              </ul>
              <div className="mr-lead mr-axis">
                <AxisWords axis={axis} />
              </div>
              <RangeLegend />
            </>
          )}
        </>
      )}
      <Foot>
        <More to="/meic/changes">Changes</More>
        <Link className="pf-more" to="/backtest">
          Backtest <span aria-hidden="true">›</span>
        </Link>
      </Foot>
    </Card>
  );
}

/* --- the tab --------------------------------------------------------------------------- */

export function ReportBody({
  x,
  trend,
  trendError = null,
  studies,
  rules,
  arm,
  onArm,
  onPaper,
  loading = false,
}: {
  x: MeicReport;
  /** Null until core has answered for this very scope. */
  trend: MeicReportTrend | null;
  trendError?: string | null;
  studies: MeicReportStudies | null;
  rules: MeicReportRules | null;
  arm: string | null;
  onArm: ((arm: string | null) => void) | null;
  onPaper?: () => void;
  /** `x` is the last arm's answer, while the one picked loads: only the list of arms is true of both. */
  loading?: boolean;
}) {
  const { counted, retired } = countedArms(x.arms);
  // As the performance tab colors them, so an arm keeps its color between the two.
  const colours = lineColours(x.arms.map((a) => ({ arm: a.arm, apart: a.group !== null || (a.retired && retired.length > 0) })));
  const colour = arm === null ? EVERY : (colours.get(arm) ?? EVERY);
  const shared = { arm, colour };
  if (loading && onArm !== null) {
    return (
      <Section concept="stand" tag={null} question="Where did the money go?">
        <Card title="Every condor, worst to best" collapseKey="meic-report-sorted" className="lv-12 ss-card" help={SORTED_HELP}>
          <div className="mr-two">
            <ArmRail x={x} colours={colours} picked={arm} onPick={onArm} />
            <CardWait shape="chart" height="300px" />
          </div>
        </Card>
      </Section>
    );
  }
  if (loading) return <CardWait shape="page" />;
  const read: MeicSplit | null =
    trend?.split ?? (trendError === null ? null : { key: "trend", after: false, error: trendError, groups: [] });
  const enough = x.own.condors >= x.needed;
  const known = !enough ? [] : read === null ? x.splits : [...x.splits, read];
  const whole = read === null ? null : known;
  const traits = enough && x.own.sorted !== null;
  const wider =
    onArm === null
      ? onPaper === undefined
        ? null
        : { say: "Open the paper record", go: onPaper }
      : arm === null || x.pooled < x.needed
        ? null
        : { say: `Read all ${fmtCount(counted.length)} arms`, go: () => onArm(null) };
  return (
    <>
      <Section concept="stand" tag={null} question="Where did the money go?">
        <SortedCard x={x} rules={rules} colours={colours} onPick={onArm} {...shared} />
      </Section>
      {x.own.condors > 0 && (
        <>
          <Section concept="hist" tag={null} question="What do the worst losses share?">
            <LargestCard x={x} colours={colours} wide={!traits} {...shared} />
            {traits && <TraitsCard x={x} splits={whole} {...shared} />}
          </Section>
          <Section concept="edge" tag={null} question="Which condors did better or worse?">
            <GroupsCard x={x} splits={known} trendWaits={read === null} everyArm={wider?.say ?? null} onEvery={wider?.go} {...shared} />
          </Section>
        </>
      )}
      {enough && (
        <Section concept="edge" tag={null} question="Is anything worth testing?">
          <LeadsCard splits={whole} studies={studies} {...shared} />
        </Section>
      )}
    </>
  );
}

export function MeicReportTab(p: MeicHeadProps & { scope: MeicScope; onArm: (arm: string | null) => void; ready: boolean }) {
  const q = useRecord<MeicReport>("report", p.mode, p.scope, p.ready);
  const t = useRecord<MeicReportTrend>("report/trend", p.mode, p.scope, p.ready);
  const rules = useQuery<MeicReportRules>({
    queryKey: ["meic-report-rules", p.mode],
    queryFn: () => getJson<MeicReportRules>(`/api/meic/report/rules?mode=${p.mode}`),
    staleTime: 300_000,
  });
  const studies = useQuery<MeicReportStudies>({
    queryKey: ["meic-report-studies"],
    queryFn: () => getJson<MeicReportStudies>("/api/meic/report/studies"),
    // A register that could not be read is asked for again; one that was hardly moves.
    refetchInterval: (s) => (s.state.data?.error == null ? 300_000 : 60_000),
  });
  const x = q.data;
  const trend = answered(t);
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout">
      <Section concept="stand" tag={null} question="Which record is this?">
        <RecordHead
          p={p}
          stale={(q.isError && x !== undefined) || (t.isError && trend !== null)}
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
        <ReportBody
          x={x}
          trend={trend}
          trendError={t.isError && trend === null ? why(t.error) : null}
          studies={studies.data ?? (studies.isError ? { error: why(studies.error), studies: [] } : null)}
          rules={rules.data ?? null}
          arm={p.scope.profile}
          onArm={p.mode === "live" ? null : p.onArm}
          onPaper={p.mode === "live" ? () => p.onMode("paper") : undefined}
          loading={q.isPlaceholderData}
        />
      )}
    </div>
  );
}

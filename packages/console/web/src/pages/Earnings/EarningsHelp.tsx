/**
 * Earnings' help tab: the question it tests and what the studies said of it, one made-up trade start to finish, the
 * strategies and the copies beside them, the day's clock, the screen, and how a trade ends. The rules come from the
 * running settings (`/api/earnings/guide`) and the verdicts from the local register, the record and the tests' own
 * reads: none is written here.
 */
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import type { BridgedResult, EarningsChanges, EarningsGuide, EarningsRecord, StudiesBoard } from "@console/shared";
import { CardWait } from "../../components/CardWait";
import { CondorPayoff } from "../../components/CondorPayoff";
import { Card } from "../../components/DataTable";
import type { GuidePath } from "../../components/GuideLink";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { armHref } from "../../components/armpage/ModuleArmPage";
import { useEarningsChanges, useEarningsGuide, useEarningsRecord } from "../../lib/api";
import { fmtCount } from "../../lib/format";
import { inOrder } from "../../lib/earningsChanges";
import {
  EXAMPLE,
  IDLE,
  RETIRED,
  SAYS,
  WORDS,
  changeSays,
  changesFinding,
  clockRows,
  endRows,
  exampleLimits,
  foundLead,
  numberWord,
  recordFinding,
  screenRows,
  stopWords,
  studyFindings,
  tabsByGroup,
  targetWords,
  type Finding,
} from "../../lib/earningsGuide";
import { armWords, clock12, strategyWords } from "../../lib/earningsToday";
import { studyHref, useStudies } from "../Backtest/studyIndex";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Cost, Fig, Foot, More } from "../Meic/SummarySlide";
import { NR, Rows, help, shortDay } from "./EarningsParts";

/** A link into the user guide, drawn as the cards' other links are. */
function Guide({ to, children }: { to: GuidePath; children: ReactNode }) {
  return (
    <Link className="pf-more" to={to}>
      {children} <span aria-hidden="true">›</span>
    </Link>
  );
}

const Waiting = (p: { title: string; collapseKey: string }) => (
  <Card {...p} className="fl-w6 pf-cq">
    <CardWait shape="table" />
  </Card>
);

const why = (e: unknown) => (e instanceof Error ? e.message : "unknown error");
const upper = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/* --- what it tests, and what was found --------------------------------------------------- */

const TESTS_HELP = help("What it is testing", [
  ["Paper only", "Every trade is a line in a ledger. No order is placed for one."],
  [
    "The live path",
    "A loop that prices the same iron condors with the broker and writes down what each order would cost. It sends no order, on or off.",
  ],
]);

export function TestingCard({ g }: { g: EarningsGuide }) {
  const n = g.contracts;
  return (
    <Card
      title="What it is testing"
      collapseKey="earnings-help-testing"
      className="fl-w6 pf-cq"
      help={TESTS_HELP}
      warnings={
        <>
          {!g.read && (
            <WarnChip label="settings not read" title="The settings file could not be read">
              <p>Every figure a setting gives reads n/r, and the times shown are the module&apos;s own.</p>
            </WarnChip>
          )}
          <span className="chip">paper only</span>
          <span className="chip">live path: {!g.read ? "not read" : g.live ? "rehearsal only" : "off"}</span>
        </>
      }
    >
      <p className="hg-asks">Before a company reports, its options price in a big jump. Is selling that price worth the risk?</p>
      <p className="hg-how">Every trade is built from options so the most it can lose is known when it opens. All of them are on paper.</p>
      <Rows
        rows={[
          { label: "Trades it opens", value: `${upper(numberWord(g.strategies.length))} ${g.strategies.length === 1 ? "kind" : "kinds"}` },
          { label: "Held", value: "Overnight, up to a few days" },
          { label: "Size", value: n === null ? NR : n === 1 ? "One of each trade" : `Up to ${fmtCount(n)} of each trade` },
          { label: "Real orders", value: "None" },
        ]}
      />
      <Foot>
        <Guide to="/help/strategy-pages#earnings-earnings">Read the earnings guide</Guide>
        <More to="/earnings/summary">Today&apos;s trades</More>
      </Foot>
    </Card>
  );
}

const FOUND_HELP = help("What the tests have found", [
  ["The studies", "Each verdict is the one saved with the study on this machine. Press one to read it."],
  ["Paper's own record", "Still open while every trading strategy's likely range crosses zero, as the performance tab draws it."],
  ["The set-apart tests", "Each is judged once, by the rule written before it started. The changes tab counts how far along they are."],
]);

/** One read as this card needs it: what came back, else why nothing did, else still waiting. */
type Read<T> = { data: T | undefined; failed: string | null };

/** What the reads say, or null while any is still out. */
export function findings(
  studies: Read<BridgedResult<StudiesBoard>>,
  record: Read<EarningsRecord>,
  changes: Read<EarningsChanges>,
): { rows: Finding[]; studiesError: string | null } | null {
  const waiting = [studies, record, changes].some((r) => r.data === undefined && r.failed === null);
  if (waiting) return null;
  const board = studies.data?.data ?? null;
  const unread = (label: string): Finding => ({ label, word: "not read", tone: "", study: null });
  return {
    studiesError: board === null ? (studies.data?.error ?? studies.failed ?? "the studies read gave nothing") : null,
    rows: [
      ...studyFindings(board?.rows ?? []),
      record.data === undefined ? unread("Paper's own record") : recordFinding(record.data),
      changes.data === undefined ? unread("The set-apart tests now running") : changesFinding(changes.data),
    ],
  };
}

export function FoundCard({ f }: { f: ReturnType<typeof findings> }) {
  if (f === null) return <Waiting title="What the tests have found" collapseKey="earnings-help-found" />;
  const lead = foundLead(f.rows);
  const studies = f.rows.filter((r) => r.study !== null).length;
  return (
    <Card
      title="What the tests have found"
      collapseKey="earnings-help-found"
      className="fl-w6 pf-cq"
      help={FOUND_HELP}
      warnings={
        <>
          {f.studiesError !== null && (
            <WarnChip label="studies not read" title="The studies could not be read">
              <p>{f.studiesError}</p>
            </WarnChip>
          )}
          <span className="chip chip-warn">not a recommendation</span>
        </>
      }
    >
      {f.studiesError !== null ? (
        <Lead value={NR} unit="">
          the studies could not be read, so nothing is said of them here
        </Lead>
      ) : studies === 0 ? (
        <Lead value="No study here" unit="">
          no study of these rules is saved on this machine
        </Lead>
      ) : (
        <Lead value={lead.value} unit={lead.unit}>
          {lead.words}
        </Lead>
      )}
      <ul className="eg-found">
        {f.rows.map((r) => (
          <li key={r.label}>
            {r.study === null ? <span>{r.label}</span> : <Link to={studyHref(r.study)}>{r.label}</Link>}
            <span className={r.tone === "bad" ? "chip chip-warn" : r.tone === "good" ? "chip chip-ok" : "chip"}>{r.word}</span>
          </li>
        ))}
      </ul>
      <Foot>
        <More to="/backtest/studies">The studies</More>
        <More to="/earnings/performance">Performance</More>
        <More to="/earnings/changes">Changes</More>
      </Foot>
    </Card>
  );
}

/* --- one trade --------------------------------------------------------------------------- */

const ONE_HELP = help("One iron condor", [
  ["The picture", "What one is worth at expiry for each price the stock could end at, before fees. The ticker and prices are made up."],
  ["The money", "Entry is what it took in, exit what buying it back cost. Each cost has its own line, and the lines add up to the net."],
  ["Target and stop", "As the condor's settings have them now."],
]);

const cash = (v: number) => `$${Number.isInteger(v) ? String(Math.abs(v)) : Math.abs(v).toFixed(2)}`;

export function ExampleCard({ g }: { g: EarningsGuide }) {
  const e = EXAMPLE;
  const [sellPut, sellCall, buyPut, buyCall] = e.legs.map((l) => cash(l.strike));
  const { target, stop } = exampleLimits(g);
  const enter = clock12(g.clock.normal.enter?.from ?? "15:35");
  const bought = `Buying all four back costs ${cash(e.exit)}.`;
  const steps: Array<[string, string]> = [
    [
      `Wednesday, ${enter}`,
      `${e.symbol} reports after the close. It trades at $${String(e.soldAt)} and its options price a move of about ${String(e.movePct)}%. Sell the ${sellPut} put and the ${sellCall} call, buy the ${buyPut} put and the ${buyCall} call. One contract each.`,
    ],
    ["Overnight", "The report comes out. Nothing is done on the day of entry."],
    [
      `Thursday, ${clock12(g.clock.exits)}`,
      `${e.symbol} opens at $${e.opensAt.toFixed(2)}. The options that were dear before the report are now cheap.`,
    ],
    target !== null && Math.abs(e.exit) <= target
      ? ["At target", `${bought} That is within the ${cash(target)} it may cost, so it closes.`]
      : [
          "Bought back",
          `${bought}${target === null ? "" : ` The settings would hold it for ${cash(target)} or less; it is closed here to show the money.`}`,
        ],
  ];
  return (
    <Card
      title="One iron condor, start to finish"
      collapseKey="earnings-help-one"
      className="lv-12 pf-cq"
      help={ONE_HELP}
      warnings={<span className="chip">made-up ticker and prices</span>}
    >
      <div className="eg-two">
        <div>
          <Lead value={<Cash v={e.net} />} unit="net">
            after fees and slippage, on a made-up report
          </Lead>
          <dl className="mt-figs eg-figs">
            <Fig label="Best, before fees">{cash(e.shape.best)}</Fig>
            <Fig label="Worst, before fees">{cash(e.shape.worst)}</Fig>
            <Fig label="Target, buy back at">{target === null ? NR : `${cash(target)} or less`}</Fig>
            <Fig label="Stop, buy back at">{stop === null ? NR : `${cash(stop)} or more`}</Fig>
          </dl>
          <ol className="hg-steps">
            {steps.map(([step, does]) => (
              <li key={step}>
                <b>{step}</b>
                {does}
              </li>
            ))}
          </ol>
        </div>
        <CondorPayoff
          c={e.shape}
          strike={(p) => `$${String(p)}`}
          marks={[
            { at: e.soldAt, cls: "", key: "rc-dash", word: `price when sold, $${String(e.soldAt)}` },
            { at: e.opensAt, cls: "is-now", key: "eg-now", word: `next morning, $${e.opensAt.toFixed(2)}` },
          ]}
        />
      </div>
      <div className="eg-two eg-money">
        <div>
          <div className="eg-leg eg-head">
            <span>Leg</span>
            <span>Strike</span>
            <span>Entry</span>
            <span>Exit</span>
          </div>
          <ul className="eg-list">
            {e.legs.map((l) => (
              <li key={l.word} className="eg-leg">
                <span>{l.word}</span>
                <span className="ey-n muted">${l.strike}</span>
                <Cash v={l.entry} />
                <Cash v={l.exit} />
              </li>
            ))}
            <li className="eg-leg is-total">
              <b>All four legs</b>
              <span />
              <Cash v={e.entry} />
              <Cash v={e.exit} />
            </li>
          </ul>
        </div>
        <Rows
          rows={[
            { label: "Entry, the credit taken", value: <Cash v={e.entry} /> },
            { label: "Exit, bought back", value: <Cash v={e.exit} /> },
            { label: "Gross", value: <Cash v={e.gross} />, total: true },
            { label: "Fees", value: <Cost v={e.fees} /> },
            { label: "Settlement fees", value: <Cost v={e.settlement} /> },
            { label: "Slippage", value: <Cost v={e.slippage} /> },
            { label: "Net", value: <Cash v={e.net} />, total: true },
          ]}
        />
      </div>
      <Foot>
        <More to="/earnings/history">Every closed trade</More>
        <More to="/earnings/costs">Costs</More>
      </Foot>
    </Card>
  );
}

/* --- the strategies ---------------------------------------------------------------------- */

const STRATEGIES_HELP = help("The strategies", [
  ["At expiry", "Its worth against the stock's price, best at the top. The line across is zero."],
  ["Takes profit, stops", "From its own settings, as they are now. The butterfly pays to open, so the most it can lose is what it paid."],
]);

export function StrategiesCard({ g }: { g: EarningsGuide }) {
  const n = g.strategies.length;
  return (
    <Card
      title={n === 1 ? "The one strategy" : `The ${numberWord(n)} strategies`}
      collapseKey="earnings-help-strategies"
      className="lv-12 pf-cq"
      help={STRATEGIES_HELP}
      warnings={
        <span className="chip">
          {fmtCount(n)} opening, {fmtCount(g.retired.length)} retired
        </span>
      }
    >
      <div className="eg-kind eg-head">
        <span>At expiry</span>
        <span>Strategy</span>
        <span>The question it asks</span>
        <span>Takes profit at</span>
        <span>Stops at a loss of</span>
      </div>
      <ul className="eg-list">
        {g.strategies.map((s) => {
          const says = SAYS[s.strategy];
          const stop = stopWords(s);
          return (
            <li key={s.strategy} className="eg-kind">
              {says === undefined ? (
                <span />
              ) : (
                <svg viewBox="0 0 64 32" aria-hidden="true">
                  <line x1="0" x2="64" y1="17" y2="17" />
                  <polyline points={says.shape} />
                </svg>
              )}
              <Link to={armHref("earnings", `strat_test:${s.strategy}`)}>{strategyWords(s.strategy)}</Link>
              <span className="eg-what">
                <b>{says?.asks ?? "Its question is not written here yet."}</b>
                {says !== undefined && <small>{says.does}</small>}
              </span>
              <span className="eg-v" data-l="Takes profit at">
                {targetWords(s) ?? NR}
              </span>
              <span className={`eg-v ${stop === "none" ? "is-idle" : ""}`} data-l="Stops at a loss of">
                {stop ?? NR}
              </span>
            </li>
          );
        })}
      </ul>
      <Foot>
        <More to="/earnings/performance">Each one&apos;s record</More>
      </Foot>
    </Card>
  );
}

const APART_HELP = help("Set apart", [
  ["Why", "Each copies a strategy's entries and changes one thing, so any gap between the two comes from that change."],
  ["In no total", "It trades the same reports as the strategy it copies, so adding both would count each report twice."],
]);

export function ApartCard({ x, failed }: { x: EarningsChanges | undefined; failed: string | null }) {
  const error = failed ?? x?.error ?? null;
  if (x === undefined && error === null) return <Waiting title="Set apart: one rule changed" collapseKey="earnings-help-apart" />;
  const changes = inOrder(x?.changes ?? []);
  const trials = x?.trials.length ?? 0;
  return (
    <Card
      title="Set apart: one rule changed"
      collapseKey="earnings-help-apart"
      className="fl-w6 pf-cq"
      help={APART_HELP}
      warnings={
        <>
          <span className="chip">in no total</span>
          {x !== undefined && error === null && <span className="chip">judged once, at {fmtCount(x.needed)} reports</span>}
        </>
      }
    >
      {error !== null ? (
        <p className="ts-empty">the set-apart tests could not be read: {error}</p>
      ) : changes.length + trials === 0 ? (
        <p className="ts-empty">none yet</p>
      ) : (
        <ul className="eg-list eg-aside">
          {changes.map((c) => (
            <li key={c.arm}>
              <span className="eg-what">
                <b>{armWords(c.arm)}</b>
                <small>{changeSays(c)}</small>
              </span>
              <span className="eg-state">
                <span className="chip">set apart</span>
                <small>
                  copies {strategyWords(c.strategy).toLowerCase()}, from {shortDay(c.start)}
                </small>
              </span>
            </li>
          ))}
          {trials > 0 && (
            <li>
              <span className="eg-what">
                <b>{trials === 1 ? "One ended trial" : `${fmtCount(trials)} ended trials`}</b>
                <small>Earlier one-rule copies, such as no first-morning close.</small>
              </span>
              <span className="eg-state">
                <span className="chip">ended</span>
                <small>no new trades</small>
              </span>
            </li>
          )}
        </ul>
      )}
      <Foot>
        <More to="/earnings/changes">How they compare</More>
      </Foot>
    </Card>
  );
}

export function RetiredCard({ g }: { g: EarningsGuide }) {
  return (
    <Card
      title="Retired: opens nothing new"
      collapseKey="earnings-help-retired"
      className="fl-w6 pf-cq"
      help={help("Retired", [["Its closed trades", "Still in the ledger, on the history and performance tabs, and in every total."]])}
      warnings={<span className="chip">{fmtCount(g.retired.length)}</span>}
    >
      <ul className="eg-list eg-aside">
        {g.retired.map((r) => (
          <li key={r.strategy}>
            <span className="eg-what">
              <b>{strategyWords(r.strategy)}</b>
              <small>{RETIRED[r.strategy]?.was}</small>
              <small className="eg-why">{RETIRED[r.strategy]?.why}</small>
            </span>
            <span className="eg-state">
              <span className="chip">retired</span>
              <small>from {shortDay(r.from)}</small>
            </span>
          </li>
        ))}
      </ul>
      <Foot>
        <More to="/earnings/performance">Their records</More>
      </Foot>
    </Card>
  );
}

/* --- when, which names, and how it ends --------------------------------------------------- */

const OwnRules = ({ g }: { g: EarningsGuide }) =>
  g.ownRules ? (
    <WarnChip label="a strategy has its own" title="Not the same for every strategy">
      <p>The settings give at least one strategy a closing rule or time of its own. This card shows the ones they share.</p>
    </WarnChip>
  ) : null;

const CLOCK_HELP = help("The day's clock", [
  ["Half day", "The market closes three hours early. Nothing new opens, and the closing times come three hours sooner."],
  ["Settings", "The first pass, the entry scan, the first exit and the expiry close are settings, shown as they are now."],
]);

export function ClockCard({ g }: { g: EarningsGuide }) {
  return (
    <Card
      title="The day's clock, Eastern time"
      collapseKey="earnings-help-clock"
      className="fl-w6 pf-cq"
      help={CLOCK_HELP}
      warnings={
        <>
          <OwnRules g={g} />
          <span className="chip">checks every minute</span>
        </>
      }
    >
      <div className="eg-time eg-head">
        <span />
        <span>Normal day</span>
        <span>Half day</span>
      </div>
      <ul className="eg-list">
        {clockRows(g).map((r) => (
          <li key={r.name} className="eg-time">
            <span className="eg-what is-plain">
              {r.name}
              {r.note !== null && <small>{r.note}</small>}
            </span>
            <span className="ey-n">{r.normal}</span>
            <span className={`ey-n ${r.half === r.normal || r.half === "none" ? "is-idle" : ""}`}>{r.half}</span>
          </li>
        ))}
      </ul>
      <Foot>
        <More to="/earnings/summary">Today&apos;s clock</More>
      </Foot>
    </Card>
  );
}

const SCREEN_HELP = help("Which names it takes", [
  ["Every test", "A name must pass each one for a strategy to open on it. The four can answer differently for the same name."],
  [
    "The figures",
    "From the running settings, and only the tests they have switched on. Where the strategies do not share a figure, it says so.",
  ],
]);

export function ScreenCard({ g }: { g: EarningsGuide }) {
  return (
    <Card
      title="Which names it takes"
      collapseKey="earnings-help-screen"
      className="fl-w6 pf-cq"
      help={SCREEN_HELP}
      warnings={<span className="chip">each strategy screens for itself</span>}
    >
      <dl className="hg-words">
        {screenRows(g).map(([what, needs]) => (
          <div key={what}>
            <dt>{what}</dt>
            <dd>{needs ?? NR}</dd>
          </div>
        ))}
      </dl>
      <Foot>
        <More to="/earnings/screening">Screening</More>
      </Foot>
    </Card>
  );
}

const ENDS_HELP = help("How a trade ends", [
  ["The order", "Each check tries the rules from the top and stops at the first that applies."],
  ["Set-apart copies", "The two with an added exit follow every rule here first, then their own."],
  ["Condor, fly, spread", "The three that take a credit when they open."],
]);

export function EndsCard({ g }: { g: EarningsGuide }) {
  const cell = (v: string | null, label: string) => (
    <span className={`eg-v ${v !== null && IDLE.has(v) ? "is-idle" : ""}`} data-l={label}>
      {v ?? NR}
    </span>
  );
  return (
    <Card
      title="How a trade ends"
      collapseKey="earnings-help-ends"
      className="lv-12 pf-cq"
      help={ENDS_HELP}
      warnings={
        <>
          <OwnRules g={g} />
          <span className="chip">targets and stops are settings</span>
        </>
      }
    >
      <div className="eg-end eg-head">
        <span />
        <span>Rule, first that applies</span>
        <span>Condor, fly, spread</span>
        <span>Butterfly</span>
      </div>
      <ol className="eg-list">
        {endRows(g).map((r) => (
          <li key={r.name} className="eg-end">
            <i className={r.n === null ? "is-also" : undefined}>{r.n}</i>
            <span className="eg-what">
              <b>{r.name}</b>
              <small>{r.says}</small>
            </span>
            {cell(r.credit, "Condor, fly, spread")}
            {cell(r.pays, "Butterfly")}
          </li>
        ))}
      </ol>
      <Foot>
        <More to="/earnings/decisions">What the loop decided</More>
      </Foot>
    </Card>
  );
}

/* --- where to look, and the words --------------------------------------------------------- */

export function TabsCard() {
  return (
    <Card
      title="Every tab, by the question it answers"
      collapseKey="earnings-help-tabs"
      className="lv-12 pf-cq"
      help={help("Every tab", [
        ["Simple and detail", "The simple view keeps the tabs read most days in the menu. Every tab opens from here in either view."],
      ])}
    >
      <div className="hg-tabs eg-tabs">
        {tabsByGroup().map((t) => (
          <section key={t.group}>
            <h4>{t.group}</h4>
            <ul>
              {t.tabs.map((s) => (
                <li key={s.id}>
                  <Link to={`/earnings/${s.id}`}>
                    <b>{s.label}</b>
                    {s.answers}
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
    <Card title="Words used here" collapseKey="earnings-help-words" className="lv-12 pf-cq">
      <dl className="hg-words eg-words">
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

/* --- the page ----------------------------------------------------------------------------- */

export function HelpBody({
  g,
  failed,
  found,
  changes,
}: {
  g: EarningsGuide | undefined;
  failed: string | null;
  found: ReturnType<typeof findings>;
  changes: Read<EarningsChanges>;
}) {
  const waiting = failed === null ? <CardWait shape="table" /> : <p className="ts-empty">the rules could not be read: {failed}</p>;
  return (
    <>
      <Section concept="stand" tag={null} question="What is it testing, and what has it found?">
        {g === undefined ? waiting : <TestingCard g={g} />}
        <FoundCard f={found} />
      </Section>
      {g !== undefined && (
        <>
          <Section concept="stand" tag={null} question="What does one trade look like?">
            <ExampleCard g={g} />
          </Section>
          <Section concept="income" tag={null} question="What does each strategy ask?">
            <StrategiesCard g={g} />
          </Section>
          <Section concept="income" tag={null} question="What else runs, and what stopped?">
            <ApartCard x={changes.data} failed={changes.failed} />
            <RetiredCard g={g} />
          </Section>
          <Section concept="income" tag={null} question="When does it act, and on which names?">
            <ClockCard g={g} />
            <ScreenCard g={g} />
          </Section>
          <Section concept="risk" tag={null} question="How does a trade end?">
            <EndsCard g={g} />
          </Section>
        </>
      )}
      <Section concept="income" tag={null} question="Where do I look, and what do the words mean?">
        <TabsCard />
        <WordsCard />
      </Section>
    </>
  );
}

const readOf = <T,>(q: { data: T | undefined; isError: boolean; error: unknown }): Read<T> => ({
  data: q.data,
  failed: q.data === undefined && q.isError ? why(q.error) : null,
});

export function EarningsHelp() {
  const guide = useEarningsGuide();
  const studies = useStudies();
  const record = useEarningsRecord({ era: null, flagged: false });
  const changes = readOf(useEarningsChanges());
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">
      <HelpBody g={guide.data} failed={readOf(guide).failed} found={findings(readOf(studies), readOf(record), changes)} changes={changes} />
    </div>
  );
}

/**
 * Earnings' changes tab: whether any change is ready to judge, what the one pressed changes and whether it
 * helped, which trades made the difference, and the trials that ended. Every arm under test is always
 * listed, since the list is where one is picked. Paper only (`/api/earnings/changes`).
 */
import { useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { EARNINGS_PAIRS_SHOWN, type EarningsChange, type EarningsChanges as Changes, type EarningsPair } from "@console/shared";
import { useEarningsChanges } from "../../lib/api";
import { fmtCount, plural } from "../../lib/format";
import {
  axisFor,
  didWords,
  inOrder,
  judged,
  leadWords,
  ruleRows,
  ruleName,
  sameWords,
  saysOf,
  stateOf,
  strategyOf,
  trialWords,
} from "../../lib/earningsChanges";
import { armWords, reasonWords, strategyWords } from "../../lib/earningsToday";
import { CardWait } from "../../components/CardWait";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { fmtUsd } from "../../components/summary/kit";
import { Lead } from "../Live/PortfolioCards";
import { toneChip } from "../Meic/MeicChanges";
import { AxisWords } from "../Meic/MeicRecord";
import { Cash, Foot, More, Pick, ZeroBar } from "../Meic/SummarySlide";
import { Legend, NR, Rows, help, shortDay, whole } from "./EarningsParts";

const NONE = <span className="muted">–</span>;
const History = ({ c }: { c: EarningsChange }) => <More to={`/earnings/history?strategy=${c.strategy}`}>Closed trades</More>;

/* --- every change ---------------------------------------------------------------------- */

const EVERY_HELP = help("What is under test", [
  [
    "A change",
    "A copy of a strategy that enters beside it with one rule different: a filter leaves some names out, an exit closes some trades sooner. Both are paper, and the copies are in no total.",
  ],
  [
    "Difference",
    "The copy's net less the original's, after every cost, over the pairs where both have closed. A trade a filter left out counts at $0 for the copy. A pair still open, and a trade that has no copy, are left out.",
  ],
  [
    "90% range",
    "Where the difference could land if the same kind of reports came again. It stays gray until a change is judged, because a few reports can point either way.",
  ],
  [
    "Passed",
    "Two tests, both read from the needed reports on, and again as each later one closes: the trades it changed did better, and so did net on each $100 at risk. Neither asks the range to clear zero, so a change can pass while its range still holds zero. A pass proposes the change and makes none.",
  ],
]);

function RangeBar({ c, axis }: { c: EarningsChange; axis: number }) {
  if (c.interval === null || c.difference === null)
    return (
      <span className="cg-few">
        <span className="chip">{c.difference === null ? "no closed pair" : "one report, no range"}</span>
      </span>
    );
  const [lo, hi] = c.interval;
  const at = (v: number) => ((Math.max(-axis, Math.min(axis, v)) + axis) / (2 * axis)) * 100;
  const said = `${armWords(c.arm)}: difference ${fmtUsd(c.difference)}, 90% range ${fmtUsd(lo)} to ${fmtUsd(hi)}`;
  const tone = !judged(c) ? "" : lo > 0 ? "is-worthless" : hi < 0 ? "is-stopped" : "";
  return (
    <span className="rg-line rc-line" role="img" aria-label={said} title={said}>
      <i className="rg-zero" />
      <i
        className={`rg-range ${tone}`}
        style={{ left: `${((at(lo) + at(hi)) / 2).toFixed(2)}%`, width: `${Math.max(0.6, at(hi) - at(lo)).toFixed(2)}%` }}
      />
      <i className="rg-mark" style={{ left: `${at(c.difference).toFixed(2)}%` }} />
    </span>
  );
}

export function EveryCard({ x, picked, onPick }: { x: Changes; picked: string | null; onPick: (arm: string) => void }) {
  const axis = axisFor(x.changes);
  const drawn = x.changes.some((c) => c.interval !== null);
  const starts = [...new Set(x.changes.map((c) => c.start))];
  return (
    <Card
      title="Every change under test"
      collapseKey="earnings-changes-every"
      className="lv-12 ss-card"
      help={EVERY_HELP}
      warnings={
        <>
          {starts.length === 1 && <span className="chip">counting since {shortDay(starts[0]!)}</span>}
          <span className="chip">set apart from totals</span>
        </>
      }
    >
      {x.changes.length === 0 ? (
        <p className="ts-empty">{x.error ?? "nothing is under test"}</p>
      ) : (
        <>
          <Lead value={`${fmtCount(x.changes.filter(judged).length)} of ${fmtCount(x.changes.length)}`} unit="ready to judge">
            {leadWords(x)}
          </Lead>
          <div className="cg-row ec-row cg-head">
            <span>Change</span>
            <span>Trades it changed</span>
            <span>Difference, 90% range</span>
            <span>All pairs</span>
            <span>Reports seen</span>
            <span />
          </div>
          <ul className="cg-list">
            {inOrder(x.changes).map((c) => {
              const { word, tone } = stateOf(c);
              return (
                <li key={c.arm}>
                  <button type="button" className="cg-row ec-row" aria-pressed={c.arm === picked} onClick={() => onPick(c.arm)}>
                    <span className="cg-what is-plain">
                      <b>{armWords(c.arm)}</b>
                      <small>{saysOf(c)}</small>
                    </span>
                    <span className="ec-did">
                      <span>
                        {c.changed.pairs === 0 ? "none" : <b>{fmtCount(c.changed.pairs)}</b>} {didWords(c)}
                      </span>
                      {c.changed.pairs > 0 && (
                        <b>
                          <Cash v={c.changed.difference} />
                        </b>
                      )}
                      {c.noCopy > 0 && <small>{fmtCount(c.noCopy)} with no copy</small>}
                      {c.openPairs > 0 && <small>{fmtCount(c.openPairs)} still open</small>}
                    </span>
                    <RangeBar c={c} axis={axis} />
                    <span className="ec-all">
                      <b>{c.difference === null ? NONE : <Cash v={c.difference} />}</b>
                      <small>{plural(c.pairs.length, "pair")}</small>
                    </span>
                    <span className="ec-seen">
                      <span className="cg-bar" role="img" aria-label={`${c.reports} of ${x.needed} reports`}>
                        <i
                          className={judged(c) ? "is-done" : undefined}
                          style={{ width: `${Math.min(100, (c.reports / Math.max(1, x.needed)) * 100).toFixed(0)}%` }}
                        />
                      </span>
                      <span aria-hidden="true">
                        <b>{fmtCount(c.reports)}</b> of {fmtCount(x.needed)}
                      </span>
                    </span>
                    <span className="cg-word">
                      <span className={toneChip(tone)}>{word}</span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
          {drawn && (
            <>
              <div className="cg-row ec-row cg-scale">
                <AxisWords axis={axis} />
              </div>
              <Legend
                items={[
                  ["is-worthless", "better"],
                  ["is-stopped", "worse"],
                  ["rg-gray", "too soon, or the range holds zero"],
                ]}
              />
            </>
          )}
        </>
      )}
      <Foot>
        <More to="/earnings/performance">Performance</More>
        <More to="/earnings/positions">Every position</More>
      </Foot>
    </Card>
  );
}

/* --- the one picked -------------------------------------------------------------------- */

const ONE_HELP = help("One change", [
  [
    "Two parts",
    "The trades its rule changed, and the rest. On the rest that rule did not act. The two can still close at other moments, or for other reasons, so what is left there is timing, not the rule.",
  ],
  [
    "Net on each $100 at risk",
    "What each side netted against the most its trades could lose. It keeps a copy that only trades less from looking better. For a filter it is read over every closed trade on each side, so a trade with no copy counts here though it is in no pair.",
  ],
  [
    "The rules",
    "The strategy's exits are read from the settings as they are now. The breakeven rule turns on at half the profit target set, and a hold rule and the filters are fixed in code.",
  ],
]);

function Test({
  words,
  small,
  passed,
  c,
  needed,
}: {
  words: string;
  small: ReactNode;
  passed: boolean | null;
  c: EarningsChange;
  needed: number;
}) {
  return (
    <li>
      <span>
        <b>{words}</b>
        <small>{small}</small>
      </span>
      {judged(c) ? (
        <span className={toneChip(passed === true ? "ok" : "bad")}>{passed === true ? "yes" : "no"}</span>
      ) : (
        <span className="chip">judged at {needed}</span>
      )}
    </li>
  );
}

export function OneCard({ c, needed }: { c: EarningsChange; needed: number }) {
  const s = strategyOf(c);
  const did = didWords(c);
  const n = c.changed.pairs;
  const { word, tone } = stateOf(c);
  const rules = ruleRows(c);
  const added = rules.filter((r) => r.differs).length;
  const per = (v: number | null) => (v === null ? NR : <Cash v={v} />);
  return (
    <Card
      title={armWords(c.arm)}
      collapseKey="earnings-changes-one"
      className="lv-12 ss-card"
      help={ONE_HELP}
      warnings={
        <>
          <span className="chip">
            {c.kind === "filter" ? (c.strategy === "iron_condor" ? "two filters" : "one filter") : plural(added, "rule") + " added"}
          </span>
          <span className={toneChip(tone)}>{word}</span>
        </>
      }
    >
      <div className="ec-two">
        <div>
          {c.difference === null ? (
            <Lead value="None" unit="closed yet">
              no {s} entered since {shortDay(c.start)} has closed on both sides
            </Lead>
          ) : (
            <>
              <Lead value={<Cash v={c.difference} />} unit="difference">
                the copy netted {c.difference === 0 ? "the same as" : c.difference > 0 ? "more than" : "less than"} the {s} alone, over{" "}
                {plural(c.pairs.length, "closed pair")}
              </Lead>
              <Rows
                rows={[
                  { label: `Trades it ${did} (${fmtCount(n)})`, value: <Cash v={c.changed.difference} /> },
                  { label: `Trades ${sameWords(c)} (${fmtCount(c.same.pairs)})`, value: <Cash v={c.same.difference} /> },
                  { label: `All closed pairs (${fmtCount(c.pairs.length)})`, value: <Cash v={c.difference} />, total: true },
                  { label: "90% range", value: c.interval === null ? NONE : `${whole(c.interval[0])} to ${whole(c.interval[1])}` },
                  { label: "Trades with no copy", value: fmtCount(c.noCopy) },
                ]}
              />
            </>
          )}
        </div>
        <div>
          <div className="ec-both">
            <span>Both must be true, at {fmtCount(needed)} reports</span>
            <b>{fmtCount(c.reports)} seen</b>
          </div>
          <ul className="ec-tests">
            <Test
              c={c}
              needed={needed}
              passed={c.tests.effect}
              words={c.kind === "filter" ? `The trades it ${did} lost money` : `The trades it ${did} netted more`}
              small={
                n === 0 ? (
                  "it has changed none yet"
                ) : c.kind === "filter" ? (
                  <>
                    the {s} netted <Cash v={c.originals} /> on {n === 1 ? "it" : `all ${fmtCount(n)}`}
                  </>
                ) : (
                  <>
                    <Cash v={c.changed.difference} /> against {n === 1 ? "its original" : `their ${fmtCount(n)} originals`}
                  </>
                )
              }
            />
            <Test
              c={c}
              needed={needed}
              passed={c.tests.return}
              words={`Net on each $100 at risk beats the ${s}'s`}
              small={
                <>
                  {per(c.perHundred.copy)} here, {per(c.perHundred.original)} for the {s}
                </>
              }
            />
          </ul>
        </div>
      </div>
      <div className="cg-settings">
        <div className="cg-set ec-rule cg-head">
          <span>Rule</span>
          <span>{strategyWords(c.strategy)}</span>
          <span>{armWords(c.arm)}</span>
        </div>
        <ul className="cg-list">
          {rules.map((r) => (
            <li key={r.label} className="cg-set ec-rule">
              <b>{r.label}</b>
              <span>{r.original ?? NR}</span>
              {r.differs ? <strong>{r.copy}</strong> : <span>{r.copy}</span>}
            </li>
          ))}
        </ul>
      </div>
      <Foot>
        <More to="/earnings/guide">Exits and rules</More>
        <History c={c} />
      </Foot>
    </Card>
  );
}

/* --- its pairs -------------------------------------------------------------------------- */

const PAIRS_HELP = help("Which trades made the difference", [
  ["A pair", "The strategy's own trade and the copy's, on the same name and night. Each side is net after every cost, with why it closed."],
  ["Left out", "A filter's copy never entered, so it has $0 and the difference is what the original made or lost, turned round."],
  ["The rows add up", "The listed pairs, the rest it changed, and the ones its rule did not act on make the total above."],
]);

function PairRow({ p, max }: { p: EarningsPair; max: number }) {
  const side = (cls: string, words: string, v: number | null) => (
    <span className={`ec-side ${cls}`}>
      <small>{words}</small>
      <b>
        <Cash v={v} />
      </b>
    </span>
  );
  return (
    <li className="ec-pair">
      <span className="ec-name">
        <b>{p.symbol}</b>
        <small>{shortDay(p.session)}</small>
      </span>
      {side("is-original", reasonWords(p.original.reason), p.original.net)}
      {p.copy === null ? side("is-copy", "not entered", 0) : side("is-copy", reasonWords(p.copy.reason), p.copy.net)}
      <ZeroBar v={p.difference} max={max} />
      <b className="ec-diff">
        <Cash v={p.difference} />
      </b>
    </li>
  );
}

const VIEWS = ["changed", "all"] as const;

export function PairsCard({ c }: { c: EarningsChange }) {
  const [view, setView] = useState<(typeof VIEWS)[number]>("changed");
  const [full, setFull] = useState(false);
  const changed = c.pairs.filter((p) => p.changed);
  const listed = view === "all" ? c.pairs : full ? changed : changed.slice(0, EARNINGS_PAIRS_SHOWN);
  const max = Math.max(1, ...c.pairs.map((p) => Math.abs(p.difference)));
  const more = view === "changed" && !full && c.rest.pairs > 0;
  return (
    <Card
      title={view === "all" ? "Every closed pair" : `Trades it ${didWords(c)}`}
      collapseKey="earnings-changes-pairs"
      className="lv-12 ss-card"
      help={PAIRS_HELP}
      controls={<Pick label="pairs shown" options={VIEWS} value={view} onPick={setView} />}
      warnings={<span className="chip">net after every cost</span>}
    >
      {c.pairs.length === 0 ? (
        <p className="ts-empty">no pair has closed on both sides yet</p>
      ) : (
        <>
          <div className="ec-pair cg-head">
            <span>Report</span>
            <span>{strategyWords(c.strategy)}</span>
            <span>{c.kind === "filter" ? "The filtered copy" : "With the extra rule"}</span>
            <span />
            <span className="ec-diff">Difference</span>
          </div>
          <ul className="cg-list">
            {listed.map((p) => (
              <PairRow key={p.original.orderId} p={p} max={max} />
            ))}
            {more && (
              <li className="ec-pair is-sum">
                <button type="button" className="link-button" onClick={() => setFull(true)}>
                  {fmtCount(c.rest.pairs)} more it changed ›
                </button>
                <b className="ec-diff">
                  <Cash v={c.rest.difference} />
                </b>
              </li>
            )}
            {view === "changed" && c.same.pairs > 0 && (
              <li className="ec-pair is-sum">
                <span>
                  {plural(c.same.pairs, "pair")} {sameWords(c)}
                </span>
                <b className="ec-diff">
                  <Cash v={c.same.difference} />
                </b>
              </li>
            )}
            <li className="ec-pair is-sum is-total">
              <b>All {plural(c.pairs.length, "closed pair")}</b>
              <b className="ec-diff">
                <Cash v={c.difference} />
              </b>
            </li>
          </ul>
        </>
      )}
      <Foot>
        <History c={c} />
      </Foot>
    </Card>
  );
}

/* --- what ended ------------------------------------------------------------------------- */

const TRIALS_HELP = help("Ended trials", [
  [
    "What they were",
    "Copies that ran with one setting changed, for a few weeks each. They ended without the paired test above, so only their own net is shown.",
  ],
  ["In no total", "They repeat trades the strategies made, so no other page adds them in."],
]);

export function TrialsCard({ x }: { x: Changes }) {
  return (
    <Card
      title="Ended trials"
      collapseKey="earnings-changes-trials"
      className="lv-12 ss-card"
      help={TRIALS_HELP}
      warnings={
        <>
          <span className="chip">not compared pair by pair</span>
          <span className="chip">set apart</span>
        </>
      }
    >
      {x.trials.length === 0 ? (
        <p className="ts-empty">no trial has ended</p>
      ) : (
        <>
          <div className="ec-trial cg-head">
            <span>Trial</span>
            <span>Strategy</span>
            <span>Trades</span>
            <span>Own net</span>
          </div>
          <ul className="cg-list">
            {x.trials.map((t) => (
              <li key={t.arm} className="ec-trial">
                <span className="cg-what is-plain">
                  <b>{trialWords(t)}</b>
                  <small>
                    {shortDay(t.first)} to {shortDay(t.last)}
                  </small>
                </span>
                <span className="cg-against">
                  {strategyWords(t.strategy)} {t.retired && <span className="chip">retired</span>}
                </span>
                <span>{fmtCount(t.trades)}</span>
                <b>
                  <Cash v={t.net} />
                </b>
              </li>
            ))}
          </ul>
        </>
      )}
      <Foot>
        <More to="/earnings/history">Closed trades</More>
      </Foot>
    </Card>
  );
}

export function EarningsChanges() {
  const q = useEarningsChanges();
  const x = q.data;
  const [params, setParams] = useSearchParams();
  if (x === undefined)
    return q.isError ? (
      <p className="ts-empty">the read failed: {q.error instanceof Error ? q.error.message : "unknown error"}</p>
    ) : (
      <CardWait shape="page" />
    );
  const order = inOrder(x.changes);
  const c = order.find((o) => o.arm === params.get("change")) ?? order[0] ?? null;
  const pick = (arm: string) => {
    const next = new URLSearchParams(params);
    next.set("change", arm);
    setParams(next, { replace: true });
  };
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">
      <Section concept="hist" tag={null} question="Is any change ready to judge?">
        <EveryCard x={x} picked={c?.arm ?? null} onPick={pick} />
      </Section>
      {c !== null && (
        <>
          <Section
            concept="hist"
            tag={null}
            question={`What does ${ruleName(c)} change, and ${judged(c) ? "did it help" : "has it helped so far"}?`}
          >
            <OneCard c={c} needed={x.needed} />
          </Section>
          <Section concept="hist" tag={null} question="Which trades made the difference?">
            <PairsCard key={c.arm} c={c} />
          </Section>
        </>
      )}
      <Section concept="hist" tag={null} question="What was tried before?">
        <TrialsCard x={x} />
      </Section>
    </div>
  );
}

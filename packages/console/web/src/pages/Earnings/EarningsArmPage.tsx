/**
 * One earnings arm's own page (`/earnings/arm/<name>`): its record, whether that is an edge, how its trades went
 * before they closed, what was known before them, and what it holds. An arm that copies a strategy to test one
 * change leads with how the two compare; a trial that ended keeps its record. What another tab shows in full is
 * a link here. Everything is the paper ledger's (`/api/earnings/arm/:name`, `/api/earnings/changes`).
 */
import { useMemo, useState, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import type {
  EarningsArm,
  EarningsChange,
  EarningsChanges,
  EarningsScreening,
  EarningsSwing,
  EarningsThird,
  SessionDay,
} from "@console/shared";
import { armHref } from "../../components/armpage/ModuleArmPage";
import { CardWait } from "../../components/CardWait";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { fmtUsd, fmtUsdPlain } from "../../components/summary/kit";
import { etToday } from "../../components/table/DateRange";
import { useEarningsArm, useEarningsChanges, useEarningsScreening, useMarketHolidays } from "../../lib/api";
import { WEEKS, READING_WORDS, armWeeks, askWords, eachWords, splitReadings, swingPlot, targetWords } from "../../lib/earningsArm";
import { inOrder, judged, ruleRows, saysOf, stateOf } from "../../lib/earningsChanges";
import { loopWords, sessionWords } from "../../lib/earningsPositions";
import { FEW, SIDE_WORDS, changeWords, endsOf, sideOf } from "../../lib/earningsRecord";
import { armWords, costShare, reasonWords, strategyWords } from "../../lib/earningsToday";
import { fmtCount, plural } from "../../lib/format";
import { roundAxis } from "../../lib/meicRecord";
import { Lead } from "../Live/PortfolioCards";
import { PathChart } from "../Meic/MeicRecord";
import { DayCell, Two, addDays } from "../Meic/MeicSessions";
import { Cash, Cost, Foot, IntegrityChip, More } from "../Meic/SummarySlide";
import { Legend, NR, Rows, help, shortDay, signedPct, stamp, whole } from "./EarningsParts";

export interface EarningsArmPageProps {
  name: string;
  era: string | null;
  pickers?: ReactNode;
  integrity?: ReactNode;
  integrityAttention?: boolean;
}

const NONE = <span className="muted">–</span>;
const count = (n: number, one: string) => `${one}${n === 1 ? "" : "s"}`;
const Name = ({ x }: { x: EarningsArm }) => <span className="chip">{armWords(x.arm)}</span>;
const history = (x: EarningsArm, more = "") => `/earnings/history?strategy=${x.strategy}${more}`;
/** Which trades a card reads, where some are flagged. */
const FlaggedToo = ({ x }: { x: EarningsArm }) =>
  (x.record?.flagged ?? 0) > 0 ? <span className="chip">every trade, flagged too</span> : null;
const FlaggedAsked = ({ x }: { x: EarningsArm }) =>
  (x.record?.flagged ?? 0) > 0 ? <span className="chip">{x.flagged.counted ? "flagged counted" : "flagged left out"}</span> : null;

/* --- the head card --------------------------------------------------------------------- */

const HEAD_HELP = help("Which record this is", [
  ["One arm", "An arm is one version of a strategy. The first picker opens another arm's page."],
  ["The era", "It narrows every closed trade on the page. A test counts from its own first session, whatever era is picked."],
  [
    "Set apart",
    "An arm that copies a strategy with one rule changed repeats trades already made, so it is in no total. Its page says how the two compare.",
  ],
]);

function Head({ p, x, tests }: { p: EarningsArmPageProps; x: EarningsArm | undefined; tests: EarningsChanges | undefined }) {
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const names = [...new Set([...(x?.arms ?? []), ...(tests?.changes ?? []).map((c) => c.arm), p.name])];
  return (
    <Card
      title="Earnings"
      collapseKey="earnings-arm-head"
      className="is-head lv-12 mt-head"
      help={HEAD_HELP}
      warnings={
        <>
          {x !== undefined && x.group !== null && <span className="chip">set apart, in no total</span>}
          {x?.group === null && x.retired && (
            <span className="chip">
              retired{x.record === null || x.record.retiredOn === null ? "" : ` ${shortDay(x.record.retiredOn)}`}, opens nothing new
            </span>
          )}
          <IntegrityChip p={p} open={open} onToggle={() => setOpen((v) => !v)} />
        </>
      }
    >
      <div className="mt-pickers">
        <select
          className="chip review-session-select"
          aria-label="arm"
          value={p.name}
          onChange={(e) => {
            const qs = params.toString();
            navigate(`${armHref("earnings", e.target.value)}${qs === "" ? "" : `?${qs}`}`);
          }}
        >
          {names.map((n) => (
            <option key={n} value={n}>
              {armWords(n)}
            </option>
          ))}
        </select>
        {p.pickers}
      </div>
      {open ? <div className="mt-integrity-body">{p.integrity}</div> : null}
    </Card>
  );
}

/* --- its record ------------------------------------------------------------------------ */

const RECORD_HELP = help("Its record", [
  [
    "The money",
    "Every closed trade of the era, each cost on its own line. The rows add up to the net. What open trades are worth is in Held now.",
  ],
  [
    "The two charts",
    "The first adds up the net of each session with a close. The one under it is how far that total sat below its highest point so far.",
  ],
  [
    "A rule changed",
    "A dashed line is the first close after a change to how trades are made or closed. The two sides of one are not the same strategy.",
  ],
]);

export function RecordCard({ x }: { x: EarningsArm }) {
  const a = x.record!;
  const m = a.money;
  return (
    <Card
      title="Its record"
      collapseKey="earnings-arm-record"
      className="lv-12 ss-card"
      help={RECORD_HELP}
      warnings={
        <>
          <Name x={x} />
          <span className="chip">{x.since === null ? "all history" : `since ${shortDay(x.since)}`}</span>
          <span className="chip" title="The line moves only when a trade closes. What open trades are worth between sessions is not in it.">
            closed trades only
          </span>
          <FlaggedToo x={x} />
          {m.trades < FEW && <span className="chip">under {FEW} trades</span>}
        </>
      }
    >
      <div className="ea-record">
        <div>
          <Lead value={<Cash v={m.net} />} unit="net">
            {plural(m.trades, "trade")} closed, after every cost
          </Lead>
          <Rows
            rows={[
              { label: "Gross", value: <Cash v={m.gross} /> },
              { label: "Fees", value: <Cost v={m.fees} /> },
              { label: "Settlement fees", value: <Cost v={m.settlement} /> },
              { label: "Slippage", value: <Cost v={m.slippage} /> },
              { label: "Net", value: <Cash v={m.net} />, total: true },
            ]}
          />
          <Rows
            rows={[
              { label: "Trades that made money", value: `${((m.wins / m.trades) * 100).toFixed(0)}%` },
              { label: "Net per trade", value: <Cash v={a.perTrade} /> },
              { label: "Furthest below its high", value: a.furthest === 0 ? "never below" : <Cash v={a.furthest} /> },
              { label: "Below its high now", value: a.belowNow === 0 ? "at its high" : <Cash v={a.belowNow} /> },
            ]}
          />
        </div>
        <div className="ek-path">
          {a.days.length < 2 ? (
            <div className="po-none">
              <b>{plural(m.trades, "trade")} closed, on 1 session</b>
              <p>A running line needs a second session with a close.</p>
            </div>
          ) : (
            <PathChart path={a.days} changes={x.changes.map((c) => ({ ...c, key: changeWords(c.key) }))} colour="var(--accent-text)" />
          )}
        </div>
      </div>
      <Foot>
        <More to={`/earnings/performance?on=${encodeURIComponent(x.arm)}`}>Performance</More>
        {x.group === null && <More to={history(x)}>Every closed trade</More>}
      </Foot>
    </Card>
  );
}

/* --- edge or luck ---------------------------------------------------------------------- */

const SHARE_HELP = help("Net as a share of the money at risk", [
  ["The mark", "Net after every cost, over the most each trade could lose, added up."],
  [
    "The bar",
    "The 90% range of that share, drawn again and again from the reports. It takes color only when the whole of it is on one side of zero. One that crosses zero could still be luck.",
  ],
  [
    "Without its worst 3 reports",
    "How much of the result a few reports decide. It is not what the arm would have made: nobody knew which three they would be.",
  ],
  [
    "Flagged trades",
    "A flagged trade records a fault in the loop, not a decision. It is left out here, in the worst reports and in the entry readings until the chip is pressed, and counted everywhere else on the page.",
  ],
]);

export function ShareCard({ x, onFlagged }: { x: EarningsArm; onFlagged: () => void }) {
  const s = x.share;
  const n = x.record?.flagged ?? 0;
  const side = s === null ? "none" : sideOf(s);
  const without = x.record?.byReport ?? null;
  const chips = (
    <>
      {side !== "none" && (
        <span className={`chip ${side === "up" ? "chip-ok" : side === "down" ? "chip-bad" : ""}`}>{SIDE_WORDS[side]}</span>
      )}
      {s !== null && s.range !== null && s.reports < FEW && (
        <WarnChip label={`under ${FEW} reports`} title="Few reports">
          <p>A range drawn from a few reports is narrower than it should be: they can all land on one side of zero by luck.</p>
        </WarnChip>
      )}
      {n > 0 && (
        <button
          type="button"
          className="chip chip-warn ek-flagged"
          aria-pressed={x.flagged.counted}
          title={`${x.flagged.rules.map((r) => r.replace(/_/g, " ")).join(", ")}. Press to ${x.flagged.counted ? "leave them out" : "count them"}.`}
          onClick={onFlagged}
        >
          {fmtCount(n)} flagged {x.flagged.counted ? "counted" : "left out"}
        </button>
      )}
    </>
  );
  const axis = s === null ? 1 : roundAxis([s.share ?? 0, ...(s.range ?? [])]);
  const px = (v: number) => `${(((v + axis) / (2 * axis)) * 100).toFixed(1)}%`;
  return (
    <Card
      title="Net as a share of the money at risk"
      collapseKey="earnings-arm-share"
      className="fl-w6 ss-card"
      help={SHARE_HELP}
      warnings={chips}
    >
      {s === null ? (
        <div className="po-none">
          <b>
            {x.error !== null
              ? "The verdict could not be read"
              : n > 0
                ? "Every closed trade is flagged and left out"
                : "Not in the verdict"}
          </b>
          <p>{x.error ?? (n > 0 ? "Press the chip to count them." : "The module's strategy report does not list this arm.")}</p>
        </div>
      ) : (
        <>
          <Lead value={s.share === null ? NR : signedPct(s.share)} unit="of the money at risk">
            {plural(s.reports, "report")}, {fmtUsdPlain(s.atRisk).replace(/\.\d+$/, "")} at risk in all
          </Lead>
          {s.range !== null && (
            <div className="ea-share">
              <span
                className="ek-bar"
                role="img"
                aria-label={`${s.share === null ? "share not recorded" : signedPct(s.share)}, 90% range ${signedPct(s.range[0])} to ${signedPct(s.range[1])}`}
              >
                <i className="ek-zero" />
                <i
                  className={`ek-range is-${side}`}
                  style={{ left: px(s.range[0]), width: `${(((s.range[1] - s.range[0]) / (2 * axis)) * 100).toFixed(1)}%` }}
                />
                {s.share !== null && <i className="ek-mark" style={{ left: px(s.share) }} />}
              </span>
              <span className="rc-axis" aria-hidden="true">
                <em>-{axis}%</em>
                <em>0</em>
                <em>+{axis}%</em>
              </span>
            </div>
          )}
          <Rows
            rows={[
              {
                label: "90% range",
                value:
                  s.range === null
                    ? s.reports < 2
                      ? "needs 2 reports"
                      : "nothing recorded at risk"
                    : `${signedPct(s.range[0])} to ${signedPct(s.range[1])}`,
              },
              { label: n > 0 && !x.flagged.counted ? "Net, flagged trades left out" : "Net", value: <Cash v={s.net} /> },
              ...(without !== null && without.rows.length > without.worst.length
                ? [{ label: "Net without its worst 3 reports", value: <Cash v={without.without} /> }]
                : []),
            ]}
          />
          {s.range !== null && (
            <Legend
              items={[
                side === "up"
                  ? ["is-worthless", "whole range above zero"]
                  : side === "down"
                    ? ["is-stopped", "whole range below zero"]
                    : ["rg-gray", "crosses zero, so it can't be told yet"],
                ["ek-tick", "the share itself"],
              ]}
            />
          )}
        </>
      )}
      <Foot>
        <More to="/help/reading-results">How this is read</More>
      </Foot>
    </Card>
  );
}

const WORST_HELP = help("Its worst reports", [
  ["What it is for", "Whether the losses share a cause, and whether they were ever ahead before they lost."],
  [
    "Best it reached",
    "The most the trade was worth at any price the loop could use, after what it cost to open. Some of those prices came before any rule could close it, or while the quotes were too wide, so it is not money the arm could have kept.",
  ],
]);

const Best = ({ t }: { t: EarningsSwing }) =>
  t.best === null ? NR : t.best <= 0 ? <span className="muted">never up</span> : <>{whole(t.best)}</>;

export function WorstCard({ x }: { x: EarningsArm }) {
  const { trades, lost } = x.worst;
  const hidden = trades.length === 0 && x.swings.trades.some((t) => t.net < 0);
  return (
    <Card
      title="Its worst reports"
      collapseKey="earnings-arm-worst"
      className="fl-w6 ss-card"
      help={WORST_HELP}
      warnings={
        <>
          {lost > trades.length && <span className="chip">{`worst ${trades.length} of ${fmtCount(lost)} that lost`}</span>}
          <Name x={x} />
          {x.error === null ? <FlaggedAsked x={x} /> : <span className="chip chip-warn">flags not read</span>}
        </>
      }
    >
      {trades.length === 0 ? (
        <div className="po-none">
          <b>{hidden ? "Every losing trade is flagged and left out" : "No losing trade"}</b>
          <p>
            {hidden
              ? "Press the flagged chip beside this card to count them."
              : "A trade that loses money is listed here, the largest loss first."}
          </p>
        </div>
      ) : (
        <>
          <div className="ea-worst ea-cols" aria-hidden="true">
            <span>Report</span>
            <span>How it closed</span>
            <span>Best it reached</span>
            <span>Net</span>
          </div>
          <ul className="ea-list">
            {trades.map((t) => (
              <li key={t.orderId} className="ea-worst">
                <Link className="ea-id" to={history(x, `&trade=${encodeURIComponent(t.orderId)}`)}>
                  {t.symbol}
                  <small>{t.entered === null ? "n/r" : shortDay(t.entered)}</small>
                </Link>
                <span>{reasonWords(t.reason)}</span>
                <span className="ey-n">
                  <em>best </em>
                  <Best t={t} />
                </span>
                <b className="ey-n">
                  <Cash v={t.net} />
                </b>
              </li>
            ))}
          </ul>
        </>
      )}
      <Foot>
        <More to={history(x, "&sort=worst")}>Every closed trade, worst first</More>
      </Foot>
    </Card>
  );
}

/* --- when, and how far ----------------------------------------------------------------- */

const DAYS_HELP = help("Net by session", [
  [
    "A day",
    "The net of the trades it closed that day, to the dollar. Green for a gain and red for a loss, deeper the larger. Press one to see its trades.",
  ],
  ["A day without a figure", "It closed nothing. A holiday and a half day say so: nothing is entered on a half day."],
]);

export function DaysCard({ x, marks, today }: { x: EarningsArm; marks: SessionDay[] | null; today: string }) {
  const a = x.record!;
  const navigate = useNavigate();
  const last = x.retired || x.group === "advised" ? a.days.at(-1)!.date : today;
  const { weeks, more } = armWeeks(a.days, marks ?? [], last);
  const max = Math.max(1, ...weeks.flatMap((w) => w.cells.map((d) => Math.abs(d?.net ?? 0))));
  const byNet = [...a.days].sort((p, q) => q.net - p.net);
  const [best, worst] = [byNet[0]!, byNet.at(-1)!];
  return (
    <Card
      title="Net by session"
      collapseKey="earnings-arm-days"
      className="fl-w6 ss-card"
      help={DAYS_HELP}
      warnings={
        <>
          <Name x={x} />
          {more && (
            <span className="chip">
              {x.retired || x.group === "advised" ? "its" : "the"} last {WEEKS} weeks
            </span>
          )}
          <FlaggedToo x={x} />
        </>
      }
    >
      <Lead
        value={`${fmtCount(a.days.filter((d) => d.net > 0).length)} of ${fmtCount(a.days.length)}`}
        unit={`${count(a.days.length, "session")} with a close made money`}
      >
        {a.days.length > 1 && `best ${shortDay(best.date)} ${whole(best.net)}, worst ${shortDay(worst.date)} ${whole(worst.net)}`}
      </Lead>
      {marks === null ? (
        <CardWait rows={5} />
      ) : (
        <div className="ap-cal">
          <span />
          {["Mon", "Tue", "Wed", "Thu", "Fri"].map((w) => (
            <span key={w} className="ss-ax">
              {w}
            </span>
          ))}
          <span className="ss-ax ap-week">Week</span>
          {weeks.map((w) => [
            <span key={w.monday} className="ss-ax">
              {shortDay(w.monday)}
            </span>,
            ...w.cells.map((d, i) => {
              const date = addDays(w.monday, i);
              return (
                <DayCell
                  key={date}
                  date={date}
                  d={d}
                  max={max}
                  today={today}
                  open={false}
                  words="net"
                  onOpen={
                    x.group === null
                      ? (day) => {
                          navigate(history(x, `&from=${day}&to=${day}`));
                        }
                      : null
                  }
                />
              );
            }),
            <span key={`${w.monday}-net`} className="ss-ax is-net ap-week">
              {w.net === null ? (
                NONE
              ) : (
                <span className={w.net > 0 ? "pnl-pos" : w.net < 0 ? "pnl-neg" : "muted"}>
                  <Two v={w.net} />
                </span>
              )}
            </span>,
          ])}
        </div>
      )}
      {x.group === null && (
        <Foot>
          <More to={history(x)}>{more ? "Earlier weeks" : "Every closed trade"}</More>
        </Foot>
      )}
    </Card>
  );
}

const SWING_HELP = help("How far each trade went before it closed", [
  ["A dot", "One closed trade. Across is the furthest it fell; up is the best it reached. Green made money, red lost it."],
  [
    "Where the prices come from",
    "Every price the loop could use, after what the trade cost to open and before what closing it would have cost. A trade can close a little outside them.",
  ],
  [
    "Up first",
    "Worth more than it cost to open at some point. Some of those prices came before any rule could close it, or while the quotes were too wide, so this is not money the arm could have kept.",
  ],
  [
    "Not priced",
    "The first trades of the ledger were closed the next morning with no price saved on the way. They are in none of these counts.",
  ],
]);

export function SwingCard({ x }: { x: EarningsArm }) {
  const s = x.swings;
  const { dots, fall, rise } = swingPlot(s.trades);
  return (
    <Card
      title="How far each trade went before it closed"
      collapseKey="earnings-arm-swing"
      className="fl-w6 ss-card"
      help={SWING_HELP}
      warnings={
        <>
          <Name x={x} />
          {s.unpriced === 0 ? (
            <span className="chip">{s.trades.length === 1 ? "its 1 trade priced" : `all ${fmtCount(s.trades.length)} trades priced`}</span>
          ) : (
            <WarnChip label={`${fmtCount(s.unpriced)} of ${fmtCount(s.trades.length)} not priced`} title="No price on the way">
              <p>These trades closed with no price saved between their entry and their close, so they are not drawn or counted here.</p>
            </WarnChip>
          )}
          <FlaggedToo x={x} />
        </>
      }
    >
      {dots.length === 0 ? (
        <div className="po-none">
          <b>No trade has a price on the way</b>
          <p>They closed with no price saved between their entry and their close.</p>
        </div>
      ) : (
        <>
          <Lead
            value={s.lost === 0 ? "None" : `${fmtCount(s.lostUpFirst)} of ${fmtCount(s.lost)}`}
            unit={s.lost === 0 ? "lost money" : `losing ${count(s.lost, "trade")} had been up first`}
          >
            {s.wonMiddleFall !== null &&
              (s.wonMiddleFall === 0
                ? "half the winners were never down"
                : `half the winners were never more than ${whole(s.wonMiddleFall).slice(1)} down`)}
          </Lead>
          <div className="ea-plot">
            <span className="ea-y ey-n" aria-hidden="true">
              <span>{whole(rise)}</span>
              <span>$0</span>
            </span>
            <div
              className="ea-dots"
              role="img"
              aria-label={`${plural(dots.length, "trade")}: how far each fell, against the best it reached`}
            >
              {dots.map(({ t, x: across, y }) => (
                <i
                  key={t.orderId}
                  className={t.net > 0 ? "is-worthless" : t.net < 0 ? "is-stopped" : "rg-gray"}
                  style={{ left: `calc(4px + (100% - 8px) * ${(across / 100).toFixed(4)})`, bottom: `${y.toFixed(1)}%` }}
                  title={`${t.symbol}${t.entered === null ? "" : `, ${shortDay(t.entered)}`}: ${fmtUsd(t.net)}. Best ${whole(t.best!)}, worst ${whole(t.worst!)}.`}
                />
              ))}
            </div>
            <span className="ea-x" aria-hidden="true">
              <span className="ey-n">{whole(-fall)}</span>
              <span>furthest it fell</span>
              <span className="ey-n">$0</span>
            </span>
          </div>
          <div className="ea-key">
            <span>up: the best it reached</span>
            <Legend
              items={[
                ["is-worthless", "made money"],
                ["is-stopped", "lost money"],
              ]}
            />
          </div>
        </>
      )}
      <Foot>
        <More to="/earnings/decisions">Decisions</More>
      </Foot>
    </Card>
  );
}

/* --- known before the trade ------------------------------------------------------------- */

const KNOWN_HELP = help("What was known before the trade", [
  [
    "The thirds",
    "The trades sorted by one reading taken at entry and cut into three equal parts. Each bar is that part's net over the money it put at risk.",
  ],
  [
    "A clue, not a test",
    "Five readings over this many trades will show a pattern by chance. A pattern worth trading is declared first and then tested on trades not yet made.",
  ],
  [
    "Near options against later ones",
    "Before a report the near options cost more than the later ones. The first third is where they cost only a little more.",
  ],
]);

function Third({ t, axis, word }: { t: EarningsThird; axis: number; word: string }) {
  const said = `${word}: ${plural(t.trades, "trade")}, ${fmtUsd(t.net)}, ${t.share === null ? "nothing recorded at risk" : signedPct(t.share)}. Reading ${t.lo} to ${t.hi}.`;
  const v = t.share ?? 0;
  return (
    <span className="ea-third" role="img" aria-label={said} title={said}>
      <span className="ea-tbar">
        <i className="ea-zero" />
        {v !== 0 && (
          <i
            className={v > 0 ? "is-worthless" : "is-stopped"}
            style={{ [v > 0 ? "left" : "right"]: "50%", width: `${((Math.abs(v) / axis) * 48).toFixed(1)}%` }}
          />
        )}
      </span>
      <b className="ey-n">{t.share === null ? NR : signedPct(t.share)}</b>
      <small>{word}</small>
    </span>
  );
}

export function KnownCard({ x }: { x: EarningsArm }) {
  const { drawn, waiting, axis } = splitReadings(x.readings);
  return (
    <Card
      title="Net as a share of the money at risk, by what was known"
      collapseKey="earnings-arm-known"
      className="lv-12 ss-card"
      help={KNOWN_HELP}
      warnings={
        <>
          {drawn.length > 0 && (
            <>
              <WarnChip label="a clue, not a test" title="A clue, not a test">
                <p>Five readings over this many trades will show a pattern by chance. None of these has been tested.</p>
              </WarnChip>
              <span className="chip">{eachWords(drawn)}</span>
            </>
          )}
          <FlaggedAsked x={x} />
        </>
      }
    >
      {drawn.length === 0 ? (
        <div className="po-none">
          <b>{x.error === null ? "Too few trades to split in three" : "The readings could not be read"}</b>
          <p>{x.error ?? "A reading is cut into thirds from 6 trades on."}</p>
        </div>
      ) : (
        <>
          <div className="ea-known ea-cols" aria-hidden="true">
            <span>Known before the trade</span>
            <span>Lowest third</span>
            <span>Middle third</span>
            <span>Highest third</span>
          </div>
          <ul className="ea-list">
            {drawn.map((r) => {
              const w = READING_WORDS[r.key];
              return (
                <li key={r.key} className="ea-known">
                  <span>
                    <b>{w.name}</b>
                    <small>{w.says}</small>
                  </span>
                  {r.thirds.map((t, i) => (
                    <Third key={i} t={t} axis={axis} word={i === 1 ? "in between" : w.ends[i === 0 ? 0 : 1]} />
                  ))}
                </li>
              );
            })}
          </ul>
          {waiting.length > 0 && (
            <p className="ea-note">Too few trades yet: {waiting.map((r) => READING_WORDS[r.key].name.toLowerCase()).join(", ")}.</p>
          )}
          <Legend
            items={[
              ["is-worthless", "made money"],
              ["is-stopped", "lost money"],
            ]}
          />
        </>
      )}
      <Foot>
        <More to={`/earnings/report?arm=${encodeURIComponent(x.arm)}`}>Report</More>
      </Foot>
    </Card>
  );
}

/* --- now ------------------------------------------------------------------------------- */

const HELD_HELP = help("Held now", [
  [
    "Net",
    "What each trade would make if it closed at the last price the loop could use, after what it cost to open and before what closing would cost.",
  ],
  ["The chip", "The loop wants to close the trade and cannot yet, and why."],
]);

export function HeldCard({ x, today }: { x: EarningsArm; today: string }) {
  const { trades, net, oldestMark } = x.held;
  const copy = x.group !== null;
  return (
    <Card
      title="Held now"
      collapseKey="earnings-arm-held"
      className="fl-w6 ss-card"
      help={HELD_HELP}
      warnings={oldestMark === null ? undefined : <span className="chip">priced {stamp(oldestMark, today)}</span>}
    >
      {trades.length === 0 ? (
        <div className="po-none">
          <b>Nothing held</b>
          <p>
            {x.retired
              ? "It opens nothing new."
              : "Trades open in the last half hour of the day, on names that report that night or the next morning."}
          </p>
        </div>
      ) : (
        <>
          <Lead value={net === null ? NR : <Cash v={net} />} unit="net at the last price">
            {plural(trades.length, "trade")} open, before the cost of closing
          </Lead>
          <ul className="ea-list ea-heldlist">
            {trades.map((t) => {
              const says = loopWords(t.loop);
              return (
                <li key={t.orderId} className="ea-held">
                  <Link className="ea-id" to={copy ? "/earnings/positions" : `/earnings/positions?trade=${encodeURIComponent(t.orderId)}`}>
                    {t.symbol}
                    <small>
                      {sessionWords(t)}
                      {t.entered === null ? "" : `, since ${shortDay(t.entered)}`}
                    </small>
                  </Link>
                  <span>{says.warn && <span className="chip chip-warn">{says.words}</span>}</span>
                  <b className="ey-n">
                    <Cash v={t.net} />
                  </b>
                </li>
              );
            })}
          </ul>
        </>
      )}
      <Foot>
        <More to={copy ? "/earnings/positions" : `/earnings/positions?strategy=${x.strategy}`}>Positions</More>
      </Foot>
    </Card>
  );
}

const Progress = ({ c, needed }: { c: EarningsChange; needed: number }) => (
  <span className="cg-bar" role="img" aria-label={`${c.reports} of ${needed} reports`}>
    <i
      className={judged(c) ? "is-done" : undefined}
      style={{ width: `${Math.min(100, (c.reports / Math.max(1, needed)) * 100).toFixed(0)}%` }}
    />
  </span>
);

const TESTS_HELP = help("Tests running against it", [
  [
    "A test",
    "A copy of this strategy with one change, opened beside it on the same names. It is set apart, so no figure on this page counts it.",
  ],
  ["When it is judged", "Once, when enough reports have closed. Until then its page says how far along it is, not whether it works."],
]);

export function TestsCard({ x, tests, failed }: { x: EarningsArm; tests: EarningsChanges | undefined; failed: boolean }) {
  const own = inOrder((tests?.changes ?? []).filter((c) => c.strategy === x.strategy));
  return (
    <Card
      title="Tests running against it"
      collapseKey="earnings-arm-tests"
      className="fl-w6 ss-card"
      help={TESTS_HELP}
      warnings={tests === undefined || own.length === 0 ? undefined : <span className="chip">{plural(own.length, "test")}</span>}
    >
      {tests === undefined && !failed ? (
        <CardWait rows={2} />
      ) : tests === undefined || (tests.error !== null && own.length === 0) ? (
        <p className="ts-empty">{tests?.error ?? "the tests could not be read"}</p>
      ) : own.length === 0 ? (
        <div className="po-none">
          <b>Nothing is being tested</b>
          <p>A copy of this strategy with one change would be listed here.</p>
        </div>
      ) : (
        <>
          <ul className="ea-list">
            {own.map((c) => (
              <li key={c.arm} className="ea-test">
                <Link className="ea-id" to={armHref("earnings", c.arm)}>
                  {armWords(c.arm)}
                  <small>{saysOf(c)}</small>
                </Link>
                <Progress c={c} needed={tests.needed} />
                <span className="ey-n">
                  {fmtCount(c.reports)} of {fmtCount(tests.needed)}
                </span>
              </li>
            ))}
          </ul>
          <p className="ea-note">
            {own.length === 1 ? "It" : "Each"} is judged once, at {fmtCount(tests.needed)} reports, and is in none of this page&apos;s
            figures.
          </p>
        </>
      )}
      <Foot>
        <More to="/earnings/changes">Changes</More>
      </Foot>
    </Card>
  );
}

/* --- a set-apart arm -------------------------------------------------------------------- */

const GAP_HELP = help("Against the arm it copies", [
  [
    "The difference",
    "This arm's net less the original's, over the reports both have closed. A report this arm left out counts as $0 here.",
  ],
  ["Too early", "A few reports can put either one ahead. The two are judged once, at the count under the bar."],
  ["The era", "The test counts from its own first session, whatever era is picked above."],
]);

export function GapCard({ c, needed }: { c: EarningsChange; needed: number }) {
  const { word, tone } = stateOf(c);
  const pairs = [...c.pairs].sort((a, b) => a.session.localeCompare(b.session) || a.symbol.localeCompare(b.symbol));
  const max = Math.max(1, ...pairs.map((p) => Math.abs(p.difference)));
  const original = strategyWords(c.strategy);
  return (
    <Card
      title={`Against ${original.toLowerCase()}, report by report`}
      collapseKey="earnings-arm-gap"
      className="lv-12 ss-card"
      help={GAP_HELP}
      warnings={
        <>
          <span className="chip">counting since {shortDay(c.start)}</span>
          <span className={`chip ${tone === "" ? "" : `chip-${tone}`}`}>{word === "too early" ? "too early to judge" : word}</span>
          <span className="chip">in no total</span>
        </>
      }
    >
      <div className={pairs.length === 0 ? undefined : "ea-record"}>
        <div>
          {c.nets === null || c.difference === null ? (
            <Lead value="None" unit="closed yet">
              no trade has closed on both sides since {shortDay(c.start)}
            </Lead>
          ) : (
            <>
              <Lead
                value={<Cash v={c.difference} />}
                unit={`${c.difference > 0 ? "better" : c.difference < 0 ? "worse" : "no different"}${judged(c) ? "" : " so far"}`}
              >
                {c.changed.pairs === 0
                  ? `its rule has changed none of ${plural(pairs.length, "trade")}`
                  : `its rule changed ${fmtCount(c.changed.pairs)} of ${plural(pairs.length, "trade")}`}
              </Lead>
              <Rows
                rows={[
                  { label: `${original}, the same reports`, value: <Cash v={c.nets.original} /> },
                  { label: "This arm", value: <Cash v={c.nets.copy} /> },
                  { label: "Difference", value: <Cash v={c.difference} />, total: true },
                ]}
              />
            </>
          )}
          <div className="ea-until">
            <span>{judged(c) ? "Reports it was judged on" : "Reports before it is judged"}</span>
            <b className="ey-n">
              {fmtCount(c.reports)} of {fmtCount(needed)}
            </b>
          </div>
          <Progress c={c} needed={needed} />
        </div>
        {pairs.length > 0 && (
          // A few reports keep narrow bars.
          <div className="ea-gap" style={{ maxWidth: `max(280px, ${pairs.length * 44}px)` }}>
            <div
              className={`rc-bars ea-bars ${pairs.length > 60 ? "is-many" : ""}`}
              role="img"
              aria-label={`the difference on each of ${plural(pairs.length, "report")}`}
            >
              {pairs.map((p) => (
                <span key={p.original.orderId} title={`${p.symbol}, ${shortDay(p.session)}: ${fmtUsd(p.difference)}`}>
                  <i
                    className={p.difference > 0 ? "is-worthless" : p.difference < 0 ? "is-stopped" : "ea-same"}
                    style={p.difference === 0 ? undefined : { height: `${((Math.abs(p.difference) / max) * 48).toFixed(1)}%` }}
                  />
                </span>
              ))}
            </div>
            <div className="ek-ends ey-n" aria-hidden="true">
              {endsOf(pairs).map((p, i) => (
                <span key={i}>{shortDay(p.session)}</span>
              ))}
            </div>
            <Legend
              items={[
                ["is-worthless", "did better"],
                ["is-stopped", "did worse"],
                ["rg-gray", "came to the same"],
              ]}
            />
          </div>
        )}
      </div>
      <Foot>
        <More to={`/earnings/changes?change=${encodeURIComponent(c.arm)}`}>Changes</More>
      </Foot>
    </Card>
  );
}

const SETTING_HELP = help("What it changes", [
  [
    "The rules",
    "The strategy's exits, read from the settings as they are now, and this arm's beside them. One is in bold where the two differ.",
  ],
]);

export function SettingCard({ c }: { c: EarningsChange }) {
  const rows = ruleRows(c);
  const differ = rows.filter((r) => r.differs).length;
  return (
    <Card
      title="What it changes"
      collapseKey="earnings-arm-setting"
      className="fl-w6 ss-card"
      help={SETTING_HELP}
      warnings={<span className="chip chip-warn">{differ === 1 ? "1 rule differs" : `${differ} rules differ`}</span>}
    >
      <p className="ap-asks">{askWords(c)}</p>
      <div className="ea-rule ea-cols" aria-hidden="true">
        <span>Rule</span>
        <span>{strategyWords(c.strategy)}</span>
        <span>This arm</span>
      </div>
      <ul className="ea-list">
        {rows.map((r) => (
          <li key={r.label} className="ea-rule">
            <b>{r.label}</b>
            <span>{r.original ?? NR}</span>
            {r.differs ? <strong>{r.copy}</strong> : <span>{r.copy}</span>}
          </li>
        ))}
      </ul>
      <Foot>
        <More to="/earnings/guide">Help</More>
      </Foot>
    </Card>
  );
}

/* --- the rest -------------------------------------------------------------------------- */

const REST_HELP = help("Everything else about it", [
  ["The links", "Each opens the tab that holds it in full, narrowed to this arm where the tab can be."],
]);

type RestRow = [to: string, name: string, asks: string, figure: ReactNode, words: string];

export function restRows(x: EarningsArm, tests: EarningsChanges | undefined, scan: EarningsScreening | undefined): RestRow[] {
  // A read that failed counts nothing, which is not none.
  const running = tests === undefined || tests.error !== null ? undefined : tests.changes.length;
  const lost = x.swings.trades.filter((t) => t.net < 0).length;
  const trades = x.record?.money.trades ?? 0;
  const stops: RestRow = ["/earnings/decisions", "Decisions", "Why did each one close?", fmtCount(x.stops), count(x.stops, "stop")];
  if (x.group !== null) {
    const mine = tests?.changes.find((c) => c.arm === x.arm);
    return [
      ...(mine === undefined
        ? []
        : ([
            [
              `/earnings/changes?change=${encodeURIComponent(x.arm)}`,
              "Closed trades",
              "How did each compare?",
              fmtCount(mine.pairs.length),
              count(mine.pairs.length, "pair"),
            ],
          ] as RestRow[])),
      [
        "/earnings/decisions",
        "Decisions",
        "Why did each one close?",
        mine === undefined ? fmtCount(x.stops) : fmtCount(mine.changed.pairs),
        mine === undefined ? count(x.stops, "stop") : "changed by its rule",
      ],
      [
        armHref("earnings", `strat_test:${x.strategy}`),
        strategyWords(x.strategy),
        "How is the arm it copies doing?",
        x.original === null ? NONE : <Cash v={x.original.net} />,
        "net",
      ],
      [
        "/earnings/changes",
        "Changes",
        x.group === "advised" ? "How did the ended trials do?" : "How do the other tests stand?",
        x.group === "advised" ? fmtCount(tests?.trials.length ?? null) : running === undefined ? NONE : fmtCount(running),
        x.group === "advised" ? "ended" : "running",
      ],
    ];
  }
  const cost = x.record === null ? null : costShare(x.record.money);
  const target = targetWords(x.rules);
  const read = scan !== undefined && scan.scan.state === "done";
  return [
    [history(x), "Closed trades", "What did each trade do?", fmtCount(trades), count(trades, "trade")],
    [`/earnings/costs?on=${x.strategy}`, "Costs", "How much do costs take?", cost === null ? NONE : `${cost.toFixed(0)}%`, "of its gross"],
    stops,
    [
      `/earnings/report?arm=${encodeURIComponent(x.arm)}`,
      "Report",
      "What is behind the losses?",
      fmtCount(lost),
      `losing ${count(lost, "trade")}`,
    ],
    ...(x.retired
      ? []
      : ([
          ["/earnings/screening", "Screening", "Which names come next?", read ? fmtCount(scan.counts.passes) : NONE, "pass this morning"],
        ] as RestRow[])),
    ["/earnings/guide", "Help", "What are its rules?", target === null ? NONE : target.figure, target?.words ?? "its exits"],
  ];
}

export function RestCard({ x, rows }: { x: EarningsArm; rows: RestRow[] }) {
  return (
    <Card
      title="Everything else about it"
      collapseKey="earnings-arm-rest"
      className="lv-12 ss-card"
      help={REST_HELP}
      warnings={<Name x={x} />}
    >
      <ul className="ap-rest">
        {rows.map(([to, label, asks, figure, words]) => (
          <li key={label}>
            <Link to={to}>
              <span>
                <b>{label}</b>
                <small>{asks}</small>
              </span>
              <span>
                <b>{figure}</b>
                <small>{words}</small>
              </span>
              <i aria-hidden="true">›</i>
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/* --- the page -------------------------------------------------------------------------- */

const Nothing = ({ title, children }: { title: string; children: ReactNode }) => (
  <Card title="Its record" collapseKey="earnings-arm-record" className="lv-12 ss-card">
    <div className="po-none">
      <b>{title}</b>
      <p>{children}</p>
    </div>
  </Card>
);

/** The page below its head card, once the arm has answered. */
export function ArmBody({
  x,
  tests,
  testsFailed,
  scan,
  marks,
  today,
  onFlagged,
}: {
  x: EarningsArm;
  tests: EarningsChanges | undefined;
  testsFailed: boolean;
  scan: EarningsScreening | undefined;
  marks: SessionDay[] | null;
  today: string;
  onFlagged: () => void;
}) {
  const change = tests?.changes.find((c) => c.arm === x.arm);
  const rest = (
    <Section concept="hist" tag={null} question="Where is the rest?">
      <RestCard x={x} rows={restRows(x, tests, scan)} />
    </Section>
  );
  if (change !== undefined)
    return (
      <>
        <Section concept="edge" tag={null} question="Is the change helping?">
          <GapCard c={change} needed={tests!.needed} />
        </Section>
        <Section concept="stand" tag={null} question="What is it testing, and what does it hold?">
          <SettingCard c={change} />
          <HeldCard x={x} today={today} />
        </Section>
        {rest}
      </>
    );
  // A set-apart arm is read against the arm it copies, and an ended trial is known from Changes: neither is
  // drawn as a strategy while that read is out.
  if (x.group !== null && tests === undefined && !testsFailed) return <CardWait shape="page" />;
  const unread = x.group !== null && x.group !== "advised" && (testsFailed || (tests !== undefined && tests.error !== null));
  if (unread && x.known)
    return (
      <>
        <Section concept="edge" tag={null} question="Is the change helping?">
          <Nothing title="Its test could not be read">{tests?.error ?? "The page tries again every minute."}</Nothing>
        </Section>
        <Section concept="stand" tag={null} question="What does it hold?">
          <HeldCard x={x} today={today} />
        </Section>
        {rest}
      </>
    );
  const trialElsewhere = tests?.trials.some((t) => t.arm === x.arm) === true;
  if (!x.known && !trialElsewhere)
    return (
      <Section concept="stand" tag={null} question="Which arm is this?">
        <Nothing title={unread ? "Its test could not be read" : `Earnings has no arm called ${x.arm}`}>
          {unread ? (tests?.error ?? "The page tries again every minute.") : "Pick one above."}
        </Nothing>
      </Section>
    );
  const over = x.retired || x.group === "advised";
  if (x.record === null)
    return (
      <>
        <Section concept="stand" tag={null} question={over ? "How did it do?" : "How is it doing?"}>
          <Nothing title="No trade has closed in this era">
            {over ? "It opens nothing new. Pick all history above to see its trades." : "Its record starts with its first closed trade."}
          </Nothing>
        </Section>
        {x.group === null && (
          <Section concept="stand" tag={null} question="What is it doing now?">
            <HeldCard x={x} today={today} />
            <TestsCard x={x} tests={tests} failed={testsFailed} />
          </Section>
        )}
        {rest}
      </>
    );
  return (
    <>
      <Section concept="stand" tag={null} question={over ? "How did it do?" : "How is it doing?"}>
        <RecordCard x={x} />
      </Section>
      {x.group === null && (
        <Section concept="edge" tag={null} question="Edge or luck?">
          <ShareCard x={x} onFlagged={onFlagged} />
          <WorstCard x={x} />
        </Section>
      )}
      <Section concept="risk" tag={null} question="When did it make its money, and could it have kept more?">
        <DaysCard x={x} marks={marks} today={today} />
        <SwingCard x={x} />
      </Section>
      {x.group === null && (
        <>
          <Section concept="dir" tag={null} question="Does anything known before the trade sort the winners?">
            <KnownCard x={x} />
          </Section>
          {(!x.retired || x.held.trades.length > 0) && (
            <Section concept="stand" tag={null} question="What is it doing now?">
              <HeldCard x={x} today={today} />
              <TestsCard x={x} tests={tests} failed={testsFailed} />
            </Section>
          )}
        </>
      )}
      {rest}
    </>
  );
}

export function EarningsArmPage(p: EarningsArmPageProps) {
  const [params, setParams] = useSearchParams();
  const flagged = params.get("flagged") === "1";
  const { data: x, isError } = useEarningsArm(p.name, { era: p.era, flagged });
  const tests = useEarningsChanges();
  const scan = useEarningsScreening({ day: null, era: p.era });
  const market = useMarketHolidays();
  const marks = useMemo(
    () =>
      market.isLoading
        ? null
        : [
            ...(market.data?.holidays ?? []).map((date): SessionDay => ({ date, holiday: true })),
            ...(market.data?.earlyCloses ?? []).map((date): SessionDay => ({ date, early_close: true })),
          ],
    [market.isLoading, market.data],
  );
  const onFlagged = () => {
    const next = new URLSearchParams(params);
    if (flagged) next.delete("flagged");
    else next.set("flagged", "1");
    setParams(next, { replace: true });
  };
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">
      <Section concept="hist" tag={null} question="Which record is this?">
        <Head p={p} x={x} tests={tests.data} />
      </Section>
      {x === undefined ? (
        isError ? (
          <Section concept="stand" tag={null} question="How is it doing?">
            <Nothing title="Its record could not be read">The page tries again every 30 seconds.</Nothing>
          </Section>
        ) : (
          <CardWait shape="page" />
        )
      ) : (
        <ArmBody
          x={x}
          tests={tests.data}
          testsFailed={tests.isError && tests.data === undefined}
          scan={scan.data}
          marks={marks}
          today={etToday()}
          onFlagged={onFlagged}
        />
      )}
    </div>
  );
}

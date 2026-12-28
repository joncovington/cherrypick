/**
 * Earnings' performance tab: whether any strategy is clearly making money after every cost, how each one got
 * there, and whether that rests on a few reports. The verdict is the module's own; the list, the line and the
 * reports are the paper ledger's (`/api/earnings/record`). The strategy pressed in the list is the one the
 * line and the two report cards read.
 */
import { useState, type ReactNode } from "react";
import { Navigate, useSearchParams } from "react-router-dom";
import type { EarningsByReport, EarningsOneReport, EarningsRecord as Record_, EarningsRecordArm, EarningsShare } from "@console/shared";
import { armHref, armParamTarget } from "../../components/armpage/ModuleArmPage";
import { CardWait } from "../../components/CardWait";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { fmtUsd, fmtUsdPlain } from "../../components/summary/kit";
import { useEarningsRecord } from "../../lib/api";
import { FEW, SIDE_WORDS, apartWords, axisOf, changeWords, endsOf, leftOut, sideOf, verdictOf } from "../../lib/earningsRecord";
import { armWords, strategyWords } from "../../lib/earningsToday";
import { fmtCount, plural } from "../../lib/format";
import { Lead } from "../Live/PortfolioCards";
import { PathChart } from "../Meic/MeicRecord";
import { Cash, Cost, Foot, IntegrityChip, More } from "../Meic/SummarySlide";
import { Legend, NR, Rows, help, shortDay, signedPct, type Row } from "./EarningsParts";

export interface EarningsRecordProps {
  era: string | null;
  pickers?: ReactNode;
  integrity?: ReactNode;
  integrityAttention?: boolean;
}

/* --- the head card --------------------------------------------------------------------- */

const HEAD_HELP = help("Which record this is", [
  ["Every closed trade", "The paper ledger's closed trades of the era picked. What open trades are worth is on Positions."],
  [
    "Set apart",
    "A copy of a strategy with a rule changed repeats trades already made, so it is a row of its own and in no total. Changes compares it with its original.",
  ],
]);

function Head({ p }: { p: EarningsRecordProps }) {
  const [open, setOpen] = useState(false);
  return (
    <Card
      title="Earnings"
      collapseKey="earnings-record-head"
      className="is-head lv-12 mt-head"
      help={HEAD_HELP}
      warnings={
        <>
          <span className="chip">set-apart arms in no total</span>
          <IntegrityChip p={p} open={open} onToggle={() => setOpen((v) => !v)} />
        </>
      }
    >
      <div className="mt-pickers">{p.pickers}</div>
      {open ? <div className="mt-integrity-body">{p.integrity}</div> : null}
    </Card>
  );
}

/* --- the verdict ----------------------------------------------------------------------- */

const SHARE_HELP = help("Net as a share of the money at risk", [
  [
    "The mark",
    "Net after every cost, over the most each trade could lose, added up. It puts a small butterfly and a large iron fly on one scale.",
  ],
  [
    "The bar",
    "The 90% range of that share, drawn again and again from the reports, not the trades. It takes color only when the whole of it is on one side of zero. One that crosses zero cannot be told yet.",
  ],
  [
    "The best one",
    "With several strategies, the best of them looks good by luck alone more often than one would. Read its range, not its place. The order here is fixed.",
  ],
  [
    "Flagged trades",
    "A flagged trade records a fault in the loop, not a decision. It is left out here and in the two report cards until the chip is pressed, and counted in the list and its line.",
  ],
]);

function ShareRow({ s, a, axis, flagged }: { s: EarningsShare; a: EarningsRecordArm; axis: number; flagged: boolean }) {
  const side = sideOf(s);
  const px = (v: number) => `${(((v + axis) / (2 * axis)) * 100).toFixed(1)}%`;
  const said = `${strategyWords(s.strategy)}: ${s.share === null ? "share not recorded" : `${signedPct(s.share)} of the money at risk`}${s.range === null ? "" : `, 90% range ${signedPct(s.range[0])} to ${signedPct(s.range[1])}`}`;
  return (
    <li className={`ek-row ${a.retired ? "is-old" : ""}`}>
      <span className="ek-name">
        <More to={`${armHref("earnings", s.arm)}${flagged ? "?flagged=1" : ""}`}>{strategyWords(s.strategy)}</More>
        {a.retired && <small>retired{a.retiredOn === null ? "" : ` ${shortDay(a.retiredOn)}`}</small>}
      </span>
      <span className="ey-n ek-reports">
        {fmtCount(s.reports)}
        <em> {s.reports === 1 ? "report" : "reports"}</em>
      </span>
      <span className="ey-n ek-risk">{fmtUsdPlain(s.atRisk).replace(/\.\d+$/, "")}</span>
      <b className="ey-n ek-net">
        <Cash v={s.net} />
      </b>
      {s.range === null ? (
        <span className="ek-few">
          <span className="chip">{s.reports < 2 ? "too few reports for a range" : "nothing recorded at risk"}</span>
        </span>
      ) : (
        <span className="ek-bar" role="img" aria-label={said} title={said}>
          <i className="ek-zero" />
          <i
            className={`ek-range is-${side}`}
            style={{ left: px(s.range[0]), width: `${(((s.range[1] - s.range[0]) / (2 * axis)) * 100).toFixed(1)}%` }}
          />
          {s.share !== null && <i className="ek-mark" style={{ left: px(s.share) }} />}
        </span>
      )}
      <b className="ey-n ek-share">{s.share === null ? NR : signedPct(s.share)}</b>
      <span className="ek-side">
        {side !== "none" && (
          <span className={`chip ${side === "up" ? "chip-ok" : side === "down" ? "chip-bad" : ""}`}>{SIDE_WORDS[side]}</span>
        )}
      </span>
    </li>
  );
}

function FlaggedChip({ x, onFlagged }: { x: Record_; onFlagged: () => void }) {
  if (x.flagged === null || x.flagged.trades === 0) return null;
  const n = `${fmtCount(x.flagged.trades)} flagged ${x.flagged.trades === 1 ? "trade" : "trades"}`;
  return (
    <button
      type="button"
      className="chip chip-warn ek-flagged"
      aria-pressed={x.flagged.counted}
      title={`${x.flagged.rules.map((r) => r.replace(/_/g, " ")).join(", ")}.${x.flagged.apart > 0 ? ` ${fmtCount(x.flagged.apart)} of them in set-apart arms.` : ""} Press to ${x.flagged.counted ? "leave them out" : "count them"}.`}
      onClick={onFlagged}
    >
      {n} {x.flagged.counted ? "counted" : "left out"}
    </button>
  );
}

export function ShareCard({ x, onFlagged }: { x: Record_; onFlagged: () => void }) {
  const card = (body: ReactNode, chips?: ReactNode) => (
    <Card
      title="Net as a share of the money at risk"
      collapseKey="earnings-record-share"
      className="lv-12 ss-card"
      help={SHARE_HELP}
      warnings={chips}
    >
      {body}
    </Card>
  );
  if (x.error !== null)
    return card(
      <div className="po-none">
        <b>The verdict could not be read</b>
        <p>{x.error}</p>
      </div>,
    );
  const out = leftOut(x);
  if (x.shares.length === 0)
    return card(
      <div className="po-none">
        <b>{out.length === 0 ? "No trade has closed in this era yet" : "Every closed trade is flagged and left out"}</b>
        <p>{out.length === 0 ? "A strategy appears here with its first closed trade." : "Press the chip to count them."}</p>
      </div>,
      <FlaggedChip x={x} onFlagged={onFlagged} />,
    );
  const v = verdictOf(x);
  const axis = axisOf(x.shares);
  const armOf = new Map(x.arms.map((a) => [a.arm, a]));
  const rows = (retired: boolean) =>
    x.shares
      .filter((s) => armOf.get(s.arm)!.retired === retired)
      .map((s) => <ShareRow key={s.arm} s={s} a={armOf.get(s.arm)!} axis={axis} flagged={x.flagged?.counted === true} />);
  const [live, old] = [rows(false), rows(true)];
  const few = x.shares.filter((s) => s.range !== null && s.reports < FEW).length;
  return card(
    <>
      <Lead value={`${fmtCount(v.up)} of ${fmtCount(v.of)}`} unit={`trading ${v.of === 1 ? "strategy" : "strategies"} clearly above zero`}>
        {v.rest}
      </Lead>
      <div className="ek-row ek-head">
        <span>Strategy</span>
        <span className="ek-reports">Reports</span>
        <span className="ek-risk">At risk</span>
        <span className="ek-net">Net</span>
        <span />
        <span className="ek-share">Share</span>
        <span className="ek-side">90% range</span>
      </div>
      <ul className="ek-list">
        {live.length > 0 && <li className="ek-group">Trading</li>}
        {live}
        {old.length > 0 && <li className="ek-group">Retired, opens nothing new</li>}
        {old}
        {out.length > 0 && <li className="ek-group">Not in the verdict</li>}
        {out.map(({ a, why }) => (
          <li key={a.arm} className="ek-row">
            <span className="ek-name">
              <More to={armHref("earnings", a.arm)}>{strategyWords(a.strategy)}</More>
            </span>
            <span className="ek-out">{why}</span>
          </li>
        ))}
      </ul>
      {v.ranged > 0 && (
        <div className="ek-row ek-axisrow" aria-hidden="true">
          <span className="rc-axis">
            {[-axis, 0, axis].map((t) => (
              <em key={t}>{t === 0 ? "0" : `${t < 0 ? "-" : "+"}${Math.abs(t)}%`}</em>
            ))}
          </span>
        </div>
      )}
      <Legend
        items={[
          ["is-worthless", "whole range above zero"],
          ["is-stopped", "whole range below zero"],
          ["rg-gray", "crosses zero"],
          ["ek-tick", "share of the money at risk"],
        ]}
      />
      <Foot>
        <More to="/help/reading-results">How this is read</More>
      </Foot>
    </>,
    <>
      <FlaggedChip x={x} onFlagged={onFlagged} />
      <span className="chip">strategy arms only</span>
      {few > 0 && (
        <WarnChip label={`${fmtCount(few)} under ${FEW} reports`} title="Few reports">
          <p>
            A range drawn from a few reports is narrower than it should be: they can all land on one side of zero by luck. Count the reports
            before reading a color.
          </p>
        </WarnChip>
      )}
      {v.ranged > 1 && <span className="chip">best of {fmtCount(v.ranged)} looks good by luck too</span>}
    </>,
  );
}

/* --- the list and the line of the one picked ------------------------------------------------ */

const PATH_HELP = help("Running net, one strategy at a time", [
  ["The list", "Press a strategy to read its line and its reports. The arrow opens its own page."],
  [
    "The two charts",
    "The first adds up the net of each session with a close. The one under it is how far that total sat below its highest point so far.",
  ],
  [
    "A rule changed",
    "A dashed line is the first close after a change to how trades are made or closed. The two sides of one are not the same strategy.",
  ],
  [
    "The total",
    "Every strategy, retired ones too, since their trades were made. The set-apart arms repeat trades already in it, so they are left out.",
  ],
]);

function ListRow({ a, on, onPick }: { a: EarningsRecordArm; on: boolean; onPick: (arm: string) => void }) {
  const name = a.group === null ? strategyWords(a.strategy) : armWords(a.arm);
  const note = a.group === null ? (a.retired ? `retired${a.retiredOn === null ? "" : ` ${shortDay(a.retiredOn)}`}` : null) : apartWords(a);
  return (
    <li className={`ek-line ${a.retired || a.group === "advised" ? "is-old" : ""}`}>
      <button type="button" className="ek-cells" aria-pressed={on} onClick={() => onPick(a.arm)}>
        <span className="ek-who">
          <b>{name}</b>
          {note !== null && <small>{note}</small>}
          {(a.group !== null || a.money.trades < FEW) && (
            <span className="ek-chips">
              {a.group !== null && <span className="chip">set apart</span>}
              {a.money.trades < FEW && <span className="chip">under {FEW} trades</span>}
            </span>
          )}
        </span>
        <span className="ey-n ek-count">{fmtCount(a.money.trades)}</span>
        <b className="ey-n">
          <Cash v={a.money.net} />
        </b>
      </button>
      <More to={armHref("earnings", a.arm)}>
        <span className="visually-hidden">{name}, its own page</span>
      </More>
    </li>
  );
}

export function ArmsList({ x, on, onPick }: { x: Record_; on: string; onPick: (arm: string) => void }) {
  const trials = x.arms.filter((a) => a.group === "advised");
  const [open, setOpen] = useState(trials.some((a) => a.arm === on));
  const row = (a: EarningsRecordArm) => <ListRow key={a.arm} a={a} on={a.arm === on} onPick={onPick} />;
  const group = (words: string, rows: EarningsRecordArm[]) =>
    rows.length === 0 ? null : (
      <>
        <li className="ek-group">{words}</li>
        {rows.map(row)}
      </>
    );
  const own = x.arms.filter((a) => a.group === null);
  const apart = x.arms.filter((a) => a.group !== null && a.group !== "advised");
  return (
    <div>
      <div className="ek-line ek-listhead">
        <span className="ek-cells">
          <span>Strategy</span>
          <span>Trades</span>
          <span>Net</span>
        </span>
      </div>
      <ul className="ek-list" aria-label="strategies">
        {group(
          "Trading",
          own.filter((a) => !a.retired),
        )}
        {group(
          "Retired",
          own.filter((a) => a.retired),
        )}
        {own.length > 0 && (
          <li className="ek-line ek-total">
            <span className="ek-cells">
              <b>{x.all.strategies === 1 ? "1 strategy" : `All ${fmtCount(x.all.strategies)} strategies`}</b>
              <span className="ey-n ek-count">{fmtCount(x.all.trades)}</span>
              <b className="ey-n">
                <Cash v={x.all.net} />
              </b>
            </span>
          </li>
        )}
        {group("Set apart, in no total", apart)}
        {trials.length > 0 && (
          <li className="ek-line is-old">
            <button type="button" className="ek-cells" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
              <span className="ek-who">
                <b>{plural(trials.length, "ended trial")}</b>
                <small>{open ? "hide them" : "show each"}</small>
                <span className="ek-chips">
                  <span className="chip">set apart</span>
                </span>
              </span>
            </button>
            <span aria-hidden="true">{open ? "⌃" : "⌄"}</span>
          </li>
        )}
        {open && trials.map(row)}
      </ul>
    </div>
  );
}

function Figures({ a }: { a: EarningsRecordArm }) {
  const m = a.money;
  const pct = `${((m.wins / m.trades) * 100).toFixed(0)}%`;
  const sets: Row[][] = [
    [
      { label: "Gross", value: <Cash v={m.gross} /> },
      { label: "Fees", value: <Cost v={m.fees} /> },
      { label: "Settlement fees", value: <Cost v={m.settlement} /> },
      { label: "Slippage", value: <Cost v={m.slippage} /> },
      { label: "Net", value: <Cash v={m.net} />, total: true },
    ],
    [
      { label: "Trades that made money", value: pct },
      { label: "Net per trade", value: <Cash v={a.perTrade} /> },
      { label: "Sessions with a close", value: fmtCount(a.days.length) },
    ],
    [
      { label: "Furthest below its high", value: a.furthest === 0 ? "never below" : <Cash v={a.furthest} /> },
      { label: "Below its high now", value: a.belowNow === 0 ? "at its high" : <Cash v={a.belowNow} /> },
      { label: `Worst session, ${shortDay(a.worstDay.date)}`, value: <Cash v={a.worstDay.net} /> },
    ],
  ];
  return (
    <div className="ek-figs">
      {sets.map((rows, i) => (
        <Rows key={i} rows={rows} />
      ))}
    </div>
  );
}

export const nameOf = (a: EarningsRecordArm) => (a.group === null ? strategyWords(a.strategy) : armWords(a.arm));
const Costs = () => <More to="/earnings/costs">Costs</More>;
// History counts the strategies alone, so a set-apart arm's trades are read on its own page.
const Trades = ({ a }: { a: EarningsRecordArm }) =>
  a.group === null ? <More to={`/earnings/history?strategy=${a.strategy}`}>Every closed trade</More> : null;

export function PathCard({ x, a, onPick }: { x: Record_; a: EarningsRecordArm; onPick: (arm: string) => void }) {
  return (
    <Card
      title="Running net, one strategy at a time"
      collapseKey="earnings-record-path"
      className="lv-12 ss-card"
      help={PATH_HELP}
      warnings={
        <>
          <span className="chip" title="The line moves only when a trade closes. What open trades are worth between sessions is not in it.">
            closed trades only
          </span>
          {a.flagged !== null && a.flagged > 0 && <span className="chip">every trade, flagged too</span>}
          <span className="chip">{nameOf(a)}</span>
        </>
      }
    >
      <div className="ek-two">
        <ArmsList x={x} on={a.arm} onPick={onPick} />
        <div className="ek-path">
          <Lead value={<Cash v={a.money.net} />} unit={`net, ${nameOf(a)}`}>
            {plural(a.money.trades, "trade")} closed, after every cost
          </Lead>
          {a.days.length < 2 ? (
            <div className="po-none">
              <b>{plural(a.money.trades, "trade")} closed, on 1 session</b>
              <p>A running line needs a second session with a close.</p>
            </div>
          ) : (
            <>
              <PathChart
                key={a.arm}
                path={a.days}
                changes={x.changes.map((c) => ({ ...c, key: changeWords(c.key) }))}
                colour="var(--accent-text)"
              />
              <Figures a={a} />
            </>
          )}
        </div>
      </div>
      <Foot>
        <More to={armHref("earnings", a.arm)}>{nameOf(a)}&apos;s own page</More>
        <Costs />
        <Trades a={a} />
      </Foot>
    </Card>
  );
}

/* --- report by report --------------------------------------------------------------------- */

const REPORT_HELP = help("One result a report", [
  [
    "A report",
    "A name and the session its trades were entered. Every strategy opens on the same names the same night, so a report is one draw, however many trades it held.",
  ],
  ["The bars", "Net after every cost, one bar a report, in the order they opened."],
  ["Middle report", "Half the reports did better and half did worse. An average can rest on one large result; this does not."],
]);
const WORST_HELP = help("Without its worst 3 reports", [
  [
    "What it is for",
    "How much of the result a few reports decide. It is not what the strategy would have made: nobody knew which three they would be.",
  ],
]);

const reportWords = (r: EarningsOneReport) => `${r.symbol}${r.entered === null ? "" : `, ${shortDay(r.entered)}`}`;

function ReportChips({ x, a }: { x: Record_; a: EarningsRecordArm }) {
  return (
    <>
      <span className="chip">{nameOf(a)}</span>
      {a.flagged !== null && a.flagged > 0 && (
        <span className="chip">{x.flagged?.counted === true ? "flagged counted" : "flagged left out"}</span>
      )}
    </>
  );
}

const NoReports = ({ x }: { x: Record_ }) => (
  <div className="po-none">
    <b>{x.error === null ? "No report to show" : "Which trades are flagged could not be read"}</b>
    <p>{x.error ?? "Every closed trade of this one is flagged and left out. Press the chip on the first card to count them."}</p>
  </div>
);

function ReportBars({ r, name }: { r: EarningsByReport; name: string }) {
  const max = Math.max(1, ...r.rows.map((e) => Math.abs(e.net)));
  return (
    <>
      <div
        className={`rc-bars ek-bars ${r.rows.length > 60 ? "is-many" : ""}`}
        role="img"
        aria-label={`${name}: net for each of ${plural(r.rows.length, "report")}, ${fmtCount(r.won)} made money`}
      >
        {r.rows.map((e, i) => (
          <span key={i} title={`${reportWords(e)}: ${fmtUsd(e.net)}`}>
            {e.net !== 0 && (
              <i
                className={e.net > 0 ? "is-worthless" : "is-stopped"}
                style={{ height: `${((Math.abs(e.net) / max) * 48).toFixed(1)}%` }}
              />
            )}
          </span>
        ))}
      </div>
      <div className="ek-ends ey-n" aria-hidden="true">
        {endsOf(r.rows).map((e, i) => (
          <span key={i}>{e.entered === null ? "" : shortDay(e.entered)}</span>
        ))}
      </div>
    </>
  );
}

export function ReportsCard({ x, a }: { x: Record_; a: EarningsRecordArm }) {
  const r = a.byReport;
  return (
    <Card
      title="One result a report"
      collapseKey="earnings-record-reports"
      className="fl-w6 pf-cq"
      help={REPORT_HELP}
      warnings={<ReportChips x={x} a={a} />}
    >
      {r === null ? (
        <NoReports x={x} />
      ) : (
        <>
          <Lead
            value={`${fmtCount(r.won)} of ${fmtCount(r.rows.length)}`}
            unit={`${r.rows.length === 1 ? "report" : "reports"} made money`}
          >
            in the order the trades opened
          </Lead>
          <ReportBars r={r} name={nameOf(a)} />
          <Rows
            rows={[
              { label: `Best, ${reportWords(r.best)}`, value: <Cash v={r.best.net} /> },
              { label: "Middle report", value: <Cash v={r.middle} /> },
              { label: `Worst, ${reportWords(r.worst[0]!)}`, value: <Cash v={r.worst[0]!.net} /> },
            ]}
          />
          <Legend
            items={[
              ["is-worthless", "made money"],
              ["is-stopped", "lost money"],
            ]}
          />
        </>
      )}
      <Foot>{a.group === null ? <Trades a={a} /> : <More to={armHref("earnings", a.arm)}>{nameOf(a)}&apos;s own page</More>}</Foot>
    </Card>
  );
}

export function WithoutCard({ x, a }: { x: Record_; a: EarningsRecordArm }) {
  const r = a.byReport;
  const n = r?.worst.length ?? 0;
  return (
    <Card
      title="Without its worst 3 reports"
      collapseKey="earnings-record-without"
      className="fl-w6 pf-cq"
      help={WORST_HELP}
      warnings={<ReportChips x={x} a={a} />}
    >
      {r === null ? (
        <NoReports x={x} />
      ) : r.rows.length <= n ? (
        <div className="po-none">
          <b>{plural(r.rows.length, "report")} so far</b>
          <p>With three taken out there would be nothing left to read.</p>
        </div>
      ) : (
        <>
          <Lead
            value={
              <span className="ek-quiet">
                <Cash v={r.without} />
              </span>
            }
            unit="net without them"
          >
            with them, {fmtUsd(r.net)}
          </Lead>
          <Rows
            rows={[
              { label: "Net", value: <Cash v={r.net} /> },
              ...r.worst.map((e) => ({ label: `Take out ${reportWords(e)}`, value: <Cash v={e.net === 0 ? 0 : -e.net} /> })),
              { label: `Net without the ${n}`, value: <Cash v={r.without} />, total: true },
            ]}
          />
        </>
      )}
      <Foot>
        <More to={armHref("earnings", a.arm)}>{nameOf(a)}&apos;s own page</More>
      </Foot>
    </Card>
  );
}

/* --- the page ----------------------------------------------------------------------------- */

export function EarningsRecord(p: EarningsRecordProps) {
  const [params, setParams] = useSearchParams();
  const flagged = params.get("flagged") === "1";
  const { data: x, isError } = useEarningsRecord({ era: p.era, flagged });
  // An old link to one strategy's board opens that strategy's page.
  const target = armParamTarget(params, (name) => armHref("earnings", name));
  if (target !== null) return <Navigate to={target} replace />;
  const set = (key: string, value: string | null) => {
    const next = new URLSearchParams(params);
    if (value === null) next.delete(key);
    else next.set(key, value);
    setParams(next, { replace: true });
  };
  const a = x?.arms.find((v) => v.arm === params.get("on")) ?? x?.arms[0];
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">
      <Section concept="hist" tag={null} question="Which record is this?">
        <Head p={p} />
      </Section>
      {x === undefined ? (
        <Section concept="edge" tag={null} question="Is any strategy clearly making money after costs?">
          <Card title="Net as a share of the money at risk" className="lv-12">
            {isError ? (
              <div className="po-none">
                <b>The record could not be read</b>
                <p>The page tries again every two minutes.</p>
              </div>
            ) : (
              <CardWait shape="page" />
            )}
          </Card>
        </Section>
      ) : (
        <>
          <Section concept="edge" tag={null} question="Is any strategy clearly making money after costs?">
            <ShareCard x={x} onFlagged={() => set("flagged", flagged ? null : "1")} />
          </Section>
          {a !== undefined && (
            <>
              <Section concept="stand" tag={null} question="How did each one get here?">
                <PathCard x={x} a={a} onPick={(arm) => set("on", arm)} />
              </Section>
              <Section concept="risk" tag={null} question="Does it rest on a few reports?">
                <ReportsCard x={x} a={a} />
                <WithoutCard x={x} a={a} />
              </Section>
            </>
          )}
        </>
      )}
    </div>
  );
}

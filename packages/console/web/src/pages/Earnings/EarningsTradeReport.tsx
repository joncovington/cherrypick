/**
 * Earnings' report tab: where one arm's money went, how it built up, what its worst losses share, which trades
 * did better or worse, and whether any of that is worth a test. One arm at a time: the list is where it is
 * picked, and every card reads it. Paper only (`/api/earnings/trade-report`, the module's nightly file).
 */
import { useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import type { EarningsReport, EarningsReportArm, EarningsReportTrade, EarningsSplitKey } from "@console/shared";
import { earningsArmName } from "@console/shared";
import { useEarningsTradeReport } from "../../lib/api";
import { fmtCount, plural } from "../../lib/format";
import { roundAxis, tickWord, ticksOf } from "../../lib/meicRecord";
import { SPLIT_WORDS, STANDING, WHY, groupWords } from "../../lib/earningsReport";
import { armWords, reasonWords } from "../../lib/earningsToday";
import { CardWait } from "../../components/CardWait";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { fmtUsd, fmtUsdPlain } from "../../components/summary/kit";
import { useOpenParam } from "../Backtest/CardLightbox";
import { BoxOpen, FliesBoxHost } from "../Flies/FliesBoxes";
import { Lead } from "../Live/PortfolioCards";
import { AxisWords } from "../Meic/MeicRecord";
import { Rail, Rules } from "../Meic/MeicReport";
import { Cash, Fig, Foot, IntegrityChip, More, ZeroBar } from "../Meic/SummarySlide";
import { Legend, NR, Rows, help, moneyRows, shortDay } from "./EarningsParts";

const pct = (v: number | null) => (v === null ? NR : `${v.toFixed(0)}%`);
const Arm = ({ own }: { own: EarningsReportArm }) => <span className="chip">{armWords(own.arm)}</span>;
/** The strategy an arm trades, for the pages that filter by it. */
const strategyOf = (arm: string) => {
  const { name, twinOf } = earningsArmName(arm);
  return twinOf ?? name;
};
const Trades = ({ own }: { own: EarningsReportArm }) => <More to={`/earnings/history?strategy=${strategyOf(own.arm)}`}>Closed trades</More>;
const named = (t: EarningsReportTrade) => `${t.symbol}${t.entered === null ? "" : `, ${shortDay(t.entered)}`}`;

/* --- the head card --------------------------------------------------------------------- */

const HEAD_HELP = help("Which record this is", [
  [
    "One arm at a time",
    "A strategy, or a copy of one with a rule changed. They trade the same names, so they are never added together here.",
  ],
  [
    "Since when",
    "Only trades entered since the last change to what an entry or an exit means. An older trade was made under other rules, and would answer a different question.",
  ],
  ["When it is written", "Once a trading day, after the close. A trade counts on the session it closed."],
]);

export interface EarningsReportProps {
  integrity?: ReactNode;
  integrityAttention?: boolean;
}

function Head({ p, x }: { p: EarningsReportProps; x: EarningsReport | undefined }) {
  const [open, setOpen] = useState(false);
  return (
    <Card
      title="Earnings"
      collapseKey="earnings-report-head"
      className="is-head lv-12 mt-head"
      help={HEAD_HELP}
      warnings={
        <>
          <span className="chip">one arm at a time</span>
          {typeof x?.start === "string" && <span className="chip">trades entered since {shortDay(x.start)}</span>}
          <IntegrityChip p={p} open={open} onToggle={() => setOpen((v) => !v)} />
        </>
      }
    >
      {open ? <div className="mt-integrity-body">{p.integrity}</div> : null}
    </Card>
  );
}

/* --- where the money went ---------------------------------------------------------------- */

const MONEY_HELP = help("Every trade, worst to best", [
  ["The bars", "Each closed trade of the arm picked, after every cost, from the largest loss to the largest win."],
  ["Biggest fall from a high", "How far the running net fell from its best, session by session."],
  [
    "Three largest, of losses",
    "The three largest losses as a share of all the money the losers lost. When it is most of it, a few reports decide the result.",
  ],
  [
    "Net if losses stopped at the credit",
    "The net had every loser stopped at a loss equal to the credit it opened for. It is a size for the problem, not a rule: a stock that gaps at the open passes any stop. A trade opened for a debit has no such figure.",
  ],
]);

function SortedBars({ rows }: { rows: EarningsReportTrade[] }) {
  const n = rows.length;
  const nets = rows.map((r) => r.net);
  const ticks = ticksOf(Math.min(0, ...nets), Math.max(0, ...nets));
  const [lo, hi] = [ticks[0]!, ticks[ticks.length - 1]!];
  const y = (v: number) => ((hi - v) / (hi - lo)) * 100;
  const lost = nets.filter((v) => v < 0).length;
  const won = nets.filter((v) => v > 0).length;
  return (
    <div>
      <Plot ticks={ticks} y={y} className="mr-area" said={`every trade's net from worst to best: ${lost} lost and ${won} won`}>
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          <Grid ticks={ticks} y={y} />
          {rows.map((r, i) => (
            <rect
              key={i}
              className={r.net < 0 ? "er-lost" : "er-won"}
              x={(i / n) * 100}
              width={(100 / n) * 0.78}
              y={Math.min(y(r.net), y(0))}
              height={Math.abs(y(r.net) - y(0))}
            >
              <title>
                {named(r)} {fmtUsd(r.net)}
              </title>
            </rect>
          ))}
        </svg>
      </Plot>
      <div className="rc-x" aria-hidden="true">
        <span className="is-first" style={{ left: 0 }}>
          worst
        </span>
        <span className="is-last" style={{ left: "100%" }}>
          best
        </span>
      </div>
      <Legend
        items={[
          ["is-stopped", `lost, ${plural(lost, "trade")}`],
          ["is-worthless", `won, ${plural(won, "trade")}`],
        ]}
      />
    </div>
  );
}

function Plot({
  ticks,
  y,
  said,
  className = "",
  children,
}: {
  ticks: number[];
  y: (v: number) => number;
  said: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <div className="rc-plot">
      <div className="rc-y" aria-hidden="true">
        {ticks.map((t) => (
          <span key={t} style={{ top: `${y(t)}%` }}>
            {tickWord(t)}
          </span>
        ))}
      </div>
      <div className={`rc-area ${className}`} role="img" aria-label={said}>
        {children}
      </div>
    </div>
  );
}

const Grid = ({ ticks, y }: { ticks: number[]; y: (v: number) => number }) => (
  <>
    {ticks.map((t) => (
      <line key={t} className={t === 0 ? "is-zero" : undefined} x1="0" x2="100" y1={y(t)} y2={y(t)} />
    ))}
  </>
);

export function ArmList({ x, on, onPick }: { x: EarningsReport; on: string; onPick: (arm: string) => void }) {
  return (
    <Rail
      heads={["Arm", "Closed trades"]}
      on={on}
      onPick={onPick}
      lines={x.arms.map((a) => ({
        key: a.arm,
        name: armWords(a.arm),
        chip: a.trades < x.needed ? "too few" : undefined,
        value: fmtCount(a.trades),
        apart: a.apart,
      }))}
    />
  );
}

export function MoneyCard({ x, own, onPick }: { x: EarningsReport; own: EarningsReportArm; onPick: (arm: string) => void }) {
  const lb = useOpenParam("fills");
  const cash = (v: number | null) => (v === null ? NR : <Cash v={v} />);
  const m = own.money;
  const rules = { mode: "paper" as const, rules: own.rules, fills: own.fills, caveat: own.caveat, reason: null };
  return (
    <Card
      title="Every trade, worst to best"
      collapseKey="earnings-report-money"
      className="lv-12 ss-card"
      help={MONEY_HELP}
      warnings={
        <>
          <Arm own={own} />
          {!own.credit && (
            <WarnChip tone="plain" label="debit: no entry, exit" title="Opened for a debit">
              <p>The report saves an entry and an exit only for a trade opened for a credit. The gross, each cost and the net are whole.</p>
            </WarnChip>
          )}
          {own.noNet > 0 && (
            <WarnChip label={`${fmtCount(own.noNet)} with no net`} title="No total is given">
              <p>{plural(own.noNet, "closed trade")} here recorded no net, so a total would leave money out.</p>
            </WarnChip>
          )}
          {own.last !== null && <span className="chip">to {shortDay(own.last)}</span>}
          {own.caveat !== null && (
            <WarnChip label="paper fills run optimistic" title="Modeled fills">
              <p>{own.caveat}</p>
            </WarnChip>
          )}
        </>
      }
    >
      <div className="mr-two">
        <ArmList x={x} on={own.arm} onPick={onPick} />
        <div>
          <Lead value={cash(m.net)} unit="net">
            {plural(own.trades, "trade")} closed in {plural(own.sessions, "session")}, after every cost
          </Lead>
          <div className="mr-sorted">
            <div>
              {own.sorted.length > 0 && <SortedBars rows={own.sorted} />}
              <dl className="mt-figs ey-figs eh-days er-figs">
                <Fig label="Trades that made money">{pct(own.won)}</Fig>
                <Fig label="Won for each $1 lost">{own.profitFactor === null ? NR : fmtUsdPlain(own.profitFactor)}</Fig>
                <Fig label="Biggest fall from a high">{own.fall === null ? NR : fmtUsdPlain(own.fall)}</Fig>
                <Fig label="Three largest, of losses">{pct(own.topThree)}</Fig>
              </dl>
            </div>
            <div>
              <Rows rows={moneyRows(m)} />
              <Rows
                rows={[
                  { label: "Average win", value: cash(own.avgWin) },
                  { label: "Average loss", value: cash(own.avgLoss) },
                  { label: "Net if losses stopped at the credit", value: cash(own.capped) },
                ]}
              />
            </div>
          </div>
        </div>
      </div>
      <Foot>
        <Trades own={own} />
        <More to="/earnings/costs">Costs</More>
        <BoxOpen lb={lb} id="rules">
          Rules and fills
        </BoxOpen>
      </Foot>
      <FliesBoxHost
        lb={lb}
        boxes={[{ id: "rules", kicker: "Earnings report", title: "Rules and fills", tabs: [], body: () => <Rules r={rules} /> }]}
      />
    </Card>
  );
}

/* --- how it built up ------------------------------------------------------------------- */

const LINE_HELP = help("Running net, trade by trade", [
  [
    "The line",
    "The net added up one trade at a time, in the order they closed. Its last point is the net above, unless a trade has no net: then the line stops before that day.",
  ],
  ["The marks", "The three worst trades and the best, by the same numbers as the list under the chart."],
]);

export function LineCard({ own }: { own: EarningsReportArm }) {
  const { points, marks } = own;
  const nets = points.map((p) => p.running);
  const ticks = ticksOf(Math.min(0, ...nets), Math.max(0, ...nets));
  const [lo, hi] = [ticks[0]!, ticks[ticks.length - 1]!];
  const y = (v: number) => ((hi - v) / (hi - lo)) * 100;
  const x = (i: number) => (points.length < 2 ? 0 : (i / (points.length - 1)) * 100);
  const days = [0, 0.5, 1].map((s) => ({ at: s * 100, day: points[Math.round((points.length - 1) * s)]?.day ?? null }));
  return (
    <Card
      title="Running net, trade by trade"
      collapseKey="earnings-report-line"
      className="lv-12 ss-card"
      help={LINE_HELP}
      warnings={
        <>
          <Arm own={own} />
          {own.stopsBefore !== null && (
            <WarnChip label={`stops before ${shortDay(own.stopsBefore)}`} title="The line stops">
              <p>A trade closed that day recorded no net, so the running net after it is not known.</p>
            </WarnChip>
          )}
        </>
      }
    >
      {points.length < 2 ? (
        <p className="ts-empty">
          {own.stopsBefore === null
            ? "the line starts with the second closed trade"
            : `no line: a trade closed ${shortDay(own.stopsBefore)} has no net`}
        </p>
      ) : (
        <>
          <Plot ticks={ticks} y={y} said={`running net over ${points.length} trades, ending ${fmtUsd(points.at(-1)!.running)}`}>
            <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
              <Grid ticks={ticks} y={y} />
              <polyline className="er-line" points={points.map((p, i) => `${x(i).toFixed(2)},${y(p.running).toFixed(2)}`).join(" ")} />
            </svg>
            {marks.map((m, k) => (
              <i
                key={m.at}
                className={`er-mark ${m.net > 0 ? "er-won" : "er-lost"}`}
                style={{ left: `${x(m.at)}%`, top: `${y(points[m.at]!.running)}%` }}
                title={`${named(m)} ${fmtUsd(m.net)}`}
              >
                <b>{k + 1}</b>
              </i>
            ))}
          </Plot>
          <div className="rc-x" aria-hidden="true">
            {days.map((d) => (
              <span key={d.at} className={d.at === 0 ? "is-first" : d.at === 100 ? "is-last" : undefined} style={{ left: `${d.at}%` }}>
                {d.day === null ? "" : shortDay(d.day)}
              </span>
            ))}
          </div>
          <Legend
            items={[
              ["er-key", "running net"],
              ["is-stopped", "the worst trades"],
              ["is-worthless", "the best"],
            ]}
          />
          <ol className="er-marks">
            {marks.map((m, k) => (
              <li key={m.at}>
                <span>{k + 1}</span>
                <b>{m.symbol}</b>
                <small>{m.entered === null ? "" : shortDay(m.entered)}</small>
                <b>
                  <Cash v={m.net} />
                </b>
              </li>
            ))}
          </ol>
        </>
      )}
      <Foot>
        <More to="/earnings/performance">Performance</More>
      </Foot>
    </Card>
  );
}

/* --- the worst losses ------------------------------------------------------------------- */

const LOSS_HELP = help("The largest losses", [
  ["The readings", "What was known when each was entered, by the groups the next card compares. A reading that was never saved is n/r."],
  [
    "The two ratios",
    "IV to usual move is the price of the options against how much the stock usually swings. Expected to past move is the move they priced in for the report against its average move on past ones.",
  ],
  ["Times credit", "The loss after every cost over the credit the trade opened for."],
]);
const READ: readonly EarningsSplitKey[] = [
  "iv_rv_ratio",
  "dispersion",
  "implied_vs_avg_actual",
  "capital_at_risk",
  "expected_move_method",
  "timing",
];

export function LossCard({ own }: { own: EarningsReportArm }) {
  const n = own.losses.length;
  const word = (k: EarningsSplitKey, v: string | null | undefined) => (v === null || v === undefined ? NR : groupWords(k, v));
  return (
    <Card
      title={n < 2 ? "The largest losses" : `The ${["two", "three", "four", "five"][n - 2] ?? fmtCount(n)} largest losses`}
      collapseKey="earnings-report-losses"
      className="lv-12 ss-card"
      help={LOSS_HELP}
      warnings={
        <>
          <Arm own={own} />
          <span className="chip">readings taken at entry</span>
        </>
      }
    >
      {n === 0 ? (
        <p className="ts-empty">none has lost yet</p>
      ) : (
        <>
          <div className="er-loss mr-head">
            <span>Trade</span>
            <span>How it ended</span>
            {READ.map((k) => (
              <span key={k} className="er-read">
                {SPLIT_WORDS[k]}
              </span>
            ))}
            <span className="er-times">Times credit</span>
            <span>Net</span>
          </div>
          <ul className="mr-list">
            {own.losses.map((l, i) => (
              <li key={i} className="er-loss">
                <span>
                  <b className="ey-id">{l.symbol}</b>
                  <small>
                    {l.entered === null ? "entry n/r" : shortDay(l.entered)}
                    {l.closed === null ? "" : ` to ${shortDay(l.closed)}`}
                  </small>
                </span>
                <span>{reasonWords(l.reason)}</span>
                {READ.map((k) => (
                  <span key={k} className="er-read">
                    <small>{SPLIT_WORDS[k]}</small>
                    {word(k, l.readings[k])}
                  </span>
                ))}
                <span className="er-times rc-n">{l.timesCredit === null ? NR : `${l.timesCredit.toFixed(1)}×`}</span>
                <b className="rc-n">
                  <Cash v={l.net} />
                </b>
              </li>
            ))}
          </ul>
        </>
      )}
      <Foot>
        <Trades own={own} />
      </Foot>
    </Card>
  );
}

/* --- every group ----------------------------------------------------------------------- */

const GROUP_HELP = help("Every group", [
  [
    "Split by",
    "The same trades divided one way at a time, so the groups of each split, with the ones not recorded, add up to all of them. Beside each split is how many of its groups hold enough trades to read.",
  ],
  ["Under 30", "Too few to say anything. Its figures are shown gray and it is never listed as a lead."],
  ["Known after", "How a trade ended is not known when it opens, so no rule can use it."],
  [
    "The two ratios",
    "IV to usual move is the price of the options against how much the stock usually swings. Expected to past move is the move they priced in for the report against its average move on past ones.",
  ],
]);

/** Said in place of the groups and the leads while an arm has too few trades. */
function TooFew({ x, own, onPick }: { x: EarningsReport; own: EarningsReportArm; onPick: (arm: string) => void }) {
  const enough = x.arms.find((a) => a.trades >= x.needed);
  const n = own.trades - own.noNet;
  return (
    <div className="er-few">
      <b>
        {fmtCount(n)} of {fmtCount(x.needed)} closed trades
      </b>
      <p>
        {armWords(own.arm)} needs {fmtCount(x.needed - n)} more before its trades are split into groups or any test is listed.
      </p>
      <span className="cg-bar" role="img" aria-label={`${n} of ${x.needed} trades`}>
        <i style={{ width: `${Math.min(100, (n / x.needed) * 100).toFixed(0)}%` }} />
      </span>
      {enough !== undefined && (
        <button type="button" className="btn mr-open" onClick={() => onPick(enough.arm)}>
          Read {armWords(enough.arm)}
        </button>
      )}
    </div>
  );
}

export function GroupCard({ x, own, onPick }: { x: EarningsReport; own: EarningsReportArm; onPick: (arm: string) => void }) {
  const [on, setOn] = useState<EarningsSplitKey>("dispersion");
  const card = (body: ReactNode) => (
    <Card
      title="Every group"
      collapseKey="earnings-report-groups"
      className="lv-12 ss-card"
      help={GROUP_HELP}
      warnings={
        <>
          <Arm own={own} />
          {own.splits === null && <span className="chip">too few trades</span>}
        </>
      }
    >
      {body}
      <Foot>
        <More to="/earnings/screening">Screening</More>
      </Foot>
    </Card>
  );
  if (own.splits === null) return card(<TooFew x={x} own={own} onPick={onPick} />);
  const shown = own.splits.find((s) => s.key === on) ?? own.splits[0];
  if (shown === undefined) return card(<p className="ts-empty">the report holds no groups</p>);
  // One scale for every split, set by the groups large enough to read, so a bar means the same on each.
  const axis = roundAxis([own.perTrade ?? 0, ...own.splits.flatMap((s) => s.groups.filter((g) => !g.thin).map((g) => g.perTrade ?? 0))]);
  const bar = (v: number | null, thin = false) => (
    <span className={thin ? "er-thin" : undefined}>
      <ZeroBar v={v === null ? null : Math.max(-axis, Math.min(axis, v))} max={axis} />
    </span>
  );
  const cash = (v: number | null) => (v === null ? NR : <Cash v={v} />);
  return card(
    <div className="mr-two">
      <Rail
        heads={["Split by", `Groups of ${x.groupNeeds}+`]}
        on={shown.key}
        onPick={(k) => setOn(k as EarningsSplitKey)}
        lines={own.splits.map((s) => ({
          key: s.key,
          name: SPLIT_WORDS[s.key],
          chip: s.after ? "known after" : undefined,
          value: `${fmtCount(s.groups.filter((g) => !g.thin).length)} of ${fmtCount(s.groups.length)}`,
        }))}
      />
      <div>
        <div className="er-group mr-head">
          <span>{SPLIT_WORDS[shown.key]}</span>
          <span className="er-ses">Sessions</span>
          <span className="er-n">Trades</span>
          <span />
          <span className="er-won-pct">Won</span>
          <span>Net per trade</span>
          <span className="er-net">Net</span>
        </div>
        <ul className="mr-list">
          {shown.groups.map((g) => (
            <li key={g.key} className={`er-group ${g.thin ? "is-thin" : ""}`}>
              <span>
                <b>{groupWords(shown.key, g.key)}</b>
                {g.thin && <span className="chip">under {x.groupNeeds}</span>}
              </span>
              <span className="er-ses rc-n">{fmtCount(g.sessions)}</span>
              <span className="er-n rc-n">{fmtCount(g.trades)}</span>
              {bar(g.perTrade, g.thin)}
              <span className="er-won-pct rc-n">{pct(g.won)}</span>
              <b className="rc-n">{cash(g.perTrade)}</b>
              <span className="er-net rc-n">{cash(g.net)}</span>
            </li>
          ))}
          {shown.none !== null && (
            <li className="er-group is-thin is-none">
              <span>not recorded</span>
              <span className="er-ses" />
              <span className="er-n rc-n">{fmtCount(shown.none.trades)}</span>
              <span />
              <span className="er-won-pct" />
              <span />
              <span className="er-net rc-n">{cash(shown.none.net)}</span>
            </li>
          )}
          <li className="er-group is-total">
            <span>
              <b>All</b>
            </span>
            <span className="er-ses rc-n">{fmtCount(own.sessions)}</span>
            <span className="er-n rc-n">{fmtCount(own.trades)}</span>
            {bar(own.perTrade)}
            <span className="er-won-pct rc-n">{pct(own.won)}</span>
            <b className="rc-n">{cash(own.perTrade)}</b>
            <span className="er-net rc-n">{cash(own.money.net)}</span>
          </li>
        </ul>
        <div className="er-group er-axis">
          <AxisWords axis={axis} />
        </div>
        <Legend
          items={[
            ["is-worthless", "made money a trade"],
            ["is-stopped", "lost money a trade"],
            ["rg-gray", `under ${x.groupNeeds} trades or not recorded`],
          ]}
        />
      </div>
    </div>,
  );
}

/* --- worth testing --------------------------------------------------------------------- */

const LEAD_HELP = help("Groups a test could be declared on", [
  [
    "What is listed",
    "A group large enough to read that lost money on average, and the best of the large ones in each split where it beat the arm's own average. One that is both is listed once, as a loser.",
  ],
  [
    "Standing",
    "In a forward test means a declared filter that skips this group is being scored on later trades of its own. Not adopted means no declared filter skips exactly this group; one that reads two things at once may still touch it.",
  ],
  [
    "A lead, never advice",
    "These trades suggested the rule, so they cannot also prove it. Splitting the same trades six ways always turns up something that looks good.",
  ],
]);

export function LeadCard({ x, own }: { x: EarningsReport; own: EarningsReportArm }) {
  const { leads } = own;
  if (leads === null) return null;
  return (
    <Card
      title="Groups a test could be declared on"
      collapseKey="earnings-report-leads"
      className="lv-12 ss-card"
      help={LEAD_HELP}
      warnings={
        <>
          <Arm own={own} />
          <span className="chip">a lead, never advice</span>
        </>
      }
    >
      <Lead value={fmtCount(leads.rows.length)} unit={leads.rows.length === 1 ? "group listed" : "groups listed"}>
        only a group of {x.groupNeeds} trades or more can be listed, and {leads.big} of {leads.of} are that large
      </Lead>
      {leads.rows.length > 0 && (
        <>
          <div className="er-lead mr-head">
            <span>Group</span>
            <span className="er-why">Why listed</span>
            <span className="er-n">Trades</span>
            <span className="er-won-pct">Won</span>
            <span>Net per trade</span>
            <span>Standing</span>
          </div>
          <ul className="mr-list">
            {leads.rows.map((l) => (
              <li key={`${l.why}${l.split}${l.key}`} className="er-lead">
                <span>
                  <b>{groupWords(l.split, l.key)}</b>
                  <small>{SPLIT_WORDS[l.split]}</small>
                </span>
                <span className="er-why">{WHY[l.why]}</span>
                <span className="er-n rc-n">{fmtCount(l.trades)}</span>
                <span className="er-won-pct rc-n">{pct(l.won)}</span>
                <b className="rc-n">
                  <Cash v={l.perTrade} />
                </b>
                <span className="er-stand">
                  {l.status === "not adopted" ? (
                    <span className="chip">{STANDING[l.status]}</span>
                  ) : (
                    <WarnChip tone="plain" label={STANDING[l.status]} title={SPLIT_WORDS[l.split]}>
                      <p>{l.reason ?? "The report gives no reason."}</p>
                    </WarnChip>
                  )}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
      <Foot>
        <More to="/earnings/changes">Changes</More>
        <More to="/backtest">Backtest</More>
      </Foot>
    </Card>
  );
}

/* --- the tab ----------------------------------------------------------------------------- */

export function EarningsTradeReport(p: EarningsReportProps) {
  const [params, setParams] = useSearchParams();
  const q = useEarningsTradeReport(params.get("arm"));
  const x = q.data;
  const own = x?.own ?? null;
  const pick = (arm: string) => {
    const next = new URLSearchParams(params);
    next.set("arm", arm);
    setParams(next, { replace: true });
  };
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">
      <Section concept="stand" tag={null} question="Which record is this?">
        <Head p={p} x={x} />
      </Section>
      {q.isError && <p className="ts-empty">the read failed: {q.error instanceof Error ? q.error.message : "unknown error"}</p>}
      {q.isLoading && <CardWait shape="page" />}
      {x !== undefined && own === null && <p className="ts-empty">{x.reason}</p>}
      {x !== undefined && own !== null && (
        <>
          <Section concept="income" tag={null} question="Where did the money go?">
            <MoneyCard x={x} own={own} onPick={pick} />
          </Section>
          <Section concept="hist" tag={null} question="How did it build up?">
            <LineCard own={own} />
          </Section>
          <Section concept="hist" tag={null} question="What do the worst losses share?">
            <LossCard own={own} />
          </Section>
          <Section concept="hist" tag={null} question="Which trades did better or worse?">
            <GroupCard x={x} own={own} onPick={pick} />
          </Section>
          {own.leads !== null && (
            <Section concept="hist" tag={null} question="Is anything worth testing?">
              <LeadCard x={x} own={own} />
            </Section>
          )}
        </>
      )}
    </div>
  );
}

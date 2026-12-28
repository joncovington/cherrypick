/**
 * Earnings' costs tab: what fees, settlement fees and slippage took from the closed trades, which strategies
 * cost the most to trade, which can carry it, where it lands and whether it has changed
 * (`/api/earnings/costs`). The strategy picked in the first card is what the last three read; the two that
 * compare strategies always show every one.
 */
import type { ReactNode } from "react";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import type { EarningsCosts as Costs, EarningsCostScope, EarningsCostSum, EarningsCostWay } from "@console/shared";
import { CardWait } from "../../components/CardWait";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { useEarningsCosts } from "../../lib/api";
import {
  KINDS,
  STATE_WORDS,
  byNet,
  byPremium,
  carryWords,
  dollars,
  kindsOf,
  monthWords,
  pct1,
  premiumWords,
  shareRows,
  stepsOf,
} from "../../lib/earningsCosts";
import { exitWords } from "../../lib/earningsDecisions";
import { armWords, spread, strategyWords } from "../../lib/earningsToday";
import { fmtCount, plural } from "../../lib/format";
import { axisFrom } from "../../lib/meicCosts";
import { Lead } from "../Live/PortfolioCards";
import { Facts } from "../Meic/MeicRecord";
import { Rail } from "../Meic/MeicReport";
import { Cash, Cost, Foot, IntegrityChip, More } from "../Meic/SummarySlide";
import { NR, help, shortDay } from "./EarningsParts";

export interface EarningsCostsProps {
  era: string | null;
  pickers?: ReactNode;
  integrity?: ReactNode;
  integrityAttention?: boolean;
}

const ALL = "all";
export const nameOf = (s: Pick<EarningsCostScope, "strategy">) => (s.strategy === null ? "All strategies" : strategyWords(s.strategy));

const tradesOf = (s: Pick<EarningsCostScope, "strategy">) => `/earnings/history${s.strategy === null ? "" : `?strategy=${s.strategy}`}`;

/* --- small parts ----------------------------------------------------------------------- */

function Estimate() {
  return (
    <WarnChip label="slippage is an estimate" title="Slippage is an estimate">
      <p>
        Paper fills are priced at the middle, so slippage is charged apart, as a share of the gap between bid and ask on each leg. No real
        order was filled. Fees come from the broker&apos;s fee schedule.
      </p>
    </WarnChip>
  );
}

function OlderExits({ s, midFrom }: { s: EarningsCostScope; midFrom: string }) {
  return s.ways.older.trades === 0 ? null : (
    <WarnChip tone="plain" label="older exits: spread in the price" title="Exits before the change">
      <p>
        {plural(s.ways.older.trades, "trade")} entered before {shortDay(midFrom)} closed at the worse side of each quote, so what the exit
        gave up is already in gross and is not charged again.
      </p>
    </WarnChip>
  );
}

function NoRecord({ s }: { s: EarningsCostSum }) {
  return s.notSplitTrades === 0 ? null : (
    <WarnChip label={`${plural(s.notSplitTrades, "trade")}: no slippage record`} title="Fees and slippage not split">
      <p>The first trades recorded one cost for fees and slippage together. It is in every total, on a line of its own.</p>
    </WarnChip>
  );
}

const Whose = ({ s }: { s: EarningsCostScope }) => <span className="chip">{nameOf(s)}</span>;

function CostLegend({ s, more }: { s: EarningsCostSum; more?: ReactNode }) {
  return (
    <ul className="mt-legend ey-legend" aria-label="legend">
      {kindsOf(s.notSplitTrades).map(([k, name, cls]) => (
        <li key={k}>
          <i className={cls} />
          {name}
        </li>
      ))}
      {more}
    </ul>
  );
}

/* --- the head card --------------------------------------------------------------------- */

const HEAD_HELP = help("Which record this is", [
  [
    "Closed trades",
    "The paper ledger's closed trades, by the session each was entered. An open trade has not paid to get out yet, so it is left out.",
  ],
  [
    "Eras",
    "The rules and the way fills are charged changed between eras. All history adds them together, so read it as a sum, not a trend.",
  ],
]);

function Head({ p, x }: { p: EarningsCostsProps; x: Costs | undefined }) {
  const [open, setOpen] = useState(false);
  return (
    <Card
      title="Earnings"
      collapseKey="earnings-costs-head"
      className="is-head lv-12 mt-head"
      help={HEAD_HELP}
      warnings={
        <>
          {x === undefined ? null : x.since === null ? (
            <span className="chip chip-warn">eras pooled</span>
          ) : (
            <span className="chip">since {shortDay(x.since)}</span>
          )}
          <IntegrityChip p={p} open={open} onToggle={() => setOpen((v) => !v)} />
        </>
      }
    >
      <div className="mt-pickers">{p.pickers}</div>
      {open ? <div className="mt-integrity-body">{p.integrity}</div> : null}
    </Card>
  );
}

/* --- what costs took ------------------------------------------------------------------- */

const TOOK_HELP = help("What costs took", [
  [
    "The strategies",
    "Pick one to read it here and in the last three cards. The set-apart arms repeat trades already made, so none is in a total.",
  ],
  ["Gross to net", "Entries and exits add up to gross. Each cost then starts where the last one ended, down to the net."],
  ["Of the gross", "What share of the gain before costs each cost took. Over 100% means costs took all of it and more."],
  [
    "Net at twice the slippage",
    "The net if each trade were charged its slippage a second time. An older exit has none of its own to charge again: what it gave up is in its price. Slippage is the part nobody has measured, so a net that turns negative here rests on the estimate being right.",
  ],
]);

function Steps({ s }: { s: EarningsCostSum }) {
  const steps = stepsOf(s);
  const lo = Math.min(0, ...steps.map((t) => Math.min(t.from, t.to)));
  const hi = Math.max(1, ...steps.map((t) => Math.max(t.from, t.to)));
  const at = (v: number) => ((v - lo) / (hi - lo)) * 100;
  return (
    <ul className="mc-steps" aria-label="from gross to net">
      {steps.map((t) => {
        const [a, b] = [Math.min(t.from, t.to), Math.max(t.from, t.to)];
        return (
          <li key={t.name} className={t.total ? "is-total" : undefined}>
            <span>{t.name}</span>
            <span className="mc-track" aria-hidden="true">
              <i className="mc-zero" style={{ left: `${at(0).toFixed(2)}%` }} />
              {t.value !== null && t.value !== 0 && (
                <i className={t.cls} style={{ left: `${at(a).toFixed(2)}%`, width: `max(${(at(b) - at(a)).toFixed(2)}%, 2px)` }} />
              )}
            </span>
            <span className="rc-n">
              <Cash v={t.value} />
            </span>
          </li>
        );
      })}
    </ul>
  );
}

export function TookCard({ x, s, onPick }: { x: Costs; s: EarningsCostScope; onPick: (strategy: string | null) => void }) {
  const m = s.sum;
  const said = `${dollars(m.cost)} on ${plural(m.trades, "trade")}, ${dollars(m.costEach)} a trade`;
  return (
    <Card
      title="What costs took"
      collapseKey="earnings-costs-took"
      className="lv-12 ss-card"
      help={TOOK_HELP}
      warnings={
        <>
          <NoRecord s={m} />
          {x.apart.length > 0 && <span className="chip">set-apart trades left out</span>}
          <OlderExits s={s} midFrom={x.midFrom} />
          <Estimate />
        </>
      }
    >
      <div className="mr-two">
        <Rail
          heads={["Strategy", "Trades"]}
          lines={x.scopes.map((v) => ({ key: v.strategy ?? ALL, name: nameOf(v), value: fmtCount(v.sum.trades) }))}
          on={s.strategy ?? ALL}
          onPick={(k) => onPick(k === ALL ? null : k)}
        />
        <div>
          {s.shares === null ? (
            <Lead
              value={dollars(m.cost)}
              unit={m.gross < 0 ? "in costs, on top of a loss before them" : "in costs, with no gain to take them from"}
            >
              {plural(m.trades, "trade")}, {dollars(m.costEach)} a trade
            </Lead>
          ) : (
            <Lead value={pct1(s.shares.all)} unit="of the gross went to costs">
              {said}
            </Lead>
          )}
          <div className="ec-two">
            <div>
              <Facts
                rows={[
                  ["Entries", <Cash key="e" v={m.entry} />],
                  ["Exits", <Cash key="x" v={m.exit} />],
                ]}
              />
              <Steps s={m} />
            </div>
            <div>
              {s.shares !== null && (
                <>
                  <p className="ec-sub">Each cost, of the gross</p>
                  <Facts rows={shareRows(s)} />
                </>
              )}
              <p className="ec-sub">Two more readings</p>
              <Facts
                rows={[
                  ["Costs, of the premium", pct1(m.ofPremium)],
                  ["Net at twice the slippage", <Cash key="t" v={s.twice} />],
                ]}
              />
            </div>
          </div>
        </div>
      </div>
      <Foot>
        <More to={tradesOf(s)} n={m.trades}>
          Closed trades
        </More>
        <More to="/earnings/performance">Performance</More>
      </Foot>
    </Card>
  );
}

/* --- cost against premium -------------------------------------------------------------- */

const PREMIUM_HELP = help("Cost against premium", [
  [
    "Why premium",
    "Fees are charged by the contract and slippage by the gap in the quotes, whatever the trade is worth. So the same dollars take far more of a small premium.",
  ],
  ["The premium", "What a trade took in, or for a butterfly or calendar what it paid, when it was opened."],
  ["The order", "The dearest to trade first. It says nothing about which one makes money."],
]);

function PremiumBar({ s, axis, name }: { s: EarningsCostSum; axis: number; name: string }) {
  if (s.premium === null || s.premium === 0) return <span className="ec-none">premium not recorded</span>;
  const kinds = kindsOf(s.notSplitTrades);
  const said = `${name}: ${kinds.map(([k, n]) => `${n} ${pct1(s[k] === null ? null : (s[k] / s.premium!) * 100)}`).join(", ")} of premium`;
  return (
    <span className="mc-bar" role="img" aria-label={said} title={said}>
      {kinds.map(([k, , cls]) =>
        (s[k] ?? 0) > 0 ? <i key={k} className={cls} style={{ width: `${((s[k]! / s.premium! / axis) * 10_000).toFixed(2)}%` }} /> : null,
      )}
    </span>
  );
}

export function PremiumCard({ x, on }: { x: Costs; on: string | null }) {
  const rows = byPremium(x.scopes);
  const all = x.scopes[0]!;
  const top = rows[0]!;
  const axis = axisFrom(x.scopes.flatMap((s) => s.sum.ofPremium ?? []));
  const retired = new Set(x.states.filter((s) => s.retired).map((s) => s.strategy));
  const line = (s: EarningsCostScope) => (
    <li
      key={s.strategy ?? ALL}
      className={`ec-dear ${s.strategy === null ? "is-total" : ""} ${s.strategy !== null && s.strategy === on ? "is-on" : ""}`}
    >
      <span className="ec-name">
        <b>{nameOf(s)}</b>
        {s.strategy !== null && retired.has(s.strategy) && <span className="chip">retired</span>}
      </span>
      <span className="rc-n ec-count">{fmtCount(s.sum.trades)}</span>
      <PremiumBar s={s.sum} axis={axis} name={nameOf(s)} />
      <b className="rc-n">{pct1(s.sum.ofPremium)}</b>
      <span className="rc-n ec-more">{dollars(s.sum.costEach)}</span>
      <span className="rc-n ec-last">{dollars(s.sum.premiumEach)}</span>
    </li>
  );
  return (
    <Card
      title="Cost against premium"
      collapseKey="earnings-costs-premium"
      className="lv-12 ss-card"
      help={PREMIUM_HELP}
      warnings={
        <>
          <NoRecord s={all.sum} />
          <span className="chip">premium paid or received</span>
          <Estimate />
        </>
      }
    >
      <Lead value={pct1(top.sum.ofPremium)} unit={`of premium went to costs on the ${nameOf(top).toLowerCase()}`}>
        {pct1(all.sum.ofPremium)} across all strategies
      </Lead>
      <div className="ec-dear mr-head">
        <span>Strategy</span>
        <span className="ec-count">Trades</span>
        <span />
        <span>Of premium ↓</span>
        <span className="ec-more">Cost per trade</span>
        <span className="ec-last">Premium per trade</span>
      </div>
      <ul className="mr-list">
        {rows.map(line)}
        {line(all)}
      </ul>
      <div className="ec-dear ec-scale" aria-hidden="true">
        <span className="mc-axis">
          {[0, axis / 2, axis].map((v) => (
            <em key={v}>{v}%</em>
          ))}
        </span>
      </div>
      <CostLegend s={all.sum} />
      <Foot>
        <More to="/earnings/screening">Screening</More>
      </Foot>
    </Card>
  );
}

/* --- gross to net ---------------------------------------------------------------------- */

const NET_HELP = help("Gross to net, by strategy", [
  ["Ahead after costs", "The net is above zero. It is a sum with no range beside it: Performance says whether it is clear of luck."],
  ["Costs took the gain", "Gross is above zero and the net is not. This is the one cheaper fills could turn."],
  ["Lost before costs", "Gross is already below zero, so no cost is to blame."],
  ["Set apart", "Copies of a strategy with a rule changed. They repeat trades already in the total, so they are in no sum."],
]);

/** The money of one line, each cost in its own column. The unsplit one is a column only where it is needed. */
function MoneyCells({ s, unsplit }: { s: EarningsCostSum; unsplit: boolean }) {
  const cell = (label: string, body: ReactNode) => (
    <span className="rc-n ec-cell" data-l={label}>
      {body}
    </span>
  );
  return (
    <>
      {cell("Gross", <Cash v={s.gross} />)}
      {cell("Fees", <Cost v={s.fees} />)}
      {unsplit && cell("Not split", <Cost v={s.notSplit} />)}
      {cell("Settlement", <Cost v={s.settlement} />)}
      {cell("Slippage", <Cost v={s.slippage} />)}
      <b className="rc-n ec-net">
        <Cash v={s.net} />
      </b>
    </>
  );
}
const MoneyHeads = ({ unsplit }: { unsplit: boolean }) => (
  <>
    <span>Gross</span>
    <span>Fees</span>
    {unsplit && <span>Not split</span>}
    <span>Settlement</span>
    <span>Slippage</span>
    <span>Net</span>
  </>
);
const wide = (unsplit: boolean) => (unsplit ? "is-six" : "");

export function CarryCard({ x, on }: { x: Costs; on: string | null }) {
  const all = x.scopes[0]!;
  const unsplit = all.sum.notSplitTrades > 0 || x.apart.some((a) => a.sum.notSplitTrades > 0);
  const states = new Map(x.states.map((s) => [s.strategy, s]));
  const ahead = x.states.filter((s) => s.state === "ahead").length;
  const retired = x.states.filter((s) => s.retired).length;
  const row = (key: string, name: string, s: EarningsCostSum, chips: ReactNode, cls = "") => (
    <li key={key} className={`ec-money ${wide(unsplit)} ${cls}`}>
      <b className="ec-name">{name}</b>
      <span className="rc-n ec-count">{fmtCount(s.trades)}</span>
      <span className="ec-chips">{chips}</span>
      <MoneyCells s={s} unsplit={unsplit} />
    </li>
  );
  return (
    <Card
      title="Gross to net, by strategy"
      collapseKey="earnings-costs-net"
      className="lv-12 ss-card"
      help={NET_HELP}
      warnings={
        <>
          <NoRecord s={all.sum} />
          {retired > 0 && <span className="chip">{fmtCount(retired)} retired</span>}
          <Estimate />
        </>
      }
    >
      <Lead
        value={`${fmtCount(ahead)} of ${fmtCount(x.states.length)}`}
        unit={`${x.states.length === 1 ? "strategy is" : "strategies are"} ahead after costs`}
      >
        {carryWords(x.states)}
      </Lead>
      <div className={`ec-money mr-head ${wide(unsplit)}`}>
        <span>Strategy</span>
        <span className="ec-count">Trades</span>
        <span />
        <MoneyHeads unsplit={unsplit} />
      </div>
      <ul className="mr-list">
        {byNet(x.scopes).map((s) => {
          const st = states.get(s.strategy!)!;
          return row(
            s.strategy!,
            nameOf(s),
            s.sum,
            <>
              <span className={`chip ${st.state === "ahead" ? "" : "chip-warn"}`}>{STATE_WORDS[st.state]}</span>
              {st.retired && <span className="chip">retired</span>}
            </>,
            s.strategy === on ? "is-on" : "",
          );
        })}
        {row(ALL, "All strategies", all.sum, null, "is-total")}
      </ul>
      {x.apart.length > 0 && (
        <>
          <p className="ec-sub">Set apart, not in the total above</p>
          <ul className="mr-list">
            {x.apart.map((a) =>
              row(
                a.arm ?? a.key,
                a.key === "advised" ? plural(a.arms, "ended trial") : a.arm !== null ? armWords(a.arm) : "Filtered condor and fly",
                a.sum,
                <span className="chip">set apart</span>,
                "is-aside",
              ),
            )}
          </ul>
        </>
      )}
      <Foot>
        <More to="/earnings/performance">Performance</More>
        <More to="/earnings/history">Closed trades</More>
      </Foot>
    </Card>
  );
}

/* --- in against out, and the groups ---------------------------------------------------- */

const WAYS_HELP = help("Going in against coming out", [
  [
    "Coming out costs less in fees",
    "The broker charges its commission on the way in and none on the way out, so what is left is the exchange and clearing fees.",
  ],
  [
    "Older exits",
    "Before the change an exit was priced at the worse side of each quote. What it gave up is inside gross, so it cannot be set beside the entry, and only later trades are compared.",
  ],
]);

export function WaysCard({ x, s }: { x: Costs; s: EarningsCostScope }) {
  const w = s.ways;
  const from = shortDay(x.midFrom);
  const UNKNOWN = { in: null, out: null, both: null };
  const line = (name: string, v: EarningsCostWay | typeof UNKNOWN, out?: ReactNode, total = false) => (
    <li key={name} className={`ec-way ${total ? "is-total" : ""}`}>
      <span>{name}</span>
      <span className="rc-n">
        <Cost v={v.in} />
      </span>
      <span className="rc-n">{out ?? <Cost v={v.out} />}</span>
      <b className="rc-n">
        <Cost v={v.both} />
      </b>
    </li>
  );
  return (
    <Card
      title="Going in against coming out"
      collapseKey="earnings-costs-ways"
      className="fl-w6 pf-cq"
      help={WAYS_HELP}
      warnings={
        <>
          <Whose s={s} />
          <OlderExits s={s} midFrom={x.midFrom} />
          <Estimate />
        </>
      }
    >
      {w.later.trades === 0 ? (
        <Lead value={NR} unit="to compare yet">
          no trade entered from {from} has closed here, and an older exit cannot be set beside its entry
        </Lead>
      ) : (
        <Lead value={`${dollars(w.later.inEach)} in`} unit={`and ${dollars(w.later.outEach)} out, a trade`}>
          {w.older.trades + s.sum.notSplitTrades > 0
            ? `the ${plural(w.later.trades, "trade")} entered from ${from}`
            : plural(w.later.trades, "trade")}
          , charged the same way on both sides
        </Lead>
      )}
      <div className="ec-way mr-head">
        <span>{s.sum.trades === 1 ? "1 trade" : `All ${plural(s.sum.trades, "trade")}`}</span>
        <span>Going in</span>
        <span>Coming out</span>
        <span>Both</span>
      </div>
      <ul className="mr-list">
        {line("Fees", s.sum.fees === null ? UNKNOWN : w.fees)}
        {s.sum.notSplitTrades > 0 && line("Fees and slippage, not split", w.notSplit)}
        {line("Settlement fees", s.sum.settlement === null ? UNKNOWN : w.settlement)}
        {w.later.trades > 0 && line(w.older.trades > 0 ? `Slippage, from ${from}` : "Slippage", w.later)}
        {w.older.trades > 0 &&
          line(
            `Slippage, ${fmtCount(w.older.trades)} older`,
            w.older,
            w.older.out === 0 ? <span className="muted">in the price</span> : undefined,
          )}
        {line("All costs", w.all, undefined, true)}
      </ul>
      <Foot>
        <More to={tradesOf(s)}>Closed trades</More>
      </Foot>
    </Card>
  );
}

const GROUP_HELP = help("By size of premium, and how it closed", [
  ["Size", "The premium taken in or paid when the trade was opened. The smaller it is, the more of it costs take."],
  ["How it closed", "Why the loop closed it. A trade that settled paid no slippage on the way out, and may have paid a settlement fee."],
]);

export function GroupsCard({ s }: { s: EarningsCostScope }) {
  const table = (title: string, rows: Array<{ name: string; sum: EarningsCostSum }>) => (
    <>
      <div className="ec-group mr-head">
        <span>{title}</span>
        <span>Trades</span>
        <span>Cost per trade</span>
        <span>Of premium</span>
      </div>
      <ul className="mr-list">
        {rows.map((r) => (
          <li key={r.name} className="ec-group">
            <span>{r.name}</span>
            <span className="rc-n ec-count">{fmtCount(r.sum.trades)}</span>
            <span className="rc-n">{dollars(r.sum.costEach)}</span>
            <b className="rc-n">{pct1(r.sum.ofPremium)}</b>
          </li>
        ))}
      </ul>
    </>
  );
  return (
    <Card
      title="By size of premium, and how it closed"
      collapseKey="earnings-costs-groups"
      className="fl-w6 pf-cq"
      help={GROUP_HELP}
      warnings={
        <>
          <Whose s={s} />
          <Estimate />
        </>
      }
    >
      {table(
        "Premium",
        s.premiums.map((b) => ({ name: premiumWords(b), sum: b.sum })),
      )}
      {table(
        "How it closed",
        s.exits.map((e) => ({ name: e.reason === "none" ? "Not recorded" : exitWords(e.reason), sum: e.sum })),
      )}
      <Foot>
        <More to="/earnings/performance">Performance</More>
      </Foot>
    </Card>
  );
}

/* --- over time ------------------------------------------------------------------------- */

const TIME_HELP = help("Cost per trade, by week", [
  ["The bars", "Every cost of the trades entered that week, over how many there were. A week with none has no bar."],
  [
    "The dashed line",
    "From there exits are priced at the middle and charged slippage of their own. Before it the exit's slippage was inside the price, so the bars after it are taller for the way it is counted, not because trading got dearer.",
  ],
]);

function Weeks({ s, midFrom }: { s: EarningsCostScope; midFrom: string }) {
  const axis = axisFrom(s.weeks.map((w) => w.cost));
  const turn = s.weeks.findIndex((w) => w.from >= midFrom);
  const ticks = (v: number) => (Number.isInteger(v) ? `$${v}` : dollars(v));
  return (
    <>
      <div className="ec-weeks">
        <span className="ey-axis ey-n" aria-hidden="true">
          {[axis, axis / 2, 0].map((v) => (
            <span key={v}>{ticks(v)}</span>
          ))}
        </span>
        <ul aria-label="cost per trade, by week">
          {s.weeks.map((w, i) => {
            const said = `week of ${shortDay(w.from)}: ${w.trades === 0 ? "nothing entered" : `${dollars(w.cost)} a trade, ${plural(w.trades, "trade")}`}`;
            return (
              <li key={w.from} className={i === turn && i > 0 ? "is-turn" : undefined} title={said} aria-label={said}>
                {[...KINDS]
                  .reverse()
                  .map(([k, , cls]) =>
                    w[k] > 0 ? <i key={k} className={cls} style={{ height: `${((w[k] / axis) * 100).toFixed(2)}%` }} /> : null,
                  )}
              </li>
            );
          })}
        </ul>
      </div>
      <div className="ey-x ey-n ec-x" aria-hidden="true">
        {spread(s.weeks.length, 4).map((i) => (
          <span key={i}>{shortDay(s.weeks[i]!.from)}</span>
        ))}
      </div>
      <CostLegend
        s={s.sum}
        more={
          turn > 0 && (
            <li>
              <i className="ec-turn" />
              exits charged from {shortDay(midFrom)}
            </li>
          )
        }
      />
    </>
  );
}

export function TimeCard({ x, s }: { x: Costs; s: EarningsCostScope }) {
  const from = shortDay(x.midFrom);
  const unsplit = s.sum.notSplitTrades > 0;
  const months = s.months.map((m) => m.month);
  const both = s.before !== null && s.since !== null;
  const row = (name: string, m: EarningsCostSum, total = false) => (
    <li key={name} className={`ec-money ${wide(unsplit)} ${total ? "is-total" : ""}`}>
      <b className="ec-name">{name}</b>
      <span className="rc-n ec-count">{fmtCount(m.trades)}</span>
      <span className="rc-n ec-each" data-l="Cost per trade">
        {dollars(m.costEach)}
      </span>
      <MoneyCells s={m} unsplit={unsplit} />
    </li>
  );
  return (
    <Card
      title="Cost per trade, by week"
      collapseKey="earnings-costs-time"
      className="lv-12 ss-card"
      help={TIME_HELP}
      warnings={
        <>
          <Whose s={s} />
          <span className="chip">by the day it was entered</span>
          {both && (
            <WarnChip label={`rule changed ${from}`} title="How exits are charged changed">
              <p>Exits have been charged slippage of their own since {from}. Before, it was inside the price they closed at.</p>
            </WarnChip>
          )}
          <Estimate />
        </>
      }
    >
      {both ? (
        <Lead value={dollars(s.since!.costEach)} unit={`a trade since ${from}`}>
          {dollars(s.before!.costEach)} before, when the exit&apos;s slippage sat in the price instead: not a like for like change
        </Lead>
      ) : (
        <Lead value={dollars(s.sum.costEach)} unit="a trade">
          {plural(s.sum.trades, "trade")}, {s.before === null ? "charged the same way throughout" : `all entered before ${from}`}
        </Lead>
      )}
      <Weeks s={s} midFrom={x.midFrom} />
      <div className={`ec-money ec-months mr-head ${wide(unsplit)}`}>
        <span>Month</span>
        <span className="ec-count">Trades</span>
        <span className="ec-each">Cost per trade</span>
        <MoneyHeads unsplit={unsplit} />
      </div>
      <ul className="mr-list">
        {s.months.map((m) => row(monthWords(m.month, months), m.sum))}
        {row("All", s.sum, true)}
      </ul>
      <Foot>
        <More to="/earnings/changes">Changes</More>
        <More to="/earnings/performance">Performance</More>
      </Foot>
    </Card>
  );
}

/* --- the page -------------------------------------------------------------------------- */

export function EarningsCosts(p: EarningsCostsProps) {
  const [params, setParams] = useSearchParams();
  const { data: x, isError } = useEarningsCosts(p.era);
  const pick = (strategy: string | null) => {
    const next = new URLSearchParams(params);
    if (strategy === null) next.delete("on");
    else next.set("on", strategy);
    setParams(next, { replace: true });
  };
  const s = x?.scopes.find((v) => v.strategy !== null && v.strategy === params.get("on")) ?? x?.scopes[0];
  const part = (question: string, body: ReactNode) => (
    <Section concept="income" tag={null} question={question}>
      {body}
    </Section>
  );
  const none = (title: string, words: string) => (
    <div className="po-none">
      <b>{title}</b>
      <p>{words}</p>
    </div>
  );
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">
      <Section concept="hist" tag={null} question="Which record is this?">
        <Head p={p} x={x} />
      </Section>
      {x === undefined || s === undefined ? (
        part(
          "What did costs take?",
          <Card title="What costs took" className="lv-12">
            {x !== undefined ? (
              none("No trade has closed in this era yet", "Costs are read from closed trades.")
            ) : isError ? (
              none("The ledger could not be read", "The page tries again every two minutes.")
            ) : (
              <CardWait shape="page" />
            )}
          </Card>,
        )
      ) : (
        <>
          {part("What did costs take?", <TookCard x={x} s={s} onPick={pick} />)}
          {part("Which strategies cost the most to trade?", <PremiumCard x={x} on={s.strategy} />)}
          {part("Which can carry their costs?", <CarryCard x={x} on={s.strategy} />)}
          {part(
            "Where does the cost land?",
            <>
              <WaysCard x={x} s={s} />
              <GroupsCard s={s} />
            </>,
          )}
          {part("Has it changed?", <TimeCard x={x} s={s} />)}
        </>
      )}
    </div>
  );
}

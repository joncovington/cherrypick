import { EvidenceTag } from "../../components/EvidenceTag";
import type { ReactNode } from "react";
import type {
  ManageAccount,
  ManagePayoff,
  ManageTrade,
  ManageWheel,
  ManageWheelCheck,
  ManageWheelCycle,
  ManageWheelNote,
  ManageWheelRoll,
  ManageWheelRolls,
} from "@console/shared";
import { Card } from "../../components/DataTable";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { CardLightbox, LightboxFrame, useOpenParam, type LightboxTab } from "../Backtest/CardLightbox";
import { Cells, HeadRow, useColumns, type Column } from "../../components/columns";
import { fmtCash, fmtMoney, fmtPrice } from "../../lib/format";
import { NeedsLookCard, contractKey, expiryWords, lookLines } from "./AttentionCard";
import { LedgerDesk } from "./LedgerDesk";
import { useLiveMarks } from "./LiveMarks";
import { Lead, Sums } from "./PortfolioCards";
import { liveWheel } from "./liveLegs";
import { Section } from "../../components/Section";
import { BoxButton, BoxButtons, PortfolioBoxContext } from "./portfolioBoxContext";
import { useSearchParams } from "react-router-dom";
import { ViewSwitch, useViewChoice } from "../../components/ViewSwitch";
import { CardRows, type CardRow } from "./CardRows";
import {
  ActionChip,
  DetailCard,
  Kv,
  Money,
  StatusChip,
  TestedChip,
  VERDICT_CHIP,
  bandText,
  beyondText,
  etStamp,
  feesPaid,
  px,
  share,
  strike,
  tone,
  yesNo,
} from "./manageParts";
import { GuideLink } from "../../components/GuideLink";
import { accountTitle } from "./accountTitle";
import { WarnChip } from "../../components/WarnChip";

/**
 * Live → wheel: each wheel cycle packages/manage follows on the account (`wheel.py`),
 * one card per cycle, and the wheel rules that fired on the trades holding its legs.
 *
 * It computes nothing. Status, the bases, the breakeven, every P&L figure and the skate yield are
 * manage's; "tested", "at or under the buy-to-close" and "beyond the band" are manage's flags, read and
 * never worked out here from a price and a strike. Money follows the suite's layout: cash flows are
 * signed whole-position dollars (+ received), fees a cost shown once, and the per-share figures (the
 * bases, the breakeven, option prices) say "a share".
 */

const UNKNOWN_BASIS = "unknown, shares predate the history";

/* ------------------------------------------------------------------ the cycle's facts */

function CycleFacts({ c }: { c: ManageWheelCycle }) {
  const days = c.days === null ? "—" : c.startKnown === false ? `at least ${c.days} (shares predate the history)` : String(c.days);
  return (
    <DetailCard title="cycle" aside={<StatusChip status={c.status} />}>
      <Kv
        rows={[
          ["started", c.start ?? "—"],
          ["ended", c.end ?? "running"],
          ["days in cycle", days],
          ["shares held", c.shares === null ? "—" : String(c.shares)],
          ["assignments", c.assignments === null ? "—" : String(c.assignments)],
          ["called away", c.calledAway === null ? "—" : String(c.calledAway)],
          ["open options", c.openOptions.length ? c.openOptions.map((o) => `${o.quantity ?? "?"} ${o.leg}`).join(" · ") : "none"],
          ["trades", c.tradeIds.length ? c.tradeIds.join(", ") : "none open"],
        ]}
      />
    </DetailCard>
  );
}

function CycleMoney({ c }: { c: ManageWheelCycle }) {
  const known = c.basisKnown !== false;
  return (
    <DetailCard title="money">
      <Kv
        rows={[
          ["credits", fmtCash(c.credits)],
          ["debits", fmtCash(c.debits)],
          ["net cash", fmtCash(c.netCash)],
          ["of which net premium", fmtCash(c.netPremium)],
          ["of which dividends", fmtCash(c.dividends)],
          ["fees paid", feesPaid(c.fees)],
          ["tax basis", known ? share(c.taxBasis) : UNKNOWN_BASIS],
          ["wheel basis", known ? share(c.wheelBasis) : UNKNOWN_BASIS],
          [
            "breakeven",
            c.breakeven && c.breakeven.price !== null
              ? `${share(c.breakeven.price)}${c.breakeven.basis ? ` (${c.breakeven.basis})` : ""}`
              : "—",
          ],
        ]}
      />
      <p className="md-note">cash is the broker's, signed: + received. Fees are apart from it.</p>
    </DetailCard>
  );
}

function CyclePnl({ c }: { c: ManageWheelCycle }) {
  const stock = (v: number | null): ReactNode => (c.basisKnown === false ? UNKNOWN_BASIS : <Money v={v} />);
  return (
    <DetailCard title="P&L">
      <Kv
        rows={[
          ["option, realised", <Money key="or" v={c.optionPnl.realised} />],
          ["option, unrealised", <Money key="ou" v={c.optionPnl.unrealised} />],
          ["stock, realised", stock(c.stockPnl.realised)],
          ["stock, unrealised", stock(c.stockPnl.unrealised)],
          ["dividends", <Money key="d" v={c.dividends} />],
          ["fees paid", feesPaid(c.fees)],
          ["P&L net", c.pnlNet === null ? "unknown: a part of it is" : <Money key="n" v={c.pnlNet} />],
        ]}
      />
      <p className="md-note">
        option and stock P&L are gross of fees; P&L net is their sum less fees. Unrealised is at today's mid, not a fill.
      </p>
    </DetailCard>
  );
}

function CycleYield({ c }: { c: ManageWheelCycle }) {
  const y = c.skateYield;
  return (
    <DetailCard title="skate yield" aside={<span className="chip muted">comparison figure</span>}>
      <Kv
        rows={[
          [
            "a year",
            y?.value === null || y?.value === undefined ? "—" : `${(y.value * 100).toFixed(1)}%${y.capped ? " (past the cap)" : ""}`,
          ],
          ["time-weighted capital", fmtMoney(y?.capital ?? null)],
        ]}
      />
      <p className="md-note">{y?.basis ?? "net P&L over time-weighted capital, annualised"}. Never a forecast; none under seven days.</p>
    </DetailCard>
  );
}

/* ------------------------------------------------------------------ today's check */

/** Today's check on each short. No intrinsic column (2026-10-21): it is the mid less the extrinsic,
 *  both shown. The band and where the strike sits against it are the reasoning behind "tested", in
 *  the detail view. */
const CHECK_COLUMNS: Column<ManageWheelCheck>[] = [
  {
    key: "short",
    label: "short",
    td: (r) => (
      <td>
        {r.quantity ?? "?"} {r.leg}
      </td>
    ),
  },
  { key: "dte", label: "dte", td: (r) => <td>{r.dte ?? "—"}</td> },
  { key: "spot", label: "underlying", td: (r) => <td>{px(r.spot)}</td> },
  { key: "mid", label: "mid (a share)", td: (r) => <td>{px(r.mid)}</td> },
  {
    key: "tested",
    label: "tested",
    td: (r) => (
      <td>
        <TestedChip tested={r.tested} />
      </td>
    ),
  },
  {
    key: "extrinsic",
    label: "extrinsic",
    td: (r) => (
      <td>
        {px(r.extrinsic)} a share · {fmtMoney(r.extrinsicDollars)}
      </td>
    ),
  },
  { key: "band", label: "skate band", detailOnly: true, td: (r) => <td style={{ whiteSpace: "normal" }}>{bandText(r)}</td> },
  { key: "beyond", label: "strike vs band", detailOnly: true, td: (r) => <td>{beyondText(r)}</td> },
  {
    key: "btc",
    label: "resting buy-to-close",
    td: (r) => (
      <td>
        {r.restingBtc.length === 0
          ? "none resting"
          : r.restingBtc.map((o) => `${px(o.price)} × ${o.quantity ?? "?"}${o.timeInForce ? ` ${o.timeInForce}` : ""}`).join(", ")}
      </td>
    ),
  },
  {
    key: "underBtc",
    label: "mark at or under it",
    td: (r) => <td>{r.btcPrice === null ? "—" : yesNo(r.markAtOrUnderBtc, "at or under", "above")}</td>,
  },
];

function TodayCheck({ rows }: { rows: ManageWheelCheck[] }) {
  const cols = useColumns(CHECK_COLUMNS);
  return (
    <>
      <p className="md-subhead">today's check</p>
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <HeadRow cols={cols} />
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.symbol}>
                <Cells cols={cols} row={r} />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

/* ------------------------------------------------------------------ the rules */

function RollLine({ kind, r, why }: { kind: string; r: ManageWheelRoll | null; why: string | null }) {
  if (!r) {
    return (
      <li>
        <span className="md-rule-head">{kind}</span>
        <span className="md-sub">none: {why ?? "not priced"}</span>
      </li>
    );
  }
  const verdict = r.check?.verdict ?? null;
  return (
    <li>
      <span className="md-rule-head">
        {kind} <span className="md-price">{r.net === null ? "—" : `${fmtPrice(r.net)} a share`}</span>{" "}
        {verdict ? (
          <span className={VERDICT_CHIP[verdict] ?? "chip"}>check-roll {verdict}</span>
        ) : (
          <span className="chip muted">unchecked{r.checkError ? `: ${r.checkError}` : ""}</span>
        )}
      </span>
      <span className="md-sub">{r.legs.join(" · ")}</span>
      {r.check && (
        <span className="md-sub">
          credit {fmtCash(r.check.credit)} · max loss {fmtMoney(r.check.maxLossBefore)} → {fmtMoney(r.check.maxLossAfter)}
          {r.check.problems.length ? ` · problems: ${r.check.problems.join("; ")}` : ""}
          {r.check.notes.length ? ` · ${r.check.notes.join("; ")}` : ""}
        </span>
      )}
    </li>
  );
}

/** Whose quotes a roll is priced on, from manage's own `source` and stamp: this session's roll-out
 *  chains, or the income reading (taken on an afternoon, which may be this one or the one before). */
export function rollQuotes(r: ManageWheelRolls): string {
  const when = etStamp(r.quotedAt);
  if (r.source === "roll-out chains") {
    const looked = r.considered.filter((c) => c.expiration !== null);
    const tried =
      looked.length > 1 ? ` (looked at ${looked.map((c) => `${c.expiration}${c.netZero ? "" : ", no net-zero"}`).join("; ")})` : "";
    return `this session's roll-out chains${when ? `, read ${when}` : ""}${tried}`;
  }
  return `the income reading${when ? `, taken ${when}` : ""}`;
}

function Rolls({ r }: { r: ManageWheelRolls }) {
  return (
    <>
      <p className="md-subhead">
        rolls for the {r.leg}
        {r.expiration ? ` to ${r.expiration}` : ""}
        {r.expiration ? <span className="muted"> · priced on {rollQuotes(r)}</span> : null}
      </p>
      {r.expiration === null ? (
        <p className="md-note">no roll priced: {r.why ?? "no quoted chain"}</p>
      ) : (
        <ul className="md-rules">
          <RollLine kind="net-zero" r={r.netZero} why={r.netZeroWhy} />
          <RollLine kind="premium gambit" r={r.premiumGambit} why={r.premiumGambitWhy} />
        </ul>
      )}
    </>
  );
}

function NoteDetail({ n }: { n: ManageWheelNote }) {
  return (
    <>
      {(n.takeProfit ?? []).map((tp) => (
        <p key={tp.leg} className="md-note">
          {tp.leg}: buy-to-close {px(tp.btcPrice)} ({tp.source ?? "?"}), marked {px(tp.mid)}: {yesNo(tp.hit, "at or under it", "above it")}
        </p>
      ))}
      {(n.rolls ?? []).map((r) => (
        <Rolls key={r.leg} r={r} />
      ))}
      {n.nextLeg && (
        <>
          <p className="md-subhead">next leg</p>
          <p className="md-note">
            {n.nextLeg.strike !== null
              ? `sell ${n.nextLeg.contracts ?? "?"} ${n.nextLeg.expiration ?? "?"} ${strike(n.nextLeg.strike)}C at ${px(n.nextLeg.quote?.mid ?? null)} a share (the income reading's mid${etStamp(n.nextLeg.quotedAt) ? `, taken ${etStamp(n.nextLeg.quotedAt)}` : ""}), the first quoted strike at or above the ${n.nextLeg.bandKind ?? "?"} call band ${px(n.nextLeg.band)}`
              : n.nextLeg.band !== null
                ? `the ${n.nextLeg.bandKind ?? "?"} call band is ${px(n.nextLeg.band)} on ${n.nextLeg.expiration ?? "?"}: ${n.nextLeg.why ?? "no quote"}`
                : `no covered call named: ${n.nextLeg.why ?? "no band"}`}
            {n.nextLeg.belowWheelBasis ? " · under the wheel basis, so a call-away there loses" : ""}
          </p>
        </>
      )}
    </>
  );
}

function WheelRules({ c, trades }: { c: ManageWheelCycle; trades: ManageTrade[] }) {
  if (c.status === "unreconciled") {
    return (
      <DetailCard title="wheel rules">
        <p className="md-note">no wheel rule judged: the cycle does not reconcile, so check it by hand</p>
      </DetailCard>
    );
  }
  const mine = trades.filter((t) => c.tradeIds.includes(t.tradeId));
  const fired = mine.flatMap((t) => t.fired.filter((f) => f.rule.startsWith("wheel.")).map((f) => ({ t, f })));
  const notes = mine.flatMap((t) => (t.wheel ?? []).filter((n) => n.underlying === c.underlying && n.start === c.start));
  return (
    <DetailCard title="wheel rules" aside={<span className="muted">{fired.length} fired</span>}>
      {mine.length === 0 ? (
        <p className="md-note">{c.end ? "the cycle is finished: no trade holds its legs" : "no evaluated trade holds its legs"}</p>
      ) : fired.length === 0 ? (
        <p className="md-note">none fired on {mine.map((t) => t.tradeId).join(", ")}</p>
      ) : (
        <ul className="md-rules">
          {fired.map(({ t, f }, i) => (
            <li key={i}>
              <span className="md-rule-head">
                <ActionChip action={f.action} /> <code>{f.rule}</code> <EvidenceTag evidence={f.evidence} confidence={f.confidence} />
                <span className="muted"> · {t.tradeId}</span>
              </span>
              <span className="md-sub">{f.reason}</span>
            </li>
          ))}
        </ul>
      )}
      {notes.map((n, i) => (
        <NoteDetail key={i} n={n} />
      ))}
    </DetailCard>
  );
}

/* ------------------------------------------------------------------ one cycle, the account */

function Events({ c }: { c: ManageWheelCycle }) {
  if (c.events.length === 0) return null;
  return (
    <>
      <p className="md-subhead">history</p>
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>date</th>
              <th>what</th>
              <th>legs</th>
              <th>cash</th>
              <th>fees</th>
            </tr>
          </thead>
          <tbody>
            {c.events.map((e, i) => (
              <tr key={i}>
                <td>{e.date ?? "before the history"}</td>
                <td>{e.what}</td>
                <td style={{ whiteSpace: "normal" }}>{e.legs.join(" · ")}</td>
                <td>{fmtCash(e.cash)}</td>
                <td>{feesPaid(e.fees)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

/** The tabs of a cycle's lightbox: what happened, the money, and the rules and checks. */
export type CycleTab = "history" | "money" | "rules";

export const CYCLE_TABS: Array<{ id: CycleTab; label: string }> = [
  { id: "history", label: "history" },
  { id: "money", label: "money & P&L" },
  { id: "rules", label: "wheel rules" },
];

/** A cycle's lightbox on one tab, as `?wb=` carries it: `XYZ-2026-03-02`, or `XYZ-2026-03-02:money`. */
export function cycleBoxId(c: ManageWheelCycle, tab: CycleTab): string {
  return tab === "history" ? cycleKey(c) : `${cycleKey(c)}:${tab}`;
}

function boxTab(id: string | null): CycleTab {
  return CYCLE_TABS.find((t) => t.id === id?.split(":")[1])?.id ?? "history";
}

/** A cycle's id in the URL (`?wb=`). */
export function cycleKey(c: ManageWheelCycle): string {
  return `${c.underlying}-${c.start ?? ""}`;
}

/** What a cycle's lightbox shows under a tab. Every figure is manage's. */
export function CycleBody({ c, trades, tab }: { c: ManageWheelCycle; trades: ManageTrade[]; tab: CycleTab }) {
  if (tab === "money") {
    return (
      <div className="md-cards">
        <CycleMoney c={c} />
        <CyclePnl c={c} />
        <CycleYield c={c} />
      </div>
    );
  }
  if (tab === "rules") {
    return (
      <>
        {c.today.length > 0 && <TodayCheck rows={c.today} />}
        <div className="md-cards">
          <WheelRules c={c} trades={trades} />
        </div>
      </>
    );
  }
  return (
    <>
      <div className="md-cards">
        <CycleFacts c={c} />
      </div>
      <Events c={c} />
    </>
  );
}

function cycleHelp(): CardHelpContent {
  return {
    title: "Reading a cycle",
    body: (
      <>
        <HelpSection title="Net">
          <p>After fees. Option and stock P&amp;L are gross of fees; the breakeven is a price per share.</p>
        </HelpSection>
        <HelpSection title="Today's check">
          <p>
            A chip says when manage flags a short the cycle holds as tested, or has no price to judge one by. How far a short is from its
            strike is in the needs-a-look list, once it is near.
          </p>
        </HelpSection>
        <HelpSection title="The line">
          <p>
            Where the stock is against the cycle's breakeven and the short's strike; green is above the breakeven. The marker is amber when
            manage flags the short as tested.
          </p>
        </HelpSection>
        <HelpSection title="Skate yield">
          <p>A comparison figure, a year time-weighted; never a forecast, none under seven days. It is under money &amp; P&amp;L.</p>
        </HelpSection>
        <GuideLink to="/help/income-trades#step-3-the-wheel-view" />
      </>
    ),
  };
}

function daysText(c: ManageWheelCycle): string {
  return c.days === null ? "—" : `${c.startKnown === false ? "at least " : ""}${c.days} day${c.days === 1 ? "" : "s"}`;
}

/** What a running cycle's stock trades at, from its first short's check; null with no short or no price. */
function spotOf(c: ManageWheelCycle): number | null {
  return c.today.find((r) => r.spot !== null)?.spot ?? null;
}

function breakevenOf(c: ManageWheelCycle): number | null {
  return c.breakeven?.price ?? null;
}

/** The sentence under a cycle's net: where the stock is against the breakeven, or why there is none. */
export function standWords(c: ManageWheelCycle): string {
  if (c.status === "waiting") {
    const since = c.events.length > 0 ? c.events[c.events.length - 1]!.date : null;
    return `Flat${since ? ` since ${since}` : ""}, holds nothing`;
  }
  if (c.status === "complete") return `${c.calledAway ? "Called away" : "Ended"} ${c.end ?? "—"}`;
  const spot = spotOf(c);
  const even = breakevenOf(c);
  if (even === null) return spot === null ? "No breakeven" : `${c.underlying} at ${px(spot)}, no breakeven`;
  if (spot === null) return `Breakeven ${px(even)} a share`;
  return `${c.underlying} at ${px(spot)}, ${spot < even ? "below" : spot > even ? "above" : "at"} its ${px(even)} breakeven`;
}

/** The short a cycle's line is about: a tested one first, else the one whose strike is nearest the price. */
function lineShort(c: ManageWheelCycle) {
  const gap = (r: ManageWheelCheck) => Math.abs(r.strike! - r.spot!);
  return (
    c.today
      .filter((r) => r.spot !== null && r.strike !== null)
      .sort((x, y) => Number(y.tested === true) - Number(x.tested === true) || gap(x) - gap(y))[0] ?? null
  );
}

/** The stock's price on a line with the breakeven and one short's strike (`lineShort`). The two labels sit on
 *  the outer sides of their marks, so they never run into each other. Amber is manage's tested flag. */
export function PriceLine({ c }: { c: ManageWheelCycle }) {
  const short = lineShort(c);
  const even = breakevenOf(c);
  if (short === null || short.spot === null || short.strike === null || even === null) return null;
  const { spot } = short;
  const min = Math.min(even, short.strike, spot);
  const max = Math.max(even, short.strike, spot);
  const room = 0.7 * (max - min || max * 0.02);
  const pc = (v: number) => `${(((v - min + room) / (max - min + 2 * room)) * 100).toFixed(2)}%`;
  const marks = [
    { v: even, text: `${px(even)} even` },
    { v: short.strike, text: `${strike(short.strike)} strike` },
  ].sort((x, y) => x.v - y.v);
  const said = `${c.underlying} at ${px(spot)}, breakeven ${px(even)}, short strike ${strike(short.strike)}${short.tested ? ", tested" : ""}`;
  return (
    <div className="pa-line wh-line" role="img" aria-label={said} title={said}>
      <span className="pa-line-zone" style={{ left: pc(even), right: 0 }} />
      {marks.map((m, i) => (
        <span key={m.text} className={i === 0 ? "pa-tick is-low" : "pa-tick is-high"} style={{ left: pc(m.v) }}>
          {m.text}
        </span>
      ))}
      <span className={short.tested ? "pa-line-mark is-out" : "pa-line-mark"} style={{ left: pc(spot) }} />
    </div>
  );
}

function timesText(n: number | null): string {
  return n === null ? "—" : n === 0 ? "never" : n === 1 ? "once" : `${n} times`;
}

/** Manage's tested flag across the cycle's shorts: tested if any is, else "no price" if any could not be judged. */
function CycleTested({ c }: { c: ManageWheelCycle }) {
  if (c.today.some((r) => r.tested)) return <TestedChip tested />;
  return c.today.some((r) => r.tested === null) ? <TestedChip tested={null} /> : null;
}

/** A cycle as a card: its net, where the stock stands, what it holds; its history, money and rules open
 *  from the foot. */
export function CycleCard({ c }: { c: ManageWheelCycle }) {
  const shorts = c.today.map((r) => `${r.leg}${Math.abs(r.quantity ?? 1) === 1 ? "" : ` ×${Math.abs(r.quantity!)}`}`);
  const dtes = [...new Set(c.today.map((r) => r.dte))].filter((d) => d !== null);
  return (
    <Card
      title={c.underlying}
      collapseKey={`wheel-${c.underlying}-${c.start ?? ""}`}
      className="pf-cq wh-cycle"
      help={cycleHelp()}
      warnings={
        <>
          <CycleTested c={c} />
          <StatusChip status={c.status} />
        </>
      }
    >
      {c.status === "unreconciled" && (
        <div className="pnl-neg wh-problems">
          <p>does not reconcile: its money is shown as far as the rows go, not a basis to trade on</p>
          <ul>
            {c.problems.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </div>
      )}
      <Lead
        value={c.pnlNet === null ? <span className="muted">—</span> : <span className={tone(c.pnlNet)}>{fmtCash(c.pnlNet)}</span>}
        unit={c.pnlNet === null ? "net unknown" : "net"}
      >
        {standWords(c)}
      </Lead>
      <PriceLine c={c} />
      <Sums
        rows={[
          {
            label: shorts.length > 1 ? "short options" : "short option",
            value: shorts.length === 0 ? "none" : shorts.map((t) => <span key={t}>{t}</span>),
          },
          dtes.length === 0
            ? null
            : dtes.length === 1 && dtes[0] === 0
              ? { label: "expires", value: "today" }
              : { label: "expires in", value: `${dtes.join(" and ")} day${dtes.length === 1 && dtes[0] === 1 ? "" : "s"}` },
          { label: "shares held", value: c.shares === null ? "—" : String(c.shares) },
          { label: "assigned", value: timesText(c.assignments) },
          {
            label: c.end === null ? "running" : "ran",
            value: daysText(c),
            title: c.startKnown === false ? "shares predate the history: at least this many" : undefined,
          },
        ]}
      />
      <BoxButtons>
        <BoxButton id={cycleBoxId(c, "history")}>History</BoxButton>
        <BoxButton id={cycleBoxId(c, "money")}>Money</BoxButton>
        <BoxButton id={cycleBoxId(c, "rules")}>Rules</BoxButton>
      </BoxButtons>
    </Card>
  );
}

export const NO_WHEEL = "no wheel running: a wheel starts with a short put sold alone or shares held";

/** What the cycles leave out or lack, as chips: the cash-settled names, and skate bands not read. */
function cycleWarnings(w: ManageWheel): ReactNode[] {
  const out: ReactNode[] = [];
  if (w.leftOut.length)
    out.push(
      <WarnChip key="left" label={`${w.leftOut.join(", ")} left out`} title="Cash-settled names left out">
        <p>{leftOutText(w.leftOut)}</p>
      </WarnChip>,
    );
  if (w.bandsMissing)
    out.push(
      <WarnChip key="bands" label="no skate bands" title="Skate bands not read">
        <p>skate bands: {w.bandsMissing}</p>
      </WarnChip>,
    );
  return out;
}

/** Cash-settled index names manage left out of the wheel, said once: no shares are delivered there. */
export function leftOutText(names: string[]): string | null {
  return names.length ? `left out, cash-settled (no shares are ever delivered): ${names.join(", ")}` : null;
}

/* ------------------------------------------------------------------ the cycles' lightbox */

function CycleDialog({
  cycles,
  trades,
  index,
  tab,
  onTab,
  onStep,
  onClose,
}: {
  cycles: ManageWheelCycle[];
  trades: ManageTrade[];
  index: number;
  tab: CycleTab;
  onTab: (tab: CycleTab) => void;
  onStep: (to: number) => void;
  onClose: () => void;
}) {
  const c = cycles[index]!;
  const fired = trades.filter((t) => c.tradeIds.includes(t.tradeId)).flatMap((t) => t.fired.filter((f) => f.rule.startsWith("wheel.")));
  const tabs: LightboxTab<CycleTab>[] = CYCLE_TABS.map((t) => ({
    ...t,
    badge: t.id === "rules" && fired.length ? `${fired.length} fired` : null,
  }));
  return (
    <CardLightbox count={cycles.length} index={index} onStep={onStep} onClose={onClose} wide>
      {(nav) => (
        <LightboxFrame
          kicker="wheel ›"
          title={`${c.underlying} · cycle from ${c.start ?? "?"}`}
          chips={<StatusChip status={c.status} />}
          tabs={tabs}
          tab={tab}
          onTab={onTab}
          position={nav.position}
          onPrev={nav.prev}
          onNext={nav.next}
          onClose={onClose}
        >
          <div className="pf-box-body">
            <CycleBody c={c} trades={trades} tab={tab} />
          </div>
        </LightboxFrame>
      )}
    </CardLightbox>
  );
}

/** The provider and the open lightbox around one account's wheel cards; the cycle buttons reach it
 *  through the portfolio tab's context, so they are the same buttons. */
function WheelBoxes({ a, children }: { a: ManageAccount; children: ReactNode }) {
  const lb = useOpenParam("wb");
  const cycles = a.wheel?.cycles ?? [];
  const ids = new Set(cycles.flatMap((c) => CYCLE_TABS.map((t) => cycleBoxId(c, t.id))));
  const index = cycles.findIndex((c) => cycleKey(c) === lb.open?.split(":")[0]);
  return (
    <PortfolioBoxContext.Provider value={{ open: lb.show, has: (id) => ids.has(id) }}>
      {children}
      {index >= 0 ? (
        <CycleDialog
          cycles={cycles}
          trades={a.trades}
          index={index}
          tab={boxTab(lb.open)}
          onTab={(t) => lb.step(cycleBoxId(cycles[index]!, t))}
          onStep={(to) => lb.step(cycles[to] ? cycleKey(cycles[to]!) : "")}
          onClose={lb.close}
        />
      ) : null}
    </PortfolioBoxContext.Provider>
  );
}

/* ------------------------------------------------------------------ what the wheel holds */

export interface WheelHolding {
  /** The names where a running cycle holds shares or an option. */
  names: string[];
  /** The option contracts those cycles hold, padding collapsed (`contractKey`). */
  symbols: ReadonlySet<string>;
  /** The same contracts as manage labels them ("2026-11-13 27C"), by name. */
  labels: ReadonlyMap<string, ReadonlySet<string>>;
}

/**
 * What the wheel holds today: each running cycle's open contracts and its names. A complete cycle, or
 * one gone flat and waiting for a put, holds nothing. Null with no wheel view (an evaluation written
 * before it), which keeps the tab's older by-name scope.
 */
export function wheelHolding(w: ManageWheel | null): WheelHolding | null {
  if (w === null) return null;
  const names = new Set<string>();
  const symbols = new Set<string>();
  const labels = new Map<string, Set<string>>();
  for (const c of w.cycles) {
    if (c.status === "complete" || c.status === "waiting") continue;
    if (!(c.shares ?? 0) && c.openOptions.length === 0) continue;
    names.add(c.underlying);
    for (const o of c.openOptions) {
      symbols.add(contractKey(o.symbol));
      if (!labels.has(c.underlying)) labels.set(c.underlying, new Set());
      labels.get(c.underlying)!.add(o.leg);
    }
  }
  return { names: [...names].sort(), symbols, labels };
}

/* ------------------------------------------------------------------ the tab */

/**
 * One account's wheel, laid out by question: what needs a look, how much it has made, how each cycle
 * stands. `named` heads it with the account, where the page shows several.
 */
export function WheelCards({ a: evaluated, named = false }: { a: ManageAccount; named?: boolean }) {
  // Each short's check on live quotes where they are fresh (liveLegs.ts); the evaluation's otherwise.
  const a = liveWheel(evaluated, useLiveMarks()?.payload ?? null);
  const holding = wheelHolding(a.wheel);
  // What needs a look goes by what the wheel holds today, not by every name it has ever
  // wheeled, so another trade on a wheel name (a PMCC) stays on its own tab.
  const look = {
    scope: holding?.names ?? null,
    held: holding?.symbols ?? null,
    cands: a.wheel?.intentCandidates ?? [],
    account: a.account,
  };
  // A card with nothing to show is left out, and a section whose cards are all left out goes too
  // (2026-11-12).
  const showLook = lookLines(a.attention, look).length > 0;
  const ledger = a.ledger ?? null;
  // A ledger with no name in it has nothing to show, whatever its note says (no history read, say).
  const showLedger = ledger !== null && (ledger.names?.length ?? 0) > 0;
  const showCycles = wheelHasContent(a.wheel);
  if (!showLook && !showLedger && !showCycles) return null;
  return (
    <WheelBoxes a={a}>
      <div className="pf-layout pf-plain pa-layout">
        {named ? <h2 className="wh-account">{accountTitle(a)}</h2> : null}
        {showLook ? (
          <Section tag={null} concept="risk" question="What needs a look?">
            <NeedsLookCard a={a.attention} {...look} />
          </Section>
        ) : null}
        {showLedger ? (
          <Section tag={null} concept="income" question="How much has it made?">
            <LedgerDesk ledger={a.ledger} />
          </Section>
        ) : null}
        {showCycles ? (
          <Section tag={null} concept="dir" question="How does each cycle stand?">
            <WheelCycles a={a} />
          </Section>
        ) : null}
      </div>
    </WheelBoxes>
  );
}

/**
 * The cycle states a reader picks between (2026-11-10), in the URL as `?state=`. "active" is what is
 * running now, and the default: open, waiting for a put, and unreconciled (a running cycle whose
 * history does not replay). Unreconciled gets its own amber choice only while one exists.
 */
export const CYCLE_STATES: Array<{ id: string; label: string; states: string[] | null; warn?: boolean }> = [
  { id: "active", label: "active", states: ["open", "waiting", "unreconciled"] },
  { id: "open", label: "open", states: ["open"] },
  { id: "waiting", label: "waiting", states: ["waiting"] },
  { id: "complete", label: "complete", states: ["complete"] },
  { id: "unreconciled", label: "unreconciled", states: ["unreconciled"], warn: true },
  { id: "all", label: "all", states: null },
];

export function cyclesIn(cycles: ManageWheelCycle[], id: string): ManageWheelCycle[] {
  const pick = CYCLE_STATES.find((s) => s.id === id) ?? CYCLE_STATES[0]!;
  return pick.states === null ? cycles : cycles.filter((c) => pick.states!.includes(c.status));
}

/** One cycle as a row: the figures its card leads with, and the card itself when it opens. */
function cycleRow(c: ManageWheelCycle): CardRow {
  const short = c.today[0];
  return {
    key: cycleKey(c),
    symbol: c.underlying,
    shape: `since ${c.start ?? "—"}${c.end ? ` to ${c.end}` : ""}`,
    cash: c.pnlNet,
    label: standWords(c),
    after: short ? `short ${short.leg}, ${expiryWords(short.dte)}` : `${c.shares ?? 0} shares, ${daysText(c)}`,
    chips: (
      <>
        <CycleTested c={c} />
        <StatusChip status={c.status} />
      </>
    ),
    card: <CycleCard c={c} />,
  };
}

/** The cycles in the chosen state, as cards or rows; the choice of state is in the URL, the view remembered. */
function CycleList({
  cycles,
  warnings = null,
  asOf = null,
}: {
  cycles: ManageWheelCycle[];
  /** Warning chips beside the state choices, at the row's right. */
  warnings?: ReactNode;
  /** The skate bands' day, where a card head keeps its "as of". */
  asOf?: string | null;
}) {
  const [params, setParams] = useSearchParams();
  const [view, setView] = useViewChoice("wheel");
  const raw = params.get("state");
  const current = CYCLE_STATES.some((s) => s.id === raw) ? raw! : "active";
  const shown = cyclesIn(cycles, current);
  const pick = (id: string) => {
    const next = new URLSearchParams(params);
    if (id === "active") next.delete("state");
    else next.set("state", id);
    setParams(next, { replace: true });
  };
  const choices = CYCLE_STATES.filter((s) => !s.warn || cyclesIn(cycles, s.id).length > 0 || current === s.id);
  return (
    <>
      <div className="pos-controls">
        <div className="history-controls wh-states" role="group" aria-label="Cycle state">
          {choices.map((s) => (
            <button
              key={s.id}
              type="button"
              className={current === s.id ? "chip chip-ok" : "chip"}
              data-hue={s.warn ? "warn" : undefined}
              aria-pressed={current === s.id}
              onClick={() => pick(s.id)}
            >
              {s.label} {cyclesIn(cycles, s.id).length}
            </button>
          ))}
        </div>
        {warnings ? <span className="card-warns">{warnings}</span> : null}
        {asOf ? <span className="card-asof">{asOf}</span> : null}
        <span className="pos-tools">
          <ViewSwitch view={view} onChange={setView} />
        </span>
      </div>
      {shown.length === 0 ? (
        <p className="muted">No {current === "all" ? "" : `${current} `}cycles.</p>
      ) : view === "rows" ? (
        <CardRows rows={shown.map((c) => cycleRow(c))} />
      ) : (
        shown.map((c) => <CycleCard key={cycleKey(c)} c={c} />)
      )}
    </>
  );
}

/** Whether the cycles section has anything to show: a cycle, a name left out, a flagged delivery or
 *  history outside any cycle. With none (no wheel running, or an evaluation before the wheel view)
 *  the section is left out rather than drawn to say so (2026-11-12). */
export function wheelHasContent(w: ManageWheel | null): boolean {
  if (w === null) return false;
  return (
    w.cycles.length > 0 ||
    leftOutText(w.leftOut) !== null ||
    w.flagged.length > 0 ||
    Object.values(w.outside).some((rows) => rows.length > 0)
  );
}

/** The wheel's cycles, a card or a row each; nothing when there are none (the section is left out then). */
function WheelCycles({ a }: { a: ManageAccount }) {
  const w = a.wheel;
  if (w === null) return null;
  const flagged = w.flagged;
  const outside = Object.entries(w.outside).filter(([, rows]) => rows.length > 0);
  const chips = cycleWarnings(w);
  return (
    <>
      {w.cycles.length === 0 ? (
        chips.length > 0 ? (
          <span className="card-warns">{chips}</span>
        ) : null
      ) : (
        <CycleList
          cycles={w.cycles}
          warnings={chips.length > 0 ? chips : null}
          asOf={w.bandsDay && !w.bandsMissing ? `skate bands from ${w.bandsDay}` : null}
        />
      )}
      {flagged.length > 0 && (
        <Card title="Deliveries nothing explains" collapseKey="deliveries nothing explains" className="wh-wide">
          <ul style={{ margin: 0 }}>
            {flagged.map((f, i) => (
              <li key={i}>
                {f.underlying} · {f.date ?? "?"} · {f.kind}
                {f.row ? `: ${f.row}` : ""}
              </li>
            ))}
          </ul>
        </Card>
      )}
      {outside.length > 0 && (
        <Card title="History outside any cycle" collapseKey="history outside any cycle" className="wh-wide">
          <p className="muted" style={{ marginTop: 0 }}>
            rows manage read for a name that belong to no wheel cycle (a call sold with no shares behind it, say), listed as it wrote them
          </p>
          <ul style={{ margin: 0 }}>
            {outside.map(([name, rows]) => (
              <li key={name}>
                {name}: {rows.join(" · ")}
              </li>
            ))}
          </ul>
        </Card>
      )}
    </>
  );
}

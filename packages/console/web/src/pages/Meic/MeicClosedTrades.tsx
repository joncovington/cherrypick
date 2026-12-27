/**
 * MEIC's history tab: the closed trades of one session or a date range. Its head card holds the tab's
 * controls in place of the module header's; under it what the trades made, how they ended, and every one of
 * them. The two cards read the head card's scope alone. The table's own filters narrow the table, whose
 * footer then says what the rows left add up to.
 */
import { useRef, useState } from "react";
import type { MeicEnding, MeicTradeRef, MeicTradeTotals } from "@console/shared";
import { useMeic } from "../../lib/api";
import { fmtCount } from "../../lib/format";
import { Section } from "../../components/Section";
import { Card } from "../../components/DataTable";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { ModeToggle } from "../../components/ModeToggle";
import { DateRangePicker } from "../../components/table/DatePicker";
import { etToday, presetRange, useUrlDateRange } from "../../components/table/DateRange";
import { fmtUsdPlain } from "../../components/summary/kit";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Cost, Foot, IntegrityChip, More, Pick, SessionStep, ZeroBar, condors, dayLabel, type MeicHeadProps } from "./SummarySlide";
import { ClosedTradesTable, ENDING_CLASS, useClosedTable, type MeicScope } from "./MeicTables";
import { CardWait } from "../../components/CardWait";

const SPANS = ["day", "this week", "this month", "30 days"] as const;
const PRESET = { "this week": "week", "this month": "month", "30 days": "30d" } as const;

/** Which of the head card's spans the address's dates are; null for a range picked by hand. */
export function spanOf(from: string | null, to: string | null, today: string): (typeof SPANS)[number] | null {
  if (from === null && to === null) return "day";
  const hit = (["this week", "this month", "30 days"] as const).find((s) => {
    const [f, t] = presetRange(PRESET[s], today);
    return f === from && t === to;
  });
  return hit ?? null;
}

const HEAD_HELP: CardHelpContent = {
  title: "Which trades these are",
  body: (
    <>
      <HelpSection title="A session or a range">
        <p>
          Day reads the session picked here, the same one every MEIC tab reads. The other spans end today, and pick dates takes any two
          days. A condor belongs to the session it was entered in.
        </p>
      </HelpSection>
      <HelpSection title="Which arms">
        <p>
          With no arm picked, these are the arms&apos; own trades. The control arm and past advisor arms trade far more often, so they are
          left out until one is picked.
        </p>
      </HelpSection>
    </>
  ),
};

function HeadCard({ p }: { p: MeicHeadProps }) {
  const [open, setOpen] = useState(false);
  const { from, to, setRange } = useUrlDateRange();
  const today = etToday();
  const span = spanOf(from, to, today);
  return (
    <Card
      title="MEIC"
      collapseKey="meic-history-head"
      className="is-head lv-12 mt-head"
      help={HEAD_HELP}
      controls={
        <>
          <ModeToggle mode={p.mode} onChange={p.onMode} underlined />
          <Pick
            label="range"
            options={SPANS}
            value={span}
            onPick={(s) => (s === "day" ? setRange(null, null) : setRange(...presetRange(PRESET[s], today)))}
          />
          {span === "day" && (
            <span className="mt-day">
              <SessionStep p={p} latest={p.day === null ? p.session : null} />
            </span>
          )}
          <DateRangePicker from={from} to={to} today={today} onChange={setRange} />
        </>
      }
      warnings={<IntegrityChip p={p} open={open} onToggle={() => setOpen((v) => !v)} />}
    >
      {p.pickers === undefined ? null : <div className="mt-pickers">{p.pickers}</div>}
      {open ? <div className="mt-integrity-body">{p.integrity}</div> : null}
    </Card>
  );
}

const MADE_HELP: CardHelpContent = {
  title: "How the net is reached",
  body: (
    <>
      <HelpSection title="The column">
        <p>
          Entry is the premium taken in. Exit is what stops, early closes and settlement cost. Together they are the gross; less trading
          fees and settlement fees, it is the net. Each line is the sum of that column in the table below.
        </p>
      </HelpSection>
      <HelpSection title="Slippage">
        <p>What the modeled fills gave up against the middle of the quotes. It is already inside entry and exit.</p>
      </HelpSection>
    </>
  ),
};

const cents = (v: number) => Math.round(v * 100) / 100;

export function MadeCard({ t }: { t: MeicTradeTotals }) {
  const c = t.closed;
  const whole = t.settlementFees === null && t.gross !== null && t.net !== null;
  const rows = [
    ...(c === undefined
      ? []
      : [
          { label: "Entry", value: <Cash v={c.entry} /> },
          { label: "Exit", value: <Cash v={c.exit} /> },
        ]),
    { label: "Gross", value: <Cash v={t.gross} />, total: true },
    // With the split missing on any row, the one figure that takes the gross to the net is both together.
    whole
      ? { label: "Fees, settlement included", value: <Cost v={cents(t.gross! - t.net!)} /> }
      : { label: "Fees", value: <Cost v={t.fees} /> },
    { label: "Settlement fees", value: <Cost v={t.net === null ? null : t.settlementFees} /> },
    { label: "Net", value: <Cash v={t.net} />, total: true },
  ];
  const days = t.sessions > 1 ? ` over ${fmtCount(t.sessions)} sessions` : "";
  const some = t.slippageTrades < t.trades;
  return (
    <Card
      title="What they made"
      collapseKey="meic-history-made"
      className="pf-cq fl-w6"
      help={MADE_HELP}
      warnings={
        <span className="chip">
          {t.slippageTrades === 0
            ? "slippage n/r"
            : `slippage ${fmtUsdPlain(t.slippage)}${some ? ` on ${fmtCount(t.slippageTrades)} of ${fmtCount(t.trades)}` : ""}, in the fills`}
        </span>
      }
    >
      <Lead value={<Cash v={t.net} />} unit="net">
        {t.net === null
          ? `fees not recorded on ${fmtCount(t.trades - t.feesTrades)} of ${condors(t.trades)}`
          : `${fmtCount(c?.wins ?? null)} of ${condors(t.trades)} won${days}, after every cost`}
      </Lead>
      <dl className="lt-sums mt-sums ct-made">
        {rows.map((r) => (
          <div key={r.label} className={r.total === true ? "is-total" : undefined}>
            <dt>{r.label}</dt>
            <dd>{r.value}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}

export const ENDING_NAME: Record<MeicEnding, string> = {
  expired: "Expired worthless",
  stopped: "Stopped",
  settled: "Settled in the money",
  early: "Closed early",
  part: "One side still held",
};

const ENDED_HELP: CardHelpContent = {
  title: "How each condor ended",
  body: (
    <>
      <HelpSection title="One ending a condor">
        <p>
          <strong>Expired worthless</strong>: both sides reached the close out of the money. <strong>Stopped</strong>: a side was bought
          back at its stop. <strong>Settled in the money</strong>: a side held to the close finished past its short strike; one whose other
          side was stopped is counted here too. <strong>Closed early</strong>: the loop closed it before the bell without a stop, such as
          before a Fed decision.
        </p>
      </HelpSection>
      <HelpSection title="Narrowing the table">
        <p>Press an ending to see only its trades below, and again to see them all. The largest win and loss open in the table.</p>
      </HelpSection>
    </>
  ),
};

/** "Dec 21 10:24 bp-25k": the day only where the trades span more than one. */
function refWords(r: MeicTradeRef, oneSession: boolean): string {
  const day = oneSession ? "" : `${dayLabel(r.tradeDate).replace(/^\w+, /, "")} `;
  const at = r.entryTime !== null && r.entryTime.length >= 16 ? r.entryTime.slice(11, 16) : "";
  return `${day}${at} ${r.arm ?? ""}`.trim();
}

export function EndedCard({
  t,
  picked,
  onPick,
  onShow,
}: {
  t: MeicTradeTotals;
  picked: MeicEnding | null;
  onPick: (e: MeicEnding | null) => void;
  onShow: (id: string, dir: "asc" | "desc") => void;
}) {
  const c = t.closed;
  if (c === undefined) return null;
  const max = Math.max(...c.endings.map((e) => Math.abs(e.net ?? 0)), 1);
  const said = c.endings.map((e) => `${fmtCount(e.trades)} ${ENDING_NAME[e.ending].toLowerCase()}`).join(", ");
  const ref = (label: string, r: MeicTradeRef | null, dir: "asc" | "desc") => {
    if (r === null) return null;
    const words = `${label}, ${refWords(r, t.sessions <= 1)}`;
    const id = r.icOrderId;
    return (
      <div>
        <dt>
          {id === null ? (
            words
          ) : (
            <button type="button" className="link-button" onClick={() => onShow(id, dir)}>
              {words} ›
            </button>
          )}
        </dt>
        <dd>
          <Cash v={r.net} />
        </dd>
      </div>
    );
  };
  return (
    <Card title="How they ended" collapseKey="meic-history-ended" className="pf-cq fl-w6" help={ENDED_HELP}>
      <div className="mt-stack" role="img" aria-label={said}>
        {c.endings.map((e) => (
          <i key={e.ending} className={ENDING_CLASS[e.ending]} style={{ flexGrow: e.trades }} />
        ))}
      </div>
      <table className="ct-ends">
        <thead>
          <tr>
            <th scope="col">Ended</th>
            <th scope="col">Condors</th>
            <th aria-hidden="true" />
            <th scope="col">Net</th>
          </tr>
        </thead>
        <tbody>
          {c.endings.map((e) => (
            <tr key={e.ending} className={picked === e.ending ? "is-picked" : undefined}>
              <th scope="row">
                <button type="button" aria-pressed={picked === e.ending} onClick={() => onPick(picked === e.ending ? null : e.ending)}>
                  <i className={`ct-dot ${ENDING_CLASS[e.ending]}`} />
                  {ENDING_NAME[e.ending]}
                </button>
              </th>
              <td>{fmtCount(e.trades)}</td>
              <td>
                <ZeroBar v={e.net} max={max} />
              </td>
              <td>
                <Cash v={e.net} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <dl className="lt-sums ct-refs">
        {t.trades > 1 && ref(c.best !== null && c.best.net > 0 ? "Largest win" : "Smallest loss", c.best, "desc")}
        {t.trades > 1 && ref(c.worst !== null && c.worst.net <= 0 ? "Largest loss" : "Smallest win", c.worst, "asc")}
        <div>
          <dt>Average per condor</dt>
          <dd>
            <Cash v={t.net === null ? null : cents(t.net / t.trades)} />
          </dd>
        </div>
      </dl>
      <Foot>
        <More to="/meic/exits">Exits</More>
        <More to="/meic/sessions">Sessions</More>
      </Foot>
    </Card>
  );
}

export function MeicClosedTrades(p: MeicHeadProps & { scope: MeicScope; reasons: string[]; ready: boolean }) {
  const { mode, scope } = p;
  const table = useClosedTable(mode, scope);
  const list = useRef<HTMLDivElement>(null);
  // The scope's own totals, whatever the table is narrowed to.
  const q = useMeic(mode, {
    ...scope,
    view: "history",
    outcome: "all",
    reason: null,
    search: "",
    from: table.from,
    to: table.to,
    limit: 1,
    offset: 0,
  });
  // The last answer stands while the next loads, but never one ledger's figures under the other's name.
  const t = q.data !== undefined && q.data.mode === mode && p.ready ? q.data.totals : null;
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout">
      <Section concept="stand" tag={null} question="Which trades are these?">
        <HeadCard p={p} />
      </Section>
      {q.isError && (
        <p className="ts-empty">the ledger could not be read: {q.error instanceof Error ? q.error.message : "unknown error"}</p>
      )}
      {t === null && !q.isError && <CardWait shape="page" />}
      {t !== null && t.trades > 0 && (
        <Section concept="stand" tag={null} question="What did they add up to?">
          <MadeCard t={t} />
          <EndedCard
            t={t}
            picked={table.ending}
            onPick={(e) => {
              table.pickEnding(e);
              if (e !== null) list.current?.scrollIntoView({ block: "start" });
            }}
            onShow={table.show}
          />
        </Section>
      )}
      {t !== null && (
        <div ref={list} className="ct-list">
          <Section concept="hist" tag={null} question="What happened on each one?">
            <ClosedTradesTable mode={mode} scope={scope} reasons={p.reasons} t={table} className="lv-12" />
          </Section>
        </div>
      )}
    </div>
  );
}

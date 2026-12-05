import { useState } from "react";
import type { BwbCycleRow, TradingMode } from "@console/shared";
import { useBwbHistory, useBwbMeta } from "../../lib/api";
import { PnlCell, fmtMoney } from "../../components/DataTable";
import { Pager, ScopeSelect, usePage } from "../../components/ScopeBar";
import { ArmSelect } from "../../components/ArmSelect";
import { HistoryTable } from "../../components/table/HistoryTable";
import { useUrlDateRange } from "../../components/table/DateRange";
import type { ColumnDef } from "../../components/table/columns";
import { fmtStrike } from "../../lib/optionFormat";
import { fmtCash, fmtPrice } from "../../lib/format";
import { Section } from "../../components/Section";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";

const HISTORY_HELP: CardHelpContent = {
  title: "Completed positions",
  body: (
    <>
      <HelpSection title="The money">
        <p>
          Entry and exit are signed whole-position cash, then how the position ended, gross, every cost, and net: gross − fees − settlement
          − slippage = net. bwb prices fills at mid and charges slippage as a cost, so it is subtracted.
        </p>
      </HelpSection>
      <HelpSection title="The add-on">
        <p>
          The add-on columns are blank when its trigger never fired. The add-on&apos;s credit and strikes are shown apart from the
          fly&apos;s.
        </p>
      </HelpSection>
    </>
  ),
};

/**
 * Completed positions in the suite's standard trade layout (docs/conventions/money-layout.md): entry and exit as
 * signed whole-position cash, how each ended, gross, then every cost, then net.
 *
 * bwb prices fills at mid and CHARGES slippage as a cost, so `slip` is subtracted here -- the other
 * of the suite's two slippage models from flies and meic, and the column's title says so.
 */
const COLUMNS: ColumnDef<BwbCycleRow>[] = [
  {
    id: "dates",
    header: "entry → close",
    kind: "describe",
    render: (r) => (
      <>
        {r.entrySession}
        <span className="muted"> → {r.closedSession ?? "—"}</span>
      </>
    ),
  },
  { id: "symbol", header: "symbol", kind: "describe", render: (r) => r.symbol },
  { id: "arm", header: "arm", kind: "describe", render: (r) => r.arm },
  {
    id: "strikes",
    header: "near/body x2/far",
    kind: "describe",
    numeric: true,
    render: (r) => (
      <>
        {fmtStrike(r.nearStrike)}
        <span className="muted"> / </span>
        {fmtStrike(r.bodyStrike)}x2
        <span className="muted"> / </span>
        {fmtStrike(r.farStrike)}
      </>
    ),
  },
  {
    id: "addonStrikes",
    header: "add-on short/long",
    title: "the add-on put credit spread's strikes, short then long — blank when it never fired",
    kind: "describe",
    numeric: true,
    render: (r) =>
      r.addonShortStrike === null ? (
        <span className="muted">—</span>
      ) : (
        <>
          {fmtStrike(r.addonShortStrike)}
          <span className="muted"> / </span>
          {fmtStrike(r.addonLongStrike)}
        </>
      ),
  },
  {
    id: "addonPrice",
    header: "add-on",
    title: "the add-on's own credit, per share, when its trigger fired",
    kind: "describe",
    render: (r) =>
      r.addonFiredAt === null ? (
        <span className="muted">never fired</span>
      ) : (
        <span className="chip chip-warn integrity-chip" title="the add-on's own credit, per share">
          {fmtPrice(r.addonCredit)}
        </span>
      ),
  },
  { id: "qty", header: "qty", kind: "describe", numeric: true, render: (r) => r.quantity ?? "—" },
  {
    id: "price",
    header: "price",
    title: "the fly's own net credit, per share",
    kind: "describe",
    numeric: true,
    render: (r) => fmtPrice(r.entryCredit),
  },
  { id: "how", header: "how", kind: "describe", className: "muted", render: (r) => r.exitKind ?? "—" },
  { id: "reason", header: "exit reason", kind: "describe", className: "muted", render: (r) => r.exitReason ?? "—" },
  {
    id: "entry",
    header: "entry",
    title: "the fly's opening credit, whole position: + received, − paid",
    kind: "money",
    render: (r) => fmtCash(r.entryCash),
  },
  {
    id: "addon",
    header: "add-on $",
    title: "the add-on credit spread's credit, whole position, on the session its trigger fired — blank when it never fired",
    kind: "money",
    render: (r) => (r.addOnCash === null ? <span className="muted">—</span> : fmtCash(r.addOnCash)),
  },
  { id: "exit", header: "exit", title: "the close or the settlement, whole position", kind: "money", render: (r) => fmtCash(r.exitCash) },
  { id: "gross", header: "gross", title: "entry + exit, before any cost", kind: "money", render: (r) => fmtMoney(r.grossPnl) },
  {
    id: "fees",
    header: "fees",
    title: "commissions and exchange fees",
    kind: "money",
    className: "muted",
    render: (r) => (
      <span title={r.settlementFees === null ? "includes settlement: its share was not recorded" : undefined}>{fmtMoney(r.fees)}</span>
    ),
  },
  {
    id: "settle",
    header: "settle",
    title: "exercise / assignment fees at settlement",
    kind: "money",
    className: "muted",
    render: (r) => (r.settlementFees === null ? "n/r" : fmtMoney(r.settlementFees)),
  },
  {
    id: "slip",
    header: "slip",
    title: "charged as a cost in bwb, and subtracted",
    kind: "money",
    className: "muted",
    render: (r) => fmtMoney(r.slippage),
  },
  {
    id: "net",
    header: "net",
    title: "gross − fees − settlement − slippage",
    kind: "money",
    pinned: true,
    render: (r) => <PnlCell v={r.netPnl} />,
  },
];

/**
 * The columns the server orders the whole history by -- `BWB_HISTORY_SORTS` in
 * server/src/readers/bwb.ts, which must name the same ids (a server test reads both). Strikes and
 * the add-on's state are composite cells, and the exit reason is prose, so they stay unsorted.
 */
const BWB_HISTORY_SORTS = ["dates", "symbol", "arm", "qty", "price", "entry", "addon", "exit", "gross", "fees", "settle", "slip", "net"];

export function HistoryTab({ mode = "paper" }: { mode?: TradingMode }) {
  const [arm, setBook] = useState<string | null>(null);
  const [symbol, setSymbol] = useState<string | null>(null);
  const { from, to } = useUrlDateRange();
  const meta = useBwbMeta(mode);
  const { page, setOffset, setLimit, toggleSort } = usePage([arm, symbol, from, to, mode]);
  const { data, isLoading, isError, isPlaceholderData } = useBwbHistory({ arm, symbol, from, to }, page, mode);
  // Null when nothing matched: an empty book has no totals, so no chip rather than a row of zeros.
  const t = data?.totals ?? null;

  return (
    <div className="pf-layout">
      <Section concept="hist" question="How has each arm done?">
        <HistoryTable
          table="bwb-history"
          title="completed positions"
          help={HISTORY_HELP}
          defs={COLUMNS}
          sort={page}
          onSort={toggleSort}
          serverSorts={BWB_HISTORY_SORTS}
          rows={data?.rows ?? []}
          rowKey={(r) => r.positionId}
          loading={isLoading}
          isError={isError}
          busy={isPlaceholderData}
          empty={
            from !== null || to !== null
              ? "no position closed in this date range"
              : data?.mode === "live"
                ? "no live trades yet -- the live pilot has not completed a position"
                : "no completed positions yet -- results fill in as the daily ladder settles at expiry"
          }
          updatedAt={data === undefined ? undefined : Date.now()}
          dateBasis="closed"
          filters={
            <>
              <ArmSelect module="bwb" value={arm} options={meta.data?.arms} onChange={setBook} />
              <ScopeSelect label="symbol filter" value={symbol} options={meta.data?.symbols} onChange={setSymbol} allLabel="all symbols" />
            </>
          }
          footer={
            data !== undefined && (
              <>
                {t !== null && (
                  <span
                    className="chip"
                    title="Over every completed position matching these filters — not just this page. Gross − fees − settlement − slippage = net: bwb charges slippage as a cost."
                  >
                    net <PnlCell v={t.net} /> · gross {fmtMoney(t.gross)} · fees {fmtMoney(t.fees)} · settlement{" "}
                    {fmtMoney(t.settlementFees)} · slippage {fmtMoney(t.slippage)}
                  </span>
                )}
                <Pager offset={data.offset} limit={data.limit} total={data.total} onOffset={setOffset} onLimit={setLimit} />
              </>
            )
          }
        />
      </Section>
    </div>
  );
}

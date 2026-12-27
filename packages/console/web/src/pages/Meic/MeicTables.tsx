import { useEffect, useMemo, useState, type KeyboardEvent } from "react";
import { useSearchParams } from "react-router-dom";
import type { MeicEnding, MeicTradeRow, MeicTradeTotals, TradingMode } from "@console/shared";
import { useMeic } from "../../lib/api";
import { DataCard, PnlCell, fmtMoney, fmtNum, type SortHeader, type SortState } from "../../components/DataTable";
import { Pager, usePage } from "../../components/ScopeBar";
import { fmtCash, fmtIvr, fmtPrice } from "../../lib/format";
import { HistoryTable } from "../../components/table/HistoryTable";
import { useUrlDateRange } from "../../components/table/DateRange";
import type { ColumnDef } from "../../components/table/columns";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { asCost } from "../../lib/attribution";
import { MeicTradeDetail } from "./MeicTradeDetail";
import { Cash, Pick, dayLabel } from "./SummarySlide";
import { ModelledChip } from "../../components/ModelledMark";

/**
 * MEIC's two trade tables in the suite's standard layout (docs/conventions/money-layout.md, "Trade histories and
 * reports"): `positions` is every iron condor the session held, entry side only; `history` is the
 * closed ones, with entry and exit as signed cash, how it ended, gross, fees, settlement, slippage
 * and net. Both are pages of one server query (`view`), so a row cannot mean two things.
 *
 * MEIC's slippage is conceded inside the modelled fill prices, so it is already in gross: the
 * column is a measure and nothing subtracts it.
 */

export interface MeicScope {
  day: string | null;
  symbol: string | null;
  profile: string | null;
  era: string | null;
}

const OUTCOMES = ["all", "wins", "losses"] as const;

function StatusBadge({ status }: { status: string }) {
  const s = status.toLowerCase();
  const cls = s.includes("stop") ? "chain-badge-short" : s.includes("expire") ? "chain-badge-long" : "";
  return <span className={`chain-badge ${cls}`}>{status}</span>;
}

function sessionLabel(day: string | null): string {
  return day !== null ? ` on ${day}` : " on the latest session";
}

/** The entry's clock time, the figure the `time` cells show. */
function clockOf(entryTime: string | null): string | null {
  return entryTime !== null && entryTime.length >= 16 ? entryTime.slice(11, 16) : null;
}

/**
 * The column ids the server can order the WHOLE trade log by (`MEIC_TRADE_SORTS` in
 * server/src/readers/meic.ts; a server test holds the two lists together). Both paged tables here
 * sort through it; the unpaged live history sorts in the browser by each column's `sortValue`.
 */
export const MEIC_TRADE_SORTS = [
  "date",
  "arm",
  "time",
  "sym",
  "put",
  "call",
  "wing",
  "qty",
  "price",
  "entry",
  "exit",
  "gross",
  "fees",
  "settle",
  "slip",
  "net",
] as const;

const POSITION_HEADERS: Array<string | SortHeader> = [
  { label: "time", k: "time" },
  { label: "sym", k: "sym" },
  { label: "put", k: "put" },
  { label: "call", k: "call" },
  { label: "wing", k: "wing" },
  { label: "qty", k: "qty" },
  { label: "price", k: "price" },
  { label: "entry", k: "entry" },
  "IVR",
  "status",
];

export function MeicPositionsTable({ mode, scope }: { mode: TradingMode; scope: MeicScope }) {
  const { page, setOffset, setLimit, toggleSort } = usePage([mode, scope.day, scope.symbol, scope.profile, scope.era]);
  // The positions are server-paged too, so their headers drive the server's sort: the DataCard's
  // sort state is the page's, not a browser sort of the fetched rows.
  const sort: SortState = { key: page.sort ?? null, dir: page.dir ?? "desc", toggle: toggleSort };
  const { data, isLoading, isError, isPlaceholderData, dataUpdatedAt } = useMeic(mode, {
    ...scope,
    view: "positions",
    outcome: "all",
    reason: null,
    search: "",
    ...page,
  });
  const rows = data?.trades.rows ?? [];
  const total = data?.trades.total ?? 0;
  return (
    <DataCard
      title={`Positions — ${total.toLocaleString()}${sessionLabel(scope.day)}`}
      headers={POSITION_HEADERS}
      sort={sort}
      numFrom={2}
      loading={isLoading}
      isError={isError}
      rowCount={rows.length}
      skeletonRows={10}
      busy={isPlaceholderData}
      empty="no positions on this session"
      updatedAt={dataUpdatedAt}
      footer={
        total > 0 && (
          <Pager
            offset={data?.trades.offset ?? page.offset}
            limit={data?.trades.limit ?? page.limit}
            total={total}
            onOffset={setOffset}
            onLimit={setLimit}
          />
        )
      }
    >
      {rows.map((t) => (
        <tr key={`${t.mode}-${t.id}`}>
          <td className="muted">{t.entryTime?.slice(11, 16) ?? "—"}</td>
          <td>{t.symbol}</td>
          <td>{fmtNum(t.putStrike, 0)}</td>
          <td>{fmtNum(t.callStrike, 0)}</td>
          <td>{fmtNum(t.wingWidth, 0)}</td>
          <td>{fmtNum(t.quantity, 0)}</td>
          <td>{fmtPrice(t.netCredit)}</td>
          <td>{fmtCash(t.entryCash)}</td>
          <td className="muted">{fmtIvr(t.ivRankAtEntry)}</td>
          <td>
            <StatusBadge status={t.status} />
          </td>
        </tr>
      ))}
    </DataCard>
  );
}

const strike = (v: number | null) => (v === null ? "—" : v.toLocaleString("en-US"));
/** "Dec 22", with the year once it is not this one. */
const shortDay = (iso: string) => dayLabel(iso).replace(/^\w+, /, "");

/** How a condor ended, in the words its legs do on the today tab. */
export function endingWords(r: Pick<MeicTradeRow, "ending" | "stoppedSides" | "exitReason">): string {
  const sides = r.stoppedSides ?? [];
  const stopped = sides.length === 2 ? "both sides stopped" : sides.length === 1 ? `${sides[0]!} side stopped` : "stopped";
  switch (r.ending) {
    case "expired":
      return "expired worthless";
    case "stopped":
      return stopped;
    case "settled":
      // A side settles only when it was held, so with one stopped it was the other.
      return sides.length === 1 ? `${sides[0]!} stopped, ${sides[0] === "put" ? "call" : "put"} settled` : "settled in the money";
    case "early":
      return "closed early";
    case "part":
      return `${stopped}, rest held`;
    default:
      return r.exitReason ?? "—";
  }
}

export const ENDING_CLASS: Record<MeicEnding, string> = {
  expired: "is-worthless",
  stopped: "is-stopped",
  settled: "is-settled",
  early: "is-other",
  part: "is-other",
};

const quiet = (v: number | null) => (v === 0 ? "ct-quiet" : undefined);

/**
 * The history's columns (components/table/columns.ts): which condor it was, how it ended and the row adding
 * up. Costs are signed, so entry through settlement sum to the net as read. MEIC's slippage is conceded
 * inside the modelled fill prices, so `slip` is a measure beside the costs and nothing subtracts it.
 */
export function historyColumns(oneSession: boolean): ColumnDef<MeicTradeRow>[] {
  return [
    {
      id: "date",
      sortValue: (r) => `${r.tradeDate} ${r.entryTime ?? ""}`,
      header: "Entered",
      title: "when it was entered, New York time",
      kind: "describe",
      layoutClass: "ct-date",
      render: (r) => (
        <span title={r.tradeDate}>
          {oneSession ? null : <span className="ct-day">{shortDay(r.tradeDate)} </span>}
          {clockOf(r.entryTime) ?? "—"}
        </span>
      ),
    },
    {
      id: "arm",
      sortValue: (r) => r.arm ?? null,
      header: "Arm",
      kind: "describe",
      layoutClass: "ct-arm",
      render: (r) => <span title={r.arm ?? "no arm recorded"}>{r.arm ?? "—"}</span>,
    },
    {
      id: "put",
      sortValue: (r) => r.putStrike,
      header: "Condor",
      title: "the short put and short call, and how wide the wings are; sorts by the short put",
      kind: "describe",
      layoutClass: "ct-condor",
      render: (r) => (
        <>
          {r.symbol} {strike(r.putStrike)} / {strike(r.callStrike)}{" "}
          <small>
            {fmtNum(r.wingWidth, 0)} wide{r.quantity !== null && r.quantity > 1 ? `, ${String(r.quantity)} lots` : ""}
          </small>
        </>
      ),
    },
    {
      id: "ended",
      header: "Ended",
      kind: "describe",
      layoutClass: "ct-ended",
      render: (r) => (
        <span title={r.exitReason ?? undefined}>
          {r.ending != null && <i className={`ct-dot ${ENDING_CLASS[r.ending]}`} />}
          {/* Where the arm has no column of its own it leads this line. */}
          <span className="ct-arm-in">{r.arm ?? "no arm"}, </span>
          {endingWords(r)}
        </span>
      ),
    },
    {
      id: "price",
      sortValue: (r) => r.netCredit,
      header: "Price",
      title: "net entry credit per share",
      kind: "describe",
      numeric: true,
      hiddenAtFirst: true,
      layoutClass: "ct-extra",
      render: (r) => fmtPrice(r.netCredit),
    },
    {
      id: "qty",
      sortValue: (r) => r.quantity,
      header: "Quantity",
      kind: "describe",
      numeric: true,
      hiddenAtFirst: true,
      layoutClass: "ct-extra",
      render: (r) => fmtNum(r.quantity, 0),
    },
    {
      id: "ivr",
      header: "IV rank",
      title: "IV rank at entry",
      kind: "describe",
      numeric: true,
      hiddenAtFirst: true,
      layoutClass: "ct-extra",
      render: (r) => fmtIvr(r.ivRankAtEntry),
    },
    {
      id: "entry",
      sortValue: (r) => r.entryCash,
      header: "Entry",
      title: "entry cash flow for the whole position: + received, − paid",
      kind: "money",
      layoutClass: "ct-cash ct-entry",
      render: (r) => <span className={quiet(r.entryCash)}>{fmtCash(r.entryCash)}</span>,
    },
    {
      id: "exit",
      sortValue: (r) => r.exitCash,
      header: "Exit",
      title: "the close, the stop, or the settlement at the bell",
      kind: "money",
      layoutClass: "ct-cash ct-exit",
      render: (r) => <span className={quiet(r.exitCash)}>{fmtCash(r.exitCash)}</span>,
    },
    {
      id: "gross",
      sortValue: (r) => r.gross,
      header: "Gross",
      title: "entry + exit, before any cost",
      kind: "money",
      layoutClass: "ct-gross",
      render: (r) => <Cash v={r.gross} />,
    },
    {
      id: "fees",
      sortValue: (r) => r.fees,
      header: "Fees",
      title: "trading fees: commissions and exchange fees",
      kind: "money",
      layoutClass: "ct-cost ct-fees",
      render: (r) =>
        r.fees === null && r.gross !== null ? (
          <span title="this trade's fees were never recorded: not $0, unknown">n/r</span>
        ) : (
          <>
            <span title={r.settlementFees === null ? "the fee total: its settlement share was not recorded" : undefined}>
              {fmtCash(asCost(r.fees))}
            </span>
            {r.feeEstimated === true && (
              <>
                {" "}
                <ModelledChip kinds={["fee_estimated"]} />
              </>
            )}
          </>
        ),
    },
    {
      id: "settle",
      sortValue: (r) => r.settlementFees,
      header: "Settlement",
      title: "exercise / assignment fees at settlement",
      kind: "money",
      layoutClass: "ct-cost ct-settle",
      render: (r) => (r.settlementFees === null ? "n/r" : fmtCash(asCost(r.settlementFees))),
    },
    {
      id: "slip",
      sortValue: (r) => r.slippage,
      header: "Slippage",
      title: "what the modeled fills gave up against mid — already inside gross, never subtracted again",
      kind: "money",
      layoutClass: "ct-slip",
      render: (r) => fmtMoney(r.slippage),
    },
    {
      id: "net",
      sortValue: (r) => r.net,
      header: "Net",
      title: "gross − fees − settlement",
      kind: "money",
      pinned: true,
      layoutClass: "ct-net",
      render: (r) =>
        r.net === null && r.gross !== null ? (
          <span className="muted" title="fees were never recorded on this trade, so its net is unknown">
            n/r
          </span>
        ) : (
          <Cash v={r.net} />
        ),
    },
  ];
}

/**
 * The totals chip's net and fees: the figure when every trade recorded its fees, else n/r with the
 * recorded share and how many trades it covers -- never a partial sum dressed as the total.
 */
export function feesNetWords(t: {
  trades: number;
  fees: number | null;
  net: number | null;
  feesTrades: number;
  feesRecorded: number;
  netRecorded: number;
}): {
  net: string | null;
  fees: string;
} {
  if (t.net !== null && t.fees !== null) return { net: null, fees: fmtMoney(t.fees) };
  const cover = `${t.feesTrades.toLocaleString()} of ${t.trades.toLocaleString()}`;
  return {
    net: `n/r (${fmtMoney(t.netRecorded)} over the ${cover} trades that recorded fees)`,
    fees: `n/r (${fmtMoney(t.feesRecorded)} on ${cover})`,
  };
}

const ENDING_OPTIONS: ReadonlyArray<{ value: MeicEnding; label: string }> = [
  { value: "expired", label: "expired worthless" },
  { value: "stopped", label: "stopped" },
  { value: "settled", label: "settled in the money" },
  { value: "early", label: "closed early" },
  { value: "part", label: "one side still held" },
];

/**
 * The closed-trades table's own state: its filters, its page and the row that is open. It is held by whoever
 * draws the table, so the cards above it on the history tab can filter it and open a trade in it.
 */
export function useClosedTable(mode: TradingMode, scope: MeicScope) {
  const [params] = useSearchParams();
  // `?outcome=losses` opens the table on the losses alone (the report tab links here with it).
  const [outcome, setOutcome] = useState<(typeof OUTCOMES)[number]>(() => OUTCOMES.find((o) => o === params.get("outcome")) ?? "all");
  // `?ending=stopped` opens the table on those trades alone (the exits tab links here with it).
  const [ending, setEnding] = useState<MeicEnding | null>(
    () => ENDING_OPTIONS.find((o) => o.value === params.get("ending"))?.value ?? null,
  );
  const [reason, setReason] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [debounced, setDebounced] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setDebounced(search), 250);
    return () => clearTimeout(t);
  }, [search]);
  const { from, to } = useUrlDateRange();
  const paging = usePage([mode, scope.day, scope.symbol, scope.profile, scope.era, outcome, ending, reason, debounced, from, to]);
  // The attribution's over-bound list links here with `?trade=<id>`: that trade is open, scrolled to.
  const asked = params.get("trade");
  const worst = params.get("sort") === "worst";
  const [open, setOpen] = useState<string | null>(asked);
  const [target, setTarget] = useState<string | null>(asked);
  useEffect(() => {
    if (asked === null) return;
    setOpen(asked);
    setTarget(asked);
    // `sort=worst` puts a large loss on the first page, where it can be scrolled to.
    if (worst) paging.setSort("net", "asc");
    // The sort is the link's, once: a press of a column after it stands.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [asked, worst]);
  return {
    outcome,
    setOutcome,
    ending,
    reason,
    /** One of the two at a time: an ending, or the reason the ledger wrote. */
    pickEnding: (e: MeicEnding | null) => {
      setEnding(e);
      setReason(null);
    },
    pickReason: (r: string | null) => {
      setReason(r);
      setEnding(null);
    },
    search,
    setSearch,
    debounced,
    from,
    to,
    paging,
    filtered: outcome !== "all" || ending !== null || reason !== null || debounced !== "",
    open,
    toggle: (id: string) => setOpen((now) => (now === id ? null : id)),
    target,
    arrived: () => setTarget(null),
    /** Open one trade from outside the table: the filters off, and the net sort that puts it on the first page. */
    show: (id: string, dir: "asc" | "desc") => {
      setOutcome("all");
      setEnding(null);
      setReason(null);
      setSearch("");
      setDebounced("");
      paging.setSort("net", dir);
      setOpen(id);
      setTarget(id);
    },
  };
}
export type ClosedTable = ReturnType<typeof useClosedTable>;

/** The closed trades on an arm's page: the table with its own dates, since no head card holds them there. */
export function MeicHistoryTable({ mode, scope, reasons }: { mode: TradingMode; scope: MeicScope; reasons: string[] }) {
  return <ClosedTradesTable mode={mode} scope={scope} reasons={reasons} t={useClosedTable(mode, scope)} dates />;
}

const TABLE_HELP: CardHelpContent = {
  title: "Reading a row",
  body: (
    <>
      <HelpSection title="The money">
        <p>
          Entry plus exit is the gross. Less trading fees and settlement fees, it is the net. Slippage is what the modeled fills gave up
          against the middle of the quotes. It is already inside the gross, so nothing subtracts it again.
        </p>
      </HelpSection>
      <HelpSection title="Opening a trade">
        <p>
          A row opens to how far the trade went, where its money came from and how it got in. On a narrow screen, the columns that do not
          fit are in there too.
        </p>
      </HelpSection>
      <HelpSection title="n/r">
        <p>Not recorded. A trade with no fees on record has no known net, so any total that holds it is n/r as well.</p>
      </HelpSection>
    </>
  ),
};

export function ClosedTradesTable({
  mode,
  scope,
  reasons,
  t,
  dates = false,
  className = "",
}: {
  mode: TradingMode;
  scope: MeicScope;
  reasons: string[];
  t: ClosedTable;
  /** Draw the date range in the table's own controls. */
  dates?: boolean;
  className?: string;
}) {
  const { from, to } = t;
  // A date range REPLACES the header's session (the server drops the day when either bound is set):
  // "across these days" is a question the one-session scope cannot answer.
  const ranged = from !== null || to !== null;
  const { page, setOffset, setLimit, toggleSort, setSort } = t.paging;
  const { data, isLoading, isError, isPlaceholderData, dataUpdatedAt } = useMeic(mode, {
    ...scope,
    view: "history",
    outcome: t.outcome,
    reason: t.reason,
    ending: t.ending,
    search: t.debounced,
    from,
    to,
    ...page,
  });
  const total = data?.trades.total ?? 0;
  const sums = data?.totals;
  const rows = data?.trades.rows ?? [];
  // Not on the page a new sort is replacing: the row would move after the scroll.
  const here = !isPlaceholderData && t.target !== null && rows.some((r) => r.icOrderId === t.target);
  const { target, arrived } = t;
  useEffect(() => {
    if (!here) return;
    document.getElementById(`meic-trade-${target ?? ""}`)?.scrollIntoView({ block: "center" });
    arrived();
    // `arrived` clears the target it is keyed on.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [here, target]);
  const oneSession = !ranged || from === to;
  const defs = useMemo(() => historyColumns(oneSession), [oneSession]);
  return (
    <HistoryTable
      table="meic-closed"
      title="Every closed trade"
      className={`ct-card ${className}`}
      help={TABLE_HELP}
      defs={defs}
      // With no sort asked for, the log is newest first: the header says so, and its first click turns it round.
      sort={{ sort: page.sort ?? "date", dir: page.dir ?? "desc" }}
      onSort={(k) => (page.sort === undefined && k === "date" ? setSort("date", "asc") : toggleSort(k))}
      serverSorts={MEIC_TRADE_SORTS}
      rows={rows}
      rowKey={(r) => `${r.mode}-${r.id}`}
      rowProps={(r) => {
        const id = r.icOrderId;
        if (id === null || id === undefined) return {};
        const key = (e: KeyboardEvent<HTMLTableRowElement>) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            t.toggle(id);
          }
        };
        return {
          id: `meic-trade-${id}`,
          className: `row-open ${t.open === id ? "row-open-on" : ""}`,
          tabIndex: 0,
          "aria-expanded": t.open === id,
          onClick: () => t.toggle(id),
          onKeyDown: key,
          title: "open this trade: how far it went, where its money came from, how it got in",
        };
      }}
      expanded={(r) => (r.icOrderId != null && t.open === r.icOrderId ? <MeicTradeDetail row={r} id={r.icOrderId} mode={mode} /> : null)}
      detailClassName="trade-detail"
      loading={isLoading}
      isError={isError}
      busy={isPlaceholderData}
      empty={`nothing ${ranged ? "in this date range" : "on this session"} ${t.filtered ? "matches these filters" : "has closed"}`}
      updatedAt={dataUpdatedAt}
      dateRange={dates}
      allLabel="session"
      allTitle="the session picked in the header, as every other page on this frame shows"
      filters={
        <>
          <Pick label="outcome filter" options={OUTCOMES} value={t.outcome} onPick={t.setOutcome} />
          <select
            className={`review-session-select ct-ending ${t.ending === null && t.reason === null ? "" : "scope-select-off-default"}`}
            value={t.ending !== null ? `ending:${t.ending}` : t.reason !== null ? `reason:${t.reason}` : ""}
            onChange={(e) => {
              const v = e.target.value;
              if (v.startsWith("ending:")) t.pickEnding(v.slice(7) as MeicEnding);
              else t.pickReason(v === "" ? null : v.slice(7));
            }}
            aria-label="how it ended"
          >
            <option value="">every ending</option>
            {ENDING_OPTIONS.map((o) => (
              <option key={o.value} value={`ending:${o.value}`}>
                {o.label}
              </option>
            ))}
            <optgroup label="exit reason">
              {reasons
                .filter((r) => r !== "open")
                .map((r) => (
                  <option key={r} value={`reason:${r}`}>
                    {r}
                  </option>
                ))}
            </optgroup>
          </select>
          <input
            type="search"
            className="ct-search"
            placeholder="Search"
            aria-label="search the trades"
            value={t.search}
            onChange={(e) => t.setSearch(e.target.value)}
          />
        </>
      }
      footer={
        total > 0 && (
          <>
            {/* The cards above carry the scope's totals; a filtered table, or one with no cards, says its own. */}
            {sums !== undefined && sums.trades > 0 && (dates || t.filtered) && <TotalsLine t={sums} />}
            <Pager
              offset={data?.trades.offset ?? page.offset}
              limit={data?.trades.limit ?? page.limit}
              total={total}
              onOffset={setOffset}
              onLimit={setLimit}
            />
          </>
        )
      }
    />
  );
}

/** The matching rows' totals, whatever page is shown. */
function TotalsLine({ t }: { t: MeicTradeTotals }) {
  return (
    <span
      className="chip"
      title={
        "Over every row matching these filters — not just this page. Gross − fees − settlement = net. " +
        (t.net === null
          ? `Fees were recorded on ${t.feesTrades.toLocaleString()} of these ${t.trades.toLocaleString()} trades; a trade that never recorded them has no known net, so the totals' fees and net are n/r. `
          : "") +
        (t.settlementFees === null
          ? `Settlement was recorded on ${t.settlementTrades.toLocaleString()} of these ${t.trades.toLocaleString()} trades ` +
            `(${fmtMoney(t.settlementRecorded)}); the rest is inside fees. `
          : "") +
        "Slippage is inside the fill prices, so inside gross; it is shown, never subtracted" +
        (t.slippageTrades < t.trades
          ? ` — recorded on ${t.slippageTrades.toLocaleString()} of these ${t.trades.toLocaleString()} trades.`
          : ".")
      }
    >
      net {feesNetWords(t).net ?? <PnlCell v={t.net} />} · {t.trades.toLocaleString()} trade{t.trades === 1 ? "" : "s"} ·{" "}
      {t.sessions.toLocaleString()} session
      {t.sessions === 1 ? "" : "s"} · gross {fmtMoney(t.gross)} · fees {feesNetWords(t).fees} · settlement{" "}
      {t.settlementFees === null
        ? `n/r (recorded on ${t.settlementTrades.toLocaleString()} of ${t.trades.toLocaleString()})`
        : fmtMoney(t.settlementFees)}{" "}
      · slippage{" "}
      {t.slippageTrades === t.trades
        ? fmtMoney(t.slippage)
        : `${fmtMoney(t.slippage)} (recorded on ${t.slippageTrades.toLocaleString()} of ${t.trades.toLocaleString()})`}
    </span>
  );
}

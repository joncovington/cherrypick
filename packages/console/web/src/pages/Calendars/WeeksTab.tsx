import { useState } from "react";
import type { CalendarsPayload, CalendarsWeekRow } from "@console/shared";
import { useCalendarsWeek, useCalendarsWeeks } from "../../lib/api";
import { DataCard, fmtNum, fmtPct, sortRows, useSort } from "../../components/DataTable";
import { TradeTotalsChip, tradeMoneyColumns } from "../../components/TradeMoney";
import { HistoryTable } from "../../components/table/HistoryTable";
import { useUrlDateRange } from "../../components/table/DateRange";
import type { ColumnDef } from "../../components/table/columns";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Section } from "../../components/Section";
import { CardWait } from "../../components/CardWait";

const WEEKS_HELP: CardHelpContent = {
  title: "Weeks",
  body: (
    <>
      <HelpSection title="A week">
        <p>
          One arm&rsquo;s week. The week&rsquo;s legs are one click down, for every arm, because the arms are only interesting against each
          other: they share the entry.
        </p>
      </HelpSection>
      <HelpSection title="Open weeks">
        <p>
          <strong>closed</strong> rides beside <strong>positions</strong> because a week does not finish while its delivered shares are
          outstanding. An unfinished week gets a badge, not a number.
        </p>
      </HelpSection>
    </>
  ),
};

const EM_HELP: CardHelpContent = {
  title: "Expected move vs realised",
  body: (
    <HelpSection title="The premise, measured">
      <p>
        The expected move taken at entry against the move actually realised to the Friday expiration. Floats, not verdicts: a calendar wants
        the underlying to sit near its strike, so a ratio under 1 is the structure&rsquo;s friend and this table is the record of how often
        that happened, not an opinion about whether it will.
      </p>
    </HelpSection>
  ),
};

/**
 * Every week on file, per arm, with the week's legs one click down.
 *
 * `closed` rides beside `positions` in every row because a week does not finish while its delivered
 * shares are outstanding — reporting the closed half's net under the week's name would read as the
 * week's result. An unfinished week gets an em-dash and a badge, not a number.
 */
function WeekDetail({ week }: { week: string }) {
  const { data, isLoading } = useCalendarsWeek(week);
  const rows = data?.rows ?? [];
  if (isLoading) return <CardWait shape="table" rows={3} />;
  if (rows.length === 0) return <p className="muted">no positions on file for this week</p>;
  return (
    <div className="cal-detail">
      {rows.map((p) => (
        <div key={p.positionId}>
          <h4>
            <span className="mono">{p.arm}</span> · {p.side} @ {fmtNum(p.strike, 0)}
            <span className="muted">
              {" "}
              · {p.status}
              {p.exitReason !== null && ` (${p.exitReason})`}
            </span>
          </h4>
          <div className="table-scroll">
            <table className="data-table num-from-2">
              <thead>
                <tr>
                  <th>leg</th>
                  <th>expiration</th>
                  <th>action</th>
                  <th>entry mid</th>
                  <th>exit</th>
                  <th>kind</th>
                </tr>
              </thead>
              <tbody>
                {p.legs.map((l) => (
                  <tr key={l.legRole}>
                    <td>
                      <span className="mono">{l.legRole}</span>
                    </td>
                    <td className="mono">{l.expiration}</td>
                    <td>{l.action}</td>
                    <td>{fmtNum(l.entryMid, 2)}</td>
                    <td>{l.closeValue === null ? <span className="muted">—</span> : fmtNum(l.closeValue, 2)}</td>
                    <td>
                      <span className="muted">{l.closeKind ?? l.status}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="integrity-note">
            entry debit {fmtNum(p.entryDebit, 2)} · spot {fmtNum(p.entrySpot, 2)} · EM {fmtNum(p.entryEm, 2)}
            {p.settlementSpot !== null && ` · settled ${fmtNum(p.settlementSpot, 2)}`}
            {p.itmSettlements !== null && p.itmSettlements > 0 && (
              <span className="integrity-warn"> · {p.itmSettlements} ITM at expiry</span>
            )}
          </p>
        </div>
      ))}
    </div>
  );
}

const MONEY = tradeMoneyColumns<CalendarsWeekRow>("the week's call and put calendar debits together, per share");

const COLUMNS: ColumnDef<CalendarsWeekRow>[] = [
  { id: "week", header: "week", kind: "describe", className: "mono", render: (r) => r.weekOf, sortValue: (r) => r.weekOf },
  {
    id: "structure",
    header: "structure",
    kind: "describe",
    className: "mono",
    render: (r) => r.structure,
    sortValue: (r) => r.structure,
  },
  { id: "arm", header: "arm", kind: "describe", className: "mono", render: (r) => r.arm, sortValue: (r) => r.arm },
  {
    id: "positions",
    header: "positions",
    kind: "describe",
    numeric: true,
    sortValue: (r) => r.positions,
    render: (r) => (
      <>
        {r.closed}/{r.positions}
        {r.closed < r.positions && (
          <span
            className="chip chip-warn integrity-chip"
            title="A week does not close while any leg — or any delivered share position — is still outstanding."
          >
            open
          </span>
        )}
      </>
    ),
  },
  {
    id: "spot",
    header: "entry spot",
    kind: "describe",
    numeric: true,
    render: (r) => fmtNum(r.entrySpot, 2),
    sortValue: (r) => r.entrySpot,
  },
  {
    id: "settled",
    header: "settled",
    kind: "describe",
    numeric: true,
    render: (r) => fmtNum(r.settlementSpot, 2),
    sortValue: (r) => r.settlementSpot,
  },
  ...MONEY.describe,
  ...MONEY.money,
];

export function WeeksTab({ data }: { data: CalendarsPayload | undefined }) {
  const { from, to } = useUrlDateRange();
  const { data: weeks, isLoading, isError, isPlaceholderData, dataUpdatedAt } = useCalendarsWeeks({ from, to });
  const [open, setOpen] = useState<string | null>(null);
  const emSort = useSort();
  const em = sortRows(data?.emVsRealized ?? [], emSort, {
    week: (r) => r.weekOf,
    structure: (r) => r.structure,
    expected: (r) => r.expectedMove,
    realised: (r) => r.realizedMove,
    ratio: (r) => r.ratio,
  });
  const keyOf = (r: CalendarsWeekRow) => `${r.weekOf}-${r.arm}`;

  return (
    <div className="pf-layout">
      <Section concept="hist" tag="weeks" question="How did each week go?">
        <HistoryTable
          table="calendars-weeks"
          title="weeks"
          help={WEEKS_HELP}
          className="view-fade lv-12"
          defs={COLUMNS}
          clientSort
          rows={weeks?.rows ?? []}
          rowKey={keyOf}
          loading={isLoading}
          isError={isError}
          busy={isPlaceholderData}
          empty={from !== null || to !== null ? "no week in this date range" : "no week has been entered yet"}
          updatedAt={dataUpdatedAt}
          dateBasis="week"
          allTitle="every week on file"
          footer={<TradeTotalsChip totals={weeks?.totals} noun="finished weeks" />}
          rowProps={(r) => ({
            className: "cal-row-click",
            onClick: () => {
              setOpen(open === keyOf(r) ? null : keyOf(r));
            },
          })}
          // The detail is the whole WEEK, every arm of it, because the arms are only interesting
          // against each other -- they share the entry, so a single arm's legs in isolation say
          // nothing the row above does not.
          expanded={(r) => (open === keyOf(r) ? <WeekDetail week={r.weekOf} /> : null)}
          detailClassName="cal-detail-row"
        />
      </Section>

      <Section concept="edge" tag="the premise" question="Did the market stay inside the expected move?">
        <DataCard
          title="expected move vs realized"
          help={EM_HELP}
          className="lv-12"
          sort={emSort}
          headers={[
            { label: "week", k: "week" },
            { label: "structure", k: "structure" },
            { label: "expected move", k: "expected" },
            { label: "realized", k: "realised" },
            { label: "ratio", k: "ratio" },
          ]}
          loading={data === undefined}
          rowCount={em.length}
          numFrom={2}
          empty="no week has settled yet"
        >
          {em.map((r) => (
            <tr key={r.weekOf}>
              <td className="mono">{r.weekOf}</td>
              <td className="mono">{r.structure}</td>
              <td>{fmtNum(r.expectedMove, 2)}</td>
              <td>{fmtNum(r.realizedMove, 2)}</td>
              <td className={r.ratio !== null && r.ratio > 1 ? "integrity-warn" : ""}>
                {r.ratio === null ? "—" : fmtPct(r.ratio * 100, 0)}
              </td>
            </tr>
          ))}
        </DataCard>
      </Section>
    </div>
  );
}

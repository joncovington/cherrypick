import { useState } from "react";
import { Link } from "react-router-dom";
import type {
  AutomationsGroupsRead,
  AutomationsHistoryRow,
  AutomationsLine,
  AutomationsOpenMark,
  AutomationsPayload,
  AutomationsPerformance,
  AutomationsPosition,
} from "@console/shared";
import { Card, DataCard, PnlCell } from "../../components/DataTable";
import { TradeTotalsChip, tradeMoneyColumns } from "../../components/TradeMoney";
import { HistoryTable } from "../../components/table/HistoryTable";
import { useUrlDateRange } from "../../components/table/DateRange";
import type { ColumnDef } from "../../components/table/columns";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Section } from "../../components/Section";
import {
  ModelledChip,
  ModelledNote,
  ModelledTotalChip,
  lineCounts,
  lineKinds,
  modelledFlagText,
  modelledFoot,
  withModelledHelp,
} from "../../components/ModelledMark";
import { FliesTile } from "../Flies/FliesSession";
import { TimeLineChart } from "../../components/chart/TimeLineChart";
import { SERIES_COLORS } from "../../components/Charts";
import { DecisionsCard } from "../../components/DecisionsCard";
import { MeasurementBreaks } from "../../components/MeasurementBreaks";
import { ListViewContext, ViewSwitch, useViewChoice } from "../../components/ViewSwitch";
import { StatusLine } from "../../components/summary/ModuleSummary";
import { GuideLink } from "../../components/GuideLink";
import { useAutomationsHistory, useGroupUnits } from "../../lib/api";
import { fmtCash, fmtMoney, fmtNum } from "../../lib/format";
import { TradeCard, TradeCards } from "../Live/TradeCard";
import {
  automationHref,
  closedModel,
  closedOn,
  floorFoot,
  dailyCurve,
  netOrOpen,
  openModel,
  openWords,
  shapeWords,
  sumOpen,
} from "./automationsModels";
import { AutomationsDayView } from "./AutomationsDay";
import { ByToggle, groupHref, groupRows, useBy, type By } from "./GroupUnit";

/**
 * automations' pages (packages/automations): research item 75's arms in paper. An arm is one configured
 * variant and the set of them is whatever the ledger names, so every arm on these pages comes from
 * the data. Money is the ledger's own: signed cash flow in whole-position dollars, entry + exit =
 * gross, gross - fees - settlement - slippage = net. "P&L" means net at the suite's slippage model;
 * the stress and mid nets are context and are labelled so. Tones are signs, never verdicts.
 */

function absentCard() {
  return (
    <div className="pf-layout">
      <Section concept="stand" tag="not started" question="Has this module run on this machine?">
        <Card title="automations" collapseKey="automations-absent">
          <p className="muted">
            This module has not run on this machine: there is no paper store at{" "}
            <span className="mono">~/.cherrypick/data/automations/paper_trades.db</span> yet. It fills in after the first arm&apos;s entry
            window.
          </p>
        </Card>
      </Section>
    </div>
  );
}

function oneNote(title: string, heading: string, text: string): CardHelpContent {
  return {
    title,
    body: (
      <HelpSection title={heading}>
        <p>{text}</p>
      </HelpSection>
    ),
  };
}

const structure = (p: { legs: AutomationsPosition["legs"] }): string => shapeWords(p.legs);

/** The open structures as a table: what each took in, where it marks, and what it is worth now. */
export function OpenTable({ positions, loading }: { positions: AutomationsPosition[]; loading: boolean }) {
  const open = positions.filter((p) => p.status === "open").sort((a, b) => a.arm.localeCompare(b.arm) || a.symbol.localeCompare(b.symbol));
  return (
    <DataCard
      title="open structures"
      className="lv-12"
      headers={["arm", "name", "expiry", "legs", "entry", "mark (close at mid)", "unrealised", "spot"]}
      loading={loading}
      rowCount={open.length}
      numFrom={4}
      empty="no structure open"
      help={oneNote(
        "Open structures",
        "How to read it",
        "Entry is the whole-position cash at the mid when it was entered: a credit is positive, a debit negative. Mark is what closing at the latest usable mid would bring, signed, shown only when a fresh quote exists. Unrealised is entry plus mark, before any cost; fees, settlement and slippage are charged when the structure closes.",
      )}
    >
      {open.map((p) => (
        <tr key={p.positionId}>
          <td>
            <Link to={automationHref(p.arm)}>{p.arm}</Link>
          </td>
          <td>{p.symbol}</td>
          <td>{p.expiration}</td>
          <td className="muted" style={{ textAlign: "left" }}>
            {structure(p)}
          </td>
          <td>{fmtCash(p.entryValue)}</td>
          <td>{p.mark?.value == null ? "—" : fmtCash(p.mark.value)}</td>
          <td>
            <PnlCell v={p.unrealised} />
          </td>
          <td>{p.mark?.spot == null ? "—" : fmtNum(p.mark.spot, 2)}</td>
        </tr>
      ))}
    </DataCard>
  );
}

/** Today: one session as it happened (`AutomationsDayView`, the module's `cli day`). */
export function AutomationsToday({ data }: { data: AutomationsPayload | undefined; loading?: boolean }) {
  if (data !== undefined && !data.dbPresent) return absentCard();
  return (
    <div className="pf-layout">
      <StatusLine module="automations" mode="paper" />
      <AutomationsDayView />
    </div>
  );
}

export function AutomationsPositions({ data }: { data: AutomationsPayload | undefined }) {
  const [view, setView] = useViewChoice("automations-open", "cards");
  if (data !== undefined && !data.dbPresent) return absentCard();
  const open = (data?.positions ?? []).filter((p) => p.status === "open");
  const arms = [...new Set(open.map((p) => p.arm))].sort();
  return (
    <div className="pf-layout">
      <Section concept="stand" tag="the book" question="Which structures are open, arm by arm?">
        <OpenTable positions={data?.positions ?? []} loading={data === undefined} />
      </Section>
      <Section concept="add" tag="the orders" question="What was opened, and where does each stand?">
        {arms.length === 0 ? (
          <Card title="open structures as orders" className="lv-12" collapseKey="automations-open-empty">
            <p className="muted">no structure open</p>
          </Card>
        ) : (
          arms.map((arm, i) => (
            <Card
              key={arm}
              title={`arm ${arm}`}
              className="lv-12"
              controls={i === 0 ? <ViewSwitch view={view} onChange={setView} /> : undefined}
              help={oneNote(
                "Open structures as orders",
                "The order chain",
                "Each structure is drawn as the order that opened it: every leg, sold to open or bought to open, at the strike the arm placed it, then where it stands now. It closes on the arm's own exit or at the expiry's posted close.",
              )}
            >
              <ListViewContext.Provider value={view}>
                <TradeCards models={open.filter((p) => p.arm === arm).map(openModel)} />
              </ListViewContext.Provider>
            </Card>
          ))
        )}
      </Section>
    </div>
  );
}

const MONEY = tradeMoneyColumns<AutomationsHistoryRow>("the whole structure at the mid per share: a credit or a debit");

export const HISTORY_DEFS: ColumnDef<AutomationsHistoryRow>[] = [
  {
    id: "arm",
    header: "arm",
    title: "the automation; ⚑ marks a close modelled rather than measured, on the first column so it shows however the table scrolls",
    kind: "describe",
    render: (r) => (
      <>
        <Link to={automationHref(r.arm)}>{r.arm}</Link>
        {r.modelled.length > 0 && (
          <>
            {" "}
            <ModelledChip kinds={r.modelled} />
          </>
        )}
      </>
    ),
    sortValue: (r) => r.arm,
  },
  { id: "symbol", header: "name", kind: "describe", render: (r) => r.symbol, sortValue: (r) => r.symbol },
  { id: "entered", header: "entered", kind: "describe", render: (r) => r.entrySession, sortValue: (r) => r.entrySession },
  {
    id: "closed",
    header: "closed",
    title:
      "the date the close was booked; a settlement books the morning after its expiry, which is named beside it. The date range and the performance views follow the exit session",
    kind: "describe",
    render: (r) => {
      const { date, expiry } = closedOn(r);
      return expiry === null ? (
        date
      ) : (
        <>
          {date} <span className="muted">· exp {expiry}</span>
        </>
      );
    },
    sortValue: (r) => r.bookedOn ?? r.exitSession,
  },
  ...MONEY.describe.filter((c) => c.id !== "how"),
  {
    id: "how",
    header: "exit",
    title:
      "touch (spot hit the arm's level), profit_target, time (minutes before expiry), roll (the short bought back and sold again, the long carried to the next row at its mid), manual (closed by hand) or settlement (held to the posted close)",
    kind: "describe",
    className: "muted",
    render: (r) => r.exitReason ?? "—",
    sortValue: (r) => r.exitReason,
  },
  ...MONEY.money.map((c): ColumnDef<AutomationsHistoryRow> => {
    if (c.id === "exit")
      return { ...c, title: "what closing brought at the mid (+) or cost (−), or the settlement intrinsic at the posted close" };
    if (c.id === "slip") return { ...c, title: "the spread given up at the fills; charged as a cost and subtracted once" };
    if (c.id === "net") return { ...c, title: "gross − fees − settlement − slippage, at the suite's slippage model" };
    return c;
  }),
];

/** The closed structures, every arm's or one arm's (`arm`, an automation's own page). */
export function ClosedStructures({ arm }: { arm: string | null }) {
  const { from, to } = useUrlDateRange();
  const history = useAutomationsHistory({ arm, from, to });
  const [open, setOpen] = useState<string | null>(null);
  return (
    <HistoryTable
      table="automations-history"
      title="closed structures"
      className="view-fade lv-12"
      defs={HISTORY_DEFS}
      clientSort
      rows={history.data?.rows ?? []}
      rowKey={(r) => r.positionId}
      loading={history.isLoading}
      isError={history.isError}
      busy={history.isPlaceholderData}
      empty={from !== null || to !== null ? "no structure closed in this date range" : "no structure has closed yet"}
      updatedAt={history.data === undefined ? undefined : history.dataUpdatedAt}
      dateBasis="exit"
      allTitle="every closed structure on file"
      footer={
        history.data !== undefined && (
          <>
            <ModelledTotalChip counts={lineCounts(history.data)} withoutFloor={history.data.netPriced} />
            <TradeTotalsChip totals={history.data.totals} noun="structures" />
            <ModelledNote
              counts={lineCounts(history.data)}
              noun="structure"
              scope={from !== null || to !== null ? "in these dates" : ""}
              withoutFloor={history.data.netPriced}
            />
          </>
        )
      }
      help={oneNote(
        "Closed structures",
        "Reading a row",
        "Entry is the cash at the mid when it was opened, exit what closing or settling brought, and they add up to gross. Gross less fees, settlement and slippage is net. Open a row to see the structure as the order that opened it, every leg in the chain.",
      )}
      rowProps={(r) => ({
        className: r.modelled.length > 0 ? "cal-row-click modelled-row" : "cal-row-click",
        onClick: () => setOpen(open === r.positionId ? null : r.positionId),
      })}
      expanded={(r) =>
        open === r.positionId ? (
          <div className="tc-grid">
            <TradeCard m={closedModel(r)} />
          </div>
        ) : null
      }
      detailClassName="cal-detail-row"
    />
  );
}

export function AutomationsHistory({ data }: { data: AutomationsPayload | undefined }) {
  return (
    <div className="pf-layout">
      <Section concept="hist" tag="the record" question="How did each structure end?">
        <ClosedStructures arm={null} />
      </Section>
      <MeasurementBreaks breaks={data?.measurementBreaks ?? []} />
    </div>
  );
}

export function AutomationsDecisions() {
  return (
    <div className="pf-layout">
      <Section concept="add" tag="decisions" question="What did each arm decide, and why?">
        <DecisionsCard module="automations" />
      </Section>
    </div>
  );
}

const COMBINED = "all arms";

/** A row of the performance tables: its name, its closed line and what it holds open. */
type PerfRow = [string, AutomationsLine, AutomationsOpenMark | undefined];

function perfRows(perf: AutomationsPerformance | undefined, by: By, units: AutomationsGroupsRead | undefined): PerfRow[] {
  if (perf === undefined) return [];
  const each: PerfRow[] =
    by === "group"
      ? groupRows(units).map(([name, line, members]) => [name, line, sumOpen(members.map((m) => perf.open[m]))])
      : Object.entries(perf.arms).map(([arm, line]) => [arm, line, perf.open[arm]]);
  return [...each, [COMBINED, perf.combined, sumOpen(Object.values(perf.open))]];
}

/** A row's name: an automation's links to its page, a group's to its view in Groups. */
function RowName({ name, by }: { name: string; by: By }) {
  if (name === COMBINED) return <>{name}</>;
  return <Link to={by === "group" ? groupHref(name) : automationHref(name)}>{name}</Link>;
}

const tone = (v: number): "pos" | "neg" | "dim" => (v > 0 ? "pos" : v < 0 ? "neg" : "dim");

export function AutomationsPerformancePage({ perf }: { perf: AutomationsPerformance | undefined }) {
  const [by, setBy] = useBy();
  const units = useGroupUnits();
  const rows = perfRows(perf, by, units.data);
  const each = rows.filter(([name]) => name !== COMBINED);
  const combined = perf?.combined;
  const noClosed = combined?.trades === 0;
  const word = by === "group" ? "group" : "arm";
  const series =
    perf === undefined
      ? []
      : [
          { label: COMBINED, color: SERIES_COLORS[0], points: dailyCurve(perf.combined) },
          ...each.map(([name, line], i) => ({
            label: name,
            color: SERIES_COLORS[(i + 1) % SERIES_COLORS.length],
            points: dailyCurve(line),
          })),
        ];
  if (perf !== undefined && !perf.dbPresent) return absentCard();
  return (
    <div className="pf-layout">
      <ByToggle by={by} onChange={setBy} />
      <Section concept="stand" tag="all arms" question="What have the arms earned together, and how far did that fall?">
        <FliesTile
          title="net P&L"
          value={combined === undefined ? null : noClosed ? openWords(sumOpen(Object.values(perf?.open ?? {}))) : fmtMoney(combined.net)}
          tone={combined === undefined || noClosed ? "dim" : tone(combined.net)}
          foot={floorFoot(combined, "net at the suite's slippage model, every arm stacked as sized")}
        />
        <FliesTile
          title="drawdown"
          value={combined === undefined ? null : combined.trades === 0 ? "—" : fmtMoney(-combined.drawdown)}
          tone={combined !== undefined && combined.drawdown > 0 ? "neg" : "dim"}
          foot={modelledFoot(lineCounts(combined), "largest peak-to-trough fall of the running net, trades in exit order")}
          help={withModelledHelp(undefined, lineCounts(combined), "Drawdown")}
          flag={modelledFlagText(lineCounts(combined))}
        />
        <FliesTile
          title="closed trades"
          value={combined === undefined ? null : String(combined.trades)}
          tone="dim"
          foot={combined === undefined || combined.trades === 0 ? undefined : `${String(combined.wins)} with a net above zero`}
        />
        <FliesTile
          title="net at stress fills"
          value={combined === undefined ? null : noClosed ? "—" : fmtMoney(combined.netStress)}
          tone="dim"
          foot="context: fills halfway from the mid to the natural fill"
        />
        <FliesTile
          title="net at mid fills"
          value={combined === undefined ? null : noClosed ? "—" : fmtMoney(combined.netMid)}
          tone="dim"
          foot="context: fills at the mid, before the slippage model"
        />
      </Section>
      <Section concept="hist" tag="running net" question={`How has each ${word}'s net run, trade by trade?`}>
        <Card
          title={`running net by ${word}`}
          collapseKey="automations-perf-curve"
          className="lv-12"
          help={withModelledHelp(
            oneNote(
              "Running net",
              "What the lines are",
              "Each line is the running sum of net over that arm's closed trades, in the order they ended, one point a session. The top line stacks every arm as sized. It is dollars, not a compounding balance, and a trade still open is not on it.",
            ),
            lineCounts(combined),
            "Running net",
          )}
          flag={modelledFlagText(lineCounts(combined))}
        >
          {series.every((s) => s.points.length === 0) ? (
            <p className="muted">no structure has closed yet</p>
          ) : (
            <>
              <TimeLineChart series={series} height={260} yFormat={(v) => fmtMoney(v)} />
              <div className="pf-legend pf-legend-small">
                {series.map((s) => (
                  <span key={s.label}>
                    <span className="pf-swatch" style={{ background: s.color }} aria-hidden="true" />
                    {s.label}
                  </span>
                ))}
              </div>
            </>
          )}
        </Card>
      </Section>
      <Section concept="income" tag={`by ${word}`} question={`Which ${word}s carried it, and which fell furthest?`}>
        <DataCard
          title={`net and drawdown by ${word}`}
          className="lv-12"
          headers={[word, "trades", "wins", "mean net", "worst trade", "net (verdict)", "net at stress", "net at mid", "drawdown"]}
          loading={perf === undefined || (by === "group" && units.data === undefined)}
          rowCount={rows.length}
          numFrom={1}
          empty="no arm has closed a trade yet"
          footer={<ModelledNote counts={lineCounts(combined)} withoutFloor={combined?.netPriced ?? null} />}
          help={oneNote(
            "Net and drawdown by arm",
            "Which net",
            "Net is net at the suite's slippage model, the verdict. Net at stress takes fills halfway from the mid to the natural fill and net at mid takes them at the mid: both are context for how much the verdict leans on the fill assumption. Drawdown is the largest peak-to-trough fall of the running net over that arm's closed trades, in exit order; the last row stacks every arm, so its fall is not the sum or the larger of the arms'.",
          )}
        >
          {rows.map(([arm, l, open]) => (
            <tr key={arm} style={arm === COMBINED ? { fontWeight: "var(--fw-strong)" } : undefined}>
              <td>
                <RowName name={arm} by={by} />
                {arm === COMBINED ? null : (
                  <>
                    {" "}
                    <ModelledChip kinds={lineKinds(l)} />
                  </>
                )}
              </td>
              <td>{l.trades}</td>
              <td>{l.wins}</td>
              <td>{l.mean === null ? "—" : fmtMoney(l.mean)}</td>
              <td>{l.worst === null ? "—" : fmtMoney(l.worst)}</td>
              <td>{netOrOpen(l.trades, <PnlCell v={l.net} />, open)}</td>
              <td className="muted">{l.trades === 0 ? "—" : fmtMoney(l.netStress)}</td>
              <td className="muted">{l.trades === 0 ? "—" : fmtMoney(l.netMid)}</td>
              <td className={l.drawdown > 0 ? "pnl-neg" : "muted"}>{l.drawdown > 0 ? fmtMoney(-l.drawdown) : "—"}</td>
            </tr>
          ))}
        </DataCard>
      </Section>
    </div>
  );
}

export function AutomationsCosts({ perf }: { perf: AutomationsPerformance | undefined }) {
  const [by, setBy] = useBy();
  const units = useGroupUnits();
  const rows = perfRows(perf, by, units.data);
  const word = by === "group" ? "group" : "arm";
  const c = perf?.combined;
  return (
    <div className="pf-layout">
      <ByToggle by={by} onChange={setBy} />
      <Section concept="risk" tag="costs" question="What did trading these arms cost?">
        <FliesTile
          title="fees"
          value={c === undefined ? null : fmtMoney(c.fees)}
          tone="dim"
          foot="trading fees, the open and the close of every leg"
        />
        <FliesTile
          title="settlement"
          value={c === undefined ? null : fmtMoney(c.settlement)}
          tone="dim"
          foot="the cash-settlement charge on a structure held to the posted close"
        />
        <FliesTile
          title="slippage"
          value={c === undefined ? null : fmtMoney(c.slippage)}
          tone="dim"
          foot="the fraction of the quoted spread given up at the fills, charged as a cost"
        />
      </Section>
      <Section concept="hist" tag={`every ${word}`} question={`Does each ${word}'s money add up?`}>
        <DataCard
          title={`costs by ${word}`}
          className="lv-12"
          headers={[word, "trades", "gross", "fees", "settlement", "slippage", "net"]}
          loading={perf === undefined || (by === "group" && units.data === undefined)}
          rowCount={rows.length}
          numFrom={1}
          empty="no structure has closed yet"
          footer={<ModelledNote counts={lineCounts(c)} />}
          help={oneNote(
            "Costs by arm",
            "Three costs, three columns",
            "Fees, settlement and slippage are each their own column and each subtracted once: gross minus fees minus settlement minus slippage is the net, on every row. The last row stacks every arm.",
          )}
        >
          {rows.map(([arm, l]) => (
            <tr key={arm} style={arm === COMBINED ? { fontWeight: "var(--fw-strong)" } : undefined}>
              <td>
                <RowName name={arm} by={by} />
                {arm === COMBINED ? null : (
                  <>
                    {" "}
                    <ModelledChip kinds={lineKinds(l)} />
                  </>
                )}
              </td>
              <td>{l.trades}</td>
              <td>{fmtCash(l.gross)}</td>
              <td>{fmtMoney(-l.fees)}</td>
              <td>{fmtMoney(-l.settlement)}</td>
              <td>{fmtMoney(-l.slippage)}</td>
              <td>
                <PnlCell v={l.net} />
              </td>
            </tr>
          ))}
        </DataCard>
      </Section>
    </div>
  );
}

export function AutomationsHelp() {
  return (
    <div className="pf-layout">
      <GuideLink to="/help/strategy-pages#automations-automations" />
      <Section concept="stand" tag="the rule" question="What does this module do?">
        <Card title="the automations" collapseKey="automations-help-rule">
          <div className="pmcc-prose">
            <p>
              An arm is one configured variant: an underlying, an expiry rule, the legs and where each strike is placed, an entry trigger,
              the weekdays, the event skips, the filter gates, the exits and the size. Each session the arms due that day are decided by one
              engine, in arm-name order, and an arm that passes every check enters once. It then closes on its own exit (a spot touch, a
              profit target, minutes before expiry) or is held to the expiry&apos;s posted close. Paper only: a position is a ledger row,
              never an order.
            </p>
            <p>
              The arms are not a fixed list. Any arm in the module&apos;s config trades with no change here, and appears on every page the
              moment the ledger names it.
            </p>
          </div>
        </Card>
      </Section>
      <Section concept="edge" tag="reading it" question="What do the pages show, and what do they not?">
        <Card title="what is a verdict and what is context" collapseKey="automations-help-reading">
          <div className="pmcc-prose">
            <ol className="pmcc-rules">
              <li>
                P&amp;L is net at the suite&apos;s slippage model. Net at stress and net at mid are context, labelled as such, and are not
                the result.
              </li>
              <li>
                Drawdown is the largest peak-to-trough fall of the running net over closed trades in the order they ended. The combined line
                stacks every arm as sized.
              </li>
              <li>
                An arm that was due and did not enter shows the first failing check and the value it read. Pending is a window still open;
                missed is a window that closed.
              </li>
              <li>
                Nothing fills after an arm&apos;s entry window, so a missed arm-day is a day the paper arm could not trade, and it stays a
                visible row.
              </li>
              <li>
                Money is whole-position dollars, signed: entry plus exit is gross, and gross less fees, settlement and slippage is net, on
                every row.
              </li>
            </ol>
          </div>
        </Card>
        <Card title="a forward read" collapseKey="automations-help-forward">
          <p className="muted">
            Paper reads these rules forward against the study that declared them. A few weeks of paper is a forward read, not a verdict, and
            no figure from the study appears here.
          </p>
        </Card>
      </Section>
    </div>
  );
}

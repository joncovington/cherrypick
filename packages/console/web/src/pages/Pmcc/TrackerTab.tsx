import { Link, useSearchParams } from "react-router-dom";
import type { PmccTracker, PmccTrackerIndexRow, PmccTrackerShort, PmccTrackerWeek } from "@console/shared";
import { usePmccTracker, usePmccTrackerIndex } from "../../lib/api";
import { Card, DataCard, PnlCell, sortRows, useSort } from "../../components/DataTable";
import { TileGrid } from "../../components/performance/TileGrid";
import { Tile } from "../../components/performance/Tile";
import { HistoryTable } from "../../components/table/HistoryTable";
import type { ColumnDef } from "../../components/table/columns";
import { TimeLineChart } from "../../components/chart/TimeLineChart";
import { fmtCash, fmtMoney, fmtNum, fmtPct, fmtPctSigned, fmtPrice } from "../../lib/format";
import { dteOf, fmtStrike } from "../../lib/optionFormat";
import { tokenAlpha } from "../../components/chart/cssvars";
import { HelpSection, HelpWarn, type CardHelpContent } from "../../components/CardHelp";
import { Section } from "../../components/Section";
import { CardWait } from "../../components/CardWait";

/**
 * One PMCC position, week by week -- the spreadsheet a covered-call trader keeps (the layout of a published
 * tracker, the 2026-10-04 request), read from the module's own `analytics.tracker` through the bridge.
 *
 * A held-long position lives ~10 months and sells ~40 weekly shorts against one long, and the
 * closed-position tables say nothing about it until its long is sold. This page is that position
 * the whole way: what it is worth now, the long, the short it holds, every short it has sold, and
 * one row per week valued at that week's close (the last row IS the header -- one valuation rule,
 * `tracker.value_at`, behind both).
 *
 * Addressed by `?position=`, which the module frame carries across tabs, so a position is a
 * shareable page rather than an overlay. With no position, the page lists every one it can open.
 */
export function TrackerTab({ symbol }: { symbol: string | null }) {
  const [params] = useSearchParams();
  const position = params.get("position");
  const index = usePmccTrackerIndex();
  const tracker = usePmccTracker(position);
  const rows = (index.data?.data ?? []).filter((r) => symbol === null || r.symbol === symbol);
  return (
    <div className="pf-layout">
      {position === null ? (
        <Section concept="stand" tag="positions" question="Which position do you want to read week by week?">
          <TrackerIndex rows={rows} loading={index.isLoading} error={index.data?.ok === false ? index.data.error : null} />
        </Section>
      ) : tracker.isLoading ? (
        <Section concept="stand" tag="position" question="What is this position worth now?">
          <Card title={position}>
            <CardWait shape="tiles" />
          </Card>
        </Section>
      ) : tracker.data?.ok !== true || tracker.data.data === null ? (
        <Section concept="stand" tag="position" question="What is this position worth now?">
          <Card title={position} isError>
            <p className="muted">
              {tracker.data?.error ?? "this position could not be read"} · <Link to="?">every position</Link>
            </p>
          </Card>
        </Section>
      ) : (
        <TrackerView t={tracker.data.data} updatedAt={tracker.dataUpdatedAt} />
      )}
    </div>
  );
}

function positionLink(id: string): string {
  return `?position=${encodeURIComponent(id)}`;
}

export function TrackerIndex({ rows, loading, error }: { rows: PmccTrackerIndexRow[]; loading: boolean; error: string | null }) {
  const sort = useSort();
  const shown = sortRows(rows, sort, {
    position: (r) => `${r.symbol} ${r.arm}`,
    lifecycle: (r) => r.lifecycle,
    status: (r) => r.status,
    opened: (r) => r.entrySession,
    closed: (r) => r.closedSession,
    shorts: (r) => r.shorts,
    net: (r) => r.net,
  });
  return (
    <DataCard
      title="positions"
      sort={sort}
      headers={[
        { label: "position", k: "position", title: "sorts by symbol, then arm" },
        { label: "lifecycle", k: "lifecycle" },
        { label: "status", k: "status" },
        { label: "opened", k: "opened" },
        { label: "closed", k: "closed" },
        { label: "shorts", k: "shorts" },
        { label: "net", k: "net" },
      ]}
      loading={loading}
      isError={error !== null}
      rowCount={rows.length}
      numFrom={5}
      empty={error ?? "no position on file yet"}
    >
      {shown.map((r) => (
        <tr key={r.positionId}>
          <td>
            <Link to={positionLink(r.positionId)}>
              {r.symbol} · <span className="mono">{r.arm}</span>
            </Link>
          </td>
          <td>{r.lifecycle === "held_long" ? "held long" : "weekly"}</td>
          <td>{r.status}</td>
          <td>{r.entrySession}</td>
          <td>{r.closedSession ?? "—"}</td>
          <td>{r.shorts}</td>
          <td title={r.status === "closed" ? "realised: gross - every cost" : "marked to market: net of costs to date"}>
            <PnlCell v={r.net} />
          </td>
        </tr>
      ))}
    </DataCard>
  );
}

const pct = (v: number | null) => fmtPctSigned(v === null ? null : v * 100, 2);
const tone = (v: number | null) => (v === null ? undefined : v > 0 ? "pos" : v < 0 ? "neg" : undefined);

export function TrackerView({ t, updatedAt }: { t: PmccTracker; updatedAt?: number }) {
  const h = t.header;
  const p = t.position;
  const costs = h.costs;
  const shortTotal = h.shortRealised === null || h.shortOpen === null ? null : Math.round((h.shortRealised + h.shortOpen) * 100) / 100;
  const integrityNotes = t.integrity.weeksWithoutAShort.length > 0 || t.integrity.unpricedWeeks > 0 || (t.integrity.exposureTicks ?? 0) > 0;
  return (
    <>
      <Section concept="stand" tag="the position" question="What is this position worth now?">
        <Card
          title={`${p.symbol} · ${p.arm} · ${p.status === "closed" ? `closed ${p.closedSession ?? ""}` : "open"}`}
          updatedAt={updatedAt}
          help={integrityNotes ? integrityHelp(t) : undefined}
          flag={integrityNotes ? "check the weeks" : undefined}
        >
          <p className="muted" style={{ marginTop: 0 }}>
            {p.lifecycle === "held_long" ? "held long" : "weekly"} · opened {p.entrySession} at {fmtNum(p.entrySpot, 2)} · {h.shortsSold}{" "}
            short{h.shortsSold === 1 ? "" : "s"} sold · era {p.era ?? "—"} · <Link to="?">every position</Link>
          </p>
          {h.exits != null && p.status !== "closed" && (
            <p
              style={{ marginTop: 0 }}
              title="The two exits that close a held-long position, from its own rules (management.evaluate_held_long)."
            >
              <span className="muted">stop</span>{" "}
              {h.exits.stopNetAt === null ? (
                <span className="muted">none on this arm</span>
              ) : (
                <>
                  at net {fmtCash(h.exits.stopNetAt)}
                  {h.exits.stopRoom !== null && <span className="muted"> ({fmtMoney(h.exits.stopRoom)} away)</span>}
                </>
              )}{" "}
              · <span className="muted">long rolls on</span> {h.exits.longCloseOn}{" "}
              <span className="muted">(long at {h.exits.longDte} DTE)</span>
            </p>
          )}
          <TileGrid count={12}>
            <Tile label="long cost" value={fmtCash(h.longCost)} title="what the long call cost, a debit" />
            <Tile label="long value" value={fmtMoney(h.longValue)} title="the long at its latest usable mark" />
            <Tile label="long gain / loss" value={fmtCash(h.longGain)} tone={tone(h.longGain)} />
            <Tile
              label="short calls"
              value={fmtCash(shortTotal)}
              tone={tone(shortTotal)}
              title={`realised ${fmtCash(h.shortRealised)} · open ${fmtCash(h.shortOpen)}${h.shares ? ` · shares ${fmtCash(h.shares)}` : ""}`}
            />
            <Tile
              label="costs"
              value={fmtCash(costs?.total === null || costs?.total === undefined ? null : -costs.total)}
              title={`fees ${fmtMoney(costs?.fees ?? null)} · slippage ${fmtMoney(costs?.slippage ?? null)} (charged as a cost in this module, and subtracted) · settlement ${costs?.settlement === null ? "n/r" : fmtMoney(costs?.settlement ?? null)}`}
            />
            <Tile label="net P&L" value={fmtCash(h.net)} tone={tone(h.net)} afterFees />
            <Tile
              label="return on long cost"
              value={pct(h.returnOnLongCost)}
              tone={tone(h.returnOnLongCost)}
              title="net ÷ what the long cost — how the strategy's promoters quote it"
            />
            <Tile
              label="return on notional"
              value={pct(h.returnOnNotional)}
              tone={tone(h.returnOnNotional)}
              title="net ÷ the stock value the position controls at entry (spot × 100 × qty)"
            />
            <Tile label="underlying since open" value={pct(h.underlyingSinceOpen)} />
            <Tile label="days in trade" value={h.daysInTrade === null ? "—" : String(h.daysInTrade)} />
            <Tile
              label="net delta"
              value={h.netDelta === null ? "—" : `${fmtNum(h.netDelta, 0)} sh`}
              title="long delta minus short delta, in shares"
            />
            <Tile
              label="net extrinsic"
              value={fmtCash(h.netExtrinsic)}
              tone={tone(h.netExtrinsic)}
              title={`extrinsic captured on the shorts ${fmtCash(h.extrinsicCaptured)} less the long's own extrinsic decay ${fmtMoney(h.longExtrinsicDecay)} — what the structure actually harvested`}
            />
          </TileGrid>
        </Card>
      </Section>

      <Section concept="room" tag="what is open" question="Which short is out now, and what does the long hold?">
        <CurrentShortCard t={t} />
        <LongLotsCard t={t} />
      </Section>

      <Section concept="hist" tag="the record" question="How has it done, one short at a time and across the weeks?">
        <HistoryTable<PmccTrackerShort>
          table="pmcc-tracker-shorts"
          title="short-call log"
          className="lv-12"
          help={SHORT_LOG_HELP}
          defs={SHORT_COLUMNS}
          clientSort
          rows={t.shorts}
          rowKey={(r) => r.legRole}
          loading={false}
          empty="no short sold yet"
          dateRange={false}
        />

        <WeeksCard weeks={t.weeks} />
      </Section>
    </>
  );
}

const SHORT_LOG_HELP: CardHelpContent = {
  title: "The short-call log",
  body: (
    <HelpSection title="Reading a row">
      <p>Each row is one short: entry + exit = gross; gross − fees − slip = net. An open short&apos;s exit is its mark.</p>
    </HelpSection>
  ),
};

export function integrityHelp(t: PmccTracker): CardHelpContent {
  return {
    title: "Reading this position's weeks",
    body: (
      <HelpWarn title="Check the weeks">
        {t.integrity.weeksWithoutAShort.length > 0 && (
          <p>Weeks with no short open at the close: {t.integrity.weeksWithoutAShort.join(", ")}.</p>
        )}
        {t.integrity.unpricedWeeks > 0 && <p>{t.integrity.unpricedWeeks} week(s) could not be priced and show a dash.</p>}
        {(t.integrity.exposureTicks ?? 0) > 0 && (
          <p>
            The short sat in the early-assignment region on {t.integrity.exposureTicks} marked tick(s) — unmodelled, so this is an upper
            bound.
          </p>
        )}
      </HelpWarn>
    ),
  };
}

function CurrentShortCard({ t }: { t: PmccTracker }) {
  const s = t.currentShort;
  return (
    <Card title="current short" className="fl-w4">
      {s === null ? (
        <p className="muted">no short open{t.position.status === "closed" ? " — the position is closed" : " — the next tick sells one"}</p>
      ) : (
        <div className="table-scroll">
          <table className="data-table num-from-1">
            <tbody>
              <tr>
                <td>strike · expiry</td>
                <td>
                  {fmtStrike(s.strike)} · {s.expiration} ({s.dte} DTE)
                </td>
              </tr>
              <tr>
                <td>stock at sale</td>
                <td>{fmtNum(s.stockAtSale, 2)}</td>
              </tr>
              <tr>
                <td>premium</td>
                <td>{fmtPrice(s.premium)}</td>
              </tr>
              <tr>
                <td>intrinsic · extrinsic at sale</td>
                <td>
                  {fmtNum(s.intrinsicAtSale, 2)} ·{" "}
                  {fmtNum(s.extrinsicAtSale === null ? null : s.extrinsicAtSale / 100 / Math.max(1, t.position.quantity), 2)}
                </td>
              </tr>
              <tr>
                <td>extrinsic sold</td>
                <td>{fmtCash(s.extrinsicAtSale)}</td>
              </tr>
              <tr>
                <td>extrinsic left</td>
                <td>
                  {fmtMoney(s.extrinsicNow)}{" "}
                  {s.decayedPct !== null && <span className="muted">({fmtPct(s.decayedPct * 100, 0)} decayed)</span>}
                </td>
              </tr>
              <tr>
                <td title="extrinsic sold ÷ what the long cost — the weekly figure the strategy targets at ~1%">extrinsic ÷ long cost</td>
                <td>{s.extrinsicOnLongCostPct === null ? "—" : fmtPct(s.extrinsicOnLongCostPct * 100, 2)}</td>
              </tr>
              <tr>
                <td title="stock at sale minus the premium">breakeven</td>
                <td>{fmtNum(s.breakeven, 2)}</td>
              </tr>
              <tr>
                <td>rolls at</td>
                <td>{s.next.expiryRollAt}</td>
              </tr>
              {s.next.decayRollBelow !== null && (
                <tr>
                  <td>early roll when extrinsic is under</td>
                  <td>{fmtMoney(s.next.decayRollBelow)}</td>
                </tr>
              )}
              {s.next.breachAt !== null && (
                <tr>
                  <td>rolls down if spot reaches</td>
                  <td>{fmtStrike(s.next.breachAt)}</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

function LongLotsCard({ t }: { t: PmccTracker }) {
  return (
    <DataCard
      title="core position"
      className="fl-w8"
      headers={[
        "opened",
        "expiry",
        "DTE",
        "stock",
        "strike",
        "qty",
        "cost",
        "value",
        "gain / loss",
        "extrinsic paid",
        "extrinsic now",
        "delta",
      ]}
      loading={false}
      rowCount={t.longLots.length}
      numFrom={3}
      empty="no long on file"
    >
      {t.longLots.map((l) => (
        <tr key={`${l.opened}-${l.strike}`}>
          <td>{l.opened}</td>
          <td>{l.expiration}</td>
          <td>{l.status === "open" ? (dteOf(l.expiration) ?? "—") : "—"}</td>
          <td>{fmtNum(l.spotOpen, 2)}</td>
          <td>{fmtStrike(l.strike)}</td>
          <td>{l.quantity}</td>
          <td>{fmtCash(l.cost)}</td>
          <td>{fmtMoney(l.valueNow)}</td>
          <td>
            <PnlCell v={l.gain} />
          </td>
          <td>{fmtMoney(l.extrinsicPaid)}</td>
          <td>{fmtMoney(l.extrinsicNow)}</td>
          <td>{fmtNum(l.deltaNow, 2)}</td>
        </tr>
      ))}
    </DataCard>
  );
}

function WeeksCard({ weeks }: { weeks: PmccTrackerWeek[] }) {
  const points = weeks.filter((w) => w.net !== null).map((w) => ({ x: w.weekEnd, y: w.net as number }));
  return (
    <DataCard
      title="week by week"
      className="lv-12"
      headers={[
        "week",
        "week end",
        "spot",
        "long",
        "short open",
        "shorts realised",
        "costs",
        "net to date",
        "change",
        "on long cost",
        "on notional",
        "net delta",
      ]}
      loading={false}
      rowCount={weeks.length}
      numFrom={2}
      empty="no week yet"
      footer={
        points.length >= 2 ? (
          <TimeLineChart series={[{ label: "net to date", points, fill: tokenAlpha("--accent", 0.12) }]} height={180} />
        ) : (
          <span className="muted">Each week is valued at its own close; the last row is now, and is the header above.</span>
        )
      }
    >
      {weeks.map((w) => (
        <tr key={w.week}>
          <td>{w.week}</td>
          <td>{w.weekEnd}</td>
          <td>{fmtNum(w.spot, 2)}</td>
          <td>{fmtNum(w.longMark, 2)}</td>
          <td>{fmtCash(w.shortOpen)}</td>
          <td>{fmtCash(w.shortRealised)}</td>
          <td>{fmtCash(w.costs === null ? null : -w.costs)}</td>
          <td>
            <PnlCell v={w.net} />
          </td>
          <td>{fmtCash(w.change)}</td>
          <td>{pct(w.returnOnLongCost)}</td>
          <td>{pct(w.returnOnNotional)}</td>
          <td>{w.netDelta === null ? "—" : fmtNum(w.netDelta, 0)}</td>
        </tr>
      ))}
    </DataCard>
  );
}

const SHORT_COLUMNS: ColumnDef<PmccTrackerShort>[] = [
  { id: "n", header: "#", kind: "describe", numeric: true, render: (r) => r.n, sortValue: (r) => r.n },
  { id: "opened", header: "opened", kind: "describe", render: (r) => r.opened ?? "—", sortValue: (r) => r.opened },
  { id: "closed", header: "closed", kind: "describe", render: (r) => r.closed ?? "—", sortValue: (r) => r.closed },
  { id: "days", header: "days", kind: "describe", numeric: true, render: (r) => r.daysHeld ?? "—", sortValue: (r) => r.daysHeld },
  {
    id: "stock",
    header: "stock",
    title: "spot when the short was sold → when it was closed (or now)",
    kind: "describe",
    numeric: true,
    render: (r) => `${fmtNum(r.spotOpen, 2)} → ${fmtNum(r.spotClose, 2)}`,
  },
  { id: "strike", header: "strike", kind: "describe", numeric: true, render: (r) => fmtStrike(r.strike), sortValue: (r) => r.strike },
  { id: "expiry", header: "expiry", kind: "describe", render: (r) => r.expiration, sortValue: (r) => r.expiration },
  {
    id: "sold",
    header: "sold",
    title: "per-share premium received",
    kind: "describe",
    numeric: true,
    render: (r) => fmtPrice(r.sold),
    sortValue: (r) => r.sold,
  },
  {
    id: "bought",
    header: "bought",
    title: "per-share buyback (or mark, if still open)",
    kind: "describe",
    numeric: true,
    render: (r) => fmtPrice(r.bought === null ? null : -r.bought),
    sortValue: (r) => (r.bought === null ? null : -r.bought),
  },
  {
    id: "extrinsic",
    header: "extrinsic captured",
    title: "extrinsic sold minus extrinsic left at the close, whole-position dollars",
    kind: "describe",
    numeric: true,
    render: (r) => fmtCash(r.extrinsicCaptured),
    sortValue: (r) => r.extrinsicCaptured,
  },
  { id: "how", header: "how", kind: "describe", render: (r) => r.how ?? "—" },
  { id: "why", header: "why", kind: "describe", className: "mono", render: (r) => r.why ?? "—" },
  {
    id: "entry",
    header: "entry",
    title: "premium received, a credit",
    kind: "money",
    render: (r) => fmtCash(r.entry),
    sortValue: (r) => r.entry,
  },
  {
    id: "exit",
    header: "exit",
    title: "buyback paid, a debit (an open short's mark)",
    kind: "money",
    render: (r) => fmtCash(r.exit),
    sortValue: (r) => r.exit,
  },
  { id: "gross", header: "gross", title: "entry + exit", kind: "money", render: (r) => fmtCash(r.gross), sortValue: (r) => r.gross },
  // The costs are shown as money out, and sort as shown.
  {
    id: "fees",
    header: "fees",
    title: "commissions and exchange fees on this short's own tickets",
    kind: "money",
    render: (r) => (r.fees === null ? "n/r" : fmtMoney(-r.fees)),
    sortValue: (r) => (r.fees === null ? null : -r.fees),
  },
  {
    id: "slip",
    header: "slip",
    title: "slippage: charged as a cost in this module, and subtracted",
    kind: "money",
    render: (r) => (r.slippage === null ? "n/r" : fmtMoney(-r.slippage)),
    sortValue: (r) => (r.slippage === null ? null : -r.slippage),
  },
  {
    id: "net",
    header: "net",
    title: "gross - fees - slip",
    kind: "money",
    pinned: true,
    render: (r) => <PnlCell v={r.net} />,
    sortValue: (r) => r.net,
  },
];

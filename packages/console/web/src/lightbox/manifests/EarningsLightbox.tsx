import { ChangesSlide } from "../../components/changes/ChangesSlide";
import { ModuleArmPage, armHref } from "../../components/armpage/ModuleArmPage";
import { EarningsArmEdge } from "../../pages/Earnings/EarningsArmEdge";
import { useParams } from "react-router-dom";
import { EarningsHelp } from "../../pages/Earnings/EarningsHelp";
import { SharedCosts } from "../../components/costs/SharedCosts";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { TradingMode } from "@console/shared";
import { useEarnings, getJson } from "../../lib/api";
import { IntegrityStrip } from "../../pages/Earnings/IntegrityStrip";
import { PaperLiveBadge } from "../../components/shell/PaperLiveBadge";
import { DataCard, fmtMoney, fmtNum } from "../../components/DataTable";
import { Pager, usePage } from "../../components/ScopeBar";
import { fmtCash, fmtIvr, fmtPrice } from "../../lib/format";
import { EarningsHistory } from "../../pages/Earnings/EarningsHistory";
import { useUrlDateRange } from "../../components/table/DateRange";
import { EarningsLiveCard, EarningsManagementLog } from "../../pages/Earnings/EarningsLive";
import type { EarningsAnalytics } from "../../pages/Earnings/EarningsSession";
import { EarningsLoopPill, EarningsToday } from "../../pages/Earnings/EarningsToday";
import { EDGE_LABEL, EarningsPerformance } from "../../pages/Earnings/EarningsVerdict";
import { ScreenRejections } from "../../pages/Earnings/ScreenRejections";
import { EarningsTradeReport } from "../../pages/Earnings/EarningsTradeReport";
import { ModuleFrame } from "../ModuleFrame";
import { EARNINGS_SLIDES, type EarningsSlideId } from "../navGroups";
import type { SlideDef } from "../types";

interface UpcomingRow {
  symbol: string;
  earningsDate: string;
  timing: string | null;
  price: number | null;
  expectedMovePct: number | null;
  ivRvRatio: number | null;
  termStructure: number | null;
  winrate: number | null;
  ivRank: number | null;
  tier: string;
  tierReasons: string[];
}

interface UpcomingPayload {
  passCompletedAt: number | null;
  done: number;
  total: number;
  rows: UpcomingRow[];
}

const EARNINGS_LABEL = Object.fromEntries(EARNINGS_SLIDES.map((s) => [s.id, s.label])) as Record<EarningsSlideId, string>;

function useUpcoming() {
  return useQuery<UpcomingPayload>({
    queryKey: ["earnings-upcoming"],
    queryFn: async () => {
      return getJson<UpcomingPayload>("/api/earnings/upcoming");
    },
    refetchInterval: 60_000,
  });
}

function tierClass(tier: string): string {
  if (tier === "recommended") return "chip-ok";
  if (tier === "near_miss") return "chip-warn";
  return "";
}

function useEarningsAnalytics(mode: TradingMode, era: string | null) {
  return useQuery<EarningsAnalytics>({
    queryKey: ["earnings-analytics", mode, era],
    queryFn: async () => {
      return getJson<EarningsAnalytics>(`/api/earnings/analytics?mode=${mode}${era !== null ? `&era=${era}` : ""}`);
    },
    refetchInterval: 60_000,
  });
}

function EraScope({ era, onChange }: { era: string | null; onChange: (v: string | null) => void }) {
  return (
    <select
      className={`chip review-session-select ${era === null ? "" : "scope-select-off-default"}`}
      value={era ?? ""}
      onChange={(e) => onChange(e.target.value === "" ? null : e.target.value)}
      aria-label="era"
      title="The advisor era began 2026-08-21, when every hand-designed variant retired and management params came under advisor experiments. Earlier trades ran under different rules — pooling them reads as one experiment when it is really two."
    >
      <option value="">this era (default)</option>
      <option value="ALL">all history</option>
    </select>
  );
}

/**
 * earnings on the module frame (2026-09-25): a left rail of pages, and nothing on the surface opens
 * an overlay. The tab names and the reasons for them are declared in `navGroups.ts` (`screening` holds
 * the forward scan and the funnel; the strategy verdict opens `performance` and each arm's page).
 */
export function EarningsLightbox({ slide }: { slide: string }) {
  // `/<module>/arm/<name>`: the arm's own page.
  const armPage = useParams()["name"] ?? null;
  // The page shows the paper record: the live path sends no order yet, so there is no mode toggle.
  const mode: TradingMode = "paper";
  const [era, setEra] = useState<string | null>(null);
  // The history's date range, in the page address; it bounds the history table and its totals only.
  const range = useUrlDateRange();
  const [historyStrategy, setHistoryStrategy] = useState<string | null>(null);
  const tradesPage = usePage([era, range.from, range.to, historyStrategy]);
  const reviewsPage = usePage();
  const { data, isLoading, isError, isPlaceholderData, dataUpdatedAt } = useEarnings(
    tradesPage.page,
    reviewsPage.page,
    era,
    {
      from: range.from,
      to: range.to,
    },
    historyStrategy,
  );
  const upcoming = useUpcoming();
  const analytics = useEarningsAnalytics(mode, era);
  const a = analytics.data;
  const attention = (data?.integrity.measurementBreaks.length ?? 0) > 0 || (data?.integrity.schemaDrift.length ?? 0) > 0;

  const slides: Array<SlideDef & { id: EarningsSlideId }> = [
    {
      id: "summary",
      label: EARNINGS_LABEL.summary,
      ownControls: true,
      render: () => (
        <EarningsToday
          era={era}
          pickers={<EraScope era={era} onChange={setEra} />}
          integrity={<IntegrityStrip data={data} updatedAt={dataUpdatedAt} />}
          integrityAttention={attention}
        />
      ),
    },
    {
      id: "decisions",
      label: EARNINGS_LABEL.decisions,
      render: () => (
        <div className="cards cards-wide">
          <EarningsManagementLog />
        </div>
      ),
    },
    {
      id: "screening",
      label: EARNINGS_LABEL.screening,
      render: () => (
        <div className="cards cards-wide">
          <DataCard
            title={`Upcoming earnings (forward scan${upcoming.data && upcoming.data.total > 0 ? ` — ${upcoming.data.done}/${upcoming.data.total}` : ""})`}
            headers={["date", "sym", "timing", "price", "exp move", "IV/RV", "term", "winrate", "IVR", "tier"]}
            numFrom={1}
            loading={upcoming.isLoading}
            isError={upcoming.isError}
            rowCount={upcoming.data?.rows.length ?? 0}
            skeletonRows={6}
            empty="no forward scan yet — the earnings module's scheduled symbol_watch refresh writes this"
          >
            {upcoming.data?.rows.map((r) => (
              <tr key={`${r.earningsDate}-${r.symbol}`}>
                <td>{r.earningsDate}</td>
                <td>{r.symbol}</td>
                <td className="muted">{r.timing ?? "—"}</td>
                <td>{fmtNum(r.price, 2)}</td>
                <td>{r.expectedMovePct !== null ? `${(r.expectedMovePct * 100).toFixed(1)}%` : "—"}</td>
                <td>{fmtNum(r.ivRvRatio, 2)}</td>
                <td>{fmtNum(r.termStructure, 2)}</td>
                <td>{r.winrate !== null ? `${(r.winrate * 100).toFixed(0)}%` : "—"}</td>
                <td>{fmtIvr(r.ivRank)}</td>
                <td>
                  <span className={`chip ${tierClass(r.tier)}`} title={r.tierReasons.join("; ")}>
                    {r.tier.replace("_", " ")}
                  </span>
                </td>
              </tr>
            ))}
          </DataCard>
          <ScreenRejections mode={mode} era={era} />
          <DataCard
            title={`Entry reviews (screened symbols) — ${(data?.reviews.total ?? 0).toLocaleString()} across both books`}
            headers={["", "scan", "sym", "timing", "winrate", "IV/RV", "exp move", "selected", "reason"]}
            numFrom={1}
            loading={isLoading}
            isError={isError}
            busy={isPlaceholderData}
            rowCount={data?.reviews.rows.length ?? 0}
            skeletonRows={10}
            footer={
              (data?.reviews.total ?? 0) > 0 && (
                <Pager
                  offset={data?.reviews.offset ?? reviewsPage.page.offset}
                  limit={data?.reviews.limit ?? reviewsPage.page.limit}
                  total={data?.reviews.total ?? 0}
                  onOffset={reviewsPage.setOffset}
                  onLimit={reviewsPage.setLimit}
                />
              )
            }
          >
            {data?.reviews.rows.map((r, i) => (
              <tr key={`${r.mode}-${r.scanDate}-${r.symbol}-${i}`} className={r.selected ? "row-selected" : ""}>
                <td>
                  <PaperLiveBadge mode={r.mode} />
                </td>
                <td>{r.scanDate}</td>
                <td>{r.symbol}</td>
                <td className="muted">{r.timing ?? "—"}</td>
                <td>{fmtNum(r.winrate, 1)}</td>
                <td>{fmtNum(r.ivRvRatio, 2)}</td>
                <td>{fmtNum(r.expectedMove, 2)}</td>
                <td>{r.selected ? "✓" : ""}</td>
                <td className="muted">{r.reason ?? "—"}</td>
              </tr>
            ))}
          </DataCard>
        </div>
      ),
    },
    {
      id: "performance",
      label: EARNINGS_LABEL.performance,
      render: () =>
        armPage !== null ? (
          <ModuleArmPage
            module="earnings"
            name={armPage}
            back={{ to: "/earnings/performance", label: "performance" }}
            lead={{ label: EDGE_LABEL, node: <EarningsArmEdge name={armPage} era={era} /> }}
          />
        ) : (
          // The edge chart reads the paper ledger whatever the header's toggle says: the strat_test arms
          // and their twins are paper books by construction, and so is the slide (earnings has no live book).
          <EarningsPerformance era={era} />
        ),
    },
    {
      id: "costs",
      label: EARNINGS_LABEL.costs,
      render: () => <SharedCosts module="earnings" armLink={(arm) => armHref("earnings", arm)} />,
    },
    { id: "report", label: EARNINGS_LABEL.report, render: () => <EarningsTradeReport /> },
    { id: "changes", label: EARNINGS_LABEL.changes, render: () => <ChangesSlide module="earnings" /> },
    { id: "guide", label: EARNINGS_LABEL.guide, render: () => <EarningsHelp /> },
    {
      id: "positions",
      label: EARNINGS_LABEL.positions,
      render: () => (
        <div className="cards cards-wide">
          <EarningsLiveCard mode={mode} />
          <DataCard
            title={`Open positions — ${mode} book, entry side`}
            headers={["strategy", "sym", "exp", "qty", "price", "entry", "entry cost", "max loss"]}
            numFrom={3}
            loading={analytics.isLoading}
            rowCount={a?.openPositions.length ?? 0}
            empty="no open positions"
          >
            {a?.openPositions.map((p, i) => (
              <tr key={`${p.symbol}-${i}`}>
                <td>{p.strategy}</td>
                <td>{p.symbol}</td>
                <td className="muted">{p.expiration ?? "—"}</td>
                <td>{fmtNum(p.quantity, 0)}</td>
                <td>{fmtPrice(p.price)}</td>
                <td>{fmtCash(p.credit)}</td>
                <td className="muted" title="entry fees and slippage charged so far">
                  {fmtMoney(p.entryCost)}
                </td>
                <td>{p.maxLoss != null ? fmtMoney(-Math.abs(p.maxLoss)) : "—"}</td>
              </tr>
            ))}
          </DataCard>
        </div>
      ),
    },
    {
      id: "history",
      label: EARNINGS_LABEL.history,
      render: () => (
        <EarningsHistory
          data={data}
          loading={isLoading}
          isError={isError}
          busy={isPlaceholderData}
          ranged={range.from !== null || range.to !== null}
          strategy={historyStrategy}
          onStrategy={setHistoryStrategy}
          page={{ ...tradesPage.page, setOffset: tradesPage.setOffset, setLimit: tradesPage.setLimit, toggleSort: tradesPage.toggleSort }}
        />
      ),
    },
  ];

  return (
    <ModuleFrame
      module="earnings"
      slide={slide}
      slides={slides}
      badge={<PaperLiveBadge mode="paper" />}
      session={null}
      headerControls={<EraScope era={era} onChange={setEra} />}
      integrity={<IntegrityStrip data={data} updatedAt={dataUpdatedAt} />}
      integrityAttention={attention}
      loopPill={slide === "summary" ? <EarningsLoopPill /> : undefined}
    />
  );
}

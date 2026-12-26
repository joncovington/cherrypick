import { useState } from "react";
import type { StudyRow, StudyTradeReportPayload } from "@console/shared";
import { useBridged } from "../../lib/bridged";
import { TradeReportView } from "../Meic/MeicTradeReport";
import { CardWait } from "../../components/CardWait";

/**
 * A study's Trades tab (orchestrator `study-trade-report`): the trade-analysis report of one arm on one
 * judged window, on the study's verdict fill, built on demand from the rows the study wrote. The scopes
 * are chips; picking one asks for that scope. Every figure and word is the backtest's: this draws them
 * with the same view as MEIC's report and works nothing out. A refusal or a withheld study shows its
 * words.
 */
export function StudyTradeReportTab({ row }: { row: StudyRow }) {
  const [pick, setPick] = useState<{ arm: string; window: string } | null>(null);
  const q = new URLSearchParams();
  if (pick) {
    q.set("arm", pick.arm);
    q.set("window", pick.window);
  }
  const qs = q.toString();
  const url = `/api/backtest/studies/${encodeURIComponent(row.study)}/trade-report${qs ? `?${qs}` : ""}`;
  const { data, isLoading, error } = useBridged<StudyTradeReportPayload>(
    ["backtest", "study-trade-report", row.study, pick?.arm ?? "", pick?.window ?? ""],
    url,
    300_000,
  );
  if (isLoading) return <CardWait shape="page" />;
  if (error) return <p className="muted">The trade report could not be read: {String(error)}</p>;
  if (!data?.ok || data.data === null) return <p className="muted">No trade report: {data?.error ?? "no answer"}</p>;
  const { scopes, report, cutBefore } = data.data;
  if (report === null) return <p className="muted">No trade report: this study has no trades on its verdict fill.</p>;
  const shown = report.scope.name;
  return (
    <>
      <p className="muted tr-scopes">
        {scopes.map((s) => (
          <button
            type="button"
            key={s.name}
            className={`chip ${s.name === shown ? "chip-ok" : ""}`}
            aria-pressed={s.name === shown}
            onClick={() => setPick({ arm: s.arm, window: s.window })}
          >
            {s.name} · {s.trades}
          </button>
        ))}
        {cutBefore ? <span className="chip chip-warn">design part only: holdout from {cutBefore} seen</span> : null}
      </p>
      <TradeReportView report={report} />
    </>
  );
}

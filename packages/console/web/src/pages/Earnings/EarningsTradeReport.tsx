import { useState } from "react";
import { earningsArmName, earningsSetApartGroup } from "@console/shared";
import { useEarningsTradeReport } from "../../lib/api";
import { WarnChip } from "../../components/WarnChip";
import { TradeReportView } from "../Meic/MeicTradeReport";
import { CardWait } from "../../components/CardWait";

const SET_APART: Record<string, string> = {
  filtered: "The filtered arm: a twin of the control that skips the entries its declared hypotheses skip.",
  exit: "An exit arm: a twin of the control with one more exit rule.",
  advised: "A past advised twin, kept as history.",
};

/** One arm tag as the chip says it: the strategy, or the twin's name and the control it copies. */
export function armChipName(arm: string): string {
  const { name, twinOf } = earningsArmName(arm);
  return twinOf ? `${name} · ${twinOf}` : name;
}

/**
 * Earnings' report tab (`earnings-trade-report`, nightly): the trade-analysis report of one paper arm,
 * as written. The arms are chips; picking one asks for that arm. Every figure and word is the writer's:
 * this draws them with the view MEIC's report uses and works nothing out.
 */
export function EarningsTradeReport() {
  const [arm, setArm] = useState<string | null>(null);
  const { data, isLoading, error } = useEarningsTradeReport(arm);
  if (isLoading) return <CardWait shape="page" />;
  if (error) return <p className="muted">The trade report could not be read: {String(error)}</p>;
  if (!data || data.report === null) return <p className="muted">No trade report: {data?.reason ?? "no answer"}</p>;
  const shown = data.report.scope.name;
  return (
    <>
      <p className="muted tr-scopes">
        {data.scopes.map((s) => {
          const group = earningsSetApartGroup(s.name);
          return (
            <span key={s.name} className="tr-scope">
              <button
                type="button"
                className={`chip ${s.name === shown ? "chip-ok" : ""}`}
                aria-pressed={s.name === shown}
                onClick={() => setArm(s.name)}
              >
                {armChipName(s.name)} · {s.trades}
              </button>
              {group ? (
                <WarnChip tone="hold" label={group}>
                  {SET_APART[group] ?? group}
                </WarnChip>
              ) : null}
            </span>
          );
        })}
      </p>
      <TradeReportView report={data.report} />
    </>
  );
}

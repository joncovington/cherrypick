import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import type { Verdict, VerdictArm, VerdictResult } from "@console/shared";
import { getJson } from "../../lib/api";
import { CardWait } from "../../components/CardWait";

/**
 * What an arm's page (`EarningsArmEdge`) reads the strategy verdict with: the reading itself, its scope and
 * its wording. The verdict is the module's own (`strategy_report --json`, `cherrypick.earnings.verdict`);
 * nothing here computes a figure. The interval resamples earnings EVENTS, because every strategy opens on
 * the same name the same night: ten trades on one report are one draw. It reads the paper ledger, controls
 * only, flagged rows left out unless asked.
 */

/** The section's name on an arm's page, and its jump there. */
export const EDGE_LABEL = "edge after costs";

export function useVerdict(era: string | null, flagged: boolean) {
  return useQuery<VerdictResult>({
    queryKey: ["earnings-verdict", era, flagged],
    queryFn: async () => {
      const q = new URLSearchParams();
      if (era !== null) q.set("era", era);
      if (flagged) q.set("flagged", "1");
      return getJson<VerdictResult>(`/api/earnings/verdict?${q.toString()}`);
    },
    refetchInterval: 120_000,
  });
}

export const pctFmt = (v: number) => `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`;

/** Where an interval sits against zero -- a statistical fact, stated, never a tone. */
export function intervalRead(a: VerdictArm): string {
  const ci = a.ci.ror_pct;
  if (ci === null) return "too few events for an interval";
  if (ci[0] > 0) return "interval above zero";
  if (ci[1] < 0) return "interval below zero";
  return "interval spans zero";
}

export const COVARIATE_LABEL: Record<string, string> = {
  term_structure: "term structure",
  iv_rv_ratio: "IV / RV",
  winrate: "historical winrate",
  expected_move_pct: "expected move",
  implied_vs_avg_actual: "implied ÷ average actual move",
};

/** The verdict's one scope switch, `?flagged=1`, kept in the address. */
export function useVerdictScope() {
  const [params, setParams] = useSearchParams();
  const flagged = params.get("flagged") === "1";
  const toggleFlagged = () => {
    const next = new URLSearchParams(params);
    if (flagged) next.delete("flagged");
    else next.set("flagged", "1");
    setParams(next, { replace: true });
  };
  return { flagged, toggleFlagged };
}

/** The verdict's scope, stated wherever its figures are: it reads the controls only and leaves the
 *  flagged rows out unless asked, so its nets need not match a read of every row beside it. The
 *  flagged-rows switch is drawn while some row is flagged, or while it is on (so it can be turned off). */
export function VerdictScope({ v, flagged, onToggle }: { v: Verdict; flagged: boolean; onToggle: () => void }) {
  const excludedN = v.excluded.reduce((s, e) => s + e.n, 0);
  return (
    <div className="muted" style={{ fontSize: 12, display: "flex", gap: "0.75rem", alignItems: "center", flexWrap: "wrap" }}>
      <span>
        controls only · net = gross − every cost · {Math.round(v.ci_level * 100)}% intervals resample earnings events (seed{" "}
        {v.bootstrap.seed})
      </span>
      {(flagged || excludedN > 0) && (
        <button
          type="button"
          className={`chip ${flagged ? "scope-select-off-default" : ""}`}
          onClick={onToggle}
          title={v.flag_rules.map((r) => `${r.key}: ${r.note}`).join("\n")}
        >
          {flagged ? "including flagged rows" : `${excludedN} flagged rows left out`}
        </button>
      )}
    </div>
  );
}

export function NotReady({ q }: { q: ReturnType<typeof useVerdict> }) {
  if (q.isLoading) return <CardWait shape="page" />;
  if (q.isError) return <p className="muted">the verdict could not be read</p>;
  return <p className="muted">{q.data?.error ?? "no verdict"}</p>;
}

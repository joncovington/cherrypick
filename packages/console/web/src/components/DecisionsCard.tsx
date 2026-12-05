import type { TradingMode } from "@console/shared";
import { DataCard } from "./DataTable";
import { useDecisions, type DecisionsModule } from "../lib/api";

/**
 * The collapsed decision journal, one card shared by curve/pmcc/bwb (`readers/decisions.ts`'s own
 * docstring has the fuller "why this exists" -- the three modules all write
 * `core.ledgerstore.record_decision` from their loop but had no console reader before this). Every
 * row is a distinct (arm, symbol, reason) this session, `occurrences` counting a gate that
 * refused the identical way tick after tick as one row rather than a flood of duplicates. Entered
 * rows (accepted) surface as a plain chip; every refusal keeps its own reason text so "why didn't
 * this arm trade today" never comes down to a generic "no". `arm` keeps one arm's rows (an arm's own page).
 */
export function DecisionsCard({ module, mode = "paper", arm }: { module: DecisionsModule; mode?: TradingMode; arm?: string }) {
  const { data, isLoading, isError, dataUpdatedAt } = useDecisions(module, mode);
  const rows = arm === undefined ? (data?.rows ?? []) : (data?.rows ?? []).filter((r) => r.arm === arm);
  return (
    <DataCard
      title={`Entry decisions${data?.tradeDate !== null && data?.tradeDate !== undefined ? ` (${data.tradeDate})` : ""}`}
      headers={["arm", "symbol", "reason", "n", "detail"]}
      numFrom={3}
      loading={isLoading}
      isError={isError}
      rowCount={rows.length}
      empty={data?.mode === "live" ? "no live decisions recorded yet" : "no decisions recorded this session"}
      updatedAt={dataUpdatedAt}
    >
      {rows.map((r, i) => (
        <tr key={`${r.arm}-${r.symbol}-${r.reason}-${String(i)}`}>
          <td>{r.arm}</td>
          <td>{r.symbol}</td>
          <td>
            {r.reason}
            {r.accepted && (
              <span className="chip chip-ok" style={{ marginLeft: "0.4rem" }}>
                entered
              </span>
            )}
          </td>
          <td>{r.occurrences}</td>
          <td className="muted" style={{ textAlign: "left" }}>
            {r.detail ?? "—"}
          </td>
        </tr>
      ))}
    </DataCard>
  );
}

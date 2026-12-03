/** The modules whose console pages carry an arm filter. */
export type ArmModule = "flies" | "meic" | "bwb" | "curve" | "pmcc" | "contango";

/**
 * Arms each module's own config declares retired (`enabled: false`). The arm filters hide these by
 * default; a ledger keeps a retired arm's rows, so the dropdown would otherwise list every arm that
 * ever traded. An arm missing from a registry is history, not retired, and is never listed here.
 */
export interface RetiredArmsPayload {
  retired: Record<ArmModule, string[]>;
}

/**
 * Where an arm stands, from the module's own sources: `history` when its config no longer names it
 * (#1579, the registry), else `retired` when the module retired it (earnings' strategy report, with
 * the first session it opened nothing; `enabled: false` elsewhere, with no date), else `trading`.
 */
export interface ArmStanding {
  kind: "trading" | "retired" | "history";
  /** The retired date, where the module records one. */
  since: string | null;
}

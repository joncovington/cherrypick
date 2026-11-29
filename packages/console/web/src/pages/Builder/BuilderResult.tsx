import { useState } from "react";
import { useQueryClient, type QueryKey } from "@tanstack/react-query";

/**
 * What the Builder's three result panels share, the idea search's, the settings grid's and the advisor's
 * variants': the sentence on how often the run's one held-out part was spent, and the one write at a time.
 * Its own module, so the panels import it and not each other.
 */

/** How often the run's held-out part has been spent, by every search and grid on the run, and by this one.
 * An unreadable result elsewhere makes the total a floor. Empty while nothing has spent it. */
export function heldOutUsed(
  r: { held_out_used: number; held_out_used_here: number; held_out_unreadable: number },
  self: "search" | "grid" | "batch",
): string {
  if (r.held_out_used === 0 && r.held_out_unreadable === 0) return "";
  const floor = r.held_out_unreadable > 0 ? "at least " : "";
  return `; this run's held-out part has been used ${floor}${r.held_out_used}× by its searches, grids and variant batches, ${r.held_out_used_here} by this ${self}`;
}

/** A result panel's one write at a time (Declare, the held-out test): busy while it runs, its refusal or
 *  error kept, and the result and its list refetched after, so the row shows what the module now holds.
 *  The idea search's, the grid's and the variants' panels share it. */
export function useBuilderAct(keys: QueryKey[]) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const act = async (f: () => Promise<{ ok: boolean; error?: string }>) => {
    setBusy(true);
    setError(null);
    try {
      const out = await f();
      if (!out.ok) setError(out.error ?? "refused");
      await Promise.all(keys.map((queryKey) => qc.invalidateQueries({ queryKey })));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, act };
}

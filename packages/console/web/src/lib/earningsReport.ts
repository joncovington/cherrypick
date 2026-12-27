/** Words and scales for earnings' report tab. Every figure arrives computed. */
import type { EarningsReportLead, EarningsSplitKey } from "@console/shared";
import { reasonWords } from "./earningsToday";

export const SPLIT_WORDS: Record<EarningsSplitKey, string> = {
  iv_rv_ratio: "IV to usual move",
  dispersion: "Spread of past moves",
  implied_vs_avg_actual: "Expected to past move",
  capital_at_risk: "Money at risk",
  expected_move_method: "Expected move from",
  timing: "Report timing",
  ending: "How it ended",
};

const NAMED: Record<string, string> = {
  event_variance: "event pricing",
  straddle_fallback: "straddle price",
  "before open": "before the open",
  "after close": "after the close",
  "after close (assumed)": "after, assumed",
  "not recorded": "not recorded",
};

/** A group in words: "0.75–1" → "0.75 to 1", "≥2500" → "$2,500 and over". */
export function groupWords(split: EarningsSplitKey, key: string): string {
  if (split === "ending") return NAMED[key] ?? reasonWords(key);
  const named = NAMED[key];
  if (named !== undefined) return named;
  const say = (v: string) =>
    split === "capital_at_risk" ? `$${Number(v).toLocaleString("en-US")}` : split === "dispersion" ? Number(v).toFixed(2) : v;
  if (key.startsWith("<")) return `under ${say(key.slice(1))}`;
  if (key.startsWith("≥")) return `${say(key.slice(1))} and over`;
  const [a, b] = key.split("–");
  return a !== undefined && b !== undefined ? `${say(a)} to ${say(b)}` : key.replace(/_/g, " ");
}

export const WHY: Record<EarningsReportLead["why"], string> = { lost: "lost on average", best: "best of its split" };
export const STANDING: Record<EarningsReportLead["status"], string> = {
  "forward-test": "in a forward test",
  confounded: "confounded",
  "not adopted": "not adopted",
};

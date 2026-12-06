import type { PeakRiskReading } from "@console/shared";

/** A peak's span (`core.analysis.capital.peak_risk`'s `span`, which decides it) as words. */
export const SPAN_WORDS: Record<NonNullable<PeakRiskReading["span"]>, string> = { at_once: "at once", one_session: "in one session" };

/** The words where no single span applies: core gave none, or a column holds both. */
export const NO_SPAN = "at once or in one session";

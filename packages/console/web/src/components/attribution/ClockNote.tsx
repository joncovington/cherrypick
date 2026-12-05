import type { AttributionClock } from "@console/shared";

/**
 * The clock the figures ran on, stated beside them: trading minutes, with the two declared fractions
 * (a night between sessions, and each whole non-trading day in it) that are a convention, not a measurement.
 */
export function ClockNote({ clock }: { clock: AttributionClock }) {
  const night = clock.overnightFraction;
  const day = clock.nonTradingDayFraction;
  if (clock.clock !== "trading" || night === null || day === null) {
    return (
      <p className="ga-info">
        Time runs on calendar days here, so a night or a weekend of decay is charged to theta in one step; read theta + vega as one figure.
      </p>
    );
  }
  const weekend = Math.round((night + 2 * day) * 100) / 100;
  return (
    <p className="ga-info">
      Time runs on trading minutes, not calendar days: a session counts as itself (a half day as its own length), a night between sessions
      as <b>{String(night)}</b> of a session and each whole non-trading day in it as <b>{String(day)}</b> more (a weekend is{" "}
      <b>{String(weekend)}</b>). Those two numbers are a declared convention, not a measurement.
    </p>
  );
}

export const MODEL_NOTE =
  "A model, never a fill. Each step reprices every leg at the new time, then the new implied vol, then the new spot, from the recorded quotes (about every 15 seconds); the pieces add to the marked change, and what the model cannot reach is the residual.";

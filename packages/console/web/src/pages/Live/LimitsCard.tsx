import type { ManageLimitRow, ManageLimits } from "@console/shared";
import { Card } from "../../components/DataTable";
import { fmtCash } from "../../lib/format";

/**
 * Live → portfolio's "your limits" (2026-11-04): manage's `limits`, each measure beside the limit it is
 * judged against and whose limit that is (yours, a guidance band, the candidate cap). The state is
 * manage's; the bar only draws the value's share of the way to the limit it faces. Set the limits in
 * Config › Position rules › limits.
 */

const STATE_CHIP: Record<string, string> = {
  over: "chip chip-bad",
  near: "chip chip-warn",
  under: "chip chip-warn",
  within: "chip",
  unknown: "chip muted",
  "no limit": "chip muted",
};

/** A limit under 1% of net liq is read to two places, or a figure just past it prints the same as it. */
function shareDigits(r: ManageLimitRow): number {
  const edge = r.high ?? r.low;
  return r.unit === "share" && edge !== null && Math.abs(edge) < 0.01 ? 2 : 1;
}

/** The row's figure in its own unit. */
function limitValue(r: ManageLimitRow): string {
  return fmt(r.value, r.unit, shareDigits(r));
}

function fmt(v: number | null, unit: string, digits = 1): string {
  if (v === null) return "—";
  if (unit === "share") return `${(v * 100).toFixed(digits)}%`;
  if (unit === "$") return fmtCash(Math.round(v * 100) / 100);
  return v.toFixed(1);
}

function limitText(r: ManageLimitRow): string {
  if (r.low === null && r.high === null) return "no limit";
  const say = (v: number | null) => fmt(v, r.unit, shareDigits(r));
  if (r.low !== null && r.high !== null) return `${say(r.low)} to ${say(r.high)}`;
  return r.high !== null ? `up to ${say(r.high)}` : `down to ${say(r.low)}`;
}

/** How far the value is toward the edge it faces, 0-100, for the bar. */
export function barFill(r: ManageLimitRow): number {
  if (r.value === null) return 0;
  const edge = r.value >= 0 ? (r.high ?? null) : (r.low ?? null);
  if (edge === null || edge === 0 || Math.sign(edge) !== Math.sign(r.value || edge)) return 0;
  return Math.max(0, Math.min(100, (r.value / edge) * 100));
}

export { limitValue, limitText };

export function LimitsCard({ limits }: { limits: ManageLimits }) {
  return (
    <Card title="your limits" collapseKey="manage-limits">
      <LimitsBody limits={limits} />
    </Card>
  );
}

/** The limits list and its notes; the portfolio tab shows it in the room card's lightbox. */
export function LimitsBody({ limits }: { limits: ManageLimits }) {
  return (
    <>
      <p className="muted pf-caption" style={{ marginTop: 0 }}>
        each measure beside the limit it is judged against; a blank limit in Config › Position rules › limits uses the guidance band or the
        candidate cap
      </p>
      <ul className="lim-list">
        {limits.rows.map((r) => (
          <li key={r.id} className="lim-row">
            <span className="lim-label">
              {r.label}
              <span className="muted"> · {r.source}</span>
            </span>
            <span className="lim-bar" aria-hidden="true">
              <span className={`lim-fill is-${r.state.replace(" ", "-")}`} style={{ width: `${barFill(r)}%` }} />
            </span>
            <span className="lim-num">
              {limitValue(r)} / {limitText(r)}
            </span>
            <span className={STATE_CHIP[r.state] ?? "chip"}>{r.state}</span>
          </li>
        ))}
      </ul>
      {limits.dayLoss.why ? <p className="muted">the day's P&amp;L is unknown: {limits.dayLoss.why}</p> : null}
      {limits.unknownNames.length ? (
        <p className="muted">no worst case modelled for {limits.unknownNames.join(", ")}: left out of the one-name measure</p>
      ) : null}
    </>
  );
}

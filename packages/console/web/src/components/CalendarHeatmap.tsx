import { fmtMoney } from "./DataTable";

/**
 * Daily net P&L calendar: one cell per session, alpha-scaled green/red, ISO-week columns with
 * Monday at the top. Shared (first built on the MEIC page) so
 * every module's history tab can carry the same consistency-at-a-glance view — the journal-tool
 * survey's single most-loved widget. Missing weekdays render as neutral cells (a holiday is not
 * a zero day); the window is the most recent 90 sessions.
 */
export interface CalendarDay {
  date: string;
  net: number;
  /** Count shown in the tooltip (trades, positions, weeks — whatever the module's unit is). */
  count: number;
}

/** The Monday (an ISO date) of `date`'s week, and its weekday, Monday 0 to Friday 4. */
export function weekOf(date: string): { monday: string; weekday: number } {
  const dt = new Date(date + "T00:00:00Z");
  const weekday = (dt.getUTCDay() + 6) % 7;
  dt.setUTCDate(dt.getUTCDate() - weekday);
  return { monday: dt.toISOString().slice(0, 10), weekday };
}

export function CalendarHeatmap({ days, countLabel = "trades" }: { days: CalendarDay[]; countLabel?: string }) {
  const recent = days.slice(-90);
  if (recent.length === 0) return <p className="muted">no sessions</p>;
  const maxAbs = Math.max(...recent.map((d) => Math.abs(d.net)), 1);
  const weeks = new Map<string, Array<CalendarDay & { weekday: number }>>();
  for (const d of recent) {
    const { monday: key, weekday } = weekOf(d.date);
    let col = weeks.get(key);
    if (col === undefined) {
      col = [];
      weeks.set(key, col);
    }
    col.push({ ...d, weekday });
  }
  return (
    <div style={{ display: "flex", gap: 3, overflowX: "auto", paddingBottom: 4 }}>
      {[...weeks.entries()].map(([week, cells]) => (
        <div key={week} style={{ display: "grid", gridTemplateRows: "repeat(5, 14px)", gap: 3 }}>
          {[0, 1, 2, 3, 4].map((wd) => {
            const cell = cells.find((c) => c.weekday === wd);
            if (cell === undefined)
              return <div key={wd} style={{ width: 14, height: 14, background: "var(--track)", borderRadius: 2 }} />;
            const alpha = 0.15 + 0.85 * (Math.abs(cell.net) / maxAbs);
            const color = `color-mix(in srgb, var(${cell.net >= 0 ? "--pos" : "--neg"}) ${Math.round(alpha * 100)}%, transparent)`;
            return (
              <div
                key={wd}
                title={`${cell.date}: ${fmtMoney(cell.net)} (${cell.count} ${countLabel})`}
                style={{ width: 14, height: 14, background: color, borderRadius: 2 }}
              />
            );
          })}
        </div>
      ))}
    </div>
  );
}

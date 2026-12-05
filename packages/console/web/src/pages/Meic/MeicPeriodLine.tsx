import { fmtMoney } from "../../lib/format";

export interface PeriodRow {
  label: string;
  net: number;
  trades: number;
  wins: number;
  losses: number;
}

const cents = (v: number) => Math.round(v * 100);

/** The periods worth a figure: the year goes where it is all again, to the cent (the record began this year). */
export function foldPeriods(periods: PeriodRow[]): PeriodRow[] {
  const all = periods.find((p) => p.label.toLowerCase() === "all");
  return periods.filter(
    (p) => !(p.label.toLowerCase() === "year" && all !== undefined && cents(p.net) === cents(all.net) && p.trades === all.trades),
  );
}

/** The calendar periods on one line: each its net after fees, its trades and its win rate. */
export function MeicPeriodLine({ periods }: { periods: PeriodRow[] }) {
  return (
    <p className="pf-periods">
      {foldPeriods(periods).map((p) => (
        <span key={p.label} className="pf-period">
          <span className="pf-period-label">{p.label.toLowerCase()}</span>{" "}
          <b className={p.net > 0 ? "pos" : p.net < 0 ? "neg" : "muted"}>{fmtMoney(p.net)}</b>{" "}
          <span className="muted">
            {p.trades} trades{p.wins + p.losses > 0 ? ` · ${((p.wins / (p.wins + p.losses)) * 100).toFixed(0)}% won` : ""}
          </span>
        </span>
      ))}
    </p>
  );
}

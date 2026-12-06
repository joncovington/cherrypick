import { signTone } from "../../lib/bridged";
import { fmtMoney } from "../../lib/format";

export interface PeriodRow {
  label: string;
  /** Null (n/r), with wins and losses, while a settled condor in the period has no fees recorded. */
  net: number | null;
  trades: number;
  wins: number | null;
  losses: number | null;
}

const cents = (v: number | null) => (v === null ? null : Math.round(v * 100));

/** The periods worth a figure: the year goes where it is all again, to the cent (the record began this year). */
export function foldPeriods(periods: PeriodRow[]): PeriodRow[] {
  const all = periods.find((p) => p.label.toLowerCase() === "all");
  return periods.filter(
    (p) =>
      !(
        p.label.toLowerCase() === "year" &&
        all !== undefined &&
        p.net !== null &&
        cents(p.net) === cents(all.net) &&
        p.trades === all.trades
      ),
  );
}

/** The calendar periods on one line: each its net after fees, its trades and its win rate. */
export function MeicPeriodLine({ periods }: { periods: PeriodRow[] }) {
  return (
    <p className="pf-periods">
      {foldPeriods(periods).map((p) => (
        <span key={p.label} className="pf-period">
          <span className="pf-period-label">{p.label.toLowerCase()}</span>{" "}
          {p.net === null ? <b className="muted">n/r</b> : <b className={signTone(p.net)}>{fmtMoney(p.net)}</b>}{" "}
          <span className="muted">
            {p.trades} trades
            {p.net === null || p.wins === null || p.losses === null
              ? " · fees not recorded on every condor"
              : p.wins + p.losses > 0
                ? ` · ${((p.wins / (p.wins + p.losses)) * 100).toFixed(0)}% won`
                : ""}
          </span>
        </span>
      ))}
    </p>
  );
}

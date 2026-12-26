import type { MeicSessionRow } from "@console/shared";
import { sumIfAllRecorded } from "@console/shared";

/** What a run of sessions adds up to. A figure is null (n/r) where a session in it has none. */
export interface SessionsSum {
  sessions: number;
  /** Sessions whose net is above zero. */
  up: number | null;
  condors: number;
  won: number | null;
  gross: number;
  /** Trading fees; with `settlementFees` null, settlement is in here too. */
  fees: number | null;
  settlementFees: number | null;
  net: number | null;
  feesMissing: number;
}

const cents = (v: number) => Math.round(v * 100) / 100;

function total(rows: MeicSessionRow[], of: (r: MeicSessionRow) => number | null): number | null {
  const has = rows.map(of).filter((v): v is number => v !== null);
  return sumIfAllRecorded(cents(has.reduce((s, v) => s + v, 0)), has.length, rows.length);
}

export function addSessions(rows: MeicSessionRow[]): SessionsSum {
  const gross = cents(rows.reduce((s, r) => s + r.gross, 0));
  const net = total(rows, (r) => r.net);
  const settlementFees = net === null ? null : total(rows, (r) => r.settlementFees);
  return {
    sessions: rows.length,
    up: net === null ? null : rows.filter((r) => (r.net ?? 0) > 0).length,
    condors: rows.reduce((s, r) => s + r.condors, 0),
    won: total(rows, (r) => r.won),
    gross,
    fees: net === null ? null : cents(gross - net - (settlementFees ?? 0)),
    settlementFees,
    net,
    feesMissing: rows.reduce((s, r) => s + r.feesMissing, 0),
  };
}

/** Whether the market trades on `today` at all, and whether it is open at `clock` (ET, `HH:MM:SS`). */
export function marketDay(
  today: string,
  clock: string,
  marks: Array<{ date: string; holiday?: boolean; early_close?: boolean }>,
): { closed: boolean; open: boolean } {
  const weekend = [0, 6].includes(new Date(`${today}T00:00:00Z`).getUTCDay());
  const day = marks.filter((d) => d.date === today);
  const closed = weekend || day.some((d) => d.holiday === true);
  const ends = day.some((d) => d.early_close === true) ? "13:00:00" : "16:00:00";
  return { closed, open: !closed && clock >= "09:30:00" && clock < ends };
}

const isoDay = (d: Date) => d.toISOString().slice(0, 10);

/** The calendar periods ending `today` (an ET date): each one's name and the sessions in it. */
export function sessionPeriods(
  rows: MeicSessionRow[],
  today: string,
): Array<{ name: "Today" | "This week" | "This month" | "Last month"; rows: MeicSessionRow[] }> {
  const monday = new Date(`${today}T00:00:00Z`);
  monday.setUTCDate(monday.getUTCDate() - ((monday.getUTCDay() + 6) % 7));
  const lastMonth = new Date(`${today.slice(0, 7)}-01T00:00:00Z`);
  lastMonth.setUTCDate(0);
  const month = (m: string) => rows.filter((r) => r.date.startsWith(m));
  return [
    { name: "Today", rows: month(today) },
    { name: "This week", rows: rows.filter((r) => r.date >= isoDay(monday) && r.date <= today) },
    { name: "This month", rows: month(today.slice(0, 7)) },
    { name: "Last month", rows: month(isoDay(lastMonth).slice(0, 7)) },
  ];
}

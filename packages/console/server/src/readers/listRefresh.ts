/**
 * Which income list a tab shows, and what it may say about it. The recorded list is the one built after the
 * afternoon chains (`technicals/income-lists/<session>.json`); `income-lists --intraday` keeps one more per
 * day, read earlier, in `intraday/`. That one is shown only with no day asked for and only while it is newer
 * than every recorded day, and it is never one of the recorded `days`.
 *
 * The times are the supervisor's own (`state/supervisor-jobs.json`), so the page names the refreshes that do
 * run. Whether they are late is the watchdog's word (`screeners.refresh`), read from its last run.
 */
import fs from "node:fs";
import path from "node:path";
import type { ListRefresh } from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { num, obj as rec, readJsonObject as readJson, str } from "./db.js";
import { etParts } from "./earningsCommon.js";

const DAY = /^\d{4}-\d{2}-\d{2}$/;
/** The chains are read from 10:00 until this many minutes before the close; an early close is at 13:00. */
const EARLY_CLOSE_LAST = "12:30";

export interface ListClock {
  now: number;
  /** Days that close at 13:00: no afternoon chains are read, so no list is recorded. Null when the calendar
   *  could not be read: nothing still to come today is then promised. */
  earlyCloses: readonly string[] | null;
}

export interface PickedList {
  /** Every recorded day, newest first. */
  all: string[];
  day: string | null;
  doc: Record<string, unknown> | null;
  refresh: ListRefresh | null;
}

function days(dir: string): string[] {
  try {
    return fs
      .readdirSync(dir)
      .filter((n) => /^\d{4}-\d{2}-\d{2}\.json$/.test(n))
      .map((n) => n.slice(0, 10))
      .sort()
      .reverse();
  } catch {
    return [];
  }
}

/** The times a supervisor job runs at, "HH:MM" ET in order; none while it is off. */
function timesOf(config: ConsoleConfig, id: string): string[] {
  const jobs = rec(readJson(path.join(config.paths.cherrypick, "state", "supervisor-jobs.json"))?.["jobs"]);
  const row = rec(jobs[id]);
  return row["enabled"] === true ? (str(row["schedule"])?.match(/\b\d{2}:\d{2}\b/g) ?? []).sort() : [];
}

/** The watchdog's WARN that two of `today`'s refreshes in a row brought nothing, with their times where its
 *  message names them. Null for another day's warning and for a check that failed to run (it names no day).
 *  Over once today's list shown was read at or after the earlier of the two, the watchdog's own test: the list
 *  can land before its next run says so. */
function lateOf(config: ConsoleConfig, today: string, takenAt: string | null): ListRefresh["late"] {
  const doc = rec(readJson(config.paths.watchdogLast));
  const findings = Array.isArray(doc["findings"]) ? doc["findings"] : [];
  const f = findings.map(rec).find((x) => x["key"] === "screeners.refresh");
  if (f === undefined || f["status"] !== "WARN" || !Array.isArray(f["members"]) || !f["members"].includes(today)) return null;
  const slots = /\b(\d{2}:\d{2}) and (\d{2}:\d{2}) ET refreshes/.exec(str(f["message"]) ?? "");
  const taken = takenAt === null ? NaN : Date.parse(takenAt);
  const since = slots === null ? taken > Date.parse(str(doc["ts"]) ?? "") : !Number.isNaN(taken) && etParts(taken).time >= slots[1]!;
  return since ? null : { slots: slots === null ? [] : [slots[1]!, slots[2]!] };
}

/** The list for `dayParam`, else the newest: a refreshed one only where it is newer than every recorded day
 *  and holds `list`. */
export function pickList(config: ConsoleConfig, list: string, dayParam: string | null, clock: ListClock): PickedList {
  const dir = path.join(config.paths.technicalsDir, "income-lists");
  const all = days(dir);
  const recorded = dayParam !== null && DAY.test(dayParam) && all.includes(dayParam) ? dayParam : (all[0] ?? null);
  const newest = days(path.join(dir, "intraday"))[0] ?? null;
  const found =
    newest !== null && (all[0] === undefined || newest > all[0]) ? readJson(path.join(dir, "intraday", `${newest}.json`)) : null;
  const doc = found !== null && Array.isArray(rec(found["lists"])[list]) && num(found["names"]) !== null ? found : null;
  const shown = doc !== null && dayParam === null;
  const day = shown ? newest : recorded;

  const { date: today, time } = etParts(clock.now);
  const current = day === today;
  const late = dayParam === null && all[0] !== today ? lateOf(config, today, current ? str(doc?.["chain_taken_at"]) : null) : null;
  const picked = { all, day, doc: shown ? doc : day === null ? null : readJson(path.join(dir, `${day}.json`)) };
  if (doc === null && late === null) return { ...picked, refresh: null };

  const early = clock.earlyCloses?.includes(today) === true;
  const times = timesOf(config, "report-income-refresh").filter((t) => !early || t <= EARLY_CLOSE_LAST);
  const [read, built] = [timesOf(config, "report-income-chains")[0], timesOf(config, "technicals-income-lists")[0]];
  const due = clock.earlyCloses !== null && !early && read !== undefined && built !== undefined;
  return {
    ...picked,
    refresh: {
      day: doc === null ? null : newest,
      shown,
      current,
      times,
      next: clock.earlyCloses === null ? null : (times.find((t) => t > time) ?? null),
      // Another day's refreshed list has no recorded one coming.
      record: due && (current || late !== null) ? { read, built, overdue: time >= built } : null,
      late,
    },
  };
}

/**
 * MEIC's changes tab: each paper arm beside the one arm it is read against, counted from the last rule
 * change that touched either of them (`python -m cherrypick.meic.cli changes`). Money is net, a condor.
 */
export type MeicChangeScope = "since" | "all";

export interface MeicChangeSetting {
  label: string;
  against: string;
  own: string;
}

export interface MeicChange {
  arm: string;
  /** The arm it is read against. */
  against: string;
  /** The arm its settings asked for, where that is no arm trading now: it is then read against control. */
  asked: string | null;
  /** `later` has not reached its first session; a `study` is a past advisor arm. */
  state: "running" | "later" | "retired" | "study";
  /** What it is, in its registry entry's own words. */
  says: string | null;
  starts: string | null;
  /** Its first and last session in the scope, whatever the count covers. */
  first: string | null;
  last: string | null;
  /** The session the count starts at. */
  since: string | null;
  /** What it sets unlike `against`; empty for an arm no longer running. */
  settings: MeicChangeSetting[];
  /** Sessions both closed a condor in. */
  sessions: number;
  gap: number | null;
  /** 95%, resampled between sessions. */
  range: [number, number] | null;
  reading: "ready" | "leaning" | "too_early";
  direction: "better" | "worse" | "even" | null;
  /** Sessions still needed at this gap; null where no count would decide it, or none can be worked out. */
  toGo: number | null;
  /** Sessions it did better. */
  better: number;
  /** The gap without its best and its worst session. */
  trimmed: number | null;
  pairedFirst: string | null;
  pairedLast: string | null;
  /** Condors on either side with no net recorded, left out. */
  unscored: number;
  /** The average gap as sessions add up: the session, the average, and its range. From the third on. */
  path: Array<[day: string, gap: number, low: number, high: number]>;
}

export interface MeicRuleChange {
  date: string;
  kind: string;
  reason: string;
  /** The arms trading now that it touched. */
  arms: string[];
  sessions: number;
}

export interface MeicChanges {
  error: string | null;
  scope: MeicChangeScope;
  /** Sessions a reading needs at least. */
  needed: number;
  first: string | null;
  last: string | null;
  changes: MeicChange[];
  past: MeicChange[];
  /** Condors with no net recorded, each counted once however many pairs it sits in. */
  unscored: { changes: number; past: number };
  rules: MeicRuleChange[];
}

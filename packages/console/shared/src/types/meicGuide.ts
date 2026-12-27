/**
 * MEIC's help tab: what each paper arm sets, asks and is read against, and the arms that stopped
 * (`python -m cherrypick.meic.cli arm-guide`). Settings and dates only; it holds no result.
 */
export type MeicGuideColumn = "when" | "a_day" | "delta" | "wings" | "stop" | "buying_power";

export interface MeicGuideArm {
  arm: string;
  /** The arm it is read against; null for control. */
  against: string | null;
  /** The arm its settings asked for, where that is no arm trading now: it is then read against control. */
  asked: string | null;
  /** What it is, in its registry entry's own words. */
  says: string | null;
  /** Its question, from its entry's `_asks`, and how it answers it. */
  asks: string | null;
  how: string | null;
  /** Its first session in the ledger. */
  first: string | null;
  /** The day its entry says it starts. */
  starts: string | null;
  started: boolean;
  symbols: string[];
  /** `when` is the entry window, `HH:MM` Eastern. A width or stop its settings do not say is null. */
  cells: { when: [from: string, to: string] } & Record<Exclude<MeicGuideColumn, "when">, string | null>;
  /** The columns where it differs from `against`. */
  differs: MeicGuideColumn[];
  /** Settings that differ and have no column. */
  also: number;
  settings: Array<{ label: string; against: string; own: string }>;
  /** Its entry's full note. */
  note: string | null;
}

export interface MeicGuidePastArm {
  arm: string;
  /** `live` is the arm live trades, off in paper; `gone` is no longer in the settings; `off` never ran. */
  state: "live" | "ended" | "gone" | "off";
  says: string | null;
  first: string | null;
  last: string | null;
  ended: string | null;
  why: string | null;
}

export interface MeicGuide {
  error: string | null;
  arms: MeicGuideArm[];
  past: MeicGuidePastArm[];
}

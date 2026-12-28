import type { EarningsSetApartGroup } from "../setApart.js";
import type { EarningsWindowMoney } from "./earningsToday.js";

/** One strategy's net as a share of the money it put at risk: the module's own verdict. */
export interface EarningsShare {
  arm: string;
  strategy: string;
  /** Reports, each a name and its entry session: what the range draws from. */
  reports: number;
  atRisk: number;
  net: number;
  /** Percent; null with nothing recorded at risk. */
  share: number | null;
  /** The 90% range of `share`; null under two reports. */
  range: [number, number] | null;
}

/** A session with a close, and the net after it. */
export interface EarningsRecordDay {
  date: string;
  net: number;
  soFar: number;
  /** How far below its highest point so far, at most 0. It starts from zero. */
  below: number;
}

export interface EarningsOneReport {
  symbol: string;
  /** The session its trades were entered; null where no stamp was saved. */
  entered: string | null;
  net: number;
}

/** One arm's reports, flagged trades in or out as asked. */
export interface EarningsByReport {
  /** In the order they opened. */
  rows: EarningsOneReport[];
  won: number;
  net: number;
  middle: number;
  best: EarningsOneReport;
  /** The worst three, the worst first; fewer where there are fewer. */
  worst: EarningsOneReport[];
  /** The net with those taken out. */
  without: number;
}

export interface EarningsRecordArm {
  arm: string;
  strategy: string;
  /** Null for a strategy; a copy of one with a rule changed is set apart, in no total. */
  group: EarningsSetApartGroup | null;
  retired: boolean;
  /** The first session it opened nothing, where the module could be asked. */
  retiredOn: string | null;
  /** Every closed trade, flagged ones too. */
  money: EarningsWindowMoney;
  perTrade: number;
  days: EarningsRecordDay[];
  furthest: number;
  belowNow: number;
  worstDay: { date: string; net: number };
  /** Null where the module could not say which trades are flagged. */
  byReport: EarningsByReport | null;
  /** Flagged trades of this arm; null where not known. */
  flagged: number | null;
}

/** Earnings' performance tab (`GET /api/earnings/record`). The paper ledger only. */
export interface EarningsRecord {
  since: string | null;
  /** Why the module's verdict could not be read; null when it was. */
  error: string | null;
  shares: EarningsShare[];
  /** Every flagged trade here, how many of them are set-apart arms', whether they are counted, and the rules. */
  flagged: { trades: number; apart: number; counted: boolean; rules: string[] } | null;
  /** The strategies in a fixed order, retired ones after, then the set-apart arms. */
  arms: EarningsRecordArm[];
  all: { strategies: number; trades: number; net: number };
  /** Changes to how a trade is made or closed, oldest first. */
  changes: Array<{ date: string; key: string; note: string | null }>;
}

/** What each arm has made with everything counted, how far it fell on the way and what it tied up (`cli
 *  performance`, `cli performance --live`). Every dollar is the module's: an arm's sums are the history tab's,
 *  and its last point is their total. Nothing is summed across arms, nor live with its twin. */
import type { LadderBesideSide } from "./ladderArms.js";
import type { LadderSoldOpen, LadderSoldSums } from "./ladderSold.js";

/** One book at a session's last price, or, with `now`, at the newest one. Null where a price or a net is missing. */
export interface LadderPathPoint {
  session: string;
  now: boolean;
  /** Net of the lots sold by then, since the first day counted. */
  sold: number | null;
  /** What the lots open then would net if sold at that price. */
  open: number | null;
  total: number | null;
  /** How far under the best total reached by then: zero or less. */
  below: number | null;
}

export interface LadderFall {
  deepest: number;
  /** Null when it never stood under its best. */
  session: string | null;
  /** The deepest is the newest reading, not a close. */
  now: boolean;
  below_now: number | null;
}

/** What the open lots cost, in plain dollars: read at each close, and now. */
export interface LadderTiedUp {
  now: number;
  average: number | null;
  most: number | null;
  most_session: string | null;
}

export interface LadderBook {
  since: string | null;
  sold: LadderSoldSums;
  open: LadderSoldOpen;
  total: number | null;
  points: LadderPathPoint[];
  /** The sessions from its first day on in the days counted, one in progress included; zero for one not begun. */
  sessions: number;
  /** Closes with no total, since an open lot's fund had no price. */
  unpriced: number;
  /** Null when no reading has a total. */
  fall: LadderFall | null;
  tied_up: LadderTiedUp;
  /** Null for an arm the config no longer runs. `dollars` is null where the arm has no dollar ceiling. */
  room: { lots: number; dollars: number | null; open: number } | null;
}

export interface LadderPerformanceArm extends LadderBook {
  arm: string;
  enabled: boolean;
  /** Why it takes no place in the order; null when it has one. */
  apart: "twin" | "off" | "not_begun" | "late" | "no_price" | null;
  /** By total, sold and open; arms that made the same share a place. */
  rank: number | null;
  /** The place its sold lots alone would give it. */
  rank_sold: number | null;
}

interface PerformanceHead {
  ok: true;
  date: string;
  /** When the newest price was read. */
  at: { date: string; time: string } | null;
  /** The first day counted: sales from it on, and every open lot. */
  since: string;
  sessions: number;
  /** The days a reader may count from, oldest first: the first is the whole record. */
  starts: Array<{ date: string; arms: string[]; breaks: string[] }>;
  breaks: Array<{ break_date: string; key: string; note: string | null }>;
}

export interface LadderPerformance extends PerformanceHead {
  mode: "paper";
  twin_arm: string | null;
  /** The highest total and the next: null with fewer than two arms in the order. */
  lead: { arm: string; next: string; ahead: number } | null;
  /** The furthest any arm but live's twin fell, and the arms that fell that far; null with none to read. */
  deepest: (Pick<LadderFall, "deepest" | "session" | "now"> & { arms: string[] }) | null;
  arms: LadderPerformanceArm[];
}

export interface LadderPairSide extends LadderBesideSide {
  fall: LadderFall | null;
}

/** Live beside its paper twin from the later of their two first days, whatever day the page counts from. */
export interface LadderPair {
  twin_arm: string;
  follows: boolean;
  from: string;
  funds: string[];
  live: LadderPairSide;
  twin: LadderPairSide;
  /** Live's total less the twin's. */
  apart: number | null;
}

export interface LadderLivePerformance extends PerformanceHead {
  mode: "live";
  arm: string;
  first_buy: string | null;
  book: LadderBook;
  beside: LadderPair | null;
}

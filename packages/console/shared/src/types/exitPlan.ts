/**
 * A trade's exit plan, made at entry by manage (`exitplan.py`): a pick judged as if opened on the list's day,
 * by the code that judges the opened trade. These exits limit losses; none has a tested edge.
 */

/** A price to close at. `dollars` is one contract's P&L there, after the fees to open and to close. */
export interface ExitPlanPrice {
  /** Per share, always +: `side` says whether closing is a purchase or a sale. */
  price: number;
  side: "buy" | "sell";
  dollars: number;
  /** The share of the credit, the debit or the most it can make or lose; null when the rule has none. */
  share: number | null;
  rule: string;
  /** Manage's evidence grade for the rule. */
  evidence: string | null;
}

export interface ExitPlan {
  kind: string;
  shape: string;
  /** The most of net liq one trade of this shape may risk, a fraction. */
  riskCap: number | null;
  /** `capped`: the share is of the most the trade can make, not of what it cost. */
  takeProfit: (ExitPlanPrice & { capped: boolean }) | null;
  /** Null for a covered call, which has none. */
  stop: (ExitPlanPrice & { basis: string }) | null;
  /** The last day to hold it; null where it is held to expiry. */
  timeExit: {
    date: string;
    /** Calendar days from the list's day. */
    days: number;
    rule: string;
    /** The rule's own number of days: to expiry, or held. */
    count: number | null;
    /** The plain date the rule counts to, when the market is shut on it and `date` is another day. */
    fallsOn: string | null;
    evidence: string | null;
  } | null;
  /** A report due by `timeExit`; the plan does not change for it. */
  earnings: string | null;
}

/** The account the plan's risk is read against, from manage's evaluation of the list's day. */
export interface PlanAccount {
  name: string | null;
  netLiq: number;
}

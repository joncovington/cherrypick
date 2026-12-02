/**
 * What history says about each module's strategy, in words, for the status line at the head of its
 * summary. Verdict words and where they are written down,
 * never a licensed figure. A module missing here shows no tested line rather than a guess.
 */
export interface TestedStatus {
  /** One or two plain sentences: whether the strategy has a tested edge. */
  words: string;
  /** Where the verdict is written, as a repo path. */
  source: string;
}

export const TESTED_STATUS: Readonly<Record<string, TestedStatus>> = {
  meic: {
    words:
      "No tested edge yet: the backtest is not validated for MEIC, and the delta and entry-slot studies (items 23 and 24) found nothing better than the live rule.",
    source: "research/edge-hypotheses-plan.md",
  },
  bwb: {
    words:
      "History finds the trade negative after costs on every arm; the entry gate halves drawdown but does not make it pay. Live runs to measure fills, not for edge.",
    source: "research/history-studies-2026-10.md (a)",
  },
  earnings: {
    words: "Each strategy's tested status is on the strategies tab.",
    source: "packages/earnings/docs/05-strategies.md",
  },
  pmcc: {
    words:
      "No tested edge in the short calls: their edge in history rests on the implied-vol assumption, and the roll policy and the dynamic short delta were both studied and closed.",
    source: "research/pmcc-shield-study.md",
  },
  calendars: {
    words: "Not tested for edge: the replay matches the paper ledger to the cent, but no study has asked whether the double calendar pays.",
    source: "research/history-studies-2026-10-b.md (6)",
  },
  curve: {
    words: "The VXX spread's edge is real in replay, but costs take about half of each credit and the market is about ten contracts deep.",
    source: "packages/contango/CLAUDE.md",
  },
  weeklyput: {
    words:
      "The unhedged arm passed item 57's checks in replay; the hedged arm failed. Paper reads it forward, and under 80 cycles that is a forward read, not a verdict.",
    source: "packages/weeklyput/CLAUDE.md",
  },
  ladder: {
    words:
      "Not a tested edge: on daily bars (item 26) and on minute bars (item 95) every arm failed against random entry. Only the decay target's fix for long holds passed (item 27). Paper watches it trade at real quotes.",
    source: "packages/ladder/CLAUDE.md",
  },
  automations: {
    words:
      "Each automation trades its own rules in its own book at real quotes. Several come from a third-party portfolio's rules, backtested over all history in one pass. A few weeks of paper is a forward read, not a verdict.",
    source: "packages/automations/CLAUDE.md",
  },
  contango: {
    words: "In replay (2018–26) the gate buys drawdown, not return: holding SVXY outright earned more.",
    source: "packages/contango/CLAUDE.md",
  },
};

/**
 * What history says about each module's strategy, in words, for the status line at the head of its
 * summary. Verdict words only: never a licensed figure, a research item's number or a file path. The
 * verdicts are written down in the research declarations and each module's CLAUDE.md. A module missing
 * here shows no tested line rather than a guess.
 */
export interface TestedStatus {
  /** One or two plain sentences: whether the strategy has a tested edge. */
  words: string;
}

export const TESTED_STATUS: Readonly<Record<string, TestedStatus>> = {
  meic: {
    words:
      "No tested edge yet: the backtest is not validated for MEIC, and the delta and entry-slot studies found nothing better than the live rule.",
  },
  bwb: {
    words:
      "History finds the trade negative after costs on every arm; the entry gate halves drawdown but does not make it pay. Live runs to measure fills, not for edge.",
  },
  earnings: {
    words: "Each strategy's tested status is on the performance tab and on its own page.",
  },
  pmcc: {
    words:
      "No tested edge in the short calls: their edge in history rests on the implied-vol assumption, and the roll policy and the dynamic short delta were both studied and closed.",
  },
  calendars: {
    words: "Not tested for edge: the replay matches the paper ledger to the cent, but no study has asked whether the double calendar pays.",
  },
  curve: {
    words: "The VXX spread's edge is real in replay, but costs take about half of each credit and the market is about ten contracts deep.",
  },
  weeklyput: {
    words:
      "The naked put passed its first replay but failed the later tail and delta checks, and the put spread failed every check. Paper reads both arms forward as a record, not a verdict.",
  },
  ladder: {
    words:
      "Not a tested edge: on daily bars and on minute bars every arm failed against random entry. Only the decay target's fix for long holds passed. Paper watches it trade at real quotes.",
  },
  automations: {
    words:
      "Each automation trades its own rules in its own book at real quotes. Several come from a third-party portfolio's rules, backtested over all history in one pass. A few weeks of paper is a forward read, not a verdict.",
  },
  contango: {
    words: "In replay (2018–26) the gate buys drawdown, not return: holding SVXY outright earned more.",
  },
};

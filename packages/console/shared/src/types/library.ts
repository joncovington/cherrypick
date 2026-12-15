/**
 * The strategy library (#1733): every candidate the scout admitted and the library screened, as
 * `backtest library results` reads it. Figures are the design sessions only; a held-out session never
 * reaches a library result.
 */

/** One point's rank across every try in the library. */
export interface LibraryRank {
  /** "not tested": under the floor because it could not enter, with the largest cause in `why`. */
  read: "ranked" | "too few" | "no rank" | "not tested";
  why?: string;
  sharpe: number | null;
  /** The chance its true Sharpe beats the best the library's every try would show by luck. */
  dsr: number | null;
}

/** "Beats a random entry time?" for one point; absent for a fixed-time entry or a point not replayed. */
export interface LibraryPlacebo {
  question?: string;
  answer: "yes" | "no" | "too few" | "not run";
}

/** One point: the candidate as published (`base`) or one setting of its grid. */
export interface LibraryRow {
  id: string;
  words: string;
  trades: number;
  sessions: number;
  /** After fees and slippage, whole-position dollars. */
  net: number;
  net_stressed: number;
  passes: boolean;
  /** Sessions by the last reason each ended on (`entered` among them); absent on a result written
   *  before reasons were kept and not yet replayed for them. */
  reasons?: Record<string, number>;
  /** Sessions entered, of those open to it. */
  entered?: number;
  available?: number;
  /** Entered over available (null where none was open to it), and the floor it is read against. */
  share?: number | null;
  floor?: number;
  /** The sessions it could have entered and did not, by the step that lost them, most first. */
  lost?: { step: string; sessions: number; causes: { reason: string; sessions: number }[] }[];
  /** Every reason a session did not enter, with its step, most first. */
  skips?: { reason: string; step: string; sessions: number }[];
  rank: LibraryRank;
  placebo: LibraryPlacebo | null;
  /** "Beats a random entry time inside its filters?": set only where the point's signal keeps filters;
   *  Declare needs it to answer yes beside `placebo`. */
  placebo_filtered?: LibraryPlacebo | null;
  /** The point as an automation that can be saved; null where its plan or batch could not be read. */
  automation: Record<string, unknown> | null;
  /** Why the point cannot be declared; null where it can. */
  why_not: string | null;
}

export interface LibrarySource {
  url?: string;
  title?: string;
  passage?: string;
}

/** How an adapted copy differs from the scout candidate it was made from. */
export interface LibraryAdapted {
  from: string;
  change: "monthly" | "daily";
  /** The change in words, "adapted: monthly expiries only". */
  words: string;
}

export interface LibraryResult {
  name: string;
  symbol: string;
  licensed: boolean;
  generated_at: string | null;
  /** What fixed its window: the module's last twelve months, the earliest start a store kept current
   * covers, or a person's own days. */
  window_rule?: "suggested" | "store_span" | "by_hand";
  /** A re-screen only: the first result of this candidate, its window and the days it replayed. */
  earlier?: {
    name: string;
    window: { first: string; design_last: string; split: string; last: string };
    replayed: { first: string | null; last: string | null };
  } | null;
  candidate: {
    id: string;
    name: string;
    title: string;
    mechanism: string | null;
    sources: LibrarySource[] | null;
    /** Set on an adapted copy (`c4a1`): the scout candidate it was made from and its one named change. */
    adapted?: LibraryAdapted | null;
  };
  /** Whether the entry waits on a signal; null where its plan could not be read. */
  signal: boolean | null;
  automations_refused: string | null;
  rows: LibraryRow[];
  /** The ids of the points declared already. */
  declared: string[];
  /** The register's item number of each declared point, by point id (#1772). */
  items?: Record<string, number>;
}

export interface LibraryBoard {
  results: LibraryResult[];
  /** Every try counted across the library. */
  library_trials: number;
  /** Every ranked point, best first. */
  ranking: { result: string; point: string; dsr: number }[];
  /** Results not shown while licensed results are withheld. */
  withheld: number;
}

/** One possible fix for a need our data does not cover (`backtest.library.fixes`): listed only, never started. */
export type LibraryFix =
  | {
      kind: "add_to_full_set";
      symbol: string;
      spends_vendor: true;
      /** The full set's own plan of the addition, when it could be asked: requests per part and sessions. */
      estimate?: { from: string; requests: Record<string, number>; cap_sessions: number; within_cap: boolean };
    }
  | { kind: "nearest_store"; source: string | null; first: string | null; last: string | null; why: string | null }
  | {
      kind: "monthly_candidate";
      source: string | null;
      first: string | null;
      through: string | null;
      /** Present when the store that holds the monthlies is licensed: a run on it is licensed too. */
      licensed?: true;
      why: string;
    }
  | { kind: "no_store"; why: string }
  | { kind: "none_known" };

/** A need our data does not cover, as the module's suggestion gave it, with its fixes. */
export interface LibraryUncoveredNeed {
  field: string;
  expiry: string | null;
  cadence: string | null;
  why: string | null;
  nearest: { source: string; first: string | null; last: string | null; why: string | null } | null;
  monthly: { source: string; first: string | null; through: string | null; licensed?: true } | null;
  fixes: LibraryFix[];
}

/** A candidate whose screen was refused because our data did not cover it, as it stands now. */
export interface LibraryUncovered {
  batch: string;
  candidate: string;
  /** The failed queue row. */
  task: number;
  failure: "open" | "dismissed";
  /** The screen script's state now; null when it could not be asked. Only `covered` is queued again. */
  state: "not_covered" | "covered" | "planned" | "screened" | "refused" | null;
  title?: string | null;
  symbol?: string;
  window?: string[];
  why?: string;
  needs?: LibraryUncoveredNeed[];
}

/** `GET /api/backtest/library/uncovered`: the review, read only. */
export interface LibraryUncoveredBoard {
  candidates: LibraryUncovered[];
  /** Batches the screen script could not be asked about. */
  errors: { batch: string; error: string }[];
}

/** A library result's name and one of its points, as the backtest package spells them: a scout
 * candidate's (`-c4`) or an adapted copy's (`-c4a1`), a re-screen's with `w` after either. */
export const LIBRARY_RESULT = /^library-\d{10}-c[1-9]\d*(a[1-9]\d*)?w?$/;
/** The most a mechanism typed on Declare may run to (#1772): a sentence or two. The orchestrator's
 * `declarerow.MECHANISM_MAX` holds the same number and checks the words. */
export const MECHANISM_MAX = 400;
export const LIBRARY_POINT = /^(base|[a-z_]+=(off|x?\d+(\.\d+)?))$/;

/** An arm's or an automation's name as the registry spells one: checked by shape, judged by the orchestrator. */
export const ARM_NAME = /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$/;

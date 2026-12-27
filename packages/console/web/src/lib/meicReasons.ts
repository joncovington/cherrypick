/** MEIC's refusals in words, for every tab that says why an arm did not enter. */

/** What MEIC records when it refuses an entry (`paper.evaluate_entry`), said plainly. */
const REASON: Record<string, string> = {
  outside_entry_window: "outside its entry times",
  late_entry_bias_wait: "waiting for its later start",
  half_day_no_entries: "half day, no entries",
  fomc_blackout: "Fed decision, no entries",
  daily_target_reached: "at its entry limit for the day",
  max_structures_per_day_reached: "at its entry limit for the day",
  max_concurrent_ics_reached: "at its limit of open condors",
  max_open_bp_reached: "at its buying power limit",
  entry_cadence_wait: "too soon after its last entry",
  entry_spacing_wait: "too soon after its last entry",
  sign_rule_conflict: "a strike it needs is held the other way",
  strike_overlap: "a strike it needs is already held",
  short_pair_occupied: "the same short strikes already held",
  credit_below_floor: "credit below the floor",
  credit_below_fee_adjusted_floor: "credit below the floor after fees",
  over_target_credit_below_floor: "credit too low past its daily target",
  non_positive_credit: "no credit to collect",
  call_delta_exceeds_ceiling: "call delta too high",
  call_otm_below_floor: "call too close to the index",
  put_otm_below_floor: "put too close to the index",
  triple_witching_no_new_entries: "triple witching, no entries",
  no_candidate_cleared_all_gates: "no candidate cleared every gate",
  no_fill: "cleared every rule, did not fill",
  dry_run: "dry run, no order sent",
};
export const reasonWords = (key: string) => REASON[key] ?? key.replace(/_/g, " ");

/** The same in the two or three words a table's cell has room for. */
const SHORT: Record<string, string> = {
  outside_entry_window: "outside its times",
  late_entry_bias_wait: "starts later",
  half_day_no_entries: "half day",
  fomc_blackout: "Fed decision",
  triple_witching_no_new_entries: "triple witching",
  max_concurrent_ics_reached: "at its limit",
  max_open_bp_reached: "no buying power",
  sign_rule_conflict: "strike held",
  strike_overlap: "strike held",
  short_pair_occupied: "strikes held",
  credit_below_floor: "credit too low",
  credit_below_fee_adjusted_floor: "credit too low",
  over_target_credit_below_floor: "credit too low",
  non_positive_credit: "no credit",
  call_delta_exceeds_ceiling: "delta too high",
  call_otm_below_floor: "call too close",
  put_otm_below_floor: "put too close",
  no_candidate_cleared_all_gates: "no candidate",
};
export const reasonShort = (key: string) => SHORT[key] ?? reasonWords(key);

# 135. SOXL alone, the share ladder with a trend check, a time stop, levels by range and a core holding, against holding the fund: a retest of items 27 and 129

*Source: the user, 2026-12-12, after item 129's report: "remove TQQQ, then test with your suggested
variants". The owner's calls of the same day: SOXL rebuilt from its 1x fund on daily bars from its
first session, judged under the suite's split (design to 2019, holdout from 2020); item 27's trend
check and time stop kept and named as retests; the core holding at half the budget; the levels at one
20-session average true range. Declared 2026-12-12, before any bar is read for it.*

- **Question:** does any of four changes to the daily share ladder on SOXL alone earn more on its
  budget than bills and than the same budget held in SOXL, in the design years and then in the
  holdout?
- **Where the edge would live:** **buying a leveraged fund's sharp falls and selling each lot on a small
  rebound, with the losses that sank the plain ladder taken out.** Item 129's report showed the ladder
  short of holding in rising years and filling every slot on the way down in a falling one. Each arm
  attacks one of those: no new lot in a downtrend (`trend`), no lot held past four months
  (`time-120`), levels that widen as the fund's range widens (`atr`), and half the budget always held
  (`core-50`).
- **A retest, said out loud:** item 27 judged `trend` and `time-120` on daily bars across many funds
  and both failed (its `decay` passed); they are judged again here on SOXL alone and against holding,
  not against the base ladder. Item 129 judged the paper rules on TQQQ and SOXL at real quotes and
  every arm failed. Items 26 (fail), 28 (no verdict, the rebuild this study reads) and 95 (fail) are
  named beside them. `hypotheses --similar`, 2026-12-12: no rejected look-alike returned.
- **What was seen before declaring:** item 129's result and its report (2021 on, at real quotes, on
  both funds); items 26 to 28's Result paragraphs; item 28's validation of the rebuilt SOXL against the
  real fund. The variants were chosen after reading item 129's years, so 2021 on is not unseen: the
  verdict reads the design part first, and the holdout counts only after a design pass.
- **Rival explanations, each with its check:**
  - *Leverage and a rising market:* **Check:** the delta bar against `hold`, the same budget in SOXL.
  - *Five arms, one lucky:* **Check:** Holm at 0.05 across the arms on capital and delta.
  - *Chosen after looking:* **Check:** the design part (to 2019) holds no session item 129 read; the
    holdout is read only after a design pass.
  - *The rebuild is not the fund:* **Check:** item 28's validation (correlation and yearly difference
    against the real fund since 2010); the limits below.
- **The structure:** item 26's `once-3` on daily bars: one lot of $10,000 when the session's low
  reaches 7% under the previous close, filled at the open when it opens through the level, else at
  the level; sold at 4% over its fill, at the open when it opens through, else at the target; nothing
  bought in a session sells in it; at most 3 open lots; a slot freed in a session opens the next; one
  lot a session. Each side pays 0.05% of the fill.
- **Arms:** **judged:** `once-3` (the base, unchanged), `trend` (no new lot while SOXX's previous
  close is under its 200-session average, none until it has 200), `time-120` (a lot older than 120
  calendar days at a session's open sells at that open), `atr` (the level is the previous close less
  one 20-session average true range, none until it has 20) and `core-50` (half the budget held in
  SOXL at constant dollars, the other half `once-3` at half the lot size). **The baseline:** `hold`,
  the whole budget in SOXL at constant dollars, at no cost.
- **Rows:** one per arm per session, a quiet session a row at zero. `net` is the change in the arm's
  marked book that session (fills' cash and open lots at the close; for `core-50` plus half `hold`'s
  net); `bp` the budget, three lots; `days` the calendar days since the previous session; `rate` the
  3-month bill before the session (item 28's stored Treasury curves); `financed` the `hold` arm's net
  that session.
- **Window:** one run over every rebuilt session from SOXX's first bar (2001), cut at `2020-01-01`:
  the design part to 2019-12-31, the holdout from 2020 to the store's last session. Design starts where
  the history starts (the suite's split).
- **Pass-or-fail rule** (`RULE` in the script): the kit's capital, tail and delta bars, t bar 2, at
  least 1,000 rows in the design part and 500 in the holdout; the tail at 252 rows a year over 10,000
  resamples, seed 135; Holm at 0.05 across the arms on capital and delta before the holdout is read;
  a pass needs the design part and then the holdout.
- **Coverage floor:** not a chain store; a session the rebuild lacks is not a row.
- **Minimum detectable effect:** computed from the rows' own spread and reported beside the verdict
  under the results directory.
- **Name split (B9):** not applied: one fund.
- **Reported, never judged:** each arm's net per part (`report`) and the kit's `long_run`.
- **Robustness (B13):** the drop, gain, cap and size are item 26's; the 200 sessions and 120 days are
  item 27's; the core share and the range multiple are the owner's calls, with no neighbors judged.
- **Declared limits (B11):**
  - SOXL is rebuilt from SOXX's daily bars and total return (item 28's), not traded quotes; its open,
    high and low are the 1x fund's moved by three times, so an intraday path is not replayed.
  - Daily bars: one fill rule per session, no extended hours, no quote spread beyond the cost.
  - A lot open at the last session is marked at its close. Dividends are in the rebuild's total
    return; `hold` pays no cost.
  - One fund, a survivor of its sector's history.
- **Expected:** a fail on the delta bar for every ladder arm but perhaps `core-50`, which holds half
  of `hold` and so trails it by less.
- **Forward check:** a pass declares its paper arm's forward block before that arm trades.
- **Data:** item 28's `bars.db` under the home's research folder, read-only; nothing is fetched. The
  register, the Result and every result file stay under the home's data directory.
- **Decides:**
  - **A pass on an arm:** that change is proposed for the ladder's SOXL arm at a declared boundary,
    with its forward check.
  - **A fail or no verdict:** the ladder's SOXL rule stays as it is, not a tested edge; whether the
    live SOXL arm keeps running stays the user's call with this on record.

```register-row
{
  "title": "SOXL alone, the share ladder with a trend check, a time stop, levels by range and a core holding, against holding the fund: a retest of items 27 and 129",
  "legacy": false,
  "setup": "dip-buy",
  "side": "bullish",
  "structure": "shares",
  "window": "multi-day",
  "measure": "per arm per session on SOXL rebuilt from SOXX, the change in the arm's marked book on the whole budget, less the bill on it, and less the same budget held in SOXL",
  "expected": "a fail on the delta bar for every ladder arm, core-50 perhaps closest",
  "sample": "every rebuilt session from SOXX's first bar, cut at 2020-01-01; < 1,000 design rows or < 500 holdout rows = no verdict",
  "rule": "RULE: splits 2020-01-01; capital, tail and delta bars, t bar 2, min 1,000 design rows and 500 holdout rows; tail 252 rows a year, 10,000 resamples, seed 135; Holm at 0.05 on capital and delta",
  "mechanism": "a leveraged fund's sharp one-day falls revert within days, and with the downtrend, long-hold, fixed-spacing and idle-cash losses taken out the ladder could keep more of that rebound than holding the fund",
  "card": {
    "purpose": "Find out whether the share ladder on SOXL alone beats simply holding SOXL once its worst habits are changed.",
    "hypothesis": "One of a trend check, a time stop, levels spaced by the fund's range or a half-held core makes the SOXL ladder earn more than bills and than holding SOXL, before 2020 and after.",
    "hope": "At least one change beats holding SOXL after costs in the design years and holds up from 2020.",
    "if_pass": "The passing change is proposed for the ladder's SOXL arm at a declared boundary, with its forward check on paper.",
    "if_fail": "The ladder's SOXL rule stays as it is and is still not a tested edge; whether the live SOXL arm keeps running stays the user's call with this on record."
  },
  "rivals": [
    {"explanation": "leverage and a rising market carry any long rule", "check": "the delta bar against the same budget held in SOXL"},
    {"explanation": "five arms, one lucky", "check": "Holm at 0.05 across the arms"},
    {"explanation": "the variants were chosen after item 129's years", "check": "the design part ends 2019; the holdout is read only after a design pass"},
    {"explanation": "the rebuilt fund is not the fund", "check": "item 28's validation against the real SOXL since 2010"}
  ],
  "scripts": [
    "packages/backtest/scripts/soxl_ladder_variants_item135.py"
  ],
  "tests": [
    "packages/backtest/tests/test_soxl_ladder_variants_item135_script.py"
  ],
  "results": []
}
```

# 39. The contango module's own rule on real daily prices: the switch, a 9-day exit and a realised-volatility gate

*Source: the user, 2026-10-30. The rule: no module is retired without a backtest of its own rule. The
user approved keeping contango's paper running unchanged and declaring this backtest, with these two
variants. **Seen before declaring, said out loud.** `scripts/contango_replay.py` ran over SVXY and SHV
from 2018-03 to 2026-10 before the module was built (2026-10-05), and its aggregate table (CAGR,
maximum drawdown, switches, at 2 and at 10 bps a side, for `control`, `flipexit` and holding SVXY) is
in the module's CLAUDE.md. It was exploratory: the 0.97 and 1.0 thresholds were chosen having seen it,
it was never a declared test, it had no holdout (its span covers both windows below) and no stress
beyond the 10 bps line. So for `control`, `flipexit` and the SVXY baseline the holdout below is not
clean; the clean checks are paper (from 2026-10-06, untouched) and, for the two new arms, which have
never been run, the holdout. The same aggregate table is why the return floor below is a live
question for `control` at 10 bps rather than a formality. Also seen: the stored coverage (counts of
sessions and dates, no return or outcome). **No outcome of any arm below has been computed under this
declaration.***

- **Question:** does contango's own rule, holding SVXY while VIX/VIX3M is below 0.97 and SHV
  otherwise, earn a better risk-adjusted return than holding SVXY, once switching costs are paid? And
  does either of two declared changes to the exit do better than the rule as run?
- **Where the edge would live:** **premium, timed by a regime filter.** SVXY (-0.5x short VIX futures)
  earns the roll yield while the curve is in contango and gives it back, with interest, when the curve
  inverts. The gate claims to sidestep the inversions at the price of the quiet days it sits out. The
  edge is the *avoided loss*, not extra return, which is why the judgement is risk-adjusted. **What
  would falsify it:** the gate's Sharpe ratio is not above holding SVXY's, or it is only above in one
  crash, or the return it gives up exceeds 3 points a year. The 2026-10-05 notes are the prior: the gate
  bought drawdown, not return.
- **Look-alikes:** curve (the same signal on VXX call spreads; costs take about half the credit);
  the `/VXM` plan (`research/vxm-plan.md`, CFE settlements, awaiting the user's decisions, not built);
  item 26-27 (a leveraged-fund rule with a long-hold problem, the same family of funds).

#### The arms (four judged, Holm across them)

Rules are the module's own (`regime.target_state`, `replay.run`), not restated from memory; the script
imports them. A decision is a state, SVXY or SHV; `control` and the gates are stateless, `flipexit`
holds through the band.

| arm | holds SVXY when | otherwise |
|---|---|---|
| `control` | VIX/VIX3M < 0.97 | SHV |
| `flipexit` | VIX/VIX3M < 0.97 to enter; stays in until it reaches 1.0 | SHV |
| `vix9d-exit` | `control`'s test holds **and** VIX9D/VIX < 1.0 | SHV (both conditions must clear to re-enter) |
| `rv-gate` | `control`'s test holds **and** VIX > SPX's 10-session realised volatility | SHV |

- **Mechanisms, one each.** *`vix9d-exit`:* the 9-day index reacts to a shock before the 30-day one
  does; the front of the curve inverts first, so the exit can come a session or two earlier than the
  30-day ratio's. *`rv-gate`:* SVXY earns the variance premium (implied over realised). When
  realised volatility runs above implied, the premium is negative whatever the curve's shape.
- **Definitions that need a rule.** *Realised volatility:* the sample standard deviation of 10
  daily SPX log returns ending on the decision day's close, times the square root of 252, times 100,
  in volatility points beside VIX. Strict greater-than in the gate, no margin. *VIX9D/VIX:* both at
  the same close, strict less-than 1.0. The gates add no state: a day either clears them or not.
- **Not included, said out loud.** Other ratio thresholds (a search the sample cannot afford under a
  Holm of four); the `/VXM` plan (another instrument); leveraged short-volatility funds (borrow, and
  worse risk-adjusted in the 2026-10-05 notes); SVIX (-1x, replayed worse).

#### The baselines

- **`hold-svxy`:** SVXY bought on the first session and held, one side of cost. The comparison every
  arm is judged against.
- **`hold-shv`:** SHV held; reported, not judged. Excess return over the T-bill is measured against
  SHV's own total return, so an arm sitting in SHV earns an excess of zero by construction.

#### Measured

Daily, for each arm and baseline, in each window and half: the Sharpe ratio (mean daily return in
excess of SHV's, over its standard deviation, times the square root of 252), the CAGR, the maximum
drawdown, the Calmar ratio (CAGR over the absolute drawdown), the worst day and worst five-session
week, the share of sessions in SVXY, the number of switches, the **whipsaw count** (a switch followed
by the opposite switch within 5 sessions), and the costs paid as points a year. Each arm's difference
from `hold-svxy` is a paired daily series.

#### Fills and costs

- **The decision is approximated by the close.** The module reads the ratio at 15:50 and fills inside
  an 8-minute window; the replay reads the close's ratio and fills at the close, as
  `cherrypick.contango.replay` does. Reasons: the daily index files carry no 15:50 print, the
  stream cache has no history before 2026-10-05, and the module's own replay is the one the paper loop
  is validated against (`contango_replay.py --validate`). **What is lost:** the close can sit on
  the other side of a threshold from 15:50's reading, and it uses ten minutes of information the module
  did not have. Two handlings: the **lag clause** below (the prior close's ratio, same-day close
  fill, which uses less information than the module had), and the validation's per-session decision
  agreement on the paper days, reported.
- **Costs:** 10 bps of NAV a side, two sides per switch, and one side to open. Judged at 10 bps;
  reported at 2 bps (the module's slippage floor). The two funds trade at a few basis points in the
  sizes this suite runs, so 10 bps is a stress, not an estimate.
- **Returns:** SVXY from the store's raw bars, split-adjusted; SHV total return with its
  distributions credited on the ex-date (the technicals store's `dividends`, as the module credits
  them). A session missing any input for an arm is skipped and counted, never filled with a zero.

#### Data

All on disk, nothing licensed, nothing fetched. Results and any derived series stay under
`~/.cherrypick/data/research/item39/`; this plan records the verdict without figures.

- **Prices:** SVXY and SHV daily bars from the technicals store (`history.db`), through
  `pmcc_shield_replay.closes(total_return=True)`, the reader `contango_replay.py` uses.
- **Indexes:** VIX, VIX3M, VIX9D and SPX daily closes from the exchange's public files in
  `~/.cherrypick/data/market-files/`.
- **Coverage, counted 2026-10-30 (no returns):**
  - SVXY has bars from 2011-10-04 to 2026-10-29 and **one split, 2024-04-11, 2 for 1** (a forward
    split, which the adjustment carries). No dividends. The 2018-02-27 change from -1x to -0.5x is a
    change of objective, not a split, so the store has no marker for it: **the start is 2018-03-01**.
  - SHV has bars from 2011-01-03 and 184 recorded distributions to 2026-10-01.
  - VIX has 2018-03 onward complete. VIX3M starts 2009-09 and has no gap in either window. VIX9D
    starts 2011-01-04. SPX is complete through 2026-10-16.
  - **VIX9D and SPX stop at 2026-10-16**, nine sessions short of VIX and VIX3M. They are refreshed
    before the study runs; if they are not, the two arms that need them end at 2026-10-16 and the
    report says so. `control` and `flipexit` need only VIX and VIX3M.
  - 2020-02-17 (Presidents' Day) is a row in the SVXY store but in none of the index files. It is
    skipped and counted as a non-session; seven session dates differ between the SVXY and SHV
    stores in all, listed by the plan step and skipped the same way.
  - Session counts, 2018-03-01 on: design 1,216; first half 586, second half 630; holdout 960 to
    2026-10-29, the last stored session (today's bar is not yet in the store).
  - **More than 1% of a window's sessions missing an input for an arm is no verdict for that arm.**

#### Windows and the pass rule

- **Design:** 2018-03-01 to 2022-12-30 (1,216 sessions), split at 2020-07-01 into 2018-03 to
  2020-06 (the 2018 fourth-quarter fall and the 2020 crash) and 2020-07 to 2022 (the recovery and
  the 2022 bear). **Holdout:** 2023-01-03 to the last stored session (2026-10-29 at drafting), read
  once, run after the design. **Paper** from 2026-10-06 is the untouched later check, read with
  `contango_replay.py --validate` and the console's `tracking`; it has no say in the verdict.
  The 2020-07-01 split is the only date that puts a different volatility event in each half; the
  crash sits in the first, the 2022 rise in rates in the second.
- **Pass rule, per arm, all at 10 bps a side, in the design window against `hold-svxy`:**
  1. **Sharpe:** the arm's Sharpe ratio above `hold-svxy`'s, with the one-sided 95% lower bound of
     the difference above zero from a stationary bootstrap of paired daily returns (mean block 20
     sessions, 20,000 resamples, seed 39, the difference in Sharpe ratios recomputed on each
     resample). The arm's p-value is the share of resamples with a difference at or below zero;
     **Holm at 0.05 across the four arms.**
  2. **Drawdown:** a smaller maximum drawdown than `hold-svxy`'s.
  3. **Return floor:** CAGR no more than 3 points a year below `hold-svxy`'s. A non-inferiority
     floor: item 27's margin was 2 points for a rule that changed an exit; this rule gives up
     exposure by design and the seen aggregates had it giving up several, so 3 is the declared
     price of the drawdown, and it is set here, before any run.
  4. **Both halves:** in each half separately, the Sharpe difference above zero and a drawdown no
     deeper than `hold-svxy`'s.
  5. **Not one crash:** with 2020-02-19 to 2020-04-30 removed from every series (sessions dropped,
     the rest joined), the Sharpe difference still above zero.
  6. **Not the close:** with the ratio (and the 9-day and realised-volatility inputs) lagged one
     session and the fill still at the same-day close, the Sharpe difference still above zero.
- **Then the holdout, read once, for the arms that pass the design, at 10 bps:** the arm's Sharpe
  above `hold-svxy`'s and the return floor met (CAGR no more than 3 points below). A holdout cannot
  overturn a design fail.
- **If more than one arm passes,** the one with the higher design Sharpe difference becomes the base
  candidate; the others are reported.
- **Minimum detectable effect (B12), an assumption, not an outcome.** Taking SVXY's volatility as
  roughly 45 to 50% a year, an arm that is in SVXY about two thirds of the time (correlation with
  holding about 0.8), and 1,216 daily sessions, the standard error of the Sharpe difference is of
  the order of 0.3, and clearing a Holm-of-four one-sided bound needs a difference of roughly
  0.6 to 0.7. Volatility shocks cluster, and the design window holds about three independent ones
  (2018 fourth quarter, 2020, 2022), so the effective sample is smaller than the session count and
  the bootstrap's block of 20 only partly allows for it. **A Sharpe difference under about 0.5 cannot
  be told from zero here, so a fail reads "no edge of detectable size", not "no edge".** Drawdown
  and the return floor are descriptive: a gate can pass them and fail the Sharpe clause for want of
  power, and the report says which.

#### Rival explanations, each with its check

- **One crash decides (2020-03).** The not-one-crash clause above, the per-year table, and the
  worst-day and worst-week columns with and without the window. A gate that works only in 2020 is
  not a rule.
- **Costs.** Judged at 10 bps, reported at 2; switches, whipsaw count and costs as points a year
  beside every figure. `flipexit` switches about half as often as `control`; `vix9d-exit` and
  `rv-gate` add switches, so they are expected to pay more, and the count shows it.
- **The ratio read at the close against at 15:50.** The lag clause, and the paper-days decision
  agreement from `--validate`, reported. A rule that flips on a one-session lag was reading the
  close's noise.
- **One regime.** Two design halves with different events, the holdout's own run, and per-year
  tables. The holdout is a low-volatility stretch for most of its length; a gate that sits in SVXY
  almost always has little to show there, so a holdout in which the arm is out of SVXY for under
  5% of sessions is reported as uninformative about the gate rather than as a pass.
- **The fund, not the rule.** SVXY is a fund, not the futures: the roll, rebalancing and fees are
  inside its price; the fund's own history is what an account holds, so it is the right test, and
  it is a single fund (a declared limit).
- **Tuning.** The 0.97 and 1.0 thresholds were seen (above). The two new arms add one test each at
  fixed values (1.0, 10 sessions) and no grid; the thresholds of `control` and `flipexit` were chosen
  with the data in sight, which the report states beside their results.

#### Guards, each shown to fail

Before an arm is read, each broken on purpose to see the check fail:
- **Reproduction:** `control` and `flipexit` from the script equal `contango_replay.py` and
  `replay.run` NAV for NAV on the same inputs. Broken by moving a threshold to 0.98.
- **Accounting:** each NAV is the product of the held fund's daily returns less costs, to 1e-9; the
  cost column equals switches times two sides. Broken by dropping a side of cost.
- **No look-ahead:** the ratio, the VIX9D/VIX ratio and the realised volatility on day t use closes
  through day t only. Broken by shifting the inputs back one day: the result must change.
- **Split:** SVXY's return across 2024-04-11 is an ordinary day's, not a halving. Broken by using
  the raw closes.
- **Coverage:** a session missing an input is counted and skipped, never a zero return. Broken by
  deleting a VIX3M row.

#### Declared limits (B11)

Daily closes, not the 15:50 print; the decision and fill both at the close, which uses ten minutes of
information the module did not have (the lag clause bounds it); one fund (SVXY) and one cash fund
(SHV); costs a flat fraction of NAV, no spread or size effects; whole shares ignored; taxes ignored;
the rules judged here are the module's, at thresholds seen before; four arms and about three
independent volatility shocks in the design window, so low power (see the MDE); `hold-svxy` is the
only judged baseline, and SHV is reported.

#### Data and the run

A script, `scripts/contango_item39.py`, importing `contango_replay.py`'s readers and the module's
`regime` and `replay` for `control` and `flipexit`, and run as `item39/plan` (the coverage counts and
the listed skipped dates, no returns) and `item39/study` (queue rows, supervisor-run). It writes
`~/.cherrypick/data/research/item39/results.json`. The plan step runs first and must report the
VIX9D and SPX refresh done.

- **Settled with the build, before the first read (2026-10-30, `scripts/contango_item39.py`):**
  - The design window holds 1,215 sessions, not 1,216: the count above included a store row on a
    day that was not a session (2020-02-17), which is skipped.
  - The VIX files carry rows on some exchange holidays, so the realised-volatility window and the lag
    run read SPX's own dates as the calendar; an SVXY session absent from SPX counts as missing for
    those two runs.
  - The crash-removed reading drops that window's daily returns from each full run and joins the
    rest; it does not re-run the switching path. The lag run lags the final daily signal one session
    (the same as lagging each input), with the fill at the same close.
  - Each arm is paired with holding SVXY over the arm's own usable sessions. The first day's return is
    the opening side of the cost. The halves are slices of the one design run. Holding SHV has no
    Sharpe, its excess being zero by construction.
  - If any declared guard fails, every arm reads no verdict and none is read. VIX9D and SPX were
    refreshed from the exchange's public files to 2026-10-30 before the run.

#### Decides

- **A pass:** the passing arm (the higher design Sharpe difference if two) becomes contango's base
  in paper at a declared boundary: a measurement-affecting change (which arms exist), batched, with a
  `measurement_breaks` row. `control` and `flipexit` passing keeps the module as it is, with that arm
  named the base.
- **A fail or no verdict:** the evidence the retirement rule needs, with the minimum-detectable-effect
  note beside it. Paper keeps running unchanged. Retiring the module, or either arm, stays the
  user's decision.

#### Not worth revisiting

| Idea | Why not | Evidence |
|---|---|---|
| Other ratio thresholds (0.90, 0.95, 1.05) | A search the sample cannot afford under a Holm of four | This item |
| A `/VXM` arm | Another instrument; the plan awaits the user's decisions | `research/vxm-plan.md` |
| Leveraged short-volatility funds | Hard to borrow, worse risk-adjusted | 2026-10-05 notes |

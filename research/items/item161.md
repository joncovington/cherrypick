# 161. Contango's rule at real fund quotes: the prior close's ratio filled at 15:50, from 2021

*Source: the owner's calls of 2026-12-09 on #2001, for the re-run of item 39 on the stock tier's
minute quotes. Declared here before any of it is run.*

**A retest, said out loud.** Item 39 judged these four arms on daily closes from 2018-03 and failed:
no gate beat holding SVXY. Its 2023-onward holdout was never read because the design failed; this
read covers those sessions, so that holdout is spent here. The 0.97 and 1.0 thresholds were chosen
in 2026-10 with the daily replay in sight (item 39 says so), and `contango_replay.py` covered this
whole window. The contango module was retired on 2026-11-21. What is new: the fill and its cost are
real (the module's own 15:50 window at stored quotes, half the quoted spread each side), and the
signal reads only what was known before the window.

**Look-alikes.** Item 39 (failed); curve (the same signal on VXX call spreads, retired); items 26 and
27 (a leveraged-fund rule).

- **Question:** does contango's rule, holding SVXY while VIX/VIX3M is below 0.97 and SHV otherwise,
  earn more on its capital than the bill and more than holding SVXY on the same capital, once it pays
  the quoted spread? And does either declared change to its exit do so?
- **Where the edge would live:** **premium, timed by a regime filter**, as item 39: SVXY earns the
  roll while the curve is in contango and gives it back when it inverts; the gate claims to sit out
  the inversions.
- **The arms**, one run, rules imported from `cherrypick.contango` (`regime.target_state`,
  `clock.decision_window`):
  - **`control`:** SVXY while the ratio is below 0.97, SHV at or above. The kit's baseline arm (the
    one whose losing years are the hard ones), and judged like the others.
  - **`flipexit`:** in below 0.97, out at 1.0 or above, holding through the band.
  - **`vix9d-exit`:** `control` and VIX9D/VIX below 1.0, else SHV.
  - **`rv-gate`:** `control` and VIX above SPX's 10-session realised volatility (sample standard
    deviation of 10 daily log returns, times the square root of 252, times 100), else SHV.
- **The signal:** the PRIOR session's closes in the exchange's public daily files. No store holds
  VIX3M by the minute before 2026-08, so the 15:50 reading cannot be replayed; the prior close is
  what was known by 15:50.
- **The fill:** at the first minute inside the module's window (ten minutes before the close, eight
  minutes long) where both funds hold a usable quote. A switch sells at the bid and buys at the ask;
  the book is marked at the held fund's bid. No other cost. A half day takes no switch. A session
  with no signal or no such minute holds what it held and is counted skipped.
- **Prices:** the stock minute store's SVXY and SHV quotes, split adjusted through the committed
  calendar (SVXY's 2024-04-11 split carries); SHV's distributions from the technicals store, credited
  on the ex-date and reinvested at that session's mark. Fractional shares; taxes ignored.
- **The observation:** one row per arm per session: the change in the book's mark, on the book at
  the previous mark, the 3-month bill on it, and holding SVXY over the same session on the same
  capital as the financed side.
- **Window, one read:** every session both funds are stored complete, from 2021-01-04 to the last
  stored when the study runs. The kit's yearly rule, declared 2026-12-15: the history is every
  session before it, and the sessions from it on are the forward check (120 sessions).
- **The bars** (`RULE` in the script), per arm:
  - **capital:** the mean net over the bill on the book at a one-sided t of 2 or more.
  - **delta:** the mean net less holding SVXY on the same capital at a one-sided t of 2 or more.
    This is the comparison item 39 judged by Sharpe ratio with a 3-point return floor; the kit's
    delta bar asks more: beat holding SVXY in mean return, not only per unit of risk.
  - **tail:** the 99th-percentile one-year drawdown of a bootstrap of the sessions (10,000 resamples,
    seed 161) under two years of mean return.
  - **years:** beat bills in a majority of counted years (100 sessions or more) and in at least half
    of the years `control` lost.
  - Holm at 0.05 across the four arms on capital and delta. Fewer than 100 sessions is no verdict.
- **Coverage floor:** an arm with more than 5% of sessions skipped is no verdict. The public VIX9D
  and SPX files stop at 2026-10-30, so `vix9d-exit` and `rv-gate` skip the sessions after it (under
  2% of the window, counted 2026-12-15, no return read) unless the files are refreshed first.
- **Minimum detectable effect:** about 1,490 sessions; the run's own spread decides the smallest
  effect, reported beside the verdict.
- **Name split:** does not apply. One fund pair.
- **Reported, never judged:**
  - holding SVXY's own book;
  - the same arms on the session's OWN close ratio, filled at the first usable minute at or after
    16:15 (the exchange's close), the information the old close-to-close replay used;
  - per arm: switches, whipsaws (a switch undone within 5 sessions), share of sessions in SVXY,
    spread paid, deepest drawdown and sessions skipped.
- **Rival explanations, each with its check:**
  - *The close read the future:* the judged signal is the prior session's; the same-day reading is
    reported beside it, never judged.
  - *Costs:* the spread is paid at every switch; switches and whipsaws are reported.
  - *One crash decides:* the year bar and the tail bar; 2022 is the window's one long inversion.
  - *Tuning:* the thresholds were seen before item 39; no new value is tried here.
- **Declared limits:** daily signal, not the 15:50 print; one fund pair; the window starts in 2021
  (the store's first session), so the 2018 and 2020 shocks are not in it; the module is retired, so
  a pass is read against a module that no longer runs.
- **Decides:** a pass names the arm worth reviving as an automation in paper, at a declared boundary
  and the owner's call. A fail closes contango's rule on real quotes, and the retirement stands.

```register-row
{
  "title": "Contango's rule at real fund quotes: the prior close's ratio filled at 15:50, from 2021",
  "legacy": false,
  "setup": "contango-own-rule",
  "side": "bullish",
  "structure": "shares",
  "window": "daily",
  "measure": "per session: the change in the book's mark on the book, against the bill and against holding SVXY on the same capital",
  "expected": "fail: item 39 found the gate gives up more than it saves, and real spreads add cost",
  "sample": "every session SVXY and SHV are stored complete from 2021-01-04, one row per arm per session",
  "rule": "the kit's capital, delta and tail bars at t 2.0 with Holm across four arms, the yearly rule with control as baseline, min 100 sessions, coverage 5%",
  "mechanism": "SVXY earns the futures roll in contango and gives it back when the curve inverts; the gate sits out the inversions",
  "card": {
    "purpose": "Re-read contango's rule with the real fill: the prior close's signal, filled in the module's 15:50 window at quoted prices.",
    "hypothesis": "One of the four arms earns more than the bill and more than holding SVXY on the same capital after paying the spread.",
    "hope": "A gate that sits out the inversions without paying away the carry in switches.",
    "if_pass": "The passing arm is proposed as a paper automation at a declared boundary, the owner's call.",
    "if_fail": "Contango's rule is closed on real quotes and the module's retirement stands."
  },
  "rivals": [
    {
      "explanation": "The close-to-close replay used the close it traded at.",
      "check": "The judged signal is the prior session's; the same-day reading filled after 16:15 is reported beside it."
    },
    {
      "explanation": "Switching costs eat the carry.",
      "check": "Every switch pays the quoted spread; switches, whipsaws and spread paid are reported per arm."
    },
    {
      "explanation": "One inversion decides.",
      "check": "The year bar and the tail bar."
    }
  ],
  "scripts": [
    "packages/backtest/scripts/contango_quotes_item161.py"
  ],
  "tests": [
    "packages/backtest/tests/test_contango_quotes_item161_script.py"
  ],
  "results": []
}
```

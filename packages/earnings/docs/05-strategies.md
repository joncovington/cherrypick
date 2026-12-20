# Strategy Guide

> _Part of the **cherrypick-earnings** package — [suite](../../../README.md) · [package README](../README.md) · [docs index](./README.md)._

Structure, entry gates, and exit rules for all seven strategies. Every strategy is
**defined-risk** — max loss is known at entry. Undefined-risk/naked strategies were deliberately
excluded: a naked short on a single-name earnings gap can blow out arbitrarily during the
unmonitored overnight hold this system is built around.

Two shared facts apply to every strategy below, so they aren't repeated seven times:

- **Exit mechanics share one shape** — positions are **managed**, not force-closed
  the morning after entry (see [measurement boundaries](./measurement-boundaries.md)). Each
  strategy owns its own profit target and stop, listed below; on top of those sit the rules that need
  more than one tick to see — the PEAD gate (a winner may carry, a loser closes the first morning),
  a three-session cap on the four overnight structures, a pin guard on expiration day, and the 15:20
  expiry close on any leg's expiration day. Nothing but those last two acts on the entry session
  (`entry_session`). `expected_move_butterfly` is exempt from the PEAD gate and the
  session cap. Marks are taken every minute but never acted on before 09:40, since opening spreads can exceed the edge being
  managed. See [Exit Strategy Guide](./10-exits.md) for the formulas, the execution gates, and which
  thresholds are research-backed rather than house rules.
- **"Expected move" is the report's move** (from 2026-11-06, a measurement boundary): event variance read from the front and back ATM IVs, in the units of the old 0.85 x front
  straddle, falling back to that straddle when the inputs or the split are invalid. The floor gates,
  the iron condor's and credit spread's short strikes, and the expected-move butterfly's body and
  wings all use it, and each row records which method produced it. Definition, worked example and
  fallback reasons: [Screening Criteria](./screening-criteria.md), gate 6.
- **Every strategy shares the same liquidity/quality gates** (price floor, bid-ask spread,
  market cap, option volume, open interest, IV/RV ratio, winrate) with its own threshold values
  — see [Screening Criteria](./screening-criteria.md) for the full shared-gate reference and
  [Configuration Guide](./03-configuration.md) for every strategy's actual current numbers.

---

## Strategy Overview Matrix

| # | Strategy | Structure | Entry | Best For |
|---|----------|-----------|-------|----------|
| 1 | `iron_fly` | Short ATM straddle + long OTM wings | Credit | Medium IV, balanced risk/reward |
| 2 | `iron_condor` | Short strangle at expected-move boundaries + wings | Credit | Wide expected range, directional-neutral |
| 3 | `directional_credit_spread` | Single-sided vertical credit spread (side by skew) | Credit | Directional bias / IV skew |
| 4 | `broken_wing_butterfly` | Body-anchored butterfly, asymmetric wings (skew) | Credit | Asymmetric expected moves |
| 5 | `atm_calendar` | Short front-month ATM call + long back-month same strike | Debit | Low IV, term-structure edge |
| 6 | `double_calendar` | ATM-ish calendar on both call and put side | Debit | Low IV, symmetric term structure |
| 7 | `expected_move_butterfly` | 1-2-1 fly, body at spot +/- EM, side by skew (paper only) | Debit | Measuring a directional fly's real fills |

---

## 1. Iron Fly

**Structure:** Sell the ATM call and put (a short straddle), buy protective OTM wings on both
sides. Wing width is picked from IV/RV-banded multiples of the credit received
(`wing_width_multiple_low/mid/high`, default 2.5×/3.0×/3.5×, scaled to this candidate's own
IV/RV ratio — richer IV/RV earns a wider, more protective wing).
The order builder refuses a malformed structure rather than sending it: each wing must sit strictly
beyond its short strike (a sparse strike grid can otherwise put one at or inside it), and the net
credit must be positive. The refusal is recorded as an `order_build_failed` drop at the execution
stage. Iron condor builds under the same two checks.

**Entry gate:** negative term structure (front IV meaningfully above back IV,
`min_term_structure`), expected move above a dollar floor, ATM delta sanity check
(`max_atm_delta_abs`), plus the shared IV/RV/winrate/liquidity gates.

**Exit:** `evaluate_credit_spread_exit()` — **25%** of credit as the profit target, 1.5× credit as
the stop. The 25% is research-backed and deliberately tighter than a condor's 50%: a fly's max-profit
zone is a point, not a band.

```
Sell 150 call / Buy 158 call
Sell 150 put / Buy 142 put
Entry credit: $0.80/spread
Profit target: $0.20  (25%)
Stop loss: $1.20       (1.5x)
Max loss: wing width - credit = $8.00 - $0.80 = $7.20
```

Most common strategy in this system's day-to-day scans — a straightforward, symmetric
IV-crush play. See [Screening Criteria](./screening-criteria.md) for the exact hard-filter
numbers, since `iron_fly` is that doc's reference implementation.

---

## 2. Iron Condor

**Structure:** Same credit-spread-plus-wings shape as `iron_fly`, but the short strikes sit at
the expected-move boundary (price ± expected move) instead of ATM — a short strangle, not a
short straddle. Wider profit zone, lower credit, a genuinely different historical win-rate
profile than `iron_fly`, not just a config variant of it.

**Entry gate:** expected move above a percentage floor (`min_expected_move_pct`), negative term
structure, plus the shared gates.

**Exit:** same `evaluate_credit_spread_exit()` shape as `iron_fly`, but it keeps the **50%** target
the fly gives up — a condor profits across a band rather than at a point. 1.5× credit stop. A breached
short side closes the whole position; no rolling once the event has resolved. The exit arm
(`exit:protect-breakeven:iron_condor`) holds the same entries with one exit more, protect-breakeven
([10-exits.md](10-exits.md)).

```
Stock at 100, expected move $3.00 (3%)
Sell 103 call / Buy 105 call — $0.30 credit
Sell 97 put / Buy 95 put — $0.30 credit
Entry credit: $0.60, max loss $5.00 - $0.60 = $4.40
Profit zone: roughly 97 to 103 — wider than iron_fly's ATM-centered zone
```

---

## 3. Directional Credit Spread

**Structure:** A single-sided vertical credit spread — sell a put spread if bullish, a call
spread if bearish. Side is picked by a 25-delta risk reversal (`scanner.select_side()`, the same
skew calculation `broken_wing_butterfly` reuse): sell whichever side (calls or
puts) is carrying richer IV.

**What makes this genuinely directional, not just half an iron condor:** the short strike isn't
placed directly at the expected-move boundary the way `iron_condor`'s is. Instead, the strike is
chosen so that *breakeven* (short strike net of the credit received) lands at that boundary —
the strike itself sits further OTM, with the credit providing the rest of the cushion. That
means evaluating multiple candidate strikes at order-build time rather than a single formula
lookup.

**Entry gate:** skew magnitude floor (`min_skew_abs`), expected move floor, negative term
structure, plus the shared gates.

**Exit:** same `evaluate_credit_spread_exit()` shape — 50% profit target, **2.0×** credit stop.
Both are **house rules**: no published backtest of stop multiples for an overnight earnings vertical
was found, so this is the generic credit-spread convention carried over. Post-event this is a pure
directional position with no vol edge left, which is why the PEAD gate matters more here than the
threshold does.

```
Tech stock, calls richer than puts (bearish skew signal)
Sell 155 call / Buy 160 call
Net credit: $0.40, max loss $5.00 - $0.40 = $4.60, breakeven near 155.40
```

---

## 4. Broken Wing Butterfly

**Structure:** Body-anchored, no ATM leg — two short contracts at the expected-move strike
(side picked by the same 25-delta risk reversal as `directional_credit_spread`), protected by a
narrow long wing toward current price and a wide long wing away from it. The near wing scales
off the body leg's own premium via IV/RV-banded multiples (`wing_width_multiple_low/mid/high`,
default 1.0×/1.25×/1.5× — deliberately smaller than `iron_fly`'s bands, since this prices a
single leg, not a straddle); the far wing is `wide_wing_multiple` (default 2.5×) times the near
wing.

**A hard rule at order-build time:** `get_order` rejects any candidate that doesn't price out to
a net credit or breakeven. If the real premiums at these wing widths land as a net debit, the
position didn't buy back enough premium to finance itself, and it's skipped rather than entered
as a smaller-debit butterfly.

**Entry gate:** skew magnitude floor, expected move floor, negative term structure not required
(unlike the credit spreads above — this strategy doesn't gate on term structure), plus the
shared gates.

**Exit:** a per-leg delta stop first (`leg_stop_delta_abs`, default **0.60**), then
`evaluate_credit_spread_exit()` — the same function the credit strategies use, not the debit one.
25% profit target, stop at **2.0× credit**. Both are **house rules**: no management study for
earnings BWBs was found. Layered on top, like every strategy: the PEAD
gate, the three-session cap, and the pin guard — see [Exit Strategy Guide](./10-exits.md).

```
Earnings expected to move down (put side richer)
Body: sell 2x 150 put (expected-move strike)
Near wing: buy 1x 148 put (narrow, toward spot)
Far wing: buy 1x 145 put (wide, away from spot)
```

---

## 5. ATM Calendar

**Retired from `strat_test`** (`STRAT_TEST_RETIRED`, from 2026-10-15): still registered, but no longer
screened, it opens nothing in the forced-sampling books.

**Structure:** Sell a front-month ATM call, buy the same strike in a later monthly expiration.
Always the call side — literature treats call and put ATM calendars as performing virtually
identically, so this is a config-fixed choice, not a computed one. Always closes as a single
2-leg unit (`legs_json`, never `trade_legs`).

**Entry gate:** negative term structure (the core signal — front IV must be inflated relative to
back), `back_month_min_days_after` (back-month must land a documented distance past the front),
plus the shared gates. No expected-move-boundary filter — this is a pure ATM term-structure
play, not targeting where the stock lands.

**Exit:** `evaluate_debit_spread_exit()` at 15% of debit / 50% of debit target/stop (aligned with the
double calendar's), plus a hard time-stop
(`exit_days_before_front_expiration`, default 5 days) — once the front leg is within 5 days of
expiring, gamma risk on the short ATM option overwhelms any remaining theta benefit.

```
Sell front-month 150 call ($0.40) / Buy back-month 150 call ($0.70)
Entry debit: $0.30
Profit target: 15% → close once the spread is worth ~$0.345 (a $0.045 gain)
```

---

## 6. Double Calendar

**Retired from `strat_test`** (`STRAT_TEST_RETIRED`, from 2026-10-15): still registered, but no longer
screened, it opens nothing in the forced-sampling books.

**Structure:** An ATM calendar run on both the call and put side simultaneously — sell
front-month calls and puts at the expected-move boundaries, buy the same two strikes in a later
monthly expiration. The only strategy whose two sides can close independently (`trade_legs`
persistence, not just `legs_json`), managed by the intraday `evaluate_position()` check.

**Entry gate:** stricter liquidity/volume floors than every other strategy — execution cost
matters more across two expirations, and a tail-risk surprise hurts a debit trade worse than a
width-defined credit strategy's max loss. Also gates on `max_realized_move_dispersion_pct` (how
consistent the underlying's historical earnings moves have been), since this structure leans on
the expected-move assumption more than a single-expiration credit spread does.

**Exit:** the same 15% / 50% of debit target/stop and 5-day time-stop as `atm_calendar`, plus a per-side
delta stop (`leg_stop_delta_abs`, default 0.45) checked intraday — a side crossing this
threshold gets closed independently while the other side, likely still healthy, stays open.

```
Sell front 150 call ($0.40) + front 150 put ($0.40)
Buy back 150 call ($0.70) + back 150 put ($0.70)
Total entry debit: $0.60 (both calendars)
```

---

## 7. Expected-Move Butterfly

**Paper only, opening from 2026-10-14** (`strat_test_harness.STRAT_TEST_STARTS`). A 1-2-1 debit fly
with its body one expected move from spot: a **call** fly above on a bullish read, a **put** fly
below on a bearish one.

**Read the history first.** `scripts/emfly_history.py` priced it on 4,950 events 2020-2026
([expected-move-fly.md](./expected-move-fly.md)): fairly priced at mid, entry costs
16-18% of the debit, and a side call needs to be right 68-83% of the time to break even. The best
signal found is right about 53%. This book measures real fills against that; history does not
say it earns.

**Side:** `rr25 = (25-delta call IV - 25-delta put IV) / ATM IV`, read **contrarian** to the
published smirk studies, as history found it in 6 of 7 years. Below `rr25_put_rich_max` (-0.116),
a rich put wing, it buys the call fly. Above `rr25_call_rich_min` (-0.055) it buys the put fly.
Between them nothing opens (`direction_signal_neutral`). The cuts are the 2020-2023 terciles.

**Strikes:** the body is the listed strike nearest spot +/- `body_em_multiple` x EM (1.0). The
wings are the symmetric listed distance nearest `wing_em_multiple` x EM (0.85). A candidate with no
symmetric pair within 0.5-1.5x of that is refused; the wings are never snapped one at a time.

**Exit:** held to the 15:20 expiry close, or closed at the far touch once the fly is worth
`take_profit_width_frac` (0.5) of its width. No stop: the debit is the max loss. It is not in
`management.OVERNIGHT`, so neither the first-morning loser close nor the three-session cap applies.
In the study, closing on the reaction day lost the most of the six exit rules compared. The exit arm
(`exit:hold-3:expected_move_butterfly`) holds the same entries with one exit more, closing any fly still
open at the third session after entry ([10-exits.md](10-exits.md)).

**Never a symbol's single best.** Its criteria carry neither `term_structure` nor `skew_abs`, so
`compute_composite_score` is None and the agent's ranked path never offers it.

```
AAA, spot 96.31, EM 3.51, puts rich (rr25 below -0.116) -> bullish
Buy 1x 97 call / sell 2x 100 call / buy 1x 103 call, Oct 16, 0.51 debit
Max profit 2.49 at 100; breakevens 97.51 / 102.49; max loss the debit
```

---

## Strategy Selection at a Glance

There's no fixed lookup table mapping a market condition to a strategy — `rank_strategies.py`
evaluates all seven against every symbol and picks whichever scores highest among those that
clear their own screen. As a rough mental model of what tends to win under which conditions:

- **Rich IV/RV, negative term structure, no strong skew** → `iron_fly` or `iron_condor`
  (the choice between them is a scoring outcome, not a rule — see
  [Entry Conditions Framework](./04-entry-conditions.md))
- **Clear directional skew** → `directional_credit_spread` or `broken_wing_butterfly`
  (`expected_move_butterfly` is opened by the harness on its own skew read but never ranked as a
  symbol's best)
- **Low IV, clean term-structure edge, quiet historical moves** → `atm_calendar` or
  `double_calendar`

Every strategy here is defined-risk — max loss is always known at entry.

---

## Navigation

**← Previous:** [Entry Conditions Framework](./04-entry-conditions.md)
**Next →** [Earnings Scan Analysis](./06-scan-analysis.md)

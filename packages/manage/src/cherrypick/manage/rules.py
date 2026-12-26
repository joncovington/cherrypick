"""The management ruleset: the shipped default and the operator's overrides.

The default is the rule set digested from the vendor's education library on 2026-10-13 (credit
trades take profit at 50% of the credit, stop when the loss equals the credit, close at 21 DTE; debit
trades stop at -50% and take profit at +75%; never roll a loser; never hold a physically-settled
option into expiry). The evidence behind each number, and where outside research disagrees, is in
this package's README; each rule's `evidence` grades the kind of evidence behind it (EVIDENCE_GRADES),
and is what an evaluation reports beside the rule's verdict. A grade is a category, never a number: it
cannot be read as a probability, and it is the README's source column stated in one word.

Overrides live in ``~/.cherrypick/config/manage.json`` and are merged key by key over the default, so
a file holding one changed threshold keeps every other rule. A key the default does not have is
reported, never silently accepted: a misspelt threshold would otherwise leave the default in force
while the operator believes it changed.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from cherrypick.core import home as _home
from cherrypick.core import incomerules as _income

from cherrypick.manage import shapes as _shapes
from cherrypick.manage import tradeids as _tradeids

RULESET_NAME = "manage-2026-10"

DEFAULT_RULES: dict[str, Any] = {
    "ruleset": RULESET_NAME,
    # How an underlying's legs become trades (each trade is sized, stopped and closed as one):
    # "order_chain" follows the broker's order chains (the opening order and every roll), and takes the
    # chain's net cash as the basis -- falling back to "expiry_chain" for any leg the history cannot
    # explain; "expiry_chain" splits by expiry, keeping a diagonal's short with the long it is sold
    # against; "underlying" makes every underlying one trade. Both fallbacks price the open legs only.
    "trade_grouping": "order_chain",
    "risk": {
        "enabled": True,
        # Max loss budget per trade as a share of net liquidating value (the vendor's 2% rule).
        "max_risk_pct": 0.02,
        # A trade whose modelled remaining downside exceeds budget x this multiple is flagged.
        "oversize_multiple": 3.0,
        "oversize_action": "REVIEW",
        "evidence": "practice",
    },
    "credit": {
        "take_profit": {
            "enabled": True,
            "capture": 0.50,
            "evidence": "tested",
            # A shape's own target, in place of `capture` and `evidence` (shapes.py names the shapes).
            # One short strike of these is nearly always in the money, so they rarely keep half: the
            # tastylive strategy guide (2023) takes them off at 25%. Outside tests found 25% loses after
            # commissions on OTM credit trades; none tested these shapes, hence practice, not tested.
            "by_shape": {
                "short straddle": {"capture": 0.25, "evidence": "practice"},
                "iron butterfly": {"capture": 0.25, "evidence": "practice"},
                "big lizard": {"capture": 0.25, "evidence": "practice"},
                "reverse big lizard": {"capture": 0.25, "evidence": "practice"},
            },
        },
        "stop": {
            "enabled": True,
            # Stop when the loss reaches this multiple of the credit (1.0 = the spread costs 2x the credit).
            "loss_multiple_of_credit": 1.0,
            # Where that stop cannot fire (the credit exceeds what is left to lose), stop at this share of
            # the modelled max loss instead.
            "fallback_max_loss_fraction": 0.50,
            # 70 until 2026-10-20; lowered after a declared local study of strangle management on
            # licensed history (its plan and results stay under ~/.cherrypick, by the data licence).
            "evidence": "contested",
        },
        "time_exit": {
            "enabled": True,
            "dte": 21,
            "roll_if_profitable": True,
            # A trade whose nearest short was opened `dte` days or fewer before its expiry (read off the
            # order chain) was entered inside this exit, which then does not apply: it is managed by its
            # take profit, stop and the expiry close. The exit was tested on trades opened about 45 days
            # out; one opened inside it was only ever told to close on day one (user, 2026-11-06).
            "skip_if_entered_inside": True,
            "evidence": "tested",
        },
        # Thesis rule: a short strike is in the money and what is left to win, against what is left to
        # lose, is below the entry standard (1/3 of width = 0.5 reward per unit of risk).
        "breached": {"enabled": True, "min_reward_to_risk": 0.50, "evidence": "practice"},
        # Off by default (the rule set holds credit trades through earnings); on = close before it.
        "close_before_earnings": {"enabled": False, "evidence": "practice"},
    },
    "debit": {
        "stop": {"enabled": True, "loss_fraction": 0.50, "evidence": "practice"},
        "take_profit": {
            "enabled": True,
            "gain_fraction": 0.75,
            "evidence": "practice",
            # A shape's own target, in place of `gain_fraction` and `evidence`. A calendar trades only
            # the time value between its expiries and cannot run far either way, so the strategy guide
            # takes it off at 10-25% of the debit; a zebra starts with no time value and takes 25%.
            "by_shape": {
                "calendar": {"gain_fraction": 0.25, "evidence": "practice"},
                "call zebra": {"gain_fraction": 0.25, "evidence": "practice"},
                "put zebra": {"gain_fraction": 0.25, "evidence": "practice"},
            },
            # A diagonal (a PMCC among them) is worth about its width at the short's expiry: its
            # target is the lesser of `gain_fraction` of the debit and `share` of its modelled gain
            # by that expiry (the long at its own IV), so it can fire at all. No outside test.
            "max_gain_cap": {"shapes": ["diagonal"], "share": 0.75},
        },
        # A diagonal (a PMCC or its put mirror) with little left to make, judged at the short's expiry
        # on the chain's net debit (the short calls rolled for credit count). Modelled, the long at its
        # own IV with its time left and the name's dividend yield: review when the best case is under
        # net / max_share_of_width (a third over the net at 75%), or when the spread
        # `run_past_short_moves` expected moves (the short's IV) past the short strike is worth under
        # the net. A long expiring soon after the short is worth about the width at best, which makes
        # the first test the strategy guide's entry rule (net over 75% of the width); a long with years
        # left keeps time value the width ignores. With no IV to model, the width rule itself. The
        # levels are modelled; no outside test.
        "diagonal_width": {
            "enabled": True,
            "max_share_of_width": 0.75,
            "run_past_short_moves": 1.0,
            "evidence": "practice",
        },
        # A calendar's stop is the underlying's price, not the spread's: its quote is wide, and a move
        # either way is what loses it. The band is where the modelled value at the short's expiry (the
        # long at its own IV) falls to `loss_share` below the debit; outside it the trade is reviewed,
        # to close if the stock CLOSES there (an intraday touch whipsaws). A modelled level with no
        # outside test (user, 2026-11-06); the -50% debit stop stays as the backstop.
        "price_stop": {"enabled": True, "shapes": ["calendar"], "loss_share": 0.25, "evidence": "ours"},
        "time_exit": {
            "enabled": True,
            # A debit trade carrying short legs (a diagonal) is managed when its nearest short is this close.
            "short_leg_dte": 21,
            # A trade of long options only is out before the final weeks' decay.
            "long_only_dte": 14,
            # A diagonal or calendar whose nearest short was sold this many days or fewer before its
            # expiry is a short-dated short written against the long: the 21-day clock above would fire
            # the day it is sold, so its time exit counts on the long it is sold against instead, at
            # `time_spread_long_dte`, and the short itself is rolled by roll.diagonal_short (user,
            # 2026-11-06). Matches short_leg_dte, so no short sold inside the 21-day clock falls between
            # the two. Needs the order chain to know when the short was sold; without one the short's
            # clock stands.
            "short_term_short_days": 21,
            "time_spread_long_dte": 21,
            # As credit.time_exit's: a trade whose clock leg was opened inside its own exit (a debit
            # spread bought at 21 DTE or fewer, a long option at 14 or fewer) skips it.
            "skip_if_entered_inside": True,
            "roll_if_profitable": True,
            "evidence": "practice",
        },
    },
    "legs": {
        # A short leg that has given up this share of its premium is bought back, whatever the trade does.
        "short_take_profit": {"enabled": True, "capture": 0.80, "evidence": "mechanics"},
        # A butterfly's (broken-wing, broken-heart) long vertical worth this share of its width is sold,
        # keeping the short spread: its value is banked rather than given back if the stock comes back
        # through the body. The tastylive strategy guide's defence (2023); no outside test.
        "long_vertical": {"enabled": True, "share_of_width": 0.90, "evidence": "practice"},
    },
    "roll": {
        # A roll is only ever for a net credit; one that would cost a debit is a close instead.
        "credit_only": True,
        # A naked short put that a rule says to close may instead roll out in time at the same strike,
        # to the first monthly at least `out_days` past its expiry, when that is modelled to take in at
        # least `min_credit` per share. The credit is MODELLED (the put's own IV, flat term structure):
        # confirm it on the live quote before sending.
        # A roll that would carry the put through an earnings report is never offered: close it, and
        # re-open after the report if the trade is still wanted.
        "naked_put": {
            "enabled": True,
            "out_days": 28,
            "min_credit": 0.10,
            "skip_through_earnings": True,
            "evidence": "practice",
        },
        # A diagonal (shorts expiring before a long they are sold against) rolls its SHORT STRUCTURE --
        # the shorts and any wings in their expiry -- out to the first monthly at least `out_days` later,
        # same strikes, when the short reaches the time exit or has given up most of its premium. Only
        # when the trade is not stopped out (rolling against a failed long is repairing a loser), the
        # long outlives the new short by `min_long_days`, the roll is modelled to take in `min_credit` per
        # unit, and every new short stays beyond the long's breakeven (long strike +/- the chain's net
        # debit per share) so an assignment cannot lock in a loss. Earnings inside the new short's life
        # are flagged, not blocked: the long covers the short through a report.
        "diagonal_short": {
            "enabled": True,
            "out_days": 28,
            "min_credit": 0.10,
            "min_long_days": 45,
            # A short-term short (debit.time_exit's `short_term_short_days`) is due at the expiry close
            # or when captured, and rolls to the first expiry at least `short_term_out_days` after it
            # that the snapshot quotes (the roll-out chains), else the first monthly that far out; at
            # the quoted mid where the chain has the strike, modelled otherwise. The long must outlive
            # the new short by `short_term_min_long_days`, the long's own time exit.
            "short_term_out_days": 7,
            "short_term_min_long_days": 21,
            "skip_through_earnings": False,
            "evidence": "ours",
        },
        # A broken-wing butterfly opened for a credit "flies off" its risk: buy the wing that makes it a
        # plain butterfly and sell the wide one, when that costs no more than `max_share_of_credit` of
        # the net credit taken in. What is left cannot lose (fees aside) and still pays most at the body.
        # The new wing is MODELLED (its IV read off the body's and the old wing's): re-quote first. The
        # tastylive strategy guide's (2023) first goal for a BWB; no outside test.
        "fly_off": {"enabled": True, "max_share_of_credit": 1.0, "evidence": "practice"},
        # A short strangle or straddle is TESTED when one short reaches `tested_delta` while the other
        # is under `target_delta`: roll the untested short toward the money, in the same expiry, to the
        # listed strike nearest `target_delta`, when that takes in `min_credit` a share at the quoted
        # mids (the snapshot's `roll_chains`, v11). It adds credit and cuts the trade's delta; it is
        # REPAIR, which this ruleset otherwise avoids, so it is a review and never replaces a stop. It
        # never passes the tested strike: an inverted strangle always ranks below closing or rolling out
        # in time without the inversion (the user's rule, 2026-10-19), so a straddle's untested side is
        # never rolled in its own expiry. The tastylive strategy guide's (2023) strangle defence,
        # without its inversion. OFF by default since 2026-10-20, after the same declared local study
        # (results under ~/.cherrypick, by the data licence); kept as an option an override turns on.
        "untested_side": {
            "enabled": False,
            "tested_delta": 0.40,
            "target_delta": 0.30,
            "min_credit": 0.10,
            "evidence": "contested",
        },
    },
    # The wheel (wheel.py): rules on the short options and shares of a wheel
    # cycle that reconciles. They rank with every other rule by action (a close or a stop still
    # outranks a roll); an unreconciled cycle gets none of them, only a review saying so.
    "wheel": {
        # A short whose mark is at or under its buy-to-close: the resting order's price where one is
        # working, else `btc_price` ($0.05 `btc_price_illiquid` on a wide market). The skate method's
        # exit: a GTC buy-to-close at $0.03 placed right after the fill.
        "take_profit": {
            "enabled": True,
            "btc_price": 0.03,
            "btc_price_illiquid": 0.05,
            "evidence": "mechanics",
        },
        # A short at or through its strike: roll or close, with the net-zero and premium-gambit rolls
        # out in time priced on the snapshot's quoted chain and each judged by check-roll. Repair, which
        # this ruleset otherwise avoids, so it never outranks a close.
        # A tested wheel PUT with more than `review_beyond_days` left (the horizon the snapshot reads
        # roll-out chains inside, the orchestrator's `roll_out.max_short_days`) and at least
        # `review_min_extrinsic` a share of extrinsic value is a review, not a roll or a close: with no roll
        # to price and time value left the assignment is unlikely, and the wheel's next step is taking it
        # anyway. Inside the horizon, or under the floor, it is the roll, close or assignment above. The
        # floor is a broker's rule of thumb for when early exercise becomes likely: practice, untested.
        "tested": {
            "enabled": True,
            "evidence": "practice",
            "review_beyond_days": 60,
            "review_min_extrinsic": 0.10,
        },
        # Shares delivered by an assignment and not yet written against: name the covered call at the
        # skate call band (`band`: "fixed" or "by_expiry"). Never a strike without the band.
        "next_leg": {"enabled": True, "band": "fixed", "evidence": "practice"},
    },
    # The PMCC view (pmcc.py): a call diagonal is a PMCC only when its long
    # was entered at `entry_min_delta` or more, or `positions.<SYM>.intent` is "pmcc"; "diagonal"
    # keeps it out. Its rules fire only on a recognised PMCC whose orders reconcile (an unreconciled
    # one gets a review saying so), into the trade holding the short, ranked by action with the
    # diagonal rules it keeps: a close or stop outranks them, and the diagonal's credit roll is offered
    # in place of a roll-or-close, as it is for any close.
    # Short calls the name's shares cover. The credit stop, breached close, oversize review and expiry
    # close never judge them (the shares cover each risk), a loser's time exit does not buy the call
    # back, and an in-the-money call is judged by its call-away against the wheel basis (else the
    # shares' own chain cost): at or over it a review to let them go, under it roll or close.
    # Confidence: option mechanics (an assignment delivers shares the account holds).
    "covered_call": {"assigned": {"enabled": True, "evidence": "mechanics"}},
    "pmcc": {
        # The standard definition (user, 2026-11-04): the long entered at 0.70 delta or more; the short's
        # expiry and delta may vary. Neither leg's days left decides it (the long's roll is `roll_long`).
        "recognize": {"entry_min_delta": 0.70},
        # The delta at entry recorded from the first full snapshot after a call is bought
        # (entrydelta.py), preferred to the close-based solve. A fill whose snapshot came more than
        # `max_gap_seconds` after it is not recorded and keeps the close.
        "entry_record": {"enabled": True, "max_gap_seconds": 300},
        # The short strike less the long strike must exceed the long's net cost per share after every
        # premium collected, or an assignment (the long exercised to deliver) locks in a loss. A net cost
        # over `warn_share` of the width passes but is flagged thin: a call-away then earns under a third
        # of it (tastylive enters at 75% of the width or less).
        "width": {"enabled": True, "evidence": "mechanics", "warn_share": 0.75},
        # The short in the money with less time value than the next dividend before an ex-date inside
        # its life, or under `near_zero_extrinsic` at any time (the pmcc package's flag).
        "assignment": {"enabled": True, "near_zero_extrinsic": 0.05, "evidence": "mechanics"},
        # The long at `days_left` or fewer or under `min_delta`: review a roll of
        # the long down and out.
        # 60, not the guides' 120: tastylive's PMCC study found a long bought 90-150 days out best, and
        # at 120 a long bought in that range was flagged to roll within weeks of the fill.
        "roll_long": {"enabled": True, "days_left": 60, "min_delta": 0.70, "evidence": "practice"},
        # The short's roll candidates for a roll-or-close: one per quoted expiry after the short and
        # before the long, the next `expiries`, at most `max_delta`, costing at most `max_debit` a share.
        "roll": {"max_delta": 0.40, "max_debit": 0.10, "expiries": 5},
    },
    "expiry": {
        "enabled": True,
        # Physically-settled legs are closed at or inside this many calendar days to expiry.
        "close_by_dte": 3,
        # Legs all opened inside that window (read off the order chain) close on their expiry day,
        # before its close, instead of at the first evaluation.
        "wait_if_entered_inside": True,
        # A calendar's or diagonal's expiring short at or under this delta, with a long of the same
        # right outliving it at or beyond its strike, is left to expire instead of closed. The delta
        # is ours: brokers' guides say only "well out of the money".
        "time_spread_hold_max_delta": 0.10,
        "cash_settled_roots": [
            "SPX",
            "SPXW",
            "XSP",
            "NDX",
            "NDXP",
            "RUT",
            "RUTW",
            "MRUT",
            "VIX",
            "VIXW",
            "DJX",
        ],
        "evidence": "mechanics",
    },
    "earnings": {"enabled": True, "warn_days": 14},
    # A trade put on to hold through an earnings report: opened `min_days_before`..`max_days_before`
    # days before the call (the user's practice, 2026-10-18: 1 to 7; the report's own day counts for
    # an after-the-close call since 2026-10-20), its nearest short expiring no more than
    # `max_days_expiry_after` days after it. Before the call its close, take-profit and roll rules
    # wait, and the expiry close when the trade comes off on or before its legs' expiry day (that
    # morning, before the close the expiry close guards); after it, close,
    # unless losing with a leg in a later expiry (the user's call, 2026-10-20: it can recover).
    # Other safety rules never wait.
    "earnings_trade": {
        "enabled": True,
        "min_days_before": 0,
        "max_days_before": 7,
        "max_days_expiry_after": 14,
        "evidence": "ours",
    },
    "ex_dividend": {"enabled": True, "warn_days": 10, "evidence": "mechanics"},
    # A trade whose net premium is under `max_premium_share` of its modelled max loss (a super bear or
    # bull, a risk reversal) earns from direction, not premium, so the credit and debit rules -- each a
    # percentage of that small premium -- give way to these, judged on what it can win and lose.
    "directional": {
        "enabled": True,
        "max_premium_share": 0.25,
        "take_profit": {
            "enabled": True,
            "share_of_max_gain": 0.50,
            "max_reward_multiple": 1.0,
            "evidence": "ours",
        },
        "stop": {"enabled": True, "share_of_max_loss": 0.50, "evidence": "ours"},
        # Off: the 21-day exit is short premium's (most of the credit is earned by then, the gamma left
        # is not worth the rest). A near-even-money trade earns from direction and takes its payoff's
        # shape only near expiry, so closing at 21 days cuts its upside more than its capped downside.
        # It is managed by its target, its stop and the expiry close. On, it closes at `dte` on the
        # nearest short, as the credit exit does.
        "time_exit": {"enabled": False, "dte": 21, "skip_if_entered_inside": True, "evidence": "practice"},
    },
    # Legs left out of the evaluation entirely. SPX and XSP 0DTE is the flies live loop's own book: it is
    # managed by that loop and settles in cash at the close, so judging it here only adds noise.
    "exclude": {"zero_dte_underlyings": ["SPX", "XSP"]},
    # Needs a look (attention.py, user 2026-11-04): a short option out of the money by `near_pct` of
    # its strike or less, in the money, or likely to be exercised early (a call's time value under the
    # dividend going ex before expiry, or any short's under `near_zero_extrinsic`); and every leg with
    # `expiring_days` or fewer left. A reading, not a rule: it fires nothing.
    "attention": {
        "near_pct": 0.03,
        "near_zero_extrinsic": 0.05,
        "expiring_days": 7,
        # The cost-strike call (costcall.py): a wheel cycle holding assigned shares with no call
        # written is listed when the call at its effective cost bids `min_bid_pct` of the stock's
        # price or more, on the earliest standard monthly `dte_min`-`dte_max` days out, else up to
        # `fallback_max`. A public webinar's rule of thumb (resting a sell order for about 2%); shown,
        # never placed. The snapshot reads monthlies 28-63 days out, so `fallback_max` stops there.
        "cost_call": {"enabled": True, "min_bid_pct": 0.02, "dte_min": 28, "dte_max": 45, "fallback_max": 63},
    },
    # Marks taken between the open and `verdicts_from` (New York) are the opening scramble: the
    # evaluation says `early`, surfaces show prices, P&L and needs-a-look and hold the verdicts back,
    # and the orchestrator does not post the list (user, 2026-11-04).
    "early": {"verdicts_from": "10:00"},
    # Your limits (limits.py, 2026-11-04), each beside the book on Live -> portfolio. Blank (null)
    # falls back to the guidance band where one exists (delta, theta, buying power) or the candidate
    # cap (one name); dollar delta and vega have none. `delta_bwd`, `dollar_delta` and `vega` are +/-;
    # `theta_day` a ceiling in dollars a day; `buying_power_pct` and `per_name_pct` shares of net liq.
    # The day's loss posts once a session at `day_loss_alert` dollars, else `day_loss_alert_pct` of
    # net liq. `near_share`: a row is near past this share of the way to its limit.
    "limits": {
        "delta_bwd": None,
        "dollar_delta": None,
        "theta_day": None,
        "vega": None,
        "buying_power_pct": None,
        "per_name_pct": None,
        "day_loss_alert": None,
        "day_loss_alert_pct": 0.02,
        "near_share": 0.8,
    },
    "pricing": {"rate": 0.04, "grid_low": 0.01, "grid_high": 3.0, "grid_steps": 600},
    # The account as one book (portfolio.py, portfolio-guidance-plan (archived)). Every band is a retail
    # heuristic with no published out-of-sample evidence: practice where retail education states it,
    # ours where the figure is our own.
    "portfolio": {
        "enabled": True,
        # Theta per calendar day as a share of net liq. Above the ceiling the book is selling more
        # gamma than the band allows; the floor only informs (theta is not edge). The band, the
        # concentration rule and the candidates' theta cap read theta WITHOUT the option legs
        # `front_dte` days or less from expiry: on 2026-10-20 one leg expiring the next day carried
        # 99% of the book's theta, so the band read five times over its ceiling one day and under its
        # floor the next. The raw figure is still stated beside it.
        "theta": {
            "enabled": True,
            "min_pct_nlv": 0.001,
            "max_pct_nlv": 0.003,
            # The premium pace's target (premium.py), on the band's own figure: a pace to hold
            # inside the band, not a quantity to maximise. Agreed with the operator 2026-10-30.
            "target_pct_nlv": 0.002,
            "front_dte": 2,
            "evidence": "practice",
        },
        # Beta-weighted delta band in benchmark shares: -short_per_theta x theta to +long_per_theta x
        # theta (leaning slightly long), on the theta band's figure (without the legs `front_dte`
        # days or less from expiry). Never narrower than +/- the BWD whose 1% move costs
        # `fallback_pct_nlv_per_1pct` of net liq, which is also the band with no theta to scale by.
        "delta": {
            "enabled": True,
            "short_per_theta": 0.5,
            "long_per_theta": 0.75,
            "fallback_pct_nlv_per_1pct": 0.005,
            "evidence": "practice",
        },
        # A short-gamma book whose break-even move is under this multiple of the benchmark's implied
        # one-day move is losing the race between theta and gamma.
        "breakeven": {"enabled": True, "min_multiple_of_expected_move": 1.0, "evidence": "practice"},
        # One underlying over this share of the book's gross theta or gross beta-weighted delta.
        "concentration": {"enabled": True, "max_share": 0.25, "evidence": "practice"},
        # What the trades with an earnings report before their nearest short expires can still lose,
        # summed, over this share of net liq. Each trade passes its own rules; on 2026-10-20 eight of
        # sixteen spanned a report, about a quarter of net liq between them, and no rule added it up.
        "earnings_exposure": {"enabled": True, "max_pct_nlv": 0.10, "evidence": "ours"},
        # What the trades whose nearest short expires on one date can still lose, over this share of
        # net liq: one expiry carries every gap and pin on that day at once (over a quarter of net liq
        # on 2026-11-20 as read on 2026-10-20). A new candidate on an expiry already over it waits.
        "expiry_concentration": {"enabled": True, "max_pct_nlv": 0.20, "evidence": "ours"},
        # When the broker's beta and its three-month correlation disagree enough to doubt the beta.
        "beta_doubt": {"min_abs_corr": 0.3, "near_zero_beta": 0.1},
        # Benchmark shocks the stress line reprices the book at, each underlying moved by beta x shock.
        "stress": {"shocks": [-0.10, 0.05]},
        # The book repriced at a vol expansion: the benchmark moved by `move` (each name by beta x
        # move) with IVs up `iv_shift` vol points for a 30-day option, scaled to each leg as the risk
        # matrix's term weighting does, time held still. A short-premium book loses on the move and
        # on the vol at once, and the stress line holds IV still. Over `max_loss_pct_nlv` of net liq
        # is a REVIEW. No published band exists for this: the shock and the cap are ours (2026-10-31).
        "vol_expansion": {
            "enabled": True,
            "move": -0.05,
            "iv_shift": 0.10,
            "max_loss_pct_nlv": 0.10,
            "evidence": "ours",
        },
        # Every name moved against its own position at once by `sigmas` of its own implied move over
        # `horizon_days` (IV and time held still). The stress line and the vol expansion move names
        # by beta x one benchmark move, so trades on different names always hedge each other there;
        # this reads the day they stop moving together. Over `max_loss_pct_nlv` of net liq is a
        # REVIEW. The shock and the cap are ours (2026-11-22), with no published evidence.
        "dispersion": {
            "enabled": True,
            "sigmas": 2.0,
            "horizon_days": 1,
            "max_loss_pct_nlv": 0.10,
            "evidence": "ours",
        },
        # What one name's delta makes or loses on a normal day for it: its delta in shares x price x its
        # own implied one-day move (calendar days, theta's footing). Over `max_pct_nlv` of net liq is a
        # REVIEW and nothing more: it holds back no idea. The line is ours, set by the owner on
        # 2026-12-26 after seeing the live book's record, so that record cannot also test it.
        "name_day": {"enabled": True, "max_pct_nlv": 0.005, "evidence": "ours"},
        # Buying power used against a ceiling. On margin it rises with VIX: [VIX under, cap], the last
        # bound null for "anything above". The common retail table (more room when premium is rich),
        # written for margin, where a short put holds a fraction of its notional and the hold grows as
        # the stock falls.
        #
        # A cash account or IRA (`cash`) holds every short put's full strike and every spread's max
        # loss, and neither grows when the market moves, so buying power there is already the worst
        # case. It is judged in three parts instead of one:
        # - `max_pct_nlv`: buying power used in total, the rest kept free to sell after a vol spike;
        # - `stock_exposure_pct_nlv`: short puts at their strikes plus shares held, which is the
        #   stock the account owns or can be made to own (an allocation choice, not a margin one);
        # - `spread_risk_pct_nlv`: the buying power everything else holds, its most it can lose;
        # and a stress cap: the benchmark moved by `stress.move` (each name by beta x move) with IVs up
        # `stress.iv_shift` (term-weighted), losing over `stress.max_loss_pct_nlv` of net liq is a
        # REVIEW (`portfolio.stress`), and while it stands no new idea is sized: they wait on the
        # `stress limit` (candidates.py, timespreads.py). The figures are ours (2026-11-10), with no
        # published evidence.
        # `enabled: false` judges a cash account by the VIX table too.
        "buying_power": {
            "enabled": True,
            "vix_steps": [[15, 0.25], [20, 0.30], [30, 0.35], [40, 0.40], [None, 0.50]],
            "evidence": "practice",
            "cash": {
                "enabled": True,
                "max_pct_nlv": 0.80,
                "stock_exposure_pct_nlv": 0.65,
                "spread_risk_pct_nlv": 0.35,
                "evidence": "ours",
                "stress": {"move": -0.20, "iv_shift": 0.10, "max_loss_pct_nlv": 0.20, "evidence": "ours"},
            },
        },
        # The risk matrix (benchmark moves x IV shifts in vol points, time held still) and the risk
        # graph (`graph` = [from, to, step] of benchmark moves, now and at the nearest expiry).
        "scenarios": {
            "moves": [-0.10, -0.05, -0.02, -0.01, 0.0, 0.01, 0.02, 0.05, 0.10],
            "iv_shifts": [-0.05, 0.0, 0.05],
            # "term": each leg's shift scaled by sqrt(30 / DTE), front months moving most; "flat": alike.
            "iv_shift_weighting": "term",
            "graph": [-0.15, 0.15, 0.01],
            # The matrix again at each of these many days on, nothing done meanwhile: with time held
            # still it shows what the book risks and never the decay it is paid.
            "horizons": [0, 7, 21],
            # A row with IV moved as VIX has moved when SPX moved this much (spotvol.py): over windows of
            # the horizon's trading days (never under `min_window_days`) since `since`, VIX's median
            # end/start ratio among the windows whose SPX return was within `band` of the move's size
            # (never under `min_band`); fewer than `min_windows` such windows and the cell is blank.
            "realistic": {
                "enabled": True,
                "since": "2006-01-01",
                "min_window_days": 5,
                "band": 0.25,
                "min_band": 0.005,
                "min_windows": 10,
            },
        },
        # Ideas for reshaping the book, under the risk matrix (ideas.py): each states what a change
        # would do to the matrix's row now and to theta. Thresholds are ours, with no published
        # evidence; ideas inform and never size, place or close anything.
        "ideas": {
            "enabled": True,
            "show": 6,
            # Broad indexes that move together, and the share of net liq they may risk between them.
            "index_bucket": {
                "enabled": True,
                "names": ["SPY", "QQQ", "IWM", "DIA", "XSP", "SPX", "NDX", "RUT", "VOO", "IVV", "RSP", "MDY"],
                "max_pct_nlv": 0.05,
            },
            # One trade over the candidates' per-trade cap (`candidates.per_trade_risk_pct`).
            "trade_size": {"enabled": True},
            # One trade paying over `max_share` of the book's theta from a short `within_days` or less out.
            "short_dated_theta": {"enabled": True, "max_share": 0.25, "within_days": 10},
            # Credit trades whose short calls' IV is at most this share of their short puts'.
            "call_side": {"enabled": True, "max_call_put_iv": 0.75},
            # One expiry's trades together over this share of net liq: a planning target, tighter than
            # the `expiry_concentration` review.
            "expiry_cluster": {"enabled": True, "max_pct_nlv": 0.10},
        },
        # When `portfolio.delta` fires, size an XSP vertical (hedge.py) toward a target `inset` of the
        # band's width inside the breached edge: a credit spread with its short at
        # `credit_short_delta`, and a debit spread with its long at `debit_long_delta`, each `width`
        # points wide, at most `max_units` of either.
        "hedge": {
            "enabled": True,
            "inset": 0.25,
            "credit_short_delta": 0.30,
            "debit_long_delta": 0.40,
            "width": 5,
            "max_units": 10,
            # A credit spread never takes buying power used past this share of net liq. A debit spread
            # is exempt: it only lowers the book's worst case, so it is offered past the cap and says so.
            "max_buying_power_pct": 0.50,
            # A third kind (research item 55, no tested edge): the debit spread plus a credit spread on
            # the other side, the credit short chosen so the net is nearest zero cost, offered only when
            # the nearest is within `max_net` a share (credit or debit) and its short is at least
            # `min_short_delta` out. Both halves are verticals: no call is ever naked. Its whole worst
            # case at expiry counts against `max_buying_power_pct` like a credit spread's.
            "collar": {
                "enabled": True,
                "max_net": 0.25,
                "min_short_delta": 0.05,
            },
        },
        # The direction card's ideas (deltaideas.py): what drives the book's delta and the rolls that
        # move it without closing anything, in both directions, on every evaluation. A time spread's
        # short within `front_days` is rolled to the strike that moves delta most with its delta at most
        # `roll_short_delta`; a two-sided credit trade's untested side is rolled toward
        # `untested_short_delta`; each for at least `min_credit` a share. `new_spread` adds one unit of
        # the hedge's own spreads. Thresholds are ours, with no published evidence; ideas inform and
        # never size, place or close anything.
        "delta_ideas": {
            "enabled": True,
            "drivers": 5,
            "front_days": 7,
            "roll_short_delta": 0.40,
            "untested_short_delta": 0.30,
            "min_credit": 0.10,
            "new_spread": True,
        },
        # Income trades from our own universe, sized to the account (candidates.py). The structures
        # are the screener rules on the cycle monthly; the caps scale with net liq. The short put and
        # covered call deltas are the Screeners lists' (`cherrypick.core.incomerules`, 16, 2026-10-19:
        # the delta studies found no edge at the vendor's 0.40 and 0.165, and the least loss at 16).
        # Buying power is held under the VIX-scaled cap the reading states, else `max_buying_power_pct`.
        "candidates": {
            "enabled": True,
            "short_put_delta": _income.SHORT_PUT_DELTA,
            # Credit spreads (2026-10-22, edge-hypotheses items 14-16): the short at the
            # out-of-the-money strike nearest `spread_short_delta`, the long nearest
            # `spread_long_delta` beyond it, held to expiry. No short delta, signal or exit showed an
            # edge after costs; this was the least-bad cell, so it is offered as "no tested edge".
            # Before, the short was the first strike out of the money, which tested worst.
            "spread_short_delta": 0.20,
            "spread_long_delta": 0.10,
            # Call spreads sell against equity drift and lost at every delta; short delta comes from
            # the XSP hedge (hedge.py) instead. On only where a direction signal has earned them.
            "call_spreads": False,
            "covered_call_delta": _income.COVERED_CALL_DELTA,
            # A short put or covered call whose nearest strike misses its delta by more is not built:
            # the Screeners lists' tolerance, the history replay's (`cherrypick.core.incomerules`).
            "delta_tolerance": _income.DELTA_TOLERANCE,
            # A spread's working credit as a share of its width is about its chance of losing, not an
            # edge: no floor, the credit and the odds are shown instead. (A third until 2026-10-22,
            # which admitted only near-the-money shorts.)
            "spread_min_credit": 0.0,
            "per_trade_risk_pct": 0.03,
            # One shape's own share of net liq, by the name `shapes.classify` gives it; null (or a shape
            # left out) takes the shared one above. Read through `per_trade_risk_pct()`, never directly.
            "per_trade_risk_pct_by_shape": {
                "naked put": None,
                "credit spread": None,
                "debit spread": None,
                "jade lizard": None,
                "calendar": None,
                "diagonal": None,
            },
            "notional_per_name_pct": {"cash": 0.25, "margin": 0.50},
            "max_buying_power_pct": 0.50,
            "max_name_theta_share": 0.25,
            "max_units": 10,
            "show": 50,
            "show_too_big": 25,
            # A waiting candidate (stopped by buying power or the theta ceiling) is graded by the
            # buying power it would leave: under the VIX cap ok, within this much over it `over`,
            # beyond that `far_over`.
            "bp_warn_over": 0.10,
        },
        # The time-spread scanner's rows sized to the account (timespreads.suggest, 2026-11-06): its
        # own buying-power ceiling, the candidates' per-trade risk and other caps otherwise. Above
        # `delta_limit` beta-weighted delta only neutral and bearish structures are listed. No
        # structure here has a tested edge (item 54): rows are ordered by the front/back ratio.
        # `show` cuts the rows that fit; every row too big is listed, with the cap that stops it.
        "time_spreads": {
            "enabled": True,
            "max_bp_share": 0.60,
            "delta_limit": 100.0,
            "max_units": 2,
            "show": 30,
        },
    },
    # Per-underlying overrides: {"SPY": {"intent": "hedge", "disable": ["debit.stop"], "note": "..."}}.
    # `intent: "pmcc"` recognises a call diagonal as a PMCC; `"diagonal"` keeps it out (pmcc.py). A name's
    # intent applies only to the trades it can describe (`intent_fits`): `wheel` and `no_wheel` a naked
    # short put, `pmcc` and `diagonal` a trade with a call; any other value is a label for any trade.
    "positions": {},
    # Per-trade overrides, keyed two ways. By a trade's stable ID (tradeids.py), as `positions.<SYM>`
    # takes for a name but for that trade alone: {"XYZ-260401-1": {"intent": "hedge", "disable":
    # ["debit.stop"], "note": "..."}}, read over the name's. By a PMCC's long contract (spaces ignored),
    # for the PMCC view: {"XYZ 280121C00040000": {"intent": "pmcc", "continues": "...", "note": "..."}}.
    # A rolled long is a new PMCC: its old contract's intent does not carry (pmcc.py).
    "trades": {},
}

# What a `trades` entry may hold, by its key: a PMCC's long contract, or a trade's stable ID.
TRADE_KEYS = frozenset({"intent", "continues", "note"})
TRADE_INTENTS = frozenset({"pmcc", "diagonal"})
TRADE_ID_KEYS = frozenset({"intent", "disable", "note"})

# Every rule id an override's `disable` list may name.
# The kinds of evidence a rule can rest on, strongest claim first. A rule's grade is one of these.
EVIDENCE_GRADES = {
    "mechanics": "follows from exchange or option mechanics, or plain arithmetic",
    "tested": "a published test, or our own declared study, supports it",
    "contested": "tests exist and point against it, or are mixed",
    "practice": "practitioner doctrine (a vendor, a guide), with no test",
    "ours": "our own rule, with no test",
}

# Which rule's reason a trade shows when several name the same action: safety first (expiry and
# assignment), then sizing, then stops and the broken thesis, then targets, then time, then rolls and
# reviews. A fixed order, not a number: changing a grade never changes which reason is shown.
RULE_ORDER = (
    "expiry",
    "ex_dividend",
    "pmcc.assignment",
    "covered_call.assigned",
    "risk.oversize",
    "credit.stop",
    "debit.stop",
    "directional.stop",
    "debit.price_stop",
    "credit.breached",
    "pmcc.width",
    "debit.diagonal_width",
    "earnings_trade",
    "credit.close_before_earnings",
    "credit.take_profit",
    "debit.take_profit",
    "directional.take_profit",
    "legs.short_take_profit",
    "wheel.take_profit",
    "legs.long_vertical",
    "credit.time_exit",
    "debit.time_exit",
    "directional.time_exit",
    "roll.naked_put",
    "roll.diagonal_short",
    "wheel.tested",
    "roll.fly_off",
    "roll.untested_side",
    "pmcc.roll_long",
    "wheel.next_leg",
)

RULE_IDS = (
    "expiry",
    "credit.take_profit",
    "credit.stop",
    "credit.time_exit",
    "credit.breached",
    "credit.close_before_earnings",
    "debit.stop",
    "debit.take_profit",
    "debit.diagonal_width",
    "debit.price_stop",
    "debit.time_exit",
    "legs.short_take_profit",
    "legs.long_vertical",
    "roll.naked_put",
    "roll.diagonal_short",
    "roll.fly_off",
    "roll.untested_side",
    "wheel.take_profit",
    "wheel.tested",
    "wheel.next_leg",
    "covered_call.assigned",
    "pmcc.width",
    "pmcc.assignment",
    "pmcc.roll_long",
    "directional.take_profit",
    "directional.stop",
    "directional.time_exit",
    "ex_dividend",
    "risk.oversize",
    "earnings_trade",
    "portfolio.theta",
    "portfolio.delta",
    "portfolio.breakeven",
    "portfolio.concentration",
    "portfolio.buying_power",
    "portfolio.stress",
    "portfolio.earnings_exposure",
    "portfolio.expiry_concentration",
    "portfolio.vol_expansion",
    "portfolio.dispersion",
    "portfolio.name_day",
)


#: The candidates' per-shape risk caps (`per_trade_risk_pct`).
RISK_BY_SHAPE = "per_trade_risk_pct_by_shape"


def overrides_path() -> Path:
    return _home.config_path("manage")


def _merge(base: Any, over: Any, path: str, warnings: list[str]) -> Any:
    if not isinstance(base, dict) or not isinstance(over, dict):
        if isinstance(base, dict) != isinstance(over, dict):
            warnings.append(
                f"{path or '(root)'}: expected {'an object' if isinstance(base, dict) else 'a value'}"
            )
            return base
        return copy.deepcopy(over)
    out = copy.deepcopy(base)
    for key, value in over.items():
        if key.startswith("_"):
            continue  # comments
        where = f"{path}.{key}" if path else key
        if key not in base:
            warnings.append(f"{where}: unknown key, ignored")
            continue
        if key in ("positions", "trades"):
            out[key] = copy.deepcopy(value) if isinstance(value, dict) else {}
            continue
        if key == "by_shape" and isinstance(value, dict):
            out[key] = _merge_by_shape(base, value, where, warnings)
            continue
        if key == RISK_BY_SHAPE and isinstance(value, dict):
            out[key] = _merge_risk_by_shape(base[key], value, where, warnings)
            continue
        out[key] = _merge(base[key], value, where, warnings)
    return out


def _known_shape(shape: str) -> bool:
    return shape in _shapes.NAMES or _shapes.is_ratio(shape)


def _merge_risk_by_shape(base: dict[str, Any], over: dict[str, Any], path: str, warnings: list[str]) -> dict:
    """The per-shape risk caps with `over` merged in. A shape `shapes.classify` never names, and a cap
    that is not a share of net liq above 0 and at most 1, are reported and leave the shared cap."""
    out = copy.deepcopy(base)
    for shape, value in over.items():
        if shape.startswith("_"):
            continue
        if not _known_shape(shape):
            warnings.append(f"{path}.{shape}: unknown shape, ignored")
        elif value is not None and (
            isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= 1
        ):
            warnings.append(f"{path}.{shape}: expected a share of net liq above 0 and at most 1, ignored")
        else:
            out[shape] = value
    return out


def per_trade_risk_pct(cands: dict[str, Any], shape: str | None) -> float:
    """The share of net liq one trade of `shape` may risk: the shape's own cap in
    `per_trade_risk_pct_by_shape`, else that of the shape it is a variant of ("jade lizard (put wing)"
    is a jade lizard), else the shared `per_trade_risk_pct`."""
    own = cands.get(RISK_BY_SHAPE) or {}
    for name in (shape or "", (shape or "").split(" (")[0]):
        if own.get(name) is not None:
            return float(own[name])
    return float(cands["per_trade_risk_pct"])


def _merge_by_shape(rule: dict[str, Any], over: dict[str, Any], path: str, warnings: list[str]) -> dict:
    """A rule's per-shape targets with `over` merged in. Any shape `shapes.classify` names may be added
    (a ratio butterfly by its quantities, "1-3-2"), carrying only the rule's own fields; a shape it
    never names is reported, as a misspelt key is."""
    out = copy.deepcopy(rule["by_shape"])
    fields = {k for k in rule if k not in ("enabled", "by_shape", "max_gain_cap")}
    for shape, entry in over.items():
        if shape.startswith("_"):
            continue
        where = f"{path}.{shape}"
        if not _known_shape(shape):
            warnings.append(f"{where}: unknown shape, ignored")
            continue
        if not isinstance(entry, dict):
            warnings.append(f"{where}: expected an object")
            continue
        if shape in out:
            out[shape] = _merge(out[shape], entry, where, warnings)
            continue
        kept = {}
        for name, value in entry.items():
            if name.startswith("_"):
                continue
            if name in fields:
                kept[name] = copy.deepcopy(value)
            else:
                warnings.append(f"{where}.{name}: unknown key, ignored")
        out[shape] = kept
    return out


def for_shape(rule: dict[str, Any], shape: str | None, field: str) -> tuple[float, Any, bool]:
    """A rule's threshold and evidence grade for a trade of `shape`: its `by_shape` entry where it has
    one (a field the entry leaves out is the rule's own), else the rule's. The flag is True when the
    shape's own entry set it."""
    entry = (rule.get("by_shape") or {}).get(shape or "") or {}
    return float(entry.get(field, rule[field])), entry.get("evidence", rule["evidence"]), bool(entry)


def _check_positions(rules: dict[str, Any], warnings: list[str]) -> None:
    for sym, entry in (rules.get("positions") or {}).items():
        if not isinstance(entry, dict):
            warnings.append(f"positions.{sym}: expected an object")
            continue
        for rule in entry.get("disable") or []:
            if rule not in RULE_IDS:
                warnings.append(f"positions.{sym}.disable: unknown rule '{rule}'")


def _is_call_contract(key: str) -> bool:
    """An OCC call contract, spaces ignored: a root, then YYMMDD, C, and the strike in eight digits."""
    compact = "".join(str(key).split()).upper()
    code = compact[-15:]
    return len(compact) > 15 and code[6] == "C" and (code[:6] + code[7:]).isdigit()


def _check_trades(rules: dict[str, Any], warnings: list[str]) -> None:
    """Say what a `trades` entry holds that does nothing. Keyed by a trade ID: a field other than intent,
    disable and note, or a rule `disable` does not know. Keyed by a long contract: a `continues` that is
    not a call contract or names its own long, a field other than intent, continues and note, an intent
    other than pmcc or diagonal. Any other key."""
    for key, entry in (rules.get("trades") or {}).items():
        if key.startswith("_"):
            continue
        if _tradeids.is_trade_id(key):
            if not isinstance(entry, dict):
                warnings.append(f"trades.{key}: expected an object")
                continue
            for field in entry:
                if not field.startswith("_") and field not in TRADE_ID_KEYS:
                    warnings.append(f"trades.{key}.{field}: unknown key for a trade ID, ignored")
            for rule in entry.get("disable") or []:
                if rule not in RULE_IDS:
                    warnings.append(f"trades.{key}.disable: unknown rule '{rule}'")
            continue
        if not _is_call_contract(key):
            warnings.append(
                f"trades.{key}: neither a trade ID (e.g. 'XYZ-260401-1') nor a call contract "
                "(e.g. 'XYZ 280121C00040000'), ignored"
            )
            continue
        if isinstance(entry, dict) and "continues" in entry:
            old = entry["continues"]
            if not isinstance(old, str) or not _is_call_contract(old):
                warnings.append(f"trades.{key}.continues: not a call contract, ignored")
            elif "".join(old.split()).upper() == "".join(key.split()).upper():
                warnings.append(f"trades.{key}.continues: a long cannot continue itself, ignored")
        if not isinstance(entry, dict):
            warnings.append(f"trades.{key}: expected an object")
            continue
        for field in entry:
            if not field.startswith("_") and field not in TRADE_KEYS:
                warnings.append(f"trades.{key}.{field}: unknown key, ignored")
        if entry.get("intent") is not None and entry["intent"] not in TRADE_INTENTS:
            warnings.append(f"trades.{key}.intent: '{entry['intent']}' is not pmcc or diagonal, ignored")


def effective(overrides: dict[str, Any] | None) -> tuple[dict[str, Any], list[str]]:
    """The default with `overrides` merged over it, and every override that could not be applied."""
    warnings: list[str] = []
    rules = _merge(DEFAULT_RULES, overrides or {}, "", warnings)
    _check_positions(rules, warnings)
    _check_trades(rules, warnings)
    return rules, warnings


def load(path: Path | None = None) -> tuple[dict[str, Any], list[str], str | None]:
    """The effective ruleset, its warnings, and the override file used (None when there is none)."""
    target = path or overrides_path()
    if not target.exists():
        return effective(None) + (None,)
    try:
        doc = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        rules, warnings = effective(None)
        return (
            rules,
            [f"{target.name}: unreadable ({exc}); the default ruleset is in force", *warnings],
            str(target),
        )
    rules, warnings = effective(doc if isinstance(doc, dict) else {})
    return rules, warnings, str(target)


def _entries(
    rules: dict[str, Any], underlying: str, trade_id: str | None
) -> tuple[dict[str, Any], dict[str, Any]]:
    """A name's override entry (`positions.<SYM>`) and a trade's own (`trades.<ID>`), each {} when absent or
    not an object."""
    name = (rules.get("positions") or {}).get(underlying) or {}
    own = ((rules.get("trades") or {}).get(trade_id) or {}) if trade_id else {}
    return (name if isinstance(name, dict) else {}), (own if isinstance(own, dict) else {})


def override(rules: dict[str, Any], underlying: str, trade_id: str | None = None) -> dict[str, Any]:
    """The overrides that apply to one trade: the name's (`positions.<SYM>`) with the trade's own
    (`trades.<ID>`) over them, field by field; `disable` lists add up."""
    name, own = _entries(rules, underlying, trade_id)
    out = {**name, **{k: v for k, v in own.items() if not k.startswith("_")}}
    out["disable"] = list(dict.fromkeys([*(name.get("disable") or []), *(own.get("disable") or [])]))
    return out


def name_intent(rules: dict[str, Any], underlying: str) -> str | None:
    """The intent set on a name (`positions.<SYM>.intent`), whatever trades it describes."""
    intent = _entries(rules, underlying, None)[0].get("intent")
    return intent if isinstance(intent, str) else None


def is_naked_short_puts(legs: list[dict[str, Any]]) -> bool:
    """Whether every leg is a short put (and there is one): the trade a wheel is about."""
    return bool(legs) and all(leg.get("right") == "P" and (leg.get("quantity") or 0) < 0 for leg in legs)


def intent_fits(intent: str, legs: list[dict[str, Any]]) -> bool:
    """Whether a name's intent can describe a trade of these legs. `wheel` and `no_wheel` are about a naked
    short put; `pmcc` and `diagonal` about a trade with a call in it. Any other intent is a free label
    (`hedge`, `income`), shown on the trade, and describes any trade."""
    if intent in ("wheel", "no_wheel"):
        return is_naked_short_puts(legs)
    if intent in ("pmcc", "diagonal"):
        return any(leg.get("right") == "C" for leg in legs)
    return True


def trade_intent(
    rules: dict[str, Any], underlying: str, trade_id: str | None, legs: list[dict[str, Any]]
) -> str | None:
    """A trade's intent. Its own (`trades.<ID>.intent`) is the answer. A name's (`positions.<SYM>.intent`)
    is one only for a trade it can describe: a name marked `pmcc` for its call diagonal says nothing about
    a naked put on the same name, which stays undecided and is asked."""
    own = _entries(rules, underlying, trade_id)[1].get("intent")
    if isinstance(own, str):
        return own
    intent = name_intent(rules, underlying)
    return intent if intent is not None and intent_fits(intent, legs) else None


def disabled(rules: dict[str, Any], underlying: str, rule_id: str, trade_id: str | None = None) -> bool:
    """Whether a rule is off for this trade: by the name's or the trade's `disable`, or its section."""
    if rule_id in override(rules, underlying, trade_id)["disable"]:
        return True
    section, _, name = rule_id.partition(".")
    node = rules.get(section) or {}
    # `risk.oversize` and the like are switched by their section's own `enabled`.
    node = node.get(name, node) if name else node
    return isinstance(node, dict) and node.get("enabled") is False

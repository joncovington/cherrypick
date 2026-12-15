# 117. A video's hedged put broken-wing butterfly on SPX: does it earn its keep after costs, on the capital it ties up?

*Source: a public video reviewed 2026-12-05 (an options educator's "PL5" structure; the video is credited
in the review memory, not here). Declared before any replay reads the question. The user chose SPX and
defined-risk buying power, and asked for exits checked through the session, not at the close.*

**What was seen first, said out loud.** The video shows its own backtest over 2020 to 2026-11, the same
span the vendor's tier serves, so no part of our history is unseen by the claim. This study can tell
whether the claim survives honest fills, costs and capital; it cannot tell whether it holds outside
that span. The forward part of the yearly rule is the only out-of-sample reading, and a history pass
stays provisional until it is read. Only the video's rules and its own published summary were read;
no vendor history has been looked at for this question.

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names no rejected look-alike. The
suite's own put BWB work (the bwb module, retired 2026-11-08; item 6's down-day filter; the add-on
study) all held 1 to 21 days and ran to expiry or near it. This one enters about 100 days out and is
out by day 60, a horizon none of them read.

**The trade (arm `pl5`), as the video states it.**
- **Underlying and expiry:** SPX standard monthlies (the AM-settled `SPX` root), the monthly whose
  calendar days to expiry at entry are nearest 100, from 80 to 120 (the further one on a tie).
- **Strikes, all puts, by delta at the entry bar:** buy 1 at the strike whose delta is nearest -0.30,
  sell 2 nearest -0.18, buy 2 nearest -0.03; each leg two-sided at that bar (the further-out strike
  on a tie). Delta is `core.chaindelta`'s, from that bar's mids against the parity forward, the
  same way on every session; never the vendor's.
- **Entry:** the 11:30 ET bar. Two slots, always filled, at most one entry a session: the first
  entries on the first two sessions the store holds an eligible monthly, and a slot freed by an exit
  refills at the next 11:30 bar (the same session when the exit came at or before it). A half day
  (an early close) is no entry day, the suite's rule; open positions are still marked and closed.
- **Exits, checked at every five-minute bar from the bar after entry:** the position's mark P&L
  (each leg at its mid, against the entry fill with its slippage, fees aside) at or above +$250
  closes it at that bar; at or below
  -$1,000 closes it at that bar; otherwise it closes at the 11:30 bar (or, when that bar lacks its quotes, the first bar after it
  that day) of the first session 60 or more calendar days after entry. A bar where any leg lacks a two-sided quote is not checked. The
  expiry is never reached (entry is at least 80 days out).
- **Fills and costs:** entry and exit at mid less the verdict fill (`fees.slippage_dollars`, an
  eighth of each leg's spread, capped at its share of the mid), and SPX fees per leg both ways
  (`core.fees`). An exit leg with no two-sided quote is priced adversely: a short at intrinsic plus
  its entry spread, a long at intrinsic less it, never below zero. Halfway to the natural fill and
  mid are reported beside the verdict, never judged.
- **Size:** one unit, +1/-2/+2. **Buying power** is the defined-risk maximum loss at entry, the user's
  choice: (2 x short strike - upper long - lower long) x 100 plus the debit, the loss with SPX at the
  lower long at expiry. Under portfolio margin it would be far less; that is reported, never judged.

**The baseline arm `bwb`:** `pl5`'s own entries, strikes and exit bars with one lower long instead of
two (a plain 1-2-1 broken-wing fly), so the two pair trade by trade and the difference is the extra
put alone. The video says the extra far put is the key; the yearly rule's hard years are
the years `bwb` lost, so `pl5` must beat bills in at least half of them.

- **Question:** does `pl5` earn more than the bill on its defined-risk capital, after costs, in most
  years and in the years the plain fly lost?
- **Where the edge would live:** a **risk premium**: short downside skew between the 30- and 3-delta
  strikes, sold far enough out that time decay pays before the market reaches it, with the extra put
  as cover for a fast fall. The win rate is not evidence: a +$250 target against a -$1,000 stop wins
  often by construction (payoff shaping), so only the net after costs is judged.
- **The rule: the kit's yearly rule** (`study.rule`, #1771) over one run of the whole history, with
  the declaration's date, 2026-12-07, as the cut. The history before it is judged on the three bars, and `pl5`
  passes only when:
  - the capital bar passes (net less the bill on its buying power, one-sided t at least 2.0, at least
    100 trades);
  - the tail bar passes (the 99th-percentile one-year drawdown under a year of mean net; per year
    from the sample, 10,000 resamples, seed 117);
  - the delta bar is **not applicable**: the declared deltas net to about zero at entry
    (-0.30 + 2 x 0.18 - 2 x 0.03), so the financed-delta rival subtracts nothing; the directional
    rival is read through the hard years instead;
  - it beat bills in a majority of its counted years (at least 20 trades) and in at least half of the
    counted hard years (years `bwb` lost);
  - Holm at 0.05 across the two arms on the capital bar;
  - at most 10% of eligible entries left unpriced in any part (`coverage`), or no verdict;
  - and, judged by the script beside the kit's block: the capital bar's t is at least 2.0 when the
    trades are first averaged per expiry (two slots on one expiry are near-duplicates, so a per-trade
    t overstates), and the capital bar still passes at 1.5x fees and slippage (each trade's fees and
    slippage scaled, its exit bar held). A kit pass that fails either is a fail.
  A pass is provisional: the forward part (60 stored sessions and at least 10 trades after the
  declared date) is read once against the history's reference, kill at z -2.0, drift at z -1.0.
- **Reported, never judged:**
  - `bwb`'s own bars, and `pl5` less `bwb` paired by entry;
  - the long run by year with the market each year (`study.longrun`);
  - holds where SPX ended below its entry against holds where it ended above;
  - the win rate, mean winner and loser, and each stop's overshoot past -$1,000 (bar to bar gaps);
  - the capital bar at mid, at halfway to natural and at 2x costs, on the same trades and exits;
  - buying power under a portfolio-margin reading (the worst loss over SPX -8% to +6% at each leg's
    entry vol), and the bill charge it implies;
  - the delta and expiry of every entry, and entries skipped for no eligible monthly or no
    two-sided leg.
- **Rival explanations, each with its check:**
  1. *A rising, calm market:* short skew far out is paid in a quiet uptrend and the span had a long
     one. **Check:** the year bar, including half the hard years; holds that ended below entry are
     reported apart.
  2. *Payoff shaping:* a tight target against a wide stop makes the win rate. **Check:** only net
     after costs over capital is judged.
  3. *Marking at the close hides intraday stops:* **Check:** five-minute marks from the long store;
     stops fill at the bar that crosses, and their overshoot is reported.
  4. *Near-duplicate trades:* two slots often hold the same expiry. **Check:** the expiry-averaged t.
  5. *Costs:* five legs both ways on a $250 target. **Check:** the pass must hold at 1.5x costs.
  6. *The span is the video's own:* **Check:** none in history; the forward part decides, and the
     verdict says the history pass is provisional until then.
- **Declared limits:**
  - The store starts 2020-01-02 (the tier's first session); the first entries need an eligible
    monthly there.
  - A trade still open at the store's last session is left out of that run and counted under `open`.
  - Five-minute bars miss a cross inside a bar; the fill is at the bar that shows it.
  - Delta from mids against the parity forward with a zero rate (`core.chaindelta`), as every
    history study does; at 100 days the forward carries the carry.
  - Strikes come from the whole chain the long store holds; a session the store lacks is skipped and
    counted.
  - The bill is the 3-month Treasury rate before each entry (`treasury.yield_before`); a gap over the
    stale bound stops the run rather than guess.
- **Coverage:** before any verdict, each history year must hold an eligible monthly with all three
  strikes two-sided at 11:30 on at least 90% of its stored full sessions (from the store's own rows);
  a year under that makes each arm the bars (the kit's and the script's) did not already fail no verdict, the short years named. The kit's `coverage` key then
  bounds unpriced entries.
- **Minimum detectable effect:** from the history run's spread of nets per trade, stated beside the
  verdict, so a no verdict reads "no edge larger than X". Not paired: the question is the arm against
  the bill, and `bwb` is its own arm.
- **Name split:** not applicable, one underlying.
- **Data and results:** `packages/backtest/scripts/pl5_hedged_bwb_item117.py` reads `SPX-long-5m.db`
  (the full set's long part, #1851) only through the windows its own plan names, the same windows
  the full set asks for, so its fetch steps finish at once where the set has fetched them. The smoke
  runs on the first 60 sessions' requests, whole, so a first entry can reach its time limit. Queued by
  the research queue's auto-queue (item 117 is the first it queues by itself). Licensed: results stay
  under `~/.cherrypick/data/backtest/results/research/item117/`, and this plan records the verdict
  without figures.
- **Decides:**
  - **A fail or no verdict:** the video's trade does not earn its capital after costs here. It goes on
    the not-worth-revisiting list with its reason; nothing is built.
  - **A provisional pass:** nothing is built until the forward part confirms it. Then a paper arm is
    proposed to the user (on the automations engine; the bwb module stays retired), at one unit,
    with this study as its reference. Nothing goes live from a study.

```register-row
{
  "title": "A video's hedged put broken-wing butterfly on SPX: does it earn its keep after costs, on the capital it ties up?",
  "legacy": false,
  "setup": "always-on, two slots, no entry signal; entry at 11:30 ET",
  "side": "bullish",
  "structure": "put broken-wing butterfly with an extra long put (1-2-2)",
  "window": "about 100 days out, held at most 60 days",
  "measure": "net per trade after fees and the verdict fill, less the 3-month bill on its defined-risk maximum loss, marked at five-minute bars",
  "expected": "the hedged fly beats the bill on its capital in most years and in at least half the years the plain fly lost, at 1.5x costs and with trades averaged per expiry",
  "sample": "SPX monthlies 2020-01-02 to the declared date from the full set's long store (five-minute bars, every strike); the video's own backtest covers the same span, so the history is not out of sample and a pass is provisional until the forward part is read",
  "rule": "Kit yearly rule over one run: capital bar t >= 2.0 on >= 100 trades, tail bar (per year from the sample, 10,000 resamples, seed 117), delta bar not applicable (deltas net about zero at entry); beat bills in a majority of counted years (>= 20 trades) and at least half of the hard years (years bwb lost); Holm 0.05 across pl5 and bwb on the capital bar; <= 10% of eligible entries unpriced. Judged beside the block: expiry-averaged capital t >= 2.0, and the capital bar passes at 1.5x costs; a history year with a priceable entry on < 90% of its full sessions is no verdict. Forward: 60 sessions, >= 10 trades, kill z -2.0, drift z -1.0.",
  "mechanism": "short downside skew between the 30- and 3-delta puts, sold far enough out that decay pays before the market arrives, with an extra far put against a fast fall",
  "card": {
    "purpose": "Test a trade from a reviewed video, a put broken-wing butterfly about a hundred days out with one extra far put, closed at a fixed profit, a fixed loss or a time limit.",
    "hypothesis": "Selling downside skew far out pays more than the bill on the capital the trade ties up, after costs, and the extra put carries it through the years a plain fly loses.",
    "hope": "To learn whether the video's high win rate is an edge or just its target and stop, judged on net after costs and on capital rather than on wins.",
    "if_pass": "Nothing is built at once: the pass is provisional until the weeks after the declaration are read. If those confirm it, a one-unit paper arm on the automations engine is proposed to the user.",
    "if_fail": "The trade goes on the not-worth-revisiting list with the reason, and nothing changes in any module."
  },
  "rivals": [
    {
      "explanation": "a rising, calm market pays short downside skew, and the span had a long one",
      "check": "the year bar, including at least half the years the plain fly lost; holds ending below entry reported apart"
    },
    {
      "explanation": "payoff shaping: a tight target against a wide stop makes the win rate",
      "check": "only net after costs over capital is judged"
    },
    {
      "explanation": "close-to-close marking hides intraday stops",
      "check": "five-minute marks; stops fill at the bar that crosses, overshoot reported"
    },
    {
      "explanation": "two slots often hold the same expiry, so trades are not independent",
      "check": "capital t averaged per expiry must also reach 2.0"
    },
    {
      "explanation": "five legs both ways on a small target",
      "check": "the capital bar must still pass at 1.5x costs"
    },
    {
      "explanation": "the history is the video's own backtest span",
      "check": "none in history; the forward part decides, and the pass stays provisional until it is read"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/pl5_hedged_bwb_item117.py"
  ],
  "tests": [
    "packages/backtest/tests/test_pl5_hedged_bwb_item117_script.py"
  ],
  "results": []
}
```

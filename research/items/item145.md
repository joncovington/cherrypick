# 145. A video's iron condor decision point: item 142's monthly condor rolled out on its tested side when the price reaches halfway to a short strike, against never adjusting

*Source: a 2026-12-13 review of a public interview on trading iron condors (notes kept local). The
trader's rules: 30-45 days out, 15-delta shorts, half the credit or out by 21 days, and a "decision
point": a price alert set at entry halfway between the price and each short strike. When it fires,
roll the tested side further out for a debit. Never move the untested side in. The owner asked for the
study on 2026-12-13, with entry IV reported beside, and confirmed it is read on risk taken. Declared
before any price is read for it.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` finds no rejected look-alike with
this structure and id. Items 59 and 63 (a 45-day IWM condor at 16 delta, half its credit or 21 days,
and a 7-day time stop on it) failed; neither adjusted. Item 113 bought back a short leg; item 53 tried
a time exit. Item 142 judges this study's `condor` arm on its own. Here it is the control, and the
question is only whether the roll adds to it.

- **Question:** on liquid names, does rolling the tested side of item 142's monthly condor out when
  the price reaches halfway to its short strike earn more on the risk it holds than never adjusting?
- **Where the edge would live:** cutting a loss while it is small. The roll buys back a vertical
  before it is deep in the money and resells one further out. **What would falsify it:** moves that
  reach the decision point mostly reverse, so the roll pays a debit and costs for nothing. Or the debit
  raises the risk faster than it saves loss.
- **The entry, both arms:** item 142's condor, unchanged. For each name and each standard monthly
  from 2020, at the close of the first session 45 calendar days or fewer before it: sell the put and
  call nearest 16 delta. Buy wings at the widest equal width at which the condor risks $350 or less
  at mid. No such width is a rule skip, counted.
- **The arms, on the same entries:**
  - **`condor`:** never adjusted.
  - **`roll`:** at entry, a decision point on each side: halfway from the entry forward to that
    short strike. At the first later close (before the 21-day session) whose forward is at or past a
    side's point, close that side's vertical. Open the same side's vertical with its short nearest
    16 delta, strictly further from the money than the old short, at the same width and expiry. Once a
    side, never on the untested side. No such strike, or either new leg not two-sided, is a refused
    roll: the side counts as decided and is held.
- **The exits, both arms:** marked at each close's mid (a leg unquoted keeps its last). Taken at the
  first close at which the position costs half its net credit or less, before the 21-day session.
  Net credit means the opening credit less what the rolls paid. Otherwise closed at the first session
  21 calendar days or fewer before the expiry. A position open at the last stored session is marked
  there and pays no close.
- **Risk taken (each arm's `bp`):** the width less the net credit, at its largest over the trade, so
  a roll's debit counts as risk. Every bar reads net on that risk.
- **Costs:** the broker's fees from `core.fees` and the suite's slippage model on every leg opened
  and closed, the roll's four included. 1.5 and 2 times the costs are reported beside.
- **Window:** one run from 2020-01-02 to the last stored session. One read, `RULE` splits `[]`.
- **Pass-or-fail rule** (`RULE` and `SPEC` in the script):
  - Each arm: the kit's capital, tail and delta bars on its trades. t bar 2, at least 100 trades,
    the tail at the sample's own trades a year with 10,000 resamples, seed 145. More than 10% of
    eligible entries unpriced is no verdict.
  - The roll passes only if, besides its own bars, its return on risk less the condor's is above
    zero, paired by entry, with t at least 2 over at least 100 entries (`paired_t_bar`).
  - A pass must hold in both name halves.
- **Coverage floor:** an entry chain below `storequality.meets`' floor (60% of quotes two-sided, 15
  strikes a side) is not entered and counts as unpriced.
- **Minimum detectable effect:** item 142's result is not read for this declaration. The smallest
  paired mean the sample detects at t 2 is reported beside the verdict
  (`roll_less_condor_return_on_risk`).
- **Name split (B9):** applies.
- **Reported beside, never judged:**
  - each arm by entry IV: the at-the-money call's IV at entry, in the lower, middle or upper third of
    that name's entries, and whether IV rose or fell by the exit, with trades, net and return on risk
    in each (`iv`);
  - the paired roll-less-condor difference in each of those cuts (`by_iv`);
  - rolls made and refused;
  - each arm under the cost stresses;
  - how trades closed and why entries were skipped.
- **Declared limits (B11):**
  - The names are today's options-tradable list (hindsight).
  - The IV thirds are cut over the whole sample, which no trader had at entry. They describe regimes
    and are not an entry filter.
  - Daily closes only: the alert fires at a close, not intraday, so the roll is later than a live
    alert.
  - The trader's extras are not modeled: the 15-delta short (16 kept, as item 142), adding a
    contract on the roll, rolling out in time, re-centring both sides, and the IV-rank, trend and
    earnings filters.
  - No earnings filter on either arm.
  - American exercise is not modelled.
  - Forward and deltas come from each chain at r = 0.
- **Forward check:** none at declaration. A pass changes a paper surface (below), and its forward
  check is declared in that change before it trades.
- **Data:** the names' end-of-day chains, one request per name and monthly from entry through its
  21-day session. These are the same paths as item 142, so the fetch is mostly already stored. The
  register, the Result and every result file stay under the home's data directory.
- **Decides:**
  - **The roll passing:** manage gets the decision-point alert on condors, and a paper arm in
    automations at a declared boundary, with its forward check.
  - **A fail or no verdict:** condors are held unadjusted to the exit rule, and the halfway roll is
    closed as a rule.

```register-row
{
  "title": "A video's iron condor decision point: item 142's monthly condor rolled out on its tested side when the price reaches halfway to a short strike, against never adjusting",
  "legacy": false,
  "setup": "variance-premium",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "monthly",
  "measure": "per name and standard monthly from 2020, item 142's 16-delta condor 45 days out with the widest equal wings within $350 of risk, taken at half its net credit or closed at 21 days; beside it the same condor whose tested vertical is rolled once a side, at the first close past halfway from the entry forward to the short strike, to the 16-delta short further out at the same width and expiry; each read on its net after core's fees and slippage over the width less the net credit at its largest",
  "expected": "rolling a side while its loss is small saves more than the debit and costs it pays, so the roll earns more on its risk than the unadjusted condor",
  "sample": "one run from 2020-01-02 to the last stored session, no split, judged once; options-tradable names; < 100 trades = no verdict; > 10% of eligible entries unpriced = no verdict; the roll passes only if it also beats the condor paired by entry; a pass must hold in both name halves",
  "rule": "RULE: splits [], the kit's capital, tail and delta bars per arm, t bar 2, min 100 trades, tail a year at the sample's rate, 10,000 resamples, seed 145; coverage max skipped share 0.10; SPEC paired_t_bar 2 on the roll's return on risk less the condor's; B9 name halves on a pass",
  "mechanism": "a condor loses most when a short strike goes deep in the money; closing the tested vertical halfway there and reselling it further out caps that loss early, at the price of a debit and four more legs",
  "card": {
    "purpose": "Find out whether a common condor adjustment, rolling the tested side out at a halfway price alert, earns more on the risk it takes than leaving the condor alone.",
    "hypothesis": "Rolling the tested side when the price reaches halfway to a short strike earns more return on risk than the same condor never adjusted, after costs.",
    "hope": "The roll beats the unadjusted condor on risk taken, in every IV regime, so condors get a simple mechanical adjustment.",
    "if_pass": "manage gets a decision-point alert on condors, and automations gets a paper condor arm that rolls at it, at a declared boundary with a forward check.",
    "if_fail": "Condors are held unadjusted to their exit rule, and the halfway roll is not used as a rule."
  },
  "rivals": [
    {"explanation": "the roll only moves risk around: its debit raises what the trade can lose", "check": "each arm read on the width less its net credit at its largest, so the debit counts; the roll is judged paired against the condor on return on risk"},
    {"explanation": "costs: the roll adds four legs", "check": "every net after core's fees and slippage, the roll's legs included; 1.5 and 2 times the costs reported"},
    {"explanation": "the roll only helps in one IV regime", "check": "each arm and the paired difference reported by entry IV third and by whether IV rose or fell"},
    {"explanation": "a few names or one crash carry the result", "check": "a pass must hold in both name halves; the tail bar reads a year of the sample's trades"},
    {"explanation": "survivors: today's tradable list", "check": "declared as hindsight; each entry still needs a chain that clears the coverage floor"}
  ],
  "scripts": [
    "packages/backtest/scripts/condor_decision_roll_item145.py"
  ],
  "tests": [
    "packages/backtest/tests/test_condor_decision_roll_item145_script.py"
  ],
  "results": []
}
```

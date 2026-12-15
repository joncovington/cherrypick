# 142. A monthly short strangle on liquid names against the same shorts with wings: does undefined risk pay for itself?

*Source: the owner's 2026 review of the real account's trade records (manage `trades`, 2026-12-13).
Trades with no defined max loss (short strangles and naked calls, mostly in the margin account) won
often and lost large. The proposed rule is no undefined-risk trades in the margin account. The
owner's calls of the same day: a 16-delta strangle about 45 days out, managed at half its credit or
21 days, against the same shorts with wings sized so the condor risks $350 or less; the
options-tradable names; one read from 2020, no split. Declared before any price is read for it.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` finds no rejected look-alike. MEIC's
studies read SPX same-day condors; none sold a monthly strangle on single names or set one beside its
condor.

- **Question:** on liquid names, does a monthly 16-delta short strangle earn over the bill on the
  buying power it holds, after costs, beyond its delta, without a tail a year cannot earn back? Does
  the same trade with wings within $350 of risk?
- **Where the edge would live:** the variance premium on single names and funds, sold at 16 delta on
  both sides. **What would falsify it:** the strangle's losses on large moves outrun its premiums (the
  capital or tail bar fails), or the condor's wings cost more than the tail they remove.
- **The entry:** for each name and each standard monthly from 2020, the first trading session 45
  calendar days or fewer before it, at its close.
  - Sell the put and the call whose deltas are nearest 16 (out of the money, deltas from the kit's
    `Chain`, Black-76 off the parity forward), each quoted with a bid. Neither: the entry is unpriced.
  - **Condor wings:** the widest width listed on both sides (the put strike that far under the short
    put, the call strike that far over the short call, both quoted, a zero bid allowed) at which the
    condor risks $350 or less at mid (the width less the credit). No such width: a rule skip for the
    condor, not an unpriced entry.
- **The exits, both arms:** marked at each trading day's close mid (a leg unquoted keeps its last
  mid), taken at the first close the position costs half its credit or less, before the 21-day
  session; else closed at the first session 21 calendar days or fewer before the expiry. A position
  open at the last stored session is marked there and pays no close.
- **The arms, on the same entries, each judged on its own:**
  - **`strangle`:** at risk, its Reg T requirement: the larger side's 20% of the underlying less the
    amount out of the money (at least 10% of the strike) plus that side's premium, plus the other
    side's premium.
  - **`condor`:** at risk, the width less the credit.
- **Costs:** the broker's fees from `core.fees` (open and close) and the suite's slippage model on
  each leg; 1.5 and 2 times the costs reported beside.
- **Window:** one run from 2020-01-02 to the last stored session, about 12,000 name-months by the
  calendar. One read, `RULE` splits `[]`.
- **Pass-or-fail rule** (`RULE` in the script), per arm: the kit's capital, tail and delta bars on its
  trades, t bar 2, at least 100 trades, the tail at the sample's own trades a year with 10,000
  resamples, seed 142. More than 10% of eligible entries unpriced is no verdict for the arm. A pass
  must also hold in both name halves (`name_half`); an arm that passes whole and fails a half is a fail.
  Two arms judged on their own; no Holm, each answers its own question.
- **Coverage floor:** an entry chain below `storequality.meets`' floor (60% of quotes two-sided, 15
  strikes a side) is not entered and counts as unpriced.
- **Minimum detectable effect:** no past study read single-name strangles, so there is no spread of
  comparable results to plan from. The smallest mean the read sample detects at t 2 is reported beside
  each verdict, and for the condor less the strangle on return on risk on the same entries
  (`condor_less_strangle_return_on_risk`).
- **Name split (B9):** applies, about 150 names.
- **Reported beside, never judged:** each arm under the cost stresses on the same bars; how trades
  closed; why entries were skipped, the rule skips apart; the condor less the strangle on the same
  entries; each name half's verdict.
- **Declared limits (B11):** the names are today's options-tradable list (hindsight; a name delisted
  or thinly traded in its early years is read anyway when its chain clears the floor); daily closes
  only, so a move within a day is not seen; American options and early assignment are not modelled
  (every trade closes by 21 days); the forward and deltas come from each chain at r = 0; a strangle's
  margin is held at its entry requirement, not re-marked as the underlying moves.
- **Forward check:** none at declaration. A pass changes a paper surface (below), and its forward
  check is declared in that change before it trades.
- **Data:** the names' end-of-day chains, one request per name and monthly from its entry through its
  21-day session (`plan` writes them; a 20-path sample and its smoke, the fetch of the paths not
  stored, the study). The register, the Result and every result file stay under the home's data
  directory.
- **Decides:**
  - **The margin-account rule:** if the condor passes and the strangle does not, or the strangle fails
    its tail bar, undefined-risk short premium stays off the margin account. A strangle that passes in
    both halves keeps it open as a sized choice.
  - **Either arm passing:** a paper arm in automations at a declared boundary, with its forward check.

```register-row
{
  "title": "A monthly short strangle on liquid names against the same shorts with wings: does undefined risk pay for itself?",
  "legacy": false,
  "setup": "variance-premium",
  "side": "neutral",
  "structure": "short-strangle",
  "window": "monthly",
  "measure": "per name and standard monthly, a 16-delta short put and call entered 45 days out at the close, taken at half the credit or closed at 21 days, marked at each close's mid, net of core's fees and the suite's slippage model; arms: the strangle on its Reg T requirement, and the same shorts with the widest equal wings whose condor risks $350 or less",
  "expected": "single names' implied volatility is priced above what they then move, so selling both sides at 16 delta earns over the bill on its buying power; the wings trade some of that for a capped tail",
  "sample": "one run from 2020-01-02 to the last stored session, no split, judged once; about 12,000 name-months over the options-tradable names; condor entries with no width within $350 are rule skips; < 100 trades = no verdict; > 10% of eligible entries unpriced = no verdict; a pass must hold in both name halves",
  "rule": "RULE: splits [], the kit's capital, tail and delta bars per arm, t bar 2, min 100 trades, tail a year at the sample's rate, 10,000 resamples, seed 142; coverage max skipped share 0.10; B9 name halves on a pass",
  "mechanism": "a short strangle sells implied volatility on both sides with no cap on the loss; the condor buys that cap back with wings, paying part of the premium",
  "card": {
    "purpose": "Find out whether undefined-risk short premium, the trades that cost the most in the 2026 review, earns its tail on liquid names, and whether the same trade with wings does.",
    "hypothesis": "A monthly 16-delta short strangle managed at half its credit or 21 days earns over the bill on its buying power after costs and beyond its delta, without a tail a year cannot earn back.",
    "hope": "The wings keep most of the premium while removing the large losses, so the condor is the better trade at the account's size.",
    "if_pass": "A passing arm gets a paper arm in automations at a declared boundary; a passing strangle keeps undefined risk open as a sized choice in the margin account.",
    "if_fail": "Undefined-risk short premium stays off the margin account, and hand trades there carry wings."
  },
  "rivals": [
    {"explanation": "a long or short delta in a trending market, not premium", "check": "the delta bar: each trade's net less its entry delta financed on the same capital"},
    {"explanation": "the strangle's tail, paid in a few large moves", "check": "the tail bar on each arm's own trades; the condor caps it and is judged on the same entries"},
    {"explanation": "a few names carry the result", "check": "a pass must hold in both name halves (B9)"},
    {"explanation": "costs: two or four legs opened and closed monthly", "check": "every net after core's fees and slippage; 1.5 and 2 times the costs reported"},
    {"explanation": "survivors: today's tradable list", "check": "declared as hindsight; each entry still needs a chain that clears the coverage floor"}
  ],
  "scripts": [
    "packages/backtest/scripts/strangle_vs_condor_item142.py"
  ],
  "tests": [
    "packages/backtest/tests/test_strangle_vs_condor_item142_script.py"
  ],
  "results": []
}
```

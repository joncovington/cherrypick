# 144. A PMCC-style call diagonal on liquid names every month, against a 16-delta iron condor, read on return on risk

*Source: the owner's 2026 review of the real account's trade records (manage `trades`, 2026-12-13).
Diagonals were the largest group of winning hand trades. The proposed rule makes them, with condors,
the core of the hand trading. The owner's calls of the same day: a PMCC-style call diagonal (long a
call near 70 delta about 90 days out, short a call near 30 delta about 30 days out, the short rolled
monthly), against a 16-delta iron condor at the account's risk; the options-tradable names; one read
from 2020, no split. Added the same day, before any read: two out-of-the-money diagonals, long the next
monthly's call and short the front's, at 35/15 and 40/10 delta, the debit at most 75% of the strikes'
width, closed before the front expiry. Declared before any price is read for it.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` finds no rejected look-alike. The
PMCC module's own studies read its screener's picks; none opened a diagonal on every liquid name each
month or set it beside a condor.

- **Question:** on liquid names, does a monthly PMCC-style call diagonal earn over the bill on its
  debit, after costs, beyond its delta, without a tail a year cannot earn back? Does a 16-delta condor
  at the account's risk in the same months? Which earns more on its risk?
- **Where the edge would live:** the short call's premium sold against a deep long call, the front
  month's time decay faster than the back's. **What would falsify it:** the diagonal's net is only its
  long delta in a rising market (the delta bar fails), or the long call's decay outruns the shorts'
  premium (the capital bar fails).
- **The cycle:** for each name and each standard monthly (the front) from 2020, the next monthly and
  the one after (the long month).
  - **`diagonal`:** at the close of the first trading session 30 calendar days or fewer before the
    front, buy the long month's call whose delta is nearest 70 (in or out of the money) and sell the
    front's call nearest 30 delta (out of the money), both two-sided. At the session before the front
    expiry, buy the short back and sell the next monthly's call nearest 30 delta (no such call or no
    chain: no new short, counted). At the session before the next monthly's expiry, close everything.
    A debit at mid is required; none is a rule skip. At risk: the debit.
  - **`otm_35_15` and `otm_40_10`:** at the diagonal's entry, buy the next monthly's call nearest
    35 (or 40) delta and sell the front's call nearest 15 (or 10) delta, out of the money, two-sided.
    The long's delta must land in 30-40 and the short's in 10-20, the short strike above the long, and
    the debit at mid at most 75% of the strikes' width; otherwise a rule skip, counted. No roll: both
    legs close at the session before the front expiry. At risk: the debit.
  - **`condor`:** at the close of the first session 45 days or fewer before the front, item 142's
    condor: 16-delta shorts, the widest equal wings at which it risks $350 or less at mid, taken at half
    its credit or closed at 21 days. No such width is a rule skip. At risk: the width less the credit.
  - Marks at each needed close's mid; a leg unquoted keeps its last mid. A position open at the last
    stored session is marked there and pays no close.
- **Costs:** the broker's fees from `core.fees` and the suite's slippage model on every leg opened and
  closed, the roll included; 1.5 and 2 times the costs reported beside.
- **Window:** one run from 2020-01-02 to the last stored session, about 12,000 name-months by the
  calendar. One read, `RULE` splits `[]`.
- **Pass-or-fail rule** (`RULE` in the script), per arm: the kit's capital, tail and delta bars on its
  trades, t bar 2, at least 100 trades, the tail at the sample's own trades a year with 10,000
  resamples, seed 144. More than 10% of eligible cycles unpriced is no verdict. A pass must also hold
  in both name halves. Four arms judged on their own; no Holm, each answers its own question.
- **Sizing:** each trade is one contract and is read on its risk; the account's $350 limit is not a
  skip, since the bars read return on the capital each trade holds. The diagonal's trades whose debit
  is $350 or less are reported beside (`diagonal_within_account_debit`), never judged.
- **Coverage floor:** a chain below `storequality.meets`' floor (60% of quotes two-sided, 15 strikes
  a side) at entry is not entered and counts as unpriced.
- **Minimum detectable effect:** no past study read single-name diagonals on every name, so there is no
  spread of comparable results to plan from. The smallest mean the sample detects at t 2 is reported
  beside each verdict, and for the diagonal less the condor on return on risk in the same cycles
  (`diagonal_less_condor_return_on_risk`).
- **Name split (B9):** applies, about 150 names.
- **Reported beside, never judged:** each arm under the cost stresses; how cycles closed (rolled or roll
  refused; take profit or 21 days); why cycles were skipped; the diagonal less the condor; the diagonal
  within the account's debit; each name half's verdict; each arm's trades by entry IV (the at-the-money
  call's IV on the long leg's expiry (the condor's front), in the lower, middle or upper third of that
  name's entries) and by whether that IV rose or fell to the exit, with trades, net and return on risk
  in each (`iv`).
- **Declared limits (B11):** the names are today's options-tradable list (hindsight); the IV thirds are
  cut over the whole sample's entries, which no trader had at entry, so they describe the regimes and
  are no entry filter; daily closes only; early assignment of the short call (before a dividend, say) is
  not modelled; the diagonal holds through earnings and the condor may, with no earnings filter on
  either; the forward and deltas come from each chain at r = 0.
- **Forward check:** none at declaration. A pass changes a paper surface (below), and its forward
  check is declared in that change before it trades.
- **Data:** the names' end-of-day chains: the front from entry to roll, the next monthly from entry to
  roll and from roll to close, the long month from entry to close, and the front again for the condor (`plan` writes them;
  a 20-path sample and its smoke, the fetch of the paths not stored, the study). The register, the
  Result and every result file stay under the home's data directory.
- **Decides:**
  - **The diagonal passing:** diagonals become a core hand shape, and a paper diagonal arm in pmcc or
    automations at a declared boundary, with its forward check.
  - **An OTM diagonal passing:** that shape becomes a core hand shape at the account's size, with a
    paper arm at a declared boundary.
  - **The condor passing:** condors at the account's risk stay a core hand shape, with a paper arm.
  - **A fail or no verdict:** neither is made a core rule; the 2026 diagonal result is read as a small
    sample, said so in the review.

```register-row
{
  "title": "A PMCC-style call diagonal on liquid names every month, against a 16-delta iron condor, read on return on risk",
  "legacy": false,
  "setup": "time-decay",
  "side": "bullish",
  "structure": "call-diagonal",
  "window": "monthly",
  "measure": "per name and standard monthly, a long call nearest 70 delta two monthlies past the front and a short front call nearest 30 delta entered 30 days out, the short rolled once to the next monthly's 30-delta call and the whole closed the session before that monthly, read on its debit; two out-of-the-money diagonals long the next monthly's call nearest 35 or 40 delta and short the front's nearest 15 or 10 delta, the debit at most 75% of the width, closed the session before the front expiry; beside them a 16-delta iron condor 45 days out with the widest equal wings within $350 of risk, taken at half its credit or closed at 21 days; net of core's fees and the suite's slippage model",
  "expected": "the short calls' premium and faster decay pay for the long call's decay, so the diagonal earns over the bill on its debit beyond its long delta; the condor earns the variance premium on its capped risk",
  "sample": "one run from 2020-01-02 to the last stored session, no split, judged once; about 12,000 name-months over the options-tradable names; cycles with no debit, an OTM diagonal outside its bands or over 75% of its width, or no condor width within $350 are rule skips; < 100 trades = no verdict; > 10% of eligible cycles unpriced = no verdict; a pass must hold in both name halves",
  "rule": "RULE: splits [], the kit's capital, tail and delta bars per arm, t bar 2, min 100 trades, tail a year at the sample's rate, 10,000 resamples, seed 144; coverage max skipped share 0.10; B9 name halves on a pass",
  "mechanism": "a diagonal sells the front month's faster time decay against a deep long call that holds most of the name's delta; a condor sells implied volatility on both sides with its loss capped",
  "card": {
    "purpose": "Find out whether the PMCC-style diagonal, the hand trade that did best in 2026, earns its keep on liquid names beyond being long the stock, and how it compares with a condor at the account's risk.",
    "hypothesis": "A monthly call diagonal rolled once earns over the bill on its debit after costs and beyond its delta, without a tail a year cannot earn back.",
    "hope": "Diagonals and condors both pass, so the hand trading can be built around them with confidence.",
    "if_pass": "A passing shape (the PMCC diagonal, an OTM diagonal or the condor) becomes a core hand shape and gets a paper arm at a declared boundary with a forward check.",
    "if_fail": "Neither shape is made a core rule, and the 2026 diagonal result is read as a small sample."
  },
  "rivals": [
    {"explanation": "the diagonal is long the stock in a rising market", "check": "the delta bar: each trade's net less its entry delta financed on the same capital"},
    {"explanation": "a few names or one rally carry the result", "check": "a pass must hold in both name halves; the tail bar reads a year of the sample's trades"},
    {"explanation": "costs: four to six legs per cycle", "check": "every net after core's fees and slippage, the roll included; 1.5 and 2 times the costs reported"},
    {"explanation": "the diagonal and the condor differ only in size", "check": "both are read on return on the capital each holds, and paired by cycle on return on risk"},
    {"explanation": "survivors: today's tradable list", "check": "declared as hindsight; each cycle still needs chains that clear the coverage floor"}
  ],
  "scripts": [
    "packages/backtest/scripts/pmcc_diagonal_vs_condor_item144.py"
  ],
  "tests": [
    "packages/backtest/tests/test_pmcc_diagonal_vs_condor_item144_script.py"
  ],
  "results": []
}
```

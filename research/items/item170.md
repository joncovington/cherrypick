# 170. A PMCC on liquid equity ETFs entered only when the daily RSI dips below 30, against the same PMCC every month

*Source: the owner, 2026-12-22. The SPY PMCC paper arms cost about $10,000 a lot, too much for the
account, and an XLF PMCC prices near $1,000. The owner asked for an XLF PMCC entered only when RSI dips
below 30, with entry frequency and rolls the session's call, and approved the design and success bar
below the same day. XLF alone gives too few RSI entries for the tail bar's 100-trade bootstrap, so the
owner chose to pool liquid equity ETFs on the same rule, XLF's result reported beside. Declared
before any option price is read for it; the entry counts were read from public daily closes only.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` finds no rejected look-alike. This is
**a retest of the PMCC shape with an entry condition added**: item 144 (a PMCC-style diagonal on every
liquid name each month) and item 148 (its OTM diagonals) failed, item 71 failed a LEAPS call held
alone, and item 5 failed pmcc's dynamic short delta. None entered on an oversold signal.

- **Question:** on liquid equity ETFs, does a PMCC opened only when the daily RSI(14) crosses below 30
  earn over the bill on its debit, after costs, beyond its delta, without a tail a year cannot earn
  back, and more on its buying power than the same PMCC opened every month?
- **Where the edge would live:** buying a deep call after a short-term selloff, when the fund tends to
  bounce, while the short call collects the higher premium the selloff left. **What would falsify it:**
  the net is only the long delta (the delta bar fails), dips keep falling (the capital or tail bar
  fails), or the signal adds nothing (the RSI arm does not beat the monthly arm).
- **The names:** the equity ETFs on today's options-tradable list (technicals `liquidity`) with daily
  bars in item 26's store from before 2013: EEM, EWZ, GDX, IWM, KRE, QQQ, SOXX, SPY, XBI, XLE, XLF,
  XLP. Left out: single stocks, leveraged and inverse funds, bond and commodity funds (TLT, IEF, HYG,
  GLD, SLV, USO, which move on other drivers), funds listed after 2012, and KWEB, SMH and URA, which
  have no daily bars in that store.
- **The signal:** Wilder's RSI(14) on each fund's daily close (item 26's series: the broker's close
  unless missing or over 1% from Yahoo's). An entry is the close of a session whose RSI is below 30
  after a session at or above 30, from 2013-01-02. After an entry, the fund takes no other until its
  RSI has closed above 40.
- **The position (both arms, the same rules):**
  - At the entry's close, buy the standard monthly call 150-210 days out (nearest 180) whose delta is
    nearest 84, and sell the standard monthly call 21-45 days out, expiring before the long, whose
    delta is nearest 39, at or above the long's strike. Both two-sided. No monthly in either window is
    a rule skip, counted; a debit at mid is required.
  - Each later session, the legs are marked at mid (an unquoted leg keeps its last mid). The whole is
    closed at the first close where its net (cash plus marks, before costs) is half the debit or more,
    or at the session the long is 60 days from expiry.
  - The short is rolled when it is 7 days or fewer from expiry or its delta is above 70: bought back,
    and the next short sold by the same rule that session. When none can be sold, the long is held
    alone and a short is tried again each session, counted.
  - At most three positions open per fund and arm; an entry over that is turned away, counted.
  - At risk (buying power): the debit at entry.
- **The arms:**
  - **`rsi_pmcc`** (judged): the position on each RSI entry.
  - **`monthly_pmcc`** (reported beside, the second bar's rival): the position at the close of the
    first session 45 days or fewer before each standard monthly, every fund.
  - **`shares_on_rsi_days`** (reported beside, never judged): 100 shares bought at each `rsi_pmcc`
    entry's close and sold at its exit's close, on the share price as buying power.
- **Costs:** the broker's fees from `core.fees` and the suite's slippage model on every option leg
  opened and closed, rolls included; 1.5 and 2 times the costs reported beside. Shares: `core.fees`'
  stock fee and a cent a share of slippage each way, no dividends.
- **Window:** one run from 2013-01-02 to each fund's last daily bar. One read, `RULE` splits `[]`.
  Public daily closes give about 260 RSI entries over the twelve funds by count, before skips and the
  three-open cap.
- **Pass-or-fail rule** (`RULE` in the script), on `rsi_pmcc`: the kit's capital, tail and delta bars
  on its positions, t bar 2, at least 40 positions (the tail bar's own bootstrap needs 100, so under
  100 is no verdict there), the tail at the sample's own positions a year with 10,000 resamples, seed
  170, the tail ratio 2.0. More than 10% of eligible entries unpriced is no verdict. **Then a second
  bar:** a pass must also have a higher annualised return on buying power (the sum of net over the sum
  of the debit times years held) than `monthly_pmcc`; otherwise it is a fail.
- **Sizing:** one contract a position, read on its debit; the account's size is not a skip. Debits
  differ by fund price, so the bars read return on the capital each position holds.
- **Coverage floor:** a chain below 60% of quotes two-sided or 15 strikes a side, at entry or at a
  roll, is not traded and counts as unpriced.
- **Minimum detectable effect:** the smallest mean the sample detects at t 2 is reported beside the
  verdict by the kit. Item 144's diagonal on every name is the nearest past reading; its effect is not
  carried here because its entry and holding period differ.
- **Name split (B9):** reported beside (each name half under the kit's bars), not required: at about
  half the positions, a half falls under the tail bar's 100-trade floor by construction.
- **Reported beside, never judged:** the monthly arm and the shares under the kit's bars; each arm
  under the cost stresses; each fund's own result (XLF's among them); the name halves; how positions
  closed (take profit, long 60 days out, last stored session); short rolls; skips and why; entries
  turned away at three open.
- **Declared limits (B11):** the names are today's tradable list (hindsight); daily closes only, the
  entry at the signal session's close, which a trader sees only at the bell; early assignment of the
  short call (before a dividend, say) is not modelled; dividends are not paid to the shares arm; a
  position open at a fund's last daily bar is marked there and pays no close; deltas come from each
  chain at r = 0; the funds overlap (SPY, IWM and QQQ move together), so the positions are not
  independent and the t bar overstates the evidence somewhat.
- **Forward check:** none at declaration. A pass changes a paper surface (below), and its forward
  check is declared in that change before it trades.
- **Data:** each fund's end-of-day chains for every path a position can read: the long monthly from
  entry to 60 days before its expiry, and every monthly a short could be held on in that span
  (`plan` writes them; a 20-path sample and its smoke, the fetch of the paths not stored, the study).
  The register, the Result and every result file stay under the home's data directory.
- **Decides:**
  - **A pass:** a paper `pmcc-etf-rsi` arm in automations on the passing rule, XLF first, at a
    declared boundary with its forward check.
  - **A fail or no verdict:** no RSI PMCC arm is added; the XLF PMCC stays a hand-priced idea.

```register-row
{
  "title": "A PMCC on liquid equity ETFs entered only when the daily RSI dips below 30, against the same PMCC every month",
  "legacy": false,
  "setup": "oversold-entry",
  "side": "bullish",
  "structure": "call-diagonal",
  "window": "monthly",
  "measure": "per fund, at the close of each session whose RSI(14) crosses below 30 (re-armed above 40), a long monthly call nearest 84 delta 150-210 days out and a short monthly call nearest 39 delta 21-45 days out, the short rolled at 7 days or past 70 delta, the whole closed at half the debit in profit or when the long is 60 days out, at most three open per fund, read on its debit; beside it the same position entered every month and the fund's shares over the same days; net of core's fees and the suite's slippage model",
  "expected": "buying a deep call after an oversold close catches the bounce, and the short calls sold into the selloff's higher premium pay for the long's decay, so the RSI arm earns over the bill on its debit beyond its delta and more than the same PMCC every month",
  "sample": "one run from 2013-01-02 to each fund's last daily bar, no split, judged once; twelve equity ETFs, about 260 RSI entries before skips; no monthly in either window or no debit are rule skips; < 40 positions = no verdict, and the tail bar's bootstrap needs 100; > 10% of eligible entries unpriced = no verdict",
  "rule": "RULE: splits [], the kit's capital, tail and delta bars on rsi_pmcc, t bar 2, min 40 positions, tail a year at the sample's rate, 10,000 resamples, seed 170, max_ratio 2.0; coverage max skipped share 0.10; then a pass must beat monthly_pmcc on annualised return on buying power",
  "mechanism": "short-term oversold funds tend to mean-revert, and a selloff lifts call premium; a deep long call holds the bounce while the short call sells the lifted premium",
  "card": {
    "purpose": "Find out whether a PMCC on cheaper liquid ETFs, such as XLF, earns its keep when it is opened only after an RSI dip, and whether the dip adds anything over opening it every month.",
    "hypothesis": "A PMCC opened after the daily RSI crosses below 30 earns over the bill on its debit after costs and beyond its delta, without a tail a year cannot earn back, and more on its buying power than the same PMCC every month.",
    "hope": "The RSI PMCC passes, giving a PMCC the account can afford with a tested entry rule.",
    "if_pass": "A paper RSI PMCC arm goes into automations, XLF first, at a declared boundary with its forward check.",
    "if_fail": "No RSI PMCC arm is added, and the XLF PMCC stays a hand-priced idea."
  },
  "rivals": [
    {"explanation": "the PMCC is long the fund after a dip, and the bounce is only delta", "check": "the delta bar: each position's net less its entry delta financed on the same capital; the shares over the same days reported beside"},
    {"explanation": "the PMCC earns anyway and the RSI entry adds nothing", "check": "the second bar: the RSI arm must beat the same PMCC entered every month on annualised return on buying power"},
    {"explanation": "a few funds or one rebound carry the result", "check": "each fund's result and the name halves reported beside; the tail bar reads a year of the sample's positions"},
    {"explanation": "costs: rolls every month on top of the open and close", "check": "every net after core's fees and slippage, rolls included; 1.5 and 2 times the costs reported"},
    {"explanation": "survivors: today's tradable list", "check": "declared as hindsight; each entry still needs chains that clear the coverage floor"}
  ],
  "scripts": [
    "packages/backtest/scripts/etf_rsi_pmcc_item170.py"
  ],
  "tests": [
    "packages/backtest/tests/test_etf_rsi_pmcc_item170_script.py"
  ],
  "results": []
}
```

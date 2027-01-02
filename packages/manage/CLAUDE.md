# cherrypick-manage — Operational Instructions

> Operating contract for the suite's daily **position-management evaluation**. Suite-wide context is
> in the root [documentation index](../../docs/README.md); the ruleset, its sources and the evidence
> behind each rule's evidence grade are in this package's [README](README.md).

Every trading day this package answers **what should happen to each position in the real account,
by which rule, and how sure is the ruleset** — the question that was being answered by hand, a
position at a time, with the rules re-derived each time.

**It is advice, and read-only.** It evaluates a snapshot file and writes only into
`~/.cherrypick/data/manage`, plus its own stream request (`stream_request.py`): the newest
evaluation's held legs, their underlyings, the benchmark and each cost-strike call (`costcall.py`) as quote-only `legs`, never `symbols`, so
the console can mark them live between runs. A re-run of a past session does not rewrite it. It has
no broker credentials and no network: the snapshot is taken by
the orchestrator's `manage` verb (`orchestrator/managesnap.py`: positions and balances, market metrics, trade history
per held name and for the whole account (`account_transactions`, v15, for the premium pace),
the XSP hedge chain, the quoted chain of each expiry holding a short strangle, the next quoted
expiries after each covered call, PMCC short, short put and put calendar's or diagonal's short
(`roll_out_chains`, v14, capped; `pmcc.py`, `wheel.py` and `deltaideas.py` price their rolls there
first, the first two falling back to the income reading), the broker's greeks
for each option leg held and the day's orders, all read-only; and from local files the income reading
and the held names' skate bands, copied as the band file states them, which `wheel.py` moves to
today's price, and each long call's entry-day close with the name's dividends and splits from the
technicals history store, which `pmcc.py` solves the long's delta at entry from, and every other
option name's last year of dividends, which `payoff.py` carries as its yield), which then runs
this package by subprocess. Nothing here places, closes, rolls or sizes an order, and no loop may
import it. The closing order an evaluation lists is what a person would enter, priced at mid.

## The artifact is the product

- `eval-<session>.json` — the evaluation, and the only thing any surface reads (the console's
  Live → positions and Live → portfolio tabs). Nothing downstream re-derives a verdict, a level or an evidence grade.
- `snapshot-<session>.json` — the snapshot it was judged on, kept so `reevaluate` can re-run a past
  session under changed rules and get the same answer twice.
- `marks-<session>.json` — between full snapshots (every 30 minutes, sooner after a fill or a change in held positions: the orchestrator's `manage.on_change`), the stream cache's quotes the
  snapshot was last moved to (`remark.py`, the orchestrator's `manage-marks` job, once a minute): held
  legs and spots re-priced through `core.legmarks`, nothing else re-read. Kept while that snapshot
  stands and removed by the next full one, so `reevaluate` and `check-roll` read the same quotes the
  evaluation did. The snapshot is never rewritten by a re-mark; the evaluation's `remark` block says
  when, against which snapshot and how many legs moved.

The legs `exclude.zero_dte_underlyings` leaves out are not dropped silently: each account's
`zero_dte` block (`zerodte.py`) splits today's fills on them into the live loops' (order
ids the loops publish, snapshot v16 `live_known_orders`) and the hand's, and reconciles the hand's
against what is held. It judges nothing; the console's Live → today hand row reads it. Legs that
expired on an earlier day (the broker lists them until it processes the expiry) are set aside in
`expired_held`, outside the reconciliation and not as a caveat. `pnl_source` (`pnlsource.py`) states
what the 0DTE trades and the positions each made against the change in net liq; the gap it cannot
explain is its own figure, never folded into a side.

- `exit-plans-<session>.json` — the exit plan of every trade in the day's income lists (`exitplan.py`).
  A pick is put through `evaluate_trade` as if opened that day and the plan is read off its levels, so
  never calculate a level a second way for the screeners. `lists_built_at` names the build it came from.
- `trade-records.json` — the real account's trade records (`traderecord.py`): origin by the loops'
  ledger copy (snapshot v22), shape and risk at entry, broker-cash gross, fees, settlement, net and
  return on risk. Started by `trades --apply`, then added to by each full evaluation; entry facts once,
  outcome once at close, never rewritten. A loop's ledger error or an account's history error records
  nothing for that account.
- `entry-plans.json` — the exit plan of each order placed by hand (`entryplan.py`), written once by the
  first full evaluation that sees it, for an audit later. One plan per opening order, never per joined
  trade; `timing` says `at_entry`, `late` or `backfill` (`entry-plans --backfill --apply`), and nothing may write `at_entry` for a plan made afterwards.
  Its levels are the evaluation's own (`exitplan.lines`); a same-day SPX or XSP order has a stop only. It
  changes no verdict.

- `exit-orders.json` — what was done with each closing order on a hand trade (`exitorders.py`): placed, moved
  (old and new prices) and how it ended, from the broker's order history (snapshot v23 `order_history`), so an
  order entered in the broker's own apps is there too. Events are added, never written over. The broker never
  says who cancelled, so `cancelled outside` means "cancelled, and not from the exit ticket"; rule out a replacement and
  the linked side's fill before calling anything that. A loop's orders are left out.

Each evaluated trade carries `exit_tickets` (`exitticket.py`): the closing order a person would enter at its
take profit or its stop, with contracts, quantities and net prices. It works out no level, so never price one
there: the lines are the saved entry plan's (`entry_plan_lines`, carried in the snapshot) or the evaluation's own.
Nothing here sends it. Whatever a loop holds, or might hold when a ledger or the history is unread, is not eligible.

The evaluation embeds the **effective ruleset** it was judged by, so a page read later shows the rules
of that day, not today's.

## Rules the evaluation enforces

- **A trade keeps one ID for life** (`tradeids.py`, store `trade-ids.json`, added to and never
  rewritten): matched by its orders, else by its exact legs, merged into the older on a join, provisional
  only with neither. It is assigned before the trade is judged, since `trades.<ID>` overrides are read
  over `positions.<SYM>`; the snapshot carries the store so re-runs and re-marks reproduce it. Never
  number a name's trades by position again.
- **A trade is its order chain.** `trade_grouping: order_chain` (`chains.py`) rebuilds the broker's
  chain from trade history — opening order and every roll — and takes its net cash as the basis; the
  positions endpoint's per-leg average price drops a roll's credit. A chain counts only when replaying
  its orders reproduces today's quantities; otherwise the trade falls back to `expiry_chain` (split by
  expiry, a diagonal's short kept with its long) priced from the open legs, labelled `open_legs`.
  Two joins: a short call alone in its chain and the long call the PMCC view links it to, when that
  link reconciles, are one trade (`grouped_by: "pmcc link"`), its basis every linked order; where the
  link does not reach (no reconciled link), a lone short call and the one lone long call covering it (later or equal expiry,
  lower or equal strike, its quantity), both reconciled chains and no shares on the name, are one
  trade too (`grouped_by: "covered call"`), its basis the two chains.
- **The ladder's shares are its own lots** (`ladderlots.py`). The broker's shares on a name, up to the
  ladder's open live lots there (snapshot v21 `ladder_lots`, the orchestrator's read-only copy of each
  real account's live ledger, matched by broker login and masked account), are one trade, `<NAME>-ladder`, built lot by lot and never
  from trade history: the broker cannot say which lot a sale closed. Each lot is marked at the bid, before
  fees (with no bid on the leg, a weekend or holiday, at the last session's closing bid: `ladder_closing_bids`,
  the paper loop's last good bid at or before 16:00 ET, named `closing bid` with its time); `to_target` is (target − bid) ÷ bid. No rule judges it: its action is `LADDER`. Shares beyond
  the ladder's count stay an ordinary shares trade, and both carry the mismatch (`broker N ≠ ladder M`).
- **A short call the shares cover is never judged as naked.** A trade of short calls alone, on a name
  whose shares cover every one of them, is a `covered call` (`_share_cover`): the rules in
  `COVERED_SKIPS` and the expiry close never judge it, and `covered_call.assigned` judges its
  call-away against the wheel basis, else the shares' chain cost, never the positions' open price.
- **Credit or debit is decided by the net open cost**, never by the strategy's name.
- **`None` is not zero.** An unpriced leg makes the trade `REVIEW` with no rule judged; a field with
  no input is null.
- **Every modelled number says so.** Max loss, downside and upside are Black-Scholes at each leg's own
  IV at the nearest expiry. They bound what a trade can still do; they are never a price.
- **A wheel cycle is linked, never guessed** (`wheel.py`). An assignment counts only when an option
  row and a share row match (side, contracts x 100, at the strike, within days, each share row once);
  a running cycle that does not replay to today's positions is `unreconciled`; shares older than the
  history have `basis_known: false`, never the positions' open price.
- **A PMCC is recognised, never assumed** (`pmcc.py`). The shape is a call diagonal; it is a PMCC only
  when the long's delta at entry clears the floor, or an intent says `"pmcc"`: `trades.<LONG CONTRACT>`
  for that PMCC alone, beating `positions.<SYMBOL>` for the name. A rolled long is a new PMCC and does
  not inherit its old contract's intent, but its money does: the chain runs back
  through a roll in one order, or one in two orders that `trades.<NEW LONG>.continues` confirms; an
  unconfirmed one is flagged (`possible_roll`), never stitched on a guess. That
  delta is recorded once from the first full snapshot after the fill (`entrydelta.py`, the store
  `entry-deltas.json`, never rewritten; each snapshot carries its rows' records so a re-run reads the
  same one), else solved from the fill and that day's close, dividend yield carried either way. A delta
  that cannot be solved is unknown and recognises nothing; a PMCC whose linked orders do not replay to
  today's legs gets a review only.
- **A question about intent is manage's, not a surface's** (`intentask.py`). Each trade a person can
  answer for (a naked short put, a call diagonal) carries `intent_ask`: the options its shape allows, the
  verdict under each, a suggestion with its evidence, and the config key an answer is written at. A surface
  shows it and writes the key; it never re-derives a shape rule, an option list or a key. A suggestion is
  never applied.
- **Past the stress limit nothing new is sized** (`candidates.over_stress`: a cash account's
  `portfolio.stress`). The candidates and the time spreads wait; hedges and delta ideas, which reshape
  the book, never do. The stress alone estimates a leg our model could not price, from the broker's
  greeks, and says so; every other reading still leaves it out and names it.
- **P&L is a mark.** Gross always; net of the chain's recorded fees where a chain reconciled, and null (never gross relabelled) where it did not.
- **The ruleset is data.** Every default value is in `src/cherrypick/manage/rules.default.json`, with a
  note on each, and the operator's changes in `~/.cherrypick/config/manage.json`; an override key the
  default lacks is reported, never applied. No default is written in Python and no read of one falls
  back to a number (`tests/test_rules_file.py`). A missing or unreadable shipped file stops the run.

## Changing a rule

A new rule needs: a block in `rules.default.json` with its `_comment` and `evidence` (one of `rules.EVIDENCE_GRADES`), an id in
`RULE_IDS` and a place in `RULE_ORDER` (the tie-break between rules naming one action), an action from the fixed
vocabulary (`ROLL_FOR_CREDIT`, `CLOSE`, `TAKE_PROFIT`, `ROLL_OR_CLOSE`, `CLOSE_LEGS`, `REVIEW`,
`SETTLES`, `HOLD`), a test that
shows it firing and not firing, and a README row with its source and the
outside evidence. Its grade states the kind of evidence, never a likelihood: `tested` needs a
published test or our own declared study behind it, `contested` when tests point against it, and say
where it came from. No number ranks rules: a recommendation is chosen by action, then RULE_ORDER.

Package guardrails, on top of the root's:

- **Advice only.** No order path, no credentials, no network; the orchestrator owns the broker read.
- **Deterministic.** A pure function of snapshot + rules; no AI anywhere in the verdict.

## Tool Reference

| Command | Purpose |
|---|---|
| `python run.py manage` (orchestrator) | Take the broker snapshot and evaluate it — what the 10:00 ET `manage-eval` job (and each `manage.also_at` run) runs. |
| `python -m cherrypick.manage evaluate --snapshot PATH [--rules PATH]` | Evaluate one snapshot file and store both. |
| `python run.py manage-marks` (orchestrator) | Move the day's stored snapshot to the stream cache's quotes and evaluate again — what the minute `manage-marks` job runs. |
| `python -m cherrypick.manage remark --overlay PATH [--rules PATH]` | Evaluate the session's stored snapshot moved to an overlay of quotes; stores the overlay, never the snapshot. |
| `python -m cherrypick.manage reevaluate [--session YYYY-MM-DD] [--rules PATH]` | Re-run a stored snapshot (latest by default), moved to its stored overlay, under the current or a trial ruleset. |
| `python -m cherrypick.manage check-roll --trade ID --close LEG ... --open LEG ... [--session YYYY-MM-DD] [--rules PATH]` | Judge a proposed roll of one trade against the latest snapshot before sending it: credit, shape change, shorts moving into the long's expiry, net-short coverage (shares held on the name cover its calls), breakeven, max loss and earnings. Verdict reject / risky / ok. |
| `python -m cherrypick.manage model --underlying NAME --leg LEG ... [--session YYYY-MM-DD] [--rules PATH]` | Model proposed legs on a held name against the latest snapshot (`model.py`): the payoff before and after, the legs' price (given, or at the IV index), vol, delta and theta, their worst case (unbounded for a naked call) and the candidate caps it would use. Prices a hypothesis; sends nothing. |
| `python -m cherrypick.manage trades [--session YYYY-MM-DD] [--year YYYY] [--apply]` | The stored snapshot's history as trade records, totalled by origin and shape with return on risk; `--apply` starts or adds to `trade-records.json`. |
| `python run.py exit-plans` (orchestrator) | Make today's exit plans if the income lists are newer, what the `manage-exit-plans` job runs every five minutes from the lists' time. |
| `python -m cherrypick.manage entry-plans [--session YYYY-MM-DD] [--backfill [--apply]] [--rules PATH]` | The saved exit plans counted by when they were made; `--backfill` shows one for each open hand trade that has none, `--apply` saves them (newest snapshot only). |
| `python -m cherrypick.manage audit [--session YYYY-MM-DD] [--year YYYY]` | Each saved exit plan against what was done (`audit.py`): fixed max loss, size, stop, last day, rolls. Writes nothing; what was not read is `unknown`, never a pass. |
| `python -m cherrypick.manage exit-plans --lists PATH [--rules PATH]` | One exit plan per trade in a day's income lists. Needs no snapshot. |
| `python -m cherrypick.manage rules [--rules PATH]` | Print the effective ruleset and any override that could not be applied. |

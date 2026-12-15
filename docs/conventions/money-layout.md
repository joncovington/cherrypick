# Trade histories and reports: one money layout

Moved from the root CLAUDE.md.

Every surface that shows a trade — console table, review fact set, report, notification — states money
the same way, so modules can be compared. Flies is the reference implementation;
`packages/console/docs/tables.md` holds the console specifics.

- **"P&L" means net, always.** net = gross − fees − settlement (− slippage, where charged as a cost). A
  gross figure is labelled gross.
- **Signed cash flow.** A credit received is `+`, a debit paid is `−`, on every entry and exit.
- **Whole-position dollars** (price × multiplier × quantity). The one per-share figure is the net
  price, and it says so (`1.25 cr` / `0.40 db`).
- **Rows add up.** entry + exit = gross; gross − every cost column = net. A surface derives what a
  ledger lacks so the identities hold, and never shows two figures that cannot be reconciled.
- **Costs are separate.** Trading fees (commissions, exchange) and settlement (exercise, assignment,
  delivery) are different columns. Where a fee total includes settlement, it is subtracted once; where
  the split was never recorded, the total stays in fees and settlement reads `n/r` — never a zero.
- **No fees recorded: the schedule's fee, reconciled later.** The fees a trade pays are known
  before it is placed, so a settled row whose fee was never recorded takes the fee schedule's figure
  until the broker's is written over it. MEIC's whole-row fee (`core.fees.ic_row_fee`) is the open
  fee, a close fee per close event and the settlement fee per in-the-money strike, the same charges
  the paper engine books; earnings fills a missing cost side from `core.fees`' schedule, with no
  slippage, except the exit of a position that ended at expiry, which paid settlement instead. Paper fees are modeled either way, so a filled paper row carries no marker. A filled
  live MEIC row carries `fee_estimated` (`core.floortotals.KINDS`): it counts in every total,
  comparison and forward reading, and only the live kill check leaves it out (`killcriteria`
  names it beside the rows with no net). A row the schedule cannot price (no per-side endings, a
  missing strike, width, settlement price, symbol or quantity) has no net: it reads `n/r`, and so
  does every total, average and win rate over it, never gross less $0. A row with no net is
  neither a win nor a loss. `core.ledgers` and `ROW_NET` apply the fill; `python -m
  cherrypick.core.feefill --db <ledger>` prints it for a reader outside Python, and the console's
  MEIC readers take it (`readers/meicFeeFill.ts`): a filled live row carries the `⚑ est. fee` chip in
  its fees cell and the arm's cumulative card its flag. The console's MEIC day series stop before the
  first day holding a row core cannot price: that day reads `n/r`, and so does every cumulative,
  drawdown and ratio from it on. The cumulative net
  card on a module's performance tab and on an arm's page stops each arm's line before the first
  session holding a trade with no net, and says so under the chart; the drawdown chart under it and
  the regime card's running net stop there too, each with its own line. The drawdown's figures
  (current, deepest, typical, days to a new high) still read every session. Flies and bwb write
  their fees in the statement that closes the row, so core and the console's flies and bwb readers
  subtract a missing fee as nothing; no settled row in either ledger lacks one.
- **Slippage is its own column and says which model it is.** Where the modelled fill already concedes
  it (flies, meic) it is inside gross — shown as a measure, never subtracted again. Where fills are at
  mid and slippage is charged as a cost (bwb, calendars, pmcc, curve, earnings) it is its own cost
  column, subtracted once, out of fees. A figure subtracted in one module and not another is never
  shown under one unqualified name.
- **Open and closed are different tables.** Open carries the entry side (and a mark, where recorded);
  history carries the exit, how it ended (`closed` / `settled` / `expired` / `assigned`), gross, costs
  and net. Cancelled and voided rows are in neither.
- **Fee drag** is fees ÷ premium collected, named that way.
- **Cost drag** is every cost (fees, settlement and slippage) ÷ the premium at entry, received or paid,
  over the trades that record both. Where a module mixes credits and debits (earnings) it is the only
  drag shown, and it says which rows it read.

This is a presentation rule. Recording a missing cost component in a ledger is not
measurement-affecting — it changes what a row *says*, not what the module did — so it lands
immediately, with a dry-run-by-default backfill where history can be recovered.

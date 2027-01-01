# Building an automation

The Builder is the console's page for making one automation without writing a config file. You pick a
trade, say when it enters, what it filters on, how it exits and how big it is, check that the paper loop
would accept it, replay it over past data, and save it switched off. Switching it on is a separate step
in its group. This page walks that path in order. [Strategy pages](strategy-pages.md#builder-automationsbuilder)
has the shorter tour of the same page.

Everything here is paper. The automations module has no broker, no credentials and no live path. Nothing
you do in the Builder places an order.

## What an automation is

An **automation** is one arm of the automations module: one configured variant, with its own name, trading
on paper. It states, in one entry of `automations.json`:

- the underlying and the expiry rule;
- its legs, and the rule that places each strike;
- when it enters (a time, an opening-range break, or a signal) and on which weekdays;
- the events it skips and the filters that must pass;
- its exits;
- its size and its limits.

Each automation belongs to a **group**, a set of like automations that you switch on and off together and
that can share a budget. An automation trades only when three things hold: its group is on, its own switch
is on, and its start date has come. A group that is off enters nothing, though it still manages and
settles what it holds.

"Arm" is the suite's word for a variant like this one. The page says automation.

## What writes and what only reads

| Part of the page | Effect |
| --- | --- |
| Opening, copying, every field you edit | Nothing is written. A draft lives in the page until you save; if you leave, the start page offers it back until you reload. |
| **Check it** | Reads. Asks the automations module whether the paper loop would accept the automation. |
| The sentence, the money and the graph | Reads. An example placed by the rules, no order. |
| **Would it enter now?** | Reads. Decides the automation as the paper loop would, writes no decision, no record and no order. |
| **Test it ›** | A link. It opens the automation's row in Backtest › library, where it is tested. |
| **Explore run**, **Find ideas**, **Try settings**, **Suggest variants** (in Backtest › library) | Queue a backtest or a search on the research queue. They write results under `~/.cherrypick`, never the config, and turn nothing on. |
| **Add and backtest** (an underlying outside the full set) | Queues data fetches, then this automation's run. Writes data and results, not the config. |
| **Use as reference** and **Unpin** | Write the `references` block of `automations.json` only. The paper loop reads nothing from it. |
| **Declare** | Writes a research register row. Not the automation. |
| **Test once on held-out** | Reads the later sessions for one declared idea, one time, and logs the use. |
| **Save, switched off** | Writes the automation into `automations.json` through the suite's config editor, with a backup, always switched off. |
| Switching on, in **groups** | Writes the group's and the automation's switches and start date. This is what starts paper entries. |

## Open the Builder

Open **Automations** and its `builder` tab, at `/automations/builder` (`g u` also opens it). It opens on a
start page with two parts.

![A new iron condor in the Builder: the five steps on the left, the Trade step open on its strategy cards, and the card that says what it will do](../images/automations-builder.png)

- **Start a new one** shows the strategies as cards, each with the shape it makes. Picking one starts a draft
  with its legs filled in; **Custom** starts one with none. A draft begins as SPX, entering at 10:00 on every
  weekday, one contract, and limits of one open and one a day. The page names it `my-automation`; change
  that first (lower case letters, digits and hyphens).
- **Open a saved one** lists the saved automations that are on, off or retired. Type any part of a name, a
  trade, a symbol or a group to find one. Each row says what its backtest found, or that it has none.

If you left a draft unsaved, the start page offers to pick it up. It is kept in this browser window only, and
only the last one.

### Reading a saved automation

A saved automation opens to read and is never changed in place, so its record stays true to its rules.

- On the left: its rules as a sentence, the most one contract can make and lose, and one graph. Chips say
  whether it is on, since when, what its backtest found (`then changed` when it was edited after), and whether
  it is ready to trade.
- On the right: every rule as a row, by section, each section marked `backtested`, `changed` (since its
  backtest) or `not backtested`.
- **Change a copy** starts a draft named `<name>-copy`. A copy is not backtested, whatever it was copied from.
- **Would it enter now?** asks the engine ([below](#would-it-enter-now)). The links open its own page, its
  tests, its group and its code.

## How a draft reads

Five steps, one open at a time: Trade, Entry, Filters, Exits, Size and limits. The list of steps says what
each one says now, on a wide screen; a tablet shows the names and a phone the numbers. A tick means you have
opened that step, not that it is right. **Next** and **Back** walk through them, and a click opens any.

Beside the steps (under them on a tablet or a phone) is **What it will do**: the automation as a sentence,
the most one contract can make and lose, one graph, and **Save, switched off** and **Check it**.

Each step has a **?** that opens a short note on what it means. After a check, a step says whether its part
is `backtested`, `changed` since its backtest, or `not backtested`.

Each line has a box or a choice where a value goes. The automations module words the lines, not the page, and
the Groups page shows the same words. A choice with a default shows the default chosen and writes nothing
until you change it. **More options** holds the settings a line leaves out, each in its own phrase, and says
how many are set. Every choice comes from the engine's own tables, so the form offers nothing the engine
would refuse by name.

**As code** shows the automation as text, for anything the lines do not lay out. The name, register label and
on/off switch are not in it: a save is always off, and a register label belongs to a study.

## Step 1: Trade

### Pick a strategy

The strategies are cards, each with the shape it makes: option, vertical, butterfly, broken-wing butterfly,
ratio spread, straddle, strangle, iron condor, iron fly, jade lizard, calendar and diagonal, then **Custom**.
Covered call is shown but waits for stock legs, and says so on hover. On a phone the cards fold to the one
picked, with **Change** beside it.

Picking one fills in the legs and the expiry. Each of its settings then has a row: buy or sell it, put or
call, which expiries, how the first strikes are placed (delta, % from the spot, standard deviations or
points), the width, and a broken wing's far wing or a ratio. Changing one rebuilds the legs at once and
keeps the expiry rule. A calendar or diagonal adds the far expiry and a close before the near one.

The page marks every strategy **a starting point**, not a recommendation. The automations module writes the
legs, by the engine's own strike rules, and never a trading rule of its own. Picking a strategy over legs
you wrote asks first (**Replace them** or **Keep my legs**).

### Symbol

**Trade on** is the underlying. It decides which chains and which data
the automation reads. A symbol outside the full set's underlyings that our data does not cover cannot be
backtested until it is added (see [Add an underlying](#add-an-underlying-to-the-full-set)).

### Expiry

**Expires** is the expiry rule: its kind, then its days.

- **dte** or **calendar**: the listed expiry that many calendar days out, within its tolerance.
- **market days**: the expiry that many trading days out.
- **at least**: the nearest listed expiry that many days out or more.
- **between**: the nearest inside the window, or the farthest when you prefer the last.

With `monthly` set, only standard monthlies count. **More expiry options** holds the tolerance, monthlies,
a far expiry (for calendars and diagonals) and a table of what each event is and when it next falls.

**Days** are the weekdays it may enter. **Skips** lists the events to skip by name, as tags, with **+ Add an
event**. A day carrying a ticked event is not entered. A day the event calendar has no data for passes and
is recorded as unknown, never read as quiet.

### Legs and strike rules

**The legs it makes** says each leg in plain words, "Sell 1 put, at 0.16 delta", "Buy 1 put, 5 points below
it", with the strike it lands on in the example. **Edit each leg** turns them into boxes. Legs are named L1,
L2 and so on, and a leg keeps its ID: a removed ID is not given again.

- **Action** is `STO` (sell to open) or `BTO` (buy to open). **Side** is put or call. **Qty** is the leg's
  contracts per structure, so a 1-2-1 fly is three legs.
- **Placed by** is the strike rule: by delta or premium, at the spot, the previous close, the open or the
  entry's level shifted by points or percent, from another leg, at the expected move or a standard
  deviation, at the opening range, or at a GEX strike. A leg that refers to another must come after it.
- **Match** is how a target meets the listed strikes: exact, nearest, above or below. Left at the default,
  the rule's own default is used.

An edited leg makes the trade your own: the strategy's rows go, and **Rebuild from …** offers to rebuild them,
after asking.

A structure whose sold leg has no bid is unpriced and skipped, never filled at a guess.

### The money and the graph

**What it will do** places the legs by the automation's own rules, as its decision would, and gives the most
one contract can make and lose, with a graph of what it makes or loses at each price when it expires. The
strikes you sell and buy and the price are marked. It is an example, at the middle of the bid and ask and
before fees and slippage, not a trade. A side with no limit says **no limit**. A calendar or a diagonal is
drawn at its first expiry, and its best result is a model's estimate.

A chip says where the prices are from: live quotes when the stream cache holds them, else the last session
our own recorder holds, at the first stored minute of the entry window. A later expiry is placed on live
quotes only. With no prices the graph is the rule's shape alone, each leg at its distance from the price or
at its delta, and no money is shown.

**On the chain ›** opens where each leg lands on that example's chain: a row per strike by its distance from
the one nearest the price, each side's delta, and every leg on its own side as the order that opens it
(`STO 2 · L2 · Short Put`).

## Step 2: Entry

An entry preset rail fills in the entry: time, trend and mean reversion, intraday, events, then
**Custom**. A preset made for the strategy you chose is marked **suits**. A starting point, never a tested
edge. Picking one over an entry you wrote asks first.

**Enter** chooses one of three kinds:

- **At a time**: a fixed time, for a window of minutes.
- **An opening-range break**: the first minute the spot breaks the opening range of that many minutes,
  above or below, until the latest time. It looks once and does not look again.
- **On a trigger**: a fixed time for a set number of minutes, or a signal's first firing inside a window,
  open for a set number of minutes after it (or until the window closes when left blank).

**Between** sets the window and when it enters. For a first automation, start with a time entry: it is the
easiest to read and to backtest.

A signal reads as its sentence. Its kind is grouped (indicators, price, the open, levels, calendar), and an
indicator is a pill (price, an average, VWAP, RSI, stochastic, MACD, volume, a previous high or low, the
opening range), each with its own settings, or a number. A signal reads bars of a set width built from the
minute trail, or completed daily bars when it is a daily signal (it acts today on yesterday's close). An
intraday signal reads earlier sessions too, so an indicator is warm at the open.

**Only if** adds conditions that must hold when it fires (`only_when`). **More options** holds the firing
rules (confirm, re-arm, once a session, no later than), the signal's own (warming its reading on earlier
sessions), daily bars and the bar width. **Edit as rule** shows the entry as the engine reads it,
editable.

A trigger's signal or an `only_when` filter can also be a reference to a saved version of a signal in the
signal library. The lines do not lay one out; write it under **As code**, naming the version.

**Cadence matters for backtests.** Paper reads every minute. A backtest reads every stored minute where our
data holds them, but for monthly expiries our history holds one end-of-day chain at 15:59. A time entry
whose window misses 15:59 there is counted "needs intraday" and never moved to the close. The form says so
beside a time entry that misses it.

## Step 3: Filters

Every filter must pass. They are listed in order and run before any leg is chosen (price filters, after the
legs). The first that fails stops the entry for that day, and the entry records which filter and the value
it read. A filter's minimum and maximum are inclusive: leave one blank to bound one side only, and the line
reads "at least" or "at most".

Each filter is a line (`VIX is between 14 and 30`, `RSI(14) is at most 30`). Under them, **Add a filter** lists
the rest by group with a line on what each reads: price move, trend, volatility, dealer positioning, the
trade's price, and other automations. Type in **Find a filter** to narrow it. An entry preset's filters land
here as ordinary lines. After **Check it**, a chip beside each filter the engine reached says what it read
and whether it passes.

What they read:

- **Market**: the move from the previous close in one day's sigma (from the previous close's VIX), change
  and gap, VIX level and change, moving averages, RSI and stochastic on completed five-minute bars.
- **Vol index**: the underlying's own vol index (VIX for SPX, GVZ for GLD) against its past closes or
  against realized volatility. An underlying with no index fails these.
- **Chain**: the GEX ratio and put total over a window of strikes, and the expected move.
- **Price**: the structure's mid, its whole bid/ask width, and reward over risk at the mid.

Each filter is a rule you chose, and enough of them can make any backtest look good on the past while
saying nothing about the future. Add one for a reason you believed before you saw a result, and expect each
to cut the number of trades.

## Step 4: Exits

It closes at the first exit reached. None set holds it to expiry. Start from the module's **Credit-trade
rules** (offered unless the trade enters for a debit) or **Hold to expiry**; anything else reads Custom,
and replacing your own exits asks first.

**Profit**, **Loss**, **Time** and **Events** each have a row with a switch and their exits as lines, more
than one where you want them: a stop at a multiple of the credit and a dollar stop together, say, and the
first reached closes it. The form reads from the legs whether the trade enters for a credit or a debit, and
does not offer a stop the trade cannot fire.

- **Profit**: a target, such as a share of the credit.
- **Loss**: a stop at a multiple of the credit, a percent of the debit, or dollars; a trailing stop.
- **Time**: days to expiry, minutes before expiry, and sessions held (`hold_sessions`), which closes in the
  last five minutes of the Nth trading session after the entry session. A half day counts as a session.
- **Events**: a forced close the session before a listed event.

**More options** holds the price, signal and guard exits: a touch of a level, a delta limit, a signal exit
(the entry's own lines), and holding every exit while the quotes are wide.

**Roll** is for an automation with a far leg and one open position at a time. When an exit you name (days
to expiry or time) comes due, it keeps the far legs, buys the near legs back at the mid and places them
again on the next expiry by their own strike rules, as a new row. Each roll closes the cycle with the exit
reason `roll`. A roll that cannot be made waits a tick, and at the near expiry's last minutes closes the
whole position.

Exits are checked in this order, the touch first: touch, avoid-events, the stops, the trailing stop, the
profit targets, the delta limit, the signal exit, days to expiry, minutes before expiry, sessions held.
Dollar rules read the open P&L at the mid, in whole-position dollars. A position held to expiry settles at
the posted close, at intrinsic value.

**Edit as rule** shows the exits as the engine reads them. It stays closed while the lines show everything
and opens by itself, naming what they cannot show, when the exits set something more.

## Step 5: Size and limits

**Size** chooses how many contracts each entry takes. A choice at the left of the line picks the mode:

| Choice | Line it writes | What it does |
| --- | --- | --- |
| **Contracts** | Trade N each time | The same count every time. |
| **Risk budget** | Trade as many as fit $X of risk | The most contracts whose maximum loss fits a dollar amount. |
| **Share of an allocation** | Trade as many as fit P% of $A | The most contracts whose risk fits a percent of an allocation. |
| **Group's allocation** | Trade as many as fit P% of the group's allocation | The same, from the whole of the group's allocation. Offered only when the automation's group has one. |

Under it sit **Compound** (on a share-of-allocation size), the **Limits** line, and **More options**
(the minimum, the caps, spacing between entries, one per expiry, and a step after a run of losses or
wins). Start with 1 contract until the paper record has run a while. The next section explains each
rule, with examples.

**Limits** are required and read with no fallback: **Most open** (`max_open`), how many positions it may
hold at once, and **Per day** (`per_day`), which is 1. The engine never assumes a default, so a mistake
cannot run without a cap.

Fills and fees are paper's, not set here. Fills are at the mid with the suite's slippage model, fees are
the suite's, and P&L is net at that fill, with fees, settlement and slippage each in their own column. See
[Reading results honestly](reading-results.md).

## Size and budget in depth

"Risk" here always means one thing: the structure's **maximum loss at the mid**, in whole-position dollars
(loss per share, times 100, times contracts). Every budget below is a budget of that measure. The
examples use round numbers: an iron condor with 5-point wings and a $1.50 credit loses at most $3.50 a
share, so **$350 a contract**.

### The size modes

- **Contracts.** `contracts: 2` is two contracts, whatever the risk.
- **Risk budget.** `max_risk: 500` takes the most contracts whose risk fits $500. At $350 a contract that
  is `floor(500 / 350)` = **1**. At $100 a contract it is 5.
- **Share of an allocation.** `allocation_pct: 5` with an allocation of $10,000 gives a budget of $500,
  which is again **1** contract at $350 and 5 at $100. Two caps trim it: `max_dollars` caps the budget in
  dollars (a $400 cap on the $500 budget is $400, which fits 1 at $350), and `max_contracts` caps the
  count (a cap of 3 turns the 5 at $100 into **3**). The percent is above 0 and at most 100.
- **Group's allocation.** `group_allocation_pct: 5` reads the whole of the group's allocation (below).

The engine floors the count to a whole contract. `minimum` ("never fewer than N") sets a floor on the
count; its default is 0.

Any mode can carry a **progression** (the **Step after a run** line): after each loss (or win) in a row
among the automation's own closed trades, latest first, the count steps by N contracts or doubles from the
rule's count, held between a **floor** and a **ceiling** you state. A trade the other way, or one that nets
exactly zero, ends the run and the count is the rule's again. A trade's outcome is its net P&L at the
verdict fill. Example: 1 contract, doubling after a loss, floor 1, ceiling 8. After two losses in a row the
count is 4; after the next win it is back to 1.

### Where the allocation comes from

An allocation is a dollar figure you state. The automations module has no broker and no credentials, so it
reads no account balance, and nothing derives a budget from the account for you. You choose it, in one of
two places:

- **On the automation**: `allocation` in its own `size`.
- **On its group**: the group's `allocation`, which the automation reads when it states none of its own.

A group's budget has three parts. They are set on the **Groups** page, beside each group:

- **Allocation**: the group's money, and the figure its percent and drawdown are read against.
- **Max risk**: a cap on the group's open risk at once, across its members.
- **Shares**: each member's percent of both, at most 100 in all. A member without a share has no slice of
  its own, only the group's cap.

Example: a group has an allocation of $20,000 and a max risk of $1,000, and gives member `a` a share of 50
and member `b` a share of 25.

| | Allocation it reads | Cap on its own open risk |
| --- | --- | --- |
| `a` (`allocation_pct: 5`) | 50% of $20,000 = $10,000, so the budget is $500 | 50% of $1,000 = $500 |
| `b` (`allocation_pct: 5`) | 25% of $20,000 = $5,000, so the budget is $250 | 25% of $1,000 = $250 |
| `c` (no share, `group_allocation_pct: 5`) | the whole $20,000, so the budget is $1,000 | only the group's $1,000 |

An `allocation_pct` size with neither its own allocation nor its group's is refused when the config loads,
and so is a `group_allocation_pct` size in no group, or in a group with no allocation, today or under any
change dated later.

### Group-wide allocation

The **Group's allocation** size reads the whole group allocation whatever the member's share. If the group
gives it a share, that share is then only a cap on its risk under the group's max risk. It never compounds:
a group's allocation is fixed. The Builder offers it only to an automation whose group has an allocation,
unless the size already says it.

### What members hold together

Besides its budget, a group can limit what its members do together. These are set on the Groups page
beside the budget:

- **Entries a day**: the most entries the members make together in a session.
- **Most open**: the most positions they hold open together.
- **Same bet**: `one per symbol and side`, or `one per symbol, side and expiry`. An entry is skipped while
  the group already holds a position on that symbol leaning the same way (and on the same expiry, for the
  second). A structure leans by its payoff at expiry: a short put spread is bullish, a short call spread
  bearish, a calendar or an even-winged iron condor neutral, and neutral matches neutral.

Each blank limit means any. A refusal is recorded under its own rule, worded "the group's entries a day",
"the group's most open" or "the same bet", and the `groups` drill-in counts each. Once a group has run, its
budget and limits are read-only, so its record keeps the budget each session ran on: a change is dated and
starts from the next session. A backtest replays one symbol, so a group spanning symbols counts only that
symbol's members there.

Group caps on risk are hard. The count is cut to fit the group's open risk under its max risk, and the
member's under its share of it, and no `minimum` lifts it back over them. Example: the group's max risk is
$1,000 and its members already hold $800 open. A new entry at $350 a contract has $200 of room, which fits
**0**, so the entry is refused as `group_risk`. With $400 of room it would fit 1.

### Compounding

Compounding is on a share-of-allocation size, and it belongs to that automation only. When **Compound** is set to "the allocation grows and shrinks with this automation's own closed results", the allocation it reads is
its allocation **plus the net P&L of its own closed trades** (at the verdict fill), floored at nothing.
`max_dollars` still caps the budget.

Example: 5% of $10,000 is a $500 budget. After closed trades that net +$1,000 it reads $11,000, a $550
budget. After closed trades that net -$10,500 the allocation is below nothing, and the automation sizes no
entry at all, `minimum` or not.

- It counts every closed trade, those from before you switched it on too, so the allocation is the capital
  the record began with. Turning it on after the automation has traded changes what its results mean; the
  Builder says how many trades it has already closed.
- A group has no compounding: the config refuses a `compound` on a group, and the group-wide size never
  compounds. A count or a risk budget never compounds.
- A backtest reads the closed trades of the automations in its own run, so a one-automation Builder run
  compounds on its own results. A compounding budget that shrinks after losses stops entering, which is why
  you read the run at one contract first.

### What the Builder shows

- **The hint** under the size line, once there is a percent, an allocation and an example worst case: "At
  the example's worst case of $350 a contract, 5% of $10,000 ($500) fits up to 1 contract." It reads the
  trade's shape example, so it moves with the legs. With compounding or a progression it says "to start
  with". If `max_dollars` or `max_contracts` held the count down, it adds "held down by its caps". For the
  group-wide size it says "the group's $20,000".
- **A hint when the budget fits none**, below.
- **The compounding note**, once the automation has closed trades: "It has already closed N trades.
  Compounding counts every one of them, those before it was switched on too, so the allocation is the
  capital the record began with, and turning it on now changes what its results mean."
- **The Groups page**: each group's allocation, max risk, shares and limits, and a **suggested** allocation,
  the most its members not retired can have at risk at once. It sums, per member, the risk bound of one
  structure times `max_open`: a risk budget's dollars, or the width of a defined-risk structure times its
  contracts. A member sized by a percent of an allocation, one whose wing is placed by delta or percent, or
  one with no bound has none, and the suggestion is then blank with the reason named.
- **A budget from pinned runs**: once every member has a run pinned as its reference, the Groups page can
  also suggest a max risk (the most the members held at once over the sessions every run covers, rounded up)
  and each member's share, and says the worst fall an allocation would have had to absorb. **Use these
  shares** applies them. It is a suggestion; nothing applies it for you.

### When the budget is too small for one contract

If the budget fits no whole contract and the size sets no minimum, the automation does not enter: the
decision records the reason `size`, and the Entries step "its size" shows it. The Builder warns first: "At
the example's worst case of $350 a contract, 2% of $10,000 ($200) fits none, so it would not enter unless
a minimum is set."

If a **minimum** of 1 or more is set, it enters that many anyway, past the budget, and the hint says so: "At the
example's worst case of $350 a contract, 2% of $10,000 ($200) fits none, but its minimum of 1 still
enters, past the budget." A minimum lifts the count over the
size's own budget only. It never lifts it over a group's max risk or a member's share of it, and an
allocation compounded to nothing sizes no entry whatever the minimum. A group cap that leaves room for
none gives the reason `group_risk`.

### How a backtest sizes

A backtest sizes exactly as paper does, with the same `sizing` rule over the structure's maximum loss at
the mid, the automation's own progression and compounding over the closed trades of its own run, and the
group's budget as it stood on each session. Two things differ from paper:

- A sized run uses the saved size and the saved group's caps, and reads only the automations in its run.
  A run is for one automation, so a group's caps count only that automation's own positions.
- **one contract** replays it at one contract with its group's caps set aside. The saved automation is
  untouched, the run is marked `one contract`, and it is never pinned as the reference or read for a
  group's budget, Find ideas, Try settings or variants. Use it first: it says whether the trade works,
  before the sized run says how the sizing behaves.

## Check and Save

**Check it** asks the automations module whether the paper loop would accept the automation: every setting
known, every value of the right kind, every leg placeable. It lists each problem, or says **no problems
found**, marks each step, says whether our data covers a backtest, and answers **Would it enter now?**. A
pass says the automation will run. It says nothing about whether it will make money.

**Save, switched off** runs the same check and, if it passes, writes the automation through the config editor
into `automations.json`, with a backup of the previous file, and opens it to read. It is always off, so
building never starts trading by accident.

If the name is already saved, the page asks first: "NAME is already saved. Saving replaces it". It lists
what would change and, if the automation was on, says it will be off afterwards. **Replace it, switched off**
confirms. Its trades and runs stay with the name, and its register label stays as stored. Typing a new name
saves a new automation.

## Would it enter now?

This decides the automation now, the way the paper loop would, on today's stream cache and a read-only copy
of the paper ledger. A draft is decided as it stands. It lists every check the engine read, in order, with
what it read and what it needs. The engine stops at the first check that says no, so that one says **stops
it** and the rules behind it say **not reached**. When it would enter, it shows the price at the mid and the
legs as an order chain. Without a quote, it says why it could not decide.

It writes nothing: no decision, no register row, no replay record, no order.

## Run a backtest

A backtest replays the saved automation through the same engine paper runs, over past data. Read it as one
possible past, not a forecast. The suite judges an idea only through a research item whose test and pass
bar are written down before it runs.

A saved automation is tested in Backtest › library, not in the Builder. **Test it ›**, at the
foot of its card, opens the library's **Hand-built** tab with the automation's row open
(`/backtest/library?tab=hand-built&automation=<name>`). The tab lists every saved automation that is
not retired. Everything from here to "Declare a change as
research" is on that row's **Test it** panel.

### Is there data for it?

For a saved automation, a line at the top of the panel says whether our data covers a backtest over the last
year, or names the nearest store and why it falls short, or that none of our stores holds that kind of
expiry. A time entry whose window holds 15:59 reads the end-of-day chains; any other reads minute data. A
store written the next morning is a session or two behind; up to five trading days behind still covers, and
the run ends at the store's last session. A rule allowing any expiry needs weeklies, which only the vendor
holds, and where monthlies would be covered, the line says so.

Our own recordings are asked first. Where they fall short and the licence allows new work, the vendor's
store is offered instead, and the line names it and says the result is licensed: it stays on this machine
and shows only while licensed results may. See [Research and backtests](research-and-backtests.md) for the
licence rule.

### Add an underlying to the full set

For an underlying outside the full set that our data does not cover, **Add it to the full set** shows what
the addition would fetch (requests and sessions, from a year back by default, at the vendor tier's requests
at a time). **Add and backtest** queues those fetches on the vendor's queue and this automation's run after
them, so one click runs through to a result. One click adds at most 300 sessions, and only while the licence
allows new work. A longer span is added by hand with the full set's script. The data and the result are
licensed.

### Explore run

**Explore run** queues one run of the saved, unedited automation on the research queue. Beside it:

- A window picker. Each choice is a span one store holds for every part of the automation: the last year,
  and everything that store holds, ours first. A thin span (about three days a week) says so, and sessions
  it lacks are skipped, not filled.
- **one contract**, which replays the automation at one contract with its group's caps set aside, without
  saving a copy. Read that first: it says whether the trade works, where a sized run also moves with its
  sizing (a compounding budget that shrinks after losses stops entering). A one-contract run is marked, and
  is never offered as the reference or read for a group's budget, Find ideas, Try settings or variants.

Explore run is not offered until the automation is saved and unedited, and when every block is already
backtested or our data does not cover it; hovering the button says which. It is descriptive: no
verdict, no label moves, nothing turns on.

**Declare…** and **Promote to paper** sit beside it, disabled. A study is declared from a result (below),
and turning an automation on is its group's switch or a hand edit.

### Pre-flight

Before it replays, a **pre-flight** reads a few sessions of the window on each weekday the automation
trades. It checks whether the expiries resolve, the strikes are listed, the legs price, one contract fits
the size, and the legs are held at the close before expiry. A check that fails on most of those sessions
stops the run at once. Its reason is on the failed line in the run list, with **Run anyway** beside it,
which queues the run again over the window and sizing chosen above. A run replayed past the pre-flight is
marked as such on its card.

### How long it takes, and a reboot

A run waits on the research queue behind earlier work, including the full set's fetch. A long span of
minute data can take many minutes, and a search or grid, which replays the automation many times, waits
longer. The run list shows each queued run with its state (`queued`, `running`, `failed`).

A run cut short, by a restart or a reboot, resumes: its book is saved as it goes, and a retry over the same
inputs on the same code carries on from where it stopped. If the code changed in between, it starts over.

## Read the result

The panel's **versions tried** chip counts the versions tried on this data. It is there on purpose:
explore runs are not trials, so a study declared later should name how many versions were looked at
first. One list holds every run of the automation, newest first: explore runs, idea searches, settings
grids and variant batches, each with its status. A finished explore run shows its time, what it changed
from the run before, its trades and its net after fees and slippage. **Open result** opens its card.
On a finished idea search, settings grid or variant batch, **Open result** shows that one in its block
under the list in place of the newest.

The card opens with chips (explore, descriptive, not a verdict; one contract; licensed) and warnings:

- **Few entries**: the run entered under half the sessions open to it, naming where most of the rest were
  lost.
- **Replayed past the pre-flight**: the store could not price most entries.

Then, in order:

- **Tiles**: P&L (net of fees, settlement and slippage), net at mid (the same trades filled at mid, so P&L
  before slippage, as context), trades, sessions entered of those open to it (a session its own rules
  passed over is not counted against it), per trade, win rate, max drawdown, and net over drawdown. A tile
  counts trades settled at a floor, where a far leg was held to expiry at its intrinsic value.
- **P&L over time**: the cumulative net, with a gross line and drawdown you can toggle.
- **By year**: gross, fees, settlement, slippage and P&L, with net at mid and drawdown. On every row, gross
  less fees, settlement and slippage equals P&L, and the years add to the total.
- **How it holds up**, read from the same trades and never a verdict: how much the 5 best days carry and
  what the other days average; P&L per trade with fees and slippage at 1.5x and 2x; the drawdown range when
  the trades are reshuffled, beside the actual one; and how many quarters were profitable, counting only
  quarters with 10 or more sessions.
- **Fills and closes**, the first things to compare with another backtest: P&L at mid, at the suite's
  slippage and at stress slippage side by side; each kind of close with its trades and P&L, and how each
  was read (from quotes, settled at the print, estimated, or settled at a floor); and the exit rules it ran
  with.
- **Why sessions were skipped**, in the driver's own reasons, and **what this run changed** from the one
  before.
- **The trade log**: entered, closed, exit, legs, and each money column.

A card reports what it could not read in these places: the skipped-session reasons, the closes read from
estimates rather than quotes, a pre-flight that failed, and entries under half the open sessions. A run
over licensed data shows only while licensed results may.

### Pin a run as the reference

**Use as reference**, on a finished run in the list, pins that run as the automation's backtest reference.
Its own page then sets each paper trade and the running net against it ("Is it working?" on the page for
`/automations/automation/<name>`). The pinned run has **Unpin** in place of the button, and its row in the Hand-built tab reads "reference pinned". The
yardstick moves only when you pin another run, never when a new run lands. Pinning changes nothing the
automation trades.

## Ideas, settings and variants

Three tools search a finished run for changes worth declaring. None changes the automation. Each needs a
run of at least 120 sessions traded at the saved size, and each fixes its split when it is queued, two
thirds of the way through the run. The search reads only the sessions before the split; the later sessions
are held out.

### Find ideas

**Find ideas** tries entry filters from a short fixed menu: the prior close's VIX, RSI, trend or move in a
band, VIX over realized volatility, the opening gap, a weekday or an event day, alone or two at once.
Skipping days raises P&L only if those days lost, so a filter is scored by what it skips. The table shows
each filter's share of days skipped, the skipped days' net per day with its interval, the P&L it would have
gained, and that gain after the search's own luck is taken off. It also shows how the filter ranks against
random filters across the whole menu, whether its neighbouring bands agree, how many of four folds it lost
in, and whether the days it keeps still pay at 1.5x costs. The head of the table says how many were tried
and how many survive the multiple-testing corrections (Holm and BH).

### Try settings

**Try settings** asks which exits and width to use. It replays the automation beside the same automation
with one setting changed: a stop at 1, 1.5, 2 or 3 times the credit (or at 25, 50 or 75% of a debit), a
profit target at 25, 50 or 75%, a close 15, 60 or 120 minutes before expiry (7, 14 or 21 days on a later
expiry), the width at half, one and a half or twice, and each exit it already sets switched off. Each
setting is a full replay, so a grid takes queue time. A setting is scored by what it changes: each
session's net with it, less the automation's own. A setting that changed too few days, or that the check
refused, is named as not scored.

### Suggest variants

**Suggest variants** hands the automation's rules to an AI model and asks for up to five changes to try,
each with the reason it might help. The model sees the automation's settings, what its schema allows, what
Find ideas and Try settings already cover, and what was tried before, and never a figure from any run. A
variant the check refuses, one that needs other data than the run read, or one that repeats the automation,
a grid setting or an earlier variant is listed as refused with why. The rest are replayed beside the
automation and judged by the grid's own rules, with every variant ever tried on that run counted against
chance, so each later batch has more luck to beat. A variant that changes one number or time is also
replayed a step either side, and must not be a lone peak. Ideas the schema cannot express are kept as
words, untested.

This tool needs Claude Code on your machine; the model is `advisor.deep_model` in `config.json`. The call
and the replay are two rows on the research queue, and a failed call holds the replay.

### Reading the tables

Every row is a hypothesis, never a change. Each table gives the same checks: the change per day with its
interval, the gain and the gain after the search's own luck is taken off, the rank against random changes,
the neighbours' agreement, folds gained, and whether it holds at 1.5x costs. Read a pass as a reason to
test further, not a verdict.

## Declare a change as research

A row that passes every check offers **Declare**. It asks for its mechanism: one sentence, words only, on
why it might hold. The orchestrator then writes its research register row with the split fixed, and the
declared row shows its item number (`item N`), with the row as drafted behind a fold. Its card is on the
studies board. If the register write failed, the row says it is declared in its result but not yet in the
register, and offers **Declare** again.

Once declared, **Test once on held-out** reads the later sessions for that one idea, one time. Every use of
the held-out part is logged, and each panel says how many times it has been used. A filter the later part
cannot detect reads **Not testable on our history**; others name the checks they missed. The result lands
on the automation's own page under **Changes**.

A variant that passes is a reason to save it as an automation, switched off, and paper-test it. It is
never a verdict. Declaring changes nothing the automation trades. See [Research](research.md) and
[Research and backtests](research-and-backtests.md) for how a declared item is judged.

## Save it, then switch it on

1. **Save, switched off.** The automation is in `automations.json`, off, with a backup.
2. **Test it ›**, then **Explore run** in Backtest › library, over one contract first, to see whether
   the trade works at all.
3. **Add it to a group.** Open `/automations/groups` (**Its group ›** on the saved automation goes there). In
   the group's drill-in, **+ Add automations** brings it in. A new group starts off.
4. **Switch it on.** Switch the automation on in its group, and the group on if it is off, then **Review**
   and **Save** in the bar along the bottom. **Review** lists each change and asks the automations module
   what it does to trading: who starts, who stops, and anything starting that failed its research.
   An automation that starts with something not ready gets an amber chip in the bar and its three
   readiness chips in the Review: no finished explore run of it as saved, no reference pinned, or a skip
   label the calendar cannot answer for today. They are warnings. Nothing is blocked, and Save works as
   it would without them. The same chips sit at the top right of the automation's own page and its page
   in Groups, and each row of a group's members has one chip that says `ready` or counts what is not.
5. **Start date.** Anything switched on starts today when today is a trading day and its first entry window
   opens more than ten minutes (the stream lead) from the moment of saving, else the next trading day. A
   group starts today only when every automation it switches on would. You can set an automation's own
   start to any later date.

The orchestrator ticks the paper loop every minute and reads the file each tick. An automation switched on
in the file by hand works the same way, but the Groups check is safer: it sets the start and refuses an
automation that is retired. If you share the machine with a resident loop, restart it after edits, since a
resident loop reads the config at start.

Adding an automation to a group with a budget changes that group's risk: its positions count against the
group's caps, and a group's budget that was not sized for it is a caution on the Review.

## How it shows on the Automations pages

Once saved, the automation appears on every Automations tab by name, with no other change:

- `groups`: its switch, state (on, waiting on a start, off by its group or off by its own switch), its
  share, and its research verdict.
- `summary` and `entries`: whether it was entered, pending or missed each day it was due, and the check
  that blocked it.
- `positions`, `history`, `decisions`, `performance` and `costs`: its trades and money columns, as for any
  other automation.
- `vs backtest`: its paper record against the run you pinned as its reference. An automation with no pinned
  run says so.
- Its own page, `/automations/automation/<name>`: **The rule** (the plain-English sentence with each
  block's backtest label and a **View in Builder** link), **Is it working?**, **What it did**, **Entries**,
  **Sessions ahead**, **Today's conditions**, **Changes** and **Decisions**.
- Compare's `arms`, `calendar` and `portfolio` tabs.

The first week of paper is a description, not a result. Read [Strategy pages](strategy-pages.md) and
[Experimenting with arms](experimenting-with-arms.md) before judging it, and stop an arm that is not
earning its place.

## Common errors

| What you see | What it means |
| --- | --- |
| "Not saved as it stands:" with a list | **Check it** or **Save, switched off** refused it. Each line names the setting and why. Fix each and check again. |
| "The automation is not a JSON object." | The JSON text under **As code** does not parse as an object. |
| "Could not read the saved NAME to compare, so nothing was changed." | The page could not read the saved copy to show what a replace would change, so it saved nothing. |
| "every block is backtested already" | No block is unbacktested, so there is nothing for an explore run to add. |
| "our data does not cover it (see the coverage above)" | No store holds the data this automation reads. The coverage line names the nearest store and why it falls short. Switch to monthlies, change the entry time, or add the underlying to the full set. |
| `needs intraday` | A time entry outside 15:59 on end-of-day chains: the store cannot price it. Paper is not affected. |
| A failed run with **Run anyway** | The pre-flight found that most sessions could not be priced. The failed line gives the reason. Fix the rule, or run anyway to read it with that caveat. |
| "Few entries: …" | The run entered under half the sessions open to it. Read the skipped-session reasons. |
| "Its symbol has no stream settings" (in **Would it enter now?**) | The automations module has no stream window for that underlying. |
| "There is no paper ledger on this machine yet" | The paper loop has not run here, so there is no ledger to read. |
| "There are no prices to decide on" | The stream cache holds no usable quotes right now (out of hours, or the streamer is down). |
| "The automation as edited would not load" | The edit has a problem the check would list. |
| "The engine took no decision" | **Would it enter now?** could not decide, and gives a detail. |
| A strategy card that is grayed out | Covered call waits for stock legs. |
| **Rebuild from …** in place of the strategy's rows | You edited a leg, so the trade is your own. Rebuild, or keep your legs. |
| "Not testable on our history" | The later sessions cannot detect that idea. It is not a failure of the filter, only a limit of the data. |
| "N licensed result(s) not shown" | A run read the vendor's store and licensed results are not on. |

For the suite's general failures, see [Troubleshooting and recovery](troubleshooting.md).

# Live

The Live page is where real money is shown, and it places, changes and cancels no order. Its one write,
off unless you turn it on, is the arm-for-today switch on a loop's card (see [today](#today)). It has six tabs: `/live/today`, `/live/positions`, `/live/portfolio`, `/live/wheel`,
`/live/pmcc` and `/live/flies` (the last only in the detail view, since flies is retired). Opening the
console lands you on `/live`, which shows the first tab. Older bookmarks still work: `/live/manage` goes
to positions, and `/live/execution` and `/live/meic` go to today, where MEIC has its card.

## What you see

### Two kinds of tab

The tabs answer two different questions, and the difference matters.

- **Your real account.** `positions`, `portfolio`, `wheel` and `pmcc` are four views of one thing: the
  daily evaluation of every trade in your broker account, written by the manage package on trading
  days. It is off until you switch on "Daily position evaluation" on Config's `rules` tab. It runs at
  `manage.at` (10:00 ET) and at any further times in `manage.also_at`, and again when the account
  changes. The console only reads that file. The verdicts, the
  levels and the prices are the evaluation's; the page shows them. `today` also reads it, for its
  broker positions card. Held legs are re-priced from live quotes between evaluations where every
  leg has a fresh one; the verdicts and levels are never re-judged, and with no fresh quote the
  evaluation's figure stands.
- **More than one account.** If you have connected a second broker login, the four account tabs show
  an account select in the header: the first (main) login's account by default, another by name, or
  all accounts. The choice is `?acct=` in the address and holds as you move between the tabs. With
  one account there is no select.
- **The suite's own live loops.** `today` has a card for each loop (MEIC, and the ladder when it is
  on): whether it is armed for today, what it has open and what it has settled, with the day's net over
  all of them on top. These are trades the suite placed itself, on a day you armed it. The retired
  `flies` keeps a tab of its own, its history.

The `pmcc` tab here is not the paper PMCC experiment: it reads the PMCCs in your real account.
Nothing on the other pages is real money unless a module is live and armed.

### The header

Under the page name, a chip sums up trading status. On the account tabs and `today` it reads
`none armed` or, say, `1 armed`, with `HALTED` added when the halt flag is up, and `needs attention`
when something wants you. On a loop's card it is that loop's own arm record, such as `not armed`. MEIC's, the ladder's and earnings' cards also carry a `dry run`, `live` or `unknown` chip, armed or not: a dry run builds each entry and checks it against the real account and sends nothing (a position already held is still managed), `live` sends real entries, and `unknown` means the loop's status could not be read. The card's ? explains it. The setting is `live.dry_run`, changed by hand in the module's config, never from the console.
On `flies` it is the pilot's. Hover for the detail. Each live loop is armed separately, which is why
one chip does not cover all of them.

![Live today: the loops' net, the broker positions, and the live loops](../images/live-today.png)

### today

Three questions, in order. **What needs attention?** has two cards. The first is the loops' report: the
net for today over all loops (every live loop in every real account, never a paper account), the gross, fees and settlement that add up to it, what is still open at
mark, and at its foot what is armed and whether the halt flag is clear. When items need attention, a chip
beside the net counts them and opens their list over the page, each with the loop, what is wrong and a link that scrolls to the loop's card.
The second is your broker positions: how many trades the evaluation says to act on, how many shorts
expire this week and how many report before they do, the first three to act on in the evaluation's own
order with their net P&L, and a link to every one on the `positions` tab. **How is each loop doing?** lists
every module with a live path that is switched on, each with its arm, its dry-run state and its net today.
Pick one and its card shows beside the list: net today and the gross, fees and settlement that add up to
it, open count, worst case, mark, a loss-breaker meter, entries and working orders, with a button to its
orders and every detail. For earnings the orders are its journal: what it picked, what it refused and
why, and the broker's dry run of each order. The page opens on the loop that needs attention, else the
first armed one, and the link in the address bar keeps your pick. Live results are read per arm and per symbol, never pooled: under the net, each arm and
symbol the loop traded or holds today is its own line with its own net, and the detail lists them in
full. A day that ran one arm shows one line, or none when the arm switch below already names it; a loop with nothing resolved or held shows none. A loop
that is switched off and holds nothing is not listed. **What was traded by hand?**
shows your own 0DTE trades, stated beside the total and never in it, and only on a day you made some
(or when something about them needs a look).

**The arm switch** is on a loop's card only while `live_arming` is `true` in `console.json`; it ships
off and the cards are then as described above. With it on, every enabled live loop's card shows an
"Armed for today / Not armed today" strip with a switch; a standing arm (the ladder's or earnings') reads "Armed until switched
off" and switching it off ends the standing arm. The strip sits at the foot of the card, under the
loop's figures. Switching on opens a dialog that shows the
loop's own readiness, then the disclaimer in full, then asks you to type `YES`; arming then runs on the
server and you can leave the page (an amber dot on Live in the rail and a notice tell you when it is
done). Switching off asks a plain question and stops new entries without placing an order. While the
halt flag is up the switches are locked, and arming never clears the halt. A loop whose module or live
switch is off, or a second MEIC login that is not enabled, shows a locked switch with the reason. How it works, and what it will not do, is in
[going-live.md](going-live.md#from-the-console-the-live-pages-switches). In the demo above, nothing is armed,
the net reads `n/r` and the MEIC card says `no ledger`, because no live session has been recorded.

### positions

![Live positions: the evaluation card with the account's figures, and a card for each trade](../images/live-positions.png)

The header says which evaluation you are reading: the session, the snapshot time and how old it is,
and the ruleset (the header names the ruleset only when it is the shipped default; the rest is under
its `?`, "This reading"). A line about live marks appears only when some trade has no live mark.
In the same card are net liquidating value (the account number is masked), the
per-trade budget, the size at which a trade is flagged for review, mark P&L and how many trades need
action. The per-trade budget and review figures show in detail view only. Asked for all accounts, the
page gives each one a card of its own.

Then a card per trade, such as `IWM-261019-1`: its action chip (`take profit`, `roll for credit`,
`hold`, `review`), its net P&L, how much of the credit is captured, days to the nearest short leg, and
the order chain that built it, each order with its legs and signed cash (puts before calls, each
from the lowest strike up). Open a card for the exit levels, the closing order a person would enter,
the rules that fired and the legs. Each rule carries an evidence grade, the kind of evidence behind
it: `mechanics` (follows from option mechanics or arithmetic), `tested` (a published test or our own
study supports it), `contested` (tests point against it or are mixed), `practice` (practitioner
doctrine, no test) or `ours` (our own rule, no test). It is not a probability. When two rules name the
same action, a fixed order decides: safety, sizing, stops, targets, time, then rolls. Filters are
`all`, `needs action`, `rolled` and `time spreads` (every calendar and diagonal, calls or puts); sorts
include P&L, days to the nearest short and needs action first. `Ruleset`, at the foot of the top card, opens the
settings the evaluation used, and `Pricing` beside it how trades are modeled. A gray `hold` asks
nothing of you; amber and red ask for a look.

Where a trade's legs cannot say what it is for, its card has a question under it: a naked short put
is asked "Is this put a wheel?" and a call diagonal "Is this diagonal a PMCC?". Each answer shows the
verdict the trade would get under it, and a suggestion is marked when the evaluation has evidence for
one (a wheel cycle on the name). One tap saves the answer for that trade alone; it is read at the next
evaluation, so the card does not change until then, and `Undo` puts the old value back. A put that has
no order chain yet has no stable ID to answer for, so its question points to Config.

A naked short put or a call diagonal has an `intent` tab when its card is opened (marked `?` while the question is open): the same question with each answer
beside the verdict the trade would get under it, the answer held now, and the config key it is written
to. An answer given there shows on the card, and a trade can be changed from it later as well as asked
the first time.

![A naked put's intent tab before it is answered: the question, each answer with its verdict, and the key it is written to](../images/live-intent.png)

### portfolio

![Live portfolio: the account figures and the income card](../images/live-portfolio.png)

The same evaluation read as one book, in seven questions: am I inside my limits, what happens if it
moves, which way am I leaning, where did the P&L come from, am I being paid enough, do I have room to
act, and what could I add.

**Am I inside my limits?** has one tile each for the stress loss, the largest name, delta, theta and
buying power (a margin account has no stress tile). One more tile appears while any other limit is past,
such as stock exposure, spread risk or the day's P&L. A tile past its limit has an amber edge. Click one to go to the card that explains it.

**The stress limit** (a cash account or IRA) is what every trade together would lose if SPY fell 20% and
volatility rose. The card lists the trades that make up the loss, and what the loss would be after each of
the next two expiries if nothing took their place. While it is over the limit, new ideas under what could I
add are held back, each saying where it would leave the stress. Nothing you hold is closed and no order is
placed; hedges and delta ideas stay. An "estimated" trade is priced from the broker's own greeks because
the suite's model had no price for it. A "not priced" one is left out, so the true loss may be larger.

**One name, one normal day** is what each name would cost you on an ordinary day for that name. A name
over the line is a warning only. To bring it down, roll or close part of that name's trade.

**Reports before it expires** lists the trades whose company reports earnings before the short expires,
and what each can still lose. Decide before the report whether to hold through it.

**P&L by source** splits the week, the month or three months into 0DTE trades and everything else, with
fees and settlement in their own columns. "Both sides" totals the trades with
their costs; with dividends and interest, the rows add up to the change in the broker's net liq. Any part they
do not reach is its own row, "not explained".

Index 0DTE trades are left out of delta, theta and the stress, since they settle the same day, and a chip
by the account figures says how many are open. Net liq and buying power still count them.

Theta, delta and buying power each sit over a line: the green part is where your
band allows it, the marker is where it is now, and the marker turns amber when it is outside.

Buying power is held to a limit that rises with VIX on margin; on a cash account or IRA it is a flat
total, and its stock, spread and stress parts are judged one by one. The table under it lists each limit
as what it is now against what is allowed, the ones you are outside of first and in amber. Click a date
under what expires when for the trades behind it. A card compares the suite's greeks with the broker's own.

What needs attention sits on the cards themselves, as chips at the top right of a card's head. Each
portfolio rule the book is outside of today is an amber chip on the card whose figure it judges:
theta and break-even on income, delta on direction, concentration on where the delta comes from,
buying power on room to act, a crowded expiry on what expires when, stress on the stress limit, a name
over its line on one name, one normal day, earnings on reports before it expires, and volatility
expansion and names moved apart on if the market moves. "outside band" joins them, and
room to act counts the limits you are outside of. A card with nothing wrong has no chip. Hover a chip, tab to it, or tap it for its hover card: the rule's reason, its evidence
grade, the names driving it, and the caveat that no published evidence stands behind these bands. The evaluation card's head does the same
for what qualifies the reading: closing marks, trades without a live mark, legs with no quote (red,
since they dash the day's P&L and net liq), a late or pre-open snapshot, a default ruleset or a rule
warning.

The risk matrix's **Ideas** link opens the ideas for the matrix in a lightbox, flagged there as
having no published evidence.

The direction card's **Ideas** link answers "how do I move delta without closing anything?". It
opens on two tabs, add delta and cut delta, with the one that moves you toward the middle of your band
first. Each tab lists the trades that drive your delta, then the rolls that would move it, largest
first, each drawn as the order you would enter:

- a calendar's or diagonal's short that you sell week by week, rolled to a different strike when it
  expires within a week (one with a monthly short is closed whole, not rolled);
- the untested side of a condor or strangle, moved toward the money in the same expiry;
- a poor man's covered call's short, rolled under its own rules: the width check must still pass
  and a small debit is allowed. Its driver row says it is a stock substitute, since its long delta is
  the reason you hold it;
- a new spread, last.

Each card shows the delta it moves and where that leaves you, the credit at mid and at the natural
price, theta and buying power. Amber chips flag what you would want to weigh: a rule in your ruleset
that is off, a trade already over its size budget, a roll that inverts a spread (with the collateral
it ties up), earnings before the new expiry. A line at the top adds every roll up. A roll the
snapshot has no quotes for is named rather than left out. Prices come from the last snapshot, so
re-check them before you trade; nothing here places an order.

### wheel

![Live wheel: the ledger and a card for each wheel cycle](../images/live-wheel.png)

Each wheel cycle on the account (puts sold, shares assigned, calls sold against them). The questions
are what needs a look, how much the wheel has made, and how each cycle stands.

What needs a look is one list: shorts near their strike, anything expiring within 7 days, the call at the
cost strike where assigned shares have none written, and any short put with no intent yet, which links to
the trade's `intent` tab on positions where it is answered. Each line says why it is there and how close it
is to the strike; the bar is full at the strike.

The ledger leads with the net, then the puts, calls, shares and dividends in it, with each month as a bar
beside them. A name at its foot opens that name's closed legs.

A cycle's card leads with its net. The line under it marks the stock's price against the breakeven (green
is above it) and the short's strike; the marker turns amber when the short is tested. Its history, money
and rules open from the links at its foot. In the
demo the ledger reads `$0.00` because no cycle has closed; the three cards below show the open ones.

The cycles open on `active`: what is running now (open, waiting for the next put, and any that does
not reconcile). The other choices are `open`, `waiting`, `complete` and `all`, each with its count,
plus an amber `unreconciled` while one exists. The two icons beside them switch between a card per
cycle and one row per cycle; a row opens its card in place. The state is kept in the page's address,
so a link opens on it, and the view is remembered.

What a figure leaves out is an amber chip at the top right of the card it concerns, with the detail
on hover or tap: on the ledger, the same name's legs from other trades (a PMCC, a spread), 0DTE legs and
spans entered mid-position; beside the cycle choices, cash-settled names such as XSP. The month bars have a legend under them.

### pmcc

Each poor man's covered call on the account: what needs a look, then a card per position. A card leads
with its net, every short sold against the long included, and what being called away would lock in. The line under them is the width check: the long's
net cost as a share of the width between the strikes, green up to the ruleset's thin mark, its marker
amber once the check is thin or fails. The shorts sold, the long and width, and the rules open from the
links at its foot. A position counts once its long
call was bought deep enough (the entry delta in your ruleset, 0.70 by default); one whose entry delta
is not known yet carries a `not decided yet` chip until it is. A call calendar or diagonal that is
not a PMCC is judged as a time spread, not by the PMCC rules, so it is not drawn here: the
`Not PMCCs` link in the header names them and opens the positions tab's `time spreads` filter. A
PMCC that needs action carries the action as an amber chip at its card's top right; hover or tap it
for the rule, why and its evidence grade. The proposed roll sits beside its figures, with its price, its
legs and what check-roll says of it. The two icons switch the PMCCs between cards and
rows. `Is it a PMCC?` lists each call diagonal still asked,
with the evaluation's suggestion and a link to the trade's `intent` tab on positions, where it is
answered. A PMCC's own card has the same choice in its `recognised` tab, on the `intent` row, while the
evaluation still asks; once answered the row says what is set and links to change it.

### meic and flies

`meic` answers can it trade today (arm, disarm time, halt flag, live gate and symbol, orphaned orders,
held orders), what is open (open iron condors) and how it has done. `flies` is the same for the flies
pilot, which is retired; its tab keeps the history and shows `module off`. Either tab disappears from
the rail once its module's live switch is off and nothing is open, working or owed settlement.

## How to read it

- **Real versus paper.** Live shows your account and live loops. A paper module's results are on its
  own page and are an estimate: paper is an upper bound, because fills in real life are often a
  little worse. See [strategy-pages.md](strategy-pages.md).
- **Money follows one layout** ([money-layout](../conventions/money-layout.md)). P&L means net:
  gross less fees less settlement. A credit received is `+` and a debit paid is `-`. Figures are whole
  dollars for the whole position, except a net price, which is per share and marked `cr` or `db`.
  Fees and settlement are separate columns. Where a cost was never recorded the cell reads `n/r`,
  never zero, and the total reads `n/r` rather than a number that looks complete. Where a figure is
  gross it says so: the `mark P&L (gross, before fees)` tile is gross, and each card's P&L is net.
- **An estimated fee is marked.** A MEIC live condor whose broker fee has not arrived yet carries the fee
  schedule's figure and an `est. fee` chip. It counts in every total, and the broker's figure replaces it
  when it posts. Only the live kill check leaves it out.
- **A mark is a mid, not a fill.** Open positions are valued at the middle of bid and ask. A closing
  order listed on a card is what you would enter, not what will fill.
- **After a trade the page updates by itself.** Prices move every minute. A fill starts a new
  evaluation about a minute after the last leg (several legs or orders close together are one run), and
  the account's held positions are checked every five minutes, so an assignment, an exercise or a
  transfer shows up too. No run starts within two minutes of the last one. The Discord post follows the
  list: it goes out when the trades needing action change (and on the day's first run), not on every
  run, and the post says what started the run. `manage.on_change` in the config turns this off or tunes
  it.
- **Check the age.** The evaluation runs at its scheduled times and whenever the account changes. If the newest is much older than the last scheduled time, the header
  turns red and says a run looks to have been missed. A snapshot taken before 9:30 uses the last
  close. A dash instead of a live mark means a leg has no fresh quote.
  A slow contract's quote can stand unchanged for a long time: it still counts as live while the
  leg's greeks keep updating, and the day P&L chip's card names the leg and the quote's age.
- **Net today is realised.** It counts only positions resolved today. The worst case is each loop's
  own measure and is never added up across loops.
- **The loss breaker** compares the day's loss to a limit; a tripped breaker stops new entries. `no
  limit` means none is configured, which is not the same as clear. MEIC's figure is gross.
- **The halt flag** is suite-wide. When it is up the header says `HALTED`, in red, and the rail shows a
  small red dot on the Live link (on the collapsed icon strip too), so a halt is visible from every
  page. It blocks new entries on every loop; open positions are still managed and closed. Clearing it
  arms nothing.
- **The flies order-alert daemon** shows in the top bar only when it needs a look: `alert daemon stale` or
  `down`, in amber. Fills are then noticed later, by the loop's own poll; nothing is lost.

## What to do

- **Most days, nothing.** If `today` says `none armed` and nothing needs attention, you are done.
- **When a trade is marked `take profit`, `roll for credit` or `review`,** open its card, read the
  explanation and the rule that fired, and decide. The suite will not do it for you.
- **If the snapshot is old,** check the top bar for the watchdog or manage before trusting any
  verdict.
- **To stop new live entries,** use the Halt button on the Config page (see
  [faq.md](faq.md#how-do-i-stop-everything-right-now)). The Live header will show `HALTED`.
- **Before arming a loop,** read *Going live safely*. Reading these tabs never arms anything.

For the frame around this page, see [console-tour.md](console-tour.md).

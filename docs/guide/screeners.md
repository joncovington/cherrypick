# Screeners

Screeners is where the suite lists candidates: names and option trades that fit a rule, shown for you to
judge. The page is `/screeners`, with nine tabs: `/screeners/earnings`,
`/screeners/board`, `/screeners/skate`, `/screeners/income`, `/screeners/credit-spreads`,
`/screeners/time-spreads`, `/screeners/jade-lizards`, `/screeners/debit-spreads` and `/screeners/valuation`. The first three are screens
of our own. The next six are lists of option trades, with fair value as the odd one out. (The older addresses
`/screeners/short-puts` and `/screeners/covered-calls` open the income tab on its own list.)

## What you see

Most tabs are one card with a title, a small amber flag, a `?` button and a `filter & sort` button
(puts & calls, credit spreads, time spreads, jade lizards, debit spreads and fair value keep their filters on
the page, below). Most show
trade cards (a card per name, with the order that would open it written out as legs) and a switch for rows
instead. Most tabs also have a session picker for earlier days.

![The skate tab: covered calls above a name's recent range, one card per name](../images/screeners-skate.png)

The screenshot is the skate tab. The flag, "not a tested edge", sits beside the title. Each card is a name
(here made-up ones such as AAA and BBB) and one proposed trade: the covered call, its strike and expiry, the
premium per contract as the big figure, the share of past days the name "skated" (stayed clear of the
strike) against the share the market implies, and the order as a leg with its bid and ask. `soft pass` means it clears the soft
thresholds.

### The screens

- **earnings** (`/screeners/earnings`) is the earnings calendar: every announcement in the next 30 days,
  by day. Each row carries the report time, our own direction read and its strength, IV rank, the expected
  move and a suggested spread with its legs. Windows `Today`, `Next 7 days` and `Next 30 days`. Open a row
  to see the name's past reports under it (the last 8 or 12, or every one held): each report's straddle,
  the reaction day's close, high and low, and a strip of totals.
- **signal board** (`/screeners/board`) is two cards, **bullish** and **bearish**: each name with a count of
  the methods that agree on that side (stage, sector rotation, the trend scan, analyst revisions), at a
  minimum count you pick. A tie has no side and is not listed.
- **skate** (`/screeners/skate`) shows covered calls above a name's recent range and cash-secured puts
  below it, for a seller who does not want assignment. Tabs `calls` and `puts`; a band choice (`fixed` or
  `by expiry`) decides which strikes drive the cards. A `both sides` chip marks a name whose best call and best put both pass every soft threshold, as the run marked it.

### The income lists

The list kept for each day is read at 2:45 PM ET and shows from about 3:10 PM. Puts & calls, credit spreads, jade lizards
and debit spreads can also be read again during the day: set the times in `market_report.income_refresh_at` (off by
default; `["10:45", "11:45", "12:45", "13:45"]` is suggested). Until the day's own list is ready, the page then
opens on the latest of these, marked `today so far`, with the time its prices were read. What fits your account and the exit
plans come with the 3:10 PM list. `refresh is late` means two in a row brought nothing, so the prices are older than they
should be. Lists read during the day are not kept as history.

- **puts & calls** (`/screeners/income`) has a switch between `short puts` and `covered calls`: for each name
  in the universe, the strike nearest 16 delta, priced at the working price. Put on the cycle monthly 45 to
  60 days out; call on the monthly 30 to 45 days out, for shares you hold.

  The first card counts the names each filter hides, with its switch beside the count: turn one off and those names
  come back, marked. Below it, pick a name to see what one contract makes or loses at expiry after the opening fee,
  the cash it ties up, its earnings date and its fair value. Where the skate run's strike for the
  name passes all its limits, a chip says so on the row; the picked trade shows what skate found. `Copy` copies the order in words, without a
  price: get a new one and place it yourself. A day built before fees were counted shows its credits before fees.

  ![The puts & calls tab on short puts: what each filter hides, and the list of names beside the picked put with its profit and loss at expiry and its exit plan](../images/screeners-income.png)

- **credit spreads** (`/screeners/credit-spreads`): chart setups that just entered, as spreads on the 30 to
  45 day monthly. A setup that points up is a put spread and one that points down a call spread. The first
  card counts what each filter hides, with its switch beside the count: thin spreads, earnings before expiry, setups
  where no width pays 30 to 40% of itself, and spreads that can lose more than your loss limit. The limit starts at
  $350 per contract; drag it to change it, and the page remembers. Where a narrower width would fit, a button shows it.

  Pick a setup to see what one contract makes or loses at expiry after the opening fee, and every width priced for it.
  Picking a width redraws the graph and the exit plan. Days built before fees were counted show figures before fees. The menu beside the
  order reads the list by another rule.
- **time spreads** (`/screeners/time-spreads`): the day's calendars and diagonals on names whose front week
  is priced rich to the back month, one row per name by its cheapest spread. The first card counts what each filter
  hides, with its switch beside the count: spreads that can lose more than your loss limit, and ones too big for
  your account. The limit starts at $300 per spread; drag it to change it, and the page remembers.

  Pick a name to see what one spread is estimated to make or lose on the day its first option expires, after fees,
  and every other spread on the name. The dashed line is the same trade if volatility has fallen 5 points. It is a
  model's estimate: the later option is still open that day. Days scanned before fees were counted show figures before
  fees and no graph.

  Many days have none. The page then shows how near the closest names came, how often the scan finds any, and a
  button to the last day that had some.
- **jade lizards** (`/screeners/jade-lizards`): a sold put near 0.25 delta and a call spread one strike wide
  whose credit covers the call spread, before the opening fee. On the monthly 30 to 45 days
  out. One row per name, in the form your account takes. A margin account takes the **put spread**, which also
  buys a lower put so the most it can lose is about $350. A cash account or an IRA takes **cash-secured** when it
  has the buying power: the put's cash less the credit, plus the call spread's width.

  The first card counts what each filter hides, with its switch beside the count. Two matter most: names with
  no form your account has the buying power for, and names whose credit does not also cover the opening fee, so they lose a
  little above the calls. Drag **Least kept above** to ask for more room: a
  slightly worse fill can take a few dollars.

  Pick a name to see its profit and loss at expiry on a graph, both forms side by side, and its money after the
  opening fee. When nothing fits, the page names the closest one and says what it missed by. Days built before
  fees were counted show figures before fees and no graph. A half day builds no list.
- **debit spreads** (`/screeners/debit-spreads`): the credit-spread tab's chart setups bought instead of
  sold, on names whose own IV rank is under 20, when options are cheap for that name. A long setup buys a
  call spread and a short one a put spread. The bought option is the one nearest 0.45 delta on the 30 to 45
  day monthly, and the sold one goes no further out than the strike nearest 0.25 delta. Before fees, each width
  can make at least what it costs.

  The first card says how many fit and counts what each filter hides, with its switch beside the count. A spread
  fits when one contract, with its opening fee, costs no more than your per-trade share of net liq (3.5% unless you
  set another) and no more than the buying power available. Each name shows the widest spread that fits. How full
  the account already is is not judged. With no account reading for the day, each name shows its narrowest spread,
  marked `not sized`. Spreads on a name that reports before expiry are hidden until you turn that switch off; a
  name with no known date stays, marked `earnings date?`.

  Pick a spread to see what it costs, its profit and loss at expiry on a graph, the other widths, how far the
  share must move to break even, and where the name's IV rank sits. If the share does not move, the whole cost is
  lost. Many days have no spread that fits: the page then lists the hidden ones with the reason for each, and
  links the last day one did. Days built before fees were counted show figures before fees and no graph, and are
  never the day linked. A half-day session builds no rows.
- **fair value** (`/screeners/valuation`): what each share price needs the company to do. The model works back
  from the price to the profit margin it would take, or the sales growth in the year after the last
  yearly report, and puts each name in one
  group: `Under the estimate`, `It has done this before` or `More than its best of five years`. Each group has a
  switch. `PMCC names` shows only the names your PMCC arms trade.

  Each row has a bar for the margin the price needs and a line at the company's best year. Pick a name to see its
  margin and growth year by year against what the price needs, the estimate beside the price, the cash the model
  expects, and how that adds up to a value per share. `Every input and its source` opens the rest of the model.
  Names the model cannot value, such as funds and banks, are counted by reason and hidden until you switch them on; the
  `PMCC names` list shows them.

On a new install, and on the demo, the earnings calendar, time spreads and fair value
tabs are empty until the first nightly runs have written them. They say what they are waiting for, for
example "No calendar written yet: the earnings-calendar job runs at 19:10 ET on trading days." The skate
quotes are taken at 12:00 and 15:05 ET, the income chains at 14:45 ET (list built at 15:10), and the board at
06:45.

### The exit plan

Every picked trade on the five option lists carries an **Exit plan** box. Read it before you send the order:

- **Take the gain**: the price to close at for the profit, and what one contract makes there.
- **Cut the loss**: the price to close at for the loss, and what one contract loses there. A covered call has none,
  because the shares carry the loss.
- **Out by**: the last day to hold it, moved to the next trading day when the market is shut. Under the day is the
  limit that set it: days left to expiry, days held, or the day before expiry a trade must come off.

The dollars are after the fees to open and to close. Hover a label, or press `?`, for how well tested its rule is.
`risks 2.5% of account` is the most one contract can lose against the value of your account; it turns amber past the
most one trade may risk. `can lose more` marks a trade whose only limit is the stop, which a gap can pass.
`earnings` and a date mean the name reports before the last day. The line under the order repeats the plan; `Copy`
leaves it out.

On a short put, choose `Premium only` or `Willing to own`. If you would take the shares there is no stop: the box
shows what they would cost you, the cash it needs, and the day to decide by.

Manage judges the trade by the same plan once you open it. The plan limits a loss. No test shows that it earns more.
Its numbers are manage's rules, which you can change in `~/.cherrypick/config/manage.json`.

Plans are made a few minutes after the afternoon lists, and with each time-spread scan. An older day has none, and
the box says so.

### Which tabs need Dolt

Dolt is the free local market-data store the installer can set up. **earnings**,
**signal board**, **skate**, **credit spreads**, **debit spreads** and **fair value** are built from it. If the technicals
engines are off because Dolt is not set up, those tabs say "The ... tab needs Dolt" and how to set it up:
run the installer again and say yes to the Dolt step, then the tab fills after the next evening's technicals
run. **puts & calls**, **time spreads** and **jade lizards** do not need Dolt (time spreads use broker reads
only; jade lizards use the afternoon income chains).

## How to read it

**These are candidates to judge, not signals.** Look at the amber flag on every card:

| Tab | Flag |
| --- | --- |
| earnings | `no edge in history` |
| signal board | `not a tested signal` |
| skate | `not a tested edge` |
| puts & calls | `no tested edge` (short puts), `not refuted, not an edge` (covered calls) |
| credit spreads, time spreads, jade lizards, debit spreads, fair value | `no tested edge` |

The `?` behind each flag gives the study it rests on. For example, the earnings screen's suggested spread
lost on risk over 2020 to 2026 and its direction read called the reaction about as often as a coin. The
screens are shown because they exist and are good for finding things to look at, not as advice. The lists
are in symbol order, never ranked by yield, on purpose: a yield order would read as an edge.

**The universe is options-tradable names.** The lists draw only from names the liquidity verdict calls
**tradable**: the name lists weekly options, its stock trades at least $100M a day, and its monthly options
are confirmed liquid (a tight at-the-money spread, and open interest and volume worth enough in dollars). A
**thin** name passes the first two tests but not the third, or has not been measured yet; "unconfirmed is
not liquid". A name that fails is **not tradable**: its chart may exist, but no screener lists it. Funds that
pass the same test are included. On the Setups watchlist the same verdict is the `Options-tradable` switch.

**Liquidity also shows on each trade.** A `thin` chip on a card means that trade's own option fails the leg
bars (each leg two-sided, its spread within the bars, enough open interest), so the `Liquid trade` filter
(`Too thin to trade` on puts & calls and credit spreads) hides it by default. A `Hide leveraged funds` switch on the income lists hides the leveraged, inverse and volatility funds; it starts off. An `unquoted` chip means there was no quote to judge, so it stays shown, marked.

**Other chips.** `fits` or `does not fit` is against your account's buying power (or, for calls, whether you
hold an uncovered 100-share lot). `earnings in the trade` warns of an announcement before expiry. A
`leveraged` chip is a daily-reset fund, which decays and gaps in ways its delta does not price.

**Prices are modelled.** Credits are at the working price from an afternoon reading. Re-quote before you
send anything; nothing here places an order. Money follows the suite's layout: one contract's credit or
debit, whole-position dollars, fees and slippage apart (see [money-layout.md](../conventions/money-layout.md)).

**Fair value is a description.** Cheap names did no better than rich ones in the test, so it is not a reason
to pick a name. Use it to see how much has to go right for today's price to hold, before you buy a long call or
sell a put that could leave you with the shares. Either the margin or the growth is enough on its own, so a name
can need more margin than it has ever earned and still be one that `has done this before`; its row then says
`growth would do it`. The list opens with the prices that ask least of the company, never the cheapest. A fund,
a bank or a property company has no estimate, which says nothing for or against it.

## What to do

- Use the screens to build a short list, then look at each name's chart (`/charts/chart`, at `1d`) and at the
  trade on the Live pages (see [live.md](live.md)) before doing anything with your own money.
- Leave the filters on until you know what they hide: the filter line says "n of m names" and counts each
  hidden group once, so you can see what you are missing.
- Check the session date and the quote time under the title. An old list is not today's.
- If a tab says it needs Dolt, decide whether you want it. Everything else works without it.
- Do nothing about an empty tab on a new install. It fills after its job has run.
- Do not read a long list as a lot of opportunity. None of these lists has a tested edge, so position size
  and risk limits matter more than the pick.
- To follow one skate trade from the screen to the finished wheel, see [income-trades.md](income-trades.md).

# The console at a glance

The console is the suite's one window: a page for each part of the suite, all inside the same frame.
This page explains that frame, which is the same on every page: the left rail, the top bar, the bottom
status bar, and the Help page at `/help`, with its FAQ at `/help/faq`. Opening the console's address
(port 5070 on your own machine) lands you on the Live page, `/live`.

## What you see

![The console's frame around a Live tab: the rail down the left, what needs a look and the view switch along the top, the futures and the ticker tape along the bottom](../images/live-today.png)

### The left rail

The rail lists every page, in this order: Live and the market reads (Reports, Charts, GEX, GEX panel,
Screeners), then a Modules section (MEIC, BWB, Earnings, Experiments, Automations, Ladder), then Research (Compare,
Backtest), then a Suite section (System, Help) with Config last. A page that is switched off
for your install drops off the list.

- **Collapsed by default.** It starts as a thin strip of icons. The `»` button at the foot opens it to
  show names, and `«` folds it back. A small amber dot on the Config icon means you have unsaved
  changes there.
- **The page you are on opens out into its tabs.** Its name becomes a heading, with its tabs listed
  beneath it. Clicking a tab keeps any date or arm choice you made.
- **Experiments** holds the paper-only experiments. While you are on one, it opens out under
  Experiments.
- **Search with Ctrl+K**, or the Search button in the top bar. Type part of a page, an arm, a study or a
  symbol, pick with the arrow keys and press Enter to open it. Searching never changes anything.
- **Press `?`** for the list of keyboard shortcuts, or hover a link to see its own. They are:
  - `g` then a letter goes to a page: `g l` Live, `g r` Reports, `g c` Charts, `g g` GEX, `g i`
    Screeners, `g m` Compare, `g b` Backtest, `g s` System, `g h` Help, `g o` Config, and
    `g u` the Builder (a tab of Automations).
    Press the second key within a second of the first.
  - A digit goes to a module: `1` MEIC, `2` BWB, `3` Earnings, `4` Experiments, `5` Automations, `6` Ladder. A module that is off
    leaves its digit unused; the others keep theirs.
  - `j` and `k` step to the next and previous tab of the page you are on, and stop at the ends.
  - Nothing fires while you are typing in a box.

### The top bar

From left to right:

- **What needs a look**: every part of the suite that is in error (red, with a warning mark) or in warning
  (amber), errors first. Nothing here means nothing is wrong. When there are more than fit, press `+2 more`
  for the whole list with what each one means. On a phone it has a row of its own.
- **The session**: `Trading day, open`, `Trading day, closed` or `Not a trading day`, from the watchdog.
  It does not appear until the watchdog has reported once. On a narrower screen it shortens to `open`,
  `closed` or `no session`, and the clock shows the time without the date.
- **The simple and detail switch.** See below.
- **The clock**, in Eastern time.

These are the readings it can show. They only report; none of them does anything to your account.

| Reading | What it means |
| --- | --- |
| `console API unreachable` | Red. The page cannot reach the console's own server. |
| `dxlink error` | Red. The console's own live-quote connection failed. Pages fall back to the shared stream cache. |
| A producer, for example `meic 12m` | Red. That producer (`streamer`, `meic`, `earnings`, `ladder`, `gex` and so on) has gone longer than its own schedule allows since its last event. Click it to open its page. |
| `morning RED` or `YELLOW` | The morning report's phase, with how many of its measured gates were met. Red counts as an error, yellow as a warning. |
| `read-only credential` | Amber. The saved broker credential cannot place orders, so the broker dry-run check is off. Nothing else is affected. |
| `module switches unknown` | Amber. The console could not read which modules are on, so it shows every page, including any that are off. |
| `watchdog WARN` | The watchdog's verdict is something other than OK, with the minutes since it last ran. Amber, or red for `CRITICAL` or `ERROR`. |
| `universe not rebuilt` | Amber. The stock universe's nightly build, or its watchlist sync, missed a night. |
| `alert daemon stale` or `down` | Amber. Flies' fills are noticed later, by the loop's own poll. Nothing is lost. |

### The bottom status bar

The market, on every page:

- **The futures**: ES, NQ, CL, GC and ZB, each with a price and its change in percent; hover for the change in
  points, click for the chart. A dash means no price has arrived yet. On a narrower screen the percentage goes
  and the price itself is green or red. On a tablet or a phone, GC and ZB move into the tape.
- **The ticker tape**: every other symbol the suite is streaming, by group: futures, indexes, volatility,
  ETFs, sectors and stocks. It stops while the pointer is over it, and the button at its right end pauses it.
  Hover a symbol for its prior close, and click it for its chart where there is one. A gray price with no
  change has not traded in the last 15 minutes. If your device is set to reduce motion, the tape stays still
  and you scroll it by hand. To change its speed, set `tape.speed_px_per_second` in
  `~/.cherrypick/config/console.json` (65 to start with, from 10 to 300); it needs no restart.
- **The version**: the release you are running. It turns amber and reads, for example,
  `v0.12.0 · v0.13.0 available` when GitHub has a newer release. Click it for the release notes; hover for how
  to update. An old version keeps working, so it is never red. On a phone it shows only when there is an update.

## How to read it

### Simple and detail

The switch at the top right changes how much each page shows, and the choice is remembered. **Detail**
is the default and shows every tab, table, gate and study. **Simple** keeps each page's summary, its
main chart, performance and positions. In the rail, simple view also drops Compare, Backtest and
System, which are for digging into the suite, and drops some tabs inside a page, such as the Live
page's `flies` tab. Inside a page, some columns and tiles appear only in detail view. The page or tab
you are standing on is always listed, so a link someone sent you still works.

### Tabs and addresses

Every tab has its own address: the page, a slash, then the tab. For example, the Live page's positions
tab is `/live/positions`. A tab stays open when you reload, and you can bookmark or share it. The page's
bare address opens its first tab.

### Warning chips

A page's warnings sit at its top right as chips. Hover a chip, or tab to it, for its card. Extra detail opens
from a blue chip.

### The experimental chip

A small `experimental` chip beside a page's name means it is a paper-only design still being shaped:
the paper pages under Experiments (such as Weeklyput) and the GEX panel carry it. It never
places an order, and its results are a reason to look, not a reason to trust.

## What to do

- **Glance at the top bar first.** An empty left side means everything is producing. A red producer with a
  warning mark has stopped; click it to see why.
- **Do nothing about an amber version.** Update when it suits you, after reading the release notes.
- **Learn two shortcuts**: Ctrl+K to search, and `?` to see all the others.
- **Find help in the console.** The Help page (`/help`) opens on the guides, with a search box, a list
  down the left and the page's headings on the right. The FAQ (`/help/faq`) holds the same questions as
  [faq.md](faq.md), each a row you can open, with a filter box and an expand-all button.

Next, the Live page: [live.md](live.md).

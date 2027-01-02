# cherrypick-automations: how it works

**Automation groups.** An arm names its `group`, a set of like automations switched as one through the
config's `groups` block (`{"default": {"enabled": false}}`). `config.load_arms` switches off every arm
of a group that is off, so none of them enters; what they hold is still managed and settled, because a
position carries its own exits. A group no arm belongs to is kept only switched off (one being set up),
and is refused while some arm names a group the block does not: that is the misspelling
(`"defualt": off` beside arms in `default`) which would leave those arms trading. The shipped
eight are the `default` group, and each carries its research `register` label, item 75's verdict
(`passed`, `failed`, `no_verdict`), written from the register (which lives on the machine that ran the
studies) and pinned by `tests/test_groups.py`, never read from a result file. The loop's `--status` shows each group with its
arms and verdicts. The four item 75 failed (`iron-fly-1000`, `iron-fly-1dte-1330`,
`gld-call-spread-20d`, `orb-put-spread`) are off in the example config.

**Enrollment** (`enrollment.py`). An automation taken to paper has a `start`, the first session the paper loop may enter it (a backtest ignores it). A group's `start` is the boundary its members join at, unless a member's own start is later. Each of its five blocks (structure, entry, gates, exit, size) is labelled for what a backtest judged: a register label's `blocks` records each block's hash as the study ran it, and a block is `backtested` while its hash matches, `changed` once it does not, and `not_backtested` without one. The shipped eight carry item 75's hashes. A `forward` rule (measure, field, min_obs, kill_z, drift_z, optionally per, reference, beside) is declared with the automation; the loop's `--status` lists it as a register-shaped row (`forward`), with the starts and a one-line label per automation (`backtested`), and the orchestrator's `forward-checks` reads those rows beside the register's, so the paper results become evidence without a separate declaration. An automation with a block not backtested also gets `backtest_suggestions` in the status (`enrollment.suggestion`): what its blocks read (the chain at its expiry class, `monthly` for a rule with `monthly` set, and the entry's cadence: `1d` for a daily trigger or a time entry whose window holds the end-of-day chains' 15:59 tick by the engine's own window test, else `1m`; the greeks for a leg placed by delta, the spot trail for an intraday trigger), whether our stores cover each over the last year (only stores the driver can replay, `enrollment.replays`: a same-day chain from a store in the recorder's schema, a later expiry from end-of-day chains, an entry inside the session on a later expiry from the full set's intraday chain stores, asked at `INTRADAY_CADENCE`, five minutes, or `why` none holds it) up to the last finished session, a store up to `sources.LAG` sessions behind covering through its last one, where the window then ends (`core.sources.coverage`: our own first, a licensed store only where they fall short and `licence.allows_new_work` says yes, by subprocess to `cherrypick.backtest status`, fail-closed; such a need and its suggestion are marked `licensed`), and where not, the nearest source's span and why it falls short, or `why` no store is a candidate; a need for every expiry that monthlies would cover carries `monthly` with that store, asked as the need is: our own first, a licensed store only where they fall short and the licence allows new work, and then marked `licensed`. The suggestion also carries `windows` (`enrollment.windows`): for each store the driver can replay the chain from, the last year it holds and everything it holds, each ending where the store stops and carrying its density (`thin` below the registry's dense mark, a store under `OFFER_DENSITY` of its span left out) and the registry's words for what it holds; a licensed store only while the licence allows new work and only for a window that starts before every one of our own; a window inside one already offered is dropped. A Builder run names one by its `key`. The suggestion also says whether the underlying is one of the full set's own seven (`full_set`), so the Builder can offer to add another. The suite says a backtest can run; it never runs one.

**Intraday coverage of a later expiry.** The source registry says how far out each of the full set's intraday stores holds every listed expiry, whatever the weekday (`core.sources` `every_expiry`): each near store claims 1-7 days, and SPX's middle store 8-28 (the full set's `mid_daily_days`, `core.sources.MID_EVERY`; a backtest test pins the two equal) and 29-36 from 2025-12-02 (`core.sources.MID_EVERY_SINCE`: a dated claim, declared as a source of its own on the same store, `vendor-mid-spx-to36`, whose `since` makes `coverage` read the store from that session, so a window for a rule landing past 28 days starts there); past that, and past a week on every other underlying, they hold only the standard weeklies and monthlies. `enrollment.every_expiry_days(symbol)` is how far the symbol's stores reach without a gap from a day out. A chain need inside the session on a rule that lands only inside that reach (`enrollment.span`: a `dte` or `calendar` rule's days either side of its tolerance, a `between` rule's min and max, never a same-day landing) carries `within`, the farthest day it lands. It is asked, with no expiry class, of every store whose claimed range starts by then (`_parts`): a position held to its near expiry walks down through all of them, so each must cover a window, which ends where the first of them stops. A rule that can land further out, or has no bound, stays refused, and where the symbol's intraday stores hold it the reason (`past_reach`) names the reach. A need that neither our stores nor a licensed one covers names the licensed store that comes nearest as its `nearest`, marked `licensed`, with where it ends. The middle stores hold each class only so far out (`core.sources` `reach`: monthlies to 90 days, weeklies to 45, pinned to the full set's plan by a test), so a need inside the session for `all` expiries (not held `within`) or monthlies carries `farthest`, the farthest day out its rule lands (`enrollment.farthest`: the standard monthlies are always listed, so an `at_least` or `after_near` rule lands within `core.calendar.MONTHLY_REACH` of its day; `market_days` N within 7 days per 4), and a store with a reach for the need's class replays it only inside it; past it the reason is `past_store_reach`'s. A close entry reads the end-of-day chains, which hold every listed expiry.

**The recording request.** Enrolling an automation is what asks for its chain: from its start date, the stream request (`stream_request.py`) carries its symbol and, from `stream_lead_minutes` before its entry window until the window closes, the one expiry its rule names, which the streamer records into the cache like any other module's. No separate recorder is involved. A held position that rolls asks for the expiry its roll would move to, with the window and its strike rules' Greeks, on a session the roll can fire (`stream_request.rolls_due`); over budget that expiry is shed like an entry's, and the roll waits. The request is priced against the subscription budget before it is written (`streamrequests.fits`, with this module's own file replaced by the candidate). When it would put the producer over `configured_budget`, it drops its entry expiries and widened windows and keeps every expiry a position holds, so that day's entries refuse for want of quotes and the feed is never pushed past its ceiling. The status's `stream_budget` gives the total, the budget, and what was shed.

**The nightly replay** (`record.compare_day`, `cli replay-day`, job `automations-replay`). Each session's recorded decision ticks are run again through `paper.decide_all`, the call the backtest driver makes, on the snapshots paper kept. Any decision (entered, first failing check) or fill (expiry, count, legs, prices, slippage, fees) that differs is listed, and an arm decided on one side only counts as a difference. The command exits 1 on any difference.

**The Builder's form and "Would it enter now?"** (`builderform.py`). `cli builder-schema` is every choice the form offers, read from the tables the engine validates against (the blocks, entry kinds and trigger forms, expiry kinds, strike rules with their match modes, gates with their parameters from each gate function's signature and the stage each reads, exits, limits, sizes, core's signal kinds, event labels), so nothing is spelled twice; the tables an automation's settings are checked against, with no dated lookup, are `builderform.tables`, which the backtest's advisor variants put into words too. It also carries `credit_rules`, the credit-trade exits in the engine's own keys, which the Builder offers as an exit starting set. `cli builder-today` (JSON on stdin: a name, or a name and an unsaved automation resolved as a save would) decides it once, now, as paper would: `feed.snapshot_for` over the stream cache and the paper ledger opened read-only, then `paper.decide_all` on a copy switched on. It returns every check with its label, what it read and what it needs (`daywords.checks`), the rules behind the one that stopped it as `rest` (the engine never read them), the reason in words, and the entry and legs when it would enter, and writes nothing: no decision, register row, replay record or order. `cli builder-payoff` (the same stdin) is the structure for the Builder's shape and chain example: `engine.structure` places the legs as `decide` does (`engine.place_legs`, one placement for both) without the timing, limits, event skips, gates or size, prices them at the mid, and `builderform.payoff` adds the P&L at expiry for one contract (`pricing.payoff_curve`, exact between strikes), the breakevens and the chain around the legs and the spot (`chain_slice`). It reads live quotes when `feed.snapshot_for` gives a snapshot now, else the last session our own recorder holds for a same-day expiry, at the first stored minute of the entry window (`recorded_structure`, `driver.snapshot_at`); a licensed store is never read (`test_builderpayoff.py`, shown to fail), and a later expiry is placed on live quotes only. Every answer also carries the generic shape (`sketch.py`, pure, from the rule alone): each leg at its distance from the spot in points, or at its delta or multiple where it is not placed in points (`exact` false: order true, spacing not), and the payoff at those positions with a nominal premium, labelled in words, never dollars. Chain rows and placed legs carry their `offset` from the listed strike nearest the spot. The answer names its source; it writes nothing.

**Legs.** A leg is written in the Builder's words: `action` (`BTO`, `STO`), `qty` (its contracts, 1 to `arms.MAX_LEG_QUANTITY`) and `side` (`put`, `call`); the shipped automations are written so, and the Builder's editor (`drafts.editable`) and every save (`drafts.draft`) convert to it. The older spelling, `side` as the signed contracts and `right` as `C`/`P`, is read for good (configs, backups, replay records, ledgers), and a leg mixing the two is refused (`arms.internal_leg`). `arms.load_arms` reads every leg into the older form, which is what the engine, the ledger, the replay record and the block hash see: so an automation hashes the same in either spelling and converting one moves no backtest label (`tests/test_leg_spelling.py`, shown to fail). `cli legs-convert` lists this machine's automations still stored in the older spelling, each with its legs written, and proves every automation loads the same after; the orchestrator writes them (`run.py automations-legs-convert --apply`). Below, `side` is the loaded form's: the leg's contracts per structure, signed (+ bought, − sold, never 0, at most `arms.MAX_LEG_QUANTITY` either way); pricing and the payoff already multiply by it, and fees and verdict slippage count contracts (`pricing.contracts`), so a 1-2-1 fly entered as three legs is the four-leg fly to the cent (`tests/test_leg_quantity.py`, each guard shown to fail). The settlement charge stays per leg finishing in the money, which is per symbol, as the broker charges it. Each leg's `name` is its own (`arms.validate` refuses a repeat; `automations_legs` keys a position's legs by it). The Builder names a leg it adds by an ID (L1, L2, …), as the strategies do; the shipped automations keep their names.

**Named expiries** (#1318). An automation's `expiry` is its near expiry. A leg with `"expiry": "far"` (either spelling; near is the default and never stored, so a one-expiry automation's legs and hash are as they were) sits on `far_expiry`: any `expiry` rule, resolved after the near one, or `{"kind": "after_near", "days": N, "monthly": bool}`. `engine.decide` resolves both (`resolve_far_expiry`; none listed is `no_far_expiry`) and places each leg on its own chain (`place_legs`; `same_as` and `from_leg` read an earlier leg's strike whatever its expiry). Every read of a leg's quote goes through `Chain.for_leg`, which gives the near chain or the leg's own expiry's (`held_chain`, `Chain.with_others`), and never another expiry's: a far leg with no quote is no reading (`tests/test_named_expiries.py`, shown to fail). The check (`arms._far_problems`) requires: at least one near leg; every far leg bought; and `exit.close_before_expiry_min`. A bought far leg is worth at least its intrinsic value, so the max loss read at the near expiry with far legs at intrinsic is a true bound, and the max profit is None (`pricing.payoff_extremes`, `value_bounds`). A far leg is never read past the band of strikes held. A near leg outside the band on its own expiry's session is read at its intrinsic value (`engine._with_deep_itm_near`: hours from expiry it has next to no time value), so the close before expiry can fire on a day the market runs; only the close before expiry reads it, never another exit, and a replay's trade carries `estimated`. Earlier than that day, or inside the band, the leg stays unread. Held to the near expiry unclosed, a position settles there with each far leg at its intrinsic value and the settlement charge on near legs only; the trade carries `floor_settled`, since its net is that floor and not a measured close. The paper ledger keeps it (`automations_positions.floor_settled`, 1 on such a close, null on a measured one and on every row from before the column), and beside it the other modeled kinds paper can carry, `estimated` and `bounded` (same rule, `core.floortotals.KINDS`), `day.settling_estimate` shows it, and `analytics` lines carry `floor_settled` and `net_priced` beside the whole `net`, and `modeled`, the closes by kind, only when one is (`core.floortotals`; the console marks every surface that counts one and gives the net without them on totals). The ledger keeps a far leg's expiry (`automations_legs.expiration`, null on a near leg). The stream request asks for both expiries on entry (`feed.expiries_for`) and while held (`db.open_expirations`). A held position's quotes are grouped by expiry (`feed.by_expiry`). The replay record carries a far leg's expiry fifth. The structure block's hash includes `far_expiry` (absent on a one-expiry automation, so its hash is as it was). A backtest of a far leg also needs the far expiry's chain (`enrollment.needs`, `"far": true`: at the close from the same end-of-day source, inside the session from the full set's intraday chain stores); with an entry inside the session the run is named for that far chain's store (`enrollment.run_chain`) and reads the intraday chain history, the same-day store beside it, never the recorder-schema store alone, which holds no later expiry. The driver reads a held position off every expiry its legs sit on (`driver.held_expiries`). The Builder's payoff is drawn at the near expiry with each far leg's time value by a model, labelled so: the sketch values a far leg by the normal model at one drawing unit (`sketch.far_value`, `modeled`, top "peak, modeled"), and the placed example by Black-Scholes at the far leg's own vol at entry, the quote's or implied from its mid (`builderform.far_model`, `modeled`: the peak and each far leg's vol and days left; a leg whose vol cannot be read is held at intrinsic), drawn to two of the far leg's standard deviations either side (`FAR_SDS`) so the tent's breakevens show. The modeled peak is never a bound; the max loss stays the engine's (`tests/test_named_expiries.py`, each guard shown to fail). An automation with a far leg can roll its near legs instead of closing (`exit.roll`, below), so a poor man's covered call keeps its long across short cycles.

**The short-leg roll** (#1980). `exit.roll` is `{"on": [...], "far_min_dte": N}`: `on` names the exits that roll, `dte` and `time` (each needs its own exit key, `close_at_dte` and `close_before_expiry_min`), and `far_min_dte`, never defaulted, is the far leg's floor in calendar days. The check (`arms._roll_problems`) also requires a far leg, `limits.max_open` 1, and each near leg placed by a rule that reads only the chain, the spot and the earlier legs (`arms.ROLL_STRIKES`): a held position's snapshot carries no trail, open, previous close, VIX or GEX, and a roll has no entry minute. When `manage` gives an exit in `on`, `engine.exit_step` decides: the far leg at its floor or any exit not in `on` closes the whole position with that exit's kind; otherwise `roll_position` buys every near leg back at the mid and re-places it by its own strike rule on the expiry rule resolved that session (`roll_expiry`: strictly after the old near expiry, before the far one, and not already due under the roll's triggers), the far legs kept at their strike and expiry. On the near expiry's own session the old near legs are read as the close before expiry reads them, one outside the band at its intrinsic value (the cycle then carries `estimated`). A roll that cannot be made (`half_day`, `entry_session`, `no_expiry`, `strike:<leg>`, `unpriced`, `unrealistic_price`, `undefined_risk`) waits for the next tick, recorded as a `roll` decision, one row a session and reason; on the near expiry's session, in its last `HOLD_CLOSE_MIN` minutes, it closes the whole position as `time`. The rules a roll reads are the ones the position was entered under: `engine.held_rules` copies the arm's `expiry` and `legs` into `exit.roll`, which the ledger keeps in `exit_json`. Gates, event skips, weekdays and sizing are not read again, so a roll keeps the quantity, and a `weekly` expiry rule resolves only on a cycle's entry session.

A roll's money is one row per short cycle. The cycle closes with `exit_kind` `roll`, its exit value the near legs bought back plus the far legs at their mid; fees and slippage are the buyback's alone. The successor is a position of its own: its entry is the new near legs' sale less the far legs at that same mid, its fees and slippage the sale's alone, its capital and max loss read by `pricing.payoff_extremes` at its own mid, and its stops, targets and trailing best measured from it. Each row adds up as any other does, the cycles' gross adds up to the chain's cash flows, and the far leg's spread is charged only at its real open and close. The forward check reads one observation per cycle, on its roll session, with no reader changed. The driver and the paper loop roll alike (`tests/test_roll.py`): paper adds the roll's chain to the position's snapshot (`paper_loop._add_roll_chain`, `feed.roll_expiries`), writes the close and the successor in one transaction (`db.roll_position`; `rolled_from` names the row before, the carried leg keeps its stream symbols, no session row is written), and the stream request asks for the new expiry while the roll can fire (`stream_request.rolls_due`). Both count a rolling position as open on its near expiry's session (`feed.open_positions`), so no second long enters that day. The first paper entry under the rule journals `short_leg_roll:<arm>` in `measurement_breaks`.

**The strategy selector** (`strategies.py`, pure; `cli builder-strategy`, JSON on stdin: strategy, settings). A named structure and a few settings (short or long, put or call, DTE and which expiries, how the first strikes are placed and the target, the width, a broken wing's far wing, a ratio) in; its legs (L1, L2, …, written spelling) by the engine's own strike rules (`delta`, `spot` by points or percent, `std_dev`, `from_leg`, `same_as`) and an expiry rule (`at_least` the DTE, monthlies where asked; `dte` 0 for the same day) out, never a trading rule of its own. A butterfly is long when its wings are bought. `builderform.strategy_answer` adds a whole automation for the Builder (`STRATEGY_DEFAULTS`, and the credit-trade exits for one sold for a credit, the 21-day close only from `CLOSE_AT_DTE_FROM` days out). A calendar (sold near, bought far at the same strike, at the money by default) and a diagonal (the far leg `width` points further out) write `far_expiry` (`after_near` `far_days`, monthlies where asked), and the automation closes `CLOSE_BEFORE_NEAR_MIN` minutes before the near expiry. Covered is listed `available: false` with why (stock legs). `tests/test_strategies.py` loads every strategy at every enum setting through `config.load_arms`. The schema carries the list as `strategy`. `strategies.recognize` is the way back: the strategy and settings that would write an automation's legs, compared leg by leg whatever their names or order, or none; `exact` only when the match modes and the expiry are the strategy's own too. `cli builder` carries it as `strategy`, beside `structure`, the trade's name in the day read's words, for the Builder's list and a copy. It names a shape and judges nothing.

**The entry presets** (`entrypresets.py`, pure; `cli builder-entry`, JSON on stdin: entry, settings, filters `[{filter, settings}]`). One entry preset (a fixed time, near the close, an RSI(2) pullback above the 200-day average, down days in an uptrend, overbought in a downtrend, a moving-average cross, an opening-range breakout, a gap fill, a set number of sessions after an event, Custom) writes the engine's own `entry`; any number of filters (a VIX band, vol-index rank, implied over realized, a calm open, a quiet day, an uptrend) stack on it, each one or two ordinary gates, all of which must pass. The daily-signal presets read today's bar as it stands (`daily` and `developing`) from their time to 15:59. Each preset names the strategies it suits (`fits`: a strategy and any settings it must have, sold or on puts), which the Builder marks on its preset list; `suits` says it in words. A starting point, never a tested edge. `builderform.entry_answer` names a setting it cannot build from, by filter. `tests/test_entrypresets.py` loads every entry at every enum setting, and with every filter, through `config.load_arms`. The schema carries both lists as `entry_presets`.

**The Builder's words** (`words.py`, pure data). Each choice the schema offers (entry kinds, trigger forms, signals and their firing rules, the indicators a signal reads, gates, exits, strike rules and match modes, expiry rules, sizes and their progression, limits, strategies) has a label, a list group, a sentence on what it does and the line the form draws, with a `{key}` slot for each control (`strategy_rows` gives each strategy's settings a labelled row of their own; `{range}` a gate's min and max together, `{symbol}` the underlying in a strategy's line). Keys the line leaves out each get a phrase under "More options", and an enum's or a flag's value is worded where its own spelling would not read. A key the engine requires but the line puts under More options has a `start` value the form writes there, visible and editable (a signal's `seed`, true as the presets write it). The page lays its controls in these lines, so it words nothing itself. The words also give each filter stage its tag (`STAGES`), the exit groups the form gives a row each (`EXIT_ROWS`, the rest under More options), and the exits a trade can start from (`EXIT_STARTS`: the credit-trade rules, or held to expiry). The schema carries them as `words`, and the indicators with their keys as `sources`. The payoff answer says whether the rule enters for a credit or a debit (`entry_kind`, `core.structures.entry_kind`), so the form offers only the stop the trade can fire. `tests/test_words.py` holds them to the schema both ways: every choice offered is worded, every slot is a key that choice takes, every key has a place, every required key is in the sentence or has a start, and every flag and underscored option is worded. Each kind of gap is shown to fail there.

**Backtest references** (`references.py`, `cli reference-check`). The config's `references` block,
`{automation: run}`, names the Builder run (`builder-<automation>-<YYMMDDHHMM>`) the operator pinned
as an automation's backtest reference, which its page sets paper against. It sits apart from the
automations on purpose: nothing the paper loop reads comes from it, so a pin moves no block hash,
label or replay (`tests/test_references.py`). `check` refuses a pin to an automation that does not
exist or a run not named for it; the orchestrator confirms the run exists and writes the block. `cli
builder` lists each automation's pinned run as `reference`.

**Readiness** (`readiness.py`, pure; `cli readiness`). Three things worth knowing before an automation
is switched on, each a warning and never a refusal: the paper loop and the switch-on check do not import
it, and the command writes nothing (`tests/test_readiness.py`). The command takes the finished Builder results on stdin
(`{runs: {automation: [row]}}`, each row as `backtest read automation-specs` gives it), because this
package never imports the backtest.

- **run**: `ready` when a finished run at the saved size stored an automation whose five block hashes
  (`enrollment.block_hashes`) equal the saved one's, naming the newest; `earlier_edit` when runs exist
  and none matches, naming the newest and the blocks that differ; `none` with no run at the saved size
  (a one-contract run does not count); `study` when every block is labeled backtested, since no
  explore run is offered for it; `unknown` when no runs were handed in or none holds its automation.
  The hashes leave out the switch, the start, the group and the notes, so switching on changes nothing.
- **reference**: `pinned` with the run, `none`, or `unknown` when the `references` block does not load.
- **events**: each label in `skip_events.labels` asked of the engine's own calendar
  (`events.load_calendar` with the config's `events.path`) for today's date alone: `covered`,
  `uncovered` (a label the calendar cannot answer for today is one the engine records `unknown` and lets
  through), or `none_read`. A skip with `through_expiry` reads on to the expiry in the engine; this read
  stops at today. A data label carries `through`, the end of the covered range holding today.
  `exit.avoid_events` labels are not read here.

**Entries** (`entries.py`, pure; `cli entries [--name N --run-reasons JSON]`). The session register
cut into the steps of `engine.decide` in its order: `data` (an input not there: the feed, the loop's
record, a store a backtest reads), `trigger`, `limits` (the limits, the expiry and the event skips),
`gates` (market gates), `structure` (strikes, pricing, and gates the engine runs after the legs),
`size`; a reason no step names counts under `due`. Each step's `reached` is the due sessions that
got to it and `stopped` those whose last try ended there, by cause; `most_lost` the step that lost
the most (the earlier on a tie). A session counts where its last tick stopped, not the furthest any
tick got. A Builder run's `summary.reasons` are the driver's last reasons in the same words, so
`--run-reasons` cuts the run by the same steps and `causes` sets the two side by side. Read-only;
no ledger reads as no sessions. `entry_share` is a replay's entries against the sessions open to it
(#1702): `available` is every decided session less those the automation's own rule passed over
(`by_rule`: its trigger, the limits on what it holds, a half day, an event skip, a gate), and the rest
(data, no expiry, a strike not listed, no price, no size) are `lost`, grouped by step. Under
`ENTRY_FLOOR` (half, the one place it is set) a `warning` names the largest step and its chief cause.

**The pre-flight** (`preflight.py`; called by the backtest's driver before it replays, #1703). A few
sessions of the window on each weekday the automation trades (`PER_WEEKDAY`, spread evenly, never a
half day), each read on the driver's own snapshot (`driver.snapshot_at`, an empty book) through
`engine.structure` and `engine.held_chain`: `data`, `expiry` (and the far expiry), `strikes`,
`price`, `size` (one contract fits the size rule, `sizing.base`) and `close` (the legs held in the
band at the close before expiry, where the automation sets one and the expiry is inside the window). A
check failing on more than `1 - ENTRY_FLOOR` of the sessions it read is in `refuse`. Read-only; the
fence keeps it here because the backtest package may not import the engine.

**One session as it happened** (`day.py`; `cli day [--date]`, the console's today tab). Over the
ledger read-only: each automation due that session (the register; today, also those whose window is
still to come, by `stream_request.active_arms`) or holding something, its decision and its positions.
A reason that did not enter is sorted by `entries.step`: a missing input (`data`, or a gate that read
no value) is no data, anything else the automation's own rule; a gate reads in the Builder's words
(`words.GATES` filled as `ahead.value_gates` fills it) with the value it read. `daywords.py` adds what the
page groups and labels by: the decision's `kind` (`verdict`: no room is apart from a rule that said no, and
both from no trade to place), the reading against the rule as numbers and as one line (`gate`, `brief`), every
rule it checks (`rules`) and what it trades, from its legs (`structure`). Each position as it
stood at the end of the session: entered, held, closed or settled (the ledger's exit and net), or
settling, once past its expiry's close and not settled. A settling position is estimated by
`engine.settle_position` at the last spot the loop recorded at or before that close, the call the loop
makes when the close posts, so its fees, settlement charge and slippage are the engine's; the estimate
is labelled with its spot and minute and is dropped once the ledger holds the settlement. Open
positions carry their session's last mark, the change since the previous session's (or since entry)
and the unrealized at the mid; one with no change is counted in `unmarked` and left out of the sum. Each says
what its dated rules do with it first (`next_exit`: closes, rolls the short, or expires). Per automation and
for the book: realized, settling, change and
unrealized, which add up because each automation holds its own positions. A close's exit carries
`floor_settled` (`floortotals.is_floor` on the ledger row), as a settling estimate already does, and
`modeled`, every kind the row carries (`floortotals.kinds`); each card and the book count the floor
closes (`realized_floor`) and give the realized net without them (`realized_priced`, None when no
measured close is left), count the realized closes by kind (`realized_modeled`, only the kinds with
one), and count the floor estimates (`settling_floor`) with no figure without them. A settling
estimate's own `estimated` says it is an estimate, never the kind. Also the price path a minute
at a time with any stretch after the open with no price, the switched-on automations not due that
day and why, the counts switched off and retired, what is left of a running session (`later`) and the next
session (`ahead`): what settles, what an exit closes or rolls and when, and who is due with the rules each
checks. The entry window is the automation's own
rule: the journal's timestamps are the loop's wall clock, not the tick's minute. No ledger reads as
absent.

**The sessions ahead** (`ahead.py`, pure; `cli ahead --name N [--start]`). The automation's dated rules for `core.ahead`: its weekdays, its `skip_events` labels and its exits' `avoid_events` (on the session before), answered by its own event calendar, so a label with no dates there reads unknown as it does at entry; its filter gates in the Builder's words (`words.GATES`). Only an avoided event's eve keeps a record: a skipped day holds no trade. The record is the automation's per-session nets from `core.compare` over the era. Reads only.

**Today's conditions** (`conditions.py`, pure; `cli conditions --name N [--session]`). The ledger records no regime at entry, so each closed trade's entry session is labelled here, each time, by its underlying's daily-bar trend and volatility (`core.marketregime` over the stream cache's `daily_bars`, each session from the bars before it; today from every bar before today). The trades over the `core.compare` era are cut by those labels and `core.regimecuts` assembles the document (`thin`, `fragile`, `underpowered` at `core.metrics.MIN_EFFECTIVE_N` sessions, `degenerate`) and stamps today's label against each cut (`stamp_today`). A trade whose session has no label is `untagged`; an underlying with too few bars says why under `today.labels`. The trades read carry their modelled-close markers (`core.ledgers`), counted by kind under `modeled` (`core.analysis.modeled_counts`) only when one is; no figure changes. Context, not a forecast. Reads only.

**Retired** (`arms`: `retired`, `drafts.retire`, `cli retire-check`). An automation's `retired` is false
or the date it was retired. A retired automation is off whatever `enabled` says (`arms.load_arms`), its
state is `retired` (`groupedit`), the Groups check refuses to switch it on, and a Builder save keeps
`retired` as stored. `drafts.retire` gives the keys to write: retiring sets the date and `enabled`
false, reinstating sets false and leaves `enabled` false, so it trades only once switched on.
What it holds is still managed to its exits, and can be closed by hand (`cli close`, below).

**A group's budget** (`config.groups`, `budgets.py`). A budget is `allocation`, `max_risk` and
`shares`, and the group's limits (`per_day`, `max_open`, `exclude`; below). Once a group has run (switched on with no start, or its start come), the Groups check
(`groupedit.check`) never rewrites the budget it ran on: a different one is a dated change in
`budget_changes` (`[{"from": session, **budget}]`, the budget whole, dates rising) from the next
session (`groupedit.next_session`: the first not yet open, today's before the 09:30 ET open), replacing
one already waiting; the same budget as today's drops a waiting one.
**Switching on** (`groupedit.start_for`): an automation switched on starts today when today is a trading
day and its first entry window (`feed.entry_window`) opens more than `stream_lead_minutes` from now, so
its chain is asked for in time and it has missed nothing that day; else the next trading day (a 13:00
close is never one). It keeps a later start, and one that has come when it starts today anyway, so a group
or an automation switched back on keeps the date its record began; one with a forward rule keeps its own.
A group switched on starts today only when every member it switches on would. An automation's own start
is set by the proposal's `starts`: any date from `start_for` (the view's `earliest`), never moving a
forward rule's start once it has come. The view gives each switch-on date as `on_from`, so the page words
nothing itself.
An automation moved out of a group takes its share with it: `check` drops it from that group's
budget, today's and every dated change alike, since the loop refuses a share of an outsider.
A move that sets an automation trading (from a group that is off into one that runs) starts it
as switching on does. `check` also returns each move's `cautions`: its record goes
with it, its positions count against the new group's cap, and a budget not sized for it.
`config.groups(config, today)` gives each group the budget it carries that day, so the loop sizes and
caps on the right one. `budgets.suggested` is a group's suggested allocation: the most its members not
retired can have at risk at once (a `max_risk` size times `max_open`, or the structure's widest
outcome before premium times contracts times `max_open`, counted only when it does not depend on
where a delta or percent leg lands: `sketch.legs_at` at two drawing units must agree), None with why
when one member has no bound. The groups view carries it, each member's `shape` and each group's
`budget` (today, a change waiting, whether a change is dated).

**Everything held now** (`openread.py`; `cli open`, the console's positions tab). Over the ledger
read-only, each open position at its last usable mark, whatever session it is from (`older` when it is
from an earlier session than the newest of them all, or more than `MISSED_MARKS` mark intervals behind it): what it has made since
it opened (the day read's unrealized), its `net` (that less its entry fees and slippage, before the
unknown cost of closing), its path mark by mark, and how far the newest price of its symbol is from
passing the nearest strike it sold. `ends` reads the rules it was entered under in the engine's own measure:
the first target and the first stop in dollars since it opened, and each other rule in words.
`next_exit` is the day read's, `overdue` once its time is `LATE_MIN` minutes past. The totals, by automation
and by the day a dated rule acts, add up to the whole. A position with no usable mark is in what they can
lose and in no money total; one past its expiry's close is listed in `expired` and in neither.

**One closed trade** (`closedread.py`; `cli trade --id`, the console's history tab). Over the ledger read-only: the
open read's own path, ended at the close with the booked net (a settled trade at its expiry's close, on the price it
settled at), its best and worst net over those points, the structure's price per share at both ends, and every cycle
of a long that was rolled, walked both ways by `rolled_from`, with the net of the ones that have ended added up.

**Every decision** (`decided.py`; `cli decided`, `decided-one`, `decided-rule`, the console's decisions tab). Over the
entry register, the ledger and the minute record, all read-only. `read` is one decision per automation per session it
was due, worded by the same function as the day's own read (`day.decision_of`), with the trades that ended or rolled and
the sessions with no minute record. `one` opens a decision from that session's record: each try with its reading, every
rule as the automation stood then, passed, not met or not reached, and what it opened. `rule` follows the gate a
decision turned on over its other sessions, at most 60 read: each reading, whether the loop passed it that day by the
range it had then, and the closest miss. A decision that turned on no number has no rule to follow.
Where the loop was stopped again after the last try on record, the register's reason stands, and `one` gives no rules and `rule` nothing.

**Groups as a unit** (`groupread.py`, pure; `cli groups-read`). Each group's members' closed trades
stacked (`analytics`' line with its running net and where its largest fall starts and ends), the net and drawdown as shares of the
allocation each trade's session carried (`config.budget_at`, the configured figure), added, never compounded, the most `capital` open at once against its `max_risk` and each member's against its
share (a position counts from its entry session through its exit session, so the figure is an upper
bound at a session's grain), the sessions missed with a group rule by which one bound
(`group_risk` by its cap or the member's share, the one with less room in the check's own reading;
`per_day`, `max_open`, `same_side`), and `core.portfolio` over the members' net per session. The
automations in no group are one line beside them. Membership is the config's now. Read-only.

**The config check** (`configcheck.py`, `cli check [--stdin]`). Would the paper loop refuse this config? It
loads the file the loop would read (`home.module_config_source`, the precedence `load_module_config` uses),
or with `--stdin` the candidate text given there, and resolves every automation as the loop does
(`config.load_arms`, the groups included, as of today). It answers `{ok}` or `{ok: false, error, path}`, the
error in the loop's own words (`arms: ...`, the line it prints and returns 2 on), and writes nothing: no
ledger, no stream request, which is why `paper_loop --status` cannot stand in for it. The loop loads its
config only inside the session, so the orchestrator asks this ahead of the open: its watchdog on any
change to the file and once a day, and every save of `automations.json` on the candidate text before
anything is written (`tests/test_configcheck.py`, each guard shown to fail).

**The Builder's check** (`drafts.py`, `cli draft`, JSON on stdin). By name alone it returns the automation as an editor starts from it (the shipped entry with this machine's changes laid over it, before groups stamp anything). With an `automation`, it lays the edit over the config and resolves every automation again (`config.load_arms`), so a save is refused for exactly what would stop the loop, and returns the entry to write: off (`enabled: false`), named by its key, and with its `register` label kept as stored, never taken from the editor (a copy under a new name carries none, so its blocks read `not_backtested`). It writes nothing; the orchestrator's config editor writes the entry (`automationedit`).

**What the advisor's scout reads** (`scoutcatalog.py`, pure; #1728). `cli scout-catalog` is the Builder's schema (`builderform.schema`) and worked examples (the shipped automations cut to their trade by `core.automationkey.spec`, and each entry preset's entry), and it reads **no config**: it can reach a model with web access (`tests/test_scoutcatalog.py`, every way into the config raising). `cli scout-known` is the other way round: the trade hash (`core.automationkey.spec_sha`) of every automation saved here, in the written spelling `drafts.editable` gives, which is the spelling `cli draft` returns for a candidate, so a candidate already saved under another name is refused. Hashes only; it never reaches a model. The scout checks each candidate with `cli draft` as `scout-<name>`, which writes nothing.

**Strategy types** (`strategytypes.py`, pure; #1919, #1914). `TYPES` groups the Builder's strategies by what a structure is for, not its shape: neutral credit in high IV (short strangle, straddle, iron condor, iron fly, a naked option, a short vertical; the jade lizard), directional debit (long vertical, long butterfly; a back-ratio belongs here when the engine has one), low IV across two expiries (calendar, diagonal), omnidirectional ratio and broken wing (the ratio spread, a long broken-wing butterfly), and stock-backed (covered, listed and never built). A signal the scout finds published on shares becomes the directional-debit type's structures (`SHARE_SIGNAL_TYPE`): on calls for a `long` signal, puts for a `short` one. `cli scout-structures` (JSON on stdin: `automation`, `direction`, `structures`) returns one member per structure, each the signal's own keys unchanged plus the legs and expiry `strategies.build` writes from that strategy's settings and its `size`. The settings are a person's (`advisor.structures`, handed over on stdin), every one the strategy takes: a strategy with none, missing one, naming one it does not take, with no `size`, or naming `direction` or `right` (the signal's) is a problem, never filled from a default, and no exit is added. It reads no config and writes nothing.

**Sizing** (`sizing.py`). A size is a count, a risk budget (`max_risk`), a percent of an allocation
(`allocation_pct`, capped by `max_dollars` and `max_contracts`), or a percent of its group's whole
allocation (`group_allocation_pct`, the same caps), and any of them can carry a
`progression`: the count steps by a set number of contracts, or doubles, after each loss (or each win)
in the arm's current run of closed trades, between a stated floor and ceiling. A trade's outcome is its
`net_pnl` at the verdict fill. An `allocation_pct` size can **compound**: the allocation it reads is the
allocation plus the net of the trades closed so far (floored at nothing, so a ruined allocation sizes no
entry, `minimum` or not), `max_dollars` still capping the budget. Its own `compound` decides: true is its
own closed trades, false or absent a fixed allocation. **Compounding is per automation only**: a group
has no `compound` (the config refuses one, and a dated `budget_changes` row), so a group's allocation
is fixed and no member reads another's results. A count or a `max_risk` size never compounds. Two
limits are stated, not hidden. It adds every trade closed
so far, before the switch too, so the allocation is the capital the record began with, and turning it
on mid-run (or raising the allocation to match) is a measurement change made at a boundary. And a
backtest reads the closed trades of the arms in its own run, so a one-automation Builder run compounds
on its own results. The decision's size check names what was gained (`compounded`), and the driver's book and the
paper ledger give the engine each compounding arm's closed results
(`driver.results_for`, `db.closed_results`). A group can set an `allocation` (what an `allocation_pct` size reads when
it states none), a `max_risk` on its members' open risk at once, and `shares`, each member's percent of
both. `config.apply_groups` puts each member's slice on it as `budget`, with the whole allocation beside
it (`group_allocation`); an arm never writes one. A `group_allocation_pct` size reads the whole
(`sizing.allocation_of`), so its share, where it has one, is only a cap on its risk, and only under a
group `max_risk`. It states no `allocation` and never compounds; one outside a group with an allocation, today or under
a change dated later, is refused, and the Builder offers it only to an automation whose group has one. Risk is
the maximum loss at the mid, whole-position dollars, the paper ledger's `capital`. A group cap cuts the
count to fit and refuses the entry (`group_risk`) when not one fits; a size's `minimum` never lifts it
over the cap. The driver's book and the paper ledger give the engine the same two readings, each open
position's risk and each arm's closed results in close order.

**A group's limits** (#1732). A group may also set `per_day`, the most entries its members make together
in a session, `max_open`, the most positions they hold open together, and `exclude`: `same_side` skips a
member's entry while the group holds an open position on the same symbol leaning the same way, and
`same_side_expiry` only when that position is on the entry's expiry too. A structure leans by its payoff at
expiry below every strike against above them, each leg at intrinsic (`pricing.direction`): a short call
spread is bearish, a short put spread and a poor man's covered call bullish, an iron condor with even
wings, a calendar and a double calendar neutral; neutral matches neutral, since two of them stack the same
bet. The counts are checked beside the arm's own limits, the exclusion once the strikes are placed;
each refusal is its own reason (`group_per_day`, `group_max_open`, `group_same_side`). The limits are part
of the budget, so a running group's change is dated like any other, and `config.apply_groups` puts every
dated row on each member (`group_limits`) for the engine to read the session's (`model.as_of`, as `config.budget_at` reads a budget): a
session before a change decides as it did. An open position carries its symbol and lean (`OpenPosition`),
from `engine.held` in the driver's book and the paper tick, and from its ledger row and legs in the paper
loop (`feed.open_positions`); one recorded before they were kept matches nothing. The backtest driver
replays one symbol, so a group spanning symbols counts only that symbol's members there, as with its cap.
The Groups page shows and edits them beside the budget (read-only once the group has run, then changed
together from the next session), worded by `words.GROUP_LIMITS` through the Builder schema; `groupread`
counts each refusal under its rule (`words.GROUP_REFUSED`) and words what bound (`words.GROUP_REFUSED_DETAIL`: the count, or the lean
held on the symbol).

**Safeguards are stated, never defaulted.** Every arm's `limits` names `max_open` and `per_day`; the
engine reads them with no fallback, so an arm cannot run under a cap it did not state. `per_day` is 1:
the entry register keeps one row per arm and day. A replay record from before `per_day` existed runs
under what its arms ran under, one a day (`record.as_they_ran`).

**Gates run through `core.entrychecks`.** Each gate is a core condition (`gates.CONDITIONS`, core's
registry extended, its parameters read from the gate function's signature), so `arms.validate` refuses a
misspelt gate parameter at load and a gate's result is recorded as every module's are. The engine still
runs the gates in the arm's own order, market gates before the legs and structure gates after, so a
decision's first failure and its checks are what they were (item 75 reproduces identical). `CORE_STAGE`
labels each gate with core's stage by what it reads, for the builder and `core.trace`.

**A `trigger` entry** (`{"kind": "trigger", "trigger": ..., "bar_minutes": N}`) is `core.entrychecks`'
trigger: a `core.signals` firing on the trail cut into N-minute bars, or a fixed time. The shipped arms
keep their `time` and `orb` entries: the opening-range entry fires on the minute its spot crosses, a core
signal at a bar's close a minute later, so moving them would be a measurement change. An **event signal**
(on, before or after an event date, at a time) reads the event calendar's dates (`engine.events_for`):
a label whose stretch around the session is not wholly known is left out, so core refuses the signal
and the entry reads `event_dates_unknown`, never quiet. An `only_when` filter may read bars of its own
width (`"bar_minutes": 15` on the filter; core puts the trigger's bars together and reads only the last
one completed): a whole multiple of the entry's `bar_minutes`, and never on a daily signal, or the arm
is refused at load. A fixed time may carry `only_when` too (`{"at": "10:30", "only_when": [...]}`,
#1792): it enters at its time only when every filter holds on the last bar completed by then, read as a
signal's filters are (the same bar, volume and width checks at load). The backtest's filtered control
is built on it.

**A daily signal** (a trigger with `"daily": true`, entry or exit, no `bar_minutes`) reads completed
daily bars only: the snapshot carries the symbol's daily bars before the session (`Snapshot.daily`, only
when an arm reads them, `arms.reads_daily`; the stream request then asks for `DAILY_HISTORY` sessions),
and core acts today, from the window's open, on a firing on the previous trading day's close. With `"developing": true` (and `within` null) it reads today's bar as it stands instead (`entrychecks.developing_bar`: the session's open, the trail's high and low so far, the spot now; on end-of-day chains, which keep no trail, the session's own high and low from its daily bar, `Snapshot.day_range`), and is due at each minute in the window when the signal fires on it. A source read `ago: n` bars back counts from the last bar each reads: yesterday's on completed bars, today's on a developing one, so `ago: 1` there is yesterday's completed bar. Bars
that stop before that day read `stale_bars`. The item 75 backtest driver carries no daily bars, so a
daily signal is backtested only once the automation driver exists (#1201).

**Library signals.** A trigger's signal (or an `only_when` entry) can be a reference to the signal
library, `{"library": name, "version": hash}` (`core.signallib`). `config.load_arms` swaps it for
that version's spec before validating, reading the library file only when an arm holds a reference;
one it cannot answer stops the load. A reference takes no other key, except that one in `only_when`
may carry the filter's own `bar_minutes`, so a library filter can read bars wider than the trigger's
(a whole multiple of them, as for a filter written in place). The version is always named, so moving
a paper automation to a new version is a config edit, a measurement change made at a boundary.

**Volume.** A signal that reads bar volume (a volume-weighted VWAP, relative volume, a volume ratio;
`core.signals.needs_volume`) names the symbol whose volume weighs the bars: `volume` on the trigger
entry or the signal exit (`"volume": "SPY"` for SPX, which has none of its own). Without it the arm is
refused at load, as is a `volume` on a signal that reads none, a daily one, or relative volume over
more than `PRIOR_SESSIONS` sessions. Paper records that symbol's spot and the feed's day volume each
minute (`automations_trail.day_volume`, and the stream request asks for it); a minute's volume is the
counter's rise to the next recorded minute (`db.minute_volumes`), absent where a minute was not
sampled or the counter fell. The driver takes the same minutes from the recorded one-minute bars.
`core.signals.with_volume` puts them on the bars for both; a bar missing any minute has no volume, and
the trigger reads `no_volume` rather than a zero. A VWAP with equal weights reads no volume.

**One firing rule.** An intraday signal reads the earlier sessions too, as a signal study over the whole
history does: a seeded indicator is warm at the open, arming carries across the close, and a gap or a
prior-session break has the prior session. So for an arm that reads one (`arms.reads_prior_trail`) the
snapshot carries up to `PRIOR_SESSIONS` (5) earlier sessions' minute trail (`Snapshot.prior`; paper
reads its recorded trail, `feed.prior_trails`, and a day the loop did not run is absent), and the engine
builds bars over them and today. `tests/test_one_firing_rule.py` holds that a study, core's trigger and
the engine ticking minute by minute fire on the same minute.

**A `signal` exit** (`exit.signal`: `{"trigger": ..., "bar_minutes": N}`, the entry trigger's shape)
closes a position when its signal fires on the underlying, inside its window. `manage` checks it after
the touch and the profit target and before the time exit. On the entry day only a firing after the
entry minute counts, and core takes the day's first firing in the window, so a signal that first fired
before the entry does not exit that day. The backtest driver and the paper loop both run it through
`manage`, so a signal exit is backtested exactly as it trades. Paper manages a position on a snapshot
that carries what its exit reads (`feed.position_snapshot`): today's recorded trail, the earlier
sessions or the daily bars, the event calendar, and each leg's delta for a delta limit.

**The other exits**, checked in this order with the touch first: `avoid_events` (a forced close
`before_close_min`, default 60, before the close on the session before a listed event; a position
carried into the event day closes at once, one entered on it is not closed for it, and a day the
calendar cannot answer holds), the stops (`stop_credit_multiple`, a credit entry's loss at m times its
credit, never on a debit; `stop_debit_pct`, a debit entry's loss at p% of its debit, never on a credit;
`stop_dollars`), `trailing_stop` (`{"dollars": d, "activate_dollars": a}`: once the open P&L has reached
a, a fall of d from its best; or `{"pct": p, "activate_pct": a}`, the same with each a percent of the
trade's max profit, which never fires on a structure without one), the profit targets (`profit_target_pct` of max profit, `profit_debit_pct` a debit entry's gain at p% of the debit paid, never on a credit and the one a calendar can use, `profit_dollars`),
`delta_limit` (the structure's delta per unit either way; a leg without a delta is no reading, never
zero), the signal, `close_at_dte` (calendar days to expiry, from the first tick of that session, never
on the entry day), minutes before expiry, then `hold_sessions` (a close in the last five minutes of
the nth trading session after the entry session, counted on `core.calendar`'s trading days, a half day
one of them and closing in its own last five minutes; a position whose nth session's close was missed
closes at the first tick after it, and one whose expiry comes first settles as before). Dollar rules
read the open P&L at the mid, whole-position dollars. `max_spread: x` holds every exit while the structure's bid/ask is wider than $x a share, and a
mark read through it does not move the trailing stop's best; a close held to expiry settles. The best
open P&L is the position's (`Position.peak_pnl`): the driver keeps the object, paper keeps
`automations_positions.peak_pnl`. On end-of-day chains every exit is read once a session, at 15:59.
With `exit.roll`, a due `close_at_dte` or minutes-before-expiry exit named in its `on` rolls the near legs
instead of closing (the short-leg roll, above).

**A close by hand** (`cli close <position_id> ...`, #1991). The command sets
`automations_positions.close_requested_at` on each open position named; `--cancel` withdraws it. All or
nothing: an id refused `unknown`, `not_open`, `expired` (past its expiry, waiting on its posted close:
settle it with `paper_loop --settle`) or, on a cancel, `no_request` writes nothing and exits 1; a repeat
request keeps the first time. The paper loop's next tick in the session, for a requested position, skips
`manage` and `exit_step` and closes it whole at the quotes as `manual` (`engine.close_position`, priced as
every exit is), ahead of any exit of the arm's own and through `max_spread`; it never rolls. A close whose
legs do not price waits for the next tick, as any close does, and a request never priced by the expiry
settles at the posted close as `settlement`. A manual close counts in the automation's paper record like
any other, told apart by its `exit_reason`. The backtest and the replay never produce one.

`engine.decide(arm, snapshot)` is the one decision: pure and deterministic, it returns the entry (legs,
quantity, prices at mid, natural and working, the slippage for each fill kind, the opening fee) or the
first failing check, with every check it read. `manage` says whether an open position should close now,
`close_position` and `settle_position` return the trade. The backtest driver and the paper loop differ
only in how they **build** the `Snapshot` (`snapshot.build`, store rows against stream-cache rows of the same
shape), so `tests/test_paths_agree.py` holds that a recorded snapshot replays to the same decision.

**The automation driver** (`driver.py`, over `history.StoreHistory`) is the backtest path for any arm:
every stored minute it manages open positions and then decides the arms in their entry window through
`paper.decide_all`, each on a snapshot `snapshot.build` makes from the stored day as `feed.snapshot_for`
makes one from the stream cache, and settles what is open at its expiry's close. A snapshot carries what a decision reads of the book, not its history: each arm's entries today and its latest before (`recent_entries`), and closed results only for an arm whose size has a progression (`results_for`); copying the whole book every minute made a long run quadratic. `StoreHistory` reads
any file in the gex recorder's schema (our recorder, the vendor's 0DTE stores) through
`core.quotehistory` and `core.regime`, never a reader of its own. `tests/test_driver.py` holds a day run
through the paper loop and through the driver to the same trade, to the cent. Choosing the store and
writing the result is the backtest package's `scripts/automation_backtest.py`. Item 75's own driver
stays as its study left it. **VIX in a backtest** is the store's reading at the minute. Where the store
holds none in the whole session (a minute missing inside a session it does read stays without one) (which stores hold VIX, and from when, is in the backtest
package's "Data is taken as recorded"), it is the previous session's close, the last level known before the session, and the
snapshot says so (`vix_from_prior_close`): a level gate reads it, and `vix_change_pct` reads no change
since that close. The session's own close is never read inside it (`IntradayChainHistory.vix_at`);
only the end-of-day chains' one 15:59 tick reads that session's close.

**Three kinds of history.** `StoreHistory` is sampled through the session (same-day expiries). It
settles at the session's stored close; a session the store holds no close for settles at its last stored
spot, and the trade carries `no_official_close` (`StoreHistory.settled_on_last_spot`, read by
`driver._settle`). The other two give no settle price without a close.
`DailyChainHistory` is end-of-day chains (Dolt, the vendor's store): one tick a session at 15:59, the
last minute paper acts in, positions held across sessions and settled at their expiry's close (on the
next session read, if the run skips the expiry day). An arm whose entry window does not hold that tick
counts `needs_intraday` for the session, never moved to the close; a session the source holds nothing
for counts `no_data`. A close that does not price on the tick waits for the next session's, and at
expiry the position settles instead: an end-of-day source has no later minute.
`IntradayChainHistory` is later expiries through the session, from the full set's intraday chain
stores (`<SYM>-near-1m.db` for 1-7 days out, `<SYM>-mid-5m.db` for 8-90), with the same-day store for
the day's own expiry and spot. A later expiry's quotes at a minute are its latest bar at or before
it, never older than its store's interval (a five-minute bar up to four minutes old). Where the
same-day store does not hold the session, the ticks and the spot are the nearest held expiry's
bars and its parity forward (`core.chaindelta.forward_from_parity`, a forward one to seven days out,
a declared limit), and closes and settlement come from the daily bars passed in.

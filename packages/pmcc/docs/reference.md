# cherrypick-pmcc: reference

The full text behind the condensed sections in CLAUDE.md, under the same headings. The rules there are the same; this adds the mechanics.

## The experiment design

| arm | long | short | management |
|---|---|---|---|
| `control` (off) | 17–25 DTE nearest 21, delta 0.85–0.90, re-bought every cycle | ATM, soonest Friday 5–11 DTE | held to the short's expiry; the long rides to the next session's disposal |
| `shield_hold` | the standard monthly nearest 360 DTE in [240, 540], broker delta 0.88–0.92 nearest 0.90, no extrinsic fallback | 0.70 delta (band 0.65–0.78), soonest Friday 5–11 DTE, above the long's strike, never past its expiry | rolled on its expiry day; closed at 45 DTE on the long or on the 30% stop |
| `shield` | as `shield_hold` | as `shield_hold` | also rolls early at 85% of the short's extrinsic decayed, or spot at its strike |
| `shield_guard` | as `shield_hold` | as `shield_hold` | also rolls an in-the-money short whose extrinsic is under `assignment_exposure_tv` (`assignment_roll`), at most once a session, never on a cash-settled leg |

**How the arms are defined and enabled.**
- What makes each arm itself is in code, `engine.ARM_RULES`, merged between `defaults` and the arm's
  config block (`engine.merged_params`). A thin block cannot turn a held-long arm into a copy of
  control. An open position keeps its arm's rules even if the arm leaves the config.
- An arm other than control that the config does not declare stays off (`engine.DEFAULT_ENABLED`).
  Control is the exception: undeclared it turns ON, so retiring it takes `enabled: false`, never a
  deleted block. The code default changes when the weekly entry path is removed after its run-off.
- The stream request asks for control's ~7/~21-DTE plan dates only while a weekly-lifecycle arm is on
  the roster; a held-long entry asks for its own short date (`stream_request.write`).

**What the shield arms leave out**, declared rather than tuned later:
- the source's discretionary entry setup;
- its 50–100% profit target;
- adding lots.

A stop followed by mechanical re-entry is a costly re-strike of the long. The replay finds the stop
mixed (research/pmcc-shield-study.md); it is kept because it is the design's own rule, and it is measured.

**Past `advised:` rows are history.** The advisor's paper twins (`advised:control`, to 2026-10-05, and
the older `advised:keltner`/`advised:roll`) keep their own arm, never pool into control, and read their
own arm's config without their frozen `advice_params`. A config's leftover `advice` block is ignored.
`tv_managed_exit` is set in an arm's block, and is a no-op for a held-long position.

## The held-long lifecycle

`management.evaluate_held_long` decides, in this order:
1. stop (`stop_loss`);
2. long roll (`long_roll_due`);
3. sell a short when none is open (`no_short`);
4. deadline buyback (`roll_deadline`);
5. expiry roll (`expiry`);
6. decay roll (`decayed`, `shield` only);
7. breach roll (`breach`, `shield` only);
8. assignment roll (`assignment_guard`, `shield_guard` only);
9. hold.

**Times are measured from the session's own close** (`clock.session_close_min`, so 13:00 on an early
close):
- the roll from `roll_time_offset` (60) minutes before it;
- a buyback-only deadline at `roll_deadline_offset` (20);
- an early roll at most once a session (`db.rolled_today`).

**What can refuse:**
- a new short spanning a declared ex-date (`ex_dividend_span`); the position runs without a short
  until a later day clears it, and the tracker counts those weeks;
- a new short spanning a declared earnings announcement (`earnings_span`), the same way. The
  `earnings` config block is declared like `dividends` (an ETF is `kind: etf`, no
  dates). A stock's dates are rewritten daily by `scripts/pmcc_earnings_refresh.py` (the
  `pmcc-earnings-refresh` job, 06:00 ET) from the local Dolt calendar, declared through a week short
  of its horizon. Once the key exists every symbol must be covered (`earnings_calendar_lapsed`); a
  config without the key runs no check. The evidence: refusing beat selling through in 7 of 8
  single-stock replays on their own Cboe vol index;
- an entry's long: the pick comes from the producer's own listing (`streamcache.stream_expirations`,
  via `provider.listed_expirations`), standard monthlies first, because only they list deep strikes
  (`scripts/archive/pmcc_leap_probe.py`). Refusals: `no_leap_listed` (nothing in the band),
  `no_listing` (no listing cached), `no_short_delta` (no greeks for the short), `entry_pacing`;
- a symbol before its `symbol_from` date is neither entered nor subscribed for entry
  (`engine.entry_symbols`), so new symbols join one market day at a time.

**After a close or at the bell:**
- a stop or long-roll close re-enters the **next session**;
- settlement keeps a held-long position open while its long survives;
- `_dispose_longs` skips held-long positions.

**`account_policy`** (`ira` default) is read only by held-long arms, so paper shield trades under
its live twin's rules:
- `ira`: every expiring short is bought back before the bell at any moneyness, since an IRA cannot
  carry short stock;
- `margin`: a short further than `pin_buffer_pct` out of the money may expire.

## Evidence era

`pmcc_positions.era` follows MEIC's `CURRENT_ERA` convention:
- `analytics.headline(conn)` scopes to `analytics.CURRENT_ERA` by default;
  `era="ALL"` (CLI `--era ALL`) pools explicitly.
- The eras are **`"shield"`** (2026-10-05 ->), **`"redesign"`** (2026-08-23 -> 10-04) and
  pre-column rows reading `NULL` (the console calls them `pre-redesign`). `book.enter_position`
  stamps the current era on every new row.
- The console's era picker scopes the arm comparison and the weekly A/B. `test/pmcc-era.test.ts`
  fails when the console's copy of `CURRENT_ERA` lags this one.
- `worksheet()` is not era-scoped.

**Closed-only readers see the held-long arms late.** A shield position closes about ten months after
entry, so the arm comparison's closed table and the review fact set show
nothing from it for most of a year. Its evidence is marked to market:
- `analytics.open_mtm`, on the console's "open, marked to market";
- `analytics.weekly_by_arm`, the paired readout per symbol and ISO week ("weekly by arm");
- `tracker.tracker`, one position week by week, the spreadsheet view (the console's tracker tab);
- `analytics.daily_equity` (`run.py equity`), every position at each session's close, the console's
  marked-equity section.

All four value through `tracker.value_at`:
- closed legs at their close;
- open legs at the latest usable mark at or before the moment;
- each cost at its own time.

Their identities: entry + exit = gross; gross − costs = net; the last weekly row equals the header.

## Data source and the deep window

**Where the dates and strikes come from:**
- Expirations come from the `expirations` request field, per symbol (`stream_request.wanted_expirations`).
- Deep strikes come from `window_hints`.
- A held-long position's own long stays quoted through `leg_sources`, so its expiry is not requested
  again. The roll Friday is requested for every symbol holding a held-long position.

**The deep window has a width per arm.** `provider.deep_window_pct_for` reads an arm's own
`deep_window_pct_by_symbol` before `defaults`:
- control's 21-DTE long sits 4–10% in the money;
- the year-long long sits 20–40% in the money.

`stream_window.needed_width` counts strikes in the target expiry only. `deep_window_pct_by_symbol` exists
because one shared bound is necessarily sized for the deepest symbol (a 3x leveraged ETF sits several
times deeper in the money than a broad index for the same delta) and wastes strikes on the rest. A bound
cut below the deepest strike an arm needs makes its entries refuse for good, so re-derive each symbol's
bound from the live chain rather than inheriting a number.

**Rules for the widened window:**
- **It is gated on whether ANY arm can still enter**, through `paper_loop.session_books`: asking only
  about control starves another arm of deep strikes.
- **A paced arm asks only for the symbols it will reach.** A held-long arm with
  `entry_symbols_per_session` gets the widened window and the year-long expiry only on the symbols
  `paper_loop.paced_reach` predicts its walk enters today (the entry phase's own order, counter and
  refusals). The rest would be subscribed for nothing. A predicted symbol whose snapshot then fails
  leaves the next one unwindowed, costing one entry that day.
- **The hint is declared downward only.** Open legs stay subscribed, so window risk is confined to
  entry pricing.
- **The producer persists every listed expiry** (`stream_expirations`). A request for a date the
  broker does not list is a WARN, never a stall restart.
- **The listing exists only once something asks.** The producer lists a symbol only from a
  full-chain fetch, and fetches one only for a symbol with a requested expiration. So a held-long
  arm asks for the weekly short even with no plan (no listing, or no LEAP in the band); without it,
  a new symbol never gets a listing and refuses `no_listing` forever.
- **The skew sampler** (`skew.py`, `skew_samples` in the config) records, once a session per symbol
  from an hour before the close (`pmcc_skew_samples`), what the market charged at the points the
  replay can only model:
  - the weekly ATM call and the call nearest 0.70 delta;
  - the year-long ATM call and the puts nearest 0.30, 0.20 and 0.10 delta.

  While it is on, the request keeps every symbol's year-long expiry, which the held-long arms stop
  asking for once they hold the symbol. It is telemetry: nothing reads it to trade, and a refused
  snapshot is journaled (`mode='skew_sample'`). `scripts/pmcc_shield_replay.py --skew-check` reads it
  back.
- **The provider refuses rather than guesses.** The OCC-root filter admits only the configured root.
  A split mid-position is unmodelled: a manual `--settle` plus a measurement break.

## Layout

| file | role |
|---|---|
| `src/cherrypick/pmcc/clock.py` | ET clock; control's expiration plan, the held-long plan (`leap_expiration`, `short_expiration`), session-close times. Pure. |
| `src/cherrypick/pmcc/engine.py` | arm roster and rules, leg selection (band long, ATM or delta short), worksheet math, settlement decomposition, fee stack and per-leg allocation. Pure. |
| `src/cherrypick/pmcc/provider.py` | read-only cache snapshots, the listing, the one-sided deep window; refuses rather than guesses. |
| `src/cherrypick/pmcc/management.py` | control verdict (or an arm's tv exit), the held-long verdict, execution gates, exposure flag. Pure. |
| `src/cherrypick/pmcc/book.py` | decisions → ledger rows: entries, closes, rolls, short sales and buybacks, settlement, disposal. |
| `src/cherrypick/pmcc/paper_loop.py` | mark, manage, enter, dispose, settle at the bell; journals the shield boundary. |
| `src/cherrypick/pmcc/analytics.py` | the one read-only query layer (`headline`, `exposure`, re-exports the tracker). |
| `src/cherrypick/pmcc/tracker.py` | `value_at` and everything valued through it: the tracker, `open_mtm`, `weekly_by_arm`. |
| `src/cherrypick/pmcc/skew.py` | the skew sampler's dates, targets and pick. Telemetry; pure. |
| `src/cherrypick/pmcc/db.py` | schema, additive migrations, stale-writer guard, writers. |
| `src/cherrypick/pmcc/stream_request.py` | declares symbols, open legs, per-symbol expirations, window hints. |
| `src/cherrypick/pmcc/stream_window.py` | deep-window width: computed per target expiry, escalated on misses. |
| `src/cherrypick/pmcc/cli.py` | `status` / `headline` / `worksheet` / `exposure` / `equity` / `ladder` / `tracker` / `tracker-index` / `weekly` / `arm-settings`. |

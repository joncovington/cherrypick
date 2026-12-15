# 154. Four stops on MEIC's live rule against its own 2.0x, from 2020: 1.8x, 2.2x, a tighter surviving side, and the short leg only

*Source: the study review of 2026-12-14. Item 7 (a tighter stop on the surviving side, and a stop on
the short leg only) was never run: `stop_policies` cannot price either, and MEIC's engine has neither.
Item 48 read 1.8x, 1.9x and 2.2x against live's 2.0x over 2022-05-16 to 2025-06-30 and failed; the
owner closed it and moved its 1.8x and 2.2x arms here. Declared here before any of it is run.*

**A retest, said out loud.** `s18` and `s22` are item 48's `rest-180` and `rest-220` (the stop
resting at the broker's model, filled at the minute's ask), judged there as a paired difference
against `live-1400` over 2022-05-16 to 2025-06-30 on the nightly store. Here the window starts in
2020 on the full set's store. `live` is item 149's, judged there on the same store and window.
`surv` and `short` have never been read.

**Look-alikes.** Item 48 (stop multiples, failed); the 2026-10-18/19 `pm-hold` / `pm-095` / `pm-200`
runs (0.95x lost to 2.0x in every span); item 149 (live's rule on this window); the live stop
overshoot read (`packages/backtest/scripts/meic_stop_overshoot.py`).

- **Question:** on MEIC's live rule, from 2020, does a per-side stop at 1.8x or 2.2x the credit, a
  surviving side whose stop tightens once the other side stops, or a stop that buys back only the
  short, earn more per session than live's own 2.0x, and does it clear the three bars by itself?
- **Where the edge would live:** **nowhere new.** A stop reshapes the condor's payoff and changes how
  it fills. The only possible gain is execution: fewer stops that recover, or a long that keeps gaining
  after its short is bought back.
- **The arms**, all on one run of MEIC's own engine over the full set's 60 s SPX store. Each is item
  149's `live`: the registry's `pm-200` (16 delta, 10 wide, its credit floor and call-delta ceilings)
  entering 14:00-14:30, one condor a session, its per-side stop at 2x the whole credit resting at the
  broker's model (a limit a tenth of the trigger above). The script refuses to run if `pm-200` no
  longer stops at 2x per side.
  - **`live`:** the reference. Reported, never judged here: item 149 judged it.
  - **`s18`, `s22`:** `live` with the stop at 1.8x and 2.2x the whole credit. Replayed by the engine.
  - **`surv`:** once one side stops, the surviving side's stop moves to 1.5x the whole credit (the
    source's widest cut, 25%). Composed.
  - **`short`:** when a side's stop fires, only its short is bought back, at that minute's ask; its
    long is held to settlement at intrinsic, uncapped, and pays $5 if it settles in the money. A long
    still held at an event force-close is sold at its bid. Composed.
- **How the composed arms are made.** MEIC's engine has neither rule, so each of `live`'s entries is
  walked again, minute by minute, through the same store's quotes by MEIC's own
  `paper.evaluate_open_trade`, with MEIC's own fees, and only the arm's change is made: `surv` sets
  the trade's `stop_trigger_current`, the key MEIC's evaluator already reads; `short` books the short's
  buy-back and the long's settlement itself. The composer also walks `live` under live's own rule, and
  **a session whose composed `live` net differs from the engine's by more than a cent leaves both
  composed arms with no verdict.** Before declaring, the composer reproduced `live`'s trades in item
  149's run to the cent on every session checked.
- **The observation:** one session in which the arm entered. Its return is the session's net over the
  buying power its condor held (width less credit, times 100 and its quantity), less the 3-month bill
  on that buying power for one day, item 149's measure. The composed arms enter exactly `live`'s
  sessions, at `live`'s buying power.
- **Window, one read:** every complete session the full set's SPX store holds from 2020-01-03 to the
  last one stored when the study runs, `splits: []`, settled at the official close.
- **The bars** (`RULE` in the script), per judged arm, every one must hold:
  - **capital:** the mean return above zero with a one-sided t of 2 or more, Holm at 0.05 across the
    four arms.
  - **tail:** the 99th-percentile one-year drawdown of a bootstrap of the sessions (10,000 resamples,
    seed 154, a year being the sample's own sessions a year) under two years of mean return.
  - **delta:** not applicable, as in item 149.
  - Fewer than 100 sessions entered is no verdict.
- **Against live** (`PAIRED_RULE`), also needed for a pass: on the sessions both entered, the mean of
  the arm's net less `live`'s above zero at a one-sided t of 2 or more over the window, and above zero
  in each half either side of 2023-07-01. Fewer than 100 paired sessions is no verdict.
- **Coverage floor:** an arm with more than 5% of the store's complete sessions refused by the replay,
  or a composed arm with more than 5% of them without a settlement close, is no verdict.
- **Minimum detectable effect:** about 1,500 sessions are stored; the run's own spread decides the
  smallest effect, reported with the paired lines.
- **Name split:** does not apply. One underlying.
- **Reported, never judged:**
  - `live`'s own line (sessions, net, fees, median buying power, worst session);
  - how many sides each arm stopped;
  - how many sessions the composer checked against the engine, and any it did not reproduce;
  - the kit's own lines beside every verdict: the SPY tail reference and each arm by VIX band.
- **Rival explanations, each with its check:**
  - *A calm stretch, fewer stops:* the paired difference must be above zero in both halves.
  - *The composer, not the rule:* the composed `live` must reproduce the engine's to the cent.
  - *Four arms tried, one passes by chance:* Holm across the four on the capital bar.
  - *A drawdown gain read as an edge:* a pass needs the net to beat `live`, not only the tail.
  - *A chosen setting:* 1.8x and 2.2x are item 48's; 1.5x is the source's widest cut.
- **Declared limits:**
  - The replay ticks once a minute: a stop that touches between minutes is missed, and a fill is
    priced at the minute's quotes.
  - `short` pays the short's ask at the minute its side's stop fires; a resting stop on one leg could
    fill nearer its trigger. It is the conservative bound.
  - `surv` and `short` are composed from `live`'s entries and never replayed as one loop. Each
    condor's exits are independent of the next session's, so this is exact wherever `live` is.
  - `s18` and `s22` were read over 2022-05-16 to 2025-06-30 by item 48, so a pass for either is
    provisional.
- **Data and results:** `packages/backtest/scripts/meic_stop_variants_item154.py study`, queued after
  its smoke. No fetch. Licensed: results stay under
  `~/.cherrypick/data/backtest/results/research/item154/`, and the register records the verdict
  without figures.
- **Forward check:** a passing arm has no paper arm; a pass proposes one, with its `forward` block, on
  the MEIC paper ledger before anything changes live.
- **Decides:**
  - **An arm passes:** a proposal to the owner to change live's stop that way at a declared
    boundary, after its paper forward check. Nothing changes live by itself.
  - **Every arm fails:** live's 2.0x stands, and item 7's two mechanisms are closed.
  - **A composed arm is no verdict because the composer did not reproduce `live`:** the composer is
    fixed under a logged correction and the study re-run.

```register-row
{
  "title": "Four stops on MEIC's live rule against its own 2.0x, from 2020: 1.8x, 2.2x, a tighter surviving side, and the short leg only",
  "legacy": false,
  "setup": "stop-rule",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "0dte",
  "measure": "per session entered, the session's net over the buying power its condor held, less the 3-month bill on it for a day: pm-200 entering 14:00-14:30 with its per-side stop resting at the broker's model at 1.8x (s18) or 2.2x (s22) the whole credit, the surviving side's stop moved to 1.5x once the other side stops (surv), or only the short bought back at the stop and the long held to settlement (short); each also against live's 2.0x session by session",
  "expected": "a stop that recovers fewer sides that would have recovered, or keeps the long's later gain, earns more per session than live's 2.0x and clears the three bars",
  "sample": "one run over every complete session the full set's SPX store holds from 2020-01-03, no split; s18 and s22 were read by item 48 over 2022-05-16 to 2025-06-30, so a pass for either is provisional; < 100 sessions entered = no verdict; > 5% of the stored sessions refused = no verdict; a composed arm is no verdict when the composer does not reproduce live to the cent",
  "rule": "RULE: splits [], the kit's capital bar at t bar 2 with Holm at 0.05 across s18, s22, surv and short, the tail bar (seed 154, 10,000 resamples) at two years of mean return, no delta bar; min 100 sessions; coverage 5%; AND PAIRED_RULE: the arm's net less live's above zero at t >= 2 over the window and above zero in each half either side of 2023-07-01, min 100 paired sessions",
  "mechanism": "a stop decides which losing sides are cut and at what price; a different level, a tighter surviving side or a kept long changes the payoff without changing the premium collected",
  "card": {
    "purpose": "Read four stop rules on MEIC's live condor against live's own stop, on every session held since the full set's store begins.",
    "hypothesis": "A slightly tighter or looser stop, a tighter surviving side, or buying back only the short earns more per session than live's stop and clears the bars by itself.",
    "hope": "Either a stop that earns more than live's, or a clear answer that live's stop is as good as these four, so the two older stop questions can close.",
    "if_pass": "The passing stop becomes a proposal to change MEIC's live stop at a declared boundary, after a paper forward check.",
    "if_fail": "Live's stop stands and the two older stop mechanisms are closed; nothing in MEIC changes."
  },
  "rivals": [
    {"explanation": "a calm stretch means fewer stops", "check": "the paired difference above zero in both halves"},
    {"explanation": "the composer, not the rule", "check": "the composed live reproduces the engine's to the cent, or the composed arms are no verdict"},
    {"explanation": "four arms tried, one passes by chance", "check": "Holm across the four on the capital bar"},
    {"explanation": "a drawdown gain read as an edge", "check": "a pass needs the net to beat live session by session"},
    {"explanation": "a chosen setting", "check": "1.8x and 2.2x are item 48's; 1.5x is the source's widest cut"}
  ],
  "scripts": [
    "packages/backtest/scripts/meic_stop_variants_item154.py"
  ],
  "tests": [
    "packages/backtest/tests/test_meic_stop_variants_item154_script.py"
  ],
  "results": [],
  "retest": null,
  "retest_note": "Item 48's rest-180 and rest-220 arms read again from 2020 on the full set's store, beside item 7's two mechanisms, never run before; live is item 149's."
}
```

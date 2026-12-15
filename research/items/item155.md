# 155. SPX's close against its largest-exposure strike on each side, read against the mirror point, from 2020

*Source: the study review of 2026-12-14. Item 12's pin read compared the close's direction from spot
on each side alone, which made the two sides complements, so it could never pass. This is that read,
made one that can fire. Declared here before any of it is run.*

**A retest, said out loud.** Item 12 (GEX levels, failed) declared this read and ran it in a form that
tested nothing; its barrier and regime reads failed and are not run again. The look-alikes are item
12 and the GEX sign-gate replays it names.

- **Question:** at a fixed time of day, does SPX close near its largest-exposure strike more often than
  near the point the same distance away on the other side of spot, on both sides of spot at once?
- **Where the edge would live:** a **flow effect**, dealer hedging pulling price toward a strike of
  large long gamma into the close. Signal only: no option is priced.
- **The reads:** over the full set's 60 s SPX same-day store, at 10:00, 12:00 and 14:00 ET, spot is the
  store's last at or before the time and the profile is its latest `gex_profile_history` snapshot at
  or before it, at most 15 minutes old, never a later one. On each side of spot the level is the
  strike of largest exposure, two ways:
  - **`gamma`:** the largest absolute net exposure, through `core.quotehistory.profile_surface` (the
    suite's one GEX engine);
  - **`oi`:** the largest call plus put open interest.

  Two level types at three times make six arms (`gamma-1000` ... `oi-1400`).
- **The observation:** one session and one side. With the level `d` points from spot, the session
  scores `hit - control`: `hit` is 1 when the official close is within `d / 2` of the level, `control`
  is 1 when it is within `d / 2` of the mirror point (spot less the level's offset). A level under 5
  points from spot is not read.
- **Why the mirror point:** drift carries the close toward one side and away from the other, so it
  lifts one side's score and lowers the other's by the same amount. A pin lifts both. Requiring both
  sides is what separates the two.
- **Window, one read:** every complete, full trading session the store holds from 2020-01-03 to the
  last stored when the study runs, `splits: []`. Half days are skipped. The close is the store's
  official one (the vendor's index close, or the public file's where it was corrected); a session
  without one is left out and counted.
- **The bars** (`FORECAST_RULE` in the script; a signal prices nothing, so there is no capital or tail
  bar), per arm, every one must hold:
  - on **both** sides, the mean score above zero at a one-sided t of 2 or more, with Holm at 0.05
    across the six arms on the weaker side's p;
  - on both sides, the mean score above zero in each half either side of 2023-07-01.
  - Fewer than 100 scored sessions on an arm's thinner side is no verdict.
- **Coverage floor:** a session without an official close is counted and reported; a decision time
  with no profile in the 15 minutes before it is not scored.
- **Minimum detectable effect:** about 1,500 sessions are stored; the run's own spread decides the
  smallest effect, reported on each side's line.
- **Name split:** does not apply. One underlying.
- **Reported, never judged:** each arm's sides over the window and each half (n, mean, t, p), its
  Holm p, the session count and the sessions without an official close.
- **Rival explanations, each with its check:**
  - *Drift:* the mirror baseline and both sides required.
  - *Round strikes near spot:* the baseline sits at the same distance, so distance alone scores zero.
  - *Six arms tried, one passes by chance:* Holm across the six.
  - *One regime:* above zero in both halves.
- **Declared limits:**
  - The store's gamma is computed from the vendor's IV, not a live feed, and covers the same-day
    expiry only.
  - The store holds no Tuesday or Thursday sessions in 2021.
  - Snapshots come about every five minutes, so a reading can be up to 15 minutes old.
- **Data and results:** `packages/backtest/scripts/gex_pin_item155.py study`, queued after its smoke.
  No fetch. Licensed: results stay under `~/.cherrypick/data/backtest/results/research/item155/`, and
  the register records the verdict without figures.
- **Forward check:** none; a signal has no paper arm. A pass proposes a priced study.
- **Decides:**
  - **An arm passes:** a priced study of a fly at that level at that time, declared as its own item.
  - **Every arm fails:** GEX pin levels are closed with the barrier and regime reads; nothing in the
    suite reads them.

```register-row
{
  "title": "SPX's close against its largest-exposure strike on each side, read against the mirror point, from 2020",
  "legacy": false,
  "setup": "gex-levels",
  "side": "signal",
  "structure": "none",
  "window": "0dte",
  "measure": "per session and side, hit less control: the official close within half the level's distance of the largest gamma or open-interest strike, less within that band of the mirror point the same distance across spot, at 10:00, 12:00 and 14:00 ET",
  "expected": "the close lands near the level more often than near its mirror on both sides at once, which drift cannot produce",
  "sample": "one run over every complete full session the full set's SPX store holds from 2020-01-03, no split; < 100 scored sessions on an arm's thinner side = no verdict",
  "rule": "FORECAST_RULE: on both sides the mean score above zero at t >= 2 with Holm at 0.05 across the six arms on the weaker side, and above zero in each half either side of 2023-07-01; min 100 per side",
  "mechanism": "dealers long gamma at a strike sell into rallies toward it and buy dips toward it, pulling the close in",
  "card": {
    "purpose": "Read whether the index closes near its largest dealer-exposure strike more than near the matching point on the other side of spot.",
    "hypothesis": "The close is pulled toward the strike of largest exposure on both sides of spot at once, which drift alone cannot do.",
    "hope": "A level that pins the close often enough to price a fly at it, or a clean close to the last open GEX read.",
    "if_pass": "A priced study of a fly at the passing level and time is declared as its own item.",
    "if_fail": "GEX pin levels are closed with the barrier and regime reads; no module reads them."
  },
  "rivals": [
    {"explanation": "drift toward one side", "check": "the mirror baseline and both sides required"},
    {"explanation": "round strikes near spot", "check": "the baseline sits the same distance from spot"},
    {"explanation": "six arms tried", "check": "Holm across the six"},
    {"explanation": "one regime", "check": "above zero in both halves"}
  ],
  "scripts": [
    "packages/backtest/scripts/gex_pin_item155.py"
  ],
  "tests": [
    "packages/backtest/tests/test_gex_pin_item155_script.py"
  ],
  "results": [],
  "retest": null,
  "retest_note": "Item 12's pin read, which compared the two sides by direction alone and so could never pass, read again with a mirror baseline on both sides; its barrier and regime reads are not run again."
}
```

# cherrypick-pmcc

**Retired 2026-11-08; off by default.** The module ships switched off and stays in the tree so it can be reinstated.
An install retired it with `defaults.wind_down`, which stops entries and closes what is open; the module goes
off once flat. To reinstate: set `modules.pmcc.enabled` to true in the suite config (the
**Modules & symbols** section of the console's Config page, or `~/.cherrypick/config.json`), `enabled` to
true on the `shield`, `shield_hold` and `shield_guard` arms in `pmcc.json`, and `defaults.wind_down` to
false or remove it. It is paper-only either way.

PMCC: a paper-only module that holds a deep-ITM call and sells a shorter call against it, on XSP, QQQ, GLD,
IWM, SLV and SMH and the stocks AMZN, TSLA, AMD, NVDA and PLTR. The trade is three arms, each its own
portfolio:

- **`shield`** and **`shield_hold`** follow a published held-long design ([credited](../../docs/strategy-sources.md)): hold a ~1-year call near
  0.90 delta (the broker's, 0.88-0.92) and sell a 0.70-delta weekly call against it, rolled every
  week until the long reaches 45 DTE. `shield` also rolls early once the short has decayed or been
  breached; `shield_hold` holds each short to Friday.
- **`shield_guard`** holds like `shield_hold` but rolls an in-the-money short once its extrinsic is nearly
  gone, the point where a real short risks early assignment.
- A short spanning an ex-dividend date or, on a stock, an earnings announcement is refused.

A config must declare the shield arms to run them; the shipped example does, with each switched off. The
code also keeps `control` (a ~21-DTE long re-bought each cycle), which is off.

What history found: holding the long beats re-buying it, and the short's edge rests on the implied-volatility
assumption ([research/pmcc-shield-study.md](../../research/pmcc-shield-study.md); the stock names were
replayed on their own vol indices and every one lost to the shield). Paper readouts are in the console's
PMCC page.

XSP settles in cash and every other symbol physically, so each symbol is read as its own population. A
held-long position closes about ten months after entry, so judge the shield arms by their
marked-to-market weekly readout (the console's "weekly by arm" and tracker tab), not by closed
results. The experiment design, the honesty rules (early assignment on the physical symbols is measured,
not modelled, so their paper results are an upper bound) and the layout are in [CLAUDE.md](CLAUDE.md).

```bash
pip install -e ../core -e .[dev]
python -m cherrypick.pmcc.paper_loop --status
python run.py tracker-index
python -m pytest
```

Config: the machine's copy is `~/.cherrypick/config/pmcc.json`; a git-ignored in-repo `config.json`
is still read, and with neither the module runs off `config.example.json`. The example's `_note`
keys are the design document, and it ships the full roster.

## Commands

```bash
python -m cherrypick.pmcc.paper_loop --once        # one gated tick (what the supervisor spawns off-session)
python -m cherrypick.pmcc.paper_loop --interval 60 # the in-session resident loop
python -m cherrypick.pmcc.paper_loop --status      # one JSON health object (watchdog contract)
python -m cherrypick.pmcc.paper_loop --settle --date 2026-10-09 --price 71.23 [--symbol SLV]  # official print
python run.py status                               # open positions + the expiration plan
python run.py headline [--era ALL]                 # closed results per arm and symbol
python run.py tracker-index                        # every position the tracker can show
python run.py tracker --position SLV:shield:2026-10-05   # one position, week by week
python run.py weekly [--era ALL]                   # the arms' weekly A/B
python run.py equity [--era ALL]                   # each arm's daily marked equity and tear sheet
python run.py exposure                             # the early-assignment-exposure telemetry
python run.py arm-settings [--session 2026-10-27]  # each arm's settings in words (Compare › settings)
python ../../scripts/archive/pmcc_leap_probe.py            # what each symbol lists ~1 year out (network, read-only)
python ../../scripts/pmcc_shield_replay.py         # the 2011- replay behind the shield arms, put benchmark included
python ../../scripts/pmcc_shield_replay.py --skew-check   # the model against the sampled skew
python -m pytest                                   # temp CHERRYPICK_HOME; no broker, no streamer needed
ruff check . && ruff format .                      # line-length 110
```

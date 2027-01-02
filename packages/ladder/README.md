# cherrypick-ladder

> **EXPERIMENTAL and off by default.** The paper loop is the module's normal mode. It also has a live
> path (gates, a daily arm and an order path) that ships in dry-run and off: with `live.dry_run` true,
> the shipped value, it reads the broker and journals the orders it would send, and places nothing. To
> turn the paper loop on, copy `config.example.json` to `~/.cherrypick/config/ladder.json` and set
> `modules.ladder.enabled` in the suite's config; the orchestrator then runs it as the `ladder-paper`
> job. Or run it by hand with the commands below.

ladder buys a leveraged index fund in lots when it falls 7% and sells each lot on its own at +4% of
what it paid. It starts with TQQQ and four arms: `session` (the Discord group's rule: each session
steps down 7% at a time from the previous close), `chain` (item 26's: each further lot 7% under the
last one bought, across sessions), `once` (item 26's base: one lot a session, 7% under the previous
close) and `decay` (item 27's fix for long holds: the target falls to breakeven after a month). A fifth,
`close-reset`, ships off: `session`'s steps from the latest regular close, so its levels move at the
close and its count starts again (paper only). Item 26 failed its history test; this runs it in paper
to watch it at real quotes. A sixth, `live-shadow`, ships off: paper's twin of the live arm (see CLAUDE.md, The follower).

A paper arm can buy and sell one fund at its own levels, such as 4% down and 2% up on TQQQ: `levels` in the
arm's block. The arm live trades by takes none. No size has shown an edge.

A paper arm can also trade only some of the funds: `"symbols": ["TQQQ"]` in its block. Without a list it buys
every fund in `names`, so give the arms already running a list before you add a fund. A fund you switch off or
take out stops being bought, and the lots held are still sold. Take it out of the arms' own lists first: an arm that
lists a fund `names` lacks is skipped whole, and `python -m cherrypick.ladder.cli check` says so.

See [CLAUDE.md](CLAUDE.md) for the rule, what paper adds to it, the money layout and the stream needs.

```bash
pip install -e ../core -e .[dev]
python -m cherrypick.ladder.paper_loop --status
python run.py summary
python -m pytest
```

Config: the machine's copy is `~/.cherrypick/config/ladder.json`. Without it, the module runs off
`config.example.json`, whose `_note` keys document every setting.

## Live

Off until you set `live.enabled` and write the `live.gate0_confirmed` attestation by hand, and sending
nothing until you also set `live.dry_run` to `false`. `live_loop --status` lists every gate with its
verdict (no broker call). Arming is one day at a time: `live_loop --arm --confirm YES`, the
`/live-ladder-start` command, or, with `live_arming` on in `console.json`, the switch on the Live page.
Set `live.arm_persists` to `true` by hand and the next arm stands every trading day until you disarm it
instead; switching off `live.enabled`, the attestation or the module, or `live.dry_run` going false on
an arm given in dry-run, ends it.
An arm covers the symbols listed when you gave it. Add one later and it buys nothing until you arm again.
The supervisor's `ladder-live` job (from the suite config's `modules.ladder.live`) runs `live_loop --once`
every minute while the arm record is valid, and not otherwise. In dry-run each buy it would place
is also checked at the broker, with the sell that buy would lead to (a `sell_check` row in the journal; nothing
is placed). The ladder buys only
with settled cash in a cash account. The Config page cannot change `live.enabled`, `live.dry_run`,
`live.arm_persists`, the attestation, the arm or any limit. [CLAUDE.md](CLAUDE.md) has the gates, limits, tick order and ledger.

**A paper pair** runs the same live loop on an Alpaca paper account, with simulated orders and no arm, beside
the real one. None ships. [Going live](../../docs/guide/going-live.md#practising-on-an-alpaca-paper-account)
has the steps.

**A second real account**, on another broker login, can trade its own symbols inside
its own limits, beside the main one, with its own arm and ledger. None ships. [Going live](../../docs/guide/going-live.md#trading-the-ladder-in-the-second-login)
has the steps.

## Commands

```bash
python -m cherrypick.ladder.paper_loop --once          # one tick
python -m cherrypick.ladder.paper_loop --interval 60   # the resident loop, until session_end
python -m cherrypick.ladder.paper_loop --status        # one JSON health object
python run.py status | lots [--arm A] [--open|--closed] | summary [--arm A] [--live]
python run.py changes [--live]                          # each arm beside the one it changes a rule of, the lots behind the gap, and the rule changes on record; --live: what live trades by
python run.py guide                                     # the rule as the settings have it now, paper's and live's, and one made-up week worked by it; opens no ledger
python run.py costs [--live]                            # what fees took from each arm; live's fees by side, and its fills beside its twin's
python run.py performance [--since YYYY-MM-DD] [--live]  # each arm's path to its total, how far it fell, what it tied up; live beside its twin
python run.py shadow [--arm A] [--since YYYY-MM-DD]     # each armed day's live buys (dry-run or placed) against paper's twin (the follower, else live.arm)
python run.py day [--date YYYY-MM-DD] [--live]          # one session as what happened: fills, each arm's money, next buys
python run.py held [--live]                              # every open lot now at the bid, and each arm's room to buy more
python run.py arms [--live]                              # each arm's rule and levels, what it waits for, what it has made; live beside its twin
python run.py decisions [--date YYYY-MM-DD] [--live]     # one session's log and missed minutes, and the buys skipped since the start
python run.py sold [--from D] [--to D] [--fund F] [--live]  # every sold lot, and each arm's sold and open lots summed
python run.py sold-lot --id LOT [--live]                 # the bids recorded while one sold lot was held
python run.py <any read with --live> --live --login margin  # the same read of a further real account
python run.py backfill --arm A --date YYYY-MM-DD [--replace] [--dry-run]  # replay a late follower's latest session (writes)
python -m cherrypick.ladder.live_loop --status         # the live gates, the arm, dry-run or live
python -m cherrypick.ladder.live_loop --once           # one live tick; sends nothing while live.dry_run is true
python -m cherrypick.ladder.live_loop --status|--check|--once --login alpaca.paper  # the same for a paper pair; --check reads its latest session back
python -m cherrypick.ladder.live_loop --status|--arm|--disarm|--once --login margin  # the same for a further real account
python run.py pair-compare --login alpaca.paper [--since YYYY-MM-DD]  # the pair beside the real ladder and paper's twin, by buy level
python -m pytest
```

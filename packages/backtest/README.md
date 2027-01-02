# cherrypick-backtest

Backtests of the suite's own rules over licensed vendor history. Read [CLAUDE.md](CLAUDE.md) first:
the vendor's licence decides where data and results may go.

## Setting it up

1. **Get the API key.** Sign in at <https://www.thetadata.net>, open the account dashboard, and copy
   the API key. The account needs a subscription that covers what you will fetch, and `vendor.subscription`
   in the config names it. Options Value serves intraday quotes and open interest from 2020, two
   requests at a time; the fetch computes delta and IV from the quotes. Options Standard adds the
   vendor's own greeks and IV, option prints and history from 2016, four at a time.
   The stock Value tier serves stock quotes each minute, 04:00 to 20:00 ET, and end-of-day closes
   from 2021-01-04 (`fetch-stock-minutes`).
2. **Store it in the keyring** (never in a file):

   ```
   python -m cherrypick.backtest key set
   ```

   If the key is already in the `THETADATA_API_KEY` environment variable, `key import-env` copies it
   once; then remove the variable, since the suite reads the keyring only.
3. **Write the config.** Copy `config.example.json` to `~/.cherrypick/config/backtest.json` and set
   `"enabled": true`. Unknown keys are refused, so a typo fails loudly.
4. **Check it:** `python -m cherrypick.backtest status` shows the config, whether the key is present
   (never the key), the store and the licence clock.
5. **Install the vendor library** (only the fetch needs it): `pip install -e "packages/backtest[thetadata]"`.

## Fetching

```
python -m cherrypick.backtest fetch --from 2026-10-13 --to 2026-10-16              # 15 s, the recorder era
python -m cherrypick.backtest fetch --cadence 60 --from 2022-05-16 --to 2026-10-16 # history, 1 minute
python -m cherrypick.backtest coverage [--cadence 60]                              # complete and refused
```

The fetch is the package's only network path. It skips sessions already complete (`--refetch` to
redo one), records every refusal with its reason, and asks for two requests per session, one session
at a time by default. However many workers run, the client never has more requests in flight
than the tier allows (`settings.concurrency`: Value 2, Standard 4). Each cadence is its
own store file. The vendor does not serve sub-minute history before 2026, so history is fetched at
1 minute. Every vendor call carries a deadline; a call that stalls is retried on a fresh channel of
the same session, and the retry is logged.

**Run one client at a time.** The account has one session; a second login with the same key (a
probe, the Theta Terminal) ends the fetch's, and the fetch stops rather than recording refusals. To
check something by hand while a fetch runs, use the vendor's staging environment:
`client_for(settings, env="STAGE")` in Python, or a second Theta Terminal with `mdds_type = "STAGE"`
on port 25504. A staging login leaves the fetch's session alone. Its quotes match production, but
its greeks differ slightly, so it is never used to build a store.

## Running

```
python -m cherrypick.backtest run flies --arms range-high --window design --cadence 60
python -m cherrypick.backtest fetch-vix --from 2026-10-13 --to 2026-10-16      # VIX minute series for MEIC's replay
python -m cherrypick.backtest fetch-vix --recorded-only --from 2026-08-24 --to 2026-12-04   # from the recorder only, no vendor login
python -m cherrypick.backtest run meic --arms <arm> --window design --cadence 60
python -m cherrypick.backtest run meic --arms <arm> --window all --from 2026-10-13 --cadence 60   # forward only
```

MEIC is the second module. A store is taken as recorded: nothing is checked against the recorder
before a run. Every design evaluation is recorded as a trial; any window runs as often as asked. Reports go to `~/.cherrypick/data/backtest/results/` and nowhere else.
`--provisional`, `--unvalidated-holdout` and `--spend-holdout` are accepted and do nothing.

## Signal studies

A signal studied on the underlying alone, before any option is priced: what the price did after each
firing of a `cherrypick.core.signals` spec, against the same window on sessions that had not fired by
then. Write a request (the keys are in `signalstudy.py`'s docstring) and run it:

```
python packages/backtest/scripts/signal_study.py run --request my-signal.json
python -m cherrypick.backtest read signals                 # every result in brief
python -m cherrypick.backtest read signal --name my-signal # one result
```

The bars come from technicals' daily history (2011 on), the gex recorder's minutes, or the vendor's
minute store. Results over the first two are ours and live in `~/.cherrypick/data/backtest/signals/`,
so they outlive a subscription. Results over the vendor's are licensed and live under `results/signals/`,
which `purge --derived` removes. A result is descriptive. A verdict still needs a declaration.

## Disk space

Every run keeps one small database per session, and a long run over a gigabyte of them. Once a run has
finished they are only read, so Windows can compress them in place:

```
python -m cherrypick.backtest compress-runs            # dry run: how many files, and their size now
python -m cherrypick.backtest compress-runs --apply    # compresses every finished run
```

Everything still opens them as before. `--run <id>` takes one run, `--verify` compares each file's contents
before and after, and `--unfinished` also takes runs that never finished and have been idle for a day. A run
that could still be resumed is never touched. It needs an NTFS drive; on Linux, use the compression built into
btrfs or zfs.

The full set's intraday chain stores (`TLT-near-1m.db` and the like) keep each row's key twice. This rebuilds
one so that it keeps it once:

```
python -m cherrypick.backtest lean-store --store TLT-near-1m.db            # dry run: what it needs
python -m cherrypick.backtest lean-store --store TLT-near-1m.db --apply    # rebuild it, keep the old file
python -m cherrypick.backtest lean-store --store TLT-near-1m.db --drop-old --apply   # then delete the old file
```

`--all` in place of `--store` rebuilds every store, the smallest first, and can be stopped and run again. Add
`--drop-old` to it to delete each old file once its store has passed, so that the disk needs room for one copy of
the largest store only. Expect hours for the full set.

This is optional: both layouts read and write the same, and an upgrade never does it for you.

Past months take far less room again as Parquet files. This moves every month but the newest two, compares every
row, and leaves the stores reading as before:

```
python -m cherrypick.backtest month-store --all                        # dry run: how many months would move
python -m cherrypick.backtest month-store --all --drop-old --apply     # move them, deleting each old file as it passes
```

Run it while no backtest is reading the stores. It is optional too, and can be stopped and run again. It needs
`polars`, which comes with the vendor's client.

Every row is compared before the new file takes the store's name, and a pass that stops leaves the store as it
was. Run it while no study is reading the store; fetches wait for it. It needs free disk for the second copy,
and the space comes back only with `--drop-old`. To go back instead, delete the store and give `<store>.fat`
its name.

## The nightly fetch

The orchestrator's `backtest-fetch` job (off by default) runs `fetch --cadence 60 --recent 5` on
trading days at 18:45 ET, so each new session reaches the store. Turn it on in the suite config:

```
"backtest": {"fetch": true}
```

then re-run `install` so the schedule picks it up. The job needs the vendor library in the suite's
Python (`pip install -e "packages/backtest[thetadata]"`). While it runs it holds the vendor account's
only session.

## Connection

| Setting | Default | Meaning |
|---|---|---|
| `vendor.transport` | `python` | Talk to the vendor directly through its Python library; no terminal needed. |
| `vendor.terminal.host` / `port` | `127.0.0.1` / `25503` | Only for `transport: terminal`: a local Theta Terminal (REST v3). |
| `vendor.max_concurrent_requests` | `4` | The account-wide cap for the tier (Free 1, Value 2, Standard 4, Pro 8). |
| `vendor.credential` | `cherrypick-thetadata` / `api_key` | The keyring service and entry holding the key. |

## Ending a subscription

Set `vendor.license.terminated_on` to the end date. The licence requires everything fetched to be
deleted within 30 days of it:

```
python -m cherrypick.backtest purge            # dry run: lists what would go
python -m cherrypick.backtest purge --apply    # removes the vendor data
```

`--derived` also removes results computed from the data. The nightly backup never copies the vendor
data. It does copy the results, so the last backup holds them until the next night's replaces it.

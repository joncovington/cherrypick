"""Supervisor job specs and pure schedule math.

The supervisor daemon (`orchestrator/supervisor.py`) replaces ~13 Windows Task Scheduler entries
with one process. Everything *decidable* lives here as pure functions over (spec, state, now) so the
schedule semantics — ET wall-clock, trading-day/window gates, missed-fire policy, DST behavior —
are unit-testable with fake clocks and never depend on the daemon's own loop.

Derivation (`derive_jobs`) reads the SAME config blocks `tasks.registry_snapshot` reads — the job
table is a projection of config, never a parallel source of truth. Each block derives inside its own
try/except so one malformed block disables one job, never the daemon.

Missed-fire policy (the schtasks behaviors we must consciously replace):
- interval jobs: `next_run` is set from the actual start time, so after sleep/hibernate the job
  fires ONCE immediately and then resumes cadence — never a burst of catch-up fires.
- daily/monthly jobs: fire-once-if-missed inside a per-job catchup window (judged on the ET
  calendar date), else record `missed` and skip to the next occurrence. Catchup windows are
  conservative and per-job: a 15:45 earnings entry fired at 17:00 would trade a dead session.
- DST: all schedule math is ET wall-clock (`timeutil.now_et`). Fall-back's repeated hour can't
  double-fire a daily job (the fired-date stamp is per calendar date); spring-forward's missing
  hour resolves to the first following instant. No suite job is scheduled inside 02:00–03:00.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from cherrypick.core import exitcodes
from cherrypick.core.auth import SHARED_SERVICE

from . import config as cfgmod
from . import external_reports as extrep
from . import timeutil

KIND_INTERVAL = "interval"
KIND_DAILY = "daily"
KIND_MONTHLY = "monthly"
KIND_RESIDENT = "resident"

# How late a refresh of the income lists may start. One must also be due more than this long before the
# recorded run, so that even a late one has started first.
INCOME_REFRESH_CATCHUP = 30

# Per-job catchup windows (minutes) for daily/monthly jobs — how late a missed fixed-time fire may
# still fire after wake/restart. Entry is tight (aligned under the 35-min entry-SLA grace so the
# watchdog still owns that alarm); archive is a week (idempotent, only touches finished months).
# A job that runs at several times (`JobSpec.times_et`) takes one entry per time: `manage-eval` and
# `manage-eval-also`, and the numbered or `-retry`/`-late` keys of the others, each the catch-up of
# that slot (`_slots`). A slot's catch-up also ends at the next slot.
CATCHUP_MINUTES = {
    "entry": 30,
    "exit": 120,
    "reconcile": 240,
    "log-archive": 7 * 24 * 60,
    "research-retests": 7 * 24 * 60,
    # The full set's nightly refresh: one queued later the same day plans through the same session,
    # and the next trading morning's covers a missed one anyway.
    "fullset-refresh": 12 * 60,
    # A missed night is worth running late in the day rather than not at all; the online backup API
    # makes a copy under a writing loop safe.
    "suite-backup": 20 * 60,
    # Generous: the map only changes when a contract rolls (monthly), and a missed refresh
    # degrades safely -- the recorder drops its futures readings rather than sampling a
    # rolled-off contract -- so catching one up late is strictly better than skipping it.
    "futures-contracts": 8 * 60,
    # The guard check is worth something only before entries open: a late one still reports, but
    # past 09:25 it can no longer warn ahead of the bell, so it stops catching up there.
    "guard-mutants": 35,
    # The login check is worth something only before the open: a late one still reports, but past
    # 09:25 the loops it warns about are already starting.
    "preopen-check": 55,
    # Very generous: the calendar reaches weeks ahead, so a late pull is harmless while a skipped
    # one eventually starves the scanner. Catching up beats waiting for tomorrow.
    "earnings-dolt-pull": 12 * 60,
    # pmcc's earnings calendar lapses a week before the Dolt horizon, so a day's miss is harmless and
    # catching up through the morning keeps the open's entries answerable.
    "pmcc-earnings-refresh": 6 * 60,
    # A missed review is worth catching up on: the fact set is the input to every read surface,
    # and a session with no artifact is a hole in the trend rather than a late report.
    "review-provisional": 180,
    "review-final": 240,
    "review-narrative": 240,
    # Tight on purpose, unlike the review's: a pre-open pack caught up at 11:00 describes a market
    # that already opened. Late enough to still fire after a 09:00 wake, dead by mid-morning.
    "morning-factpack": 90,
    "morning-narrative": 90,
    # The daily position evaluation judges the session's marks; caught up any time before the close it
    # still describes today's positions, after the close it would judge stale ones.
    "manage-eval": 5 * 60,
    # The day's further runs (`manage.also_at`) are refreshes: a missed one is overtaken by the next,
    # so it catches up for an hour and no more.
    "manage-eval-also": 60,
    # Sunday's run reads Friday's quotes all evening; a late one is the same reading.
    "manage-eval-sunday": 4 * 60,
    # The time-spread scan quotes the front week: an hour late is still that session's scan.
    "manage-time-spreads": 60,
    # The market files: the evening fetch is good until the pack builds at 08:30, and the pre-pack
    # retry is worth nothing after it.
    # The end-of-day landing reads the local Dolt clones; a late one is the same landing, and the
    # stage and rotation engines read it after the close, so it catches up well into the day.
    "technicals-land": 12 * 60,
    "technicals-report": 12 * 60,
    # A rerun rebuilds the same close's lists from the same store.
    "technicals-stage-lists": 6 * 60,
    # Mirrors the lists built that morning; it refuses any other file itself (--built-today).
    "technicals-stage-watchlists": 6 * 60,
    # Incremental top-ups from the local Dolt clones: a late one is the same landing.
    "technicals-history": 12 * 60,
    "technicals-fundamentals": 12 * 60,
    # packages/fundamentals: the SEC and Damodaran fetches skip what they hold, the landing is
    # incremental, and a rerun rebuilds the same session's fair-value file from the same stores.
    "fundamentals-sec": 12 * 60,
    "fundamentals-damodaran": 12 * 60,
    "fundamentals-land": 12 * 60,
    "fundamentals-valuation": 12 * 60,
    # A rerun rebuilds the same session's board from the same store.
    "technicals-board": 12 * 60,
    # Dividend histories change weekly at most; a late fetch is the same fetch.
    "technicals-dividends": 12 * 60,
    # A reading of the day's close: a run after the next open would record the next session instead,
    # which the file keys correctly but is not the day that was missed.
    "technicals-iv-rank": 600,
    # The previous session's figure whenever it runs that evening; its readers run from 18:48.
    "technicals-dollar-volume": 240,
    # The month's times as the evening sees them; the late calendar pass still reads a late fetch.
    "technicals-earnings-times": 240,
    # The file accumulates and a sector rarely changes, so any time that evening is the same fetch.
    "technicals-sectors": 240,
    # Append-only: a late fetch still lands every event, only with a later first-seen time.
    "technicals-revisions": 12 * 60,
    # A year of each name replaced whole, so any time that evening is the same fetch; the morning
    # check reads whatever was fetched last.
    "technicals-yahoo-adjusted": 240,
    # Local files only; a late check is the same check, and the next morning's covers a missed one.
    "technicals-adjust-check": 12 * 60,
    "technicals-land-check": 12 * 60,
    # The source registry's spans: read-only and idempotent, so a late run is the same run.
    "sources-inventory": 12 * 60,
    # Each symbol's earnings and ex-dividend dates, replaced whole from local stores: a late run is the same.
    "symbol-events": 12 * 60,
    # The event-date file, rebuilt whole from the calendar files: a late run is the same file.
    "automations-events": 12 * 60,
    # Prices whatever the store lacks, so a late run is the same run; the next night covers a missed one.
    "excursions-meic": 12 * 60,
    # Prices what the store lacks, in time-budgeted chunks: a late run is the same run, and the next
    # night takes up what a chunk left.
    "attribution-meic": 12 * 60,
    # A replay of a recorded day reads files only; the same day replays the same way later.
    "automations-replay": 12 * 60,
    "technicals-liquidity": 120,
    # A rerun rebuilds the same session's list from the same files; its readers run at 18:50-19:10.
    "technicals-securities": 120,
    # A rerun rebuilds the newest reading's lists; the console reads them whenever they land.
    "technicals-income-lists": 8 * 60,
    # A rerun replaces the session's file, so a late one is the same calendar; the late pass covers
    # the rest of the evening.
    "technicals-earnings-calendar": 240,
    "technicals-earnings-calendar-late": 120,
    # A night's history is good any time before the next evening's.
    "technicals-earnings-history": 240,
    # Local files only and idempotent (an already-scored session is skipped), so any time that day.
    "technicals-screeners": 12 * 60,
    # Rebuilt whole from the history store, so any time that day is the same file; the measure run
    # that reads it starts at 11:30.
    "technicals-skate": 12 * 60,
    # Ahead of the 06:15 landing; a late fetch is the same fetch, and the landing after it picks it up.
    "technicals-index-bars": 12 * 60,
    # Bars are keyed by their start and the fetch restates the last few sessions, so a late run is
    # the same fetch; the feed keeps months of 5m, so a missed day is still there the next.
    "vol-curve-bars": 12 * 60,
    # Same shape as vol-curve-bars, but the feed keeps only 8,000 one-minute bars (about six days of a
    # future), so a missed day is still there the next morning, not a week later.
    "profile-bars": 12 * 60,
    # Same shape again: hourly and daily bars restated over five days, which the feed keeps for months.
    "gold-bars": 12 * 60,
    # The vendor's sessions for the last few trading days; idempotent (complete sessions are
    # skipped), so a late run is the same fetch and the next night's covers a missed one anyway.
    "backtest-fetch": 12 * 60,
    "market-files": 600,
    "market-files-retry": 40,
    # Priced at the close for the next morning's pack; a late run still prices that close.
    "earnings-moves": 600,
    # Only worth fetching while the morning's narrative is still to be written.
    "fetch-headlines": 10,
    # The nightly regime-cuts artifact (flies, meic; 2026-09-19). One caught up at 20:00 still serves
    # the console; past that the next session rewrites it.
    "regime-cuts": 240,
    "trade-report": 240,
    # The vendor-edition collector (the market-report fixture feed). An edition fetched late is
    # still the same edition, so the morning pair catches up to mid-morning; the retry is the
    # second chance, not a second request (a day already saved is skipped). The evening chart
    # capture keys its files by the session of the latest bar, so a late one still files right.
    # The browser checks (2026-10-09): only useful before the run they check, so a short window.
    "report-browser-check": 15,
    "report-edition": 180,
    "report-edition-retry": 180,
    "report-charts": 300,
    # The stock-universe builder. A measurement must land inside regular hours, and the script
    # refuses outside its window, so a missed slot catches up only while the window is still open;
    # the evening harvest is idempotent (orders merge by id) and good any time before the next day.
    "universe-measure-1": 90,
    "universe-measure-2": 60,
    "universe-daily": 300,
    "report-screener-greeks": 180,
    # The late slot is the night's last chance at today's lists, and fails when they never came:
    # its catch-up must end before midnight ET, when 'today' becomes tomorrow.
    "report-screener-greeks-late": 25,
    # Listings only, keyed by the day it runs; any time that evening is the same strikes.
    "report-earnings-strikes": 240,
    "report-screener-measure-1": 60,
    "report-screener-measure-2": 60,
    # The script refuses outside regular hours, so a late catch-up records nothing rather than an
    # after-hours book; half an hour is all the window leaves.
    "report-income-chains": 30,
    "report-income-refresh": INCOME_REFRESH_CATCHUP,
    # The same window rule: a late catch-up quotes nothing rather than an after-hours book.
    "report-skate-quotes-1": 30,
    "report-skate-quotes-2": 30,
    "universe-watchlist": 300,
    # Broker-cash reconciliation of a settled live session. Generous, because the whole point is
    # that it must not depend on anyone arming the live loop: a box asleep until mid-afternoon
    # should still reconcile that morning's pending dates, and an unreconciled date is only
    # reachable for as long as `pending_reconciliation`'s lookback keeps listing it.
    "fee-reconcile": 480,
    # Until midnight and no further: the model is for the NEXT session, and the scheduler keys a
    # daily job on the ET date, so a fit caught up after midnight would be a new day's job anyway.
    # A missed night costs one session run as the default's twin, which the choice record says.
    "selector-fit": 7 * 60,
    # A close card caught up mid-evening still describes the settled day correctly; past that the
    # next morning's cards take over.
    "status-digest-close": 90,
}

# Quiet-hours cadences (2026-10-12). The interval jobs below ran at their session cadence around the
# clock -- trade-notify every 30 s, power-watch and the paper ticks every minute -- which
# came to ~18,000 process launches on a Sunday that traded nothing. Each pair is (quiet cadence,
# active window ET); outside the window on a trading day, and all day on any other, the job runs at
# the quiet cadence instead. The windows are wide on purpose: settlements and the MEIC digest land
# after the bell, and a dead Dolt server must be back before the 06:30 scan.
QUIET_CADENCE = {
    # Fills and settlements reach the user within 5 min off hours; the watchdog tick (10 min) also
    # runs the notifier, and its freshness check allows 30 min.
    "trade-notify": (300, ("09:00", "17:00")),
    # The script keeps its own 15-min repeat; this only bounds how late a first alert can be.
    "power-watch": (300, ("08:30", "17:00")),
    # It asks the status page only while the watchdog's own files suggest an outage, and off hours the
    # watchdog writes those every 10 min.
    "broker-status": (300, ("08:00", "20:30")),
    # ensure-dolt: the 05:30 pull and the 06:30 scan are inside the active window.
    "dolt": (900, ("05:00", "17:00")),
}

# ---------------------------------------------------------------- starting fixed-time jobs safely
# Learned 2026-10-08: power returned at 19:08 ET, the supervisor started every evening job whose
# catch-up window was still open IN THE SAME SECOND, before DNS was up, and a daily job counts as
# fired the moment it starts -- so market-files died on getaddrinfo and was never tried again, and
# two browser jobs launched together and one crashed. The supervisor now holds a due fixed-time job
# (without stamping it fired) while it needs the network and DNS does not resolve, spaces fixed-time
# starts apart, never runs two browser jobs at once, and lets a repeatable fetch retry.

# Jobs of retired features, left out of the table while switched off (2026-11-02) rather than listed
# off: flies (retired 2026-10-19) and the vendor-edition collector (its subscription ended 2026-10-24).
# Every other switched-off job is still listed off, with its reason, so status can tell off-by-choice
# from broken. Turning the feature back on derives them again; the supervisor prunes the rows of what it
# no longer derives (`supervisor._prune_retired`).
RETIRED_WHEN_OFF = frozenset(
    {
        "flies-intraday-agent",
        "flies-intraday-agent-live",
        "flies-payoff-post",
        "flies-payoff-intraday",
        "report-browser-check",
        "report-charts",
        "report-edition",
        "report-edition-retry",
        "report-screener-greeks",
        "report-screener-greeks-late",
        "report-session-alert",
        "technicals-screeners",
    }
)

# The browser-driven collectors: one browser session on this machine at a time.
BROWSER_SCRIPTS = frozenset({"fetch_vendor_edition.py"})

# Fixed-time jobs that send their OWN alert when they fail (2026-10-08). The watchdog's generic
# failed-job check skips their failures so one fault is one message; a MISSED run is still reported
# for them, since a job that never started cannot say anything.
NOTIFIES_OWN_FAILURE = frozenset(
    {
        "suite-backup",  # "Nightly backup FAILED"
        "market-files",  # "Market files incomplete"
        "report-edition",  # the vendor collector's own warnings
        "report-edition-retry",
        "report-charts",
        "report-browser-check",  # `smoke` warns on its own: browser would not start / signed out
        "review-provisional",  # "Suite review (...) failed"
        "review-final",
        "manage-eval",  # "Position evaluation failed"
        "manage-eval-sunday",  # the same verb, so the same post
        "reconcile",  # its scheduled run pushes every non-FLAT verdict; the exit code is the verdict
        "report-income-refresh",  # the watchdog's `screeners.refresh`: two refreshes in a row, not one
    }
)

# Of those, the jobs whose MISSED run is not reported either: the watchdog has a check of its own that
# sees one as it sees a failure.
MISS_WATCHED_ELSEWHERE = frozenset({"report-income-refresh"})


def notifies_own_failure(job_id: str) -> bool:
    """Whether a failure of `job_id` is announced by the job itself (`NOTIFIES_OWN_FAILURE`). A job that
    runs at several times (`manage-eval`) is one id, so every one of its runs is covered."""
    return job_id in NOTIFIES_OWN_FAILURE


# Fixed-time jobs that may run again after a failure, inside their catch-up window: fetchers that
# are safe to repeat (each writes per-day files, or replaces the day it already wrote). The vendor
# collector is deliberately absent -- its own cooldown decides when it may try again.
RETRY_ON_FAILURE = {
    "earnings-dolt-pull": 2,
    "market-files": 2,
    "technicals-index-bars": 2,
    "vol-curve-bars": 2,
    "profile-bars": 2,
    "gold-bars": 2,
    "sources-inventory": 1,
    "symbol-events": 1,
    "automations-events": 1,
    "technicals-iv-rank": 2,
    "technicals-dollar-volume": 2,
    "technicals-dividends": 2,
    "technicals-stage-watchlists": 1,
    "earnings-moves": 2,
    "futures-contracts": 2,
    "report-screener-greeks": 1,
    "backtest-fetch": 1,
    "fullset-refresh": 1,
    # A pipeline retries from the step that failed (`pipeline.py`): the fetches it holds were retried
    # twice each as jobs of their own.
    "morning-data": 2,
    "evening-data": 2,
}


# Independent pipeline steps tried again INSIDE the run, between its later steps, until this time (ET).
# The job's own retry comes only after its last step, about 21:00 for the evening run, and these fetches
# lose something for good before then: the SPX risk reversal that market-files reads exists only until
# the overnight session opens (`RR_OVERNIGHT_OPENS` in scripts/fetch_market_files.py).
RETRY_IN_RUN_BEFORE = {"market-files": "20:15"}


# The jobs and pipeline steps whose exit codes mean what `core.exitcodes` says. Opt-in, because 2 and 3
# already mean other things in many scripts: for any other id every nonzero code is a plain failure
# (78, the refused login, is read from every job as before). An id joins with the change that makes
# its script exit with them. Fixed-time jobs and steps only, each with a catch-up window: that window
# is what ends the waiting for a source that stays down.
EXIT_CODES_READ = frozenset(
    {
        "morning-data",
        "evening-data",
        "market-files",  # also a job of its own: the morning retry
        "technicals-index-bars",
        "fundamentals-sec",
        "technicals-stage-watchlists",
        "technicals-adjust-check",
        "technicals-land-check",
        "technicals-yahoo-adjusted",
        # The readings taken in market hours only: one that came too late is lost.
        "report-screener-measure",
        "report-income-chains",
        "report-skate-quotes",
    }
)


def read_exit(job_id: str, code: int | None) -> int | None:
    """What `code` means for `job_id`, as one of `core.exitcodes`' codes (1 for a number outside them), or
    None for a job that has not opted in."""
    if code is None or job_id not in EXIT_CODES_READ:
        return None
    return exitcodes.read_code(code)


def exit_class(job_id: str, code: int | None) -> str | None:
    """The word for `job_id`'s exit `code` ("source down"), None for a job that has not opted in."""
    read = read_exit(job_id, code)
    return None if read is None else exitcodes.CLASSES[read]


# ------------------------------------------------------------------------------------- pipelines
# The morning and evening data runs, each ONE supervisor job that runs its steps in order. Their
# members were jobs of their own, chained only by start times someone guessed: when an early step ran
# long or failed, a later one read the previous file and nothing said so. Membership and order are
# here, because the job table is derived from config: a member that is off in config stays a step,
# listed off with its reason, and is skipped; a member that cannot derive is missing from the run and
# reported in `derive_jobs`' errors.
#
# Each member is (job id, independent, slot). `independent` is the one judgement: a failure of an
# independent step is recorded and the run carries on, either because nothing later reads what it
# writes, or because it is a fetch that keeps the file it already had on failure and the step after it
# reads that file, as it did when the two were separate jobs. Every other failure stops the run, so a
# step never reads what an earlier one failed to write. `slot` picks one time of a job that runs twice
# a day: "last"/"first" is the time that joins the pipeline, the other stays a job of its own.
MORNING_PIPELINE = "morning-data"
EVENING_PIPELINE = "evening-data"
PIPELINES: dict[str, tuple[tuple[str, bool, str | None], ...]] = {
    MORNING_PIPELINE: (
        # Fetches ahead of the landings. A failed fetch leaves the last good file, which the landing
        # reads exactly as it did when it ran alone.
        ("earnings-dolt-pull", True, None),
        ("technicals-index-bars", True, None),
        ("fundamentals-sec", True, None),
        ("fundamentals-damodaran", True, None),
        # The landings: the store, then what the board and the skate screen read from it.
        ("technicals-land", False, None),
        ("technicals-history", False, None),
        ("technicals-fundamentals", False, None),
        ("fundamentals-land", False, None),
        # Readers of the store. None of their outputs is read by a later step.
        ("technicals-report", True, None),
        ("technicals-stage-lists", True, None),
        # Reads the lists just built; refuses (and writes nothing) if that build failed.
        ("technicals-stage-watchlists", True, None),
        ("fundamentals-valuation", True, None),
        ("technicals-screeners", True, None),
        ("technicals-board", True, None),
        ("technicals-skate", True, None),
        ("technicals-adjust-check", True, None),
        # Apart from the landing, whose own failure would stop every step above for one late chart.
        ("technicals-land-check", True, None),
    ),
    EVENING_PIPELINE: (
        # The stock universe: its rebuild writes the candidates the sector fetch reads and the members
        # the broker watchlist mirrors. A failed rebuild leaves the last good files, which both read.
        ("universe-daily", True, None),
        ("universe-watchlist", True, None),
        # Inputs of the security list. Fetches keep the last good file on failure.
        ("technicals-dollar-volume", True, None),
        ("technicals-sectors", True, None),
        ("technicals-earnings-times", True, None),
        ("market-files", True, "last"),
        # The security list, then the IV ranks and the liquidity verdict that read it, then the
        # calendar that reads the ranks.
        ("technicals-securities", False, None),
        ("technicals-iv-rank", False, None),
        ("technicals-liquidity", True, None),
        # Leaves out the names tonight's verdict holds illiquid; the next morning's pack reads its file.
        ("earnings-moves", True, None),
        ("technicals-earnings-calendar", False, "first"),
        ("report-earnings-strikes", True, None),
        # The calendar names' past reports for the console's earnings rows: reads the calendar just built.
        ("technicals-earnings-history", True, None),
        # Fetches the next morning reads; nothing later in the evening does.
        ("technicals-dividends", True, None),
        ("technicals-yahoo-adjusted", True, None),
        ("technicals-revisions", True, None),
    ),
}

# What each step reads that an earlier step of the same pipeline writes: {reader: (writers)}. When a
# writer succeeds after its readers already ran that day, they run again, and so do theirs
# (`pipeline.py`). On 2027-01-01 the index bars and the SEC files came on the retry, hours after the
# landings had read the old ones, and nothing ran the landings again.
#
# Left out on purpose: the fetches that take only their list of names from another step (dollar volume,
# dividends, the Yahoo closes, the revisions). Asking for a thousand names again to add a few is not
# worth it, and the next night asks for them all. A file another pipeline wrote is not a read here.
STEP_READS: dict[str, dict[str, tuple[str, ...]]] = {
    MORNING_PIPELINE: {
        # `land.land_index_bars`, and the stocks clone.
        "technicals-land": ("earnings-dolt-pull", "technicals-index-bars"),
        "technicals-history": ("earnings-dolt-pull",),
        "technicals-fundamentals": ("earnings-dolt-pull",),
        # `secfacts.land`, and the earnings clone's statements and estimates.
        "fundamentals-land": ("earnings-dolt-pull", "fundamentals-sec"),
        "technicals-report": ("technicals-land",),
        "technicals-stage-lists": ("technicals-land",),
        "technicals-stage-watchlists": ("technicals-stage-lists",),
        # `valuation.build`: the history store's bars, the landed facts, Damodaran's ratings and premium.
        "fundamentals-valuation": ("fundamentals-damodaran", "technicals-history", "fundamentals-land"),
        # `board.build` reads the store, `board.fundamentals_on` the estimate snapshots.
        "technicals-board": ("technicals-land", "technicals-fundamentals"),
        "technicals-skate": ("technicals-history",),
        "technicals-adjust-check": ("technicals-land",),
        "technicals-land-check": ("technicals-land",),
    },
    EVENING_PIPELINE: {
        "universe-watchlist": ("universe-daily",),
        "technicals-sectors": ("universe-daily",),
        # OCC's volume and the Nasdaq directory come with the market files.
        "technicals-securities": ("technicals-dollar-volume", "market-files"),
        "technicals-iv-rank": ("technicals-securities",),
        # `tradable.latest_rows` takes the expiry counts from the IV fetch.
        "technicals-liquidity": ("technicals-dollar-volume", "technicals-securities", "technicals-iv-rank"),
        "earnings-moves": ("technicals-liquidity",),
        "technicals-earnings-calendar": (
            "technicals-earnings-times",
            "technicals-securities",
            "technicals-iv-rank",
            "technicals-liquidity",
        ),
        "report-earnings-strikes": ("technicals-earnings-calendar",),
        "technicals-earnings-history": ("technicals-earnings-calendar",),
    },
}


def pipeline_command(pythonw: str, launcher: str, name: str) -> tuple[str, ...]:
    return (pythonw, launcher, "pipeline", name)


def _split_slot(spec: JobSpec, which: str) -> tuple[JobSpec, JobSpec | None]:
    """(the spec for the time that joins a pipeline, the job left with the other times or None)."""
    times = spec.times_et or (spec.at_et or "",)
    if len(times) == 1:
        return spec, None
    catchups = [slot_catchup(spec, i) for i in range(len(times))] if spec.times_et else [spec.catchup_minutes]
    take = 0 if which == "first" else len(times) - 1
    keep = [i for i in range(len(times)) if i != take]
    step = replace(
        spec, at_et=times[take], times_et=(), slot_catchup_minutes=(), catchup_minutes=catchups[take]
    )
    left_times = tuple(times[i] for i in keep)
    left_cu = tuple(catchups[i] for i in keep)
    left = replace(
        spec,
        at_et=left_times[0],
        times_et=left_times if len(left_times) > 1 else (),
        slot_catchup_minutes=left_cu if len(left_times) > 1 else (),
        catchup_minutes=left_cu[0],
    )
    return step, left


def fold_pipelines(jobs: list[JobSpec], pythonw: str, launcher: str) -> list[JobSpec]:
    """`jobs` with each pipeline's members replaced by the pipeline job (at the place of its first
    member). The old ids leave the table, so the supervisor prunes their registry rows."""
    by_id = {j.id: j for j in jobs}
    placed: dict[str, JobSpec | None] = {}  # member id -> what stays in the table in its place
    pipes: dict[str, JobSpec] = {}
    for name, members in PIPELINES.items():
        steps: list[PipelineStep] = []
        for job_id, independent, slot in members:
            spec = by_id.get(job_id)
            if spec is None or spec.kind != KIND_DAILY:
                continue
            left = None
            if slot is not None:
                spec, left = _split_slot(spec, slot)
            placed[job_id] = left
            steps.append(
                PipelineStep(
                    id=job_id,
                    argv=spec.argv,
                    at_et=str(spec.at_et),
                    cwd=spec.cwd,
                    catchup_minutes=spec.catchup_minutes,
                    trading_days_only=spec.trading_days_only,
                    independent=independent,
                    enabled=spec.enabled,
                    enabled_reason=spec.enabled_reason,
                    retry_before=RETRY_IN_RUN_BEFORE.get(job_id) if independent else None,
                    reads=STEP_READS.get(name, {}).get(job_id, ()),
                )
            )
        if not steps:
            continue
        live = [s for s in steps if s.enabled]
        first = (live or steps)[0]
        pipes[name] = JobSpec(
            id=name,
            argv=pipeline_command(pythonw, launcher, name),
            kind=KIND_DAILY,
            at_et=first.at_et,
            # The longest of its steps': a pipeline caught up late runs every step that is still wanted.
            catchup_minutes=max((s.catchup_minutes for s in (live or steps)), default=0),
            trading_days_only=False,  # each step keeps its own gate
            tags=("network",),
            enabled=bool(live),
            enabled_reason=""
            if live
            else "every step is off in config (" + ", ".join(s.id for s in steps) + ")",
            steps=tuple(steps),
        )
    out: list[JobSpec] = []
    emitted: set[str] = set()
    owner = {m[0]: name for name, members in PIPELINES.items() for m in members if name in pipes}
    for j in jobs:
        if j.id in placed:
            name = owner[j.id]
            if name not in emitted:
                emitted.add(name)
                out.append(pipes[name])
            if placed[j.id] is not None:
                out.append(placed[j.id])
            continue
        out.append(j)
    return out


def is_fixed_time(spec: JobSpec) -> bool:
    return spec.kind in (KIND_DAILY, KIND_MONTHLY)


def script_of(spec: JobSpec) -> str | None:
    """The `scripts/` file a job runs, or None. The suite keeps everything that reaches the network
    in `scripts/` (packages stay network-free), so this is also the network question's answer."""
    for arg in spec.argv[1:]:
        path = Path(str(arg))
        if path.suffix == ".py" and path.parent.name == "scripts":
            return path.name
    return None


def needs_network(spec: JobSpec) -> bool:
    """A fixed-time job that reaches the network: one that runs a `scripts/` file, or a `run.py`
    verb tagged `network` (the broker reconcile, the Discord digest)."""
    return is_fixed_time(spec) and (script_of(spec) is not None or "network" in spec.tags)


# What reads the local Dolt sql-server. The scripts are every `scripts/` file that imports a MySQL
# driver or calls a Dolt connect helper (a test scans the folder and holds this to it); the technicals
# verbs are the ones whose
# module connects through `technicals.land`. 2026-12-02: power came back at 20:37 ET, the Dolt
# keep-alive was not due for 13 minutes, and every catch-up run that read Dolt spent its retries on a
# closed port.
DOLT_SCRIPTS = frozenset(
    {
        "emfly_history.py",
        "fetch_earnings_history.py",
        "fetch_earnings_moves.py",
        "impliedvar_validate.py",
        "pmcc_earnings_refresh.py",
        "premium_cycle_replay.py",
        "refresh_dolt_data.py",
    }
)
DOLT_TECHNICALS_VERBS = frozenset(
    {
        ("land",),
        ("earnings-calendar",),
        ("history", "land"),
        ("history", "fundamentals"),
    }
)


def argv_reads_dolt(argv: tuple[str, ...]) -> bool:
    """Whether a command reads the local Dolt server: a script in `DOLT_SCRIPTS`, or a technicals
    verb in `DOLT_TECHNICALS_VERBS`."""
    args = [str(a) for a in argv]
    for arg in args[1:]:
        path = Path(arg)
        if path.suffix == ".py" and path.parent.name == "scripts" and path.name in DOLT_SCRIPTS:
            return True
    if "cherrypick.technicals" in args:
        rest = tuple(args[args.index("cherrypick.technicals") + 1 :])
        return any(rest[: len(verb)] == verb for verb in DOLT_TECHNICALS_VERBS)
    return False


def needs_dolt(spec: JobSpec) -> bool:
    """A fixed-time job that reads Dolt (by what it runs, or a `run.py` verb tagged `dolt`), so the
    supervisor holds it until the server answers. A pipeline is not held whole (most of its steps
    read no Dolt); it waits before each step that does (`pipeline.run`)."""
    return is_fixed_time(spec) and not spec.steps and (argv_reads_dolt(spec.argv) or "dolt" in spec.tags)


def uses_browser(spec: JobSpec) -> bool:
    return is_fixed_time(spec) and script_of(spec) in BROWSER_SCRIPTS


@dataclass(frozen=True)
class PipelineStep:
    """One step of a pipeline (`JobSpec.steps`): a command run as its own subprocess, with the argv,
    time and gate the job it replaced had. `at_et` is the earliest the step may start (the pipeline
    waits for it, so a step keeps the spacing its configured time gave it), and a step also never
    starts before the one ahead of it has ended. `independent` says a failure is recorded and the run
    carries on; every other failure stops the pipeline there."""

    id: str
    argv: tuple[str, ...]
    at_et: str
    cwd: str | None = None
    catchup_minutes: int = 0
    trading_days_only: bool = False
    independent: bool = False
    enabled: bool = True
    enabled_reason: str = ""
    # ET time until which a failure is tried again between later steps (`RETRY_IN_RUN_BEFORE`).
    retry_before: str | None = None
    # The earlier steps whose output this one reads (`STEP_READS`): it runs again when one succeeds late.
    reads: tuple[str, ...] = ()


@dataclass(frozen=True)
class JobSpec:
    """One supervisor-owned job. `argv` is the FULL command (interpreter first), spawned headless.

    kind:
      interval — spawn `argv` every `interval_seconds` (subject to window/trading-day gates)
      daily    — spawn once per ET calendar day at `at_et`
      monthly  — spawn once per month on `day_of_month` at `at_et`
      resident — keep `argv` running while the window is active; restart on death, and on
                 silence when `silence_file` goes quiet for `silence_seconds`
    """

    id: str
    argv: tuple[str, ...]
    kind: str
    cwd: str | None = None
    interval_seconds: int = 0
    at_et: str | None = None  # "HH:MM" for daily/monthly
    day_of_month: int = 1
    window_start: str | None = None  # "HH:MM" ET; with window_end bounds interval/resident jobs
    window_end: str | None = None
    window_invert: bool = False  # fire only OUTSIDE the window (flies off-session tick)
    trading_days_only: bool = False
    # Days of the ET week the job may run on (Monday 0 .. Sunday 6); empty is every day. With
    # `trading_days_only` both must pass.
    weekdays: tuple[int, ...] = ()
    catchup_minutes: int = 0
    silence_file: str | None = None
    silence_seconds: int = 0
    enabled: bool = True
    enabled_reason: str = ""
    tags: tuple[str, ...] = field(default=())
    # None → the supervisor's own default cap (10 min). A per-job override for the two cases that
    # earn it: a resident job under active development, restarted by hand far more often than a
    # crash backoff was ever sized for, and a live loop, capped at its own tick interval. Never
    # widens the general "no broken command hot-loops" guarantee -- it only ever lowers the cap, and
    # a job with no override behaves exactly as before.
    backoff_cap_seconds: int | None = None
    # A resident job that binds a known TCP port. None for every job but the console today. Lets the
    # supervisor tell "my own child, restarting" apart from "something else already holds this port" —
    # see `supervisor._reclaim_stuck_port`. Never guessed from argv; only set where the job's own
    # config exposes the port it will bind.
    port: int | None = None
    reclaim_stuck_port: bool = True
    # Send the child's stdout to its stderr file too (`logs/jobs/<id>.stderr.log`), for a script that
    # reports a failure as a JSON line on stdout and exits 1 with nothing on stderr: without it the
    # run's reason is lost and the registry's `last_error` is empty. Off by default, since most jobs
    # print a summary on every healthy run.
    keep_stdout: bool = False
    # A slower cadence for an interval job's quiet hours: a non-trading day, or a trading day outside
    # `active_start`-`active_end` ET (the whole trading day when no active window is given). None
    # keeps one cadence around the clock. Unlike a window this never stops a job, it only spaces it
    # out, and a quiet-hours wait never delays the first run of the active window (`should_start`).
    quiet_interval_seconds: int | None = None
    active_start: str | None = None
    active_end: str | None = None
    # A fixed-time job's own retries after a failed run (external reports: `retries`), each after
    # `retry_delay_seconds`, and never past `catchup_minutes`. 0 falls back to `RETRY_ON_FAILURE`.
    retries: int = 0
    retry_delay_seconds: int | None = None
    # A daily job that runs several times a day: every time, ascending, "HH:MM" ET. `at_et` is the first
    # (and is filled from it when left out), so a reader of `at_et` still sees the day's first run.
    # `slot_catchup_minutes`, when given, is each time's own catch-up (same order); a time without one
    # uses `catchup_minutes`. See `_slot_decision` for how the slot that matters is chosen.
    times_et: tuple[str, ...] = ()
    slot_catchup_minutes: tuple[int, ...] = ()
    # A pipeline: a daily job whose argv is `run.py pipeline <id>` and whose steps run in this order,
    # each as its own subprocess (`orchestrator/pipeline.py`). Empty for every other job.
    steps: tuple[PipelineStep, ...] = ()

    def __post_init__(self) -> None:
        """Validate at construction so a malformed config block fails inside `derive_jobs`'s
        per-job try/except (one bad block → one job in `errors`), not later inside the daemon loop."""
        if self.kind not in (KIND_INTERVAL, KIND_DAILY, KIND_MONTHLY, KIND_RESIDENT):
            raise ValueError(f"unknown job kind {self.kind!r}")
        if self.kind in (KIND_INTERVAL, KIND_RESIDENT) and int(self.interval_seconds) <= 0:
            raise ValueError(f"{self.id}: interval_seconds must be positive")
        if self.times_et:
            if self.kind != KIND_DAILY:
                raise ValueError(f"{self.id}: times_et applies to daily jobs only")
            parsed = [_hhmm(str(t)) for t in self.times_et]
            if parsed != sorted(set(parsed)):
                raise ValueError(f"{self.id}: times_et must be ascending and distinct")
            if self.at_et is None:
                object.__setattr__(self, "at_et", self.times_et[0])
            elif self.at_et != self.times_et[0]:
                raise ValueError(f"{self.id}: at_et must be the first of times_et")
            if self.slot_catchup_minutes and len(self.slot_catchup_minutes) != len(self.times_et):
                raise ValueError(f"{self.id}: slot_catchup_minutes must give one value per time")
        elif self.slot_catchup_minutes:
            raise ValueError(f"{self.id}: slot_catchup_minutes needs times_et")
        if self.steps:
            if self.kind != KIND_DAILY or self.times_et:
                raise ValueError(f"{self.id}: steps apply to a single-time daily job only")
            if len({s.id for s in self.steps}) != len(self.steps):
                raise ValueError(f"{self.id}: step ids must be distinct")
            for s in self.steps:
                _hhmm(str(s.at_et))
        if self.kind in (KIND_DAILY, KIND_MONTHLY):
            _hhmm(str(self.at_et or ""))
        if self.weekdays and (
            len(set(self.weekdays)) != len(self.weekdays) or not all(0 <= int(d) <= 6 for d in self.weekdays)
        ):
            raise ValueError(f"{self.id}: weekdays must be distinct days 0 (Monday) .. 6 (Sunday)")
        if self.kind == KIND_MONTHLY and not 1 <= int(self.day_of_month) <= 28:
            raise ValueError(f"{self.id}: day_of_month must be 1..28 so it exists in every month")
        if bool(self.window_start) != bool(self.window_end):
            raise ValueError(f"{self.id}: window_start and window_end must be set together")
        if self.window_start and self.window_end:
            if _hhmm(self.window_start) >= _hhmm(self.window_end):
                raise ValueError(f"{self.id}: window end must follow its start")
        if not 0 <= int(self.retries) <= 3:
            raise ValueError(f"{self.id}: retries must be 0..3")
        if self.retry_delay_seconds is not None and int(self.retry_delay_seconds) <= 0:
            raise ValueError(f"{self.id}: retry_delay_seconds must be positive")
        if self.backoff_cap_seconds is not None and int(self.backoff_cap_seconds) <= 0:
            raise ValueError(f"{self.id}: backoff_cap_seconds must be positive")
        if self.quiet_interval_seconds is not None:
            if self.kind != KIND_INTERVAL:
                raise ValueError(f"{self.id}: quiet_interval_seconds applies to interval jobs only")
            if int(self.quiet_interval_seconds) < int(self.interval_seconds):
                raise ValueError(
                    f"{self.id}: quiet_interval_seconds must not be faster than interval_seconds"
                )
        if bool(self.active_start) != bool(self.active_end):
            raise ValueError(f"{self.id}: active_start and active_end must be set together")
        if self.active_start and self.active_end and _hhmm(self.active_start) >= _hhmm(self.active_end):
            raise ValueError(f"{self.id}: active end must follow its start")

    def describe(self) -> str:
        if self.kind == KIND_INTERVAL:
            base = f"every {self.interval_seconds}s"
        elif self.kind == KIND_DAILY:
            base = f"daily {', '.join(self.times_et or (self.at_et or '',))} ET"
        elif self.kind == KIND_MONTHLY:
            base = f"monthly day {self.day_of_month} {self.at_et} ET"
        else:
            base = "resident"
        if self.window_start and self.window_end:
            side = "outside" if self.window_invert else "within"
            base += f" {side} {self.window_start}-{self.window_end} ET"
        if self.steps:
            base += f", {len(self.steps)} steps in order"
        if self.trading_days_only:
            base += ", trading days"
        if self.weekdays:
            base += ", " + ", ".join(WEEKDAY_NAMES[d] for d in sorted(self.weekdays))
        if self.quiet_interval_seconds:
            hours = f" {self.active_start}-{self.active_end} ET" if self.active_start else ""
            base += f", every {self.quiet_interval_seconds}s outside trading-day{hours}"
        return base


# --------------------------------------------------------------------------- pure schedule math
WEEKDAY_NAMES = ("Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays")


def _hhmm(value: str) -> tuple[int, int]:
    hh, mm = value.split(":")
    h, m = int(hh), int(mm)
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError(f"invalid HH:MM {value!r}")
    return h, m


def in_window(spec: JobSpec, now: datetime) -> bool:
    """Is `now` (ET) inside the job's clock window? No window declared → always True.
    `window_invert` flips the answer (the flies off-session tick runs only OUTSIDE RTH)."""
    if not spec.window_start or not spec.window_end:
        return True
    sh, sm = _hhmm(spec.window_start)
    eh, em = _hhmm(spec.window_end)
    t = now.time()
    inside = (t.hour, t.minute) >= (sh, sm) and (t.hour, t.minute) <= (eh, em)
    return not inside if spec.window_invert else inside


def _quiet(key: str, active_interval: int = 0) -> dict[str, Any]:
    """JobSpec keywords for a `QUIET_CADENCE` entry. A configured active cadence already slower than
    the quiet one keeps its own pace around the clock (the quiet cadence never speeds a job up)."""
    quiet, (start, end) = QUIET_CADENCE[key]
    if active_interval and active_interval >= quiet:
        return {}
    return {"quiet_interval_seconds": quiet, "active_start": start, "active_end": end}


def is_quiet(spec: JobSpec, now: datetime, holidays: set[str] | None = None) -> bool:
    """Is `now` (ET) inside the job's quiet hours -- a non-trading day, or a trading day outside its
    active window? Always False for a job with no quiet cadence."""
    if not spec.quiet_interval_seconds:
        return False
    if not timeutil.is_trading_day(now, holidays):
        return True
    if not spec.active_start or not spec.active_end:
        return False
    t = (now.hour, now.minute)
    return not (_hhmm(spec.active_start) <= t <= _hhmm(spec.active_end))


def effective_interval(spec: JobSpec, now: datetime, holidays: set[str] | None = None) -> int:
    """The cadence that applies at `now`: the quiet one in quiet hours, else `interval_seconds`."""
    if is_quiet(spec, now, holidays):
        return int(spec.quiet_interval_seconds or spec.interval_seconds)
    return int(spec.interval_seconds)


def _gates_pass(spec: JobSpec, now: datetime, holidays: set[str] | None) -> tuple[bool, str]:
    if not spec.enabled:
        return False, spec.enabled_reason or "disabled"
    if spec.trading_days_only and not timeutil.is_trading_day(now, holidays):
        return False, "not a trading day"
    if spec.weekdays and now.weekday() not in spec.weekdays:
        return False, "not one of its days"
    if not in_window(spec, now):
        return False, "outside window"
    return True, ""


def should_start(
    spec: JobSpec, state: dict[str, Any], now: datetime, holidays: set[str] | None = None
) -> tuple[bool, str, dict[str, Any]]:
    """Decide whether to spawn `spec` now. Returns (start, reason, state_patch).

    `state` is the job's persisted registry entry; the caller applies `state_patch` whether or not
    the job starts (it carries fired/missed stamps). Pure — the supervisor owns spawning and the
    overlap guard (a job whose previous run is still alive is never re-evaluated here).
    """
    ok, why = _gates_pass(spec, now, holidays)
    if not ok:
        return False, why, {}

    if spec.kind == KIND_INTERVAL:
        now_epoch = now.timestamp()
        if spec.quiet_interval_seconds:
            # A run in quiet hours books the next one a quiet interval out, and also records when
            # it would be due at the active cadence -- so 09:00 does not wait out a 5-minute gap
            # booked at 08:58.
            quiet = is_quiet(spec, now, holidays)
            if now_epoch < float(state.get("next_run_epoch") or 0.0):
                active_due = state.get("active_next_epoch")
                if quiet or active_due is None or now_epoch < float(active_due):
                    return False, "not due", {}
            interval = effective_interval(spec, now, holidays)
            return (
                True,
                "due",
                {
                    "next_run_epoch": now_epoch + interval,
                    "active_next_epoch": now_epoch + spec.interval_seconds,
                },
            )
        if now_epoch < float(state.get("next_run_epoch") or 0.0):
            return False, "not due", {}
        return True, "due", {"next_run_epoch": now_epoch + spec.interval_seconds}

    if spec.kind == KIND_DAILY:
        if spec.times_et:
            return _slot_decision(spec, state, now)
        return _fixed_time_decision(spec, state, now, key=now.strftime("%Y-%m-%d"), key_field="last_fire_day")

    if spec.kind == KIND_MONTHLY:
        if now.day < spec.day_of_month:
            return False, f"before day {spec.day_of_month}", {}
        sched_day_now = now.replace(day=spec.day_of_month)
        return _fixed_time_decision(
            spec, state, sched_day_now, key=now.strftime("%Y-%m"), key_field="last_fire_month", now=now
        )

    return False, f"kind {spec.kind} is not schedulable here", {}


def _fixed_time_decision(
    spec: JobSpec,
    state: dict[str, Any],
    sched_base: datetime,
    *,
    key: str,
    key_field: str,
    now: datetime | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    """Shared daily/monthly logic: fire once per `key` (ET date / month) at `at_et`, within the
    catchup window; past it, stamp the occurrence as missed so it stops being evaluated."""
    now = now or sched_base
    if state.get(key_field) == key:
        return False, "already fired", {}
    h, m = _hhmm(spec.at_et or "00:00")
    sched = sched_base.replace(hour=h, minute=m, second=0, microsecond=0)
    if now < sched:
        return False, f"before {spec.at_et} ET", {}
    if spec.catchup_minutes and now > sched + timedelta(minutes=spec.catchup_minutes):
        closed = sched + timedelta(minutes=spec.catchup_minutes)
        label = f"{spec.at_et} + {spec.catchup_minutes}m catchup"
        return _past_window(state, sched, closed, label, key_field, key, now)
    return True, "due", {key_field: key, "missed": None}


def _stamp_time(value: Any) -> datetime | None:
    """A registry timestamp, or None when it is absent, unreadable or has no zone."""
    try:
        at = datetime.fromisoformat(str(value)) if value else None
    except ValueError:
        return None
    return at if at is not None and at.tzinfo is not None else None


def _past_window(
    state: dict[str, Any],
    opened: datetime,
    closed: datetime,
    label: str,
    key_field: str,
    key: str,
    now: datetime,
) -> tuple[bool, str, dict[str, Any]]:
    """An occurrence whose window ran from `opened` to `closed` and has passed: stamped so it stops
    being evaluated, and stamped MISSED unless the job was off for the whole window. It was if it came
    on only after `closed` (`enabled_since`) and had gone off, if at all, by `opened` (`off_since`); both
    are kept by the supervisor. A job added or switched on in the evening never had its morning, and
    reporting it as missed is a false alarm. The skip leaves `missed` as it was, so an earlier real miss
    is not wiped. With no readable `enabled_since` it is a miss."""
    came_on = _stamp_time(state.get("enabled_since"))
    if came_on is not None and came_on > now:
        came_on = None  # a stamp from the future (a clock stepped back, a hand edit) dates nothing
    went_off = _stamp_time(state.get("off_since"))
    off_all_window = came_on is not None and came_on >= closed and (went_off is None or went_off <= opened)
    if off_all_window:
        return False, f"came on after its window ({label} closed)", {key_field: key}
    return False, f"missed ({label} passed)", {key_field: key, "missed": now.isoformat()}


def may_try_again(spec: JobSpec, stamp: dict[str, Any], later: datetime) -> bool:
    """Whether the occurrence `stamp` names (its `last_fire_day` or `last_fire_month`) could still start at
    `later`: the same day or month, the same slot, inside its catch-up. False with no catch-up window,
    which would leave nothing to end the trying, and for a run that was outside the schedule."""
    if not spec.catchup_minutes and not spec.slot_catchup_minutes:
        return False
    fields = ("last_fire_day", "last_fire_month")
    fired = {k: stamp[k] for k in fields if stamp.get(k)}
    if not fired:
        return False
    fire, _, patch = should_start(spec, {}, later)
    return fire and all(patch.get(k) == v for k, v in fired.items())


def slot_catchup(spec: JobSpec, index: int) -> int:
    """Catch-up minutes of the `index`th time of a multi-time daily job (0 means no limit)."""
    if spec.slot_catchup_minutes:
        return int(spec.slot_catchup_minutes[index])
    return int(spec.catchup_minutes)


def _stamp_covers(state: dict[str, Any], day: str, slot: datetime) -> bool:
    """A stamp written before the job ran several times a day is the bare date. It covers the slots
    that had already begun when the job last started that day, so the first pass after the upgrade
    does not run today again; with no start recorded it covers the whole day."""
    if state.get("last_fire_day") != day:
        return False
    started = state.get("last_start")
    if not started:
        return True
    try:
        at = datetime.fromisoformat(str(started))
    except ValueError:
        return True
    if at.tzinfo is None:
        return True
    return slot <= at.astimezone(slot.tzinfo)


def _slot_decision(spec: JobSpec, state: dict[str, Any], now: datetime) -> tuple[bool, str, dict[str, Any]]:
    """A daily job with several times: the slot that matters at `now` is the latest time already
    passed today. It fires once, stamped `last_fire_day` = "YYYY-MM-DD@HH:MM", inside its own catch-up;
    past that the slot is stamped missed. An earlier slot that never fired is not run late once a later
    one has begun, so the later one overtakes it and a slot's catch-up never reaches past the next
    slot."""
    day = now.strftime("%Y-%m-%d")
    slots = []
    for t in spec.times_et:
        h, m = _hhmm(t)
        slots.append(now.replace(hour=h, minute=m, second=0, microsecond=0))
    passed = [i for i, sched in enumerate(slots) if now >= sched]
    if not passed:
        return False, f"before {spec.times_et[0]} ET", {}
    i = passed[-1]
    slot, label = slots[i], spec.times_et[i]
    key = f"{day}@{label}"
    stamp = state.get("last_fire_day")
    if stamp == key or (stamp == day and _stamp_covers(state, day, slot)):
        return False, "already fired", {}
    catchup = slot_catchup(spec, i)
    if catchup and now > slot + timedelta(minutes=catchup):
        closed = slot + timedelta(minutes=catchup)
        return _past_window(state, slot, closed, f"{label} + {catchup}m catchup", "last_fire_day", key, now)
    return True, "due", {"last_fire_day": key, "missed": None}


def resident_should_run(spec: JobSpec, now: datetime, holidays: set[str] | None = None) -> tuple[bool, str]:
    """Should a resident job's child be up right now? (Restart/backoff/silence are the daemon's.)"""
    return _gates_pass(spec, now, holidays)


# --------------------------------------------------------------------------- derivation from config
def _run_py(pythonw: str, launcher: str, *args: str) -> tuple[str, ...]:
    return (pythonw, launcher, *args)


def _suite_script(launcher: str, name: str) -> str:
    """A script from the monorepo's own `scripts/` directory, located from the launcher.

    Derived from the launcher rather than from a package path on purpose: these scripts deliberately
    are NOT packages (that fence is what keeps an AI call unimportable by a trading loop), so there
    is nothing importable to resolve them from.

    It walks up rather than assuming a depth. The launcher is `<repo>/packages/orchestrator/run.py`
    and `scripts/` sits at the repo root, two levels above -- a plain `dirname(launcher)/scripts`
    pointed at `packages/orchestrator/scripts`, which has never existed. That went unnoticed because
    the one job using it (review-narrative) is off by default, so the bad path was never spawned.
    The last-resort fallback keeps the old shape for an unrecognised layout.
    """
    directory = os.path.dirname(os.path.abspath(launcher))
    for _ in range(4):
        candidate = os.path.join(directory, "scripts", name)
        if os.path.exists(candidate):
            return candidate
        parent = os.path.dirname(directory)
        if parent == directory:
            break
        directory = parent
    return os.path.join(os.path.dirname(launcher), "scripts", name)


def _narrative_script(launcher: str) -> str:
    return _suite_script(launcher, "eod_narrative.py")


def _morning_narrative_script(launcher: str) -> str:
    return _suite_script(launcher, "morning_narrative.py")


def _futures_contracts_script(launcher: str) -> str:
    return _suite_script(launcher, "refresh_futures_contracts.py")


def _market_files_script(launcher: str) -> str:
    return _suite_script(launcher, "fetch_market_files.py")


def _dolt_data_script(launcher: str) -> str:
    return _suite_script(launcher, "refresh_dolt_data.py")


def _pmcc_earnings_script(launcher: str) -> str:
    return _suite_script(launcher, "pmcc_earnings_refresh.py")


def _minutes_before(hhmm: str, minutes: int) -> str:
    """ "HH:MM" `minutes` earlier, wrapping at midnight. Pure."""
    h, m = (int(x) for x in str(hhmm).split(":"))
    total = (h * 60 + m - minutes) % (24 * 60)
    return f"{total // 60:02d}:{total % 60:02d}"


def _slots(*pairs: tuple[str, int]) -> dict[str, Any]:
    """JobSpec keywords for a daily job that runs at each of `pairs` ((HH:MM, catch-up minutes)):
    ordered by time, a repeated time kept once. One distinct time is an ordinary single-time job."""
    ordered: dict[str, int] = {}
    for at, catchup in sorted(pairs, key=lambda p: _hhmm(str(p[0]))):
        ordered.setdefault(str(at), int(catchup))
    times = tuple(ordered)
    if len(times) == 1:
        return {"at_et": times[0], "catchup_minutes": ordered[times[0]]}
    return {
        "at_et": times[0],
        "times_et": times,
        "slot_catchup_minutes": tuple(ordered.values()),
        "catchup_minutes": ordered[times[0]],
    }


def income_refresh_times(mr: dict[str, Any]) -> tuple[str, ...]:
    """The times of `market_report.income_refresh_at` that a refresh of the income lists can run at, in
    order. One before the measuring window opens reads nothing, and one within half an hour of the
    recorded run (`income_chains_at`), or after it, would put a newer list on the page than the recorded
    one: both are dropped. Empty when the income lists are off."""
    if not mr["income"]:
        return ()

    def minutes(at: str) -> int:
        h, m = _hhmm(at)
        return h * 60 + m

    last = minutes(str(mr["income_chains_at"])) - INCOME_REFRESH_CATCHUP
    times = {str(at): minutes(str(at)) for at in mr["income_refresh_at"]}
    return tuple(sorted((at for at, m in times.items() if 10 * 60 <= m < last), key=times.__getitem__))


def _vendor_collector_script(launcher: str) -> str:
    return _suite_script(launcher, "fetch_vendor_edition.py")


def _universe_script(launcher: str) -> str:
    return _suite_script(launcher, "build_stock_universe.py")


def _module_tick_argv(paper: dict[str, Any]) -> list[str] | None:
    """The argv (sans interpreter) for one supervisor-fired paper tick. `tick_argv` when declared;
    else `once_argv` with `--force` stripped — MEIC's once_argv carries `--force` for the manual
    'run one now' path, and a scheduled tick must never bypass the RTH/trading-day gates (the
    Saturday-settlement lesson in flies' config notes)."""
    tick = paper.get("tick_argv")
    if tick:
        return list(tick)
    once = paper.get("once_argv")
    if once:
        return [a for a in once if a != "--force"]
    return None


# Live loops whose tick manages what the book holds without today's arm (meic, earnings): the arm
# gates new entries only, so their job runs every trading day from the open to the disarm cutoff.
MANAGES_WHILE_DISARMED = frozenset({"earnings", "meic"})
MANAGE_WINDOW_START = "09:30"
#: When a paper pair's tick starts, for a module that trades before the regular open.
PAIR_WINDOW_START = {"ladder": "08:00"}


# Live loops whose arm may stand across days (`live.arm_persists`): a record the module's arm
# command stamped `persists` enables the job every trading day from STANDING_WINDOW_START to the disarm
# cutoff until a person disarms. The module decides whether its record stands (its own config, which
# the orchestrator never reads); a stamp on any other module's record is ignored.
ARM_PERSISTS = frozenset({"earnings", "ladder"})
STANDING_WINDOW_START = "08:00"


def record_stands(module: str, record: dict[str, Any] | None) -> bool:
    """A standing arm record: the module is in `ARM_PERSISTS` and its record is stamped `persists`."""
    return module in ARM_PERSISTS and isinstance(record, dict) and record.get("persists") is True


def _disarm_cutoff(live_cfg: dict[str, Any]) -> str:
    """`disarm_time` plus `disarm_grace_minutes`, as "HH:MM" ET: the end of the managing window."""
    h, m = _hhmm(str(live_cfg.get("disarm_time") or "17:00"))
    total = h * 60 + m + int(live_cfg.get("disarm_grace_minutes", 30))
    return f"{min(total, 23 * 60 + 59) // 60:02d}:{min(total, 23 * 60 + 59) % 60:02d}"


def live_fill_alerts_job(cfg: dict[str, Any], pythonw: str, launcher: str) -> JobSpec:
    """LIVE order notices from the account alerts' inbox (`livefills.py`), up whenever that service is.
    One process for the session, reading the inbox every `interval_seconds`. It reads this same spec to
    know when its window has closed, so the two cannot disagree about when it should stop."""
    aa = account_alerts_settings(cfg)
    block = cfg.get("live_fill_alerts") or {}
    if not block.get("enabled", True):
        reason = "disabled in config (live_fill_alerts.enabled)"
    else:
        reason = "" if aa["enabled"] else f"account alerts off: {aa['reason']}"
    every = max(1, int(block.get("interval_seconds", 15)))
    return JobSpec(
        id="live-fill-alerts",
        argv=_run_py(pythonw, launcher, "live-fill-alerts", "--loop"),
        kind=KIND_RESIDENT,
        interval_seconds=every,
        window_start=aa["start"],
        window_end=aa["end"],
        trading_days_only=True,
        silence_file=str(cfgmod.resident_heartbeat_path("live-fill-alerts")),
        silence_seconds=max(180, 4 * every),  # a slow interval is not silence
        enabled=not reason,
        enabled_reason=reason,
        tags=("live",),
    )


def account_alerts_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """The `account_alerts` block resolved: which keyring service designates the account (the named
    `module`'s, else the first enabled module with a live loop and a keyring service; flies, bwb and
    meic trade one account), the session window, and whether it runs. Off with no such module: there
    is no live account to watch.

    A module on the suite-wide account (`config.SHARED_ACCOUNT_MODULES`) is never the default pick, so
    giving it a live block does not move the alerts off the account they watch. Named, it is watched on
    the shared service: its own service may hold an old number that its loop never trades."""
    block = cfg.get("account_alerts") or {}
    modules = cfgmod.enabled_modules(cfg)
    named = block.get("module")
    candidates = [named] if named else sorted(set(modules) - cfgmod.SHARED_ACCOUNT_MODULES)
    module = next(
        (
            m
            for m in candidates
            if (modules.get(m) or {}).get("keyring_service")
            and ((modules.get(m) or {}).get("live") or {}).get("task_name")
        ),
        None,
    )
    if module is None:
        service = None
    elif module in cfgmod.SHARED_ACCOUNT_MODULES:
        service = SHARED_SERVICE
    else:
        service = (modules.get(module) or {}).get("keyring_service")
    if not block.get("enabled", True):
        reason = "disabled in config (account_alerts.enabled)"
    elif module is None:
        reason = (
            f"no enabled module {named!r} with a live loop and a keyring service"
            if named
            else "no live module"
        )
    else:
        reason = ""
    return {
        "enabled": not reason,
        "reason": reason,
        "module": module,
        "keyring_service": service,
        "start": str(block.get("start", "09:00")),
        "end": str(block.get("end", "18:00")),
        "silence_seconds": int(block.get("silence_seconds", 180)),
    }


def arm_record_valid(
    arm: dict[str, Any] | None, live_cfg: dict[str, Any], now: datetime, *, module: str | None = None
) -> tuple[bool, str]:
    """Is a live arm record live RIGHT NOW? Valid = dated today (ET), or standing (`record_stands`
    for `module`), and before disarm_time + grace. The supervisor only ever READS the record —
    arming authority stays with the module's human-confirmed command; a stale/absent record simply
    disables the job."""
    if not arm:
        return False, "not armed (no arm record)"
    today = now.strftime("%Y-%m-%d")
    standing = module is not None and record_stands(module, arm)
    if not standing and str(arm.get("date")) != today:
        return False, f"arm record is for {arm.get('date')}, not today"
    disarm = str(arm.get("disarm_time") or live_cfg.get("disarm_time") or "17:00")
    grace = int(live_cfg.get("disarm_grace_minutes", 30))
    h, m = _hhmm(disarm)
    cutoff = now.replace(hour=h, minute=m, second=0, microsecond=0) + timedelta(minutes=grace)
    if now >= cutoff:
        return False, f"past disarm {disarm} (+{grace}m grace)"
    if standing:
        return True, f"standing arm since {arm.get('date')}"
    return True, f"armed for {today}"


# MEIC's scheduled live smoke (`meic-live-smoke`). The smoke is a dry run that places nothing, but it
# reaches the broker: a real 0DTE scan and `execute_trade` without `--live`, a real margin check
# against the designated account. That is the reason this broker path is scheduled at all: a person
# asked for the order path to be checked each morning, and it ships off. The argv is built here from
# the fixed module, never read from config, so the job cannot be pointed at another command, and
# `--yes` is always passed, since a headless child has nobody to type DRY-RUN.
LIVE_SMOKE_DEFAULT_AT = "09:45"
# Catch-up ends here whatever the start: windows do not follow the half-day close, and a smoke after
# the market shuts fails on contracts that stopped trading, which is a false alarm.
LIVE_SMOKE_LAST_ET = "12:45"
_SMOKE_SYMBOL_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZ")


def live_smoke_job(block: Any, pythonw: str, cwd: str) -> JobSpec:
    """The `meic-live-smoke` job from `modules.meic.paper.live_smoke`. Raises ValueError on a bad block
    that is switched on, which the supervisor records as a failed derivation and the watchdog reports.
    A block switched off is listed off without its other values being judged."""
    where = "modules.meic.paper.live_smoke"
    if not isinstance(block, dict):
        raise ValueError(f"{where} must be an object")
    enabled = block.get("enabled", False)
    if not isinstance(enabled, bool):
        raise ValueError(f"{where}.enabled must be true or false, not {enabled!r}")
    at = block.get("at")
    at = LIVE_SMOKE_DEFAULT_AT if at is None else str(at)

    def minutes(hhmm: str) -> int:
        h, m = _hhmm(hhmm)
        return h * 60 + m

    last_min = minutes(LIVE_SMOKE_LAST_ET)
    if not enabled:
        return JobSpec(
            id="meic-live-smoke",
            argv=(pythonw, "-m", "cherrypick.meic.live_smoke", "--yes"),
            kind=KIND_DAILY,
            cwd=cwd,
            at_et=LIVE_SMOKE_DEFAULT_AT,
            catchup_minutes=last_min - minutes(LIVE_SMOKE_DEFAULT_AT),
            trading_days_only=True,
            enabled=False,
            enabled_reason=f"disabled in config ({where}.enabled)",
            tags=("network",),
        )
    try:
        start_min = minutes(at)
    except ValueError:
        raise ValueError(f"{where}.at must be HH:MM ET, not {at!r}") from None
    if not 9 * 60 + 35 <= start_min < last_min:
        raise ValueError(f"{where}.at must be from 09:35 to before {LIVE_SMOKE_LAST_ET} ET, not {at}")
    at = f"{start_min // 60:02d}:{start_min % 60:02d}"
    symbol = block.get("symbol")
    symbol = "SPX" if symbol is None else str(symbol)
    if not 1 <= len(symbol) <= 6 or not set(symbol) <= _SMOKE_SYMBOL_CHARS:
        raise ValueError(f"{where}.symbol must be an index or ETF symbol in capitals, not {symbol!r}")
    argv = [pythonw, "-m", "cherrypick.meic.live_smoke", "--symbol", symbol]
    width = block.get("wing_width")
    if width is not None:
        # A whole number of dollars: `tt get_strategies` parses the width as an int, and "10.0" is
        # an argparse error there.
        if (
            isinstance(width, bool)
            or not isinstance(width, (int, float))
            or width != int(width)
            or width <= 0
        ):
            raise ValueError(f"{where}.wing_width must be a whole number above 0, not {width!r}")
        argv += ["--wing_width", str(int(width))]
    pct = block.get("deploy_limit_pct")
    if pct is not None:
        if isinstance(pct, bool) or not isinstance(pct, (int, float)) or not 0 < pct <= 100:
            raise ValueError(f"{where}.deploy_limit_pct must be above 0 and at most 100, not {pct!r}")
        argv += ["--deploy_limit_pct", str(float(pct))]
    argv.append("--yes")
    return JobSpec(
        id="meic-live-smoke",
        argv=tuple(argv),
        kind=KIND_DAILY,
        cwd=cwd,
        at_et=at,
        catchup_minutes=last_min - start_min,
        trading_days_only=True,
        # One retry a quarter-hour on: quotes incomplete just after the open is the usual transient
        # failure, and one more look keeps it from being a morning alert.
        retries=1,
        retry_delay_seconds=15 * 60,
        tags=("network",),  # the broker's dry-run preflight
    )


def _companion_job(
    module: str, name: str, comp: Any, *, pythonw: str, cwd: str, armed: bool, why: str, suffix: str = ""
) -> JobSpec:
    """A resident job for one companion an arm record names (`cherrypick.core.live.write_arm_record`).

    The record is a state file, so its command is held to the module's own package: `-m
    cherrypick.<module>.<name>` and nothing else. Anything else raises, which `derive_jobs` turns
    into a derivation error for this one job -- it never runs. Windowed from midnight to `until` (the
    module's disarm time): the companion exits 0 there by itself, and a windowed resident's clean exit
    is taken as session complete rather than respawned."""
    if not isinstance(comp, dict):
        raise ValueError("companion entry is not an object")
    argv = comp.get("argv")
    if (
        not isinstance(argv, list)
        or len(argv) < 2
        or not all(isinstance(a, str) for a in argv)
        or argv[0] != "-m"
        or not argv[1].startswith(f"cherrypick.{module}.")
    ):
        raise ValueError(f"companion argv must be ['-m', 'cherrypick.{module}.<module>', ...], got {argv!r}")
    until = str(comp.get("until") or "17:00")
    _hhmm(until)
    silence = int(comp.get("silence_seconds") or 120)
    heartbeat = comp.get("heartbeat")
    return JobSpec(
        # `suffix` is `.<login>` for a further live account's companion (its argv carries `--login`).
        id=f"{module}-{name}{suffix}",
        argv=(pythonw, *argv),
        kind=KIND_RESIDENT,
        cwd=cwd,
        interval_seconds=silence,
        window_start="00:00",
        window_end=until,
        silence_file=str(heartbeat) if heartbeat else None,
        silence_seconds=silence if heartbeat else 0,
        enabled=armed,
        enabled_reason=why,
        tags=("live",),
    )


def _excursions_meic_job(cfg: dict[str, Any], pythonw: str) -> JobSpec | None:
    """MEIC's MAE/MFE, priced each night into core's excursions store (`cherrypick.core.excursions
    price`), which the performance page reads: priced from the quote history, a read of every condor
    takes minutes, too long for a page. Its paper ledger and, where it declares one, its live ledger,
    the two the page shows. Read-only on both; the store is core's own, under the cherrypick home.
    None (no job) where MEIC is not enabled."""
    mcfg = cfgmod.enabled_modules(cfg).get("meic")
    if mcfg is None:
        return None
    ledgers = [cfgmod.paper_db_path(mcfg, "meic"), cfgmod.live_db_path(mcfg, "meic")]
    dbs = tuple(arg for p in ledgers if p is not None for arg in ("--db", str(p)))
    return JobSpec(
        id="excursions-meic",
        argv=(pythonw, "-m", "cherrypick.core.excursions", "price", "--schema", "meic_ic", *dbs),
        kind=KIND_DAILY,
        # After MEIC's paper and live sessions settle (live self-disarms at 17:00) and the evening's
        # recorder writes are done.
        at_et="18:30",
        catchup_minutes=CATCHUP_MINUTES["excursions-meic"],
        trading_days_only=True,
        enabled=True,
        enabled_reason="",
    )


#: The seconds one `attribution-meic` run may spend pricing: a first backfill of tens of thousands of
#: condors (about 0.15 to 0.3 s each) then takes several nights instead of one long run, and a later night
#: prices only the condors closed since.
ATTRIBUTION_BUDGET_SECONDS = 900


def _attribution_meic_job(cfg: dict[str, Any], pythonw: str) -> JobSpec | None:
    """MEIC's Greek P&L attribution, priced each night into core's attribution store
    (`cherrypick.core.attribution price`), which the console reads: a time budget per run, resumed
    the next night. Its live ledger first (small), then its paper ledger. Read-only on both; the
    store is core's own, under the cherrypick home. None (no job) where MEIC is not enabled."""
    mcfg = cfgmod.enabled_modules(cfg).get("meic")
    if mcfg is None:
        return None
    ledgers = [cfgmod.live_db_path(mcfg, "meic"), cfgmod.paper_db_path(mcfg, "meic")]
    dbs = tuple(arg for p in ledgers if p is not None for arg in ("--db", str(p)))
    return JobSpec(
        id="attribution-meic",
        argv=(
            pythonw,
            "-m",
            "cherrypick.core.attribution",
            "price",
            "--schema",
            "meic_ic",
            "--budget-seconds",
            str(ATTRIBUTION_BUDGET_SECONDS),
            *dbs,
        ),
        kind=KIND_DAILY,
        # After the excursions job (18:30), which reads the same quote history, and MEIC's sessions.
        at_et="18:45",
        catchup_minutes=CATCHUP_MINUTES["attribution-meic"],
        trading_days_only=True,
        enabled=True,
        enabled_reason="",
    )


def derive_jobs(
    cfg: dict[str, Any],
    *,
    pythonw: str,
    launcher: str,
    now: datetime,
    arm_records: dict[str, dict[str, Any]] | None = None,
    include_retired: bool = False,
    pipelines: bool = True,
    live_accounts: dict[str, list[str]] | None = None,
) -> tuple[list[JobSpec], dict[str, str]]:
    """Project config into the supervisor's job table. Returns (jobs, errors) where `errors` maps a
    job id to why its derivation failed (that job is omitted; everything else derives normally).

    Disabled-by-config jobs are INCLUDED with enabled=False + a reason, so status/doctor can keep
    the off-by-choice-is-healthy distinction the schtasks registry had. The exception is a retired
    feature's job while it is off (`RETIRED_WHEN_OFF`), left out unless `include_retired`.

    The members of `PIPELINES` come out as the pipeline job that runs them in order; `pipelines=False`
    returns them as the jobs they are on their own (`bootstrap` runs those once, by hand).
    """
    jobs: list[JobSpec] = []
    errors: dict[str, str] = {}
    arm_records = arm_records or {}

    def add(job_id: str, build) -> None:
        try:
            spec = build()
            if spec is not None:
                jobs.append(spec)
        except Exception as exc:  # one bad block disables one job, never the daemon
            errors[job_id] = f"{type(exc).__name__}: {exc}"

    # --- watchdog (full tick, unchanged cadence)
    wd = cfg.get("watchdog", {}) or {}
    add(
        "watchdog",
        lambda: JobSpec(
            id="watchdog",
            argv=_run_py(pythonw, launcher, "watchdog"),
            kind=KIND_INTERVAL,
            interval_seconds=int(wd.get("interval_minutes", 10)) * 60,
        ),
    )

    # --- streamer-health (replaces the cherrypick-preopen windowed task; whole-session coverage)
    sh = wd.get("streamer_health", {}) or {}
    add(
        "streamer-health",
        lambda: JobSpec(
            id="streamer-health",
            argv=_run_py(pythonw, launcher, "streamer-health"),
            kind=KIND_INTERVAL,
            interval_seconds=int(sh.get("interval_seconds", 60)),
            window_start=sh.get("start", "09:00"),
            window_end=sh.get("end", "16:00"),
            trading_days_only=True,
            enabled=sh.get("enabled", True),
            enabled_reason="" if sh.get("enabled", True) else "disabled in config (watchdog.streamer_health)",
        ),
    )

    # --- trade-notify (files-only; 30s default so fills reach the user fast)
    tn = cfg.get("trade_notify", {}) or {}
    add(
        "trade-notify",
        lambda: JobSpec(
            id="trade-notify",
            argv=_run_py(pythonw, launcher, "notify-trades"),
            kind=KIND_INTERVAL,
            interval_seconds=int(tn.get("interval_seconds") or int(tn.get("interval_minutes", 0)) * 60 or 30),
            **_quiet("trade-notify"),
            enabled=bool(tn.get("task_name") or tn.get("enabled", False) or tn.get("interval_seconds")),
            enabled_reason="" if tn else "no trade_notify config",
        ),
    )

    # follow-notify and lossdog-notify were derived here until 2026-08-21 — both feed notifiers
    # moved to the standalone follow-feed-notifier repo, scheduled by the OS Task Scheduler.
    # `_prune_retired` drops their registry rows once config stops carrying the blocks.

    # --- status-digest (webhook push → its own job, never on the watchdog tick)
    sd = cfgmod.status_digest_settings(cfg)
    add(
        "status-digest",
        lambda: JobSpec(
            id="status-digest",
            argv=_run_py(pythonw, launcher, "notify-status"),
            kind=KIND_INTERVAL,
            interval_seconds=int(sd["interval_minutes"]) * 60,
            window_start=sd["start"],
            window_end=sd["end"],
            trading_days_only=True,
            enabled=sd["enabled"],
            enabled_reason="" if sd["enabled"] else "disabled in config (status_digest)",
        ),
    )
    lc = cfgmod.login_check_settings(cfg)
    add(
        "preopen-check",
        lambda: JobSpec(
            id="preopen-check",
            argv=_run_py(pythonw, launcher, "preopen-check"),
            tags=("network",),  # one token refresh per login, and its notices
            kind=KIND_DAILY,
            at_et=lc["at"],
            catchup_minutes=CATCHUP_MINUTES["preopen-check"],
            trading_days_only=True,
            enabled=lc["enabled"],
            enabled_reason="" if lc["enabled"] else "disabled in config (watchdog.login_check)",
        ),
    )
    add(
        "status-digest-close",
        lambda: JobSpec(
            id="status-digest-close",
            argv=_run_py(pythonw, launcher, "notify-status", "--close"),
            tags=("network",),  # posts to Discord
            kind=KIND_DAILY,
            at_et=sd["close_at"],
            catchup_minutes=CATCHUP_MINUTES["status-digest-close"],
            trading_days_only=True,
            enabled=sd["enabled"],
            enabled_reason="" if sd["enabled"] else "disabled in config (status_digest)",
        ),
    )

    # --- flies-intraday-agent: the agent's paper decisions (packages/flies/docs/intraday-agent.md)
    flies_on = "flies" in cfgmod.enabled_modules(cfg)
    add(
        "flies-intraday-agent",
        lambda: JobSpec(
            id="flies-intraday-agent",
            # scripts/, not a package: it calls a model, so a failure costs a decision file and
            # never an entry -- with no fresh decision the intraday-agent arm runs the fixed rule.
            # The script exits at once unless flies' intraday_agent block is enabled, and it holds
            # its own call budget (trigger band, min gap, per-session cap), so a minute's cadence
            # is a check, not a call.
            argv=(pythonw, _suite_script(launcher, "flies_intraday_agent.py"), "--target", "paper"),
            kind=KIND_INTERVAL,
            interval_seconds=60,
            window_start="09:30",
            window_end="16:00",
            trading_days_only=True,
            enabled=flies_on,
            enabled_reason="" if flies_on else "flies module disabled",
            tags=("ai",),
        ),
    )
    add(
        "flies-intraday-agent-live",
        lambda: JobSpec(
            id="flies-intraday-agent-live",
            # The same script for the live arm. It exits at once unless TODAY's arm record names an
            # agent mode (chosen in /live-flies-start after the YES) that config allows, so on an
            # unarmed day this is a check that costs nothing. Its decision is advice the live loop
            # reads in that mode only: shadow records it, gates sets the trend gate. Never an order.
            argv=(pythonw, _suite_script(launcher, "flies_intraday_agent.py"), "--target", "live"),
            kind=KIND_INTERVAL,
            interval_seconds=60,
            window_start="09:30",
            window_end="16:00",
            trading_days_only=True,
            enabled=flies_on,
            enabled_reason="" if flies_on else "flies module disabled",
            tags=("ai", "live"),
        ),
    )
    # --- flies-payoff-post: the settled payoff chart to Discord, once per ledger per session
    fp = cfgmod.flies_payoff_post_settings(cfg)
    add(
        "flies-payoff-post",
        lambda: JobSpec(
            id="flies-payoff-post",
            # scripts/, not a package: it drives a browser and posts to a webhook, so a failure
            # costs a picture and never a settlement. Idempotent per ledger per session, so the
            # window repeats it until live's official print lands.
            argv=(pythonw, _suite_script(launcher, "flies_payoff_post.py"))
            + tuple(arg for m in fp["modes"] for arg in ("--mode", m)),
            kind=KIND_INTERVAL,
            interval_seconds=fp["interval_minutes"] * 60,
            window_start=fp["start"],
            window_end=fp["end"],
            trading_days_only=True,
            enabled=fp["enabled"],
            enabled_reason="" if fp["enabled"] else "disabled in config (flies_payoff_post)",
        ),
    )
    # --- flies-payoff-intraday: the same chart while the book is open, hourly through the session
    fpi = fp["intraday"]
    add(
        "flies-payoff-intraday",
        lambda: JobSpec(
            id="flies-payoff-intraday",
            # The same script with --intraday: no settlement wait, one post per ledger per ET hour
            # (its own marker file), and it stands down once a ledger has settled.
            argv=(pythonw, _suite_script(launcher, "flies_payoff_post.py"), "--intraday")
            + tuple(arg for m in fp["modes"] for arg in ("--mode", m)),
            kind=KIND_INTERVAL,
            interval_seconds=fpi["interval_minutes"] * 60,
            window_start=fpi["start"],
            window_end=fpi["end"],
            trading_days_only=True,
            enabled=fpi["enabled"],
            enabled_reason="" if fpi["enabled"] else "disabled in config (flies_payoff_post.intraday)",
        ),
    )

    # --- console (the suite's read surface): the one job with no window at all
    con = cfgmod.console_settings(cfg)
    if not con["enabled"]:
        con_reason = "disabled in config (console)"
    elif not con["server_entry"].exists():
        # An unbuilt checkout is off-by-choice-is-healthy, not a job to restart every 30s. The fix is
        # `pnpm install && pnpm build` in packages/console, and the reason says so.
        con_reason = "console not built (packages/console: pnpm install && pnpm build)"
    else:
        con_reason = ""
    add(
        "console",
        lambda con=con, con_reason=con_reason: JobSpec(
            id="console",
            argv=(pythonw, str(con["launcher"]), "dashboard", "--serve"),
            kind=KIND_RESIDENT,
            cwd=str(con["root"]),
            # Resident jobs are re-evaluated on the ~1s loop; this is the silence budget, not a cadence.
            interval_seconds=con["silence_seconds"],
            # No window and no trading-day gate, deliberately: a read surface that is only up during
            # RTH cannot be used to read the session that just ended.
            silence_file=str(cfgmod.console_heartbeat_path()),
            silence_seconds=con["silence_seconds"],
            enabled=not con_reason,
            enabled_reason=con_reason,
            backoff_cap_seconds=con["dev_backoff_seconds"],
            port=con["port"],
            reclaim_stuck_port=con["reclaim_stuck_port"],
        ),
    )

    # --- the Dolt sql-server's keep-alive, for whichever module's `dolt_service` the suite runs it
    # by (`config.dolt_hosts`): the earnings module's, and from 2026-10-19 the same one with earnings
    # off while technicals reads Dolt. The job keeps its `<module>-dolt` id either way.
    for name, mcfg in cfgmod.dolt_hosts(cfg).items():
        svc = (mcfg.get("paper") or {})["dolt_service"]
        add(
            f"{name}-dolt",
            lambda name=name, svc=svc: JobSpec(
                id=f"{name}-dolt",
                argv=_run_py(pythonw, launcher, "ensure-dolt"),
                kind=KIND_INTERVAL,
                interval_seconds=int(svc.get("interval_minutes", 5)) * 60,
                **_quiet("dolt", int(svc.get("interval_minutes", 5)) * 60),
            ),
        )

    # --- per-module jobs
    for name, mcfg in cfgmod.enabled_modules(cfg).items():
        paper = mcfg.get("paper", {}) or {}
        kind = paper.get("kind")
        root = str(cfgmod.module_root(mcfg, name))

        if kind == "self_healing":
            tick = _module_tick_argv(paper)
            if tick:
                _add_self_healing_jobs(add, name, mcfg, paper, tick, pythonw, root)
        elif kind == "cherrypick_scheduled":
            add(
                f"{name}-entry",
                lambda name=name, paper=paper: JobSpec(
                    id=f"{name}-entry",
                    argv=_run_py(pythonw, launcher, f"run-{name}-entry"),
                    kind=KIND_DAILY,
                    at_et=paper["entry_time"],
                    catchup_minutes=CATCHUP_MINUTES["entry"],
                    # The entry scan reads the Dolt calendar when the module says it needs it.
                    tags=("dolt",) if paper.get("requires_dolt") else (),
                ),
            )
            add(
                f"{name}-exit",
                lambda name=name, paper=paper: JobSpec(
                    id=f"{name}-exit",
                    argv=_run_py(pythonw, launcher, f"run-{name}-exit"),
                    kind=KIND_DAILY,
                    at_et=paper["exit_time"],
                    catchup_minutes=CATCHUP_MINUTES["exit"],
                ),
            )

        # LIVE loop (flies): enabled iff the module's arm record is valid right now. The job spec
        # itself is derived every pass, so arming/disarming takes effect within one loop pass.
        live = mcfg.get("live")
        # One live job per live account: the main login's (`<module>-live`, keyed `<module>` as
        # always) and each further login's the module's own config lists (`<module>-live.<login>`,
        # keyed `<module>.<login>`, its tick and companions run with `--login <login>`).
        accounts = (
            (
                [None, *(live_accounts or {}).get(name, [])]
                if live_accounts is not None
                else [None, *cfgmod.live_accounts(cfg, name)]
            )
            if live and live.get("task_name")
            else []
        )
        for login in accounts:
            key = name if login is None else f"{name}.{login}"
            suffix = "" if login is None else f".{login}"
            login_args = () if login is None else ("--login", login)
            armed, why = arm_record_valid(arm_records.get(key), live, now, module=name)
            standing = armed and record_stands(name, arm_records.get(key))
            tick_argv = [
                *(live.get("tick_argv") or ["-m", f"cherrypick.{name}.live_loop", "--once", "--live"]),
                *login_args,
            ]
            # Unarmed, a loop that manages what it holds runs in the session window anyway: its tick
            # ends without a broker call when the book is flat, and only entries need the arm.
            manages = name in MANAGES_WHILE_DISARMED and not armed
            gate = {
                "id": f"{name}-live{suffix}",
                "enabled": armed or manages,
                "enabled_reason": f"{why}; managing what the live book holds" if manages else why,
                "trading_days_only": manages or standing,
            }
            # Managing unarmed, or a standing arm: a session window, so no tick reads the broker overnight.
            window_start = MANAGE_WINDOW_START if manages else STANDING_WINDOW_START if standing else None
            window = (window_start, _disarm_cutoff(live) if window_start else None)
            add(
                f"{name}-live{suffix}",
                lambda live=live, tick_argv=tick_argv, root=root, gate=gate, window=window: JobSpec(
                    **gate,
                    argv=(pythonw, *tick_argv),
                    kind=KIND_INTERVAL,
                    cwd=root,
                    interval_seconds=int(live.get("tick_interval_seconds", 60)),
                    window_start=window[0],
                    window_end=window[1],
                    tags=("live",),
                    # A failing live tick retries at its own cadence, never on the crash ladder: the
                    # tick is what manages open positions. On 2026-11-02 a quote outage failed every
                    # MEIC tick and the ladder spaced them to 10 minutes, so a held put side was
                    # stopped 20 minutes after quotes returned, at $7.15 against a $3.60 trigger.
                    backoff_cap_seconds=int(live.get("tick_interval_seconds", 60)),
                ),
            )
            # Companions the arm record names (flies' order-alert daemon): one resident job each,
            # up while the arm is valid and until the companion's own `until`, so a reboot or crash
            # restarts it instead of losing it for the day (2026-10-14).
            for cname, comp in ((arm_records.get(key) or {}).get("companions") or {}).items():
                add(
                    f"{name}-{cname}{suffix}",
                    lambda name=name, cname=cname, comp=comp, armed=armed, why=why, root=root, sfx=suffix: (
                        _companion_job(
                            name, cname, comp, pythonw=pythonw, cwd=root, armed=armed, why=why, suffix=sfx
                        )
                    ),
                )

        # A paper pair's tick: simulated orders at Alpaca, so it needs no arm record, carries no `live`
        # tag, and gets no companion and no fee reconcile. It settles its own book.
        for pair in cfgmod.paper_pairs(cfg, name) if live and live.get("task_name") else []:
            add(
                f"{name}-live.{pair}",
                lambda name=name, live=live, root=root, pair=pair: JobSpec(
                    id=f"{name}-live.{pair}",
                    argv=(
                        pythonw,
                        *(
                            live.get("tick_argv")
                            or ["-m", f"cherrypick.{name}.live_loop", "--once", "--live"]
                        ),
                        "--login",
                        pair,
                    ),
                    kind=KIND_INTERVAL,
                    cwd=root,
                    interval_seconds=60,
                    enabled_reason="paper pair: no arm needed",
                    trading_days_only=True,
                    window_start=PAIR_WINDOW_START.get(name, MANAGE_WINDOW_START),
                    window_end=_disarm_cutoff(live),
                    backoff_cap_seconds=60,
                ),
            )

        # The nightly regime-cuts artifact, for any module that declares it (2026-09-19). Driven off
        # the module's own paper block -- `regime_cuts_at` and `regime_cuts_argv` -- so a third
        # module is covered the moment it declares them, and a module that does not (calendars,
        # pmcc, curve, bwb: no regime substrate) gets no job. Timing: after the module settles and
        # after review-provisional (16:30).
        cuts_at = paper.get("regime_cuts_at")
        cuts_argv = paper.get("regime_cuts_argv")
        if cuts_at and cuts_argv:
            add(
                f"{name}-regime-cuts",
                lambda name=name, root=root, cuts_at=cuts_at, cuts_argv=cuts_argv: JobSpec(
                    id=f"{name}-regime-cuts",
                    argv=(pythonw, *cuts_argv),
                    kind=KIND_DAILY,
                    cwd=root,
                    at_et=str(cuts_at),
                    catchup_minutes=CATCHUP_MINUTES["regime-cuts"],
                    trading_days_only=True,
                ),
            )

        # The nightly trade-analysis report (meic first): declared in the module's paper block like the
        # cuts, `trade_report_at` and `trade_report_argv`; a module that declares neither gets no job.
        report_at = paper.get("trade_report_at")
        report_argv = paper.get("trade_report_argv")
        if report_at and report_argv:
            add(
                f"{name}-trade-report",
                lambda name=name, root=root, report_at=report_at, report_argv=report_argv: JobSpec(
                    id=f"{name}-trade-report",
                    argv=(pythonw, *report_argv),
                    kind=KIND_DAILY,
                    cwd=root,
                    at_et=str(report_at),
                    catchup_minutes=CATCHUP_MINUTES["trade-report"],
                    trading_days_only=True,
                ),
            )

        # The selector's nightly model (2026-10-04, flies): fitted after the session settles and the
        # regime cuts are written, for the next session, which pins it at its first tick. Declared in
        # the module's own paper block like the cuts; a module with no selector declares no keys.
        fit_at = paper.get("selector_fit_at")
        fit_argv = paper.get("selector_fit_argv")
        if fit_at and fit_argv:
            add(
                f"{name}-selector-fit",
                lambda name=name, root=root, fit_at=fit_at, fit_argv=fit_argv: JobSpec(
                    id=f"{name}-selector-fit",
                    argv=(pythonw, *fit_argv),
                    kind=KIND_DAILY,
                    cwd=root,
                    at_et=str(fit_at),
                    catchup_minutes=CATCHUP_MINUTES["selector-fit"],
                    trading_days_only=True,
                ),
            )

        # Broker-cash reconciliation of settled LIVE sessions (2026-09-22). Scheduled rather than
        # ridden on the live tick, because it must run whether or not anyone armed live trading:
        # the tick path only executed under `--live`, the dead-man's switch returned before
        # reaching it, and the supervisor disables the live job entirely once disarmed -- so a
        # session traded on Tuesday went unreconciled forever if Wednesday was never armed.
        # Unconditional on arming by design; a module with no live path simply declares no keys.
        recon_at = paper.get("fee_reconcile_at")
        recon_argv = paper.get("fee_reconcile_argv")
        # One per live account, each against its own ledger and login (`--login`).
        for login in accounts[1:] if recon_at and recon_argv else []:
            add(
                f"{name}-fee-reconcile.{login}",
                lambda name=name, root=root, recon_at=recon_at, recon_argv=recon_argv, login=login: JobSpec(
                    id=f"{name}-fee-reconcile.{login}",
                    argv=(pythonw, *recon_argv, "--login", login),
                    kind=KIND_DAILY,
                    cwd=root,
                    at_et=str(recon_at),
                    catchup_minutes=CATCHUP_MINUTES["fee-reconcile"],
                    trading_days_only=True,
                    tags=("network",),
                ),
            )
        if recon_at and recon_argv:
            add(
                f"{name}-fee-reconcile",
                lambda name=name, root=root, recon_at=recon_at, recon_argv=recon_argv: JobSpec(
                    id=f"{name}-fee-reconcile",
                    argv=(pythonw, *recon_argv),
                    kind=KIND_DAILY,
                    cwd=root,
                    at_et=str(recon_at),
                    catchup_minutes=CATCHUP_MINUTES["fee-reconcile"],
                    trading_days_only=True,
                    tags=("network",),  # reads the broker's transaction history
                ),
            )

        # MEIC's dry-run broker smoke, each morning, while `paper.live_smoke.enabled` is true. The
        # block absent, there is no job; present and off, it is listed off.
        if name == "meic" and "live_smoke" in paper:
            add(
                "meic-live-smoke",
                lambda block=paper["live_smoke"], root=root: live_smoke_job(block, pythonw, root),
            )

    # --- daily/monthly suite jobs
    rv = cfgmod.review_settings(cfg)
    add(
        "review-provisional",
        lambda: JobSpec(
            id="review-provisional",
            argv=_run_py(pythonw, launcher, "review", "--provisional"),
            kind=KIND_DAILY,
            at_et=rv["provisional_at"],
            catchup_minutes=CATCHUP_MINUTES["review-provisional"],
            # A daily job fires every calendar day. Without this a Saturday pass writes a fact set
            # for a session that never happened -- the same weekend problem the deleted suite EOD
            # tasks needed a guard for, and the reason they needed one at all.
            trading_days_only=True,
            enabled=rv["enabled"],
            enabled_reason="" if rv["enabled"] else "disabled in config (review)",
        ),
    )
    add(
        "review-final",
        lambda: JobSpec(
            id="review-final",
            argv=_run_py(pythonw, launcher, "review", "--final"),
            kind=KIND_DAILY,
            at_et=rv["final_at"],
            catchup_minutes=CATCHUP_MINUTES["review-final"],
            # A daily job fires every calendar day. Without this a Saturday pass writes a fact set
            # for a session that never happened -- the same weekend problem the deleted suite EOD
            # tasks needed a guard for, and the reason they needed one at all.
            trading_days_only=True,
            enabled=rv["enabled"],
            enabled_reason="" if rv["enabled"] else "disabled in config (review)",
        ),
    )
    add(
        "review-narrative",
        lambda: JobSpec(
            id="review-narrative",
            # scripts/, not a package: the trading loops import packages/*, so nothing importable
            # by a loop can reach an AI call. The supervisor only ever SPAWNS this, the way it
            # spawns any job -- it is not on the watchdog's health tick, which is what the retired
            # eod-insight trigger was.
            argv=(pythonw, _narrative_script(launcher))
            + (("--file-issues",) if rv.get("file_issues") else ()),
            kind=KIND_DAILY,
            at_et=rv["narrative_at"],
            catchup_minutes=CATCHUP_MINUTES["review-narrative"],
            trading_days_only=True,
            enabled=rv["enabled"] and rv["narrative"],
            enabled_reason=(
                "" if (rv["enabled"] and rv["narrative"]) else "disabled in config (review.narrative)"
            ),
            tags=("ai",),
        ),
    )
    bt = cfgmod.backtest_settings(cfg)
    add(
        "backtest-fetch",
        lambda: JobSpec(
            id="backtest-fetch",
            # packages/backtest's one network verb: the vendor's sessions for the last few trading
            # days, into the store the backtests read. Never touches a loop. While it runs it holds
            # the vendor account's ONE session, so nothing else may log in with the key then.
            argv=(
                pythonw,
                "-m",
                "cherrypick.backtest",
                "fetch",
                "--cadence",
                str(bt["fetch_cadence"]),
                "--recent",
                str(bt["fetch_recent_sessions"]),
            ),
            kind=KIND_DAILY,
            at_et=bt["fetch_at"],
            catchup_minutes=CATCHUP_MINUTES["backtest-fetch"],
            trading_days_only=True,
            enabled=bt["fetch"],
            enabled_reason="" if bt["fetch"] else "disabled in config (backtest.fetch)",
        ),
    )
    add(
        "backtest-inventory",
        lambda: JobSpec(
            id="backtest-inventory",
            # The Data tab's store counts (packages/backtest `inventory`): stat-only when nothing
            # changed, a full count of each store that did. The console's read never counts, since
            # a cold count of the largest stores outlasts its 30 s. Local files only.
            argv=(pythonw, "-m", "cherrypick.backtest", "inventory"),
            kind=KIND_INTERVAL,
            interval_seconds=bt["inventory_interval_minutes"] * 60,
            enabled=bt["inventory"],
            enabled_reason="" if bt["inventory"] else "disabled in config (backtest.inventory)",
        ),
    )
    rqs = cfgmod.research_queue_settings(cfg)
    add(
        # The vendor lane's own id: the one-lane job it replaced (`research-queue`, retired 2026-11-18)
        # may still hold a running row as an adopted child after a restart, and a new id never waits
        # on it.
        "research-queue-vendor",
        lambda: JobSpec(
            id="research-queue-vendor",
            # Long research tasks from rows (orchestrator/researchqueue.py): each tick runs the oldest
            # ready row to its end, so a fetch of many hours runs inside this job, and the overlap
            # guard keeps a second tick from starting another. Allow-listed kinds only; a ThetaData
            # task keeps clear of backtest-fetch's window and of a held session.
            # The vendor lane: fetches, one at a time on the vendor's one session.
            argv=_run_py(pythonw, launcher, "queue-run", "--lane", "vendor"),
            kind=KIND_INTERVAL,
            interval_seconds=rqs["interval_seconds"],
            enabled=rqs["enabled"],
            enabled_reason="" if rqs["enabled"] else "disabled in config (research_queue.enabled)",
        ),
    )
    # The local lane: scripts (plans, smoke runs, studies, the Builder's runs) beside whatever fetch the
    # vendor lane runs, one job per slot (`research_queue.local_slots`), each running one row at a
    # time; the queue's lock keeps two from starting the same row.
    for slot in range(1, rqs["local_slots"] + 1):
        local_id = "research-queue-local" if slot == 1 else f"research-queue-local-{slot}"
        add(
            local_id,
            lambda local_id=local_id: JobSpec(
                id=local_id,
                argv=_run_py(pythonw, launcher, "queue-run", "--lane", "local"),
                kind=KIND_INTERVAL,
                interval_seconds=rqs["interval_seconds"],
                enabled=rqs["enabled"],
                enabled_reason="" if rqs["enabled"] else "disabled in config (research_queue.enabled)",
            ),
        )
    aqs = rqs["auto_queue"]
    add(
        "research-auto-queue",
        lambda: JobSpec(
            id="research-auto-queue",
            # A declared study whose script is committed on main queues its own chain (#1766,
            # orchestrator/studyautoqueue.py). Adds queue rows only; runs nothing itself.
            argv=_run_py(pythonw, launcher, "queue-auto"),
            kind=KIND_INTERVAL,
            interval_seconds=aqs["interval_minutes"] * 60,
            enabled=aqs["enabled"],
            enabled_reason=""
            if aqs["enabled"]
            else "disabled in config (research_queue.enabled or research_queue.auto_queue.enabled)",
        ),
    )
    lrq = rqs["library_requeue"]
    add(
        "library-requeue",
        lambda: JobSpec(
            id="library-requeue",
            # A library candidate refused because our data did not cover it, screened again once it
            # does (orchestrator/libraryqueue.py `requeue`). Adds queue rows only; runs nothing itself.
            argv=_run_py(pythonw, launcher, "library-requeue"),
            kind=KIND_INTERVAL,
            interval_seconds=lrq["interval_minutes"] * 60,
            enabled=lrq["enabled"],
            enabled_reason=""
            if lrq["enabled"]
            else "disabled in config (research_queue.enabled or research_queue.library_requeue.enabled)",
        ),
    )
    fsr = rqs["fullset_refresh"]
    add(
        "fullset-refresh",
        lambda: JobSpec(
            id="fullset-refresh",
            # The full set kept current (#1769, orchestrator/fullsetrefresh.py): plans its request files
            # through the last finished session and queues its chain at the set's priority. Adds queue
            # rows only; the vendor lane runs them.
            argv=_run_py(pythonw, launcher, "fullset-refresh"),
            kind=KIND_DAILY,
            at_et=fsr["at"],
            catchup_minutes=CATCHUP_MINUTES["fullset-refresh"],
            trading_days_only=True,
            enabled=fsr["enabled"],
            enabled_reason=""
            if fsr["enabled"]
            else "disabled in config (research_queue.enabled or research_queue.fullset_refresh.enabled)",
        ),
    )
    rms = cfgmod.reminders_settings(cfg)
    add(
        "reminders",
        lambda: JobSpec(
            id="reminders",
            # Dated reminders from rows (orchestrator/reminders.py): each tick pushes the due ones
            # whose conditions are unmet and closes the rest. Pushes to Discord, so its own job.
            argv=_run_py(pythonw, launcher, "remind-run"),
            tags=("network",),
            kind=KIND_INTERVAL,
            interval_seconds=rms["interval_seconds"],
            enabled=rms["enabled"],
            enabled_reason="" if rms["enabled"] else "disabled in config (reminders.enabled)",
        ),
    )
    tc = cfgmod.technicals_settings(cfg)
    # The Dolt-reading jobs need Dolt set up (`enabled` folds in capabilities.dolt) and a server
    # to read (`config.dolt_read`: earnings on, or a server kept for technicals), which no longer
    # needs the earnings module on
    # (2026-10-19). The jobs that read no Dolt -- the dollar-volume, security-list, liquidity and
    # IV-rank jobs, the income lists' inputs -- follow the block's own switch (`switch`) instead.
    dolt_on = cfgmod.dolt_read(cfg)
    tc_on = tc["enabled"] and dolt_on
    tc_free = tc["switch"]
    # Why a Dolt-reading job is off, in the order a person would fix it.
    tc_off_why = (
        ""
        if tc_on
        else "disabled in config (technicals)"
        if not tc["switch"]
        else "Dolt not set up (capabilities.dolt; run.py capabilities --detect --write)"
        if not tc["enabled"]
        else "no dolt sql-server to read (no module declares a dolt_service)"
    )
    add(
        "technicals-land",
        lambda: JobSpec(
            id="technicals-land",
            # A package command, not a script: it reads the LOCAL dolt sql-server only (the
            # clones are pulled by the 05:30 earnings-dolt-pull script) and writes its own store.
            # That server is kept alive by `config.dolt_hosts`' module (earnings' declared
            # service, with or without the earnings module on).
            argv=(pythonw, "-m", "cherrypick.technicals", "land"),
            kind=KIND_DAILY,
            at_et=tc["land_at"],
            catchup_minutes=CATCHUP_MINUTES["technicals-land"],
            trading_days_only=False,
            enabled=tc_on,
            enabled_reason=tc_off_why,
        ),
    )
    add(
        "technicals-stage-lists",
        lambda: JobSpec(
            id="technicals-stage-lists",
            # A package command: our six stage lists on the close the landing just added, tradable
            # names only. The score against the vendor's watchlists finds none filed for a session
            # after 2026-10-23 and is left out; the lists themselves are ours and stay.
            argv=(pythonw, "-m", "cherrypick.technicals", "stage-lists"),
            kind=KIND_DAILY,
            at_et=tc["stage_lists_at"],
            catchup_minutes=CATCHUP_MINUTES["technicals-stage-lists"],
            trading_days_only=True,
            enabled=tc_on,
            enabled_reason=""
            if tc_on
            else "disabled with technicals-land (it reads what the landing writes)",
        ),
    )
    add(
        "technicals-report",
        lambda: JobSpec(
            id="technicals-report",
            # Reads only the technicals store and the market-report files; writes report-<session>.json.
            argv=(pythonw, "-m", "cherrypick.technicals", "report"),
            kind=KIND_DAILY,
            at_et=tc["report_at"],
            catchup_minutes=CATCHUP_MINUTES["technicals-report"],
            trading_days_only=False,
            enabled=tc_on,
            enabled_reason=""
            if tc_on
            else "disabled with technicals-land (it reads what the landing writes)",
        ),
    )
    hist_on = tc_on and tc["history"]
    for job, verb, at in (
        ("technicals-history", "land", tc["history_at"]),
        ("technicals-fundamentals", "fundamentals", tc["fundamentals_at"]),
    ):
        add(
            job,
            lambda job=job, verb=verb, at=at: JobSpec(
                id=job,
                # The history store's daily top-up from the local Dolt clones (read-only against them),
                # incremental from its newest row; the board's fundamentals score reads it.
                argv=(pythonw, "-m", "cherrypick.technicals", "history", verb),
                kind=KIND_DAILY,
                at_et=at,
                catchup_minutes=CATCHUP_MINUTES[job],
                trading_days_only=False,
                enabled=hist_on,
                enabled_reason=""
                if hist_on
                else "disabled in config (technicals.history) or with technicals-land",
            ),
        )
    # packages/fundamentals (2026-10-29): the fair-value file and what feeds it. The two fetches are
    # scripts (they reach the network); the landing and the build are the package, local files only.
    fc = cfgmod.fundamentals_settings(cfg)
    fund_on = fc["enabled"] and hist_on
    fund_reason = "" if fund_on else "disabled in config (fundamentals) or with technicals' history landing"
    for job, argv, at in (
        ("fundamentals-sec", (pythonw, _suite_script(launcher, "fetch_sec_facts.py")), fc["sec_at"]),
        (
            "fundamentals-damodaran",
            (pythonw, _suite_script(launcher, "fetch_damodaran.py")),
            fc["damodaran_at"],
        ),
        ("fundamentals-land", (pythonw, "-m", "cherrypick.fundamentals", "land", "all"), fc["land_at"]),
        (
            "fundamentals-valuation",
            (pythonw, "-m", "cherrypick.fundamentals", "valuation"),
            fc["valuation_at"],
        ),
    ):
        add(
            job,
            lambda job=job, argv=argv, at=at: JobSpec(
                id=job,
                argv=argv,
                kind=KIND_DAILY,
                at_et=at,
                catchup_minutes=CATCHUP_MINUTES[job],
                trading_days_only=False,
                enabled=fund_on,
                enabled_reason=fund_reason,
            ),
        )
    board_on = tc_on and tc["board"]
    add(
        "technicals-board",
        lambda: JobSpec(
            id="technicals-board",
            # Reads only the technicals store, the sector maps and the revisions table; writes
            # board/<session>.json.
            argv=(pythonw, "-m", "cherrypick.technicals", "board"),
            kind=KIND_DAILY,
            at_et=tc["board_at"],
            catchup_minutes=CATCHUP_MINUTES["technicals-board"],
            trading_days_only=False,
            enabled=board_on,
            enabled_reason=""
            if board_on
            else "disabled in config (technicals.board) or with technicals-land",
        ),
    )
    adjust_on = tc_on and tc["adjust_check"]
    add(
        "technicals-adjust-check",
        lambda: JobSpec(
            id="technicals-adjust-check",
            # A package command: our adjusted closes against the Yahoo file the evening fetch wrote,
            # after the landing added the same session. Exits 1 on an unexplained step (a split,
            # spin-off or dividend one side lacks), which the watchdog reports as a failed job.
            argv=(pythonw, "-m", "cherrypick.technicals", "check-adjust"),
            kind=KIND_DAILY,
            at_et=tc["adjust_check_at"],
            catchup_minutes=CATCHUP_MINUTES["technicals-adjust-check"],
            trading_days_only=True,
            enabled=adjust_on,
            enabled_reason=""
            if adjust_on
            else "disabled in config (technicals.adjust_check) or with technicals-land",
        ),
    )
    landed_on = tc_on and tc["index_bars"]
    add(
        "technicals-land-check",
        lambda: JobSpec(
            id="technicals-land-check",
            # A package command, local data only: exits 65 when a cash index's newest bar is behind the
            # store's. Off with the index fetch, when nothing would bring the index up to date.
            argv=(pythonw, "-m", "cherrypick.technicals", "check-landed"),
            kind=KIND_DAILY,
            at_et=tc["land_at"],
            catchup_minutes=CATCHUP_MINUTES["technicals-land-check"],
            trading_days_only=False,
            enabled=landed_on,
            enabled_reason=""
            if landed_on
            else "disabled in config (technicals.index_bars) or with technicals-land",
        ),
    )
    add(
        "sources-inventory",
        lambda: JobSpec(
            id="sources-inventory",
            # The source registry (`cherrypick.core.sources`): each store's span per symbol, read-only,
            # into state/sources_inventory.json, which the console and the builder answer coverage
            # from. Dolt only where something here reads it; a store not on this machine is `absent`,
            # never a failure. Exits 1 only when a store that is here could not be read. A job of its
            # own, not a pipeline step, so it runs on a machine with every data job off: 09:00, after
            # the morning landings and the evening's fetches, before the open.
            argv=(pythonw, "-m", "cherrypick.core.sources", "inventory")
            + (() if cfgmod.dolt_read(cfg) else ("--no-dolt",)),
            kind=KIND_DAILY,
            at_et="09:00",
            catchup_minutes=CATCHUP_MINUTES["sources-inventory"],
            trading_days_only=False,
            enabled=True,
            enabled_reason="",
        ),
    )
    add(
        "symbol-events",
        lambda: JobSpec(
            id="symbol-events",
            # Each stored symbol's earnings (the local Dolt calendar) and ex-dividend dates (the
            # technicals store), with the ranges each is complete for, into
            # market-files/calendar/symbol_events.json (`cherrypick.core.symbolevents`), which the
            # automations' event labels read. Local stores only; without Dolt, earnings stay uncovered
            # and read as unknown. Before the inventory, after the morning landings.
            argv=(pythonw, "-m", "cherrypick.core.symbolevents", "write", "--all")
            + (() if cfgmod.dolt_read(cfg) else ("--no-dolt",)),
            kind=KIND_DAILY,
            at_et="08:50",
            catchup_minutes=CATCHUP_MINUTES["symbol-events"],
            trading_days_only=False,
            enabled=True,
            enabled_reason="",
        ),
    )
    add("excursions-meic", lambda: _excursions_meic_job(cfg, pythonw))
    add("attribution-meic", lambda: _attribution_meic_job(cfg, pythonw))
    yahoo_adj_on = tc["enabled"] and tc["adjust_check"]
    add(
        "technicals-yahoo-adjusted",
        lambda: JobSpec(
            id="technicals-yahoo-adjusted",
            # A script, not package code: it reads Yahoo's public chart endpoint (no credential, one
            # request per name, paced) for a year of adjusted closes the morning check compares.
            argv=(pythonw, _suite_script(launcher, "fetch_yahoo_adjusted.py")),
            kind=KIND_DAILY,
            at_et=tc["yahoo_adjusted_at"],
            catchup_minutes=CATCHUP_MINUTES["technicals-yahoo-adjusted"],
            trading_days_only=True,
            enabled=yahoo_adj_on,
            enabled_reason="" if yahoo_adj_on else "disabled in config (technicals.adjust_check)",
        ),
    )
    ssw_on = tc_on and tc["stage_watchlists"]
    add(
        "technicals-stage-watchlists",
        lambda: JobSpec(
            id="technicals-stage-watchlists",
            # A script, not package code: it writes the broker's `cherrypick ...` watchlists (never
            # an order) with the shared credential, and only lists it made. --built-today: a morning
            # whose stage-lists build failed writes nothing.
            argv=(
                pythonw,
                _suite_script(launcher, "sync_stage_watchlists.py"),
                "--apply",
                "--built-today",
            ),
            kind=KIND_DAILY,
            at_et=tc["stage_watchlists_at"],
            catchup_minutes=CATCHUP_MINUTES["technicals-stage-watchlists"],
            trading_days_only=True,
            enabled=ssw_on,
            enabled_reason=""
            if ssw_on
            else (
                "disabled in config (technicals.stage_watchlists)"
                if tc_on
                else "disabled with technicals-land (it reads what the landing writes)"
            ),
        ),
    )
    div_on = tc["enabled"] and tc["dividends"]
    add(
        "technicals-dividends",
        lambda: JobSpec(
            id="technicals-dividends",
            # A script, not package code: it reads the broker (tastytrade's dividend history) with the
            # shared credential, read-only, one symbol a second. technicals stays network-free and
            # reads the file this writes.
            argv=(pythonw, _suite_script(launcher, "fetch_dividends.py")),
            kind=KIND_DAILY,
            at_et=tc["dividends_at"],
            catchup_minutes=CATCHUP_MINUTES["technicals-dividends"],
            trading_days_only=False,
            enabled=div_on,
            enabled_reason="" if div_on else "disabled in config (technicals.dividends)",
        ),
    )
    ixb_on = tc["enabled"] and tc["index_bars"]
    add(
        "technicals-index-bars",
        lambda: JobSpec(
            id="technicals-index-bars",
            # A script, not package code: it reads the broker (DXLink daily candles for the cash
            # indexes Dolt does not carry, SPX) with the shared credential, read-only. technicals
            # reads the file it writes.
            argv=(pythonw, _suite_script(launcher, "fetch_index_bars.py")),
            kind=KIND_DAILY,
            at_et=tc["index_bars_at"],
            catchup_minutes=CATCHUP_MINUTES["technicals-index-bars"],
            trading_days_only=False,
            enabled=ixb_on,
            enabled_reason="" if ixb_on else "disabled in config (technicals.index_bars)",
        ),
    )
    vcb_on = tc_free and tc["vol_curve_bars"]
    add(
        "vol-curve-bars",
        lambda: JobSpec(
            id="vol-curve-bars",
            # A script, not package code: it reads the broker (DXLink 5m and 1h candles of the VIX
            # term structure and SPX) with the shared credential, read-only. After the indexes'
            # final prints at 16:15, so the day's last bar is finished. No Dolt, so it follows the
            # block's switch, not the Dolt capability.
            argv=(pythonw, _suite_script(launcher, "fetch_vol_curve_bars.py")),
            kind=KIND_DAILY,
            at_et=tc["vol_curve_bars_at"],
            catchup_minutes=CATCHUP_MINUTES["vol-curve-bars"],
            trading_days_only=True,
            enabled=vcb_on,
            enabled_reason="" if vcb_on else "disabled in config (technicals.vol_curve_bars)",
        ),
    )
    pfb_on = tc_free and tc["profile_bars"]
    add(
        "profile-bars",
        lambda: JobSpec(
            id="profile-bars",
            # A script, not package code: it reads the broker (DXLink 1-minute candles of SPX, SPY,
            # NDX, QQQ and the futures map's /ES and /NQ) with the shared credential, read-only. After
            # the futures' 17:00 close, so the day's last bar is finished. No Dolt, so it follows the
            # block's switch, not the Dolt capability.
            argv=(pythonw, _suite_script(launcher, "fetch_profile_bars.py")),
            kind=KIND_DAILY,
            at_et=tc["profile_bars_at"],
            catchup_minutes=CATCHUP_MINUTES["profile-bars"],
            trading_days_only=True,
            enabled=pfb_on,
            enabled_reason="" if pfb_on else "disabled in config (technicals.profile_bars)",
        ),
    )
    gdb_on = tc_free and tc["gold_bars"]
    add(
        "gold-bars",
        lambda: JobSpec(
            id="gold-bars",
            # A script, not package code: it reads the broker (DXLink 1-hour and daily candles of the
            # futures map's /GC, the continuous /GC:XCEC and GLD) with the shared credential,
            # read-only. After GLD's extended hours end at 20:00, so the day's last hourly bar is
            # finished. No Dolt, so it follows the block's switch, not the Dolt capability.
            argv=(pythonw, _suite_script(launcher, "fetch_gold_bars.py")),
            kind=KIND_DAILY,
            at_et=tc["gold_bars_at"],
            catchup_minutes=CATCHUP_MINUTES["gold-bars"],
            trading_days_only=True,
            enabled=gdb_on,
            enabled_reason="" if gdb_on else "disabled in config (technicals.gold_bars)",
        ),
    )
    ivr_on = tc_free and tc["iv_rank"]
    add(
        "technicals-iv-rank",
        lambda: JobSpec(
            id="technicals-iv-rank",
            # A script, not package code: it reads the broker (tastytrade's market metrics) with the
            # shared credential, read-only, 50 symbols a request. technicals reads the file it writes.
            argv=(pythonw, _suite_script(launcher, "fetch_iv_rank.py")),
            kind=KIND_DAILY,
            at_et=tc["iv_rank_at"],
            catchup_minutes=CATCHUP_MINUTES["technicals-iv-rank"],
            trading_days_only=True,
            enabled=ivr_on,
            enabled_reason="" if ivr_on else "disabled in config (technicals.iv_rank)",
        ),
    )
    # The block's own switch, not `enabled`: this fetch reads no Dolt, so a machine without the clones
    # still records the dollar volume the security list and the liquidity verdict rank by.
    dv_on = tc["switch"] and tc["dollar_volume"]
    add(
        "technicals-dollar-volume",
        lambda: JobSpec(
            id="technicals-dollar-volume",
            # A script, not package code: the broker's daily candles with the shared credential,
            # read-only, 100 names a subscription. technicals reads the file it writes.
            argv=(pythonw, _suite_script(launcher, "fetch_dollar_volume.py")),
            kind=KIND_DAILY,
            at_et=tc["dollar_volume_at"],
            catchup_minutes=CATCHUP_MINUTES["technicals-dollar-volume"],
            trading_days_only=True,
            enabled=dv_on,
            enabled_reason="" if dv_on else "disabled in config (technicals, or technicals.dollar_volume)",
        ),
    )
    times_on = tc["enabled"] and tc["earnings_times"]
    add(
        "technicals-earnings-times",
        lambda: JobSpec(
            id="technicals-earnings-times",
            # A script, not package code: it reads Nasdaq's public earnings calendar (no credential,
            # one request per date, paced) for the earnings calendar's time of day.
            argv=(pythonw, _suite_script(launcher, "fetch_earnings_times.py")),
            kind=KIND_DAILY,
            at_et=tc["earnings_times_at"],
            catchup_minutes=CATCHUP_MINUTES["technicals-earnings-times"],
            trading_days_only=True,
            enabled=times_on,
            enabled_reason="" if times_on else "disabled in config (technicals.earnings_times)",
        ),
    )
    sectors_on = tc["enabled"] and tc["sectors"]
    add(
        "technicals-sectors",
        lambda: JobSpec(
            id="technicals-sectors",
            # A script, not package code: it reads Yahoo's public search (no credential, one request
            # per name, paced) for the sector and industry of the calendar names and universe
            # candidates: the suite's sector source since 2026-10-27, ahead of the vendor's frozen map.
            argv=(pythonw, _suite_script(launcher, "fetch_sectors.py")),
            kind=KIND_DAILY,
            at_et=tc["sectors_at"],
            catchup_minutes=CATCHUP_MINUTES["technicals-sectors"],
            trading_days_only=True,
            enabled=sectors_on,
            enabled_reason="" if sectors_on else "disabled in config (technicals.sectors)",
        ),
    )
    revisions_on = tc["enabled"] and tc["revisions"]
    add(
        "technicals-revisions",
        lambda: JobSpec(
            id="technicals-revisions",
            # A script, not package code: it reads Yahoo's per-firm analyst history (no credential,
            # one request per name, paced) into the append-only table `revisions.py` reads.
            argv=(pythonw, _suite_script(launcher, "fetch_analyst_revisions.py")),
            kind=KIND_DAILY,
            at_et=tc["revisions_at"],
            catchup_minutes=CATCHUP_MINUTES["technicals-revisions"],
            trading_days_only=True,
            enabled=revisions_on,
            enabled_reason="" if revisions_on else "disabled in config (technicals.revisions)",
        ),
    )
    add(
        "technicals-securities",
        lambda: JobSpec(
            id="technicals-securities",
            # A package command: the public security list from local files (Nasdaq Trader's directory
            # and OCC's volume, both landed by market-files; dollar volume from the candle file), and
            # the pointer naming which list -- it or the vendor's -- the evening's readers use. Runs
            # whatever the vendor switch says: the public list is the fallback while the vendor is on.
            argv=(pythonw, "-m", "cherrypick.technicals", "securities"),
            kind=KIND_DAILY,
            at_et=tc["securities_at"],
            catchup_minutes=CATCHUP_MINUTES["technicals-securities"],
            trading_days_only=True,
            enabled=tc_free,
            enabled_reason="" if tc_free else "disabled in config (technicals)",
        ),
    )
    # Our own income lists read the afternoon chains, so they run where those do (`market_report.income`)
    # and need only the block's own switch -- no Dolt.
    il_on = tc_free and cfgmod.market_report_settings(cfg)["income"]
    add(
        "technicals-income-lists",
        lambda: JobSpec(
            id="technicals-income-lists",
            # A package command: the short-put and covered-call lists from the newest income chains
            # (`incomelists.py`), local files only. The Screeners page's own lists read what it writes.
            argv=(pythonw, "-m", "cherrypick.technicals", "income-lists"),
            kind=KIND_DAILY,
            at_et=tc["income_lists_at"],
            catchup_minutes=CATCHUP_MINUTES["technicals-income-lists"],
            trading_days_only=True,
            enabled=il_on,
            enabled_reason=""
            if il_on
            else "disabled in config (technicals, or market_report.income, which writes its input)",
        ),
    )
    # Manage's exit plan for every trade in those lists, made again when a list is. No broker read, so it
    # follows the lists' switch and not manage's.
    add(
        "manage-exit-plans",
        lambda: JobSpec(
            id="manage-exit-plans",
            argv=_run_py(pythonw, launcher, "exit-plans"),
            kind=KIND_INTERVAL,
            interval_seconds=300,
            window_start=tc["income_lists_at"],
            # Before the evening window the upgrade waits for (`upgrade.quiet_window`).
            window_end="18:55",
            trading_days_only=True,
            keep_stdout=True,
            enabled=il_on,
            enabled_reason="" if il_on else "disabled in config (with technicals-income-lists)",
        ),
    )
    add(
        "technicals-liquidity",
        lambda: JobSpec(
            id="technicals-liquidity",
            # A package command: judges every stored and listed screener name liquid or not from
            # local data (the IV-rank file and the candle file's dollar volume) and writes the
            # verdicts the broker-spending scripts skip by and the listed views hide by.
            argv=(pythonw, "-m", "cherrypick.technicals", "liquidity"),
            kind=KIND_DAILY,
            at_et=tc["liquidity_at"],
            catchup_minutes=CATCHUP_MINUTES["technicals-liquidity"],
            trading_days_only=True,
            enabled=tc_free,
            enabled_reason="" if tc_free else "disabled in config (technicals)",
        ),
    )
    add(
        "technicals-earnings-calendar",
        lambda: JobSpec(
            id="technicals-earnings-calendar",
            # A package command: every announcement in the next 30 days, joined from local data
            # and the local Dolt (earnings-screener-plan (archived)), for the console's earnings tab.
            # The second time is the late pass, which catches a security list saved after the first.
            argv=(pythonw, "-m", "cherrypick.technicals", "earnings-calendar"),
            kind=KIND_DAILY,
            **_slots(
                (tc["earnings_calendar_at"], CATCHUP_MINUTES["technicals-earnings-calendar"]),
                (tc["earnings_calendar_late_at"], CATCHUP_MINUTES["technicals-earnings-calendar-late"]),
            ),
            trading_days_only=True,
            enabled=tc_on,
            enabled_reason="" if tc_on else "disabled in config (technicals), or no dolt sql-server to read",
        ),
    )
    history_on = tc_on and tc["earnings_history"]
    add(
        "technicals-earnings-history",
        lambda: JobSpec(
            id="technicals-earnings-history",
            # A script, not package code: Yahoo's earnings dates fill the reports Dolt's calendar
            # lacks (no credential, one request per name, paced); prices and straddles are the local
            # Dolt's. One file per calendar name for the console's earnings rows; prunes the rest.
            argv=(pythonw, _suite_script(launcher, "fetch_earnings_history.py")),
            kind=KIND_DAILY,
            at_et=tc["earnings_history_at"],
            catchup_minutes=CATCHUP_MINUTES["technicals-earnings-history"],
            trading_days_only=True,
            enabled=history_on,
            enabled_reason=""
            if history_on
            else "disabled in config (technicals, or technicals.earnings_history), or no dolt sql-server",
        ),
    )
    # Its only input is the vendor's saved lists and the evening chain recorded around them, both of
    # which stop with the collector, so it follows the collector too: off, there is never a new
    # session to score (none since 2026-10-23), and nothing reads what it writes.
    scr_on = tc_on and cfgmod.market_report_settings(cfg)["collector"]
    add(
        "technicals-screeners",
        lambda: JobSpec(
            id="technicals-screeners",
            # A package command: scores the income screens' expiry and strike rules against every
            # saved list that has its broker chain, from local files alone. In the morning, after
            # the previous evening's late greeks run; a session already scored is left alone.
            argv=(pythonw, "-m", "cherrypick.technicals", "score-screeners"),
            kind=KIND_DAILY,
            at_et=tc["screeners_at"],
            catchup_minutes=CATCHUP_MINUTES["technicals-screeners"],
            trading_days_only=True,
            enabled=scr_on,
            enabled_reason=tc_off_why or ("" if scr_on else "disabled in config (market_report.collector)"),
        ),
    )
    skate_on = tc_on and tc["history"] and tc["skate"]
    add(
        "technicals-skate",
        lambda: JobSpec(
            id="technicals-skate",
            # A package command: the skate screen's range bands for every options-tradable name and
            # weekly expiry to 63 days, with how often each band has held since 2015, from the
            # history store and local files alone. The 11:30 / 14:30 measure run quotes its strikes.
            argv=(pythonw, "-m", "cherrypick.technicals", "skate"),
            kind=KIND_DAILY,
            at_et=tc["skate_at"],
            catchup_minutes=CATCHUP_MINUTES["technicals-skate"],
            trading_days_only=True,
            enabled=skate_on,
            enabled_reason=""
            if skate_on
            else "disabled in config (technicals.skate or technicals.history), or with technicals-land",
        ),
    )
    mv = cfgmod.morning_settings(cfg)
    files_on = mv["enabled"] and mv["files"]
    add(
        "market-files",
        lambda: JobSpec(
            id="market-files",
            # A script, not a package: overview is network-free, so the files it reads are
            # fetched out here and a failed fetch leaves yesterday's files, never a broken one.
            # Two times: the evening fetch, and the next morning's retry before the pack builds.
            argv=(pythonw, _market_files_script(launcher), "fetch"),
            kind=KIND_DAILY,
            **_slots(
                (mv["files_at"], CATCHUP_MINUTES["market-files"]),
                (mv["files_retry_at"], CATCHUP_MINUTES["market-files-retry"]),
            ),
            trading_days_only=True,
            enabled=files_on,
            enabled_reason="" if files_on else "disabled in config (morning.files)",
        ),
    )
    hl_on = mv["enabled"] and mv["headlines"]
    add(
        "fetch-headlines",
        lambda: JobSpec(
            id="fetch-headlines",
            # A script: it reads public RSS feeds (titles and links only); the narrative reads its file.
            argv=(pythonw, _suite_script(launcher, "fetch_headlines.py")),
            kind=KIND_DAILY,
            at_et=mv["headlines_at"],
            catchup_minutes=CATCHUP_MINUTES["fetch-headlines"],
            trading_days_only=True,
            enabled=hl_on,
            enabled_reason="" if hl_on else "disabled in config (morning.headlines)",
        ),
    )
    em_on = mv["enabled"] and mv["earnings_moves"]
    add(
        "earnings-moves",
        lambda: JobSpec(
            id="earnings-moves",
            # A script: it prices straddles through the broker (read-only); the pack reads its file.
            argv=(pythonw, _suite_script(launcher, "fetch_earnings_moves.py")),
            kind=KIND_DAILY,
            at_et=mv["earnings_moves_at"],
            catchup_minutes=CATCHUP_MINUTES["earnings-moves"],
            trading_days_only=True,
            enabled=em_on,
            enabled_reason="" if em_on else "disabled in config (morning.earnings_moves)",
        ),
    )
    mg = cfgmod.manage_settings(cfg)
    add(
        "manage-eval",
        lambda: JobSpec(
            id="manage-eval",
            argv=_run_py(pythonw, launcher, "manage"),
            kind=KIND_DAILY,
            # `manage.at` and each `manage.also_at` time are slots of this one job; the first keeps the
            # full-run catch-up and the further ones the refresh's.
            **_slots(
                (mg["at"], CATCHUP_MINUTES["manage-eval"]),
                *((at, CATCHUP_MINUTES["manage-eval-also"]) for at in mg["also_at"]),
            ),
            trading_days_only=True,
            enabled=mg["enabled"],
            enabled_reason="" if mg["enabled"] else "disabled in config (manage)",
        ),
    )
    # --- manage-eval-sunday: the same run once a week after the futures open. A job of its own,
    # since its day gate differs from the trading-day one (`manage.sunday_at`, null for off).
    sunday_on = mg["enabled"] and mg["sunday_at"] is not None
    add(
        "manage-eval-sunday",
        lambda: JobSpec(
            id="manage-eval-sunday",
            argv=_run_py(pythonw, launcher, "manage"),
            kind=KIND_DAILY,
            at_et=mg["sunday_at"] or "18:15",
            catchup_minutes=CATCHUP_MINUTES["manage-eval-sunday"],
            weekdays=(6,),
            enabled=sunday_on,
            enabled_reason=""
            if sunday_on
            else ("disabled in config (manage)" if not mg["enabled"] else "manage.sunday_at is null"),
        ),
    )
    # --- manage-time-spreads: the time-spread scanner. Read-only REST
    # (the script refuses outside regular hours), then one full manage snapshot so the portfolio page
    # sizes the rows. No tested edge: the rows say so.
    ts = mg["time_spreads"]
    add(
        "manage-time-spreads",
        lambda: JobSpec(
            id="manage-time-spreads",
            argv=_run_py(pythonw, launcher, "time-spreads"),
            kind=KIND_DAILY,
            at_et=ts["at"],
            catchup_minutes=CATCHUP_MINUTES["manage-time-spreads"],
            trading_days_only=True,
            enabled=ts["enabled"],
            enabled_reason="" if ts["enabled"] else "disabled in config (manage, or manage.time_spreads)",
        ),
    )
    # --- manage-marks: between the full runs, the day's snapshot moved to the stream cache's quotes
    # (packages/manage `remark`). No broker call; stands down until the day's first snapshot is stored.
    mk = mg["marks"]
    add(
        "manage-marks",
        lambda: JobSpec(
            id="manage-marks",
            argv=_run_py(pythonw, launcher, "manage-marks"),
            kind=KIND_INTERVAL,
            interval_seconds=mk["interval_seconds"],
            window_start=mk["start"],
            window_end=mk["end"],
            trading_days_only=True,
            enabled=mk["enabled"],
            enabled_reason="" if mk["enabled"] else "disabled in config (manage, or manage.marks)",
        ),
    )
    add(
        "morning-factpack",
        lambda: JobSpec(
            id="morning-factpack",
            argv=_run_py(pythonw, launcher, "morning"),
            kind=KIND_DAILY,
            at_et=mv["factpack_at"],
            catchup_minutes=CATCHUP_MINUTES["morning-factpack"],
            # A daily job fires every calendar day; without this a Saturday pass writes a pack for
            # a session that never happened -- same weekend lesson as the review jobs.
            trading_days_only=True,
            enabled=mv["enabled"],
            enabled_reason="" if mv["enabled"] else "disabled in config (morning)",
        ),
    )
    add(
        "morning-narrative",
        lambda: JobSpec(
            id="morning-narrative",
            # scripts\, not a package -- same fence as review-narrative: nothing a loop can import
            # is allowed to reach an AI call. This one additionally does web lookups for the macro
            # calendar, which is one more reason it can only ever be a spawned script.
            argv=(pythonw, _morning_narrative_script(launcher)),
            kind=KIND_DAILY,
            at_et=mv["narrative_at"],
            catchup_minutes=CATCHUP_MINUTES["morning-narrative"],
            trading_days_only=True,
            enabled=mv["enabled"] and mv["narrative"],
            enabled_reason=(
                "" if (mv["enabled"] and mv["narrative"]) else "disabled in config (morning.narrative)"
            ),
            tags=("ai",),
        ),
    )
    auto = cfgmod.enabled_modules(cfg).get("automations")
    add(
        "automations-events",
        lambda: JobSpec(
            id="automations-events",
            # The CPI and Sentiment dates the arms' event rules read, folded from the calendar files
            # market-files fetched (`data/public/item75/events.json`). Sentiment's coverage ends on the
            # build day, so without a daily run every later session reads it as unknown. Local files
            # only, though `needs_network` still holds it for DNS as it does any scripts/ file. After
            # the 07:45 market-files retry, before any entry window.
            argv=(
                pythonw,
                os.path.join(
                    os.path.dirname(os.path.dirname(os.path.abspath(launcher))),
                    "backtest",
                    "scripts",
                    "event_history_item75.py",
                ),
            ),
            kind=KIND_DAILY,
            at_et="08:40",
            catchup_minutes=CATCHUP_MINUTES["automations-events"],
            trading_days_only=False,
            enabled=auto is not None,
            enabled_reason="" if auto is not None else "automations module disabled",
        ),
    )
    add(
        "automations-replay",
        lambda: JobSpec(
            id="automations-replay",
            # The module's own read-only command (#1202): the session's recorded decision ticks run
            # again through the backtest's decision path, on the snapshots paper kept. Exit 1 when a
            # decision or a fill differs, which the watchdog reports as a failed job; the differences
            # are its stdout. After the close and the paper loop's settlement.
            argv=(pythonw, "-m", "cherrypick.automations.cli", "replay-day"),
            cwd=str(cfgmod.module_root(auto, "automations")) if auto else None,
            kind=KIND_DAILY,
            at_et="17:30",
            catchup_minutes=CATCHUP_MINUTES["automations-replay"],
            trading_days_only=True,
            enabled=auto is not None,
            enabled_reason="" if auto is not None else "automations module disabled",
        ),
    )
    add(
        "pmcc-earnings-refresh",
        lambda: JobSpec(
            id="pmcc-earnings-refresh",
            # A script, not package code: it reads the local Dolt calendar, which nothing on a pmcc
            # loop path may. It rewrites pmcc's declared `earnings` block (the `earnings_span`
            # refusal, 2026-10-06) through the config editor. 06:00, after the 05:30 Dolt pull and
            # before the open. A pmcc config declaring no calendar makes it a no-op.
            argv=(pythonw, _pmcc_earnings_script(launcher)),
            kind=KIND_DAILY,
            at_et="06:00",
            catchup_minutes=CATCHUP_MINUTES["pmcc-earnings-refresh"],
            trading_days_only=False,
            enabled="pmcc" in cfgmod.enabled_modules(cfg),
            enabled_reason="" if "pmcc" in cfgmod.enabled_modules(cfg) else "pmcc module disabled",
        ),
    )
    add(
        "earnings-dolt-pull",
        lambda: JobSpec(
            id="earnings-dolt-pull",
            # A script, not package code: it reaches DoltHub, and nothing on a decision path may.
            # This is the job whose ABSENCE stopped earnings paper trading for eleven sessions in
            # August 2026 -- the sql-server job kept the server alive while the DATA silently aged
            # out of its forward calendar. Not trading-days-only: pulling on a weekend is free and
            # means Monday opens with a current calendar.
            #
            # 05:30, an hour AHEAD of earnings' own 06:30 pre-market forward scan, and the ordering
            # is the whole point rather than a preference. The scan reads this data to decide which
            # names are even eligible that night, so a pull that lands after it means the scan walked
            # yesterday's calendar -- the exact staleness this job exists to prevent, just one day
            # smaller. Landed at 06:30 on 2026-08-24 and moved 2026-08-25: same minute as the scan,
            # so it also had the two contending for Dolt while the clones were being rewritten.
            argv=(pythonw, _dolt_data_script(launcher)),
            kind=KIND_DAILY,
            at_et="05:30",
            catchup_minutes=CATCHUP_MINUTES["earnings-dolt-pull"],
            trading_days_only=False,
            # Whenever anything reads the clones (`config.dolt_read`): earnings, or technicals with
            # earnings off.
            enabled=cfgmod.dolt_read(cfg),
            enabled_reason=(
                ""
                if cfgmod.dolt_read(cfg)
                else "neither earnings nor technicals reads Dolt here, or Dolt not set up (capabilities.dolt)"
            ),
        ),
    )
    mr = cfgmod.market_report_settings(cfg)
    if mr["collector"]:
        mr_reason = ""
    elif mr["collector_switch"]:
        mr_reason = "market_report.collector is on, but " + ", ".join(mr["collector_missing"]) + " not set"
    else:
        mr_reason = "disabled in config (market_report.collector)"
    for job_id, at, sub in (
        # A local check ~20 min before the morning fetch: the browser starts under the service and
        # the session is still signed in -- warned in time for a person to sign in (`smoke`, never
        # a site visit).
        ("report-browser-check", _minutes_before(mr["edition_at"], 20), "smoke"),
        ("report-edition", mr["edition_at"], "edition"),
        ("report-edition-retry", mr["edition_retry_at"], "edition"),
        ("report-charts", mr["charts_at"], "charts"),
    ):
        add(
            job_id,
            lambda job_id=job_id, at=at, sub=sub: JobSpec(
                id=job_id,
                # A script, not a package: it signs in to a third-party site. It paces itself (one
                # session, 20-60 s between pages, a 24-hour cooldown after any 429/403) and stops at
                # a challenge rather than retrying, so this schedule is the only thing that repeats it.
                argv=(pythonw, _vendor_collector_script(launcher), sub),
                kind=KIND_DAILY,
                at_et=at,
                catchup_minutes=CATCHUP_MINUTES[job_id],
                trading_days_only=True,
                enabled=mr["collector"],
                enabled_reason=mr_reason,
            ),
        )
    from . import powerwatch as _powerwatch

    pw = _powerwatch.settings(cfg)
    add(
        "power-watch",
        lambda: JobSpec(
            id="power-watch",
            # Offline and local: Windows' power status and one state file. Every day -- a laptop runs
            # down on a Saturday too -- every minute around the session and every 5 off it; the script
            # keeps the 15-minute repeat, so this interval only bounds how late the first alert can be
            # (2026-10-08 outage).
            argv=_run_py(pythonw, launcher, "power-watch"),
            kind=KIND_INTERVAL,
            interval_seconds=60,
            **_quiet("power-watch"),
            enabled=bool(pw["enabled"]),
            enabled_reason="" if pw["enabled"] else "disabled in config (power_watch.enabled)",
        ),
    )
    from . import brokerstatus as _brokerstatus

    bs = _brokerstatus.settings(cfg)
    add(
        "broker-status",
        lambda: JobSpec(
            id="broker-status",
            # Its own job because the watchdog tick stays off the network. Reads local files, and
            # a configured broker's public status page only while they suggest an outage. Every day:
            # tastytrade's maintenance starts on Sundays.
            argv=_run_py(pythonw, launcher, "broker-status"),
            kind=KIND_INTERVAL,
            interval_seconds=60,
            **_quiet("broker-status"),
            enabled=bool(bs["enabled"]),
            enabled_reason="" if bs["enabled"] else "disabled in config (broker_status.enabled)",
        ),
    )
    from . import livepositions as _livepositions

    lp = _livepositions.settings(cfg)
    add(
        "live-positions",
        lambda: JobSpec(
            id="live-positions",
            # Read-only broker positions vs the live ledgers (safeguard 2(c), 2026-10-08). Asks the
            # broker only while a live module is armed or holds a ledger leg; the watchdog reads the
            # verdict it leaves behind.
            argv=_run_py(pythonw, launcher, "live-positions"),
            kind=KIND_INTERVAL,
            interval_seconds=int(lp["interval_seconds"]),
            window_start=lp["start"],
            window_end=lp["end"],
            trading_days_only=True,
            enabled=bool(lp["enabled"]),
            enabled_reason="" if lp["enabled"] else "disabled in config (live_positions.enabled)",
        ),
    )
    # The account's order events (2026-11-02, core.live.account_alerts): one read-only service for the
    # designated account, up through every trading session whether or not anything is armed -- the
    # per-module daemons it replaced ran only while armed, so a resting stop that filled after the
    # disarm, or a manual order, was heard by nobody.
    aa = account_alerts_settings(cfg)
    add(
        "account-alerts",
        lambda: JobSpec(
            id="account-alerts",
            argv=(
                pythonw,
                "-m",
                "cherrypick.core.live.account_alerts",
                "--keyring-service",
                str(aa["keyring_service"]),
            ),
            kind=KIND_RESIDENT,
            # Resident jobs are re-evaluated on the ~1s loop; this is the silence budget, not a cadence.
            interval_seconds=aa["silence_seconds"],
            window_start=aa["start"],
            window_end=aa["end"],
            trading_days_only=True,
            silence_file=str(cfgmod.resident_heartbeat_path("account-alerts")),
            silence_seconds=aa["silence_seconds"],
            enabled=aa["enabled"],
            enabled_reason=aa["reason"],
            tags=("live",),
        ),
    )
    # One more service per extra broker login (`broker.logins`): the same read-only listener on that
    # login's own store and its own inbox, so a fill there is heard too (manage's fill refresh, the
    # notices). It watches one account: `alerts_account` (a last 4), else the login's only account.
    # Off for a login with `alerts: false`, and with the whole block off.
    block_on = bool((cfg.get("account_alerts") or {}).get("enabled", True))
    for login in cfgmod.broker_logins(cfg)[1:]:
        entry = next(
            (
                e
                for e in ((cfg.get("broker") or {}).get("logins") or [])
                if isinstance(e, dict) and e.get("name") == login["name"]
            ),
            {},
        )
        on = block_on and bool(entry.get("alerts", True))
        job_id = f"account-alerts.{login['name']}"
        argv = (pythonw, "-m", "cherrypick.core.live.account_alerts", "--login", login["name"])
        if entry.get("alerts_account"):
            argv += ("--account", str(entry["alerts_account"])[-4:])
        add(
            job_id,
            lambda job_id=job_id, argv=argv, on=on, name=login["name"]: JobSpec(
                id=job_id,
                argv=argv,
                kind=KIND_RESIDENT,
                interval_seconds=aa["silence_seconds"],
                window_start=aa["start"],
                window_end=aa["end"],
                trading_days_only=True,
                silence_file=str(cfgmod.resident_heartbeat_path(job_id)),
                silence_seconds=aa["silence_seconds"],
                enabled=on,
                enabled_reason=""
                if on
                else (
                    "disabled in config (account_alerts.enabled)"
                    if not block_on
                    else f"disabled in config (broker.logins[{name}].alerts)"
                ),
                tags=("live",),
            ),
        )
    add("live-fill-alerts", lambda: live_fill_alerts_job(cfg, pythonw, launcher))
    los = cfg.get("live_settle_overdue") or {}
    add(
        "settle-overdue-live",
        lambda: JobSpec(
            id="settle-overdue-live",
            # Catch-up settlement of a past live session left open (item 4, 2026-10-08): official
            # close only. Hourly, every day -- the ledgers are read locally and the network is asked
            # only when a session is overdue, so a quiet hour costs two SQLite queries.
            argv=_run_py(pythonw, launcher, "settle-overdue-live"),
            kind=KIND_INTERVAL,
            interval_seconds=int(los.get("interval_seconds", 3600)),
            enabled=bool(los.get("enabled", True)),
            enabled_reason=""
            if los.get("enabled", True)
            else "disabled in config (live_settle_overdue.enabled)",
        ),
    )
    add(
        "report-session-alert",
        lambda: JobSpec(
            id="report-session-alert",
            # Offline: reads the collector's own state file and, while an expired session has a
            # fetch waiting, repeats the warning once an hour (the script keeps the hour, so this
            # interval only bounds how late a reminder can be). Every day, not trading days only:
            # an outage that starts Friday evening is still one on Saturday.
            argv=(pythonw, _vendor_collector_script(launcher), "session-alert"),
            kind=KIND_INTERVAL,
            interval_seconds=600,
            enabled=mr["collector"],
            enabled_reason=mr_reason,
        ),
    )
    sg_reason = "" if mr["screener_greeks"] else "disabled in config (market_report.screener_greeks)"
    # The two runs over the vendor's list rows follow the collector too: with it off no list is ever
    # saved, and the late slot would fail every night (subscription ended 2026-10-24). The other
    # fetch_screener_greeks modes read our own lists and stay on the screener_greeks switch alone.
    rows_on = mr["screener_greeks"] and mr["collector"]
    rows_reason = sg_reason or ("" if rows_on else "disabled in config (market_report.collector)")
    add(
        "report-screener-greeks",
        lambda: JobSpec(
            id="report-screener-greeks",
            # A script, not a package: it reads the broker (chain listings and one DXLink session
            # for the options around each screener row). Read-only and paced; a day without saved
            # lists exits quietly, so it is harmless on a night the chart capture failed.
            argv=(pythonw, _suite_script(launcher, "fetch_screener_greeks.py")),
            kind=KIND_DAILY,
            at_et=mr["screener_greeks_at"],
            catchup_minutes=CATCHUP_MINUTES["report-screener-greeks"],
            trading_days_only=True,
            enabled=rows_on,
            enabled_reason=rows_reason,
        ),
    )
    add(
        "report-screener-greeks-late",
        lambda: JobSpec(
            id="report-screener-greeks-late",
            # A capture can land hours late (2026-10-15: 22:46 ET). This records today's lists if they
            # came after the evening slot, does nothing if that slot already did, and exits 1 if they
            # never came -- the failed-job check then says so, instead of the session going missing.
            argv=(pythonw, _suite_script(launcher, "fetch_screener_greeks.py"), "--final"),
            kind=KIND_DAILY,
            at_et=mr["screener_greeks_late_at"],
            catchup_minutes=CATCHUP_MINUTES["report-screener-greeks-late"],
            trading_days_only=True,
            enabled=rows_on,
            enabled_reason=rows_reason,
        ),
    )
    add(
        "report-earnings-strikes",
        lambda: JobSpec(
            id="report-earnings-strikes",
            # The earnings calendar's suggested spreads on listed strikes: the chain listing of each
            # strong read reporting within the week, after the 19:10 calendar build. Listings only, no
            # quotes; read-only, a second a name. Without it the tab can show only target prices.
            argv=(pythonw, _suite_script(launcher, "fetch_screener_greeks.py"), "strikes"),
            kind=KIND_DAILY,
            at_et=mr["earnings_strikes_at"],
            catchup_minutes=CATCHUP_MINUTES["report-earnings-strikes"],
            trading_days_only=True,
            enabled=mr["screener_greeks"],
            enabled_reason=sg_reason,
        ),
    )
    add(
        "report-screener-measure",
        lambda: JobSpec(
            id="report-screener-measure",
            # The earnings calendar's suggested spreads and their forward-record marks, quoted in
            # regular hours, and -- only while the collector is on (the script's own check) -- the
            # vendor's listed names' ATM monthly spreads. Read-only REST quotes; the script refuses
            # outside its window, so a late catch-up cannot record an after-hours book. Run at each
            # of `market_report.screener_measure_at` (the first two).
            argv=(pythonw, _suite_script(launcher, "fetch_screener_greeks.py"), "measure"),
            kind=KIND_DAILY,
            **_slots(
                *(
                    (at, CATCHUP_MINUTES[f"report-screener-measure-{i}"])
                    for i, at in enumerate(mr["screener_measure_at"][:2], 1)
                )
            ),
            trading_days_only=True,
            enabled=mr["screener_greeks"],
            enabled_reason=sg_reason,
        ),
    )
    add(
        "report-income-chains",
        lambda: JobSpec(
            id="report-income-chains",
            # Our own income candidates (portfolio-guidance-plan (archived), piece 4): every
            # tradable name's
            # cycle-monthly chain, out of the money both sides, quoted in regular hours for manage to
            # size against the account, and the Screeners page's own short-put and covered-call lists.
            # Needs no vendor list; its own switch (`market_report.income`, on). Read-only REST; the
            # script refuses outside the measuring window. After the 14:30 measure, whose chain
            # listings it reuses when that runs.
            argv=(pythonw, _suite_script(launcher, "fetch_screener_greeks.py"), "income"),
            kind=KIND_DAILY,
            at_et=mr["income_chains_at"],
            catchup_minutes=CATCHUP_MINUTES["report-income-chains"],
            trading_days_only=True,
            enabled=mr["income"],
            enabled_reason="" if mr["income"] else "disabled in config (market_report.income)",
            keep_stdout=True,  # it reports a failure on stdout
        ),
    )

    def income_refresh() -> JobSpec:
        times = income_refresh_times(mr)
        if not mr["income"]:
            reason = "disabled in config (market_report.income)"
        else:
            reason = "" if times else "no time a refresh can run at (market_report.income_refresh_at)"
        return JobSpec(
            id="report-income-refresh",
            # The income lists read and built again through the day, for the Screeners page alone: its
            # own files, which manage, the history and the recorded lists never read. Read-only REST.
            argv=_run_py(pythonw, launcher, "income-refresh"),
            kind=KIND_DAILY,
            # Off, it still needs a time to be a job at all.
            **_slots(*((at, CATCHUP_MINUTES["report-income-refresh"]) for at in times or ("10:45",))),
            trading_days_only=True,
            enabled=bool(times),
            enabled_reason=reason,
            tags=("network",),
        )

    add("report-income-refresh", income_refresh)
    skate_q_on = mr["screener_greeks"] and skate_on
    add(
        "report-skate-quotes",
        lambda: JobSpec(
            id="report-skate-quotes",
            # The skate screen's strikes: the morning's bands snapped to listed
            # strikes, quoted in regular hours and scored -- every name-side on its cycle monthly,
            # every weekly for the widest history-minus-implied gaps. Read-only REST; the script
            # refuses outside the measuring window. Run at each of `market_report.skate_quotes_at`.
            argv=(pythonw, _suite_script(launcher, "fetch_screener_greeks.py"), "skate"),
            kind=KIND_DAILY,
            **_slots(
                *(
                    (at, CATCHUP_MINUTES[f"report-skate-quotes-{i}"])
                    for i, at in enumerate(mr["skate_quotes_at"][:2], 1)
                )
            ),
            trading_days_only=True,
            enabled=skate_q_on,
            enabled_reason=""
            if skate_q_on
            else "disabled in config (market_report.screener_greeks, or technicals-skate is off)",
        ),
    )
    uv_reason = "" if mr["universe"] else "disabled in config (market_report.universe)"

    def uv_measure() -> dict[str, Any]:
        pairs = enumerate(mr["universe_measure_at"][:2], 1)
        return _slots(*((at, CATCHUP_MINUTES[f"universe-measure-{i}"]) for i, at in pairs))

    def uv_daily() -> dict[str, Any]:
        return {"at_et": mr["universe_daily_at"], "catchup_minutes": CATCHUP_MINUTES["universe-daily"]}

    for job_id, sub, when in (
        ("universe-measure", "measure", uv_measure),
        ("universe-daily", "daily", uv_daily),
    ):
        add(
            job_id,
            lambda job_id=job_id, sub=sub, when=when: JobSpec(
                id=job_id,
                # A script, not a package: it reads the broker (REST snapshots, never the streamer,
                # whose budget cannot carry several hundred names) and the tastylive follow feed.
                # Read-only; it paces itself and refuses to measure outside regular hours. The
                # measurement runs at each of `market_report.universe_measure_at` (the first two).
                argv=(pythonw, _universe_script(launcher), sub),
                kind=KIND_DAILY,
                **when(),
                trading_days_only=True,
                enabled=mr["universe"],
                enabled_reason=uv_reason,
            ),
        )
    # External reports (docs/guide/external-reports.md): one daily job per `external_reports` entry,
    # `run.py external-run <id>`, which starts the person's own script (always under the suite home)
    # and judges and posts what it wrote. A refused entry is listed off with its reason.
    for position, entry in enumerate(extrep.entries(cfg), 1):
        rid = entry["id"]
        if not isinstance(rid, str) or not extrep.ID_PATTERN.match(rid):
            errors[f"external-entry-{position}"] = f"external_reports entry {position}: {entry['problem']}"
            continue
        on = entry["enabled"] and entry["problem"] is None
        reason = entry["problem"] or "disabled in config (external_reports entry enabled: false)"
        add(
            f"{extrep.JOB_PREFIX}{rid}",
            lambda rid=rid, entry=entry, on=on, reason=reason: JobSpec(
                id=f"{extrep.JOB_PREFIX}{rid}",
                argv=(pythonw, launcher, "external-run", rid),
                tags=("network",),
                kind=KIND_DAILY,
                at_et=entry["at_et"] or "00:00",
                catchup_minutes=extrep.CATCHUP_MINUTES,
                retries=entry["retries"],
                retry_delay_seconds=int(entry["retry_delay_minutes"] * 60),
                trading_days_only=entry["trading_days_only"],
                enabled=on,
                enabled_reason="" if on else reason,
            ),
        )
    wl_on = mr["universe"] and mr["universe_watchlist"]
    add(
        "universe-watchlist",
        lambda: JobSpec(
            id="universe-watchlist",
            # The suite's one scheduled write to the broker account: the universe mirrored to a
            # private watchlist, never an order. Its own switch on top of `universe`; the script
            # only replaces the list it created and refuses to empty or halve it in one sync.
            argv=(pythonw, _universe_script(launcher), "watchlist", "--apply"),
            kind=KIND_DAILY,
            at_et=mr["universe_watchlist_at"],
            catchup_minutes=CATCHUP_MINUTES["universe-watchlist"],
            trading_days_only=True,
            enabled=wl_on,
            enabled_reason="" if wl_on else "disabled in config (market_report.universe_watchlist)",
        ),
    )
    add(
        "futures-contracts",
        lambda: JobSpec(
            id="futures-contracts",
            # A script, not a package: resolving a futures contract needs the broker's instruments
            # endpoint, and the regime recorder that consumes this map is deliberately
            # credential-free and network-free. Same fence as the narratives -- a spawned process
            # whose failure costs a refresh and nothing else.
            argv=(pythonw, _futures_contracts_script(launcher)),
            kind=KIND_DAILY,
            at_et="08:45",
            catchup_minutes=CATCHUP_MINUTES["futures-contracts"],
            trading_days_only=True,
            enabled=True,
        ),
    )
    add(
        "guard-mutants",
        lambda: JobSpec(
            id="guard-mutants",
            # Before the bell: re-runs each guard's test under a mutant that breaks it, so a guard
            # that can no longer fail is a WARNING before anything trades, not a surprise after.
            # `--if-changed` makes a quiet morning a no-op -- a guard only stops failing when code
            # changes, and CI checks every push -- while an uncommitted edit on this machine is
            # still re-checked. Tests and in-memory patches only; no ledger, no broker.
            argv=(pythonw, _suite_script(launcher, "guard_mutants.py"), "--if-changed"),
            kind=KIND_DAILY,
            at_et="08:50",
            catchup_minutes=CATCHUP_MINUTES["guard-mutants"],
            trading_days_only=True,
            enabled=True,
        ),
    )
    rs = cfgmod.reconcile_schedule_settings(cfg)
    add(
        "reconcile",
        lambda: JobSpec(
            id="reconcile",
            argv=_run_py(pythonw, launcher, "reconcile", "--scheduled"),
            tags=("network",),  # reads the broker accounts
            kind=KIND_DAILY,
            at_et=rs["at"],
            catchup_minutes=CATCHUP_MINUTES["reconcile"],
            enabled=rs["enabled"],
            enabled_reason="" if rs["enabled"] else "disabled in config (reconcile.schedule)",
        ),
    )
    cbk = cfgmod.config_backup_settings(cfg)
    add(
        "config-backup",
        lambda: JobSpec(
            id="config-backup",
            # Local git plus an optional push to the person's own remote (orchestrator.config_backup):
            # commits whatever the home repo's allow-list tracks. A pass with nothing changed is a no-op.
            argv=_run_py(pythonw, launcher, "config-backup"),
            kind=KIND_INTERVAL,
            interval_seconds=cbk["interval_minutes"] * 60,
            enabled=cbk["enabled"],
            enabled_reason="" if cbk["enabled"] else "disabled in config (config_backup.enabled)",
        ),
    )

    bk = cfgmod.backup_settings(cfg)
    add(
        "suite-backup",
        lambda: JobSpec(
            id="suite-backup",
            # Local files only (orchestrator.backup): one verified zip of the suite's own data a night.
            argv=_run_py(pythonw, launcher, "backup"),
            kind=KIND_DAILY,
            at_et=bk["at"],
            catchup_minutes=CATCHUP_MINUTES["suite-backup"],
            trading_days_only=False,
            enabled=bk["enabled"],
            enabled_reason="" if bk["enabled"] else "disabled in config (backup.enabled)",
        ),
    )
    la = cfgmod.archive_settings(cfg)
    add(
        "log-archive",
        lambda: JobSpec(
            id="log-archive",
            argv=_run_py(pythonw, launcher, "archive"),
            kind=KIND_MONTHLY,
            at_et=la["at"],
            day_of_month=la["day"],
            catchup_minutes=CATCHUP_MINUTES["log-archive"],
            enabled=la["enabled"],
            enabled_reason="" if la["enabled"] else "disabled in config (log_archive)",
        ),
    )

    fr = cfgmod.research_queue_settings(cfg)["forward_retests"]
    add(
        "research-retests",
        lambda: JobSpec(
            id="research-retests",
            argv=_run_py(pythonw, launcher, "retests", "--forward", "--apply"),
            kind=KIND_MONTHLY,
            at_et=fr["at"],
            day_of_month=fr["day"],
            catchup_minutes=CATCHUP_MINUTES["research-retests"],
            trading_days_only=False,
            enabled=fr["enabled"],
            enabled_reason="" if fr["enabled"] else "disabled in config (research_queue.forward_retests)",
        ),
    )

    # A retired feature's jobs are left out while they are off, so the registry shows what the
    # supervisor drives rather than every switch ever thrown; the switch still brings them back.
    if not include_retired:
        jobs = [j for j in jobs if j.enabled or j.id not in RETIRED_WHEN_OFF]
    if pipelines:
        jobs = fold_pipelines(jobs, pythonw, launcher)
    return jobs, errors


def _add_self_healing_jobs(add, name, mcfg, paper, tick, pythonw, root) -> None:
    """Jobs for a self-healing (continuous-tick) module. Cadence >= 60s stays spawn-per-tick — each
    run a short-lived process that reliably completes (MEIC's fragile-daemon lesson). A sub-minute
    cadence instead runs the module's own resident `--interval N` mode IN-SESSION (restart-on-death
    + silence supervision replaces per-tick crash isolation), with a 60s `--once` spawn job outside
    the session so settlement, retries, and the idle heartbeat keep the exact shape they have today.
    """
    interval = int(paper.get("tick_interval_seconds", 120))

    if interval >= 60:
        # Trading days only, unless the module says otherwise (2026-10-12). Every spawn-per-tick paper
        # module (meic, pmcc, curve, contango, weeklyput, bwb, earnings) ticked every minute through weekends
        # and holidays, and none of them has ever written a ledger row on a non-trading day: their
        # timestamped rows from 2026-09 on show none, and their logs for the weekend of 10-10/10-11
        # show nothing but meic's "outside trading window - skipping". Gating them is therefore not
        # measurement-affecting. Overnight on a TRADING day is different and stays ungated: curve
        # records its daily regime row around 00:40 ET, bwb writes add-on misses and settlements after
        # the close, pmcc refreshes its stream window in the evening, and earnings ticks pre-open.
        add(
            f"{name}-paper",
            lambda: JobSpec(
                id=f"{name}-paper",
                argv=(pythonw, *tick),
                kind=KIND_INTERVAL,
                cwd=root,
                interval_seconds=interval,
                trading_days_only=not paper.get("tick_on_non_trading_days", False),
            ),
        )
        return

    resident_argv = [a for a in tick if a != "--once"] + ["--interval", str(interval)]
    add(
        f"{name}-paper",
        lambda: JobSpec(
            id=f"{name}-paper",
            argv=(pythonw, *resident_argv),
            kind=KIND_RESIDENT,
            cwd=root,
            interval_seconds=interval,
            # In-session only: the module's own --interval loop is RTH-scoped.
            window_start=paper.get("resident_start", "09:30"),
            window_end=paper.get("resident_end", "16:00"),
            trading_days_only=True,
            # Silence is measured against the loop's own HEARTBEAT, never its log. This used to point
            # at the log file on the assumption -- stated here as fact, enforced nowhere -- that
            # "every in-session iteration writes at least one log line per symbol". Flies and MEIC
            # happened to satisfy it; calendars does not, because a week holding no position has
            # nothing to say, and it was killed and restarted every two minutes for four days as a
            # result (107 times on 2026-08-17 alone). A log is a side effect of having something to
            # report, so supervising on it makes verbosity a reliability dependency and makes a quiet
            # healthy loop look exactly like a wedged one.
            #
            # The contract is now the one the console already had: the loop touches this file at the
            # top of every tick. A module that does NOT publish one degrades safely rather than
            # loudly -- `_resident_silent` returns False for a file that does not exist, so it simply
            # is not silence-supervised, and the watchdog reports the gap instead of the supervisor
            # killing a healthy process over it.
            # Keyed on the MODULE name, not the job id: the module writes this file and knows only
            # its own package name (`core.home.heartbeat_path("calendars")`).
            silence_file=str(cfgmod.resident_heartbeat_path(name)),
            silence_seconds=int(paper.get("silence_seconds", 120)),
        ),
    )
    add(
        f"{name}-paper-offsession",
        lambda: JobSpec(
            id=f"{name}-paper-offsession",
            argv=(pythonw, *tick),
            kind=KIND_INTERVAL,
            cwd=root,
            interval_seconds=60,
            window_start=paper.get("resident_start", "09:30"),
            window_end=paper.get("resident_end", "16:00"),
            window_invert=True,
        ),
    )


__all__ = [
    "JobSpec",
    "KIND_INTERVAL",
    "KIND_DAILY",
    "KIND_MONTHLY",
    "KIND_RESIDENT",
    "CATCHUP_MINUTES",
    "derive_jobs",
    "should_start",
    "resident_should_run",
    "in_window",
    "arm_record_valid",
    "replace",
]

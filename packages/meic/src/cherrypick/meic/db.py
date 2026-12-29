"""SQLite CLI helper for MEICAgent. All commands print JSON to stdout."""

import argparse
import contextlib
import json
import os
import sqlite3
import sys
from datetime import datetime

# Make `import paths` resolve when this file is imported (not run as the __main__ script, which
# gets its own directory on sys.path automatically) -- mirrors credentials.py's self-insert.
sys.path.insert(0, os.path.dirname(__file__))

from cherrypick.core import db as _db
from cherrypick.core import profiles as _profiles

# One ET for the suite — see cherrypick.core.clock.
from cherrypick.core.clock import ET as _ET  # noqa: E402

from cherrypick.meic import paths as _paths


def _now_et():
    return datetime.now(_ET)


def _today_et():
    return _now_et().strftime("%Y-%m-%d")


_DEFAULT_DB_PATH = str(_paths.live_db_path())  # ~/.cherrypick/data/meic/meic_trades.db (or MEIC_DATA_DIR)
# MEIC_DB_PATH lets the paper-trading engine (src/paper.py) and its skills point every
# db.py subcommand at paper_trades.db instead, without duplicating this module.
_DB_PATH = os.environ.get("MEIC_DB_PATH") or _DEFAULT_DB_PATH


#: Every connection's pragmas. `scratch_writes()` swaps them while a replay writes its scratch ledger.
_LEDGER_PRAGMAS = ("journal_mode=WAL", "foreign_keys=ON")
#: A scratch ledger is rebuilt from scratch if a run dies, so it skips the fsync on every commit and
#: the WAL checkpoint on every close, which were ~3/4 of a replayed tick's time. Never for a real one.
_SCRATCH_PRAGMAS = ("journal_mode=MEMORY", "synchronous=OFF", "foreign_keys=ON")
_PRAGMAS = _LEDGER_PRAGMAS


#: While `scratch_writes()` is on, one connection per ledger, kept open across calls. A replayed
#: session made ~17,000 calls, each opening and closing its own connection: about 6 ms each on the
#: suite's host, 15% of the session (profiled 2026-11-06). None outside the block.
_KEPT: dict[str, sqlite3.Connection] | None = None


class _Kept:
    """A kept-open connection as a handler sees it. `close()` discards anything left uncommitted, as
    closing a connection would, and leaves it open for the next call; the block's end closes it."""

    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn

    def close(self) -> None:
        if self._conn.in_transaction:
            self._conn.rollback()

    def __enter__(self):
        self._conn.__enter__()
        return self

    def __exit__(self, *exc):
        return self._conn.__exit__(*exc)

    def __getattr__(self, name):
        return getattr(self._conn, name)


@contextlib.contextmanager
def scratch_writes():
    """Open every connection inside the block with the scratch pragmas (the quote-history replay's
    throwaway ledger), one per ledger kept open until the block ends. In-process only, and
    restored on exit."""
    global _PRAGMAS, _KEPT
    prev, _PRAGMAS = _PRAGMAS, _SCRATCH_PRAGMAS
    prev_kept, _KEPT = _KEPT, {}
    try:
        yield
    finally:
        for conn in _KEPT.values():
            if conn.in_transaction:
                conn.rollback()
            conn.close()
        _PRAGMAS, _KEPT = prev, prev_kept


def tune_scratch(conn):
    """Give a connection opened outside `_connect` (paper.py's best-effort writers) the scratch
    pragmas while `scratch_writes()` is on; nothing otherwise. Returns `conn`."""
    if _PRAGMAS is _SCRATCH_PRAGMAS:
        for pragma in _SCRATCH_PRAGMAS[:2]:
            conn.execute(f"PRAGMA {pragma}")
    return conn


def _connect():
    # cherrypick.core.db handles mkdir + row_factory=Row + pragmas. MEIC's additive/index/drop
    # migrations in cmd_init_db stay module-local (they're not the plain additive-only form).
    if _KEPT is not None:  # inside scratch_writes(): the ledger's one kept-open connection
        conn = _KEPT.get(_DB_PATH)
        if conn is None:
            conn = _KEPT[_DB_PATH] = _db.connect(_DB_PATH, pragmas=_PRAGMAS)
        return _Kept(conn)
    return _db.connect(_DB_PATH, pragmas=_PRAGMAS)


def _out(data):
    print(json.dumps(data, default=str))


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

_DDL = """
CREATE TABLE IF NOT EXISTS ic_trades (
    id                        INTEGER PRIMARY KEY AUTOINCREMENT,
    trade_date                TEXT NOT NULL,
    entry_time                TEXT,
    expiration                TEXT,
    symbol                    TEXT NOT NULL,
    put_strike                REAL,
    call_strike               REAL,
    wing_width                REAL,
    put_symbol                TEXT,
    call_symbol               TEXT,
    long_put_symbol           TEXT,
    long_call_symbol          TEXT,
    put_credit                REAL,
    call_credit               REAL,
    net_credit                REAL,
    quantity                  INTEGER DEFAULT 1,
    put_delta_at_entry        REAL,
    call_delta_at_entry       REAL,
    long_put_delta_at_entry   REAL,
    long_call_delta_at_entry  REAL,
    underlying_price_entry    REAL,
    iv_rank_at_entry          REAL,
    iv_pct_at_entry           REAL,
    session_quality           TEXT,
    -- GEX regime as it stood when this entry was accepted. Recorded because the GEX gates are the
    -- one regime input whose effect could not be evaluated after the fact: `gex_positive` decides
    -- entries today, and the two opt-in variants (regime_gex_require_positive,
    -- regime_gex_min_flip_distance_pct) cannot be back-tested at all without knowing what GEX was
    -- at the moment of each fill. gamma_flip + spot are stored as a pair so flip DISTANCE is
    -- reconstructable, which is what the magnitude variant actually gates on.
    gex_net_at_entry          REAL,
    gex_positive_at_entry     INTEGER,
    gamma_flip_at_entry       REAL,
    gex_spot_at_entry         REAL,
    gex_net_vol_at_entry      REAL,
    pin_risk_applied          INTEGER,
    -- Stop-rule instrumentation. The per-side stop is the single largest loss mechanism in the paper
    -- book, and none of it was measurable after the fact: no per-leg intraday marks are stored, so an
    -- alternative threshold cannot be replayed from history.
    --   *_max_cost      the highest cost-to-close observed on that side while it was open, so "would
    --                   a wider/tighter trigger have fired?" is answerable without the full path.
    --   *_settle_value  what the side would have been worth held to settlement, recorded for stopped
    --                   sides too. `settle_value < stop_cost` == the stop paid more than holding.
    --   settle_underlying  the price those settle values were computed against.
    put_max_cost              REAL,
    call_max_cost             REAL,
    put_settle_value          REAL,
    call_settle_value         REAL,
    settle_underlying         REAL,
    --   unmarked_iterations  loop iterations this trade could not be marked (missing or crossed
    --                        leg quotes). last_unmarked_at is when that last happened. A stalled
    --                        streamer and a quiet market must not look identical in this table.
    --                        NOTE this DDL is split on semicolons - none may appear in comments.
    unmarked_iterations       INTEGER DEFAULT 0,
    last_unmarked_at          TEXT,
    --   stop_quote_ref  the last priced tick's leg spreads and time (JSON), the reference a
    --                   blown-out quote is measured against. stop_skips counts the ticks a side's
    --                   stop was held on a blown-out quote, last_stop_skip_at the latest.
    stop_quote_ref            TEXT,
    stop_skips                INTEGER DEFAULT 0,
    last_stop_skip_at         TEXT,
    --   slippage_dollars  cumulative modeled slippage conceded on this trade's fills (entry +
    --                     each priced exit). Slippage is linear in slippage_frac_of_spread, so
    --                     net P&L at a stressed 2x fraction = net - slippage_dollars exactly.
    slippage_dollars          REAL DEFAULT 0,
    iv_skew_signal            TEXT,
    price_action_signal       TEXT,
    ai_entry_reasoning        TEXT,
    ic_order_id                  TEXT UNIQUE NOT NULL,
    put_spread_entry_order_id    TEXT,
    call_spread_entry_order_id   TEXT,
    put_stop_order_id            TEXT,
    call_stop_order_id           TEXT,
    stop_trigger_original     REAL,
    stop_limit_original       REAL,
    stop_trigger_current      REAL,
    stop_limit_current        REAL,
    stop_adjustment_count     INTEGER DEFAULT 0,
    stop_adjustment_history   TEXT DEFAULT '[]',
    status                    TEXT DEFAULT 'pending',
    exit_time                 TEXT,
    exit_price                REAL,
    exit_reason               TEXT,
    exit_analysis             TEXT,
    put_stop_cost             REAL,
    call_stop_cost            REAL,
    pnl                       REAL,
    fees                      REAL,
    dollar_multiplier         REAL DEFAULT 100,
    fill_confirmed_at         TEXT,
    arm                       TEXT,
    execution_mode            TEXT,
    iv_rank_source            TEXT,
    created_at                TEXT NOT NULL,
    updated_at                TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ic_trades_date_status ON ic_trades(trade_date, status);
CREATE INDEX IF NOT EXISTS idx_ic_trades_symbol_status ON ic_trades(symbol, status);

CREATE TABLE IF NOT EXISTS ic_spread_legs (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    ic_order_id       TEXT NOT NULL REFERENCES ic_trades(ic_order_id),
    side              TEXT NOT NULL CHECK (side IN ('put', 'call')),
    status            TEXT NOT NULL DEFAULT 'open',
    exit_time         TEXT,
    exit_reason       TEXT,
    exit_price        REAL,
    pnl               REAL,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    UNIQUE(ic_order_id, side)
);

CREATE TABLE IF NOT EXISTS daily_summary (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    summary_date        TEXT UNIQUE NOT NULL,
    symbol              TEXT,
    total_entries       INTEGER DEFAULT 0,
    entries_filled      INTEGER DEFAULT 0,
    entries_stopped     INTEGER DEFAULT 0,
    entries_expired     INTEGER DEFAULT 0,
    entries_cancelled   INTEGER DEFAULT 0,
    gross_credit        REAL DEFAULT 0,
    gross_pnl           REAL DEFAULT 0,
    fees                REAL DEFAULT 0,
    net_pnl             REAL DEFAULT 0,
    closing_nlv         REAL,
    session_init_at     TEXT,
    win_count           INTEGER DEFAULT 0,
    win_rate_pct        REAL,
    avg_iv_rank         REAL,
    sessions_entered    TEXT DEFAULT '[]',
    ai_day_summary      TEXT,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS loop_log (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    loop_time        TEXT NOT NULL,
    loop_date        TEXT NOT NULL,
    symbol           TEXT,
    action           TEXT,
    reasoning        TEXT,
    open_trades_n    INTEGER DEFAULT 0,
    today_count      INTEGER DEFAULT 0,
    today_pnl        REAL DEFAULT 0,
    iv_rank          REAL,
    underlying_price REAL,
    session_quality  TEXT,
    mcp_errors       TEXT DEFAULT '[]',
    duration_ms      INTEGER,
    created_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS market_context (
    context_date  TEXT PRIMARY KEY,
    vix           REAL,
    vix1d         REAL,
    vix1d_ratio   REAL,
    symbols_json  TEXT DEFAULT '{}',
    updated_at    TEXT NOT NULL
);

-- One row per (iteration x symbol): the regime this tick was in, recorded whether or not anything
-- was entered. ic_trades' regime columns are all conditioned on having entered, so the entry gates
-- censor that distribution before it reaches the ledger -- 'which regime does this arm win in' can
-- only be asked over ticks that already passed every gate, and the refused ticks leave no trace of
-- what they refused. This is the uncensored denominator, and it makes the gates themselves
-- measurable. Deliberately carries only regime.MARKET_DIMENSIONS (see that split's comment): the
-- two structure dimensions have no structure to describe on a refused tick.
--
-- entries_n / blocked_n are the per-symbol arm outcomes for this tick, so the common question
-- ('what regime were we in when we refused') is one query rather than a join against loop_log's
-- free-text reasoning. Not a decision input -- nothing in the loop ever reads this table.
CREATE TABLE IF NOT EXISTS iteration_regime (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    loop_date            TEXT NOT NULL,
    loop_time            TEXT NOT NULL,
    symbol               TEXT NOT NULL,
    underlying_price     REAL,
    entries_n            INTEGER DEFAULT 0,
    blocked_n            INTEGER DEFAULT 0,
    vol_implied_bucket   TEXT,
    vol_implied_value    REAL,
    vol_event_bucket     TEXT,
    vol_event_value      REAL,
    vol_realized_bucket  TEXT,
    vol_realized_value   REAL,
    vol_intraday_bucket  TEXT,
    vol_intraday_value   REAL,
    gex_bucket           TEXT,
    gex_value            REAL,
    gex_positive         INTEGER,
    trend_bucket         TEXT,
    trend_value          REAL,
    created_at           TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_iteration_regime_date ON iteration_regime (loop_date, symbol);

-- One row per EVALUATED ENTRY OPPORTUNITY per (iteration x profile x symbol): what was proposed
-- and what happened to it.
--
-- Added 2026-08-11, when each profile became an independent portfolio with unbounded capital. Every
-- arm now sees the same market with the same money, so the ONLY thing that differentiates them is
-- which entries the rules let through -- which makes the refusals the primary measurement rather
-- than a diagnostic. Before this, MEIC's refusal reasons reached only the free-text
-- `loop_log.reasoning` blob, which has to be regex-scraped and cannot be aggregated at all;
-- `iteration_regime` counts blocked entries but not WHY any one of them was blocked.
--
-- Uncollapsed, one row per evaluation. `seconds_until_cadence_clear` falls by one tick every
-- iteration, so any run-collapsing scheme would degenerate to one row per tick anyway.
--
-- `outcome` is the taxonomy the read side buckets on. `no_fill` is deliberately its own value:
-- under a fill-based cadence clock an entry that cleared every gate and simply did not fill neither
-- consumed the profile's slot nor was refused by a rule, and folding it into a gate outcome would
-- make the gates look stricter than they are.
CREATE TABLE IF NOT EXISTS entry_attempts (
    id                          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts                          TEXT NOT NULL,
    trade_date                  TEXT NOT NULL,
    arm                         TEXT NOT NULL,
    symbol                      TEXT NOT NULL,
    expiration                  TEXT,
    outcome                     TEXT NOT NULL,  -- filled | cadence_blocked | sign_rule_blocked
                                                --   | gate_blocked | window_blocked | no_candidate
                                                --   | no_fill
    block_detail                TEXT,           -- the evaluate_entry reason, e.g. 'regime_gex_negative'
    proposed_legs               TEXT,           -- JSON [{strike, right, sign}] of the chosen candidate
    put_strike                  REAL,
    call_strike                 REAL,
    wing_width                  REAL,
    blocking_strike             REAL,           -- populated for sign_rule_blocked
    seconds_until_cadence_clear REAL,           -- populated for cadence_blocked
    underlying_price            REAL,
    iv_rank                     REAL,
    iv_pct                      REAL,           -- broker IV percentile, beside iv_rank
    gex_net                     REAL,
    gex_positive                INTEGER,
    session_quality             TEXT,
    would_be_credit             REAL,
    ic_order_id                 TEXT            -- set on the filled path, linking attempt to result
);

-- Why two sessions cannot be pooled: a cadence change, an arm added mid-session, a gate whose
-- meaning moved. One row per break, written once and never again for the same change.
--
-- Added 2026-08-11. Flies has kept these as mode='cadence' rows in its decision journal since the
-- tick-cadence cutover, and MEIC had no equivalent -- so on the day this module gained a universal
-- entry cadence and two new arms, nothing in the ledger recorded that sessions either side of it are
-- not comparable. A break that lives only in a commit message is invisible to every read surface and
-- to whoever reads a per-arm ranking three weeks from now.
--
-- Deliberately its own table rather than a loop_log action: loop_log is per-iteration and rotates
-- with volume, while a measurement break is a permanent property of the ledger and must outlive any
-- retention policy applied to the iteration log.
CREATE TABLE IF NOT EXISTS measurement_breaks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    break_date  TEXT NOT NULL,
    scope       TEXT NOT NULL,   -- an arm/profile name, or '*' for the whole book
    kind        TEXT NOT NULL,   -- 'cadence' | 'arm_added' | 'gate_changed' | ...
    reason      TEXT NOT NULL,
    detail      TEXT,
    created_at  TEXT NOT NULL,
    UNIQUE (break_date, scope, kind)
);

CREATE INDEX IF NOT EXISTS idx_measurement_breaks_date ON measurement_breaks (break_date);

CREATE INDEX IF NOT EXISTS idx_entry_attempts_date ON entry_attempts (trade_date, arm);
CREATE INDEX IF NOT EXISTS idx_entry_attempts_outcome ON entry_attempts (trade_date, outcome);

"""


# Columns added to ic_trades after the first release. CREATE TABLE IF NOT EXISTS silently does
# nothing on an existing database, so a plain schema edit would leave older paper/live DBs missing
# these and every write against them would fail at runtime rather than at startup. A flat
# {column_name: sql_type} dict, mirroring packages/flies/src/cherrypick/flies/db.py's
# _ADDED_POSITION_COLUMNS — single source of truth for both _migrate below and
# stale_writer_columns' comparison against what regime.classify_regime actually writes.
_ADDED_TRADE_COLUMNS = {
    # The registry arm a LIVE entry ran (`live.arm`, e.g. pm-200), written when the row is drafted.
    # A live row's own `arm` is the constant 'live' (the account); before this column the strategy arm
    # was only recoverable through the filled entry attempt. NULL: live.arm unset, or a row from
    # before the column (`live_arm_backfill` fills those where a filled attempt names the arm).
    "live_arm": "TEXT",
    "long_put_delta_at_entry": "REAL",
    "long_call_delta_at_entry": "REAL",
    "iv_skew_signal": "TEXT",
    "price_action_signal": "TEXT",
    "put_spread_entry_order_id": "TEXT",
    "call_spread_entry_order_id": "TEXT",
    # Per-side close-order fill status, written by the LIVE loop (2026-09-17): 'pending' while a
    # close order is working, then 'filled' (the side's exit was applied at the actual price) or
    # the terminal state the broker reported ('cancelled' | 'rejected' | 'expired'), after which
    # the side is simply open again -- it was never recorded closed on submission.
    "put_stop_fill_status": "TEXT",
    "call_stop_fill_status": "TEXT",
    # The exit decision a LIVE close order was submitted for, as JSON, held until the broker
    # confirms the fill (2026-09-17). Exits are recorded on CONFIRMATION, not submission: the
    # decision is applied through the same `paper._apply_exit_decision` paper uses, with the actual
    # fill price in the modeled price's place, and only once the order filled. Cleared on apply.
    "pending_exit_json": "TEXT",
    # The IC's mid credit at LIVE submission (2026-09-18): the modeled credit plus the modeled
    # haircut, i.e. what the four legs were worth at mid when the limit was asked. Lets the fill
    # confirmation replace the row's modeled `slippage_dollars` with a MEASURED one (mid minus the
    # actual fill), so the column means the same thing on a live row as on a paper row: dollars
    # conceded to the spread on entry. Paper rows leave it NULL.
    "entry_mid_at_submit": "REAL",
    # Where a LIVE row's `put_credit`/`call_credit` came from once the entry filled (2026-10-12):
    # 'broker_legs' -- each side's own leg fills, as the broker reported them; 'proportional' -- the
    # whole-IC fill split in the ratio of the credits modelled at quote time (the fill carried no
    # usable per-leg prices). Before this the sides stayed at the quote-time model while
    # `net_credit` took the fill, so a live stop or expiry was charged against credits nobody
    # received. NULL on paper rows (modelled by definition) and on live rows from before.
    "side_credit_source": "TEXT",
    # Where a LIVE side's close price came from once its close filled (2026-10-12,
    # `live_loop.exit_fill_price`): 'broker_legs' -- the side's two leg fills as the broker reported
    # them; 'booked' -- the order's price as the status carried it (the limit asked). Before this
    # every live close was booked at its limit. NULL on paper rows and on sides never closed live.
    "put_exit_fill_source": "TEXT",
    "call_exit_fill_source": "TEXT",
    # Whose figure `fees` is, where it is neither this module's model nor the broker's own record:
    # 'modeled_alpaca' on a paper pair's closed row (`paper_pair.record_fees`). NULL everywhere else.
    "fees_source": "TEXT",
    # The stop-limit order resting at the broker for each side of a LIVE IC (2026-11-02,
    # `live_loop._tend_resting_stops`), and what the broker last said of it: 'working', 'filled',
    # 'cancelled', 'rejected', 'expired', or 'failed' (the placement itself failed). It protects the
    # side between ticks and through an outage of the loop; the loop's own stop runs as before and
    # cancels it before sending its own close. NULL on paper rows and with `live.resting_stop` off.
    "put_resting_stop_order_id": "TEXT",
    "call_resting_stop_order_id": "TEXT",
    "put_resting_stop_status": "TEXT",
    "call_resting_stop_status": "TEXT",
    "dollar_multiplier": "REAL DEFAULT 100",
    # `risk_profile` until 2026-09-24. Only ever ADDED to a ledger that has neither name -- one that
    # still says `risk_profile` is refused by `_refuse_pre_rename` before this list is read.
    "arm": "TEXT",
    "execution_mode": "TEXT",
    "iv_rank_source": "TEXT",
    # GEX regime at entry (see the CREATE above for why). Additive only — the orchestrator reads
    # this table through its `meic_ic` adapter, so columns may be appended but never renamed.
    "gex_net_at_entry": "REAL",
    "gex_positive_at_entry": "INTEGER",
    "gamma_flip_at_entry": "REAL",
    "gex_spot_at_entry": "REAL",
    "gex_net_vol_at_entry": "REAL",
    "pin_risk_applied": "INTEGER",
    # Stop-rule instrumentation (see the CREATE above). Additive only — the orchestrator reads
    # this table through its `meic_ic` adapter, so columns may be appended but never renamed.
    "put_max_cost": "REAL",
    "call_max_cost": "REAL",
    "put_settle_value": "REAL",
    "call_settle_value": "REAL",
    "settle_underlying": "REAL",
    # Feed-quality instrumentation: how many loop iterations this trade could not be
    # marked (missing/crossed leg quotes) and when that last happened. Distinguishes
    # a stalled streamer from a quiet market — the flies fly_snapshots lesson.
    "unmarked_iterations": "INTEGER DEFAULT 0",
    "last_unmarked_at": "TEXT",
    # A blown-out quote's reference and the stops it held (#2170): the last priced tick's leg
    # spreads and time, the count of held stops and when the last one was held.
    "stop_quote_ref": "TEXT",
    "stop_skips": "INTEGER DEFAULT 0",
    "last_stop_skip_at": "TEXT",
    # Cost-sensitivity instrumentation: cumulative modeled slippage dollars (entry +
    # priced exits). Linear in the slippage fraction, so stressed-2x net reads off it.
    "slippage_dollars": "REAL DEFAULT 0",
    # The part of `fees` that is the cash-settlement charge ($5 per ITM strike, `paper.expire_fees`),
    # recorded beside the total rather than taken out of it (2026-09-25) so the suite's trade tables
    # can show trading fees and settlement as separate columns. `fees` stays the TOTAL, so every
    # reader already summing it is unchanged. 0 on a row that closed without settling; NULL where it
    # is not known (a settlement with no recorded price, and rows from before it was written that
    # `scripts/archive/meic_backfill_settlement_fees.py` could not recover).
    "settlement_fees": "REAL",
    # Regime tags (regime.classify_regime, 'entry' phase — MEIC's ic_trades has no legging step,
    # so there is no separate 'completion' snapshot the way flies' fly_positions has one). Bucket
    # + the continuous float it was cut from, per dimension, so a threshold can be re-derived from
    # history instead of re-run. Additive only, same orchestrator constraint as everything above.
    "entry_vol_implied_bucket": "TEXT",
    "entry_vol_implied_value": "REAL",
    "entry_vol_event_bucket": "TEXT",
    "entry_vol_event_value": "REAL",
    "entry_vol_realized_bucket": "TEXT",
    "entry_vol_realized_value": "REAL",
    "entry_vol_intraday_bucket": "TEXT",
    "entry_vol_intraday_value": "REAL",
    "entry_gex_bucket": "TEXT",
    "entry_gex_value": "REAL",
    "entry_skew_bucket": "TEXT",
    "entry_skew_value": "REAL",
    "entry_center_offset_bucket": "TEXT",
    "entry_center_offset_value": "REAL",
    "entry_trend_bucket": "TEXT",
    "entry_trend_value": "REAL",
    # Float-only trade-economics covariates alongside the regime tags — not re-cuttable buckets,
    # see regime.py's module docstring for why these are kept separate from the 8 dimensions above.
    "credit_richness": "REAL",
    "put_credit_fraction": "REAL",
    "minutes_to_close": "INTEGER",
    # First-touch instrumentation: the earliest time and spot level at which the underlying
    # reached (crossed toward ITM) each short strike — write-once per side. Recorded, not acted
    # on, same convention as the settle_* counterfactual fields; what a strike-touch stop policy
    # (Phase 3) is computed from after the fact. See paper._first_touch_updates.
    "put_touch_time": "TEXT",
    "put_touch_spot": "REAL",
    "call_touch_time": "TEXT",
    "call_touch_spot": "REAL",
    # Maximum adverse excursion per side: the worst spot level reached against each short strike
    # and when, updated whenever it worsens (unlike first-touch above, which is write-once at the
    # crossing). First-touch answers exactly one stop policy — 'stop when spot touches the short'.
    # This answers ANY of them: with the worst level recorded, a stop at 0.5x / 1x / 2x the wing,
    # or at any distance from the strike, is derivable after the fact from a row that already
    # carries put_strike/call_strike/wing_width. The distance is deliberately NOT stored — it is
    # spot minus a strike already on the row, and storing a derived column is how two columns
    # start disagreeing.
    #
    # This is the one item here that cannot be backfilled: the shared stream cache keeps no quote
    # history and no spot history, so an excursion not recorded as it happened is gone. Recorded,
    # never acted on — same convention as the settle_* counterfactuals and first-touch.
    "put_mae_spot": "REAL",
    "put_mae_time": "TEXT",
    "call_mae_spot": "REAL",
    "call_mae_time": "TEXT",
    # Sampling era. 'book' for every row that predates the arms/uncapped-sampling cutover (the
    # profile-ladder era, where max_concurrent_ics and entry spacing bounded each portfolio);
    # 'sample' for every row after. The two eras differ in selection intensity by roughly an
    # order of magnitude, so pooling them in one aggregate reads as one book when it is really two
    # incomparable ones — analytics._period_clause defaults to the current era for exactly this
    # reason. Stamped 'book' on every pre-existing row the ONE time this column is added (see
    # _migrate below); the SQL default handles every row inserted after.
    "era": "TEXT DEFAULT 'sample'",
    # The advisor experiment a past `advised:` row was entered under (2026-09-16 to 2026-11-13).
    # History only: nothing writes it since the advisor's experiment loop was removed.
    "experiment_id": "TEXT",
    # Per-side wing widths (2026-10-20, `equalize_credit`): the put wing and the
    # call wing sized independently so the two side credits can be balanced -- delta still pins
    # the shorts, width tunes each side's credit. Equal to `wing_width` on every single-width
    # trade; NULL on every row written before the columns existed, which read `wing_width` as
    # always. `wing_width` keeps meaning the WIDER of the two (buying power's "widest single-side
    # loss", the credit floors). Additive only, same orchestrator constraint as everything above.
    "put_wing": "REAL",
    "call_wing": "REAL",
}


# entry_attempts columns added after the table first shipped. Additive only.
_ADDED_ATTEMPT_COLUMNS = {
    "iv_pct": "REAL",
}


class PreRenameLedger(RuntimeError):
    """This ledger still names its arm column `risk_profile`; the code names it `arm`."""


def _refuse_pre_rename(conn: sqlite3.Connection) -> None:
    """Refuse to touch the schema of a ledger whose arm column has not been renamed yet.

    The column was `risk_profile` until 2026-09-24. On a ledger that still says so, `_migrate` would
    find `arm` missing from `ic_trades` and ADD it -- leaving the table with both names, history in
    one and every new row in the other, and nothing raised. That is the half-migrated shape
    `core.db.rename_column` and the migration script both refuse, and the paper loop runs
    `init_db` every iteration, so it would be produced within seconds of a loop starting on new
    code against an old file.

    It refuses rather than renaming here on purpose: the rename is a reviewable step with its own
    backups (`scripts/arm_column_migrate.py --only risk_profile`), not a side effect of a loop
    starting.
    """
    for table in ("ic_trades", "entry_attempts"):
        cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        if "risk_profile" in cols and "arm" not in cols:
            raise PreRenameLedger(
                f"{table} still has `risk_profile`; run "
                "`python scripts/arm_column_migrate.py --only risk_profile --include-backups --apply` "
                "(loops stopped, ledgers backed up) before this code touches it"
            )


def _migrate(conn: sqlite3.Connection) -> list[str]:
    """Add any ic_trades columns missing from an older paper/live DB. Returns what it added (for
    tests and logs). Deliberately NOT cherrypick.core.db.apply_additive_migrations' plain
    additive-only form — cmd_init_db also drops a retired column (trend_signal), which that
    helper does not support."""
    _refuse_pre_rename(conn)
    added = []
    existing = {row[1] for row in conn.execute("PRAGMA table_info(ic_trades)")}
    for column, sql_type in _ADDED_TRADE_COLUMNS.items():
        if column not in existing:
            conn.execute(f"ALTER TABLE ic_trades ADD COLUMN {column} {sql_type}")
            added.append(f"ic_trades.{column}")
            if column == "era":
                # SQLite's ADD COLUMN ... DEFAULT 'sample' just stamped EVERY existing row
                # 'sample' as a side effect of the ALTER above — backwards, since every row
                # already in the table at this exact point predates this migration by
                # definition (the column did not exist for any of them to have written anything
                # else). Correct them the one time this branch runs; a later INSERT that omits
                # `era` keeps hitting the column's own default ('sample'), which is what a NEW
                # arms-era row actually is.
                conn.execute("UPDATE ic_trades SET era = 'book'")
    attempt_cols = {row[1] for row in conn.execute("PRAGMA table_info(entry_attempts)")}
    if attempt_cols:
        for column, sql_type in _ADDED_ATTEMPT_COLUMNS.items():
            if column not in attempt_cols:
                conn.execute(f"ALTER TABLE entry_attempts ADD COLUMN {column} {sql_type}")
                added.append(f"entry_attempts.{column}")
    if "ic_trades.entry_center_offset_value" in added:
        _backfill_center_offset(conn)
    if "ic_trades.credit_richness" in added:
        _backfill_credit_richness(conn)
    if added:
        conn.commit()
    return added


def _backfill_center_offset(conn: sqlite3.Connection) -> None:
    """Free history: entry_center_offset_{bucket,value} are derivable from columns every row
    already has (underlying_price_entry, put_strike, call_strike), so this backfills all 290+
    existing rows the one time the columns appear rather than waiting for new rows only. Goes
    through regime._classify_center_offset itself (not a duplicated SQL threshold) so the
    backfilled value can never drift from what a live entry would have tagged."""
    from cherrypick.meic import regime as _regime

    rows = conn.execute(
        "SELECT ic_order_id, underlying_price_entry, put_strike, call_strike FROM ic_trades "
        "WHERE put_strike IS NOT NULL AND call_strike IS NOT NULL AND underlying_price_entry IS NOT NULL"
    ).fetchall()
    for order_id, spot, put_strike, call_strike in rows:
        bucket, value = _regime._classify_center_offset(
            {"underlying_price": spot}, {}, put_strike, call_strike
        )
        conn.execute(
            "UPDATE ic_trades SET entry_center_offset_bucket = ?, entry_center_offset_value = ? "
            "WHERE ic_order_id = ?",
            (bucket, value, order_id),
        )


def _backfill_credit_richness(conn: sqlite3.Connection) -> None:
    """Free history: credit_richness (net_credit / wing_width) is derivable from columns every
    row already has. Goes through regime.credit_richness itself so the backfilled value can
    never drift from what a live entry would compute."""
    from cherrypick.meic import regime as _regime

    rows = conn.execute(
        "SELECT ic_order_id, net_credit, wing_width FROM ic_trades "
        "WHERE net_credit IS NOT NULL AND wing_width IS NOT NULL"
    ).fetchall()
    for order_id, net_credit, wing_width in rows:
        value = _regime.credit_richness(net_credit, wing_width)
        conn.execute("UPDATE ic_trades SET credit_richness = ? WHERE ic_order_id = ?", (value, order_id))


def measurement_breaks(conn: sqlite3.Connection, *, scope: str | None = None) -> list[dict]:
    """Every recorded break, oldest first; `scope` narrows to one profile plus the book-wide rows.
    The reader the table never had (the CLI only wrote it) -- added 2026-09-19 for the regime-cuts
    artifact's era scoping. Works on a plain connection or one with row_factory=Row."""
    if scope:
        cur = conn.execute(
            "SELECT break_date, scope, kind, reason, detail, created_at FROM measurement_breaks "
            "WHERE scope IN (?, '*') ORDER BY break_date, scope, kind",
            (scope,),
        )
    else:
        cur = conn.execute(
            "SELECT break_date, scope, kind, reason, detail, created_at FROM measurement_breaks "
            "ORDER BY break_date, scope, kind"
        )
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, row, strict=True)) for row in cur.fetchall()]


def stale_writer_columns(conn: sqlite3.Connection) -> list[str]:
    """Regime columns present in this DB file but not written by the running
    regime.classify_regime — a dimension renamed or removed in code but never migrated out of an
    existing paper/live DB. Diagnostic only; nothing calls this automatically, matching
    packages/flies/src/cherrypick/flies/db.py's stale_writer_columns. Matches on the
    entry_<dim>_{bucket,value} naming SHAPE rather than an exclusion list, so a new dimension
    can't slip past unnoticed and unrelated entry_-prefixed columns are excluded structurally."""
    from cherrypick.meic import regime as _regime

    written = {f"entry_{key}" for key in _regime.classify_regime({}, {})}
    # Positional index, not r["name"] -- PRAGMA table_info rows are read here with a plain
    # connection (no guaranteed row_factory=Row), matching the same convention _migrate above and
    # every other PRAGMA read in this module already uses.
    present = {r[1] for r in conn.execute("PRAGMA table_info(ic_trades)")}
    regime_cols = {c for c in present if c.startswith("entry_") and c.endswith(("_bucket", "_value"))}
    return sorted(regime_cols - written)


def cmd_init_db(_args):
    conn = _connect()
    # Before the DDL, not just inside _migrate: `CREATE INDEX ... (trade_date, arm)` would fail on an
    # old ledger with a bare "no such column" that names neither the cause nor the fix.
    _refuse_pre_rename(conn)
    for statement in _DDL.split(";"):
        stmt = statement.strip()
        if stmt:
            conn.execute(stmt)
    existing_before = {row[1] for row in conn.execute("PRAGMA table_info(ic_trades)")}
    _migrate(conn)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_ic_trades_profile_date ON ic_trades(arm, trade_date, status)"
    )
    # Drop columns removed from the schema
    if "trend_signal" in existing_before:
        conn.execute("ALTER TABLE ic_trades DROP COLUMN trend_signal")
    existing_ds = {row[1] for row in conn.execute("PRAGMA table_info(daily_summary)")}
    for col, col_type in [("closing_nlv", "REAL"), ("session_init_at", "TEXT")]:
        if col not in existing_ds:
            conn.execute(f"ALTER TABLE daily_summary ADD COLUMN {col} {col_type}")
    existing_ll = {row[1] for row in conn.execute("PRAGMA table_info(loop_log)")}
    if "symbol" not in existing_ll:
        conn.execute("ALTER TABLE loop_log ADD COLUMN symbol TEXT")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_loop_log_symbol_date ON loop_log(symbol, loop_date)")
    conn.commit()
    conn.close()
    _out({"ok": True, "message": "Database initialized"})


# ---------------------------------------------------------------------------
# Read commands
# ---------------------------------------------------------------------------


def cmd_get_open_trades(args):
    # --date lets callers iterating a non-"real-today" trade_date (chiefly the paper-trading
    # replay engine, which walks historical trading days) query that day's open positions
    # instead of always the live system clock's date.
    today = getattr(args, "date", None) or _today_et()
    symbol = getattr(args, "symbol", None)
    conn = _connect()
    sql = "SELECT * FROM ic_trades WHERE status IN ('pending','open','partial','partial_entry') AND trade_date = ?"
    params: list = [today]
    if symbol:
        sql += " AND symbol = ?"
        params.append(symbol.upper())
    # --arm (2026-11-06): one arm's trades only. The paper engine asked for every arm's and kept
    # one, once per arm per tick; turning every open row into a dict 17 times a tick was 65% of a
    # replayed session.
    arm = getattr(args, "arm", None)
    if arm:
        sql += " AND arm = ?"
        params.append(arm)
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    _out({"ok": True, "open_trades": [dict(r) for r in rows]})


def cmd_get_unsettled_stopped_trades(args):
    """Trades whose BOTH sides already stopped for real (status='stopped') and so dropped out of
    cmd_get_open_trades' status filter entirely — without a separate query they never reach the
    settle counterfactual, which is exactly the trades a double-stop analysis needs most (see
    paper._settle_stopped_trades, the virtual un-stopped path). settle_underlying IS NULL is the
    not-yet-backfilled guard: once a trade's counterfactual is written this query stops returning
    it, so a later real settlement/force-close pass for the same symbol+date doesn't re-derive
    (and can't accidentally overwrite) a value that's already there."""
    today = getattr(args, "date", None) or _today_et()
    symbol = getattr(args, "symbol", None)
    conn = _connect()
    sql = "SELECT * FROM ic_trades WHERE status = 'stopped' AND settle_underlying IS NULL AND trade_date = ?"
    params: list = [today]
    if symbol:
        sql += " AND symbol = ?"
        params.append(symbol.upper())
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    _out({"ok": True, "open_trades": [dict(r) for r in rows]})


def cmd_get_today_count(args):
    today = _today_et()
    symbol = getattr(args, "symbol", None)
    conn = _connect()
    sql = "SELECT COUNT(*) AS n FROM ic_trades WHERE trade_date = ? AND status != 'cancelled'"
    params: list = [today]
    if symbol:
        sql += " AND symbol = ?"
        params.append(symbol.upper())
    row = conn.execute(sql, params).fetchone()
    conn.close()
    _out({"ok": True, "today_count": row["n"]})


def cmd_get_today_pnl(args):
    today = _today_et()
    symbol = getattr(args, "symbol", None)
    conn = _connect()
    sql = "SELECT COALESCE(SUM(pnl), 0) AS total FROM ic_trades WHERE trade_date = ?"
    params: list = [today]
    if symbol:
        sql += " AND symbol = ?"
        params.append(symbol.upper())
    row = conn.execute(sql, params).fetchone()
    conn.close()
    _out({"ok": True, "today_pnl": round(float(row["total"]), 2)})


def cmd_get_eod_summary(_args):
    today = _today_et()
    conn = _connect()
    trades = conn.execute("SELECT * FROM ic_trades WHERE trade_date = ?", (today,)).fetchall()
    trades = [dict(r) for r in trades]

    total = len(trades)
    filled = sum(1 for t in trades if t["status"] not in ("pending", "cancelled"))
    stopped = sum(1 for t in trades if t["status"] == "stopped")
    expired = sum(1 for t in trades if t["status"] == "expired")
    cancelled = sum(1 for t in trades if t["status"] == "cancelled")
    gross_credit = sum((t["net_credit"] or 0) for t in trades)
    gross_pnl = sum((t["pnl"] or 0) for t in trades)
    fees = sum((t["fees"] or 0) for t in trades)
    net_pnl = gross_pnl - fees
    # One win definition module-wide (matches _range_stats_for_rows and the orchestrator's
    # calibrate reading): a resolved trade whose net P&L (pnl - fees) is positive. Status is
    # not a verdict -- an expired IC with an ITM short is a loss, a profitable force-close
    # is a win.
    resolved = [t for t in trades if t["pnl"] is not None]
    wins = sum(1 for t in resolved if (t["pnl"] or 0) - (t["fees"] or 0) > 0)
    win_rate = round(wins / len(resolved) * 100, 1) if resolved else None
    iv_values = [t["iv_rank_at_entry"] for t in trades if t["iv_rank_at_entry"] is not None]
    avg_iv = round(sum(iv_values) / len(iv_values), 1) if iv_values else None
    sessions = list({t["session_quality"] for t in trades if t["session_quality"]})

    loop_rows = conn.execute(
        "SELECT * FROM loop_log WHERE loop_date = ? ORDER BY loop_time DESC LIMIT 20", (today,)
    ).fetchall()
    summary_row = conn.execute(
        "SELECT ai_day_summary, closing_nlv FROM daily_summary WHERE summary_date = ?", (today,)
    ).fetchone()
    conn.close()

    _out(
        {
            "ok": True,
            "date": today,
            "total_entries": total,
            "entries_filled": filled,
            "entries_stopped": stopped,
            "entries_expired": expired,
            "entries_cancelled": cancelled,
            "gross_credit": round(gross_credit, 2),
            "gross_pnl": round(gross_pnl, 2),
            "fees": round(fees, 2),
            "net_pnl": round(net_pnl, 2),
            "win_count": wins,
            "win_rate_pct": win_rate,
            "avg_iv_rank": avg_iv,
            "sessions_entered": sessions,
            "ai_day_summary": summary_row["ai_day_summary"] if summary_row else None,
            "closing_nlv": float(summary_row["closing_nlv"])
            if summary_row and summary_row["closing_nlv"]
            else None,
            "trades": trades,
            "loop_log": [dict(r) for r in loop_rows],
        }
    )


def _range_stats_for_rows(rows: list[dict]) -> dict:
    """Compute financial stats for one already-filtered group of ic_trades rows.

    net pnl per trade = pnl - fees (matches get_eod_summary's net_pnl = gross_pnl - fees
    convention, applied per-trade so profit factor / avg win-loss are dollar-accurate).
    """
    total_trades = len(rows)
    gross_credit = sum((r["net_credit"] or 0) for r in rows)
    gross_pnl = sum((r["pnl"] or 0) for r in rows)
    fees = sum((r["fees"] or 0) for r in rows)

    resolved = [r for r in rows if r["pnl"] is not None]
    net_pnls = [(r["pnl"] or 0) - (r["fees"] or 0) for r in resolved]
    wins = [p for p in net_pnls if p > 0]
    losses = [p for p in net_pnls if p <= 0]
    win_count = len(wins)
    loss_count = len(losses)
    resolved_count = win_count + loss_count

    gross_win_total = sum(wins)
    gross_loss_total = abs(sum(losses))
    profit_factor = round(gross_win_total / gross_loss_total, 3) if gross_loss_total > 0 else None
    avg_win = round(gross_win_total / win_count, 2) if win_count else None
    avg_loss = round(sum(losses) / loss_count, 2) if loss_count else None
    win_rate_pct = round(win_count / resolved_count * 100, 1) if resolved_count else None
    net_pnl_total = sum(net_pnls)
    expectancy = round(net_pnl_total / resolved_count, 2) if resolved_count else None

    max_consecutive_losses = 0
    streak = 0
    for r in rows:
        if r["pnl"] is None:
            continue
        net = (r["pnl"] or 0) - (r["fees"] or 0)
        if net <= 0:
            streak += 1
            max_consecutive_losses = max(max_consecutive_losses, streak)
        else:
            streak = 0

    # Per-day net-pnl series with a running cumulative sum, for equity-curve /
    # drawdown / worst-day computation by the caller (report or dashboard).
    by_date: dict[str, float] = {}
    for r in rows:
        if r["pnl"] is None:
            continue
        by_date.setdefault(r["trade_date"], 0.0)
        by_date[r["trade_date"]] += (r["pnl"] or 0) - (r["fees"] or 0)
    daily_pnl = []
    running = 0.0
    peak = 0.0
    max_drawdown = 0.0
    worst_day = None
    for date in sorted(by_date):
        day_pnl = round(by_date[date], 2)
        running += day_pnl
        peak = max(peak, running)
        max_drawdown = max(max_drawdown, peak - running)
        worst_day = day_pnl if worst_day is None else min(worst_day, day_pnl)
        daily_pnl.append({"date": date, "net_pnl": day_pnl, "cumulative_pnl": round(running, 2)})

    return {
        "total_trades": total_trades,
        "gross_credit": round(gross_credit, 2),
        "gross_pnl": round(gross_pnl, 2),
        "fees": round(fees, 2),
        "net_pnl": round(net_pnl_total, 2),
        "win_count": win_count,
        "loss_count": loss_count,
        "win_rate_pct": win_rate_pct,
        "profit_factor": profit_factor,
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        "expectancy_per_trade": expectancy,
        "max_consecutive_losses": max_consecutive_losses,
        "max_drawdown": round(max_drawdown, 2),
        "worst_day": worst_day,
        "daily_pnl": daily_pnl,
    }


def cmd_get_range_summary(args):
    """Multi-day / multi-week P&L, win-rate, and drawdown rollup — the aggregation that
    get_eod_summary/get_today_pnl don't provide (both are hardcoded to today). Used by the
    paper-trading weekly report and, optionally, live multi-day review.

    Returns three views over the same rows, so nothing is double-counted:
      - `portfolios`: the atomic unit — one entry per (profile × symbol) pair, which is how the
        paper study is actually run (each pair is its own book with its own max_concurrent_ics and
        daily-target budget). Nothing nets across profiles OR symbols here.
      - `profiles`: a profile rolled up across its symbols (the historical view).
      - `by_symbol`: a symbol rolled up across profiles — "which instrument paid".
    "unassigned" collects rows with no profile tag (e.g. live trades).
    """
    if not args.start or not args.end:
        _out({"ok": False, "error": "Both --start and --end are required (YYYY-MM-DD)"})
        return
    conn = _connect()
    where = ["trade_date >= ?", "trade_date <= ?", "status NOT IN ('cancelled','pending','partial_entry')"]
    params: list = [args.start, args.end]
    if args.symbol:
        where.append("symbol = ?")
        params.append(args.symbol.upper())
    if args.profile:
        where.append("arm = ?")
        params.append(args.profile)
    rows = _rows_dicts(conn, where, params)
    conn.close()

    profiles = _profiles.group_by_tag(rows, tag_key="arm", summarize=_range_stats_for_rows)

    # Atomic (profile × symbol) portfolios, plus the by-symbol lens.
    buckets: dict[tuple, list] = {}
    by_symbol_rows: dict[str, list] = {}
    for r in rows:
        prof = _profiles.attribution_tag(r.get("arm"))
        sym = (r.get("symbol") or "?").upper()
        buckets.setdefault((prof, sym), []).append(r)
        by_symbol_rows.setdefault(sym, []).append(r)
    portfolios = {
        f"{prof}:{sym}": {**_range_stats_for_rows(rs), "profile": prof, "symbol": sym}
        for (prof, sym), rs in buckets.items()
    }
    by_symbol = {s: _range_stats_for_rows(rs) for s, rs in by_symbol_rows.items()}

    _out(
        {
            "ok": True,
            "start": args.start,
            "end": args.end,
            "symbol": args.symbol.upper() if args.symbol else None,
            "portfolios": portfolios,
            "profiles": profiles,
            "by_symbol": by_symbol,
        }
    )


def _rows_dicts(conn: sqlite3.Connection, where: list[str], params: list) -> list[dict]:
    sql = (
        "SELECT trade_date, arm, symbol, pnl, fees, net_credit, status "
        f"FROM ic_trades WHERE {' AND '.join(where)} ORDER BY trade_date, id"
    )
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def _ic_open_fee_fallback(symbol: str):
    """Computed per-symbol IC open-fee from the shared tastytrade schedule (cherrypick.core.fees), replacing
    MEIC's hand-maintained fee_estimate_fallback_per_contract constants. Returns None if cherrypick-core
    isn't installed."""
    try:
        from cherrypick.core.fees import ic_open_fee
    except Exception:
        return None
    return ic_open_fee(symbol)


def cmd_get_fee_estimate(args):
    """Estimate $/contract fee drag for a symbol from recent closed trades.

    Used by the fee-adjusted credit floor (Step 6): a fixed pct-of-width
    credit floor can pass a trade whose entire credit gets consumed by fees
    on symbols/wing-widths with high fee-to-premium ratios (e.g. XSP 2026-06-30:
    $4.00 gross credit, $4.96 fees, net -$0.97). Sample size is reported so
    the caller can fall back to the computed `fallback_per_contract` (from the
    shared fee schedule) when the sample is thin.
    """
    symbol = (args.symbol or "").upper()
    lookback = args.lookback or 20
    conn = _connect()
    rows = conn.execute(
        "SELECT fees, quantity FROM ic_trades "
        "WHERE symbol = ? AND status NOT IN ('pending', 'cancelled', 'partial_entry') "
        "AND fees IS NOT NULL AND quantity IS NOT NULL AND quantity > 0 "
        "ORDER BY id DESC LIMIT ?",
        (symbol, lookback),
    ).fetchall()
    conn.close()

    sample_size = len(rows)
    total_fees = sum((r["fees"] or 0) for r in rows)
    total_contracts = sum((r["quantity"] or 0) for r in rows)
    avg_fee_per_contract = round(total_fees / total_contracts, 2) if total_contracts else None

    _out(
        {
            "ok": True,
            "symbol": symbol,
            "sample_size": sample_size,
            "avg_fee_per_contract": avg_fee_per_contract,
            "fallback_per_contract": _ic_open_fee_fallback(symbol),
            "total_fees": round(total_fees, 2),
            "total_contracts": total_contracts,
        }
    )


def cmd_get_step_timing(args):
    """Summarize logged step latency (see `timing_stop_management` / `timing_entry_evaluation`
    rows written by log_loop_action) so entry-evaluation vs stop-management wall-clock cost can
    actually be compared, rather than inferred from the loop_log row timestamps (which cluster
    within milliseconds of each other since rows are written back-to-back at logging time, not
    spread across the work each step does).
    """
    conn = _connect()
    where = ["duration_ms IS NOT NULL"]
    params: list = []
    if args.action:
        where.append("action = ?")
        params.append(args.action)
    if args.symbol:
        where.append("symbol = ?")
        params.append(args.symbol.upper())
    if args.lookback_days:
        where.append("loop_date >= date('now', ?)")
        params.append(f"-{args.lookback_days} days")
    rows = conn.execute(
        f"SELECT action, symbol, duration_ms FROM loop_log WHERE {' AND '.join(where)} ORDER BY id DESC",
        params,
    ).fetchall()
    conn.close()

    by_action: dict[str, list[int]] = {}
    for r in rows:
        by_action.setdefault(r["action"], []).append(r["duration_ms"])

    summary = {}
    for action, durations in by_action.items():
        summary[action] = {
            "sample_size": len(durations),
            "avg_ms": round(sum(durations) / len(durations), 1),
            "min_ms": min(durations),
            "max_ms": max(durations),
        }

    _out({"ok": True, "sample_size": len(rows), "by_action": summary})


# ---------------------------------------------------------------------------
# Write commands
# ---------------------------------------------------------------------------


def cmd_save_trade(args):
    data = json.loads(args.data)
    now = str(_now_et())
    data.setdefault("trade_date", _today_et())
    data.setdefault("created_at", now)
    data["updated_at"] = now
    # Stamp the sampling era explicitly. The column's SQL DEFAULT covers only databases created
    # after the era changed — an existing ledger's ALTERed column keeps its old default forever, so
    # without this line every era change would need a schema migration. One constant, one
    # chokepoint: all three writers (paper, live, practice) insert through this verb. Lazy import,
    # same pattern as cmd_rollup_daily_summary.
    from cherrypick.meic.analytics import CURRENT_ERA

    data.setdefault("era", CURRENT_ERA)
    if "stop_adjustment_history" in data and not isinstance(data["stop_adjustment_history"], str):
        data["stop_adjustment_history"] = json.dumps(data["stop_adjustment_history"])

    cols = list(data.keys())
    placeholders = ", ".join(["?" for _ in cols])
    updates = ", ".join([f"{c} = excluded.{c}" for c in cols if c not in ("ic_order_id", "created_at")])
    sql = (
        f"INSERT INTO ic_trades ({', '.join(cols)}) VALUES ({placeholders}) "
        f"ON CONFLICT(ic_order_id) DO UPDATE SET {updates}"
    )
    conn = _connect()
    conn.execute(sql, [data[c] for c in cols])
    conn.commit()
    rowid = conn.execute("SELECT id FROM ic_trades WHERE ic_order_id = ?", (data["ic_order_id"],)).fetchone()[
        "id"
    ]
    conn.close()
    _out({"ok": True, "id": rowid})


# Whitelist of columns `update_trade` may write. Defined once and consumed by BOTH the handler and the
# argparse setup below: the two lists were duplicated verbatim, so adding a field to one and not the
# other would have accepted the flag and silently dropped the value (or vice versa).
_UPDATABLE_TRADE_FIELDS = (
    "status",
    "exit_price",
    "exit_time",
    "exit_reason",
    "exit_analysis",
    "put_stop_order_id",
    "call_stop_order_id",
    "put_stop_cost",
    "call_stop_cost",
    "put_spread_entry_order_id",
    "call_spread_entry_order_id",
    # Live fill confirmation (2026-09-17): the ACTUAL net credit once the broker confirms the
    # entry, and the per-side stop-order fill status.
    "net_credit",
    # ...and the per-side credits that fill splits into, with where the split came from
    # (2026-10-12, `live_loop.entry_fill_credits`).
    "put_credit",
    "call_credit",
    "put_credit_fraction",
    "side_credit_source",
    "put_exit_fill_source",
    "call_exit_fill_source",
    "put_resting_stop_order_id",
    "call_resting_stop_order_id",
    "put_resting_stop_status",
    "call_resting_stop_status",
    "put_stop_fill_status",
    "call_stop_fill_status",
    "pending_exit_json",
    "entry_mid_at_submit",
    "stop_trigger_current",
    "stop_limit_current",
    "pnl",
    "fees",
    "fill_confirmed_at",
    # Stop-rule instrumentation — written on mark-to-market and at settlement, not at entry.
    "put_max_cost",
    "call_max_cost",
    "put_settle_value",
    "call_settle_value",
    "settle_underlying",
    # Feed-quality instrumentation — written when an iteration cannot mark the trade.
    "unmarked_iterations",
    "last_unmarked_at",
    # Blown-out quote instrumentation — written on every priced tick while the rule is on.
    "stop_quote_ref",
    "stop_skips",
    "last_stop_skip_at",
    # Cost-sensitivity instrumentation — accumulated on every priced exit.
    "slippage_dollars",
    # The settlement component of `fees`, written with it at expiry.
    "settlement_fees",
    # Written only on a physically-settled force-close (paper._apply_exit_decision); missing from
    # this whitelist meant every such force-close's update_trade call was rejected by argparse
    # (`unrecognized arguments: --pin_risk_applied`), leaving the row stuck at status='open'
    # forever despite its legs having already been recorded closed.
    "pin_risk_applied",
    # First-touch instrumentation — write-once, the first tick spot reached (crossed toward ITM)
    # each short strike. See paper._first_touch_updates; what a strike-touch stop policy (Phase 3)
    # is computed from after the fact.
    "put_touch_time",
    "put_touch_spot",
    "call_touch_time",
    "call_touch_spot",
    # Max-adverse-excursion instrumentation — monotone, rewritten whenever the excursion worsens.
    # See paper._mae_updates and the schema comment on these columns.
    "put_mae_spot",
    "put_mae_time",
    "call_mae_spot",
    "call_mae_time",
)


def cmd_update_trade(args):
    now = str(_now_et())
    fields = {}
    for attr in _UPDATABLE_TRADE_FIELDS:
        val = getattr(args, attr, None)
        if val is not None:
            fields[attr] = val
    if not fields:
        _out({"ok": False, "error": "No fields to update"})
        return
    fields["updated_at"] = now
    set_clause = ", ".join([f"{k} = ?" for k in fields])
    sql = f"UPDATE ic_trades SET {set_clause} WHERE ic_order_id = ?"
    conn = _connect()
    cur = conn.execute(sql, list(fields.values()) + [args.ic_order_id])
    conn.commit()
    conn.close()
    _out({"ok": True, "rows_updated": cur.rowcount})


def cmd_record_stop_adjustment(args):
    """Read-modify-write on stop_adjustment_history/count for one ic_order_id.

    Wrapped in BEGIN IMMEDIATE so the SELECT and UPDATE are atomic against a
    concurrent call for the same trade — without this, two overlapping calls
    could both read the same history, and the second write would silently
    drop the first adjustment.
    """
    now = str(_now_et())
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT stop_adjustment_history, stop_adjustment_count FROM ic_trades WHERE ic_order_id = ?",
            (args.ic_order_id,),
        ).fetchone()
        if not row:
            conn.execute("ROLLBACK")
            _out({"ok": False, "error": f"Trade {args.ic_order_id} not found"})
            return
        history = json.loads(row["stop_adjustment_history"] or "[]")
        history.append(
            {
                "time": now,
                "new_trigger": args.new_trigger,
                "new_limit": args.new_limit,
                "reason": args.reason,
            }
        )
        new_count = (row["stop_adjustment_count"] or 0) + 1
        conn.execute(
            """UPDATE ic_trades
               SET stop_trigger_current = ?,
                   stop_limit_current = ?,
                   stop_adjustment_count = ?,
                   stop_adjustment_history = ?,
                   updated_at = ?
               WHERE ic_order_id = ?""",
            (args.new_trigger, args.new_limit, new_count, json.dumps(history), now, args.ic_order_id),
        )
        conn.commit()
    finally:
        conn.close()
    _out({"ok": True, "stop_adjustment_count": new_count})


def cmd_record_leg_exit(args):
    now = str(_now_et())
    conn = _connect()
    row = conn.execute("SELECT id FROM ic_trades WHERE ic_order_id = ?", (args.ic_order_id,)).fetchone()
    if not row:
        conn.close()
        _out({"ok": False, "error": f"Trade {args.ic_order_id} not found"})
        return
    conn.execute(
        """INSERT INTO ic_spread_legs
               (ic_order_id, side, status, exit_time, exit_reason, exit_price, pnl, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(ic_order_id, side) DO UPDATE SET
               status = excluded.status,
               exit_time = excluded.exit_time,
               exit_reason = excluded.exit_reason,
               exit_price = excluded.exit_price,
               pnl = excluded.pnl,
               updated_at = excluded.updated_at""",
        (
            args.ic_order_id,
            args.side,
            args.status,
            args.exit_time,
            args.exit_reason,
            args.exit_price,
            args.pnl,
            now,
            now,
        ),
    )
    conn.commit()
    conn.close()
    _out({"ok": True})


def cmd_get_spread_legs(args):
    conn = _connect()
    rows = conn.execute("SELECT * FROM ic_spread_legs WHERE ic_order_id = ?", (args.ic_order_id,)).fetchall()
    conn.close()
    _out({"ok": True, "legs": [dict(r) for r in rows]})


def cmd_log_loop_action(args):
    now_et = _now_et()
    now_str = str(now_et)
    today = now_et.strftime("%Y-%m-%d")
    ctx = {}
    if args.market_context and args.market_context != "{}":
        try:
            ctx = json.loads(args.market_context)
        except json.JSONDecodeError:
            pass
    # Flat args override JSON context when provided
    if args.iv_rank is not None:
        ctx["iv_rank"] = args.iv_rank
    if args.session_quality is not None:
        ctx["session_quality"] = args.session_quality
    if args.underlying_price is not None:
        ctx["underlying_price"] = args.underlying_price
    if args.open_trades is not None:
        ctx["open_trades"] = args.open_trades
    if args.today_count is not None:
        ctx["today_count"] = args.today_count
    if args.today_pnl is not None:
        ctx["today_pnl"] = args.today_pnl
    if args.duration_ms is not None:
        ctx["duration_ms"] = args.duration_ms
    conn = _connect()
    conn.execute(
        """INSERT INTO loop_log
           (loop_time, loop_date, symbol, action, reasoning,
            open_trades_n, today_count, today_pnl,
            iv_rank, underlying_price, session_quality,
            mcp_errors, duration_ms, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            now_str,
            today,
            args.symbol,
            args.action,
            args.reasoning,
            ctx.get("open_trades", 0),
            ctx.get("today_count", 0),
            ctx.get("today_pnl", 0),
            ctx.get("iv_rank"),
            ctx.get("underlying_price"),
            ctx.get("session_quality"),
            json.dumps(ctx.get("mcp_errors", [])),
            ctx.get("duration_ms"),
            now_str,
        ),
    )
    conn.commit()
    conn.close()
    _out({"ok": True})


def cmd_get_session_init(_args):
    today = _today_et()
    conn = _connect()
    row = conn.execute(
        "SELECT session_init_at FROM daily_summary WHERE summary_date = ?", (today,)
    ).fetchone()
    conn.close()
    already_run = bool(row and row["session_init_at"])
    _out({"already_run": already_run})


def cmd_set_session_init(_args):
    now = str(_now_et())
    today = _today_et()
    conn = _connect()
    conn.execute(
        """INSERT INTO daily_summary (summary_date, session_init_at, created_at, updated_at)
           VALUES (?, ?, ?, ?)
           ON CONFLICT(summary_date) DO UPDATE SET
             session_init_at = excluded.session_init_at,
             updated_at = excluded.updated_at""",
        (today, now, now, now),
    )
    conn.commit()
    conn.close()
    _out({"ok": True, "session_init_at": now})


def cmd_record_break(args):
    """Record a measurement break -- a reason sessions either side of a date cannot be pooled.

    Idempotent on (date, scope, kind), so a loop that notices the same change on every tick writes
    one row. `scope` is an arm/profile name or '*' for the whole book.
    """
    now = str(_now_et())
    conn = _connect()
    conn.execute(
        """INSERT INTO measurement_breaks (break_date, scope, kind, reason, detail, created_at)
           VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT(break_date, scope, kind) DO UPDATE SET
             reason = excluded.reason,
             detail = COALESCE(excluded.detail, detail)""",
        (args.date or _today_et(), args.scope or "*", args.kind, args.reason, args.detail, now),
    )
    conn.commit()
    conn.close()
    _out({"ok": True, "date": args.date or _today_et(), "scope": args.scope or "*", "kind": args.kind})


def cmd_rollup_daily_summary(args):
    """Recompute and store one session's numbers in `daily_summary`.

    The table declared fourteen numeric columns that no writer had ever set -- its two writers touch
    only `session_init_at`, `ai_day_summary` and `closing_nlv`, and both are called from the
    agent-driven `/eod-report` command, which the automated paper loop does not run. So paper held
    zero rows and live held eight rows of zeros, while the console rendered those zeros as a card.

    Idempotent by design (upsert on `summary_date`, and the columns the agent owns are left alone via
    COALESCE-free explicit assignment of only the derived ones), so it can run on every settlement
    pass and be re-run by hand for a past day without destroying a narrative someone wrote.

    The arithmetic lives in `analytics.daily_rollup`, not here: it has to be built on that module's
    `_RESOLVED` and its fees-inclusive win test, or this table becomes a fourth place that disagrees
    about what "net" means.
    """
    from cherrypick.meic import analytics as _an

    day = args.date or _today_et()
    now = str(_now_et())
    conn = _connect()
    roll = _an.daily_rollup(conn, day, era=getattr(args, "era", None))
    conn.execute(
        """INSERT INTO daily_summary (summary_date, total_entries, entries_filled, entries_stopped,
               entries_expired, entries_cancelled, gross_credit, gross_pnl, fees, net_pnl,
               win_count, win_rate_pct, avg_iv_rank, sessions_entered, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(summary_date) DO UPDATE SET
             total_entries = excluded.total_entries,
             entries_filled = excluded.entries_filled,
             entries_stopped = excluded.entries_stopped,
             entries_expired = excluded.entries_expired,
             entries_cancelled = excluded.entries_cancelled,
             gross_credit = excluded.gross_credit,
             gross_pnl = excluded.gross_pnl,
             fees = excluded.fees,
             net_pnl = excluded.net_pnl,
             win_count = excluded.win_count,
             win_rate_pct = excluded.win_rate_pct,
             avg_iv_rank = excluded.avg_iv_rank,
             sessions_entered = excluded.sessions_entered,
             updated_at = excluded.updated_at""",
        (
            day,
            roll["total_entries"],
            roll["entries_filled"],
            roll["entries_stopped"],
            roll["entries_expired"],
            roll["entries_cancelled"],
            roll["gross_credit"],
            roll["gross_pnl"],
            roll["fees"],
            roll["net_pnl"],
            roll["win_count"],
            roll["win_rate_pct"],
            roll["avg_iv_rank"],
            json.dumps(roll["sessions_entered"]),
            now,
            now,
        ),
    )
    conn.commit()
    conn.close()
    _out({"ok": True, **roll})


def cmd_save_daily_summary(args):
    now = str(_now_et())
    date = args.date or _today_et()
    if not args.summary and args.closing_nlv is None:
        _out({"ok": False, "error": "Provide --summary and/or --closing_nlv"})
        return
    conn = _connect()
    conn.execute(
        """INSERT INTO daily_summary (summary_date, ai_day_summary, closing_nlv, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(summary_date) DO UPDATE SET
             ai_day_summary = COALESCE(excluded.ai_day_summary, ai_day_summary),
             closing_nlv = COALESCE(excluded.closing_nlv, closing_nlv),
             updated_at = excluded.updated_at""",
        (date, args.summary, args.closing_nlv, now, now),
    )
    conn.commit()
    conn.close()
    _out({"ok": True, "date": date})


_MARKET_CONTEXT_DDL = """
CREATE TABLE IF NOT EXISTS market_context (
    context_date  TEXT PRIMARY KEY,
    vix           REAL,
    vix1d         REAL,
    vix1d_ratio   REAL,
    symbols_json  TEXT DEFAULT '{}',
    updated_at    TEXT NOT NULL
)"""


def cmd_save_market_context(args):
    """Upsert one per-day market-context snapshot (VIX / VIX1D / per-symbol price+IV rank) for the
    EOD analysis report. Called once per paper-loop iteration; the last write of the session wins,
    landing closest to the close. Creates the table on demand so it works on paper DBs that predate
    this schema addition without re-running init_db."""
    now = str(_now_et())
    date = args.date or _today_et()
    try:
        json.loads(args.symbols)  # validate; stored verbatim
    except (TypeError, ValueError):
        args.symbols = "{}"
    conn = _connect()
    conn.execute(_MARKET_CONTEXT_DDL)
    conn.execute(
        """INSERT INTO market_context (context_date, vix, vix1d, vix1d_ratio, symbols_json, updated_at)
           VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT(context_date) DO UPDATE SET
             vix = excluded.vix,
             vix1d = excluded.vix1d,
             vix1d_ratio = excluded.vix1d_ratio,
             symbols_json = excluded.symbols_json,
             updated_at = excluded.updated_at""",
        (date, args.vix, args.vix1d, args.vix1d_ratio, args.symbols, now),
    )
    conn.commit()
    conn.close()
    _out({"ok": True, "date": date})


_ITERATION_REGIME_DDL = """
CREATE TABLE IF NOT EXISTS iteration_regime (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    loop_date            TEXT NOT NULL,
    loop_time            TEXT NOT NULL,
    symbol               TEXT NOT NULL,
    underlying_price     REAL,
    entries_n            INTEGER DEFAULT 0,
    blocked_n            INTEGER DEFAULT 0,
    vol_implied_bucket   TEXT,
    vol_implied_value    REAL,
    vol_event_bucket     TEXT,
    vol_event_value      REAL,
    vol_realized_bucket  TEXT,
    vol_realized_value   REAL,
    vol_intraday_bucket  TEXT,
    vol_intraday_value   REAL,
    gex_bucket           TEXT,
    gex_value            REAL,
    gex_positive         INTEGER,
    trend_bucket         TEXT,
    trend_value          REAL,
    created_at           TEXT NOT NULL
)"""


def _regime_market_dimensions() -> tuple:
    """regime.MARKET_DIMENSIONS, imported at call time. Every other regime import in this module is
    deferred the same way; regime.py imports nothing from here, so this is style consistency rather
    than a cycle break."""
    from cherrypick.meic import regime as _regime

    return _regime.MARKET_DIMENSIONS


# Every column the regime payload may set, so an unknown key in --regime is dropped rather than
# interpolated into SQL. Derived from regime.MARKET_DIMENSIONS rather than re-listed, so adding a
# dimension there cannot leave this silently writing NULL for it.
_ITERATION_REGIME_FIELDS = tuple(
    f"{dim}_{suffix}" for dim in _regime_market_dimensions() for suffix in ("bucket", "value")
) + ("gex_positive",)

# Columns added to iteration_regime after tables already existed in deployed homes. The table is
# created on demand by cmd_save_iteration_regime rather than by init_db's migration, so the
# additive step lives there too: a checkout that never re-ran init_db still gets the column.
_ITERATION_REGIME_ADDED_COLUMNS = {
    # The gate's own sign flag beside the bucket (2026-09-16), so a tag can be re-derived from
    # history -- see regime._classify_gex for the month of `unknown` this exists to end.
    "gex_positive": "INTEGER",
}


def cmd_save_iteration_regime(args):
    """Append one (iteration x symbol) regime row — see the iteration_regime schema comment for why
    this exists at all. Creates the table on demand so it works against paper/live DBs that predate
    it without re-running init_db, matching cmd_save_market_context's pattern.

    Append-only, never upserted: two ticks in the same minute are two observations of the market and
    collapsing them would quietly weight a slow-polling stretch the same as a fast one. Best-effort
    by construction — the caller swallows failures, since losing a telemetry row must never fail an
    iteration that is otherwise trading fine.
    """
    now = str(_now_et())
    try:
        regime = json.loads(args.regime) if args.regime else {}
    except (TypeError, ValueError):
        regime = {}
    if not isinstance(regime, dict):
        regime = {}
    cols = {k: regime.get(k) for k in _ITERATION_REGIME_FIELDS}

    def _num(value, cast):
        # call() hands kwargs through as strings (argparse's type= never runs on that path), so
        # coerce here rather than relying on SQLite's affinity to silently do it.
        try:
            return cast(value) if value is not None and value != "" else None
        except (TypeError, ValueError):
            return None

    row = {
        "loop_date": args.date or _today_et(),
        "loop_time": args.time or now,
        "symbol": args.symbol,
        "underlying_price": _num(getattr(args, "underlying_price", None), float),
        "entries_n": _num(getattr(args, "entries_n", 0), int) or 0,
        "blocked_n": _num(getattr(args, "blocked_n", 0), int) or 0,
        **cols,
        "created_at": now,
    }
    conn = _connect()
    conn.execute(_ITERATION_REGIME_DDL)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_iteration_regime_date ON iteration_regime (loop_date, symbol)"
    )
    existing = {r[1] for r in conn.execute("PRAGMA table_info(iteration_regime)")}
    for column, sql_type in _ITERATION_REGIME_ADDED_COLUMNS.items():
        if column not in existing:
            conn.execute(f"ALTER TABLE iteration_regime ADD COLUMN {column} {sql_type}")
    conn.execute(
        f"INSERT INTO iteration_regime ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
        list(row.values()),
    )
    conn.commit()
    conn.close()
    _out({"ok": True, "date": row["loop_date"], "symbol": row["symbol"]})


# ---------------------------------------------------------------------------
# CLI dispatch
# ---------------------------------------------------------------------------

# Single source of truth for command name -> handler, shared by main()'s CLI dispatch and call()'s
# in-process dispatch below. Was two separately-maintained dicts (this one didn't exist; main() had
# its own inline literal) -- the same failure class _UPDATABLE_TRADE_FIELDS's comment already warns
# about elsewhere in this file: a command added to one and not the other silently 404s from the path
# that was missed.
_COMMANDS = {
    "init_db": cmd_init_db,
    "get_open_trades": cmd_get_open_trades,
    "get_unsettled_stopped_trades": cmd_get_unsettled_stopped_trades,
    "get_today_count": cmd_get_today_count,
    "get_today_pnl": cmd_get_today_pnl,
    "get_eod_summary": cmd_get_eod_summary,
    "get_session_init": cmd_get_session_init,
    "set_session_init": cmd_set_session_init,
    "get_range_summary": cmd_get_range_summary,
    "get_fee_estimate": cmd_get_fee_estimate,
    "get_step_timing": cmd_get_step_timing,
    "save_trade": cmd_save_trade,
    "update_trade": cmd_update_trade,
    "save_daily_summary": cmd_save_daily_summary,
    "rollup_daily_summary": cmd_rollup_daily_summary,
    "record_break": cmd_record_break,
    "save_market_context": cmd_save_market_context,
    "save_iteration_regime": cmd_save_iteration_regime,
    "record_stop_adjustment": cmd_record_stop_adjustment,
    "log_loop_action": cmd_log_loop_action,
    "record_leg_exit": cmd_record_leg_exit,
    "get_spread_legs": cmd_get_spread_legs,
}


def call(command: str, db_path: str, **kwargs) -> dict:
    """In-process entry point for another module in this process (paper.py, and live_loop.py via
    paper.py) to invoke a db.py command without spawning a subprocess.

    Every cmd_* handler was written for CLI use: it reads its inputs off an argparse.Namespace and
    prints its result via the module-level _out(). This bypasses argparse (kwargs go straight onto
    a Namespace) and captures _out()'s payload instead of letting it print -- callers get back
    exactly the dict a CLI invocation's stdout would have parsed to. kwargs values are expected to
    be strings, mirroring what argparse would hand a handler from sys.argv (none of the commands
    reachable from paper.py declare a non-string `type=`, so this is a lossless replacement of the
    subprocess boundary, not an approximation of it).

    _DB_PATH is a module global (set once from --db / MEIC_DB_PATH at CLI startup); every cmd_*
    reads it indirectly via _connect(). Save/restore around the call so a caller can pass whichever
    db_path it needs without disturbing any other in-process caller -- safe because this module is
    only ever driven single-threaded (the paper loop's one iteration at a time; concurrent callers
    from separate processes each get their own copy of this global, as today).
    """
    fn = _COMMANDS.get(command)
    if fn is None:
        return {"ok": False, "error": f"unknown command {command!r}"}
    global _DB_PATH, _out
    prev_path, prev_out = _DB_PATH, _out
    captured: dict = {}

    def _capture(data):
        captured["result"] = data

    _DB_PATH = db_path
    _out = _capture
    try:
        fn(argparse.Namespace(**kwargs))
    except Exception as exc:  # a CLI invocation's non-zero exit -> {"ok": False, "error": ...}
        return {"ok": False, "error": str(exc)}
    finally:
        _DB_PATH = prev_path
        _out = prev_out
    return captured.get("result", {"ok": False, "error": f"{command!r} produced no output"})


def main():
    global _DB_PATH
    parser = argparse.ArgumentParser(description="MEICAgent DB helper")
    parser.add_argument(
        "--db",
        default=None,
        help="Override the database path (defaults to MEIC_DB_PATH env var, "
        "then the data home's meic_trades.db). Used by the paper-trading "
        "engine to point at paper_trades.db.",
    )
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("init_db")
    p_open = sub.add_parser("get_open_trades")
    p_open.add_argument("--symbol", default=None, help="Filter to one symbol; omit for all symbols")
    p_open.add_argument(
        "--date",
        default=None,
        help="Override trade_date to query (YYYY-MM-DD); defaults to the real "
        "system today. Used by paper-trading replay to query a historical day.",
    )
    p_open.add_argument("--arm", default=None, help="Filter to one arm; omit for every arm")
    p_unsettled = sub.add_parser("get_unsettled_stopped_trades")
    p_unsettled.add_argument("--symbol", default=None, help="Filter to one symbol; omit for all symbols")
    p_unsettled.add_argument(
        "--date",
        default=None,
        help="Override trade_date to query (YYYY-MM-DD); defaults to the real system today.",
    )
    p_cnt = sub.add_parser("get_today_count")
    p_cnt.add_argument("--symbol", default=None, help="Filter to one symbol; omit for all symbols")
    p_pnl = sub.add_parser("get_today_pnl")
    p_pnl.add_argument("--symbol", default=None, help="Filter to one symbol; omit for all symbols")
    sub.add_parser("get_eod_summary")
    sub.add_parser("get_session_init")
    sub.add_parser("set_session_init")

    p_range = sub.add_parser("get_range_summary")
    p_range.add_argument("--start", required=True, help="Inclusive start date, YYYY-MM-DD")
    p_range.add_argument("--end", required=True, help="Inclusive end date, YYYY-MM-DD")
    p_range.add_argument(
        "--profile", default=None, help="Filter to one arm; omit to group by every profile present"
    )
    p_range.add_argument("--symbol", default=None, help="Filter to one symbol; omit for all symbols")

    p_fee = sub.add_parser("get_fee_estimate")
    p_fee.add_argument("--symbol", required=True)
    p_fee.add_argument("--lookback", default=20, type=int)

    p_timing = sub.add_parser("get_step_timing")
    p_timing.add_argument(
        "--action",
        default=None,
        help="Filter to one action, e.g. timing_stop_management or timing_entry_evaluation",
    )
    p_timing.add_argument("--symbol", default=None)
    p_timing.add_argument("--lookback_days", default=None, type=int)

    p_save = sub.add_parser("save_trade")
    p_save.add_argument("--data", required=True)

    p_upd = sub.add_parser("update_trade")
    p_upd.add_argument("--ic_order_id", required=True)
    for f in _UPDATABLE_TRADE_FIELDS:
        p_upd.add_argument(f"--{f}", default=None)

    p_adj = sub.add_parser("record_stop_adjustment")
    p_adj.add_argument("--ic_order_id", required=True)
    p_adj.add_argument("--new_trigger", required=True, type=float)
    p_adj.add_argument("--new_limit", required=True, type=float)
    p_adj.add_argument("--reason", required=True)

    p_leg = sub.add_parser("record_leg_exit")
    p_leg.add_argument("--ic_order_id", required=True)
    p_leg.add_argument("--side", required=True, choices=["put", "call"])
    p_leg.add_argument("--status", required=True)
    p_leg.add_argument("--exit_time", default=None)
    p_leg.add_argument("--exit_reason", default=None)
    p_leg.add_argument("--exit_price", default=None, type=float)
    p_leg.add_argument("--pnl", default=None, type=float)

    p_getlegs = sub.add_parser("get_spread_legs")
    p_getlegs.add_argument("--ic_order_id", required=True)

    p_brk = sub.add_parser("record_break")
    p_brk.add_argument("--date")
    p_brk.add_argument("--scope")
    p_brk.add_argument("--kind", required=True)
    p_brk.add_argument("--reason", required=True)
    p_brk.add_argument("--detail")

    p_roll = sub.add_parser("rollup_daily_summary")
    p_roll.add_argument("--date")
    p_roll.add_argument("--era")

    p_dsum = sub.add_parser("save_daily_summary")
    p_dsum.add_argument("--date", default=None)
    p_dsum.add_argument("--summary", default=None)
    p_dsum.add_argument("--closing_nlv", default=None, type=float)

    p_mctx = sub.add_parser("save_market_context")
    p_mctx.add_argument("--date", default=None)
    p_mctx.add_argument("--vix", default=None, type=float)
    p_mctx.add_argument("--vix1d", default=None, type=float)
    p_mctx.add_argument("--vix1d_ratio", default=None, type=float)
    p_mctx.add_argument(
        "--symbols", default="{}", help="JSON: {SYM: {price, iv_rank}} snapshot for the EOD analysis report"
    )

    p_iter = sub.add_parser("save_iteration_regime")
    p_iter.add_argument("--date", default=None)
    p_iter.add_argument("--time", default=None)
    p_iter.add_argument("--symbol", required=True)
    p_iter.add_argument("--underlying_price", default=None, type=float)
    p_iter.add_argument("--entries_n", default=0, type=int)
    p_iter.add_argument("--blocked_n", default=0, type=int)
    p_iter.add_argument(
        "--regime",
        default="{}",
        help="JSON from regime.market_regime_columns: {<dimension>_bucket/_value: ...}",
    )

    p_log = sub.add_parser("log_loop_action")
    p_log.add_argument(
        "--symbol",
        default=None,
        help="Symbol this log row is for; omit for an iteration-level summary row spanning all symbols",
    )
    p_log.add_argument("--action", required=True)
    p_log.add_argument("--reasoning", default="")
    p_log.add_argument("--market_context", default="{}")
    p_log.add_argument("--iv_rank", default=None, type=float)
    p_log.add_argument("--session_quality", default=None)
    p_log.add_argument("--underlying_price", default=None, type=float)
    p_log.add_argument("--open_trades", default=None, type=int)
    p_log.add_argument("--today_count", default=None, type=int)
    p_log.add_argument("--today_pnl", default=None, type=float)
    p_log.add_argument(
        "--duration_ms",
        default=None,
        type=int,
        help="Elapsed wall-clock milliseconds for the step this row represents (e.g. stop management or one symbol's entry evaluation)",
    )

    args = parser.parse_args()

    if args.db:
        _DB_PATH = args.db
    elif "MEIC_DB_PATH" in os.environ:
        _DB_PATH = os.environ["MEIC_DB_PATH"]

    fn = _COMMANDS.get(args.command)
    if fn is None:
        parser.print_help()
        sys.exit(1)
    fn(args)


if __name__ == "__main__":
    main()

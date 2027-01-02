"""Data-home path resolution for cherrypick-manage.

A thin facade over :mod:`cherrypick.core.home`. Manage writes only into its own home
(``~/.cherrypick/data/manage`` by default, or ``MANAGE_DATA_DIR``).
"""

from __future__ import annotations

from pathlib import Path

from cherrypick.core import home as _home

PACKAGE = "manage"


def data_dir() -> Path:
    return _home.data_dir(PACKAGE, env="MANAGE_DATA_DIR")


def eval_path(session: str) -> Path:
    """One session's evaluation -- the only thing any surface reads."""
    return data_dir() / f"eval-{session}.json"


def snapshot_path(session: str) -> Path:
    """The broker snapshot the evaluation was made from, kept so it can be re-run under other rules."""
    return data_dir() / f"snapshot-{session}.json"


def entry_deltas_path() -> Path:
    """Each call's delta at entry, recorded once from the first full snapshot after its fill
    (entrydelta.py); never rewritten."""
    return data_dir() / "entry-deltas.json"


def trade_ids_path() -> Path:
    """Each trade's stable ID and the orders and legs it has held (tradeids.py); added to, never
    rewritten."""
    return data_dir() / "trade-ids.json"


def trade_records_path() -> Path:
    """Each real-account trade's entry facts and outcome (traderecord.py); added to, never rewritten."""
    return data_dir() / "trade-records.json"


def entry_plans_path() -> Path:
    """Each hand order's exit plan as it stood at entry (entryplan.py); added to, never rewritten."""
    return data_dir() / "entry-plans.json"


def exit_orders_path() -> Path:
    """Each closing order on a hand trade: placed, moved and how it ended (exitorders.py); added to,
    never rewritten. `read_through` is, for each account, the session the
    orchestrator's next history read starts from."""
    return data_dir() / "exit-orders.json"


def exit_plans_path(session: str) -> Path:
    """The exit plan of every trade in that day's income lists (exitplan.py)."""
    return data_dir() / f"exit-plans-{session}.json"


def marks_path(session: str) -> Path:
    """The newest quotes the session's snapshot was moved to (`remark`), while that snapshot stands."""
    return data_dir() / f"marks-{session}.json"

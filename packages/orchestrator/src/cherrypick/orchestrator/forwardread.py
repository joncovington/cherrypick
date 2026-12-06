"""A yearly study's forward read (#1771): the sessions after its declaration, read once.

A study under the yearly rule that passes its history is recorded `provisional`. Its later runs carry,
for each arm, the forward part's window (the backtest kit's `forward_window`): closed at the first
stored session by which the declared count of sessions is stored and the arm has entered the declared
count of trades, with its net over bills per session traded. Each arm whose history passed is read
against its history's `reference`, in the same unit, by `forwardcheck.judge` with the z's the rule
declares (`years.forward.kill_z`, `drift_z`):

- `collecting` while its window is not closed;
- `kill` at z at or under `kill_z`;
- `drift` at z at or under `drift_z`, or a mean at or under zero;
- `confirm` otherwise.

The row's read (`row_state`) waits until every such arm's window is closed, so it is taken once:

- any arm drifting: `drift`, which is for the user to decide; the row stays provisional;
- else any arm confirming: the row passes, and an arm killed beside it is named;
- else every arm is killed: the row fails.

Pure functions over the result document; `verdictstore.read_forward` records it.
"""

from __future__ import annotations

from . import forwardcheck as fc
from .forwardcheck import COLLECTING, CONFIRM, DRIFT, KILL

PASS = "pass"
#: The status a closed read gives the row; a drift leaves it provisional.
STATUS = {CONFIRM: "passed", KILL: "failed"}


def arm_reads(doc: dict) -> dict[str, dict]:
    """Each history-pass arm's read of its forward window: its state, and the window's last session,
    sessions and trades once it is closed. Raises KeyError or TypeError on a document that is not a
    yearly verdict block."""
    forward = doc["rule"]["years"]["forward"]
    spec = {"min_obs": 1, "kill_z": forward["kill_z"], "drift_z": forward["drift_z"]}
    out = {}
    for arm, a in doc["arms"].items():
        if a.get("verdict") != PASS:
            continue
        window = a["parts"][-1].get("window")
        if window is None:
            out[arm] = {"state": COLLECTING}
            continue
        if not isinstance(a.get("reference"), dict):
            raise TypeError(f"{arm}: a closed window with no history reference")
        obs = {str(i): v for i, v in enumerate(window["values"])}
        state = fc.judge(spec, obs, a["reference"])["state"]
        out[arm] = {"state": state, **{k: window[k] for k in ("through", "sessions", "n")}}
    return out


def row_state(reads: dict[str, dict]) -> str:
    """The row's read from its arms' (the module docstring); `collecting` with no arm to read."""
    states = {r["state"] for r in reads.values()}
    if not states or COLLECTING in states:
        return COLLECTING
    if DRIFT in states:
        return DRIFT
    return CONFIRM if CONFIRM in states else KILL


def _named(reads: dict[str, dict], state: str) -> str:
    return ", ".join(f"`{a}`" for a, r in reads.items() if r["state"] == state)


def outcome(reads: dict[str, dict], state: str) -> str:
    """The words a closed read adds to the row's outcome: no figures, and never the older
    "provisional" word."""
    if state == CONFIRM:
        killed = _named(reads, KILL)
        tail = f"; {killed} ran clearly below its history" if killed else ""
        return f"confirmed forward: {_named(reads, CONFIRM)}{tail}"
    if state == KILL:
        return f"failed forward: {_named(reads, KILL)} ran clearly below its history"
    return f"drifted forward: {_named(reads, DRIFT)} ran below its history; for the user to decide"

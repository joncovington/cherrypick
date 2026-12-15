"""An observation's result and rows from the shared kit (#2000): declared and run, never judged.

- `observation_doc`: the result in `cherrypick.core.observationresult`'s shape: the rule and the
  observation echoed, each arm's count and what is reported beside it, beside the licence note.
- `observation_rows_file`: each arm's trades under the fill `model` and, when given, `mid`, in one
  unjudged window over the run.
- `OBSERVED`: the kind `common.step` writes an observation as (these rows, the kit's observation
  writer).

Its own module, so a judged study is never stamped with the observation code. Stamped: a study that
imports it rests on what it imports (`studyversion.FOLLOWED`).
"""

from __future__ import annotations

from collections.abc import Callable

from cherrypick.backtest.study import common
from cherrypick.backtest.study import observation as kit_obs


def observation_doc(
    item: int,
    rule: dict,
    observation: dict,
    arms: common.Arms,
    report: Callable[[list[dict]], dict],
    inputs=None,
) -> dict:
    """An observation's result (`cherrypick.core.observationresult`): `rule` and `observation` echoed,
    each arm's count and `report` over its rows, beside the licence note. No verdict."""
    beside = {
        "licence": common.LICENSE,
        "item": item,
        "reported": {a: report(rows) for a, rows in arms.items()},
    }
    return kit_obs.result_doc(rule=rule, observation=observation, arms=arms, inputs=inputs, beside=beside)


def observation_rows_file(
    item: int, arms: common.Arms, doc: dict, mid: common.Arms | None = None
) -> list[dict]:
    """An observation's rows: each arm's trades under the fill `model` and, when given, `mid`, in one
    unjudged window over the run."""
    by_fill = common.by_fill(arms, mid)
    days = common.days_of(by_fill)
    windows = [{"key": "read", "from": days[0], "through": days[-1]}] if days else []
    return kit_obs.lines(study=f"item{item}", inputs=doc["inputs"], by_fill=by_fill, windows=windows)


OBSERVED = common.Kind(rows=observation_rows_file, write=kit_obs.write_result)

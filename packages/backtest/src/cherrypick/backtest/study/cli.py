"""A study script's command line (#2000): `plan` (a chain study only) and `study` (`--smoke`, `--out`).

Argument parsing only. It imports no cherrypick module, and the stamp counts it among the files
that cannot move a result (`orchestrator/studyversion.py`'s `NOT_RESULT_BEARING`), so an edit here
never marks a study's result stale. Everything that writes a byte of a result or its rows is in the
stamped kit modules: `common.step` and the source and kind a script hands it.
"""

from __future__ import annotations

import argparse


def parse(argv: list[str] | None, *, plan: bool, description: str | None = None) -> argparse.Namespace:
    """The step to run (`step`: `plan` or `study`), with `smoke` and `out`. `plan` is offered only to a
    study whose source plans (a chain study); a minute-store study has `study` alone."""
    ap = argparse.ArgumentParser(description=description)
    sub = ap.add_subparsers(dest="step", required=True)
    if plan:
        sub.add_parser("plan").add_argument("--out", default=None)
    st = sub.add_parser("study")
    st.add_argument("--out", default=None)
    st.add_argument("--smoke", action="store_true", help="run on the sample fetched so far")
    args = ap.parse_args(argv)
    args.smoke = getattr(args, "smoke", False)
    return args

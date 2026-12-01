"""Mark a recorded study's holdout as seen though its verdict did not read it (`verdictstore`).

    python tools/mark_holdout_seen.py item92 --why "its reported block covers the holdout" --dry-run
    python tools/mark_holdout_seen.py item92 --why "its reported block covers the holdout"

For a study whose result files hold figures from a holdout its verdict left unread (a reported block
over every row, a holdout report for every arm, a trade dump). The mark is `holdout_seen`, `{on, why}`,
on its register row on this machine: a re-test of the idea has no clean holdout, and the console's
report shows that study's design rows only. The verdict is untouched. The study must be recorded, the
reason is words with no figure, and a study is marked once.
"""

from __future__ import annotations

import argparse
import json
import sys


def main(argv: list[str] | None = None) -> int:
    from cherrypick.orchestrator import hypotheses, verdictstore

    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("study", help="the study's slug, e.g. item92")
    p.add_argument("--why", required=True, help="what in its files shows the holdout: words only")
    p.add_argument("--dry-run", action="store_true", help="print what would be marked; write nothing")
    a = p.parse_args(argv)
    if a.dry_run:
        row = next((h for h in hypotheses.load()["hypotheses"] if h.get("study") == a.study), None)
        state = row and {"status": row.get("status"), "holdout_seen": row.get("holdout_seen")}
        print(json.dumps({"study": a.study, "row": state, "why": a.why}, indent=1))
        return 0
    try:
        out = verdictstore.mark_holdout_seen(a.study, a.why)
    except verdictstore.Refused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

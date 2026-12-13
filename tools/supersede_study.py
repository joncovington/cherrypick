"""Name the item that replaced a closed study (`verdictstore.supersede`), or take that mark off.

    python tools/supersede_study.py item69 --by 121 --why "automations carry it" --retire --dry-run
    python tools/supersede_study.py item69 --by 121 --why "automations carry it" --retire
    python tools/supersede_study.py item69 --undo

The mark is `superseded_by`, `{by, on, why}`, on the study's register row on this machine. The board
shows "Replaced by item N." on the study and "replaces" on its successor. The row must be closed
(retired, failed or no verdict); `--retire` closes a declared row as retired in the same write. The
reason is words with no figure, a study is marked once, and `--undo` removes the mark and leaves the
status as it is. The register is copied beside itself before a mark is written.
"""

from __future__ import annotations

import argparse
import json
import sys


def main(argv: list[str] | None = None) -> int:
    from cherrypick.orchestrator import hypotheses, verdictstore

    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("study", help="the replaced study's slug, e.g. item69")
    p.add_argument("--by", type=int, help="the item number that replaced it")
    p.add_argument("--why", help="why it was replaced: words only")
    p.add_argument("--retire", action="store_true", help="close a declared row as retired in the same write")
    p.add_argument("--undo", action="store_true", help="take the mark off; the status stays")
    p.add_argument("--dry-run", action="store_true", help="print what would change; write nothing")
    a = p.parse_args(argv)
    if not a.undo and (a.by is None or a.why is None):
        p.error("--by and --why are required unless --undo")
    if a.dry_run:
        row = next((h for h in hypotheses.load()["hypotheses"] if h.get("study") == a.study), None)
        state = row and {"status": row.get("status"), "superseded_by": row.get("superseded_by")}
        plan = {"undo": True} if a.undo else {"by": a.by, "why": a.why, "retire": a.retire}
        print(json.dumps({"study": a.study, "row": state, "change": plan}, indent=1))
        return 0
    try:
        out = (
            verdictstore.unsupersede(a.study)
            if a.undo
            else verdictstore.supersede(a.study, a.by, a.why, retire=a.retire)
        )
    except verdictstore.Refused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

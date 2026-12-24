"""`read automation-specs`: the automation each finished Builder result ran, for the automations module's
readiness read. A result file exists only once its run has finished.

Each row is the run's name, when it was generated, its sizing, whether it is licensed and the automation
the result stored (the person's own config). Nothing a run measured is read out: no trade, net or
summary.
"""

from __future__ import annotations

import json
import re

from . import paths

#: `builder-<automation>-<YYMMDDHHMM>.json`, the name the Builder gives a run it queues.
FILE = re.compile(r"^builder-(?P<name>[a-z0-9][a-z0-9-]{1,47})-\d{10}\.json$")
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,47}$")
ONE_CONTRACT = "one_contract"


def automation_specs(name: str | None = None) -> dict:
    """{specs: {automation: [row, newest first]}, unreadable: [file names]}. With `name`, that
    automation's results only. A result that does not hold its automation is listed with
    `automation: None`; a file that does not parse goes in `unreadable`."""
    if name is not None and not NAME.match(name):
        return {"ok": False, "error": "name must be an automation's name"}
    specs: dict[str, list[dict]] = {}
    unreadable: list[str] = []
    for licensed in (False, True):
        folder = paths.automations_dir(licensed)
        if not folder.is_dir():
            continue
        for p in sorted(folder.glob("builder-*.json")):
            m = FILE.fullmatch(p.name)
            if m is None or (name is not None and m.group("name") != name):
                continue
            try:
                doc = json.loads(p.read_text(encoding="utf-8"))
                if not isinstance(doc, dict) or not isinstance(doc.get("name"), str):
                    raise ValueError("not a result")
            except (OSError, ValueError, TypeError):
                unreadable.append(p.name)
                continue
            arms = doc.get("arms")
            stored = arms.get(m.group("name")) if isinstance(arms, dict) else None
            specs.setdefault(m.group("name"), []).append(
                {
                    "run": doc["name"],
                    "generated_at": doc.get("generated_at"),
                    "sizing": ONE_CONTRACT if doc.get("sizing") == ONE_CONTRACT else "as_saved",
                    "licensed": bool(doc.get("licensed", licensed)) or licensed,
                    "automation": stored if isinstance(stored, dict) else None,
                }
            )
    for rows in specs.values():
        rows.sort(key=lambda r: (str(r["generated_at"] or ""), r["run"]), reverse=True)
    return {"ok": True, "specs": dict(sorted(specs.items())), "unreadable": sorted(unreadable)}

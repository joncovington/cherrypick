"""The module reads a page waits on run with their child kept off Windows power throttling.

The console keeps the python it starts off throttling, but that does not pass down to a python its child
starts, and a windowless one runs CPU-bound work several times slower while throttled.
"""

from __future__ import annotations

import sys

import pytest
from cherrypick.core import procs

from cherrypick.orchestrator import automationedit, livearm

READS = {
    "live arm status": (livearm, lambda: livearm.run_module_status({})),
    "automations cli": (automationedit, lambda: automationedit.run_module_cli({}, "groups-view", {"a": 1})),
}


@pytest.fixture
def child(monkeypatch, tmp_path):
    """Stand a real child in for the module's CLI: it answers with what it read on stdin."""
    script = tmp_path / "child.py"
    script.write_text(
        "import json, sys; print(json.dumps({'ok': True, 'stdin': sys.stdin.read()}))", encoding="utf-8"
    )
    freed: list[int] = []
    monkeypatch.setattr(procs, "never_throttle_child", lambda proc: freed.append(proc.pid) or True)
    real = procs.subprocess.Popen
    monkeypatch.setattr(
        procs.subprocess, "Popen", lambda argv, **kw: real([sys.executable, str(script)], **kw)
    )
    return freed


@pytest.mark.parametrize("name", READS)
def test_the_child_is_kept_off_throttling_and_its_answer_read(name, child, monkeypatch, tmp_path):
    module, read = READS[name]
    monkeypatch.setattr(module.cfgmod, "module_root", lambda *_a: tmp_path)
    answer = read()
    assert answer is not None and answer["ok"] is True
    assert len(child) == 1
    if name == "automations cli":
        assert answer["stdin"] == '{"a": 1}'

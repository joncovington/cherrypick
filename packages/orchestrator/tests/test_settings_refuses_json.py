"""`settings --json` refuses instead of starting the server: a caller asking for JSON wants an answer,
not a foreground web editor and a browser window."""

import json
from types import SimpleNamespace

import pytest

from cherrypick import cli
from cherrypick.orchestrator import settings_serve


def test_settings_with_json_refuses_without_serving(monkeypatch, capsys):
    served = []
    monkeypatch.setattr(settings_serve, "serve", lambda *a, **k: served.append(1) or {"ok": True})
    args = SimpleNamespace(json=True, organize=None, apply=False, host=None, port=None, no_browser=False)
    with pytest.raises(SystemExit) as exc:
        cli.cmd_settings({}, args)
    assert exc.value.code == 1
    assert served == []
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False and out["code"] == "json_unsupported"

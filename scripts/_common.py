"""Helpers more than one script in this directory carries, kept in one copy.

Not a package and not importable by a module: a script reaches it by putting its own directory on
`sys.path` (the tests load scripts by file path, where the directory is not on it already). Every
helper here takes what used to be a script global -- the prompt, the notifier source, the state
file -- as a parameter, so a script's behaviour is exactly what it was with the helper inline.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

# Windows: run the console child (`claude`) without popping a window when the scheduler runs this
# windowless. 0 elsewhere, the subprocess default.
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def tool_fence(allowed: list[str]) -> list[str]:
    """The CLI arguments that leave the agent exactly `allowed` built-in tools and nothing else.

    An ALLOW-list (2026-10-27). A deny-list of acting tools still left Read, Glob and Grep -- the whole
    of `~/.cherrypick` -- plus WebFetch and every MCP server in the user's own settings, to an agent
    whose input includes fetched headlines. `--strict-mcp-config` with an empty server list drops
    every MCP server, `--disable-slash-commands` drops skills, and `--tools` names the built-ins: an
    empty value is none at all. `--tools` goes last: an empty argument is the one a Windows .cmd shim
    could mangle, and at the end of argv a dropped value cannot swallow the flag after it. Same fence
    as `claude_json_argv` uses, which is this with nothing allowed.

    `--allowedTools` grants the same tools: `--tools` only makes a tool available, and a headless run
    refuses one that asks permission (WebFetch) unless it is granted here.

    `--setting-sources=` loads no settings file at all (user, project or local), so a call inherits no
    advisor model, hook, plugin or permission from the person's own Claude Code settings: an advisor
    named there was asked on every scout run and cost more than the answer. One token, so a shim that
    drops an empty argument cannot swallow the flag after it."""
    grant = ["--allowedTools", ",".join(allowed)] if allowed else []
    return [
        "--setting-sources=",
        "--strict-mcp-config",
        "--mcp-config",
        '{"mcpServers": {}}',
        "--disable-slash-commands",
        *grant,
        "--tools",
        ",".join(allowed),
    ]


def _spawn(argv: list[str], *, label: str, timeout: int, payload: str | None = None):
    """Run `argv` headless with `payload` on stdin: (the finished process, None) or (None, why). Never
    raises. UTF-8 explicitly: `text=True` alone decodes with the LOCALE encoding, which is cp1252 on
    Windows -- so every em dash a model emits came back as mojibake and was then written out
    faithfully as UTF-8, baking the corruption into the note."""
    try:
        proc = subprocess.run(
            argv,
            input=payload,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        return None, f"{label} timed out after {timeout}s"
    except Exception as exc:  # noqa: BLE001 -- a note is never worth raising over
        return None, f"{type(exc).__name__}: {exc}"
    return proc, None


def _claude(argv_for, payload: str, timeout: int) -> tuple[str | None, str | None]:
    """`claude` with the argv `argv_for(exe)` builds: (its stdout, None) or (None, why)."""
    exe = shutil.which("claude")
    if not exe:
        return None, "claude not on PATH"
    proc, error = _spawn(argv_for(exe), label="claude", timeout=timeout, payload=payload)
    if error:
        return None, error
    if proc.returncode != 0:
        return None, (proc.stderr or "")[:500] or f"claude exited {proc.returncode}"
    return proc.stdout, None


def run_claude(payload: str, *, prompt: str, tools: list[str], timeout: int) -> tuple[str | None, str | None]:
    """`claude -p <prompt>` over `payload` on stdin, with only `tools` available (`tool_fence`).
    Returns (text, None) or (None, why); never raises -- a narrative is never worth raising over."""
    out, error = _claude(lambda exe: [exe, "-p", prompt, *tool_fence(tools)], payload, timeout)
    if error:
        return None, error
    text = (out or "").strip()
    return (text, None) if text else (None, "claude returned nothing")


def run_json(
    argv: list[str], *, label: str, timeout: int, payload: str | None = None
) -> tuple[dict | None, str | None]:
    """Run one command that answers with a single JSON object, `payload` on its stdin when given:
    (that object, None) or (None, why). Never raises. `label` names the command in the why. A command
    that exits non-zero is still read: the suite's verbs answer a refusal as JSON with `ok` false."""
    proc, error = _spawn(argv, label=label, timeout=timeout, payload=payload)
    if error:
        return None, error
    if proc.returncode != 0 and not (proc.stdout or "").strip():
        return None, f"{label} exited {proc.returncode}: {(proc.stderr or '')[-500:]}"
    try:
        doc = json.loads(proc.stdout or "{}")
    except ValueError:
        return None, f"{label} returned no JSON: {(proc.stderr or proc.stdout or '')[:500]}"
    return (doc, None) if isinstance(doc, dict) else (None, f"{label} returned no JSON object")


def claude_json_argv(exe: str, prompt: str, model: str | None, tools: tuple[str, ...] = ()) -> list[str]:
    """The fenced invocation whose reply names the model that answered: only `tools` (`tool_fence`;
    none at all by default), the model from config when one is named (no model id is hardcoded
    anywhere in this suite), and `--output-format json`, which wraps the reply with its `modelUsage`."""
    argv = [exe, "-p", prompt]
    if model:
        argv += ["--model", model]
    return [*argv, "--output-format", "json", *tool_fence(list(tools))]


def _answering(usage: dict, model: str | None) -> str | None:
    """The `modelUsage` entry that answered: the one the asked-for name picks out (the id itself, or an
    alias such as `sonnet` inside it), else the most expensive. A tool's own model can cost more than
    the answer, so cost alone names the wrong one whenever a name was asked for."""
    if not usage:
        return None
    if model:
        wanted = model.strip().lower()
        hits = [m for m in usage if m.lower() == wanted] or [m for m in usage if wanted in m.lower()]
        if len(hits) == 1:
            return hits[0]
    return max(usage, key=lambda m: float((usage[m] or {}).get("costUSD") or 0.0))


def parse_claude_json(stdout: str, model: str | None = None) -> tuple[str | None, str | None]:
    """(reply text, resolved model id). `--output-format json` wraps the reply in one object whose
    `result` is the text and whose `modelUsage` is keyed by the exact model id; an older CLI, or a
    shim, may still print bare text, which is accepted as the reply with no id.

    `modelUsage` also carries the CLI's own housekeeping calls (Haiku, from 2026-10-06), which can
    out-produce the answer in output tokens on a short reply, so the id is the entry that cost the
    most."""
    text = (stdout or "").strip()
    if not text:
        return None, None
    try:
        obj = json.loads(text)
    except ValueError:
        return text, None
    if not isinstance(obj, dict) or "result" not in obj:
        return text, None
    reply = obj.get("result")
    reply = reply.strip() if isinstance(reply, str) else None
    usage = obj.get("modelUsage")
    return (reply or None), _answering(usage if isinstance(usage, dict) else {}, model)


def _num(v) -> float | int:
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def parse_claude_usage(stdout: str) -> dict | None:
    """What one `--output-format json` call reported it used: its cost in dollars (the CLI's own figure,
    at list prices), its turns, its web searches, and per model the tokens, searches and cost. Only
    these numbers are kept; None when the output is not the CLI's JSON object.

    Searches are counted per model (`webSearchRequests`): the built-in web tools leave the top-level
    `server_tool_use` at zero. The CLI reports no count of web fetches anywhere, so none is kept."""
    try:
        obj = json.loads((stdout or "").strip())
    except ValueError:
        return None
    if not isinstance(obj, dict) or "result" not in obj:
        return None
    models = obj.get("modelUsage") if isinstance(obj.get("modelUsage"), dict) else {}
    models = {name: u for name, u in models.items() if isinstance(u, dict)}
    return {
        "cost_usd": _num(obj.get("total_cost_usd")),
        "turns": _num(obj.get("num_turns")),
        "web_searches": sum(_num(u.get("webSearchRequests")) for u in models.values()),
        "models": {
            str(name): {
                "input_tokens": _num(u.get("inputTokens")),
                "output_tokens": _num(u.get("outputTokens")),
                "cache_read_tokens": _num(u.get("cacheReadInputTokens")),
                "cache_creation_tokens": _num(u.get("cacheCreationInputTokens")),
                "web_searches": _num(u.get("webSearchRequests")),
                "cost_usd": _num(u.get("costUSD")),
            }
            for name, u in models.items()
        },
    }


def run_claude_json_usage(
    payload: str, *, prompt: str, model: str | None, timeout: int, tools: tuple[str, ...] = ()
) -> tuple[str | None, str | None, str | None, dict | None]:
    """`run_claude_json`, with what the call reported it used (`parse_claude_usage`) as a fourth item."""
    out, error = _claude(lambda exe: claude_json_argv(exe, prompt, model, tools), payload, timeout)
    if error:
        return None, None, error, None
    usage = parse_claude_usage(out)
    reply, model_id = parse_claude_json(out, model)
    if reply is None:
        return None, model_id, "claude returned nothing", usage
    return reply, model_id, None, usage


def run_claude_json(
    payload: str, *, prompt: str, model: str | None, timeout: int, tools: tuple[str, ...] = ()
) -> tuple[str | None, str | None, str | None]:
    """`claude_json_argv` over `payload` on stdin: (reply, resolved model id, error), exactly one of
    reply and error set. Never raises: a model's answer is never worth raising over."""
    reply, model_id, error, _ = run_claude_json_usage(
        payload, prompt=prompt, model=model, timeout=timeout, tools=tools
    )
    return reply, model_id, error


def warn(source: str, title: str, message: str) -> bool:
    """Print a WARNING to stderr, then best-effort send it through the orchestrator's notifier as
    `source`. A missing orchestrator or notify config costs the message, never the run. Whether it was
    delivered, as `notify` says."""
    print(f"WARNING: {title}\n{message}", file=sys.stderr)
    return notify("WARNING", source, title, message)


def notify(level: str, source: str, title: str, message: str) -> bool:
    """Best-effort send through the orchestrator's notifier; a missing config costs the message. Whether
    it reached anyone (`notifier.delivered`)."""
    try:
        from cherrypick.notify.notifier import Notifier, delivered
        from cherrypick.orchestrator import config as cfgmod

        sent = Notifier(cfgmod.load_config().get("notify")).notify(level, source, title, message)
        return delivered(sent)
    except Exception:  # noqa: BLE001
        return False


def cooldown_until(state_path: Path) -> datetime | None:
    """The `cooldown_until` a collector's state file records, or None (absent, unreadable, unset)."""
    try:
        raw = json.loads(state_path.read_text(encoding="utf-8")).get("cooldown_until")
        return datetime.fromisoformat(raw) if raw else None
    except (OSError, ValueError):
        return None


def start_cooldown(state_path: Path, reason: str, cooldown: timedelta) -> None:
    """Record a cooldown of `cooldown` from now, and why, in a collector's state file."""
    until = datetime.now(UTC) + cooldown
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps({"cooldown_until": until.isoformat(), "reason": reason}, indent=2), encoding="utf-8"
    )


def load_dated(store: Path, prefix: str, session: str) -> dict | None:
    """`<store>/<prefix>-<session>.json`, or None when it is missing or unreadable."""
    try:
        return json.loads((store / f"{prefix}-{session}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def trend_context(session: str, count: int, load) -> list[dict]:
    """The `count` days before `session` that `load` finds, oldest first. Best-effort: a missing
    day is simply not context."""
    out = []
    try:
        day = date.fromisoformat(session)
    except ValueError:
        return out
    for back in range(count, 0, -1):
        prior = load((day - timedelta(days=back)).isoformat())
        if prior:
            out.append(prior)
    return out

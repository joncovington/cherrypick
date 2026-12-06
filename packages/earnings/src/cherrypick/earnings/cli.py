"""earnings' read-side CLI, for the console: `python -m cherrypick.earnings.cli <verb>`.

    arm-settings  each registered strategy's settings in words, as an arm, for the console's Compare › settings

Read-only, and it prints JSON. The paper loop has its own argv (`python -m cherrypick.earnings.paper_loop`).
"""

from __future__ import annotations

import argparse
import json
from datetime import date

from cherrypick.earnings import paths


def load_config(path: str | None = None) -> dict:
    """The config at `path`, else the one the harness reads (`paths.config_path`), as the file holds it."""
    with open(path or paths.config_path(), encoding="utf-8") as f:
        return json.load(f)


def _print(obj) -> int:
    print(json.dumps(obj, indent=2, default=str))
    return 0


def cmd_arm_settings(args) -> int:
    from cherrypick.earnings import armwords

    return _print(armwords.read(args.config, args.session))


def _session(text: str) -> str:
    """An ISO date, refused otherwise: the harness's dates compare as ISO text."""
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an ISO date: {text}") from None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cherrypick.earnings.cli", description=__doc__.splitlines()[0])
    parser.add_argument("--config", help="the config file to read (default: the one the harness reads)")
    sub = parser.add_subparsers(dest="verb", required=True)
    verb = sub.add_parser("arm-settings", help="each strategy's settings in words")
    verb.add_argument(
        "--session", type=_session, help="the ISO date whose state to show (default: today in Eastern)"
    )
    verb.set_defaults(func=cmd_arm_settings)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

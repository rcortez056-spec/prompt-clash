"""Command-line interface."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .core import SEVERITY_RANK, analyze
from .report import render_text, to_dict

EXIT_OK = 0
EXIT_CONFLICTS = 1
EXIT_ERROR = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="prompt-clash",
        description="Find instructions that contradict each other inside a system prompt.",
    )
    parser.add_argument("files", nargs="+", help="prompt file(s) to scan; use - for stdin")
    parser.add_argument(
        "--format", choices=("text", "json"), default="text", help="report format (default: text)"
    )
    parser.add_argument(
        "--fail-on",
        choices=("high", "medium", "low", "never"),
        default="medium",
        help="exit 1 when a conflict at or above this severity is found (default: medium)",
    )
    parser.add_argument("--no-color", action="store_true", help="disable colored output")
    parser.add_argument("--version", action="version", version=f"prompt-clash {__version__}")
    return parser


def _use_color(args: argparse.Namespace) -> bool:
    return not args.no_color and "NO_COLOR" not in os.environ and sys.stdout.isatty()


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)

    results = []
    for path in args.files:
        try:
            text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            print(f"prompt-clash: cannot read {path}: {error}", file=sys.stderr)
            return EXIT_ERROR
        results.append(("<stdin>" if path == "-" else path, analyze(text)))

    if args.format == "json":
        payload = [to_dict(name, report) for name, report in results]
        print(json.dumps(payload[0] if len(payload) == 1 else payload, indent=2))
    else:
        color = _use_color(args)
        print("\n\n".join(render_text(name, report, color) for name, report in results))

    if args.fail_on == "never":
        return EXIT_OK
    threshold = SEVERITY_RANK[args.fail_on]
    failing = any(
        SEVERITY_RANK[finding.severity] <= threshold
        for _, report in results
        for finding in report.findings
    )
    return EXIT_CONFLICTS if failing else EXIT_OK

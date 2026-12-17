"""Render a Report as text or JSON."""

from __future__ import annotations

from typing import Any, Dict

from .core import Finding, Report, Statement

KIND_LABELS = {
    "always-vs-never": "always vs never",
    "limits": "conflicting limits",
    "output-format": "output format",
    "language": "reply language",
    "tone": "tone",
    "length-style": "short vs detailed",
}
_COLORS = {"high": "31", "medium": "33", "low": "2"}


def _paint(text: str, code: str, color: bool) -> str:
    return f"\033[{code}m{text}\033[0m" if color else text


def _clip(text: str, width: int = 72) -> str:
    return text if len(text) <= width else text[: width - 3] + "..."


def summary_counts(report: Report) -> Dict[str, int]:
    counts = {"high": 0, "medium": 0, "low": 0}
    for finding in report.findings:
        counts[finding.severity] += 1
    return counts


def render_text(name: str, report: Report, color: bool = False) -> str:
    total = len(report.findings)
    lines = []
    if total == 0:
        lines.append(f"{name}: {len(report.statements)} statements scanned, no conflicts found")
        return "\n".join(lines)

    counts = summary_counts(report)
    parts = [f"{counts[s]} {s}" for s in ("high", "medium", "low") if counts[s]]
    lines.append(
        f"{name}: {len(report.statements)} statements scanned, "
        f"{total} conflict{'' if total == 1 else 's'} ({', '.join(parts)})"
    )
    for index, finding in enumerate(report.findings, start=1):
        tag = _paint(f"[{finding.severity.upper()}]", _COLORS[finding.severity], color)
        lines.append("")
        lines.append(f"{index:>2}. {tag} {KIND_LABELS.get(finding.kind, finding.kind)}")
        lines.append(f"      line {finding.first.line:<4} {_clip(finding.first.text)}")
        lines.append(f"      line {finding.second.line:<4} {_clip(finding.second.text)}")
        lines.append(f"      -> {finding.message}")
    return "\n".join(lines)


def _statement_dict(statement: Statement) -> Dict[str, Any]:
    return {"line": statement.line, "text": statement.text}


def _finding_dict(finding: Finding) -> Dict[str, Any]:
    return {
        "kind": finding.kind,
        "severity": finding.severity,
        "message": finding.message,
        "first": _statement_dict(finding.first),
        "second": _statement_dict(finding.second),
    }


def to_dict(name: str, report: Report) -> Dict[str, Any]:
    return {
        "file": name,
        "statements": len(report.statements),
        "summary": summary_counts(report),
        "conflicts": [_finding_dict(f) for f in report.findings],
    }

import json
import re
from pathlib import Path

from prompt_clash import __version__
from prompt_clash.cli import main

ROOT = Path(__file__).resolve().parent.parent
MESSY = str(ROOT / "examples" / "messy_prompt.txt")
CLEAN = str(ROOT / "examples" / "clean_prompt.txt")


def test_messy_example_exits_1_and_lists_every_kind(capsys):
    assert main([MESSY, "--no-color"]) == 1
    out = capsys.readouterr().out
    for label in (
        "conflicting limits",
        "reply language",
        "always vs never",
        "short vs detailed",
        "tone",
        "output format",
    ):
        assert label in out
    assert "7 conflicts (4 high, 3 medium)" in out


def test_clean_example_exits_0(capsys):
    assert main([CLEAN]) == 0
    assert "no conflicts found" in capsys.readouterr().out


def test_json_output_is_valid(capsys):
    assert main([MESSY, "--format", "json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["summary"] == {"high": 4, "medium": 3, "low": 0}
    assert data["conflicts"][0]["first"]["line"] < data["conflicts"][0]["second"]["line"]


def test_fail_on_never_always_exits_0(capsys):
    assert main([MESSY, "--fail-on", "never"]) == 0


def test_fail_on_high_ignores_lower_severities(tmp_path, capsys):
    prompt = tmp_path / "p.txt"
    prompt.write_text("Be professional.\nSound conversational.\n", encoding="utf-8")
    assert main([str(prompt), "--fail-on", "medium"]) == 0
    assert main([str(prompt), "--fail-on", "low"]) == 1


def test_missing_file_exits_2(capsys):
    assert main(["does-not-exist.txt"]) == 2
    assert "cannot read" in capsys.readouterr().err


def test_stdin(monkeypatch, capsys):
    import io

    monkeypatch.setattr("sys.stdin", io.StringIO("Always cite sources.\nNever cite sources.\n"))
    assert main(["-", "--no-color"]) == 1
    assert "<stdin>" in capsys.readouterr().out


def test_version_matches_pyproject():
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(rf'^version = "{re.escape(__version__)}"$', pyproject, re.M)

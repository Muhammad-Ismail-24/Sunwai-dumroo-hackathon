"""Exercise command discovery with an unfinished module."""

import sys
from pathlib import Path

import pytest

from sunwai import cli, commands


def test_cli_skips_broken_module(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "broken.py").write_text('raise RuntimeError("unfinished")\n', encoding="utf-8")
    (tmp_path / "test_plugin.py").write_text(
        "def add_commands(subparsers):\n"
        '    command = subparsers.add_parser("hello")\n'
        '    command.set_defaults(func=lambda args: print("hello"))\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(commands, "__path__", [str(tmp_path)])
    try:
        with pytest.raises(SystemExit) as exit_info:
            cli.main(["--help"])
        assert exit_info.value.code == 0
        help_output = capsys.readouterr()
        assert "hello" in help_output.out
        assert "Warning: could not load sunwai.commands.broken: unfinished" in help_output.err
        assert cli.main(["hello"]) == 0
        assert capsys.readouterr().out.strip() == "hello"
    finally:
        sys.modules.pop("sunwai.commands.test_plugin", None)

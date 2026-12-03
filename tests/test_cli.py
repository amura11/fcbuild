from __future__ import annotations

import pytest

from fcbuild import __version__
from fcbuild.cli import EXIT_FAILURE, EXIT_USAGE, main


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_no_command_is_a_usage_error() -> None:
    assert main([]) == EXIT_USAGE


def test_unknown_command_is_a_usage_error() -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["frobnicate"])
    assert exit_info.value.code == EXIT_USAGE


@pytest.mark.parametrize("argv", [["verify"], ["build", "enclosure:small"], ["list"],
                                  ["inspect", "x.FCStd"]])
def test_stub_commands_report_not_implemented(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(argv) == EXIT_FAILURE
    assert "not implemented yet" in capsys.readouterr().err

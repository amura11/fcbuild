from __future__ import annotations

import stat
import sys
from pathlib import Path

import pytest

from fcbuild.freecad_locator import FreeCADNotFoundError, locate_freecad


def fake(tmp_path: Path, name: str = "FreeCADCmd", version: str = "1.0.2") -> Path:
    script = tmp_path / name
    script.write_text(f"#!{sys.executable}\nprint('FreeCAD {version} Revision: 1')\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return script


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FCBUILD_FREECAD", raising=False)
    monkeypatch.setenv("PATH", "")


def test_flag_beats_env_and_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "a").mkdir()
    flag = fake(tmp_path / "a", version="1.0.1")
    other = tmp_path / "b"
    other.mkdir()
    monkeypatch.setenv("FCBUILD_FREECAD", str(fake(other, version="1.0.9")))
    install = locate_freecad(flag)
    assert (install.source, install.version) == ("flag", "1.0.1")


def test_env_var_is_used_when_there_is_no_flag(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FCBUILD_FREECAD", str(fake(tmp_path)))
    assert locate_freecad().source == "env"


def test_path_search_finds_either_spelling(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake(tmp_path, "freecadcmd")
    monkeypatch.setenv("PATH", str(tmp_path))
    assert locate_freecad().source == "path"


@pytest.mark.parametrize("how", ["flag", "env"])
def test_named_but_unusable_is_an_error_not_a_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    fake(tmp_path, "freecadcmd")
    monkeypatch.setenv("PATH", str(tmp_path))  # a perfectly good install is on PATH
    bad = tmp_path / "missing"
    if how == "env":
        monkeypatch.setenv("FCBUILD_FREECAD", str(bad))
    with pytest.raises(FreeCADNotFoundError, match="not an executable file"):
        locate_freecad(bad if how == "flag" else None)


def test_unreadable_version_is_an_error(tmp_path: Path) -> None:
    script = tmp_path / "FreeCADCmd"
    script.write_text(f"#!{sys.executable}\nprint('not what we expected')\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    with pytest.raises(FreeCADNotFoundError, match="version"):
        locate_freecad(script)

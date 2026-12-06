"""The zipapp, install.sh and self-update, exercised for real (no network: file:// releases)."""

from __future__ import annotations

import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).parent / "fixtures"
SHELL = shutil.which("sh") or "/bin/sh"


def load_builder() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build_zipapp", ROOT / "scripts" / "build_zipapp.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BUILDER = load_builder()


@pytest.fixture(scope="session")
def pyz(tmp_path_factory: pytest.TempPathFactory) -> Path:
    output = tmp_path_factory.mktemp("zipapp") / "fcbuild.pyz"
    BUILDER.build(output)
    return output


def isolated(*arguments: str | Path, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    """Run a pyz with -I -S: no site-packages, so only the vendored libraries can satisfy imports."""
    return subprocess.run([sys.executable, "-I", "-S", *map(str, arguments)], capture_output=True,
                          text=True, cwd=cwd, check=False)


# --- the zipapp ----------------------------------------------------------------------------

def test_zipapp_runs_with_only_its_vendored_dependencies(pyz: Path) -> None:
    result = isolated(pyz, "--version")
    assert result.returncode == 0 and result.stdout.startswith("fcbuild ")


def test_zipapp_contents(pyz: Path) -> None:
    with zipfile.ZipFile(pyz) as archive:
        names = set(archive.namelist())
    assert {"__main__.py", "fcbuild/cli.py", "fcbuild/fcbuild.schema.json", "fcbuild/_install.sh",
            "fcbuild/worker/driver.py", "yaml/__init__.py", "fastjsonschema/__init__.py"} <= names
    assert not [name for name in names if name.endswith((".so", ".pyc", ".pyd"))]
    assert pyz.stat().st_size < 300_000


def test_zipapp_is_reproducible(pyz: Path, tmp_path: Path) -> None:
    again = tmp_path / "fcbuild.pyz"
    BUILDER.build(again)
    assert again.read_bytes() == pyz.read_bytes()
    assert (tmp_path / "SHA256SUMS").read_text() == f"{hashlib.sha256(pyz.read_bytes()).hexdigest()}  fcbuild.pyz\n"


def test_zipapp_exit_codes_propagate(pyz: Path, tmp_path: Path) -> None:
    assert isolated(pyz, "list", cwd=tmp_path).returncode == 2  # no fcbuild.yaml
    assert isolated(pyz, "--config", FIXTURES / "fcbuild.yaml", "verify", "--level", "schema").returncode == 0


def test_zipapp_lists_the_design_doc_example(pyz: Path) -> None:
    result = isolated(pyz, "--config", FIXTURES / "fcbuild.yaml", "list")
    assert result.returncode == 0 and len(result.stdout.splitlines()) == 21


def test_zipapp_builds_with_real_freecad(pyz: Path, tmp_path: Path, freecad: object) -> None:
    """The worker package is staged out of the zip and run by FreeCAD."""
    (tmp_path / "fcbuild.yaml").write_text(
        f"version: 1\nbuilds:\n  part:\n    source: {FIXTURES / 'sample.FCStd'}\n"
        "    outputs: {objects: [Body], formats: [stl]}\n")
    result = isolated(pyz, "build", cwd=tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "build/part/default/Body.stl").stat().st_size > 0


def test_zipapp_inspects_with_real_freecad(pyz: Path, freecad: object) -> None:
    result = isolated(pyz, "inspect", FIXTURES / "sample.FCStd")
    assert result.returncode == 0 and "Spreadsheet.Width" in result.stdout


# --- install.sh ----------------------------------------------------------------------------

class Sandbox:
    """A fake HOME, a fake checkout (install.sh plus a built dist/) and a file:// release server."""

    def __init__(self, tmp_path: Path, pyz: Path) -> None:
        self.home = tmp_path / "home"
        self.home.mkdir()
        self.checkout = tmp_path / "checkout"
        (self.checkout / "dist").mkdir(parents=True)
        shutil.copy(ROOT / "install.sh", self.checkout / "install.sh")
        shutil.copy(pyz, self.checkout / "dist" / "fcbuild.pyz")
        shutil.copy(pyz.parent / "SHA256SUMS", self.checkout / "dist" / "SHA256SUMS")
        self.releases = tmp_path / "releases"
        self.tmp_path = tmp_path

    @property
    def link(self) -> Path:
        return self.home / ".local" / "bin" / "fcbuild"

    @property
    def data(self) -> Path:
        return self.home / ".local" / "share" / "fcbuild"

    def env(self, **extra: str) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k not in ("XDG_DATA_HOME", "FCBUILD_BIN_DIR")}
        env.update(HOME=str(self.home), FCBUILD_RELEASES_URL=self.releases.as_uri(), **extra)
        return env

    def install(self, *arguments: str, script: Path | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run([SHELL, str(script or self.checkout / "install.sh"), *arguments],
                              capture_output=True, text=True, env=self.env(), check=False)

    def publish(self, version: str, latest: bool = False, tamper: bool = False) -> None:
        """Put a release of `version` on the file:// server (and as 'latest' if asked)."""
        built = self.tmp_path / f"built-{version}"
        BUILDER.build(built / "fcbuild.pyz", version=version)
        if tamper:
            (built / "fcbuild.pyz").write_bytes((built / "fcbuild.pyz").read_bytes() + b"# evil\n")
        targets = [self.releases / "download" / f"v{version}"]
        if latest:
            targets.append(self.releases / "latest" / "download")
        for target in targets:
            target.mkdir(parents=True, exist_ok=True)
            shutil.copy(built / "fcbuild.pyz", target / "fcbuild.pyz")
            shutil.copy(built / "SHA256SUMS", target / "SHA256SUMS")

    def installed_version(self) -> str:
        result = subprocess.run([str(self.link), "--version"], capture_output=True, text=True,
                                env=self.env(), check=False)
        return result.stdout.strip()


@pytest.fixture
def sandbox(tmp_path: Path, pyz: Path) -> Sandbox:
    return Sandbox(tmp_path, pyz)


def test_install_local(sandbox: Sandbox) -> None:
    result = sandbox.install("--local")
    assert result.returncode == 0, result.stderr
    version = result.stdout.split("installed fcbuild ")[1].split(":")[0]
    assert sandbox.link.is_symlink()
    assert sandbox.link.resolve() == (sandbox.data / version / "fcbuild.pyz").resolve()
    assert sandbox.installed_version() == f"fcbuild {version}"
    assert os.access(sandbox.data / version / "fcbuild.pyz", os.X_OK)


def test_install_pinned_and_latest_from_a_release_server(sandbox: Sandbox) -> None:
    sandbox.publish("7.0.0")
    sandbox.publish("7.1.0", latest=True)
    assert sandbox.install("--version", "7.0.0").returncode == 0
    assert sandbox.installed_version() == "fcbuild 7.0.0"
    assert sandbox.install("--version=v7.1.0").returncode == 0  # a leading v is fine
    assert sandbox.installed_version() == "fcbuild 7.1.0"
    # both versions stay on disk: switching versions only moves the symlink
    assert sorted(p.name for p in sandbox.data.iterdir()) == ["7.0.0", "7.1.0"]
    assert sandbox.install("--version", "7.0.0").returncode == 0
    assert sandbox.installed_version() == "fcbuild 7.0.0"
    assert sandbox.install().returncode == 0  # no version: latest
    assert sandbox.installed_version() == "fcbuild 7.1.0"


def test_install_rejects_a_tampered_download(sandbox: Sandbox) -> None:
    sandbox.publish("7.0.0", tamper=True)
    result = sandbox.install("--version", "7.0.0")
    assert result.returncode == 1 and "checksum mismatch" in result.stderr
    assert not sandbox.link.exists() and not sandbox.data.exists()


def test_install_rejects_a_download_that_is_not_the_requested_version(sandbox: Sandbox) -> None:
    sandbox.publish("7.0.0")
    shutil.copytree(sandbox.releases / "download" / "v7.0.0", sandbox.releases / "download" / "v8.0.0")
    result = sandbox.install("--version", "8.0.0")
    assert result.returncode == 1 and "asked for 8.0.0 but the download is 7.0.0" in result.stderr
    assert not sandbox.data.exists()


def test_install_missing_release_fails_cleanly(sandbox: Sandbox) -> None:
    result = sandbox.install("--version", "9.9.9")
    assert result.returncode == 1 and "download failed" in result.stderr
    assert not sandbox.data.exists()


def test_install_refuses_to_clobber_a_foreign_fcbuild(sandbox: Sandbox) -> None:
    sandbox.link.parent.mkdir(parents=True)
    sandbox.link.write_text("#!/bin/sh\necho from uv\n")
    result = sandbox.install("--local")
    assert result.returncode == 1 and "was not installed by this script" in result.stderr
    assert sandbox.link.read_text().startswith("#!/bin/sh")
    assert not sandbox.data.exists()


def test_install_rejects_unsafe_version_strings(sandbox: Sandbox) -> None:
    result = sandbox.install("--version", "../../etc")
    assert result.returncode == 1 and "not a valid version" in result.stderr


def test_install_reports_every_missing_requirement(sandbox: Sandbox) -> None:
    result = subprocess.run(
        ["/bin/sh", str(sandbox.checkout / "install.sh")], capture_output=True, text=True,
        env={"HOME": str(sandbox.home), "PATH": str(sandbox.tmp_path / "empty")}, check=False)
    assert result.returncode == 1
    for needed in ("curl or wget", "python3 3.10", "sha256sum or shasum"):
        assert needed in result.stderr


def test_install_local_outside_a_checkout_fails(sandbox: Sandbox) -> None:
    lonely = sandbox.tmp_path / "lonely"
    lonely.mkdir()
    shutil.copy(ROOT / "install.sh", lonely / "install.sh")
    result = sandbox.install("--local", script=lonely / "install.sh")
    assert result.returncode == 1 and "not an fcbuild checkout" in result.stderr


def test_uninstall_removes_everything_it_installed(sandbox: Sandbox) -> None:
    assert sandbox.install("--local").returncode == 0
    result = sandbox.install("--uninstall")
    assert result.returncode == 0
    assert not sandbox.link.exists() and not sandbox.link.is_symlink() and not sandbox.data.exists()
    assert sandbox.install("--uninstall").returncode == 0  # nothing left to do is fine


def test_uninstall_leaves_a_foreign_fcbuild_alone(sandbox: Sandbox) -> None:
    sandbox.link.parent.mkdir(parents=True)
    sandbox.link.write_text("#!/bin/sh\n")
    result = sandbox.install("--uninstall")
    assert result.returncode == 0 and "left" in result.stdout and sandbox.link.exists()


def test_install_script_is_posix_sh() -> None:
    dash = shutil.which("dash")
    for shell in filter(None, (SHELL, dash)):
        assert subprocess.run([shell, "-n", str(ROOT / "install.sh")], check=False).returncode == 0
    text = (ROOT / "install.sh").read_text()
    assert text.startswith("#!/bin/sh\n") and "[[" not in text and "echo -e" not in text


# --- self-update ---------------------------------------------------------------------------

def test_self_update_moves_the_symlink_to_the_new_release(sandbox: Sandbox) -> None:
    sandbox.publish("7.0.0")
    sandbox.publish("7.2.0", latest=True)
    assert sandbox.install("--version", "7.0.0").returncode == 0
    update = subprocess.run([str(sandbox.link), "self-update"], capture_output=True, text=True,
                            env=sandbox.env(), check=False)
    assert update.returncode == 0, update.stdout + update.stderr
    assert sandbox.installed_version() == "fcbuild 7.2.0"
    pinned = subprocess.run([str(sandbox.link), "self-update", "--version", "7.0.0"],
                            capture_output=True, text=True, env=sandbox.env(), check=False)
    assert pinned.returncode == 0 and sandbox.installed_version() == "fcbuild 7.0.0"


def test_self_update_failure_keeps_the_working_install(sandbox: Sandbox) -> None:
    sandbox.publish("7.0.0")
    assert sandbox.install("--version", "7.0.0").returncode == 0
    update = subprocess.run([str(sandbox.link), "self-update", "--version", "9.9.9"],
                            capture_output=True, text=True, env=sandbox.env(), check=False)
    assert update.returncode == 1 and "download failed" in update.stderr
    assert sandbox.installed_version() == "fcbuild 7.0.0"


# --- recognising how fcbuild was installed -------------------------------------------------

@pytest.fixture
def xdg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    return tmp_path / "share"


def test_detect_script_install(xdg: Path) -> None:
    from fcbuild.selfupdate import InstallMethod, detect_install_method

    inside = xdg / "fcbuild" / "0.3.0" / "fcbuild.pyz" / "fcbuild" / "__init__.py"
    assert detect_install_method(str(inside)).method is InstallMethod.SCRIPT


def test_detect_standalone_zipapp(xdg: Path) -> None:
    from fcbuild.selfupdate import InstallMethod, detect_install_method

    detection = detect_install_method("/usr/local/bin/fcbuild.pyz/fcbuild/__init__.py")
    assert detection.method is InstallMethod.STANDALONE and "install.sh" in detection.advice


@pytest.mark.parametrize("path, method, advice", [
    ("/home/u/.local/share/uv/tools/fcbuild/lib/python3.12/site-packages/fcbuild/__init__.py",
     "UV_TOOL", "uv tool upgrade fcbuild"),
    ("/home/u/.local/pipx/venvs/fcbuild/lib/python3.12/site-packages/fcbuild/__init__.py",
     "PIPX", "pipx upgrade fcbuild"),
    ("/usr/lib/python3/dist-packages/fcbuild/__init__.py", "PIP", "pip install --upgrade fcbuild"),
    ("/home/u/code/fcbuild/src/fcbuild/__init__.py", "SOURCE", "git pull"),
])
def test_detect_package_manager_installs(xdg: Path, path: str, method: str, advice: str) -> None:
    from fcbuild.selfupdate import InstallMethod, detect_install_method

    detection = detect_install_method(path)
    assert detection.method is InstallMethod[method] and advice in detection.advice


def test_self_update_from_a_source_checkout_explains_itself(capsys: pytest.CaptureFixture[str]) -> None:
    from fcbuild.cli import main

    assert main(["self-update"]) == 1
    assert "source checkout" in capsys.readouterr().out

"""Build dist/fcbuild.pyz: a single-file, pure-Python fcbuild with its dependencies vendored.

    uv run python scripts/build_zipapp.py [--output dist/fcbuild.pyz]

Also writes SHA256SUMS next to it (the install script verifies against it). The archive is
reproducible: files are sorted and timestamps fixed, so the same sources give the same bytes.

Only pure-Python dependencies can be vendored, which is why fcbuild uses PyYAML (its C
extension is left out; PyYAML falls back to pure Python) and fastjsonschema.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import io
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHEBANG = b"#!/usr/bin/env python3\n"
FIXED_TIME = (2020, 1, 1, 0, 0, 0)
VENDORED = ("yaml", "fastjsonschema")
SKIPPED_SUFFIXES = (".pyc", ".so", ".pyd", ".pyi", ".dylib")
MAIN = b"import sys\n\nfrom fcbuild.cli import main\n\nsys.exit(main())\n"


def package_files(package_dir: Path, archive_prefix: str) -> dict[str, Path]:
    files: dict[str, Path] = {}
    for path in sorted(package_dir.rglob("*")):
        if path.is_dir() or "__pycache__" in path.parts or path.suffix in SKIPPED_SUFFIXES:
            continue
        files[f"{archive_prefix}/{path.relative_to(package_dir).as_posix()}"] = path
    return files


def vendored_package_dir(name: str) -> Path:
    spec = importlib.util.find_spec(name)
    if spec is None or spec.origin is None:
        raise SystemExit(f"cannot find '{name}' to vendor; run this with `uv run`")
    return Path(spec.origin).parent


def collect(version: str | None = None) -> dict[str, bytes]:
    files: dict[str, Path] = package_files(ROOT / "src" / "fcbuild", "fcbuild")
    for name in VENDORED:
        files.update(package_files(vendored_package_dir(name), name))
    contents = {archive_name: path.read_bytes() for archive_name, path in files.items()}
    # `fcbuild self-update` runs the very installer this release was published with.
    contents["fcbuild/_install.sh"] = (ROOT / "install.sh").read_bytes()
    contents["__main__.py"] = MAIN
    if version is not None:  # for tests that need two different releases
        init_source = contents["fcbuild/__init__.py"].decode()
        patched = re.sub(r'__version__ = "[^"]+"', f'__version__ = "{version}"', init_source)
        contents["fcbuild/__init__.py"] = patched.encode()
    return contents


def build(output: Path, version: str | None = None) -> str:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in sorted(collect(version).items()):
            info = zipfile.ZipInfo(name, FIXED_TIME)
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data, compresslevel=9)
    payload = SHEBANG + buffer.getvalue()

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(payload)
    output.chmod(0o755)
    digest = hashlib.sha256(payload).hexdigest()
    (output.parent / "SHA256SUMS").write_text(f"{digest}  {output.name}\n", encoding="utf-8")
    return digest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "fcbuild.pyz")
    arguments = parser.parse_args()
    digest = build(arguments.output)
    print(f"{arguments.output}  {arguments.output.stat().st_size} bytes  sha256 {digest}")


if __name__ == "__main__":
    main()

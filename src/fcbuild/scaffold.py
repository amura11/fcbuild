"""Starter files written by `fcbuild init`."""

from __future__ import annotations

from pathlib import Path

from fcbuild import __version__
from fcbuild.versions import parse_version

# Stable per config-format version (`version: 1`); the docs site publishes it.
SCHEMA_URL = "https://amura11.github.io/fcbuild/schema/v1/fcbuild.schema.json"
ACTION = "amura11/fcbuild-action@v0"
CONFIG_PATH = Path("fcbuild.yaml")
GITHUB_WORKFLOW_PATH = Path(".github") / "workflows" / "fcbuild.yml"
DEFAULT_SOURCE = "model.FCStd"


def find_source(directory: Path) -> str:
    """The first .FCStd in `directory` or `directory/cad`, for the starter config to point at."""
    for folder in (directory, directory / "cad"):
        if folder.is_dir():
            found = sorted(path for path in folder.iterdir() if path.suffix.lower() == ".fcstd")
            if found:
                return found[0].relative_to(directory).as_posix()
    return DEFAULT_SOURCE


def pin_for_this_version() -> str:
    """'>=0.3,<0.4' for 0.3.x: the same minor series, as in the design doc's example."""
    major_minor = parse_version(__version__)[:2]
    major, minor = (*major_minor, 0)[:2]
    return f">={major}.{minor},<{major}.{minor + 1}"


def starter_config(source: str) -> str:
    return f"""# yaml-language-server: $schema={SCHEMA_URL}
version: 1

# Pin the tools so this repo keeps building the same way; `fcbuild verify` fails on a mismatch.
requires:
  fcbuild: "{pin_for_this_version()}"
  freecad: ">=1.0"

defaults:
  output_dir: build/{{build}}/{{variant}}

builds:
  main:
    source: {source}
    # Variants override parameters. `fcbuild inspect {source}` lists the names you can use.
    # variants:
    #   small:
    #     Spreadsheet.Width: 80
    #   large:
    #     Spreadsheet.Width: 120
    #   large-thick:
    #     extends: large
    #     Params.WallThickness: 3
    outputs:
      objects: [Body]
      formats: [step, stl]
      filename: "{{object}}-{{variant}}.{{ext}}"
"""


def github_workflow() -> str:
    return f"""name: fcbuild

on:
  push:
    branches: [main]
  pull_request:
  release:
    types: [published]

permissions:
  contents: write  # lets the release job attach files to the release

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Verify the config against the models
        uses: {ACTION}
        with:
          command: verify

      - name: Build
        uses: {ACTION}
        with:
          command: build
          freecad: "1.1"
          upload-artifact: true

      - name: Attach outputs to the release
        if: github.event_name == 'release'
        uses: softprops/action-gh-release@v2
        with:
          files: |
            build/**
"""

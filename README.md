# fcbuild

A declarative build tool for FreeCAD: one YAML file says which `.FCStd` sources to open, which
parameters to set per variant, and which objects to export. See the
[design doc](<FreeCAD Build System — Design Doc.md>) and the [build phases](PHASES.md).

**Status:** early development (Phases 0-5 done; see PHASES.md). Works locally. The Dockerfile, GitHub
Action and the CI/release workflows are written but have not been run (they need Docker and GitHub),
and nothing is published yet; see "Publishing" below.

```bash
fcbuild init [--ci github]            # starter fcbuild.yaml (and a GitHub workflow)
fcbuild inspect cad/enclosure.FCStd   # the names you can use in the config (--all for more)
fcbuild verify                        # check the config against the models (--level schema needs no FreeCAD)
fcbuild list                          # variants x outputs that would be produced
fcbuild build [name[:variant]]        # build, then write build/manifest.json
fcbuild self-update                   # update (script installs); other installs print the right command
```

Exit codes: 0 success, 1 build or verify failure, 2 bad config or usage. Not done yet: the
`deep` verify level, caching, PDF/PNG output, JSON/GitHub report formats.

## Install

```bash
uv tool install fcbuild                  # or: pipx install fcbuild
curl -fsSL https://raw.githubusercontent.com/amura11/fcbuild/main/install.sh | sh
curl -fsSL .../install.sh | sh -s -- --version 0.3.0     # pin a version
./install.sh --local                     # from a checkout; ./install.sh --uninstall removes it
```

The script installs a single `fcbuild.pyz` (checksum-verified against the release's
`SHA256SUMS`) to `~/.local/share/fcbuild/<version>/` and points `~/.local/bin/fcbuild` at it.
It needs POSIX `sh`, `curl` or `wget`, and Python 3.10+. It will not overwrite an `fcbuild`
that uv or pip put there. FreeCAD (1.0 or later) is found via `--freecad`, `FCBUILD_FREECAD`,
`PATH`, then known install locations.

## Pin the tools

```yaml
requires:
  fcbuild: ">=0.3,<0.4"
  freecad: ">=1.0,<1.2"
```

`verify` and `build` fail if the running tools are outside these ranges (`==1.1.*` works too).

## CI

`fcbuild init --ci github` writes a workflow that runs `verify`, then `build`, and attaches
`build/` to a release. It uses [action/](action/), a thin wrapper around the Docker image
`ghcr.io/amura11/fcbuild:<fcbuild version>-freecad<series>` (for example `0.3.0-freecad1.1`; also
`latest-freecad1.1` and `latest`). [examples/sample/](examples/sample/) is a complete project that
this repo's own CI builds on every push.

Reproducibility: the manifest's SHA-256 identifies the bytes a build produced. STEP, IGES, 3MF and
FCStd embed the time they were written, so only BREP, STL and OBJ are byte-identical between runs.

## Publishing (maintainers)

Push a tag `vX.Y.Z` matching `__version__`; `.github/workflows/release.yml` then builds the wheel,
sdist and `fcbuild.pyz`, creates the GitHub release, publishes to PyPI and pushes the images. Before
the first release: enable PyPI trusted publishing for this repo (environment `pypi`), allow the
workflow to write packages, and publish [action/](action/) as `amura11/fcbuild-action`.

## Development

```bash
uv sync                 # create the venv and install dev tools
uv run pytest           # tests (FreeCAD integration tests skip if FreeCADCmd is missing)
uv run ruff check .     # lint
uv run mypy             # strict type check
uv run fcbuild --help
task --list             # same checks as CI, via go-task (Taskfile.yml)
```

The orchestrator (`src/fcbuild/`) never imports FreeCAD. The worker
(`src/fcbuild/worker/`) runs inside `FreeCADCmd`. Regenerate the sample model with:

```bash
FCBUILD_OUT=$PWD/tests/fixtures/sample.FCStd freecadcmd tests/fixtures/make_sample.py
```

# fcbuild

A declarative build tool for FreeCAD: one YAML file says which `.FCStd` sources to open, which
parameters to set per variant, and which objects to export. See the
[documentation](https://amura11.github.io/fcbuild/) (source in [docs/](docs/)), the
[design doc](<FreeCAD Build System — Design Doc.md>) and the [build phases](PHASES.md).

**Status:** early development (Phases 0-7 built; see PHASES.md). Works locally. The Dockerfile, GitHub
Action and the CI/release workflows are written but have not been run (they need Docker and GitHub),
and nothing is published yet; see "Publishing" below.

```bash
fcbuild init [--ci github]            # starter fcbuild.yaml (and a GitHub workflow)
fcbuild inspect cad/enclosure.FCStd   # the names you can use in the config (--all for more)
fcbuild verify                        # check the config against the models (--level schema|model|deep)
fcbuild verify --format github        # ::error annotations for CI (or --format json)
fcbuild list                          # variants x outputs that would be produced
fcbuild build [name[:variant]]        # build, then write build/manifest.json (--no-cache rebuilds all)
fcbuild doctor                        # find FreeCAD, print versions, run a smoke export
fcbuild self-update                   # update (script installs); other installs print the right command
```

Exit codes: 0 success, 1 build or verify failure, 2 bad config or usage.

## Verify levels and report formats

| Level | Needs FreeCAD | What it checks |
| --- | --- | --- |
| `schema` | no | the YAML against the JSON Schema, variant filters, output path collisions, `requires:` |
| `model` (default) | yes | sources open; parameter paths, units and bindings; output objects and pages exist |
| `deep` | yes | a true dry run: every variant is applied and recomputed, each exported shape is valid with the expected solid count; nothing is written |

`deep` runs after `model` passes (its errors would otherwise repeat as recompute failures).
`--format json` prints one document (`ok`, `summary`, and `problems` each with `file` and `line`);
`--format github` prints `::error file=...,line=...` lines that GitHub shows inline on pull requests.
Both put everything on stdout and keep the human text off the terminal.

## Caching

`build` skips a variant whose outputs are already up to date. Its cache key, stored in
`build/manifest.json`, hashes the source file's bytes, the variant's parameters, every export's
object, format, options and destination, and the fcbuild and FreeCAD versions. It also covers every
`.FCStd` the source links to (such as a shared `parameters.FCStd`), directly or transitively.
Deleting or editing an output rebuilds it. The key cannot see files that are not FreeCAD links
(imported STEP files, spreadsheet imports): use `build --no-cache` after changing those.

## PDF and PNG output

```yaml
outputs:
  - objects: [Body]
    formats: [step, png]
    png: {width: 1024, height: 768, view: isometric, background: white}
  - pages: [Sheet1]          # a TechDraw page
    formats: [pdf]
```

`pdf` exports TechDraw pages and `png` renders one object alone, fitted to the picture (`view` is
`isometric`, `front`, `rear`, `top`, `bottom`, `left` or `right`; `background` is `white`, `black`,
`transparent` or `current`). Both need FreeCAD's GUI program, which runs in a second pass under
`xvfb-run` (Linux needs `xvfb`; the Docker image has it), with its own throwaway home directory so
your FreeCAD preferences are neither read nor changed. A variant is only written once every pass
succeeded, so a failed PDF never leaves its STEP file behind. `fcbuild doctor` shows whether this
stage works on your machine; builds that use no pdf or png never need it.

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

# fcbuild

A declarative build tool for FreeCAD: one YAML file says which `.FCStd` sources to open, which
parameters to set per variant, and which objects to export. See the
[design doc](<FreeCAD Build System — Design Doc.md>) and the [build phases](PHASES.md).

**Status:** early development (Phases 0-4 done; see PHASES.md). The MVP works locally:

```bash
fcbuild inspect cad/enclosure.FCStd   # the names you can use in the config (add --all for more)
fcbuild verify                        # check the config against the models (--level schema needs no FreeCAD)
fcbuild list                          # variants x outputs that would be produced
fcbuild build [name[:variant]]        # build, then write build/manifest.json
```

Exit codes: 0 success, 1 build or verify failure, 2 bad config or usage. Not done yet: the
`deep` verify level, caching, PDF/PNG output, JSON/GitHub report formats, Docker and CI.

## Development

```bash
uv sync                 # create the venv and install dev tools
uv run pytest           # tests (FreeCAD integration tests skip if FreeCADCmd is missing)
uv run ruff check .     # lint
uv run mypy             # strict type check
uv run fcbuild --help
```

The orchestrator (`src/fcbuild/`) never imports FreeCAD. The worker
(`src/fcbuild/worker/`) runs inside `FreeCADCmd`. Regenerate the sample model with:

```bash
FCBUILD_OUT=$PWD/tests/fixtures/sample.FCStd freecadcmd tests/fixtures/make_sample.py
```

# fcbuild

A declarative build tool for FreeCAD: one YAML file says which `.FCStd` sources to open, which
parameters to set per variant, and which objects to export. See the
[design doc](<FreeCAD Build System — Design Doc.md>) and the [build phases](PHASES.md).

**Status:** early development (Phases 0-3 done; see PHASES.md). `fcbuild list` and `fcbuild verify --level schema` work. The FreeCAD worker is done but `fcbuild build` is not wired up yet; try it with `uv run python scripts/run_plan.py tests/fixtures/sample/fcbuild.yaml`.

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

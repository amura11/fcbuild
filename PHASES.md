# fcbuild — Build Phases

Derived from [FreeCAD Build System — Design Doc.md](<FreeCAD Build System — Design Doc.md>). Each phase is small enough to review on its own and ends with something you can run and check. We stop for your sign-off at the end of every phase before starting the next.

Conventions that apply to every phase (from the design doc): type hints everywhere, `dataclasses` for models, no one-letter names, orchestrator never imports FreeCAD, exit codes 0/1/2.

---

## Phase 0 — Project skeleton

**Goal:** an installable, testable empty package.

- `pyproject.toml` (Python ≥ 3.10, `fcbuild` console script), `src/fcbuild/` layout
- `cli` with `--version` and stub subcommands (`verify`, `build`, `list`, `inspect`)
- pytest, ruff, mypy (strict) configured; a trivial passing test
- `.gitignore`, short README

**You can check:** `uv run fcbuild --version`, `uv run pytest`.

## Phase 1 — Spike: prove the headless FreeCAD path

**Goal:** the riskiest assumption first. No config, no CLI polish.

- `freecad_locator` (flag → `FCBUILD_FREECAD` → PATH → known locations; reads version)
- Minimal `runner` that launches `FreeCADCmd` with the job path in `FCBUILD_JOB`
- Minimal `worker.main`: open one FCStd, set a spreadsheet alias, recompute, export STEP + STL, write a result JSON
- A tiny sample FCStd under `tests/fixtures/` (or you point it at a real model)

**You can check:** a script that turns a real model + one parameter into STEP and STL files.
**Exit criteria:** works on your machine with FreeCAD ≥ 1.0; a worker crash is reported, not fatal.

## Phase 2 — Config and planning

**Goal:** the YAML file is loaded, validated, and expanded into jobs. Still no FreeCAD needed.

- `config` dataclasses; YAML load (PyYAML); defaults merge; `{template}` expansion
- JSON Schema (`fcbuild.schema.json`) validated with `fastjsonschema`
- Variant `extends` resolution (cycle / unknown-name errors), `outputs` mapping-or-list, per-output `variants:` filter, format option cascade
- `plan`: builds × variants × outputs → job list; output path collision detection
- Config discovery (`fcbuild.yaml` in cwd or parents, `--config`)
- `fcbuild list` works; `fcbuild verify --level schema` works; exit code 2 on bad config

**You can check:** `fcbuild list` on the design doc's example config prints the expected variants × outputs.

## Phase 3 — Worker: params, validation, exporters

**Goal:** the real worker behind a clean interface, replacing the spike code.

- `worker.params`: resolve `Object.Property` (Label then Name, ambiguity error), apply spreadsheet aliases / VarSet properties, unit strings via `Quantity`, expression-binding detection
- Recompute failure detection; shape validity and `expect: {solids: n}`
- `worker.exporters`: `Exporter` interface + `step`, `stl` (MeshPart with configured deflections), `3mf`, then `brep`, `iges`, `obj`, `fcstd`
- Fresh document reopened per variant; one worker per source file
- Job/result JSON schema shared by both sides

**You can check:** build the sample model's variants end to end via the worker, with a deliberately broken variant failing loudly and writing nothing.

## Phase 4 — MVP commands: `inspect`, `verify`, `build`, manifest

**Goal:** the tool is usable for real work locally.

- `inspect <file>`: objects, spreadsheet aliases, VarSet properties
- `verify` at `schema` and `model` levels (the full table in the design doc), "did you mean" suggestions, human output
- `build [name[:variant]]`: runs `model` verify first, runs jobs, atomic writes into `build/`
- `report` + `build/manifest.json` (output, variant, params, SHA-256)

**You can check:** the full workflow from the design doc's usage section on a real model. **This is the MVP milestone.**

## Phase 5 — Distribution and CI

**Goal:** same command locally and in GitHub Actions.

- `install.sh` + zipapp (`fcbuild.pyz`, vendored pure-Python deps, `SHA256SUMS`), `self-update`
- Dockerfile (Debian slim, extracted AppImage, xvfb), tag scheme `<tool>-freecad<ver>`
- GitHub Action wrapper; `fcbuild init --ci github`; release workflow
- `requires:` pinning checked by `verify`
- A sample repo that builds on every push

## Phase 6 — Polish

**Goal:** the remaining v1 features. *(Done and committed.)*

- `verify --level deep` (true dry run)
- `cache` keyed on source bytes + params + options + versions
- `--format json` and `--format github` annotations
- GUI stage: TechDraw `pdf` and `png` under `xvfb-run`
- `doctor` command (finds FreeCAD, prints versions, smoke export)

## Phase 7 — 1.0

**Goal:** what a public 1.0 needs beyond the code. *(Built; awaiting sign-off. The release itself is yours.)*

- Docs site: MkDocs pages in `docs/`, published to GitHub Pages by `.github/workflows/docs.yml`
- Versioned schema URL: `https://amura11.github.io/fcbuild/schema/v1/fcbuild.schema.json` (named for the config `version`), set as the schema's `$id` and written by `init`
- `CHANGELOG.md`
- PyPI release: the workflow exists; the version bump to 1.0.0 and the tag are left for you (see `docs/releasing.md`)

---

## Mapping to the design doc milestones

| Doc milestone | Phases |
| --- | --- |
| 1. Spike | 0, 1 |
| 2. MVP | 2, 3, 4 |
| 3. CI | 5 |
| 4. Polish | 6 |
| 5. 1.0 | 7 |

## Open points to settle as we go

- Phase 1 needs a sample model. Do you want to supply a real FCStd, or should I generate a small one with a spreadsheet alias via a FreeCAD script?
- Whether to claim the PyPI name early (after Phase 0) — your call.

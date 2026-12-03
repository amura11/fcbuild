# FreeCAD Build System — Design Doc

Dec 2, 2026 · @Andrew

## Overview

A declarative build tool for FreeCAD: one YAML file says which `.FCStd` sources to open, which parameters to set per variant, and which objects to export in which formats. The same command runs on a laptop and in GitHub Actions. Working name: `fcbuild` (see open questions).

**Goals**

- No bespoke per-repo scripts: everything a build needs lives in the config.
- Variants: one source, many parameter sets, many outputs.
- A `verify` command that proves the config matches the model before anything exports.
- Fails loudly: a recompute error or invalid shape stops the build, never ships a broken STL.
- Easy to install and update locally; a ready-made Docker image and GitHub Action for CI.

**Non-goals (v1)**

- Editing or authoring models. The tool only drives existing FCStd files.
- Assembly solving beyond what a plain recompute does.
- Slicing or G-code generation.

**Prior art**

| Tool | What it does | Gap |
| --- | --- | --- |
| [FCBot](https://github.com/asymworks/fcbot) | KiBot-style YAML; STEP, STL, PDF, screenshot outputs; GitHub Action + Docker image | No parameter overrides or variants; very early (no releases) |
| [freecad-build](https://github.com/khimaros/freecad-build) | Makefile-driven CLI export plus visual mesh diffs | Not declarative; one file in, one file out |
| [KiBot](https://kibot.readthedocs.io/en/latest/configuration.html) | The model to copy: preflight checks + declarative outputs for KiCad | KiCad only |

## Usage modes

Local and CI runs use the same CLI and the same config; CI just runs it inside the published Docker image.

```bash
fcbuild verify                      # check config against the models, export nothing
fcbuild build                       # all variants, all outputs
fcbuild build enclosure             # one build
fcbuild build enclosure:small       # one variant of one build
fcbuild list                        # show variants x outputs that would be produced
fcbuild inspect cad/enclosure.FCStd # dump objects, spreadsheet aliases, VarSet properties
```

- **Config discovery:** `fcbuild.yaml` in the current directory or a parent; `--config` overrides.
- **FreeCAD discovery:** `--freecad` flag, then `FCBUILD_FREECAD` env var, then `FreeCADCmd` / `freecadcmd` on PATH, then known install locations (AppImage, Flatpak, `/Applications`, `Program Files`).
- **Exit codes:** 0 success, 1 build or verify failure, 2 bad config or usage. CI needs nothing else.
- **`inspect`** exists because writing the config is the annoying part: it lists exactly the names `verify` will check against.

## Config format

YAML, validated against a published JSON Schema so editors (VS Code YAML extension, JetBrains) give autocomplete and inline errors for free. The config is a set of named **builds**; each build works on exactly one source file and owns its own variants and outputs. A build produces every combination of its variants and outputs.

```yaml
# yaml-language-server: $schema=https://.../fcbuild.schema.json
version: 1

defaults:
  output_dir: build/{build}/{variant}
  formats:
    stl:
      linear_deflection: 0.05
      angular_deflection: 0.3

builds:
  enclosure:
    source: cad/enclosure.FCStd
    variants:
      small:
        Spreadsheet.Width: 80       # spreadsheet alias
        Params.WallThickness: 2.0   # VarSet property
      large:
        Spreadsheet.Width: 120
      large-thick:
        extends: large
        Params.WallThickness: 3.0
    outputs:
      objects: [Body, Lid]
      formats: [step, stl, 3mf]
      filename: "{object}-{variant}.{ext}"

  enclosure-drawings:               # same source, different task
    source: cad/enclosure.FCStd
    variants:
      large:
        Spreadsheet.Width: 120
    outputs:
      pages: [Page]
      formats: [pdf]

  bracket:                          # no variants: one build at saved values
    source: cad/bracket.FCStd
    outputs:
      - objects: [Bracket]
        formats: [step]
      - objects: [Bracket]
        formats: [stl]
        stl: { linear_deflection: 0.01 }   # finer mesh for printing
```

**Rules**

- **One build, one source.** Several builds may share a source; each opens its own fresh copy, so they never affect each other.
- **Variants are a map of name to parameter overrides.** Omit `variants` and the build runs once as an implicit `default` variant at the model's saved values.
- **`outputs` is a mapping or a list of mappings.** A single mapping is shorthand for a one-item list; use a list when different objects need different formats or options.
- **Per-output `variants:` filter** (optional) restricts one output to some variants, for when a separate build would be overkill.
- **Parameter paths** are `Object.Property`. `Object` matches by Label first, then internal Name; ambiguity is a verify error.
- **Spreadsheet cells** are addressed by alias (`Spreadsheet.Width`), never raw cell (`B2`): aliases survive row edits.
- **Values** are YAML scalars; strings with units (`"80 mm"`, `"15 deg"`) pass through FreeCAD's unit parser.
- **Templates** in `filename` and `output_dir`: `{build}`, `{variant}`, `{object}`, `{source}`, `{ext}`, `{git_describe}`.
- **Format options** cascade: `defaults.formats`, then the build, then the output.
- **Variant inheritance:** a variant may set `extends: <other variant>` to start from that variant's values and override some of them. Parameter paths always contain a dot, so the bare `extends` key cannot clash with one. Chains are allowed; cycles and unknown names are schema errors. Scope is one build; to share parameters across builds, use YAML anchors (`&base` / `<<: *base`).

**Formats for v1:** `step`, `stl`, `3mf`, `brep`, `iges`, `obj`, `fcstd` (a recomputed copy with the variant baked in), plus GUI-stage `pdf` (TechDraw) and `png` (render).

## Build pipeline

Each job opens a fresh copy of the source, applies the variant's parameters, recomputes, and only exports if every target shape comes out valid. An invalid variant fails its job and the build exits 1; nothing half-broken reaches `build/`.

&#91;embedded content: build pipeline · orchestrator and worker\]

The tinted band is the process boundary: everything inside runs in `FreeCADCmd`, everything outside is ordinary Python.

- **Applying parameters:** spreadsheet aliases via `sheet.set(alias, value)` followed by `sheet.recompute()`; VarSet and other properties via `setattr` with `FreeCAD.Units.Quantity` for unit strings.
- **Detecting failure:** after `doc.recompute()`, any object with `'Invalid'` or `'Error'` in its `State`, or a non-empty recompute error list, fails the job with the object's name and message.
- **Validating shapes:** each export target must have a non-null `Shape` that passes `isValid()`; an optional `expect: {solids: 1}` per output catches silent geometry loss.
- **Headless vs GUI pass:** STEP, STL, 3MF and the rest run in plain `FreeCADCmd`. TechDraw PDF and PNG renders need GUI modules, so they run as a second pass under `xvfb-run` (only when those formats are requested).
- **STL tessellation:** via `MeshPart.meshFromShape` with the configured deflections, so mesh quality is set in the config rather than in someone's preferences.

## Verify step

`fcbuild verify` runs in three levels, each a superset of the last, and reports every problem at once rather than stopping at the first. `build` always runs the `model` level first.

| Check | Level | Needs FreeCAD | Severity |
| --- | --- | --- | --- |
| Config matches the JSON Schema; no unknown keys | `schema` | No | Error |
| Output variant filters name variants defined in the same build | `schema` | No | Error |
| No two variant x output combinations write the same path | `schema` | No | Error |
| Every source file exists and opens without load errors | `model` | Yes | Error |
| Every parameter path resolves to exactly one object + property | `model` | Yes | Error |
| Parameter value is compatible with the property's type and unit (length vs angle vs count) | `model` | Yes | Error |
| Parameter target is driven by an expression, so the override would be overwritten on recompute | `model` | Yes | Error |
| Spreadsheet alias holds a formula that the override will replace | `model` | Yes | Warning |
| Every output object exists and has a Shape (or is a TechDraw page for `pdf`) | `model` | Yes | Error |
| Saved file has touched or errored objects (saved without recompute) | `model` | Yes | Warning |
| Each variant recomputes with no object errors | `deep` | Yes | Error |
| Each exported shape is valid (`isValid()`), non-null, and has the expected solid count | `deep` | Yes | Error |

- **`schema`** is instant and runs in a pre-commit hook without FreeCAD installed.
- **`model`** opens each file once and checks names without changing anything.
- **`deep`** applies every variant and recomputes, but writes no files. It's the true dry run.
- **Suggestions on misses:** an unresolved name lists the closest matches from `inspect` ("`Spreadsheet.Widht` not found; did you mean `Spreadsheet.Width`?").
- **Output:** human-readable by default; `--format json` for CI annotations, `--format github` to emit `::error file=...` lines that show inline on PRs.

## Distribution and updates

Ship one Python package to PyPI and build everything else from it: a pipx/uv install for local use, a Docker image with FreeCAD baked in, and a GitHub Action that wraps the image.

**Local install.** The CLI is an ordinary Python package; it never imports FreeCAD itself, it launches `FreeCADCmd` with the bundled worker script. That sidesteps the classic "FreeCAD's Python isn't my Python" problem.

```bash
uv tool install fcbuild      # or: pipx install fcbuild
uv tool upgrade fcbuild      # update
fcbuild doctor               # finds FreeCAD, prints versions, runs a smoke export
```

**Standalone install script.** For testing, and for anyone who doesn't want uv or pip, `install.sh` installs a single-file build with no package manager involved:

```bash
curl -fsSL https://raw.githubusercontent.com/<owner>/fcbuild/main/install.sh | sh
curl -fsSL .../install.sh | sh -s -- --version 0.3.0   # pin a version
./install.sh --local                                  # install from a checkout (dev/testing)
./install.sh --uninstall
```

- **What it installs:** `fcbuild.pyz`, a zipapp of the orchestrator, worker and vendored dependencies, published as a release asset with a `SHA256SUMS` file the script verifies.
- **Where:** `~/.local/share/fcbuild/<version>/fcbuild.pyz`, with `~/.local/bin/fcbuild` as a symlink to the current version. Switching versions just moves the symlink.
- **Requirements:** POSIX `sh`, `curl` or `wget`, and `python3` 3.10 or later. The script checks each and says what's missing.
- **Updating:** `fcbuild self-update` re-runs the same logic for script installs; for uv or pip installs it prints the right upgrade command instead.
- **Dependency constraint:** the zipapp can only vendor pure-Python packages, so use PyYAML (pure fallback) and `fastjsonschema` rather than `jsonschema`, whose current versions need a compiled `rpds-py`.
- **Windows:** an `install.ps1` equivalent later, if there's demand.

**Pinning per repo.** The config can declare what it needs, and `verify` fails on a mismatch, so a repo that built last year still builds the same way:

```yaml
requires:
  fcbuild: ">=0.3,<0.4"
  freecad: ">=1.0,<1.2"
```

**Docker image.** `ghcr.io/<owner>/fcbuild:<tool-version>-freecad<version>`, e.g. `0.3.0-freecad1.0`, plus a moving `latest`. Debian slim base, FreeCAD from the extracted official AppImage, `xvfb` for the GUI stage. A matrix build publishes one tag per supported FreeCAD version.

**GitHub Action.** A thin wrapper around the image:

```yaml
- uses: <owner>/fcbuild-action@v0
  with:
    command: build          # or verify
    config: fcbuild.yaml
    variant: ""             # all
    freecad: "1.0"
    upload-artifact: true   # attach build/ to the run
```

Release workflows chain it with `softprops/action-gh-release` to attach outputs to a tag. A starter workflow ships in `fcbuild init --ci github`.

**Later, maybe:** a FreeCAD Addon Manager entry that adds a "Build" toolbar button running the same config from the GUI.

## Architecture

Two halves with a hard process boundary: an orchestrator that runs in normal Python and never imports FreeCAD, and a worker that runs inside `FreeCADCmd` and does only FreeCAD work. They talk through JSON files.

| Module | Side | Responsibility |
| --- | --- | --- |
| `cli` | Orchestrator | Argument parsing, config discovery, exit codes |
| `config` | Orchestrator | YAML load, JSON Schema validation, defaults merge, `{template}` expansion |
| `plan` | Orchestrator | Expands builds x variants x outputs into a list of jobs; detects path collisions |
| `freecad_locator` | Orchestrator | Finds `FreeCADCmd`, reads its version |
| `runner` | Orchestrator | Writes job JSON, launches worker (headless or under `xvfb-run`), collects results, enforces timeouts |
| `cache` | Orchestrator | Hash of source bytes + params + options + tool and FreeCAD versions; skips up-to-date jobs |
| `report` | Orchestrator | Human, JSON and GitHub-annotation output; writes `build/manifest.json` |
| `worker.main` | Worker | Reads job file, dispatches inspect / verify / build, writes result file |
| `worker.params` | Worker | Resolves `Object.Property`, applies values with unit parsing, detects expression bindings |
| `worker.exporters` | Worker | One small class per format behind a common `Exporter` interface |

- **Why a process boundary:** FreeCAD's bundled Python version, its `sys.path` quirks and crashes in OCCT stay contained. A segfault fails one job cleanly instead of killing the build.
- **Process granularity:** one worker per source file. It reopens the document fresh for each variant so overrides never leak between variants.
- **Job handoff:** `FreeCADCmd` argument passing is awkward, so the job path goes through an `FCBUILD_JOB` environment variable.
- **Manifest:** `build/manifest.json` lists every output with its variant, parameters and SHA-256. It powers the cache and makes a release reproducible.
- **Style:** type hints everywhere, `dataclasses` for config and job models, no one-letter names. As explicit as Python lets us be.

## Decisions

| Question | Decision |
| --- | --- |
| Name | `fcbuild` for now (`FCBot` is taken) |
| Minimum FreeCAD | 1.0 (VarSets, toponaming fixes) |
| Variant inheritance | Yes, via `extends:` within a build |
| Expression-bound parameters | Hard error in `verify` |
| Assemblies | Recompute and export the assembly object; nothing more in v1 |
| 3MF | FreeCAD's built-in exporter |
| PyPI name | fcbuild is unclaimed as of 2026-12-02; claim it with an early 0.0.1 release |

## Milestones

1. **Spike:** worker opens one FCStd, sets a spreadsheet alias, recomputes, exports STEP + STL. Proves the headless path on a real model of yours.
2. **MVP:** config + schema, `inspect`, `verify` at `schema` and `model` levels, `build` for STEP/STL/3MF, the manifest.
3. **CI:** Docker image, GitHub Action, `init --ci github`, a sample repo that builds on every push.
4. **Polish:** `deep` verify, cache, GitHub annotations, GUI stage (PDF, PNG), `doctor`.
5. **1.0:** docs site, PyPI release, versioned schema URL.

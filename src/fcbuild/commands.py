"""The implementation behind each CLI subcommand."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from fcbuild import __version__
from fcbuild.config import Config, find_config, load_config
from fcbuild.freecad_locator import FreeCADInstall, FreeCADNotFoundError, locate_freecad
from fcbuild.manifest import MANIFEST_RELATIVE_PATH, update_manifest
from fcbuild.plan import Job, make_plan
from fcbuild.problems import ConfigError, ConfigProblem
from fcbuild.report import (
    format_inspection,
    print_build_results,
    print_problems,
    summarize_problems,
)
from fcbuild.runner import inspect_source, run_plan
from fcbuild.scaffold import (
    CONFIG_PATH,
    GITHUB_WORKFLOW_PATH,
    find_source,
    github_workflow,
    starter_config,
)
from fcbuild.selfupdate import InstallMethod, detect_install_method, run_installer
from fcbuild.verify import check_requires, verify_models

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_USAGE = 2


def _error(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)


def _load(arguments: argparse.Namespace) -> Config:
    config = load_config(find_config(Path.cwd(), arguments.config))
    print_problems(list(config.warnings))
    return config


def _freecad(arguments: argparse.Namespace) -> FreeCADInstall | None:
    try:
        return locate_freecad(arguments.freecad)
    except FreeCADNotFoundError as error:
        _error(str(error))
        return None


def _has_errors(problems: list[ConfigProblem]) -> bool:
    return any(problem.severity == "error" for problem in problems)


def run_list(arguments: argparse.Namespace) -> int:
    plan = make_plan(_load(arguments), arguments.target)
    rows = [
        (job.label, export.object_name, export.format, os.path.relpath(export.path))
        for job in plan.jobs for export in job.exports
    ]
    widths = [max(len(row[column]) for row in rows) for column in range(3)] if rows else []
    for row in rows:
        print("  ".join(cell.ljust(width) for cell, width in zip(row[:3], widths, strict=True)),
              row[3])
    return EXIT_OK


def run_verify(arguments: argparse.Namespace) -> int:
    if arguments.format != "human":
        _error(f"verify --format {arguments.format} is not implemented yet (planned for Phase 6)")
        return EXIT_USAGE
    try:
        config = _load(arguments)
        make_plan(config)  # schema level: also checks output path collisions across the config
        schema_problems = check_requires(config, None)
    except ConfigError as error:
        if error.unreadable:
            raise
        print_problems(error.problems)
        return EXIT_FAILURE
    if _has_errors(schema_problems):
        print_problems(schema_problems)
        return EXIT_FAILURE
    if arguments.level == "schema":
        print("config OK (schema level)")
        return EXIT_OK

    freecad = _freecad(arguments)
    if freecad is None:
        return EXIT_USAGE
    problems = check_requires(config, freecad.version) + verify_models(freecad, config)
    print_problems(problems)
    if _has_errors(problems):
        print(f"verify failed: {summarize_problems(problems)}", file=sys.stderr)
        return EXIT_FAILURE
    if arguments.level == "deep":
        _error("the 'deep' level is not implemented yet (planned for Phase 6); model level passed")
        return EXIT_FAILURE
    print(f"config OK (model level; FreeCAD {freecad.version}; {summarize_problems(problems)})")
    return EXIT_OK


def run_build(arguments: argparse.Namespace) -> int:
    config = _load(arguments)
    plan = make_plan(config, arguments.target)  # raises ConfigError (exit 2) on collisions/target
    if not plan.jobs:
        print("nothing to build")
        return EXIT_OK
    freecad = _freecad(arguments)
    if freecad is None:
        return EXIT_USAGE

    problems = check_requires(config, freecad.version)
    if not _has_errors(problems):  # no point opening models with the wrong tools
        problems += verify_models(freecad, config, arguments.target)
    print_problems(problems)
    if _has_errors(problems):
        print(f"build aborted: model checks failed ({summarize_problems(problems)}); "
              "nothing was built", file=sys.stderr)
        return EXIT_FAILURE

    outcomes = run_plan(freecad, plan)
    built, failed = print_build_results(outcomes, arguments.verbose)

    succeeded = {variant.label for outcome in outcomes for variant in outcome.variants if variant.ok}
    built_jobs: list[Job] = [job for job in plan.jobs if job.label in succeeded]
    versions = {outcome.source: outcome.freecad_version for outcome in outcomes}
    manifest_path = config.base_dir / MANIFEST_RELATIVE_PATH
    update_manifest(manifest_path, config.base_dir, make_plan(config), built_jobs, versions, __version__)
    print(f"{built} built, {failed} failed; manifest: {os.path.relpath(manifest_path)}")
    return EXIT_FAILURE if failed else EXIT_OK


def run_inspect(arguments: argparse.Namespace) -> int:
    source: Path = arguments.source
    if not source.is_file():
        _error(f"file not found: {source}")
        return EXIT_USAGE
    freecad = _freecad(arguments)
    if freecad is None:
        return EXIT_USAGE
    document, failure = inspect_source(freecad, source.resolve())
    if document is None:
        _error(f"cannot inspect {source}: {failure}")
        return EXIT_FAILURE
    print(format_inspection(document, str(source), arguments.all))
    return EXIT_OK


def _write_new(path: Path, text: str, force: bool) -> None:
    if path.exists() and not force:
        print(f"left {os.path.relpath(path)} alone: it already exists (use --force to overwrite)")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(f"wrote {os.path.relpath(path)}")


def run_init(arguments: argparse.Namespace) -> int:
    root = Path.cwd()
    _write_new(root / CONFIG_PATH, starter_config(find_source(root)), arguments.force)
    if arguments.ci == "github":
        _write_new(root / GITHUB_WORKFLOW_PATH, github_workflow(), arguments.force)
    return EXIT_OK


def run_self_update(arguments: argparse.Namespace) -> int:
    detection = detect_install_method()
    if detection.method is InstallMethod.SCRIPT:
        return run_installer(arguments.version)
    if detection.method in (InstallMethod.UV_TOOL, InstallMethod.PIPX, InstallMethod.PIP):
        print(f"fcbuild was installed with {detection.method.value}; update it with: {detection.advice}")
        return EXIT_OK
    print(f"cannot self-update: {detection.advice}")
    return EXIT_FAILURE

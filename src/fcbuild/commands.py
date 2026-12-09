"""The implementation behind each CLI subcommand."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from fcbuild import __version__
from fcbuild.cache import split_by_freshness
from fcbuild.config import Config, find_config, load_config
from fcbuild.freecad_locator import FreeCADInstall, FreeCADNotFoundError, locate_freecad
from fcbuild.manifest import MANIFEST_RELATIVE_PATH, load_manifest, update_manifest
from fcbuild.plan import Job, Plan, make_plan
from fcbuild.problems import ConfigError, ConfigProblem
from fcbuild.report import (
    VerifyReporter,
    format_inspection,
    print_build_results,
    print_problems,
    summarize_problems,
)
from fcbuild.runner import gui_stage_problem, inspect_source, run_plan, smoke_test
from fcbuild.scaffold import (
    CONFIG_PATH,
    GITHUB_WORKFLOW_PATH,
    find_source,
    github_workflow,
    starter_config,
)
from fcbuild.selfupdate import InstallMethod, detect_install_method, run_installer
from fcbuild.verify import check_requires, verify_deep, verify_models
from fcbuild.worker.protocol import GUI_FORMATS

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
    reporter = VerifyReporter(arguments.format, arguments.level)
    try:
        code = _verify(arguments, reporter)
    except ConfigError as error:  # no config, or one that cannot even be parsed: a usage problem
        reporter.problems(error.problems)
        code = EXIT_USAGE
    reporter.finish(code)
    return code


def _verify(arguments: argparse.Namespace, reporter: VerifyReporter) -> int:
    reporter.config_file = find_config(Path.cwd(), arguments.config)
    try:
        config = load_config(reporter.config_file)
        reporter.problems(list(config.warnings))
        make_plan(config)  # schema level: also checks output path collisions across the config
        schema_problems = check_requires(config, None)
    except ConfigError as error:
        if error.unreadable:
            raise
        reporter.problems(error.problems)
        return EXIT_FAILURE
    if _has_errors(schema_problems):
        reporter.problems(schema_problems)
        return EXIT_FAILURE
    if arguments.level == "schema":
        reporter.note("config OK (schema level)")
        return EXIT_OK

    try:
        freecad = locate_freecad(arguments.freecad)
    except FreeCADNotFoundError as error:
        reporter.note(f"error: {error}", error=True)
        reporter.problems([ConfigProblem("error", "freecad", str(error))])
        return EXIT_USAGE
    reporter.freecad_version = freecad.version
    problems = check_requires(config, freecad.version) + verify_models(freecad, config)
    reporter.problems(problems)
    if _has_errors(problems):
        reporter.note(f"verify failed: {summarize_problems(problems)}", error=True)
        if arguments.level == "deep":
            reporter.note("the deep checks were skipped: fix the model-level errors first", error=True)
        return EXIT_FAILURE
    if arguments.level == "deep":
        deep_problems, checked = verify_deep(freecad, config)
        reporter.problems(deep_problems)
        if _has_errors(deep_problems):
            reporter.note(
                f"verify failed: {summarize_problems(problems + deep_problems)}", error=True)
            return EXIT_FAILURE
        reporter.note(f"config OK (deep level; FreeCAD {freecad.version}; {checked} variant(s) "
                      f"recomputed and validated; {summarize_problems(problems)})")
        return EXIT_OK
    reporter.note(f"config OK (model level; FreeCAD {freecad.version}; {summarize_problems(problems)})")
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

    needs_gui = any(export.format in GUI_FORMATS for job in plan.jobs for export in job.exports)
    gui_problem = gui_stage_problem(freecad) if needs_gui else None
    if gui_problem is not None:
        _error(f"cannot build: {gui_problem}")
        return EXIT_USAGE

    manifest_path = config.base_dir / MANIFEST_RELATIVE_PATH
    stale: list[Job] = list(plan.jobs)
    fresh: list[Job] = []
    if not arguments.no_cache:
        stale, fresh = split_by_freshness(
            stale, load_manifest(manifest_path), config.base_dir, __version__, freecad.version)
    for job in fresh:
        print(f"skip  {job.label}  (up to date)")

    outcomes = run_plan(freecad, Plan(tuple(stale)))
    built, failed = print_build_results(outcomes, arguments.verbose)

    succeeded = {variant.label for outcome in outcomes for variant in outcome.variants if variant.ok}
    built_jobs: list[Job] = [job for job in plan.jobs if job.label in succeeded]
    versions: dict[Path, str | None] = {job.source: freecad.version for job in built_jobs}
    update_manifest(manifest_path, config.base_dir, make_plan(config), built_jobs, versions, __version__)
    skipped = f", {len(fresh)} up to date" if fresh else ""
    print(f"{built} built{skipped}, {failed} failed; manifest: {os.path.relpath(manifest_path)}")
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


HEADLESS_SMOKE_FORMATS = ("step", "iges", "brep", "stl", "3mf", "obj", "fcstd")
GUI_SMOKE_FORMATS = ("png", "pdf")


def _doctor_line(status: str, label: str, detail: str) -> None:
    print(f"{status.ljust(5)} {label.ljust(14)} {detail}")


def run_doctor(arguments: argparse.Namespace) -> int:
    """Report what fcbuild found and prove the install can export. Exit 1 if it cannot build."""
    failures = 0
    _doctor_line("ok", "fcbuild", f"{__version__} (Python {sys.version.split()[0]}, "
                 f"{detect_install_method().method.value})")
    try:
        freecad = locate_freecad(arguments.freecad)
    except FreeCADNotFoundError as error:
        _doctor_line("FAIL", "freecad", str(error))
        return EXIT_FAILURE
    _doctor_line("ok", "freecad", f"{freecad.version} at {freecad.executable} (found via {freecad.source})")

    try:  # a config is optional here, but if there is one its pins are worth checking
        config = load_config(find_config(Path.cwd(), arguments.config))
    except ConfigError:
        config = None
    if config is not None:
        pin_problems = check_requires(config, freecad.version)
        for problem in pin_problems:
            _doctor_line("FAIL", "requires", problem.message)
        failures += len(pin_problems)
        if not pin_problems:
            _doctor_line("ok", "requires", f"pins in {os.path.relpath(config.path)} are met")

    results, _ = smoke_test(freecad, HEADLESS_SMOKE_FORMATS)
    for result in results:
        _doctor_line({"ok": "ok", "skip": "skip"}.get(result.status, "FAIL"),
                     f"export {result.format}", result.detail)
        failures += result.status == "fail"

    # pdf and png are optional (only builds that ask for them need them), so problems here warn.
    gui_problem = gui_stage_problem(freecad)
    if gui_problem is not None:
        _doctor_line("warn", "gui stage", gui_problem)
    else:
        gui_results, _ = smoke_test(freecad, GUI_SMOKE_FORMATS, gui=True)
        for result in gui_results:
            _doctor_line({"ok": "ok", "skip": "skip"}.get(result.status, "warn"),
                         f"export {result.format}", result.detail)
    print("doctor: everything fcbuild needs works" if not failures
          else f"doctor: {failures} problem(s) found", file=sys.stdout if not failures else sys.stderr)
    return EXIT_FAILURE if failures else EXIT_OK

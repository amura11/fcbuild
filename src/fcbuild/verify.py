"""Model-level verification: does the config match the models? (orchestrator side)"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from fcbuild import __version__
from fcbuild.config import Build, Config
from fcbuild.freecad_locator import FreeCADInstall
from fcbuild.plan import make_plan
from fcbuild.problems import ConfigProblem
from fcbuild.runner import run_plan, verify_source
from fcbuild.versions import satisfies
from fcbuild.worker import protocol

SHAPELESS_FORMATS = frozenset({"fcstd"})  # exports the whole document, not one shape


def select_builds(config: Config, selector: str | None) -> list[tuple[Build, set[str] | None]]:
    """The builds a selector covers, each with the variant names to check (None = all)."""
    if selector is None:
        return [(build, None) for build in config.builds]
    build_name, _, variant_name = selector.partition(":")
    return [
        (build, {variant_name} if variant_name else None)
        for build in config.builds if build.name == build_name
    ]


def _checks_for(build: Build, only_variants: set[str] | None) -> list[protocol.VerifyCheck]:
    checks: list[protocol.VerifyCheck] = []
    seen: set[tuple[str, str]] = set()  # an inherited override is the same check in every child
    for variant in build.variants:
        if only_variants is not None and variant.name not in only_variants:
            continue
        for path, value in variant.parameters.items():
            if (path, repr(value)) in seen:
                continue
            seen.add((path, repr(value)))
            checks.append({
                "location": f"builds.{build.name}.variants.{variant.name}.{path}",
                "type": protocol.CHECK_PARAMETER, "subject": path, "value": value,
                "needs_shape": False,
            })
    for index, output in enumerate(build.outputs):
        location = f"builds.{build.name}.outputs[{index}]"
        needs_shape = any(fmt not in SHAPELESS_FORMATS for fmt in output.formats)
        for name in output.objects:
            checks.append({"location": f"{location}.objects", "type": protocol.CHECK_OBJECT,
                           "subject": name, "value": None, "needs_shape": needs_shape})
        for name in output.pages:
            checks.append({"location": f"{location}.pages", "type": protocol.CHECK_PAGE,
                           "subject": name, "value": None, "needs_shape": False})
    return checks


def verify_models(
    freecad: FreeCADInstall, config: Config, selector: str | None = None,
    timeout_seconds: float = 300,
) -> list[ConfigProblem]:
    """Open each source once and check every parameter path and output object against it."""
    by_source: dict[Path, list[tuple[Build, set[str] | None]]] = defaultdict(list)
    for build, variants in select_builds(config, selector):
        by_source[build.source].append((build, variants))

    problems: list[ConfigProblem] = []
    for source, entries in by_source.items():
        if not source.is_file():
            problems.extend(
                ConfigProblem("error", f"builds.{build.name}.source", f"file not found: {source}")
                for build, _ in entries)
            continue
        checks = [check for build, variants in entries for check in _checks_for(build, variants)]
        document_location = f"builds.{entries[0][0].name}.source"
        found, _ = verify_source(freecad, source, document_location, checks, timeout_seconds)
        problems.extend(
            ConfigProblem("error" if item.severity == "error" else "warning",
                          item.location, item.message)
            for item in found)
    return problems


def verify_deep(
    freecad: FreeCADInstall, config: Config, selector: str | None = None,
    timeout_seconds: float = 600,
) -> tuple[list[ConfigProblem], int]:
    """The true dry run: apply every variant, recompute, validate each export, write nothing.

    Returns (problems, number of variants checked). Warnings are left to the model level, which
    reports each one once against the parameter that caused it.
    """
    plan = make_plan(config, selector)
    problems: list[ConfigProblem] = []
    checked = 0
    for outcome in run_plan(freecad, plan, timeout_seconds, dry_run=True):
        for variant in outcome.variants:
            checked += 1
            build_name, _, variant_name = variant.label.partition(":")
            location = f"builds.{build_name}.variants.{variant_name}"
            problems.extend(ConfigProblem("error", location, error) for error in variant.errors)
    return problems, checked


def check_requires(config: Config, freecad_version: str | None) -> list[ConfigProblem]:
    """Compare the running tools with the config's `requires:` pins.

    The fcbuild pin is always checked. The FreeCAD pin is checked once a FreeCAD is known.
    """
    problems: list[ConfigProblem] = []
    pins = (
        ("fcbuild", config.requires.fcbuild, __version__),
        ("freecad", config.requires.freecad, freecad_version),
    )
    for tool, spec, actual in pins:
        if spec is not None and actual is not None and not satisfies(actual, spec):
            problems.append(ConfigProblem(
                "error", f"requires.{tool}", f"this config requires {tool} {spec}, but {actual} is in use"))
    return problems

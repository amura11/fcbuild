"""Expand builds x variants x outputs into jobs, and catch output path collisions."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, Literal

from fcbuild.config import Build, Config, Scalar
from fcbuild.problems import ConfigError, ConfigProblem, suggest
from fcbuild.templates import TemplateError, expand_template

EXTENSIONS = {
    "step": "step", "stl": "stl", "3mf": "3mf", "brep": "brep", "iges": "iges",
    "obj": "obj", "fcstd": "FCStd", "pdf": "pdf", "png": "png",
}


@dataclass(frozen=True)
class PlannedExport:
    object_name: str
    kind: Literal["object", "page"]
    format: str
    path: Path  # absolute
    options: Mapping[str, Any]
    expect_solids: int | None
    output_index: int


@dataclass(frozen=True)
class Job:
    """One (build, variant): open the source once, apply parameters, write every export."""

    build: str
    variant: str
    source: Path
    parameters: Mapping[str, Scalar]
    exports: tuple[PlannedExport, ...]

    @property
    def label(self) -> str:
        return f"{self.build}:{self.variant}"


@dataclass(frozen=True)
class Plan:
    jobs: tuple[Job, ...]


def make_plan(config: Config, selector: str | None = None) -> Plan:
    """Plan every job, check for path collisions, then keep only what `selector` asks for.

    `selector` is `build` or `build:variant`. Raises ConfigError listing every problem.
    """
    problems: list[ConfigProblem] = []
    describe = _GitDescribe(config.base_dir)
    jobs = [job for build in config.builds for job in _jobs_for(build, config, describe, problems)]
    problems.extend(_collisions(jobs))
    problems.extend(_selector_problems(config, selector))
    if any(problem.severity == "error" for problem in problems):
        raise ConfigError(problems)
    if selector is not None:
        build_name, _, variant_name = selector.partition(":")
        jobs = [
            job for job in jobs
            if job.build == build_name and (not variant_name or job.variant == variant_name)
        ]
    return Plan(tuple(jobs))


class _GitDescribe:
    """`git describe`, run once and only if a template asks for it."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory
        self._value: str | None = None

    def __call__(self) -> str:
        if self._value is None:
            try:
                completed = subprocess.run(
                    ["git", "describe", "--tags", "--always", "--dirty"],
                    cwd=self._directory, capture_output=True, text=True, check=False, timeout=30,
                )
            except (OSError, subprocess.TimeoutExpired) as error:
                raise TemplateError(f"{{git_describe}}: cannot run git: {error}") from error
            if completed.returncode != 0:
                raise TemplateError(f"{{git_describe}}: {completed.stderr.strip() or 'git failed'}")
            self._value = completed.stdout.strip()
        return self._value


def _jobs_for(
    build: Build, config: Config, describe: _GitDescribe, problems: list[ConfigProblem]
) -> list[Job]:
    jobs: list[Job] = []
    for variant in build.variants:
        base_values = {
            "build": build.name, "variant": variant.name, "source": build.source.stem,
        }

        def lookup(name: str, extra: Mapping[str, str] = base_values) -> str:
            if name == "git_describe":
                return describe()
            return extra[name]

        exports: list[PlannedExport] = []
        for index, output in enumerate(build.outputs):
            if output.variants is not None and variant.name not in output.variants:
                continue
            location = f"builds.{build.name}.outputs[{index}]"
            try:
                directory = expand_template(output.output_dir, lookup)
                for kind, names in (("object", output.objects), ("page", output.pages)):
                    for object_name in names:
                        for fmt in output.formats:
                            values = {**base_values, "object": object_name, "ext": EXTENSIONS[fmt]}
                            filename = expand_template(
                                output.filename, partial(lookup, extra=values))
                            path = Path(os.path.normpath(config.base_dir / directory / filename))
                            exports.append(PlannedExport(
                                object_name, "object" if kind == "object" else "page", fmt, path,
                                output.format_options[fmt], output.expect_solids, index,
                            ))
            except TemplateError as error:
                problems.append(ConfigProblem("error", location, str(error)))
        if exports:
            jobs.append(Job(build.name, variant.name, build.source, variant.parameters, tuple(exports)))
    return jobs


def _collisions(jobs: list[Job]) -> list[ConfigProblem]:
    """Report each path written by more than one (job, output, object, format) combination."""
    writers: dict[Path, list[str]] = {}
    owners: dict[Path, str] = {}
    for job in jobs:
        for export in job.exports:
            writers.setdefault(export.path, []).append(
                f"{job.label} output #{export.output_index} ({export.object_name}, {export.format})"
            )
            owners.setdefault(export.path, job.build)
    return [
        ConfigProblem(
            "error", f"builds.{owners[path]}",
            f"{path} is written by {len(names)} outputs: {'; '.join(names)}"
            " (put {variant}, {object} or {ext} in the path)",
        )
        for path, names in writers.items() if len(names) > 1
    ]


def _selector_problems(config: Config, selector: str | None) -> list[ConfigProblem]:
    if selector is None:
        return []
    build_name, _, variant_name = selector.partition(":")
    builds = {build.name: build for build in config.builds}
    if build_name not in builds:
        return [ConfigProblem(
            "error", selector, f"no build named '{build_name}'{suggest(build_name, list(builds))}")]
    variants = [variant.name for variant in builds[build_name].variants]
    if variant_name and variant_name not in variants:
        return [ConfigProblem(
            "error", selector,
            f"build '{build_name}' has no variant '{variant_name}'{suggest(variant_name, variants)}")]
    return []

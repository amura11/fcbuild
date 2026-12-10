"""Load an fcbuild.yaml: parse, validate, check cross-references, merge defaults."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from fcbuild.problems import ConfigError, ConfigProblem, suggest
from fcbuild.schema import is_valid_name, load_schema, validate_schema
from fcbuild.templates import DIRECTORY_FIELDS, FILENAME_FIELDS, check_template
from fcbuild.versions import check_spec

CONFIG_FILE_NAME = "fcbuild.yaml"
DEFAULT_OUTPUT_DIR = "build/{build}/{variant}"
DEFAULT_FILENAME = "{object}.{ext}"
IMPLICIT_VARIANT = "default"
PAGE_FORMATS = frozenset({"pdf"})

Scalar = str | int | float | bool
FormatOptions = dict[str, dict[str, Any]]


@dataclass(frozen=True)
class Requires:
    fcbuild: str | None = None
    freecad: str | None = None


@dataclass(frozen=True)
class Variant:
    name: str
    parameters: dict[str, Scalar]  # fully resolved: `extends` already applied


@dataclass(frozen=True)
class OutputSpec:
    objects: tuple[str, ...]
    pages: tuple[str, ...]
    formats: tuple[str, ...]
    output_dir: str
    filename: str
    variants: tuple[str, ...] | None  # None = every variant of the build
    expect_solids: int | None
    format_options: FormatOptions  # cascade already merged, one entry per format in `formats`


@dataclass(frozen=True)
class Build:
    name: str
    source: Path  # absolute
    variants: tuple[Variant, ...]
    outputs: tuple[OutputSpec, ...]


@dataclass(frozen=True)
class Config:
    path: Path
    requires: Requires
    builds: tuple[Build, ...]
    manifest_path: Path | None = None
    warnings: tuple[ConfigProblem, ...] = field(default=())

    @property
    def manifest_file(self) -> Path:
        """Where `build` writes its manifest (the `manifest:` key, else build/manifest.json)."""
        return self.base_dir / (self.manifest_path or Path("build") / "manifest.json")

    @property
    def base_dir(self) -> Path:
        """Relative sources and output directories are relative to the config file."""
        return self.path.parent


def format_names() -> tuple[str, ...]:
    names: list[str] = load_schema()["definitions"]["output"]["properties"]["formats"]["items"][
        "enum"
    ]
    return tuple(names)


def find_config(start: Path, explicit: Path | None = None) -> Path:
    """`--config` wins; otherwise search `start` and its parents for fcbuild.yaml."""
    if explicit is not None:
        if not explicit.is_file():
            raise ConfigError(
                [ConfigProblem("error", str(explicit), "config file not found")], unreadable=True
            )
        return explicit.resolve()
    start = start.resolve()
    for directory in (start, *start.parents):
        candidate = directory / CONFIG_FILE_NAME
        if candidate.is_file():
            return candidate
    raise ConfigError(
        [ConfigProblem("error", str(start), f"no {CONFIG_FILE_NAME} in this directory or a parent")],
        unreadable=True,
    )


def load_config(path: Path) -> Config:
    """Parse and validate. Raises ConfigError carrying every problem found."""
    path = path.resolve()
    try:
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.SafeLoader)
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError([ConfigProblem("error", str(path), f"cannot read: {error}")], True) from error
    except yaml.YAMLError as error:
        raise ConfigError([ConfigProblem("error", str(path), f"invalid YAML: {error}")], True) from error

    problems = validate_schema(data)
    if isinstance(data, dict) and isinstance(data.get("requires"), dict):
        for tool, spec in data["requires"].items():
            problem = check_spec(spec) if isinstance(spec, str) else None
            if problem:
                problems.append(ConfigProblem("error", f"requires.{tool}", problem))
    builds: list[Build] = []
    if isinstance(data, dict) and isinstance(data.get("builds"), dict):
        defaults = _Defaults.from_data(data.get("defaults"), problems)
        for name, raw_build in data["builds"].items():
            if _has_error_under(problems, f"builds.{name}") or not is_valid_name(name):
                continue  # schema errors there; cross-checks would only add noise
            build = _build_one(str(name), raw_build, defaults, path.parent, problems)
            if build is not None:
                builds.append(build)

    errors = [problem for problem in problems if problem.severity == "error"]
    if errors:
        raise ConfigError(problems)
    raw_requires = data.get("requires") or {}
    return Config(
        path=path,
        requires=Requires(raw_requires.get("fcbuild"), raw_requires.get("freecad")),
        builds=tuple(builds),
        manifest_path=Path(data["manifest"]) if data.get("manifest") else None,
        warnings=tuple(problems),
    )


def _has_error_under(problems: list[ConfigProblem], location: str) -> bool:
    return any(
        problem.severity == "error"
        and (problem.location == location or problem.location.startswith((location + ".", location + "[")))
        for problem in problems
    )


@dataclass(frozen=True)
class _Defaults:
    output_dir: str | None
    filename: str | None
    formats: FormatOptions

    @staticmethod
    def from_data(raw: Any, problems: list[ConfigProblem]) -> _Defaults:
        if not isinstance(raw, dict) or _has_error_under(problems, "defaults"):
            return _Defaults(None, None, {})
        _check_templates(raw, "defaults", problems)
        return _Defaults(raw.get("output_dir"), raw.get("filename"), dict(raw.get("formats") or {}))


def _check_templates(raw: Mapping[str, Any], location: str, problems: list[ConfigProblem]) -> None:
    for key, allowed in (("output_dir", DIRECTORY_FIELDS), ("filename", FILENAME_FIELDS)):
        if key in raw:
            message = check_template(raw[key], allowed)
            if message:
                problems.append(ConfigProblem("error", f"{location}.{key}", message))


def _resolve_variants(
    where: str, raw: Mapping[str, Mapping[str, Any]], problems: list[ConfigProblem]
) -> dict[str, dict[str, Scalar]]:
    """Apply `extends` chains. Variants that fail (unknown parent, cycle) are left out."""
    resolved: dict[str, dict[str, Scalar]] = {}
    failed: set[str] = set()

    def resolve(name: str, chain: tuple[str, ...]) -> dict[str, Scalar] | None:
        if name in resolved:
            return resolved[name]
        if name in failed:
            return None
        if name in chain:
            cycle = " -> ".join((*chain[chain.index(name):], name))
            problems.append(ConfigProblem(
                "error", f"{where}.variants.{chain[-1]}.extends", f"extends cycle: {cycle}"))
            return None
        parent = raw[name].get("extends")
        parameters: dict[str, Scalar] = {}
        if parent is not None:
            if parent not in raw:
                problems.append(ConfigProblem(
                    "error", f"{where}.variants.{name}.extends",
                    f"unknown variant '{parent}'{suggest(parent, list(raw))}"))
                failed.add(name)
                return None
            inherited = resolve(parent, (*chain, name))
            if inherited is None:
                failed.add(name)
                return None
            parameters.update(inherited)
        parameters.update({key: value for key, value in raw[name].items() if key != "extends"})
        resolved[name] = parameters
        return parameters

    for variant_name in raw:
        resolve(variant_name, ())
    return resolved


def _build_one(
    name: str, raw: Mapping[str, Any], defaults: _Defaults, base_dir: Path,
    problems: list[ConfigProblem],
) -> Build | None:
    where = f"builds.{name}"
    errors_before = sum(problem.severity == "error" for problem in problems)
    _check_templates(raw, where, problems)

    raw_variants = raw.get("variants")
    variants: dict[str, dict[str, Scalar]]
    if raw_variants is None:
        variants = {IMPLICIT_VARIANT: {}}
    else:
        variants = _resolve_variants(where, raw_variants, problems)
    variant_names = list(raw_variants) if raw_variants is not None else [IMPLICIT_VARIANT]

    raw_outputs = raw["outputs"]
    output_list = raw_outputs if isinstance(raw_outputs, list) else [raw_outputs]
    outputs: list[OutputSpec] = []
    for index, raw_output in enumerate(output_list):
        location = f"{where}.outputs[{index}]" if isinstance(raw_outputs, list) else f"{where}.outputs"
        output = _output_one(location, raw_output, raw, defaults, variant_names, problems)
        if output is not None:
            outputs.append(output)

    if sum(problem.severity == "error" for problem in problems) > errors_before:
        return None
    return Build(
        name=name,
        source=(base_dir / raw["source"]).resolve(),
        variants=tuple(Variant(variant, variants[variant]) for variant in variant_names),
        outputs=tuple(outputs),
    )


def _output_one(
    location: str, raw: Mapping[str, Any], raw_build: Mapping[str, Any], defaults: _Defaults,
    variant_names: list[str], problems: list[ConfigProblem],
) -> OutputSpec | None:
    errors_before = sum(problem.severity == "error" for problem in problems)
    objects = tuple(raw.get("objects", ()))
    pages = tuple(raw.get("pages", ()))
    formats = tuple(raw["formats"])

    if objects and pages:
        problems.append(ConfigProblem("error", location, "use either 'objects' or 'pages', not both"))
    elif not objects and not pages:
        problems.append(ConfigProblem("error", location, "needs 'objects' or 'pages'"))
    elif pages:
        bad = [fmt for fmt in formats if fmt not in PAGE_FORMATS]
        if bad:
            problems.append(ConfigProblem(
                "error", f"{location}.formats", f"'pages' can only be exported as pdf, not {bad}"))
        if "expect" in raw:
            problems.append(ConfigProblem(
                "error", f"{location}.expect", "'expect' only applies to 'objects'"))
    elif "pdf" in formats:
        problems.append(ConfigProblem(
            "error", f"{location}.formats", "pdf exports TechDraw 'pages', not 'objects'"))

    _check_templates(raw, location, problems)

    filter_names = raw.get("variants")
    for variant in filter_names or ():
        if variant not in variant_names:
            problems.append(ConfigProblem(
                "error", f"{location}.variants",
                f"unknown variant '{variant}'{suggest(variant, variant_names)}"))

    for fmt in (key for key in raw if key in format_names() and key not in formats):
        problems.append(ConfigProblem(
            "warning", f"{location}.{fmt}", f"options for '{fmt}' ignored: not in this output's formats"))

    if sum(problem.severity == "error" for problem in problems) > errors_before:
        return None

    build_formats: Mapping[str, Any] = raw_build.get("formats") or {}
    options: FormatOptions = {
        fmt: {**defaults.formats.get(fmt, {}), **build_formats.get(fmt, {}), **raw.get(fmt, {})}
        for fmt in formats
    }
    return OutputSpec(
        objects=objects,
        pages=pages,
        formats=formats,
        output_dir=raw.get("output_dir") or raw_build.get("output_dir")
        or defaults.output_dir or DEFAULT_OUTPUT_DIR,
        filename=raw.get("filename") or raw_build.get("filename")
        or defaults.filename or DEFAULT_FILENAME,
        variants=tuple(filter_names) if filter_names is not None else None,
        expect_solids=(raw.get("expect") or {}).get("solids"),
        format_options=options,
    )

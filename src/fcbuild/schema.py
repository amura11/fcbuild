"""JSON Schema validation that reports many problems instead of stopping at the first.

fastjsonschema raises on the first error. To report every problem at once we validate the
top level, then each build, variant and output separately against the same published schema.
"""

from __future__ import annotations

import copy
import functools
import json
import re
from collections.abc import Callable
from importlib import resources
from typing import Any

import fastjsonschema

from fcbuild.problems import ConfigProblem

NAME_PATTERN = "^[A-Za-z0-9_][A-Za-z0-9_.-]*$"
_NAME = re.compile(NAME_PATTERN)
_DRAFT = "http://json-schema.org/draft-07/schema#"

Validator = Callable[[Any], Any]


def is_valid_name(name: object) -> bool:
    return isinstance(name, str) and _NAME.match(name) is not None


@functools.cache
def load_schema() -> dict[str, Any]:
    text = resources.files("fcbuild").joinpath("fcbuild.schema.json").read_text(encoding="utf-8")
    schema: dict[str, Any] = json.loads(text)
    return schema


def _subschema(definition: str, loosen: dict[str, dict[str, Any]] | None = None) -> Validator:
    """Compile one definition, with some of its child properties loosened to a bare type."""
    definitions = copy.deepcopy(load_schema()["definitions"])
    for property_name, replacement in (loosen or {}).items():
        definitions[definition]["properties"][property_name] = replacement
    return fastjsonschema.compile(
        {"$schema": _DRAFT, "definitions": definitions, "$ref": f"#/definitions/{definition}"}
    )


@functools.cache
def _top_validator() -> Validator:
    schema = copy.deepcopy(load_schema())
    schema["properties"]["builds"] = {"type": "object", "minProperties": 1}
    return fastjsonschema.compile(schema)


@functools.cache
def _build_validator() -> Validator:
    return _subschema(
        "build", {"outputs": {"type": ["object", "array"]}, "variants": {"type": "object"}}
    )


@functools.cache
def _output_validator() -> Validator:
    return _subschema("output")


@functools.cache
def _variant_validator() -> Validator:
    return _subschema("variant")


def _check(validator: Validator, value: Any, location: str, problems: list[ConfigProblem]) -> None:
    try:
        validator(value)
    except fastjsonschema.JsonSchemaValueException as error:
        name = error.name or "data"
        relative = name.removeprefix("data")
        message = (error.message or "invalid").removeprefix(name).strip()
        full_location = (location + relative).lstrip(".") or "config"
        problems.append(ConfigProblem("error", full_location, message))


def validate_schema(data: Any) -> list[ConfigProblem]:
    """Validate a parsed config and return every schema problem found."""
    problems: list[ConfigProblem] = []
    _check(_top_validator(), data, "", problems)
    if not isinstance(data, dict) or not isinstance(data.get("builds"), dict):
        return problems

    for build_name, build in data["builds"].items():
        build_location = f"builds.{build_name}"
        if not is_valid_name(build_name):
            problems.append(ConfigProblem(
                "error", build_location, f"build name must match {NAME_PATTERN}"))
        _check(_build_validator(), build, build_location, problems)
        if not isinstance(build, dict):
            continue

        variants = build.get("variants")
        if isinstance(variants, dict):
            for variant_name, variant in variants.items():
                variant_location = f"{build_location}.variants.{variant_name}"
                if not is_valid_name(variant_name):
                    problems.append(ConfigProblem(
                        "error", variant_location, f"variant name must match {NAME_PATTERN}"))
                _check(_variant_validator(), variant, variant_location, problems)

        outputs = build.get("outputs")
        if isinstance(outputs, dict):
            _check(_output_validator(), outputs, f"{build_location}.outputs", problems)
        elif isinstance(outputs, list):
            if not outputs:
                problems.append(ConfigProblem(
                    "error", f"{build_location}.outputs", "must contain at least one output"))
            for index, output in enumerate(outputs):
                _check(_output_validator(), output, f"{build_location}.outputs[{index}]", problems)
    return problems

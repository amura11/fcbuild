"""Version ranges for `requires:` (">=0.3,<0.4"). Small on purpose: no third-party code."""

from __future__ import annotations

import operator
import re
from collections.abc import Callable

_CLAUSE = re.compile(r"^(>=|<=|==|!=|>|<)\s*(\d+(?:\.\d+)*)(\.\*)?$")
_VERSION = re.compile(r"^\s*v?(\d+(?:\.\d+)*)")
_OPERATORS: dict[str, Callable[[tuple[int, ...], tuple[int, ...]], bool]] = {
    ">=": operator.ge, "<=": operator.le, ">": operator.gt, "<": operator.lt,
    "==": operator.eq, "!=": operator.ne,
}


def parse_version(text: str) -> tuple[int, ...]:
    """'1.1.4' -> (1, 1, 4). Anything after the numeric part ('rc1', '.dev2') is ignored."""
    match = _VERSION.match(text)
    if match is None:
        raise ValueError(f"not a version: {text!r}")
    return tuple(int(part) for part in match.group(1).split("."))


def _padded(left: tuple[int, ...], right: tuple[int, ...]) -> tuple[tuple[int, ...], tuple[int, ...]]:
    size = max(len(left), len(right))
    return left + (0,) * (size - len(left)), right + (0,) * (size - len(right))


def check_spec(spec: str) -> str | None:
    """Return a description of what is wrong with `spec`, or None if it parses."""
    clauses = [clause.strip() for clause in spec.split(",")]
    if not spec.strip() or not all(clauses):
        return "empty version range"
    for clause in clauses:
        match = _CLAUSE.match(clause)
        if match is None:
            return f"cannot parse '{clause}' (expected e.g. '>=1.0', '<1.2', '==1.1.*')"
        if match.group(3) and match.group(1) not in ("==", "!="):
            return f"'.*' only works with == and != (in '{clause}')"
    return None


def satisfies(version: str, spec: str) -> bool:
    """Does `version` meet every clause of `spec`? Raises ValueError if `spec` is malformed."""
    problem = check_spec(spec)
    if problem:
        raise ValueError(problem)
    actual = parse_version(version)
    for clause in (part.strip() for part in spec.split(",")):
        match = _CLAUSE.match(clause)
        assert match is not None  # check_spec accepted it
        compare, wanted_text, wildcard = match.groups()
        wanted = tuple(int(part) for part in wanted_text.split("."))
        if wildcard:  # ==1.1.* means "starts with 1.1"
            matches = actual[: len(wanted)] == wanted
            ok = matches if compare == "==" else not matches
        else:
            left, right = _padded(actual, wanted)
            ok = _OPERATORS[compare](left, right)
        if not ok:
            return False
    return True

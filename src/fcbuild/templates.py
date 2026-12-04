"""`{placeholder}` templates for output_dir and filename."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from string import Formatter

DIRECTORY_FIELDS = frozenset({"build", "variant", "source", "git_describe"})
FILENAME_FIELDS = DIRECTORY_FIELDS | {"object", "ext"}


class TemplateError(ValueError):
    """A template is malformed or names a placeholder that cannot be filled."""


def _parse(template: str) -> list[tuple[str, str | None]]:
    """Split into (literal text, placeholder name or None)."""
    try:
        parts = list(Formatter().parse(template))
    except ValueError as error:
        raise TemplateError(f"malformed template {template!r}: {error}") from error
    parsed: list[tuple[str, str | None]] = []
    for literal, field_name, format_spec, conversion in parts:
        if field_name is not None:
            if format_spec or conversion:
                raise TemplateError(f"format specs are not supported in {template!r}")
            if not field_name.isidentifier():
                raise TemplateError(f"invalid placeholder '{{{field_name}}}' in {template!r}")
        parsed.append((literal, field_name))
    return parsed


def check_template(template: str, allowed: Iterable[str]) -> str | None:
    """Return a problem description, or None if the template is fine."""
    allowed_names = set(allowed)
    try:
        names = [name for _, name in _parse(template) if name is not None]
    except TemplateError as error:
        return str(error)
    for name in names:
        if name not in allowed_names:
            choices = ", ".join(f"{{{item}}}" for item in sorted(allowed_names))
            return f"unknown placeholder '{{{name}}}' in {template!r} (allowed: {choices})"
    return None


def expand_template(template: str, lookup: Callable[[str], str]) -> str:
    """Fill a template. `lookup` is called only for placeholders actually used."""
    pieces: list[str] = []
    for literal, name in _parse(template):
        pieces.append(literal)
        if name is not None:
            pieces.append(lookup(name))
    return "".join(pieces)

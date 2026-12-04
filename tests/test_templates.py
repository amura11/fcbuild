from __future__ import annotations

import pytest

from fcbuild.templates import FILENAME_FIELDS, TemplateError, check_template, expand_template


def test_expand_fills_placeholders() -> None:
    values = {"object": "Body", "variant": "small", "ext": "step"}
    assert expand_template("{object}-{variant}.{ext}", values.__getitem__) == "Body-small.step"


def test_expand_unescapes_braces() -> None:
    assert expand_template("{{literal}}-{x}", {"x": "1"}.__getitem__) == "{literal}-1"


def test_lookup_only_called_for_used_placeholders() -> None:
    seen: list[str] = []

    def lookup(name: str) -> str:
        seen.append(name)
        return "v"

    expand_template("{a}", lookup)
    assert seen == ["a"]


def test_check_accepts_known_placeholders() -> None:
    assert check_template("{object}.{ext}", FILENAME_FIELDS) is None


@pytest.mark.parametrize("template", ["{nope}", "{object.x}", "{}", "{object:>5}", "{object", "{0}"])
def test_check_rejects_bad_templates(template: str) -> None:
    assert check_template(template, FILENAME_FIELDS) is not None


def test_expand_raises_on_malformed() -> None:
    with pytest.raises(TemplateError):
        expand_template("{oops", {}.__getitem__)

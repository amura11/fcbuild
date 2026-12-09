"""Mapping a problem's config location to a line of the YAML file."""

from __future__ import annotations

import textwrap

from fcbuild.locations import line_of

CONFIG = textwrap.dedent("""\
    version: 1
    requires:
      freecad: ">=1.0"
    builds:
      box:
        source: box.FCStd
        variants:
          small:
            Spreadsheet.Width: 30
          large:
            extends: small
        outputs:
          - objects: [Body]
            formats: [step]
          - objects: [Lid]
            formats: [stl]
""")


def test_finds_nested_keys_and_list_items() -> None:
    assert line_of(CONFIG, "requires.freecad") == 3
    assert line_of(CONFIG, "builds.box.source") == 6
    assert line_of(CONFIG, "builds.box.outputs[0].formats") == 14
    assert line_of(CONFIG, "builds.box.outputs[1].objects") == 15


def test_parameter_paths_contain_dots() -> None:
    assert line_of(CONFIG, "builds.box.variants.small.Spreadsheet.Width") == 9


def test_falls_back_to_the_deepest_part_that_exists() -> None:
    # `large` inherits the parameter, so only the variant itself can be pointed at
    assert line_of(CONFIG, "builds.box.variants.large.Spreadsheet.Width") == 10
    assert line_of(CONFIG, "builds.box.outputs[7].formats") == 12


def test_unknown_locations_and_bad_yaml_have_no_line() -> None:
    assert line_of(CONFIG, "nothing.here") is None
    assert line_of("a: [unclosed", "a") is None
    assert line_of("", "builds") is None

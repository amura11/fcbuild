from __future__ import annotations

import json
from pathlib import Path

import pytest

from fcbuild.config import Config, find_config, format_names, load_config
from fcbuild.problems import ConfigError

FIXTURES = Path(__file__).parent / "fixtures"

MINIMAL = """
version: 1
builds:
  part:
    source: part.FCStd
    outputs: {objects: [Body], formats: [step]}
"""


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "fcbuild.yaml"
    path.write_text(text)
    return path


def problems_of(tmp_path: Path, text: str) -> list[str]:
    with pytest.raises(ConfigError) as error:
        load_config(write(tmp_path, text))
    return [str(problem) for problem in error.value.problems]


def load(tmp_path: Path, text: str) -> Config:
    return load_config(write(tmp_path, text))


def test_design_doc_example_loads() -> None:
    config = load_config(FIXTURES / "fcbuild.yaml")
    assert [build.name for build in config.builds] == ["enclosure", "enclosure-drawings", "bracket"]
    bracket = config.builds[2]
    assert [variant.name for variant in bracket.variants] == ["default"]  # implicit variant
    assert len(bracket.outputs) == 2


def test_extends_inherits_and_overrides() -> None:
    enclosure = load_config(FIXTURES / "fcbuild.yaml").builds[0]
    variants = {variant.name: variant.parameters for variant in enclosure.variants}
    assert variants["large-thick"] == {"Spreadsheet.Width": 120, "Params.WallThickness": 3.0}
    assert variants["large"] == {"Spreadsheet.Width": 120}


def test_extends_chain_resolves_regardless_of_order(tmp_path: Path) -> None:
    config = load(tmp_path, """
version: 1
builds:
  part:
    source: p.FCStd
    variants:
      c: {extends: b, Box.Height: 3}
      b: {extends: a, Box.Width: 2}
      a: {Box.Length: 1}
    outputs: {objects: [Box], formats: [step]}
""")
    resolved = {variant.name: variant.parameters for variant in config.builds[0].variants}
    assert resolved["c"] == {"Box.Length": 1, "Box.Width": 2, "Box.Height": 3}


def test_format_options_cascade_defaults_build_output() -> None:
    bracket = load_config(FIXTURES / "fcbuild.yaml").builds[2]
    stl = bracket.outputs[1].format_options["stl"]
    assert stl == {"linear_deflection": 0.01, "angular_deflection": 0.3}


def test_build_level_format_options(tmp_path: Path) -> None:
    config = load(tmp_path, """
version: 1
defaults: {formats: {stl: {linear_deflection: 0.1, angular_deflection: 0.5}}}
builds:
  part:
    source: p.FCStd
    formats: {stl: {linear_deflection: 0.2}}
    outputs: {objects: [Box], formats: [stl]}
""")
    assert config.builds[0].outputs[0].format_options["stl"] == {
        "linear_deflection": 0.2, "angular_deflection": 0.5}


def test_source_is_relative_to_config_file(tmp_path: Path) -> None:
    config = load(tmp_path, MINIMAL)
    assert config.builds[0].source == (tmp_path / "part.FCStd").resolve()


def test_unknown_key_is_reported_with_path(tmp_path: Path) -> None:
    messages = problems_of(tmp_path, MINIMAL.replace("source:", "sauce: x\n    source:"))
    assert any("builds.part" in message and "sauce" in message for message in messages)


def test_all_problems_reported_at_once(tmp_path: Path) -> None:
    messages = problems_of(tmp_path, """
version: 1
builds:
  one:
    source: a.FCStd
    outputs: {objects: [A], formats: [bogus]}
  two:
    source: b.FCStd
    variants: {x: {extends: nope}}
    outputs: {formats: [step]}
  three:
    outputs: {objects: [C], formats: [step]}
""")
    assert len(messages) >= 3
    joined = "\n".join(messages)
    assert "builds.one.outputs.formats[0]" in joined
    assert "builds.two" in joined
    assert "builds.three" in joined


def test_missing_version_and_builds(tmp_path: Path) -> None:
    assert problems_of(tmp_path, "defaults: {}\n")


def test_unknown_extends_suggests_closest(tmp_path: Path) -> None:
    messages = problems_of(tmp_path, """
version: 1
builds:
  part:
    source: p.FCStd
    variants: {small: {Box.Width: 1}, big: {extends: smal}}
    outputs: {objects: [Box], formats: [step]}
""")
    assert any("did you mean 'small'" in message for message in messages)


@pytest.mark.parametrize("variants", [
    "a: {extends: a}",
    "a: {extends: b}\n      b: {extends: a}",
    "a: {extends: b}\n      b: {extends: c}\n      c: {extends: a}",
])
def test_extends_cycles_are_errors(tmp_path: Path, variants: str) -> None:
    messages = problems_of(tmp_path, f"""
version: 1
builds:
  part:
    source: p.FCStd
    variants:
      {variants}
    outputs: {{objects: [Box], formats: [step]}}
""")
    assert sum("cycle" in message for message in messages) == 1


def test_output_variant_filter_must_name_real_variants(tmp_path: Path) -> None:
    messages = problems_of(tmp_path, """
version: 1
builds:
  part:
    source: p.FCStd
    variants: {small: {Box.Width: 1}}
    outputs: {objects: [Box], formats: [step], variants: [smal]}
""")
    assert any("unknown variant 'smal'" in message and "small" in message for message in messages)


def test_default_variant_is_valid_filter_when_no_variants(tmp_path: Path) -> None:
    load(tmp_path, MINIMAL.replace("formats: [step]}", "formats: [step], variants: [default]}"))


@pytest.mark.parametrize("output, expected", [
    ("{pages: [P], objects: [B], formats: [pdf]}", "not both"),
    ("{formats: [step]}", "needs 'objects' or 'pages'"),
    ("{pages: [P], formats: [step]}", "only be exported as pdf"),
    ("{objects: [B], formats: [pdf]}", "TechDraw"),
    ("{pages: [P], formats: [pdf], expect: {solids: 1}}", "only applies to 'objects'"),
])
def test_output_kind_rules(tmp_path: Path, output: str, expected: str) -> None:
    text = MINIMAL.replace("{objects: [Body], formats: [step]}", output)
    assert any(expected in message for message in problems_of(tmp_path, text))


def test_unknown_template_placeholder(tmp_path: Path) -> None:
    text = MINIMAL.replace("formats: [step]}", "formats: [step], filename: '{nope}.{ext}'}")
    assert any("unknown placeholder" in message for message in problems_of(tmp_path, text))


def test_object_placeholder_not_allowed_in_output_dir(tmp_path: Path) -> None:
    text = MINIMAL.replace("version: 1", "version: 1\ndefaults: {output_dir: 'out/{object}'}")
    assert any("defaults.output_dir" in message for message in problems_of(tmp_path, text))


def test_options_for_unexported_format_warn(tmp_path: Path) -> None:
    config = load(tmp_path, MINIMAL.replace(
        "formats: [step]}", "formats: [step], stl: {linear_deflection: 0.1}}"))
    assert [warning.severity for warning in config.warnings] == ["warning"]


@pytest.mark.parametrize("snippet", [
    "Box.Width: [1, 2]", "Box.Width: null", "Width: 1", "Box.Width.X: 1",
])
def test_bad_parameter_keys_or_values(tmp_path: Path, snippet: str) -> None:
    text = MINIMAL.replace("source: part.FCStd", f"source: part.FCStd\n    variants: {{v: {{{snippet}}}}}")
    assert problems_of(tmp_path, text)


def test_parameters_accept_unit_strings_and_numbers(tmp_path: Path) -> None:
    config = load(tmp_path, MINIMAL.replace(
        "source: part.FCStd",
        "source: part.FCStd\n    variants: {v: {Box.Width: '80 mm', Box.Angle: 15, Box.On: true}}"))
    assert config.builds[0].variants[0].parameters == {
        "Box.Width": "80 mm", "Box.Angle": 15, "Box.On": True}


@pytest.mark.parametrize("name", ["bad name", "a/b", "a:b", ".hidden", ""])
def test_bad_build_names(tmp_path: Path, name: str) -> None:
    assert problems_of(tmp_path, MINIMAL.replace("  part:", f"  '{name}':"))


def test_invalid_yaml_is_unreadable(tmp_path: Path) -> None:
    with pytest.raises(ConfigError) as error:
        load_config(write(tmp_path, "builds: [unclosed"))
    assert error.value.unreadable


def test_find_config_walks_up_parents(tmp_path: Path) -> None:
    write(tmp_path, MINIMAL)
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)
    assert find_config(nested) == tmp_path.resolve() / "fcbuild.yaml"


def test_find_config_explicit_and_missing(tmp_path: Path) -> None:
    with pytest.raises(ConfigError) as error:
        find_config(tmp_path, tmp_path / "nope.yaml")
    assert error.value.unreadable
    with pytest.raises(ConfigError):
        find_config(tmp_path)  # no fcbuild.yaml here; tmp dirs have none above either


def test_schema_format_enum_matches_worker_exporters() -> None:
    assert set(format_names()) == {
        "step", "stl", "3mf", "brep", "iges", "obj", "fcstd", "pdf", "png"}
    schema = json.loads((Path(__file__).parents[1] / "src/fcbuild/fcbuild.schema.json").read_text())
    assert schema["$schema"].startswith("http://json-schema.org/draft-07")


def test_x_keys_allow_shared_anchors(tmp_path: Path) -> None:
    config = load(tmp_path, """
version: 1
x-outputs: &outs {objects: [Body], formats: [step]}
defaults:
  x-note: free text
builds:
  a:
    x-local: 1
    source: a.FCStd
    outputs: *outs
  b:
    source: b.FCStd
    outputs: *outs
""")
    assert [build.name for build in config.builds] == ["a", "b"]


def test_other_unknown_keys_still_rejected(tmp_path: Path) -> None:
    assert problems_of(tmp_path, MINIMAL + "y-extra: 1\n")


def test_manifest_path_defaults_and_overrides(tmp_path: Path) -> None:
    assert load(tmp_path, MINIMAL).manifest_file == tmp_path / "build" / "manifest.json"
    config = load(tmp_path, MINIMAL + "manifest: out/state/manifest.json\n")
    assert config.manifest_file == tmp_path / "out" / "state" / "manifest.json"

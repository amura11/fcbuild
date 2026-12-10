# Configuration

The config is a set of named **builds**. Each build works on exactly one source file and owns its
variants and outputs; it produces every combination of its variants and outputs. `fcbuild.yaml` is
found in the current directory or a parent; `--config` overrides.

```yaml
version: 1

requires:
  fcbuild: ">=0.2,<0.3"
  freecad: ">=1.0,<1.2"

manifest: build/manifest.json       # optional: where `build` records outputs and cache keys

defaults:
  output_dir: build/{build}/{variant}
  formats:
    stl: {linear_deflection: 0.05, angular_deflection: 0.3}

builds:
  enclosure:
    source: cad/enclosure.FCStd
    variants:
      small:
        Spreadsheet.Width: 80       # spreadsheet alias
        Params.WallThickness: 2.0   # VarSet property
      large:
        Spreadsheet.Width: 120
      large-thick:
        extends: large
        Params.WallThickness: 3.0
    outputs:
      objects: [Body, Lid]
      formats: [step, stl, 3mf]
      expect: {solids: 1}
      filename: "{object}-{variant}.{ext}"

  drawings:                         # same source, different task
    source: cad/enclosure.FCStd
    outputs:
      pages: [Sheet1]
      formats: [pdf]

  bracket:                          # no variants: one build at saved values
    source: cad/bracket.FCStd
    outputs:
      - objects: [Bracket]
        formats: [step]
      - objects: [Bracket]
        formats: [stl]
        stl: {linear_deflection: 0.01}   # finer mesh for printing
```

## Rules

- **One build, one source.** Several builds may share a source; each opens its own fresh copy.
- **Variants** map a name to parameter overrides. Omit `variants` and the build runs once as an
  implicit `default` variant at the model's saved values.
- **`outputs`** is a mapping or a list of mappings. A single mapping is shorthand for a one-item list.
- **A per-output `variants:` list** restricts that output to some variants.
- **Parameter paths** are `Object.Property`. `Object` matches by Label first, then internal Name;
  ambiguity is a verify error.
- **Spreadsheet cells** are addressed by alias (`Spreadsheet.Width`), never by cell (`B2`).
- **Values** are YAML scalars; strings with units (`"80 mm"`, `"15 deg"`) go through FreeCAD's unit
  parser.
- **Templates** in `filename` and `output_dir`: `{build}`, `{variant}`, `{object}`, `{source}`,
  `{ext}`, `{git_describe}`.
- **Format options** cascade: `defaults.formats`, then the build, then the output.
- **`extends: <variant>`** starts a variant from another variant's values. Chains are allowed;
  cycles and unknown names are errors. To share parameters across builds, use YAML anchors.
- **`x-` keys** are ignored at the top level, in `defaults`, in a
  build or in an output, so an anchor can live in its own key:
  `x-params: &params {Params.Width: 80}`.
- **`expect: {solids: N}`** fails an export whose shape has a different solid count.
- **`requires`** pins the tools; `verify` and `build` fail outside the ranges (`==1.1.*` works too).

## Formats

`step`, `stl`, `3mf`, `brep`, `iges`, `obj`, `fcstd` (a recomputed copy with the variant baked in),
and the GUI-stage `pdf` (TechDraw) and `png`. See [Outputs and caching](outputs.md).

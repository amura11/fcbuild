# fcbuild

A declarative build tool for FreeCAD. One YAML file says which `.FCStd` sources to open, which
parameters to set for each variant, and which objects to export. `fcbuild` applies the variants,
recomputes, checks every shape, and writes STEP, STL, 3MF, BREP, IGES, OBJ, FCStd, PDF and PNG
files, the same way on your machine and in CI.

```yaml
# yaml-language-server: $schema=https://amura11.github.io/fcbuild/schema/v1/fcbuild.schema.json
version: 1
builds:
  enclosure:
    source: cad/enclosure.FCStd
    variants:
      small: {Spreadsheet.Width: 80}
      large: {Spreadsheet.Width: 120}
    outputs:
      objects: [Body, Lid]
      formats: [step, stl]
```

- `fcbuild verify` catches wrong names, unit mismatches, expression-bound parameters and broken
  geometry before anything is built.
- `fcbuild build` skips what is already up to date and records every output's SHA-256 in
  `build/manifest.json`.
- The orchestrator is plain Python and never imports FreeCAD; FreeCAD work happens in a separate
  process, so a crash fails one job instead of the whole build.

Start with [Getting started](getting-started.md).

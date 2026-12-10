# Outputs and caching

Each job opens a fresh copy of the source, applies the variant's parameters, recomputes, and only
exports if every target shape is valid. An invalid variant fails its job and the build exits 1;
nothing half-broken reaches `build/`.

## PDF and PNG

```yaml
outputs:
  - objects: [Body]
    formats: [step, png]
    png: {width: 1024, height: 768, view: isometric, background: white}
  - pages: [Sheet1]          # a TechDraw page
    formats: [pdf]
```

`pdf` exports TechDraw pages. `png` renders one object alone, fitted to the picture (`view` is
`isometric`, `front`, `rear`, `top`, `bottom`, `left` or `right`; `background` is `white`, `black`,
`transparent` or `current`). Both need FreeCAD's GUI program, which runs as a second pass under
`xvfb-run` (Linux needs `xvfb`; the Docker image has it) with its own throwaway home directory, so
your FreeCAD preferences are never read or changed. A variant is written only once every pass
succeeded. PNG pixels depend on the GPU and driver, so they are not byte-reproducible across
machines.

## Caching

`build` skips a variant whose outputs are up to date. The cache key, stored in
`build/manifest.json`, hashes the source bytes, the variant's parameters, every export's object,
format, options and destination, and the fcbuild and FreeCAD versions. Deleting or editing an output
rebuilds it. The key also covers every `.FCStd` the source links to, directly or through other linked
files (such as a shared `parameters.FCStd`), so editing a linked document rebuilds the parts that use
it. It cannot see files that are not FreeCAD links (imported STEP files, spreadsheet imports); use
`build --no-cache` after changing those.

## Manifest and reproducibility

`build/manifest.json` (or the path set by the `manifest:` config key) lists every output with its variant, parameters and SHA-256. STEP, IGES, 3MF
and FCStd embed the time they were written, so only BREP, STL and OBJ are byte-identical between runs.

# Getting started

## Install

```bash
uv tool install fcbuild                  # or: pipx install fcbuild
curl -fsSL https://raw.githubusercontent.com/amura11/fcbuild/main/install.sh | sh
```

The script installs a single checksum-verified `fcbuild.pyz`; it needs POSIX `sh`, `curl` or `wget`,
and Python 3.10+. You also need FreeCAD 1.0 or later. fcbuild finds it through `--freecad`, the
`FCBUILD_FREECAD` environment variable, `FreeCADCmd` / `freecadcmd` on `PATH`, then known install
locations (AppImage, Flatpak, `/Applications`, `Program Files`).

```bash
fcbuild doctor        # finds FreeCAD, prints versions, exports a test box in each format
```

## First build

```bash
fcbuild init --ci github              # starter fcbuild.yaml and a GitHub workflow
fcbuild inspect cad/enclosure.FCStd   # the object, alias and VarSet names you can use
fcbuild verify
fcbuild build
```

`inspect` exists because writing the config is the annoying part: it lists exactly the names
`verify` checks against.

## Editor support

Add the `$schema` comment shown on the [home page](index.md) and editors with the YAML language
server (VS Code, JetBrains) give autocomplete and inline errors. `fcbuild init` writes it for you.
The URL carries the config format version (`v1` for `version: 1`), so it never changes under you.

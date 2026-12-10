# Commands

| Command | What it does |
| --- | --- |
| `fcbuild init [--ci github]` | write a starter `fcbuild.yaml` (and a GitHub workflow) |
| `fcbuild inspect FILE [--all]` | list objects, spreadsheet aliases and VarSet properties |
| `fcbuild verify [--level L] [--format F]` | check the config against the models |
| `fcbuild list` | show the variants x outputs that would be produced |
| `fcbuild build [name[:variant]] [--no-cache]` | build, then write the manifest (`build/manifest.json` by default) |
| `fcbuild doctor` | find FreeCAD, print versions, run a smoke export per format |
| `fcbuild self-update` | update a script install; other installs print the right command |

**Exit codes:** 0 success, 1 build or verify failure, 2 bad config or usage.

**Finding FreeCAD:** `--freecad`, then `FCBUILD_FREECAD`, then `FreeCADCmd` / `freecadcmd` on
`PATH`, then known install locations.

`build` always runs the `model` verify level first.

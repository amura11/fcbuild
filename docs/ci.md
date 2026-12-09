# CI

`fcbuild init --ci github` writes a workflow that runs `verify`, then `build`, and attaches
`build/` to a release.

```yaml
- uses: amura11/fcbuild-action@v0
  with:
    command: build        # or verify
    config: fcbuild.yaml
    level: deep           # verify only
    freecad: "1.1"
    upload-artifact: true
```

The action wraps the Docker image
`ghcr.io/amura11/fcbuild:<fcbuild version>-freecad<series>` (for example `0.1.0-freecad1.1`; also
`latest-freecad1.1` and `latest`). `verify` runs with `--format github`, so problems appear inline
on the pull request.

Without GitHub, install with `uv tool install fcbuild` or the install script and run
`fcbuild verify --level deep && fcbuild build`; the exit code is all a CI system needs.
`fcbuild doctor` is a quick first step to see which FreeCAD the runner has.

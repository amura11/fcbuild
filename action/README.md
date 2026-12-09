# fcbuild-action

A thin wrapper around the `ghcr.io/amura11/fcbuild` image. This folder is the source of the
`amura11/fcbuild-action` repository: publish its contents at the root of that repo and tag `v0`.

```yaml
- uses: actions/checkout@v4
- uses: amura11/fcbuild-action@v0
  with:
    command: build          # or verify (problems are annotated inline on the pull request)
    level: model            # verify only: schema | model | deep
    config: fcbuild.yaml
    variant: ""             # all; or "enclosure" / "enclosure:small"
    freecad: "1.1"          # which FreeCAD series (image tag)
    upload-artifact: true   # attach build/ to the run
```

`fcbuild init --ci github` writes a ready-made workflow that uses this action and attaches the
outputs to a GitHub release.

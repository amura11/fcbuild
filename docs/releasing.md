# Releasing

For maintainers.

1. Set `__version__` in `src/fcbuild/__init__.py` and update `CHANGELOG.md`.
2. Push a tag `vX.Y.Z` that matches it. `.github/workflows/release.yml` builds the wheel, sdist and
   `fcbuild.pyz`, creates the GitHub release, publishes to PyPI and pushes the Docker images.
3. `.github/workflows/docs.yml` publishes the docs and the schema on every push to `main`.

**One-time setup:** enable PyPI trusted publishing for the repo (environment `pypi`), allow the
workflow to write packages, publish `action/` as `amura11/fcbuild-action` with tag `v0`, and set
Pages to "GitHub Actions" in the repository settings.

## Schema URLs

- `https://amura11.github.io/fcbuild/schema/v1/fcbuild.schema.json` is the schema for config
  `version: 1`. It only ever changes in backward-compatible ways.
- For a schema frozen at one release, use the tag on GitHub instead:
  `https://raw.githubusercontent.com/amura11/fcbuild/vX.Y.Z/src/fcbuild/fcbuild.schema.json`. The
  Pages site is replaced on each deploy, so it only carries the current `v1`.

A breaking config change means `version: 2` and a new `v2` URL; `v1` stays.

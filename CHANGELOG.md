# Changelog

## Unreleased

- The build cache now follows links to other `.FCStd` files (a shared parameters document, for
  example), including links of links, and rebuilds when any of them changes. Each manifest entry
  lists its `dependencies`. Existing caches rebuild once.
- `manifest:` config key sets where `build` writes its manifest (default `build/manifest.json`).
- Keys starting with `x-` are allowed at the top level and in `defaults`, builds and outputs, so
  shared settings can live in a YAML anchor (as in Docker Compose).

## 0.1.0

First usable release; the config format (`version: 1`) may still change before 1.0.

- Docs site (MkDocs, published to GitHub Pages) and a stable schema URL per config version:
  `https://amura11.github.io/fcbuild/schema/v1/fcbuild.schema.json`. `fcbuild init` now writes it.
- `verify --level deep`, `--format json|github`, the build cache, `pdf` and `png` outputs and
  `fcbuild doctor` (Phase 6).

## 0.0.1

- Name claim on PyPI.

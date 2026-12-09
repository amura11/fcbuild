# Verify

`fcbuild verify` reports every problem at once rather than stopping at the first.

| Level | Needs FreeCAD | What it checks |
| --- | --- | --- |
| `schema` | no | the YAML against the JSON Schema, variant filters, output path collisions, `requires:` |
| `model` (default) | yes | sources open; parameter paths, units and bindings; output objects and pages exist |
| `deep` | yes | a true dry run: every variant is applied and recomputed, each exported shape is valid with the expected solid count; nothing is written |

Each level includes the previous one. `schema` is instant and suits a pre-commit hook; `deep` runs
after `model` passes, since its errors would otherwise repeat as recompute failures.

**Errors** include an unresolved name (with "did you mean" suggestions), a value of the wrong type
or unit, a parameter driven by an expression (the override would be overwritten), a missing output
object, and a variant that does not recompute cleanly. **Warnings** include a spreadsheet alias
holding a formula the override replaces, and a file saved with touched or errored objects.

## Report formats

- Human text (default).
- `--format json` prints one document: `ok`, `exit_code`, `freecad`, `summary`, and `problems`,
  each with `file` and `line`.
- `--format github` prints `::error file=...,line=...` lines that GitHub shows inline on pull requests.

Line numbers point at the offending key in `fcbuild.yaml`, including dotted parameter paths such as
`Spreadsheet.Width`.

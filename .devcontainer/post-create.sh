#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

# The project isn't scaffolded yet on first build, so only sync when there's something to sync.
if [ -f pyproject.toml ]; then
  uv sync
fi

uv --version
python3 --version
"${FCBUILD_FREECAD}" --version || echo "FreeCAD at ${FCBUILD_FREECAD} did not report a version."

if [ -z "${CLAUDE_CODE_OAUTH_TOKEN:-}" ]; then
  echo "CLAUDE_CODE_OAUTH_TOKEN not set on the host; run 'claude' to log in manually."
fi

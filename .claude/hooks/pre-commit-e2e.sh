#!/bin/bash
# Runs the e2e suite before Claude runs `git commit`; exit 2 blocks the commit.
cd "$CLAUDE_PROJECT_DIR" || exit 0

if ! docker info >/dev/null 2>&1; then
  echo "Docker is not running, so the e2e tests cannot start Postgres. Start Docker and retry the commit." >&2
  exit 2
fi

output=$(uv run pytest -m e2e -q 2>&1)
if [ $? -ne 0 ]; then
  echo "E2e tests failed; commit blocked. Fix them and retry. Last lines of output:" >&2
  echo "$output" | tail -n 40 >&2
  exit 2
fi
exit 0

#!/bin/bash
# Runs the unit tests before Claude runs `git commit`; exit 2 blocks the commit.
# Tests the checkout Claude is in, which for a worker is its own worktree.
cd "$(jq -r '.cwd // empty')" && cd "$(git rev-parse --show-toplevel)" || exit 2
# The app is in backend/, except on branches from before the split.
if [ -f backend/pyproject.toml ]; then cd backend || exit 2; fi

if ! output=$(uv run pytest -q 2>&1); then
  echo "Unit tests failed; commit blocked. Fix them and retry. Last lines of output:" >&2
  tail -n 40 <<<"$output" >&2
  exit 2
fi
exit 0

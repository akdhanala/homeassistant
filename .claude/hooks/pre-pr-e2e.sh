#!/bin/bash
# Runs the e2e suite before Claude creates or edits a pull request, or pushes to
# a branch that has an open one; exit 2 blocks the command.
# Tests the checkout Claude is in, which for a worker is its own worktree.
input=$(cat)
command=$(jq -r '.tool_input.command // empty' <<<"$input")
cd "$(jq -r '.cwd // empty' <<<"$input")" && cd "$(git rev-parse --show-toplevel)" || exit 2
# The app is in backend/, except on branches from before the split.
if [ -f backend/pyproject.toml ]; then cd backend || exit 2; fi

# Only where a command starts, so text that mentions `gh pr create` doesn't count.
changes_pr='(^|[;&|(])[[:space:]]*([A-Za-z_]+=[^ ]* +)*gh +pr +(create|new|edit)'
if [ "$1" = push ]; then
  # The `gh pr` hook already covers a push followed by `gh pr create`.
  grep -Eq "$changes_pr" <<<"$command" && exit 0
  # If GitHub can't say whether there is a pull request, run the tests.
  open=$(gh pr list --head "$(git branch --show-current)" --state open --json number --jq length 2>/dev/null)
  [ "$open" = 0 ] && exit 0
else
  grep -Eq "$changes_pr" <<<"$command" || exit 0
fi

# Skip the tests if nothing in this folder has changed since main.
if base=$(git merge-base origin/main HEAD) &&
  git diff --quiet "$base" HEAD -- . &&
  git diff --quiet HEAD -- . &&
  untracked=$(git ls-files --others --exclude-standard -- .) &&
  [ -z "$untracked" ]; then
  exit 0
fi

if ! docker info >/dev/null 2>&1; then
  echo "Docker is not running, so the e2e tests cannot start Postgres. Start Docker and retry." >&2
  exit 2
fi

if ! output=$(uv run pytest -m e2e -q 2>&1); then
  echo "E2e tests failed; pull request blocked. Fix them and retry. Last lines of output:" >&2
  tail -n 40 <<<"$output" >&2
  exit 2
fi
exit 0

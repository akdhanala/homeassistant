#!/bin/bash
# Before Claude opens a pull request, checks that every issue it closes has a
# plan in its comments; exit 2 blocks the pull request.
input=$(cat)
command=$(jq -r '.tool_input.command // empty' <<<"$input")
# Only where a command starts, so text that mentions `gh pr create` doesn't count.
grep -Eq '(^|[;&|(])[[:space:]]*([A-Za-z_]+=[^ ]* +)*gh +pr +(create|new)' <<<"$command" || exit 0

cd "$(jq -r '.cwd // empty' <<<"$input")" || exit 2

# The description is either in the command itself or in a file it names.
text=$command
body_file=$(grep -Eo -e "(--body-file|-F)[ =]*(\"[^\"]+\"|'[^']+'|[^ ]+)" <<<"$command" |
  head -n 1 | sed -E "s/^(--body-file|-F)[ =]*//; s/^[\"']//; s/[\"']\$//")
if [ -f "$body_file" ]; then
  text+=$'\n'$(cat "$body_file")
fi

issues=$(grep -Eio '\b(close[sd]?|fix(e[sd])?|resolve[sd]?):? +(#|https://github\.com/[^ ]+/issues/)[0-9]+' <<<"$text" |
  grep -Eo '[0-9]+$' | sort -un)
if [ -z "$issues" ]; then
  echo "No linked issue found; pull request blocked. Put 'Closes #<issue>' in the description. If the description is in a file, write the file first and pass its full path to --body-file." >&2
  exit 2
fi

for issue in $issues; do
  if ! plans=$(gh issue view "$issue" --json comments \
    --jq '[.comments[].body | select(test("^\\s*#+ [^\\n]*\\bplan\\b"; "i"))] | length' 2>&1); then
    echo "Could not read issue #$issue; pull request blocked: $plans" >&2
    exit 2
  fi
  if [ "$plans" -eq 0 ]; then
    echo "Issue #$issue has no plan in its comments; pull request blocked. Comment the plan on the issue, starting with a '# Plan: ...' heading, and have the user review it before retrying." >&2
    exit 2
  fi
done
exit 0

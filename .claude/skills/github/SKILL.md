---
name: github
description: Guidance for interacting with github while opening new commits, pull requests, and working with issues.
when_to_use: Use when the user mentions a plan, issues, pull request, PR, merge, and commit.
---

# Working with GitHub

## Issues

If the user asks to list github issues, copy /templates/issues.md and fill each row with each issue. Reply back to the user with the filled in template.

## Plans

- Write the plan for an issue in a Claude Doc, one doc per issue, and send the user the link when it's ready for their review.
- Revise the plan in that same doc, from the user's comments there or in chat, until they approve it.
- Once the user approves the plan, post its final text as a comment on the issue before any building starts.

## Commits

When creating a commit, make sure the commit is digestible. For a human reader, a commit sized under 200 lines is optimal. Split your work accordingly.

## Pull Requests

When creating a pull request, copy /templates/pull_request.md and fill in each section. Link the associated github issue to the pull request. 

## Merges

- When merging a pull request, squash the commits if the cumulative lines change doesn't exceed 300 lines. Otherwise, merge the default way. 
- When you do merge, ensure the pull request's description and title are maintained in the merge commit. 
- Upon a successful merge, delete the branch and its remote ref.

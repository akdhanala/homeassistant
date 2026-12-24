---
name: github
description: Guidance for interacting with github while opening new commits, pull requests, and working with issues.
when_to_use: Use when the user mentions a plan, pull request, PR, merge, and commit.
---

# Working with GitHub

## Commits

When creating a commit, make sure the commit is digestible. For a human reader, a commit sized under 200 lines is optimal. Split your work accordingly.

## Pull Requests

When creating a pull request, copy /templates/pull_request.md and fill in each section. Link the associated github issue to the pull request. 

## Merges

- When merging a pull request, squash the commits if the cummalitive lines change doesn't exceed 300 lines. Otherwise, merge the default way. 
- When you do merge in either way, ensure the pull request's description and title are maintained in the merge commit. 
- Upon a successful merge, delete the branch and its remote ref.

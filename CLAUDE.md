# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

The project uses [uv](https://docs.astral.sh/uv/) (`uv.lock`) and Python 3.14 (`.python-version`).

## Plans

Whenever you are asked to create a plan, write it as a Markdown file in the workspace temp folder, `/tmp/vscode-homeassistant` (`$WORKSPACE_TMP`, set up by `homeassistant.code-workspace`), not in the repo. If you are working on an Github Issue, output the plan in the comments of that Issue.

## Implementing

Whenever you are asked to proceed on a plan, ensure the commits you make are digestible or at most 200 lines so that they are easier to review. 
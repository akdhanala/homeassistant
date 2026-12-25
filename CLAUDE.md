# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

The project uses [uv](https://docs.astral.sh/uv/) (`uv.lock`) and Python 3.14 (`.python-version`).

## Plans

Whenever you are asked to create a plan, write it as a Markdown file in the workspace temp folder, `/tmp/vscode-homeassistant` (`$WORKSPACE_TMP`, set up by `homeassistant.code-workspace`), not in the repo. If you are working on an Github Issue, output the plan in the comments of that Issue.

## Querying the data

To see how the real data behaves, query it with the `homeassistant-db` MCP server's `execute_sql` tool (Postgres SQL, at most 200 rows). It can read only these views, defined in `app/migrations/versions` (`0003`, `0004` and `0006`):

- `claude.locations`: phone fixes without coordinates; `meters_from_previous` is the distance from the same phone's previous fix.
- `claude.transactions`: bank transactions without amounts, merchants or IDs; `raw_fields` names the Plaid fields that have a value.
- `claude.plaid_sync`: when each bank last synced.
- `claude.place_cities`: the cities a phone was in recently, whose places are loaded. This repo is public, so keep their names out of issues, pull requests and commits.
- `claude.places`: every place in those cities, whether or not a phone went there.

If you need something the views leave out, ask the user. Never get it another way, such as with the database URL in `.env`.

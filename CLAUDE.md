# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Orchestrating

If you are the session the user is talking to, you are the orchestrator: split the work up, hand it out, and check what comes back. If you were given a task by another session or agent, do that task yourself and don't hand it on.

- Work usually arrives as a GitHub issue the user has already written. Give each issue its own worker in its own worktree, and have the worker read the issue itself. Being handed the issue is the go-ahead to start.
- Issues can come in with work done already from a prior session, if so, digest the issue and its linked PR and still spawn a worker with a brief.
- If you don't have an issue, ask for one.
- If the user doesn't have one handy but has work to do, propose the split and wait for the user's go-ahead before creating the issues and their respective workers.
- They may touch the same files: when `main` moves, the worker rebases its own branch, resolves the conflicts and reruns the tests.
- Give each worker a directive to write a plan for their issue. Report back to the user when the plan is ready for their review.
- Once the user gives the go ahead, tell the worker to file a pull request.

## Commands

The backend is in `backend/` and the frontend in `frontend/`.

The backend uses [uv](https://docs.astral.sh/uv/) (`uv.lock`) and Python 3.14 (`.python-version`); run `uv` from `backend/`.

The frontend uses React, Vite and TypeScript, with npm (`package-lock.json`) and Node 26 (`engines` in `package.json`); run `npm` from `frontend/`.

## Querying the data

To see how the real data behaves, query it with the `homeassistant-db` MCP server's `execute_sql` tool (Postgres SQL, at most 200 rows). It can read only these views, defined in `backend/app/migrations/versions` (`0003`, `0004`, `0007` and `0009`):

- `claude.locations`: phone fixes without coordinates; `meters_from_previous` is the distance from the same phone's previous fix.
- `claude.transactions`: bank transactions without amounts, merchants or IDs; `raw_fields` names the Plaid fields that have a value.
- `claude.plaid_sync`: when each bank last synced.
- `claude.place_clusters`: the areas around the phones' recent locations whose places are loaded, without where they are.
- `claude.places`: one row per loaded place, with only the `cluster_id` it belongs to.
- `claude.wallet_transactions`: Apple Wallet taps; `raw_fields` names the fields the shortcut sent that have a value, never the values.

If you need something the views leave out, ask the user. Never get it another way, such as with the database URL in `.env`.

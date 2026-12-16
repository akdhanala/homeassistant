# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

The project uses [uv](https://docs.astral.sh/uv/) (`uv.lock`) and Python 3.14 (`.python-version`).

## Architecture

- A single-module FastAPI app: `main.py` defines `app` and all routes (currently `GET /health` and `GET /hello_world`).
- Tests in `tests/` import `app` directly from `main` and call it through `fastapi.testclient.TestClient`. That import works because `pyproject.toml` sets `pythonpath = ["."]` for pytest.

## pyicloud
- We use the version of pyicloud declared in `pyproject.toml` and locked in
  `uv.lock`. Don't rely on memory for its API. Check the installed source first
  (`uv run python -c "import pyicloud; print(pyicloud.__file__)"`).
- Docs: https://pyicloud.readthedocs.io
- Repo: https://github.com/timlaing/pyicloud (see docs/guides and docs/services)
- Read docs/guides/authentication.md in the repo before touching login or 2FA code.
- Never hardcode, print, or commit Apple ID credentials or session files.
- Mock pyicloud in tests. Don't log in to iCloud repeatedly.
- Ask before running anything that deletes or changes real iCloud data.
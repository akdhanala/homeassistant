"""Checks the top-level vercel.json against the app's routes."""

import json
import re
from pathlib import Path

import pytest

from app.main import app

CONFIG = json.loads((Path(__file__).resolve().parents[2] / "vercel.json").read_text())
SCHEDULES = CONFIG["schedules"]
PATHS = app.openapi()["paths"]


@pytest.mark.parametrize("name", SCHEDULES)
def test_schedule_calls_a_route_in_the_app(name):
    schedule = SCHEDULES[name]
    operations = PATHS.get(schedule["path"], {})
    assert schedule["requestMethod"].lower() in operations


@pytest.mark.parametrize("path", PATHS)
def test_route_is_sent_to_the_backend(path):
    """Vercel uses the first rewrite that matches, and the last one sends
    everything to the frontend. The sources used here are also valid regexes."""
    rewrite = next(r for r in CONFIG["rewrites"] if re.fullmatch(r["source"], path))
    assert rewrite["destination"] == {"service": "backend"}

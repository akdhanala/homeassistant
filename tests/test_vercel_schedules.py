import json
from pathlib import Path

import pytest

from app.main import app


CONFIG = Path(__file__).resolve().parents[1] / "vercel.json"
SCHEDULES = json.loads(CONFIG.read_text())["schedules"]


@pytest.mark.parametrize("name", SCHEDULES)
def test_schedule_calls_a_route_in_the_app(name):
    schedule = SCHEDULES[name]
    operations = app.openapi()["paths"].get(schedule["path"], {})
    assert schedule["requestMethod"].lower() in operations

import httpx
import pytest


pytestmark = pytest.mark.e2e


def test_server_is_healthy(server):
    response = httpx.get(f"{server}/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

import pytest
from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_hello_world():
    response = client.get("/hello_world")
    assert response.status_code == 200
    assert response.json() == "hello world"


def test_hello_world_post_not_allowed():
    response = client.post("/hello_world")
    assert response.status_code == 405


@pytest.mark.parametrize("path", ["/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"])
def test_api_docs_are_off(path):
    assert client.get(path).status_code == 404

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

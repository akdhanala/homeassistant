"""Fixtures that run the app as a real uvicorn server against Postgres in Docker."""

import os
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import docker
import httpx
import psycopg
import pytest
from docker.errors import DockerException

# Testcontainers mounts the Docker socket into its cleanup container (Ryuk).
# The host's socket path (e.g. ~/.colima/default/docker.sock) can't be mounted
# from a Docker VM, so use the path inside the VM. Read at import time.
os.environ.setdefault("TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE", "/var/run/docker.sock")
from testcontainers.community.postgres import PostgresContainer  # noqa: E402


ROOT = Path(__file__).resolve().parents[2]
USERS = {"alice-iphone": "pw1", "bob-pixel": "pw2"}
STARTUP_TIMEOUT_SECONDS = 10.0


@pytest.fixture(scope="session")
def database_url():
    try:
        docker.from_env().ping()
    except DockerException as e:
        pytest.skip(f"Docker isn't reachable: {e}")
    container = PostgresContainer("postgres:17", driver=None).start()
    try:
        yield container.get_connection_url()
    finally:
        container.stop()


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextmanager
def run_server(database_url: str, log_path: Path, extra_env: dict[str, str] | None = None):
    """Run `uvicorn app.main:app` and yield its base URL once /health answers.

    The server gets no Plaid settings or CRON_SECRET from the developer's
    environment, only those in `extra_env`.
    """
    port = _free_port()
    env = {k: v for k, v in os.environ.items() if not k.startswith("PLAID_") and k != "CRON_SECRET"}
    env |= {
        "HOMEASSISTANT_DATABASE_URL": database_url,
        "OWNTRACKS_USERS": ",".join(f"{u}:{p}" for u, p in USERS.items()),
        **(extra_env or {}),
    }
    # Log to a file, not a pipe, so a chatty server can't block on a full pipe.
    with open(log_path, "wb") as log:
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
        )
    base_url = f"http://127.0.0.1:{port}"
    try:
        _wait_until_healthy(server, base_url, log_path)
        yield base_url
    finally:
        server.terminate()
        server.wait(timeout=10)


def _wait_until_healthy(server: subprocess.Popen, base_url: str, log_path: Path) -> None:
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if server.poll() is not None:
            break
        try:
            if httpx.get(f"{base_url}/health").status_code == 200:
                return
        except httpx.TransportError:
            pass
        time.sleep(0.1)
    raise RuntimeError(f"Server didn't start:\n{log_path.read_text()}")


@pytest.fixture(scope="session")
def start_server():
    """`run_server`, for test modules that need a server with other settings."""
    return run_server


@pytest.fixture(scope="session")
def server(database_url, tmp_path_factory):
    """Base URL of a server with Plaid unset."""
    with run_server(database_url, tmp_path_factory.mktemp("server") / "uvicorn.log") as url:
        yield url


@pytest.fixture
def db(database_url, server):
    """An autocommit connection to the server's database, with an empty
    location_history and credit_card_reports. Depends on `server` because startup creates the schema."""
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute("TRUNCATE location_history, credit_card_reports")
        yield conn

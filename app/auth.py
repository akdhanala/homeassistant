import os
import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBasic,
    HTTPBasicCredentials,
    HTTPBearer,
)


_basic = HTTPBasic()
_bearer = HTTPBearer(auto_error=False)

# Compared against when the username is unknown, so a miss takes as long as a
# wrong password and response timing doesn't reveal which usernames exist.
_DUMMY_PASSWORD = b"0" * 32


def load_users(raw: str) -> dict[str, str]:
    """Parse OWNTRACKS_USERS: comma-separated `username:password` pairs."""
    if not raw.strip():
        raise ValueError("OWNTRACKS_USERS is empty")
    users: dict[str, str] = {}
    for pair in raw.split(","):
        name, sep, password = pair.strip().partition(":")
        if not sep or not name or not password:
            # Don't echo the pair: it may contain a password.
            raise ValueError("OWNTRACKS_USERS entries must look like username:password")
        if name in users:
            raise ValueError(f"OWNTRACKS_USERS lists {name!r} twice")
        users[name] = password
    return users


def require_phone(
    request: Request,
    credentials: Annotated[HTTPBasicCredentials, Depends(_basic)],
) -> str:
    """FastAPI dependency: the authenticated phone's username, or 401."""
    expected = request.app.state.users.get(credentials.username)
    matches = secrets.compare_digest(
        credentials.password.encode(),
        expected.encode() if expected is not None else _DUMMY_PASSWORD,
    )
    if expected is None or not matches:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username


PhoneDep = Annotated[str, Depends(require_phone)]
"""The authenticated phone's username; rejects the request with 401 otherwise."""


def require_cron_secret(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> None:
    """FastAPI dependency: 401 unless the bearer token is CRON_SECRET, which
    Vercel sends with scheduled requests. If it's unset, nobody gets in."""
    expected = os.environ.get("CRON_SECRET", "")
    given = credentials.credentials if credentials else ""
    if not expected or not secrets.compare_digest(given.encode(), expected.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

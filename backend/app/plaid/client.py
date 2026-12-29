import functools
import os

from plaid import Plaid, PlaidEnvironment


ENVIRONMENTS = {
    "sandbox": PlaidEnvironment.SANDBOX,
    "production": PlaidEnvironment.PRODUCTION,
}


def load_access_tokens(raw: str) -> dict[str, str]:
    """Parse PLAID_ACCESS_TOKENS: comma-separated `alias:access_token` pairs.

    Empty means Plaid isn't configured, which is allowed.
    """
    tokens: dict[str, str] = {}
    if not raw.strip():
        return tokens
    for pair in raw.split(","):
        alias, sep, token = pair.strip().partition(":")
        if not sep or not alias or not token:
            # Don't echo the pair: it contains an access token.
            raise ValueError("PLAID_ACCESS_TOKENS entries must look like alias:access_token")
        if alias in tokens:
            raise ValueError(f"PLAID_ACCESS_TOKENS lists {alias!r} twice")
        tokens[alias] = token
    return tokens


def make_client(timeout: float = 30.0) -> Plaid:
    """A client for PLAID_ENV, which must be set explicitly.

    The SDK defaults to Production when no environment is given, and has no
    timeout or retries by default; we set a timeout and leave retries off so a
    slow Plaid can't use up a sync's whole time budget.
    """
    name = os.environ.get("PLAID_ENV", "").strip().lower()
    if name not in ENVIRONMENTS:
        raise ValueError(f"PLAID_ENV must be one of {sorted(ENVIRONMENTS)}")
    return Plaid(
        environment=ENVIRONMENTS[name],
        client_id=os.environ["PLAID_CLIENT_ID"],
        secret=os.environ["PLAID_SECRET"],
        timeout=timeout,
        max_retries=0,
    )


@functools.cache
def shared_client() -> Plaid:
    """The app's client, reused across requests (and warm serverless
    invocations) to keep Plaid's connection pool and TLS setup."""
    return make_client()

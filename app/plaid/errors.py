"""Read the details of errors from Plaid's API."""

from plaid.core.api_error import ApiError


def error_code(error: ApiError) -> str | None:
    """Plaid's code for the error, such as INVALID_ACCESS_TOKEN."""
    return _field(error, "error_code")


def describe(error: ApiError) -> str:
    """A loggable summary of a Plaid error, without request or token details."""
    return (
        f"HTTP {error.status_code} {_field(error, 'error_type')}/{error_code(error)}"
        f" (request_id {_field(error, 'request_id')})"
    )


def _field(error: ApiError, name: str) -> str | None:
    # The SDK leaves the body as a dict for statuses it has no error class for.
    body = error.body
    return body.get(name) if isinstance(body, dict) else getattr(body, name, None)

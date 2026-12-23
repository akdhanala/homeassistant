import pytest
from plaid import PlaidError
from plaid.core.api_error import ApiError

from app.plaid.errors import describe, error_code


BODY = {
    "error_type": "TRANSACTIONS_ERROR",
    "error_code": "TRANSACTIONS_SYNC_LIMIT",
    "error_message": "message",
    "display_message": None,
    "request_id": "req-123",
}


@pytest.mark.parametrize("body", [BODY, PlaidError.model_validate(BODY)], ids=["dict", "model"])
def test_details_are_read_without_the_message(body):
    error = ApiError(status_code=429, body=body)
    assert error_code(error) == "TRANSACTIONS_SYNC_LIMIT"
    assert describe(error) == (
        "HTTP 429 TRANSACTIONS_ERROR/TRANSACTIONS_SYNC_LIMIT (request_id req-123)"
    )


def test_a_body_that_is_not_plaids_has_no_details():
    error = ApiError(status_code=502, body="Bad Gateway")
    assert error_code(error) is None
    assert describe(error) == "HTTP 502 None/None (request_id None)"

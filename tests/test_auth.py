import pytest

from app.auth import load_users


def test_load_users_parses_pairs():
    assert load_users("alice-iphone:pw1, bob-pixel:pw2") == {
        "alice-iphone": "pw1",
        "bob-pixel": "pw2",
    }


def test_load_users_splits_on_first_colon():
    assert load_users("alice:pa:ss") == {"alice": "pa:ss"}


@pytest.mark.parametrize("raw", ["", "   "])
def test_load_users_rejects_empty(raw):
    with pytest.raises(ValueError, match="empty"):
        load_users(raw)


@pytest.mark.parametrize("raw", ["alice", "alice:", ":pw", "alice:pw,,bob:pw"])
def test_load_users_rejects_malformed(raw):
    with pytest.raises(ValueError, match="username:password"):
        load_users(raw)


def test_load_users_rejects_duplicates():
    with pytest.raises(ValueError, match="twice"):
        load_users("alice:pw1,alice:pw2")

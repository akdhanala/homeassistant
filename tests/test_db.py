import pytest

from app.db import make_engine


@pytest.mark.parametrize("scheme", ["postgresql", "postgres", "postgresql+psycopg"])
def test_engine_uses_psycopg_whatever_the_url_scheme(scheme):
    url = make_engine(f"{scheme}://user:p%40ss@host/name?sslmode=require").url
    assert url.drivername == "postgresql+psycopg"
    assert (url.password, url.host, url.database) == ("p@ss", "host", "name")
    assert url.query == {"sslmode": "require"}


def test_engine_hides_parameters_in_errors():
    assert make_engine("postgresql://host/name").hide_parameters

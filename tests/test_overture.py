"""Reading Overture's data, from small local files. The first run downloads
DuckDB's extensions."""

import io
import tempfile
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

import pytest
from overture_files import polygon, square

from app.places import overture
from app.places.overture import City, Overture


def city(number, name):
    return City(UUID(f"00000000-0000-0000-0000-{number:012}"), name)


@pytest.fixture
def source(overture_files):
    """Areas along the equator. Points below are (latitude, longitude)."""
    overture_files.write_areas(
        (1, "Big", "locality", square(0, 0, 4)),
        (2, "Small", "locality", square(0, 0, 1)),
        (3, "Hood", "neighborhood", square(0, 0, 0.5)),
        (4, "Admin", "localadmin", square(10, 0, 4)),
        (5, "Small county", "county", square(10, 0, 2)),
        (6, "County", "county", square(10, 0, 9)),
        (7, "Triangle", "locality", polygon((30, 0), (34, 0), (30, 4))),
        (8, "Behind", "county", square(30, 0, 4)),
        (9, "Waters", "locality", square(50, 0, 4), "maritime"),
        (10, "State", "region", square(50, 0, 9)),
    )
    overture_files.write_places(
        (1, 30.5, 0.5, {
            "names": {"primary": "Cafe"}, "basic_category": "cafe",
            "taxonomy": {"primary": "coffee_shop", "hierarchy": ["food", "coffee_shop"]},
            "confidence": 0.9, "operating_status": "open",
            "brand": {"wikidata": "Q1", "names": {"primary": "Brand"}},
            "addresses": [
                {"freeform": "1 Main St", "locality": "L", "postcode": "1", "region": "R", "country": "US"},
                {"freeform": "Second"},
            ],
            "websites": ["https://example.com"], "phones": ["+1"],
        }),
        (2, 31, 1),
        (3, 33.5, 3.5),  # In the triangle's bounding box only.
        (4, 40, 0),
    )
    with Overture("test", str(overture_files.root)) as source:
        yield source


@pytest.mark.parametrize(
    "point, expected",
    [
        ((0.2, 0.2), city(2, "Small")),
        ((3, 3), city(1, "Big")),
        ((0.5, 10.5), city(4, "Admin")),
        ((8, 18), city(6, "County")),
        ((1, 31), city(7, "Triangle")),
        ((3.5, 33.5), city(8, "Behind")),
    ],
    ids=["smallest-locality", "locality", "localadmin", "county", "polygon", "only-in-bbox"],
)
def test_city_of_a_point(source, point, expected):
    assert source.find_cities([point]) == [expected]


def test_point_in_no_city_is_ignored(source):
    assert source.find_cities([(0, -100), (1, 51), (1, 31)]) == [city(7, "Triangle")]


def test_points_in_a_city_already_found_are_not_looked_up(source):
    # The second is in Small too, but Big was found first.
    assert source.find_cities([(3, 3), (0.2, 0.2), (3, 2)]) == [city(1, "Big")]
    source.areas = "/no/such/file"
    assert source.find_cities([(3, 3)]) == []


def test_places_are_those_inside_the_polygon(source):
    [triangle] = source.find_cities([(1, 31)])
    assert source.load_places(triangle) == 2
    first, second = sorted(source.read_places(), key=lambda place: place["id"])
    assert first == {
        "id": "00000000-0000-0000-0000-000000000001", "latitude": 0.5, "longitude": 30.5,
        "name": "Cafe", "basic_category": "cafe", "category": "coffee_shop",
        "category_path": ["food", "coffee_shop"], "confidence": 0.9, "operating_status": "open",
        "brand": "Brand", "brand_wikidata": "Q1", "street": "1 Main St", "locality": "L",
        "region": "R", "postcode": "1", "country": "US", "websites": ["https://example.com"],
        "phones": ["+1"],
    }
    assert {name for name, value in second.items() if value is not None} == {
        "id", "latitude", "longitude",
    }


def test_loading_a_city_replaces_the_last_one(source):
    triangle, small = source.find_cities([(1, 31), (0.2, 0.2)])
    assert source.load_places(triangle) == 2
    assert source.load_places(small) == 0
    assert list(source.read_places()) == []


def test_latest_release():
    with patch("urllib.request.urlopen", return_value=io.BytesIO(b'{"latest": "2026-12-16.0"}')):
        assert overture.latest_release() == "2026-12-16.0"


def test_malformed_release_is_rejected():
    with (
        patch("urllib.request.urlopen", return_value=io.BytesIO(b'{"latest": "../x"}')),
        pytest.raises(ValueError, match="Unexpected Overture release"),
    ):
        overture.latest_release()


def test_installs_extensions_without_a_home_folder(monkeypatch):
    monkeypatch.delenv("HOME", raising=False)
    # An empty folder, because DuckDB doesn't check for a home folder if the
    # extensions are already there. Deleted afterwards, as they take 95 MB.
    with tempfile.TemporaryDirectory() as folder:
        monkeypatch.setattr(overture, "SCRATCH", Path(folder) / "duckdb")
        Overture("test").db.close()

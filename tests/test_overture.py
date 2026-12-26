"""Reading Overture's data, from small local files. The first run downloads
DuckDB's extensions."""

import io
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import pytest
from shapely import Polygon, box

from app.places import overture
from app.places.overture import Overture


TRIANGLE = Polygon([(30, 0), (34, 0), (30, 4)])


@pytest.fixture
def source(overture_files):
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
        (3, 33.5, 3.5),  # In the triangle's bounds only.
        (4, 40, 0),
    )
    with Overture("test", str(overture_files.root)) as source:
        yield source


def test_places_are_those_inside_the_polygon(source):
    with source.load_places(TRIANGLE) as loaded:
        assert loaded.count == 2
        first, second = sorted(loaded.read(), key=lambda place: place["id"])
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


def test_boxes_loaded_at_once_stay_apart(source):
    boxes = [TRIANGLE, box(39, -1, 41, 1), box(0, 0, 1, 1)] * 4
    with ThreadPoolExecutor(4) as pool:
        loaded = list(pool.map(source.load_places, boxes))
    assert [places.count for places in loaded] == [2, 1, 0] * 4
    assert [len(list(places.read())) for places in loaded] == [2, 1, 0] * 4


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

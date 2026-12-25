"""Read cities and places from Overture Maps' public Parquet files with DuckDB.

DuckDB runs inside the app and downloads only the parts of the files it needs.
Pass coordinates as query parameters, never in the SQL, so that they can't end up
in an error message. Schema: https://docs.overturemaps.org/schema/
"""

import json
import re
import tempfile
import urllib.request
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

import duckdb


CATALOG_URL = "https://stac.overturemaps.org/catalog.json"
BUCKET = "s3://overturemaps-us-west-2/release"
# Vercel's filesystem is read-only except for /tmp, at least on Node.js. It doesn't
# say so for Python: https://vercel.com/docs/functions/runtimes#file-system-support
SCRATCH = Path(tempfile.gettempdir()) / "homeassistant-duckdb"
BATCH = 10_000

# The areas whose bounding box contains a point, likeliest city first. Overture has
# no "city": `locality` is closest, but San Francisco, for one, is only a county.
CANDIDATES = """
SELECT id, bbox.xmin, bbox.ymin, filename
FROM read_parquet($areas, filename = true)
WHERE class = 'land' AND subtype IN ('locality', 'localadmin', 'county')
    AND bbox.xmin <= $longitude AND bbox.xmax >= $longitude
    AND bbox.ymin <= $latitude AND bbox.ymax >= $latitude
ORDER BY
    CASE subtype WHEN 'locality' THEN 1 WHEN 'localadmin' THEN 2 ELSE 3 END,
    (bbox.xmax - bbox.xmin) * (bbox.ymax - bbox.ymin), id
"""

# The ID alone would find the area. The bbox lets DuckDB skip most of the file.
ADD_CITY_IF_IT_CONTAINS = """
INSERT INTO cities
SELECT division_id, names.primary, geometry
FROM read_parquet($file)
WHERE id = $id
    AND bbox.xmin BETWEEN $xmin - 0.0001 AND $xmin + 0.0001
    AND bbox.ymin BETWEEN $ymin - 0.0001 AND $ymin + 0.0001
    AND ST_Contains(geometry, ST_Point($longitude, $latitude))
RETURNING id, name
"""

# Named after the columns of our places table.
LOAD_PLACES = """
CREATE OR REPLACE TEMP TABLE city_places AS
SELECT
    id, ST_Y(geometry) AS latitude, ST_X(geometry) AS longitude,
    names.primary AS name, basic_category,
    taxonomy.primary AS category, taxonomy.hierarchy AS category_path,
    confidence, operating_status,
    brand.names.primary AS brand, brand.wikidata AS brand_wikidata,
    addresses[1].freeform AS street, addresses[1].locality AS locality,
    addresses[1].region AS region, addresses[1].postcode AS postcode,
    addresses[1].country AS country,
    websites, phones
FROM read_parquet($places)
WHERE bbox.xmin <= $xmax AND bbox.xmax >= $xmin
    AND bbox.ymin <= $ymax AND bbox.ymax >= $ymin
    AND ST_Contains((SELECT polygon FROM cities WHERE id = $city), geometry)
"""


@dataclass(frozen=True)
class City:
    id: UUID
    name: str


def latest_release() -> str:
    """The newest release, such as "2026-12-16.0". Old ones are deleted after
    about 60 days."""
    with urllib.request.urlopen(CATALOG_URL, timeout=30) as response:
        release = json.load(response)["latest"]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.\d+", release):
        raise ValueError(f"Unexpected Overture release: {release!r}")
    return release


class Overture:
    """One release of Overture's data. `root` is the folder holding its themes."""

    def __init__(self, release: str, root: str | None = None):
        self.release = release
        root = root or f"{BUCKET}/{release}"
        self.areas = f"{root}/theme=divisions/type=division_area/*"
        self.places = f"{root}/theme=places/type=place/*"
        SCRATCH.mkdir(exist_ok=True)
        self.db = duckdb.connect(
            config={
                # Vercel gives the whole app 2 GB.
                "memory_limit": "1GB",
                # More than Vercel's one CPU, since most of the time goes on downloads.
                "threads": 4,
                "temp_directory": str(SCRATCH / "spill"),
                # DuckDB won't install extensions without a home folder that exists, or
                # HOME set, which Vercel doesn't seem to do.
                "home_directory": str(SCRATCH),
            }
        )
        self.db.execute(f"SET extension_directories = ['{SCRATCH / 'extensions'}']")
        for extension in ("httpfs", "spatial"):
            self.db.execute(f"INSTALL {extension}")
            self.db.execute(f"LOAD {extension}")
        # The bucket is public. Without this, DuckDB would look for it in us-east-1.
        self.db.execute("CREATE SECRET (TYPE s3, PROVIDER config, REGION 'us-west-2')")
        self.db.execute("CREATE TEMP TABLE cities (id UUID, name VARCHAR, polygon GEOMETRY)")

    def __enter__(self) -> "Overture":
        return self

    def __exit__(self, *_) -> None:
        self.db.close()

    def find_cities(self, coordinates: Iterable[tuple[float, float]]) -> list[City]:
        """The cities containing these (latitude, longitude) points. Points that
        aren't in any, such as at sea, are ignored."""
        found = (self._find_city(latitude, longitude) for latitude, longitude in coordinates)
        return [city for city in found if city]

    def _find_city(self, latitude: float, longitude: float) -> City | None:
        """The city containing a point, unless it's in one already found."""
        point = {"latitude": latitude, "longitude": longitude}
        if self.db.execute(
            "SELECT 1 FROM cities WHERE ST_Contains(polygon, ST_Point($longitude, $latitude)) LIMIT 1",
            point,
        ).fetchone():
            return None
        candidates = self.db.execute(CANDIDATES, {"areas": self.areas, **point}).fetchall()
        for area_id, xmin, ymin, file in candidates:
            row = self.db.execute(
                ADD_CITY_IF_IT_CONTAINS,
                {"file": file, "id": area_id, "xmin": xmin, "ymin": ymin, **point},
            ).fetchone()
            if row:
                return City(*row)
        return None

    def load_places(self, city: City) -> int:
        """Download the places inside a city that find_cities returned, ready for
        `read_places`. Returns how many there are."""
        bounds = self.db.execute(
            "SELECT ST_XMin(polygon), ST_XMax(polygon), ST_YMin(polygon), ST_YMax(polygon)"
            " FROM cities WHERE id = ?",
            [city.id],
        ).fetchone()
        self.db.execute(
            LOAD_PLACES,
            {
                "places": self.places,
                "city": city.id,
                **dict(zip(("xmin", "xmax", "ymin", "ymax"), bounds)),
            },
        )
        return self.db.execute("SELECT count(*) FROM city_places").fetchone()[0]

    def read_places(self) -> Iterator[dict]:
        """The places last loaded, as values by column of our places table."""
        result = self.db.execute("SELECT * FROM city_places")
        columns = [column[0] for column in result.description]
        while rows := result.fetchmany(BATCH):
            for row in rows:
                yield dict(zip(columns, row))

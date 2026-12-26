"""Read places from Overture Maps' public Parquet files with DuckDB.

DuckDB runs inside the app and downloads only the parts of the files it needs.
Pass coordinates as query parameters, never in the SQL, so that they can't end up
in an error message. Schema: https://docs.overturemaps.org/schema/
"""

import json
import re
import tempfile
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import duckdb
from shapely import Polygon


CATALOG_URL = "https://stac.overturemaps.org/catalog.json"
BUCKET = "s3://overturemaps-us-west-2/release"
# Vercel's filesystem is read-only except for /tmp, at least on Node.js. It doesn't
# say so for Python: https://vercel.com/docs/functions/runtimes#file-system-support
SCRATCH = Path(tempfile.gettempdir()) / "homeassistant-duckdb"
BATCH = 10_000

# Named after the columns of our places table. The bbox lets DuckDB skip most of the
# files.
LOAD_PLACES = """
CREATE TEMP TABLE box_places AS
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
    AND ST_Contains(ST_GeomFromWKB($box), geometry)
"""


class LoadedPlaces:
    """The downloaded places inside a box. Close it to free the space they take."""

    def __init__(self, db: duckdb.DuckDBPyConnection):
        self.db = db
        self.count = db.execute("SELECT count(*) FROM box_places").fetchone()[0]

    def __enter__(self) -> "LoadedPlaces":
        return self

    def __exit__(self, *_) -> None:
        self.db.close()

    def read(self) -> Iterator[dict]:
        """The places, as values by column of our places table."""
        result = self.db.execute("SELECT * FROM box_places")
        columns = [column[0] for column in result.description]
        while rows := result.fetchmany(BATCH):
            for row in rows:
                yield dict(zip(columns, row))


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

    def __enter__(self) -> "Overture":
        return self

    def __exit__(self, *_) -> None:
        self.db.close()

    def load_places(self, box: Polygon) -> LoadedPlaces:
        """Download the places inside a box of (longitude, latitude) points. Several
        threads can do this at once."""
        # A cursor is a connection of its own, with its own temporary tables.
        db = self.db.cursor()
        try:
            bounds = dict(zip(("xmin", "ymin", "xmax", "ymax"), box.bounds))
            db.execute(LOAD_PLACES, {"places": self.places, "box": box.wkb, **bounds})
            return LoadedPlaces(db)
        except BaseException:
            db.close()
            raise

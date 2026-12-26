"""Small Parquet files laid out like an Overture release."""

import json

from app.places.overture import Overture


class OvertureFiles:
    """A release folder like Overture's, with only the columns we read."""

    def __init__(self, root):
        self.root = root

    def _write(self, theme, type_, rows):
        folder = self.root / f"theme={theme}" / f"type={type_}"
        folder.mkdir(parents=True, exist_ok=True)
        source = self.root / "rows.json"
        source.write_text("\n".join(json.dumps(row) for row in rows))
        with Overture("test", str(self.root)) as overture:
            overture.db.execute(
                f"""
                COPY (
                    SELECT * REPLACE (ST_GeomFromText(geometry) AS geometry), {BBOX}
                    FROM read_json('{source}', columns = {COLUMNS[type_]})
                ) TO '{folder}/part-0.parquet' (FORMAT parquet)
                """
            )

    def write_places(self, *places):
        """Each place is (number, longitude, latitude), and optionally a dict
        of other Overture fields."""
        self._write(
            "places", "place",
            [
                {
                    "id": f"00000000-0000-0000-0000-{number:012}", "geometry": f"POINT({x} {y})",
                    **(rest[0] if rest else {}),
                }
                for number, x, y, *rest in places
            ],
        )


BBOX = """{
    xmin: ST_XMin(ST_GeomFromText(geometry)), ymin: ST_YMin(ST_GeomFromText(geometry)),
    xmax: ST_XMax(ST_GeomFromText(geometry)), ymax: ST_YMax(ST_GeomFromText(geometry))
} AS bbox"""
COLUMNS = {
    "place": """{id: 'VARCHAR', geometry: 'VARCHAR', names: 'STRUCT("primary" VARCHAR)',
        basic_category: 'VARCHAR', taxonomy: 'STRUCT("primary" VARCHAR, hierarchy VARCHAR[])',
        confidence: 'DOUBLE', operating_status: 'VARCHAR',
        brand: 'STRUCT(wikidata VARCHAR, names STRUCT("primary" VARCHAR))',
        addresses: 'STRUCT(freeform VARCHAR, locality VARCHAR, postcode VARCHAR, region VARCHAR, country VARCHAR)[]',
        websites: 'VARCHAR[]', phones: 'VARCHAR[]'}""",
}

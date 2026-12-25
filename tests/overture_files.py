"""Small Parquet files laid out like an Overture release."""

import json

from app.places.overture import Overture


def polygon(*points) -> str:
    return "POLYGON((" + ", ".join(f"{x} {y}" for x, y in [*points, points[0]]) + "))"


def square(x, y, size) -> str:
    return polygon((x, y), (x + size, y), (x + size, y + size), (x, y + size))


class OvertureFiles:
    """A release folder like Overture's, with only the columns we read. A
    division's ID is `number` in the last digits; its area's ID is different."""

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

    def write_areas(self, *areas):
        """Each area is (number, name, subtype, WKT), and optionally a class."""
        self._write(
            "divisions", "division_area",
            [
                {
                    "id": f"area-{i}", "division_id": f"00000000-0000-0000-0000-{number:012}",
                    "names": {"primary": name}, "subtype": subtype, "geometry": wkt,
                    "class": rest[0] if rest else "land",
                }
                for i, (number, name, subtype, wkt, *rest) in enumerate(areas)
            ],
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
    "division_area": """{id: 'VARCHAR', division_id: 'VARCHAR', names: 'STRUCT("primary" VARCHAR)',
        subtype: 'VARCHAR', class: 'VARCHAR', geometry: 'VARCHAR'}""",
    "place": """{id: 'VARCHAR', geometry: 'VARCHAR', names: 'STRUCT("primary" VARCHAR)',
        basic_category: 'VARCHAR', taxonomy: 'STRUCT("primary" VARCHAR, hierarchy VARCHAR[])',
        confidence: 'DOUBLE', operating_status: 'VARCHAR',
        brand: 'STRUCT(wikidata VARCHAR, names STRUCT("primary" VARCHAR))',
        addresses: 'STRUCT(freeform VARCHAR, locality VARCHAR, postcode VARCHAR, region VARCHAR, country VARCHAR)[]',
        websites: 'VARCHAR[]', phones: 'VARCHAR[]'}""",
}

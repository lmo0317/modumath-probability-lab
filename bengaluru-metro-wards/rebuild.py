"""Rebuild the November 2026 ward count layer with Python 3, requests and Shapely 2.x."""
import json
from collections import Counter
from pathlib import Path
import requests

from shapely import make_valid
from shapely.geometry import mapping, shape
from shapely.ops import unary_union
from shapely.strtree import STRtree

BASE = "https://data.bharatlas.com/"
WARDS = BASE + "admin/wards-bengaluru-gba/wards_bengaluru_gba.a181f1d8.geojson"
STATIONS = BASE + "transport/transit/Urban_Rail_Stations.1b284617.geojson"


def features(url):
    response = requests.get(url, headers={"User-Agent": "ModuMath-Bengaluru-Ward-Lab/1.0"}, timeout=45)
    response.raise_for_status()
    return response.json()["features"]


def polygon_parts(geom):
    if geom.geom_type == "Polygon":
        yield geom
    elif hasattr(geom, "geoms"):
        for part in geom.geoms:
            yield from polygon_parts(part)


def run():
    wards = features(WARDS)
    stations = [f for f in features(STATIONS) if f["properties"]["city"] == "Bengaluru"]
    assert len(stations) == len({(f["properties"]["osm_type"], f["properties"]["osm_id"]) for f in stations}) == 88
    assert len({(w["properties"]["Corporation"], w["properties"]["ward_id"]) for w in wards}) == len(wards) == 369
    polygons = []
    for ward in wards:
        geom = shape(ward["geometry"])
        if not geom.is_valid:
            geom = unary_union(list(polygon_parts(make_valid(geom))))
        assert geom.is_valid and not geom.is_empty
        polygons.append(geom)
    tree = STRtree(polygons)
    counts = Counter()
    outside = []
    for station in stations:
        hits = tree.query(shape(station["geometry"]), predicate="intersects")
        if len(hits) > 1:
            raise ValueError(f"Ambiguous ward for {station['properties']['name']}")
        if len(hits):
            counts[int(hits[0])] += 1
        else:
            outside.append(station["properties"]["name"])
    assert sum(counts.values()) == 80 and len(counts) == 59 and len(outside) == 8
    rows = []
    for i, ward in enumerate(wards):
        p = ward["properties"]
        rows.append({"type": "Feature", "properties": {
            "corporation": p["Corporation"], "ward_no": int(p["ward_id"]),
            "ward_name": p["ward_name"], "ward_name_kn": p["ward_name_kn"],
            "station_points": counts[i]}, "geometry": mapping(polygons[i])})
    rows.sort(key=lambda row: (row["properties"]["corporation"], row["properties"]["ward_no"]))
    data = {"type": "FeatureCollection", "name": "Greater Bengaluru metro station points by ward",
            "attribution": "© OpenStreetMap contributors (ODbL 1.0); OpenCity / Oorvani Foundation (CC0 1.0); via bharatlas. Derived layer by ModuMath, ODbL 1.0.",
            "features": rows}
    Path(__file__).with_name("wards.geojson").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(rows)} wards, {sum(counts.values())} assigned points, {len(outside)} outside.")
    for corp in sorted({r["properties"]["corporation"] for r in rows}):
        values = [r["properties"]["station_points"] for r in rows if r["properties"]["corporation"] == corp]
        print(corp, len(values), sum(v > 0 for v in values), sum(values))
    print("Outside:", ", ".join(sorted(outside)))


if __name__ == "__main__":
    run()

"""Build one location-matched LROC NAC view per IAU feature from six official ZIPs.

Place the nominal and science mission EQ/NP/SP shapefile ZIPs under archive_dir,
for example archive_dir/nominal/EQ.zip. Their source URLs are recorded in output.
Uses only the Python standard library and build_catalogue.read_dbf.
"""

import argparse
from collections import defaultdict
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import zipfile

from build_catalogue import read_dbf


HERE = Path(__file__).resolve().parent
PHASES = ("nominal", "science")
ZONES = ("EQ", "NP", "SP")
MATCH_METHOD = "IAU centre inside official LROC observation footprint"


def project(lat, lon, zone):
    if zone == "EQ":
        return lon, lat
    a, b = math.radians(lat), math.radians(lon)
    rho = 2 * 1737400 * math.tan(math.pi / 4 + (-a / 2 if zone == "NP" else a / 2))
    return rho * math.sin(b), rho * (-math.cos(b) if zone == "NP" else math.cos(b))


def shapes(data):
    pos = 100
    while pos < len(data):
        _, words = struct.unpack_from(">ii", data, pos)
        pos += 8
        end = pos + words * 2
        shape_type = struct.unpack_from("<i", data, pos)[0]
        if shape_type == 0:
            yield None
            pos = end
            continue
        if shape_type != 5:
            raise ValueError(f"expected polygon shapefile, got {shape_type}")
        bbox = struct.unpack_from("<dddd", data, pos + 4)
        part_count, point_count = struct.unpack_from("<ii", data, pos + 36)
        parts = struct.unpack_from("<" + "i" * part_count, data, pos + 44)
        points = [struct.unpack_from("<dd", data, pos + 44 + 4 * part_count + index * 16)
                  for index in range(point_count)]
        yield bbox, [points[parts[index]:parts[index + 1] if index + 1 < part_count else point_count]
                     for index in range(part_count)]
        pos = end


def contains(x, y, polygon):
    result = False
    for part in polygon:
        previous = len(part) - 1
        for index, (xi, yi) in enumerate(part):
            xj, yj = part[previous]
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
                result = not result
            previous = index
    return result


def archive_url(phase, zone):
    stem = f"NAC_{zone}_{phase.upper()}_MISSION"
    suffix = "_180" if zone == "EQ" else ""
    return ("https://pds.lroc.im-ldi.com/data/LRO-L-LROC-5-RDR-V1.0/"
            f"LROLRC_2001/EXTRAS/SHAPEFILE/{stem}/{stem}{suffix}.ZIP")


def candidates(archive, zone, catalogue):
    with zipfile.ZipFile(archive) as zf:
        dbf = zf.read(next(name for name in zf.namelist() if name.upper().endswith(".DBF")))
        shp = zf.read(next(name for name in zf.namelist() if name.upper().endswith(".SHP")))
    rows = read_dbf(dbf)
    step = 1 if zone == "EQ" else 20000
    grid = defaultdict(list)
    for feature in catalogue:
        lat = feature["latitude_deg"]
        if zone == "EQ" and not -60 <= lat <= 60:
            continue
        if zone == "NP" and lat < 60:
            continue
        if zone == "SP" and lat > -60:
            continue
        x, y = project(lat, feature["longitude_deg_east"], zone)
        grid[(math.floor(x / step), math.floor(y / step))].append((x, y, feature))
    for row, shape in zip(rows, shapes(shp), strict=True):
        if shape is None:
            continue
        (xmin, ymin, xmax, ymax), polygon = shape
        for gx in range(math.floor(xmin / step), math.floor(xmax / step) + 1):
            for gy in range(math.floor(ymin / step), math.floor(ymax / step) + 1):
                for x, y, feature in grid.get((gx, gy), ()):
                    if xmin <= x <= xmax and ymin <= y <= ymax and contains(x, y, polygon):
                        yield feature, row


def build(archive_dir, catalogue, feature_mosaics):
    existing = {feature["iau_id"]: {image["observation_id"] for image in feature["images"]}
                for feature in feature_mosaics["features"]}
    choices = defaultdict(list)
    archives = {}
    for phase in PHASES:
        for zone in ZONES:
            path = archive_dir / phase / f"{zone}.zip"
            archives[f"{phase}_{zone}"] = {
                "url": archive_url(phase, zone),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
            for feature, row in candidates(path, zone, catalogue["features"]):
                try:
                    incidence = float(row["INC_ANGLE"])
                    emission = float(row["EMSSN_ANG"])
                    resolution = float(row["RESOLUTION"])
                    product = row["PRODUCT_ID"]
                    if (row["DATA_QUALI"] != "0" or not 15 <= incidence <= 85
                            or emission >= 60 or resolution > 2.5
                            or not product.startswith("M") or not product.endswith(("LC", "RC"))):
                        continue
                    date = row["START_TIME"][:10]
                    dt.date.fromisoformat(date)
                    score = abs(incidence - 55) * 0.05 + emission * 0.04 + resolution * 1.2
                    choices[feature["iau_id"]].append((score, product, date, row["PDS_VOLUME"],
                                                       incidence, emission, resolution, row["URL"]))
                except (KeyError, ValueError):
                    continue
    names = {feature["iau_id"]: feature["name"] for feature in catalogue["features"]}
    features = []
    for fid, options in sorted(choices.items()):
        options.sort(key=lambda item: (item[0], item[1]))
        choice = next((item for item in options if item[1][:-1] + "E" not in existing.get(fid, set())), None)
        if choice is None:
            continue
        _, product, date, volume, incidence, emission, resolution, source = choice
        year_day = dt.date.fromisoformat(date).strftime("%Y%j")
        preview = ("https://data.lroc.im-ldi.com/ptif/nearest_width/640/ser/estore/lroc/web/"
                   f"LRO-L-LROC-3-CDR-V1.0/{volume}/EXTRAS/BROWSE/{year_day}/{product}_pyr.tif")
        image = {
            "title": "LROC NAC observation " + product,
            "mission": "Lunar Reconnaissance Orbiter Camera (LROC)",
            "observation_id": product,
            "source_url": source,
            "image_url": preview,
            "acquired_on": date,
            "date_precision": "day",
            "credit_line": "NASA/GSFC/Arizona State University",
            "match_method": MATCH_METHOD,
            "view_note": "The IAU centre of " + names[fid] + " lies within this NAC observation. Selected for resolution and lighting; framing is not individually reviewed.",
            "resolution_m_per_pixel": round(resolution, 3),
            "incidence_deg": round(incidence, 2),
            "emission_deg": round(emission, 2),
        }
        features.append({"iau_id": fid, "name": names[fid], "images": [image]})
    return {
        "schema": "lunaratlas.lroc-nac-selection/1",
        "generated_on": "2026-11-29",
        "source_archives": archives,
        "method": "Point-in-polygon join of IAU feature centres with official LROC NAC nominal and science mission footprint polygons; one quality-filtered observation per feature. Filters: data quality 0, incidence 15–85 degrees, emission below 60 degrees, resolution at most 2.5 m/pixel. Sort by lighting, emission and resolution; exclude duplicate feature-observation pairs already in feature-mosaic layer. Location matches, not editorial portraits.",
        "features": features,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive_dir", type=Path, help="directory with nominal/ and science/ ZIP files named EQ.zip, NP.zip and SP.zip")
    parser.add_argument("--output", type=Path, default=HERE / "lroc_nac_images.json")
    args = parser.parse_args()
    catalogue = json.loads((HERE / "catalogue.json").read_text(encoding="utf-8"))
    mosaics = json.loads((HERE / "lroc_footprint_images.json").read_text(encoding="utf-8"))
    result = build(args.archive_dir, catalogue, mosaics)
    tmp = args.output.with_name(args.output.name + ".tmp")      # through a temporary file: never left half written
    tmp.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    os.replace(tmp, args.output)
    print(f"wrote {len(result['features'])} selected observations to {args.output}")


if __name__ == "__main__":
    main()

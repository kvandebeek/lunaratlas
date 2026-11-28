"""Build the versioned knowledge catalogue from the official USGS Moon DBF archive.

This uses only the standard library and does not alter LunarAtlas's downloaded cache.
"""

import argparse
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import zipfile


HERE = Path(__file__).resolve().parent
MEMBER = "MOON_nomenclature_center_pts.dbf"
ARCHIVE_URL = "https://asc-planetarynames-data.s3.us-west-2.amazonaws.com/MOON_nomenclature_center_pts.zip"
FIELDS_URL = "https://planetarynames.wr.usgs.gov/Page/Specifics"
LINK_RE = re.compile(r"https?://planetarynames\.wr\.usgs\.gov/Feature/(\d+)/?$")


def read_dbf(data):
    if len(data) < 33:
        raise ValueError("DBF is too short")
    count, header_len, record_len = struct.unpack_from("<IHH", data, 4)
    if header_len > len(data) or header_len + count * record_len > len(data):
        raise ValueError("DBF record count exceeds file length")
    fields = []
    offset = 32
    while offset < header_len and data[offset] != 0x0D:
        field = data[offset:offset + 32]
        if len(field) < 32:
            raise ValueError("DBF field header is truncated")
        fields.append((field[:11].split(b"\0", 1)[0].decode("ascii"), field[16]))
        offset += 32
    if offset >= header_len or 1 + sum(size for _, size in fields) != record_len:
        raise ValueError("DBF header and record lengths disagree")
    for index in range(count):
        raw = data[header_len + index * record_len:header_len + (index + 1) * record_len]
        if raw[:1] == b"*":
            continue
        row = {}
        pos = 1
        for name, size in fields:
            row[name] = raw[pos:pos + size].decode("utf-8").strip()
            pos += size
        yield row


def approval_date(raw):
    date = dt.datetime.strptime(raw[:10], "%Y/%m/%d").date()
    # The Gazetteer documents year-only approvals before mid-September 2006.
    # Its DBF encodes those as January 1, which must not be shown as a real day.
    if date.year <= 2006 and date.month == 1 and date.day == 1:
        return str(date.year), "year"
    if date < dt.date(2006, 9, 15):
        return str(date.year), "year"
    return date.isoformat(), "day"


def feature(row):
    match = LINK_RE.fullmatch(row["link"])
    if not match:
        raise ValueError(f"unexpected feature link for {row['name']!r}")
    fid = int(match[1])
    latitude = float(row["center_lat"])
    longitude = (float(row["center_lon"]) + 180) % 360 - 180
    diameter = float(row["diameter"])
    if not all(math.isfinite(v) for v in (latitude, longitude, diameter)) or not -90 <= latitude <= 90 or diameter < 0:
        raise ValueError(f"invalid coordinates or diameter for {fid}")
    approved_on, date_precision = approval_date(row["approvaldt"])
    return {
        "iau_id": fid,
        "name": row["name"],
        "feature_type": row["type"],
        "latitude_deg": round(latitude, 5),
        "longitude_deg_east": round(longitude, 5),
        "diameter_km": round(diameter, 3),
        "naming_origin": row["origin"],
        "approval_status": row["approval"],
        "approved_on": approved_on,
        "date_precision": date_precision,
        "source_url": f"https://planetarynames.wr.usgs.gov/Feature/{fid}",
    }


def build(archive):
    with zipfile.ZipFile(archive) as zf:
        info = zf.getinfo(MEMBER)
        if info.file_size > 100_000_000:
            raise ValueError("DBF member is unexpectedly large")
        data = zf.read(info)
    features = [feature(row) for row in read_dbf(data)]
    ids = [row["iau_id"] for row in features]
    if not features or len(ids) != len(set(ids)):
        raise ValueError("empty catalogue or repeated IAU IDs")
    features.sort(key=lambda row: row["iau_id"])
    return {
        "schema": "lunaratlas.iau-knowledge-catalogue/1",
        "source_archive_url": ARCHIVE_URL,
        "source_fields_url": FIELDS_URL,
        "source_dbf_archive_date": dt.date(*info.date_time[:3]).isoformat(),
        "source_dbf_sha256": hashlib.sha256(data).hexdigest(),
        "features": features,
    }


def write(data, path):
    # One row per line keeps a refreshed source snapshot reviewable in Git.
    with path.open("w", encoding="utf-8", newline="\n") as out:
        out.write('{\n  "schema": ' + json.dumps(data["schema"]) + ',\n')
        for key in ("source_archive_url", "source_fields_url", "source_dbf_archive_date", "source_dbf_sha256"):
            out.write(f'  "{key}": ' + json.dumps(data[key]) + ',\n')
        out.write('  "features": [\n')
        for i, row in enumerate(data["features"]):
            out.write("    " + json.dumps(row, ensure_ascii=False, separators=(",", ":")))
            out.write(",\n" if i + 1 < len(data["features"]) else "\n")
        out.write("  ]\n}\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="official MOON_nomenclature_center_pts.zip")
    parser.add_argument("--output", type=Path, default=HERE / "catalogue.json")
    args = parser.parse_args()
    data = build(args.archive)
    write(data, args.output)
    print(f"wrote {len(data['features'])} IAU features to {args.output}")


if __name__ == "__main__":
    main()

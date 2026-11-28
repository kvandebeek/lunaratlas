"""Check the IAU catalogue and curated articles without app dependencies."""

import datetime as dt
import json
from pathlib import Path
from urllib.parse import urlparse


HERE = Path(__file__).resolve().parent
DATA = HERE / "feature_articles.json"
CATALOGUE = HERE / "catalogue.json"
SECTIONS = ("overview", "geology", "history", "did_you_know")
SCIENTIFIC_HOSTS = {"planetarynames.wr.usgs.gov", "science.nasa.gov", "lroc.im-ldi.com", "www.hou.usra.edu"}


def check_catalogue(catalogue):
    assert catalogue.get("schema") == "lunaratlas.iau-knowledge-catalogue/1"
    assert catalogue.get("source_archive_url") == "https://asc-planetarynames-data.s3.us-west-2.amazonaws.com/MOON_nomenclature_center_pts.zip"
    assert catalogue.get("source_fields_url") == "https://planetarynames.wr.usgs.gov/Page/Specifics"
    dt.date.fromisoformat(catalogue["source_dbf_archive_date"])
    fingerprint = catalogue.get("source_dbf_sha256", "")
    assert len(fingerprint) == 64 and all(char in "0123456789abcdef" for char in fingerprint)
    features = catalogue["features"]
    assert isinstance(features, list) and features
    by_id = {}
    for feature in features:
        fid = feature["iau_id"]
        assert isinstance(fid, int) and fid > 0 and fid not in by_id, fid
        by_id[fid] = feature
        assert feature["name"].strip() and feature["feature_type"].strip(), fid
        assert -90 <= feature["latitude_deg"] <= 90, fid
        assert -180 <= feature["longitude_deg_east"] <= 180, fid
        assert feature["diameter_km"] >= 0, fid
        assert feature["naming_origin"].strip(), fid
        assert feature["approval_status"] == "Adopted by IAU", fid
        precision, when = feature["date_precision"], feature["approved_on"]
        assert precision in ("day", "year"), fid
        if precision == "day":
            dt.date.fromisoformat(when)
        else:
            assert len(when) == 4 and when.isdigit(), fid
        assert feature["source_url"] == f"https://planetarynames.wr.usgs.gov/Feature/{fid}", fid
    assert [feature["iau_id"] for feature in features] == sorted(by_id), "catalogue is not sorted by IAU ID"
    return by_id


def check_articles(data, catalogue_by_id):
    assert data.get("schema") == "lunaratlas.feature-knowledge/1"
    assert data.get("language") == "en"
    dt.date.fromisoformat(data["reviewed_on"])
    sources = data["sources"]
    assert isinstance(sources, dict) and sources
    for key, source in sources.items():
        assert key and source.get("publisher") and source.get("title"), key
        url = urlparse(source.get("url", ""))
        assert url.scheme == "https" and url.hostname in SCIENTIFIC_HOSTS and url.path, key

    seen_ids = set()
    for feature in data["features"]:
        fid = feature["iau_id"]
        assert isinstance(fid, int) and fid > 0 and fid not in seen_ids, fid
        seen_ids.add(fid)
        assert isinstance(feature.get("name"), str) and feature["name"].strip(), fid
        assert fid in catalogue_by_id and feature["name"] == catalogue_by_id[fid]["name"], fid
        sections = feature["sections"]
        assert set(sections) == set(SECTIONS), fid
        for section in SECTIONS:
            assert isinstance(sections[section], list) and sections[section], (fid, section)
            for claim in sections[section]:
                assert isinstance(claim.get("text"), str) and claim["text"].strip(), (fid, section)
                refs = claim.get("source_ids")
                assert isinstance(refs, list) and refs and all(ref in sources for ref in refs), (fid, section)
        assert isinstance(feature.get("images"), list), fid
        for image in feature["images"]:
            assert image.get("title") and image.get("mission") and image.get("view_note"), fid
            assert image.get("source_id") in sources, fid
            assert image.get("credit_line"), fid
            url = urlparse(image.get("image_url", ""))
            assert url.scheme == "https" and url.netloc and url.path, fid
            precision = image.get("date_precision")
            when = image.get("acquired_on", "")
            assert precision in ("day", "year"), fid
            if precision == "day":
                dt.date.fromisoformat(when)
            else:
                assert len(when) == 4 and when.isdigit(), fid
        # Cross-check the identity against any IAU source in this article.
        matches = [s for s in sources.values() if s["url"] == f"https://planetarynames.wr.usgs.gov/Feature/{fid}"]
        assert len(matches) == 1, fid
    return len(seen_ids), sum(len(f["images"]) for f in data["features"])


if __name__ == "__main__":
    with CATALOGUE.open(encoding="utf-8") as fh:
        catalogue_by_id = check_catalogue(json.load(fh))
    with DATA.open(encoding="utf-8") as fh:
        articles, images = check_articles(json.load(fh), catalogue_by_id)
    print(f"feature knowledge: {len(catalogue_by_id)} IAU records, {articles} articles, {images} mission images; references and metadata valid")

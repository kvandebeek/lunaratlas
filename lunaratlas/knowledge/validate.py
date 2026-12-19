"""Check the IAU catalogue and curated articles without app dependencies."""

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
from urllib.parse import urlparse


HERE = Path(__file__).resolve().parent
BUNDLE = HERE / "knowledge_bundle.json"
BUNDLE_SCHEMA = "lunaratlas.knowledge-bundle/1"
# The five layers in the bundle, with the schema each must declare. The app (atlas_knowledge.py) checks the same list.
LAYERS = {
    "catalogue.json": "lunaratlas.iau-knowledge-catalogue/1",
    "feature_articles.json": "lunaratlas.feature-knowledge/1",
    "mission_images.json": "lunaratlas.mission-images/1",
    "lroc_footprint_images.json": "lunaratlas.lroc-footprints/1",
    "lroc_nac_images.json": "lunaratlas.lroc-nac-selection/1",
}
# Stable IDs: a claim is c<IAU ID>-<section>-<n>, a curated image i<IAU ID>-<n>. Once published an ID never changes
# and is never reused; a retired ID is listed in knowledge_bundle.json's "retired_ids".
SECTION_TAGS = {"overview": "ov", "geology": "geo", "history": "his", "did_you_know": "dyk"}
CLAIM_ID = re.compile(r"c([1-9][0-9]{0,8})-(ov|geo|his|dyk)-([1-9][0-9]{0,5})")     # the app's bounds (atlas_knowledge)
IMAGE_ID = re.compile(r"i([1-9][0-9]{0,8})-([1-9][0-9]{0,5})")
SOURCE_ID = re.compile(r"[a-z0-9][a-z0-9_.-]{0,63}")          # a source's key: a fact card keeps it
SECTIONS = ("overview", "geology", "history", "did_you_know")
SCIENTIFIC_HOSTS = {"planetarynames.wr.usgs.gov", "science.nasa.gov", "www.nasa.gov", "images.nasa.gov", "lroc.im-ldi.com", "www.hou.usra.edu", "english.cas.cn", "iki.cosmos.ru"}
# A curated image's optional "rights" review (the app, atlas_knowledge.Bundle._rights, checks the same): display is a
# preview in the viewer, reuse is the image in an exported photo. Reviewed terms need a basis, a terms page and a date.
RIGHTS_DISPLAY = ("unreviewed", "allowed", "refused")
RIGHTS_REUSE = ("unreviewed", "cleared", "refused")
RIGHTS_TEXT = 500
# Where an image may be published: the hosts, and on each the folders its images are in. The app fetches a preview
# only from these (atlas_knowledge.PREVIEW_PATHS is the same list), so a new folder is vetted here before it is used.
IMAGE_PATHS = {
    "assets.science.nasa.gov": ("/dynamicimage/assets/", "/content/dam/"),
    "science.nasa.gov": ("/wp-content/uploads/",),
    "images-assets.nasa.gov": ("/image/",),
    "www.nasa.gov": ("/wp-content/uploads/",),
    "lroc.im-ldi.com": ("/news/uploads/", "/ckeditor_assets/pictures/"),
    "english.cas.cn": ("/head/",),
    "iki.cosmos.ru": ("/sites/default/",),
}
IMAGE_HOSTS = set(IMAGE_PATHS)


def image_address_ok(url):
    """An https address on an image host, in one of its vetted folders."""
    return url.scheme == "https" and url.hostname in IMAGE_HOSTS and url.path.startswith(IMAGE_PATHS[url.hostname])


def check_rights(rights, where):
    """None (nothing reviewed) or a valid rights review. Returns True when it records a review."""
    if rights is None:
        return False
    assert isinstance(rights, dict), where
    assert set(rights) <= {"display", "reuse", "basis", "terms_url", "reviewed_on", "owner", "note"}, (where, sorted(rights))
    assert rights.get("display") in RIGHTS_DISPLAY and rights.get("reuse") in RIGHTS_REUSE, where
    assert rights["reuse"] != "cleared" or rights["display"] == "allowed", f"{where}: reuse cleared, display not allowed"
    if rights["display"] == "unreviewed" and rights["reuse"] == "unreviewed":
        return False
    for key in ("basis", "owner", "note"):
        value = rights.get(key)
        if key == "basis" or value is not None:
            assert isinstance(value, str) and value.strip() and len(value) <= RIGHTS_TEXT, (where, key)
            assert not any(ord(c) < 32 or 127 <= ord(c) < 160 or c in "\u2028\u2029" for c in value), (where, key)
    terms = urlparse(rights.get("terms_url") or "")
    assert terms.scheme == "https" and terms.hostname in SCIENTIFIC_HOSTS | IMAGE_HOSTS and terms.path, (where, "terms_url")
    assert dt.date.fromisoformat(rights.get("reviewed_on") or "").isoformat() == rights["reviewed_on"], (where, "reviewed_on")
    return True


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
        assert SOURCE_ID.fullmatch(key) and source.get("publisher") and source.get("title"), key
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
                match = CLAIM_ID.fullmatch(claim.get("id") or "")
                assert match and int(match[1]) == fid and match[2] == SECTION_TAGS[section], (fid, section, claim.get("id"))
                assert isinstance(claim.get("text"), str) and claim["text"].strip(), (fid, section)
                refs = claim.get("source_ids")
                assert isinstance(refs, list) and refs and all(ref in sources for ref in refs), (fid, section)
        assert isinstance(feature.get("images"), list), fid
        for image in feature["images"]:
            match = IMAGE_ID.fullmatch(image.get("id") or "")
            assert match and int(match[1]) == fid, (fid, image.get("id"))
            assert image.get("title") and image.get("mission") and image.get("view_note"), fid
            assert image.get("source_id") in sources, fid
            assert image.get("credit_line"), fid
            check_rights(image.get("rights"), image["id"])
            url = urlparse(image.get("image_url", ""))
            assert image_address_ok(url), fid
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
    return seen_ids, sum(len(f["images"]) for f in data["features"])


def check_images(data, catalogue_by_id, article_data):
    assert data.get("schema") == "lunaratlas.mission-images/1"
    dt.date.fromisoformat(data["reviewed_on"])
    seen_ids = set()
    existing_urls = {image["image_url"] for feature in article_data["features"] for image in feature["images"]}
    image_count = 0
    for feature in data["features"]:
        fid = feature["iau_id"]
        assert fid in catalogue_by_id and fid not in seen_ids, fid
        assert feature["name"] == catalogue_by_id[fid]["name"], fid
        seen_ids.add(fid)
        assert isinstance(feature["images"], list) and feature["images"], fid
        for image in feature["images"]:
            image_count += 1
            match = IMAGE_ID.fullmatch(image.get("id") or "")
            assert match and int(match[1]) == fid, (fid, image.get("id"))
            assert image["title"].strip() and image["mission"].strip() and image["view_note"].strip(), fid
            assert image["source_title"].strip() and image["credit_line"].strip(), fid
            check_rights(image.get("rights"), image["id"])
            source = urlparse(image["source_url"])
            direct = urlparse(image["image_url"])
            assert source.scheme == "https" and source.hostname in SCIENTIFIC_HOSTS and source.path, fid
            assert image_address_ok(direct), fid
            assert image["image_url"] not in existing_urls, fid
            existing_urls.add(image["image_url"])
            if source.hostname == "images.nasa.gov":
                assert image.get("nasa_id") and source.path.endswith("/" + image["nasa_id"]), fid
            if image.get("observation_id"):
                assert source.hostname == "lroc.im-ldi.com", fid
                observation = urlparse(image.get("observation_url", ""))
                assert observation.scheme == "https" and observation.hostname == "data.lroc.im-ldi.com", fid
                assert observation.path.endswith("/" + image["observation_id"]), fid
                assert image["observation_id"].startswith("M") and image["observation_id"].endswith("LE"), fid
            when, precision = image["acquired_on"], image["date_precision"]
            assert precision in ("day", "year"), fid
            if precision == "day":
                dt.date.fromisoformat(when)
            else:
                assert len(when) == 4 and when.isdigit(), fid
    return seen_ids, image_count


def check_footprints(data, catalogue_by_id):
    assert data.get("schema") == "lunaratlas.lroc-footprints/1"
    dt.date.fromisoformat(data["generated_on"])
    assert set(data["source_archives"]) == {"EQ", "NP", "SP"}
    for archive in data["source_archives"].values():
        assert urlparse(archive["url"]).hostname == "pds.lroc.im-ldi.com"
        assert len(archive["sha256"]) == 64
    seen = set()
    count = 0
    for feature in data["features"]:
        fid = feature["iau_id"]
        assert fid in catalogue_by_id and fid not in seen
        assert feature["name"] == catalogue_by_id[fid]["name"]
        seen.add(fid)
        assert feature["images"]
        observations = set()
        for image in feature["images"]:
            count += 1
            obs = image["observation_id"]
            assert obs not in observations and obs.startswith("M") and obs.endswith(("LE", "RE"))
            observations.add(obs)
            assert image["source_url"] == "https://data.lroc.im-ldi.com/lroc/view_lroc/LRO-L-LROC-2-EDR-V1.0/" + obs
            assert image["image_url"].startswith("https://data.lroc.im-ldi.com/ptif/nearest_width/640/")
            assert image["image_url"].endswith(obs[:-1] + "C_pyr.tif")
            assert image["credit_line"] == "NASA/GSFC/Arizona State University"
            assert image["match_method"] == "IAU centre inside official LROC observation footprint"
            assert image["date_precision"] == "day"
            dt.date.fromisoformat(image["acquired_on"])
    return seen, count


def check_nac_images(data, catalogue_by_id):
    assert data.get("schema") == "lunaratlas.lroc-nac-selection/1"
    dt.date.fromisoformat(data["generated_on"])
    assert set(data["source_archives"]) == {phase + "_" + zone for phase in ("nominal", "science") for zone in ("EQ", "NP", "SP")}
    for archive in data["source_archives"].values():
        assert urlparse(archive["url"]).hostname == "pds.lroc.im-ldi.com"
        assert len(archive["sha256"]) == 64
    seen = set()
    for feature in data["features"]:
        fid = feature["iau_id"]
        assert fid in catalogue_by_id and fid not in seen
        assert feature["name"] == catalogue_by_id[fid]["name"]
        seen.add(fid)
        assert len(feature["images"]) == 1
        image = feature["images"][0]
        obs = image["observation_id"]
        assert obs.startswith("M") and obs.endswith(("LC", "RC"))
        assert image["source_url"] == "https://data.lroc.im-ldi.com/lroc/view_lroc/LRO-L-LROC-3-CDR-V1.0/" + obs
        assert image["image_url"].startswith("https://data.lroc.im-ldi.com/ptif/nearest_width/640/")
        assert image["image_url"].endswith(obs + "_pyr.tif")
        assert image["credit_line"] == "NASA/GSFC/Arizona State University"
        assert image["match_method"] == "IAU centre inside official LROC observation footprint"
        assert image["date_precision"] == "day"
        dt.date.fromisoformat(image["acquired_on"])
        assert 15 <= image["incidence_deg"] <= 85
        assert image["emission_deg"] < 60 and image["resolution_m_per_pixel"] <= 2.5
    return seen, len(seen)


def stable_ids(articles, images):
    """Every claim and curated image ID, in file order. Presence and form are checked per layer above."""
    out = []
    for feature in articles["features"]:
        out += [claim["id"] for section in SECTIONS for claim in feature["sections"][section]]
        out += [image["id"] for image in feature["images"]]
    for feature in images["features"]:
        out += [image["id"] for image in feature["images"]]
    return out


def check_stable_ids(ids, retired):
    """IDs are unique across the whole bundle, and none of them is a retired one."""
    seen = set()
    for stable in ids:
        assert stable not in seen, f"stable ID {stable} is used twice"
        seen.add(stable)
    assert isinstance(retired, list) and all(isinstance(r, str) and (CLAIM_ID.fullmatch(r) or IMAGE_ID.fullmatch(r)) for r in retired), "retired_ids"
    assert len(set(retired)) == len(retired), "a retired ID is listed twice"
    reused = seen & set(retired)
    assert not reused, f"retired IDs reused: {sorted(reused)}"


def bundle_record(raw_files, retired):
    """The bundle version file's content for these file bytes: a hash of every layer, and a version derived from them."""
    files = {name: {"schema": LAYERS[name], "sha256": hashlib.sha256(raw_files[name]).hexdigest()} for name in LAYERS}
    version = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()[:16]
    catalogue = json.loads(raw_files["catalogue.json"])
    return {"schema": BUNDLE_SCHEMA, "version": version, "catalogue_snapshot": catalogue["source_dbf_archive_date"],
            "files": files, "retired_ids": sorted(retired)}


def write_bundle(record):
    """Through a temporary file: the bundle file is never left half written."""
    tmp = BUNDLE.with_name(BUNDLE.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    os.replace(tmp, BUNDLE)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-bundle", action="store_true",
                        help="after a valid check, record the layers' hashes and version in knowledge_bundle.json")
    args = parser.parse_args()
    raw = {name: (HERE / name).read_bytes() for name in LAYERS}
    parsed = {name: json.loads(raw[name]) for name in LAYERS}
    try:
        with BUNDLE.open(encoding="utf-8") as fh:
            bundle = json.load(fh)
    except FileNotFoundError:
        bundle = None
    retired = (bundle or {}).get("retired_ids", [])
    catalogue_by_id = check_catalogue(parsed["catalogue.json"])
    articles_data = parsed["feature_articles.json"]
    articles, article_images = check_articles(articles_data, catalogue_by_id)
    imaged, other_images = check_images(parsed["mission_images.json"], catalogue_by_id, articles_data)
    footprinted, footprint_images = check_footprints(parsed["lroc_footprint_images.json"], catalogue_by_id)
    nac_imaged, nac_count = check_nac_images(parsed["lroc_nac_images.json"], catalogue_by_id)
    ids = stable_ids(articles_data, parsed["mission_images.json"])
    check_stable_ids(ids, retired)
    record = bundle_record(raw, retired)
    if args.write_bundle:
        write_bundle(record)
        print(f"wrote {BUNDLE.name}: version {record['version']}")
    else:
        assert bundle is not None, f"{BUNDLE.name} is missing: run with --write-bundle"
        assert bundle.get("schema") == BUNDLE_SCHEMA, BUNDLE.name
        assert bundle == record, f"{BUNDLE.name} does not match the layers: run with --write-bundle after reviewing the change"
    imaged |= {f["iau_id"] for f in articles_data["features"] if f["images"]}
    curated = [i for f in articles_data["features"] for i in f["images"]] + [i for f in parsed["mission_images.json"]["features"] for i in f["images"]]
    reviewed = sum(check_rights(i.get("rights"), i["id"]) for i in curated)
    previews = sum((i.get("rights") or {}).get("display") == "allowed" for i in curated)
    print(f"feature knowledge: {len(catalogue_by_id)} IAU records, {len(articles)} articles, {article_images + other_images} curated images for {len(imaged)} features, {footprint_images + nac_count} location-matched LROC observations for {len(footprinted | nac_imaged)} features ({len(imaged | footprinted | nac_imaged)} features with imagery), {len(ids)} stable IDs; rights reviewed for {reviewed} curated images ({previews} with previews); references and metadata valid")


if __name__ == "__main__":
    main()

"""Real outlines of the maria, lakes, bays and marshes: the LROC global mare boundaries (Nelson et al. 2014, digitised
at 1:200,000 to 1:500,000 on LROC WAC and Clementine mosaics), from the same LROC PDS volume as the WAC albedo
reference. The gazetteer gives a mare one centre and one nominal diameter, which a circle cannot honestly draw.

Downloaded once (8 MB, pinned by sha256), read here without a GIS library (polygon .shp and .dbf), matched to the
gazetteer's names, simplified to about a kilometre and kept as data/maria/outlines.json: name -> rings of [lat, lon].
Polygons the shapefile names after a crater whose floor is flooded (Grimaldi, Apollo, ...) are left out: those
names are craters in the gazetteer, which already outlines them.
"""
import io
import json
import math
import os
import struct
import unicodedata
import zipfile

import numpy as np

from atlas_geo import DATA, R_MOON, download

URL = ('https://pds.lroc.im-ldi.com/data/LRO-L-LROC-5-RDR-V1.0/LROLRC_2001/EXTRAS/SHAPEFILE/LROC_GLOBAL_MARE/'
       'LROC_GLOBAL_MARE_180.ZIP')
SHA256 = 'a85073f6fe05a0b9b38db6cb1d2f667e51c134517debcd1f3b40fda9a58cde88'
SIZE_MAX = 20_000_000
FOLDER = os.path.join(DATA, 'maria')
ZIP = os.path.join(FOLDER, 'LROC_GLOBAL_MARE_180.ZIP')
CACHE = os.path.join(FOLDER, 'outlines.json')
CACHE_VERSION = 2
SIMPLIFY_KM = 2.5                 # Douglas-Peucker tolerance: under a pixel on a full disk up to ~1400 px across
AREA_PREFIX = ('Mare ', 'Lacus ', 'Sinus ', 'Palus ', 'Oceanus ')
FIXES = {'Lacus Somniorium': 'Lacus Somniorum', 'Lacus Perseveramtiae': 'Lacus Perseverantiae'}   # slips in the file


def plain(name):
    """A name without accents, case or punctuation: the shapefile lost its accents, the gazetteer keeps them."""
    s = unicodedata.normalize('NFD', name)
    return ''.join(c for c in s if c.isalnum() and not unicodedata.combining(c)).lower()


def base_name(name):
    """The gazetteer name a shapefile polygon belongs to: 'Mare Orientale - south' and 'Lacus Temporis South' are
    parts of the named mare; FIXES puts right a spelling slip."""
    n = FIXES.get(name.strip(), name.strip())
    for cut in (' - ', ' -'):
        n = n.split(cut)[0]
    for side in (' South', ' North', ' East', ' West', ' south', ' north', ' east', ' west'):
        if n.endswith(side):
            n = n[: -len(side)]
    return FIXES.get(n, n)


# ---------------------------------------------------------------- reading the shapefile
def read_dbf(data):
    """Rows of a dBase III table as dicts of text."""
    n, header, size = struct.unpack('<IHH', data[4:12])
    fields, i = [], 32
    while data[i] != 0x0D:
        fields.append((data[i:i + 11].split(b'\0')[0].decode('latin-1'), data[i + 16]))
        i += 32
    rows = []
    for r in range(n):
        at, row = header + r * size + 1, {}
        for name, width in fields:
            row[name] = data[at:at + width].decode('latin-1').strip()
            at += width
        rows.append(row)
    return rows


def read_polygons(data):
    """Each record of a polygon .shp (type 5) as a list of rings, each an (N, 2) array of x, y = lon, lat."""
    if struct.unpack('>I', data[:4])[0] != 9994 or struct.unpack('<I', data[32:36])[0] != 5:
        raise ValueError('not a polygon shapefile')
    out, at = [], 100
    while at + 8 <= len(data):
        length = struct.unpack('>I', data[at + 4:at + 8])[0] * 2
        rec = data[at + 8:at + 8 + length]
        at += 8 + length
        if struct.unpack('<I', rec[:4])[0] != 5:
            out.append([])                                   # a null shape keeps the records in step with the table
            continue
        nparts, npts = struct.unpack('<II', rec[36:44])
        parts = list(struct.unpack(f'<{nparts}I', rec[44:44 + 4 * nparts])) + [npts]
        pts = np.frombuffer(rec, '<f8', 2 * npts, 44 + 4 * nparts).reshape(-1, 2)
        out.append([pts[parts[k]:parts[k + 1]] for k in range(nparts)])
    return out


def simplify(ring, tol_deg):
    """Douglas-Peucker on lon/lat (lon scaled by cos lat), keeping the ring closed."""
    if len(ring) < 5:
        return ring
    k = math.cos(math.radians(float(np.mean(ring[:, 1]))))
    p = ring * [k, 1.0]
    keep = np.zeros(len(p), bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(p) - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        seg = p[b] - p[a]
        L = float(np.hypot(*seg))
        q = p[a + 1:b] - p[a]
        # the 2-D cross product written out: numpy 2.5 (the locked version) no longer takes 2-D vectors in np.cross
        d = (np.abs(seg[0] * q[:, 1] - seg[1] * q[:, 0]) / L) if L > 0 else np.hypot(*q.T)
        i = int(np.argmax(d))
        if d[i] > tol_deg:
            keep[a + 1 + i] = True
            stack += [(a, a + 1 + i), (a + 1 + i, b)]
    return ring[keep]


def build(zip_bytes, area_names):
    """name -> rings ([[lat, lon], ...]) for every polygon whose name is a mare, lake, bay, marsh or ocean of the
    gazetteer (area_names), simplified to SIMPLIFY_KM."""
    z = zipfile.ZipFile(io.BytesIO(zip_bytes))
    rows = read_dbf(z.read('LROC_GLOBAL_MARE_180.DBF'))
    shapes = read_polygons(z.read('LROC_GLOBAL_MARE_180.SHP'))
    by_plain = {plain(n): n for n in area_names}
    tol = SIMPLIFY_KM / (2 * math.pi * R_MOON / 360)
    out = {}
    for row, rings in zip(rows, shapes):
        name = base_name(row.get('MARE_NAME', ''))
        if not name.startswith(AREA_PREFIX) and plain('Mare ' + name) in by_plain:
            name = 'Mare ' + name                            # 'Cognitum East': a part of Mare Cognitum
        if not name.startswith(AREA_PREFIX) or plain(name) not in by_plain:
            continue
        for ring in rings:
            r = simplify(ring, tol)
            if len(r) >= 4:
                out.setdefault(by_plain[plain(name)], []).append([[round(float(la), 4), round(float(lo), 4)] for lo, la in r])
    return out


def load_outlines(area_names, log=print, fetch=True):
    """name -> rings of [lat, lon] for the gazetteer's maria (and lakes, bays, marshes, oceans) that the LROC map has;
    downloaded and built once. {} when it is not there and cannot be fetched now: the outlines are a help, never a
    reason to stop."""
    try:
        with open(CACHE, encoding='utf-8') as fh:
            d = json.load(fh)
        if d.get('version') == CACHE_VERSION and isinstance(d.get('outlines'), dict):
            return d['outlines']
    except (OSError, ValueError):
        pass
    try:
        if not os.path.exists(ZIP):
            if not fetch:
                return {}
            os.makedirs(FOLDER, exist_ok=True)
            log('downloading the LROC mare boundaries (≈ 8 MB, once)')
            download(URL, ZIP, lambda p: zipfile.is_zipfile(p), timeout=120, log=log, sha256=SHA256, max_bytes=SIZE_MAX)
        with open(ZIP, 'rb') as fh:
            outlines = build(fh.read(), area_names)
    except (SystemExit, OSError, ValueError, zipfile.BadZipFile, struct.error) as e:
        log(f'mare outlines not available: {e}')
        return {}
    tmp = CACHE + '.part'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(dict(version=CACHE_VERSION, source=URL, outlines=outlines), fh)
    os.replace(tmp, CACHE)
    log(f'mare outlines: {len(outlines)} maria, lakes, bays and marshes')
    return outlines


def project_outlines(outlines, geo, names=None, min_z=0.0):
    """name -> rings in image px (lists of [x, y]) for the Earth-facing parts: a ring is cut where it goes round the
    limb, so what is drawn is what the photo could show."""
    out = {}
    for name, rings in outlines.items():
        if names is not None and name not in names:
            continue
        for ring in rings:
            a = np.asarray(ring, float)
            x, y, z = geo.to_image(a[:, 0], a[:, 1])
            run = []
            for xi, yi, zi in zip(x, y, z):
                if zi > min_z:
                    run.append([round(float(xi), 1), round(float(yi), 1)])
                elif len(run) >= 2:
                    out.setdefault(name, []).append(run); run = []
                else:
                    run = []
            if len(run) >= 2:
                out.setdefault(name, []).append(run)
    return out

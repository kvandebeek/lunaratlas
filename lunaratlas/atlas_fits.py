"""FITS images, read without astropy: the primary HDU of a capture or a stack (SharpCap, FireCapture, AutoStakkert!,
Siril, PixInsight write them), 2-D mono or 3 planes of colour, 8/16/32-bit integers or 32/64-bit floats, with BSCALE
and BZERO. The rows are put top-down as the photo is seen (ROWORDER, else the FITS convention: the first row is the
bottom), the planes as BGR like OpenCV, and the result is 8- or 16-bit like any other photo here.

DATE-OBS (UTC, the FITS convention) is the capture time, read by atlas_ephem.capture_time."""
import os
import re
from datetime import datetime, timezone

import numpy as np

FITS_EXT = ('.fit', '.fits', '.fts')
BLOCK = 2880
TYPES = {8: '>u1', 16: '>i2', 32: '>i4', 64: '>i8', -32: '>f4', -64: '>f8'}
MAX_PIXELS = 2_000_000_000          # a header claiming more is damaged, not a photo


def is_fits(path):
    return os.path.splitext(str(path))[1].lower() in FITS_EXT


def header(path):
    """The primary header as a dict of upper-case keys (values as text, ints, floats or booleans), and the offset of
    the data. Raises ValueError for a file that is not FITS."""
    out, at = {}, 0
    with open(path, 'rb') as fh:
        while True:
            block = fh.read(BLOCK)
            if len(block) < BLOCK:
                raise ValueError('not a FITS file: the header has no END')
            at += BLOCK
            for i in range(0, BLOCK, 80):
                card = block[i:i + 80].decode('ascii', 'replace')
                key = card[:8].strip()
                if at == BLOCK and i == 0 and key != 'SIMPLE':
                    raise ValueError('not a FITS file')
                if key == 'END':
                    return out, at
                if card[8:10] != '= ':
                    continue
                v = card[10:]
                if v.lstrip().startswith("'"):
                    m = re.match(r"\s*'((?:[^']|'')*)'", v)
                    out[key] = m[1].replace("''", "'").rstrip() if m else ''
                    continue
                v = v.split('/')[0].strip()
                if v in ('T', 'F'):
                    out[key] = v == 'T'
                else:
                    try:
                        out[key] = int(v)
                    except ValueError:
                        try:
                            out[key] = float(v.replace('D', 'E'))
                        except ValueError:
                            out[key] = v


def read(path):
    """The photo as an array: (H, W) or (H, W, 3) BGR, uint8 or uint16. Raises ValueError for what it cannot read."""
    h, offset = header(path)
    bitpix, naxis = h.get('BITPIX'), h.get('NAXIS', 0)
    if bitpix not in TYPES or naxis not in (2, 3):
        raise ValueError(f'a FITS image of BITPIX {bitpix} and {naxis} axes is not a photo LunarAtlas reads')
    w, hgt = h.get('NAXIS1', 0), h.get('NAXIS2', 0)
    planes = h.get('NAXIS3', 1) if naxis == 3 else 1
    if planes not in (1, 3) or not (0 < w * hgt * planes <= MAX_PIXELS):
        raise ValueError(f'a FITS image of {w} x {hgt} x {planes} is not a photo LunarAtlas reads')
    n = w * hgt * planes
    data = np.fromfile(path, TYPES[bitpix], count=n, offset=offset)
    if data.size != n:
        raise ValueError('the FITS file is shorter than its header says')
    a = data.reshape(planes, hgt, w).astype(np.float64)
    a = a * float(h.get('BSCALE', 1.0)) + float(h.get('BZERO', 0.0))
    if str(h.get('ROWORDER', 'BOTTOM-UP')).upper() != 'TOP-DOWN':
        a = a[:, ::-1]                               # the FITS convention: the first row is the bottom of the picture
    a = np.moveaxis(a, 0, -1)                        # planes last
    if planes == 3:
        a = a[..., ::-1]                             # R, G, B planes -> BGR, as OpenCV has them
    else:
        a = a[..., 0]
    if bitpix == 8:
        return np.clip(a, 0, 255).astype(np.uint8)
    if bitpix < 0:                                   # floats: 0-1 scaled up, anything else taken as 16-bit values
        a = np.nan_to_num(a)
        top = float(a.max()) if a.size else 0.0
        a = a * (65535.0 if top <= 1.5 else 1.0)
    else:                                            # integers: what fits 16 bits, else scaled down to fit
        top = float(a.max()) if a.size else 0.0
        if top > 65535:
            a = a * (65535.0 / top)
    return np.clip(a + 0.5, 0, 65535).astype(np.uint16)


def size(path):
    """(width, height) from the header, or None."""
    try:
        h, _ = header(path)
        return int(h['NAXIS1']), int(h['NAXIS2'])
    except (ValueError, KeyError, OSError):
        return None


def capture_time(path):
    """DATE-OBS (or DATE-BEG) as a UTC datetime, or None."""
    try:
        h, _ = header(path)
    except (ValueError, OSError):
        return None
    for key in ('DATE-OBS', 'DATE-BEG'):
        v = h.get(key)
        if isinstance(v, str):
            m = re.match(r'(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})', v)
            if m:
                try:
                    return datetime(*map(int, m.groups()), tzinfo=timezone.utc)
                except ValueError:
                    continue
    return None

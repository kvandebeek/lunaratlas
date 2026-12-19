"""Label layout and drawing: IBM Plex Sans (a bundled font, or any Google Font), no outlines, soft shadow behind the letters."""
import json
import math
import os
import re
import urllib.error
from collections import namedtuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from atlas_geo import DATA, R_MOON, download, https_open, resize
from atlas_paths import FONTS as BUNDLED_FONTS

FONT_DIR = os.path.join(DATA, 'fonts')
DEFAULT_FONT = 'IBM Plex Sans'
GOOGLE_FONTS_RAW = 'https://raw.githubusercontent.com/google/fonts/'      # where a listed font file may come from
BUNDLED = ('IBM Plex Sans', 'Source Sans 3', 'Roboto')           # in lunaratlas/fonts: offline, the viewer's choices

LABEL_RGB = (255, 244, 226)                          # one colour for every name (chosen 2026-09-27); maria differ by size
STYLE = dict(
    shadow_sigma=3.2, shadow_opacity=0.75,            # the accepted look: blurred shade, not an outline
    colours=dict(area=LABEL_RGB + (235,), crater=LABEL_RGB + (250,), lettered=LABEL_RGB + (215,),
                 relief=LABEL_RGB + (235,), landing=LABEL_RGB + (245,), rim=(245, 167, 66, 105),
                 leader=(245, 167, 66, 242)),
    grid=(143, 216, 236, 70), grid_label=(143, 216, 236, 200),        # the app's amber and cyan (icon)
)
NIGHT_DIM = 0.3                                       # 'dim': names on the night side, clearly fainter
LAYERS = ('area', 'crater', 'lettered', 'relief', 'landing')          # as in the viewer's Layers panel
LAYER_OF = {'area': 'area', 'crater': 'crater', 'lettered': 'lettered', 'apollo': 'lettered', 'relief': 'relief',
            'site': 'relief', 'landing': 'landing'}
WEIGHTS = {'thin': 100, 'extralight': 200, 'light': 300, 'regular': 400, 'medium': 500,
           'semibold': 600, 'bold': 700, 'extrabold': 800, 'black': 900}


# ---------------------------------------------------------------- fonts
class Fonts:
    """A font family: the bundled ones from lunaratlas/fonts, any other from data/fonts, downloaded from Google Fonts
    (github.com/google/fonts) if needed.
    Handles variable fonts (weight/width/optical-size axes) and static families."""

    def __init__(self, family=DEFAULT_FONT, log=print, download=True):
        """download=False: only the bundled and the already downloaded families (a name that came from someone else's
        sidecar must not start a download)."""
        self.family = family
        self.files = self._ensure(family, log, download)
        self.cache = {}

    @staticmethod
    def _slug(family):
        return re.sub(r'[^a-z0-9]', '', family.lower())

    @staticmethod
    def _font_ok(path):
        try:
            ImageFont.truetype(path, 12)
            return True
        except OSError:
            return False

    def _ensure(self, family, log, may_download=True):
        b = os.path.join(BUNDLED_FONTS, self._slug(family))
        if os.path.isdir(b):
            files = sorted(f for f in os.listdir(b) if f.lower().endswith(('.ttf', '.otf')) and self._font_ok(os.path.join(b, f)))
            if files:
                return self._describe(b, files)
        d = os.path.join(FONT_DIR, self._slug(family))
        pending = os.path.join(d, '.incomplete')          # present while a download of the family is under way
        # not made here: a name that turns out to be neither bundled, already downloaded, nor downloadable now
        # (may_download=False, as for a family read from someone else's sidecar) must leave no empty folder behind
        files = [f for f in os.listdir(d) if f.lower().endswith(('.ttf', '.otf'))] if os.path.isdir(d) else []
        damaged = [f for f in files if not self._font_ok(os.path.join(d, f))]
        usable = [f for f in files if f not in damaged]            # fallback when the download cannot run
        if damaged or os.path.exists(pending):
            log(f'font {family}: {"damaged files " + ", ".join(damaged) if damaged else "earlier download incomplete"}; downloading again')
            for f in damaged:
                os.remove(os.path.join(d, f))
            files = []
        legacy = [f for f in os.listdir(FONT_DIR) if f.lower().endswith('.ttf') and self._slug(f.split('[')[0].split('-')[0]) == self._slug(family)] \
            if os.path.isdir(FONT_DIR) else []
        if not files and legacy and not damaged:         # fonts downloaded during the design mockups
            os.makedirs(d, exist_ok=True)
            for f in legacy:
                os.replace(os.path.join(FONT_DIR, f), os.path.join(d, f))
            files = legacy
        if not files and not may_download:
            raise SystemExit(f'font "{family}" is not here, and a name from a sidecar is not downloaded')
        if not files:
            listing, err = None, None
            for lic in ('ofl', 'apache', 'ufl'):
                try:
                    with https_open(f'https://api.github.com/repos/google/fonts/contents/{lic}/{self._slug(family)}', 30) as r:
                        listing = json.load(r); break
                except urllib.error.HTTPError as e:
                    if e.code != 404:                              # e.g. 403 rate limit
                        err = e
                except Exception as e:                             # offline, DNS, timeout
                    err = e
            if listing is None and usable:
                log(f'font {family}: cannot download ({err or "not found"}); using the files already here')
                listing, files = [], usable
            elif listing is None:
                raise SystemExit(f'cannot reach Google Fonts for "{family}": {err}' if err else
                                 f'font "{family}" not found on Google Fonts')
            want = self._listed(listing)
            if not want:
                if usable:
                    log(f'font {family}: Google Fonts has no usable font files; using the files already here')
                    files = usable
                else:
                    raise SystemExit(f'font "{family}" has no usable .ttf files on Google Fonts')
            else:
                log(f'downloading font {family} ({len(want)} files, once)')
                os.makedirs(d, exist_ok=True)
                open(pending, 'w').close()
                try:
                    for e in want:
                        download(e['download_url'], os.path.join(d, e['name']), self._font_ok, max_bytes=30_000_000)
                except (OSError, urllib.error.URLError) as e:
                    # .incomplete is left in place on purpose: the next call finds it and downloads the family
                    # again, rather than using a part-downloaded font. A bare network error would otherwise
                    # escape as a traceback instead of the same clear message every other download failure gets.
                    raise SystemExit(f'font {family}: download failed ({e}); try again') from None
                os.remove(pending)
                files = [e['name'] for e in want]
        return self._describe(d, files)

    @staticmethod
    def _listed(listing):
        """The .ttf files of a GitHub contents listing that may be fetched: a plain file name (no folders) whose
        download_url is on raw.githubusercontent.com/google/fonts."""
        if not isinstance(listing, list):
            return []
        return [e for e in listing if isinstance(e, dict) and isinstance(e.get('name'), str) and e['name'].lower().endswith('.ttf')
                and re.fullmatch(r'\w[\w .()\[\],-]{0,127}\.ttf', e['name'], re.I)
                and str(e.get('download_url')).startswith(GOOGLE_FONTS_RAW)]

    @staticmethod
    def _describe(d, files):
        out = []
        for f in files:
            base = f.rsplit('.', 1)[0]
            italic = 'italic' in base.lower()
            if '[' in base:
                out.append(dict(path=os.path.join(d, f), italic=italic, variable=True, weight=None))
            else:
                style = base.split('-')[-1].lower().replace('italic', '') or 'regular'
                out.append(dict(path=os.path.join(d, f), italic=italic, variable=False, weight=WEIGHTS.get(style, 400)))
        return out

    @property
    def has_italic(self):
        return any(f['italic'] for f in self.files)

    def get(self, weight, size, italic=False):
        key = (weight, size, italic)
        if key in self.cache:
            return self.cache[key]
        cands = [f for f in self.files if f['italic'] == (italic and self.has_italic)] or self.files
        var = [f for f in cands if f['variable']]
        f = var[0] if var else min(cands, key=lambda c: abs(c['weight'] - weight))
        font = ImageFont.truetype(f['path'], size)
        if f['variable']:
            vals = []
            for a in font.get_variation_axes():
                n = (a['name'].decode() if isinstance(a['name'], bytes) else a['name']).lower()
                v = weight if n.startswith('weight') else size if n.startswith('optical') else a['default']
                vals.append(max(a['minimum'], min(a['maximum'], v)))
            font.set_variation_by_axes(vals)
        self.cache[key] = font
        return font


# ---------------------------------------------------------------- layout
def _text_size(font, s, track):
    if not track:
        return font.getlength(s), font.size * 0.72
    return sum(font.getlength(c) for c in s) + track * font.size * (len(s) - 1), font.size * 0.72


def rim_polygon(geo, lat, lon, diam_km, n=40):
    """Projected outline of a circular feature (a small circle on the sphere)."""
    a = diam_km / 2 / R_MOON
    la, lo = math.radians(lat), math.radians(lon)
    c = np.array([math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)])
    east = np.array([-math.sin(lo), math.cos(lo), 0.0])
    north = np.cross(c, east)
    t = np.linspace(0, 2 * math.pi, n, endpoint=False)
    p = math.cos(a) * c + math.sin(a) * (np.cos(t)[:, None] * east + np.sin(t)[:, None] * north)
    x, y, z = geo.to_image(np.degrees(np.arcsin(p[:, 2])), np.degrees(np.arctan2(p[:, 1], p[:, 0])))
    return np.stack([x, y], 1), z


def rim_polygons(geo, lat, lon, diam_km, n=40):
    """Projected outlines for many circular features in one geometry call.

    The viewer needs roughly six thousand of these on a full-disk image.  The
    scalar :func:`rim_polygon` remains useful to the renderer, while this form
    avoids repeatedly constructing the same-sized local arrays and entering
    ``Geometry.to_image`` once per crater.
    """
    lat, lon, diam_km = (np.asarray(v, float).reshape(-1) for v in (lat, lon, diam_km))
    la, lo = np.radians(lat), np.radians(lon)
    c = np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], 1)
    east = np.stack([-np.sin(lo), np.cos(lo), np.zeros_like(lo)], 1)
    north = np.cross(c, east)
    t = np.linspace(0, 2 * math.pi, n, endpoint=False)
    a = diam_km / 2 / R_MOON
    p = (np.cos(a)[:, None, None] * c[:, None, :] + np.sin(a)[:, None, None] *
         (np.cos(t)[None, :, None] * east[:, None, :] + np.sin(t)[None, :, None] * north[:, None, :]))
    x, y, z = geo.to_image(np.degrees(np.arcsin(p[..., 2])), np.degrees(np.arctan2(p[..., 1], p[..., 0])))
    return np.stack([x, y], -1), z


def sky_radius(shape, geo):
    """Distance from the disk centre in lunar radii, per pixel (sky plane)."""
    h, w = shape
    yy, xx = np.mgrid[0:h, 0:w]
    sx, sy = geo.to_sky(xx.astype(np.float64), yy.astype(np.float64))
    return np.hypot(sx, sy)


def sky_level(gray, r):
    """Median brightness outside the limb (the additive sky pedestal), or 0 when too little sky is in view."""
    outside = r > 1.03
    return float(np.median(gray[outside])) if outside.sum() > 0.01 * gray.size else 0.0


def lit_level(gray_small, geo_small, feats_xy, radii_px):
    """Brightest nearby pixel above the sky / sunlit level above the sky, per feature (0 = night side,
    1 = fully lit). gray_small and geo_small are the small copy and its geometry; xy and radii in its px."""
    g = cv2.GaussianBlur(gray_small, (0, 0), 1.0)
    r = sky_radius(g.shape, geo_small)
    sky = sky_level(g, r)
    on = g[r < 0.95]                     # the sunlit level from the disk, not from sky noise around a small Moon
    ref = on if on.size > 100 else g.ravel()
    upper = ref[ref > np.percentile(ref, 50)]
    lit = max(np.percentile(upper if upper.size else ref, 90) - sky, 1e-6)
    out = np.zeros(len(feats_xy))
    h, w = g.shape
    for i, ((x, y), r) in enumerate(zip(feats_xy, radii_px)):
        X, Y, rr = int(round(x)), int(round(y)), max(1, int(round(r)))
        if 0 <= X < w and 0 <= Y < h:
            out[i] = max(0.0, g[max(0, Y - rr):Y + rr + 1, max(0, X - rr):X + rr + 1].max() - sky) / lit
    return out


def light_levels(raw, geo, feats, xy):
    """lit_level for every feature (xy in image px), measured on a 1024 px copy of the whole image."""
    small, (sx, sy) = resize(raw if raw.ndim == 2 else raw[..., :3], 1024.0 / max(raw.shape[:2]))
    if small.ndim == 3:            # grey after shrinking: no full-size grey copy (≈ 0.8 GB for a 14792 px mosaic)
        small = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    xy = (np.asarray(xy, float).reshape(-1, 2) + 0.5) * [sx, sy] - 0.5
    s = math.sqrt(sx * sy)
    radii = [s * (max(4.0, f['diam'] / R_MOON * geo.radius_px / 2) if f['cls'] in ('crater', 'lettered', 'apollo')
                  else 25.0 / geo.km_per_px) for f in feats]          # areas / ranges: only near the label itself
    return lit_level(small.astype(np.float32), geo.resized(sx, sy), xy, radii)


def clean_hex(c):
    """'#rrggbb' (lower case), or None for anything else. Every colour the viewer saves (a layer's, a name's, a
    drawing's) passes through here: the sidecar is shared, and the page puts a saved colour into a swatch's style,
    so nothing but a plain hex colour may come back out of it."""
    return c.lower() if isinstance(c, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', c) else None


def hex_rgba(c, alpha=255):
    c = (clean_hex(c if not isinstance(c, str) or c.startswith('#') else '#' + c) or '#ffffff')[1:]
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) + (alpha,)


def view_mapper(view):
    x0, y0, scale, W, H = view
    kx, ky = (scale, scale) if np.isscalar(scale) else scale
    return (lambda x, y: ((np.asarray(x, float) - x0 + 0.5) * kx - 0.5, (np.asarray(y, float) - y0 + 0.5) * ky - 0.5)), \
        math.sqrt(kx * ky)


def layout(feats, geo, view, fonts, min_px=24, font_scale=1.0, rims=True, lettered=True, landing=True,
           night='hide', light=None, keep_on_disk=True, layers=LAYERS, hidden=(), overrides=None, reserved=(),
           colours=None, crowded=None):
    """Place labels for one output view. view = (x0, y0, scale, w, h), scale a number or (sx, sy): the
    source crop at x0, y0 resized by cv2 to w x h, so output px = (src - x0 + 0.5) * scale - 0.5.
    hidden: feature names not to label. overrides: name -> {dx, dy (source px, from the automatic spot), colour
    ('#rrggbb'), size (factor)} from the viewer's editor; a moved label stays where it was put. reserved: output
    boxes (x0, y0, x1, y1) no automatic label may cover (the user's own texts, the info block). colours: layer ->
    '#rrggbb', the colour of every name in that layer (issue #4); a name's own colour in overrides still wins.
    crowded: a list that gets the name of every feature inside the view that is large enough for a name but found no
    free place for it (largest first within its kind), so the export can say so.
    Returns a list of label dicts in output px, drawn in order."""
    x0, y0, scale, W, H = view
    to_out, scale = view_mapper(view)
    overrides = overrides if isinstance(overrides, dict) else {}         # the sidecar is shared: types are checked
    hidden = {n for n in hidden if isinstance(n, str)} if isinstance(hidden, (list, tuple, set)) else set()
    if light is not None:
        # a stale cache, or any other caller supplying an array for a different feature list, must not be
        # indexed below: treat anything that is not exactly one finite value per feats as unknown, the same as
        # light=None already means (bugs-overview BUG-07)
        try:
            light = np.asarray(light, float)
        except (TypeError, ValueError):
            light = None
        else:
            if light.ndim != 1 or len(light) != len(feats) or not np.all(np.isfinite(light)):
                light = None

    C = STYLE['colours']
    colours = clean_colours(colours)
    R = geo.radius_px * scale
    cx, cy = to_out(geo.t[0], geo.t[1])
    cell = 4                                             # as the viewer's layout (viewer.js layout()): same grid, same room
    occ = np.zeros((H // cell + 2, W // cell + 2), bool)
    for bx0, by0, bx1, by1 in reserved:
        occ[max(0, int(by0 // cell)):max(0, int(by1 // cell) + 1), max(0, int(bx0 // cell)):max(0, int(bx1 // cell) + 1)] = True
    rank = {'area': 0, 'crater': 1, 'relief': 2, 'landing': 3, 'site': 2, 'lettered': 4, 'apollo': 5}
    order = sorted(range(len(feats)), key=lambda i: (rank.get(feats[i]['cls'], 4), -feats[i]['diam']))
    # a name made larger in the viewer goes first and is never dropped, as there (viewer.js layout(), issue #1)
    grown = {n for n, v in overrides.items() if (clean_label_override(v) or {}).get('size', 1) > 1}
    if grown:
        order.sort(key=lambda i: feats[i]['name'] not in grown)
    out = []
    for i in order:
        f = feats[i]
        cls = f['cls']
        if (cls == 'lettered' and not lettered) or (cls == 'landing' and not landing) or LAYER_OF.get(cls, 'relief') not in layers:
            continue
        if f['z'] < 0.1 or f['name'] in hidden:
            continue
        ov = clean_label_override(overrides.get(f['name'])) or {}
        X, Y = to_out(f['x'], f['y'])
        if not (-200 <= X < W + 200 and -200 <= Y < H + 200):
            continue
        Dpx = f['diam'] / R_MOON * R
        alpha = 1.0
        if light is not None and night != 'show' and light[i] < 0.12:
            if night == 'hide':
                continue
            alpha = NIGHT_DIM
        k = math.log2(max(Dpx, 1e-3) / min_px + 1)
        track, italic, txt = 0.0, False, f['name']
        own = ov.get('text')                             # the user's own text for this name, as they typed it
        if cls == 'area':
            if Dpx < min_px * 0.3:
                continue
            size, wt, col, track, txt = np.clip(Dpx * 0.05, 15, 34), 300, C['area'], 0.22, txt.upper()
        elif cls == 'crater':
            if Dpx < min_px:
                continue
            size, wt, col = np.clip(12 + 3.5 * k, 13, 26), 560, C['crater']
        elif cls in ('lettered', 'apollo'):
            if Dpx < min_px:
                continue
            size, wt, col = np.clip(10 + 2.0 * k, 11, 16), 420, C['lettered']
        elif cls == 'landing':
            if geo.km_per_px / scale > 3.0:              # only once zoomed in enough to be meaningful
                continue
            size, wt, col = 13, 520, C['landing']
        else:                                            # relief, statio
            if Dpx < min_px * 1.5:
                continue
            size, wt, col, italic, track = np.clip(11 + 2.5 * k, 12, 20), 430, C['relief'], True, 0.02
        if own:
            txt = own
        size0 = size                                     # before the user's own factor
        size = max(8, int(round(size * font_scale * float(ov.get('size') or 1))))
        if LAYER_OF.get(cls, 'relief') in colours:
            col = hex_rgba(colours[LAYER_OF.get(cls, 'relief')], col[3])
        if ov.get('colour'):
            col = hex_rgba(ov['colour'], col[3])
        font = fonts.get(wt, size, italic)
        tw, th = _text_size(font, txt, track)
        poly = None
        if cls in ('crater', 'lettered', 'apollo'):
            pts, _ = rim_polygon(geo, f['lat'], f['lon'], f['diam'], 40)
            poly = np.stack(to_out(pts[:, 0], pts[:, 1]), 1)
            l, t, r, b = poly[:, 0].min(), poly[:, 1].min(), poly[:, 0].max(), poly[:, 1].max()

            def rim_spots(tw, th):
                """Below, above, right and left of the rim; then the four diagonals, the name's near corner at the rim;
                then, last, a line further out (viewer.js layout(): the same places). With the first four alone a
                crater between two mare names (Copernicus, Langrenus) found them all taken and went unnamed."""
                g = 4 * font_scale
                qx, qy = 0.71 * (r - l) / 2 + g + tw / 2, 0.71 * (b - t) / 2 + g + th / 2
                g2 = 1.4 * th
                return [(X, b + g + th / 2), (X, t - g - th / 2), (r + g + tw / 2, Y), (l - g - tw / 2, Y),
                        (X + qx, Y + qy), (X - qx, Y + qy), (X + qx, Y - qy), (X - qx, Y - qy),
                        (X, b + g + g2 + th / 2), (X, t - g - g2 - th / 2), (X + qx, Y + qy + g2), (X - qx, Y + qy + g2),
                        (X + qx, Y - qy - g2), (X - qx, Y - qy - g2)]
            spots = rim_spots(tw, th)
            if float(ov.get('size') or 1) < 1:
                # a name made smaller: also where it stood at its own size. A smaller name there lies inside the room
                # the larger one had, so making a name Small can never be what loses it (issue #1)
                size0 = max(8, int(round(size0 * font_scale)))
                spots += rim_spots(*_text_size(fonts.get(wt, size0, italic), txt, track))
        elif cls == 'landing':
            g = 7 * font_scale
            spots = [(X + g + tw / 2, Y), (X - g - tw / 2, Y), (X, Y + g + th / 2), (X, Y - g - th / 2)]
        else:
            spots = [(X, Y)]
        moved = 'dx' in ov and 'dy' in ov
        if moved:                                        # the user's placement: first spot + their offset, no search
            spots = [(spots[0][0] + float(ov['dx']) * scale, spots[0][1] + float(ov['dy']) * scale)]
        force, n = not moved and f['name'] in grown, len(spots)
        if force:                                        # each spot again, last, without the checks
            spots = spots + spots
        for j, (sx, sy) in enumerate(spots):
            px, py = 3 + size * 0.12, 2 + size * 0.3        # descenders and the soft shade belong to the name (as in the viewer)
            if j >= n:                                   # forced: its place in the frame, the name inside it
                if not (0 <= sx <= W and 0 <= sy <= H):
                    continue
                sx = min(max(sx, tw / 2 + px + cell), max(tw / 2 + px + cell, W - tw / 2 - px - 2 * cell))
                sy = min(max(sy, th / 2 + py + cell), max(th / 2 + py + cell, H - th / 2 - py - 2 * cell))
            bx0, by0, bx1, by1 = sx - tw / 2 - px, sy - th / 2 - py, sx + tw / 2 + px, sy + th / 2 + py
            free = moved or j >= n
            if not free and keep_on_disk and max(math.hypot(px - cx, py - cy) for px in (bx0, bx1) for py in (by0, by1)) > R * 0.995:
                continue
            a0, b0, a1, b1 = int(bx0 // cell), int(by0 // cell), int(bx1 // cell) + 1, int(by1 // cell) + 1
            if a0 < 0 or b0 < 0 or a1 >= occ.shape[1] or b1 >= occ.shape[0]:
                continue
            if not free and occ[b0:b1, a0:a1].any():
                continue
            occ[b0:b1, a0:a1] = True
            lab = dict(text=txt, weight=wt, size=size, italic=italic, track=track, x=sx, y=sy, w=tw, h=th,
                       colour=col[:3] + (int(col[3] * alpha),), feature=i)
            if poly is not None and rims and Dpx >= 8:
                lab['rim'] = poly
            if cls == 'landing':
                lab['marker'] = (X, Y, 3.2 * font_scale)
            if moved:                                    # a moved name keeps a line to its feature, as in the viewer
                ex, ey = min(max(X, sx - tw / 2), sx + tw / 2), min(max(Y, sy - th / 2), sy + th / 2)
                if math.hypot(ex - X, ey - Y) >= 6 * font_scale:
                    lab['leader'] = ((X, Y), (ex, ey))
            out.append(lab)
            break
        else:
            if crowded is not None and 0 <= X < W and 0 <= Y < H:
                crowded.append(f['name'])
    return out


# ---------------------------------------------------------------- drawing
def _draw_text(d, lab, font, ox, oy, fill):
    x = lab['x'] - lab['w'] / 2 - ox
    y = lab['y'] + lab['h'] / 2 - oy
    if not lab['track']:
        d.text((x, y), lab['text'], font=font, fill=fill, anchor='ls')
        return
    for c in lab['text']:
        d.text((x, y), c, font=font, fill=fill, anchor='ls')
        x += font.getlength(c) + lab['track'] * font.size


def _dashed(pts, on, off):
    """Split a polyline into dash pieces of `on` px with `off` px gaps."""
    out, cur, pos, drawing = [], [pts[0]], 0.0, True
    for a, b in zip(pts[:-1], pts[1:]):
        seg = float(np.hypot(*(b - a)))
        t = 0.0
        while seg - t > 1e-9:
            left = (on if drawing else off) - pos
            step = min(left, seg - t)
            t += step
            pos += step
            p = a + (b - a) * (t / seg)
            if drawing:
                cur.append(p)
            if pos >= (on if drawing else off) - 1e-9:
                if drawing and len(cur) > 1:
                    out.append(np.array(cur))
                drawing, pos, cur = not drawing, 0.0, [p]
    if drawing and len(cur) > 1:
        out.append(np.array(cur))
    return out


def draw(out_img, labels, fonts, font_scale=1.0, tile=2048, white=None, lines=()):
    """Composite labels into out_img (H x W x 3, uint8 or uint16, BGR) in place, tile by tile. lines: polylines
    drawn under the labels, dicts of pts (N x 2 output px), colour RGBA, width, closed, dash (on, off) and fill RGBA.
    A label may carry its own 'fonts' (a Fonts of another family)."""
    H, W = out_img.shape[:2]
    maxv = 65535.0 if out_img.dtype == np.uint16 else 255.0
    white = white or maxv
    sig = STYLE['shadow_sigma'] * font_scale
    m = int(math.ceil(3 * sig)) + 2
    boxes = np.array([(l['x'] - l['w'] / 2, l['y'] - l['h'] / 2, l['x'] + l['w'] / 2, l['y'] + l['h'] / 2) for l in labels]).reshape(-1, 4)
    rb = [(l['rim'][:, 0].min(), l['rim'][:, 1].min(), l['rim'][:, 0].max(), l['rim'][:, 1].max()) if 'rim' in l
          else (min(l['leader'][0][0], l['leader'][1][0]), min(l['leader'][0][1], l['leader'][1][1]),
                max(l['leader'][0][0], l['leader'][1][0]), max(l['leader'][0][1], l['leader'][1][1])) if 'leader' in l
          else None for l in labels]
    lb = [(ln['pts'][:, 0].min() - ln.get('width', 1), ln['pts'][:, 1].min() - ln.get('width', 1),
           ln['pts'][:, 0].max() + ln.get('width', 1), ln['pts'][:, 1].max() + ln.get('width', 1)) for ln in lines]
    for ty in range(0, H, tile):
        for tx in range(0, W, tile):
            th, tw = min(tile, H - ty), min(tile, W - tx)
            ox, oy = tx - m, ty - m
            lw, lh = tw + 2 * m, th + 2 * m
            hit = [j for j, l in enumerate(labels)
                   if boxes[j, 2] + 40 >= ox and boxes[j, 0] - 40 <= ox + lw and boxes[j, 3] + 40 >= oy and boxes[j, 1] - 40 <= oy + lh
                   or (rb[j] is not None and rb[j][2] >= ox and rb[j][0] <= ox + lw and rb[j][3] >= oy and rb[j][1] <= oy + lh)]
            lhit = [j for j, b in enumerate(lb) if b[2] >= ox and b[0] <= ox + lw and b[3] >= oy and b[1] <= oy + lh]
            if not hit and not lhit:
                continue
            layer = Image.new('RGBA', (lw, lh), (0, 0, 0, 0))
            shade = Image.new('L', (lw, lh), 0)
            d, ds = ImageDraw.Draw(layer), ImageDraw.Draw(shade)
            for j in lhit:
                ln = lines[j]
                p = ln['pts'] - [ox, oy]
                if ln.get('fill'):
                    d.polygon([tuple(map(float, q)) for q in p], fill=ln['fill'])
                if ln.get('colour') and ln.get('width', 1) > 0:
                    if ln.get('closed'):
                        p = np.vstack([p, p[:1]])
                    width = max(1, int(round(ln.get('width', 1))))
                    for piece in (_dashed(p, *ln['dash']) if ln.get('dash') else [p]):
                        d.line([tuple(map(float, q)) for q in piece], fill=ln['colour'], width=width, joint='curve')
            for j in hit:
                l = labels[j]
                if 'leader' in l:                        # dark edge, then dashed amber, so it reads on bright ground
                    p = np.array(l['leader'], float) - [ox, oy]
                    a8 = l['colour'][3] / 255
                    d.line([tuple(map(float, q)) for q in p], fill=(0, 0, 0, int(115 * a8)), width=max(1, int(round(3 * font_scale))))
                    for piece in _dashed(p, 4 * font_scale, 3 * font_scale):
                        d.line([tuple(map(float, q)) for q in piece], fill=STYLE['colours']['leader'][:3] + (int(STYLE['colours']['leader'][3] * a8),),
                               width=max(1, int(round(1.3 * font_scale))))
                if 'rim' in l:
                    p = [(float(a - ox), float(b - oy)) for a, b in l['rim']]
                    d.line(p + p[:1], fill=STYLE['colours']['rim'][:3] + (int(STYLE['colours']['rim'][3] * l['colour'][3] / 255),),
                           width=max(1, int(round(font_scale))))
                if 'marker' in l:
                    mx, my, r = l['marker']
                    d.ellipse((mx - r - ox, my - r - oy, mx + r - ox, my + r - oy), outline=l['colour'], width=max(1, int(round(1.4 * font_scale))))
                font = l.get('fonts', fonts).get(l['weight'], l['size'], l['italic'])
                _draw_text(ds, l, font, ox, oy, int(255 * l['colour'][3] / 255))
            for j in hit:
                l = labels[j]
                _draw_text(d, l, l.get('fonts', fonts).get(l['weight'], l['size'], l['italic']), ox, oy, l['colour'])
            sh = cv2.GaussianBlur(np.asarray(shade, np.float32) / 255.0, (0, 0), sig) * STYLE['shadow_opacity']
            la = np.asarray(layer, np.float32)
            a = la[..., 3:4] / 255.0
            col = la[..., 2::-1] / 255.0 * white                       # RGBA -> BGR, scaled to the image white
            sl = (slice(m, m + th), slice(m, m + tw))
            base = out_img[ty:ty + th, tx:tx + tw].astype(np.float32)
            base = base * (1 - sh[sl][..., None])
            base = base * (1 - a[sl]) + col[sl] * a[sl]
            out_img[ty:ty + th, tx:tx + tw] = np.clip(base, 0, maxv).astype(out_img.dtype)
    return out_img


# ---------------------------------------------------------------- overlays: grid, the user's drawings, info block
def svg_overlay(layers, W, H, fonts, font_scale=1.0):
    """The markings as an SVG of W x H output px, from what draw() would draw: layers is a list of (labels, lines)
    in drawing order. Text stays text (the font named, its width pinned with textLength so a substitute font keeps
    the layout), with the same soft shadow as a filter. Returns the document as a str."""
    from xml.sax.saxutils import escape, quoteattr

    def paint(c, kind):
        return f'{kind}="#{c[0]:02x}{c[1]:02x}{c[2]:02x}"' + (f' {kind}-opacity="{c[3] / 255:.3f}"' if len(c) > 3 and c[3] < 255 else '')

    def pts(p):
        return ' '.join(f'{float(x):.2f},{float(y):.2f}' for x, y in p)
    sig = STYLE['shadow_sigma'] * font_scale
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
           '<!-- LunarAtlas: names and markings, to lay over the photo of the same size -->',
           f'<defs><filter id="shade" x="-10%" y="-60%" width="120%" height="220%"><feGaussianBlur in="SourceAlpha" '
           f'stdDeviation="{sig:.2f}"/><feComponentTransfer><feFuncA type="linear" slope="{STYLE["shadow_opacity"]}"/>'
           '</feComponentTransfer><feMerge><feMergeNode/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>']
    rim, leader = STYLE['colours']['rim'], STYLE['colours']['leader']
    for labels, lines in layers:
        g = ['<g fill="none" stroke-linejoin="round" stroke-linecap="round">']
        for ln in lines:
            p = np.asarray(ln['pts'], float)
            if len(p) < 2 and not ln.get('fill'):
                continue
            attrs = [paint(ln['fill'], 'fill')] if ln.get('fill') else []
            if ln.get('colour') and ln.get('width', 1) > 0:
                attrs += [paint(ln['colour'], 'stroke'), f'stroke-width="{max(1.0, float(ln.get("width", 1))):.2f}"']
                if ln.get('dash'):
                    attrs.append(f'stroke-dasharray="{ln["dash"][0]:.1f} {ln["dash"][1]:.1f}"')
            tag = 'polygon' if ln.get('closed') or ln.get('fill') else 'polyline'
            g.append(f'<{tag} points="{pts(p)}" {" ".join(attrs)}/>')
        for l in labels:
            a8 = l['colour'][3] / 255 if len(l['colour']) > 3 else 1
            if 'rim' in l:
                g.append(f'<polygon points="{pts(l["rim"])}" {paint(rim[:3] + (int(rim[3] * a8),), "stroke")} '
                         f'stroke-width="{max(1.0, font_scale):.2f}"/>')
            if 'leader' in l:
                p = pts(l['leader'])
                g.append(f'<polyline points="{p}" stroke="#000" stroke-opacity="{0.45 * a8:.3f}" stroke-width="{3 * font_scale:.2f}"/>')
                g.append(f'<polyline points="{p}" {paint(leader[:3] + (int(leader[3] * a8),), "stroke")} '
                         f'stroke-width="{1.3 * font_scale:.2f}" stroke-dasharray="{4 * font_scale:.1f} {3 * font_scale:.1f}"/>')
            if 'marker' in l:
                mx, my, r = l['marker']
                g.append(f'<circle cx="{mx:.2f}" cy="{my:.2f}" r="{r:.2f}" {paint(l["colour"], "stroke")} stroke-width="{1.4 * font_scale:.2f}"/>')
        g.append('</g><g filter="url(#shade)">')
        for l in labels:
            fam = getattr(l.get('fonts', fonts), 'family', DEFAULT_FONT)
            x, y = l['x'] - l['w'] / 2, l['y'] + l['h'] / 2
            g.append(f'<text x="{x:.2f}" y="{y:.2f}" font-family={quoteattr(fam + ", sans-serif")} font-size="{l["size"]}" '
                     f'font-weight="{l["weight"]}"' + (' font-style="italic"' if l.get('italic') else '')
                     + f' textLength="{l["w"]:.2f}" lengthAdjust="spacing" {paint(l["colour"], "fill")}>{escape(l["text"])}</text>')
        g.append('</g>')
        out += g
    out.append('</svg>')
    return '\n'.join(out)


def text_label(fonts, text, x, y, size, colour, weight=500, italic=False, track=0.0, anchor='centre'):
    """A free text in output px, drawn like the names (soft shadow, no outline). anchor 'left' puts x at its start."""
    font = fonts.get(weight, size, italic)
    tw, th = _text_size(font, text, track)
    cx = x + tw / 2 if anchor == 'left' else x
    return dict(text=text, weight=weight, size=size, italic=italic, track=track, x=cx, y=y, w=tw, h=th,
                colour=colour, fonts=fonts)


def box_of(lab, pad=4):
    return (lab['x'] - lab['w'] / 2 - pad, lab['y'] - lab['h'] / 2 - pad, lab['x'] + lab['w'] / 2 + pad, lab['y'] + lab['h'] / 2 + pad)


def grid_overlay(geo, view, fonts, font_scale=1.0, step=10):
    """Lat/lon lines every `step` degrees on the visible hemisphere. Parallels are labelled where they cross the
    central meridian, meridians where they cross the equator (near the limb the lines converge and labels would pile
    up). Returns (lines, labels)."""
    to_out, _ = view_mapper(view)
    W, H = view[3], view[4]
    lines, labels = [], []
    col = STYLE['grid']
    size = max(8, int(round(11 * font_scale)))
    m = 30 * font_scale

    def visible_runs(lat, lon):
        x, y, z = geo.to_image(lat, lon)
        X, Y = to_out(x, y)
        vis = z > 0.02
        for r in np.split(np.arange(len(z)), np.nonzero(np.diff(vis.astype(int)))[0] + 1):
            if len(r) > 1 and vis[r[0]]:
                pts = np.stack([X[r], Y[r]], 1)
                if ((pts[:, 0] > -50) & (pts[:, 0] < W + 50) & (pts[:, 1] > -50) & (pts[:, 1] < H + 50)).any():
                    lines.append(dict(pts=pts, colour=col, width=max(1.0, font_scale)))

    def label_at(lat, lon, txt):
        x, y, z = geo.to_image(np.array([lat], float), np.array([lon], float))
        if z[0] < 0.25:                                     # too foreshortened to read next to the limb
            return
        X, Y = to_out(x, y)
        X, Y = float(X[0]), float(Y[0])
        if m < X < W - m and m < Y < H - m:
            labels.append(text_label(fonts, txt, X + 4 * font_scale, Y - 8 * font_scale, size, STYLE['grid_label'], anchor='left'))
    t = np.arange(-180, 180.01, 0.5)
    lon_c = float(np.clip(round(geo.lon0 / step) * step, -80, 80)) if abs(geo.lon0) < 90 else 0.0
    for lat in range(-90 + step, 90, step):
        visible_runs(np.full_like(t, lat), t)
        label_at(lat, lon_c, '0°' if lat == 0 else f"{abs(lat)}° {'N' if lat > 0 else 'S'}")
    t = np.arange(-89.5, 89.51, 0.5)
    for lon in range(-180, 180, step):
        visible_runs(t, np.full_like(t, lon))
        if lon != lon_c:
            label_at(0.0, lon, f'{abs(lon)}°' if lon in (0, -180) else f"{abs(lon)}° {'E' if lon > 0 else 'W'}")
    return lines, labels


def _unit(lat, lon):
    la, lo = np.radians(lat), np.radians(lon)
    return np.array([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)])


def geodesic_px(geo, a, b, n=64):
    """Image px along the great circle between image points a and b (both on the disk), and its length in km."""
    la, lo, ok1 = geo.to_latlon(a[0], a[1])
    lb, lob, ok2 = geo.to_latlon(b[0], b[1])
    if not (ok1 and ok2):
        return None, None
    p, q = _unit(la, lo), _unit(lb, lob)
    om = math.acos(max(-1.0, min(1.0, float(p @ q))))
    km = om * R_MOON
    if om < 1e-9:
        return np.array([a, b], float), 0.0
    t = np.linspace(0, 1, n)[:, None]
    r = (np.sin((1 - t) * om) * p + np.sin(t * om) * q) / math.sin(om)
    x, y, _ = geo.to_image(np.degrees(np.arcsin(r[:, 2])), np.degrees(np.arctan2(r[:, 1], r[:, 0])))
    return np.stack([x, y], 1), km


def fmt_km(km):
    return f'{km:.0f} km' if km >= 100 else f'{km:.1f} km' if km >= 10 else f'{km:.2f} km'


def fmt_num(v):
    """A length or an area without its unit, as fmt_km rounds it; thousands apart with a space (viewer.js fmtNum)."""
    return f'{v:,.0f}'.replace(',', ' ') if v >= 100 else f'{v:.1f}' if v >= 10 else f'{v:.2f}'


def subsolar_unit(image):
    """Unit vector of the subsolar point at the photo's capture time, or None without a time."""
    from atlas_ephem import capture_time as taken_at, ephemeris
    t = taken_at(image)
    if t is None:
        return None
    e = ephemeris(t)
    return _unit(e['sub_sun_lat'], e['sub_sun_lon'])


def shadow_height(geo, a, b, sun):
    """The height that casts a shadow from image point a to b (either way round: the end nearer the Sun is the top),
    from the shadow's length L along the surface and the Sun's elevation e at the top, at the capture time:
    h = L tan e - L^2 / 2R, the second term for the surface curving away under a long shadow. Returns (metres, L km,
    e degrees), or None: no Sun, an end off the disk, or the top not sunlit."""
    if sun is None or geo is None:
        return None
    u = _units(geo, np.array([a, b], float))
    if u is None:
        return None
    sun = np.asarray(sun, float)
    top, tip = (u[0], u[1]) if float(u[0] @ sun) >= float(u[1] @ sun) else (u[1], u[0])
    e = math.asin(max(-1.0, min(1.0, float(top @ sun))))
    if e <= 0:
        return None
    L = math.acos(max(-1.0, min(1.0, float(top @ tip)))) * R_MOON
    return max(0.0, (L * math.tan(e) - L * L / (2 * R_MOON)) * 1000), L, math.degrees(e)


def fmt_height(m):
    """'1 850 m', to the nearest 10 m (viewer.js fmtHeight): a shadow measurement is good to tens of metres at best."""
    return f'{round(m / 10) * 10 if m >= 100 else round(m):,}'.replace(',', ' ') + ' m'


SIZED = ('circle', 'ellipse', 'rect', 'outline')        # the drawings that have a size in km (viewer.js sizeText)


def _trace(s):
    """A drawing's outline as dense image points (as drawn: straight in the image), and whether it is closed."""
    k = s['kind']
    if k == 'circle':
        t = np.linspace(0, 2 * math.pi, 96, endpoint=False)
        return np.stack([s['cx'] + s['r'] * np.cos(t), s['cy'] + s['r'] * np.sin(t)], 1), True
    if k == 'ellipse':
        t = np.linspace(0, 2 * math.pi, 96, endpoint=False)
        cx, cy, rx, ry = (s['x0'] + s['x1']) / 2, (s['y0'] + s['y1']) / 2, abs(s['x1'] - s['x0']) / 2, abs(s['y1'] - s['y0']) / 2
        return np.stack([cx + rx * np.cos(t), cy + ry * np.sin(t)], 1), True
    corners = ([[s['x0'], s['y0']], [s['x1'], s['y0']], [s['x1'], s['y1']], [s['x0'], s['y1']]] if k == 'rect'
               else [list(p) for p in s['pts']])
    closed = k == 'rect' or bool(s.get('closed'))
    ring = corners + corners[:1] if closed else corners
    out = []
    for a, b in zip(ring[:-1], ring[1:]):                # each straight edge in steps of a few px, at most 64
        n = int(min(64, max(1, math.hypot(b[0] - a[0], b[1] - a[1]) / 4)))
        out += [[a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n] for i in range(n)]
    if not closed:
        out.append(ring[-1])
    return np.array(out, float), closed


def _units(geo, pts):
    """Unit vectors of image points, or None when any of them is off the disk."""
    lat, lon, ok = geo.to_latlon(pts[:, 0], pts[:, 1])
    if not np.all(ok):
        return None
    return _unit(np.atleast_1d(lat), np.atleast_1d(lon)).T


def _sphere_area(u):
    """Area (km²) of the spherical polygon through unit vectors u: the fan of triangles from its first corner
    (Van Oosterom & Strackee), with signs, so a concave outline is measured right."""
    a, total = u[0], 0.0
    for b, c in zip(u[1:-1], u[2:]):
        num = float(a @ np.cross(b, c))
        den = 1.0 + float(a @ b) + float(b @ c) + float(c @ a)
        total += 2 * math.atan2(num, den)
    return abs(total) * R_MOON ** 2


def shape_size(s, geo):
    """What a drawing measures on the Moon, as a short text: a circle's diameter, an ellipse's or a rectangle's width
    and height, an outline's length; with the area inside when it is closed. Measured along the surface, from the
    drawing as it is drawn. None for a drawing without a size, or one partly off the disk."""
    if geo is None or s.get('kind') not in SIZED:
        return None
    pts, closed = _trace(s)
    u = _units(geo, pts)
    if u is None or len(u) < 2:
        return None
    gc = lambda p, q: math.acos(max(-1.0, min(1.0, float(p @ q)))) * R_MOON           # noqa: E731
    area = f' · {fmt_num(_sphere_area(u))} km²' if closed and len(u) >= 3 else ''
    k = s['kind']
    if k == 'circle':
        c = _units(geo, np.array([[s['cx'], s['cy']]]))
        if c is None:
            return None
        return f'{fmt_num(2 * float(np.mean([gc(c[0], q) for q in u])))} km across' + area
    if k in ('ellipse', 'rect'):
        cx, cy = (s['x0'] + s['x1']) / 2, (s['y0'] + s['y1']) / 2
        e = _units(geo, np.array([[s['x0'], cy], [s['x1'], cy], [cx, s['y0']], [cx, s['y1']]], float))
        if e is None:
            return None
        return f'{fmt_num(gc(e[0], e[1]))} × {fmt_num(gc(e[2], e[3]))} km' + area
    ring = np.vstack([u, u[:1]]) if closed else u
    length = sum(gc(p, q) for p, q in zip(ring[:-1], ring[1:]))
    return f'{fmt_num(length)} km {"around" if closed else "long"}' + area


SHAPE_GEOMETRY = dict(circle=('cx', 'cy', 'r'), ellipse=('x0', 'y0', 'x1', 'y1'), rect=('x0', 'y0', 'x1', 'y1'),
                      arrow=('x0', 'y0', 'x1', 'y1'), text=('x', 'y'), pin=('x', 'y'), outline=(), measure=())
PIN_R = 6                                         # a pin: a ring of this radius (px, times its size) and a dot (as the viewer)


def _num(v):
    """A finite JSON number, else None (bools are not numbers here). A JSON integer with hundreds of digits is
    still a valid int, but float() of it raises OverflowError rather than returning inf: caught here so a hostile
    or damaged sidecar drops the one bad shape instead of crashing the export or the /edits request that reads it."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    try:
        v = float(v)
    except OverflowError:
        return None
    return v if math.isfinite(v) else None


def _point(p):
    """{x, y} -> dict, or None."""
    if not isinstance(p, dict):
        return None
    x, y = _num(p.get('x')), _num(p.get('y'))
    return None if x is None or y is None else dict(x=x, y=y)


def clean_shape(s):
    """One of the viewer's drawings with only the fields it and the export know, correctly typed, or None when it
    cannot be drawn (unknown kind, missing or non-finite geometry). Used when saving and again when exporting."""
    if not isinstance(s, dict) or s.get('kind') not in SHAPE_GEOMETRY:
        return None
    kind = s['kind']
    out = dict(kind=kind)
    for k in SHAPE_GEOMETRY[kind]:
        out[k] = _num(s.get(k))
        if out[k] is None:
            return None
    if kind == 'circle' and out['r'] < 0:
        return None
    if kind == 'outline':
        pts = s.get('pts')
        if not isinstance(pts, list) or len(pts) < 2:
            return None
        clean = []
        for p in pts[:10000]:
            if not isinstance(p, list) or len(p) != 2 or None in (xy := [_num(v) for v in p]):
                return None
            clean.append(xy)
        out['pts'] = clean
        if s.get('closed'):
            out['closed'] = True
    if kind == 'measure':
        out['a'], out['b'] = _point(s.get('a')), _point(s.get('b'))
        if out['a'] is None or out['b'] is None:
            return None
    if colour := clean_hex(s.get('colour')):
        out['colour'] = colour
    if (size := _num(s.get('size'))) is not None:
        out['size'] = min(3.0, max(0.5, size))
    if isinstance(s.get('label'), str):
        out['label'] = s['label'][:500]
    if isinstance(s.get('font'), str) and s['font']:
        out['font'] = s['font'][:100]
    if s.get('dash'):
        out['dash'] = True
    if s.get('fill') and kind in FILLABLE:
        out['fill'] = True
    if s.get('showSize') and kind in SIZED:
        out['showSize'] = True
    if s.get('shadow') and kind == 'measure':
        out['shadow'] = True
    if (op := _num(s.get('opacity'))) is not None and op < 1:
        out['opacity'] = max(0.1, op)
    return out


FILLABLE = ('circle', 'ellipse', 'rect', 'outline')     # an outline only when closed
FILL_ALPHA = 0.25                                       # a filled shape: its colour at a quarter, under the line (as the viewer)
MAX_SHAPES, MAX_POINTS = 5000, 200_000          # drawings, and the points of all the outlines together


def clean_shapes(shapes):
    """The drawable ones of a sidecar's drawings, at most MAX_SHAPES with MAX_POINTS outline points between them: a
    sidecar received from someone else must not be able to stall the viewer or the export."""
    out, points = [], 0
    for c in map(clean_shape, shapes if isinstance(shapes, list) else []):
        if c is None:
            continue
        points += len(c.get('pts', ()))
        if len(out) >= MAX_SHAPES or points > MAX_POINTS:
            break
        out.append(c)
    return out


def label_anchor(f, geo, fonts, min_px=24, font_scale=1.0, layers=LAYERS, rims=True):
    """The automatic label spot for f alone, in native (unscaled, uncropped) image px: the "home" position a
    moved label's stored {dx, dy} offset is relative to. layout() computes this same first candidate spot
    internally for every unmoved label; this asks for it on demand, for one feature, so a moved label's absolute
    on-screen position can be resolved under a different geometry (bugs-overview BUG-10) -- `keep_on_disk=False`
    and `night='show'` so the feature's own home spot is never withheld by edge/night culling that has nothing
    to do with where the automatic anchor actually is. None if layout() still finds no spot for it at all (its
    class/size/the given settings would never label it, moved or not)."""
    view = (0, 0, 1.0, 20000, 20000)        # identity to_out (output px are native source px); bigger than any
                                             # real capture, but bounded -- layout()'s occlusion grid is this/cell
    labs = layout([f], geo, view, fonts, min_px=min_px, font_scale=font_scale, rims=rims, layers=layers,
                 night='show', keep_on_disk=False, hidden=(), overrides=None, reserved=())
    return (labs[0]['x'], labs[0]['y']) if labs else None


def transform_edits(edits, M, b, anchors=None, card_size=None):
    """The viewer's edits for an image that was turned by new = M @ old + b (M a rotation, maybe with a mirror): the
    drawings, and the moved names' offsets. An ellipse or a rectangle is an outline of its own after a turn that is not a
    right angle, so those become closed outlines.

    anchors: optional (old_home, new_home) lookup by feature name -- each a (x, y) native-px pair from
    label_anchor(), under the geometry before and after the turn, with the SAME fonts/min_px/font_scale/layers/
    rims the actual export uses. A moved label is stored as home + offset; rotating the offset alone (as this
    function used to, unconditionally) is wrong whenever the automatic home itself moves somewhere other than a
    pure rotation of its old position -- which it generally does, since it depends on the feature's new on-image
    position, not just the old anchor's own rotation (bugs-overview BUG-10). With anchors, the absolute point
    (old home + old offset) is transformed as a point, then re-expressed relative to the new home. Without
    anchors (no geo/font context available, e.g. an old caller or a feature anchors could not place), the
    offset alone is still rotated, as before -- the established legacy behaviour for data from before this.

    Knowledge cards: an On photo card's pointer turns with the picture and the card stays upright. card_size(card) ->
    (w, h), its size in source px at this export's scale: then the card's centre turns, so it keeps its place beside
    what it points at; without it, the anchor (its top-left corner) turns."""
    M, b = np.asarray(M, float), np.asarray(b, float)
    P = lambda x, y: [float(v) for v in M @ [x, y] + b]                        # noqa: E731
    out = dict(edits)
    shapes = []
    for s in clean_shapes(edits.get('shapes')):
        s = dict(s)
        k = s['kind']
        if k == 'circle':
            s['cx'], s['cy'] = P(s['cx'], s['cy'])
        elif k in ('ellipse', 'rect'):
            if k == 'ellipse':
                t = np.linspace(0, 2 * math.pi, 96, endpoint=False)
                cx, cy, rx, ry = (s['x0'] + s['x1']) / 2, (s['y0'] + s['y1']) / 2, abs(s['x1'] - s['x0']) / 2, abs(s['y1'] - s['y0']) / 2
                pts = [P(cx + rx * math.cos(a), cy + ry * math.sin(a)) for a in t]
            else:
                pts = [P(x, y) for x, y in ((s['x0'], s['y0']), (s['x1'], s['y0']), (s['x1'], s['y1']), (s['x0'], s['y1']))]
            s = {key: v for key, v in s.items() if key not in ('x0', 'y0', 'x1', 'y1')}
            s.update(kind='outline', pts=pts, closed=True)
        elif k == 'arrow':
            s['x0'], s['y0'] = P(s['x0'], s['y0'])
            s['x1'], s['y1'] = P(s['x1'], s['y1'])
        elif k in ('text', 'pin'):
            s['x'], s['y'] = P(s['x'], s['y'])
        elif k == 'outline':
            s['pts'] = [P(x, y) for x, y in s['pts']]
        elif k == 'measure':
            for e in ('a', 'b'):
                s[e] = dict(zip('xy', P(s[e]['x'], s[e]['y'])))
        shapes.append(s)
    out['shapes'] = shapes
    labels = edits.get('labels')
    if isinstance(labels, dict):
        moved = {}
        for name, v in labels.items():
            v = clean_label_override(v)
            if v and 'dx' in v:
                pair = anchors.get(name) if anchors else None
                if pair and pair[0] is not None and pair[1] is not None:
                    home_old, home_new = pair
                    old_point = (home_old[0] + v['dx'], home_old[1] + v['dy'])
                    new_point = M @ old_point + b
                    v['dx'], v['dy'] = float(new_point[0] - home_new[0]), float(new_point[1] - home_new[1])
                else:
                    v['dx'], v['dy'] = (float(t) for t in M @ [v['dx'], v['dy']])
            if v:
                moved[name] = v
        out['labels'] = moved
    if 'knowledge_cards' in edits:
        cards, layout = clean_knowledge_cards(edits.get('knowledge_cards'), edits.get('knowledge_layout'))
        for c in cards:
            if c['placement'] != 'photo':
                continue
            w, h = card_size(c) if card_size else (0.0, 0.0)
            cx, cy = P(c['x'] + w / 2, c['y'] + h / 2)
            c['x'], c['y'] = cx - w / 2, cy - h / 2
            if 'pointer' in c:
                c['pointer'] = dict(zip('xy', P(c['pointer']['x'], c['pointer']['y'])))
        out['knowledge_cards'], out['knowledge_layout'] = cards, layout
    return out


def clean_colours(v):
    """A layer -> '#rrggbb' map (the viewer's style.colours, or LUNARATLAS_COLOURS), correctly typed: anything
    else in a shared sidecar is dropped."""
    if not isinstance(v, dict):
        return {}
    return {k: c for k, given in v.items() if k in LAYERS and (c := clean_hex(given))}


def clean_title(v):
    """The export's title from the viewer (edits.title) or --title: one line, at most LABEL_TEXT_MAX characters, or None."""
    return (' '.join(v.split())[:LABEL_TEXT_MAX] or None) if isinstance(v, str) else None


LABEL_TEXT_MAX = 120                            # a name's own text: one line, as long as a long caption


def clean_label_override(v):
    """A name's placement / style override from the viewer ({dx, dy, colour, size, text}), correctly typed, or None.
    text: what the label says instead of the gazetteer name (one line, at most LABEL_TEXT_MAX characters)."""
    if not isinstance(v, dict):
        return None
    out = {}
    dx, dy = _num(v.get('dx')), _num(v.get('dy'))
    if dx is not None and dy is not None:
        out['dx'], out['dy'] = dx, dy
    if colour := clean_hex(v.get('colour')):
        out['colour'] = colour
    if (size := _num(v.get('size'))) is not None:
        out['size'] = min(3.0, max(0.5, size))
    if isinstance(v.get('text'), str) and (text := ' '.join(v['text'].split())[:LABEL_TEXT_MAX]):
        out['text'] = text
    return out or None


# ---------------------------------------------------------------- knowledge cards (edits.knowledge_cards)
# A fact card carries a frozen copy of what it says and of its sources, so the export never needs the knowledge
# bundle (atlas_knowledge is the viewer server's alone). The reference patterns are atlas_knowledge's, copied here
# for that reason; tests/test_knowledge.py checks that the two agree.
MAX_CARDS = 40
CARD_ID = re.compile(r'kc-[0-9a-z]{6,32}')
CARD_CLAIM = re.compile(r'c([1-9][0-9]{0,8})-(?:ov|geo|his|dyk)-[1-9][0-9]{0,5}')
CARD_FACT = re.compile(r'iau:([1-9][0-9]{0,8}):([a-z_]{1,40})')
CARD_FACT_FIELDS = ('name', 'feature_type', 'latitude_deg', 'longitude_deg_east', 'diameter_km', 'naming_origin',
                    'approval_status', 'approved_on', 'date_precision')
CARD_BUNDLE = re.compile(r'[0-9A-Za-z._-]{1,64}')
CARD_DATE = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}')
CARD_LIMITS = dict(text=1000, feature=120, label=60, title=300, publisher=200, url=2048, sources=6)
CARD_SOURCE_ID = re.compile(r'[a-z0-9][a-z0-9_.-]{0,63}')    # a source's key in the bundle (atlas_knowledge.SOURCE_ID)
Span = namedtuple('Span', 'least most default')
CARD_WIDTH, CARD_SIZE = Span(120.0, 800.0, 280.0), Span(8.0, 36.0, 13.0)    # output px at font scale 1
CARD_COORD = 1e7                                 # an anchor or pointer further than this from the photo is damage
CARD_STYLES, CARD_PLACEMENTS = ('dark', 'light'), ('photo', 'next')
_CONTROL = re.compile(r'[\x00-\x1f\x7f-\x9f  ]')


def card_ref(ref):
    """('claim' | 'fact', IAU ID) for a card's reference, or None: a claim ID names its feature (c1296-geo-2), an
    official fact is IAU ID plus Gazetteer field (iau:1296:diameter_km)."""
    if not isinstance(ref, str):
        return None
    if m := CARD_CLAIM.fullmatch(ref):
        return 'claim', int(m[1])
    if (m := CARD_FACT.fullmatch(ref)) and m[2] in CARD_FACT_FIELDS:
        return 'fact', int(m[1])
    return None


def _card_text(v, limit):
    """One line of text with no control characters, or None when it is missing, empty or longer than limit. Too long
    is refused rather than cut: a cut claim would no longer be what its source supports."""
    if not isinstance(v, str):
        return None
    t = ' '.join(_CONTROL.sub(' ', v).split())
    return t if t and len(t) <= limit else None


URL_FORBIDDEN = ' "<>\\`'                       # with control characters: the one rule for the bundle's links and the cards'


def card_url(u):
    """An https address with a host and no user name, spaces, double quotes, angle brackets, backslashes, backticks or
    control characters, or None. atlas_knowledge._https applies the same rule to the bundle's own links (a test checks
    that they agree), so a source the panel shows can always be put on a card."""
    from urllib.parse import urlsplit
    if not isinstance(u, str) or len(u) > CARD_LIMITS['url'] or any(c in u for c in URL_FORBIDDEN) or _CONTROL.search(u):
        return None
    try:
        p = urlsplit(u)
        p.port                                   # noqa: B018 -- raises ValueError for a port that is not a number
    except ValueError:
        return None
    return u if p.scheme == 'https' and p.hostname and '@' not in p.netloc else None


def _card_source(s):
    if not isinstance(s, dict):
        return None
    title, url = _card_text(s.get('title'), CARD_LIMITS['title']), card_url(s.get('url'))
    if title is None or url is None:
        return None
    out = dict(title=title, url=url)
    if s.get('id') is not None:                  # a claim's source: its key in the knowledge bundle, kept with the card
        if not isinstance(s['id'], str) or not CARD_SOURCE_ID.fullmatch(s['id']):
            return None
        out['id'] = s['id']
    if s.get('publisher') is not None:           # a curated image's source has none; a claim's and a fact's have
        if (pub := _card_text(s.get('publisher'), CARD_LIMITS['publisher'])) is None:
            return None
        out['publisher'] = pub
    return out


def _clamp(v, span):
    v = _num(v)
    return span.default if v is None else min(span.most, max(span.least, v))


def clean_card(c):
    """One knowledge card with only the fields the viewer and the export know, correctly typed, or None when it is
    not a card that can be shown with its sources (a bad ID or reference, text or a source missing or too long, an
    insecure link, an in-photo card without a finite anchor)."""
    if not isinstance(c, dict) or not isinstance(c.get('id'), str) or not CARD_ID.fullmatch(c['id']):
        return None
    ref = card_ref(c.get('ref'))
    iau = c.get('iau_id')
    if ref is None or isinstance(iau, bool) or not isinstance(iau, int) or iau != ref[1]:
        return None
    out = dict(id=c['id'], iau_id=iau, ref=c['ref'])
    for k in ('feature', 'label', 'text'):
        out[k] = _card_text(c.get(k), CARD_LIMITS[k])
        if out[k] is None:
            return None
    srcs = c.get('sources')
    if not isinstance(srcs, list) or not 1 <= len(srcs) <= CARD_LIMITS['sources']:
        return None
    out['sources'] = [_card_source(s) for s in srcs]
    if None in out['sources']:
        return None
    if not isinstance(c.get('bundle'), str) or not CARD_BUNDLE.fullmatch(c['bundle']):
        return None
    out['bundle'] = c['bundle']
    if ref[0] == 'claim' and isinstance(c.get('reviewed'), str) and CARD_DATE.fullmatch(c['reviewed']):
        out['reviewed'] = c['reviewed']          # when the article the claim is from was last reviewed
    if ref[0] == 'fact':                         # the snapshot's own value, to tell later whether it still holds
        v = c.get('value')
        if isinstance(v, str):
            v = _card_text(v, CARD_LIMITS['text']) if v.strip() else ''
        elif (v := _num(v)) is None:
            return None
        if v is None:
            return None
        out['value'] = v
        if isinstance(c.get('snapshot'), str) and CARD_DATE.fullmatch(c['snapshot']):
            out['snapshot'] = c['snapshot']
    chk = c.get('checked')                       # the viewer's last check against the bundle: the export prints it
    if isinstance(chk, dict) and isinstance(chk.get('current'), bool) and isinstance(chk.get('bundle'), str) \
            and CARD_BUNDLE.fullmatch(chk['bundle']):
        out['checked'] = dict(bundle=chk['bundle'], current=chk['current'])
    out['style'] = c['style'] if c.get('style') in CARD_STYLES else CARD_STYLES[0]
    out['placement'] = c['placement'] if c.get('placement') in CARD_PLACEMENTS else 'next'
    out['size'] = _clamp(c.get('size'), CARD_SIZE)
    if out['placement'] == 'photo':
        x, y = _num(c.get('x')), _num(c.get('y'))
        if x is None or y is None or abs(x) > CARD_COORD or abs(y) > CARD_COORD:
            return None
        out.update(x=x, y=y, w=_clamp(c.get('w'), CARD_WIDTH))
        if (p := _point(c.get('pointer'))) and abs(p['x']) <= CARD_COORD and abs(p['y']) <= CARD_COORD:
            out['pointer'] = p
    return out


def clean_knowledge_cards(cards, layout=None):
    """(cards, layout): at most MAX_CARDS valid cards, each ID once, and the Next to photo order (layout.next_order)
    holding every Next to photo card exactly once -- in the order given, then any it left out, in card order."""
    out, seen = [], set()
    for c in map(clean_card, cards if isinstance(cards, list) else []):
        if c is None or c['id'] in seen:
            continue
        if len(out) >= MAX_CARDS:
            break
        seen.add(c['id'])
        out.append(c)
    nxt = [c['id'] for c in out if c['placement'] == 'next']
    given = layout.get('next_order') if isinstance(layout, dict) else None
    order = []
    for i in given if isinstance(given, list) else []:
        if isinstance(i, str) and i in nxt and i not in order:
            order.append(i)
    order += [i for i in nxt if i not in order]
    return out, dict(next_order=order)


# ---------------------------------------------------------------- knowledge cards in an export
# The same card as the viewer's editor draws (viewer.js cardLayout / drawCard): a heading (feature · label), the
# frozen text, one citation per source (publisher, "title", site), and "No longer current…" when the viewer's last
# check found it so. Lengths are in output px; a card's width and text size are times the font scale, as the names are.
CARD_PAD, CARD_HEAD, CARD_CITE, CARD_LH, CARD_GAP = 0.75, 0.8, 0.74, 1.3, 0.5     # viewer.js CARD
CARD_STALE = 'No longer current in the knowledge database'
CARD_TONES = {                                          # viewer.js TONES
    'dark': dict(bg=(12, 14, 18, 209), edge=(255, 255, 255, 56), head=(245, 167, 66, 255), text=(242, 240, 234, 255),
                 cite=(183, 191, 216, 255), stale=(255, 150, 125, 255), ptr=(245, 167, 66, 255)),
    'light': dict(bg=(250, 248, 240, 235), edge=(0, 0, 0, 64), head=(138, 75, 0, 255), text=(22, 24, 29, 255),
                  cite=(74, 79, 92, 255), stale=(179, 38, 30, 255), ptr=(245, 167, 66, 255))}
PANEL_RGB = (24, 27, 34)                                # the panel beside or below the photo
PANEL_MARGIN, PANEL_GAP = 16.0, 12.0                    # output px at font scale 1
CARD_PANELS = ('auto', 'below', 'beside')


def draws_cards(fmt, overlay=False):
    """Whether an export of this format draws the fact cards: not an SVG or a transparent overlay (this version)."""
    return fmt != 'svg' and not overlay
MAX_OUTPUT_PIXELS = 1 << 30                             # a photo with its panel larger than this is refused, not allocated
_MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')


def card_date(s):
    """'2026-11-28' -> '28 Nov 2026' (viewer.js knDate with day precision)."""
    m = re.fullmatch(r'(\d{4})-(\d{2})-(\d{2})', s) if isinstance(s, str) else None
    return f'{int(m[3])} {_MONTHS[int(m[2]) - 1]} {m[1]}' if m and 1 <= int(m[2]) <= 12 else str(s)


def card_cite(src, card):
    """One source as the card prints it: publisher, “title”, the snapshot date for an official fact, the site."""
    from urllib.parse import urlsplit
    host = (urlsplit(src['url']).hostname or '').removeprefix('www.')
    when = f", snapshot of {card_date(card['snapshot'])}" if card.get('snapshot') else ''
    return f"{src['publisher'] + ', ' if src.get('publisher') else ''}“{src['title']}”{when} · {host}"


def card_stale(card):
    """Whether the viewer's last check found this card no longer current (the export cannot ask the bundle itself)."""
    return isinstance(card.get('checked'), dict) and card['checked'].get('current') is False


def _wrap(text, font, width):
    """Lines no wider than width, broken between words; a word wider than that between characters (viewer.js wrapText)."""
    out, line = [], ''
    fits = lambda t: font.getlength(t) <= width                                       # noqa: E731
    for word in str(text).split():
        if line and fits(line + ' ' + word):
            line += ' ' + word
            continue
        if line:
            out.append(line)
        line = ''
        for ch in word:
            if line and not fits(line + ch):
                out.append(line)
                line = ''
            line += ch
    if line:
        out.append(line)
    return out


def panel_card_width(card):
    """A Next to photo card's width (output px at font scale 1): the editor's default, wider for larger text."""
    return CARD_WIDTH.default * card.get('size', CARD_SIZE.default) / CARD_SIZE.default


def card_layout(card, fonts, font_scale=1.0):
    """What a card takes, in output px: dict(W, H, pad, size, groups=[dict(lines, px, weight, italic, tone)])."""
    k = font_scale
    size = card.get('size', CARD_SIZE.default) * k
    W = (card.get('w', CARD_WIDTH.default) if card.get('placement') == 'photo' else panel_card_width(card)) * k
    pad = CARD_PAD * size
    inner = max(1.0, W - 2 * pad)
    groups = []

    def add(lines, px, weight, italic, tone):
        groups.append(dict(lines=lines, px=px, weight=weight, italic=italic, tone=tone))
    head, body, cite = (max(6, int(round(size * f))) for f in (CARD_HEAD, 1.0, CARD_CITE))
    add(_wrap(f"{card['feature']} · {card['label']}", fonts.get(620, head), inner), head, 620, False, 'head')
    add(_wrap(card['text'], fonts.get(450, body), inner), body, 450, False, 'text')
    add([ln for s in card['sources'] for ln in _wrap(card_cite(s, card), fonts.get(450, cite, True), inner)], cite, 450, True, 'cite')
    if card_stale(card):
        add(_wrap(CARD_STALE, fonts.get(600, cite), inner), cite, 600, False, 'stale')
    H = pad + sum((CARD_GAP * size if i else 0) + len(g['lines']) * g['px'] * CARD_LH for i, g in enumerate(groups)) + pad
    return dict(W=int(math.ceil(W)), H=int(math.ceil(H)), pad=pad, size=size, groups=groups)


def card_image(card, L, fonts):
    """The card alone, as a PIL RGBA image of L's size."""
    T = CARD_TONES.get(card.get('style'), CARD_TONES['dark'])
    img = Image.new('RGBA', (L['W'], L['H']), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, L['W'] - 1, L['H'] - 1], radius=max(1, int(round(4 * L['size'] / CARD_SIZE.default))),
                        fill=T['bg'], outline=T['edge'], width=1)
    y = L['pad']
    for i, g in enumerate(L['groups']):
        if i:
            y += CARD_GAP * L['size']
        font = fonts.get(g['weight'], g['px'], g['italic'])
        for line in g['lines']:
            d.text((L['pad'], y + g['px'] * 0.95), line, font=font, fill=T[g['tone']], anchor='ls')
            y += g['px'] * CARD_LH
    return img


def _composite(out_img, layer, x, y, white=None):
    """Lay a PIL RGBA layer over out_img (H x W x 3 BGR, uint8 or uint16) with its top-left at (x, y), clipped."""
    H, W = out_img.shape[:2]
    x, y = int(round(x)), int(round(y))
    lw, lh = layer.size
    xa, ya, xb, yb = max(0, x), max(0, y), min(W, x + lw), min(H, y + lh)
    if xb <= xa or yb <= ya:
        return
    maxv = 65535.0 if out_img.dtype == np.uint16 else 255.0
    la = np.asarray(layer, np.float32)[ya - y:yb - y, xa - x:xb - x]
    a = la[..., 3:4] / 255.0
    col = la[..., 2::-1] / 255.0 * (white or maxv)
    base = out_img[ya:yb, xa:xb].astype(np.float32)
    out_img[ya:yb, xa:xb] = np.clip(base * (1 - a) + col * a, 0, maxv).astype(out_img.dtype)


def draw_card(out_img, card, L, x, y, fonts, font_scale=1.0, pointer=None):
    """A fact card with its top-left at output (x, y): in the panel, or on the photo, there with its pointer to the
    output point pointer (or none)."""
    T = CARD_TONES.get(card.get('style'), CARD_TONES['dark'])
    k = font_scale
    if pointer is not None:
        bx = (x, y, x + L['W'], y + L['H'])
        px, py = pointer
        if not (bx[0] <= px <= bx[2] and bx[1] <= py <= bx[3]):
            ex, ey = min(max(px, bx[0]), bx[2]), min(max(py, bx[1]), bx[3])         # the nearest point of its edge
            m = int(math.ceil(4 * k)) + 2
            ox, oy = int(math.floor(min(ex, px))) - m, int(math.floor(min(ey, py))) - m
            lay = Image.new('RGBA', (int(math.ceil(abs(px - ex))) + 2 * m + 2, int(math.ceil(abs(py - ey))) + 2 * m + 2), (0, 0, 0, 0))
            d = ImageDraw.Draw(lay)
            seg = [(ex - ox, ey - oy), (px - ox, py - oy)]
            d.line(seg, fill=(0, 0, 0, 115), width=max(1, int(round(3 * k))))
            d.line(seg, fill=T['ptr'], width=max(1, int(round(1.4 * k))))
            r = 2.6 * k
            d.ellipse((px - ox - r, py - oy - r, px - ox + r, py - oy + r), fill=T['ptr'])
            _composite(out_img, lay, ox, oy)
    _composite(out_img, card_image(card, L, fonts), x, y)


# ---- Next to photo: a band below the photo, or a column beside it
def _band(layouts, n, width, k):
    """Below: the cards in reading order, in n columns of equal width, across at least width. (w, h, spots)."""
    m, g = PANEL_MARGIN * k, PANEL_GAP * k
    cw = max(L['W'] for L in layouts)
    spots, y = [], m
    for r in range(0, len(layouts), n):
        row = layouts[r:r + n]
        spots += [(m + i * (cw + g), y) for i in range(len(row))]
        y += max(L['H'] for L in row) + g
    return int(math.ceil(max(width, n * cw + (n - 1) * g + 2 * m))), _band_height(layouts, n, k), spots


def _band_height(layouts, n, k):
    m, g = PANEL_MARGIN * k, PANEL_GAP * k
    rows = [layouts[r:r + n] for r in range(0, len(layouts), n)]
    return int(math.ceil(2 * m + sum(max(L['H'] for L in row) for row in rows) + g * (len(rows) - 1)))


def _column(layouts, k):
    """Beside: the cards one under the other. (w, h, spots)."""
    m, g = PANEL_MARGIN * k, PANEL_GAP * k
    spots, y = [], m
    for L in layouts:
        spots.append((m, y))
        y += L['H'] + g
    return int(math.ceil(max(L['W'] for L in layouts) + 2 * m)), int(math.ceil(y - g + m)), spots


def plan_panel(layouts, sw, sh, scale=1.0, max_size=None, mode='auto', font_scale=1.0):
    """How a sw x sh source view and its Next to photo cards (their card_layout()s) make one output. scale: at most
    this (1:1, 1:2); max_size: the longest side of the WHOLE output, panel included, so the photo is scaled down only as
    far as the panel needs. mode: auto (the layout that keeps more photo pixels; on a tie beside for a portrait or square
    view, else below), below, or beside (below, with a note, when the cards are taller than the photo).
    Returns dict(scale, ow, oh, W, H, side ('below' | 'beside' | None), panel=(x, y, w, h), spots=[(x, y)] in output
    px, note, kept: the share of the photo's resolution the panel leaves). ValueError when nothing fits."""
    k = font_scale
    limit = float(max_size) if max_size else math.inf
    s0 = min(scale, limit / max(sw, sh))
    plain = dict(scale=s0, ow=max(1, round(sw * s0)), oh=max(1, round(sh * s0)))
    if not layouts:
        return dict(plain, W=plain['ow'], H=plain['oh'], side=None, panel=None, spots=[], note='', kept=1.0)

    def sized(s):
        return max(1, round(sw * s)), max(1, round(sh * s))

    def fitting(s):
        """(s, the photo's output size at s), then a hair smaller each time: rounding can push a side a pixel over."""
        for _ in range(8):
            yield s, *sized(s)
            s *= 1 - 1e-4 - (1.0 / max(sw, sh))

    def below():
        best = None                                    # (scale, -band height, columns): the most photo, then the lowest band
        for n in range(1, len(layouts) + 1):          # n columns need the photo at least that wide (one: any width)
            B = _band_height(layouts, n, k)
            need = n * max(L['W'] for L in layouts) + (n - 1) * PANEL_GAP * k + 2 * PANEL_MARGIN * k
            s = min(s0, (limit - B) / sh)
            if n > 1 and sw * s < need:
                continue
            if need > limit or s <= 0:
                continue
            best = max(best or (0, 0, 0), (s, -B, n))
        if not best:
            return None
        for s, ow, oh in fitting(best[0]):
            W, H, spots = _band(layouts, best[2], ow, k)   # the columns planned: more of them can be a taller band
            if max(W, oh + H) <= limit:
                return dict(scale=s, ow=ow, oh=oh, W=W, H=oh + H, side='below', panel=(0, oh, W, H),
                            spots=[(x, oh + y) for x, y in spots])
        return None

    def beside():
        cw, ch, spots = _column(layouts, k)
        s = min(s0, (limit - cw) / sw)
        if s <= 0:
            return None
        for s, ow, oh in fitting(s):
            if ch > oh:
                return None                            # the cards are taller than the photo
            if max(ow + cw, oh) <= limit:
                return dict(scale=s, ow=ow, oh=oh, W=ow + cw, H=oh, side='beside', panel=(ow, 0, cw, oh),
                            spots=[(ow + x, y) for x, y in spots])
        return None

    band, column = below(), beside()
    note = ''
    if mode == 'below':
        pick = band
    elif mode == 'beside':
        pick = column or band
        if column is None and band is not None:
            note = 'the cards are taller than the photo, so they go below it'
    elif band and column:
        kept_band, kept_column = band['ow'] * band['oh'], column['ow'] * column['oh']
        pick = column if kept_column > kept_band or (kept_column == kept_band and sh >= sw) else band
    else:
        pick = band or column
    if pick is None:
        raise ValueError(f'the fact cards need more room than {int(limit)} px allow: choose a larger longest side, '
                         'smaller card text, or fewer cards next to the photo')
    pick['note'] = note
    pick['kept'] = min(1.0, pick['scale'] / s0) ** 2 if s0 > 0 else 1.0
    return pick


def shapes_overlay(shapes, geo, view, fonts_for, font_scale=1.0, sun=None):
    """The viewer's drawings (image px, as saved in the sidecar's edits) in output px. fonts_for(family) -> Fonts.
    sun: the subsolar unit vector at the capture time, for a measurement marked as a shadow (its height).
    Kinds: circle, ellipse, rect, outline, arrow, text, pin, measure. Returns (lines, labels)."""
    to_out, scale = view_mapper(view)
    lines, labels = [], []
    for s in clean_shapes(shapes):                       # a damaged or unknown shape in the sidecar is skipped
        kind = s['kind']
        op = s.get('opacity', 1.0)
        col = hex_rgba(s.get('colour'), int(round(255 * op)))
        size = s.get('size', 1.0)
        width = max(1.0, 1.6 * size * font_scale)
        dash = (7 * font_scale, 5 * font_scale) if s.get('dash') else None
        pts = None
        try:
            if kind == 'circle':
                t = np.linspace(0, 2 * math.pi, 96, endpoint=False)
                pts = np.stack(to_out(s['cx'] + s['r'] * np.cos(t), s['cy'] + s['r'] * np.sin(t)), 1)
            elif kind == 'ellipse':
                t = np.linspace(0, 2 * math.pi, 96, endpoint=False)
                cx, cy = (s['x0'] + s['x1']) / 2, (s['y0'] + s['y1']) / 2
                rx, ry = abs(s['x1'] - s['x0']) / 2, abs(s['y1'] - s['y0']) / 2
                pts = np.stack(to_out(cx + rx * np.cos(t), cy + ry * np.sin(t)), 1)
            elif kind == 'rect':
                xs, ys = [s['x0'], s['x1'], s['x1'], s['x0']], [s['y0'], s['y0'], s['y1'], s['y1']]
                pts = np.stack(to_out(np.array(xs, float), np.array(ys, float)), 1)
            elif kind == 'outline':
                p = np.asarray(s['pts'], float)
                pts = np.stack(to_out(p[:, 0], p[:, 1]), 1)
            elif kind == 'arrow':
                a = np.array(to_out(s['x0'], s['y0']), float)
                b = np.array(to_out(s['x1'], s['y1']), float)
                ang, h = math.atan2(b[1] - a[1], b[0] - a[0]), 11 * size * font_scale
                head = [b - h * np.array([math.cos(ang - 0.45), math.sin(ang - 0.45)]), b,
                        b - h * np.array([math.cos(ang + 0.45), math.sin(ang + 0.45)])]
                lines.append(dict(pts=np.array([a, b]), colour=col, width=width, dash=dash))
                lines.append(dict(pts=np.array(head), colour=col, width=width))
            elif kind == 'pin':
                X, Y = (float(v) for v in to_out(s['x'], s['y']))
                t = np.linspace(0, 2 * math.pi, 32, endpoint=False)
                r, dot = PIN_R * size * font_scale, 2 * size * font_scale
                ring = np.stack([X + r * np.cos(t), Y + r * np.sin(t)], 1)
                lines.append(dict(pts=ring, colour=(0, 0, 0, int(round(128 * op))), width=width + 2, closed=True))
                lines.append(dict(pts=ring, colour=col, width=width, closed=True))
                lines.append(dict(pts=np.stack([X + dot * np.cos(t), Y + dot * np.sin(t)], 1), colour=col, width=1, closed=True, fill=col))
                if s.get('label'):
                    labels.append(text_label(fonts_for(s.get('font')), s['label'], X, Y - r - 11 * size * font_scale,
                                             max(8, int(round(15 * size * font_scale))), col, weight=520))
                continue
            elif kind == 'measure':
                g, km = geodesic_px(geo, (s['a']['x'], s['a']['y']), (s['b']['x'], s['b']['y']))
                if g is None:
                    continue
                P = np.stack(to_out(g[:, 0], g[:, 1]), 1)
                mcol = hex_rgba(s.get('colour') or '#f5a742', 255)
                lines.append(dict(pts=P, colour=mcol, width=max(1.0, 2 * font_scale)))
                for e in (P[0], P[-1]):
                    t = np.linspace(0, 2 * math.pi, 16, endpoint=False)
                    r = 3.5 * font_scale
                    lines.append(dict(pts=np.stack([e[0] + r * np.cos(t), e[1] + r * np.sin(t)], 1), colour=mcol,
                                      width=1, closed=True, fill=mcol))
                mid = P[len(P) // 2]
                hs = shadow_height(geo, (s['a']['x'], s['a']['y']), (s['b']['x'], s['b']['y']), sun) if s.get('shadow') else None
                text = f'≈ {fmt_height(hs[0])} high · shadow {fmt_km(hs[1])}' if hs else fmt_km(km)
                labels.append(text_label(fonts_for(s.get('font')), text, mid[0], mid[1] - 16 * font_scale,
                                         max(8, int(round(14 * font_scale))), (255, 255, 255, 250), weight=600))
                continue
        except (KeyError, TypeError, ValueError):
            continue                                     # a damaged shape in the sidecar is skipped, never fatal
        size_text = shape_size(s, geo) if s.get('showSize') else None
        if pts is not None:
            closed = kind != 'outline' or bool(s.get('closed'))
            fill = col[:3] + (int(round(255 * op * FILL_ALPHA)),) if s.get('fill') and closed else None
            lines.append(dict(pts=pts, colour=col, width=width, dash=dash, closed=closed, fill=fill))
        if s.get('label'):
            if kind == 'text':
                ax, ay = to_out(s['x'], s['y'])
            elif kind == 'arrow':
                ax, ay = to_out(s['x0'], s['y0'])
                ay += 14 * font_scale
            elif pts is not None:
                ax, ay = pts[:, 0].mean(), pts[:, 1].max() + 14 * font_scale
            else:
                continue
            labels.append(text_label(fonts_for(s.get('font')), s['label'], float(ax), float(ay),
                                     max(8, int(round(15 * size * font_scale))), col, weight=500 if kind == 'text' else 520))
        if size_text and pts is not None:                # under the shape, and under its label if it has one
            ax, ay = pts[:, 0].mean(), pts[:, 1].max() + 14 * font_scale + (18 * size * font_scale if s.get('label') else 0)
            labels.append(text_label(fonts_for(s.get('font')), size_text, float(ax), float(ay),
                                     max(8, int(round(12.5 * size * font_scale))), col, weight=500))
    return lines, labels


def capture_time(image):
    """SharpCap / WinJUPOS name 'YYYY-MM-DD-HHMM_T-…' (UTC; T = tenths of a minute) of the image, or for a
    mosaic the span of its panels (from IMAGE's _layout.json). Returns a text or None."""
    pat = re.compile(r'(\d{4})-(\d{2})-(\d{2})-(\d{2})(\d{2})_(\d)')

    def stamp(name):
        m = pat.search(os.path.basename(name))
        return None if not m else (f'{m[1]}-{m[2]}-{m[3]}', f'{m[4]}:{m[5]}')
    s = stamp(image)
    if s:
        return f'{s[0]} {s[1]} UTC'
    from atlas_ephem import _sidecar_time                      # a time given with --time
    from atlas_fits import capture_time as fits_time, is_fits
    t = _sidecar_time(image) or (fits_time(image) if is_fits(image) else None)     # or a FITS header's DATE-OBS
    if t:
        return f'{t:%Y-%m-%d %H:%M} UTC'
    lay = os.path.splitext(image)[0] + '_layout.json'
    alt = os.path.join(os.path.dirname(image), 'mosaic_layout.json')
    for p in (lay, alt):
        if os.path.exists(p):
            try:
                with open(p) as fh:
                    panels = json.load(fh).get('panels', {})
                st = sorted(filter(None, (stamp(v.get('path', k)) for k, v in panels.items())))
                if st:
                    day = st[0][0]
                    return f'{day} {st[0][1]}–{st[-1][1]} UTC' if st[0] != st[-1] else f'{day} {st[0][1]} UTC'
            except (OSError, ValueError, AttributeError):
                pass
    return None


def info_block(geo, view, fonts, font_scale=1.0, date=None, optics=None, title=None, sky=None):
    """Bottom-left panel: title, capture time, optics, image scale with a scale bar, and N / E arrows.
    Returns (lines, labels, box in output px)."""
    to_out, scale = view_mapper(view)
    W, H = view[3], view[4]
    fs = font_scale
    pad, gap = 12 * fs, 6 * fs
    km_px = geo.km_per_px / scale
    rows = [t for t in (title, date, sky, optics, f'{km_px:.2f} km/px') if t]
    size, big = max(8, int(round(13 * fs))), max(9, int(round(15 * fs)))
    nice = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000]
    bar_km = max([n for n in nice if n / km_px <= 170 * fs] or [nice[0]])
    bar = bar_km / km_px
    arrow = 30 * fs
    width = max(max(fonts.get(500, big if i == 0 and title else size).getlength(t) for i, t in enumerate(rows)), bar + 50 * fs) \
        + 2 * pad + 2 * arrow + 30 * fs
    height = max(pad * 2 + len(rows) * (size + gap) + (big - size if title else 0) + 26 * fs, 2 * arrow + 2 * pad + 24 * fs)
    x0, y1 = 24 * fs, H - 24 * fs
    y0 = y1 - height
    lines = [dict(pts=np.array([[x0, y0], [x0 + width, y0], [x0 + width, y1], [x0, y1]], float),
                  fill=(12, 14, 18, 150), colour=None, width=0)]
    labels, y = [], y0 + pad
    for i, t in enumerate(rows):
        sz = big if i == 0 and title else size
        y += sz * 0.72 / 2 + gap / 2
        labels.append(text_label(fonts, t, x0 + pad, y, sz, (240, 240, 240, 245), weight=600 if i == 0 and title else 450,
                                 anchor='left'))
        y += sz * 0.72 / 2 + gap
    by = y1 - pad - 6 * fs
    bx = x0 + pad
    white = (240, 240, 240, 245)
    lines.append(dict(pts=np.array([[bx, by], [bx + bar, by]]), colour=white, width=max(1, 2 * fs)))
    for xx in (bx, bx + bar):
        lines.append(dict(pts=np.array([[xx, by - 5 * fs], [xx, by + 5 * fs]]), colour=white, width=max(1, 1.5 * fs)))
    labels.append(text_label(fonts, f'{bar_km} km', bx + bar + 8 * fs, by, size, white, anchor='left'))
    # compass at the view centre's direction: north and east from the sky-plane axes through the affine
    cx, cy = x0 + width - pad - arrow - 10 * fs, y0 + height / 2
    for vec, name in ((np.array([0.0, 1.0]), 'N'), (np.array([1.0, 0.0]), 'E')):
        d = geo.A @ vec
        d = d / max(np.hypot(*d), 1e-9)
        tip = np.array([cx, cy]) + d * arrow
        base = np.array([cx, cy])
        lines.append(dict(pts=np.array([base, tip]), colour=white, width=max(1, 1.6 * fs)))
        a = math.atan2(d[1], d[0])
        h = 6 * fs
        lines.append(dict(pts=np.array([tip - h * np.array([math.cos(a - 0.5), math.sin(a - 0.5)]), tip,
                                        tip - h * np.array([math.cos(a + 0.5), math.sin(a + 0.5)])]), colour=white,
                          width=max(1, 1.6 * fs)))
        lp = tip + d * 10 * fs
        labels.append(text_label(fonts, name, float(lp[0]), float(lp[1]), size, white, weight=600))
    return lines, labels, (x0, y0, x0 + width, y1)

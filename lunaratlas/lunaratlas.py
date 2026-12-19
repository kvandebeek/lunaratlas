#!/usr/bin/env python3
"""lunaratlas — IAU names on your own lunar images (a QuickMap for your own data).

  locate IMAGE              work out where every pixel lies on the Moon; saves IMAGE.atlas.json
  export IMAGE [options]    labelled 16-bit TIFF / 16-bit PNG / JPEG at 1:1 or smaller
  info IMAGE                geometry and quality of the positioning
  find IMAGE NAME [NAME…]   where named features are in the image (--json, --csv)
  batch FOLDER [options]    locate and export every photo in a folder, then a table of what happened
  view IMAGE                browser viewer and editor (labels, search, km measuring, your own drawings, export)
  app                       browser launcher: pick an image, locate it and open it in the viewer, no terminal needed

Run `lunaratlas.py export -h` for the export options.
"""
import argparse
import contextlib
import copy
import csv
import difflib
import hashlib
import tempfile
import json
import math
import re
import os
import sys
import time
from collections import namedtuple

if sys.version_info < (3, 14):    # before anything newer-only is read: a clear message, not a confusing error (LNX-10)
    sys.exit('LunarAtlas needs Python 3.14 or newer; this is Python %d.%d (%s). See "From a checkout" in README.md, '
             'or use a packaged release, which brings its own Python.' % (sys.version_info[0], sys.version_info[1], sys.executable))

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tool_settings as ts  # noqa: E402
from atlas_geo import (PARTIAL_SPAN, NoUsableLimb, fit_limb, image_signature, load_geo, locate, north_up,  # noqa: E402
                       north_up_turn, resize, resolve_sidecar, save_geo, sidecar_path, unresize, write_atomic,
                       write_json_atomic, R_MOON)
from atlas_meta import embed as embed_metadata  # noqa: E402
from atlas_paths import IMAGE_EXT, app_version, check_size, check_space, cv_imread, cv_imwrite, default_output, file_lock, image_size, is_export_name, publish_set  # noqa: E402
from atlas_names import load_features                                    # noqa: E402
from atlas_quality import luminance, measure, thresholds, verdict                   # noqa: E402
from atlas_render import (CARD_PANELS, DEFAULT_FONT, LAYER_OF, LAYERS, MAX_OUTPUT_PIXELS, PANEL_RGB, Fonts,  # noqa: E402
                          box_of, capture_time, card_cite, card_layout, card_stale, clean_colours, clean_knowledge_cards,
                          clean_title, draw, draw_card, draws_cards, grid_overlay, info_block, label_anchor, layout,
                          light_levels, plan_panel, shapes_overlay, subsolar_unit, svg_overlay, transform_edits, view_mapper)

T0 = time.perf_counter()

# every sub-command main() adds a parser for; the single source of truth for what the packaged launcher may run
# directly (packaging/launcher.py) instead of treating as arguments to `app`
COMMANDS = ('receive', 'locate', 'info', 'find', 'view', 'app', 'export', 'batch', 'copy-edits', 'data', 'align')


def log(*a):
    print(f'[{time.perf_counter() - T0:6.1f} s]', *a, flush=True)


def preflight(image):
    try:
        w, h = image_size(image)
        check_space(image, w * h, copies=6)
    except (ValueError, OSError) as exc:
        raise SystemExit(f'cannot read {image}: {exc}') from None


def supported(side):
    from atlas_view import require_supported
    try:
        require_supported(side)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None


def quality_gate(image):
    """Quality measures on the pixels (and the limb, when one is found): (ok, reasons, line, measures)."""
    preflight(image)
    raw = cv_imread(image, cv2.IMREAD_UNCHANGED)
    if raw is None:
        raise SystemExit(f'cannot read {image}')
    if raw.ndim == 3 and raw.shape[2] == 4:
        raw = raw[..., :3]
    g = luminance(raw)
    H, W = g.shape
    limb, partial = None, False
    try:
        g0, (sx, sy) = resize(g, 1024.0 / max(W, H))
        cx, cy, R, share, span = fit_limb(g0, arc=True)
        if share >= 0.25:
            (cx0, cy0), R0 = unresize((cx, cy), sx, sy), R / math.sqrt(sx * sy)
            limb = (float(cx0), float(cy0), float(R0))
        else:
            # a stretch of limb along a ragged terminator: too little of the outline for a full disk, but a long clean
            # arc that locate() can work from when the capture time is known (see atlas_geo.partial_pose)
            partial = share >= 0.1 and span >= PARTIAL_SPAN
    except NoUsableLimb:          # absent/unreliable limb is expected here: the gate just reports it, not fatal
        pass
    del g
    q = measure(raw, limb)
    q['has_limb'] = limb is not None
    q['partial_limb'] = partial
    ok, reasons, line = verdict(q)
    return ok, reasons, line, q


def geometry(image, relocate=False, force=False, gate=True, when=None, setup=None, any_scale=False, ask=False):
    """The image's positioning, located (and saved) when needed. With gate, an image the quality gate refuses is
    not annotated unless force; find and info pass gate=False and only report the verdict. when: the capture time
    (UTC datetime) for a file whose name does not carry one; it is kept in the sidecar. For a close-up: setup, the id
    of the setup it was taken with (atlas_equipment); any_scale, search every scale; ask (the app): with neither and
    no equipment at all, stop with atlas_equipment.NEED instead of searching, so the page can ask what took it."""
    geo, d = (None, None) if relocate else load_geo(image)
    if geo is not None:
        log(f'positioning from {os.path.basename(resolve_sidecar(image)[0])}')
        g = d.get('quality_gate')
        if isinstance(g, dict):                      # the sidecar is shared: a damaged gate entry is ignored
            log(g.get('line', ''))
            if gate and not g.get('ok', True) and not force and not g.get('forced'):
                raise SystemExit('not annotated: the quality gate refused this image (use --force to annotate anyway)')
        return geo
    if d is not None:
        if 'unsupported schema' in str(d.get('problem')):
            raise SystemExit(d['problem'])
        log(f"{d['problem']}: locating again")
    ok, reasons, line, qm = quality_gate(image)
    log(line)
    if not ok:
        if gate and not force:
            raise SystemExit('not annotated: ' + '; '.join(reasons) + '. Use --force to annotate anyway.')
        log('annotating anyway (--force)' if force else 'quality gate: not applied for this command')
    log(f'locating {os.path.basename(image)}')
    from atlas_ephem import capture_time as _when
    try:
        if not qm.get('has_limb') and not (qm.get('partial_limb') and (when or _when(image))):
            raise NoUsableLimb('no limb in view')
        if not qm.get('has_limb'):
            log('a stretch of limb in view: positioning from it')
        geo, q = locate(image, log, when=when or _when(image))
        if when:
            q['capture_utc'] = when.strftime('%Y-%m-%d %H:%M:%S')
    except NoUsableLimb as e:
        # no usable limb, an unreliable fit, or too little terrain evidence (bugs-overview BUG-02): a close-up,
        # found blind from its time and optics. A SystemExit from locate() for any OTHER reason -- a failed
        # download building the reference map, a full disk, an unreadable image -- is not caught here: it
        # propagates as the normal fatal error, instead of being misread as "no limb" and triggering a blind
        # close-up search (which would itself download the LOLA model) before failing again
        from atlas_closeup import locate_closeup
        from atlas_ephem import capture_time
        if when is None and capture_time(image) is None:
            hint = f' The quality gate found: {"; ".join(reasons)}.' if reasons else ''
            raise SystemExit(f'{e}; a close-up needs its capture time: in the name (SharpCap YYYY-MM-DD-HHMM_T-…) '
                             f'or with --time YYYY-MM-DDTHH:MM (UTC).{hint}') from None
        import atlas_equipment as eq
        optics = None
        if setup:
            optics = eq.find(setup)
            if optics is None:
                raise SystemExit(f'no setup {setup} in the equipment (Settings)')
            optics['text'] = eq.text(optics)
        elif not any_scale and os.path.exists(image + '.handoff.json'):
            from atlas_ephem import handoff
            scale = (handoff(image) or {}).get('arcsec_per_pixel')
            if type(scale) in (float, int) and 0.0001 < scale < 100:
                optics = dict(text=f'Mosaic ({scale:.4f}″/px)', focal_mm=206.265, pixel_um=scale)
            else:
                any_scale = True
        elif ask and not any_scale and not eq.setups():
            raise SystemExit(f'{eq.NEED}: {e}, and no telescope or camera is known yet')
        log(f'{e}: searching the image as a close-up')
        try:
            geo, q = locate_closeup(image, log, optics=optics, when=when, any_scale=any_scale)
        except SystemExit as e2:
            hint = f' The quality gate found: {"; ".join(reasons)}.' if reasons else ''
            raise SystemExit(f'{e2}{hint}') from None
    if os.path.exists(image + '.handoff.json'):
        from atlas_ephem import handoff
        data = handoff(image) or {}
        if stamp := (when or _when(image)):
            q['capture_utc'] = stamp.strftime('%Y-%m-%d %H:%M:%S')
        q['mosaic'] = {k: data[k] for k in ('revision', 'arcsec_per_pixel', 'capture_start', 'capture_end', 'time_source') if k in data}
    keep = {k: v for k, v in qm.items() if k != 'profile'}
    p = save_geo(image, geo, q, q.pop('width'), q.pop('height'),
                 quality_gate=dict(ok=ok, forced=bool(force and not ok), reasons=reasons, line=line, measures=keep,
                                   thresholds=thresholds().get('version')))
    log(f'saved {p}')
    return geo


def project(feats, geo):
    lat = np.array([f['lat'] for f in feats]); lon = np.array([f['lon'] for f in feats])
    x, y, z = geo.to_image(lat, lon)
    for f, a, b, c in zip(feats, x, y, z):
        f['x'], f['y'], f['z'] = float(a), float(b), float(c)
    return feats


def optics_text(image):
    """The optics as one line: the setup this image was found with (its sidecar), else the folder's
    lunaratlas_optics.json (written by the close-up search)."""
    try:
        q = (load_geo(image)[1] or {}).get('quality') or {}
        if isinstance(q, dict) and isinstance(q.get('optics'), str) and q['optics']:
            return q['optics']
    except Exception:                          # noqa: BLE001  (a damaged sidecar: the folder's line, as before)
        pass
    for d in (os.path.dirname(os.path.abspath(image)),):
        p = os.path.join(d, 'lunaratlas_optics.json')
        try:
            with open(p) as fh:
                o = json.load(fh)
            return o.get('text') or None
        except (OSError, ValueError, AttributeError):
            continue
    return None


def sun_elevation_light(image, feats):
    """Per feature 1 where the Sun is above its horizon (at the rim: its elevation plus the feature's angular radius),
    else 0, from the capture time in the name; None without a time."""
    from atlas_ephem import capture_time, ephemeris
    t = capture_time(image)
    if t is None:
        return None
    e = ephemeris(t)
    la, lo = np.radians(e['sub_sun_lat']), np.radians(e['sub_sun_lon'])
    s = np.array([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)])
    lat = np.radians([f['lat'] for f in feats]); lon = np.radians([f['lon'] for f in feats])
    p = np.stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], 1)
    elev = np.degrees(np.arcsin(np.clip(p @ s, -1, 1)))
    rad = np.degrees(np.array([max(f.get('diam') or 0.0, 0.0) for f in feats]) / 2 / R_MOON)
    return (elev + rad > 0.0).astype(float)


def exif_time(path):
    """(the camera's capture time as written, a naive datetime, and its UTC offset text such as '+02:00' or None) from
    the photo's EXIF (DateTimeOriginal, else DateTime, with OffsetTimeOriginal / OffsetTime); (None, None) without."""
    from datetime import datetime
    from PIL import Image
    try:
        with Image.open(path) as im:                 # the header only: no pixels are decoded
            ex = im.getexif()
            sub = ex.get_ifd(0x8769)
    except Exception:                                # noqa: BLE001  (a file Pillow cannot read has no EXIF for us)
        return None, None
    for when_tag, off_tag, tags in ((0x9003, 0x9011, sub), (0x0132, 0x9010, ex)):
        text = tags.get(when_tag) if tags else None
        if isinstance(text, str):
            try:
                t = datetime.strptime(text.strip()[:19], '%Y:%m:%d %H:%M:%S')
            except ValueError:
                continue
            off = (sub.get(off_tag) if sub else None) or ex.get(off_tag)
            return t, (off.strip() if isinstance(off, str) and off.strip() else None)
    return None, None


def _utc_offset(text):
    """'UTC', 'Z' or '+HH:MM' / '-HH:MM' as a timezone, else SystemExit."""
    from datetime import timedelta, timezone
    t = (text or '').strip().upper()
    if t in ('UTC', 'Z', '+00:00', '-00:00'):
        return timezone.utc
    m = re.fullmatch(r'([+-])(\d{2}):?(\d{2})', t)
    if not m or int(m[2]) > 14 or int(m[3]) > 59:
        raise SystemExit(f'--exif-tz {text}: give UTC or an offset such as +02:00 or -05:00')
    sign = 1 if m[1] == '+' else -1
    return timezone(sign * timedelta(hours=int(m[2]), minutes=int(m[3])))


def time_from_exif(a):
    """--time-from-exif: the capture time from the photo's EXIF, in UTC. The camera's clock is local and usually says
    nothing about its timezone: its own offset tag is used when it has one, else --exif-tz must say it; a guess would
    tilt the Moon and move the Sun for every close-up. None (with a line in the log) when the photo has no EXIF time."""
    from datetime import timezone
    t, off = exif_time(a.image)
    if t is None:
        log(f'{os.path.basename(a.image)}: no capture time in its EXIF')
        return None
    tz = _utc_offset(off) if off else _utc_offset(a.exif_tz) if getattr(a, 'exif_tz', None) else None
    if tz is None:
        raise SystemExit(f'{os.path.basename(a.image)}: its EXIF time {t:%Y-%m-%d %H:%M} has no timezone; '
                         'give --exif-tz (UTC, or the offset the camera clock was set to, e.g. +02:00)')
    utc = t.replace(tzinfo=tz).astimezone(timezone.utc)
    log(f'capture time from EXIF: {t:%Y-%m-%d %H:%M:%S} {off or a.exif_tz} = {utc:%Y-%m-%d %H:%M} UTC')
    return utc


def when_of(a):
    """--time as a UTC datetime (or, with --time-from-exif, the EXIF time), or None. A name that already carries its
    time needs neither."""
    text = getattr(a, 'time', None)
    if not text and getattr(a, 'time_from_exif', False):
        from atlas_ephem import SHARPCAP, _sidecar_time
        if SHARPCAP.search(os.path.basename(a.image)) or _sidecar_time(a.image):
            return None                              # the name's own time, or one given before, comes first
        return time_from_exif(a)
    if not text:
        return None
    from atlas_ephem import SHARPCAP, parse_when
    try:
        when = parse_when(text)
    except ValueError as e:
        raise SystemExit(str(e)) from None
    if SHARPCAP.search(os.path.basename(a.image)):
        raise SystemExit(f'{os.path.basename(a.image)} already carries its capture time in the name: drop --time')
    return when


def find_matches(feats, name, limit=5):
    """(the feature, others that fit the name too, names that are near) for a name typed as it comes to mind: the exact
    name wins, else names that start with it (Copernicus -> Copernicus A, B, ...), else spelling that is close."""
    n = name.strip().lower()
    if not n:                 # a blank/whitespace-only query used to match every feature via startswith('')
        return None, [], []   # (bugs-overview BUG-17): find IMAGE "" and export --around " " must find nothing
    exact = [f for f in feats if f['name'].lower() == n]
    pre = [f for f in feats if f['name'].lower().startswith(n) and f not in exact]
    if exact:                                       # the exact name, and what else starts with it (Copernicus A, B, …)
        return exact[0], (exact[1:] + pre)[:limit], []
    if pre:
        return pre[0], pre[1:limit + 1], []
    have = {f['name'].lower(): f['name'] for f in feats}
    near = [have[k] for k in difflib.get_close_matches(n, list(have), n=limit, cutoff=0.6)]
    near += [f['name'] for f in feats if n in f['name'].lower() and f['name'] not in near][:max(0, limit - len(near))]
    return None, [], near


def find_feature(feats, name):
    hit, _, near = find_matches(feats, name)
    if hit is None:
        raise SystemExit(f'no feature named "{name}"' + (f'; did you mean {", ".join(near)}?' if near else ''))
    return hit


# ---------------------------------------------------------------- commands
def cmd_locate(a):
    geometry(a.image, relocate=True, force=a.force, when=when_of(a), setup=a.setup, any_scale=a.any_scale,
             ask=a.ask_equipment)


def cmd_info(a):
    geo, d = load_geo(a.image)
    if d is None:
        raise SystemExit('not located yet: run `lunaratlas.py locate IMAGE`')
    if geo is None:
        if not all(k in d for k in ('image', 'width', 'height', 'located', 'derived', 'quality')):
            raise SystemExit(f"{d['problem']}: run `lunaratlas.py locate IMAGE`")
        print(f"warning: {d['problem']}; run locate again")
    der, q = d['derived'], d['quality']
    print(f"{d['image']}  {d['width']} x {d['height']} px   located {d['located']}")
    print(f"  disk radius {der['radius_px']} px, {der['km_per_px']} km/px at the centre")
    na = der['north_angle_deg']
    turn = f'{360 - na:.1f}° clockwise' if na > 180 else f'{na:.1f}° counter-clockwise'
    print(f"  lunar north is rotated {turn} from up, {'mirrored' if der['mirrored'] else 'not mirrored'}")
    print(f"  libration: latitude {der['libration_lat']:+.2f}°, longitude {der['libration_lon']:+.2f}°")
    if all(k in q for k in ('matches', 'rms_px', 'correction_degree', 'seconds')):
        print(f"  {q['matches']} {'manual landmarks' if q.get('manual') else 'terrain matches'}, {q['rms_px']} px rms ({q['rms_px'] * der['km_per_px']:.2f} km), "
              f"correction degree {q['correction_degree']}, located in {q['seconds']} s")
    g = d.get('quality_gate')
    if isinstance(g, dict) and 'line' in g:
        print(f"  {g['line']}" + ('  [annotated anyway: --force]' if g.get('forced') else ''))
    from atlas_ephem import capture_time as when_taken, ephemeris, phase_summary
    when = when_taken(a.image)
    if when:
        e = ephemeris(when)
        p = phase_summary(e)
        la, lo = e['sub_sun_lat'], e['sub_sun_lon']
        print(f"  taken {when:%Y-%m-%d %H:%M} UTC: {p['name']}, {p['illumination'] * 100:.0f} % of the disk lit "
              f"(phase angle {e['phase_angle']:.0f}°)")
        print(f"  Sun overhead at {abs(la):.1f}° {'N' if la >= 0 else 'S'} {abs(lo):.1f}° {'E' if lo >= 0 else 'W'}, "
              f"colongitude {e['colongitude']:.1f}°, Earth–Moon {e['distance_km']:,.0f} km")


def feature_row(f, geo):
    D = f['diam'] / R_MOON * geo.radius_px
    vis = 'visible' if f['z'] > 0.1 else ('at the limb' if f['z'] > 0 else 'on the far side')
    return dict(name=f['name'], type=f['type'], lat=round(f['lat'], 3), lon=round(f['lon'], 3), diameter_km=round(f['diam'], 2),
                x=round(f['x'], 1), y=round(f['y'], 1), diameter_px=round(D, 1), visibility=vis, named_after=f['origin'] or '')


def every_feature_in(image, feats, geo, layers=LAYERS):
    """find --all: a row per feature on the Earth-facing side whose centre lies inside the picture, maria first, then by
    size, as the names are ranked; layers limits it as for an export."""
    side = load_geo(image)[1] or {}
    W, H = side.get('width'), side.get('height')
    if not (isinstance(W, int) and isinstance(H, int)):
        H, W = cv_imread(image, cv2.IMREAD_UNCHANGED).shape[:2]
    rank = {'area': 0, 'crater': 1, 'relief': 2, 'site': 2, 'landing': 3, 'lettered': 4, 'apollo': 5}
    inside = [f for f in feats if f['z'] > 0.1 and 0 <= f['x'] < W and 0 <= f['y'] < H
              and LAYER_OF.get(f['cls'], 'relief') in layers]
    inside.sort(key=lambda f: (rank.get(f['cls'], 4), -f['diam'], f['name']))
    return [dict(feature_row(f, geo), layer=LAYER_OF.get(f['cls'], 'relief')) for f in inside]


def cmd_find(a):
    if a.all and a.names:                           # before locating: a wrong call must not cost a search first
        raise SystemExit('give names, or --all for every feature in the picture, not both')
    if not a.all and not a.names:
        raise SystemExit('which feature? give one or more names, or --all for every feature in the picture')
    with contextlib.redirect_stdout(sys.stderr if a.json or a.csv else sys.stdout):      # data on stdout, progress aside
        geo = geometry(a.image, gate=False, when=when_of(a))
        feats = project(load_features(log, sites=True), geo)
    rows, missing = [], []
    if a.all:
        rows = every_feature_in(a.image, feats, geo, LAYERS if a.layers is None else parse_layers(a.layers))
        with contextlib.redirect_stdout(sys.stderr if a.json or a.csv else sys.stdout):
            log(f'{len(rows)} features in the picture')
    for name in a.names:
        hit, others, near = find_matches(feats, name)
        if hit is None:
            missing.append(f'no feature named "{name}"' + (f'; did you mean {", ".join(near)}?' if near else ''))
            continue
        row = feature_row(hit, geo)
        row['asked'] = name
        row['also'] = [o['name'] for o in others]
        rows.append(row)
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    elif a.csv:
        w = csv.writer(sys.stdout, lineterminator='\n')
        cols = (['layer'] if a.all else ['asked']) + ['name', 'type', 'lat', 'lon', 'diameter_km', 'x', 'y', 'diameter_px',
                                                       'visibility', 'named_after']
        w.writerow(cols)
        for r in rows:
            w.writerow([r[c] for c in cols])
    else:
        for r in rows:
            print(f"{r['name']} ({r['type']}): lat {r['lat']:+.3f}°, lon {r['lon']:+.3f}°, {r['diameter_km']:.1f} km")
            print(f"  image x {r['x']:.0f} px, y {r['y']:.0f} px, ≈ {r['diameter_px']:.0f} px across, {r['visibility']}")
            if r['named_after']:
                print(f"  named after: {r['named_after']}")
            if r.get('also'):
                print(f"  also matches: {', '.join(r['also'])}")
    if missing:
        raise SystemExit('\n'.join(missing))


EXTENSIONS = {'tiff': ('.tif', '.tiff'), 'png': ('.png',), 'jpg': ('.jpg', '.jpeg'), 'svg': ('.svg',)}


# ---------------------------------------------------------------- export freshness and provenance
#
# bugs-overview BUG-11: --skip-existing only compared the output file's mtime to the source image's, so a saved
# drawing, a changed font/night/scale/region, or a changed source signature with an unchanged mtime all left a
# stale export in place, silently reported as "skipped". A small sidecar-like manifest next to the output
# records what was actually rendered, so freshness is a real comparison, not a timestamp guess.
EXPORT_MANIFEST_VERSION = 1


def _export_manifest_path(out):
    return out + '.export.json'


def _resolve_font(a, image):
    """The font cmd_export would actually use for image: --font, else the sidecar's own saved choice, else the
    environment default, else DEFAULT_FONT. Shared with the batch freshness check so a resolved default (e.g.
    LUNARATLAS_FONT, or the sidecar's style.font) is fingerprinted the same way it will actually be rendered,
    instead of the unresolved None/blank the CLI argument alone would be before cmd_export fills it in."""
    if a.font:
        return str(a.font)
    edits = (load_geo(image)[1] or {}).get('edits')
    style = edits.get('style') if isinstance(edits, dict) else None
    style_font = style.get('font') if isinstance(style, dict) else None
    return str((style_font if isinstance(style_font, str) else None) or ts.get('LUNARATLAS_FONT') or DEFAULT_FONT)


def _resolve_colours(image):
    """The name colour per layer an export of image uses: LUNARATLAS_COLOURS, with the colours chosen in the viewer
    for this image (its sidecar's style.colours) over it, layer by layer (issue #4)."""
    edits = (load_geo(image)[1] or {}).get('edits')
    style = edits.get('style') if isinstance(edits, dict) else None
    return {**clean_colours(ts.get('LUNARATLAS_COLOURS')),
            **clean_colours(style.get('colours') if isinstance(style, dict) else None)}


def _effective_export_options(a, fmt, image):
    """Every export option that can change what gets rendered, at its ACTUAL resolved value (not just what was
    typed): a changed .env default must invalidate a cached export exactly as a changed flag would."""
    keys = ['scale', 'max_size', 'region', 'around', 'size', 'north_up', 'layers', 'lettered', 'landing', 'rims',
            'grid', 'drawings', 'info', 'night', 'min_size', 'font_scale', 'fit', 'quality', 'time']
    # the fact-card options count only when they can change the picture: a photo without cards (or an SVG or overlay,
    # which never has them) is not made stale by them -- the sidecar, hashed whole, already covers adding a card
    edits = (load_geo(image)[1] or {}).get('edits')
    cards, _ = clean_knowledge_cards(edits.get('knowledge_cards'), edits.get('knowledge_layout')) \
        if isinstance(edits, dict) else ([], dict(next_order=[]))
    if cards and draws_cards(fmt, getattr(a, 'overlay', False)):
        keys.append('knowledge_cards')
        if getattr(a, 'knowledge_cards', True) and any(c['placement'] == 'next' for c in cards):
            keys.append('card_panel')
    # --title too: it is drawn in the info block and written into the metadata (None: the sidecar's own, hashed with it)
    return dict({k: getattr(a, k, None) for k in keys}, format=fmt, font=_resolve_font(a, image),
                colours=_resolve_colours(image), title=clean_title(a.title) if getattr(a, 'title', None) is not None else None)


def _export_fingerprint(image, side, options):
    """A digest of everything that decides what cmd_export(a) renders for image: the source's own signature, the
    sidecar content actually used (geometry, edits, quality -- whatever load_geo() returned), and the effective
    options above. Two renders with the same fingerprint would produce the same output; any difference in any of
    these must be treated as a reason to regenerate, not to skip."""
    try:
        src_sig = image_signature(image)
    except OSError:
        src_sig = None
    import atlas_names, atlas_maria, atlas_equipment
    extra = {}
    for path in (atlas_names.GAZ_JSON, atlas_names.GAZ_DBF, atlas_maria.CACHE,
                 os.path.splitext(image)[0] + '_layout.json', image + '.handoff.json',
                 os.path.join(os.path.dirname(image), 'mosaic_layout.json'),
                 os.path.join(os.path.dirname(image), 'lunaratlas_optics.json')):
        if os.path.isfile(path):
            extra[os.path.basename(path)] = image_signature(path)
    payload = dict(version=EXPORT_MANIFEST_VERSION, inputs=extra, site=atlas_equipment.site(),
                   source=os.path.abspath(image), source_signature=src_sig,
                   sidecar=json.dumps(side, sort_keys=True, default=str) if isinstance(side, dict) else None,
                   options=options)
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def export_owner(out):
    """The source image path recorded in out's manifest, or None (no manifest, or it is unreadable): used to
    refuse silently overwriting a DEFAULT destination that a different source image actually owns (a same-stem
    sibling from before this version disambiguated default names, or any other collision)."""
    try:
        with open(_export_manifest_path(out)) as fh:
            m = json.load(fh)
    except (OSError, ValueError):
        return None
    return m.get('source') if isinstance(m, dict) else None


def export_is_current(image, out, a, fmt):
    """Whether out already is what cmd_export(a) would produce for image right now (bugs-overview BUG-11): a
    published manifest naming this exact source, whose fingerprint matches the current source signature,
    sidecar content, and effective options, AND whose recorded output signature still matches the file on disk
    (so a manually edited or truncated export is never mistaken for current). Missing, corrupt, or mismatched
    in any of these ways means stale -- never an mtime guess."""
    if not os.path.isfile(out):
        return False
    try:
        with open(_export_manifest_path(out)) as fh:
            m = json.load(fh)
    except (OSError, ValueError):
        return False
    if not isinstance(m, dict) or m.get('source') != os.path.abspath(image):
        return False
    try:
        if image_signature(out) != m.get('output_signature'):
            return False
    except OSError:
        return False
    src = m.get('sources')
    if src is not None:                             # its list of fact-card sources: missing or changed means stale
        try:
            with open(sources_path(out), 'rb') as fh:
                if not isinstance(src, dict) or hashlib.sha256(fh.read()).hexdigest() != src.get('sha256'):
                    return False
        except OSError:
            return False
    _, side = load_geo(image)
    supported(side)
    want = _export_fingerprint(image, side, _effective_export_options(a, fmt, image))
    return m.get('fingerprint') == want


def write_export_manifest(image, out, a, fmt, sources=None):
    """Published only after out has been written successfully (the caller does this last): a crash between
    writing the image and this call leaves no manifest, so the next run regenerates rather than trusting a
    possibly-incomplete publish as current."""
    d = dict(version=EXPORT_MANIFEST_VERSION, source=os.path.abspath(image), output_signature=image_signature(out),
             fingerprint=a.render_fingerprint, sources=sources)
    write_json_atomic(_export_manifest_path(out), d, indent=1)


def publish_export(a, fmt, out, cards, write):
    # Stage beside the destination so commit is a rename even on an external volume.
    try:
        with tempfile.TemporaryDirectory(dir=os.path.dirname(os.path.abspath(out)), prefix='.atlas-') as folder:
            temp = os.path.join(folder, os.path.basename(out))
            write_atomic(temp, write)
            sources = write_sources(a.image, temp, cards)
            write_export_manifest(a.image, temp, a, fmt, sources)
            output_lock = os.path.join(os.path.dirname(out), '.' + os.path.basename(out))
            with file_lock(output_lock), file_lock(sidecar_path(a.image)):
                if output_plan(a) != (fmt, out):
                    raise SystemExit('Output path changed during the export. Try again.')
                _, side = load_geo(a.image)
                if _export_fingerprint(a.image, side, _effective_export_options(a, fmt, a.image)) != a.render_fingerprint:
                    raise SystemExit('The photo, edits or reference data changed during export. Try again.')
                old = sources_path(out)
                if os.path.lexists(old):
                    try:
                        with open(old, encoding='utf-8') as f:
                            owned = json.load(f).get('schema') == SOURCES_SCHEMA
                    except (OSError, ValueError, AttributeError):
                        owned = False
                    if not owned:
                        raise SystemExit(f'Unrelated file at {old}. Choose a different output name.')
                publish_set([(temp, out), (sources_path(temp) if sources else None, old),
                             (_export_manifest_path(temp), _export_manifest_path(out))])
    except OSError as exc:
        raise SystemExit(f'cannot write {out}: {exc}') from None


def output_plan(a):
    """(format, output path), checked before any work: the extension decides the encoder, so it must agree
    with --format, and the output may never be the input image or its sidecar."""
    ext = os.path.splitext(a.output)[1].lower() if a.output else ''
    from_ext = next((k for k, v in EXTENSIONS.items() if ext in v), None)
    if a.output and from_ext is None:
        raise SystemExit(f'-o {a.output}: unknown extension "{ext}" (use .tif, .png, .jpg or .svg)')
    if a.format and from_ext and a.format != from_ext:
        raise SystemExit(f'--format {a.format} contradicts -o {a.output} (a {from_ext} file name); '
                         f'use a {EXTENSIONS[a.format][0]} name or drop --format')
    fmt = a.format or from_ext or ts.get('LUNARATLAS_FORMAT')
    tag = '_' + re.sub(r'[^\w.-]+', '_', a.around).strip('_') if a.around else ''    # "Luna 17 / Lunokhod 1" is one name
    if getattr(a, 'overlay', False):
        if fmt == 'jpg' and not a.format and not a.output:
            fmt = 'png'                                   # a .env default of JPEG: the overlay needs transparency
        tag += '_overlay'
    out = a.output
    if out is None:
        if getattr(a, 'region', None):
            x, y, w, h = parse_ints(a.region, 4, '--region x,y,w,h')
            tag = f'_region_{x}_{y}_{w}x{h}' + tag
        out = default_output(os.path.abspath(a.image), tag + EXTENSIONS[fmt][0])
    if not os.path.isdir(os.path.dirname(os.path.abspath(out))):
        raise SystemExit(f'output folder {os.path.dirname(os.path.abspath(out))} does not exist')
    for keep in (a.image, sidecar_path(a.image), resolve_sidecar(a.image)[0]):   # a legacy sidecar too
        if os.path.exists(out) and os.path.exists(keep) and os.path.samefile(out, keep):
            raise SystemExit(f'refusing to overwrite {keep}: choose another -o')
    managed = not a.output or getattr(a, 'managed_output', False)
    if not managed and os.path.lexists(out) and not getattr(a, 'overwrite', False):
        raise SystemExit(f'{out} already exists: choose another -o, or add --overwrite to replace it '
                         '(the default name IMAGE_atlas….ext is replaced without asking)')
    if managed and os.path.lexists(out):
        # the default name is replaced without asking, EXCEPT when it is actually owned by a different source
        # (an export from before default names were disambiguated, or two images that still collide by chance):
        # overwriting that one would destroy another photo's export, not refresh this one's own
        owner = export_owner(out)
        if owner is not None and os.path.abspath(owner) != os.path.abspath(a.image):
            raise SystemExit(f'{out} already exists and belongs to a different source image ({owner}); '
                             'choose -o to pick another name')
        try:
            with open(_export_manifest_path(out)) as f:
                record = json.load(f)
            sig = record.get('output_signature')
            ours = owner is not None and isinstance(sig, dict) and sig.get('sha256') == image_signature(out)['sha256']
        except (OSError, ValueError, AttributeError):
            ours = False
        if not ours:
            raise SystemExit(f'{out} is unowned or has changed. Choose another name with -o or explicitly use --overwrite.')
    return fmt, out


def parse_ints(text, n, what):
    try:
        v = [int(p) for p in text.replace('x', ',').replace('X', ',').split(',')]
    except ValueError:
        v = []
    if len(v) != n:
        raise SystemExit(f'{what}: expected {n} whole numbers, got "{text}"')
    return v


def parse_layers(text):
    if text is None:
        return set() if ts.get('LUNARATLAS_LAYERS') == ['none'] else set(ts.get('LUNARATLAS_LAYERS'))
    names = {v.strip().lower() for v in text.split(',') if v.strip()}
    if names == {'none'}:
        return set()
    unknown = names - set(LAYERS)
    if unknown:
        raise SystemExit(f"--layers: unknown {', '.join(sorted(unknown))} (use {','.join(LAYERS)} or none)")
    return names


# ---------------------------------------------------------------- what an export shows: shared with the dialog's plan
def export_region(a, geo, W, H, feats):
    """(x0, y0, w, h) of the view an export shows, in px of the (turned) picture, cut to it. feats: the projected
    features, or a function giving them (only --around needs them)."""
    if a.around:
        sw, sh = parse_ints(a.size, 2, '--size')
        f = find_feature(feats() if callable(feats) else feats, a.around)
        if a.fit and f['diam'] > 0:                            # the view follows the feature's own size
            w0 = sw
            sw = max(600, int(round(2.2 * f['diam'] / R_MOON * geo.radius_px)))
            sh = max(1, int(round(sw * sh / max(w0, 1))))
        elif a.fit:
            log(f"{f['name']} has no diameter in the gazetteer: using --size")
        if f['z'] < 0.1:
            raise SystemExit(f"{f['name']} is {'at the limb' if f['z'] > 0 else 'on the far side'}: nothing to show around it")
        x0, y0 = int(round(f['x'] - sw / 2)), int(round(f['y'] - sh / 2))
    elif a.region:
        x0, y0, sw, sh = parse_ints(a.region, 4, '--region x,y,w,h')
    else:
        x0, y0, sw, sh = 0, 0, W, H
    xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + sw), min(H, y0 + sh)
    if xb <= xa or yb <= ya:
        raise SystemExit(f'the view (x {x0} y {y0}, {sw} x {sh} px) lies outside the {W} x {H} px image')
    return xa, ya, xb - xa, yb - ya


def export_fonts(a, edits):
    """The export's Fonts: --font, else the viewer's choice saved with the photo (never downloaded: someone else's
    sidecar must not start a download; an unavailable one falls back), else the default. Sets a.font."""
    style = edits.get('style')
    style_font = style.get('font') if isinstance(style, dict) else None
    from_sidecar = not a.font and isinstance(style_font, str)
    a.font = str(a.font or (style_font if isinstance(style_font, str) else None) or ts.get('LUNARATLAS_FONT') or DEFAULT_FONT)
    try:
        return Fonts(a.font, log, download=not from_sidecar)
    except SystemExit as e:
        if not from_sidecar:
            raise
        log(f'{e}; using {DEFAULT_FONT}')
        a.font = DEFAULT_FONT
        return Fonts(a.font, log)


PlacedCard = namedtuple('PlacedCard', 'card layout x y pointer')    # an On photo card in output px; pointer (x, y) or None


def plan_cards(a, fmt, edits, fonts, region, turn=None):
    """The fact cards an export of this view draws, and the output size they make: dict(plan (atlas_render.plan_panel),
    photo=[PlacedCard] in output px, next=[(card, layout)] in their saved order, left_out=[(card, reason)],
    notes=[(card, what the export does with it that the editor does not show)], log=[lines]). An On photo card follows
    the crop, the scale and the north-up turn (upright, about its centre); one that would not fit wholly in the view is
    left out rather than cut, and a pointer whose end leaves the view is dropped. Cards are not drawn in SVG or
    transparent exports (this version), nor with --no-knowledge-cards. ValueError when the cards cannot fit within
    --max-size."""
    x0, y0, sw, sh = region
    cards, layout = clean_knowledge_cards(edits.get('knowledge_cards'), edits.get('knowledge_layout'))
    out = dict(photo=[], next=[], left_out=[], notes=[], log=[])
    on = bool(getattr(a, 'knowledge_cards', True)) and draws_cards(fmt, getattr(a, 'overlay', False))
    if cards and not on:
        why = ('the Knowledge cards option is off' if not getattr(a, 'knowledge_cards', True)
               else 'SVG and transparent exports do not have them in this version')
        out['log'].append(f'{len(cards)} fact card{"s" if len(cards) > 1 else ""} not drawn: {why}')
        cards = []
    lay = {c['id']: card_layout(c, fonts, a.font_scale) for c in cards}
    by_id = {c['id']: c for c in cards if c['placement'] == 'next'}
    out['next'] = [(by_id[i], lay[i]) for i in layout['next_order'] if i in by_id]
    P = out['plan'] = plan_panel([L for _, L in out['next']], sw, sh, a.scale or 1.0, a.max_size,
                                 getattr(a, 'card_panel', 'auto') or 'auto', a.font_scale)
    sx, sy = P['ow'] / sw, P['oh'] / sh
    photo = [c for c in cards if c['placement'] == 'photo']
    if turn is not None and photo:
        photo = transform_edits(dict(knowledge_cards=photo), *turn,
                                card_size=lambda c: (lay[c['id']]['W'] / sx, lay[c['id']]['H'] / sy))['knowledge_cards']
    to_out, _ = view_mapper((x0, y0, (sx, sy), P['ow'], P['oh']))
    for c in photo:
        L, name = lay[c['id']], f"“{c['feature']} · {c['label']}”"
        X, Y = (float(v) for v in to_out(c['x'], c['y']))
        if X < 0 or Y < 0 or X + L['W'] > P['ow'] or Y + L['H'] > P['oh']:
            out['left_out'].append((c, 'part of it falls outside this view'))
            out['log'].append(f'fact card {name} left out: part of it falls outside this view')
            continue
        ptr = None
        if 'pointer' in c:
            px, py = (float(v) for v in to_out(c['pointer']['x'], c['pointer']['y']))
            if 0 <= px <= P['ow'] and 0 <= py <= P['oh']:
                ptr = (px, py)
            else:
                out['notes'].append((c, 'what it points at is outside this view, so it has no pointer'))
                out['log'].append(f'fact card {name}: what it points at is outside this view, so it has no pointer')
        out['photo'].append(PlacedCard(c, L, X, Y, ptr))
    return out


def export_info(a, geo, view, fonts, edits):
    """(lines, labels, box in output px, title) of the info block an export of this view draws; None with --no-info.
    The title is --title, else the one saved with the photo."""
    if not a.info:
        return None
    from atlas_ephem import capture_time as taken_at, phase_text
    taken = taken_at(a.image)
    title = clean_title(a.title) if a.title is not None else clean_title(edits.get('title'))
    lines, labels, box = info_block(geo, view, fonts, a.font_scale, date=capture_time(a.image), optics=optics_text(a.image),
                                    sky=phase_text(taken) if taken else None, title=title)
    return lines, labels, box, title


def clear_of_info(cards, box, ow, oh, gap):
    """plan_cards()'s On photo cards moved off the info block (box, output px) where that is practical: up, or to the
    right, whichever is the shorter way that keeps the whole card in the ow x oh view (the block sits at the bottom
    left). A card with no room to move stays where it is. Either way a note and a log line say so."""
    bx0, by0, bx1, by1 = box
    for i, p in enumerate(cards['photo']):
        W, H = p.layout['W'], p.layout['H']
        if p.x >= bx1 or p.x + W <= bx0 or p.y >= by1 or p.y + H <= by0:
            continue
        ways = [(x, y) for x, y in ((p.x, by0 - gap - H), (bx1 + gap, p.y)) if x >= 0 and y >= 0 and x + W <= ow and y + H <= oh]
        def free(pos):
            x, y = pos
            return all(j == i or x + W <= q.x or y + H <= q.y or
                       q.x + q.layout['W'] <= x or q.y + q.layout['H'] <= y
                       for j, q in enumerate(cards['photo']))
        ways = list(filter(free, ways))
        if ways:
            x, y = min(ways, key=lambda w: abs(w[0] - p.x) + abs(w[1] - p.y))
            cards['photo'][i] = p._replace(x=x, y=y)
            note = 'moved clear of the info block'
        else:
            note = 'it covers the info block: there is no room to move it clear in this view'
        cards['notes'].append((p.card, note))
        cards['log'].append(f"fact card “{p.card['feature']} · {p.card['label']}”: {note}")


def fact_line(card):
    """A card as one line of text, for the export's own metadata."""
    cites = '; '.join(f"{card_cite(s, card)} {s['url']}" for s in card['sources'])
    return f"{card['feature']} · {card['label']}: {card['text']} — {cites}" + (' (no longer current)' if card_stale(card) else '')


SOURCES_SCHEMA = 'lunaratlas.export-sources/1'


def sources_path(out):
    """The export's companion list of the fact cards in it, with their full source addresses: named after the whole
    output name, extension included (moon.tif -> moon.tif_sources.json), as its manifest is, so exports of one photo in
    several formats each keep their own."""
    return out + '_sources.json'


def write_sources(image, out, cards):
    """Write sources_path(out) for the cards an export draws, before its manifest (which records it): dict(file, sha256),
    or None when it draws none -- an earlier export's list beside it is then removed, as it would describe cards this
    one does not have."""
    path = sources_path(out)
    drawn = [(p.card, 'on the photo') for p in cards['photo']] + [(c, 'next to the photo') for c, _ in cards['next']]
    if not drawn:
        try:
            with open(path, encoding='utf-8') as fh:
                ours = json.load(fh).get('schema') == SOURCES_SCHEMA
        except (OSError, ValueError, AttributeError):
            ours = False
        if ours:
            try:
                os.remove(path)
            except OSError:
                pass
        return None
    from atlas_ephem import capture_time as taken_at
    taken = taken_at(image)

    def record(c, where):
        r = dict(id=c['id'], where=where, feature=c['feature'], iau_id=c['iau_id'], reference=c['ref'], label=c['label'],
                 text=c['text'], knowledge_bundle=c['bundle'],
                 sources=[dict({'id': s['id']} if 'id' in s else {}, publisher=s.get('publisher'), title=s['title'],
                               url=s['url']) for s in c['sources']])
        if 'value' in c:
            r['value'] = c['value']
        if c.get('reviewed'):
            r['article_reviewed'] = c['reviewed']
        if c.get('snapshot'):
            r['gazetteer_snapshot'] = c['snapshot']
        if isinstance(c.get('checked'), dict):
            r['last_checked'] = dict(knowledge_bundle=c['checked']['bundle'], current=c['checked']['current'])
        return r
    doc = dict(schema=SOURCES_SCHEMA, export=os.path.basename(out), photo=os.path.basename(image),
               photo_captured=f'{taken:%Y-%m-%dT%H:%M:%S}Z' if taken else None,
               note='Each card carries a copy of its text and sources as they were when it was added in LunarAtlas. '
                    'photo_captured is when your photo was taken; dates in the sources are their own.',
               cards=[record(c, w) for c, w in drawn],
               left_out=[dict(id=c['id'], feature=c['feature'], label=c['label'], reason=why) for c, why in cards['left_out']])
    data = json.dumps(doc, ensure_ascii=False, indent=1).encode('utf-8')

    def put(tmp):
        with open(tmp, 'wb') as fh:
            fh.write(data)
    write_atomic(path, put)
    return dict(file=os.path.basename(path), sha256=hashlib.sha256(data).hexdigest())


def refuse_too_large(P):
    """SystemExit when the whole output (photo and card panel, plan_panel's W x H) is over MAX_OUTPUT_PIXELS: checked by
    the export before it allocates anything, and by export_plan, so the dialog says so instead of showing a size."""
    try:
        check_size(P['W'], P['H'])
    except ValueError as exc:
        raise SystemExit(f'the export would be too large: {exc}') from None
    if P['W'] * P['H'] > MAX_OUTPUT_PIXELS:
        raise SystemExit(f"the export would be {P['W']} x {P['H']} px{' with its fact cards' if P['side'] else ''}, more "
                         'than this computer is allowed to make in one go: choose a smaller scale or a smaller view')


def export_arguments(argv):
    """`export IMAGE …` arguments parsed as the export command parses them (the viewer's dialog plans with these)."""
    p = argparse.ArgumentParser(prog='lunaratlas.py export', add_help=False)
    p.add_argument('image')
    add_export_options(p)
    p.add_argument('--time')
    add_exif_time(p)
    return p.parse_args(argv)


def export_plan(a):
    """What cmd_export(a) would make, without reading the photo's pixels (the sidecar has its size): for the viewer's
    export dialog, so its size preview is the exporter's own. dict(width, height, photo=[w, h], side, note, kept,
    cards=dict(photo, next), left_out=[dict(id, feature, label, reason)], log). SystemExit or ValueError with the reason."""
    fmt = a.format or ts.get('LUNARATLAS_FORMAT')
    geo, side = load_geo(a.image)
    if geo is None or not isinstance(side, dict) or not side.get('width') or not side.get('height'):
        raise SystemExit(f'{os.path.basename(a.image)} is not positioned')
    W, H = int(side['width']), int(side['height'])
    turn = None
    supported(side)
    if a.north_up:
        geo, turn, W, H = north_up_turn(geo, W, H)
    region = export_region(a, geo, W, H, lambda: project(load_features(lambda *x: None, sites=True), geo))
    edits = side.get('edits') if isinstance(side.get('edits'), dict) else {}
    fonts = export_fonts(a, edits)
    cards = plan_cards(a, fmt, edits, fonts, region, turn)
    P = cards['plan']
    refuse_too_large(P)
    info = export_info(a, geo, (region[0], region[1], (P['ow'] / region[2], P['oh'] / region[3]), P['ow'], P['oh']), fonts, edits)
    if info:
        clear_of_info(cards, info[2], P['ow'], P['oh'], 8 * a.font_scale)
    told = lambda pairs, key: [dict(id=c['id'], feature=c['feature'], label=c['label'], **{key: why}) for c, why in pairs]   # noqa: E731
    return dict(width=P['W'], height=P['H'], photo=[P['ow'], P['oh']], side=P['side'], note=P['note'],
                kept=round(P['kept'], 4), cards=dict(photo=len(cards['photo']), next=len(cards['next'])),
                # where each On photo card is drawn, in output px: the dialog's preview shows the exporter's own places
                placed=[dict(id=p.card['id'], x=round(p.x, 2), y=round(p.y, 2),
                             pointer=[round(v, 2) for v in p.pointer] if p.pointer else None) for p in cards['photo']],
                left_out=told(cards['left_out'], 'reason'), notes=told(cards['notes'], 'note'), log=cards['log'])


def cmd_export(a):
    for name, v in (('--scale', a.scale), ('--font-scale', a.font_scale), ('--min-size', a.min_size)):
        if v is not None and not (math.isfinite(v) and v > 0):
            raise SystemExit(f'{name} must be a positive number')
    # the command line skipped the same bound .env/the environment already enforce for this setting (an absurd
    # --font-scale sized every glyph off the canvas and crashed with a bare OSError from the font sizing call)
    fs_spec = ts.BY_KEY['LUNARATLAS_FONT_SCALE']
    if not ts._in_range(fs_spec, a.font_scale):
        raise SystemExit(f'--font-scale must be {ts.range_text(fs_spec)}')
    if a.scale is not None and a.scale > 1.0 + 1e-9:
        raise SystemExit('--scale above 1 would upscale beyond the captured resolution; not allowed')
    if a.max_size is not None and a.max_size < 1:
        raise SystemExit('--max-size must be at least 1 px')
    if not 0 <= a.quality <= 100:
        raise SystemExit('--quality must be 0 to 100')
    if a.around is not None and not a.around.strip():          # before locating, downloading, or writing output
        raise SystemExit('--around needs a feature name')      # (bugs-overview BUG-17): a blank one must not
                                                                 # silently export around whatever feature sorts first
    if getattr(a, 'overlay', False) and (a.format == 'jpg' or (a.output or '').lower().endswith(('.jpg', '.jpeg'))):
        raise SystemExit('--overlay is transparent: use a PNG or TIFF (a JPEG has no transparency)')
    if a.north_up and a.region:
        raise SystemExit('--north-up shows the whole picture or --around; --region counts pixels of the picture as it was taken')
    fmt, out = output_plan(a)
    layers = parse_layers(a.layers)
    if not a.lettered:
        layers.discard('lettered')
    if not a.landing:
        layers.discard('landing')
    if a.around:
        sw, sh = parse_ints(a.size, 2, '--size')
    elif a.region:
        x0, y0, sw, sh = parse_ints(a.region, 4, '--region x,y,w,h')
    if (a.around or a.region) and (sw < 1 or sh < 1):
        raise SystemExit('the view width and height must be at least 1 px')

    preflight(a.image)
    initial = image_signature(a.image)
    geo = geometry(a.image, force=a.force, when=when_of(a))
    current_geo, side = load_geo(a.image)
    if current_geo is None or initial != image_signature(a.image):
        raise SystemExit('The source changed during positioning. Reopen the photo.')
    supported(side)
    geo = current_geo
    catalogue = load_features(log, sites=True)
    if a.rims:
        import atlas_maria
        atlas_maria.load_outlines([f['name'] for f in catalogue if f['cls'] == 'area'], log)
    a.render_fingerprint = _export_fingerprint(a.image, side, _effective_export_options(a, fmt, a.image))
    raw = cv_imread(a.image, cv2.IMREAD_UNCHANGED)
    if raw is None:
        raise SystemExit(f'cannot read {a.image}')
    if raw.ndim == 3:                     # a mono photo (the usual lunar capture) stays 2-D as long as possible:
        raw = raw[..., :3]               # light_levels and north_up both take either; only what draw() marks up
                                          # (the cropped, resized output) is ever turned into three channels
    if raw.dtype not in (np.uint8, np.uint16):          # float data (0–1, or already 0–65535) -> 16-bit
        kind, f32 = raw.dtype, raw.astype(np.float32)
        top = float(np.nanmax(f32)) if f32.size else 0.0
        raw = (np.clip(np.nan_to_num(f32) * (65535.0 if top <= 1.5 else 1.0), 0, 65535) + 0.5).astype(np.uint16)
        log(f'{kind} input converted to 16-bit ({"0–1" if top <= 1.5 else "0–65535"} scale)')
    H, W = raw.shape[:2]
    feats = project(catalogue, geo)      # all features can be looked up; layers filter labels
    light = light_levels(raw, geo, feats, [(f['x'], f['y']) for f in feats])   # night side, from the whole image
    quality = (load_geo(a.image)[1] or {}).get('quality')
    if isinstance(quality, dict) and quality.get('closeup'):
        # a close-up has no sky to compare brightness with: the Sun's elevation from the capture time decides
        light = sun_elevation_light(a.image, feats)
    turn, old_geo, old_feats = None, None, None
    if a.north_up:
        _, _, rw, rh = north_up_turn(geo, W, H)
        try:
            check_size(rw, rh)
            check_space(out, rw * rh, copies=5)
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
    if a.north_up:                                             # after the night side is known: the corners are black
        old_geo, old_feats = geo, feats                        # kept for transform_edits' moved-label anchors below
        raw, geo, turn = north_up(raw, geo)
        H, W = raw.shape[:2]
        feats = project(feats, geo)
        log(f'turned so that north is up and east right: {W} x {H} px')

    x0, y0, sw, sh = export_region(a, geo, W, H, feats)
    edits = (load_geo(a.image)[1] or {}).get('edits')
    edits = edits if isinstance(edits, dict) else {}
    fonts = export_fonts(a, edits)
    try:
        cards = plan_cards(a, fmt, edits, fonts, (x0, y0, sw, sh), turn)
    except ValueError as e:
        raise SystemExit(str(e)) from None
    P = cards['plan']
    scale, ow, oh = P['scale'], P['ow'], P['oh']
    log(f'view: x {x0} y {y0}, {sw} x {sh} px source -> {ow} x {oh} px output (scale {scale:.3f})')
    for line in cards['log']:
        log(line)
    if P['side']:
        log(f"{len(cards['next'])} fact cards {P['side']} the photo: {P['W']} x {P['H']} px in all"
            + (f" ({P['note']})" if P['note'] else ''))
    refuse_too_large(P)

    try:
        check_space(out, P['W'] * P['H'], copies=10 if a.overlay else 6, output=True)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    vw = (x0, y0, (ow / sw, oh / sh), ow, oh)
    families = {a.font: fonts}
    if turn is not None:
        # moved labels: resolve each one's absolute on-screen position under the SAME fonts/min-size/font-scale/
        # layers this export actually uses, before and after the turn, so the stored {dx, dy} is transformed as
        # the point it represents rather than rotated in place (bugs-overview BUG-10)
        old_by_name = {f['name']: f for f in old_feats}
        new_by_name = {f['name']: f for f in feats}
        anchors = {}
        for name, v in (edits.get('labels') or {}).items():
            if not (isinstance(v, dict) and 'dx' in v):
                continue
            of, nf = old_by_name.get(name), new_by_name.get(name)
            if of is None or nf is None:
                continue
            anchors[name] = (label_anchor(of, old_geo, fonts, a.min_size, a.font_scale, layers, a.rims),
                             label_anchor(nf, geo, fonts, a.min_size, a.font_scale, layers, a.rims))
        # the cards were turned by plan_cards, upright about their centres
        edits = transform_edits({k: v for k, v in edits.items() if not k.startswith('knowledge_')}, *turn, anchors=anchors)

    def fonts_for(family):
        family = family or a.font
        if family not in families:
            try:
                families[family] = Fonts(family, log, download=False)        # drawings' fonts come from the sidecar
            except SystemExit as e:                  # an unavailable font never stops an export
                log(f'{e}; using {a.font}')
                families[family] = fonts
        return families[family]
    over_lines, over_labels, reserved = [], [], []
    if a.drawings and isinstance(edits.get('shapes'), list) and edits['shapes']:
        shadows = any(isinstance(sh, dict) and sh.get('shadow') for sh in edits['shapes'])
        sl, st = shapes_overlay(edits['shapes'], geo, vw, fonts_for, a.font_scale,
                                sun=subsolar_unit(a.image) if shadows else None)
        over_lines += sl
        over_labels += st
        reserved += [box_of(l) for l in st]
        log(f"{len(edits['shapes'])} of your drawings")
    title = None
    info = export_info(a, geo, vw, fonts, edits)
    if info:
        il, it, box, title = info
        if title:
            log(f'title: {title}')
        over_lines += il
        over_labels += it
        reserved.append(box)
        logged = len(cards['log'])
        clear_of_info(cards, box, ow, oh, 8 * a.font_scale)        # the On photo cards avoid it where practical
        for line in cards['log'][logged:]:
            log(line)
    reserved += [(p.x - 4, p.y - 4, p.x + p.layout['W'] + 4, p.y + p.layout['H'] + 4) for p in cards['photo']]   # names avoid the cards
    grid_lines, grid_labels = grid_overlay(geo, vw, fonts, a.font_scale) if a.grid else ([], [])
    reserved += [box_of(l) for l in grid_labels]
    crowded = []
    labels = layout(feats, geo, vw, fonts, min_px=a.min_size, font_scale=a.font_scale,
                    rims=a.rims, night=a.night, light=light, layers=layers,
                    hidden=edits.get('hidden', ()), overrides=edits.get('labels'), reserved=reserved,
                    colours=_resolve_colours(a.image), crowded=crowded)
    log(f'{len(labels)} labels placed' + (f" ({len(edits.get('hidden', []))} hidden in the viewer)" if edits.get('hidden') else ''))
    if crowded:                                 # large enough for a name, but every place for it was taken
        log(f"{len(crowded)} more names had no free place ({', '.join(crowded[:4])}{', …' if len(crowded) > 4 else ''}): "
            'a larger output, a closer view, or moving a name in the viewer makes room')
    mare_lines = mare_outline_lines(feats, labels, geo, vw, a.font_scale) if a.rims else []

    def mark_up(img):
        draw(img, grid_labels, fonts, a.font_scale, lines=grid_lines)
        draw(img, labels, fonts, a.font_scale, lines=mare_lines)
        draw(img, over_labels, fonts, a.font_scale, lines=over_lines)
        for p in cards['photo']:                             # the fact cards on top of everything
            draw_card(img, p.card, p.layout, p.x, p.y, fonts, a.font_scale, p.pointer)
        return img
    if fmt == 'svg':          # the markings alone, as vector graphics: nothing is drawn into pixels
        svg = svg_overlay([(grid_labels, grid_lines), (labels, mare_lines), (over_labels, over_lines)], ow, oh, fonts, a.font_scale)
        def write_svg(tmp):
            with open(tmp, 'w', encoding='utf-8') as fh:
                fh.write(svg)
        publish_export(a, fmt, out, cards, write_svg)
        log(f'wrote {out} ({os.path.getsize(out) / 1e6:.1f} MB, vector: the markings to lay over the photo)')
        return
    if a.overlay:             # the markings alone: drawn over black and over white, the difference is their alpha
        img = overlay_rgba(mark_up(np.zeros((oh, ow, 3), np.uint16)), mark_up(np.full((oh, ow, 3), 65535, np.uint16)))
    else:
        view = raw[y0:y0 + sh, x0:x0 + sw]
        img = view if (ow, oh) == (sw, sh) else cv2.resize(view, (ow, oh), interpolation=cv2.INTER_AREA)
        if img.ndim == 2:     # draw() marks up in colour: only the (already cropped and resized) output needs it
            img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
        if fmt == 'jpg':      # 16-bit -> 8-bit keeps your tonality (value / 257)
            img = cv2.convertScaleAbs(img, alpha=1 / 257.0) if img.dtype == np.uint16 else img
        else:
            img = img.astype(np.uint16) * 257 if img.dtype == np.uint8 else img   # drawn in place: raw is not reused
        mark_up(img)
        if P['side']:         # the Next to photo cards: a panel below or beside the photo, the photo's pixels untouched
            white = 65535 if img.dtype == np.uint16 else 255
            whole = np.empty((P['H'], P['W'], 3), img.dtype)
            whole[:] = [round(c / 255 * white) for c in PANEL_RGB[::-1]]
            whole[:oh, :ow] = img
            for (c, L), (X, Y) in zip(cards['next'], P['spots']):
                draw_card(whole, c, L, X, Y, fonts, a.font_scale)
            img = whole
    log(('overlay drawn, transparent' if a.overlay else 'labels drawn') + (' · lat/lon grid' if grid_lines else '')
        + (' · info block' if a.info else '') + (f" · {len(cards['photo']) + len(cards['next'])} fact cards" if cards['photo'] or cards['next'] else ''))

    params = {'jpg': [cv2.IMWRITE_JPEG_QUALITY, a.quality], 'png': [cv2.IMWRITE_PNG_COMPRESSION, 3]}.get(fmt, [cv2.IMWRITE_TIFF_COMPRESSION, 1])

    meta = export_metadata(a.image, geo, (x0, y0, sw, sh), scale, [feats[l['feature']] for l in labels],
                           title if a.info else clean_title(a.title) if a.title is not None else clean_title(edits.get('title')))
    meta['facts'] = [fact_line(p.card) for p in cards['photo']] + [fact_line(c) for c, _ in cards['next']]

    def write(tmp):                                  # through a temporary file: an export never appears half written
        if not cv_imwrite(tmp, img, params):
            raise OSError('the image encoder refused it')
        if not embed_metadata(tmp, meta):            # an unusual file (a BigTIFF) is written without it, never refused
            log('metadata: not added to this kind of file')
    meta['sources_file'] = os.path.basename(sources_path(out))
    if fmt == 'jpg' and meta['facts']:
        from atlas_meta import xmp_packet
        if len(xmp_packet(meta)) > 65504:
            log('JPEG metadata limit reached. Full citations are in ' + meta['sources_file'])
    publish_export(a, fmt, out, cards, write)
    log(f'wrote {out} ({os.path.getsize(out) / 1e6:.1f} MB)')


def mare_outline_lines(feats, labels, geo, view, font_scale=1.0):
    """The real outlines (atlas_maria) of the maria, lakes and marshes whose names are in this export, in output px,
    drawn as the crater rims are (--rims)."""
    from atlas_maria import load_outlines, project_outlines
    from atlas_render import STYLE, view_mapper
    named = {feats[l['feature']]['name'] for l in labels if feats[l['feature']]['cls'] == 'area'}
    if not named:
        return []
    outl = project_outlines(load_outlines(sorted(f['name'] for f in feats if f['cls'] == 'area'), log), geo, named)
    to_out, _ = view_mapper(view)
    lines = []
    for runs in outl.values():
        for run in runs:
            p = np.asarray(run, float)
            lines.append(dict(pts=np.stack(to_out(p[:, 0], p[:, 1]), 1), colour=STYLE['colours']['rim'],
                              width=max(1.0, font_scale)))
    if lines:
        log(f'{len(outl)} mare outlines')
    return lines


def overlay_rgba(on_black, on_white):
    """The markings alone, as 16-bit BGRA, from the same markings drawn over black and over white: over black a pixel
    is c·a, over white c·a + (1 - a), so a = 1 - (white - black) and c = black / a. Exact for every shade and soft
    shadow draw() makes, with no second drawing code to keep in step."""
    b, w = on_black.astype(np.float64) / 65535, on_white.astype(np.float64) / 65535
    alpha = np.clip(1 - (w - b).mean(axis=2), 0, 1)
    colour = np.where(alpha[..., None] > 1e-4, b / np.maximum(alpha[..., None], 1e-4), 0)
    out = np.dstack([np.clip(colour, 0, 1), alpha]) * 65535 + 0.5
    return out.astype(np.uint16)


def export_metadata(image, geo, box, scale, named, title=None):
    """What an export says about itself (atlas_meta): the capture time, a description, the names in the picture as
    keywords (the largest first), and where on the Moon its centre is, at what scale and turned how."""
    from atlas_ephem import capture_time as taken_at, phase_text
    x0, y0, sw, sh = box
    la, lo, ok = geo.to_latlon(x0 + sw / 2, y0 + sh / 2)
    taken = taken_at(image)
    desc = 'Lunar features named with LunarAtlas (IAU nomenclature, USGS Gazetteer of Planetary Nomenclature)'
    if taken:
        desc += f'; {phase_text(taken)}'
    seen, names = set(), []
    for f in sorted(named, key=lambda f: -f['diam']):
        if f['name'] not in seen:
            seen.add(f['name']); names.append(f['name'])
    moon = dict(centreLat=round(float(la), 4) if ok else None, centreLon=round(float(lo), 4) if ok else None,
                kmPerPixel=round(geo.km_per_px / scale, 5), northAngle=round(float(geo.north_angle), 2),
                mirrored=bool(geo.mirrored), source=os.path.basename(image))
    return dict(title=title, description=desc, keywords=['Moon'] + names, tool='LunarAtlas',
                created=f'{taken:%Y-%m-%dT%H:%M:%S}Z' if taken else None, moon=moon)


# ---------------------------------------------------------------- one photo's edits on another
CARRY = ('names', 'drawings', 'style')          # what copy-edits can carry: hidden/restyled names, drawings, the look


def _carry_point(src, dst, x, y):
    """A source image point in the destination image, through the Moon: (x, y), or None when it is off either disk."""
    la, lo, ok = src.to_latlon(x, y)
    if not ok:
        return None
    X, Y, z = dst.to_image(la, lo)
    return (float(X), float(Y)) if float(z) > 0 else None


def _local_map(src, dst, x, y, h=4.0):
    """The 2x2 map from source to destination image px near (x, y) (finite differences), or None."""
    c, ex, ey = (_carry_point(src, dst, x + dx, y + dy) for dx, dy in ((0, 0), (h, 0), (0, h)))
    if None in (c, ex, ey):
        return None
    return np.array([[ex[0] - c[0], ey[0] - c[0]], [ex[1] - c[1], ey[1] - c[1]]]) / h


def carry_shape(s, src, dst):
    """One drawing of the source photo in the destination photo, on the same place on the Moon; None when any of it
    falls off the destination's disk. Points are carried exactly; a circle's radius by the local scale; an ellipse or
    a rectangle that the other photo shows turned or mirrored becomes a closed outline, as for --north-up."""
    s = dict(s)
    k = s['kind']
    P = lambda x, y: _carry_point(src, dst, x, y)                                         # noqa: E731
    if k == 'circle':
        c, J = P(s['cx'], s['cy']), _local_map(src, dst, s['cx'], s['cy'])
        if c is None or J is None:
            return None
        s['cx'], s['cy'], s['r'] = c[0], c[1], s['r'] * math.sqrt(abs(np.linalg.det(J)))
    elif k in ('ellipse', 'rect'):
        cx, cy = (s['x0'] + s['x1']) / 2, (s['y0'] + s['y1']) / 2
        J = _local_map(src, dst, cx, cy)
        if J is None:
            return None
        turned = abs(J[0, 1]) + abs(J[1, 0]) > 0.02 * (abs(J[0, 0]) + abs(J[1, 1])) or J[0, 0] < 0 or J[1, 1] < 0
        if not turned:
            a, b = P(s['x0'], s['y0']), P(s['x1'], s['y1'])
            if a is None or b is None:
                return None
            s.update(x0=a[0], y0=a[1], x1=b[0], y1=b[1])
        else:
            t = np.linspace(0, 2 * math.pi, 96, endpoint=False)
            rx, ry = abs(s['x1'] - s['x0']) / 2, abs(s['y1'] - s['y0']) / 2
            src_pts = ([(cx + rx * math.cos(v), cy + ry * math.sin(v)) for v in t] if k == 'ellipse'
                       else [(s['x0'], s['y0']), (s['x1'], s['y0']), (s['x1'], s['y1']), (s['x0'], s['y1'])])
            pts = [P(x, y) for x, y in src_pts]
            if None in pts:
                return None
            s = {key: v for key, v in s.items() if key not in ('x0', 'y0', 'x1', 'y1')}
            s.update(kind='outline', pts=[list(p) for p in pts], closed=True)
    elif k in ('arrow',):
        a, b = P(s['x0'], s['y0']), P(s['x1'], s['y1'])
        if a is None or b is None:
            return None
        s.update(x0=a[0], y0=a[1], x1=b[0], y1=b[1])
    elif k in ('text', 'pin'):
        a = P(s['x'], s['y'])
        if a is None:
            return None
        s['x'], s['y'] = a
    elif k == 'outline':
        pts = [P(x, y) for x, y in s['pts']]
        if None in pts:
            return None
        s['pts'] = [list(p) for p in pts]
    elif k == 'measure':
        a, b = P(s['a']['x'], s['a']['y']), P(s['b']['x'], s['b']['y'])
        if a is None or b is None:
            return None
        s['a'], s['b'] = dict(x=a[0], y=a[1]), dict(x=b[0], y=b[1])
    return s


def carry_edits(src_image, dst_image, what=CARRY, replace=False):
    """The source photo's edits made to fit the destination photo, merged into its own (or replacing them):
    names hidden or restyled (a moved name's offset turned and scaled as the other photo shows it), drawings on the
    same places on the Moon, and the look (layers, colours, font, night side, title). Returns (edits, report)."""
    src_geo, src_side = load_geo(src_image)
    dst_geo, dst_side = load_geo(dst_image)
    for img, g, d in ((src_image, src_geo, src_side), (dst_image, dst_geo, dst_side)):
        if g is None:
            raise SystemExit(f'{os.path.basename(img)} is not positioned yet: locate it first'
                             + (f" ({d['problem']})" if isinstance(d, dict) and d.get('problem') else ''))
    from atlas_view import clean_edits, edits_rev, tile_version
    supported(src_side)
    supported(dst_side)
    base = edits_rev(dst_side), tile_version(dst_image)
    src = clean_edits((src_side or {}).get('edits'))
    own = clean_edits((dst_side or {}).get('edits'))
    out = {} if replace else own
    out.setdefault('shapes', []); out.setdefault('hidden', []); out.setdefault('labels', {}); out.setdefault('style', {})
    # Knowledge cards are not carried until what a card means on another photo has been designed: the source's stay
    # behind, and the destination keeps its own, even with replace (which otherwise starts from an empty record).
    out['knowledge_cards'], out['knowledge_layout'] = own['knowledge_cards'], own['knowledge_layout']
    report = []
    if 'names' in what:
        out['hidden'] = sorted(set(out['hidden']) | set(src['hidden']))
        feats = {f['name']: f for f in project(load_features(lambda *a: None, sites=True), src_geo)}
        for name, ov in src['labels'].items():
            ov = dict(ov)
            if 'dx' in ov and name in feats:                 # the offset, as the other photo shows that direction
                J = _local_map(src_geo, dst_geo, feats[name]['x'], feats[name]['y'])
                if J is None:
                    ov.pop('dx'); ov.pop('dy')
                else:
                    ov['dx'], ov['dy'] = (float(v) for v in J @ [ov['dx'], ov['dy']])
            out['labels'][name] = ov
        report.append(f"{len(src['hidden'])} hidden names, {len(src['labels'])} restyled names")
    if 'drawings' in what:
        moved = [c for c in (carry_shape(sh, src_geo, dst_geo) for sh in src['shapes']) if c is not None]
        out['shapes'] = out['shapes'] + moved
        lost = len(src['shapes']) - len(moved)
        report.append(f"{len(moved)} drawings" + (f' ({lost} not on this photo\'s disk, left out)' if lost else ''))
    if 'style' in what:
        out['style'] = dict(out['style'], **src['style'])
        if src.get('title'):
            out['title'] = src['title']
        report.append('the look' + (' and the title' if src.get('title') else ''))
    out['_base'] = base
    return out, report


def save_carried(dst_image, edits):
    """Write carried edits into the destination's sidecar, as the viewer writes its own; not when they are what it
    already has, so a batch run again leaves a current export current (--skip-existing)."""
    import threading
    from atlas_view import clean_edits, write_edits
    destination = load_geo(dst_image)[1] or {}
    supported(destination)
    supported({'edits': edits})
    old = destination.get('edits')
    same = lambda e: {k: v for k, v in clean_edits(e).items() if k != 'saved'}         # noqa: E731
    if isinstance(old, dict) and same(old) == same(edits):
        return False
    try:
        base, sid = edits.get('_base', (None, None))
        if not write_edits(dst_image, edits, threading.Lock(), base=base, sid=sid)[0]:
            raise SystemExit('Destination changed while copying edits. Review and retry.')
    except ValueError as e:
        raise SystemExit(f'{os.path.basename(dst_image)}: {e}') from None
    return True


def cmd_copy_edits(a):
    what = CARRY if a.what == 'all' else tuple(w.strip() for w in a.what.split(','))
    bad = set(what) - set(CARRY)
    if bad:
        raise SystemExit(f"--what: unknown {', '.join(sorted(bad))} (use all, or a comma list of {','.join(CARRY)})")
    for dst in a.to:
        if os.path.abspath(dst) == os.path.abspath(a.source):
            continue
        edits, report = carry_edits(a.source, dst, what, a.replace)
        save_carried(dst, edits)
        log(f"{os.path.basename(dst)}: {'replaced with' if a.replace else 'added'} {', '.join(report)}")


def align_limit(geo):
    """The landmarks must agree within this (px rms) to be saved without --force: 1 % of the disk radius, at least 5 px."""
    return max(5.0, 0.01 * geo.radius_px)


def parse_landmarks(texts, feats):
    """'NAME@X,Y' each -> [(feature, x, y)]; a name must be one feature (exact, or the only one starting so)."""
    out = []
    for t in texts:
        if '@' not in t:
            raise SystemExit(f'{t}: give a landmark as NAME@X,Y (a feature name, then its x,y in the photo in px)')
        name, xy = t.rsplit('@', 1)
        try:
            x, y = (float(v) for v in xy.split(','))
        except ValueError:
            raise SystemExit(f'{t}: the place must be X,Y in pixels') from None
        hit, others, near = find_matches(feats, name)
        if hit is None:
            raise SystemExit(f'no feature named "{name}"' + (f'; did you mean {", ".join(near)}?' if near else ''))
        if others and hit['name'].lower() != name.strip().lower():
            raise SystemExit(f'"{name}" is more than one feature ({hit["name"]}, {", ".join(o["name"] for o in others[:4])}): '
                             'give the whole name')
        out.append((hit, x, y))
    return out


def align_photo(image, landmarks, when=None):
    """fit_landmarks for (feature, x, y) landmarks, seen from the sub-observer point at the capture time when there is
    one: (Geometry, residuals px, rms px, the capture time used)."""
    from atlas_ephem import capture_time as taken_at, ephemeris
    from atlas_geo import fit_landmarks
    t = when or taken_at(image)
    sub = ephemeris(t) if t else None
    try:
        geo, res, rms = fit_landmarks([(x, y) for _, x, y in landmarks], [(f['lat'], f['lon']) for f, _, _ in landmarks],
                                      sub['sub_obs_lat'] if sub else None, sub['sub_obs_lon'] if sub else None)
    except (ValueError, np.linalg.LinAlgError) as e:
        raise SystemExit(str(e)) from None
    return geo, res, rms, t


def save_aligned(image, geo, landmarks, res, rms, when=None):
    """The fit by hand as the photo's positioning, marked so: the viewer, info and exports say it was set by hand."""
    from atlas_paths import image_size
    width, height = image_size(image)                # the header only
    marks = [dict(name=f['name'], x=round(x, 1), y=round(y, 1), residual_px=round(float(r), 2))
             for (f, x, y), r in zip(landmarks, res)]
    q = dict(manual=True, landmarks=marks, matches=len(marks), rms_px=round(rms, 2), cv_rms_px=round(rms, 2),
             correction_degree=0, seconds=0.0, limb_radius_px=round(geo.radius_px, 1))
    if when is not None:
        q['capture_utc'] = f'{when:%Y-%m-%d %H:%M:%S}'
    line = f'positioned by hand from {len(marks)} landmarks, {rms:.1f} px rms ({rms * geo.km_per_px:.1f} km)'
    return save_geo(image, geo, q, width, height, quality_gate=dict(ok=True, manual=True, line=line))


def cmd_align(a):
    """Position a photo the automatic search refuses, from landmarks: NAME@X,Y for three or more features."""
    feats = load_features(log, sites=True)
    marks = parse_landmarks(a.landmarks, feats)
    geo, res, rms, t = align_photo(a.image, marks, when_of(a))
    log(f"seen from {geo.lat0:+.2f}° {geo.lon0:+.2f}° ({'the capture time' if t else 'assumed zero tilt' if len(marks) == 3 else 'searched: no capture time'}), "
        f"north {geo.north_angle:.1f}° from up, {'mirrored' if geo.mirrored else 'not mirrored'}, disk {2 * geo.radius_px:.0f} px across")
    for (f, x, y), r in zip(marks, res):
        print(f"  {f['name']:<28} x {x:8.1f}  y {y:8.1f}   off by {r:6.2f} px ({r * geo.km_per_px:.2f} km)")
    print(f'  rms {rms:.2f} px ({rms * geo.km_per_px:.2f} km)')
    if not a.save:
        print('  not saved: check the numbers, then run it again with --save')
        return
    limit = align_limit(geo)
    if rms > limit and not a.force:
        raise SystemExit(f'not saved: the landmarks disagree by {rms:.1f} px rms (more than {limit:.1f} px); check the '
                         'names and places, or --force to save it anyway')
    log(f'saved {os.path.basename(save_aligned(a.image, geo, marks, res, rms, t))}: positioned by hand')


def cmd_data(a):
    """The reference data on this computer, and what can be done about it (atlas_data)."""
    import atlas_data as ad
    from atlas_paths import DATA
    if a.refresh_names:
        before, after = ad.refresh_names(log)
        log(f'IAU names: {before or "none"} before, {after} now')
    for key in a.remove or []:
        log(f'{key}: {ad.human(ad.remove(key))} freed (it comes back when it is needed)')
    rows = ad.datasets()
    if a.json:
        print(json.dumps(rows, indent=1))
        return
    width = max(len(r['name']) for r in rows)
    for r in rows:
        state = ad.human(r['bytes']) if r['present'] else 'not downloaded yet'
        print(f"{r['name']:<{width}}  {state:>18}  {r['version'] or ''}")
        print(f"{'':<{width}}  {'':>18}  used for {r['use']}" + ('  [removable]' if r['removable'] else ''))
    print(f"\n{ad.human(sum(r['bytes'] for r in rows))} in all; data in {DATA}")


def batch_images(folder, recursive=False):
    """The photos in a folder, in name order: no hidden files, none of LunarAtlas's own exports (IMAGE_atlas….ext,
    shared with the launcher's recent-photos list as atlas_paths.is_export_name -- bugs-overview BUG-13)."""
    out = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if recursive and not d.startswith('.'))
        for n in sorted(files):
            ext = os.path.splitext(n)[1]
            if ext.lower() in IMAGE_EXT and not n.startswith('.') and not is_export_name(n):
                out.append(os.path.join(root, n))
    return out


def write_results(path, images, results, current=None, done=False):
    """batch --results: the progress as JSON, rewritten after every photo (the app's queue reads it)."""
    if not path:
        return
    rows = [dict(path=img, name=r[0], status=r[1], detail=r[2], seconds=round(r[3], 1)) for img, r in zip(images, results)]
    write_json_atomic(path, dict(total=len(images), done=done, current=current, results=rows,
                                 pending=[os.path.basename(p) for p in images[len(results) + (current is not None):]]))


def cmd_batch(a):
    """Locate and export every photo of a folder (or the photos given), one after the other. A photo that cannot be
    done (damaged, refused by the quality gate, not found) is reported and the others carry on; the exit status is 1
    if any of them failed."""
    paths = a.folder if isinstance(a.folder, list) else [a.folder]
    for p in paths:
        if not os.path.isdir(p) and not (os.path.isfile(p) and os.path.splitext(p)[1].lower() in IMAGE_EXT):
            raise SystemExit(f'{p} is neither a folder nor a TIFF, PNG, JPEG or FITS image')
    if a.edits_from and load_geo(a.edits_from)[0] is None:
        raise SystemExit(f'--edits-from {a.edits_from}: that photo is not positioned yet; locate it first')
    images = [img for p in paths for img in (batch_images(p, a.recursive) if os.path.isdir(p) else [p])]
    if not images:
        raise SystemExit(f'no images (tif, png, jpg, fits) in {" ".join(paths)}')
    base = paths[0] if len(paths) == 1 and os.path.isdir(paths[0]) else None
    results, t_all = [], time.perf_counter()
    results_file = getattr(a, 'results', None)
    for i, image in enumerate(images, 1):
        t0 = time.perf_counter()
        name = os.path.relpath(image, base) if base else os.path.basename(image)
        log(f'[{i}/{len(images)}] {name}')
        write_results(results_file, images, results, current=name)
        one = copy.copy(a)                            # cmd_export fills in a.font from the photo's own edits
        one.image, one.output = image, None
        try:
            if a.locate_only:
                # bugs-overview BUG-11 item 5: --skip-existing here must consult the image's OWN positioning,
                # never an export file (there may not even be one) -- an unrelated export's mtime says nothing
                # about whether this image still needs locating
                if a.skip_existing and load_geo(image)[0] is not None:
                    results.append((name, 'skipped', 'already positioned', 0.0))
                    continue
                geometry(image, force=a.force, when=when_of(one))
                results.append((name, 'located', '', time.perf_counter() - t0))
            else:
                if a.edits_from and os.path.abspath(image) != os.path.abspath(a.edits_from):
                    geometry(image, force=a.force, when=when_of(one))  # positioned first: the edits are carried through it
                    carried, report = carry_edits(a.edits_from, image, CARRY, replace=True)
                    if save_carried(image, carried):
                        log(f"  edits from {os.path.basename(a.edits_from)}: {', '.join(report)}")
                fmt, out = output_plan(one)
                # bugs-overview BUG-11: a published manifest, not an mtime guess -- a saved drawing, a changed
                # font/night/scale/region, or a changed source signature all correctly invalidate it, and a
                # failed or interrupted export (no manifest published) is never mistaken for current
                if a.skip_existing and export_is_current(image, out, one, fmt):
                    results.append((name, 'skipped', f'{os.path.basename(out)} is already current', 0.0))
                    continue
                cmd_export(one)
                results.append((name, 'exported', os.path.basename(out), time.perf_counter() - t0))
        except SystemExit as e:
            msg = str(e.code) if e.code not in (None, 0) else 'stopped'
            results.append((name, 'refused' if msg.startswith('not annotated') else 'failed', msg.splitlines()[0][:160],
                            time.perf_counter() - t0))
            log(f'  {msg}')
        except Exception as e:                        # noqa: BLE001  (an odd file must not end the batch)
            results.append((name, 'failed', f'{e.__class__.__name__}: {e}'[:160], time.perf_counter() - t0))
            log(f'  {results[-1][2]}')
    write_results(results_file, images, results, done=True)
    width = max(len(r[0]) for r in results)
    print(f'\n{"image":<{width}}  {"result":<9} {"seconds":>7}  detail')
    for name, status, detail, secs in results:
        print(f'{name:<{width}}  {status:<9} {secs:7.1f}  {detail}')
    counts = {k: sum(r[1] == k for r in results) for k in ('exported', 'located', 'skipped', 'refused', 'failed')}
    print('\n' + ', '.join(f'{n} {k}' for k, n in counts.items() if n) + f' of {len(results)} in {time.perf_counter() - t_all:.0f} s')
    if counts['failed'] or counts['refused']:
        raise SystemExit(1)


def cmd_view(a):
    from atlas_view import serve
    geo = geometry(a.image, force=a.force, when=when_of(a))
    geo, d = load_geo(a.image)
    if not os.path.isfile(a.image):
        raise SystemExit(f'cannot read {a.image}')
    serve(os.path.abspath(a.image), geo, d, None, port=a.port, open_browser=a.open, log=log)



def cmd_receive(a):
    from atlas_app import receive
    try:
        result = receive(a.image, a.request)
    except (ValueError, OSError, RuntimeError) as exc:
        result = dict(status='failed', error=str(exc))
    print(json.dumps(result), flush=True)
    if result.get('status') not in ('supported', 'accepted', 'ready', 'needs_input'):
        raise SystemExit(1)


def cmd_app(a):
    from atlas_app import run
    run(port=a.port, open_browser=a.open, folder=a.folder, log=log, window=a.window, idle=a.idle_exit,
        ingest=a.ingest)


class SettingsHelp(argparse.ArgumentDefaultsHelpFormatter):
    """--help shows the value in effect (a .env or environment setting included) after each option that has one;
    an option with no default of its own (None) says in its own words what decides it, never "(default: None)"."""

    def _get_help_string(self, action):
        return action.help if action.default is None else super()._get_help_string(action)


def add_exif_time(s):
    s.add_argument('--time-from-exif', action='store_true',
                   help='a photo whose name has no capture time: take it from its EXIF (with its own offset, or --exif-tz)')
    s.add_argument('--exif-tz', metavar='TZ', help='with --time-from-exif: the timezone the camera clock was set to, '
                                                    'UTC or an offset such as +02:00 (the EXIF offset tag wins)')


def add_export_options(s, output=True):
    """The options that shape an export: shared by export and batch."""
    if output:
        s.add_argument('-o', '--output', help='output file (default IMAGE_atlas[_NAME].EXT)')
    s.add_argument('--format', choices=['tiff', 'png', 'jpg', 'svg'],
                   help=f"tiff/png are 16-bit; svg is the markings alone, as vector graphics "
                        f"(default: from -o, else {ts.get('LUNARATLAS_FORMAT')})")
    s.add_argument('--scale', type=float, help='output scale, at most 1 (never upscaled)')
    s.add_argument('--max-size', type=int, default=ts.get('LUNARATLAS_MAX_SIZE') or None, help='longest output side in px (never upscaled)')
    s.add_argument('--region', help='x,y,w,h in source px')
    s.add_argument('--around', metavar='NAME', help='centre the view on a named feature')
    s.add_argument('--size', default=ts.get('LUNARATLAS_AROUND_SIZE'), help='view size in source px for --around')
    s.add_argument('--min-size', type=float, default=ts.get('LUNARATLAS_MIN_SIZE', 24.0, float), help='smallest crater (apparent diameter, output px) that gets a name')
    s.add_argument('--font', help=f'IBM Plex Sans, "Source Sans 3", Roboto (bundled) or any Google Fonts family '
                                  f'(default: the viewer\'s choice, else {ts.get("LUNARATLAS_FONT") or DEFAULT_FONT})')
    s.add_argument('--font-scale', type=float, default=ts.get('LUNARATLAS_FONT_SCALE', 1.0, float), help='label size factor')
    s.add_argument('--night', choices=['hide', 'dim', 'show'], default=ts.get('LUNARATLAS_NIGHT', 'hide'), help='names on the unlit side')
    s.add_argument('--layers', metavar='LIST', help=f"which names: comma list of {','.join(LAYERS)}, or none "
                                                    f"(default: {','.join(ts.get('LUNARATLAS_LAYERS')) or 'none'})")
    s.add_argument('--rims', action=argparse.BooleanOptionalAction, default=ts.get('LUNARATLAS_RIMS'), help='crater outlines')
    s.add_argument('--lettered', action=argparse.BooleanOptionalAction, default=ts.get('LUNARATLAS_LETTERED'), help='lettered satellite craters (Copernicus A, ...)')
    s.add_argument('--landing', action=argparse.BooleanOptionalAction, default=ts.get('LUNARATLAS_LANDING'), help='landing sites')
    s.add_argument('--grid', action=argparse.BooleanOptionalAction, default=ts.get('LUNARATLAS_GRID'), help='lat/lon grid')
    s.add_argument('--drawings', action=argparse.BooleanOptionalAction, default=ts.get('LUNARATLAS_DRAWINGS'), help="the drawings and measurements made in the viewer")
    s.add_argument('--info', action=argparse.BooleanOptionalAction, default=ts.get('LUNARATLAS_INFO'), help='info block (date, optics, scale bar, north arrow)')
    s.add_argument('--knowledge-cards', action=argparse.BooleanOptionalAction, default=ts.get('LUNARATLAS_KNOWLEDGE_CARDS'),
                   help="the fact cards added in the viewer's knowledge panel (not in SVG or --overlay exports)")
    s.add_argument('--card-panel', choices=list(CARD_PANELS), default=ts.get('LUNARATLAS_CARD_PANEL'),
                   help='where the Next to photo fact cards go: auto (the side that keeps more of the photo), below or beside')
    s.add_argument('--title', help='a title at the top of the info block (default: the one set in the viewer\'s export dialog; '
                                   '"" for none)')
    s.add_argument('--quality', type=int, default=ts.get('LUNARATLAS_JPEG_QUALITY', 92, int), help='JPEG quality')
    s.add_argument('--force', action='store_true', help='annotate even if the quality gate refuses the image')
    s.add_argument('--managed-output', action='store_true', help=argparse.SUPPRESS)
    s.add_argument('--overwrite', action='store_true', help='with -o: replace the file if it already exists (the default name is always replaced)')
    s.add_argument('--overlay', action='store_true', help='only the names, drawings, grid and info block, on a transparent '
                                                        'background (PNG or TIFF, 16-bit with alpha): the same size as '
                                                        'the export, to lay over the photo in an editor')
    s.add_argument('--north-up', action='store_true', help='turn the picture so lunar north is up and east right (never mirrored); with the whole picture or --around')
    s.add_argument('--fit', action='store_true', help='with --around: size the view from the feature\'s own diameter (--size gives the shape)')


def main(argv=None):
    # Windows only reaches UTF-16 output through the console; a redirected or piped stdout/stderr falls back to the
    # ANSI code page (cp1252) with strict errors before Python 3.15's UTF-8-by-default (PEP 686), and log/result
    # lines use characters outside it (≈, ″, →): `… > out.txt` or `… | more` would otherwise crash mid-run. The
    # packaged app's own launcher.py already does this for itself; the command line needs it too.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors='replace')
        except AttributeError:            # not a text stream (rare: a custom sys.stdout in an embedding context)
            pass
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    # LunarMosaic asks an installed app this before it hands an image over: an app from before the option leaves
    # with an error (exit 2), one that answers also knows `app --ingest`
    p.add_argument('--version', action='version', version=f"LunarAtlas {app_version() or 'checkout'}")
    sub = p.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('receive', help='receive an immutable LunarMosaic image or report supported handoff formats')
    s.add_argument('image', nargs='?')
    s.add_argument('--request', help='unique delivery ID')
    s.set_defaults(fn=cmd_receive)
    s = sub.add_parser('locate', help='position the image on the Moon (saves IMAGE.atlas.json)')
    s.add_argument('image')
    s.add_argument('--force', action='store_true', help='locate and annotate even if the quality gate refuses the image')
    s.add_argument('--time', metavar='UTC', help='capture time YYYY-MM-DDTHH:MM (UTC) for a close-up whose name has none')
    add_exif_time(s)
    s.add_argument('--setup', metavar='ID', help='a close-up: the setup it was taken with (an id from the equipment)')
    s.add_argument('--any-scale', action='store_true', help='a close-up: search every scale, not the known optics')
    s.add_argument('--ask-equipment', action='store_true', help=argparse.SUPPRESS)      # the app: stop and ask
    s.set_defaults(fn=cmd_locate)
    s = sub.add_parser('info', help='show the saved positioning')
    s.add_argument('image'); s.set_defaults(fn=cmd_info)
    s = sub.add_parser('find', help='where is a named feature in the image')
    s.add_argument('image'); s.add_argument('names', nargs='*', metavar='NAME', help='one or more feature names')
    s.add_argument('--all', action='store_true', help='every feature whose centre is in the picture (with --csv or --json: a table of them)')
    s.add_argument('--layers', metavar='LIST', help=f"with --all: which features, a comma list of {','.join(LAYERS)} (default all)")
    s.add_argument('--time', metavar='UTC', help='capture time YYYY-MM-DDTHH:MM for a file whose name has none (used if it must be located)')
    add_exif_time(s)
    out = s.add_mutually_exclusive_group()
    out.add_argument('--json', action='store_true', help='the answers as JSON')
    out.add_argument('--csv', action='store_true', help='the answers as CSV, one row per name')
    s.set_defaults(fn=cmd_find)
    s = sub.add_parser('view', help='open the image in the browser viewer and editor', formatter_class=SettingsHelp)
    s.add_argument('image')
    s.add_argument('--port', type=int, default=ts.get('LUNARATLAS_VIEW_PORT', 8766, int), help='first port to try (the next free one is used)')
    s.add_argument('--open', action=argparse.BooleanOptionalAction, default=ts.get('LUNARATLAS_VIEW_OPEN'), help='open the browser')
    s.add_argument('--force', action='store_true', help='view even if the quality gate refuses the image')
    s.add_argument('--time', metavar='UTC', help='capture time YYYY-MM-DDTHH:MM for a file whose name has none (used if it must be located)')
    add_exif_time(s)
    s.set_defaults(fn=cmd_view)
    s = sub.add_parser('app', help='browser launcher: pick an image, locate it, view and export it',
                       formatter_class=SettingsHelp)
    s.add_argument('--port', type=int, default=ts.get('LUNARATLAS_VIEW_PORT', 8766, int), help='first port to try (the next free one is used)')
    s.add_argument('--open', action=argparse.BooleanOptionalAction, default=ts.get('LUNARATLAS_VIEW_OPEN'), help='open the browser')
    s.add_argument('--folder', help='work folder for the images and their exports (default ~/Pictures/LunarAtlas)')
    s.add_argument('--window', action=argparse.BooleanOptionalAction, default=None,
                   help='its own app window (needs pywebview) instead of the browser; default: a window when pywebview is installed')
    s.add_argument('--idle-exit', type=float, default=0, metavar='SECONDS',
                   help='browser mode: stop this long after the last page was closed (0 = never)')
    s.add_argument('--ingest', metavar='IMAGE', help='open an image supplied by another local Lunar app; keep its original folder')
    s.set_defaults(fn=cmd_app)
    s = sub.add_parser('export', help='labelled image: 16-bit TIFF / 16-bit PNG / JPEG',
                       formatter_class=SettingsHelp)
    s.add_argument('image')
    add_export_options(s)
    s.add_argument('--time', metavar='UTC', help='capture time YYYY-MM-DDTHH:MM for a file whose name has none (used if it must be located)')
    add_exif_time(s)
    s.set_defaults(fn=cmd_export)
    s = sub.add_parser('align', help='position a photo by hand, from three or more landmarks you name and place')
    s.add_argument('image')
    s.add_argument('landmarks', nargs='+', metavar='NAME@X,Y', help='a feature name and its x,y in the photo, e.g. "Tycho@812,1430"')
    s.add_argument('--save', action='store_true', help='keep the fit as the photo\'s positioning (marked: set by hand)')
    s.add_argument('--force', action='store_true', help='with --save: keep it even if the landmarks disagree more than 1 %% of the radius')
    s.add_argument('--time', metavar='UTC', help='capture time YYYY-MM-DDTHH:MM (UTC) for a file whose name has none')
    add_exif_time(s)
    s.set_defaults(fn=cmd_align)
    s = sub.add_parser('data', help='the reference data on this computer: what, how big, which version; refresh or remove it')
    s.add_argument('--refresh-names', action='store_true', help='fetch the IAU list of names again (USGS updates it)')
    s.add_argument('--remove', action='append', choices=['lola64', 'maria', 'cache'],
                   help='remove optional data to free space (it comes back when it is needed); may be given twice')
    s.add_argument('--json', action='store_true', help='the list as JSON')
    s.set_defaults(fn=cmd_data)
    s = sub.add_parser('copy-edits', help="one photo's edits on others: hidden and restyled names, drawings, the look")
    s.add_argument('source', help='the photo whose edits to copy')
    s.add_argument('to', nargs='+', metavar='PHOTO', help='the photos to copy them to (each positioned already)')
    s.add_argument('--what', default='all', help=f"all (default), or a comma list of {','.join(CARRY)}")
    s.add_argument('--replace', action='store_true', help="replace each photo's own edits instead of adding to them")
    s.set_defaults(fn=cmd_copy_edits)
    s = sub.add_parser('batch', help='locate and export every photo in a folder, or the photos given',
                       formatter_class=SettingsHelp)
    s.add_argument('folder', nargs='+', metavar='FOLDER_OR_PHOTO', help='a folder, or photos, or both')
    s.add_argument('--results', metavar='FILE', help=argparse.SUPPRESS)          # the app's queue: progress as JSON
    s.add_argument('-r', '--recursive', action='store_true', help='the sub-folders too')
    s.add_argument('--skip-existing', action='store_true', help='leave a photo alone whose export is still current (same photo, edits and options); with --locate-only, one that is already positioned')
    s.add_argument('--locate-only', action='store_true', help='only position the photos (their .atlas.json), no export')
    add_exif_time(s)
    s.add_argument('--edits-from', metavar='PHOTO', help="give every photo this photo's edits (hidden and restyled names, "
                                                          "drawings on the same places, the look) in place of its own, "
                                                          "then export it")
    add_export_options(s, output=False)
    s.set_defaults(fn=cmd_batch, time=None)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == '__main__':
    main()

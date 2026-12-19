"""Where every pixel of a lunar image lies on the Moon.

Geometry: selenographic (lat, lon) -> unit sphere -> perspective view from the sub-observer
point (lat0, lon0) -> 2x2 affine + offset into image pixels -> smooth polynomial correction
(stitching / refraction residue). Found automatically by matching the image against the LROC
WAC 643 nm normalized-albedo map rendered in the same geometry.
"""
import hashlib
import functools
import shutil
import http.client
import json
import math
import os
import socket
import stat
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
from atlas_paths import DATA, cv_imread, cv_imwrite, file_lock, publish, temp_beside  # noqa: E402  (lunaratlas/data, or the app's data folder)
R_MOON = 1737.4           # km
DIST = 221.0              # Earth-Moon distance in lunar radii (perspective; 205-234 over the orbit)
PPD = 64                  # reference map pixels per degree
PARTIAL_DISK = 0.5          # less of the disk than this in the frame: partial_pose (with a capture time), not coarse_pose
PARTIAL_SPAN = 20.0         # a limb arc of at least this many degrees is worth trying as a partial limb


class NoUsableLimb(Exception):
    """No usable sunlit limb in the image, or too little terrain evidence to trust a full-disk fit: the three
    recoverable conditions geometry() falls back from to a close-up search (bugs-overview BUG-02). Deliberately
    NOT a SystemExit: a SystemExit from inside locate() (a failed download building the reference map, a disk
    full writing a sidecar, an unreadable image) must still terminate the command normally instead of being
    mistaken for "no limb -- try a close-up", which used to download the LOLA model and search blind before
    failing again for an unrelated reason."""


SIDECAR_SCHEMA = 'lunaratlas.geo/1'
OLD_SCHEMAS = ('moon_atlas.geo/1',)       # the same format, written before the rename; still read
REF_TILES = {'E300N3150': (0, 0), 'E300N0450': (0, 90), 'E300S3150': (60, 0), 'E300S0450': (60, 90)}
REF_URL = 'https://pds.lroc.im-ldi.com/data/LRO-L-LROC-5-RDR-V1.0/LROLRC_2001/EXTRAS/BROWSE/WAC_EMP'
DOWNLOAD_HOSTS = {'pds.lroc.im-ldi.com', 'pds.mcp.nasa.gov', 'pds-geosciences.wustl.edu',
                  'asc-planetarynames-data.s3.us-west-2.amazonaws.com',
                  'api.github.com', 'raw.githubusercontent.com'}                       # the only hosts anything is fetched from
REF_SHA256 = {'E300N3150': '422615a7d4e7707f8be828a3a5b05797d5fbdaf93a374405f2e308aff2c16651',      # fixed archive products:
              'E300N0450': 'aef55c19918daa8b96bcf045b75f589222b0940e0634500decc028776e1d8bbb',
              'E300S3150': '6536e4fa9c3388b095b79bdc030f996df47998e6a870c9aa1a4056f6b103e016',      # anything else is refused
              'E300S0450': '1be84f5edd067d8d8d9ecf34a2ab2bdeb405a61652bc8ac26bbb3aa5073f8ad4'}


# ---------------------------------------------------------------- sphere and projection
def frame(lat0, lon0):
    """Sky-plane axes (east u, north v, towards the observer e) in the Moon body frame."""
    a, b = math.radians(lat0), math.radians(lon0)
    e = np.array([math.cos(a) * math.cos(b), math.cos(a) * math.sin(b), math.sin(a)])
    u = np.array([-math.sin(b), math.cos(b), 0.0])
    return u, np.cross(e, u), e


def unit(lat, lon):
    la, lo = np.radians(lat), np.radians(lon)
    return np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], -1)


def latlon_to_sky(lat, lon, lat0, lon0, D=DIST):
    """Perspective projection onto the plane through the Moon centre (lunar radii).
    Returns x (east), y (north) and z = cos(emission) (visible if > 1/D)."""
    p = unit(lat, lon)
    u, v, e = frame(lat0, lon0)
    z = p @ e
    k = D / (D - z)
    return (p @ u) * k, (p @ v) * k, z


def sky_to_latlon(xs, ys, lat0, lon0, D=DIST):
    """Ray from the observer through the sky-plane point, first hit on the unit sphere."""
    u, v, e = frame(lat0, lon0)
    O = D * e
    d = xs[..., None] * u + ys[..., None] * v - O
    dd = (d * d).sum(-1)
    od = d @ O
    disc = od * od - dd * (D * D - 1.0)
    ok = disc >= 0
    s = (-od - np.sqrt(np.clip(disc, 0, None))) / dd
    p = O + s[..., None] * d
    lat = np.degrees(np.arcsin(np.clip(p[..., 2], -1, 1)))
    lon = np.degrees(np.arctan2(p[..., 1], p[..., 0]))
    return lat, lon, ok


def poly_terms(sx, sy, deg):
    return np.stack([sx ** i * sy ** j for i in range(deg + 1) for j in range(deg + 1 - i)], -1)


class Geometry:
    """image px <-> selenographic lat/lon.

    image = A @ sky + t + correction(sky)   (image y grows downwards; A absorbs scale,
    rotation, mirroring and slight anisotropy; the correction is clamped at radius rmax so it
    never extrapolates beyond the matched area)."""

    def __init__(self, lat0, lon0, A, t, coef=None, deg=0, rmax=0.9, dist=DIST):
        self.lat0, self.lon0 = float(lat0), float(lon0)
        self.A, self.t = np.asarray(A, float), np.asarray(t, float)
        self.deg, self.rmax, self.dist = int(deg), float(rmax), float(dist)
        self.coef = None if coef is None else np.asarray(coef, float)
        self.Ai = np.linalg.inv(self.A)

    # -- basics
    @property
    def radius_px(self):
        return math.sqrt(abs(np.linalg.det(self.A)))

    @property
    def km_per_px(self):
        return R_MOON / self.radius_px

    @property
    def mirrored(self):
        return np.linalg.det(self.A) > 0          # image y points down: an unmirrored view has det < 0

    @property
    def north_angle(self):
        """Direction of lunar north on screen, degrees counter-clockwise from 'up'."""
        n = self.A @ np.array([0.0, 1.0])
        return math.degrees(math.atan2(-n[0], -n[1])) % 360

    def resized(self, sx, sy=None):
        """The same geometry for the image after cv2.resize by (sx, sy): pixel centres map as
        p' = (p + 0.5) * s - 0.5, so a resize is a scale plus a sub-pixel shift."""
        sy = sx if sy is None else sy
        S = np.diag([sx, sy])
        return Geometry(self.lat0, self.lon0, S @ self.A, S @ self.t + 0.5 * np.array([sx, sy]) - 0.5,
                        None if self.coef is None else self.coef * [sx, sy], self.deg, self.rmax, self.dist)

    def without_correction(self):
        return Geometry(self.lat0, self.lon0, self.A, self.t, None, 0, self.rmax, self.dist)

    # -- correction
    def _corr(self, sx, sy):
        if self.coef is None:
            return 0.0, 0.0
        r = np.hypot(sx, sy)
        k = np.where(r > self.rmax, self.rmax / np.maximum(r, 1e-9), 1.0)
        c = poly_terms(sx * k, sy * k, self.deg) @ self.coef
        return c[..., 0], c[..., 1]

    # -- forward / inverse
    def to_image(self, lat, lon):
        sx, sy, z = latlon_to_sky(np.asarray(lat, float), np.asarray(lon, float), self.lat0, self.lon0, self.dist)
        x = self.A[0, 0] * sx + self.A[0, 1] * sy + self.t[0]
        y = self.A[1, 0] * sx + self.A[1, 1] * sy + self.t[1]
        cx, cy = self._corr(sx, sy)
        return x + cx, y + cy, z

    def to_sky(self, x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        xm, ym = x, y
        for _ in range(4 if self.coef is not None else 1):     # fixed point: the correction is small and smooth
            dx, dy = xm - self.t[0], ym - self.t[1]
            sx = self.Ai[0, 0] * dx + self.Ai[0, 1] * dy
            sy = self.Ai[1, 0] * dx + self.Ai[1, 1] * dy
            cx, cy = self._corr(sx, sy)
            xm, ym = x - cx, y - cy
        return sx, sy

    def to_latlon(self, x, y):
        sx, sy = self.to_sky(x, y)
        return sky_to_latlon(sx, sy, self.lat0, self.lon0, self.dist)

    # -- persistence
    def as_dict(self):
        return dict(lat0=self.lat0, lon0=self.lon0, A=self.A.tolist(), t=self.t.tolist(), deg=self.deg,
                    rmax=self.rmax, dist=self.dist, coef=None if self.coef is None else self.coef.tolist())

    @staticmethod
    def from_dict(d):
        """Raises ValueError for anything that is not a usable geometry."""
        try:
            g = Geometry(d['lat0'], d['lon0'], d['A'], d['t'], d.get('coef'), d.get('deg', 0),
                         d.get('rmax', 0.9), d.get('dist', DIST))
        except (KeyError, TypeError, ValueError, np.linalg.LinAlgError) as e:
            raise ValueError(f'invalid geometry: {e!r}') from None
        nterms = (g.deg + 1) * (g.deg + 2) // 2
        if g.A.shape != (2, 2) or g.t.shape != (2,) or not (np.isfinite(g.A).all() and np.isfinite(g.t).all()):
            raise ValueError('invalid geometry: A must be 2 x 2 and t of length 2, all finite')
        if g.coef is not None and (g.coef.shape != (nterms, 2) or not np.isfinite(g.coef).all()):
            raise ValueError(f'invalid geometry: correction must be {nterms} x 2 for degree {g.deg}')
        if not (math.isfinite(g.lat0) and math.isfinite(g.lon0) and g.dist > 1 and g.rmax > 0 and g.radius_px > 0):
            raise ValueError('invalid geometry: libration, distance or radius out of range')
        return g


def similarity(cx, cy, R, theta_deg, mirror):
    """Sky (x east, y north) -> image with north rotated by theta; optional mirror."""
    th = math.radians(theta_deg)
    rot = np.array([[math.cos(th), math.sin(th)], [math.sin(th), -math.cos(th)]])
    if mirror:
        rot = rot @ np.diag([-1.0, 1.0])
    return R * rot, np.array([cx, cy], float)


# ---------------------------------------------------------------- positioning by hand, from landmarks
MIN_LANDMARKS = 3
LIBRATION_SEARCH = 8.0          # degrees: the sub-observer point is never further from (0, 0) than this


def _fit_similarity(sky, img):
    """The best image = a * sky + b, in complex numbers, with and without a mirror: (A 2x2, t, residuals px)."""
    zs = sky[:, 0] + 1j * sky[:, 1]
    zi = img[:, 0] + 1j * img[:, 1]
    best = None
    for mirror in (False, True):
        z = np.conj(zs) if mirror else zs
        zc, wc = z - z.mean(), zi - zi.mean()
        a = (np.conj(zc) @ wc) / max(float((np.conj(zc) @ zc).real), 1e-12)
        b = zi.mean() - a * z.mean()
        res = np.abs(a * z + b - zi)
        if best is None or res.mean() < best[2].mean():
            A = np.array([[a.real, -a.imag], [a.imag, a.real]])
            if mirror:
                A = A @ np.diag([1.0, -1.0])
            best = (A, np.array([b.real, b.imag]), res)
    return best


def fit_landmarks(points, latlons, lat0=None, lon0=None, dist=DIST):
    """A geometry from landmarks a person has paired: points are image px, latlons their (lat, lon) in degrees. The
    Moon is fitted as it was seen, from the sub-observer point (lat0, lon0), turned, scaled and maybe mirrored; with
    no sub-observer point given (no capture time), it is searched within the libration (four landmarks or more;
    with three it is taken as (0, 0)). Returns (Geometry, residual px per landmark, rms px). A landmark on the far
    side of that view is an error, not something to fit around."""
    P = np.asarray(points, float).reshape(-1, 2)
    L = np.asarray(latlons, float).reshape(-1, 2)
    if len(P) < MIN_LANDMARKS or len(P) != len(L):
        raise ValueError(f'at least {MIN_LANDMARKS} landmarks are needed, each with its place in the photo')

    if not np.isfinite(P).all() or not np.isfinite(L).all():
        raise ValueError('each landmark needs finite coordinates')
    if len(np.unique(L, axis=0)) < len(L) or len(np.unique(P, axis=0)) < len(P):
        raise ValueError('choose different landmarks at different points')
    axes = np.linalg.svd(P - P.mean(axis=0), compute_uv=False)
    if axes[1] < max(1.0, axes[0] * 0.005):
        raise ValueError('spread the landmarks across the photo, away from a single line')

    def at(la0, lo0):
        sx, sy, z = latlon_to_sky(L[:, 0], L[:, 1], la0, lo0, dist)
        if np.any(z <= 0.02):
            return None
        A, t, res = _fit_similarity(np.stack([sx, sy], 1), P)
        return float(np.sqrt((res ** 2).mean())), A, t, res
    if lat0 is not None and lon0 is not None:
        tries = [(lat0, lon0)]
    elif len(P) < 4:
        tries = [(0.0, 0.0)]
    else:                                        # coarse, then fine, around the best
        grid = np.arange(-LIBRATION_SEARCH, LIBRATION_SEARCH + 0.01, 1.0)
        coarse = [(a, b, at(a, b)) for a in grid for b in grid]
        coarse = [c for c in coarse if c[2] is not None]
        if not coarse:
            raise ValueError('these landmarks cannot all be on the side of the Moon a photo shows: one is on the far side; check the names')
        a0, b0, _ = min(coarse, key=lambda c: c[2][0])
        fine = np.arange(-1.0, 1.01, 0.1)
        tries = [(a0 + da, b0 + db) for da in fine for db in fine]
    fits = [(la0, lo0, f) for la0, lo0 in tries if (f := at(la0, lo0)) is not None]
    if not fits:
        raise ValueError('a landmark lies on the far side of the Moon as this photo shows it: check the names')
    la0, lo0, (rms, A, t, res) = min(fits, key=lambda f: f[2][0])
    return Geometry(float(la0), float(lo0), A, t, dist=dist), res, rms


# ---------------------------------------------------------------- reference map
def https_check(url, hosts=None):
    """Raise unless url is https and its host is one this program downloads from. The one place this check is
    made, used both for a request's own URL and for every redirect it is sent to (claude-findings.md C-29: a
    redirect used to be checked for scheme only, so an allowed host redirecting off itself, e.g. to an S3 bucket
    or a CDN frontier, would have its target fetched and accepted unpinned). hosts: another list of allowed hosts
    than DOWNLOAD_HOSTS (atlas_knowledge's image previews have their own)."""
    u = urlsplit(url)
    if u.scheme.lower() != 'https':
        raise urllib.error.URLError(f'refusing {u.scheme or "a URL without a scheme"}: only https')
    if (u.hostname or '').lower() not in (DOWNLOAD_HOSTS if hosts is None else hosts):
        raise urllib.error.URLError(f'refusing {u.hostname}: not a host LunarAtlas downloads from')


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    """A download that starts on https from an allowed host never continues anywhere else: a redirect off TLS, or
    to a host not in DOWNLOAD_HOSTS, is refused."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        https_check(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


urllib.request.install_opener(urllib.request.build_opener(_HttpsOnly))       # for every urlopen of this program


def https_open(url, timeout=60, headers=None):
    """urlopen for an https URL from a host this program downloads from, and only such a URL on any redirect."""
    https_check(url)
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers) if headers else url, timeout=timeout)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _resume_file(dest):
    """(path, bytes already there) of the partial download kept beside dest, or None when there is none to trust: it
    must be a plain file of this user's (never a link someone planted, which a stable name would otherwise invite)."""
    part = os.path.join(os.path.dirname(os.path.abspath(dest)), '.' + os.path.basename(dest) + '.resume')
    try:
        st = os.lstat(part)
    except OSError:
        return part, 0
    if not stat.S_ISREG(st.st_mode) or (hasattr(os, 'getuid') and st.st_uid != os.getuid()):
        return None
    return part, st.st_size


def download(url, dest, valid, timeout=60, log=None, sha256=None, max_bytes=None):
    """url (https only) -> dest through a temporary file: dest only ever appears complete and accepted by valid(path).
    sha256: the digest the file must have (a fixed product); max_bytes: more than that is refused as it arrives.
    With log, a line 'downloaded A of B MB' about every second (the app's progress bar reads it).

    A fixed product (sha256 given) that is cut off part way keeps what arrived, beside dest, and the next try asks
    only for the rest (an HTTP Range request); a server that sends the whole file again simply starts it over. The
    checksum at the end decides, as always: anything wrong and the partial file is gone."""
    if os.environ.get('_LUNARATLAS_NO_DOWNLOAD'):          # the quick CI check: nothing leaves the machine, and a test
        import unittest                                    # that needs the data skips, wherever it asks for it (even in
        raise unittest.SkipTest(f'not downloading {os.path.basename(dest)}: downloads are switched off')   # setUpClass)
    if sha256:
        from atlas_paths import CACHE, private_dir
        locks = os.path.join(CACHE, 'download-locks')
        private_dir(locks)
        with file_lock(os.path.join(locks, hashlib.sha256(os.fsencode(os.path.realpath(dest))).hexdigest())):
            return _transfer(url, dest, valid, timeout, log, sha256, max_bytes)
    return _transfer(url, dest, valid, timeout, log, sha256, max_bytes)


def _transfer(url, dest, valid, timeout, log, sha256, max_bytes):
    resume = _resume_file(dest) if sha256 else None
    if resume:
        tmp, have = resume
        if not have and os.path.exists(tmp):
            os.unlink(tmp)                                 # a trusted empty partial from an interrupted start
        if not have:                                       # a new partial file, made safely (never through a link)
            os.close(os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0), 0o600))
    else:
        tmp, have = temp_beside(dest, '.part'), 0
    keep = False                                           # a cut connection keeps a resumable partial file
    try:
        try:
            r_cm = https_open(url, timeout, headers={'Range': f'bytes={have}-'}) if have else https_open(url, timeout)
            with r_cm as r:
                hdr = getattr(r, 'headers', None)
                status = getattr(r, 'status', None) or getattr(r, 'code', None)
                rng = (hdr.get('Content-Range') if hdr else None) or ''
                if have and status == 206 and rng.startswith(f'bytes {have}-'):
                    log and log(f'  resuming at {have / 1e6:.1f} MB')
                    total = int(rng.rsplit('/', 1)[1]) if rng.rsplit('/', 1)[1].isdigit() else 0
                    got, mode = have, os.O_WRONLY | os.O_APPEND
                else:                                      # the whole file (again): start the partial file over
                    total = int((hdr.get('Content-Length') if hdr else 0) or 0)
                    got, mode = 0, os.O_WRONLY | os.O_TRUNC
                if max_bytes and total > max_bytes:
                    raise SystemExit(f'download of {url} is larger than expected ({total / 1e6:.0f} MB); not taken')
                shown = 0.0
                with os.fdopen(os.open(tmp, mode | getattr(os, 'O_NOFOLLOW', 0)), 'wb') as fh:
                    keep = bool(resume)
                    while True:
                        chunk = r.read(1 << 20)
                        if not chunk:
                            break
                        fh.write(chunk)
                        got += len(chunk)
                        if max_bytes and got > max_bytes:
                            keep = False
                            raise SystemExit(f'download of {url} is larger than expected; not taken')
                        if log and total and (time.monotonic() - shown > 1 or got == total):
                            shown = time.monotonic()
                            log(f'  downloaded {got / 1e6:.1f} of {total / 1e6:.1f} MB')
        except (urllib.error.URLError, OSError, socket.timeout, http.client.HTTPException) as e:
            # a connection reset, a timed-out read, a DNS failure, or anything else urlopen()/the socket can raise
            # mid-transfer used to escape as a raw exception instead of the clear SystemExit every other download
            # failure here already becomes (bugs-overview BUG-08); SystemExit itself (the two raises just above)
            # passes straight through this handler unchanged, since it is not an OSError. https_check()'s own
            # refusal (a disallowed scheme or host, raised before any network attempt) is also a URLError, but
            # is a configuration/security refusal, not a transient network failure, so it keeps its own message
            # and type instead of being folded into this generic one -- its text always starts with "refusing "
            if isinstance(e, urllib.error.URLError) and isinstance(e.reason, str) and e.reason.startswith('refusing '):
                keep = False
                raise
            raise SystemExit(f'could not download {url} ({e}); check the network and try again'
                             + ('; the next try continues where this one stopped' if keep else '')) from None
        keep = False                                       # complete: from here it is accepted or thrown away
        if sha256 and sha256_file(tmp) != sha256:
            raise SystemExit(f'download of {url} is not the file this version expects (checksum differs); not taken')
        if not valid(tmp):
            raise SystemExit(f'download of {url} is damaged; try again')
        publish(tmp, dest)
    finally:
        if not keep and os.path.exists(tmp):
            os.remove(tmp)


def write_atomic(path, write):
    """write(tmp_path) then rename over path, so an interrupted write never leaves a damaged file.
    A write that cannot happen at all (a read-only folder, a full disk) is a clear message, not a traceback."""
    tmp = None
    try:
        try:
            tmp = temp_beside(path)              # keeps the extension: cv2.imwrite picks the encoder from it
            write(tmp)
            publish(tmp, path)
        except OSError as e:
            raise SystemExit(f'cannot write {path}: {e.strerror or e}') from None
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass                             # a temporary file that cannot be removed is left behind, not fatal


class Reference:
    """LROC WAC 643 nm normalized albedo, near side: lon -90..90, lat 60..-60 at 64 px/deg."""
    SHAPE = (120 * PPD, 180 * PPD)

    def __init__(self, log=print):
        cache = os.path.join(DATA, 'wac_emp_643_nearside.png')
        ref = cv_imread(cache, cv2.IMREAD_GRAYSCALE) if os.path.exists(cache) else None
        if ref is None or ref.shape != self.SHAPE:
            ref = self._assemble(log)

            def write(p):
                if not cv_imwrite(p, ref):
                    raise OSError(f'cannot write {p}')
            write_atomic(cache, write)
        self.levels = [ref]
        while self.levels[-1].shape[1] > 1500:
            self.levels.append(cv2.pyrDown(self.levels[-1]))

    @staticmethod
    def _tile(path):
        im = cv_imread(path, cv2.IMREAD_GRAYSCALE) if os.path.exists(path) else None
        return im if im is not None and im.shape == (60 * PPD, 90 * PPD) else None

    @classmethod
    def _assemble(cls, log):
        d = os.path.join(DATA, 'wac_emp_643')
        os.makedirs(d, exist_ok=True)
        ref = np.zeros(cls.SHAPE, np.uint8)
        for t, (r, c) in REF_TILES.items():
            f = os.path.join(d, f'WAC_EMP_643NM_{t}_064P.TIF')
            im = cls._tile(f)
            if im is None:
                log(f'downloading reference tile {t} (≈ 22 MB, once)' if not os.path.exists(f) else
                    f'reference tile {t} is damaged: downloading it again')
                download(f'{REF_URL}/WAC_EMP_643NM_{t}_064P.TIF', f, lambda p: cls._tile(p) is not None, log=log,
                         sha256=REF_SHA256[t], max_bytes=30_000_000)
                im = cls._tile(f)
            ref[r * PPD:(r + 60) * PPD, c * PPD:(c + 90) * PPD] = im
        return ref

    def render(self, geo, w, h):
        """Reference resampled into the image geometry (pyramid level just finer than the target)."""
        ref_km = 2 * math.pi * R_MOON / 360 / PPD
        i = 0
        while i + 1 < len(self.levels) and ref_km * 2 ** (i + 1) < 0.7 * geo.km_per_px:
            i += 1
        lvl, ppd = self.levels[i], PPD / 2 ** i
        ys, xs = np.mgrid[0:h, 0:w].astype(np.float64)
        lat, lon, ok = geo.to_latlon(xs, ys)
        ok &= (np.abs(lat) < 59.5) & (np.abs(lon) < 89.5)
        mx = ((lon + 90.0) * ppd).astype(np.float32)
        my = ((60.0 - lat) * ppd).astype(np.float32)
        out = cv2.remap(lvl, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        return out.astype(np.float32), ok


# ---------------------------------------------------------------- image I/O
def resize(img, s):
    """INTER_AREA resize by about s; returns the image and the exact (sx, sy) of the rounded size."""
    h, w = img.shape[:2]
    size = (max(1, round(w * s)), max(1, round(h * s)))
    return cv2.resize(img, size, interpolation=cv2.INTER_AREA), (size[0] / w, size[1] / h)


def unresize(p, sx, sy):
    """Pixel positions in an image resized by (sx, sy) -> positions in the original."""
    p = np.asarray(p, float)
    return (p + 0.5) / [sx, sy] - 0.5



def load_gray(path):
    """Any 8/16-bit mono or colour image -> float32 luminance, plus the raw array."""
    raw = cv_imread(path, cv2.IMREAD_UNCHANGED)
    if raw is None:
        raise SystemExit(f'cannot read image: {path}')
    g = raw
    if g.ndim == 3:
        g = cv2.cvtColor(g[..., :3], cv2.COLOR_BGR2GRAY)
    return g.astype(np.float32), raw


# ---------------------------------------------------------------- limb
def _circle3(p):
    (x1, y1), (x2, y2), (x3, y3) = p[:, 0].T, p[:, 1].T, p[:, 2].T
    d = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    d = np.where(np.abs(d) < 1e-9, np.nan, d)
    s1, s2, s3 = x1 * x1 + y1 * y1, x2 * x2 + y2 * y2, x3 * x3 + y3 * y3
    cx = (s1 * (y2 - y3) + s2 * (y3 - y1) + s3 * (y1 - y2)) / d
    cy = (s1 * (x3 - x2) + s2 * (x1 - x3) + s3 * (x2 - x1)) / d
    return cx, cy, np.hypot(x1 - cx, y1 - cy)


def limb_contour(gray):
    """The outline of the largest sunlit area, frame edges left out: the points a limb is fitted to."""
    g = cv2.GaussianBlur(gray, (0, 0), 1.5)
    lo, top = np.percentile(g, [2, 99.5])
    if not top > lo + 1e-3 * max(abs(top), 1.0):
        raise NoUsableLimb('no Moon found in the image (it has no contrast)')
    # sunlit level from the pixels well above the sky, not from a fixed share of the frame:
    # a thin crescent in faint sky would otherwise take its "bright" level from the sky
    hi = np.percentile(g[g > lo + 0.5 * (top - lo)], 20)
    m = (g > lo + 0.4 * (hi - lo)).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m)
    if n < 2:
        raise NoUsableLimb('no Moon found in the image')
    m = (lab == 1 + np.argmax(stats[1:, cv2.CC_STAT_AREA])).astype(np.uint8)
    cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    pts = max(cnts, key=len)[:, 0, :].astype(np.float64)
    h, w = gray.shape
    pts = pts[(pts[:, 0] > 2) & (pts[:, 0] < w - 3) & (pts[:, 1] > 2) & (pts[:, 1] < h - 3)]
    if len(pts) < 20:
        raise NoUsableLimb('could not find the limb (is the whole Moon, or a large part of its edge, in the image?)')
    return pts


def centre_for_radius(pts, R, c0):
    """The centre of the circle of radius R through the limb points pts, starting from c0. A shallow arc fixes where
    the limb runs but hardly its curvature; with the radius given, the centre is well determined."""
    c = np.asarray(c0, float)
    for _ in range(30):
        d = pts - c
        r = np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-9)
        step = np.linalg.lstsq(-d / r[:, None], r - R, rcond=None)[0]
        c = c - step
        if math.hypot(*step) < 1e-3:
            break
    return c


def fit_limb(gray, tol=1.5, arc=False):
    """Circle through the sunlit limb. RANSAC: many contour points ON the circle and almost none
    OUTSIDE it (the terminator always lies inside the true limb, so it cannot win).
    Returns (cx, cy, R, share of the contour on the circle); with arc, also the angle in degrees the points on the
    circle span (a frame with only a stretch of limb has a small share but still a long, clean arc)."""
    pts = limb_contour(gray)
    h, w = gray.shape
    rng = np.random.default_rng(1)
    cx, cy, R = _circle3(pts[rng.integers(0, len(pts), (3000, 3))])
    good = np.isfinite(R) & (R > 0.03 * max(h, w)) & (R < 1.5 * max(h, w))      # a small Moon in a wide frame too
    cx, cy, R = cx[good], cy[good], R[good]
    best, bs = None, -1e9
    for c0 in range(0, len(R), 500):
        sl = slice(c0, c0 + 500)
        d = np.hypot(pts[None, :, 0] - cx[sl, None], pts[None, :, 1] - cy[sl, None]) - R[sl, None]
        score = (np.abs(d) < tol).sum(1) - 4 * (d > 3 * tol).sum(1)
        i = int(np.argmax(score))
        if score[i] > bs:
            bs, best = score[i], (cx[sl][i], cy[sl][i], R[sl][i])
    if best is None:
        raise NoUsableLimb('could not find the limb (is the whole Moon, or a large part of its edge, in the image?)')
    cx, cy, R = best
    for _ in range(5):
        d = np.hypot(pts[:, 0] - cx, pts[:, 1] - cy) - R
        k = np.abs(d) < tol * 2
        x, y = pts[k, 0], pts[k, 1]
        sol = np.linalg.lstsq(np.stack([x, y, np.ones_like(x)], 1), x * x + y * y, rcond=None)[0]
        cx, cy = sol[0] / 2, sol[1] / 2
        R = math.sqrt(sol[2] + cx * cx + cy * cy)
    d = np.hypot(pts[:, 0] - cx, pts[:, 1] - cy) - R
    share = float((np.abs(d) < 2 * tol).mean())
    if not arc:
        return cx, cy, R, share
    on = pts[np.abs(d) < 2 * tol]
    a = np.sort(np.degrees(np.arctan2(on[:, 1] - cy, on[:, 0] - cx))) if len(on) else np.zeros(0)
    span = 360.0 - float(np.max(np.diff(np.concatenate([a, a[:1] + 360])))) if len(a) > 1 else 0.0
    return cx, cy, R, share, span


def disk_in_frame(cx, cy, R, w, h):
    """The share of the disk (centre cx, cy, radius R in px) that lies inside a w × h frame."""
    s = min(1.0, 400.0 / max(w, h))
    yy, xx = np.mgrid[0:max(1, round(h * s)), 0:max(1, round(w * s))]
    inside = np.hypot((xx + 0.5) / s - cx, (yy + 0.5) / s - cy) < R
    return float(inside.sum() / (s * s) / (math.pi * R * R))


# ---------------------------------------------------------------- matching
def _highpass(im, s):
    im = im.astype(np.float32)
    return im - cv2.GaussianBlur(im, (0, 0), s)


def _ncc(x, y):
    x = x - x.mean(); y = y - y.mean()
    return float((x * y).sum() / math.sqrt((x * x).sum() * (y * y).sum() + 1e-12))


def coarse_pose(img_small, disk_mask, ref, cx, cy, R, verify=None, n_peaks=10):
    """North angle + mirror by brute force, then (angle, libration) by coordinate descent, on
    local-contrast images of the sunlit part (maria dominate; the phase shading is removed).

    On a crescent the brute-force score has several peaks of similar height and the highest is often
    wrong (measured on a set of downloaded crescent photos: the right pose was the 1st to 6th peak). With verify(pose)
    -> number of consistent terrain matches, the peaks are refined and verified in score order; the
    first with a clear result wins, otherwise the one with the most matches."""
    h, w = img_small.shape
    sm = cv2.GaussianBlur(img_small, (0, 0), R / 60)
    lit = sm > np.percentile(sm[disk_mask], 95) * 0.3
    mask = disk_mask & cv2.erode(lit.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)

    def local_contrast(x, m):
        x = np.where(m, x, 0).astype(np.float32)
        wsum = cv2.GaussianBlur(m.astype(np.float32), (0, 0), R / 6) + 1e-6
        return x / (cv2.GaussianBlur(x, (0, 0), R / 6) / wsum + 1e-6)

    a = local_contrast(sm, mask)

    def score(th, mirror, lat0, lon0):
        A, t = similarity(cx, cy, R, th, mirror)
        rr, ok = ref.render(Geometry(lat0, lon0, A, t), w, h)
        m = ok & mask
        if m.sum() < 500:
            return -1.0
        return _ncc(a[m], local_contrast(cv2.GaussianBlur(rr, (0, 0), R / 60), m)[m])

    angles = range(0, 360, 3)
    grid = {mi: [score(th, mi, 0, 0) for th in angles] for mi in (False, True)}
    peaks = sorted(((s[i], angles[i], mi) for mi, s in grid.items() for i in range(len(s))
                    if s[i] >= s[i - 1] and s[i] >= s[(i + 1) % len(s)]), reverse=True)

    def refine(th, mi):
        lat0 = lon0 = 0.0
        for step in (2.0, 1.0, 0.5, 0.25):
            for _ in range(6):
                best = (score(th, mi, lat0, lon0), th, lat0, lon0)
                for d in (-step, step):
                    for c in ((th + d, lat0, lon0), (th, lat0 + d, lon0), (th, lat0, lon0 + d)):
                        if abs(c[1]) <= 10 and abs(c[2]) <= 10:
                            sc = score(c[0], mi, c[1], c[2])
                            if sc > best[0]:
                                best = (sc, *c)
                if best[1:] == (th, lat0, lon0):
                    break
                _, th, lat0, lon0 = best
        return dict(score=score(th, mi, lat0, lon0), theta=th % 360, mirror=mi, lat0=lat0, lon0=lon0)

    tried = []
    for _, th, mi in peaks[:n_peaks if verify else 1]:
        o = refine(th, mi)
        o['verified'] = verify(o) if verify else None
        tried.append(o)
        if verify is None or o['verified'] >= 40:
            break
    o = max(tried, key=lambda c: (c['verified'] or 0, c['score']))
    o['other_mirror'] = max(grid[not o['mirror']])
    o['tried'] = len(tried)
    return o


def partial_pose(img, cx, cy, R, lat0, lon0, render, verify, n_verify=6):
    """The pose of a frame that holds only part of the disk (a stretch of limb and the terrain inside it), with the
    capture time known: the libration (lat0, lon0) and the Sun come from the ephemeris and the circle gives the scale,
    so only the turn and the mirroring are unknown. Every turn (3° steps, both mirrorings) is scored by how well the
    lit relief (render(geo, w, h) -> (image, ok)), smoothed, matches the image over the whole disk in the frame: the
    lit shape, limb, terminator and long shadows, which the albedo map coarse_pose uses does not have near the poles.
    The best turns, refined to 1°, are verified by terrain matching (verify(pose) -> matches) in score order; the
    first with a clear result wins, else the one with the most matches. Returns a dict as coarse_pose does."""
    h, w = img.shape
    im = np.clip(img / max(float(np.percentile(img, 99.5)), 1e-6), 0, 1)
    sig = max(w, h) / 100

    def blur(x):
        return cv2.GaussianBlur(x.astype(np.float32), (0, 0), sig)
    bi = blur(im)

    def score(th, mirror):
        A, t = similarity(cx, cy, R, th, mirror)
        rr, ok = render(Geometry(lat0, lon0, A, t), w, h)
        if ok.sum() < 0.02 * w * h:
            return -1.0
        rn = np.clip(rr / max(float(np.percentile(rr[ok], 99.5)), 1e-6), 0, 1)
        return _ncc(bi[ok], blur(rn)[ok])

    angles = range(0, 360, 3)
    grid = {mi: [score(th, mi) for th in angles] for mi in (False, True)}
    peaks = sorted(((s[i], angles[i], mi) for mi, s in grid.items() for i in range(len(s))
                    if s[i] >= s[i - 1] and s[i] >= s[(i + 1) % len(s)]), reverse=True)
    tried = []
    for sc, th, mi in peaks[:n_verify]:
        sc, th = max([(sc, th)] + [(score(th + d, mi), th + d) for d in (-2, -1, 1, 2)])
        o = dict(score=sc, theta=th % 360, mirror=mi, lat0=lat0, lon0=lon0)
        o['verified'] = verify(o)
        tried.append(o)
        if o['verified'] >= 40:
            break
    o = max(tried, key=lambda c: (c['verified'] or 0, c['score']))
    o['other_mirror'] = max(grid[not o['mirror']])
    o['tried'] = len(tried)
    return o


def usable_centres(img, ok, geo, patch, search, step, target=300, rmax=0.88):
    """Patch centres on the sunlit, reference-covered disk (r < rmax), on a grid whose step shrinks
    (down to patch / 2) until about `target` centres fit: a crescent holds a tenth of a full disk's
    patches on the full-disk grid (measured: 11 at a 4096 px disk), too few to fit the pose."""
    h, w = img.shape
    half, S = patch // 2, search
    k = 2 * (half + S) + 1
    okw = cv2.erode(ok.astype(np.uint8), np.ones((k, k), np.uint8)).astype(bool)
    sm = cv2.blur(img.astype(np.float32), (patch, patch))
    lo, hi = np.percentile(sm[ok], [5, 99]) if ok.any() else (0.0, 1.0)
    lit = sm > lo + 0.1 * (hi - lo)

    def grid(st):
        if h - half - S <= half + S or w - half - S <= half + S:
            # the candidate geometry put too little of the frame inside the margin a patch needs (e.g. a limb
            # fit gone wrong on a shallow, near-grazing arc: a huge, off-frame circle fitted to noise) — no
            # centres rather than a crash; the caller already treats "not enough points" as "this pose is bad"
            return (np.empty(0, int),) * 3
        ys, xs = np.mgrid[half + S:h - half - S:st, half + S:w - half - S:st]
        ys, xs = ys.ravel(), xs.ravel()
        sx, sy = geo.to_sky(xs.astype(float), ys.astype(float))
        keep = (np.hypot(sx, sy) <= rmax) & okw[ys, xs]
        return xs[keep], ys[keep], lit[ys[keep], xs[keep]]

    # the sunlit test only sets the step: dim terrain near the terminator still matches (on the 25 Sep mosaic
    # 47 of 611 matches lie where this test calls it unlit)
    xs, ys, sun = grid(step)
    fine = max(8, half)
    if sun.sum() < target and step > fine:
        n_fine = grid(fine)[2].sum()
        st = int(np.clip(math.sqrt(n_fine / target) * fine, fine, step))
        if st < step:
            xs, ys, _ = grid(st)
    return xs, ys


def match_patches(img, rr, ok, geo, patch, search, step, rmax=0.88):
    """NCC patch matching image -> rendered reference: image xy <-> lat/lon pairs (patch centres within rmax of the
    disk's radius)."""
    a, b = _highpass(img, patch / 4), _highpass(rr, patch / 4)
    half, S = patch // 2, search
    pts, lls, scores = [], [], []
    for xc, yc in zip(*usable_centres(img, ok, geo, patch, search, step, rmax=rmax)):
        xc, yc = int(xc), int(yc)
        tpl = a[yc - half:yc + half, xc - half:xc + half]
        if tpl.std() < 1e-3:
            continue
        res = cv2.matchTemplate(b[yc - half - S:yc + half + S, xc - half - S:xc + half + S], tpl, cv2.TM_CCOEFF_NORMED)
        _, mx, _, (px, py) = cv2.minMaxLoc(res)
        if mx < 0.45 or px in (0, res.shape[1] - 1) or py in (0, res.shape[0] - 1):
            continue
        r2 = res.copy(); r2[max(0, py - 3):py + 4, max(0, px - 3):px + 4] = -1
        if r2.max() > mx - 0.08:                      # ambiguous: repeated texture
            continue
        dx = 0.5 * (res[py, px - 1] - res[py, px + 1]) / (res[py, px - 1] - 2 * mx + res[py, px + 1])
        dy = 0.5 * (res[py - 1, px] - res[py + 1, px]) / (res[py - 1, px] - 2 * mx + res[py + 1, px])
        lat, lon, _ = geo.to_latlon(xc + px + dx - S, yc + py + dy - S)
        pts.append((xc, yc)); lls.append((float(lat), float(lon))); scores.append(mx)
    return np.array(pts, float).reshape(-1, 2), np.array(lls, float).reshape(-1, 2), np.array(scores)


def estimate_sun(img_small, geo):
    """Subsolar point (lat 0, lon) that best explains which part of the disk is sunlit, for a given pose."""
    h, w = img_small.shape
    ys, xs = np.mgrid[0:h:2, 0:w:2].astype(np.float64)
    lat, lon, ok = geo.to_latlon(xs, ys)
    sx, sy = geo.to_sky(xs, ys)
    k = ok & (np.hypot(sx, sy) < 0.95)
    if k.sum() < 200:
        return None
    g = img_small[::2, ::2][k]
    lo, hi = np.percentile(img_small, 2), np.percentile(g, 99)
    lit = g > lo + 0.25 * (hi - lo)
    p = unit(lat[k], lon[k])
    best = None
    for step, span, c in ((4.0, 180.0, 0.0), (0.5, 4.0, None)):
        c = c if c is not None else best[1]
        for sl in np.arange(c - span, c + span + 1e-9, step):
            pred = p @ unit(0.0, sl) > 0
            sc = float((pred == lit).mean())
            if best is None or sc > best[0]:
                best = (sc, float(sl))
    return (0.0, ((best[1] + 180) % 360) - 180)


def fit_global(pts, lls, init):
    """Libration by Gauss-Newton with the affine solved linearly inside; robust 3-sigma trimming."""
    keep = np.ones(len(pts), bool)

    def solve(lat0, lon0, k):
        xs, ys, _ = latlon_to_sky(lls[k, 0], lls[k, 1], lat0, lon0)
        sol = np.linalg.lstsq(np.stack([xs, ys, np.ones_like(xs)], 1), pts[k], rcond=None)[0]
        A, t = sol[:2].T, sol[2]
        return A, t, pts[k] - (np.stack([xs, ys], 1) @ A.T + t)

    p = np.array([init.lat0, init.lon0])
    for _ in range(4):
        for _ in range(30):
            A, t, r = solve(p[0], p[1], keep)
            f0 = r.ravel()
            J = np.stack([(solve(*(p + dp), keep)[2].ravel() - f0) / 1e-3 for dp in (np.array([1e-3, 0]), np.array([0, 1e-3]))], 1)
            step = np.linalg.lstsq(J, -f0, rcond=None)[0]
            p = p + step
            if np.abs(step).max() < 1e-5:
                break
        A, t, _ = solve(p[0], p[1], keep)
        g = Geometry(p[0], p[1], A, t)
        x, y, _ = g.to_image(lls[:, 0], lls[:, 1])
        res = np.hypot(x - pts[:, 0], y - pts[:, 1])
        keep = res < max(3 * 1.4826 * np.median(res[keep]), 0.5)
    return g, res, keep


def fit_correction(geo, pts, lls, max_deg=4):
    """Smooth residual field; degree chosen by 5-fold cross-validation (0 = none)."""
    x, y, _ = geo.to_image(lls[:, 0], lls[:, 1])
    r = pts - np.stack([x, y], 1)
    sx, sy, _ = latlon_to_sky(lls[:, 0], lls[:, 1], geo.lat0, geo.lon0, geo.dist)
    # a partial disk (a crescent) gets at most a linear correction, chosen on angular-sector folds: nothing can check
    # it on the unlit side, where a cubic or quartic fitted on the crescent alone ran up to 1000 px wrong. A full disk
    # is interpolated everywhere, so interleaved folds measure what matters there
    sector = (np.floor((np.arctan2(sy, sx) + np.pi) / (2 * np.pi) * 16).astype(int)) % 16
    partial = (np.bincount(sector, minlength=16) >= 3).mean() < 0.75
    if partial:
        max_deg = min(max_deg, 1)
    fold = sector % 5 if partial else np.arange(len(pts)) % 5
    best = (math.sqrt((r ** 2).sum(1).mean()), 0)
    for deg in range(1, max_deg + 1):
        M = poly_terms(sx, sy, deg)
        if len(pts) < 4 * M.shape[1]:
            break
        err = []
        for f in range(5):
            tr, te = fold != f, fold == f
            c = np.linalg.lstsq(M[tr], r[tr], rcond=None)[0]
            err.append(((r[te] - M[te] @ c) ** 2).sum(1))
        cv = math.sqrt(np.concatenate(err).mean())
        if cv < best[0] * 0.97:
            best = (cv, deg)
    deg = best[1]
    rmax = float(np.percentile(np.hypot(sx, sy), 99)) if len(sx) else 0.9
    if deg == 0:
        return Geometry(geo.lat0, geo.lon0, geo.A, geo.t, None, 0, rmax), best[0]
    c = np.linalg.lstsq(poly_terms(sx, sy, deg), r, rcond=None)[0]
    return Geometry(geo.lat0, geo.lon0, geo.A, geo.t, c, deg, rmax), best[0]


# ---------------------------------------------------------------- pipeline
def locate(path, log=print, when=None):
    """Full-disk or partial-phase image (a path, or a grey array) -> (Geometry, quality dict). when (UTC datetime):
    the terrain is then matched against LOLA relief lit by the real Sun (times the albedo), which also covers the
    polar regions beyond the albedo map's ±60° and the terminator shadows of crescents."""
    t0 = time.perf_counter()
    reliefs, sun_fixed, lib = {}, None, None
    try:
        from atlas_closeup import Relief, lola_path, render_shaded
        if when is not None:
            from atlas_ephem import ephemeris
            e = ephemeris(when)
            sun_fixed = (e['sub_sun_lat'], e['sub_sun_lon'])
            lib = (e['sub_obs_lat'], e['sub_obs_lon'])
        have_relief = bool(lola_path(16, log))
    except (ImportError, OSError, SystemExit) as ex:            # offline: the albedo map alone, as before
        if not isinstance(ex, ImportError):
            log(f'no LOLA relief ({ex}): matching against the albedo map only')
        have_relief = False

    def shaded(g, w, h, sun, ppd):
        if ppd not in reliefs:
            reliefs[ppd] = Relief(ppd if os.path.exists(os.path.join(DATA, 'lola', f'ldem_{ppd}.img')) else 16, log)
        rr, ok = render_shaded(g, w, h, reliefs[ppd], ref, sun)
        return rr * 255, ok
    gray = np.asarray(path, np.float32) if isinstance(path, np.ndarray) else load_gray(path)[0]
    H, W = gray.shape
    ref = Reference(log)
    g0, (s0x, s0y) = resize(gray, 1024.0 / max(W, H))
    s0 = math.sqrt(s0x * s0y)
    cx, cy, R, limb_share = fit_limb(g0)
    (cx0, cy0), R0 = unresize((cx, cy), s0x, s0y), R / s0
    log(f'limb: centre {cx0:.0f} {cy0:.0f} px, radius {R0:.0f} px')

    g1, (s1x, s1y) = resize(g0, 384.0 / (2 * R))
    (c1x, c1y), R1 = ((cx + 0.5) * s1x - 0.5, (cy + 0.5) * s1y - 0.5), R * math.sqrt(s1x * s1y)
    yy, xx = np.mgrid[0:g1.shape[0], 0:g1.shape[1]]
    disk = np.hypot(xx - c1x, yy - c1y) < 0.9 * R1
    if disk.sum() < 100:
        # a limb fit thrown off by the image (a near-grazing arc, or content distorted enough to confuse the edge
        # detector) can land a circle that barely or doesn't overlap the frame; coarse_pose's percentile over an
        # empty/near-empty mask would crash rather than simply fail this pose
        raise NoUsableLimb('limb fit unreliable: the fitted circle does not overlap enough of the image')

    native = 2 * R0
    diams = [d for d in (1024, 2048) if d < 0.8 * native] + [min(4096, native)]
    plan = {1024: (64, 24, 40), 2048: (64, 12, 72)}
    scaled = {}

    def stage(diam, geo, search=None, sun=None):
        # small disks (< 1024 px) need small patches, or a thin crescent holds none (measured: 384 px disk ≤ 0.25 px error)
        # patches scale with the disk below 3072 px (fixed 96 px patches found 67 matches on a 1100 px disk, 970 at
        # 1000 px with 32 px patches); larger disks keep the measured plan
        p = int(np.clip(round(diam / 32 / 8) * 8, 32, 96))
        patch, srch, step = plan.get(diam, (p, 8, max(24, p * 3 // 4)) if diam < 3072 else (96, 8, 128 if diam >= 4000 else 96))
        s = diam / native
        if diam not in scaled:
            scaled[diam] = (gray, (1.0, 1.0)) if s >= 0.999 else resize(gray, s)
        gi, (sx, sy) = scaled[diam]
        gs = geo.resized(sx, sy)
        if sun is not None:                  # LOLA relief lit by the Sun (times the albedo): shadows match too
            rr, ok = shaded(gs, gi.shape[1], gi.shape[0], sun, 16 if diam <= 1024 else 64)
        else:
            rr, ok = ref.render(gs, gi.shape[1], gi.shape[0])
        P, L, _ = match_patches(gi, rr, ok, gs, patch, search or srch, step)
        return P, L, gs, sx, sy

    def verify(o):
        A, t = similarity(cx0, cy0, R0, o['theta'], o['mirror'])
        g = Geometry(o['lat0'], o['lon0'], A, t)
        srch = max(8, plan.get(diams[0], (0, 24))[1])
        P, L, gs, _, _ = stage(diams[0], g, search=srch)
        n = int(fit_global(P, L, gs)[2].sum()) if len(P) >= 6 else 0
        o['sun'] = sun_fixed if have_relief else None      # no relief on disk: the albedo map alone, as the log said
        if have_relief:
            # the same pose against the lit relief: the Sun from the capture time, or from where this pose puts
            # the image's sunlit area (the terminator); a crescent is mostly shadow, which the albedo map lacks
            sun = sun_fixed or estimate_sun(g1, Geometry(o['lat0'], o['lon0'], *similarity(c1x, c1y, R1, o['theta'], o['mirror'])))
            P2, L2, gs2, _, _ = stage(diams[0], g, search=srch, sun=sun) if sun else ([], [], None, 0, 0)
            n2 = int(fit_global(P2, L2, gs2)[2].sum()) if len(P2) >= 6 else 0
            if n2 > n:
                n, o['sun'] = n2, sun
        return n

    seen = disk_in_frame(cx, cy, R, g0.shape[1], g0.shape[0])
    if seen < PARTIAL_DISK and sun_fixed and have_relief:
        # a stretch of limb and the terrain inside it: the circle gives the scale, the capture time the libration and
        # the Sun, so the turn is found against the lit relief (coarse_pose's albedo map ends at ±60°, and its
        # libration search needs more of the disk)
        log(f'only {seen:.0%} of the disk is in the frame: turning the lit relief to fit')
        gp, (spx, spy) = resize(g0, 512.0 / max(g0.shape))
        o = partial_pose(gp, (cx + 0.5) * spx - 0.5, (cy + 0.5) * spy - 0.5, R * math.sqrt(spx * spy), *lib,
                         lambda g, w, h: shaded(g, w, h, sun_fixed, 16), verify)
    else:
        o = coarse_pose(g1, disk, ref, c1x, c1y, R1, verify=verify)
    log(f'orientation: north {o["theta"]:.1f}°, {"mirrored" if o["mirror"] else "not mirrored"} '
        f'(match {o["score"]:.2f} vs {o["other_mirror"]:.2f} mirrored the other way; '
        f'{o["verified"]} terrain matches, pose {o["tried"]} of the candidates)')
    A, t = similarity(cx0, cy0, R0, o['theta'], o['mirror'])
    geo = Geometry(o['lat0'], o['lon0'], A, t)

    best = None
    sun = o.get('sun')
    if sun is not None:
        log(f"  reference: LOLA relief lit from the subsolar point {sun[0]:+.1f}° {sun[1]:+.1f}°"
            f" ({'capture time' if sun_fixed else 'from the terminator'})")
    for diam in diams:
        s = diam / native
        P, L, gs, sx, sy = stage(diam, geo, sun=sun)
        gfit, res, keep = fit_global(P, L, gs) if len(P) >= 6 else (None, None, np.zeros(len(P), bool))
        n = int(keep.sum())
        # a finer stage with far fewer matches than the one before is less reliable than that one: on a crescent the
        # full-resolution terrain is mostly terminator shadow, which the albedo reference does not show
        if n < 12 or (best and n < 0.5 * best[0]):
            if best is None:
                raise NoUsableLimb(f'too few terrain matches ({n}) — is this a lunar image with enough of the disk?')
            log(f'  disk {diam:.0f} px: only {n} matches; keeping the {best[1]:.0f} px result')
            break
        geo = gfit.resized(1 / sx, 1 / sy)
        rms = math.sqrt((res[keep] ** 2).mean()) / s
        log(f'  disk {diam:.0f} px: {n} matches, {rms:.2f} px rms (full res), '
            f'libration {geo.lat0:+.2f}° {geo.lon0:+.2f}°')
        best = (n, diam, geo, unresize(P[keep], sx, sy), L[keep])
    _, _, geo, P, L = best
    geo, cv_rms = fit_correction(geo, P, L)
    x, y, _ = geo.to_image(L[:, 0], L[:, 1])
    rms = float(math.sqrt(((P - np.stack([x, y], 1)) ** 2).sum(1).mean()))
    q = dict(matches=int(len(P)), rms_px=round(rms, 2), cv_rms_px=round(cv_rms, 2), correction_degree=geo.deg,
             orientation_score=round(o['score'], 3), other_mirror_score=round(o['other_mirror'], 3),
             orientation_candidates=o['tried'],
             limb_radius_px=round(R / s0, 1), seconds=round(time.perf_counter() - t0, 1), width=W, height=H)
    log(f'result: {q["matches"]} matches, {rms:.2f} px rms ({rms * geo.km_per_px:.2f} km), '
        f'correction degree {geo.deg}, {q["seconds"]} s')
    return geo, q


def north_up_matrix(geo):
    """2 × 2 map of image px that turns lunar north (at the disk centre) straight up and east to the right: the IAU
    view, never mirrored. Returns (M, rotation in degrees counter-clockwise on screen, whether it mirrors)."""
    n = geo.A @ np.array([0.0, 1.0])                        # north on the image (y down)
    rot = (-math.pi / 2 - math.atan2(n[1], n[0]) + math.pi) % (2 * math.pi) - math.pi     # the short way round
    R = np.array([[math.cos(rot), -math.sin(rot)], [math.sin(rot), math.cos(rot)]])
    mirror = bool((R @ geo.A @ np.array([1.0, 0.0]))[0] < 0)
    M = (np.diag([-1.0, 1.0]) if mirror else np.eye(2)) @ R
    return M, math.degrees(rot), mirror


def north_up(raw, geo):
    """(the image turned so lunar north is up and east right, never mirrored; its geometry; the map of the old pixel
    positions onto the new ones as (M, b): new = M @ old + b). The canvas grows to hold the turned picture: the corners
    of a turn by other than a right angle are black."""
    h, w = raw.shape[:2]
    new, (M, b), nw, nh = north_up_turn(geo, w, h)
    turned = cv2.warpAffine(raw, np.hstack([M, b[:, None]]), (nw, nh), flags=cv2.INTER_LANCZOS4,
                            borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    return turned, new, (M, b)


def north_up_turn(geo, w, h):
    """north_up() without the pixels: (the turned geometry, (M, b), the turned canvas's width and height) for a w x h
    picture. The export dialog's size preview plans with it, so it never has to read the photo."""
    M, _, _ = north_up_matrix(geo)
    corners = np.array([[-0.5, -0.5], [w - 0.5, -0.5], [w - 0.5, h - 0.5], [-0.5, h - 0.5]]) @ M.T
    lo, hi = corners.min(0), corners.max(0)
    b = -0.5 - lo
    nw, nh = int(math.ceil(hi[0] - lo[0] - 1e-6)), int(math.ceil(hi[1] - lo[1] - 1e-6))
    new = Geometry(geo.lat0, geo.lon0, M @ geo.A, M @ geo.t + b, None if geo.coef is None else geo.coef @ M.T,
                   geo.deg, geo.rmax, geo.dist)
    return new, (M, b), nw, nh


# ---------------------------------------------------------------- sidecar
#
# The canonical sidecar name keeps the image's own extension ("moon.tif.atlas.json"), so "moon.tif" and "moon.jpg"
# never collide (bugs-overview BUG-05: both used to map to the same "moon.atlas.json", and locating one silently
# replaced the other's geometry and edits). A legacy sidecar ("moon.atlas.json", from before this change) is still
# read, but only when it was actually written for the image being asked about: its recorded basename and image
# signature (size + mtime) must both match. That guards against two images of the same stem (or a stale legacy file
# left over from a deleted image) donating one's edits to the other. A legacy file that does not validate is treated
# as absent, never as damaged -- it may genuinely belong to a different file next to this one.
def sidecar_path(image):
    """The canonical sidecar for image, including its extension so same-stem images never collide."""
    return image + '.atlas.json'


def _legacy_sidecar_path(image):
    return os.path.splitext(image)[0] + '.atlas.json'


def _read_sidecar_dict(path):
    """The sidecar's JSON object, or (None, problem) if it cannot be read as one. Never raises."""
    try:
        with open(path) as fh:
            d = json.load(fh)
    except OSError:
        return None, None                                    # simply absent: not a problem worth reporting
    except ValueError as e:
        return None, dict(problem=f'{os.path.basename(path)} is damaged ({e.__class__.__name__})')
    if not isinstance(d, dict):
        return None, dict(problem=f'{os.path.basename(path)} is damaged (not a JSON object)')
    return d, None


def resolve_sidecar(image):
    """(path, dict) of the sidecar that actually belongs to image, or (canonical_path, None) if there is none yet.
    Prefers the canonical per-extension path; falls back to the legacy shared-stem path only when its recorded
    image basename and signature both match -- never to paper over a damaged or missing canonical file, and never
    for an ambiguous legacy file whose ownership cannot be confirmed."""
    canonical = sidecar_path(image)
    d, problem = _read_sidecar_dict(canonical)
    if d is not None or problem is not None:
        return canonical, (d if d is not None else dict(problem=problem['problem']))
    legacy = _legacy_sidecar_path(image)
    if legacy == canonical:                                   # image already has no extension: nothing to fall back to
        return canonical, None
    d, problem = _read_sidecar_dict(legacy)
    if d is None:
        return canonical, None
    try:
        sig = image_signature(image)
    except OSError:
        return canonical, None
    if d.get('image') != os.path.basename(image) or not matches_image(d.get('image_signature'), sig):
        return canonical, None                                # an ambiguous/foreign legacy file: never adopted
    return legacy, d


@functools.lru_cache(maxsize=256)
def _digest(path, dev, ino, size, modified, changed):
    return sha256_file(path)


def image_signature(image):
    st = os.stat(image)
    digest = _digest(os.path.abspath(image), st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    return dict(size_bytes=st.st_size, mtime=round(st.st_mtime, 3), sha256=digest)


def matches_image(record, sig):
    # Older records predate digests. Upgrade them on the next save.
    return record == sig or record == dict(size_bytes=sig['size_bytes'], mtime=sig['mtime'])


def preserve_sidecar(path):
    backup = path + '.recovery-' + str(time.time_ns())
    with open(path, 'rb') as src, open(backup, 'xb') as dst:
        shutil.copyfileobj(src, dst)
    return backup


def save_geo(image, geo, quality, width, height, **extra):
    """Always written to the canonical per-extension sidecar. A validated legacy sidecar for this same image is
    left in place (so an older tool pointed at it still sees the previous geometry) but is no longer read once the
    canonical file exists, which load_geo()/resolve_sidecar() prefer. Held under the same cross-process file lock
    as the viewer's edit writes (bugs-overview BUG-04/BUG-14), so a relocate from one process and an edit save from
    another can never interleave their read-modify-write of the one sidecar."""
    p = sidecar_path(image)
    with file_lock(p):
        d = {}
        src, existing = resolve_sidecar(image)
        if existing and 'problem' not in existing and existing.get('schema') not in (SIDECAR_SCHEMA, *OLD_SCHEMAS):
            raise SystemExit('unsupported sidecar version, preserved unchanged. Update LunarAtlas first.')
        if existing and 'edits' in existing:
            from atlas_view import newer_edits
            if reason := newer_edits(existing['edits']):
                raise SystemExit(reason)
        if existing and ('problem' in existing or not matches_image(existing.get('image_signature'), image_signature(image))):
            backup = preserve_sidecar(src)
            print(f'Previous positioning and edits preserved in {backup}. Use copy-edits from the original photo to reapply them.')
            existing = None
        if existing is not None and 'problem' not in existing:    # keep whatever else was stored next to the
            d = dict(existing)                                    # geometry, from the canonical or a validated legacy file
        d['fit_id'] = os.urandom(12).hex()
        d.update(schema=SIDECAR_SCHEMA, image=os.path.basename(image), image_signature=image_signature(image),
                 width=width, height=height, geometry=geo.as_dict(), quality=quality,
                 derived=dict(radius_px=round(geo.radius_px, 1), km_per_px=round(geo.km_per_px, 4),
                              north_angle_deg=round(geo.north_angle, 2), mirrored=bool(geo.mirrored),
                              libration_lat=round(geo.lat0, 3), libration_lon=round(geo.lon0, 3)),
                 located=time.strftime('%Y-%m-%d %H:%M:%S'), **extra)
        write_json_atomic(p, d, indent=1)
    return p


def write_json_atomic(path, data, **kw):
    def write(tmp):
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(data, fh, **kw)
    write_atomic(path, write)


def load_geo(image):
    """(Geometry, sidecar dict). The geometry is None when the sidecar is missing, damaged, of an unknown
    schema or made for a different version of the image; the dict's 'problem' then says which."""
    p, d = resolve_sidecar(image)
    if d is None:
        return None, None
    if 'problem' in d and set(d) == {'problem'}:
        return None, d
    if d.get('schema') != SIDECAR_SCHEMA and d.get('schema') not in OLD_SCHEMAS:
        return None, dict(d, problem=f"{os.path.basename(p)} has unsupported schema {d.get('schema')!r}")
    try:
        sig = image_signature(image)
    except OSError:
        return None, dict(d, problem=f'{os.path.basename(image)} is missing (its sidecar is still here)')
    if not matches_image(d.get('image_signature'), sig):
        return None, dict(d, problem='image changed since it was located')
    try:
        return Geometry.from_dict(d['geometry']), d
    except (KeyError, TypeError, ValueError) as e:
        return None, dict(d, problem=f'{os.path.basename(p)}: {e}')

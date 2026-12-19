"""Where the tools keep their files, the same from a checkout and from the packaged app (PyInstaller).

From a checkout the reference data stays in lunaratlas/data and .env next to tool_settings.py, as before. The packaged
app's own folder is read-only (and signed on macOS), so there both live in the user's application-data folder.
LUNARATLAS_DATA overrides the data folder either way.
"""
import contextlib
import os
import sys
import tempfile
import shutil
import struct
import time as _time

import cv2
import numpy as np

FROZEN = bool(getattr(sys, 'frozen', False))
HERE = os.path.dirname(os.path.abspath(__file__))
APP = 'LunarAtlas'


def user_dir(kind):
    """The per-user folder of this platform for kind 'data' or 'cache' (not created here)."""
    home = os.path.expanduser('~')
    if sys.platform == 'darwin':
        base = os.path.join(home, 'Library', 'Caches' if kind == 'cache' else 'Application Support')
    elif sys.platform == 'win32':
        base = os.environ.get('LOCALAPPDATA') or os.path.join(home, 'AppData', 'Local')
        return os.path.join(base, APP, 'Cache' if kind == 'cache' else 'Data')
    else:
        base = (os.environ.get('XDG_CACHE_HOME') if kind == 'cache' else os.environ.get('XDG_DATA_HOME')) or \
            os.path.join(home, '.cache' if kind == 'cache' else os.path.join('.local', 'share'))
    return os.path.join(base, APP if sys.platform == 'darwin' else APP.lower())


def same_folder(a, b):
    """True when the real paths a and b name one folder: also when they differ only in case on a case-insensitive
    volume (macOS, Windows; review MW-04), which a plain string comparison would call two folders."""
    if os.path.normcase(a) == os.path.normcase(b):
        return True
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def work_folder():
    """The launcher's default work folder: ~/Pictures/LunarAtlas, or ~/LunarAtlas without a Pictures folder."""
    home = os.path.expanduser('~')
    pics = os.path.join(home, 'Pictures')
    return os.path.join(pics if os.path.isdir(pics) else home, 'LunarAtlas')


# ---------------------------------------------------------------- image/export identity
#
# Shared here (not in atlas_app.py or lunaratlas.py, which cannot import each other without a cycle) so the
# launcher's recent-photos list and the CLI's batch mode agree on what counts as an image and what is one of
# LunarAtlas's own exports (bugs-overview BUG-13: App.recent() used to list every image file, including its own
# IMAGE_atlas….ext exports, as an unsolved photo).
IMAGE_EXT = ('.tif', '.tiff', '.png', '.jpg', '.jpeg', '.fit', '.fits', '.fts')      # FITS: atlas_fits
_ATLAS_RE = None


def is_export_name(name):
    """True for a name this app would itself have written as a default export (IMAGE_atlas….ext,
    IMAGE_atlas_NAME.ext): the stem ends in "_atlas" or contains "_atlas_", in any case (macOS and Windows file names
    are case-insensitive, so IMAGE_ATLAS.tif is the same name to the user; review MW-04)."""
    global _ATLAS_RE
    if _ATLAS_RE is None:
        import re
        _ATLAS_RE = re.compile(r'_atlas(_|$)', re.IGNORECASE)
    stem = os.path.splitext(name)[0]
    return bool(_ATLAS_RE.search(stem))


FONTS = os.path.join(HERE, 'fonts')          # the bundled label fonts (OFL), shipped with the app: no download
DATA = os.environ.get('LUNARATLAS_DATA') or (os.path.join(user_dir('data'), 'data') if FROZEN else os.path.join(HERE, 'data'))
CACHE = user_dir('cache')


def self_command(*args):
    """argv that runs a lunaratlas.py subcommand in a new process: the packaged app runs itself."""
    if FROZEN:      # the console twin of the windowed app, when there is one (Windows: its output reaches the pipe)
        cli = os.path.join(os.path.dirname(sys.executable), 'lunaratlas-cli' + ('.exe' if sys.platform == 'win32' else ''))
        return [cli if os.path.exists(cli) else sys.executable, *args]
    return [sys.executable, os.path.join(HERE, 'lunaratlas.py'), *args]


_UMASK = os.umask(0)
os.umask(_UMASK)


# ---------------------------------------------------------------- cross-process file lock
#
# threading.Lock() alone only serializes callers inside one process; two processes with the same image open (the
# launcher's `view` subprocess and a second `lunaratlas.py` CLI invocation, or two viewer servers pointed at one
# work folder) can still race on the same sidecar (bugs-overview BUG-04/BUG-14). This advisory lock is held on a
# "<sidecar>.lock" file beside the sidecar, using flock on POSIX and a byte-range lock on Windows; it is never
# deleted, so a process that opens it after another is already waiting never has the file disappear under it.
def _lock_path(path):
    return path + '.lock'


if sys.platform == 'win32':
    import msvcrt

    @contextlib.contextmanager
    def file_lock(path, timeout=30):
        lp = _lock_path(path)
        fh = open(lp, 'a+b')
        try:
            t0 = _time.monotonic()
            while True:
                try:
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if _time.monotonic() - t0 > timeout:
                        raise TimeoutError(f'timed out waiting for the lock on {os.path.basename(path)}') from None
                    _time.sleep(0.05)
            try:
                yield
            finally:
                try:
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass
        finally:
            fh.close()
else:
    import fcntl

    @contextlib.contextmanager
    def file_lock(path, timeout=30):
        lp = _lock_path(path)
        fh = open(lp, 'a+b')
        try:
            t0 = _time.monotonic()
            while True:
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if _time.monotonic() - t0 > timeout:
                        raise TimeoutError(f'timed out waiting for the lock on {os.path.basename(path)}') from None
                    _time.sleep(0.05)
            try:
                yield
            finally:
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass
        finally:
            fh.close()


def temp_beside(path, suffix=None):
    """A new, empty, unpredictably named temporary file in path's folder (closed, made with O_EXCL, mode 0600), to write
    and then publish(). Never path + '.part': a symlink someone planted at that name would be written through.
    suffix defaults to path's extension (cv2.imwrite picks the encoder from it)."""
    d, name = os.path.split(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=f'.{name}.', suffix=os.path.splitext(name)[1] if suffix is None else suffix, dir=d)
    os.close(fd)
    return tmp


def publish(tmp, path):
    """tmp (from temp_beside) becomes path, with the mode a file made in the ordinary way would have."""
    try:
        os.chmod(tmp, 0o666 & ~_UMASK)
    except OSError:
        pass
    # On Windows, os.replace can lose a race with a reader that has `path` open -- raising ERROR_ACCESS_DENIED
    # (winerror 5) or ERROR_SHARING_VIOLATION (winerror 32) depending on the handle involved -- even though
    # POSIX allows a rename over an open file unconditionally. The reader's handle is almost always released
    # within milliseconds (a `with open(...)` closes it between reads), so a short retry succeeds where a bare
    # call would not.
    for attempt in range(20):
        try:
            os.replace(tmp, path)
            return
        except OSError as e:
            if sys.platform != 'win32' or getattr(e, 'winerror', None) not in (5, 32) or attempt == 19:
                raise
            _time.sleep(0.05)


# ---------------------------------------------------------------- Unicode-safe image I/O
#
# cv2.imread/imwrite open the path themselves, and on Windows that goes through OpenCV's own ANSI-codepage path
# handling, not Python's: a non-ASCII name (an accented letter, a photo named in another script) is silently
# mojibake'd into a different filename, so the read finds nothing and the write lands somewhere else. Python's
# own open() is Unicode-correct on every platform, so read and write the bytes through it instead and hand cv2
# only the already-open data.
def cv_imread(path, flag=cv2.IMREAD_COLOR):     # cv2.imread's own default: no flag means "always 3-channel BGR"
    if os.path.splitext(str(path))[1].lower() in ('.fit', '.fits', '.fts'):
        return _fits_imread(path, flag)
    try:
        if os.path.getsize(path) > 32 << 20:
            w, h = image_size(path)
            check_space(path, w * h, copies=4)
            if sys.platform != 'win32' or str(path).isascii():
                return cv2.imread(str(path), flag)
        data = np.fromfile(path, np.uint8)      # cv2.imread's own contract: None on any failure, never raises
    except (OSError, ValueError, cv2.error):
        return None
    if data.size == 0:                          # cv2.imdecode asserts on an empty buffer instead of returning None
        return None
    try:
        return cv2.imdecode(data, flag)
    except cv2.error:
        return None


def _fits_imread(path, flag):
    """cv_imread for a FITS image (atlas_fits), honouring the same flags: UNCHANGED as it is (8- or 16-bit), GRAYSCALE
    and COLOR as 8-bit, REDUCED_* an eighth, quarter or half of the size. None when it cannot be read."""
    import atlas_fits
    try:
        im = atlas_fits.read(path)
    except (ValueError, OSError):
        return None
    reduce = {cv2.IMREAD_REDUCED_COLOR_2: 2, cv2.IMREAD_REDUCED_COLOR_4: 4, cv2.IMREAD_REDUCED_COLOR_8: 8,
              cv2.IMREAD_REDUCED_GRAYSCALE_2: 2, cv2.IMREAD_REDUCED_GRAYSCALE_4: 4, cv2.IMREAD_REDUCED_GRAYSCALE_8: 8}.get(flag)
    if reduce:
        im = cv2.resize(im, (max(1, im.shape[1] // reduce), max(1, im.shape[0] // reduce)), interpolation=cv2.INTER_AREA)
    if flag == cv2.IMREAD_UNCHANGED or flag == -1:
        return im
    if flag & cv2.IMREAD_ANYDEPTH == 0 and im.dtype != np.uint8:
        im = (im // 257).astype(np.uint8)
    gray = flag in (cv2.IMREAD_GRAYSCALE, cv2.IMREAD_REDUCED_GRAYSCALE_2, cv2.IMREAD_REDUCED_GRAYSCALE_4,
                    cv2.IMREAD_REDUCED_GRAYSCALE_8)
    if gray and im.ndim == 3:
        im = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    elif not gray and im.ndim == 2:
        im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
    return im


def app_version():
    """The packaged app's version (version.txt, written by the build), or None from a checkout."""
    try:
        with open(os.path.join(HERE, 'version.txt'), encoding='utf-8') as fh:
            return fh.read().strip() or None
    except OSError:
        return None


def publish_set(pairs):
    """Replace a related set, last entry is the completion marker. Caller owns the lock.
    Leave backups in place if recovery itself fails. A None source removes a retired member.
    """
    backups, installed = [], []
    try:
        for _, dst in reversed(pairs):
            if os.path.lexists(dst):
                if not os.path.isfile(dst) or os.path.islink(dst):
                    raise OSError(f'cannot replace {dst}')
                bak = temp_beside(dst, '.recovery')
                os.replace(dst, bak)
                backups.append((bak, dst))
        for src, dst in pairs:
            if src:
                publish(src, dst)
                installed.append(dst)
    except BaseException:
        for dst in reversed(installed):
            os.remove(dst)
        for bak, dst in reversed(backups):
            os.replace(bak, dst)
        raise
    for bak, _ in backups:
        try:
            os.remove(bak)
        except OSError:
            pass


def default_output(image, suffix):
    folder, name = os.path.split(image)
    stem = os.path.splitext(name)[0]
    try:
        siblings = os.listdir(folder or '.')
    except OSError:
        siblings = []
    ambiguous = any(os.path.splitext(n)[0].casefold() == stem.casefold() and
                    os.path.splitext(n)[1].lower() in IMAGE_EXT and n != name for n in siblings)
    return os.path.join(folder, (name if ambiguous else stem) + '_atlas' + suffix)


def _tiff_size(path):
    # Classic TIFF, first directory only. Never allocate from an untrusted tag count.
    with open(path, 'rb') as f:
        header = f.read(8)
        if header[:2] not in (b'II', b'MM'):
            return None
        order = '<' if header[:2] == b'II' else '>'
        magic, offset = struct.unpack(order + 'HI', header[2:])
        if magic == 43:
            raise ValueError('BigTIFF is not supported. Export a smaller classic TIFF.')
        if magic != 42:
            return None
        f.seek(offset)
        n, = struct.unpack(order + 'H', f.read(2))
        dims = {}
        for _ in range(min(n, 4096)):
            tag, kind, count, value = struct.unpack(order + 'HHI4s', f.read(12))
            if tag in (256, 257) and count == 1 and kind in (3, 4):
                dims[tag] = struct.unpack(order + ('H' if kind == 3 else 'I'), value[:2 if kind == 3 else 4])[0]
                if len(dims) == 2:
                    return dims[256], dims[257]
    raise ValueError('TIFF dimensions are missing or unreadable')


def check_size(w, h):
    if min(w, h) <= 0 or max(w, h) >= 32767 or w * h > 400_000_000:
        raise ValueError('Choose a smaller image (up to 32,766 px per side and 400 megapixels).')
    return w, h


def check_space(path, pixels, *, copies=1, output=False):
    if pixels < 16_000_000:
        return
    if output and shutil.disk_usage(os.path.dirname(os.path.abspath(path))).free < pixels * 8 + (64 << 20):
        raise ValueError('Not enough free space for this export and its temporary files.')
    if sys.platform == 'win32':
        import ctypes
        status = (ctypes.c_ulonglong * 8)()
        status[0] = 64
        total = status[1] if ctypes.windll.kernel32.GlobalMemoryStatusEx(status) else 0
    elif hasattr(os, 'sysconf'):
        total = os.sysconf('SC_PHYS_PAGES') * os.sysconf('SC_PAGE_SIZE')
    else:
        total = 0
    if total > 0 and pixels * copies * 8 > total * 0.75:
        raise ValueError('This operation would use too much memory. Reduce the image size or choose a smaller export.')


def image_size(path):
    """(width, height) of a photo from its header (FITS included), without decoding it."""
    if os.path.splitext(str(path))[1].lower() in ('.fit', '.fits', '.fts'):
        import atlas_fits
        s = atlas_fits.size(path)
        if s is None:
            raise OSError(f'{os.path.basename(path)} is not a FITS image LunarAtlas reads')
        return check_size(*s)
    from PIL import Image
    try:
        size = _tiff_size(path)
        if size:
            return check_size(*size)
        with Image.open(path) as im:
            return check_size(*im.size)
    except (struct.error, Image.DecompressionBombError) as e:
        raise ValueError(f'Cannot safely read the image dimensions: {e}') from None


def cv_imwrite(path, img, params=()):
    if img.nbytes > 32 << 20 and (sys.platform != 'win32' or str(path).isascii()):
        return cv2.imwrite(str(path), img, params)
    ok, buf = cv2.imencode(os.path.splitext(path)[1], img, list(params))
    if not ok:
        return False
    try:
        buf.tofile(path)                        # cv2.imwrite's own contract: False on any failure, never raises
    except OSError:
        return False
    return True


def private_dir(path):
    """Create path (and parents) for files only this user reads (photos' tiles and thumbnails): mode 0700 where the
    platform has modes. An existing folder is tightened only when it is ours to write to (a read-only one stays as it is)."""
    new = not os.path.isdir(path)
    os.makedirs(path, mode=0o700, exist_ok=True)
    if os.name == 'posix' and (new or os.access(path, os.W_OK)):
        try:
            os.chmod(path, 0o700)
        except OSError:
            pass

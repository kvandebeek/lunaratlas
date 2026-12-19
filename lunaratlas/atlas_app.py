"""`lunaratlas.py app`: the launcher for people who do not use a terminal (also what the packaged app runs).

The browser page (viewer/app.html) takes an image, copies it into the work folder (~/Pictures/LunarAtlas), runs
`lunaratlas.py locate` on it in its own process with the progress on the page, and then opens it in the viewer on the
same server. The work folder keeps the copies with their sidecars and exports, so an image located once opens at once.

A browser hands over a file's bytes, never its path: hence the copy. A capture time the name does not carry (the
SharpCap / WinJUPOS stamp that close-ups need) is asked on the page and written into the copy's name.

The page shows in an app window of its own when pywebview is there (WebKit on macOS, Edge WebView2 on Windows): closing
the window stops everything. Otherwise it opens in the browser, and the launcher stops by itself a few minutes after
the last page was closed (the pages ping it), so nothing is left running unseen.
"""
import errno
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import threading
import subprocess
import time
import http.client
from datetime import datetime

import cv2
import numpy as np

import atlas_equipment as eq
from atlas_ephem import SHARPCAP
from atlas_geo import load_geo, sha256_file, sidecar_path
from atlas_paths import (app_version, file_lock, image_size, CACHE, IMAGE_EXT, _UMASK, cv_imread, is_export_name, private_dir, publish, self_command,
                         same_folder, temp_beside, user_dir, work_folder)
from atlas_view import (PAGE, ExportJob, Server, Session, open_folder, open_in_browser, run_server, start_server,
                        tile_dir)

PING = b'lunaratlas'
THUMBNAIL_SLOTS = threading.BoundedSemaphore(2)
ALIGN_SIDE = 2000                                   # the Place it by hand page's picture: its longest side, px    # TIFF/PNG decode is full-frame; do not run six at once
MAX_UPLOAD = 4 << 30                           # one photo: mosaics of hundreds of MB are real, 4 GB is not a photo
SPARE = 200 << 20                              # disk space an upload leaves free


def copy_name(name, when):
    """A safe file name for the copy; with when ('YYYY-MM-DDTHH:MM', UTC) and no time in the name, the SharpCap stamp
    in front."""
    base = os.path.basename(name.replace('\\', '/'))
    stem, ext = os.path.splitext(base)
    if ext.lower() not in IMAGE_EXT:
        raise ValueError(f'{base}: not a TIFF, PNG or JPEG image')
    stem = re.sub(r'[^\w.\- ]+', '_', stem).strip(' .') or 'image'
    if when and not SHARPCAP.search(stem):
        t = datetime.strptime(when, '%Y-%m-%dT%H:%M')
        stem = f'{t:%Y-%m-%d-%H%M}_0-{stem}'
    return stem + ext.lower()


# os.link() errno values that mean "this filesystem has no hard links" rather than "you may not": the name is
# then claimed with an exclusive create instead (see App.claim), which is just as atomic.
NO_HARD_LINKS = frozenset(n for n in (getattr(errno, a, None) for a in
                          ('EOPNOTSUPP', 'ENOTSUP', 'ENOSYS', 'EPERM', 'EXDEV', 'EMLINK')) if n is not None)


class App:
    def __init__(self, folder, log):
        self.folder, self.log = folder, log
        self.phase, self.path, self.error, self.job = 'idle', None, None, None
        self.cancelled = False
        self.lines: list[str] = []
        self.batch = None                           # the queue of several photos: dict(job, results, cancelled)
        self.server: Server | None = None
        self.window = None                          # the pywebview window, when there is one
        self.seen = time.monotonic()                # last request from a page (browser mode: the idle exit)
        self.admission = threading.RLock()
        self.pending = None
        self.stopping = False
        self.viewer_seen = -1e9
        self.requests = {}
        self.request_states = {}
        self.current_request = None
        self.history = os.path.join(user_dir('data'), 'imports-' + hashlib.sha256(os.fsencode(os.path.realpath(folder))).hexdigest()[:16] + '.json')
        try:
            with open(self.history, encoding='utf-8') as f:
                items = json.load(f)
            self.ingested = {i for i in items if isinstance(i, str) and os.path.realpath(i) == i and os.path.isfile(i)} if isinstance(items, list) else set()
        except (OSError, ValueError):
            self.ingested = set()             # images handed over (--ingest) outside the work folder
        self.handoff, self.handoff_shown = 0, 0     # how many were handed over, and the last one a page took up

    def say(self, *a):
        line = ' '.join(str(x) for x in a)
        self.lines.append(line)
        self.log(line)

    # ------------------------------------------------------------ routes
    def get(self, h, p):
        self.seen = time.monotonic()
        if p == '/app/capabilities':
            h.json(receive(None, None))
        elif p == '/app/ping':
            h.reply(PING, 'text/plain')
        elif p == '/app' or (p in ('/', '/index.html') and h.srv.session is None):
            h.file(os.path.join(PAGE, 'app.html'), 'text/html; charset=utf-8')
        elif p == '/app/status':
            if self.server and self.server.session and h.path.endswith('?viewer=' + self.server.session.sid):
                self.viewer_seen = time.monotonic()
            h.json(self.status())
        elif p == '/app/receipt':
            from urllib.parse import parse_qs, urlsplit
            key = parse_qs(urlsplit(h.path).query).get('request', [''])[0]
            if key == self.current_request and self.requests.get(key) == self.path:
                self.request_states[key] = self.receipt()
            h.json(self.request_states.get(key, dict(status='unknown')))
        elif p == '/app/recent':
            h.json(dict(folder=self.folder, images=self.recent()))
        elif p == '/app/thumb':
            self.thumb(h)
        elif p == '/settings':
            h.file(os.path.join(PAGE, 'settings.html'), 'text/html; charset=utf-8')
        elif p == '/app/equipment':
            h.json(equipment_state())
        elif p == '/app/data':
            import atlas_data
            h.json(atlas_data.datasets())
        elif p == '/app/batch':
            h.json(self.batch_status())
        elif p == '/app/update':                       # the update notice (off unless asked for in Settings)
            import atlas_update
            h.json(atlas_update.status())
        elif p == '/align':                            # Place it by hand
            h.file(os.path.join(PAGE, 'align.html'), 'text/html; charset=utf-8')
        elif p == '/app/align/image':
            self.thumb(h, ALIGN_SIDE)
        elif p == '/app/align/info':
            self.align_info(h)
        elif p == '/app/folders':
            h.json(self.folders())
        else:
            return False
        return True

    def post(self, h, p):
        if self.stopping:
            return h.json(dict(error='LunarAtlas is stopping.'), 409) or True
        if p == '/app/upload':
            self.upload(h)
        elif p in ('/app/locate', '/app/open'):
            try:
                o = h.body()
                path = self.inside(o.get('path'))
            except (ValueError, AttributeError) as e:
                return h.json(dict(error=str(e)), 400) or True
            if self.phase in ('locating', 'opening') or (self.batch and self.batch['job'].proc.poll() is None):
                return h.json(dict(error='busy with another image'), 409) or True
            s = self.server.session if self.server else None
            if s and s.job and s.job.state == 'running':
                # opening another image would replace server.session, and with it the only reference to this
                # export job: it would keep running but untracked (claude-findings.md C-02), reported nowhere,
                # not stopped on quit, and ignored by the idle-exit timer
                return h.json(dict(error='an export of the current image is still running: wait for it, or cancel '
                                        'it from that image'), 409) or True
            setup = o.get('setup')                  # checked before anything changes: a refused request leaves the
            if setup is not None and (not isinstance(setup, str) or eq.find(setup) is None):     # current photo as it is
                return h.json(dict(error='that setup is not in the equipment any more'), 400) or True
            stamp = o.get('time')
            if stamp is not None:
                from atlas_ephem import parse_when
                try:
                    if not isinstance(stamp, str):
                        raise ValueError('Enter the capture time in UTC.')
                    parse_when(stamp)
                except ValueError as exc:
                    return h.json(dict(error=str(exc)), 400) or True
            if self.pending:
                return h.json(dict(error='Another photo is waiting. Finish the handoff first.'), 409) or True
            if self.current_request and path != self.path:
                self.request_states[self.current_request] = self.receipt()
                self.current_request = None
            self.path, self.error, self.lines = path, None, []
            if p == '/app/locate':
                self.locate(path, bool(o.get('force')), setup, bool(o.get('any_scale')), stamp)
            else:
                self.open(path)
            h.json(dict(ok=True))
        elif p in ('/app/equipment', '/app/equipment/add'):
            try:
                o = h.body()
                if p == '/app/equipment':
                    eq.save(o.get('equipment') if isinstance(o, dict) else None)
                    return h.json(equipment_state()) or True
                _, sid = eq.add(o.get('telescope'), o.get('barlow'), o.get('camera'), o.get('binning') or 1)
            except (ValueError, AttributeError, TypeError, StopIteration) as e:
                return h.json(dict(error=str(e) or 'not a valid equipment entry'), 400) or True
            except OSError as e:
                return h.json(dict(error=f'could not save the equipment: {e.strerror or e}'), 500) or True
            h.json(dict(equipment_state(), setup=sid))
        elif p == '/app/batch':                        # several photos: located and exported one after the other
            try:
                o = h.body()
                paths = [self.inside(q) for q in (o.get('paths') or [])] if isinstance(o, dict) else []
                if not paths:
                    raise ValueError('no photos to do')
                fmt = o.get('format') if o.get('format') in ('jpg', 'png', 'tiff') else 'jpg'
                size = int(o['max_size']) if o.get('max_size') else None
                if size is not None and not 256 <= size <= 100000:
                    raise ValueError('the longest side must be between 256 and 100000 px')
            except (ValueError, AttributeError, TypeError) as e:
                return h.json(dict(error=str(e)), 400) or True
            if self.busy() or self.phase == 'equipment' or self.pending:
                return h.json(dict(error='LunarAtlas is busy with a photo or an export: try again when it is done'), 409) or True
            self.start_batch(paths, fmt, size, bool(o.get('skip_existing')))
            h.json(dict(ok=True))
        elif p == '/app/align':
            self.align(h)
        elif p == '/app/update':
            import atlas_update
            try:
                o = h.body()
            except ValueError as e:                    # not JSON: an answer, not a dropped connection
                return h.json(dict(error=str(e) or 'not a valid request'), 400) or True
            h.json(atlas_update.set_enabled(bool(o.get('enabled')) if isinstance(o, dict) else False))
        elif p == '/app/batch/cancel':
            b = self.batch
            if b and b['job'].proc.poll() is None:
                b['cancelled'] = True
                b['job'].proc.terminate()
            h.json(dict(ok=bool(b)))
        elif p == '/app/data':                         # Settings › Data on this computer
            import atlas_data
            try:
                o = h.body()
                key = o.get('key') if isinstance(o, dict) else None
                if o.get('action') == 'refresh' and key == 'names':
                    if self.busy():
                        return h.json(dict(error='a photo is being located or exported: try again when it is done'), 409) or True
                    before, after = atlas_data.refresh_names(self.log)
                    return h.json(dict(message=f'IAU names fetched again: {after} features (before: {before or "none"}).')) or True
                if o.get('action') == 'remove':
                    if self.busy():
                        return h.json(dict(error='Wait for the current job before clearing data.'), 409) or True
                    s = self.server.session if self.server else None
                    keep = (tile_dir(s.image),) if s else ()            # the open photo keeps its tiles
                    freed = atlas_data.remove(key, keep=keep)
                    return h.json(dict(message=f'{atlas_data.human(freed)} freed.')) or True
                raise ValueError('unknown data action')
            except (ValueError, AttributeError) as e:
                return h.json(dict(error=str(e)), 400) or True
            except SystemExit as e:                    # a download that could not be made: the old list stays
                return h.json(dict(error=str(e.code)), 502) or True
        elif p == '/app/folder':
            os.makedirs(self.folder, exist_ok=True)
            h.json(dict(ok=open_folder(self.folder), folder=self.folder))    # not ok: the page shows where it is
        elif p == '/app/folders/open':                 # Settings: one of folders() by its key, never a path
            try:
                where = self.folders().get((h.body() or {}).get('which'))
            except (AttributeError, TypeError):
                where = None
            if not where:
                return h.json(dict(error='no such folder'), 400) or True
            os.makedirs(where, exist_ok=True)
            h.json(dict(ok=open_folder(where), folder=where))
        elif p == '/app/cancel':
            h.json(dict(ok=self.cancel()))
        elif p == '/app/quit':
            h.json(dict(ok=True))
            self.quit()
        elif p == '/app/focus':                        # a second start: bring the window forward instead
            if self.window is not None:
                self.window.restore()
                self.window.show()
            h.json(dict(window=self.window is not None))
        elif p == '/app/handoff/seen':                  # a page took up a handed-over image: other pages leave it
            try:
                n = int((h.body() or {}).get('n'))
            except (ValueError, AttributeError, TypeError):
                return h.json(dict(error='no handoff number'), 400) or True
            self.handoff_shown = max(self.handoff_shown, min(n, self.handoff))
            h.json(dict(ok=True))
        elif p == '/app/handoff/accept':
            o = h.body()
            session = h.srv.session
            if (not session or not self.pending or not isinstance(o, dict) or o.get('sid') != session.sid
                    or self.pending[0] != o.get('request') or self.busy()):
                return h.json(dict(error='Image changed or Atlas is busy'), 409) or True
            self.current_request, path = self.pending
            self.pending = None
            self.ingest(path)
            h.json(dict(ok=True))
        elif p == '/app/ingest':
            try:
                o = h.body()
                path = os.path.realpath(o.get('path')) if isinstance(o, dict) else None
                if not path or os.path.splitext(path)[1].lower() not in IMAGE_EXT or not os.path.isfile(path):
                    raise ValueError('the supplied path is not a readable TIFF, PNG or JPEG image')
                request = o.get('request') or secrets.token_hex(16)
                if not isinstance(request, str) or not re.fullmatch('[a-zA-Z0-9_-]{1,80}', request):
                    raise ValueError('invalid request ID')
                if request in self.requests:
                    if self.requests[request] != path:
                        raise ValueError('request ID belongs to another photo')
                    return h.json(dict(ok=True, request=request, status='accepted', version=app_version())) or True
                if self.busy() or self.phase == 'equipment' or self.pending:
                    return h.json(dict(error='busy with another image', status='busy'), 409) or True
                width, height = image_size(path)
                if o.get('protocol'):
                    from atlas_ephem import handoff
                    data = handoff(path)
                    if o['protocol'] != 1 or not data or (data.get('width'), data.get('height')) != (width, height):
                        raise ValueError('The TIFF does not match the LunarMosaic handoff record.')
                if self.current_request:
                    self.request_states[self.current_request] = self.receipt()
                if h.srv.session and time.monotonic() - self.viewer_seen < 8:
                    self.pending = (request, path)
                    self.request_states[request] = dict(status='needs_input', error='Finish editing the current photo in LunarAtlas.')
                else:
                    self.current_request = request
                    self.ingest(path)
                self.requests[request] = path
                if len(self.requests) > 256:
                    expired = next(iter(self.requests))
                    self.requests.pop(expired)
                    self.request_states.pop(expired, None)
                if self.window is not None:
                    self.window.restore()
                    self.window.show()
            except (ValueError, OSError, AttributeError, TypeError) as e:
                return h.json(dict(error=str(e)), 400) or True
            h.json(dict(ok=True, request=request, status='accepted', version=app_version()))
        else:
            return False
        return True

    def inside(self, path):
        """path, only when it is an image in the work folder (the page cannot name any other file)."""
        if not isinstance(path, str):
            raise ValueError('no image given')
        p = os.path.realpath(path)
        if (not same_folder(os.path.dirname(p), os.path.realpath(self.folder)) and p not in self.ingested) \
                or not os.path.isfile(p) \
                or os.path.splitext(p)[1].lower() not in IMAGE_EXT:
            raise ValueError('not an image in the work folder')
        return p

    # ------------------------------------------------------------ steps
    def upload(self, h):
        """The request body is the file itself (no form encoding), written in pieces: mosaics are hundreds of MB."""
        from urllib.parse import parse_qs, urlparse
        q = parse_qs(urlparse(h.path).query)
        try:
            n = h.length(MAX_UPLOAD)
            name = copy_name(q.get('name', [''])[0], q.get('time', [''])[0])
        except ValueError as e:
            return h.json(dict(error=str(e) or 'bad upload'), 413 if 'Content-Length' in str(e) else 400)
        os.makedirs(self.folder, exist_ok=True)
        if shutil.disk_usage(self.folder).free < n + SPARE:
            return h.json(dict(error='not enough free disk space for this image'), 507)
        dest = os.path.join(self.folder, name)
        stem, ext = os.path.splitext(dest)
        try:
            tmp = temp_beside(dest, '.part')
        except OSError as e:
            return h.json(dict(error=f'could not save the image: {e.strerror or e}'), 500)
        digest = hashlib.sha256()
        try:
            with open(tmp, 'wb') as fh:
                left = n
                while left:
                    chunk = h.rfile.read(min(left, 1 << 20))
                    if not chunk:
                        raise OSError('the upload was cut off')
                    fh.write(chunk)
                    digest.update(chunk)
                    left -= len(chunk)
            dest = self.place(tmp, dest, stem, ext, n, digest.hexdigest())
        except OSError as e:
            try:
                os.remove(tmp)
            except OSError:
                pass
            return h.json(dict(error=f'could not save the image: {e.strerror or e}'), 500)
        if dest is None:
            return h.json(dict(error='not a place in the work folder'), 400)
        if isinstance(dest, tuple):                                     # the same photo again: its sidecar is reused
            return h.json(dict(path=dest[0], located=self.located(dest[0]), name=os.path.basename(dest[0])))
        self.log(f'saved {dest}')
        h.json(dict(path=dest, located=False, name=os.path.basename(dest)))

    def place(self, tmp, dest, stem, ext, size, digest):
        """The uploaded bytes (in tmp) become dest, or the first "NAME (2)", "NAME (3)"… that is free. A file of that name
        with the very same bytes is the same photo: tmp is dropped and (its path,) returned, so its sidecar is reused.
        A different photo of the same name, even of the same size (uncompressed captures of one camera all have one),
        gets a name of its own and the earlier photo and its positioning stay as they were. None: not inside the folder.

        The name is claimed with a hard link, which fails if it is taken (even by another upload finishing this
        instant): two uploads racing for the same free name can no longer both "win" and have the later rename
        silently replace the earlier photo (claude-findings.md C-23).

        A filesystem without hard links (exFAT, many network shares) claims the name with an exclusive create
        instead (claim). The old "check that it is free, then rename" fallback lost a photo whenever two uploads
        passed the check together (bugs-overview BUG-03); an exclusive create cannot be won twice, so no file in
        the work folder is ever replaced (review MW-01)."""
        k = 2
        while True:
            if not same_folder(os.path.dirname(os.path.realpath(dest)), os.path.realpath(self.folder)):   # a symlink planted here
                return None
            try:
                self.claim(tmp, dest)
            except FileExistsError:
                pass                        # someone else has this name now (or already had it): fall through
            else:
                try:
                    os.chmod(dest, 0o666 & ~_UMASK)
                except OSError:
                    pass
                return dest
            if os.path.isfile(dest) and os.path.getsize(dest) == size and sha256_file(dest) == digest:
                os.remove(tmp)
                return (dest,)
            dest, k = f'{stem} ({k}){ext}', k + 1

    @staticmethod
    def claim(tmp, dest):
        """tmp becomes dest, or FileExistsError when dest is taken: never a replace of a file that was there.
        A hard link where the filesystem has them. Elsewhere an empty placeholder is created exclusively
        (O_CREAT | O_EXCL, atomic on exFAT and SMB too), so a racing upload sees the name as taken, and tmp is then
        renamed onto that placeholder, which is this upload's own. Any other error is raised as it is."""
        try:
            os.link(tmp, dest)
        except OSError as e:
            if isinstance(e, FileExistsError) or e.errno not in NO_HARD_LINKS:
                raise
        else:
            os.remove(tmp)
            return
        os.close(os.open(dest, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_BINARY', 0), 0o600))
        try:
            os.replace(tmp, dest)
        except OSError:
            try:
                os.remove(dest)             # the empty placeholder only: the name was claimed by this upload
            except OSError:
                pass
            raise

    @staticmethod
    def located(path):
        geo, _ = load_geo(path)
        return geo is not None

    def ingest(self, path):
        """An image handed over (--ingest, at start or to the running app) where it lies (review MW-02): positioned
        already, it opens; not yet, it is located first, as an upload would be. The page may then name it like an
        image in the work folder (locate again, open, its thumbnail), and the next status says it was handed over."""
        path = os.path.realpath(path)
        self.ingested.add(path)
        private_dir(os.path.dirname(self.history))
        fd = temp_beside(self.history)
        try:
            with open(fd, 'w', encoding='utf-8') as f:
                json.dump(sorted(self.ingested), f)
            os.replace(fd, self.history)
        finally:
            if os.path.exists(fd):
                os.unlink(fd)
        self.path, self.error, self.lines = path, None, []
        self.handoff += 1
        if self.located(path):
            self.open(path)
        else:
            self.locate(path, False)

    def locate(self, path, force, setup=None, any_scale=False, stamp=None):
        self.phase, self.cancelled = 'locating', False
        cmd = self_command('locate', path) + (['--force'] if force else []) + ['--ask-equipment'] \
            + (['--setup', setup] if setup else []) + (['--any-scale'] if any_scale else [])
        if stamp:
            cmd += ['--time', stamp]
        self.say(f'positioning {os.path.basename(path)}')
        self.job = None
        try:
            job = self.job = ExportJob(cmd, sidecar_path(path))
        except (OSError, RuntimeError) as exc:
            self.phase, self.error = 'failed', str(exc)
            raise

        def wait():
            job.proc.wait()
            while job.state == 'running':          # the reader thread sets the state after the last line
                threading.Event().wait(0.1)
            if self.job is not job:
                return
            self.lines += job.lines
            if self.cancelled:
                self.phase, self.error, self.cancelled = 'idle', None, False
                self.say('cancelled')
            elif job.state == 'done':
                self.open(path)
            elif eq.NEED in (job.error or ''):
                self.phase, self.error = 'equipment', None              # the page asks what took it, then again
            else:
                self.phase, self.error = 'failed', job.error
        try:
            threading.Thread(target=wait, daemon=True).start()
        except RuntimeError as exc:
            job.proc.terminate()
            job.proc.wait()
            self.phase, self.error = 'failed', str(exc)
            raise

    def open(self, path):
        self.phase = 'opening'

        def work():
            try:
                geo, side = load_geo(path)
                if geo is None:
                    raise SystemExit('this image is not positioned yet')
                g = side.get('quality_gate')
                if isinstance(g, dict) and not g.get('ok', True) and not g.get('forced'):
                    raise SystemExit('not annotated: ' + '; '.join(g.get('reasons') or ['the quality gate refused it']))
                self.say('preparing the viewer')
                assert self.server is not None
                self.server.session = Session(path, geo, side, None, self.say)       # decodes the photo only for a first open
                self.phase = 'ready'
            except SystemExit as e:
                self.phase, self.error = 'failed', str(e)
            except Exception as e:                       # noqa: BLE001  (shown on the page, the server carries on)
                self.phase, self.error = 'failed', f'{e.__class__.__name__}: {e}' if str(e) else e.__class__.__name__
        try:
            threading.Thread(target=work, daemon=True).start()
        except RuntimeError as exc:
            self.phase, self.error = 'failed', str(exc)
            raise

    def align_info(self, h):
        """What the Place it by hand page needs: the photo's size, the names to pick from, and the capture time."""
        from urllib.parse import parse_qs, urlparse
        from atlas_ephem import capture_time as taken_at
        from atlas_names import load_features
        from atlas_paths import image_size
        try:
            path = self.inside(parse_qs(urlparse(h.path).query).get('path', [''])[0])
            width, height = image_size(path)
        except (ValueError, OSError) as e:
            return h.json(dict(error=str(e)), 400)
        feats = load_features(self.log, sites=False)
        names = sorted(([f['name'], round(f['diam'], 1)] for f in feats
                        if f['cls'] in ('area', 'crater', 'relief') and (f['diam'] >= 5 or f['cls'] == 'area')),
                       key=lambda r: -r[1])
        t = taken_at(path)
        h.json(dict(name=os.path.basename(path), width=width, height=height, side=ALIGN_SIDE, names=names,
                    taken=f'{t:%Y-%m-%d %H:%M} UTC' if t else None))

    def align(self, h):
        """POST /app/align {path, marks: [{name, x, y}] in photo px, save, force}: the fit, each landmark's distance from
        where it puts it, and big craters where it puts them (to see whether it fits); with save, the photo is kept as
        positioned by hand and opened in the viewer."""
        import lunaratlas as la
        try:
            o = h.body()
            path = self.inside(o.get('path'))
            marks = o.get('marks') or []
            texts = [f"{m['name']}@{float(m['x'])},{float(m['y'])}" for m in marks]
            feats = la.load_features(self.log, sites=False)
            pairs = la.parse_landmarks(texts, feats)
            geo, res, rms, t = la.align_photo(path, pairs)
        except SystemExit as e:
            return h.json(dict(error=str(e.code)), 400)
        except (ValueError, AttributeError, TypeError, KeyError) as e:
            return h.json(dict(error=str(e) or 'not a valid landmark list'), 400)
        limit = la.align_limit(geo)
        big = [f for f in feats if f['cls'] in ('crater', 'area') and f['diam'] >= 40]
        lat = np.array([f['lat'] for f in big]); lon = np.array([f['lon'] for f in big])
        x, y, z = geo.to_image(lat, lon)
        seen = [(f, a, b) for f, a, b, c in zip(big, x, y, z) if c > 0.05]
        areas = [s_ for s_ in seen if s_[0]['cls'] == 'area' and s_[0]['diam'] >= 150]
        craters = sorted((s_ for s_ in seen if s_[0]['cls'] == 'crater'), key=lambda s_: -s_[0]['diam'])[:60]
        overlay = [dict(name=f['name'], x=round(float(a), 1), y=round(float(b), 1),     # enough to judge the fit by eye
                        r=round(float(f['diam'] / 2 / 1737.4 * geo.radius_px), 1), area=f['cls'] == 'area')
                   for f, a, b in areas + craters]
        out = dict(rms=round(rms, 2), rms_km=round(rms * geo.km_per_px, 2), limit=round(limit, 1), ok=rms <= limit,
                   residuals=[round(float(r), 2) for r in res], mirrored=bool(geo.mirrored),
                   north=round(float(geo.north_angle), 1), libration=[round(geo.lat0, 2), round(geo.lon0, 2)],
                   time=bool(t), overlay=overlay)
        if o.get('save'):
            if rms > limit and not o.get('force'):
                return h.json(dict(out, error=f'the landmarks disagree by {rms:.1f} px rms (more than {limit:.1f} px)'), 409)
            if self.busy():
                return h.json(dict(error='LunarAtlas is busy with another photo: try again when it is done'), 409)
            la.save_aligned(path, geo, pairs, res, rms, t)
            self.path, self.error, self.lines = path, None, ['positioned by hand']
            self.open(path)
            out['saved'] = True
        h.json(out)

    def start_batch(self, paths, fmt, size, skip):
        """lunaratlas.py batch over the photos, the CLI's own sequential engine: its --results file is the progress."""
        import tempfile
        private_dir(CACHE)
        fd, results = tempfile.mkstemp(prefix='batch.', suffix='.json', dir=CACHE)
        os.close(fd)
        os.remove(results)                          # written by the batch itself, after each photo
        cmd = self_command('batch', *paths, '--format', fmt, '--results', results) \
            + (['--max-size', str(size)] if size else ['--max-size', '100000']) + (['--skip-existing'] if skip else [])
        self.batch_status()
        self.say(f'naming {len(paths)} photos')
        self.batch = dict(job=ExportJob(cmd, results), results=results, cancelled=False, paths=paths)

    def batch_status(self):
        b = self.batch
        if not b:
            return dict(state='none')
        job = b['job']
        if 'final' in b:
            return b['final']
        try:
            with open(b['results'], encoding='utf-8') as fh:
                r = json.load(fh)
        except (OSError, ValueError):
            r = dict(total=len(b['paths']), results=[], current=None, pending=[os.path.basename(p) for p in b['paths']])
        running = job.proc.poll() is None or job.state == 'running'
        state = 'running' if running else 'cancelled' if b['cancelled'] else 'done' if r.get('done') else 'failed'
        status = dict(r, state=state, lines=job.lines[-12:], error=None if running or r.get('done') else job.error)
        if not running:
            b['final'] = status
            try:
                os.remove(b['results'])
            except OSError:
                pass
        return status

    def busy(self):
        s = self.server.session if self.server else None
        b = self.batch
        return (self.stopping or self.phase in ('locating', 'opening') or bool(s and s.job and s.job.state == 'running')
                or bool(b and b['job'].proc.poll() is None))

    def stop_jobs(self):
        """A locate or export still running dies with the app, not orphaned in the background."""
        s = self.server.session if self.server else None
        for job in (self.job, s.job if s else None, self.batch['job'] if self.batch else None):
            if job is not None and job.proc.poll() is None:
                job.proc.terminate()
                try:
                    job.proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    job.proc.kill()
                    job.proc.wait()
        if self.batch:
            try:
                os.remove(self.batch['results'])
            except OSError:
                pass

    def folders(self):
        """Where this app keeps things, for the Settings page: the photos, and the data and cache folders, which are
        hidden on Linux (~/.local, ~/.cache) and hard to find on macOS and Windows too (review LNX-13)."""
        return dict(work=self.folder, data=user_dir('data'), cache=CACHE)

    def quit(self):
        self.stopping = True
        if self.window is not None:
            self.window.destroy()                      # run() then stops the server
        elif self.server is not None:
            threading.Thread(target=self.server.shutdown, daemon=True).start()

    def receipt(self):
        failed = 'refused' if self.error and self.error.startswith('not annotated') else 'failed'
        if self.error and 'needs its capture time' in self.error:
            failed = 'needs_input'
        status = {'ready': 'ready', 'equipment': 'needs_input', 'failed': failed, 'idle': 'cancelled'}.get(self.phase, 'working')
        return dict(status=status, error=self.error, request=self.current_request, version=app_version())

    def status(self):
        lines = self.lines + (self.job.lines if self.job and self.phase == 'locating' else [])
        refused = bool(self.error and self.error.startswith('not annotated'))
        session = self.server.session if self.server else None
        return dict(phase=self.phase, viewer=session.sid if session else None, viewer_active=time.monotonic() - self.viewer_seen < 8,
                    pending=self.pending[0] if self.pending else None, path=self.path, name=os.path.basename(self.path or ''), error=self.error,
                    refused=refused, lines=lines[-60:], handoff=self.handoff, handoff_shown=self.handoff_shown)

    def cancel(self):
        """Stop a locate that runs (the page's Cancel): True when there was one. Opening takes seconds and runs on."""
        if self.phase == 'equipment':                 # the page's question was put away: nothing waits for it
            self.phase = 'idle'
            return True
        if self.phase != 'locating' or self.job is None or self.job.proc.poll() is not None:
            return False
        self.cancelled = True
        self.job.proc.terminate()
        return True

    def thumb(self, h, side=160):
        """/app/thumb?path=…: a small JPEG of an image in the work folder, kept in the cache folder. side=ALIGN_SIDE: the
        working picture of the Place it by hand page."""
        from urllib.parse import parse_qs, urlparse
        try:
            path = self.inside(parse_qs(urlparse(h.path).query).get('path', [''])[0])
        except ValueError:
            return h.send_error(404)
        st = os.stat(path)
        key = hashlib.sha1(f'{path}|{st.st_size}|{st.st_mtime}|{side}'.encode()).hexdigest()[:20]
        out = os.path.join(CACHE, 'thumbs', key + '.jpg')
        if not os.path.exists(out):
            # OpenCV only reduces JPEG during decode.  A cold page of large
            # TIFF mosaics otherwise starts one full-frame decode per browser
            # connection (normally six), easily exhausting RAM.
            with THUMBNAIL_SLOTS:
                data = thumbnail(path, side, reduce=side <= 400)
            if data is None:
                return h.send_error(404)
            private_dir(CACHE)
            private_dir(os.path.dirname(out))
            tmp = temp_beside(out)
            with open(tmp, 'wb') as fh:
                fh.write(data)
            publish(tmp, out)
            from atlas_view import evict_cache
            evict_cache(keep=(out,))
        else:
            os.utime(out, None)
        h.file(out, 'image/jpeg', cache=True)

    def recent(self):
        """The images in the work folder, newest first, with when they were taken and how far they got:
        status 'solved', 'low' (the quality gate refused it; forced: named anyway) or 'unsolved' (not located, or it failed)."""
        out = []
        try:
            names = os.listdir(self.folder)
        except OSError:
            names = []
        paths = {os.path.realpath(os.path.join(self.folder, n)) for n in names if not os.path.islink(os.path.join(self.folder, n))}
        for p in paths | self.ingested.copy():
            n = os.path.basename(p)
            if n.startswith('.') or os.path.splitext(n)[1].lower() not in IMAGE_EXT or not os.path.isfile(p) \
                    or is_export_name(n):       # hidden: macOS's ._NAME metadata files on exFAT and network shares
                continue
            try:
                geo, side = load_geo(p)
                st = os.stat(p)
                when = taken(p)
            except (OSError, ValueError, TypeError, AttributeError):
                continue
            g = side.get('quality_gate') if isinstance(side, dict) else None
            low = isinstance(g, dict) and not g.get('ok', True)
            reasons = [r for r in (g.get('reasons') or []) if isinstance(r, str)] if low and isinstance(g, dict) else []
            out.append(dict(name=n, path=p, mtime=st.st_mtime, size=st.st_size, located=geo is not None,
                            status='unsolved' if geo is None else 'low' if low else 'solved', reasons=reasons,
                            forced=bool(low and isinstance(g, dict) and g.get('forced')), taken=when))
        return sorted(out, key=lambda r: -r['mtime'])[:30]


def equipment_state():
    """What the page shows: the equipment, every setup (ticked off too) with its scale, the recent ones first."""
    d = eq.load()
    rows = []
    for s in eq.setups(d, include_unused=True):
        r = dict(s, text=eq.text(s), arcsec=round(eq.arcsec_per_px(s), 4))
        if s.get('width'):
            r['field_arcmin'] = [round(s['width'] * r['arcsec'] / 60, 1), round(s['height'] * r['arcsec'] / 60, 1)]
        rows.append(r)
    return dict(equipment=d, setups=rows, recent=d['recent'])


def taken(path):
    """When the photo was taken: the SharpCap / WinJUPOS stamp in the name ('YYYY-MM-DD HH:MM UTC'), else the camera's
    EXIF time ('YYYY-MM-DD HH:MM', local), else None."""
    m = SHARPCAP.search(os.path.basename(path))
    if m:
        from datetime import datetime
        try:
            stamp = datetime.strptime('-'.join(m.group(1, 2, 3)) + ' ' + ':'.join(m.group(4, 5)), '%Y-%m-%d %H:%M')
        except ValueError:
            return None
        return stamp.strftime('%Y-%m-%d %H:%M UTC')
    if os.path.splitext(path)[1].lower() in ('.fit', '.fits', '.fts'):
        from atlas_fits import capture_time as fits_time       # a FITS header's DATE-OBS (UTC)
        t = fits_time(path)
        return f'{t:%Y-%m-%d %H:%M} UTC' if t else None
    if os.path.splitext(path)[1].lower() not in ('.jpg', '.jpeg', '.tif', '.tiff'):
        return None
    try:
        from PIL import Image
        with Image.open(path) as im:
            ex = im.getexif()
            t = ex.get_ifd(0x8769).get(36867) or ex.get(306)              # DateTimeOriginal, else DateTime
    except Exception:                                                    # no EXIF, a huge or odd file: no time
        return None
    m = re.match(r'(\d{4}):(\d{2}):(\d{2}) (\d{2}):(\d{2})', str(t or ''))
    return f'{m[1]}-{m[2]}-{m[3]} {m[4]}:{m[5]}' if m else None


def thumbnail(path, side=160, reduce=True):
    """JPEG bytes of the image at most side px, stretched from the 0.5 to 99.8 percentile (16-bit and dark photos
    show), or None when it cannot be read. reduce: let OpenCV decode a JPEG at an eighth (a small thumbnail)."""
    im = None
    for flag in ((cv2.IMREAD_REDUCED_COLOR_8,) if reduce else ()) + (cv2.IMREAD_UNCHANGED,):
        im = cv_imread(path, flag)
        if im is not None:
            break
    if im is None:
        return None
    if im.ndim == 3 and im.shape[2] == 4:
        im = im[..., :3]
    k = side / max(im.shape[:2])
    if k < 1:
        im = cv2.resize(im, (max(1, round(im.shape[1] * k)), max(1, round(im.shape[0] * k))), interpolation=cv2.INTER_AREA)
    im = im.astype(np.float32)
    lo, hi = np.percentile(im, (0.5, 99.8))
    im = np.clip((im - lo) / max(hi - lo, 1e-6) * 255, 0, 255).astype(np.uint8)
    ok, buf = cv2.imencode('.jpg', im, [cv2.IMWRITE_JPEG_QUALITY, 82])
    return buf.tobytes() if ok else None


def state_file():
    return os.path.join(user_dir('data'), 'running.json')


def write_state(srv):
    """Where the running launcher is and its token, in a file only this user reads: a second start of the app finds the
    first one through it (another user or process cannot, so cannot pass for it or take it over)."""
    d = os.path.dirname(state_file())
    private_dir(d)
    tmp = temp_beside(state_file())
    with open(tmp, 'w') as fh:
        json.dump(dict(port=srv.server_port, token=srv.token, pid=os.getpid()), fh)
    if os.name == 'posix':
        os.chmod(tmp, 0o600)
    os.replace(tmp, state_file())


def read_state():
    try:
        with open(state_file()) as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) and isinstance(d.get('port'), int) and isinstance(d.get('token'), str) else None
    except (OSError, ValueError):
        return None


def clear_state(srv):
    st = read_state()
    if st and st['token'] == srv.token:
        try:
            os.remove(state_file())
        except OSError:
            pass


def already_running(port, token=None):
    """True when the launcher that started with this token answers on port (a second start then hands over to it).
    Whatever else answers on the port (another program, another user's launcher, a squatter) fails the proof and is
    left alone. token: default, the one in the state file."""
    if token is None:
        st = read_state()
        token = st['token'] if st and st['port'] == port else None
    if not token:
        return False
    nonce = secrets.token_hex(8)
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=2)     # not urllib: no proxy lookup for loopback
    try:
        c.request('GET', f'/app/ping?nonce={nonce}', headers={'Host': 'localhost'})
        want = b'lunaratlas:' + hmac.new(token.encode(), nonce.encode(), 'sha256').hexdigest().encode()
        return c.getresponse().read() == want
    except (OSError, http.client.HTTPException):
        return False
    finally:
        c.close()


def focus(port, token):
    """Ask the running launcher to show its window: True when it has one."""
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=2)
    try:
        c.request('POST', '/app/focus', b'{}', headers={'Host': 'localhost', 'Content-Type': 'application/json',
                                                        'X-LA-Token': token})
        return b'true' in c.getresponse().read()
    except (OSError, http.client.HTTPException):
        return False
    finally:
        c.close()


def receive(path, request):
    """The short-lived console receiver owns discovery and keeps local credentials inside Atlas."""
    if not path:
        folder = os.path.join(os.path.dirname(PAGE), 'knowledge')
        knowledge = None
        try:
            with open(os.path.join(folder, 'knowledge_bundle.json'), encoding='utf-8') as f:
                bundle = json.load(f)
            if all(sha256_file(os.path.join(folder, name)) == record['sha256']
                   for name, record in bundle['files'].items()):
                knowledge = bundle['version']
        except (OSError, KeyError, TypeError, AttributeError, ValueError):
            pass
        return dict(status='supported', knowledge=knowledge, protocol=1, version=app_version(),
                    max_side=32766, max_pixels=400000000)
    if not request or not re.fullmatch('[a-zA-Z0-9_-]{1,80}', request):
        raise ValueError('A request ID is required.')
    path = os.path.realpath(path)
    image_size(path)
    st = read_state()
    if not st or not already_running(st['port'], st['token']):
        child = subprocess.Popen(self_command('app', '--idle-exit', '180'), stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=os.name != 'nt')
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            st = read_state()
            if st and already_running(st['port'], st['token']):
                break
            if child.poll() not in (0, None):
                raise RuntimeError('Could not start LunarAtlas.')
            time.sleep(.2)
        else:
            raise RuntimeError('Timed out starting LunarAtlas.')

    def call(route, data=None):
        c = http.client.HTTPConnection('127.0.0.1', st['port'], timeout=30)
        try:
            c.request('POST' if data else 'GET', route, json.dumps(data).encode() if data else None,
                      headers={'Host': 'localhost', 'Content-Type': 'application/json', 'X-LA-Token': st['token']})
            response = c.getresponse()
            result = json.loads(response.read())
            if response.status != 200:
                return dict(status=result.get('status', 'invalid'), error=result.get('error', 'Import refused'))
            return result
        except (ValueError, http.client.HTTPException):
            raise RuntimeError('Close the older LunarAtlas app and retry.') from None
        finally:
            c.close()

    caps = call('/app/capabilities')
    if caps.get('protocol') != 1 or caps.get('version') != app_version():
        return dict(status='incompatible', error='Restart LunarAtlas to use the installed version.')
    result = call('/app/ingest', dict(path=path, request=request, protocol=1))
    if result.get('status') != 'accepted':
        return result if 'status' in result else dict(status='incompatible', error='Update the running LunarAtlas.')
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        progress = call('/app/receipt?request=' + request)
        if progress.get('status') != 'working':
            return dict(progress, request=request, version=result.get('version'))
        time.sleep(.35)
    return result


def ingest_request(port, token, path):
    """Ask an already-running packaged app to open a local image without copying it."""
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=3)
    try:
        body = json.dumps(dict(path=os.path.abspath(path))).encode()
        c.request('POST', '/app/ingest', body, headers={'Host': 'localhost', 'Content-Type': 'application/json',
                                                        'X-LA-Token': token})
        response = c.getresponse()
        return response.status == 200
    except (OSError, http.client.HTTPException):
        return False
    finally:
        c.close()


def webview_module():
    """pywebview when it is installed, else None (the browser is used)."""
    try:
        import webview  # pyright: ignore[reportMissingImports]  (optional: the app window)
    except ImportError:
        return None
    return webview


def idle_exit(app, srv, seconds, log):
    """Browser mode: stop once no page has asked anything for this long and nothing is running."""
    def watch():
        while True:
            time.sleep(min(15.0, seconds))
            if time.monotonic() - app.seen > seconds and not app.busy():
                log(f'no page open for {seconds:.0f} s: stopping')
                srv.shutdown()
                return
    threading.Thread(target=watch, daemon=True).start()


def run(port=8766, open_browser=True, folder=None, log=print, window=None, idle=0.0, ingest=None):
    """window: True = an app window (pywebview), False = the browser, None = a window when pywebview is there.
    idle: in browser mode, seconds without a page after which the launcher stops (0 = never)."""
    if ingest and (os.path.splitext(ingest)[1].lower() not in IMAGE_EXT or not os.path.isfile(ingest)):
        raise SystemExit('Invalid handoff image')
    private_dir(os.path.dirname(state_file()))
    with file_lock(state_file()):
        started = _start(port, open_browser, folder, log, window, ingest)
    if not started:
        return
    app, srv, webview = started
    _serve(app, srv, webview, idle, open_browser, log)


def _start(port, open_browser, folder, log, window, ingest):
    st = read_state()
    if st and already_running(st['port'], st['token']):
        log(f"already running: http://localhost:{st['port']}/app")
        if ingest:
            if not ingest_request(st['port'], st['token'], ingest):
                raise SystemExit('could not hand the image to the running LunarAtlas app. It may be busy.')
        if not focus(st['port'], st['token']) and open_browser:
            open_in_browser(f"http://localhost:{st['port']}/app?t={st['token']}", log)
        return
    webview = webview_module() if window is not False and open_browser else None
    if window and webview is None:
        log('no app window (pywebview is not installed): using the browser')
    app = App(folder or work_folder(), log)
    srv = start_server(port, log, app=app)
    app.server = srv
    write_state(srv)
    if ingest:
        p = os.path.realpath(ingest)
        if os.path.splitext(p)[1].lower() in IMAGE_EXT and os.path.isfile(p):
            app.ingest(p)
        else:
            log(f'{ingest}: not a readable TIFF, PNG or JPEG image; starting without it')
    return app, srv, webview


def _serve(app, srv, webview, idle, open_browser, log):
    if webview is None:
        if idle:
            idle_exit(app, srv, idle, log)
        try:
            run_server(srv, open_browser, log, path='/app', what='LunarAtlas')
        finally:
            app.stop_jobs()
            clear_state(srv)
        return
    log(f"LunarAtlas: {srv.url('/app')} in its own window")
    serving = threading.Thread(target=srv.serve_forever, daemon=True)
    serving.start()
    shown = threading.Event()
    try:
        try:
            app.window = webview.create_window('LunarAtlas', srv.url('/app', secret=True), width=1440, height=920,
                                               min_size=(900, 620), background_color='#0A0F25', text_select=True)
            try:
                app.window.events.shown += shown.set
            except (AttributeError, TypeError):
                pass
            webview.start(private_mode=False)      # returns when the window is closed
            log('window closed: stopping')
        except Exception as e:                     # noqa: BLE001  (pywebview raises whatever its engine raised)
            if shown.is_set():
                raise
            # no window could be made: on Windows most likely no Edge WebView2 runtime (review MW-03). The server
            # is already up, so the browser takes over, as if pywebview were not there.
            app.window = None
            log(f'no app window ({e.__class__.__name__}: {e}): using the browser')
            if idle:
                idle_exit(app, srv, idle, log)
            open_in_browser(srv.url('/app', secret=True), log)
            try:
                serving.join()                     # until the page's Quit or the idle exit stops the server
            except KeyboardInterrupt:
                log('LunarAtlas stopped')
    finally:
        app.window = None
        app.stop_jobs()
        clear_state(srv)
        srv.shutdown()
        srv.server_close()

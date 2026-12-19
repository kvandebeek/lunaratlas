"""The feature knowledge bundle (lunaratlas/knowledge): official IAU facts, researched articles and mission-image
references, one merged record per IAU feature ID.

Only the viewer server loads it, lazily, on the first knowledge request (get_bundle()): the five layers are about
11 MB of JSON, and opening a photo must not wait for them. Export, batch and copy-edits never import this module: a
knowledge card in the sidecar carries a frozen copy of its text and sources.

The bundle version file (knowledge_bundle.json, written by knowledge/validate.py --write-bundle) records the SHA-256 of
every layer; a layer that is missing, changed or does not parse makes the whole bundle unavailable, with a message, and
only the knowledge panel is disabled by that.

Mission-image rights (phase 4): a curated image may carry a reviewed "rights" record (Bundle._rights). Until it does,
its credit line is attribution only and its rights are "unverified". A preview is shown only for a curated image whose
display terms have been reviewed and allowed, and only through Previews: the server fetches the image URL the bundle
names (never one a page sends) from a vetted host and path, re-encodes a small JPEG and keeps it in a bounded cache;
what fails is written to the app's log. LROC location matches never have previews.

Identity is the IAU Gazetteer ID alone (a viewer feature's `k`), never a name. Stable references:
  claim            its "id" in feature_articles.json      c1296-geo-2
  curated image    its "id"                              i1296-1
  official fact    IAU ID + Gazetteer field (fact_ref())  iau:1296:diameter_km
  location match   layer + observation ID                 lroc_nac:M151731307RC
"""
import datetime as dt
import hashlib
import http.client
import io
import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from atlas_geo import https_check

HERE = os.path.dirname(os.path.abspath(__file__))
KNOWLEDGE_DIR = os.path.join(HERE, 'knowledge')
BUNDLE_FILE = 'knowledge_bundle.json'
BUNDLE_SCHEMA = 'lunaratlas.knowledge-bundle/1'
LAYERS = {                                       # as knowledge/validate.py's LAYERS
    'catalogue.json': 'lunaratlas.iau-knowledge-catalogue/1',
    'feature_articles.json': 'lunaratlas.feature-knowledge/1',
    'mission_images.json': 'lunaratlas.mission-images/1',
    'lroc_footprint_images.json': 'lunaratlas.lroc-footprints/1',
    'lroc_nac_images.json': 'lunaratlas.lroc-nac-selection/1',
}
LOCATION_LAYERS = (('lroc_footprint', 'lroc_footprint_images.json'), ('lroc_nac', 'lroc_nac_images.json'))
SECTIONS = ('overview', 'geology', 'history', 'did_you_know')
FACT_FIELDS = ('name', 'feature_type', 'latitude_deg', 'longitude_deg_east', 'diameter_km', 'naming_origin',
               'approval_status', 'approved_on', 'date_precision')
GAZETTEER = 'IAU / USGS Gazetteer of Planetary Nomenclature'
LROC_TEAM = 'Lunar Reconnaissance Orbiter Camera science team'   # as feature_articles.json names the team
RIGHTS_UNVERIFIED = 'unverified'                 # a credit line is attribution, not a verified owner or licence
MAX_LAYER_BYTES = 64 << 20
# the same bounds everywhere an ID is read (knowledge/validate.py, atlas_render's cards, atlas_view's preview route)
CLAIM_ID = re.compile(r'c[1-9][0-9]{0,8}-(?:ov|geo|his|dyk)-[1-9][0-9]{0,5}')
IMAGE_ID = re.compile(r'i[1-9][0-9]{0,8}-[1-9][0-9]{0,5}')
SOURCE_ID = re.compile(r'[a-z0-9][a-z0-9_.-]{0,63}')    # a source's key in feature_articles.json: a card keeps it
FACT_REF = re.compile(r'iau:([1-9][0-9]{0,8}):([a-z_]+)')
OBSERVATION = re.compile(r'M([0-9]+)[LR][EC]')
# a curated image's rights review: what its display (a preview in the panel) and its reuse (in an exported photo, a
# later inset) are allowed to be. "unreviewed" until an editor has read the source's terms.
RIGHTS_DISPLAY = ('unreviewed', 'allowed', 'refused')
RIGHTS_REUSE = ('unreviewed', 'cleared', 'refused')
RIGHTS_TEXT = 500                                # the longest basis, owner or note
# where a preview may come from: the hosts, and on each the folders its images are published in (knowledge/validate.py's
# IMAGE_PATHS; a test checks that the two agree). A redirect may lead only to one of these hosts.
PREVIEW_PATHS = {'assets.science.nasa.gov': ('/dynamicimage/assets/', '/content/dam/'),
                 'science.nasa.gov': ('/wp-content/uploads/',),
                 'images-assets.nasa.gov': ('/image/',),
                 'www.nasa.gov': ('/wp-content/uploads/',),
                 'lroc.im-ldi.com': ('/news/uploads/', '/ckeditor_assets/pictures/'),
                 'english.cas.cn': ('/head/',),
                 'iki.cosmos.ru': ('/sites/default/',)}
PREVIEW_HOSTS = frozenset(PREVIEW_PATHS)


class KnowledgeError(Exception):
    """The bundle is missing, damaged or not what this build understands."""


def observation_number(observation_id):
    """An LROC observation's number without its camera letter (L/R) and product letter (E/C): 'M151731307RC' ->
    '151731307'. None for anything that is not an LROC NAC observation ID."""
    m = OBSERVATION.fullmatch(observation_id) if isinstance(observation_id, str) else None
    return m[1] if m else None


def fact_ref(iau_id, field):
    return f'iau:{int(iau_id)}:{field}'


def parse_fact_ref(ref):
    """(IAU ID, field) of an official-fact reference, or None."""
    m = FACT_REF.fullmatch(ref) if isinstance(ref, str) else None
    return (int(m[1]), m[2]) if m and m[2] in FACT_FIELDS else None


URL_FORBIDDEN = ' "<>\\`'                       # as atlas_render.URL_FORBIDDEN (a fact card's links), with control characters
_CONTROL = re.compile(r'[\x00-\x1f\x7f-\x9f\u2028\u2029]')


def _https(url):
    try:
        u = urlsplit(url) if isinstance(url, str) else None
        u and u.port                             # noqa: B018 -- raises ValueError for a port that is not a number
    except ValueError:
        return False
    return bool(u and u.scheme == 'https' and u.hostname and '@' not in u.netloc
                and not any(c in url for c in URL_FORBIDDEN) and not _CONTROL.search(url))


def _text(value):
    return isinstance(value, str) and value.strip() != ''


def _no_constants(name):
    raise ValueError(f'{name} is not a number')


def _check(ok, what):
    if not ok:
        raise KnowledgeError(f'the knowledge bundle is damaged: {what}')


class Bundle:
    """The five layers, checked against the bundle version file and indexed by integer IAU ID."""

    def __init__(self, folder=None):
        folder = folder or KNOWLEDGE_DIR
        raw = self._read(folder, BUNDLE_FILE)
        try:
            meta = json.loads(raw, parse_constant=_no_constants)
        except ValueError as e:
            raise KnowledgeError(f'{BUNDLE_FILE} does not parse: {e}') from None
        _check(isinstance(meta, dict) and meta.get('schema') == BUNDLE_SCHEMA, f'{BUNDLE_FILE} is not {BUNDLE_SCHEMA}')
        files = meta.get('files')
        _check(isinstance(files, dict) and set(files) == set(LAYERS), f'{BUNDLE_FILE} does not list the five layers')
        _check(_text(meta.get('version')), f'{BUNDLE_FILE} has no version')
        retired = meta.get('retired_ids', [])
        _check(isinstance(retired, list) and all(isinstance(r, str) for r in retired), 'retired_ids')
        self.version = meta['version']
        self.catalogue_snapshot = meta.get('catalogue_snapshot')
        self.retired = frozenset(retired)
        layers = {}
        for name, schema in LAYERS.items():
            data = self._read(folder, name)
            want = (files[name] or {}).get('sha256') if isinstance(files[name], dict) else None
            if hashlib.sha256(data).hexdigest() != want:
                raise KnowledgeError(f'{name} does not match {BUNDLE_FILE} (changed or damaged)')
            try:
                layers[name] = json.loads(data, parse_constant=_no_constants)
            except (ValueError, RecursionError) as e:
                raise KnowledgeError(f'{name} does not parse: {e}') from None
            _check(isinstance(layers[name], dict) and layers[name].get('schema') == schema, f'{name} is not {schema}')
        try:
            self._index(layers)
        except (AttributeError, KeyError, TypeError, ValueError) as e:     # a record of an unexpected shape
            raise KnowledgeError(f'the knowledge bundle is damaged: {type(e).__name__}: {e}') from None

    @staticmethod
    def _read(folder, name):
        path = os.path.join(folder, name)
        try:
            if os.path.getsize(path) > MAX_LAYER_BYTES:
                raise KnowledgeError(f'{name} is larger than {MAX_LAYER_BYTES >> 20} MB')
            with open(path, 'rb') as fh:
                return fh.read()
        except FileNotFoundError:
            raise KnowledgeError(f'{name} is missing from the knowledge bundle') from None
        except OSError as e:
            raise KnowledgeError(f'cannot read {name}: {e.strerror or e}') from None

    def _index(self, layers):
        catalogue = layers['catalogue.json']
        # the bundle's version and the date of each layer, as every answer carries them
        self.provenance = dict(bundle_version=self.version, catalogue_snapshot=catalogue.get('source_dbf_archive_date'),
                               articles_reviewed_on=layers['feature_articles.json'].get('reviewed_on'),
                               images_reviewed_on=layers['mission_images.json'].get('reviewed_on'),
                               location_matches_generated_on=layers['lroc_nac_images.json'].get('generated_on'))
        _check(self.provenance['catalogue_snapshot'] == self.catalogue_snapshot, 'the catalogue date disagrees with the bundle file')
        self.catalogue = {}
        for row in catalogue.get('features') or []:
            _check(isinstance(row, dict), 'a catalogue row')
            fid = row.get('iau_id')
            _check(isinstance(fid, int) and not isinstance(fid, bool) and fid > 0 and fid not in self.catalogue, f'catalogue ID {fid!r}')
            _check(_text(row.get('name')) and _https(row.get('source_url')), f'catalogue row {fid}')
            _check(all(isinstance(row.get(k), (str, int, float)) and not isinstance(row.get(k), bool) for k in FACT_FIELDS),
                   f'catalogue row {fid} fields')
            self.catalogue[fid] = row
        _check(self.catalogue, 'the catalogue is empty')

        articles = layers['feature_articles.json']
        self.sources = {}
        for key, src in (articles.get('sources') or {}).items():
            _check(isinstance(key, str) and SOURCE_ID.fullmatch(key) and isinstance(src, dict) and _text(src.get('publisher'))
                   and _text(src.get('title')) and _https(src.get('url')), f'source {key}')
            self.sources[key] = dict(id=key, publisher=src['publisher'], title=src['title'], url=src['url'])
        self.articles, self.claims, seen = {}, {}, set()
        self.curated, self.curated_by_id = {}, {}
        for feature in articles.get('features') or []:
            fid = self._known(feature, 'article')
            _check(fid not in self.articles, f'two articles for {fid}')
            sections = feature.get('sections')
            _check(isinstance(sections, dict) and set(sections) == set(SECTIONS), f'article {fid} sections')
            out = {}
            for section in SECTIONS:
                out[section] = []
                for claim in sections[section] or []:
                    cid = self._stable(claim, CLAIM_ID, seen, f'article {fid}')
                    refs = claim.get('source_ids')
                    _check(_text(claim.get('text')) and isinstance(refs, list) and refs and all(r in self.sources for r in refs),
                           f'claim {cid}')
                    item = dict(id=cid, iau_id=fid, section=section, text=claim['text'], sources=[self.sources[r] for r in refs])
                    out[section].append(item)
                    self.claims[cid] = item
            self.articles[fid] = dict(reviewed_on=articles.get('reviewed_on'), sections=out)
            for image in feature.get('images') or []:
                src = self.sources.get(image.get('source_id')) if isinstance(image, dict) else None
                _check(src is not None, f'article {fid} image source')
                self._add_curated(fid, image, seen, dict(title=src['title'], url=src['url'], publisher=src['publisher']))
        for feature in layers['mission_images.json'].get('features') or []:
            fid = self._known(feature, 'mission image')
            for image in feature.get('images') or []:
                _check(isinstance(image, dict) and _text(image.get('source_title')) and _https(image.get('source_url')),
                       f'mission image for {fid}')
                self._add_curated(fid, image, seen, dict(title=image['source_title'], url=image['source_url']))
        reused = seen & self.retired
        _check(not reused, f'retired IDs in use: {sorted(reused)[:5]}')

        self.locations = {}
        for layer, name in LOCATION_LAYERS:
            for feature in layers[name].get('features') or []:
                fid = self._known(feature, name)
                for image in feature.get('images') or []:
                    _check(isinstance(image, dict), f'{name} record for {fid}')
                    obs = image.get('observation_id')
                    _check(observation_number(obs) is not None and _https(image.get('source_url'))
                           and _text(image.get('credit_line')) and _text(image.get('acquired_on')), f'{name} record for {fid}')
                    rec = dict(ref=f'{layer}:{obs}', kind='location_match', layer=layer, observation_id=obs,
                               title=image.get('title') or obs, mission=image.get('mission') or '',
                               acquired_on=image['acquired_on'], date_precision=image.get('date_precision') or 'day',
                               credit_line=image['credit_line'], rights_status=RIGHTS_UNVERIFIED,
                               match_method=image.get('match_method') or '', view_note=image.get('view_note') or '',
                               source=dict(title='LROC observation record', url=image['source_url'],
                                           publisher=LROC_TEAM))
                    for k in ('resolution_m_per_pixel', 'incidence_deg', 'emission_deg'):
                        v = image.get(k)
                        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
                            rec[k] = v
                    self.locations.setdefault(fid, []).append(rec)

    def _known(self, feature, what):
        fid = feature.get('iau_id') if isinstance(feature, dict) else None
        _check(isinstance(fid, int) and fid in self.catalogue, f'{what} for an IAU ID not in the catalogue ({fid!r})')
        return fid

    @staticmethod
    def _stable(item, pattern, seen, what):
        sid = item.get('id') if isinstance(item, dict) else None
        _check(isinstance(sid, str) and pattern.fullmatch(sid), f'{what}: a missing or malformed stable ID ({sid!r})')
        _check(sid not in seen, f'stable ID {sid} is used twice')
        seen.add(sid)
        return sid

    def _add_curated(self, fid, image, seen, source):
        iid = self._stable(image, IMAGE_ID, seen, f'image for {fid}')
        _check(_text(image.get('title')) and _text(image.get('credit_line')) and _text(image.get('acquired_on'))
               and image.get('date_precision') in ('day', 'year'), f'image {iid}')
        rights = self._rights(iid, image.get('rights'))
        rec = dict(id=iid, kind='curated', title=image['title'], mission=image.get('mission') or '',
                   acquired_on=image['acquired_on'], date_precision=image['date_precision'],
                   credit_line=image['credit_line'], rights_status=rights.pop('status'), rights=rights,
                   view_note=image.get('view_note') or '', source=source)
        if _https(image.get('image_url')):
            rec['image_url'] = image['image_url']
            if rights['display'] == 'allowed' and preview_url_ok(image['image_url']):
                rec['preview'] = True                # GET /knowledge/preview/<id> serves it (Previews)
        obs = image.get('observation_id')
        if observation_number(obs) and _https(image.get('observation_url')):
            rec['observation_id'], rec['observation_url'] = obs, image['observation_url']
        if _text(image.get('nasa_id')):
            rec['nasa_id'] = image['nasa_id']
        self.curated.setdefault(fid, []).append(rec)
        self.curated_by_id[iid] = rec

    @staticmethod
    def _rights(iid, r):
        """A curated image's rights review, checked: dict(status, display, reuse) plus, once anything is reviewed, the
        basis (why: the terms as the editor read them), terms_url, reviewed_on and an optional owner (only where the
        source itself names one) and note. Absent: nothing reviewed, status "unverified". Reuse can be cleared only
        for an image whose display is allowed."""
        if r is None:
            return dict(status=RIGHTS_UNVERIFIED, display='unreviewed', reuse='unreviewed')
        what = f'image {iid} rights'
        _check(isinstance(r, dict) and r.get('display') in RIGHTS_DISPLAY and r.get('reuse') in RIGHTS_REUSE, what)
        _check(r['reuse'] != 'cleared' or r['display'] == 'allowed', f'{what}: reuse cleared, display not allowed')
        out = dict(display=r['display'], reuse=r['reuse'])
        if r['display'] == 'unreviewed' and r['reuse'] == 'unreviewed':
            return dict(out, status=RIGHTS_UNVERIFIED)
        short = lambda v: _text(v) and len(v) <= RIGHTS_TEXT and not _CONTROL.search(v)   # noqa: E731
        try:
            reviewed = dt.date.fromisoformat(r.get('reviewed_on')).isoformat() == r.get('reviewed_on')
        except (TypeError, ValueError):
            reviewed = False
        _check(short(r.get('basis')) and _https(r.get('terms_url')) and reviewed, f'{what}: basis, terms_url and reviewed_on')
        out.update(basis=r['basis'], terms_url=r['terms_url'], reviewed_on=r['reviewed_on'])
        for k in ('owner', 'note'):
            if r.get(k) is not None:
                _check(short(r[k]), f'{what}: {k}')
                out[k] = r[k]
        return dict(out, status='reviewed')

    def curated_image(self, image_id):
        """A curated image by its stable ID, or None."""
        return self.curated_by_id.get(image_id)

    # ------------------------------------------------------------ queries
    def facts(self, iau_id):
        row = self.catalogue.get(iau_id)
        if row is None:
            return None
        return dict(values={k: row[k] for k in FACT_FIELDS}, refs={k: fact_ref(iau_id, k) for k in FACT_FIELDS},
                    source=dict(publisher=GAZETTEER, title=row['name'], url=row['source_url']),
                    snapshot=self.catalogue_snapshot)

    def images(self, iau_id):
        """(curated, location matches). An LROC observation appears once per feature: a location match whose
        observation number (camera and product letters dropped) a curated image already has is left out, as is a
        second location match of the same number (the feature-mosaic and NAC layers overlap). Two curated images
        of one observation are two different editorial views and both stay."""
        curated = list(self.curated.get(iau_id, ()))
        seen = {observation_number(c.get('observation_id')) for c in curated} - {None}
        matches = []
        for rec in self.locations.get(iau_id, ()):
            n = observation_number(rec['observation_id'])
            if n in seen:
                continue
            seen.add(n)
            matches.append(rec)
        return curated, matches

    def feature(self, iau_id):
        """The merged record for one IAU ID: status 'ok', or 'missing' when this snapshot has no such entry (a newer
        Gazetteer in the app's own cache can name features the snapshot does not have)."""
        if iau_id not in self.catalogue:
            return dict(iau_id=iau_id, status='missing', snapshot=self.provenance)
        curated, matches = self.images(iau_id)
        return dict(iau_id=iau_id, status='ok', snapshot=self.provenance, facts=self.facts(iau_id),
                    article=self.articles.get(iau_id), curated_images=curated, location_matches=matches)

    def ref_status(self, ref):
        """Whether a fact card's reference still holds in this bundle: {'status': 'current' | 'retired' | 'absent'},
        and an official fact's current value (the viewer compares it with the card's frozen one: a revised value
        makes the card no longer current, although the ID is the same). None for a string that is no reference."""
        fact = parse_fact_ref(ref)
        if fact is not None:
            row = self.catalogue.get(fact[0])
            return dict(status='absent') if row is None else dict(status='current', value=row[fact[1]])
        if not isinstance(ref, str) or not CLAIM_ID.fullmatch(ref):
            return None
        if ref in self.claims:
            return dict(status='current')
        return dict(status='retired' if ref in self.retired else 'absent')

    def about(self):
        return dict(self.provenance, features=len(self.catalogue), articles=len(self.articles), claims=len(self.claims),
                    curated_images=sum(map(len, self.curated.values())),
                    rights_reviewed=sum(r['rights_status'] == 'reviewed' for r in self.curated_by_id.values()),
                    previews=sum(bool(r.get('preview')) for r in self.curated_by_id.values()),
                    location_matches=sum(map(len, self.locations.values())))


_lock = threading.Lock()
_loaded: dict = {}


def get_bundle(folder=None):
    """(Bundle, None), or (None, message) when the bundle cannot be used. Loaded once per process, on first use."""
    folder = folder or KNOWLEDGE_DIR
    with _lock:
        if folder not in _loaded:
            try:
                _loaded[folder] = (Bundle(folder), None)
            except KnowledgeError as e:
                _loaded[folder] = (None, str(e))
            except MemoryError:
                _loaded[folder] = (None, 'not enough memory to load the knowledge bundle')
        return _loaded[folder]


# ---------------------------------------------------------------- mission-image previews
# Only for a curated image whose display terms an editor has reviewed and allowed (Bundle._rights). The page asks for an
# image by its stable ID; the server looks up the URL in the bundle, so no page can make it fetch anything else. The
# download is https from PREVIEW_HOSTS only, redirects included, limited in size and time, decoded with a pixel limit and
# re-encoded as a small JPEG (no metadata, nothing but pixels), and kept in a bounded cache, which also serves offline.
# A source or a cache that fails is written to the log, once per failure, and never holds up the article.
PREVIEW_SIDE = 640                               # the longest side of a preview, px
PREVIEW_MAX_BYTES = 8 << 20                      # a larger download is refused
PREVIEW_MAX_PIXELS = 40_000_000                  # a larger decoded image is refused (a decompression bomb)
PREVIEW_TIMEOUT = 15                             # seconds for the whole download
PREVIEW_CACHE_LIMIT = 64 << 20                   # least recently used previews go first
PREVIEW_RETRY_S = 600                            # a source that failed is not asked again for this long


class PreviewError(Exception):
    """A preview that cannot be shown, with the reason; status is the HTTP status the viewer answers with."""

    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def _preview_check(url):
    """PreviewError unless url is a well-formed https address on an approved image host: atlas_geo.https_check, the
    one place a download's scheme and host are checked, with the preview hosts."""
    try:
        if not _https(url):
            raise ValueError
        https_check(url, PREVIEW_HOSTS)
    except (ValueError, urllib.error.URLError):
        try:
            host = urlsplit(url).hostname if isinstance(url, str) else None
        except ValueError:
            host = None
        raise PreviewError(f'the source sent the preview on to {host or "an address"} that is not an approved image '
                           'host') from None


def preview_url_ok(url):
    """Whether a bundle's image address may be fetched for a preview: an approved host, and on it a vetted folder."""
    try:
        _preview_check(url)
    except PreviewError:
        return False
    u = urlsplit(url)
    return u.path.startswith(PREVIEW_PATHS[u.hostname.lower()])


class _PreviewRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect is followed only to https on an approved image host, and at most three times."""
    max_redirections = 3

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _preview_check(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_preview_opener = urllib.request.build_opener(_PreviewRedirects)      # its own: not installed for the whole program


def fetch_image(url, timeout=PREVIEW_TIMEOUT, max_bytes=PREVIEW_MAX_BYTES, opener=None):
    """The bytes of an approved image URL. PreviewError when the URL or a redirect leaves PREVIEW_HOSTS, the answer is
    not an image, is larger than max_bytes, or does not arrive within timeout seconds in all; and, as for every
    download (atlas_geo.download), when _LUNARATLAS_NO_DOWNLOAD says that nothing may leave the machine."""
    _preview_check(url)
    if opener is None and os.environ.get('_LUNARATLAS_NO_DOWNLOAD'):
        raise PreviewError('downloads are switched off')
    deadline = time.monotonic() + timeout
    req = urllib.request.Request(url, headers={'User-Agent': 'LunarAtlas', 'Accept': 'image/*'})
    try:
        with (opener or _preview_opener).open(req, timeout=timeout) as r:
            _preview_check(r.geturl())
            ctype = r.headers.get_content_type()
            if not ctype.startswith('image/'):
                raise PreviewError(f'the source sent {ctype}, not an image')
            size = r.headers.get('Content-Length')
            if size and size.isdigit() and int(size) > max_bytes:
                raise PreviewError(f'the image is larger than {max_bytes >> 20} MB')
            chunks, n = [], 0
            while True:
                if time.monotonic() > deadline:
                    raise PreviewError('the source took too long', 504)
                chunk = r.read(min(1 << 16, max_bytes + 1 - n))
                if not chunk:
                    break
                chunks.append(chunk)
                n += len(chunk)
                if n > max_bytes:
                    raise PreviewError(f'the image is larger than {max_bytes >> 20} MB')
            return b''.join(chunks)
    except PreviewError:
        raise
    except urllib.error.HTTPError as e:
        raise PreviewError(f'the source answered {e.code}') from None
    except TimeoutError:
        raise PreviewError('the source took too long', 504) from None
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException):
        raise PreviewError('the source could not be reached (is this computer offline?)') from None


def preview_jpeg(data, side=PREVIEW_SIDE, max_pixels=PREVIEW_MAX_PIXELS):
    """An image's bytes as a JPEG no larger than side x side: only its pixels survive. PreviewError when it is not an
    image Pillow can read, or decodes to more than max_pixels."""
    from PIL import Image
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.width * im.height > max_pixels:
                raise PreviewError('the image is too large to show')
            im.draft('RGB', (side, side))            # a JPEG decodes at a reduced size straight away
            if im.mode in ('I;16', 'I;16B', 'I;16L', 'I'):
                im = im.convert('I').point(lambda v: v * (1 / 256)).convert('L')
            if im.mode in ('RGBA', 'LA', 'P', 'PA'):
                im = im.convert('RGBA')
                flat = Image.new('RGB', im.size, (0, 0, 0))
                flat.paste(im, mask=im.getchannel('A'))
                im = flat
            im = im.convert('RGB')
            im.thumbnail((side, side))
            out = io.BytesIO()
            im.save(out, 'JPEG', quality=85, optimize=True)
            return out.getvalue()
    except PreviewError:
        raise
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise PreviewError('the source did not send an image this app can show') from None


class Previews:
    """The bounded preview cache (one per viewer process): get(rec) -> JPEG bytes, or PreviewError."""

    def __init__(self, folder, fetch=fetch_image, limit=PREVIEW_CACHE_LIMIT, retry_s=PREVIEW_RETRY_S, clock=time.monotonic,
                 log=None):
        self.folder, self.fetch, self.limit, self.retry_s, self.clock = folder, fetch, limit, retry_s, clock
        self.log = log or (lambda *a: None)          # where a failed source or cache write is recorded
        self.lock = threading.Lock()
        self.busy = {}                               # key -> lock: one download per image at a time
        self.failed = {}                             # key -> (until, reason): a failed source is not asked again at once

    @staticmethod
    def key(rec):
        return hashlib.sha256(f"{rec['id']}\n{rec['image_url']}".encode()).hexdigest()[:32]

    def _cached(self, path):
        try:
            with open(path, 'rb') as fh:
                data = fh.read()
        except OSError:
            return None
        try:
            os.utime(path)                           # its LRU clock
        except OSError:
            pass
        return data

    def get(self, rec):
        if not rec.get('preview') or not rec.get('image_url'):
            raise PreviewError("this image's display terms have not been reviewed", 403)
        key = self.key(rec)
        path = os.path.join(self.folder, key + '.jpg')
        data = self._cached(path)
        if data is not None:
            return data
        with self.lock:
            busy = self.busy.setdefault(key, threading.Lock())
        with busy:
            data = self._cached(path)                # another request may have just fetched it
            if data is not None:
                return data
            with self.lock:
                failed = self.failed.get(key)
            if failed and failed[0] > self.clock():
                raise PreviewError(failed[1], 502)
            try:
                data = preview_jpeg(self.fetch(rec['image_url']))
            except PreviewError as e:
                with self.lock:
                    self.failed[key] = (self.clock() + self.retry_s, str(e))
                self.log(f"knowledge preview {rec['id']}: {e}; not asked again for {self.retry_s / 60:.0f} min")
                raise
            with self.lock:
                self.failed.pop(key, None)
            self._store(path, data)
            return data

    def _store(self, path, data):
        """Kept for later and offline use; a cache that cannot be written only costs a download next time."""
        try:
            from atlas_paths import private_dir
            private_dir(self.folder)
            tmp = f'{path}.{os.getpid()}.{threading.get_ident()}.tmp'
            with open(tmp, 'wb') as fh:
                fh.write(data)
            os.replace(tmp, path)
        except OSError as e:
            self.log(f'knowledge preview cache: cannot keep {os.path.basename(path)} ({e.strerror or e})')
            return
        self.evict(keep=path)

    def evict(self, keep=None):
        """Remove the least recently used previews until the cache is within its limit."""
        entries = []
        try:
            names = os.listdir(self.folder)
        except OSError:
            return
        for name in names:
            p = os.path.join(self.folder, name)
            try:
                st = os.stat(p)
            except OSError:
                continue
            if name.endswith('.tmp') and time.time() - st.st_mtime < 3600:
                continue                             # another request's download, still being written
            entries.append((st.st_mtime, st.st_size, p))
        total = sum(e[1] for e in entries)
        for _, size, p in sorted(entries):
            if total <= self.limit:
                break
            if p == keep:
                continue
            try:
                os.remove(p)
                total -= size
            except OSError:
                pass


_previews = None


def get_previews(log=None):
    """The viewer process's preview cache, under the app's own cache folder; log: the server's, for what fails."""
    global _previews
    with _lock:
        if _previews is None:
            from atlas_paths import CACHE
            _previews = Previews(os.path.join(CACHE, 'knowledge-previews'), log=log)
        return _previews

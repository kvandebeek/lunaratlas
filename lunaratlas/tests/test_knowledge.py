"""The feature knowledge bundle (lunaratlas/knowledge): its data contract (stable IDs, the bundle version file, joins on
the IAU ID only, one LROC observation per feature), the viewer's knowledge route and the checks it shares with /edits,
a damaged or missing bundle, and that nothing but the viewer server ever loads it."""
import ast
import copy
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import threading
import unittest
from unittest import mock

import cv2
import numpy as np

import _support as S
import atlas_knowledge as K

KNOWLEDGE = os.path.join(S.PKG, 'knowledge')
LAYER_FILES = tuple(K.LAYERS) + (K.BUNDLE_FILE,)


def load_validator():
    spec = importlib.util.spec_from_file_location('knowledge_validate', os.path.join(KNOWLEDGE, 'validate.py'))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


V = load_validator()


def raw_layer(name):
    with open(os.path.join(KNOWLEDGE, name), encoding='utf-8') as fh:
        return json.load(fh)


def raw_counts():
    """What the files hold, counted straight from them (not through atlas_knowledge): the tests follow the data as
    editors add to it, instead of pinning one day's numbers."""
    articles, images = raw_layer('feature_articles.json'), raw_layer('mission_images.json')
    curated = sum(len(f['images']) for f in articles['features']) + sum(len(f['images']) for f in images['features'])
    claims = sum(len(c) for f in articles['features'] for c in f['sections'].values())
    locations = sum(len(f['images']) for name in ('lroc_footprint_images.json', 'lroc_nac_images.json')
                    for f in raw_layer(name)['features'])
    return dict(features=len(raw_layer('catalogue.json')['features']), articles=len(articles['features']),
                claims=claims, curated_images=curated, location_matches=locations)


COUNTS = raw_counts()
BUNDLE, PROBLEM = K.get_bundle()


def copy_bundle(folder):
    os.makedirs(folder, exist_ok=True)
    for name in LAYER_FILES:
        shutil.copy(os.path.join(KNOWLEDGE, name), folder)
    return folder


def rewrite(folder, name, change, rehash=True):
    """Change one layer (change(data) edits it in place), and record its new hash as an editor would: the bundle
    then passes its hash check, so what is caught is the content itself."""
    path = os.path.join(folder, name)
    with open(path, encoding='utf-8') as fh:
        data = json.load(fh)
    change(data)
    with open(path, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(json.dumps(data, indent=2, ensure_ascii=False) + '\n')
    if rehash:
        record_hash(folder, name)


def record_hash(folder, name):
    """Put a layer's current SHA-256 into the folder's bundle version file."""
    bundle_path = os.path.join(folder, K.BUNDLE_FILE)
    with open(bundle_path, encoding='utf-8') as fh:
        meta = json.load(fh)
    with open(os.path.join(folder, name), 'rb') as fh:
        meta['files'][name]['sha256'] = hashlib.sha256(fh.read()).hexdigest()
    with open(bundle_path, 'w', encoding='utf-8') as fh:
        json.dump(meta, fh)


class TheBundle(unittest.TestCase):
    """The checked-in bundle, as the viewer loads it."""

    def setUp(self):
        self.assertIsNone(PROBLEM, PROBLEM)
        self.b = BUNDLE

    def test_every_catalogue_entry_is_available_by_its_id(self):
        self.assertEqual(len(self.b.catalogue), COUNTS['features'])
        for fid in self.b.catalogue:
            rec = self.b.feature(fid)
            self.assertEqual(rec['status'], 'ok', fid)
            self.assertEqual(rec['facts']['source']['url'], f'https://planetarynames.wr.usgs.gov/Feature/{fid}')
        about = self.b.about()
        self.assertEqual({k: about[k] for k in COUNTS}, COUNTS)
        self.assertEqual(about['catalogue_snapshot'], '2026-11-28')

    def test_an_id_the_snapshot_lacks_is_an_explicit_missing_state(self):
        for fid in (1, 999_999_999, 0):
            rec = self.b.feature(fid)
            self.assertEqual(rec['status'], 'missing')
            self.assertNotIn('article', rec)
            self.assertEqual(rec['snapshot']['bundle_version'], self.b.version, 'and it names the snapshot')

    def test_a_full_article_has_a_source_link_on_every_claim(self):
        rec = self.b.feature(1296)                       # Copernicus
        self.assertEqual(rec['facts']['values']['name'], 'Copernicus')
        self.assertEqual(rec['facts']['refs']['diameter_km'], 'iau:1296:diameter_km')
        self.assertEqual(list(rec['article']['sections']), list(K.SECTIONS))
        for section, claims in rec['article']['sections'].items():
            self.assertTrue(claims, section)
            for claim in claims:
                self.assertRegex(claim['id'], r'^c1296-(ov|geo|his|dyk)-\d+$')
                self.assertIs(self.b.claims[claim['id']], claim)
                self.assertTrue(claim['sources'])
                for src in claim['sources']:
                    self.assertTrue(src['url'].startswith('https://') and src['publisher'] and src['title'], src)
        self.assertTrue(rec['curated_images'])

    def test_a_feature_with_only_gazetteer_facts(self):
        bare = next(fid for fid in self.b.catalogue if fid not in self.b.articles and fid not in self.b.curated
                    and fid not in self.b.locations)
        rec = self.b.feature(bare)
        self.assertEqual(rec['status'], 'ok')
        self.assertIsNone(rec['article'])
        self.assertEqual((rec['curated_images'], rec['location_matches']), ([], []))

    def test_location_matches_are_never_presented_as_curated_views(self):
        for fid in self.b.locations:
            curated, matches = self.b.images(fid)
            for m in matches:
                self.assertEqual(m['kind'], 'location_match')
                self.assertTrue(m['match_method'])
                self.assertNotIn('id', m, 'a location match has no curated-image ID')
                self.assertRegex(m['ref'], r'^lroc_(footprint|nac):M\d+[LR][EC]$')
            for c in curated:
                self.assertEqual(c['kind'], 'curated')

    def test_every_image_has_a_source_date_mission_and_published_credit(self):
        for fid in set(self.b.curated) | set(self.b.locations):
            for img in sum(self.b.images(fid), []):
                self.assertTrue(img['source']['url'].startswith('https://'), img)
                self.assertIn(img['date_precision'], ('day', 'year'))
                self.assertEqual(len(img['acquired_on']), 10 if img['date_precision'] == 'day' else 4, img)
                self.assertTrue(img['mission'] and img['credit_line'])
                self.assertEqual(img['rights_status'], 'unverified', 'a credit line is not a verified owner')

    def test_an_lroc_observation_appears_once_per_feature_and_curated_wins(self):
        dropped_for_curated = dropped_overlap = 0
        for fid in self.b.locations:
            curated, matches = self.b.images(fid)
            curated_numbers = {K.observation_number(c.get('observation_id')) for c in curated} - {None}
            numbers = [K.observation_number(m['observation_id']) for m in matches]
            self.assertEqual(len(numbers), len(set(numbers)), fid)
            self.assertFalse(curated_numbers & set(numbers), fid)
            raw = [K.observation_number(m['observation_id']) for m in self.b.locations[fid]]
            dropped_for_curated += len({n for n in raw if n in curated_numbers})
            dropped_overlap += len(raw) - len(numbers) - len({n for n in raw if n in curated_numbers})
        # the rule does something in the real data (ten and fifty on 29 November), not only in a made-up case
        self.assertGreater(dropped_for_curated, 0, 'curated/location-match pairs')
        self.assertGreater(dropped_overlap, 0, 'feature-mosaic and NAC layers that list the same observation')
        # two curated views of one observation are two editorial choices: both stay
        for fid, raw in self.b.curated.items():
            self.assertEqual(self.b.images(fid)[0], raw, fid)
        self.assertEqual(sum(len(self.b.images(fid)[1]) for fid in self.b.locations),
                         COUNTS['location_matches'] - dropped_for_curated - dropped_overlap)

    def test_the_observation_number_drops_camera_and_product_letters(self):
        for obs in ('M151731307LE', 'M151731307RE', 'M151731307LC', 'M151731307RC'):
            self.assertEqual(K.observation_number(obs), '151731307')
        for bad in ('M151731307', 'M151731307XE', 'X151731307LE', '', None, 'M12LE ', 'M١٢LE'):
            self.assertIsNone(K.observation_number(bad), bad)

    def test_fact_references(self):
        self.assertEqual(K.parse_fact_ref('iau:1296:diameter_km'), (1296, 'diameter_km'))
        for bad in ('iau:1296:shoe_size', 'iau:0:name', 'iau::name', 'iau:12a:name', 'c1296-ov-1', None, 7):
            self.assertIsNone(K.parse_fact_ref(bad), bad)

    def test_stable_ids_are_in_the_data_not_derived_from_array_order(self):
        with open(os.path.join(KNOWLEDGE, 'mission_images.json'), encoding='utf-8') as fh:
            images = json.load(fh)
        with open(os.path.join(KNOWLEDGE, 'feature_articles.json'), encoding='utf-8') as fh:
            articles = json.load(fh)
        ids = V.stable_ids(articles, images)
        self.assertEqual(len(ids), COUNTS['claims'] + COUNTS['curated_images'])
        self.assertEqual(len(ids), len(set(ids)))
        reordered = copy.deepcopy(articles)
        reordered['features'][0]['sections']['overview'].reverse()
        self.assertEqual(sorted(V.stable_ids(reordered, images)), sorted(ids), 'reordering keeps every ID')


class DamagedBundle(S.TempDir):
    """A missing, changed or malformed bundle is refused with a message, never half-loaded."""

    def setUp(self):
        super().setUp()
        self.folder = copy_bundle(os.path.join(self.tmp, 'knowledge'))

    def refused(self, needle):
        with self.assertRaises(K.KnowledgeError) as cm:
            K.Bundle(self.folder)
        self.assertIn(needle, str(cm.exception))
        bundle, problem = K.get_bundle(self.folder)
        self.assertIsNone(bundle)
        self.assertIn(needle, problem)

    def test_the_copy_itself_loads(self):
        self.assertEqual(K.Bundle(self.folder).version, BUNDLE.version)

    def test_a_missing_layer(self):
        os.remove(os.path.join(self.folder, 'mission_images.json'))
        self.refused('mission_images.json is missing')

    def test_a_missing_version_file(self):
        os.remove(os.path.join(self.folder, K.BUNDLE_FILE))
        self.refused(f'{K.BUNDLE_FILE} is missing')

    def test_a_layer_changed_without_its_hash(self):
        with open(os.path.join(self.folder, 'feature_articles.json'), 'r+b') as fh:
            fh.seek(200)
            fh.write(b'X')
        self.refused('feature_articles.json does not match')

    def test_a_layer_with_crlf_line_endings_is_a_changed_layer(self):
        path = os.path.join(self.folder, 'catalogue.json')
        with open(path, 'rb') as fh:
            data = fh.read()
        with open(path, 'wb') as fh:
            fh.write(data.replace(b'\n', b'\r\n'))
        self.refused('catalogue.json does not match')
        with open(os.path.join(S.ROOT, '.gitattributes'), encoding='utf-8') as fh:
            self.assertIn('lunaratlas/knowledge/*.json -text', fh.read(), 'so git checks them out byte for byte')

    def test_a_layer_that_does_not_parse(self):
        path = os.path.join(self.folder, 'lroc_nac_images.json')
        with open(path, 'wb') as fh:
            fh.write(b'{"schema": ')
        record_hash(self.folder, 'lroc_nac_images.json')
        self.refused('lroc_nac_images.json does not parse')

    def test_a_wrong_schema(self):
        rewrite(self.folder, 'mission_images.json', lambda d: d.update(schema='lunaratlas.mission-images/9'))
        self.refused('mission_images.json is not lunaratlas.mission-images/1')

    def test_a_claim_without_its_stable_id(self):
        rewrite(self.folder, 'feature_articles.json', lambda d: d['features'][0]['sections']['overview'][0].pop('id'))
        self.refused('stable ID')

    def test_a_stable_id_used_twice(self):
        rewrite(self.folder, 'mission_images.json', lambda d: d['features'][1]['images'][0].update(id=d['features'][0]['images'][0]['id']))
        self.refused('used twice')

    def test_a_retired_id_in_use(self):
        def retire(meta):
            meta['retired_ids'] = ['c119-ov-1']
        rewrite(self.folder, K.BUNDLE_FILE, retire, rehash=False)
        self.refused('retired IDs in use')

    def test_a_source_url_that_is_not_https(self):
        rewrite(self.folder, 'feature_articles.json',
                lambda d: d['sources'][next(iter(d['sources']))].update(url='javascript:alert(1)'))
        self.refused('source')

    def test_a_record_of_the_wrong_shape(self):
        rewrite(self.folder, 'feature_articles.json', lambda d: d.update(sources=['not', 'a', 'dict']))
        self.refused('damaged')

    def test_a_non_finite_number(self):
        path = os.path.join(self.folder, 'catalogue.json')
        with open(path, encoding='utf-8') as fh:
            text = fh.read()
        text = text.replace('"diameter_km":63.976', '"diameter_km":NaN', 1)
        with open(path, 'w', encoding='utf-8', newline='\n') as fh:
            fh.write(text)
        record_hash(self.folder, 'catalogue.json')
        self.refused('NaN is not a number')

    def test_an_oversized_layer(self):
        with mock.patch.object(K, 'MAX_LAYER_BYTES', 1000):
            self.refused('larger than')


class Validator(S.TempDir):
    """knowledge/validate.py: the editors' check of IDs and the bundle version file."""

    def test_the_checked_in_bundle_is_valid(self):
        r = subprocess.run([sys.executable, os.path.join(KNOWLEDGE, 'validate.py')], capture_output=True, text=True,
                           encoding='utf-8', timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"{COUNTS['claims'] + COUNTS['curated_images']} stable IDs", r.stdout)

    def test_the_app_and_the_validator_read_the_same_lists(self):
        """Each keeps a copy (the validator has no app dependencies): the layers, where an image may be published, and
        what an ID looks like, here, on a fact card and in the preview route."""
        import inspect
        import atlas_render as R
        import atlas_view
        self.assertEqual(K.LAYERS, V.LAYERS)
        self.assertEqual(K.PREVIEW_PATHS, V.IMAGE_PATHS)
        self.assertEqual(K.PREVIEW_HOSTS, V.IMAGE_HOSTS)
        self.assertEqual(K.SOURCE_ID.pattern, V.SOURCE_ID.pattern)
        self.assertEqual(K.SOURCE_ID.pattern, R.CARD_SOURCE_ID.pattern)
        plain = lambda rx: rx.pattern.replace('(?:', '(').replace('(', '').replace(')', '')     # noqa: E731  (the groups differ)
        self.assertEqual(plain(K.CLAIM_ID), plain(V.CLAIM_ID))
        self.assertEqual(plain(K.CLAIM_ID), plain(R.CARD_CLAIM))
        self.assertEqual(plain(K.IMAGE_ID), plain(V.IMAGE_ID))
        self.assertIn(f"/knowledge/preview/({K.IMAGE_ID.pattern})", inspect.getsource(atlas_view.Handler.knowledge))

    def test_an_image_outside_its_hosts_vetted_folders_is_refused(self):
        from urllib.parse import urlparse
        self.assertTrue(V.image_address_ok(urlparse('https://lroc.im-ldi.com/news/uploads/a.png')))
        for bad in ('https://lroc.im-ldi.com/elsewhere/a.png', 'https://lroc.im-ldi.com/', 'http://lroc.im-ldi.com/news/uploads/a.png',
                    'https://example.org/news/uploads/a.png'):
            self.assertFalse(V.image_address_ok(urlparse(bad)), bad)

    def test_the_bundle_file_is_written_through_a_temporary_file(self):
        target = __import__('pathlib').Path(self.tmp) / 'knowledge_bundle.json'
        target.write_text('{"old": true}\n', encoding='utf-8')
        with mock.patch.object(V, 'BUNDLE', target):
            with mock.patch.object(V.json, 'dumps', side_effect=RuntimeError('cut off')), self.assertRaises(RuntimeError):
                V.write_bundle(dict(new=True))
            self.assertEqual(json.loads(target.read_text(encoding='utf-8')), dict(old=True), 'a write that fails leaves the old file')
            V.write_bundle(dict(new=True))
        self.assertEqual(json.loads(target.read_text(encoding='utf-8')), dict(new=True))
        self.assertEqual(sorted(os.listdir(self.tmp)), ['knowledge_bundle.json'], 'and nothing is left beside it')

    def test_ids_are_unique_and_never_reused(self):
        V.check_stable_ids(['c1-ov-1', 'i1-1'], ['c1-ov-2'])
        with self.assertRaisesRegex(AssertionError, 'used twice'):
            V.check_stable_ids(['c1-ov-1', 'c1-ov-1'], [])
        with self.assertRaisesRegex(AssertionError, 'retired IDs reused'):
            V.check_stable_ids(['c1-ov-1'], ['c1-ov-1'])
        with self.assertRaises(AssertionError):
            V.check_stable_ids(['c1-ov-1'], ['not an id'])

    def test_an_id_for_another_feature_or_section_is_refused(self):
        with open(os.path.join(KNOWLEDGE, 'catalogue.json'), encoding='utf-8') as fh:
            by_id = V.check_catalogue(json.load(fh))
        with open(os.path.join(KNOWLEDGE, 'feature_articles.json'), encoding='utf-8') as fh:
            articles = json.load(fh)
        for change in (lambda f: f['sections']['overview'][0].update(id='c1-ov-1'),
                       lambda f: f['sections']['overview'][0].update(id=f['sections']['overview'][0]['id'].replace('-ov-', '-geo-')),
                       lambda f: f['sections']['overview'][0].pop('id')):
            bad = copy.deepcopy(articles)
            change(bad['features'][0])
            with self.assertRaises(AssertionError):
                V.check_articles(bad, by_id)

    def test_a_changed_layer_needs_a_new_bundle_record(self):
        real = os.path.join(KNOWLEDGE, K.BUNDLE_FILE)
        with open(real, 'rb') as fh:
            before = fh.read()
        self.addCleanup(lambda: self.assertEqual(open(real, 'rb').read(), before, 'the real bundle file is untouched'))
        folder = copy_bundle(os.path.join(self.tmp, 'knowledge'))
        rewrite(folder, 'feature_articles.json', lambda d: d['features'][0]['sections']['overview'][0].update(text='Changed.'),
                rehash=False)
        from pathlib import Path
        with mock.patch.object(V, 'HERE', Path(folder)), mock.patch.object(V, 'BUNDLE', Path(folder) / K.BUNDLE_FILE), \
                mock.patch.object(sys, 'argv', ['validate.py']):
            with self.assertRaisesRegex(AssertionError, 'does not match the layers'):
                V.main()
            with mock.patch.object(sys, 'argv', ['validate.py', '--write-bundle']), \
                    mock.patch('builtins.print'):
                V.main()
            with mock.patch('builtins.print'):
                V.main()
        self.assertNotEqual(K.Bundle(folder).version, BUNDLE.version, 'a content change is a new bundle version')


@unittest.skipUnless(S.NODE, 'Node.js is not installed')
class BrowserListsTheSameImages(unittest.TestCase):
    """The standalone knowledge browser (browse.js) applies the viewer's one-observation-per-feature rule: run it under
    Node with a minimal document and compare the location-match count it reports with atlas_knowledge's."""

    HARNESS = textwrap.dedent(r"""
        const fs = require('fs'), path = require('path'), vm = require('vm');
        const dir = process.argv[2];
        class El {
          constructor() { this.children = []; this.textContent = ''; this.value = ''; this.checked = false; }
          append(...c) { this.children.push(...c); } replaceChildren(...c) { this.children = c; }
          addEventListener() {} setAttribute() {} scrollIntoView() {} focus() {}
        }
        const els = {};
        const document = { querySelector: (s) => (els[s] = els[s] || new El()), createElement: () => new El(),
                           addEventListener() {}, activeElement: { tagName: 'BODY' }, title: '' };
        const fetch = (p) => Promise.resolve({ ok: true, json: () => JSON.parse(fs.readFileSync(path.join(dir, p))) });
        const ctx = { document, fetch, location: { hash: '' }, window: { addEventListener() {} }, console, Map, Set,
                      Promise, Number, JSON, encodeURIComponent };
        vm.runInNewContext(fs.readFileSync(path.join(dir, 'browse.js'), 'utf8'), ctx);
        setTimeout(() => { process.stdout.write(els['#coverage-count'].textContent); }, 3000);
    """)

    def test_the_counts_agree(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = os.path.join(tmp, 'harness.js')
            with open(harness, 'w', encoding='utf-8') as fh:
                fh.write(self.HARNESS)
            r = subprocess.run([S.NODE, harness, KNOWLEDGE], capture_output=True, text=True, encoding='utf-8', timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        matches = sum(len(BUNDLE.images(fid)[1]) for fid in BUNDLE.locations)
        self.assertLess(matches, COUNTS['location_matches'], 'duplicates were left out')
        self.assertIn(f"{COUNTS['curated_images']} curated images · {matches} LROC location matches", r.stdout)


class FakeSession:
    """Just enough of atlas_view.Session for the routes that check the open image before anything else."""
    sid = 'session-a'
    image = os.path.join(tempfile.gettempdir(), 'lunaratlas-no-such-image.tif')
    job = None
    lock = threading.Lock()
    rev = 0

    def data_json(self, launcher):
        return b'{"features": []}'


class KnowledgeRoute(unittest.TestCase):
    """GET /knowledge/feature/<IAU ID>?sid=… passes the same Host, same-origin and token checks as /edits, and
    refuses a page whose image has since changed. Needs no reference data: the session is a stand-in."""

    @classmethod
    def setUpClass(cls):
        from atlas_view import start_server
        cls.srv = start_server(S.free_port(), S.quiet, session=FakeSession(), token='knowledge-test-token')
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.port = cls.srv.server_port

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def req(self, path, method='GET', headers=None, body=None, auth=True):
        hdr = dict(headers or {})
        if auth:
            hdr.setdefault('Cookie', f'la_{self.port}=knowledge-test-token')
        code, _, data = S.raw_request(f'http://127.0.0.1:{self.port}', method, path, hdr, body, timeout=30)
        try:
            parsed = json.loads(data)
        except ValueError:
            parsed = data
        return code, parsed

    def test_a_feature_record(self):
        code, rec = self.req('/knowledge/feature/1296?sid=session-a')
        self.assertEqual(code, 200, rec)
        self.assertEqual((rec['iau_id'], rec['status']), (1296, 'ok'))
        self.assertEqual(rec['article']['sections']['overview'][0]['id'], 'c1296-ov-1')
        self.assertEqual(self.req('/knowledge/feature/1?sid=session-a')[1]['status'], 'missing')
        code, about = self.req('/knowledge/about?sid=session-a')
        self.assertEqual((code, about['bundle_version'], about['features']), (200, BUNDLE.version, COUNTS['features']))

    def test_whether_card_references_are_current(self):
        geo2 = BUNDLE.articles[1296]['sections']['geology'][1]['id']
        code, r = self.req('/knowledge/refs?sid=session-a&ids=' + ','.join(['iau:1296:diameter_km', geo2, 'c1296-geo-99', 'iau:1:name']))
        self.assertEqual(code, 200, r)
        self.assertEqual(r['bundle_version'], BUNDLE.version)
        self.assertEqual(r['refs'], {'iau:1296:diameter_km': dict(status='current', value=BUNDLE.catalogue[1296]['diameter_km']),
                                     geo2: dict(status='current'), 'c1296-geo-99': dict(status='absent'), 'iau:1:name': dict(status='absent')})
        with mock.patch.object(BUNDLE, 'retired', frozenset({'c1296-geo-99'})):
            self.assertEqual(self.req('/knowledge/refs?sid=session-a&ids=c1296-geo-99')[1]['refs']['c1296-geo-99'], dict(status='retired'))
        for bad in ('', 'ids=', 'ids=iau:1296:nope', 'ids=Copernicus', 'ids=' + ','.join(['iau:1296:name'] * 41), 'ids=c1296-geo-' + '1' * 70):
            with self.subTest(bad=bad[:40]):
                self.assertEqual(self.req('/knowledge/refs?sid=session-a&' + bad)[0], 400)
        self.assertEqual(self.req('/knowledge/refs?sid=an-earlier-image&ids=iau:1296:name')[0], 409)
        self.assertEqual(self.req('/knowledge/refs?ids=iau:1296:name')[0], 400, 'the sid is required here too')
        self.assertEqual(self.req('/knowledge/refs?sid=session-a&ids=iau:1296:name', auth=False)[0], 403)
        self.assertEqual(self.req('/knowledge/refs?sid=session-a&ids=iau:1296:name', headers={'Origin': 'https://evil.example'})[0], 403)

    def test_a_mission_view_preview(self):
        self.assertEqual(self.req('/knowledge/preview/i1296-2?sid=session-a')[0], 403, 'nobody has reviewed it: no preview')
        self.assertEqual(self.req('/knowledge/preview/i1296-999?sid=session-a')[0], 404)
        for bad in ('x', 'i0-1', 'i1296-0', 'i1296-2.jpg', '..%2Fi1296-2', 'https%3A%2F%2Fevil.example%2Fa.png'):
            with self.subTest(bad=bad):
                self.assertEqual(self.req(f'/knowledge/preview/{bad}?sid=session-a')[0], 404)
        tmp = tempfile.mkdtemp(prefix='lunaratlas_previews_')
        self.addCleanup(shutil.rmtree, tmp, True)
        asked = []
        P = K.Previews(tmp, fetch=lambda url: asked.append(url) or png_bytes())
        rec = BUNDLE.curated_image('i1296-2')
        with mock.patch.dict(rec, preview=True), mock.patch.object(K, '_previews', P):
            code, body = self.req('/knowledge/preview/i1296-2?sid=session-a&url=https://evil.example/a.png')
            self.assertEqual(code, 200)
            self.assertEqual(body[:2], b'\xff\xd8', 'a JPEG')
            self.assertEqual(asked, [rec['image_url']], 'the address in the bundle, never one from the request')
            self.assertEqual(self.req('/knowledge/preview/i1296-2')[0], 400, 'the sid is required')
            self.assertEqual(self.req('/knowledge/preview/i1296-2?sid=an-earlier-image')[0], 409)
            self.assertEqual(self.req('/knowledge/preview/i1296-2?sid=session-a', auth=False)[0], 403)
            for bad in ({'Origin': 'https://evil.example'}, {'Sec-Fetch-Site': 'cross-site'}, {'Host': 'evil.example'}):
                self.assertEqual(self.req('/knowledge/preview/i1296-2?sid=session-a', headers=bad)[0], 403, bad)
            P.fetch = lambda url: (_ for _ in ()).throw(K.PreviewError('the source answered 503'))
            code, r = self.req('/knowledge/preview/i1296-3?sid=session-a')
            self.assertEqual(code, 403, 'i1296-3 is still unreviewed')
            with mock.patch.dict(BUNDLE.curated_image('i1296-3'), preview=True):
                code, r = self.req('/knowledge/preview/i1296-3?sid=session-a')
            self.assertEqual((code, r['error']), (502, 'the source answered 503'))

    def test_the_export_plan_route_has_the_same_checks(self):
        body = json.dumps(dict(sid='an-earlier-image', format='jpg')).encode()
        hdr = {'Content-Type': 'application/json'}
        code, r = self.req('/export/plan', 'POST', hdr, body)
        self.assertEqual((code, r.get('gone')), (409, True))
        for bad in ({'Origin': 'https://evil.example'}, {'Sec-Fetch-Site': 'cross-site'}, {'Host': 'evil.example'}):
            self.assertEqual(self.req('/export/plan', 'POST', dict(hdr, **bad), body)[0], 403, bad)
        self.assertEqual(self.req('/export/plan', 'POST', hdr, body, auth=False)[0], 403)
        code, r = self.req('/export/plan', 'POST', hdr, json.dumps(dict(sid='session-a')).encode())
        self.assertEqual(code, 400, 'this stand-in image is not positioned: a reason, not a traceback')
        self.assertIn('not positioned', r['error'])
        self.assertEqual(self.req('/export/plan', 'POST', hdr, b'[1]')[0], 400)

    def test_the_header_form_of_the_token(self):
        code, _ = self.req('/knowledge/feature/1296?sid=session-a', headers={'X-LA-Token': 'knowledge-test-token'}, auth=False)
        self.assertEqual(code, 200)

    def test_no_token_no_answer(self):
        for hdr in ({}, {'Cookie': f'la_{self.port}=wrong'}, {'Cookie': 'la_1=knowledge-test-token'}, {'X-LA-Token': 'nope'}):
            with self.subTest(hdr=hdr):
                code, body = self.req('/knowledge/feature/1296?sid=session-a', headers=hdr, auth=False)
                self.assertEqual(code, 403)
                self.assertNotIn(b'Copernicus', body if isinstance(body, bytes) else json.dumps(body).encode())

    def test_another_host_or_origin_is_refused(self):
        for hdr in ({'Host': 'evil.example'}, {'Host': f'evil.example:{self.port}'},
                    {'Origin': 'https://evil.example'}, {'Origin': 'null'},
                    {'Sec-Fetch-Site': 'cross-site'}, {'Sec-Fetch-Site': 'same-site'}):
            with self.subTest(hdr=hdr):
                self.assertEqual(self.req('/knowledge/feature/1296?sid=session-a', headers=hdr)[0], 403)
        self.assertEqual(self.req('/knowledge/feature/1296?sid=session-a',
                                  headers={'Origin': f'http://localhost:{self.port}', 'Sec-Fetch-Site': 'same-origin'})[0], 200)

    def test_a_stale_or_missing_sid_is_refused(self):
        code, r = self.req('/knowledge/feature/1296?sid=an-earlier-image')
        self.assertEqual(code, 409)
        self.assertTrue(r.get('gone'))
        self.assertEqual(self.req('/knowledge/feature/1296')[0], 400, 'this route needs to know the image')
        self.assertEqual(self.req('/knowledge/feature/1296?sid=')[0], 400)
        self.assertEqual(self.req('/knowledge/about?sid=an-earlier-image')[0], 409)

    def test_only_a_numeric_id(self):
        for path in ('/knowledge/feature/abc', '/knowledge/feature/12a', '/knowledge/feature/1234567890',
                     '/knowledge/feature/-1', '/knowledge/feature/%31', '/knowledge/feature/1/x', '/knowledge/feature/',
                     '/knowledge/elsewhere', '/knowledge/feature/../../etc/passwd'):
            with self.subTest(path=path):
                self.assertEqual(self.req(path + '?sid=session-a')[0], 404)

    def test_only_get(self):
        self.assertEqual(self.req('/knowledge/feature/1296?sid=session-a', 'POST', {'Content-Type': 'application/json'},
                                  b'{}')[0], 404)
        self.assertEqual(self.req('/knowledge/feature/1296?sid=session-a', 'PUT')[0], 405)

    def test_the_older_routes_still_refuse_a_stale_sid_and_other_origins(self):
        stale = json.dumps(dict(sid='an-earlier-image')).encode()
        for method, path, body in (('GET', '/edits?sid=an-earlier-image', None),
                                   ('GET', '/export/status?sid=an-earlier-image', None),
                                   ('POST', '/edits', json.dumps(dict(sid='an-earlier-image', rev=1, shapes=[])).encode()),
                                   ('POST', '/export', stale), ('POST', '/reveal', stale)):
            with self.subTest(method=method, path=path):
                hdr = {'Content-Type': 'application/json'} if body else {}
                code, r = self.req(path, method, hdr, body)
                self.assertEqual(code, 409)
                self.assertTrue(r.get('gone'))
                for bad in ({'Origin': 'https://evil.example'}, {'Sec-Fetch-Site': 'cross-site'}, {'Host': 'evil.example'}):
                    self.assertEqual(self.req(path, method, dict(hdr, **bad), body)[0], 403, bad)

    def test_a_damaged_bundle_turns_off_only_the_knowledge_routes(self):
        empty = tempfile.mkdtemp(prefix='lunaratlas_noknowledge_')
        self.addCleanup(shutil.rmtree, empty, True)
        with mock.patch.object(K, 'KNOWLEDGE_DIR', empty):
            code, r = self.req('/knowledge/feature/1296?sid=session-a')
            self.assertEqual(code, 503)
            self.assertTrue(r['unavailable'])
            self.assertIn('missing from the knowledge bundle', r['error'])
            self.assertEqual(self.req('/data.json')[0], 200, 'the photo itself is still there')
            self.assertEqual(self.req('/knowledge/about?sid=session-a')[0], 503)
        self.assertEqual(self.req('/knowledge/feature/1296?sid=session-a')[0], 200, 'the real bundle is untouched')


GOOD_RIGHTS = dict(display='allowed', reuse='unreviewed', basis='Test terms: NASA images may be shown with credit',
                   terms_url='https://www.nasa.gov/nasa-brand-center/images-and-media/', reviewed_on='2026-11-29')


def png_bytes(size=(1200, 800), mode='RGB'):
    from PIL import Image
    import io
    out = io.BytesIO()
    Image.new(mode, size, 128 if mode in ('L', 'I;16', '1') else (90, 80, 70)[:len(mode)] if mode != 'P' else 3).save(out, 'PNG')
    return out.getvalue()


class MissionImageRights(S.TempDir):
    """A curated image's rights review (phase 4): unverified until an editor records one in the image's own record,
    checked the same way by the app and by validate.py; a preview only for an allowed display from an approved host."""

    def setUp(self):
        super().setUp()
        self.folder = copy_bundle(os.path.join(self.tmp, 'knowledge'))
        first = raw_layer('mission_images.json')['features'][0]
        self.iid = first['images'][0]['id']

    def with_rights(self, rights, **image):
        def change(d):
            d['features'][0]['images'][0].update(image, rights=rights)
        rewrite(self.folder, 'mission_images.json', change)
        return K.Bundle(self.folder)

    def test_nothing_is_reviewed_in_the_data_yet(self):
        recs = list(BUNDLE.curated_by_id.values())
        self.assertEqual(len(recs), COUNTS['curated_images'])
        self.assertTrue(all(r['rights_status'] == 'unverified' and r['rights'] == dict(display='unreviewed', reuse='unreviewed')
                            and 'preview' not in r for r in recs))
        self.assertEqual((BUNDLE.about()['rights_reviewed'], BUNDLE.about()['previews']), (0, 0))
        self.assertTrue(all(m['rights_status'] == 'unverified' and 'preview' not in m and 'rights' not in m
                            for ms in BUNDLE.locations.values() for m in ms), 'location matches have neither')

    def test_a_reviewed_image_may_show_a_preview(self):
        b = self.with_rights(dict(GOOD_RIGHTS, owner='NASA', note='Credit must be shown'))
        rec = b.curated_image(self.iid)
        self.assertEqual(rec['rights_status'], 'reviewed')
        self.assertEqual(rec['rights'], dict(GOOD_RIGHTS, owner='NASA', note='Credit must be shown'))
        self.assertTrue(rec['preview'])
        self.assertEqual((b.about()['rights_reviewed'], b.about()['previews']), (1, 1))
        self.assertTrue(V.check_rights(dict(GOOD_RIGHTS, owner='NASA'), self.iid), 'the validator agrees')
        cleared = self.with_rights(dict(GOOD_RIGHTS, reuse='cleared')).curated_image(self.iid)
        self.assertEqual(cleared['rights']['reuse'], 'cleared')
        refused = self.with_rights(dict(GOOD_RIGHTS, display='refused')).curated_image(self.iid)
        self.assertNotIn('preview', refused, 'display refused: no preview')
        self.assertEqual(refused['rights_status'], 'reviewed')
        plain = self.with_rights(dict(display='unreviewed', reuse='unreviewed')).curated_image(self.iid)
        self.assertEqual(plain['rights_status'], 'unverified')
        self.assertFalse(V.check_rights(dict(display='unreviewed', reuse='unreviewed'), self.iid))

    def test_a_preview_only_from_an_approved_image_host(self):
        rec = self.with_rights(GOOD_RIGHTS, image_url='https://example.org/copernicus.jpg').curated_image(self.iid)
        self.assertEqual(rec['rights']['display'], 'allowed')
        self.assertNotIn('preview', rec)

    def test_a_damaged_review_is_refused_by_both(self):
        bad = [dict(GOOD_RIGHTS, display='yes'), dict(GOOD_RIGHTS, reuse='free'), dict(GOOD_RIGHTS, display='unreviewed', reuse='cleared'),
               dict(GOOD_RIGHTS, display='refused', reuse='cleared'), {k: v for k, v in GOOD_RIGHTS.items() if k != 'basis'},
               dict(GOOD_RIGHTS, basis='  '), dict(GOOD_RIGHTS, basis='x' * 501), dict(GOOD_RIGHTS, basis='a\nb'),
               dict(GOOD_RIGHTS, terms_url='http://www.nasa.gov/terms'), dict(GOOD_RIGHTS, terms_url='javascript:alert(1)'),
               dict(GOOD_RIGHTS, reviewed_on='29 Nov 2026'), dict(GOOD_RIGHTS, reviewed_on='2026-11-31'), dict(GOOD_RIGHTS, owner=''),
               dict(GOOD_RIGHTS, note=7), 'allowed', ['allowed']]
        for r in bad:
            with self.subTest(rights=r):
                with self.assertRaises(K.KnowledgeError) as cm:
                    self.with_rights(r)
                self.assertIn('rights', str(cm.exception))
                with self.assertRaises((AssertionError, TypeError, ValueError, AttributeError)):
                    V.check_rights(r, self.iid)
        with self.assertRaises(AssertionError):
            V.check_rights(dict(GOOD_RIGHTS, terms_url='https://example.org/terms'), self.iid)
        with self.assertRaises(AssertionError):
            V.check_rights(dict(GOOD_RIGHTS, licence='CC0'), self.iid)


class _Answer:
    """A stand-in urllib response."""

    def __init__(self, body=b'', ctype='image/png', url='https://lroc.im-ldi.com/a.png', length=None):
        import email.message
        self.body, self.url = io_bytes(body), url
        self.headers = email.message.Message()
        self.headers['Content-Type'] = ctype
        if length is not None:
            self.headers['Content-Length'] = str(length)

    def geturl(self):
        return self.url

    def read(self, n=-1):
        return self.body.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def io_bytes(b):
    import io
    return io.BytesIO(b)


class _Opener:
    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.asked = answer, error, []

    def open(self, req, timeout=None):
        self.asked.append(req.full_url)
        if self.error:
            raise self.error
        return self.answer


class PreviewService(S.TempDir):
    """atlas_knowledge's preview download and cache: https from approved hosts only (redirects too), limited in size,
    decoded with a pixel limit and re-encoded, cached within a limit, a failed source not asked again at once."""

    URL = 'https://lroc.im-ldi.com/news/uploads/a.png'

    def rec(self, **kw):
        return dict(dict(id='i1296-2', image_url=self.URL, preview=True), **kw)

    def test_the_download_is_only_from_an_approved_host(self):
        for url in ('http://lroc.im-ldi.com/a.png', 'https://example.org/a.png', 'https://user@lroc.im-ldi.com/a.png',
                    'https://lroc.im-ldi.com.example.org/a.png', 'ftp://lroc.im-ldi.com/a.png', None):
            with self.subTest(url=url):
                op = _Opener(_Answer(png_bytes()))
                with self.assertRaises(K.PreviewError):
                    K.fetch_image(url, opener=op)
                self.assertEqual(op.asked, [], 'refused before anything is sent')
        self.assertEqual(K.fetch_image(self.URL, opener=_Opener(_Answer(b'png!'))), b'png!')
        op = _Opener(_Answer(b'png!', url='https://evil.example/a.png'))
        with self.assertRaisesRegex(K.PreviewError, 'not an approved image host'):
            K.fetch_image(self.URL, opener=op)

    def test_a_preview_only_from_a_vetted_folder_of_its_host(self):
        self.assertTrue(K.preview_url_ok(self.URL))
        for url in ('https://lroc.im-ldi.com/a.png', 'https://lroc.im-ldi.com/news/a.png', 'https://images-assets.nasa.gov/b.jpg',
                    'https://example.org/news/uploads/a.png', 'http://lroc.im-ldi.com/news/uploads/a.png', None):
            self.assertFalse(K.preview_url_ok(url), url)
        folder = copy_bundle(os.path.join(self.tmp, 'paths'))
        ids = []

        def change(d):                         # two images an editor allowed: one in a vetted folder, one not
            for feature, url in zip(d['features'], ('https://lroc.im-ldi.com/news/uploads/a.png', 'https://lroc.im-ldi.com/elsewhere/b.png')):
                feature['images'][0].update(rights=GOOD_RIGHTS, image_url=url)
                ids.append(feature['images'][0]['id'])
        rewrite(folder, 'mission_images.json', change)
        b = K.Bundle(folder)
        self.assertTrue(b.curated_image(ids[0]).get('preview'))
        self.assertNotIn('preview', b.curated_image(ids[1]), 'allowed, but not in a folder that was vetted: no preview')

    def test_no_download_when_downloads_are_switched_off_or_in_the_tests(self):
        """README: _LUNARATLAS_NO_DOWNLOAD makes every download refuse. And the tests' own guard (_support) holds for
        this module's own opener, which never passes urllib.request.urlopen."""
        with mock.patch.dict(os.environ, {'_LUNARATLAS_NO_DOWNLOAD': '1'}):
            with self.assertRaisesRegex(K.PreviewError, 'downloads are switched off'):
                K.fetch_image(self.URL)
            self.assertEqual(K.fetch_image(self.URL, opener=_Opener(_Answer(b'png!'))), b'png!', 'a stand-in is no download')
        with mock.patch.dict(os.environ), self.assertRaisesRegex(K.PreviewError, 'could not be reached'):
            os.environ.pop('_LUNARATLAS_NO_DOWNLOAD', None)
            K.fetch_image(self.URL)                              # the real opener: stopped by the tests' guard
        with self.assertRaisesRegex(OSError, 'network access is disabled in the tests'):
            K._preview_opener.open(self.URL, timeout=1)

    def test_what_fails_is_recorded_once(self):
        lines, now = [], [0.0]

        def fail(url):
            raise K.PreviewError('the source answered 503')
        P = K.Previews(os.path.join(self.tmp, 'pv'), fetch=fail, retry_s=600, clock=lambda: now[0], log=lines.append)
        for _ in range(3):
            with self.assertRaises(K.PreviewError):
                P.get(self.rec())
        self.assertEqual(len(lines), 1, lines)
        self.assertRegex(lines[0], r'knowledge preview i1296-2: the source answered 503; not asked again for 10 min')
        blocked = os.path.join(self.tmp, 'a file, not a folder')
        open(blocked, 'w').close()
        lines.clear()
        P = K.Previews(os.path.join(blocked, 'pv'), fetch=lambda url: png_bytes(), log=lines.append)
        self.assertEqual(P.get(self.rec())[:2], b'\xff\xd8', 'a cache that cannot be written still gives the preview')
        self.assertEqual(len(lines), 1, lines)
        self.assertIn('knowledge preview cache: cannot keep', lines[0])

    def test_a_redirect_only_to_an_approved_host(self):
        import urllib.request
        h, req = K._PreviewRedirects(), urllib.request.Request(self.URL)
        for to in ('https://evil.example/a.png', 'http://lroc.im-ldi.com/a.png', 'https://127.0.0.1/a.png'):
            with self.subTest(to=to), self.assertRaises(K.PreviewError):
                h.redirect_request(req, None, 302, 'Found', {}, to)
        self.assertEqual(h.redirect_request(req, None, 302, 'Found', {}, 'https://images-assets.nasa.gov/b.jpg').full_url,
                         'https://images-assets.nasa.gov/b.jpg')
        self.assertLessEqual(h.max_redirections, 3)

    def test_what_comes_back_must_be_a_small_enough_image(self):
        import urllib.error
        cases = [(_Answer(b'<html>', ctype='text/html'), 'not an image'),
                 (_Answer(b'x', length=9 << 20), 'larger than 8 MB'),
                 (_Answer(b'x' * 2048), 'larger than 0 MB')]
        for answer, needle in cases:
            with self.subTest(needle=needle), self.assertRaisesRegex(K.PreviewError, needle):
                K.fetch_image(self.URL, opener=_Opener(answer), max_bytes=1024 if needle.endswith('0 MB') else 8 << 20)
        for err, needle, status in ((urllib.error.HTTPError(self.URL, 404, 'Not Found', None, None), 'answered 404', 502),
                                    (urllib.error.URLError('no route'), 'could not be reached', 502), (TimeoutError(), 'too long', 504)):
            with self.subTest(needle=needle), self.assertRaisesRegex(K.PreviewError, needle) as cm:
                K.fetch_image(self.URL, opener=_Opener(error=err))
            self.assertEqual(cm.exception.status, status)

    def test_only_pixels_survive_and_a_bomb_is_refused(self):
        from PIL import Image
        import io
        for mode, size in (('RGB', (1200, 800)), ('RGBA', (300, 900)), ('L', (700, 700)), ('I;16', (900, 400)), ('P', (50, 40))):
            with self.subTest(mode=mode):
                im = Image.open(io.BytesIO(K.preview_jpeg(png_bytes(size, mode))))
                self.assertEqual((im.format, im.mode), ('JPEG', 'RGB'))
                self.assertLessEqual(max(im.size), 640)
                self.assertNotIn('exif', im.info)
        with self.assertRaisesRegex(K.PreviewError, 'too large to show'):
            K.preview_jpeg(png_bytes((10000, 5000), '1'))
        for junk in (b'', b'not an image', b'\x89PNG\r\n\x1a\n' + b'\0' * 40):
            with self.assertRaisesRegex(K.PreviewError, 'not send an image'):
                K.preview_jpeg(junk)

    def test_the_cache_serves_again_and_offline(self):
        asked = []
        P = K.Previews(os.path.join(self.tmp, 'pv'), fetch=lambda url: asked.append(url) or png_bytes())
        first = P.get(self.rec())
        self.assertEqual(first[:2], b'\xff\xd8')
        P.fetch = lambda url: (_ for _ in ()).throw(K.PreviewError('offline'))
        self.assertEqual(P.get(self.rec()), first, 'from the cache, without the network')
        self.assertEqual(asked, [self.URL])
        with self.assertRaises(K.PreviewError) as cm:
            P.get(self.rec(preview=False))
        self.assertEqual(cm.exception.status, 403, 'not allowed: not served, even from the cache')
        if os.name == 'posix':
            self.assertEqual(os.stat(P.folder).st_mode & 0o777, 0o700)

    def test_a_failed_source_is_not_asked_again_at_once(self):
        now, asked = [0.0], []

        def fail(url):
            asked.append(url)
            raise K.PreviewError('the source answered 503')
        P = K.Previews(os.path.join(self.tmp, 'pv'), fetch=fail, retry_s=600, clock=lambda: now[0])
        for _ in range(3):
            with self.assertRaisesRegex(K.PreviewError, 'answered 503'):
                P.get(self.rec())
        self.assertEqual(len(asked), 1)
        now[0] = 601
        P.fetch = lambda url: png_bytes()
        self.assertEqual(P.get(self.rec())[:2], b'\xff\xd8', 'asked again later, and kept')

    def test_the_cache_stays_within_its_limit(self):
        P = K.Previews(os.path.join(self.tmp, 'pv'), fetch=lambda url: png_bytes(), limit=1)
        for n in range(1, 4):
            P.get(self.rec(id=f'i1296-{n}', image_url=f'{self.URL}?{n}'))
        self.assertEqual(len(os.listdir(P.folder)), 1, 'only the newest is kept')
        P.limit = 10 << 20
        for n in range(1, 4):
            P.get(self.rec(id=f'i1296-{n}', image_url=f'{self.URL}?{n}'))
        self.assertEqual(len(os.listdir(P.folder)), 3)



class OnlyTheViewerLoadsIt(unittest.TestCase):
    """The bundle is about 11 MB of JSON: opening a photo, export, batch and copy-edits never load it."""

    def test_only_the_knowledge_route_imports_the_module(self):
        importers = []
        for root in (S.PKG, S.ROOT):
            for name in os.listdir(root):
                if not name.endswith('.py') or name == 'atlas_knowledge.py':
                    continue
                with open(os.path.join(root, name), encoding='utf-8') as fh:
                    tree = ast.parse(fh.read())
                for node in ast.walk(tree):
                    names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                             else [node.module] if isinstance(node, ast.ImportFrom) else [])
                    if 'atlas_knowledge' in names:
                        importers.append((name, node.col_offset > 0))
        self.assertEqual(importers, [('atlas_view.py', True)], 'one import, inside a function, not at the top')
        import atlas_view
        self.assertIn('import atlas_knowledge', __import__('inspect').getsource(atlas_view.Handler.knowledge))

    @S.needs_all
    def test_opening_a_photo_and_every_export_command_leave_it_unloaded(self):
        tmp = tempfile.mkdtemp(prefix='lunaratlas_kn_')
        self.addCleanup(shutil.rmtree, tmp, True)
        home = os.path.join(tmp, 'home')
        os.makedirs(home)
        a, _ = S.moon_image(tmp, 'a.tif')
        b, _ = S.moon_image(tmp, 'b.tif')
        script = textwrap.dedent(f"""
            import json, sys
            sys.path[:0] = [{S.PKG!r}, {S.ROOT!r}]
            import lunaratlas
            from atlas_geo import load_geo
            from atlas_view import Session
            out = {{}}
            geo, side = load_geo({a!r})
            s = Session({a!r}, geo, side, log=lambda *x: None)
            out['open'] = 'atlas_knowledge' in sys.modules
            out['sites'] = sorted({{r['k'] for r in s.data['features'] if r['c'] == 'landing'}})
            out['data_has_articles'] = any('article' in r or 'facts' in r for r in s.data['features'])
            for argv in (['export', {a!r}, '--format', 'jpg', '--max-size', '300', '--overwrite'],
                         ['copy-edits', {a!r}, {b!r}, '--replace'],
                         ['batch', {a!r}, '--format', 'jpg', '--max-size', '300']):
                sys.argv = ['lunaratlas.py', *argv]
                try:
                    lunaratlas.main()
                except SystemExit as e:
                    assert not e.code, (argv, e.code)
                out[argv[0]] = 'atlas_knowledge' in sys.modules
            print('RESULT ' + json.dumps(out))
        """)
        r = subprocess.run([sys.executable, '-c', script], capture_output=True, text=True, encoding='utf-8',
                           timeout=600, env=S.subprocess_env(home), cwd=tmp)
        line = next((l for l in r.stdout.splitlines() if l.startswith('RESULT ')), None)
        self.assertIsNotNone(line, r.stdout[-2000:] + r.stderr[-2000:])
        out = json.loads(line[7:])
        self.assertEqual({k: out[k] for k in ('open', 'export', 'copy-edits', 'batch')},
                         dict(zip(('open', 'export', 'copy-edits', 'batch'), [False] * 4)))
        self.assertEqual(out['sites'], [''], 'a landing site has no IAU ID, so no knowledge')
        self.assertFalse(out['data_has_articles'], '/data.json carries no knowledge records')


# ---------------------------------------------------------------- fact cards (edits.knowledge_cards)
def a_card(**kw):
    """A valid card as the viewer saves it: an official fact, on the photo."""
    c = dict(id='kc-0a1b2c3d4e', iau_id=1296, ref='iau:1296:diameter_km', feature='Copernicus', label='Diameter',
             text='96.1 km', value=96.07, snapshot='2026-11-28', bundle='b38501965552614d', style='dark', placement='photo',
             size=13, x=420.5, y=310.25, w=280, pointer=dict(x=400.0, y=330.0),
             sources=[dict(publisher=K.GAZETTEER, title='Copernicus', url='https://planetarynames.wr.usgs.gov/Feature/1296')])
    c.update(kw)
    return c


def a_claim_card(**kw):
    c = dict(id='kc-claim00001', iau_id=1296, ref='c1296-geo-2', feature='Copernicus', label='Geology',
             text='A claim, verbatim.', bundle='b38501965552614d', placement='next', size=13,
             sources=[dict(publisher='LROC', title='A page', url='https://lroc.sese.asu.edu/posts/1')])
    c.update(kw)
    return c


class CardRecord(unittest.TestCase):
    """clean_edits() keeps a card only when it can be shown with its sources, and bounds everything it keeps.
    Needs no reference data."""

    def setUp(self):
        import atlas_render as R
        import atlas_view as av
        self.R, self.av = R, av

    def cards(self, *cards, layout=None):
        e = self.av.clean_edits(dict(knowledge_cards=list(cards), knowledge_layout=layout))
        return e['knowledge_cards'], e['knowledge_layout']

    def test_a_fact_and_a_claim_card_are_kept_as_saved(self):
        (fact, claim), layout = self.cards(a_card(), a_claim_card())
        self.assertEqual(fact, dict(a_card(), size=13.0, w=280.0))
        self.assertEqual(claim, a_claim_card(style='dark', size=13.0))
        self.assertEqual(layout, dict(next_order=['kc-claim00001']))
        e = self.av.clean_edits(dict(knowledge_cards=[a_card()]))
        self.assertEqual(e['schema'], 'lunaratlas.edits/2')
        self.assertEqual(self.av.clean_edits(e), e, 'cleaning is stable')

    def test_a_claim_card_keeps_its_source_ids_and_review_date(self):
        src = dict(id='lroc-copernicus', publisher='LROC', title='A page', url='https://lroc.sese.asu.edu/posts/1')
        (card,), _ = self.cards(a_claim_card(sources=[src], reviewed='2026-11-29'))
        self.assertEqual(card['sources'], [src])
        self.assertEqual(card['reviewed'], '2026-11-29')
        for bad in ('Has Capitals', '', 'a' * 65, 7, '../x'):
            self.assertEqual(self.cards(a_claim_card(sources=[dict(src, id=bad)]))[0], [], bad)
        (card,), _ = self.cards(a_claim_card(reviewed='yesterday'))
        self.assertNotIn('reviewed', card, 'a date that is none is left out')
        (fact,), _ = self.cards(a_card(reviewed='2026-11-29'))
        self.assertNotIn('reviewed', fact, 'an official fact has its snapshot date instead')
        for key in BUNDLE.sources:
            self.assertRegex(key, f'^{K.SOURCE_ID.pattern}$')

    def test_an_old_record_still_loads(self):
        e = self.av.clean_edits(dict(schema='lunaratlas.edits/1', shapes=[dict(kind='pin', x=1, y=2)], hidden=['Tycho']))
        self.assertEqual((e['knowledge_cards'], e['knowledge_layout'], e['hidden']), ([], dict(next_order=[]), ['Tycho']))
        self.assertEqual(len(e['shapes']), 1)

    def test_the_reference_patterns_are_the_bundles(self):
        self.assertEqual(self.R.CARD_FACT_FIELDS, K.FACT_FIELDS)
        for cid, claim in BUNDLE.claims.items():
            self.assertEqual(self.R.card_ref(cid), ('claim', claim['iau_id']), cid)
        for fid in list(BUNDLE.catalogue)[:50]:
            for field in K.FACT_FIELDS:
                self.assertEqual(self.R.card_ref(K.fact_ref(fid, field)), ('fact', fid))
        for bad in ('c0-geo-1', 'c12-xx-1', 'c12-geo-0', 'iau:0:name', 'iau:12:nope', 'iau:12:', 'i1296-1', '', None, 12):
            self.assertIsNone(self.R.card_ref(bad), bad)

    def test_ids_and_the_feature_they_name(self):
        for bad in ('kc-ABCDEF', 'kc-12345', 'kc-' + 'a' * 33, 'card-123456', '', None, 7):
            self.assertEqual(self.cards(a_card(id=bad))[0], [], bad)
        for iau in (172, '1296', True, None, 1296.0):
            self.assertEqual(self.cards(a_card(iau_id=iau))[0], [], f'the reference names 1296, not {iau!r}')
        self.assertEqual(self.cards(a_claim_card(ref='c172-geo-2'))[0], [])
        twice = self.cards(a_card(), a_card(text='another'))[0]
        self.assertEqual([c['text'] for c in twice], ['96.1 km'], 'an ID once: the first card keeps it')

    def test_how_many(self):
        many = [a_card(id=f'kc-{i:08d}') for i in range(self.R.MAX_CARDS + 5)]
        self.assertEqual(len(self.cards(*many)[0]), self.R.MAX_CARDS)

    def test_lengths_refuse_rather_than_cut(self):
        L = self.R.CARD_LIMITS
        self.assertEqual(len(self.cards(a_claim_card(text='x' * L['text']))[0]), 1)
        src = a_claim_card()['sources'][0]
        for bad in (dict(text='x' * (L['text'] + 1)), dict(feature='x' * (L['feature'] + 1)), dict(label='x' * (L['label'] + 1)),
                    dict(text='   '), dict(text=None), dict(label=3),
                    dict(sources=[]), dict(sources=[src] * (L['sources'] + 1)), dict(sources=src),
                    dict(sources=[dict(src, title='x' * (L['title'] + 1))]), dict(sources=[dict(src, publisher='x' * (L['publisher'] + 1))]),
                    dict(sources=[dict(src, title='')]), dict(bundle='has space'), dict(bundle='x' * 65), dict(bundle=None)):
            with self.subTest(bad=str(bad)[:60]):
                self.assertEqual(self.cards(a_claim_card(**bad))[0], [])
        (c,), _ = self.cards(a_claim_card(text='two\nlines\x00and a  tab\t'))
        self.assertEqual(c['text'], 'two lines and a tab', 'one line, no control characters')

    def test_only_https_links(self):
        src = a_claim_card()['sources'][0]
        for url in ('http://lroc.sese.asu.edu/', 'javascript:alert(1)', 'data:text/html,<b>x</b>', 'https://user@evil.example/',
                    'https:///no-host', 'https:example.org', 'https://example.org/"><img src=x>', 'https://example.org/?q=`x`',
                    'https://example.org:port/', 'https://example.org/a b', 'https://example.org/a\tb', 'https://example.org/\x00',
                    'https://example.org/' + 'a' * 2048, '//example.org/', 'HTTPS://', None, 5):
            with self.subTest(url=str(url)[:50]):
                self.assertEqual(self.cards(a_claim_card(sources=[dict(src, url=url)]))[0], [])
        (c,), _ = self.cards(a_claim_card(sources=[dict(src, url="https://en.wikipedia.org/wiki/Pickering's_crater")]))
        self.assertEqual(c['sources'][0]['url'], "https://en.wikipedia.org/wiki/Pickering's_crater", 'an apostrophe is allowed, as in the bundle')

    def test_one_link_rule_for_the_bundle_and_the_cards(self):
        for url in ('https://lroc.sese.asu.edu/posts/1', "https://x.org/Pickering's", 'https://x.org/a b', 'https://x.org/`',
                    'https://x.org/"', 'https://x.org/<', 'https://x.org/\\', 'https://x.org/\n', 'https://x.org/\x7f',
                    'https://u@x.org/', 'http://x.org/', 'https:x.org', 'https://x.org:99999999/', 'https://x.org:abc/'):
            with self.subTest(url=url):
                self.assertEqual(bool(self.R.card_url(url)), K._https(url))
        self.assertEqual(self.R.URL_FORBIDDEN, K.URL_FORBIDDEN)

    def test_numbers_are_bounded(self):
        lo_w, hi_w, _ = self.R.CARD_WIDTH
        lo_s, hi_s, _ = self.R.CARD_SIZE
        (c,), _ = self.cards(a_card(w=5, size=1))
        self.assertEqual((c['w'], c['size']), (lo_w, lo_s))
        (c,), _ = self.cards(a_card(w=1e9, size=500))
        self.assertEqual((c['w'], c['size']), (hi_w, hi_s))
        (c,), _ = self.cards(a_card(w='wide', size=True))
        self.assertEqual((c['w'], c['size']), (280.0, 13.0), 'not a number: the default')
        for bad in (dict(x=float('nan')), dict(x=float('inf')), dict(y=None), dict(x=2e7), dict(y=-2e7), dict(x='1'), dict(x=10 ** 400)):
            with self.subTest(bad=bad):
                self.assertEqual(self.cards(a_card(**bad))[0], [], 'an On photo card needs a finite anchor')
        for bad in (dict(x=1e9, y=0), dict(x='a', y=0), [1, 2], 'here'):
            (c,), _ = self.cards(a_card(pointer=bad))
            self.assertNotIn('pointer', c, bad)
        for bad in (dict(value=[1]), dict(value=None), dict(value=float('nan')), dict(value=True), dict(value='x' * 1001)):
            self.assertEqual(self.cards(a_card(**bad))[0], [], bad)
        (c,), _ = self.cards(a_card(value='', snapshot='28 Nov'))
        self.assertEqual(c['value'], '')
        self.assertNotIn('snapshot', c)

    def test_placement_and_style(self):
        (c,), layout = self.cards(a_card(placement='elsewhere', style='neon'))
        self.assertEqual((c['placement'], c['style']), ('next', 'dark'))
        self.assertFalse({'x', 'y', 'w', 'pointer'} & set(c), 'a Next to photo card has no place on the photo')
        self.assertEqual(layout['next_order'], [c['id']])

    def test_the_next_to_photo_order(self):
        cards = [a_claim_card(id='kc-aaaaaa'), a_claim_card(id='kc-bbbbbb'), a_card(id='kc-photo1'), a_claim_card(id='kc-cccccc')]
        _, layout = self.cards(*cards, layout=dict(next_order=['kc-cccccc', 'kc-photo1', 'kc-nosuch', 'kc-cccccc', 7, 'kc-aaaaaa']))
        self.assertEqual(layout['next_order'], ['kc-cccccc', 'kc-aaaaaa', 'kc-bbbbbb'],
                         'the order given, without unknown, repeated or On photo IDs, then the ones it left out')
        self.assertEqual(self.cards(*cards, layout='nope')[1]['next_order'], ['kc-aaaaaa', 'kc-bbbbbb', 'kc-cccccc'])

    def test_a_tampered_card_does_not_break_the_rest(self):
        e = self.av.clean_edits(dict(shapes=[dict(kind='pin', x=1, y=2)], knowledge_cards=[None, 'x', [], {}, a_card(sources='x'), a_card()]))
        self.assertEqual(([c['id'] for c in e['knowledge_cards']], len(e['shapes'])), (['kc-0a1b2c3d4e'], 1))
        self.assertEqual(self.av.clean_edits(dict(knowledge_cards='all of them'))['knowledge_cards'], [])


def located_disk(folder, name):
    """A plain synthetic disk with its sidecar (no reference data needed), as ViewerPanel's photo."""
    import numpy as np
    d = S.DISK
    yy, xx = np.mgrid[0:d['H'], 0:d['W']]
    disk = ((xx - d['cx']) ** 2 + (yy - d['cy']) ** 2 < d['R'] ** 2) * 0.6 + 0.05
    path = os.path.join(folder, name)
    S.locate_as(path, S.write_image(path, disk.astype(np.float32)))
    return path


def put_edits(image, edits):
    """Write edits into the sidecar as they are (not cleaned), as another build or a hand edit would."""
    from atlas_geo import sidecar_path, write_json_atomic
    d = S.sidecar(image)
    d['edits'] = edits
    write_json_atomic(sidecar_path(image), d, indent=1)


class NewerEditsAreNotOverwritten(S.TempDir):
    """A build that does not know a newer edits schema would drop what it does not know through its own clean_edits():
    it refuses to save over them instead. Needs no reference data."""

    def setUp(self):
        super().setUp()
        import atlas_view as av
        self.av = av
        self.img = located_disk(self.tmp, 'moon.tif')

    def test_the_version_of_an_edits_record(self):
        v = self.av.edits_version
        self.assertEqual([v({}), v(dict(schema='lunaratlas.edits/1')), v(dict(schema='lunaratlas.edits/2')), v(dict(schema='lunaratlas.edits/17'))],
                         [1, 1, 2, 17])
        for odd in ('lunaratlas.edits/x', 'other/3', 'lunaratlas.edits/0', 3, ['lunaratlas.edits/3']):
            self.assertIsNone(v(dict(schema=odd)), odd)
        self.assertIsNone(self.av.newer_edits(dict(schema='lunaratlas.edits/2')))
        self.assertIn('unrecognized', self.av.newer_edits(dict(schema='something else')))
        self.assertIn('newer LunarAtlas', self.av.newer_edits(dict(schema='lunaratlas.edits/3')))

    def test_a_newer_record_is_refused_and_left_alone(self):
        from atlas_geo import sidecar_path
        put_edits(self.img, dict(schema='lunaratlas.edits/3', shapes=[], knowledge_cards=[a_card()], future=dict(x=1)))
        before = open(sidecar_path(self.img), 'rb').read()
        for rev in (None, 10 ** 12):
            with self.assertRaisesRegex(self.av.NewerEdits, r'lunaratlas\.edits/3.*update LunarAtlas'):
                self.av.write_edits(self.img, dict(shapes=[]), threading.Lock(), rev)
        self.assertEqual(open(sidecar_path(self.img), 'rb').read(), before, 'not a byte changed')

    def test_an_older_or_current_record_is_saved_as_version_2(self):
        for old in (dict(shapes=[]), dict(schema='lunaratlas.edits/1', hidden=['Tycho']), dict(schema='lunaratlas.edits/2')):
            put_edits(self.img, old)
            ok, e, _ = self.av.write_edits(self.img, dict(knowledge_cards=[a_card()]), threading.Lock(), None)
            self.assertTrue(ok)
            self.assertEqual((e['schema'], len(S.sidecar(self.img)['edits']['knowledge_cards'])), ('lunaratlas.edits/2', 1))

    def test_copy_edits_onto_a_newer_record_stops_with_a_message(self):
        import lunaratlas
        src = located_disk(self.tmp, 'src.tif')
        put_edits(self.img, dict(schema='lunaratlas.edits/3', shapes=[dict(kind='pin', x=5, y=5)]))
        put_edits(src, dict(shapes=[dict(kind='pin', x=500, y=500)]))
        for a, b in ((src, self.img), (self.img, src)):
            with self.assertRaisesRegex(SystemExit, 'these edits were saved by a newer LunarAtlas'):
                lunaratlas.carry_edits(a, b, ('drawings',), replace=True)
        self.assertEqual(S.sidecar(self.img)['edits']['schema'], 'lunaratlas.edits/3')


class CopyEditsLeavesCardsAlone(S.TempDir):
    """copy-edits (and batch --edits-from, which carries with replace) never carries knowledge cards, and keeps the
    destination's own, also with --replace. Needs no reference data: the photos are synthetic disks, and the names are
    left out of what is carried (they need the gazetteer)."""

    def setUp(self):
        super().setUp()
        self.src, self.dst = located_disk(self.tmp, 'src.tif'), located_disk(self.tmp, 'dst.tif')
        self.theirs = [a_card(id='kc-source0001'), a_claim_card(id='kc-source0002')]
        self.mine = [a_card(id='kc-mine000001', x=100.0, y=120.0), a_claim_card(id='kc-mine000002'), a_claim_card(id='kc-mine000003')]
        put_edits(self.src, dict(schema='lunaratlas.edits/2', shapes=[dict(kind='pin', x=500, y=480)], knowledge_cards=self.theirs,
                                 knowledge_layout=dict(next_order=['kc-source0002']), style=dict(night='show')))
        put_edits(self.dst, dict(schema='lunaratlas.edits/2', shapes=[dict(kind='pin', x=600, y=500)], knowledge_cards=self.mine,
                                 knowledge_layout=dict(next_order=['kc-mine000003', 'kc-mine000002'])))

    def after(self, *args):
        code, out = S.run_main('copy-edits', self.src, self.dst, '--what', 'drawings,style', *args)
        self.assertIn(code, (None, 0), out)
        return S.sidecar(self.dst)['edits']

    def check_mine(self, e):
        self.assertEqual([c['id'] for c in e['knowledge_cards']], [c['id'] for c in self.mine], 'only the destination’s own cards')
        self.assertEqual(e['knowledge_layout']['next_order'], ['kc-mine000003', 'kc-mine000002'], 'in its own order')
        self.assertEqual(e['knowledge_cards'][0]['x'], 100.0, 'not moved')

    def test_adding(self):
        e = self.after()
        self.check_mine(e)
        self.assertEqual(len(e['shapes']), 2, 'the drawings were carried')

    def test_replacing(self):
        e = self.after('--replace')
        self.check_mine(e)
        self.assertEqual(len(e['shapes']), 1, 'the destination’s own drawings were replaced')
        self.assertEqual(e['style'].get('night'), 'show')

    def test_batch_edits_from_keeps_each_photos_own_cards(self):
        # batch --edits-from carries with replace, as copy-edits --replace does; the export itself is not the point here
        import lunaratlas
        with mock.patch.object(lunaratlas, 'load_features', lambda log, sites=True: [dict(f) for f in PANEL_FEATURES]), \
                mock.patch.object(lunaratlas, 'cmd_export', lambda a: None):
            code, out = S.run_main('batch', self.dst, '--edits-from', self.src, '--format', 'jpg')
        self.assertIn(code, (None, 0), out)
        e = S.sidecar(self.dst)['edits']
        self.check_mine(e)
        self.assertEqual(len(e['shapes']), 1)
        self.assertAlmostEqual(e['shapes'][0]['x'], 500.0, 6, 'the source’s drawing replaced the photo’s own')

    def test_a_destination_without_cards_gets_none(self):
        put_edits(self.dst, dict(shapes=[]))
        for args in ((), ('--replace',)):
            e = self.after(*args)
            self.assertEqual((e['knowledge_cards'], e['knowledge_layout']), ([], dict(next_order=[])), args)


# ---------------------------------------------------------------- fact cards in exports (phase 3b)
def fake_layouts(*sizes):
    """Card layouts of these (W, H) output px, for plan_panel."""
    return [dict(W=w, H=h) for w, h in sizes]


class CardPanelPlan(unittest.TestCase):
    """atlas_render.plan_panel: where the Next to photo cards go, and how big the whole output is."""

    def setUp(self):
        import atlas_render as R
        self.R = R
        self.cards = fake_layouts((280, 120), (280, 90), (280, 150))

    def test_no_cards_is_the_old_sizing(self):
        P = self.R.plan_panel([], 1100, 1000, 1.0, 800)
        self.assertEqual((P['ow'], P['oh'], P['W'], P['H'], P['side']), (800, round(1000 * 800 / 1100), 800, 727, None))
        P = self.R.plan_panel([], 1100, 1000, 0.5, None)
        self.assertEqual((P['W'], P['H']), (550, 500))

    def test_at_full_size_the_panel_adds_to_the_output(self):
        for (sw, sh), side in (((1600, 900), 'below'), ((900, 1600), 'beside'), ((1000, 1000), 'beside')):
            with self.subTest(view=(sw, sh)):
                P = self.R.plan_panel(self.cards, sw, sh, 1.0, None, 'auto')
                self.assertEqual((P['ow'], P['oh'], P['kept']), (sw, sh, 1.0), 'the photo keeps its size')
                self.assertEqual(P['side'], side, 'a tie: beside for a portrait or square view, else below')
                if side == 'below':
                    self.assertEqual((P['W'], P['panel'][1]), (sw, sh))
                    self.assertGreater(P['H'], sh)
                else:
                    self.assertEqual((P['H'], P['panel'][0]), (sh, sw))
                    self.assertGreater(P['W'], sw)

    def test_below_fills_columns_in_order(self):
        P = self.R.plan_panel(self.cards, 1600, 900, 1.0, None, 'below')
        xs = [x for x, _ in P['spots']]
        self.assertEqual(xs, sorted(xs), 'left to right, in the saved order')
        self.assertEqual(len({y for _, y in P['spots']}), 1, 'three narrow cards fit in one row of a wide photo')
        P = self.R.plan_panel(self.cards, 400, 900, 1.0, None, 'below')
        self.assertEqual([x for x, _ in P['spots']], [16.0] * 3, 'a narrow photo: one column')

    def test_beside_falls_back_below_when_the_cards_are_taller(self):
        P = self.R.plan_panel(self.cards, 1600, 300, 1.0, None, 'beside')
        self.assertEqual(P['side'], 'below')
        self.assertIn('taller than the photo', P['note'])

    def test_longest_side_includes_the_panel(self):
        for sw, sh in ((1600, 900), (1000, 1000), (900, 1600)):
            for mode in self.R.CARD_PANELS:
                with self.subTest(view=(sw, sh), mode=mode):
                    P = self.R.plan_panel(self.cards, sw, sh, 1.0, 800, mode)
                    self.assertLessEqual(max(P['W'], P['H']), 800)
                    self.assertGreaterEqual(max(P['W'], P['H']), 795, 'the photo shrinks only as far as the panel needs')
                    plain = self.R.plan_panel([], sw, sh, 1.0, 800)
                    along = (P['side'] == 'below' and sh >= sw) or (P['side'] == 'beside' and sw >= sh)
                    self.assertEqual(P['kept'] < 1.0, along, 'the photo shrinks only when the panel lies along its limited side')
                    if not along:
                        self.assertEqual((P['ow'], P['oh']), (plain['ow'], plain['oh']))
            b, c = (self.R.plan_panel(self.cards, sw, sh, 1.0, 800, m) for m in ('below', 'beside'))
            a = self.R.plan_panel(self.cards, sw, sh, 1.0, 800, 'auto')
            want = c if c['side'] == 'beside' and c['ow'] * c['oh'] >= b['ow'] * b['oh'] else b
            self.assertEqual((a['side'], a['ow'], a['oh']), (want['side'], want['ow'], want['oh']),
                             f'Auto keeps the most photo pixels ({sw} x {sh})')

    def test_the_band_keeps_the_columns_it_was_planned_with(self):
        """More columns are not always a lower band: cards of 10, 10, 100 and 100 px are 154 px high in two columns and
        244 px in three. The plan chose two for a longest side of 1200 px, and the band then took three because they
        fitted across, went over the limit and was refused although it fits."""
        cards = fake_layouts((280, 10), (280, 10), (280, 100), (280, 100))
        for limit in (1160, 1200):
            P = self.R.plan_panel(cards, 1000, 1000, 1.0, limit, 'below')
            self.assertEqual(P['side'], 'below')
            self.assertLessEqual(max(P['W'], P['H']), limit)
            self.assertEqual(len({x for x, _ in P['spots']}), 2, 'two columns')
        P = self.R.plan_panel(cards, 1000, 1000, 1.0, 1200, 'below')
        self.assertEqual((P['ow'], P['oh'], P['H']), (1000, 1000, 1154), 'the photo at full size, the lowest band below it')
        P = self.R.plan_panel(cards, 1000, 1000, 1.0, None, 'below')
        self.assertEqual(P['H'], 1154, 'without a limit too: the lowest band that fits across')

    def test_no_room_is_a_clear_refusal(self):
        with self.assertRaisesRegex(ValueError, 'need more room than 200 px'):
            self.R.plan_panel(self.cards, 1600, 900, 1.0, 200, 'auto')


class CardRendering(unittest.TestCase):
    """card_layout and transform_edits for cards; a stale card prints so."""

    @classmethod
    def setUpClass(cls):
        import atlas_render as R
        cls.R, cls.fonts = R, R.Fonts(R.DEFAULT_FONT, S.quiet)

    def test_the_layout_wraps_within_the_card_and_marks_a_stale_one(self):
        c = self.R.clean_card(a_claim_card(text='word ' * 120, placement='photo', x=1, y=1, w=200))
        L = self.R.card_layout(c, self.fonts, 1.5)
        self.assertEqual(L['W'], 300, 'width times the font scale')
        inner = L['W'] - 2 * L['pad']
        for g in L['groups']:
            font = self.fonts.get(g['weight'], g['px'], g['italic'])
            self.assertTrue(all(font.getlength(ln) <= inner + 0.5 for ln in g['lines']), g['tone'])
        self.assertEqual([g['tone'] for g in L['groups']], ['head', 'text', 'cite'])
        stale = self.R.clean_card(dict(a_claim_card(), checked=dict(bundle='b1', current=False)))
        self.assertEqual(stale['checked'], dict(bundle='b1', current=False))
        self.assertEqual([g['tone'] for g in self.R.card_layout(stale, self.fonts)['groups']][-1], 'stale')
        self.assertEqual(self.R.card_layout(stale, self.fonts)['groups'][-1]['lines'], [self.R.CARD_STALE])
        for bad in (dict(current='no', bundle='b'), dict(current=True), dict(current=True, bundle='x y'), 'yes'):
            self.assertNotIn('checked', self.R.clean_card(dict(a_claim_card(), checked=bad)), bad)

    def test_the_citation_names_publisher_title_snapshot_and_site(self):
        c = self.R.clean_card(a_card())
        self.assertEqual(self.R.card_cite(c['sources'][0], c),
                         f'{K.GAZETTEER}, “Copernicus”, snapshot of 28 Nov 2026 · planetarynames.wr.usgs.gov')

    def test_a_turn_moves_the_anchor_and_pointer_and_keeps_the_card_upright(self):
        M, b = np.array([[0.0, -1.0], [1.0, 0.0]]), np.array([1000.0, 0.0])          # a quarter turn
        e = dict(knowledge_cards=[a_card(x=100.0, y=200.0, pointer=dict(x=50.0, y=60.0))])
        plain = self.R.transform_edits(e, M, b)['knowledge_cards'][0]
        self.assertEqual((plain['x'], plain['y'], plain['pointer']), (800.0, 100.0, dict(x=940.0, y=50.0)))
        sized = self.R.transform_edits(e, M, b, card_size=lambda c: (40.0, 20.0))['knowledge_cards'][0]
        cx, cy = M @ [120.0, 210.0] + b                                               # the centre turns
        self.assertEqual((sized['x'] + 20, sized['y'] + 10), (cx, cy))
        self.assertEqual(sized['w'], 280.0, 'still the same upright card')
        self.assertEqual(self.R.transform_edits(dict(knowledge_cards=[a_claim_card()]), M, b)['knowledge_cards'][0]['placement'], 'next')


class ExportsWithCards(S.TempDir):
    """lunaratlas.py export with fact cards, on a plain synthetic disk (no reference data: the gazetteer is
    PANEL_FEATURES). Pixels, sizes, the panel, cropping, north up, the companion *_sources.json, the manifest and
    freshness, the formats without cards, metadata, and the dialog's plan agreeing with the export."""

    def setUp(self):
        super().setUp()
        import lunaratlas
        self.la = lunaratlas
        self.img = located_disk(self.tmp, 'moon.tif')
        rec = BUNDLE.feature(1296)
        g = rec['article']['sections']['geology'][1]
        self.cards = [a_card(id='kc-photo000001', x=640.0, y=330.0, w=260, pointer=dict(x=560.0, y=490.0)),
                      a_card(id='kc-offcrop0001', ref='iau:1296:name', label='Name', text='Copernicus', value='Copernicus',
                             x=1050.0, y=10.0),
                      dict(a_claim_card(id='kc-next0000001', ref=g['id'], text=g['text'], sources=g['sources']),
                           checked=dict(bundle=BUNDLE.version, current=False)),
                      a_claim_card(id='kc-next0000002', ref='c1296-ov-1', label='Overview',
                                   text=rec['article']['sections']['overview'][0]['text'],
                                   sources=rec['article']['sections']['overview'][0]['sources'])]
        self.put(self.cards)
        p = mock.patch.object(lunaratlas, 'load_features', lambda log, sites=True: [dict(f) for f in PANEL_FEATURES])
        p.start()
        self.addCleanup(p.stop)

    def put(self, cards, order=('kc-next0000002', 'kc-next0000001')):
        put_edits(self.img, dict(schema='lunaratlas.edits/2', shapes=[], knowledge_cards=cards,
                                 knowledge_layout=dict(next_order=list(order))))

    def export(self, name, *args):
        out = os.path.join(self.tmp, name)
        code, log = S.run_main('export', self.img, '-o', out, '--overwrite', *args)
        self.assertIn(code, (None, 0), log)
        return out, log

    def plan(self, *args):
        return self.la.export_plan(self.la.export_arguments([self.img, *args]))

    def test_a_jpeg_with_cards_on_and_next_to_the_photo(self):
        out, log = self.export('a.jpg')
        px = cv2.imread(out)
        P = self.plan('--format', 'jpg')
        self.assertEqual((px.shape[1], px.shape[0]), (P['width'], P['height']), 'the dialog’s plan is the export’s size')
        self.assertEqual((P['photo'], P['side']), ([1100, 1000], 'below'), 'a landscape photo at 1:1: the cards below it')
        panel = px[1000 + 4:, 4:12].reshape(-1, 3).mean(0)                          # the panel's margin
        self.assertTrue(np.allclose(panel, [34, 27, 24], atol=6), panel)              # PANEL_RGB, as BGR
        self.assertIn('fact card “Copernicus · Name” left out: part of it falls outside this view', log)
        self.assertIn('2 fact cards below the photo', log)
        plain, _ = self.export('plain.jpg', '--no-knowledge-cards')
        q = cv2.imread(plain)
        self.assertEqual(q.shape[:2], (1000, 1100))
        box = (slice(332, 380), slice(642, 890))                                       # inside the On photo card
        self.assertGreater(np.abs(px[box].astype(int) - q[box].astype(int)).mean(), 20, 'the card is drawn there')

    def test_a_card_on_the_info_block_is_moved_clear_of_it(self):
        """In-photo cards avoid the info block where practical: the plan says where the card goes and that it moved,
        the export draws it there, and without the info block it stays where it was put."""
        self.put([a_card(id='kc-onblock0001', x=40.0, y=860.0, w=260, pointer=dict(x=560.0, y=490.0))])
        P = self.plan('--format', 'jpg')
        self.assertEqual(P['notes'], [dict(id='kc-onblock0001', feature='Copernicus', label='Diameter',
                                           note='moved clear of the info block')])
        (at,) = P['placed']
        self.assertEqual((at['id'], at['pointer']), ('kc-onblock0001', [560.0, 490.0]))
        self.assertTrue(at['x'] == 40.0 and at['y'] < 780.0, f'moved up, off the block: {at}')
        out, log = self.export('i.jpg')
        self.assertIn('fact card “Copernicus · Diameter”: moved clear of the info block', log)
        plain, _ = self.export('p.jpg', '--no-knowledge-cards')
        px, q = cv2.imread(out).astype(int), cv2.imread(plain).astype(int)
        there = (slice(int(at['y']) + 4, int(at['y']) + 30), slice(44, 280))
        self.assertGreater(np.abs(px[there] - q[there]).mean(), 20, 'the card is drawn where the plan said')
        block = (slice(960, 972), slice(30, 200))                                       # inside the info block
        self.assertLess(np.abs(px[block] - q[block]).mean(), 2, 'and the info block is as it is without cards')
        off = self.plan('--format', 'jpg', '--no-info')
        self.assertEqual((off['notes'], off['placed'][0]['x'], off['placed'][0]['y']), ([], 40.0, 860.0))

    def test_clear_of_info_takes_the_shorter_way_or_says_there_is_none(self):
        la, card, L = self.la, a_card(), dict(W=100, H=50)
        cards = dict(photo=[la.PlacedCard(card, L, 30, 880, None), la.PlacedCard(card, L, 290, 950, (5, 5)),
                            la.PlacedCard(card, L, 500, 500, None)], notes=[], log=[])
        la.clear_of_info(cards, (24, 876, 324, 976), 1100, 1000, 8)
        up, right, far = cards['photo']
        self.assertEqual((up.x, up.y), (30, 818), 'up: 8 px above the block')
        self.assertEqual((right.x, right.y, right.pointer), (332, 950, (5, 5)), 'right is nearer; its pointer stays')
        self.assertEqual((far.x, far.y), (500, 500), 'a card that is not on the block is left alone')
        self.assertEqual([why for _, why in cards['notes']], ['moved clear of the info block'] * 2)
        self.assertEqual(len(cards['log']), 2)
        tight = dict(photo=[la.PlacedCard(card, dict(W=300, H=120), 10, 5, None)], notes=[], log=[])
        la.clear_of_info(tight, (0, 0, 320, 130), 320, 130, 8)
        self.assertEqual((tight['photo'][0].x, tight['photo'][0].y), (10, 5))
        self.assertIn('no room to move it clear', tight['notes'][0][1])

    def test_a_pointer_that_leaves_the_view_is_said_before_the_export(self):
        P = self.plan('--format', 'jpg', '--region', '600,300,480,400')                 # the card inside, its feature not
        kept = {at['id']: at for at in P['placed']}
        self.assertIsNone(kept['kc-photo000001']['pointer'])
        self.assertIn(dict(id='kc-photo000001', feature='Copernicus', label='Diameter',
                           note='what it points at is outside this view, so it has no pointer'), P['notes'])

    def test_the_sources_file_keeps_source_ids_and_the_review_date(self):
        self.put([dict(self.cards[3], reviewed='2026-11-29')], order=())
        out, _ = self.export('s.png', '--format', 'png')
        with open(self.la.sources_path(out), encoding='utf-8') as fh:
            (card,) = json.load(fh)['cards']
        self.assertEqual(card['article_reviewed'], '2026-11-29')
        self.assertEqual([src['id'] for src in card['sources']], [src['id'] for src in self.cards[3]['sources']])
        self.assertTrue(all(K.SOURCE_ID.fullmatch(src['id']) for src in card['sources']))

    def test_the_companion_sources_file_and_freshness(self):
        out, _ = self.export('b.png', '--format', 'png')
        src = self.la.sources_path(out)
        with open(src, encoding='utf-8') as fh:
            doc = json.load(fh)
        self.assertEqual(doc['schema'], 'lunaratlas.export-sources/1')
        self.assertEqual([c['id'] for c in doc['cards']], ['kc-photo000001', 'kc-next0000002', 'kc-next0000001'],
                         'the cards drawn: on the photo, then next to it in order')
        self.assertEqual([c['id'] for c in doc['left_out']], ['kc-offcrop0001'])
        geo2 = next(c for c in doc['cards'] if c['id'] == 'kc-next0000001')
        self.assertEqual([s['url'] for s in geo2['sources']], [s['url'] for s in self.cards[2]['sources']], 'full addresses')
        self.assertEqual(geo2['last_checked'], dict(knowledge_bundle=BUNDLE.version, current=False))
        self.assertIn('photo_captured', doc)
        with open(out + '.export.json', encoding='utf-8') as fh:
            m = json.load(fh)
        with open(src, 'rb') as fh:
            self.assertEqual(m['sources'], dict(file=os.path.basename(src), sha256=hashlib.sha256(fh.read()).hexdigest()))
        a = self.la.export_arguments([self.img, '-o', out, '--format', 'png'])
        self.assertTrue(self.la.export_is_current(self.img, out, a, 'png'))
        with open(src, 'a', encoding='utf-8') as fh:
            fh.write(' ')
        self.assertFalse(self.la.export_is_current(self.img, out, a, 'png'), 'a changed sources file is stale')
        os.remove(src)
        self.assertFalse(self.la.export_is_current(self.img, out, a, 'png'), 'a missing one too')
        self.export('b.png', '--format', 'png')
        self.assertTrue(self.la.export_is_current(self.img, out, a, 'png'))
        off = self.la.export_arguments([self.img, '-o', out, '--format', 'png', '--no-knowledge-cards'])
        self.assertFalse(self.la.export_is_current(self.img, out, off, 'png'), 'toggling Knowledge cards makes it stale')
        panel = self.la.export_arguments([self.img, '-o', out, '--format', 'png', '--card-panel', 'beside'])
        self.assertFalse(self.la.export_is_current(self.img, out, panel, 'png'), 'so does the Card panel setting')
        self.put([dict(self.cards[0], text='97.0 km')] + self.cards[1:])
        self.assertFalse(self.la.export_is_current(self.img, out, a, 'png'), 'and a changed card')
        self.export('b.png', '--format', 'png', '--no-knowledge-cards')
        self.assertFalse(os.path.exists(src), 'an export without cards removes the earlier list')
        with open(out + '.export.json', encoding='utf-8') as fh:
            self.assertIsNone(json.load(fh)['sources'])

    def test_metadata_carries_the_cards_and_their_addresses(self):
        from atlas_meta import read_xmp
        out, _ = self.export('c.jpg')
        xmp = read_xmp(out)
        self.assertIn('<lunaratlas:factCards><rdf:Seq>', xmp)
        self.assertIn('https://planetarynames.wr.usgs.gov/Feature/1296', xmp)
        self.assertIn('Copernicus · Geology', xmp)
        self.assertIn('(no longer current)', xmp)
        self.assertNotIn('Copernicus · Name', xmp, 'a card left out is not described as in the picture')

    def test_sixteen_bit_tiff_keeps_its_depth_and_png_too(self):
        for name, fmt in (('d.tif', 'tiff'), ('d.png', 'png')):
            out, _ = self.export(name, '--format', fmt)
            px = cv2.imread(out, cv2.IMREAD_UNCHANGED)
            self.assertEqual(px.dtype, np.uint16, fmt)
            self.assertEqual(px.shape[0], self.plan('--format', fmt)['height'])

    def test_crops_scales_and_panels_agree_with_the_plan_and_the_limit(self):
        views = {'landscape': '0,0,1100,700', 'square': '100,0,900,900', 'portrait': '200,0,500,1000'}
        for vname, region in views.items():
            for mode in ('auto', 'below', 'beside'):
                for scale in ((), ('--max-size', '700')):
                    with self.subTest(view=vname, panel=mode, scale=scale):
                        args = ('--format', 'jpg', '--region', region, '--card-panel', mode, *scale)
                        out, _ = self.export(f'{vname}_{mode}_{len(scale)}.jpg', *args)
                        h, w = cv2.imread(out).shape[:2]
                        P = self.plan(*args)
                        self.assertEqual((w, h), (P['width'], P['height']))
                        if scale:
                            self.assertLessEqual(max(w, h), 700)
                        if mode == 'auto' and not scale:
                            self.assertEqual(P['side'], 'below' if vname == 'landscape' else 'beside')

    def test_a_card_off_the_crop_is_left_out_and_north_up_turns_it(self):
        P = self.plan('--format', 'jpg', '--region', '0,0,600,600')
        self.assertEqual({x['id'] for x in P['left_out']}, {'kc-photo000001', 'kc-offcrop0001'})
        self.assertEqual(P['cards'], dict(photo=0, next=2))
        import lunaratlas as la
        from atlas_geo import load_geo, north_up_turn
        a = la.export_arguments([self.img, '--north-up', '--format', 'png'])
        geo, side = load_geo(self.img)
        geo2, turn, W, H = north_up_turn(geo, side['width'], side['height'])
        edits = S.sidecar(self.img)['edits']
        fonts = la.export_fonts(a, edits)
        cards = la.plan_cards(a, 'png', edits, fonts, (0, 0, W, H), turn)
        (c, L, X, Y, ptr), = [p for p in cards['photo'] if p[0]['id'] == 'kc-photo000001']
        M, b = turn
        want = M @ [640.0 + L['W'] / 2, 330.0 + L['H'] / 2] + b
        self.assertTrue(np.allclose([X + L['W'] / 2, Y + L['H'] / 2], want), 'the card’s centre turns, the card stays upright')
        self.assertTrue(np.allclose(ptr, M @ [560.0, 490.0] + b), 'and its pointer turns with the picture')
        out, log = self.export('n.png', '--north-up', '--format', 'png')
        self.assertEqual(cv2.imread(out).shape[1], W)

    def test_svg_and_overlays_have_no_cards_and_say_so(self):
        for name, args in (('e.svg', ('--format', 'svg')), ('e_overlay.png', ('--format', 'png', '--overlay'))):
            out, log = self.export(name, *args)
            self.assertIn('4 fact cards not drawn: SVG and transparent exports do not have them in this version', log)
            self.assertFalse(os.path.exists(self.la.sources_path(out)))
        self.assertEqual(cv2.imread(os.path.join(self.tmp, 'e_overlay.png'), cv2.IMREAD_UNCHANGED).shape[:2], (1000, 1100),
                         'no panel either')

    def test_an_output_too_large_is_refused_before_it_is_made(self):
        with mock.patch.object(self.la, 'MAX_OUTPUT_PIXELS', 1000 * 1000):
            code, log = S.run_main('export', self.img, '-o', os.path.join(self.tmp, 'f.jpg'))
        self.assertIn('more than this computer is allowed to make', str(code))
        with mock.patch.object(self.la, 'MAX_OUTPUT_PIXELS', 1000 * 1000), self.assertRaises(SystemExit) as e:
            self.plan('--format', 'jpg')
        self.assertIn('more than this computer is allowed to make', str(e.exception.code),
                      'the dialog’s plan says so too, rather than show a size the export refuses')

    def test_each_format_keeps_its_own_sources_file(self):
        tif, _ = self.export('g.tif', '--format', 'tiff')
        jpg, _ = self.export('g.jpg', '--format', 'jpg')
        self.assertEqual(os.path.basename(self.la.sources_path(tif)), 'g.tif_sources.json')
        self.assertNotEqual(self.la.sources_path(tif), self.la.sources_path(jpg))
        a = self.la.export_arguments([self.img, '-o', tif, '--format', 'tiff'])
        self.assertTrue(self.la.export_is_current(self.img, tif, a, 'tiff'))
        self.export('g.svg', '--format', 'svg')
        self.export('g.jpg', '--format', 'jpg', '--no-knowledge-cards')
        self.assertTrue(os.path.exists(self.la.sources_path(tif)), 'an SVG or a card-free JPEG leaves the TIFF’s list alone')
        self.assertTrue(self.la.export_is_current(self.img, tif, a, 'tiff'), 'so the TIFF is still current')

    def test_the_card_options_do_not_make_a_photo_without_cards_stale(self):
        self.put([], order=())
        out, _ = self.export('h.png', '--format', 'png')
        for extra in (('--no-knowledge-cards',), ('--card-panel', 'beside')):
            a = self.la.export_arguments([self.img, '-o', out, '--format', 'png', *extra])
            self.assertTrue(self.la.export_is_current(self.img, out, a, 'png'), extra)
        self.put(self.cards[:1], order=())          # an On photo card only: the panel setting still does not matter
        out, _ = self.export('h.png', '--format', 'png')
        a = self.la.export_arguments([self.img, '-o', out, '--format', 'png', '--card-panel', 'beside'])
        self.assertTrue(self.la.export_is_current(self.img, out, a, 'png'), 'no Next to photo card: the panel does not count')
        a = self.la.export_arguments([self.img, '-o', out, '--format', 'png', '--no-knowledge-cards'])
        self.assertFalse(self.la.export_is_current(self.img, out, a, 'png'), 'but turning the cards off does')

    def test_the_dialog_always_sends_both_card_options(self):
        import atlas_view as av
        for o, want in ((dict(), ['--knowledge-cards', '--card-panel', 'auto']),
                        (dict(knowledge_cards=False, card_panel='beside'), ['--no-knowledge-cards', '--card-panel', 'beside']),
                        (dict(format='svg'), ['--no-knowledge-cards', '--card-panel', 'auto']),
                        (dict(format='png', overlay=True, card_panel='nope'), ['--no-knowledge-cards', '--card-panel', 'auto'])):
            args, _ = av.export_command(self.img, o)
            got = [x for x in args if x in ('--knowledge-cards', '--no-knowledge-cards')]
            i = args.index('--card-panel')
            self.assertEqual(got + args[i:i + 2], want, o)
        a = self.la.export_arguments([self.img])
        opts = self.la._effective_export_options(a, 'tiff', self.img)
        self.assertEqual((opts['knowledge_cards'], opts['card_panel']), (True, 'auto'))


VIEWER = os.path.join(S.PKG, 'viewer')


def viewer_file(name):
    with open(os.path.join(VIEWER, name), encoding='utf-8') as fh:
        return fh.read()


class PanelCode(unittest.TestCase):
    """What can be checked in the viewer's source without a browser."""

    def test_the_knowledge_code_never_writes_html(self):
        js = viewer_file('viewer.js')
        part = js.split('// knowledge:begin', 1)[1].split('// knowledge:end', 1)[0]
        self.assertGreater(len(part), 5000, 'the markers enclose the knowledge code')
        for sink in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write', 'eval(', 'new Function', 'setAttribute(\'src\'',
                     'srcset', 'background'):
            self.assertNotIn(sink, part)
        self.assertIn("x.protocol === 'https:'", part, 'only https addresses become links')
        # one image source only, and it is LunarAtlas's own preview route, for a stable image ID it checks first
        self.assertEqual(part.count('.src ='), 1)
        self.assertIn('pic.src = previewPath(img.id);', part)
        self.assertIn("const previewPath = (id) => `/knowledge/preview/${id}?sid=", part)
        self.assertIn('if (typeof img.id !== \'string\' || !PREVIEW_ID.test(img.id)) return fig;', part)

    def test_the_content_security_policy_is_unchanged(self):
        import atlas_view
        self.assertEqual(atlas_view.Handler.CSP,
                         "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
                         "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; "
                         "form-action 'self'")
        html = viewer_file('index.html')
        self.assertNotRegex(html, r'<script(?![^>]*\bsrc=)', 'no inline script')
        self.assertNotIn('<img', html.split('id="kpanel"', 1)[1].split('</aside>', 1)[0])

    def test_the_names_list_date_reaches_the_page(self):
        import atlas_view
        with tempfile.TemporaryDirectory() as tmp:
            dbf = os.path.join(tmp, 'names.dbf')
            with open(dbf, 'wb') as fh:
                fh.write(b'x')
            os.utime(dbf, (1764331200, 1764331200))                     # 28 November 2025, midday UTC
            with mock.patch.object(atlas_view, 'GAZ_DBF', dbf):
                self.assertEqual(atlas_view.names_date(), '2025-11-28')
            with mock.patch.object(atlas_view, 'GAZ_DBF', os.path.join(tmp, 'absent.dbf')):
                self.assertIsNone(atlas_view.names_date())


# The features ViewerPanel's photo carries, as atlas_names.load_features gives them: the cases the acceptance checks
# name, at their Gazetteer positions. Copernicus's diameter is changed on purpose: the app's own list and the
# knowledge snapshot then disagree, as they do when USGS revises a value.
PANEL_FEATURES = [
    dict(name='Copernicus', cls='crater', type='Crater, craters', lat=9.6209, lon=-20.0786, diam=93.0,
         origin='Nicholas; Polish astronomer (1473-1543).', link='https://planetarynames.wr.usgs.gov/Feature/1296'),
    dict(name='Aldrin', cls='crater', type='Crater, craters', lat=1.4059, lon=22.0899, diam=2.801,
         origin='Edwin Eugene, Jr. ("Buzz"); American astronaut (1930-Live).', link='https://planetarynames.wr.usgs.gov/Feature/172'),
    dict(name='Abetti', cls='crater', type='Crater, craters', lat=20.1127, lon=27.8157, diam=1.599,
         origin='Antonio; Italian astronomer (1846-1928); Giorgio; Italian astronomer (1882-1982).',
         link='https://planetarynames.wr.usgs.gov/Feature/16'),
    dict(name='Mare Imbrium', cls='area', type='Mare, maria', lat=34.7244, lon=-14.9086, diam=1145.527,   # big enough to be
         origin='"Sea of Showers."', link='https://planetarynames.wr.usgs.gov/Feature/3678'),        # labelled at any zoom
    dict(name='Apollo 11', cls='landing', type='Landing site', lat=0.674, lon=23.473, diam=0.0, origin='', link=''),
]


@unittest.skipUnless(S.NODE, 'Node.js is not installed')
@unittest.skipUnless(S.find_chrome(), 'no Chrome or Chromium (set LUNARATLAS_CHROME to its executable)')
class ViewerPanel(unittest.TestCase):
    """The knowledge panel in headless Chrome, on the real page and the real routes (viewer_selftest.js groups
    'knowledge' and 'kunavailable'). Needs no reference data: the photo is a plain synthetic disk with its sidecar,
    and the gazetteer is PANEL_FEATURES, so this runs where the IAU and LOLA data are not on disk
    (test_e2e_journeys runs the same group on the full gazetteer)."""

    @classmethod
    def setUpClass(cls):
        import numpy as np
        import atlas_view as av
        from atlas_geo import load_geo
        cls.tmp = tempfile.mkdtemp(prefix='lunaratlas_kpanel_')
        d = S.DISK
        yy, xx = np.mgrid[0:d['H'], 0:d['W']]
        disk = ((xx - d['cx']) ** 2 + (yy - d['cy']) ** 2 < d['R'] ** 2) * 0.6 + 0.05
        cls.img = os.path.join(cls.tmp, 'moon.tif')
        S.locate_as(cls.img, S.write_image(cls.img, disk.astype(np.float32)))
        with mock.patch.object(av, 'load_features', lambda log, sites=True: [dict(f) for f in PANEL_FEATURES]), \
                mock.patch.object(av, 'night_side', lambda *a: None):
            geo, side = load_geo(cls.img)
            cls.session = av.Session(cls.img, geo, side, None, S.quiet)
        cls.env = mock.patch.dict(os.environ, LUNARATLAS_SELFTEST='1')
        cls.env.start()
        cls.srv = av.start_server(S.free_port(), S.quiet, session=cls.session, token='knowledge-panel-token')
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.env.stop()
        shutil.rmtree(cls.tmp, True)

    def drive(self, group):
        import html
        url = f'http://127.0.0.1:{self.srv.server_port}/selftest?group={group}&t={self.srv.token}'
        m, log = S.run_selftest(url, self.tmp, 60)
        self.assertIsNotNone(m, f'the {group} self-test wrote no result:\n{log[-2000:]}')
        lines = html.unescape(m[1]).splitlines()
        self.assertEqual([l for l in lines if not l.startswith('PASS')], [], '\n'.join(lines) + log[-800:])
        return lines

    def test_the_page_carries_ids_and_the_names_date_but_no_knowledge(self):
        rows = {r['n']: r for r in self.session.data['features']}
        self.assertEqual({n: r['k'] for n, r in rows.items()}, {'Copernicus': '1296', 'Aldrin': '172', 'Abetti': '16', 'Mare Imbrium': '3678',
                                                                'Apollo 11': ''})
        self.assertIn('names_date', self.session.data)
        self.assertFalse(any('article' in r or 'facts' in r for r in rows.values()))

    def test_the_panel(self):
        lines = self.drive('knowledge')
        self.assertGreaterEqual(len(lines), 50, '\n'.join(lines))
        for needle in ('Explore feature', 'location matches in a footprint', 'No researched entry yet', 'Knowledge snapshot has no entry',
                       'late answer', 'nothing in the data ran', 'offline', 'landing site', 'names the snapshot date'):
            self.assertTrue(any(needle in l for l in lines), f'{needle!r} not checked:\n' + '\n'.join(lines))
        self.assertTrue(any('where the app list differs' in l for l in lines), 'the diameters differ on purpose here')

    def test_mission_view_previews(self):
        reviewed = dict(GOOD_RIGHTS, basis='Test terms: NASA images may be shown with credit')
        P = K.Previews(os.path.join(self.tmp, 'previews'),
                       fetch=lambda url: png_bytes((1600, 1000)) if url == BUNDLE.curated_image('i1296-2')['image_url']
                       else (_ for _ in ()).throw(K.PreviewError('the source answered 503')))
        with mock.patch.dict(BUNDLE.curated_image('i1296-2'), preview=True, rights=reviewed, rights_status='reviewed'), \
                mock.patch.dict(BUNDLE.curated_image('i1296-3'), preview=True, rights=reviewed, rights_status='reviewed'), \
                mock.patch.object(K, '_previews', P):
            lines = self.drive('kpreview')
        self.assertGreaterEqual(len(lines), 12, '\n'.join(lines))

    @staticmethod
    def av_clean(card):
        import atlas_render as R
        return R.clean_card(card)

    def with_edits(self, edits, group):
        """Drive a self-test group with these edits in the photo's sidecar, then put the sidecar back as it was."""
        from atlas_geo import sidecar_path
        path = sidecar_path(self.img)
        with open(path, 'rb') as fh:
            before = fh.read()
        self.addCleanup(lambda: open(path, 'wb').write(before))
        put_edits(self.img, edits)
        with open(path, 'rb') as fh:
            written = fh.read()
        return self.drive(group), written

    def test_fact_cards_on_and_next_to_the_photo(self):
        lines = self.drive('cards')
        self.assertGreaterEqual(len(lines), 40, '\n'.join(lines))
        for needle in ('On photo and Next to photo', 'dragged by 50, 30', 'resized by its corner', 'undo restores the order',
                       'follows its card through undo', 'saved under lunaratlas.edits/2', 'Next to photo order'):
            self.assertTrue(any(needle in l for l in lines), f'{needle!r} not checked:\n' + '\n'.join(lines))
        self.assertEqual(S.sidecar(self.img)['edits'].get('knowledge_cards'), [], 'the group removes its cards again')

    def test_saved_cards_come_back_and_a_retired_claim_is_marked(self):
        rec = BUNDLE.feature(1296)
        hostile = '<img src=x onerror="window.__pwned=1">Copernicus is very old.'
        cards = [a_card(id='kc-changed0001', value=95.0, text='95.0 km', x=300.0, y=260.0),       # the snapshot says 96.07
                 a_card(id='kc-shown000001', ref='iau:1296:name', label='Name', text='Copernicus', value='Copernicus', x=520.0, y=420.0, w=240),
                 a_claim_card(id='kc-retired0001', ref='c1296-geo-99', text=hostile),
                 a_claim_card(id='kc-current0001', ref='c1296-ov-1', label='Overview', text=rec['article']['sections']['overview'][0]['text']),
                 dict(a_card(id='kc-damaged0001'), sources=[dict(title='x', url='javascript:alert(1)')]), dict(id='kc-damaged0002'), 'x']
        lines, written = self.with_edits(dict(schema='lunaratlas.edits/2', shapes=[], knowledge_cards=cards,
                                              knowledge_layout=dict(next_order=['kc-current0001', 'kc-retired0001'])), 'cardsload')
        for needle in ('no longer current', 'frozen text is kept', 'anchored at its saved image position', 'nothing in a card’s text runs'):
            self.assertTrue(any(needle in l for l in lines), f'{needle!r} not checked:\n' + '\n'.join(lines))
        # the only change: each card records what the check found (the export prints it); the damaged ones are gone
        saved = {c['id']: c for c in S.sidecar(self.img)['edits']['knowledge_cards']}
        self.assertEqual({i: c['checked']['current'] for i, c in saved.items()},
                         {'kc-changed0001': False, 'kc-shown000001': True, 'kc-retired0001': False, 'kc-current0001': True})
        self.assertEqual({i: c['checked']['bundle'] for i, c in saved.items()}, dict.fromkeys(saved, BUNDLE.version))
        before = {c['id']: c for c in json.loads(written)['edits']['knowledge_cards'] if isinstance(c, dict) and c.get('id') in saved}
        self.assertEqual({i: {k: v for k, v in c.items() if k != 'checked'} for i, c in saved.items()},
                         {i: self.av_clean(c) for i, c in before.items()}, 'nothing else about the cards changed')

    def test_the_card_editor_beside_the_drawing_editor_keys_and_focus(self):
        lines = self.drive('cardseditors')
        for needle in ('closes the card editor', 'the first undo puts only the card back', 'does not move the card',
                       'does not remove it', 'focus stays on the control', 'turning Fact cards off', 'server dropped is removed',
                       'asked once, not on every undo', 'Check again asks', 'left as it was found'):
            self.assertTrue(any(needle in l for l in lines), f'{needle!r} not checked:\n' + '\n'.join(lines))
        e = S.sidecar(self.img)['edits']
        self.assertEqual((e.get('knowledge_cards'), e.get('shapes')), ([], []), 'the group removes what it made')

    def test_a_pending_snapshot_is_not_replayed_over_newer_edits(self):
        lines, written = self.with_edits(dict(schema='lunaratlas.edits/3', shapes=[], knowledge_cards=[a_card()]), 'cardspending')
        self.assertTrue(any('not replayed later' in l for l in lines), '\n'.join(lines))
        from atlas_geo import sidecar_path
        self.assertEqual(open(sidecar_path(self.img), 'rb').read(), written, 'not a byte of the newer edits changed')

    def test_the_export_dialog_with_fact_cards(self):
        rec = BUNDLE.feature(1296)
        ov = rec['article']['sections']['overview'][0]
        cards = [a_card(id='kc-photo000001', x=640.0, y=330.0, w=260, pointer=dict(x=560.0, y=490.0)),
                 a_card(id='kc-offcrop0001', ref='iau:1296:name', label='Name', text='Copernicus', value='Copernicus', x=1050.0, y=10.0),
                 a_claim_card(id='kc-next0000001', text='A claim, verbatim.'),
                 a_claim_card(id='kc-next0000002', ref=ov['id'], label='Overview', text=ov['text'], sources=ov['sources'])]
        lines, _ = self.with_edits(dict(schema='lunaratlas.edits/2', shapes=[], knowledge_cards=cards,
                                        knowledge_layout=dict(next_order=['kc-next0000002', 'kc-next0000001'])), 'cardsexport')
        for needle in ('exporter’s plan', 'named before exporting', 'the turned preview shows the card', 'within 700 px',
                       'SVG: no cards', 'nothing was exported'):
            self.assertTrue(any(needle in l for l in lines), f'{needle!r} not checked:\n' + '\n'.join(lines))

    def test_edits_from_a_newer_lunaratlas_are_shown_and_never_saved_over(self):
        lines, written = self.with_edits(dict(schema='lunaratlas.edits/3', shapes=[], knowledge_cards=[a_card()],
                                              something_new=dict(kept=True)), 'cardsnewer')
        for needle in ('the server refuses one anyway', 'says it is not saved', 'Export says why'):
            self.assertTrue(any(needle in l for l in lines), f'{needle!r} not checked:\n' + '\n'.join(lines))
        from atlas_geo import sidecar_path
        self.assertEqual(open(sidecar_path(self.img), 'rb').read(), written, 'not a byte of the newer edits changed')

    def test_a_damaged_bundle_turns_only_the_panel_off(self):
        folder = copy_bundle(os.path.join(self.tmp, 'damaged'))
        os.remove(os.path.join(folder, 'lroc_nac_images.json'))
        with mock.patch.object(K, 'KNOWLEDGE_DIR', folder):
            lines = self.drive('kunavailable')
        self.assertTrue(any('lroc_nac_images.json is missing' in l for l in lines), '\n'.join(lines))
        self.assertTrue(any('edits can still be read' in l for l in lines), '\n'.join(lines))


class Packaging(unittest.TestCase):
    def test_the_packaged_app_carries_the_bundle(self):
        with open(os.path.join(S.ROOT, 'packaging', 'lunaratlas.spec'), encoding='utf-8') as fh:
            spec = fh.read()
        # the spec packs the layers the bundle file names, and the bundle file: a new layer needs no edit there
        self.assertIn("KNOWLEDGE_FILES = (*json.load(fh)['files'], 'knowledge_bundle.json')", spec)
        self.assertIn("open(os.path.join(SRC, 'knowledge', 'knowledge_bundle.json')", spec)
        with open(os.path.join(KNOWLEDGE, K.BUNDLE_FILE), encoding='utf-8') as fh:
            self.assertEqual((*json.load(fh)['files'], K.BUNDLE_FILE), LAYER_FILES)
        self.assertIn("(os.path.join(SRC, 'knowledge', f), 'knowledge') for f in KNOWLEDGE_FILES", spec)
        self.assertIn("'atlas_knowledge'", spec.split('hiddenimports=')[1].split(']')[0])
        self.assertEqual(os.path.relpath(K.KNOWLEDGE_DIR, os.path.dirname(K.__file__)), 'knowledge',
                         'the module looks where the spec puts the files')


if __name__ == '__main__':
    unittest.main()

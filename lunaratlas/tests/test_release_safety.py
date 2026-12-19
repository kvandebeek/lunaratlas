"""Regressions for handoff, edit and export failures in the 1.2.1 review."""
import json
import os
from pathlib import Path
import struct
import threading
from unittest import mock

import _support as S
import atlas_app as app
import atlas_ephem as ephem
import atlas_geo as geo
import atlas_meta as meta
import atlas_paths as paths
import atlas_view as viewer
import lunaratlas as cli
from test_knowledge import a_card, located_disk, put_edits


class FileSafety(S.TempDir):
    def test_tiff_header_limits_without_allocating_large_images(self):
        image = Path(self.tmp) / 'panel.tif'
        for width, height in ((14792, 13432), (32767, 1), (25000, 25000)):
            image.write_bytes(struct.pack('<2sHIH', b'II', 42, 8, 2) +
                              struct.pack('<HHIIHHII', 256, 4, 1, width, 257, 4, 1, height))
            if width == 14792:
                self.assertEqual(paths.image_size(image), (width, height))
            else:
                with self.assertRaises(ValueError):
                    paths.image_size(image)
        with mock.patch.object(paths.shutil, 'disk_usage', return_value=mock.Mock(free=0)):
            with self.assertRaisesRegex(ValueError, 'space'):
                paths.check_space(image, 20_000_000, output=True)

    def test_protocol_and_timestamp_belong_to_these_pixels(self):
        img = located_disk(self.tmp, 'moon.tif')
        self.assertEqual(app.receive(None, None)['protocol'], 1)
        record = dict(schema='lunarmosaic.handoff/1', file='moon.tif', sha256=geo.image_signature(img)['sha256'],
                      capture_utc='2026-09-20T21:30:00Z')
        Path(img + '.handoff.json').write_text(json.dumps(record))
        self.assertEqual(ephem.capture_time(img), ephem.parse_when(record['capture_utc']))
        st = os.stat(img)
        with open(img, 'r+b') as f:
            f.write(b'XX')
        os.utime(img, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertIsNone(ephem.handoff(img))
        self.assertIsNone(ephem.capture_time(img))
        with self.assertRaises(ValueError):
            viewer.write_edits(img, dict(title='wrong image'), threading.Lock())

    def test_concurrent_copies_and_large_edits(self):
        src, dst = (located_disk(self.tmp, name) for name in ('one.tif', 'two.tif'))
        put_edits(src, dict(shapes=[dict(kind='pin', x=500, y=500)]))
        copied, _ = cli.carry_edits(src, dst, ('drawings',))
        lock = threading.Lock()
        ok, _, rev = viewer.write_edits(dst, dict(title='first'), lock, base=0)
        self.assertTrue(ok)
        self.assertFalse(viewer.write_edits(dst, dict(title='second'), lock, base=0)[0])
        with self.assertRaisesRegex(SystemExit, 'changed'):
            cli.save_carried(dst, copied)
        with self.assertRaisesRegex(ValueError, 'Drawing limit'):
            viewer.write_edits(dst, dict(shapes=[dict(kind='pin', x=1, y=1)]*5001), lock, base=rev)
        self.assertEqual(S.sidecar(dst)['edits']['title'], 'first')

    def test_publication_rolls_back_after_partial_commit(self):
        pairs = []
        for name in ('photo', 'sources', 'manifest'):
            src, dst = (Path(self.tmp) / (name + suffix) for suffix in ('.new', '.old'))
            src.write_bytes(b'new')
            dst.write_bytes(b'old')
            pairs.append((str(src), str(dst)))
        publish = paths.publish

        def fail(src, dst):
            if 'sources.old' in dst:
                raise OSError('simulated disk full')
            publish(src, dst)

        with mock.patch.object(paths, 'publish', fail), self.assertRaises(OSError):
            paths.publish_set(pairs)
        self.assertEqual([Path(dst).read_bytes() for _, dst in pairs], [b'old'] * 3)

    def test_failed_worker_releases_launcher(self):
        launcher = app.App(self.tmp, S.quiet)
        with mock.patch.object(app, 'ExportJob', side_effect=OSError('no handles')), self.assertRaises(OSError):
            launcher.locate('moon.tif', False)
        self.assertEqual(launcher.phase, 'failed')
        self.assertFalse(launcher.busy())


@S.needs_all
class ExportSafety(S.TempDir):
    def test_same_stem_files_have_independent_outputs(self):
        for name in ('moon.tif', 'moon.jpg'):
            Path(self.tmp, name).touch()
        outputs = [viewer.export_command(os.path.join(self.tmp, name), {})[1] for name in ('moon.tif', 'moon.jpg')]
        self.assertNotEqual(*outputs)

    def test_change_during_export_does_not_publish(self):
        image, _ = S.moon_image(self.tmp)
        dest = os.path.join(self.tmp, 'result.png')
        publish = cli.write_export_manifest

        def change(*args):
            viewer.write_edits(image, dict(title='Later'), threading.Lock())
            publish(*args)

        with mock.patch.object(cli, 'write_export_manifest', change):
            code, _ = S.run_main('export', image, '-o', dest)
        self.assertIn('changed during export', str(code))
        self.assertFalse(os.path.exists(dest))

    def test_large_citations_keep_xmp_and_newer_edits_are_refused(self):
        image, _ = S.moon_image(self.tmp)
        cards = [a_card(id=f'kc-sample{i}', placement='next',
                        sources=[dict(title='Reference', url='https://example.com/' + 'a'*1900)]) for i in range(40)]
        put_edits(image, dict(knowledge_cards=cards))
        dest = os.path.join(self.tmp, 'cards.jpg')
        self.assertIsNone(S.run_main('export', image, '-o', dest)[0])
        self.assertIn('Full citations', meta.read_xmp(dest))
        self.assertEqual(len(json.loads(Path(cli.sources_path(dest)).read_text(encoding='utf-8'))['cards']), 40)
        put_edits(image, dict(schema='lunaratlas.edits/3', knowledge_cards=cards))
        self.assertIn('newer LunarAtlas', str(S.run_main('export', image, '--format', 'png')[0]))

    def test_card_moved_off_info_avoids_existing_card(self):
        image, _ = S.moon_image(self.tmp)
        card = a_card(id='kc-onblock0001', x=40., y=860., w=260, text='FIRST')
        card.pop('pointer', None)
        put_edits(image, dict(knowledge_cards=[card]))
        args = cli.export_arguments([image, '--format', 'png'])
        pos = cli.export_plan(args)['placed'][0]
        other = dict(card, id='kc-onblock0002', y=pos['y'], text='OTHER')
        put_edits(image, dict(knowledge_cards=[card, other]))
        a, b = cli.export_plan(args)['placed']
        self.assertTrue(abs(a['x'] - b['x']) >= 260 or abs(a['y'] - b['y']) >= 102)

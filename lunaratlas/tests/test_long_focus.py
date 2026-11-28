"""Close-ups at a long focus (a user reported a 4000 mm frame). The Moon is then 12 000 px or more across, so:

  - a frame with the limb in it shows only a shallow arc, and lies almost wholly beyond 0.88 of the disk's radius,
    where the full-disk path matches no terrain: atlas_closeup.limb_pose places it from the arc, checked out to
    VERIFY_RMAX (a 3000 mm limb panel with 13 % of its Moon inside 0.88 was "not found" before);
  - a small region of interest covers so little of the Moon that at 4.8 km/px not even the coarsest scale searched
    keeps the 24 px a view needs, and every view was dropped: such a frame now gets a finer coarse pass, and one too
    small for any search is refused saying so.
"""
import json
import math
import os
import unittest
from datetime import datetime, timezone
from unittest import mock

import cv2
import numpy as np

import _support as S
import atlas_closeup as ac
import atlas_geo as ag
from atlas_ephem import ephemeris

W, H = 1600, 1000
WHEN = datetime(2026, 5, 26, 20, 13, tzinfo=timezone.utc)
LONG = dict(telescope='Long scope', extender='native', magnification=1.0, focal_mm=4000.0, camera='IMX462',
            pixel_um=2.9, text='Long scope · IMX462 (4000 mm)')


def arc(R, centre, n=600, noise=0.7, seed=1):
    """Points of a circle where it crosses the W × H frame, with noise: the limb as a long focus shows it."""
    a = np.linspace(0, 2 * np.pi, 200000)
    p = np.stack([centre[0] + R * np.cos(a), centre[1] + R * np.sin(a)], 1)
    p = p[(p[:, 0] > 3) & (p[:, 0] < W - 4) & (p[:, 1] > 3) & (p[:, 1] < H - 4)]
    p = p[np.linspace(0, len(p) - 1, n).astype(int)]
    return p + np.random.default_rng(seed).normal(0, noise, p.shape)


class ShallowArc(unittest.TestCase):
    def test_with_the_radius_given_the_centre_of_a_shallow_arc_is_well_determined(self):
        R, c = 6200.0, np.array([-4800.0, 3500.0])
        pts = arc(R, c)
        span = math.degrees(np.ptp(np.arctan2(pts[:, 1] - c[1], pts[:, 0] - c[0])))
        self.assertLess(span, 20, 'a long-focus frame holds less limb than PARTIAL_SPAN asks')
        got = ag.centre_for_radius(pts, R * 1.04, c + 300)
        d = np.hypot(pts[:, 0] - got[0], pts[:, 1] - got[1]) - R * 1.04
        self.assertLess(float(np.sqrt((d ** 2).mean())), 3.0, 'the circle runs through the arc')
        got = ag.centre_for_radius(pts, R, c + 300)
        self.assertLess(float(np.hypot(*(got - c))), 5.0)


class PatchesNearTheLimb(unittest.TestCase):
    def test_a_frame_beyond_0_88_of_the_radius_gets_patches_only_when_asked(self):
        R = 6200.0
        geo = ag.Geometry(0.0, 0.0, *ag.similarity(W / 2 - 0.925 * R, H / 2, R, 0, False))   # the frame spans r 0.80-1.05
        img = np.random.default_rng(1).random((H, W)).astype(np.float32) * 100
        x, y = np.meshgrid(np.arange(W), np.arange(H))
        ok = np.hypot(*geo.to_sky(x.astype(float), y.astype(float))) < 0.995
        r = np.hypot(*geo.to_sky(*ag.usable_centres(img, ok, geo, 48, 20, 36, rmax=0.97)))
        self.assertGreater(len(r), 50)
        self.assertGreater(float(r.max()), 0.93)
        n88 = len(ag.usable_centres(img, ok, geo, 48, 20, 36)[0])
        self.assertLess(n88, len(r) / 2, 'the full-disk default keeps to r < 0.88')


class SmallFrame(S.TempDir):
    """A region of interest at 4000 mm (no Moon data needed: the search is stood in for)."""

    def locate(self, h, w):
        """(the keywords the search was called with last, the log)."""
        path = os.path.join(self.tmp, '2026-05-27-2010_5-Moon1__lapl3_ap1.tif')
        with open(os.path.join(self.tmp, ac.OPTICS_FILE), 'w') as fh:
            json.dump(LONG, fh)
        seen, lines = {}, []

        def search(gray, kms, *a, **k):
            seen.update(k)
            return [dict(km=kms[0], score=0.5, angle=0, mirror=False)], None
        with mock.patch.object(ac, 'load_gray', lambda p: (np.zeros((h, w), np.float32),)), \
             mock.patch.object(ac, 'Relief', lambda *a: None), mock.patch.object(ac, 'Reference', lambda *a: None), \
             mock.patch.object(ac, 'blind_search', search), \
             mock.patch.object(ac, 'solve_hit', lambda c, gw: FakeGeo()), \
             mock.patch.object(ac, 'verify', lambda gray, g, *a, **k: (40, FakeGeo(), 1.0)):
            ac.locate_closeup(path, lambda *a: lines.append(' '.join(map(str, a))))
        return seen, '\n'.join(lines)

    def test_a_region_of_interest_is_searched_at_a_finer_coarse_pass(self):
        self.assertEqual(self.locate(1080, 1920)[0].get('coarse_km'), 4.8, 'a whole frame as before')
        self.assertEqual(self.locate(480, 640)[0].get('coarse_km'), 4.8, 'its coarsest scale keeps it searchable')
        km = self.locate(300, 400)[0]['coarse_km']
        self.assertLess(km, 4.8)
        self.assertGreaterEqual(km, 2.4)

    def test_a_frame_too_small_to_search_at_its_scale_says_so(self):
        _, log = self.locate(120, 160)
        self.assertIn('too little to search', log)
        self.assertIn('close-up not found', log, 'the app offers its usual ways on')
        self.assertIn('trying every scale', log, 'at another scale it could still be a larger piece of the Moon')


class FakeGeo:
    km_per_px, north_angle, mirrored = 0.28, 0.0, False

    def to_latlon(self, x, y):
        return 10.0, -20.0, True


@S.slow
@unittest.skipUnless(S.HAVE_RELIEF64, 'LOLA 64 px/deg relief not in lunaratlas/data')
@S.needs_all
class LimbAtFourMetres(unittest.TestCase):
    """A synthetic 4000 mm frame (0.15″/px, the Moon 12 400 px across): LOLA relief lit by the Sun at WHEN, the sunlit
    limb crossing it, sky beyond. Little of it lies inside 0.88 of the radius."""

    def test_the_frame_is_placed_from_its_stretch_of_limb(self):
        e = ephemeris(WHEN)
        lat0, lon0, sun = e['sub_obs_lat'], e['sub_obs_lon'], (e['sub_sun_lat'], e['sub_sun_lon'])
        km = ac.arcsec_per_px(LONG) * e['distance_km'] * ac.KM_PER_ARCSEC_PER_KM
        R = ag.R_MOON / km
        sx, sy, _ = ag.latlon_to_sky(np.array(sun[0]), np.array(sun[1]), lat0, lon0)
        d = np.array([float(sx), float(sy)]) / math.hypot(float(sx), float(sy))      # towards the sunlit limb
        A, _ = ag.similarity(0, 0, R, 25, False)
        truth = ag.Geometry(lat0, lon0, A, np.array([W / 2, H / 2]) - A @ (0.97 * d))
        relief64, ref = ac.Relief(64, S.quiet), S.reference()
        img, _ = ac.render_shaded(truth, W, H, relief64, ref, sun)
        img = cv2.GaussianBlur(img, (0, 0), 1.5) / max(float(img.max()), 1e-6)
        gray = (np.clip(img + np.random.default_rng(3).normal(0, 0.004, img.shape), 0, 1) * 50000 + 800).astype(np.float32)
        x, y = np.meshgrid(np.arange(0, W, 8), np.arange(0, H, 8))
        r = np.hypot(*truth.to_sky(x.astype(float), y.astype(float)))
        self.assertLess(float((r[r < 1] < 0.88).mean()), 0.2, 'little of the Moon in it lies inside the full-disk limit')
        hit = ac.limb_pose(gray, lat0, lon0, sun, ac.Relief(16, S.quiet), relief64, ref)
        self.assertIsNotNone(hit, 'placed from the limb')
        n, geo, rms, _ = hit
        self.assertGreaterEqual(n, 30)
        for px, py in ((W / 2, H / 2), (200, 200), (W - 400, H - 200)):
            got, want = geo.to_latlon(px, py), truth.to_latlon(px, py)
            if not want[2]:
                continue
            with self.subTest(x=px, y=py):
                self.assertLess(abs(float(got[0]) - float(want[0])), 0.05)
                self.assertLess(abs(float(got[1]) - float(want[1])) * math.cos(math.radians(float(want[0]))), 0.05)


if __name__ == '__main__':
    unittest.main()

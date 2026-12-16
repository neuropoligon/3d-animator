"""Motion fitting around the wrist and ankle."""
from pathlib import Path
import sys
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wear_rim_fit as fit


# //#GPT: Generate a tubular cuff without depending on character assets.
def tube(depths, radius):
    angle = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    return np.vstack([np.column_stack((1 + radius * np.cos(angle), np.full(48, t),
                                       radius * np.sin(angle))) for t in depths])


class RimFit(unittest.TestCase):
    start = np.array([1., 0, 0])
    end = np.array([1., 1, 0])

    # //#GPT: Fit only the overlapping part, preserving the palm and opposite limb.
    def test_scale_and_locality(self):
        for glove in (True, False):
            shell = tube([.3, .8, .83, .86, 1.3], .12)
            shell = np.vstack([shell, -shell])
            under = tube([.8, .83, .86], .125)
            for size in (.15, 2.):
                d = fit.rim(shell*size, under*size, self.start*size, self.end*size, glove) / size
                self.assertGreater(d[48, 0], .005)
                self.assertLessEqual(np.linalg.norm(d, axis=1).max(), .05 if glove else .024)
                self.assertFalse(d[:48].any())
                self.assertFalse(d[192:].any())

    # //#GPT: Avoid deforming clear, disjoint or flared rims.
    def test_contact_guards(self):
        shell = tube([.78, .82, .86, .9], .12)
        for under in (tube([.8, .85, .9], .08), tube([.5, .6], .12),
                      np.vstack([tube([.8, .82], .12), tube([.9], .22)])):
            self.assertFalse(fit.rim(shell, under, self.start, self.end, False).any())

    # //#GPT: A flared boot shortens the lower rim but preserves overlap and axial order.
    def test_boot_height(self):
        shell = tube(np.linspace(.1, .94, 40), .12)
        shaft = tube(np.arange(.74, .88, .01), .10)
        wide = np.vstack([shaft, tube(np.arange(.88, 1.08, .01), .2)])
        for size in (.15, 2.):
            move = fit.boot_height(shell*size, wide*size, self.start*size, self.end*size) / size
            y = (shell + move)[::48, 1]
            self.assertTrue(np.all(np.diff(y) > 0))
            self.assertAlmostEqual(y[0], .1)
            self.assertTrue(.78 <= y[-1] < .88)
        self.assertFalse(fit.boot_height(shell, shaft, self.start, self.end).any())
        self.assertFalse(fit.boot_height(shell, wide, self.start, self.start).any())

    # //#GPT: A long cuisse stops above the knee, while an ordinary one stays unchanged.
    def test_thigh(self):
        long = tube(np.linspace(.1, 1.12, 30), .14)
        move = fit.thigh_end(long, self.start, self.end)
        self.assertAlmostEqual((long + move)[:, 1].max(), .96)
        self.assertFalse(move[:48].any())
        self.assertFalse(fit.thigh_end(long + move, self.start, self.end).any())

    # //#GPT: Keep the upper thigh and opposite side out of the knee contact zone.
    def test_knee(self):
        for zone, depths in (("knee_cuisse", [.84, .88, .92]), ("knee_greave", [.05, .09, .12]),
                             ("cuisse", [.55, .63, .68])):
            shell = tube(depths, .12)
            other = tube(depths, .124)
            move = fit.rim(np.vstack([shell, -shell]), other, self.start, self.end, False, zone)
            self.assertGreater(move[48, 0], 0)
            self.assertFalse(move[len(shell):].any())
        hip = tube([.1, .2, .3], .12)
        self.assertFalse(fit.rim(hip, hip, self.start, self.end, False, "cuisse").any())

    # //#GPT: Recess both adjoining rims only when enough knee coverage remains.
    def test_knee_stop(self):
        for lower in (True, False):
            depths = np.linspace(.035, .9, 30)
            shell = tube(depths if lower else 1-depths, .12)
            cap = tube(np.linspace(-.19, .19, 20) + (0 if lower else 1), .16)
            move = fit.knee_stop(shell, cap, self.start, self.end, lower)
            y = (shell + move)[::48, 1]
            gap = y if lower else 1-y
            self.assertTrue(.07 < gap[0] < .16)
            self.assertTrue(np.all(np.diff(gap) > 0))
            self.assertFalse(move[-48:].any())
            self.assertFalse(fit.knee_stop(shell, cap + [0, 1, 0], self.start, self.end, lower).any())

    # //#GPT: Python and Godot must agree on signed half cells for seam vertices.
    def test_rim_keys(self):
        data = np.array([[.00025, -.00025, .00005]] * 2, dtype=np.float32)
        rows = fit.pack(data, np.ones_like(data) * .001)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][:3], [3, -3, 1])

    # //#GPT: Shortening a shell restores skin only on the shortened side.
    def test_mask(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)
            source = p/"greave.mask.json"
            dest = p/"wear_greave.mask.json"
            original = b'[[1000,900,0],[1000,400,0],[-1000,900,0]]'
            source.write_bytes(original)
            dest.write_bytes(original)
            fit.trim_mask(p, p/"greave.glb", [(self.start, self.end, tube([.2, .8], .1))])
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(dest.read_bytes(), b'[[1000, 400, 0], [-1000, 900, 0]]')

    # //#GPT: Keep short gloves unchanged and leave coverage under a long cuff.
    def test_gauntlet(self):
        shell = tube(np.linspace(.1, 1, 32), .14)
        short = tube([.9, 1., 1.3], .16)
        long = tube([.73, 1., 1.3], .16)
        self.assertFalse(fit.cuff.wrist(shell, short, self.start, self.end).any())
        result = shell + fit.cuff.wrist(shell, long, self.start, self.end)
        self.assertTrue(.73 < result[:, 1].max() < .9)
        self.assertTrue(np.all(np.diff(result[::48, 1]) > 0))

    # //#GPT: The seat and clothing ease apart. The upper front stays beneath the breastplate.
    def test_waist(self):
        joints = {"hips": np.zeros(3), "leftupleg": np.array([.5, 0, 0]),
                  "rightupleg": np.array([-.5, 0, 0])}
        mail = tube([-.4, 0, .4], .45) - [1, 0, 0]
        cloth = tube([-1., 0, 1.], .44) - [1, 0, 0]
        outer = fit.cuff.waist_profile(mail, cloth, joints, False)
        inner = fit.cuff.waist_profile(mail, cloth, joints, True)
        self.assertGreater(outer["back"][32], 0)
        self.assertEqual(outer["front"][48], 0)
        self.assertLess(inner["back"][32], 0)
        self.assertEqual(inner["back"][0], 0)
        self.assertIsNone(fit.cuff.waist_profile(mail, cloth + [0, 3, 0], joints, True))

    # //#GPT: Explicit bakes, reversed layers and ambiguous selections take precedence.
    def test_manual(self):
        with TemporaryDirectory() as tmp, patch.object(fit, "geometry") as read:
            p = Path(tmp)
            items = [p/"glove.glb", p/"bracer.glb", p/"bracer_alt.glb"]
            names = [x.stem for x in items]
            fit.prepare(p, items, names)
            fit.prepare(p, items, names[:1])
            (p/"bracer.fit.json").write_bytes(b'{"layer":5}')
            fit.prepare(p, items, names[:2])
            (p/"bracer.fit.json").unlink()
            manual = p/"wear_glove.clearance.json"
            manual.write_bytes(b"manual")
            fit.prepare(p, items, names[:2])
            self.assertEqual(manual.read_bytes(), b"manual")
            read.assert_not_called()

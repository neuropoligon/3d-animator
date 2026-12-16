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

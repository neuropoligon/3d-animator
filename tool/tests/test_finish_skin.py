"""Lightweight regression tests for bind-space projection and rig repacking."""

from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
import numpy as np

ROOT = Path(__file__).resolve().parents[1] / "armor_finish"
sys.path[:0] = [str(ROOT), str(ROOT / "_deps")]
import skin


class SkinTest(unittest.TestCase):
    # //#GPT: coincident parts and duplicated UV corners must not leak joint IDs.
    def test_paired(self):
        v = np.eye(3)
        f = np.array([[0, 1, 2]])
        data = [
            np.array([[1, 0, 0, 0], [1, 0, 0, 0], [2, 0, 0, 0]]),
            np.array([[3, 0, 0, 0], [3, 0, 0, 0], [4, 0, 0, 0]]),
            np.tile([1.0, 0, 0, 0], (3, 1)),
        ]
        src = SimpleNamespace(
            g=dict(nodes=[dict(mesh=i, skin=0) for i in range(2)], skins=[dict(joints=list(range(5)))]),
            arr=data.__getitem__,
            parts=[(dict(JOINTS_0=i, WEIGHTS_0=2), v, f, None) for i in range(2)],
        )
        for i in range(2):
            j, w = skin.transfer(src, i, np.array([v[2], v.mean(0), v.mean(0)]))
            np.testing.assert_array_equal(j[1, :2], [1 + 2 * i, 2 + 2 * i])
            np.testing.assert_allclose(w[1], [2 / 3, 1 / 3, 0, 0])
            np.testing.assert_allclose(w[1], w[2])
            np.testing.assert_allclose(w.sum(1), 1)
            self.assertEqual(j[0, 0], 2 + i * 2)

    # //#GPT: shared sampler accessors and inverse bind matrices survive new geometry offsets.
    def test_animation(self):
        data = bytes(range(72))
        src = SimpleNamespace(
            data=data,
            g=dict(
                accessors=[dict(bufferView=i) for i in range(2)],
                bufferViews=[dict(byteLength=64), dict(byteOffset=64, byteLength=8)],
            ),
        )
        sampler = dict(input=1, output=1)
        doc = dict(skins=[dict(inverseBindMatrices=0)], animations=[dict(samplers=[sampler])])
        attrs = [{}, {}]
        views = []

        def view(chunk):
            views.append(chunk)
            return len(views) - 1

        skin.rebind(doc, src, attrs, view)
        self.assertEqual(doc["skins"][0]["inverseBindMatrices"], 2)
        self.assertEqual(sampler, dict(input=3, output=3))
        self.assertEqual(views, [data[:64], data[64:]])


if __name__ == "__main__":
    unittest.main()

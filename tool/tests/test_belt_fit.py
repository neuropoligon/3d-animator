"""Check the radial fit independently of any specific character."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wear_belt_fit as belt


def band(r, height):
    a = np.arange(72) * np.pi/36
    v = np.concatenate([np.column_stack([r*np.cos(a), np.full(72, y), r*np.sin(a)])
                        for y in [-height, 0, height]])
    return {"V": v, "J": np.zeros((len(v), 4), dtype=int),
            "W": np.tile([1., 0, 0, 0], (len(v), 1)), "names": ["spine","hips","neck","chest"]}


class BeltFit(unittest.TestCase):
    # //#GPT: test the same contact on two character scales and check the inherited skin binding.
    def test_scale_and_weights(self):
        for size in (1, 100):
            mail = band(size, .1*size)
            mail["J"][:, 0] = 1
            strap = band(size*1.25, .1*size)
            n = belt.conform(strap, np.arange(len(strap["V"])), mail, [], [])
            self.assertEqual(n, len(strap["V"]))
            radius = np.linalg.norm(strap["V"][:, [0,2]], axis=1)/size
            self.assertGreaterEqual(radius.min(), 1)
            self.assertLess(radius.max(), 1.2)
            np.testing.assert_allclose(strap["W"].sum(1), 1)
            self.assertEqual(strap["J"][0,0], 1)

    def test_vertical_unchanged(self):
        strap = band(1, 2)
        original = strap["V"].copy()
        self.assertEqual(belt.conform(strap, np.arange(len(original)), band(.8,.1), [], []), 0)
        np.testing.assert_array_equal(strap["V"], original)


if __name__ == "__main__":
    unittest.main()

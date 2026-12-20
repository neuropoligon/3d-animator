import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from trouser_mask import interior_band


class TrouserMaskTest(unittest.TestCase):
    # //#GPT: The shortest covered interval must work on both legs.
    def setUp(self):
        self.rims = [list(range(i, i + 12)) for i in (0, 12, 24)]
        heights = [.6] * 11 + [.57] + [.09] * 12 + [.1] * 11 + [.12]
        self.points = [(0., 0., h) for h in heights]

    def test_sloping_rims(self):
        low, high = interior_band(self.points, self.rims, 1.)
        self.assertAlmostEqual(low, .133)
        self.assertAlmostEqual(high, .552)
        scaled = [(x, y, z * 2) for x, y, z in self.points]
        self.assertEqual(interior_band(scaled, self.rims, 2.), (low * 2, high * 2))

    def test_missing_and_invalid_rims_keep_original_mask(self):
        for bad in (None, [], self.rims[:2], self.rims[:2] + [[-1]*12],
                    self.rims[:2] + [[len(self.points)]*12]):
            self.assertIsNone(interior_band(self.points, bad, 1.))
        self.points[0] = (0., 0., float('nan'))
        self.assertIsNone(interior_band(self.points, self.rims, 1.))

    def test_no_room_for_safe_inset(self):
        self.points[0] = (0., 0., .14)
        self.assertIsNone(interior_band(self.points, self.rims, 1.))

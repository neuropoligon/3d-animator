import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wear_hem_audit import CaptureError, lower_band


class MailHem(unittest.TestCase):
    # //#GPT: The front is higher than the entire band depth. A global Y cut misses it.
    def setUp(self):
        n = 128
        a = np.arange(n)*2*np.pi/n
        self.bind = np.vstack([np.column_stack((.13*np.sin(a), .45+.02*np.cos(a)+dy,
                                               .09*np.cos(a))) for dy in (0, .01, .08)])
        i = np.arange(n)
        row = np.column_stack((i, (i+1) % n, i+n))
        self.faces = np.vstack((row, row+n))

    def test_curved_band(self):
        np.testing.assert_array_equal(lower_band(self.bind, self.faces), self.faces[:128])

    def test_missing_data_is_not_a_clean_pose(self):
        with self.assertRaises(CaptureError):
            lower_band(None, self.faces)
        with self.assertRaises(CaptureError):
            lower_band(self.bind, self.faces[:30])
        with self.assertRaises(CaptureError):
            lower_band(self.bind, self.faces, height=0)

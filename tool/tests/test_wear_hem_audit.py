import json
import sys
from unittest.mock import patch
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wear_hem_audit import CaptureError, audit, lower_band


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

    # //#GPT: The upper rows must reach the triangle check even outside the edge strip.
    def test_full_scan_keeps_upper_rows(self):
        frame = {"clip": "step", "frame": 1}
        scan = json.dumps({"palette": {}, "frames": [frame]*3}).encode()
        with patch.object(Path, "read_bytes", return_value=scan), \
                patch("wear_hem_audit.Posed") as load, patch("wear_hem_audit.measure") as measure:
            posed = load.return_value
            posed.views = [0, 1, 2]
            posed.bind = self.bind
            for full, count in [(False, 128), (True, 256)]:
                posed.pieces = {"mail": self.faces, "pants": self.faces}
                measure.return_value = iter([{"segments": 0}])
                rows = list(audit(Path("."), "mail", "pants", full=full))
                self.assertEqual(len(rows), 1)
                self.assertEqual(len(posed.pieces["mail"]), count)

    def test_missing_data_is_not_a_clean_pose(self):
        with self.assertRaises(CaptureError):
            lower_band(None, self.faces)
        with self.assertRaises(CaptureError):
            lower_band(self.bind, self.faces[:30])
        with self.assertRaises(CaptureError):
            lower_band(self.bind, self.faces, height=0)

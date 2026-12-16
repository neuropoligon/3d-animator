"""Only detached rigid sides can receive independent pose transforms."""
from pathlib import Path
import tempfile
import sys
import unittest
from unittest.mock import patch
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import wear_thigh_fit as fit


class ThighFitTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.project=root/"preview"
        self.project.mkdir()
        self.items=[root/"cuisse.glb",root/"brayette.glb"]
        for p in self.items:
            p.write_bytes(b"source")
        self.target=self.project/"wear_cuisse.glb"
        self.target.write_bytes(b"source")
        self.track=self.project/"thigh_fit.json"
        self.track.write_bytes(b"stale")

    def test_skip(self):
        with patch("wear_shoulders.separate") as split:
            fit.prepare(self.project,self.items,["cuisse"])
            self.assertFalse(self.track.exists())
            self.items[0].with_suffix(".clearance.json").touch()
            fit.prepare(self.project,self.items,["cuisse","brayette"])
            split.assert_not_called()

    def test_failure_restores_whole_mesh(self):
        def split(path,*,thighs):
            self.assertTrue(thighs)
            path.write_bytes(b"split")
            return True
        bones=dict(hips=np.zeros(3),leftupleg=np.ones(3),rightupleg=-np.ones(3))
        with patch("wear_rim_fit.geometry",return_value=(np.zeros((20,3)),bones)), \
             patch("wear_shoulders.separate",side_effect=split) as attempt, \
             patch("anim_fix._node",return_value="node"), \
             patch("subprocess.run",side_effect=OSError("test")):
            fit.prepare(self.project,self.items,["cuisse","brayette"])
            attempt.assert_called_once()
        self.assertEqual(self.target.read_bytes(),b"source")
        self.assertFalse(self.track.exists())

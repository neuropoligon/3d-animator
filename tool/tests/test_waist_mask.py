"""Coverage must be continuous and conditional on a compatible outer layer."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import wear_waist_mask as waist


class WaistMaskTest(unittest.TestCase):
    def setUp(self):
        self.bones = dict(hips=np.zeros(3),leftupleg=np.array([.5,0,0]),rightupleg=np.array([-.5,0,0]))
        angles = (np.arange(24)+.5)*np.pi/12
        self.shell = np.array([[.6*np.sin(a),y,.6*np.cos(a)]
                               for a in angles for y in np.linspace(-.45,.45,48)])
        self.cloth = np.array([[0,0,-.55],[0,0,.55],[0,.32,-.5],[0,-.35,-.5],[1.,0,0]])

    # //#GPT: Preserve the front opening, legs, upper torso and distant surfaces.
    def test_scaled(self):
        for size in [.25,1.,2.]:
            bones = {k:v*size for k,v in self.bones.items()}
            rows = waist.covered_band(self.cloth*size,self.shell*size,bones)
            self.assertEqual(rows,[[0,0,round(-550*size)]])

    def test_missing_coverage(self):
        for shell in [self.shell[48:],self.shell[self.shell[:,1]<.3],
                      self.shell[abs(self.shell[:,1])>.13]]:
            self.assertEqual(waist.covered_band(self.cloth,shell,self.bones),[])

    def test_pair_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            path=root/"under.json"
            original={"pants":{"boots":[[1,2,3]]}}
            path.write_bytes(json.dumps(original).encode())
            pants,mail=root/"pants.glb",root/"mail.glb"
            layers=[(pants,1),(mail,2)]
            def geometry(p):
                return (self.shell if p==mail else self.cloth),self.bones
            with patch("wear_files.fitted_kind",side_effect=lambda p:"brayette" if p==mail else "trousers"), \
                 patch("wear_rim_fit.geometry",side_effect=geometry):
                waist.append_masks([(pants,3),(mail,2)],root)
                self.assertEqual(json.loads(path.read_bytes()),original)
                waist.append_masks(layers,root)
                expected={"pants":{"boots":[[1,2,3]],"mail":[[0,0,-550]]}}
                self.assertEqual(json.loads(path.read_bytes()),expected)
                pants.with_suffix(".clearance.json").touch()
                waist.append_masks(layers,root)
                self.assertEqual(json.loads(path.read_bytes()),expected)

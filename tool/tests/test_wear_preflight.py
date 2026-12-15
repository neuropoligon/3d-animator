"""Tiny skinned pair, independent of the model library."""
import sys
import tempfile
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import glb_edit as ge
from wear_preflight import inspect_piece
from wear_shoulders import separate


# //#GPT: Preserve the original material, weights and parent on independent sides.
def fixture(path, connected=False, weight=1.0):
    vertices = np.array([[1,0,0],[1,1,0],[2,1,0],[-1,0,0],[-1,1,0],[-2,1,0]],np.float32)
    faces = np.array([0,1,2,3,4,5],np.uint16)
    if connected:
        faces[1]=4
    views = [vertices.tobytes(),bytes(24),np.tile(np.array([weight,0,0,0],np.float32),6).tobytes(),faces.tobytes()]
    doc = dict(asset={"version":"2.0"},buffers=[{}],scenes=[dict(nodes=[0])],
               nodes=[dict(name="Spine",children=[1]),dict(name="Pair",mesh=0,skin=0)],
               skins=[dict(joints=[0])],bufferViews=[dict(buffer=0) for _ in views],
               accessors=[dict(bufferView=i,componentType=t,type=k,count=6)
                          for i,(t,k) in enumerate([(5126,"VEC3"),(5121,"VEC4"),(5126,"VEC4"),(5123,"SCALAR")])],
               meshes=[dict(primitives=[dict(attributes=dict(POSITION=0,JOINTS_0=1,WEIGHTS_0=2),indices=3)])])
    ge.TT.write_glb(path,doc,views)


class Checks(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"pair.glb"

    def test_split(self):
        fixture(self.path)
        self.assertTrue(separate(self.path))
        doc,_,parts=ge.load(self.path)
        self.assertEqual(doc["nodes"][0]["children"],[1,2])
        self.assertEqual(len(parts),2)
        for side,part in zip((1,-1),parts):
            self.assertTrue((part["V"][:,0]*side>0).all())
            self.assertEqual(len(part["F"]),1)
        self.assertFalse(separate(self.path))
        self.assertEqual(inspect_piece(self.path,{"Spine"},"pauldron"),[])

    def test_keep_bridge(self):
        fixture(self.path,connected=True)
        raw=self.path.read_bytes()
        self.assertFalse(separate(self.path))
        self.assertEqual(raw,self.path.read_bytes())
        self.assertEqual(inspect_piece(self.path,{"Spine"},"pauldron"),["joined"])

    def test_bad_weights_and_missing_bone(self):
        fixture(self.path,weight=.2)
        self.assertEqual(inspect_piece(self.path,{"Other"},"pauldron"),["bones","weights"])

    def test_truncated(self):
        self.path.write_bytes(b"glTF")
        self.assertEqual(inspect_piece(self.path,set(),"pauldron"),["unreadable"])

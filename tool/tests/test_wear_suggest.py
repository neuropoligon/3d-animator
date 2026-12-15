"""Check material inference without touching any wardrobe data."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import wear_suggest as s
import wear_zones as z


class Suggestions(unittest.TestCase):
    def setUp(self):
        self.doc={"materials":[{"pbrMetallicRoughness":{}}]}
        self.q={"p":{"material":0,"attributes":{}}, "V":np.zeros((20,3))}
        self.texture=np.array([[.7,.67,.65]]*10+[[.35,.2,.1]]*10)

    def test_colour_requires_contrast(self):
        with patch.object(s,"sample",side_effect=[None,self.texture]):
            scores=s.evidence(self.doc,[],self.q,{})
            self.assertTrue(np.all(scores[:10]>0))
            self.assertTrue(np.all(scores[10:]<0))
        with patch.object(s,"sample",side_effect=[None,self.texture[:10]]):
            self.assertIsNone(s.evidence(self.doc,[],self.q,{}))

    def test_pbr_precedes_colour(self):
        with patch.object(s,"sample",return_value=np.array([[0,.3,.95],[0,.8,.05]])):
            scores=s.evidence(self.doc,[],self.q,{})
            self.assertGreater(scores[0],0)
            self.assertLess(scores[1],0)

    def test_metallic_mail_keeps_its_skin(self):
        for slot in ("mail","detail","quilt"):
            self.doc["materials"][0]["name"]="cuirass_plate_mail_"+slot
            with patch.object(s,"sample",return_value=np.array([[0,.1,1.]])):
                self.assertIsNone(s.evidence(self.doc,[],self.q,{}))

    def test_unavailable_uv(self):
        self.assertIsNone(s.evidence(self.doc,[],self.q,{}))

    def test_joint_transition(self):
        q=self.q
        q["V"]=np.array([[i,j,0] for i in range(10) for j in range(2)],float)
        q["F"]=np.array([[i,i+1,i+2] for i in range(18)])
        q["J"]=np.array([[i//10,0,0,0] for i in range(20)])
        q["W"]=np.tile([1,0,0,0],(20,1))
        labels=s.propose(q,np.ones(20),"footwear")
        self.assertEqual(labels[0],z.METAL)
        self.assertEqual(labels[9:11],[0,0])

    def test_request_never_writes(self):
        import tempfile
        with tempfile.TemporaryDirectory() as work:
            item=Path(work)/"pauldron_test.glb"
            self.doc["meshes"]=[{"primitives":[self.q["p"]]}]
            self.q["F"]=np.array([[0,1,2]])
            with patch.object(z.wf,"pieces",return_value=[item]), patch.object(z.ge,"load",return_value=(self.doc,[],[self.q])):
                args=dict(item=item.stem,rigged=str(Path(work)/"hero.glb"))
                data=z.action(dict(args,action="zones_load"))
                result=z.action(dict(args,action="zones_suggest",mesh=data["mesh"],revision=data["revision"]))
                self.assertEqual(result,{"labels":{}})
                self.assertFalse(item.with_suffix(".zones.json").exists())


if __name__=="__main__":
    unittest.main()

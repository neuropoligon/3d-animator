import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import wear_overlaps as overlaps
import wear_joint_limits as limits
from wear_gap_probe import radii


class OverlapTests(unittest.TestCase):
    def setUp(self):
        self.images=[np.full((32,32,3),[0,120,24],np.uint8) for _ in range(3)]
        self.points=np.array([[0.,0.,-1.6]])
        self.cams=np.repeat(np.eye(3,4)[None],3,0)

    def test_entire_segment_covered(self):
        def covered():
            return overlaps.covered(self.points,self.cams,self.images,(3,4))
        self.assertTrue(covered())
        self.images[2][16,17]=[0,128,24]
        self.assertFalse(covered())
        self.images[2][16,17]=0
        self.assertFalse(covered())
        for image in self.images:
            image[:]=[0,120,40]
        self.assertFalse(covered())  # third-party occluder alone
        self.assertFalse(overlaps.covered(self.points,self.cams[:2],self.images,(3,4)))

    def test_one_camera_vetoes_joint(self):
        frames=[dict(clip="Move",frame=2,yaw=n) for n in (0,55,180)]
        posed=SimpleNamespace(path=Path("."),pieces={"a":1,"b":1},views=self.cams,item_ids={"a":3,"b":4})
        def run(checks):
            def measure(obj,i,pairs,observe):
                observe("a","b",self.points,self.points)
                yield dict(outer="a",inner="b",segments=1,length=.5)
            with patch.object(overlaps,"measure",measure):
                return overlaps.classify(posed,frames,{"a":"glove","b":"bracer"},checks,lambda _:self.images[0])[0]
        self.assertEqual(run([])["counts"],{"covered":1})
        for segments,expected in [(None,"review"),(0,"review"),(1,"crossing")]:
            hit=dict(outer="b",inner="a",index=2,trianglePairs=segments)
            self.assertEqual(run([hit])["counts"],{expected:1})

    def test_pressure_is_not_a_proof_of_impossibility(self):
        rows=[dict(status="review",segments=3,clip=str(i)) for i in range(5)]
        self.assertTrue(overlaps.summary(("a","b"),rows)["persistent"])
        rows[0]["status"]=rows[1]["status"]="covered"
        self.assertFalse(overlaps.summary(("a","b"),rows)["persistent"])

    def test_radial_probe_distinguishes_both_walls(self):
        faces=[]
        for x in (2.,3.):
            a,b,c,d=[[x,y,z] for y,z in ((-1,-1),(1,-1),(1,1),(-1,1))]
            faces.extend([[a,b,c],[c,d,a]])
        args=(np.asarray(faces),np.zeros(3),np.array([0.,0.,1.]),0.)
        inner=radii(*args)
        outer=radii(*args,True)
        self.assertAlmostEqual(np.nanmin(inner),2.)
        self.assertAlmostEqual(outer[np.nanargmin(inner)],3.)
        self.assertTrue(np.isnan(inner).any())

    def test_cuff_variant_preserves_elbow(self):
        v=np.array([[1.,0,0],[2.,0,0],[-1.,0,0],[-2.,0,0]])
        j=dict(zip(["leftforearm","lefthand","rightforearm","righthand"],v))
        out=limits.perturb(v,j,"bracer",.1)
        np.testing.assert_allclose(out[:,0],[1,1.9,-1,-1.9])
        np.testing.assert_allclose(v[:,0],[1,2,-1,-2])

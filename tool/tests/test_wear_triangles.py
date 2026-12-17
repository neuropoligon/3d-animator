import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import wear_triangles as tri


class TriangleContacts(unittest.TestCase):
    def setUp(self):
        self.a = np.array([[[0.,0,0],[1,0,0],[0,1,0]]])
        self.b = np.array([[[.2,.2,1],[.2,.2,-1],[.6,.2,0]]])

    def test_crossing_is_symmetric(self):
        for a,b in [(self.a,self.b),(self.b,self.a),(self.a[:,::-1],self.b)]:
            indices, p, q = tri.crossings(a,b)
            self.assertEqual(indices.tolist(),[0])
            np.testing.assert_allclose(np.linalg.norm(p-q),.4)
            np.testing.assert_allclose((p+q)*.5,[[.4,.2,0]])

    def test_contacts_and_coplanar_faces(self):
        for other in (self.a,self.b+[0,0,1],self.b+[.65,.65,0],self.b*0):
            self.assertEqual(len(tri.crossings(self.a,other)[0]),0)

    def test_bounds_match_exhaustive_search(self):
        rng = np.random.default_rng(42)
        for n,m in [(17,55),(1,8),(3,3),(121,2)]:
            a = rng.normal(size=(n,3,3))
            b = rng.normal(size=(m,3,3))
            i,j = tri.pairs(tri.bounds(a),tri.bounds(b))
            rows,cols = np.where(((a.max(1)[:,None]>=b.min(1)) &
                                  (b.max(1)>=a.min(1)[:,None])).all(2))
            self.assertEqual(sorted(zip(i,j)),list(zip(rows,cols)))

    def test_camera_and_hidden_crossing(self):
        obj = tri.Posed.__new__(tri.Posed)
        obj.item_ids = {"second":3}
        obj.views = np.eye(3,4)[None]
        obj.pieces = {"first":np.array([[0,1,2]]), "second":np.array([[3,4,5]])}
        points = np.vstack((self.a[0],self.b[0]))*.1 + [-.04,-.02,-1.6]
        obj.vertices = lambda _:points
        hit = dict(outer="first",inner="second",box=[49,49,2,2])
        depth = np.full((100,100,3),[0,128,24],np.uint8)
        self.assertEqual(obj.inspect(0,hit,100,depth)["segments"],1)
        depth[:,:,1] = 100
        self.assertEqual(obj.inspect(0,hit,100,depth)["segments"],0)
        self.assertEqual(next(tri.measure(obj,0,[("first","second")]))["segments"],1)

import sys
import unittest
import json
from tempfile import TemporaryDirectory
from unittest.mock import patch
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import wear_cloth as cloth


class ClothTests(unittest.TestCase):
    def test_joint_reserve(self):
        points=np.array([[.1,.2,0],[.1,.5,0],[.1,.95,0],[-.1,.6,0]])
        shell=np.array([[.1,y,0] for y in np.linspace(.1,.9,50)])
        bones=dict(leftleg=np.array([.1,0.,0.]),leftfoot=np.array([.1,1.,0.]))
        guard=cloth.span(points,shell,bones,("leg","foot"))
        self.assertEqual((guard>.26).tolist(),[False,True,False,False])

    def test_reuse_and_invalidation(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            kinds=root/"kinds.json"
            kinds.write_bytes(json.dumps(dict(shirt="undercloth",shell="cuirass")).encode())
            dest=root/"wear_shirt.cloth.json"
            with patch.object(cloth.ge,"load",return_value=(None,None,[{"V":[0]}])), \
                 patch.object(cloth,"garment",return_value={"covers":{"shell":[1]}}) as build:
                cloth.prepare(root)
                cloth.prepare(root)
                self.assertEqual(build.call_count,1)
                (root/"wear_shell.mask.json").write_bytes(b"[]")
                cloth.prepare(root)
                self.assertEqual(build.call_count,2)
                kinds.write_bytes(b"{}")
                cloth.prepare(root)
                self.assertFalse(dest.exists())

    def test_pressure_alone_does_not_authorize_cut(self):
        coords=np.array([[x*.004,y*.004,0.] for y in range(7) for x in range(7)])
        faces=np.array([tri for i in range(42) if i%7<6 for tri in
                        ([i,i+1,i+7],[i+1,i+8,i+7])])
        body=dict(V=coords,F=faces,names=["Spine"],J=np.zeros((49,4),int),W=np.tile([1.,0,0,0],(49,1)))
        # A remote point gives the sample a unit character height without changing faces.
        body["V"]=np.vstack([coords,[0.,1.,0.]])
        mesh=dict(V=coords,F=faces,p=dict(material=0))
        plate=dict(mesh,V=coords+[0,0,.005])
        doc=dict(materials=[dict(name="armor_plate")])
        with TemporaryDirectory() as tmp:
            src=Path(tmp)/"shirt.glb"
            dst=Path(tmp)/"plate.glb"
            def load(path):return doc,[],[mesh if path==src else plate]
            with patch.object(cloth.ge,"load",side_effect=load),patch("wear_rim_fit.geometry",return_value=(None,{})), \
                 patch.object(cloth,"covered",return_value=(np.ones(49,bool),np.ones(49,bool))):
                for extra in [[0,0,-1],[]]:
                    mask=[p+extra for p in (coords*1000).astype(int).tolist()]
                    dst.with_suffix(".mask.json").write_bytes(json.dumps(mask).encode())
                    data=cloth.garment(src,body,{"armor":dst},{"armor":"cuirass"})
                    self.assertEqual(sum(r[4] for r in data["covers"]["armor"]),0 if extra else 49)

    def test_triangle_transfer(self):
        body=dict(V=np.eye(3),F=np.array([[0,1,2]]),J=np.repeat(np.arange(3)[:,None],4,axis=1),
                  W=np.tile([1.,0,0,0],(3,1)))
        p,n,j,w,_=cloth.project(body,np.array([[.25,.35,.55]]))
        np.testing.assert_allclose(p,[[.2,.3,.5]])
        ids,weights=cloth.weights(j[0],w[0])
        self.assertEqual(ids,[2,1,0])
        np.testing.assert_allclose(weights,[.5,.3,.2])

    def test_plate_direction_and_margin(self):
        plate=dict(V=np.array([[-1,-1,.01],[1,-1,.01],[1,1,.01],[-1,1,.01]]),
                   F=np.array([[0,1,2],[0,2,3]]))
        points=np.array([[0.,0,0],[.998,0,0],[0,0,.03]])
        cover,core=cloth.covered(plate,points,np.tile([0.,0,1],(3,1)),1)
        self.assertEqual(cover.tolist(),[True,True,False])
        self.assertEqual(core.tolist(),[True,False,False])

    def test_two_rings_at_exposed_boundary(self):
        faces=np.array([[i,i+1,i+2] for i in range(6)])
        active=np.arange(8)>0
        fade,hidden=cloth.zones(active,active,faces)
        self.assertEqual(hidden.tolist(),[False]*5+[True]*3)
        self.assertLess(fade[1],fade[3])
        self.assertLess(fade[3],fade[5])

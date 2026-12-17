import json
from pathlib import Path
import sys
import tempfile
import unittest

import cv2
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import wear_layer_scan as scan

LAYERS = {3:dict(item="mail",layer=4),4:dict(item="belt",layer=5)}


class LayerScan(unittest.TestCase):
    # //#GPT: A visible lower panel must sit entirely between two distinct walls.
    def test_recessed_panel(self):
        component = np.zeros((7, 7), bool)
        component[1:-1, 1:-1] = True
        front = np.full((7, 7, 3), [120, 120, 24], np.uint8)
        depth = np.full_like(front, [0, 120, 32])
        depth[component] = [228, 120, 40]
        def opening():
            return scan.is_opening(component, ~component, depth, 4, front, 3)
        self.assertTrue(opening())
        self.assertFalse(scan.is_opening(component, ~component, depth, 4, front, 3, allow_straps=False))
        depth[0, 2, 0] = 128
        self.assertFalse(opening())
        depth[0, 2, 0] = 0
        depth[2, 2, 0] = 148
        self.assertFalse(opening())

    # //#GPT: The tagged strap only relaxes separation for an actual, consistently distant wall.
    def test_strap_depth(self):
        component = np.zeros((12, 12), bool)
        component[1:-1, 1:-1] = True
        front = np.full((12, 12, 3), [0, 120, 24], np.uint8)
        depth = np.full_like(front, [0, 120, 32])
        depth[component] = [120, 120, 32]  # 30 depth steps
        def opening():
            return scan.is_opening(component, ~component, depth, 4, front, 3)
        self.assertFalse(opening())
        depth[0, :, 2] += 2
        self.assertTrue(opening())
        self.assertFalse(scan.is_opening(component, ~component, depth, 4, front, 3, allow_straps=False))
        for pixel in ([48,120,32], [0,120,32], [120,120,40], [255,0,255]):
            depth[6, 6] = pixel
            self.assertFalse(opening())
        depth[6, 6] = 0
        front[7, 7, 2] = 32
        self.assertFalse(opening())
        front[:, :, 2] = 64
        self.assertFalse(scan.is_opening(component, ~component, depth, 4, front))

    # //#GPT: An exposed boot between straps is still visible in the openings report.
    def test_strap_with_clear_sky(self):
        ids = np.full((18,18), 4, np.uint8)
        ids[4:14,4:14] = 3
        front = np.full((18,18,3), [0,120,24], np.uint8)
        cut = np.full_like(front, [0,120,34])
        cut[4:14,4:14] = [64,120,32]
        cut[4:14,4:8] = 0
        gaps = []
        self.assertFalse(list(scan.islands(ids,LAYERS,front,gaps,{5: lambda: cut})))
        self.assertEqual(gaps[0]["pixels"],100)
        # A continuous waist belt does not qualify for the open greave rule at either layer.
        for key in ["belt", "autoBelt"]:
            palette = {**LAYERS,4:{**LAYERS[4],key:True}}
            self.assertTrue(list(scan.islands(ids,palette,front,[],{5:lambda:cut})))
        cut[7,9] = [4,120,32]
        self.assertEqual(list(scan.islands(ids,LAYERS,front,[],{5: lambda: cut}))[0]["pixels"],100)

    # //#GPT: A strap opening to the edge is not an enclosed breakthrough.
    def test_pocket_aperture(self):
        # //#GPT: Only a separate hanging part opens this silhouette. A solid
        # strap, an internal decoration and any near backing ray remain flagged.
        ids = np.full((18,18),4,np.uint8)
        ids[4:14,4:14] = 3
        front = np.full((18,18,3),[0,120,24],np.uint8)
        cut = np.full_like(front,[0,120,34])
        cut[4:14,4:14] = [160,120,34]
        palette = {**LAYERS,4:{**LAYERS[4],"belt":True}}
        def check():
            gaps=[]
            hits=list(scan.islands(ids,palette,front,gaps,{5:lambda:cut}))
            return len(hits),len(gaps)
        self.assertEqual(check(),(1,0))
        cut[4:14,3,2]=30
        self.assertEqual(check(),(1,0))
        cut[4:14,:4,2]=30
        self.assertEqual(check(),(0,1))
        cut[7,8]=[12,120,34]
        self.assertEqual(check(),(1,0))

    def test_islands(self):
        ids = np.full((30,30),4,np.uint8)
        ids[:8,5:7] = 3
        ids[12:16,9:12] = 3
        ids[9,15] = 3
        ids[18:20,16:18] = scan.SKIN
        result = {h["inner"]:h for h in scan.islands(ids,LAYERS)}
        self.assertEqual(result["mail"]["box"],[9,12,3,4])
        self.assertEqual(result["mail"]["pixels"],12)
        self.assertEqual(result[None]["pixels"],4)

    # //#GPT: A large opening must not hide a small actual contact on the same piece.
    def test_opening_and_contact(self):
        ids = np.full((30, 30), 4, np.uint8)
        ids[5:15, 5:15] = scan.SKIN
        ids[20:23, 8:10] = scan.SKIN
        depth = np.full((30, 30, 3), [0, 120, 32], np.uint8)
        for backing in ([0, 0, 0], [0, 144, 32], [0, 144, 24]):
            depth[5:15, 5:15] = backing
            openings = []
            hits = list(scan.islands(ids, LAYERS, depth, openings))
            self.assertEqual([h["pixels"] for h in hits], [6])
            self.assertEqual([h["pixels"] for h in openings], [100])
        # A single close contact, invalid shader, or unknown rim is ambiguous.
        for point in ([0, 120, 32], [255, 0, 255]):
            depth[8, 8] = point
            self.assertEqual(list(scan.islands(ids, LAYERS, depth, []))[0]["pixels"], 100)
        depth[:] = 0
        self.assertEqual(list(scan.islands(ids, LAYERS, depth, []))[0]["pixels"], 100)

    # //#GPT: The skin filter must never suppress an equipment pair or a layer recommendation.
    def test_cross_layer_overlap(self):
        ids = np.full((20, 20), 4, np.uint8)
        ids[8:11, 6:10] = 3
        depth = np.full((20, 20, 3), [0, 120, 32], np.uint8)
        depth[8:11, 6:10] = 0
        self.assertEqual(list(scan.islands(ids, LAYERS, depth, [])), list(scan.islands(ids, LAYERS)))

    # //#GPT: The same enclosed cloth can be a real contact or an opening between straps.
    def test_cut_pass(self):
        ids = np.full((32, 32), 4, np.uint8)
        ids[4:14, 4:14] = 3
        ids[19:22, 7:9] = 3
        front = np.full((32, 32, 3), [0, 120, 32], np.uint8)
        front[ids == 3] = [0, 120, 24]
        cut = np.full_like(front, [0, 120, 32])
        cut[4:14, 4:14] = [0, 128, 32]
        cut[3, 5] = [0, 128, 32]  # slanted rim at a different depth
        gaps = []
        hits = list(scan.islands(ids, LAYERS, front, gaps, {5: lambda: cut}))
        self.assertEqual([(h['inner'],h['pixels']) for h in hits], [('mail',6)])
        self.assertEqual([(h['inner'],h['pixels']) for h in gaps], [('mail',100)])
        for k in (4, 6):
            self.assertEqual(list(scan.islands(ids, LAYERS, front, [], {k: lambda: cut}))[0]['pixels'], 100)
        for pixel in ([0, 120, 32], [255, 0, 255], [128, 120, 32]):
            cut[6, 6] = pixel
            self.assertEqual(list(scan.islands(ids, LAYERS, front, [], {5: lambda: cut}))[0]['pixels'], 100)

    # //#GPT: Inside a slanted visor the rear wall can be level with one side of the rim.
    def test_visor_depth(self):
        ids = np.full((24, 24), 4, np.uint8)
        ids[8:11, 6:10] = scan.SKIN
        layer = np.full((24, 24, 3), [0, 120, 32], np.uint8)
        layer[7:11, 6:10] = [0, 132, 32]
        face = np.full_like(layer, [0, 124, 64])
        self.assertTrue(list(scan.islands(ids, LAYERS, layer, [])))
        gaps = []
        self.assertFalse(list(scan.islands(ids, LAYERS, layer, gaps, skin_depth=face)))
        self.assertEqual(gaps[0]["pixels"], 12)
        for pixel in ([0, 132, 64], [0, 124, 32], [255, 0, 255]):
            face[8, 7] = pixel
            self.assertTrue(list(scan.islands(ids, LAYERS, layer, [], skin_depth=face)))

    # //#GPT: Cut images must be registered to the corresponding ID frame.
    def test_cut_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            cv2.imencode(".png", np.zeros((10,10,3), np.uint8))[1].tofile(d/"000_cut0.png")
            with self.assertRaises(ValueError):
                scan.depth_cuts(d, 0, [3], (11,10))[3]()

    def test_outer_item_and_lining_are_ignored(self):
        ids = np.full((20,20),3,np.uint8)
        ids[2:6,2:6] = 4
        ids[10:15,10:15] = 2
        self.assertFalse(list(scan.islands(ids,LAYERS)))

    def test_palette(self):
        values = [0,128,255]
        img = np.array([[[b,g,r] for r in values for g in values for b in values]],np.uint8)
        self.assertEqual(scan.decode(img).tolist(),[list(range(27))])

    # //#GPT: Group by pair, retain the strongest example and fail on incomplete captures.
    def test_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            frames = [dict(clip="Walk",frame=f,yaw=55) for f in [5,10]]
            (d/"scan.json").write_bytes(json.dumps(dict(frames=frames,palette=LAYERS)).encode())
            for i in [0,1]:
                img = np.zeros((60,60,3),np.uint8)
                img[5:55,5:55] = [128,128,0]
                img[15:18+i,20:24] = [0,128,0]
                for suffix in ["","_id"]:
                    cv2.imencode(".png",img)[1].tofile(d/f"{i:03d}{suffix}.png")
            rep = scan.summarize(d,d,["belt","mail"])
            self.assertEqual(rep["flagged"],2)
            self.assertEqual(rep["autoBelts"], {})
            auto = {**LAYERS, 4:dict(LAYERS[4], autoBelt=True)}
            (d/"scan.json").write_bytes(json.dumps(dict(frames=frames,palette=auto)).encode())
            self.assertEqual(scan.summarize(d,d,["belt","mail"])["autoBelts"], {"belt":5})
            self.assertEqual(len(rep["hits"]),1)
            self.assertEqual(rep["hits"][0]["count"],2)
            self.assertEqual(rep["hits"][0]["innerLayer"],4)
            self.assertEqual(rep["hits"][0]["outerLayer"],5)
            self.assertEqual(rep["hits"][0]["frame"],10)
            self.assertTrue(Path(rep["hits"][0]["view"]).is_file())
            with self.assertRaises(ValueError):
                scan.summarize(d,d,["belt","other"])
            (d/"000.png").unlink()
            with self.assertRaises(ValueError):
                scan.summarize(d,d,["belt","mail"])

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
    # //#GPT: A strap opening to the edge is not an enclosed breakthrough.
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

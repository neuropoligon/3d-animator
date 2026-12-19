"""Run with the SF3D Python environment after installing the frontend dependencies."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tool"))
import body_morph as bm
import goblin_body as gb

FRONT = ROOT / "tool/web/front"
SRC = ROOT / "export/character" / gb.BASE / f"{gb.BASE}_landmarks_rigged.glb"
REG = ROOT / "work/body_morph/reg_tool/reg.npz"

SCRIPT = """
const fs = require('fs');
const out = process.argv[1];
require('esbuild').buildSync({entryPoints:['src/screens/faceShape.ts'], bundle:true,
  platform:'node', outfile:out+'/shape.cjs'});
const {shapeFace,neutral,withBuild}=require(out+'/shape.cjs');
const buf=fs.readFileSync(out+'/base.glb');
for(const ogre of [25,50,75,100]){
 const model=shapeFace(buf.buffer.slice(buf.byteOffset,buf.byteOffset+buf.length),{...neutral,ogre});
 fs.writeFileSync(out+'/ogre'+ogre+'.glb',new Uint8Array(model));
}
for(let i=0;i<4;i++){
 const face=Object.fromEntries(Object.keys(neutral).map((k,j)=>
   [k,k==='earStyle'||k==='ogre'?0:['ears','nose'].includes(k)?(i===0?100:i===1?0:50):k==='age'?100:i===0?100:i===1?-100:((i+j)%2?100:-100)]));
 const bytes=shapeFace(buf.buffer.slice(buf.byteOffset,buf.byteOffset+buf.length),face);
 fs.writeFileSync(out+'/'+i+'.glb',new Uint8Array(withBuild(bytes,{full:1})));
}
"""


@unittest.skipUnless(SRC.exists() and REG.exists() and shutil.which("node") and
                     (FRONT/"node_modules/esbuild").exists(), "Local pilot and web dependencies required")
class FaceLabTest(unittest.TestCase):
    # //#GPT: validate actual TypeScript GLB edits on the inserted eyes, jaw and soft tissues.
    def test_face(self):
        self.run_face(None)

    # //#GPT: exercise integrated eyelid materials and blink curves with the same extreme controls.
    def test_integrated_lids(self):
        lids = REG.parent.parent/'lid_pilot'/'model_eyes.glb'
        if not lids.exists():
            self.skipTest('Run goblin_lids.py first')
        self.run_face(lids)

    def run_face(self, lids):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)/"base.glb"
            gb.build(SRC, REG, base, lids=lids)
            g = bm.GLB(base)
            if lids:
                mesh = g.j["meshes"][bm.body_of(g)]
                self.assertIn("eyeBlinkLeft_arc", mesh["extras"]["targetNames"])
                self.assertIn("eyeBlinkRight_arc", mesh["extras"]["targetNames"])
                self.assertNotIn("EyeLid_L", [n.get("name") for n in g.j["nodes"]])
                self.assertIn("eyelid_skin", [m["name"] for m in g.j["materials"]])
            subprocess.run(["node", "-e", SCRIPT, tmp], cwd=FRONT, check=True)
            if lids:
                self.check_ogre(g, Path(tmp))
            for i in range(4):
                with self.subTest(case=i):
                    self.check_face(g, bm.GLB(Path(tmp)/f"{i}.glb"))

    # //#GPT: the bottom of the goblin hook rises into the nose, not into a downward spike.
    def check_ogre(self, g, folder):
        idx = bm.body_of(g)
        pr = g.j['meshes'][idx]['primitives'][0]
        v = g.acc(pr['attributes']['POSITION']).astype(float)
        f = g.acc(pr['indices']).reshape(-1, 3)
        f = f[(v[f, 1].max(1) > .80) & ~bm.flipped(v, 0*v, f)]
        tip = (abs(v[:, 0]) < .004) & (v[:, 1] < .899) & (v[:, 2] > .082)
        last = v[tip, 1].min()
        for level in (25, 50, 75, 100):
            h = bm.GLB(folder/f'ogre{level}.glb')
            w = h.acc(h.j['meshes'][idx]['primitives'][0]['attributes']['POSITION']).astype(float)
            self.assertFalse(bm.flipped(v, w-v, f).any())
            self.assertGreater(w[tip, 1].min(), last)
            last = w[tip, 1].min()
        self.assertGreater(last, .908)

    def check_face(self, g, h):
        names, pivots, _, _ = bm.skin_joints(h)
        world = h.node_world()[0]
        for j, node in enumerate(h.j["skins"][0]["joints"]):
            np.testing.assert_allclose(world[node][:3, 3], pivots[j], atol=2e-6)
        for node in h.j["nodes"]:
            if "mesh" not in node:
                continue
            idx = node["mesh"]
            mesh = h.j["meshes"][idx]
            original = g.j["meshes"][idx]
            self.assertEqual(mesh.get("extras"), original.get("extras"))
            if node["name"] in ("Eye_L", "Eye_R"):
                side = "Left" if node["name"] == "Eye_L" else "Right"
                joint = names.index("mixamorig:"+side+"Eye")
                self.assertGreater(abs(pivots[joint, 0]-bm.skin_joints(g)[1][joint, 0]), .002)
            for pr, old in zip(mesh["primitives"], original["primitives"]):
                v = h.acc(pr["attributes"]["POSITION"]).astype(float)
                source = g.acc(old["attributes"]["POSITION"]).astype(float)
                self.assertGreater(abs(v-source).max(), .0001)
                f = h.acc(pr["indices"]).reshape(-1, 3)
                f = f[(source[f, 1].max(1)>.8) & ~bm.flipped(source, source*0, f)]
                self.assertFalse(bm.flipped(source, v-source, f).any())
                if idx != bm.body_of(h):
                    continue
                keys = mesh["extras"]["targetNames"]
                self.assertEqual(mesh["weights"][keys.index("full")], 1)
                self.assertEqual(sum(mesh["weights"]), 1)
                full = h.acc(pr["targets"][keys.index("full")]["POSITION"])
                jaw = h.acc(pr["targets"][keys.index("jawOpen")]["POSITION"])
                for t in np.linspace(0, 1, 11):
                    self.assertFalse((bm.flipped(v, full+jaw*t, f) & ~bm.flipped(v, jaw*t, f)).any())


if __name__ == "__main__":
    unittest.main()

import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import wear_gap


class GapTest(unittest.TestCase):
    # //#GPT: The browser and Blender must agree even around missing rays and handles.
    @unittest.skipUnless(shutil.which("node"),"Node required for cross-check")
    def test_parity(self):
        support=[[100.+i+j for j in range(24)] for i in range(16)]
        wall=[[x+(20 if j%7 else -2) for j,x in enumerate(row)] for row in support]
        edits=[[0]*24 for _ in support]
        support[4][4]=None
        edits[8][9]=1
        args=[wall,support,3,dict(edited=edits)]
        solver=Path(__file__).resolve().parents[1]/"web/adapters/fit_gap.js"
        js='require(process.argv[1]);console.log(JSON.stringify(SF3DGap.solve(...JSON.parse(require("fs").readFileSync(0,"utf8")))))'
        browser=json.loads(subprocess.check_output(["node","-e",js,str(solver)],input=json.dumps(args).encode()))
        result=wear_gap.solve(wall,support,3,edits)
        for a,b in zip(result,browser):
            for x,y in zip(a,b):
                self.assertAlmostEqual(x,y)
        self.assertEqual(result[8][9],wall[8][9])

    def test_unbalanced_axis(self):
        wall=[[85,125]*12 for _ in range(16)]
        self.assertEqual(wear_gap.solve(wall,[[100]*24 for _ in wall],3),wall)

    def test_floor(self):
        grid=lambda x:[[x]*24 for _ in range(16)]
        result=wear_gap.refine(grid(1),grid(.99),grid(100),grid(125),grid(125),grid(0),3,0,1)
        self.assertEqual(result[7][0],.99)

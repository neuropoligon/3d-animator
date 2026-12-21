from pathlib import Path
import numpy as np, sys, os

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from report_face_matrix import Mesh

base = Path(os.environ["SF3D_ANCHORS"])
live = Path(os.environ["SF3D_FILTERS"])
d = Path(os.environ["SF3D_DEST"])
names = ["04_clean", "06_half", "06_end", "03_half", "03_end"]
clips = ["Walk", "Run", "Punch", "Squat", "Fist", "Grip"]


def load(name, dir=base):
    g = Mesh(dir / (name + ".glb"))
    p = g.doc["meshes"][-1]["primitives"][0]
    v = g.array(p["attributes"]["POSITION"]).astype(float) * 1000
    t = g.array(p["indices"]).reshape(-1, 3)
    j = g.array(p["attributes"]["JOINTS_0"]).astype(int)
    w = g.array(p["attributes"]["WEIGHTS_0"])
    return g, p, v, t, j, w


g, p, v, t, j, w = load(names[0])
bones = [g.doc["nodes"][i]["name"].replace("mixamorig", "") for i in g.doc["skins"][0]["joints"]]


# //#GPT: validate correspondence before sharing vertex and bone indices.
class Rig:
    def __init__(self, name):
        self.name = name
        g, p, v0, t0, self.j, self.w = load(name)
        self.g, self.p, self.v = g, p, v0
        sk = g.doc["skins"][0]
        nodes = g.doc["nodes"]
        if (
            [nodes[i]["name"].replace("mixamorig", "") for i in sk["joints"]] != bones
            or len(bones) != 55
            or not np.array_equal(t, t0)
        ):
            raise ValueError(f"Incompatible anchor {name}")
        self.parent = np.array(
            [
                next((k for k, l in enumerate(sk["joints"]) if id in nodes[l].get("children", [])), -1)
                for id in sk["joints"]
            ]
        )

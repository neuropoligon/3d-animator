"""Audit live SF3D hands and forearms from hero_evolution_arm_trace.gd. Pass pack then trace folder."""

import argparse
import csv
import json
import struct
import time
from pathlib import Path

import numpy as np
from evolution_sleeve import adjust as fit_shoulder
from evolution_sleeve import wrist_faces
from weapon_surface import bounds, hits, layout, skin

PHASES = ("idle", "walk", "run", "attack", "quick", "morph")
DUAL = {
    "two_handed_axe",
    "two_handed_maul",
    "greatsword",
    "claymore",
    "weapon_rusty_greatsword",
    "guard_spear",
}
ZONES = ("arm", "cuff", "sleeve", "hand")


def smooth(a, b, z):
    t = np.clip((z - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def block(f):
    return f.read(struct.unpack("<I", f.read(4))[0])


# //#GPT: Keep fitted steel shapes intact. Only the legacy leather kit needs the wrist and placket offsets.
def load_arms(path, *, include_plate=False):
    with path.open("rb") as f:
        assert f.read(9) == b"SF3DTREE1"
        meta = json.loads(block(f))
        rest = np.frombuffer(block(f), "<f4").reshape(5, 55, 3)
        data = np.frombuffer(block(f), "<f2").reshape(-1, 5, 4, 4).astype("f")
        for _ in meta["textures"]:
            block(f)
        groups = []
        labels = []
        for part in meta["parts"]:
            raw = block(f)
            slot = part["slot"]
            if slot not in ("cuff", "body", "shirt") and not (include_plate and slot == "plate"):
                continue
            start = 20 * part["count"]
            base = part["offset"]
            ids = slice(base, base + part["count"])
            p = data[ids, :, 0, :3]
            fitted = part.get("fitted", False)
            if slot == "shirt" or (slot == "cuff" and not fitted):
                cuff = slot == "cuff"
                wrist = rest[:, 15]
                along = abs(p[:, :, 0]) - wrist[:, 0]
                arm = smooth(0.38, 0.56, wrist[:, 0])
                edge = smooth(-0.095, 0.015, along)
                retreat = (0.009 + 0.014 * arm if cuff else 0.049) * edge
                adjust = (0.06 + 0.24 * arm if cuff else -0.28) * edge
                p[:, :, 1] += (p[:, :, 1] - wrist[:, 1]) * adjust
                p[:, :, 2] += (p[:, :, 2] - wrist[:, 2] - 0.28 * along) * adjust - 0.28 * retreat
                p[:, :, 0] -= np.sign(p[:, :, 0]) * retreat
            if not fitted or slot not in ("plate", "cuff"):
                fit_shoulder(slot, data[ids], rest)
            if slot in ("body", "shirt"):
                for k in range(5):
                    m = data[ids, k, 0, 3] == -2
                    amount = -1.0 - data[ids, k, 1, 3][m]
                    p[m, k, 2] += (-0.02652 - p[m, k, 2]) * amount
                    p[m, k, 1] += (
                        ((1.43 + [0, 0.03, 0.07, 0, 0.03][k]) / 1.885302 - p[m, k, 1])
                        * amount
                        * 0.34
                    )
            for flag, size in part["layers"]:
                tris = np.frombuffer(raw, "<i4", size, offset=start).reshape(-1, 3) + base
                start += size * 4
                if slot == "shirt":
                    if flag == 0 and any(code == 8 for code, _ in part["layers"]):
                        tris = tris[~wrist_faces(raw, part["count"], tris - base, rest)]
                    if not fitted:
                        flag &= ~2
                if slot != "body" and flag & 31:
                    continue
                if slot == "plate":
                    groups.append(tris)
                    labels.append(np.full(len(tris), 2 * len(ZONES), int))
                    continue
                # Include bare skin underneath the bracers as well as visible armour.
                j = data[tris, 0, 2, 0].astype(int)
                j = np.where(j >= 36, j - 24, j)
                mask = (j >= 13) & (j <= 30)
                keep = mask.sum(1) >= 2 if slot != "cuff" else np.ones(len(j), bool)
                zone = np.full(len(j), {"cuff": 1, "shirt": 2, "body": 0}[slot], int)
                if slot == "body":
                    zone[((j >= 15) & mask).sum(1) >= 2] = 3
                side = (data[tris, 0, 0, 0].mean(1) > 0).astype(int)
                groups.append(tris[keep])
                labels.append((2 * zone + side)[keep])
    unique, tri = np.unique(np.concatenate(groups), return_inverse=True)
    return data[unique], tri.reshape(-1, 3), np.concatenate(labels)


class Surface:
    def __init__(self, path, draw=None):
        self.raw = np.fromfile(path, "<f4").reshape(-1, 3, 3).astype(float)
        self.tree, self.order = layout(self.raw)
        self.draw = draw
        self.tri = self.raw[self.order]
        self.box = bounds(self.tree, self.tri)

    def place(self, frame):
        if self.draw is not None:
            mesh = self.raw.copy()
            pull = self.draw[frame]
            wood = mesh[:336]
            u = np.clip(abs(wood[:, :, 1]) / 0.65, 0, 1)
            wood[:, :, 2] -= 0.4 * pull[0] * u * u
            wood[:, :, 1] -= 0.3 * pull[1] * np.sign(wood[:, :, 1]) * u**3
            mesh[336:] = pull[2:].reshape(-1, 3, 3)
            self.tri = mesh[self.order]
            self.box = bounds(self.tree, self.tri)


# //#GPT: Keep local contact between the haft and the gripping wrist separate from arm crossings.
def audit(folder, name, arms):
    now = time.perf_counter()
    shapes, tri, zones = arms
    rows = np.fromfile(folder / (name + ".poses"), "<f4").reshape(-1, 2018)
    assert rows.shape[0] == 480 and np.isfinite(rows).all(), (name, rows.shape)
    bow = name == "hunting_bow"
    draw = np.fromfile(folder / (name + ".draw"), "<f4").reshape(len(rows), -1) if bow else None
    parts = [Surface(folder / (name + ".mesh"), draw)]
    if (folder / (name + ".shield")).exists():
        parts.append(Surface(folder / (name + ".shield")))
    out = []
    scales = []
    for frame, row in enumerate(rows):
        branch, phase, tick = map(int, row[:3])
        v = skin(shapes, row[38:].reshape(3, 55, 3, 4), branch, row[4:7])
        for which, obj in enumerate(parts):
            obj.place(frame)
            tm = row[8 + 12 * which : 20 + 12 * which].reshape(4, 3).astype(float)
            scale = np.linalg.norm(tm[1])
            if not which:
                scales.append(scale)
            inv = tm[1:].T / (scale * scale)
            local = (v - tm[0]) @ inv
            cross = hits(local, tri, obj.tree, obj.box, obj.tri)
            if not len(cross):
                continue
            zone = zones[cross[:, 0].astype(int)]
            item = obj.order[cross[:, 1].astype(int)]
            loc = cross[:, 2:]
            p = loc @ tm[1:] + tm[0]
            for z in np.unique(zone):
                indices = zone == z
                side = "L" if z % 2 else "R"
                region = ZONES[z // 2]
                if region == "cuff" and not which and not bow and (side == "R" or name in DUAL):
                    centre = row[32:35] if side == "R" else row[35:38]
                    near = np.linalg.norm(p - centre, axis=1) < 0.095
                elif z >= 6 and not which:
                    # Do not hide crossings of a free hand. Keep local finger contacts in a separate bucket.
                    support = (side == "R") if bow else (side == "L")
                    if not support or name in DUAL or (bow and row[7] > 0):
                        centre = row[35:38] if support else row[32:35]
                        near = np.linalg.norm(p - centre, axis=1) < 0.068
                    else:
                        near = np.zeros(len(p), bool)
                else:
                    near = np.zeros(len(p), bool)
                for touch in (True, False):
                    select = indices & (near == touch)
                    if not select.any():
                        continue
                    kind = ("rim" if region == "cuff" else "grip") if touch else region
                    section = np.where(item >= 336, 1, 0) if bow else np.zeros(len(item), int)
                    for key in np.unique(section[select]):
                        use = select & (section == key)
                        pt = loc[use]
                        target = "shield" if which else ("cord" if key else "main")
                        out.append(
                            [
                                name,
                                branch,
                                PHASES[phase],
                                tick,
                                round(float(row[3]), 3),
                                frame,
                                target,
                                side,
                                kind,
                                len(pt),
                                *np.round(pt.mean(0), 5),
                                round(float(pt[:, 1].min()), 5),
                                round(float(pt[:, 1].max()), 5),
                                round(float(np.linalg.norm(np.ptp(pt, axis=0)) * scale * 1800), 2),
                            ]
                        )
    assert np.ptp(scales) < 1e-5
    with (folder / (name + ".csv")).open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "model",
                "branch",
                "phase",
                "tick",
                "morph",
                "frame",
                "target",
                "side",
                "zone",
                "faces",
                "x",
                "y",
                "z",
                "low",
                "high",
                "spread_mm",
            ]
        )
        w.writerows(out)
    print(
        name,
        len(rows),
        "frames",
        {
            kind: len({r[5] for r in out if r[8] == kind and r[6] != "shield"})
            for kind in (*ZONES, "grip", "rim")
        },
        round(time.perf_counter() - now, 1),
        "sec",
        flush=True,
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pack", type=Path)
    ap.add_argument("folder", type=Path)
    ap.add_argument("names", nargs="*")
    args = ap.parse_args()
    arms = load_arms(args.pack)
    print("regions R/L", np.bincount(arms[2]), flush=True)
    for name in args.names or [p.stem for p in sorted(args.folder.glob("*.poses"))]:
        audit(args.folder, name, arms)

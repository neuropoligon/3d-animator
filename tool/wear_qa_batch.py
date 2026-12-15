"""Rank enclosed patches in the output of sf3d_qa_batch.gd. Run with the capture directory."""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

# Three BGR channel bits, ordered from least to most significant.
BLUE, SHOULDER, SKIN, LEG, BG, MAIL, BOOT = range(1, 8)
LAYERS = {"shoulder": (SHOULDER, MAIL), "chest": (MAIL, None),
          "greave": (LEG, BOOT), "boot": (BOOT, None)}


# //#GPT: measure connected islands, ignoring exposed edges and disconnected single pixels.
def islands(ids):
    found = {}
    for name, (layer, inner) in LAYERS.items():
        mask = (ids == layer).astype(np.uint8)
        x, y, w, h = cv2.boundingRect(mask)
        if not w:
            continue
        crop = np.pad(mask[y:y+h, x:x+w], 1)
        cv2.floodFill(crop, None, (0, 0), 2, flags=8)
        holes = crop[1:-1, 1:-1] == 0
        if not holes.any():
            continue
        block = ids[y:y+h, x:x+w]
        for tag, value in (("skin", SKIN), ("gap", BG), ("inner", inner)):
            if value is None:
                continue
            patch = (holes & (block == value)).astype(np.uint8)
            if cv2.countNonZero(patch) < 4:
                continue
            stats = cv2.connectedComponentsWithStats(patch, connectivity=8)[2][1:]
            left, top, width, height, size = map(int, max(stats, key=lambda a: a[4]))
            if size >= 4:
                found[name + "_" + tag] = [size, x + left, y + top, width, height]
    return found


# //#GPT: keep track of cropped silhouettes so they cannot silently count as full coverage.
def inspect(path):
    img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(path)
    b, g, r = cv2.split(img)
    ids = (b >> 7) + ((g >> 7) << 1) + ((r >> 7) << 2)
    if not (ids == BG).any() or not (ids == SKIN).any():
        raise ValueError(f"Invalid IDs in {path}")
    cropped = bool((ids[[0, -1]] != BG).any() or (ids[:, [0, -1]] != BG).any())
    return {"cropped": cropped, "hits": islands(ids)}


# //#GPT: verify triplets and save every measurement, including frames without flags.
def scan(folder):
    rows = [json.loads(s) for s in (folder / "frames.jsonl").read_text(encoding="utf-8").splitlines()]
    if not rows or len(rows) % 3:
        raise ValueError("Incomplete sequence")
    expected_frame = {}
    seen = set()
    for i, row in enumerate(rows):
        if row["file"] != f"{i:06}.png" or row["yaw"] != (170, 45, 290)[i % 3]:
            raise ValueError(row)
        if i % 3 == 0:
            label = row["clip"]
            frame = expected_frame.get(label, 0)
            expected_frame[label] = frame + 1
        if row["clip"] != label or row["frame"] != frame:
            raise ValueError(row)
        key = (row["clip"], row["frame"], row["yaw"])
        if key in seen:
            raise ValueError(key)
        seen.add(key)
    cv2.setNumThreads(1)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = pool.map(inspect, (folder / row["file"] for row in rows))
        for row, result in zip(rows, results):
            row.update(result)
    (folder / "map.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    (folder / "picks.json").write_text(json.dumps(list(range(len(rows)))), encoding="utf-8")
    print(len(rows), "views", sum(bool(r["hits"]) for r in rows), "flags",
          sum(r["cropped"] for r in rows), "cropped")


if __name__ == "__main__":
    scan(Path(sys.argv[1]))

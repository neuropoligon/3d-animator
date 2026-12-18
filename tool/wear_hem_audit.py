"""Audit the free lower band of a mail shirt in a Godot --triangles capture."""
import json
from pathlib import Path

import numpy as np

from wear_triangles import CaptureError, Posed, measure


# //#GPT: Follow the scalloped lower envelope in bind space. A sealed hem has
# no open mesh edges, and a visible cut can connect to the background.
def lower_band(bind, faces, height=.025, sectors=64):
    if bind is None or not len(faces):
        raise CaptureError("Missing mail bind vertices or triangles")
    ids = np.unique(faces)
    vertices = bind[ids]
    low = vertices[vertices[:, 1] <= vertices[:, 1].min() + .06]
    center = (low.min(0) + low.max(0)) * .5
    delta = bind - center
    angle = np.arctan2(delta[:, 0], delta[:, 2])
    slot = np.floor(angle * (sectors / (2*np.pi))).astype(int) % sectors
    floor = np.full(sectors, np.inf)
    np.minimum.at(floor, slot[ids], bind[ids, 1])
    floor = np.minimum(floor, np.minimum(np.roll(floor, 1), np.roll(floor, -1)))
    if not np.isfinite(floor).all() or np.ptp(floor) > .10:
        raise CaptureError("Expected a continuous skirt around both legs")
    above = bind[faces, 1] - floor[slot[faces]]
    band = faces[above.mean(axis=1) <= height]
    if not len(band):
        raise CaptureError("No triangles in the lower band")
    return band


# //#GPT: Measure each pose once, independent of camera or material visibility.
def audit(path, mail, trousers, *, full=False):
    scan = json.loads((path / "scan.json").read_bytes())
    posed = Posed(path, {int(k): v for k, v in scan["palette"].items()})
    if mail not in posed.pieces or trousers not in posed.pieces:
        raise CaptureError("Mail or trousers absent from capture")
    # //#GPT: Whole meshes include the waistband, even above the old hip crop.
    if not full:
        posed.pieces[mail] = lower_band(posed.bind, posed.pieces[mail])
    frames = scan["frames"]
    if not frames or len(frames) != len(posed.views) or len(frames) % 3:
        raise CaptureError("Expected three views per pose")
    for j in range(0, len(frames), 3):
        frame = frames[j]
        if any((v["clip"], v["frame"]) != (frame["clip"], frame["frame"])
               for v in frames[j:j+3]):
            raise CaptureError("Inconsistent views")
        hit = next(measure(posed, j, [(mail, trousers)]))
        yield dict(clip=frame["clip"], frame=frame["frame"], **hit)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--mail", default="hauberk_haubergeon")
    parser.add_argument("--trousers", default="trousers_wool")
    parser.add_argument("--full", action="store_true", help="Check all shirt and trouser triangles")
    args = parser.parse_args()
    print(json.dumps(list(audit(args.path, args.mail, args.trousers, full=args.full)), indent=2))

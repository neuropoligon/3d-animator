"""Fit the SF3DTREE1 leather shell and both belt pieces to each reference at pack time."""

import numpy as np
from armhole_fit import boundary, protect_faces, refine
from plate_edge import close_edges
from scipy.ndimage import distance_transform_edt, gaussian_filter, map_coordinates
from shirt_lining import seat_lining

# Resolution in normalized rig units and angles around the local spine.
DY = 0.003
N = 72


def step(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-10)


class Profile:
    """Symmetric outer radii in horizontal slices, independent of vertex density."""

    def __init__(self, joints):
        self.pivots = joints[[0, 9, 10, 11, 31]]
        self.low = self.pivots[0, 1] - 0.035
        self.grid = np.zeros((int(0.42 / DY), N + 1))

    def polar(self, p):
        x, y, z = p.T
        dz = z - np.interp(y, self.pivots[:, 1], self.pivots[:, 2])
        return np.hypot(x, dz), np.arctan2(x, dz)

    def coordinates(self, y, angle):
        return np.array([(y - self.low) / DY, abs(angle) * (N / np.pi)])

    # //#GPT: Include triangle interiors, particularly along the sparse longitudinal edges.
    def add(self, p, triangles):
        a, b, c = p[triangles].transpose(1, 0, 2)
        for points in (
            a,
            b,
            c,
            (a + b) * 0.5,
            (b + c) * 0.5,
            (c + a) * 0.5,
            (a + b + c) / 3,
        ):
            r, angle = self.polar(points)
            iy, ia = np.rint(self.coordinates(points[:, 1], angle)).astype(int)
            use = (iy >= 0) & (iy < len(self.grid))
            np.maximum.at(self.grid, (iy[use], ia[use]), r[use])

    def finish(self, sigma):
        if not self.grid.any():
            raise ValueError("Missing surface for torso fit")
        nearest = distance_transform_edt(
            self.grid == 0, return_distances=False, return_indices=True
        )
        self.grid = gaussian_filter(self.grid[tuple(nearest)], sigma)
        return self

    def radius(self, y, angle):
        return map_coordinates(
            self.grid, self.coordinates(y, angle), order=1, mode="nearest"
        )

    def move(self, p, angle, delta):
        p[:, 0] += np.sin(angle) * delta
        p[:, 2] += np.cos(angle) * delta


def normals(p, t):
    a, b, c = p[t].transpose(1, 0, 2)
    face = np.cross(c - a, b - a)
    v = np.zeros_like(p)
    for idx in t.T:
        np.add.at(v, idx, face)
    return unit(v)


# //#GPT: Use a common pelvis-to-chest blend for the overlapping band, rivets and lower plate.
def bind(q, y, waist, shoulder):
    hip = 0.075 + 0.925 * step(waist + 0.058, waist + 0.130, y)
    mid = step(waist + 0.059, waist + 0.166, y)
    chest = step(waist + 0.12, shoulder + 0.025, y) * 0.52
    weights = np.stack(
        [1 - hip, hip * (1 - mid), hip * mid * (1 - chest), hip * mid * chest], axis=1
    )
    retain = step(shoulder - 0.071, shoulder + 0.027, y)
    # Retain clavicle and neck motion at the straps. The four strongest joints fit the pack.
    all_weights = np.zeros((len(q), 55), dtype="f")
    all_weights[:, [0, 9, 10, 11]] = weights * (1 - retain[:, None])
    np.add.at(
        all_weights,
        (np.arange(len(q))[:, None], q[:, 2].astype(int)),
        q[:, 3] * retain[:, None],
    )
    j = np.argsort(-all_weights, axis=1)[:, :4]
    w = np.take_along_axis(all_weights, j, axis=1)
    q[:, 2] = j
    q[:, 3] = w / w.sum(axis=1, keepdims=True)


# //#GPT: Retain the gap between the inside and outside faces. Shift all layers of a
# cross-section together rather than projecting the trim and the shell to the same radius.
def fit_plate(q, surface, original, waist, shoulder, bottom):
    p = q[:, 0, :3]
    _, angle = surface.polar(p)
    y = p[:, 1].copy()
    # Seat the rolled edge inside the belt and follow it during spine rotation.
    p[:, 1] -= (bottom - waist - 0.033) * (1 - step(bottom, bottom + 0.088, y))
    back = step(-0.05, -0.82, np.cos(angle))
    lower = 1 - step(waist + 0.056, waist + 0.108, p[:, 1])
    target = (
        surface.radius(p[:, 1], angle)
        + 0.014
        + 0.001 * back
        - (0.006 + 0.004 * back) * lower
    )
    delta = target - original.radius(y, angle)
    # Protect the open armholes and the neckline where a radial section is incomplete.
    influence = 1 - step(shoulder - 0.053, shoulder + 0.038, y)
    influence = np.maximum(
        influence, back * (1 - step(shoulder + 0.014, shoulder + 0.064, y))
    )
    influence *= np.maximum(lower, 0.24 + 0.76 * back)
    relief = surface.polar(p)[0] - original.radius(y, angle)
    # Ease the abrupt ridge above the waist while retaining the two leather surfaces.
    ease = step(waist + 0.044, waist + 0.081, y) * (
        1 - step(shoulder - 0.034, shoulder + 0.022, y)
    )
    surface.move(
        p,
        angle,
        (np.clip(delta, -0.038, 0.006) - 0.44 * back * ease * relief) * influence,
    )
    bind(q, p[:, 1], waist, shoulder)


# //#GPT: Fit a tapered band around the measured waist. Deform its buckle and loops
# by the same field so hardware stays on the outer face through the entire morph.
def fit_band(q, surface, profile, waist, shoulder):
    p = q[:, 0, :3]
    _, angle = surface.polar(p)
    y = p[:, 1]
    lo = surface.radius(waist + 0.009 + 0 * y, angle)
    hi = surface.radius(waist + 0.046 + 0 * y, angle)
    f = np.clip((y - waist - 0.009) / 0.037, 0, 1)
    taper = 1 - step(0.79, 0.98, np.cos(angle))
    target = lo * (1 - f) + hi * f + 0.0115 + 0.003 * (1 - f) * np.sin(angle) ** 2
    # Keep the face of the buckle square, with a shallower taper toward the front.
    target += (lo - hi) * (f - 0.5) * (1 - taper) * 0.84
    surface.move(p, angle, np.clip(target - profile.radius(y, angle), -0.033, 0.012))
    bind(q, y, waist, shoulder)


def mesh_groups(src, parts):
    groups = {key: [] for key in ("body", "shirt", "pants", "plate", "belt")}
    for part in parts:
        key = part["slot"]
        if key not in groups:
            continue
        if part["file"].startswith("belt"):
            key = "belt"
        first, count = part["offset"], part["count"]
        indices = np.fromfile(src / part["file"], "<i4", offset=count * 20).reshape(
            -1, 3
        )
        groups[key].append((slice(first, first + count), indices))
    return groups


# //#GPT: Bake the fit once per reference, leaving the input models and game pose clock intact.
def fit_torso(src, parts, data, rest):
    groups = mesh_groups(src, parts)
    if not all(groups[key] for key in ("belt", "plate", "body", "shirt")):
        return None
    rings = {}
    for slot in ("plate", "shirt"):
        ids, t = max(groups[slot], key=lambda item: len(item[1]))
        rings[slot] = (ids, t, boundary(data[ids, 0, 0, :3], t))
    shell = rings["plate"][:2]
    for k, joints in enumerate(rest):
        base_shell = data[shell[0], k, 0, :3].copy()
        for slot, (ids, t, topology) in rings.items():
            q = data[ids, k]
            old = normals(q[:, 0, :3], t)
            refine(q, topology, slot)
            q[:, 1, :3] = unit(q[:, 1, :3] + normals(q[:, 0, :3], t) - old)
        waist, shoulder = joints[0, 1], joints[13, 1]
        surface = Profile(joints)
        original = Profile(joints)
        belt = Profile(joints)
        for slot in ("body", "shirt", "pants"):
            for ids, t in groups[slot]:
                q = data[ids, k]
                p = q[:, 0, :3]
                if slot == "shirt":
                    # Fade in the shader's under-plate compression above the belt.
                    p = p.copy()
                    covered = q[:, 0, 3] == -2
                    depth = np.where(covered, -1 - q[:, 1, 3], 0)
                    p[:, 2] += (
                        (-0.02652 - p[:, 2])
                        * depth
                        * step(waist + 0.044, waist + 0.09, p[:, 1])
                    )
                # Reject hands, upper arms, neck and head even on a forward-leaning rig.
                keep = (
                    (p[:, 1] > waist - 0.055)
                    & (p[:, 1] < shoulder + 0.05)
                    & (abs(p[:, 0]) < abs(joints[13, 0]) + 0.012)
                )
                if slot != "pants":
                    keep &= (q[:, 2, 0] <= 12) | (q[:, 2, 0] == 36)
                surface.add(p, t[keep[t].all(axis=1)])
        surface.finish((3.45, 3.0))
        ids, t = shell
        plate = data[ids, k, 0, :3]
        bottom = plate[:, 1].min()
        original.add(plate, t)
        original.finish((3.0, 2.2))
        ids, t = groups["belt"][0]
        belt.add(data[ids, k, 0, :3], t)
        belt.finish((2.8, 2.2))
        for slot in ("plate", "belt"):
            for ids, t in groups[slot]:
                q = data[ids, k]
                p = q[:, 0, :3]
                old = normals(p, t)
                if slot == "plate":
                    fit_plate(q, surface, original, waist, shoulder, bottom)
                    if ids == shell[0]:
                        protect_faces(base_shell, p, t, rings["plate"][2])
                else:
                    fit_band(q, surface, belt, waist, shoulder)
                q[:, 1, :3] = unit(q[:, 1, :3] + normals(p, t) - old)
    seat_lining(data[rings["shirt"][0]], data[shell[0]], shell[1], rest)
    return close_edges(data[shell[0]], rings["plate"][2])

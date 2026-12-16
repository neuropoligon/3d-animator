"""Reversible clearance for long gauntlet cuffs and overlapping waist layers."""
import numpy as np


# //#GPT: Let a long gauntlet overlap the bracer, without extending rigid metal to the hinge.
def wrist(points, glove, elbow, hand):
    delta = hand - elbow
    move = np.zeros_like(points)
    if np.linalg.norm(delta) < 1e-6:
        return move
    axis = delta / (delta @ delta)
    side = points[:, 0] * hand[0] > 0
    q = glove[glove[:, 0] * hand[0] > 0]
    if min(side.sum(), len(q)) < 24:
        return move
    t = (points[side] - elbow) @ axis
    u = (q - elbow) @ axis
    cuff = np.percentile(u, 3)
    end = t.max()
    if not (.5 < cuff < .82 and .93 < end < 1.15 and t.min() < .4 and u.max() > 1.1):
        return move
    shift = min(.16, end - (cuff + .105))
    if shift > 0:
        f = np.clip((t - .47) / (end - .47), 0, 1)
        move[side] = -delta * (shift*f*f*(3-2*f))[:, None]
    return move


# //#GPT: Sample the garment fit by height so every vertex, including pressed cloth,
# gets a continuous correction even if Godot has changed its bind coordinates.
def waist_profile(mail, cloth, joints, tuck):
    width = float(np.linalg.norm(joints["leftupleg"] - joints["rightupleg"]))
    if not np.isfinite(width) or width < 1e-6:
        return None
    center = np.percentile(mail, [2, 98], axis=0).mean(axis=0)
    low, high = np.percentile(cloth[:, 1], [1, 99])
    start = center[1] - .8*width
    step = width / 40
    y = start + np.arange(65) * step
    if tuck:
        band = np.clip((.41 - abs(y-center[1])/width) / .23, 0, 1)
        back = -.115 * band*band*(3-2*band)
        front = back * .3
    else:
        ease = np.clip((np.minimum(y-low, high-y)/width + .12) / .24, 0, 1)
        weight = ease*ease*(3-2*ease)
        # Clear the breastplate at the front. Allow more space over the seat.
        # The front is already underneath the rigid groin plate.
        front = .105 * weight * np.clip((joints["hips"][1] + .32*width - y) / (.2*width), 0, 1)
        back = .19 * weight
    active = cloth if tuck else mail
    if high < center[1]-.49*width or low > center[1]+.49*width:
        return None
    if np.max(abs(active[:, 1]-center[1])) < 1e-7:
        return None
    result = dict(x=float(center[0]), z=float(center[2]), span=width, start=float(start),
                step=step, edge=.77 if tuck else 1.1,
                front=front.tolist(), back=back.tolist())
    if not tuck:
        # //#GPT: Leave clearance for the thigh shells over the mail at the hip crease.
        result.update(side_start=.23*width, side_end=.45*width, lateral=.041)
    return result

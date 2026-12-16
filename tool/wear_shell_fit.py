"""Fit adjacent rigid pieces in rest space without changing the source GLBs."""
import logging
import numpy as np
import wear_files as wf


# //#GPT: Use a common affine correction per shell, with smooth limits along the limb.
def field(center, axis, gain, shift, limits=None, side=0):
    return dict(center=np.asarray(center).tolist(), axis=np.asarray(axis).tolist(),
                gain=list(gain), shift=list(shift), limits=limits, side=side)


# //#GPT: Fit only where the two meshes actually approach each other on this side.
def contact(points, backing, length):
    from scipy.spatial import cKDTree
    if length <= 1e-6 or min(len(points), len(backing)) < 12:
        return False
    distances = cKDTree(backing).query(points[::max(1, len(points)//6000)])[0]
    return np.count_nonzero(distances < .045 * length) >= 12


# //#GPT: Leave the visor aligned with the eyes. Provide room over the coif and near the gorget.
def fields(kind, inner, v, under, joints):
    span = np.linalg.norm(joints["leftarm"] - joints["rightarm"])
    if not np.isfinite(span) or span < 1e-6:
        return []
    if kind == "helmet":
        if not contact(v, under, span * .6):
            return []
        center = np.percentile(v, [2, 98], axis=0).mean(axis=0)
        # Give the lower edge room above the breastplate.
        return [field(center, [0,1,0], [0,0,0], [0,.009*span,0],
                      [-span, -.65*span, -.28*span, .04*span])]
    if kind == "coif":
        if not contact(v, under, span*.6):
            return []
        if inner == "helmet":
            center = np.percentile(under, [2,98], axis=0).mean(axis=0)
            return [field(center, [0,1,0], [-.045,0,-.045], [0,0,0],
                          [-.34*span,-.12*span,.55*span,.8*span])]
        neck = joints["neck"]
        return [field(neck, [0,1,0], [-.10,0,-.08], [0,-.018*span,0],
                      [-.7*span,-.38*span,-.03*span,.2*span])]
    result = []
    for side in ("left", "right"):
        arm = joints[side+"arm"]
        sign = int(np.sign(arm[0]))
        shell = v[v[:,0]*sign > 0]
        inside = under[under[:,0]*sign > 0]
        if not sign or not contact(shell, inside, span*.6):
            continue
        if kind == "pauldron":
            # Never split a continuous yoke or move a strap across the centre line.
            if np.min(abs(v[:,0])) < .06*span:
                continue
            lift = .009 if inner == "coif" else .019
            result.append(field(arm, [0,0,0], [0,0,0],
                                [sign*lift*span, (.01 if inner == "coif" else .022)*span, 0], side=sign))
        elif kind == "rerebrace":
            axis = joints[side+"forearm"] - arm
            length = np.linalg.norm(axis)
            if length > 1e-6:
                result.append(field(arm, axis/length, [.105]*3, [0,0,0], side=sign))
        elif kind == "trousers":
            ankle = joints[side+"foot"]
            axis = joints[side+"leg"] - ankle
            length = np.linalg.norm(axis)
            if length < 1e-6:
                continue
            axis /= length
            top = float(np.percentile((inside-ankle) @ axis, 98))
            if .08*length < top < .8*length:
                result.append(field(ankle, axis, [-.19]*3, [0,0,0],
                                    [-.12*length,.02*length,top,top+.15*length],sign))
    return result


# //#GPT: Each field is conditional on the actual companion. Manual offsets take precedence.
def add_profiles(project, groups, profiles, geometry):
    cache = {}

    def mesh(path):
        if path not in cache:
            cache[path] = geometry(path)
        return cache[path]

    for kind, other in [("coif","helmet"), ("helmet","cuirass"), ("pauldron","coif"),
                        ("coif","cuirass"), ("pauldron","cuirass"), ("rerebrace","undercloth"), ("trousers","footwear")]:
        if len(groups.get(kind, [])) != 1 or len(groups.get(other, [])) != 1:
            continue
        shell, partner = groups[kind][0], groups[other][0]
        path = project / ("wear_" + shell.stem + ".clearance.json")
        if path.exists() or (project/("wear_"+partner.stem+".clearance.json")).exists():
            continue
        if kind == "trousers":
            if wf.open_shoe(partner) or wf.layer_value(shell) >= wf.layer_value(partner):
                continue
        elif kind == "coif":
            if wf.layer_value(shell) >= wf.layer_value(partner):
                continue
        elif wf.layer_value(shell) <= wf.layer_value(partner):
            continue
        try:
            v, joints = mesh(shell)
            under, other_joints = mesh(partner)
            if any(np.linalg.norm(joints[k]-other_joints[k]) > .001 for k in ("head","leftarm","rightarm","hips")):
                continue
            moves = fields(kind, other, v, under, joints)
            if moves:
                profiles.setdefault(path, {})[partner.stem] = dict(shell=moves)
                logging.info("SF3D clearance %s with %s", shell.stem, partner.stem)
        except (ValueError, KeyError, OSError, ImportError, IndexError, TypeError, np.linalg.LinAlgError) as exc:
            logging.warning("SF3D shell skipped for %s: %s", shell.stem, exc)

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


# //#GPT: Measure the inner lip over the mantle, not the top of the hood.
def mantle_seat(shell, backing, arm, span, sign):
    from scipy.spatial import cKDTree
    x = sign * (shell[:,0]-arm[0]) / span
    rim = shell[(x<-.10) & (x>-.36) & (shell[:,1]>arm[1])]
    skirt = backing[backing[:,1]<arm[1]+.20*span]
    if min(len(rim),len(skirt))<12:
        return None
    distance, index = cKDTree(skirt[:,[0,2]]).query(rim[:,[0,2]],k=4)
    gap = rim[:,1]-skirt[index,1].max(axis=1)
    gap = gap[distance[:,0]<.032*span]
    if len(gap)<12:
        return None
    drop = min(.042*span,np.percentile(gap,25)-.014*span)
    if drop<=0:
        return None
    # Taper before the outside of the shoulder so the sleeve keeps its clearance.
    return field(arm,[sign,0,0],[0,0,0],[0,-drop,0],
                 [t*span for t in (-.58,-.32,-.19,.015)],sign)


# //#GPT: Provide local relief only under the mantle. A global increase in
# clearance would raise the shoulders or flatten the entire torso.
def mantle_contact(kind, v, under, joints, span):
    from scipy.spatial import cKDTree
    neck = joints["neck"]
    tree = cKDTree(under)
    near = v[tree.query(v)[0] < .05*span]
    if len(near) < 12:
        return []

    def local(center, axis, limits, gain, shift, radius):
        return dict(field(center, axis, gain, np.array(shift)*span,
                          [t*span for t in limits]), radius=radius*span)

    front = [0,0,1]
    result = []
    if kind == "coif":
        # Ease back a free bib above the sternum without shifting the face.
        if np.count_nonzero(v[:,2] > neck[2]+.38*span) >= 12:
            result.append(local(neck,front,[.29,.48,.68,.78],[0,0,0],[0,0,-.056],.44))
        # Let the middle of the back hem hang down over the tucked collar.
        if np.count_nonzero(near[:,2] < neck[2]-.20*span) >= 12:
            result.append(local(neck-[0,.30*span,0],front,[-.55,-.39,-.32,-.22],
                                [0,0,0],[0,-.032,-.006],.25))
        # Leave space for the front sleeve when the arm swings inward.
        for side in ("left","right"):
            arm = joints[side+"arm"]
            edge = arm+np.array([0,-.04,.24])*span
            if np.count_nonzero(np.linalg.norm(near-edge,axis=1)<.22*span)>=12:
                result.append(local(edge,front,[-.14,-.045,.08,.19],[0,0,0],[0,.012,.017],.22))
        return result
    if np.count_nonzero(near[:,2] < neck[2]-.06*span) >= 12:
        result.append(local(neck+[0,.02*span,0],front,[-.54,-.31,-.27,-.11],[0,0,0],[0,-.012,.084],.35))
        result.append(local(neck,[0,1,0],[-.04,.12,.21,.33],[-.04,0,0],[0,-.045,0],.235))
    for side in ("left","right"):
        if side+"forearm" not in joints:
            continue
        arm = joints[side+"arm"]
        direction = joints[side+"forearm"] - arm
        length = np.linalg.norm(direction)
        if length < 1e-6 or np.count_nonzero(np.linalg.norm(near-arm,axis=1)<.32*span)<12:
            continue
        # A small reserve at the front of the clavicle keeps the lining
        # under the mail while the elbow folds back.
        center = arm + (neck-arm)*.30
        result.append(local(center,front,[-.025,.045,.15,.23],[0,0,0],[0,.018,.052],.165))
        # Reserve a fold below the shoulder as the elbow travels behind the torso.
        result.append(local(arm,[0,1,0],[-.40,-.26,-.19,-.115],[0,0,.07],[0,-.021,0],.21))
        result.append(local(arm,direction/length,[-.17,.01,.17,.33],
                            [-.06,-.02,-.20],[0,-.007,-.009],.27))
    return result


# //#GPT: Leave the visor aligned with the eyes. Provide room over the coif and near the gorget.
def fields(kind, inner, v, under, joints):
    span = np.linalg.norm(joints["leftarm"] - joints["rightarm"])
    if not np.isfinite(span) or span < 1e-6:
        return []
    # //#GPT: Share vertical clearance without lifting the hood and sinking the shirt twice.
    def band(anchor, x, z, lift, limits):
        return field(joints[anchor], [0,1,0], [x,0,z], [0,lift*span,0],
                     [t*span for t in limits])

    if (kind,inner) in (("hauberk","coif"), ("coif","hauberk"), ("trousers","hauberk")):
        if not contact(v,under,span*.6):
            return []
        if kind == "coif":
            return [band("neck",.01,.065,.004,[-.60,-.28,.01,.14])] + mantle_contact(kind,v,under,joints,span)
        if kind == "hauberk":
            return [band("neck",-.02,-.085,-.045,[-.45,-.18,.06,.24])] + mantle_contact(kind,v,under,joints,span)
        return [band("hips",-.09,-.145,0,[-.60,-.32,.2,.4])]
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
            moves = [field(center, [0,1,0], [-.045,0,-.045], [0,0,0],
                           [-.34*span,-.12*span,.55*span,.8*span])]
            # A high open rim needs clearance at the temples. Preserve the existing fit for deep helmets.
            if "head" in joints and np.percentile(under[:,1],5) > joints["head"][1]-.14*span:
                moves.append(band("head",-.065,-.065,0,[-.24,-.02,.70,1]))
            return moves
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
            # Require a curved panel spanning both sides of the shoulder.
            # Flat trims and isolated studs keep the original small allowance.
            curved = np.ptp(shell[:,2]) > .25*span and np.ptp(shell[:,1]) > .12*span
            # //#GPT: Roll the front lip upward over the moving sleeve.
            # Do not flare forward into the hand drawing the bow.
            if inner == "hauberk":
                lip = arm + np.array([sign*.11,-.055,0])*span
                result.append(dict(field(lip,[0,0,1],[0,-.18,0],[0,.134*span,-.053*span],
                                         [t*span for t in (.055,.21,.38,.54)],side=sign),
                                   radius=.195*span))
                # Pivot the inner crest away from the contact band, keeping
                # the lower cuff and the outermost plate at their seated height.
                crest = arm + np.array([-sign*.065,.105,0])*span
                result.append(dict(field(crest,[0,0,1],[0,0,0],[0,.044*span,-.008*span],
                                         [t*span for t in (-.16,.045,.30,.44)],side=sign),
                                   radius=.20*span))
                # Ease the rear rim away from the back drape only.
                result.append(field(arm,[0,0,1],[0,0,0],[0,0,-.032*span],
                                    [t*span for t in (-.6,-.33,-.18,-.045)],side=sign))
                continue
            # //#GPT: Ease the front and rear skirts around a soft mantle.
            # Taper before the crown rather than lifting the entire shell.
            if inner == "coif" and curved:
                # Anchor the rear edge on the drape when the arm rolls forward.
                # Counter the flare only at the back, preserving the front clearance.
                result.append(field(arm,[0,0,1],[0,0,0],[0,0,.040*span],
                                    [t*span for t in (-.60,-.34,-.26,-.10)],side=sign))
                result.append(field(arm,[0,1,0],[0,0,.065],[0,.016*span,-.017*span],
                                    [t*span for t in (-.15,-.035,.13,.28)],side=sign))
                seat = mantle_seat(shell, inside, arm, span, sign)
                if seat is not None:
                    result.append(seat)
                    continue
            if inner == "cuirass" and curved:
                # The rolled front rim can enter the breastplate on forward swings.
                result.append(field(arm,[0,0,1],[0,-.10,0],[sign*.045*span,.070*span,0],
                                    [t*span for t in (.04,.23,.46,.60)],side=sign))
                result.append(field(arm,[sign,0,0],[0,0,0],[sign*.068*span,0,0],
                                    [t*span for t in (-.45,-.23,-.12,.06)],side=sign))
            lift = .009 if inner == "coif" else .019
            result.append(field(arm, [0,0,0], [0,0,0],
                                [sign*lift*span, (.01 if inner == "coif" else .022)*span, 0], side=sign))
            # //#GPT: Ease the crown over a high chest plate, fading before the moving upper-arm cuff.
            if (inner == "cuirass" and np.min(abs(shell[:,0])) < .22*span and
                    min(np.max(shell[:,1]),np.max(inside[:,1])) > arm[1]+.06*span):
                result.append(field(arm,[0,1,0],[0,0,.10],[-sign*.007*span,.014*span,0],
                                    [t*span for t in (-.12,.06,.5,.7)],side=sign))
        elif kind == "rerebrace":
            axis = joints[side+"forearm"] - arm
            length = np.linalg.norm(axis)
            if length > 1e-6:
                result.append(field(arm, axis/length, [.105]*3, [0,0,0], side=sign))
        elif kind == "undercloth" and inner == "bracer":
            elbow = joints[side+"forearm"]
            axis = joints[side+"hand"] - elbow
            length = np.linalg.norm(axis)
            if length > 1e-6:
                result.append(field(elbow,axis/length,[-.12]*3,[0,0,0],
                                    [-.15*span,.20*span,1.3*span,1.45*span],sign))
        elif kind == "trousers":
            ankle = joints[side+"foot"]
            axis = joints[side+"leg"] - ankle
            length = np.linalg.norm(axis)
            if length < 1e-6:
                continue
            axis /= length
            top = float(np.percentile((inside-ankle) @ axis, 98))
            if .08*length < top < .8*length:
                # A tall boot keeps the cloth tucked through ankle flexion. Leave low shoes alone.
                tall = top > .25*length
                end = top + (.04*span if tall else 0)
                result.append(field(ankle, axis, [-.25 if tall else -.19]*3, [0,0,0],
                                    [-.12*length,.02*length,end,end+.15*length],sign))
    return result


# //#GPT: Each field is conditional on the actual companion. Manual offsets take precedence.
def add_profiles(project, groups, profiles, geometry):
    cache = {}

    def mesh(path):
        if path not in cache:
            cache[path] = geometry(path)
        return cache[path]

    # //#GPT: The two sides of the collar have opposite displacement but the same layer order.
    below = {("coif","helmet"), ("coif","cuirass"), ("trousers","footwear"),
             ("hauberk","coif"), ("trousers","hauberk"), ("undercloth","bracer")}
    for kind, other in [("coif","hauberk"), ("hauberk","coif"), ("trousers","hauberk"),
                        ("undercloth","bracer"), ("coif","helmet"), ("helmet","cuirass"), ("pauldron","coif"),
                        ("coif","cuirass"), ("pauldron","cuirass"), ("pauldron","hauberk"), ("rerebrace","undercloth"), ("trousers","footwear")]:
        # //#GPT: Each shoulder variant needs its own conditional fit. Never
        # borrow a different item's manual clearance or its motion tracks.
        candidates = groups.get(kind, [])
        if len(groups.get(other, [])) != 1 or (kind != "pauldron" and len(candidates) != 1):
            continue
        partner = groups[other][0]
        for shell in candidates:
            path = project / ("wear_" + shell.stem + ".clearance.json")
            if path.exists() or (project/("wear_"+partner.stem+".clearance.json")).exists():
                continue
            if other == "footwear" and wf.open_shoe(partner):
                continue
            lo, hi = (shell,partner) if (kind,other) in below else (partner,shell)
            if wf.layer_value(lo) >= wf.layer_value(hi):
                continue
            try:
                v, joints = mesh(shell)
                under, other_joints = mesh(partner)
                # A pelvis-only rebuild does not invalidate shoulder-local anchors.
                anchors = ("head","leftarm","rightarm","neck" if kind=="pauldron" else "hips")
                if any(np.linalg.norm(joints[k]-other_joints[k]) > .001 for k in anchors):
                    continue
                moves = fields(kind, other, v, under, joints)
                if moves:
                    profiles.setdefault(path, {})[partner.stem] = dict(shell=moves)
                    logging.info("SF3D clearance %s with %s", shell.stem, partner.stem)
            except (ValueError, KeyError, OSError, ImportError, IndexError, TypeError, np.linalg.LinAlgError) as exc:
                logging.warning("SF3D shell skipped for %s: %s", shell.stem, exc)

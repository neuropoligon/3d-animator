"""Anatomical boundaries for the evolved orc, in normalized rest space."""
import numpy as np
from orc_body import ramp, bell


# //#GPT: take the ridges out of the donor fit over the mobile shoulder blades.
def round_back(end, faces):
    import body_morph as b
    first, inv = b.weld(end,tol=1e-8)
    p = end[first]
    x,y,z = p.T
    mask = ramp(-z,.058,.099)*ramp(y,.684,.75)*(1-ramp(y,.831,.868))
    mask *= ramp(abs(x),.008,.034)*(1-ramp(abs(x),.144,.203))
    near = inv[faces]
    near = near[(mask[near]>0).any(1)]
    smooth = b.smooth_on(p,near,p,iters=4,lam=.45)
    end += ((smooth-p)*mask[:,None]*[.28,.32,.82])[inv]


# //#GPT: weld narrow four-edge slits through the wrists, retaining separate UV indices.
def close_slits(start, end, faces):
    _, inv = np.unique(end,axis=0,return_inverse=True)
    inv = inv.ravel()
    f = inv[faces]
    edges = np.vstack([f[:,[0,1]],f[:,[1,2]],f[:,[2,0]]])
    edges, degree = np.unique(np.sort(edges,axis=1),axis=0,return_counts=True)
    adjacency = {}
    for i,j in edges[degree==1]:
        adjacency.setdefault(i,set()).add(j)
        adjacency.setdefault(j,set()).add(i)
    groups = {}
    for i,adj in adjacency.items():
        for j in adj:
            for k in adjacency[j]:
                if k<=i or len(adj & adjacency[k])!=2:
                    continue
                ids = np.flatnonzero((inv==i)|(inv==k))
                points = end[ids]
                x,y,z = points.mean(0)
                if .67<y<.85 and abs(x)<.46 and np.linalg.norm(np.ptp(points,axis=0))<.001:
                    groups[i,k] = ids
    for ids in groups.values():
        end[ids] = end[ids].mean(0)
    round_back(end,faces)
    for ids in groups.values():
        # Round the displacement exactly as it is stored in the GLB.
        base = start[ids].astype('f4')
        goal = end[ids].mean(0).astype('f4')
        end[ids] = start[ids]+(goal-base)
    print('Closed upper-body slits',len(groups))
    return list(groups.values())


# //#GPT: share one weight field across the waist and belt. Leg swing must not lift the belly.
def support(w, index, vertices):
    x,y,z = vertices.T
    a = abs(x)
    front = ramp(z,-.045,.04)
    lower = .458-.062*front+.043*ramp(a,.045,.123)
    waist = ramp(y,lower,lower+.146)*(1-ramp(y,.643,.735))*ramp(z,-.077,.026)
    w *= 1-waist[:,None]
    # The projecting belly must follow a single broad anchor through hip flexion.
    lumbar = .12+.53*ramp(y,.448,.552)+.15*ramp(y,.534,.672)
    ribs = ramp(y,.61,.735)
    w[:,index['Hips']] += waist*(1-lumbar)*(1-ribs)
    w[:,index['Spine']] += waist*lumbar*(1-ribs)
    w[:,index['Spine1']] += waist*.39*ribs
    w[:,index['Spine2']] += waist*.61*ribs
    # Keep the inner scapula on the ribs and turn progressively with the clavicle.
    mask = ramp(-z,.029,.083)*ramp(y,.655,.731)*(1-ramp(y,.810,.877))*(1-ramp(a,.132,.209))
    mask *= .62
    w *= 1-mask[:,None]
    blade = ramp(a,.042,.175)*ramp(y,.674,.79)
    spine = ramp(y,.654,.758)
    w[:,index['Spine1']] += mask*(1-blade)*(1-spine)
    w[:,index['Spine2']] += mask*(1-blade)*spine
    for side,sign in [('Left',1),('Right',-1)]:
        arm = ramp(a,.105,.214)
        amount = mask*blade*(x*sign>0)
        w[:,index[side+'Shoulder']] += amount*(1-arm)
        w[:,index[side+'Arm']] += amount*arm
    # Give UV copies of a closed seam exactly the same skinning.
    _,first,inv = np.unique(vertices,axis=0,return_index=True,return_inverse=True)
    w[:] = w[first][inv.ravel()]


# //#GPT: keep the joint core under the lean forearm.
def lean_support(p,q):
    x,y,z = p.T
    a = abs(x)
    elbow = bell(a,291,46)*ramp(y,640,717)
    q[:,1] += .108*(y-781)*elbow
    q[:,2] += .112*(z+40)*elbow


# //#GPT: taper the lean trapezius into the shoulder and limit scapular bulk during backswing.
def upper_back(vertices, lean, muscle):
    x,y,z = vertices.T*1000
    a = abs(x)
    rear = ramp(-z,8,147)*(1-ramp(a,100,212))*ramp(y,653,828)*(1-ramp(y,865,937))
    trap = ramp(y,722,866)*(1-ramp(y,880,930))*bell(a,72,78)*(1-ramp(z,-28,54))
    cap = ramp(y,735,857)*bell(a,161,67)*(1-ramp(a,220,281))
    # Feather into the posterior deltoid so the arm does not form a second peak.
    upper = bell(a,211,52)*ramp(-z,32,104)*ramp(y,678,744)*(1-ramp(a,238,280))
    lean[:,2] += (.041-.011*bell(a,101,64))*rear+.006*upper
    lean[:,1] -= .017*trap+.012*rear+.014*cap
    # //#GPT: lower the neck-to-shoulder slope on lean builds without pulling down the deltoid.
    ridge = ramp(a,26,63)*(1-ramp(a,66,119))*ramp(y,767,888)*(1-ramp(y,892,923))
    ridge *= ramp(z,-116,-45)*(1-ramp(z,-6,32))
    flank = bell(y,718,46)*ramp(a,76,144)*(1-ramp(a,155,205))*(1-ramp(z,-1,67))*ramp(y,580,640)
    lean[:,1] -= .0215*ridge
    lean[:,0] -= np.sign(x)*(.003*ridge+.012*flank)
    muscle[:,2] += .017*rear+.018*upper
    muscle[:,1] -= .008*cap


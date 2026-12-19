"""Silhouette corrections for the two physique references, in thousandths of height."""
import numpy as np
from scipy.interpolate import PchipInterpolator
from orc_body import ramp, bell
from orc_support import lean_support


def profile(axis, knots, values):
    return PchipInterpolator(knots, values)(np.clip(axis, knots[0], knots[-1]))


# //#GPT: use separate medial and lateral contours so the inner thighs stay on their own side.
def legs(p, q, heavy):
    x,y,z = p.T
    a = abs(x)
    levels = [50,110,150,210,270,315,380,425,470,510,550]
    outer = [0,14,24,26,28,34,41,46,37,24,0] if heavy else [0,-9,-11,-10,-11,-13,-13,-7,0,0,0]
    inner = [0,-4,-9,-13,-13,-22,-9,-4,0,0,0] if heavy else [0,-6,-10,-12,-11,-16,-2,4,0,0,0]
    side = ramp(a, 16+53*(1-ramp(y,240,470)), 142-15*ramp(y,270,440))
    offset = profile(y,levels,inner)*(1-side)+profile(y,levels,outer)*side
    q[:,0] += np.sign(x)*offset*ramp(a,0,48)
    center = -43+40*ramp(y,150,370)
    amount = .22 if heavy else -.065
    q[:,2] += amount*(z-center)*ramp(y,44,155)*(1-ramp(y,400,555))


# //#GPT: retain the lean reference's V taper, shallow waist and visible muscle separations.
def lean(p, q):
    x,y,z = p.T
    a = abs(x)
    legs(p,q,False)
    lean_support(p,q)
    chest = bell(y,744,58)
    body = 1-ramp(a,90,168)
    q[:,0] += x*body*(.123*chest-.024*bell(y,609,38))
    q[:,2] += (z+9)*body*(.115*chest-.075*bell(y,610,48))
    # Keep an oval rib cage. Thin the pec in depth, preserving its broad lateral attachment.
    plate = ramp(z,24,80)*(1-ramp(a,78,126))*bell(y,740,43)
    q[:,2] += 5.5*bell(y,780,35)*body*ramp(z,23,70)
    q[:,2] -= 4.5*plate*bell(a,51,39)
    q[:,2] += 7*bell(a,89,31)*bell(y,708,40)*ramp(z,0,49)
    q[:,2] += 4*bell(a,0,12)*bell(y,748,48)*ramp(z,23,68)
    q[:,1] += 6*bell(a,69,32)*bell(y,721,23)*ramp(z,35,78)
    q[:,1] -= 5*bell(a,183,70)*ramp(y,650,745)
    # Retain the rounded delt and upper arm as they taper to the elbow.
    shoulder = bell(a,182,57)*ramp(y,670,738)
    q[:,1] += .18*(y-793)*shoulder
    q[:,1] -= 22*bell(a,98,61)*bell(y,844,52)*(1-ramp(z,15,67))
    q[:,0] += np.sign(x)*13*bell(a,86,52)*bell(y,726,52)*ramp(a,0,65)
    q[:,2] += .1*(z+34)*shoulder
    # Slim the long upper arms and wrists without shrinking the hands.
    arm = ramp(y,650,730)*ramp(a,115,216)*(1-ramp(a,374,452))
    q[:,1] -= .082*(y-781)*arm
    q[:,2] -= .085*(z+28)*arm
    q[:,1] -= .09*(y-777)*bell(a,349,50)*arm
    # Hollow the cheek below the zygoma, keeping the eyelids, muzzle and sockets fixed.
    cheek = bell(y,898,16)*ramp(a,27,42)*(1-ramp(a,56,71))*ramp(z,8,50)
    jaw = bell(y,866,24)*ramp(a,24,48)*(1-ramp(a,55,80))*(1-ramp(z,42,81))
    neck = bell(y,838,29)*ramp(a,12,53)*(1-ramp(a,52,119))
    q[:,0] -= np.sign(x)*(5.6*cheek+6*jaw+8*neck)
    q[:,2] -= 8.5*cheek+6*jaw*ramp(z,-15,43)+8*neck*ramp(z,-14,22)
    hollow = bell(y,900,11)*ramp(a,32,49)*ramp(z,18,55)
    q[:,0] -= np.sign(x)*2.8*hollow
    q[:,2] -= 3.8*hollow
    q[:,0] -= 1.8*np.sign(x)*bell(y,894,15)*ramp(a,36,49)*ramp(z,0,29)
    q[:,0] -= x*.112*bell(y,856,14)*ramp(z,15,61)
    q[:,1] -= 9*neck


# //#GPT: fit the lean endpoint to the front and side sculpts after the scapula correction.
def fit_lean_reference(vertices, delta):
    # Sections in thousandths of standing height. Work on the already tapered silhouette.
    x,y,z = ((vertices+delta)*1000).T
    a = abs(x)
    side = np.sign(x)
    levels = [0,80,115,155,190,230,270,310,345,380,420,453,480,520,575,610,645,675,720,750,790,825,850,874]
    lateral = [-14,-16,-20,-19,-16,-13,-13,-10,-15,-15,-11,-11,-9,-6,-3,-7,-4,-7,-12,-10,-4,-6,-5,0]
    medial = [-6,-4,-2,2,4,-5,-3,7,11,15,13,8,3,0]
    leg = 1-ramp(y,430,515)
    axis = 65+47*(1-ramp(y,150,360))
    width = 32+22*ramp(y,300,402)
    inner = (1-ramp(a,axis-width,axis+width))*leg
    offset = profile(y,levels,lateral)*(1-inner)+profile(y,levels[:len(medial)],medial)*inner
    trunk = 1-ramp(a,106,177)
    delta[:,0] += .001*side*offset*ramp(a,0,48-36*leg)*(leg+(1-leg)*trunk)

    # Raise the centre of the briefs with the inner thigh, leaving the belt in place.
    delta[:,1] += .011*bell(a,0,47)*bell(y,457,60)*ramp(y,320,380)*(1-ramp(y,590,650))

    # Keep knee volume while narrowing the ankle and bringing the calf under the thigh.
    ankle = ramp(y,38,116)*(1-ramp(y,165,248))
    delta[:,2] += .001*(ankle*(6-.19*(z+35))+4*bell(y,222,57)*ramp(y,60,130)*(1-ramp(y,370,450)))
    delta[:,2] -= .009*ramp(-z,7,67)*bell(y,238,47)*ramp(y,100,170)*(1-ramp(y,370,450))
    delta[:,2] -= .008*ramp(z,52,132)*(1-ramp(y,45,103))

    # Ease the gluteal curve into the lumbar hollow and fill the posterior thigh.
    rear = ramp(-z,10,57)*ramp(y,330,401)*(1-ramp(y,573,661))
    delta[:,2] += rear*(.009*bell(y,512,53)-.009*bell(y,416,46)-.006*bell(y,612,48))

    # Lower the pectoral plate towards the axilla and taper into a nearly vertical abdomen.
    front = ramp(z,-57,75)*trunk*ramp(y,340,440)
    depth = profile(y,[440,525,578,620,660,700,721,747,778,800,829,848],
                      [0,6,2,-3,-13,-12,-12,-20,-27,-28,-10,0])
    pec = 5*bell(a,46,27)*bell(y,755,31)+4*bell(a,0,13)*bell(y,747,54)
    pec -= 4*bell(a,21,24)*bell(y,729,20)
    delta[:,2] += .001*front*(depth+pec)*(1-ramp(y,820,848))
    drop = (8+5*bell(a,48,30))*bell(y,727,100)+8*bell(y,635,65)
    delta[:,1] -= .001*front*drop*(1-ramp(y,806,842))

    # Reduce the shoulder cap and upper arm around the elbow axis. Preserve the wrist chain.
    arm = ramp(y,655,740)*ramp(a,85,162)*(1-ramp(a,271,353))
    delta[:,1] -= .001*arm*(5+.098*(y-777))
    delta[:,2] -= .001*arm*.13*(z+34)


# //#GPT: round abdomen, lowered belt centre and pectorals, with padding at the neck and shoulders.
def full(p, q):
    x,y,z = p.T
    a = abs(x)
    legs(p,q,True)
    trunk = 1-ramp(a,119,178)
    front = ramp(z,10,75)*trunk
    scale = profile(y,[450,490,540,580,620,655,685,752,800,860],
                      [0,.08,.115,.15,.235,.215,.08,.14,.08,0])
    q[:,0] += x*scale*(1-ramp(a,107,258))
    # Lower the front of the waistband with the belly and retain the rise over the hips.
    center = bell(x,0,98)
    q[:,1] -= (32*bell(y,546,81)+8*bell(y,600,84))*front*center
    surface = profile(y,[458,490,525,545,561,580,610,640,675,700,721,746,798,828],
                        [67,105,143,169,189,205,212,201,170,140,119,109,66,50])
    arc = surface-30*(a/88)**2*bell(y,594,111)
    smooth = ramp(y,500,569)*(1-ramp(y,699,752))*ramp(z,25,76)*(1-ramp(a,65,112))
    q[:,2] += (arc-q[:,2])*.87*smooth
    navel = bell(x,0,10)*bell(y,604,8)*front
    q[:,2] -= 5.2*navel
    q[:,2] += .9*(z-88)*navel
    # Move the original navel dimple together, without stretching its tiny triangles.
    core = 1-ramp(np.hypot(x,y-604),12,27)
    q[:,2] += core*front*(202+1.4*(z-85)-q[:,2])
    pec = bell(a,73,55)*bell(y,743,54)*ramp(z,8,66)*(1-ramp(a,117,166))
    q[:,2] += 32*pec-9*bell(y,711-12*ramp(a,26,90),9)*front
    q[:,1] -= 33*pec
    # Turn the lower contour under the abdomen before the waistband meets the thighs.
    underside = bell(y,569,41)*bell(x,0,66)*ramp(z,19,66)
    q[:,1] -= 19*underside
    q[:,1] += 9*bell(y,511,36)*ramp(z,8,52)*bell(a,42,45)
    q[:,2] -= 36*ramp(y,506,573)*(1-ramp(y,614,700))*ramp(z,-11,68)*(1-ramp(a,52,133))
    # Double chin, kept behind the leading edge of the original jaw.
    chin = bell(x,0,51)*bell(y,829+12*ramp(a,0,56),14)*ramp(z,-12,32)
    q[:,2] += 23*chin
    q[:,1] -= 6*chin
    neck = bell(y,845,43)*(1-ramp(a,55,115))*(1-ramp(y,858,913))
    q[:,0] += .34*x*neck*ramp(a,14,42)
    q[:,0] += 3*np.sign(x)*bell(y,891,22)*ramp(a,31,49)*ramp(z,7,37)
    q[:,2] += 15*neck*ramp(z,-35,31)*(1-ramp(z,46,80))
    # High trapezius is behind the jaw. Keep a rounded cap across the shoulder joint.
    q[:,1] += 31*bell(a,57,65)*bell(y,851,46)*(1-ramp(z,-25,19))*(1-ramp(y,882,915))
    shoulder = bell(a,166,63)*bell(y,797,86)
    q[:,2] += .25*(z+37)*shoulder
    q[:,1] += (.20*(y-793)-11)*shoulder
    arm = ramp(a,142,225)*(1-ramp(a,365,442))*ramp(y,630,732)
    q[:,1] += (.14*(y-781)-9)*arm
    q[:,2] += .13*(z+36)*arm
    # Carry the mass around the hips and soften the outline at the waist.
    flank = ramp(a,65,112)*bell(y,612,64)*(1-ramp(a,126,185))
    q[:,0] += np.sign(x)*flank*(5*bell(y,649,21)-4*bell(y,610,18))
    q[:,2] += 7*bell(a,68,31)*bell(y,724,28)*front
    q[:,1] += 9*bell(a,69,30)*bell(y,722,21)*front


# //#GPT: carry volume past the forearm cutoff without moving the thumb or knuckles.
def fit_wrist(vertices, delta, heavy):
    x,y,z = vertices.T*1000
    a = abs(x)
    _,Y,Z = ((vertices+delta)*1000).T
    # Symmetric cross sections around the slanted forearm in thousandths of height.
    span = [270,320,350,370,380,390,400,410,420,430,440,450,470,493]
    if heavy:
        thickness = [0,-.035,-.056,-.045,.012,.14,.355,.49,.61,.69,.60,.39,.19,0]
        depth = [0,0,-.025,0,.045,.15,.25,.30,.32,.27,.22,.14,.05,0]
    else:
        thickness = [0,-.012,-.02,0,.055,.14,.24,.31,.38,.42,.33,.22,.095,0]
        depth = [0,0,0,.02,.055,.095,.15,.18,.19,.175,.13,.09,.04,0]
    palm = ramp(y,620,690)*(1-ramp(a,429,465)*ramp(z,8,36))*(a<span[-1])
    axis_y = profile(a,[320,370,410,430,450,480],[771,770,778,777,771,757])
    axis_z = profile(a,[320,370,410,430,450,480],[-39,-29,-16,-7,4,14])
    drop = bell(a,407,38)*ramp(a,310,370)*(1-ramp(a,433,484))
    delta[:,1] += .001*palm*((Y-axis_y)*profile(a,span,thickness)-(6 if heavy else 2)*drop)
    delta[:,2] += .001*palm*(Z-axis_z)*profile(a,span,depth)


# //#GPT: round the chest and lower belly, and blend hip volume into the thighs.
def full_contour(vertices, delta):
    x,y,_ = vertices.T*1000
    a = abs(x)
    X,Y,Z = ((vertices+delta)*1000).T
    side = np.sign(x)
    torso = ramp(y,305,440)*(1-ramp(y,795,825))
    front = ramp(Z,10,110)*(1-ramp(a,112,162))*torso
    pec = ramp(abs(X),30,101)*bell(Y,693,73)*front
    delta[:,1] -= .005*pec
    delta[:,2] -= .005*front*bell(Y,687,85)*bell(X,0,84)
    delta[:,2] -= .008*front*bell(Y,507,34)*bell(X,0,84)
    delta[:,2] += .006*front*bell(Y,578,45)*bell(X,0,103)
    delta[:,0] += .008*side*torso*ramp(a,41,108)*bell(y,582,49)*(1-ramp(y,602,658))
    delta[:,2] -= .012*torso*ramp(-Z,56,110)*bell(Y,531,65)
    outer = ramp(a,80,148)*ramp(Y,175,290)*(1-ramp(Y,550,630))
    delta[:,0] += .011*side*outer*bell(Y,431,67)
    delta[:,0] += .009*side*bell(Y,229,94)*ramp(Y,65,136)*(1-ramp(Y,350,450))
    delta[:,2] -= .009*ramp(-Z,45,95)*bell(Y,305,88)*ramp(Y,110,195)*(1-ramp(Y,420,480))



def adjust(v, delta, heavy):
    p = v*1000
    q = (v+delta)*1000
    (full if heavy else lean)(p,q)
    # Keep inserts and the skin touching the eyelids and nasal bridge at the exact base.
    x,y,z = p.T
    fixed = ramp(y,908,921)*ramp(z,17,50)
    return (q-p)*(.001*(1-fixed[:,None]))

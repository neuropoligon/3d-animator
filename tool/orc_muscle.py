"""Directional torso growth for the evolved character, in thousandths of height."""
import numpy as np
from orc_body import ramp, bell
from orc_face import prevent_folds
from orc_proportions import profile


# //#GPT: fan the pectorals from the sternum to the deltoid and carry the lower edge into the ribs.
def sculpt(vertices, delta, full, faces):
    x,y,z = vertices.T*1000
    a = abs(x)
    q = delta*1000
    chest = ramp(y,654,751)
    width = 72+47*chest
    mask = ramp(z,22,82)*(1-ramp(a,width-27,width+16))
    mask *= ramp(y,608,626)*(1-ramp(y,788,819))
    # Depth of the rib cage and abdominal wall, independent of the old radial scale.
    rib = profile(y,[590,615,640,675,705,730,755,780,800,820],
                    [87,91,94,97,100,105,106,95,69,46])
    spread = 75+41*chest
    envelope = rib-27*(a/spread)**2
    # The upper attachment rises towards the shoulder. Keep a shallow sternum groove.
    axis = 744+17*ramp(a,18,113)
    pec = bell(y,axis,38)*ramp(a,0,23)*(1-ramp(a,80,124))
    envelope += 10*pec-8*bell(x,0,10)*bell(y,753,49)
    # Rounded pairs set on a continuous abdominal wall, with a shallower central line.
    for center, peak in ((694,8.5),(660,10),(625,9)):
        envelope += peak*bell(a,22,17)*bell(y,center-3*ramp(a,17,49)+.03*x,14.7)
    envelope -= 3.7*bell(x,0,7)*bell(y,659,57)
    # Retain some local relief without scaling up the creases and the lower shelf.
    growth = 10*bell(y,750,62)+5*bell(y,669,74)
    # Blend off the old concentrated forward push over a broader perimeter.
    front = ramp(z,0,50)*(1-ramp(a,100,159))*ramp(y,568,636)*(1-ramp(y,770,817))
    q[:,2] += front*(growth-q[:,2])
    # Blend more strongly over the rectus than at the attachments on the outside ribs.
    contour = .52+.25*(1-ramp(y,684,720))
    q[:,2] += mask*(contour*(envelope-z)+(1-contour)*growth-q[:,2])
    q[:,2] += 4*bell(a,58,27)*bell(y,707,26)*front
    # Keep the lower pair continuous with the navel and round out the flank.
    q[:,2] += 3*bell(y,604,24)*ramp(z,25,76)*(1-ramp(a,45,91))
    q[:,0] += np.sign(x)*ramp(a,20,90)*bell(a,100,53)*bell(y,714,56)*6
    # //#GPT: round each transverse section from the sternum into the anterior axillary fold.
    arch = bell(y,751,59)*ramp(z,-19,72)*(1-ramp(a,107,158))
    crown = 3.2*bell(a,36,22)*ramp(a,0,20)
    outside = 24*ramp(a,39,106)
    q[:,2] += (crown-outside)*arch
    # Resolve local conflicts with the downward chest motion of the full build.
    center = vertices[faces].mean(1)
    region = faces[(center[:,1]>.58)&(center[:,1]<.84)&(center[:,2]>.015)]
    target = vertices+full+q*.001
    adjusted = q*.001+(prevent_folds(vertices,target,region)-target)
    # Respect the original support of the slider, especially at the face and extremities.
    adjusted[~np.any(delta,axis=1)] = 0
    return adjusted

"""Retarget the four SF3D tests onto the adult HM08 A-pose, keeping its own bind and skin."""
import numpy as np
from scipy.spatial.transform import Rotation, Slerp
from orc_motion import FOLDER, Rig, b, bake, unit, turn
from orc_motion_check import save_tracks, sole
from human_body import ROOT

CLIPS = ('Walk','Run','Punch','Squat')
SIDES = (('Left','.L'),('Right','.R'))


# //#GPT: orient the hand by the metacarpals so that palm roll follows the fist.
def frame(axis, across):
    y = unit(axis)
    z = unit(np.cross(across,y))
    return np.stack([np.cross(y,z),y,z],axis=1)


# //#GPT: world-space direction matching converts T to A and handles split arm and leg chains.
def mapping(src, dst):
    table = {}
    def copy(key, name, align=np.eye(3)):
        table[dst.index[key]] = src.index[name],align
    for target,source in [('root','Hips'),('spine05','Spine'),('spine03','Spine1'),
                          ('spine01','Spine2'),('neck01','Neck'),('head','Head')]:
        copy(target,source)
    for side,suffix in SIDES:
        def point(name):
            return dst.rest[dst.index[name+suffix]].astype(float)
        def original(name):
            return src.rest[src.index[side+name]].astype(float)
        def limb(start,end,source,tip):
            align = turn(point(start)-point(end),original(source)-original(tip))
            copy(start+suffix,side+source,align)
        limb('upperleg01','lowerleg01','UpLeg','Leg')
        limb('lowerleg01','foot','Leg','Foot')
        copy('foot'+suffix,side+'Foot')
        for n in range(1,6):
            copy(f'toe{n}-1'+suffix,side+'ToeBase')
        copy('clavicle'+suffix,side+'Shoulder')
        limb('upperarm01','lowerarm01','Arm','ForeArm')
        limb('lowerarm01','wrist','ForeArm','Hand')
        human = frame(point('finger3-1')-point('wrist'),point('finger2-1')-point('finger5-1'))
        donor = frame(original('HandMiddle1')-original('Hand'),original('HandIndex1')-original('HandPinky1'))
        align = donor@human.T
        copy('wrist'+suffix,side+'Hand',align)
        for digit,source in enumerate(('Thumb','Index','Middle','Ring','Pinky'),1):
            for segment in range(1,4):
                copy(f'finger{digit}-{segment}'+suffix,side+'Hand'+source+str(segment),align)
    return table


# //#GPT: solve the two human leg segments against a stationary ankle in a deep squat.
def plant(rig,rot,root):
    for _,suffix in SIDES:
        hip,knee,foot = [rig.index[k+suffix] for k in ('upperleg01','lowerleg01','foot')]
        pos,world = rig.fk(rot,root)
        target = rig.rest[foot].astype(float)
        upper,lower = np.linalg.norm(np.diff(rig.rest[[hip,knee,foot]],axis=0),axis=1)
        axis = unit(target-pos[hip])
        dist = np.linalg.norm(target-pos[hip])
        along = (upper**2-lower**2+dist**2)/(2*dist)
        guide = np.array([np.sign(target[0])*.42,0,1.])
        pole = unit(guide-axis*(axis@guide))
        bend = pos[hip]+axis*along+pole*np.sqrt(max(0,upper**2-along**2))
        for joint,child,goal in ((hip,knee,bend),(knee,foot,target)):
            pos,world = rig.fk(rot,root)
            delta = turn(pos[child]-pos[joint],goal-pos[joint])
            rot[joint] = world[rig.parents[joint]].T@delta@world[joint]
        _,world = rig.fk(rot,root)
        rot[foot] = world[rig.parents[foot]].T@rig.bind[foot]


# //#GPT: rescale root motion about the hips and retain the donor's airborne phase.
def retarget(src,dst,name,table):
    time,offset,local = src.motion(src.g,name)
    rotations = np.tile(dst.local,(len(time),1,1,1))
    roots = np.empty_like(offset)
    for j,(m,o) in enumerate(zip(local,offset)):
        pos,world = src.fk(m,o)
        delta = world@src.bind.transpose(0,2,1)
        current = np.empty_like(dst.local)
        for i in range(len(current)):
            parent = current[dst.parents[i]] if i else np.eye(3)
            if i in table:
                source,align = table[i]
                current[i] = delta[source]@align@dst.bind[i]
                rotations[j,i] = parent.T@current[i]
            else:
                current[i] = parent@dst.local[i]
        center = pos[[1,6]].mean(0)
        hip = dst.rest[[dst.index['upperleg01.L'],dst.index['upperleg01.R']]].mean(0)
        roots[j] = (center-src.rest[[1,6]].mean(0))*1.78 + hip - delta[0]@(hip-dst.rest[0])
        if name=='Squat':
            roots[j,1] = dst.rest[0,1]-.025+(o[1]-offset[0,1])*1.78
            plant(dst,rotations[j],roots[j])
    altitude = np.maximum(0,sole(src,offset,local))*1.78 if name=='Run' else np.zeros(len(time))
    if name in ('Walk','Run'):
        # Sample the heel-to-toe roll between donor keys before solving vertical contact.
        ticks = np.linspace(time[0],time[-1],1+3*(len(time)-1))
        rotations = np.stack([Slerp(time,Rotation.from_matrix(track))(ticks).as_matrix()
                              for track in rotations.transpose(1,0,2,3)],axis=1)
        roots = np.stack([np.interp(ticks,time,x) for x in roots.T],axis=1)
        altitude = np.interp(ticks,time,altitude)
        time = ticks
    roots[:,1] += altitude-sole(dst,roots,rotations)+.00065
    if name=='Walk':
        # The supporting foot changes at a different instant on the longer human legs.
        # Add keys only where a linear pelvis track misses that change of contact.
        for _ in range(3):
            mid = (time[:-1]+time[1:])*.5
            motion = [Slerp(time,Rotation.from_matrix(track)) for track in rotations.transpose(1,0,2,3)]
            mid_pose = np.stack([channel(mid).as_matrix() for channel in motion],axis=1)
            mid_root = (roots[:-1]+roots[1:])*.5
            height = sole(dst,mid_root,mid_pose)
            fix = abs(height-.00065)>.0005
            if not np.any(fix):
                break
            mid_root[:,1] += .00065-height
            stamps = np.r_[time,mid[fix]]
            order = np.argsort(stamps)
            time = stamps[order]
            rotations = np.concatenate([rotations,mid_pose[fix]])[order]
            roots = np.vstack([roots,mid_root[fix]])[order]
    return time,roots,rotations


# //#GPT: animations for the editor remain separate from the neutral, downloadable body template.
def build():
    src = Rig(b.GLB(FOLDER/'orc_motion.glb'))
    g = b.GLB(ROOT/'male.glb')
    dst = Rig(g)
    table = mapping(src,dst)
    for name in CLIPS:
        t,root,rot = retarget(src,dst,name,table)
        assert np.isfinite(rot).all() and np.isfinite(root).all()
        # Reserve translations in each clip for baking per-build shoulder clearance on export.
        arms = [dst.index['upperarm01'+suffix] for _,suffix in SIDES]
        bake(g,dst,name,t,root,rot,{i:np.tile(dst.offset[i],(len(t),1)) for i in arms})
        print(name,len(t),float(t[-1]))
    g.save(ROOT/'male_motion.glb')
    save_tracks(g,ROOT/'human_clips.glb')


if __name__=='__main__':
    build()

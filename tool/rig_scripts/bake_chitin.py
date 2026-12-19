"""Bake integrated chitin plates in the UV space of the animated SF3D giant.
Run with giant.glb, the 300 cm hitin scan and the output asset directory.
"""
import argparse
import base64
import io
import json
from pathlib import Path
import struct

import cv2
import numpy as np
from PIL import Image

from fit_giant_relief import mesh, smooth, unit, dot


def albedo(path):
    raw = path.read_bytes()
    size = struct.unpack_from('<I', raw, 12)[0]
    doc = json.loads(raw[20:20+size])
    prim = doc['meshes'][0]['primitives'][0]
    pbr = doc['materials'][prim['material']]['pbrMetallicRoughness']
    image = doc['textures'][pbr['baseColorTexture']['index']]['source']
    v = doc['bufferViews'][doc['images'][image]['bufferView']]
    start = 28+size+v['byteOffset']
    tex = Image.open(io.BytesIO(raw[start:start+v['byteLength']])).convert('RGB')
    acc = doc['accessors'][prim['attributes']['TEXCOORD_0']]
    start = 28+size+doc['bufferViews'][acc['bufferView']]['byteOffset']+acc.get('byteOffset',0)
    return tex,np.frombuffer(raw,'<f4',acc['count']*2,start).reshape(-1,2)


# //#GPT: sample the same continuous plate field for geometry, normals and UVs.
# The lower margins overlap visually without opening gaps in the skin.
def shell(p):
    x,y,z = p.T
    x = abs(x)
    h,light = np.zeros_like(x),np.zeros_like(x)
    def plate(distance, mask, width=.012, height=.006):
        edge = np.exp(-(distance/.0022)**2)
        rim = np.exp(-((distance-.003)/.0027)**2)
        inside = smooth(distance,-.003,.005)*(1-smooth(distance,width,width*3.1))
        h[:] += mask*height*(inside-.26*edge)
        light[:] += mask*(.15*inside+.38*rim-.72*edge-.26*np.exp(-((distance+.003)/.0038)**2))
    forward = smooth(z,.004,.046)
    chest = 1-smooth(x,.075,.132)
    for k in range(4):
        border = .578+.038*k+.17*x+1.25*x*x
        plate(y-border,forward*chest*smooth(y,.57,.60),.012,.0065)
    # Let the central plates bridge the softer abdominal grooves.
    front = smooth(z,.028,.051)*chest*smooth(y,.578,.609)*(1-smooth(y,.712,.748))
    h += front*(.005+.56*(.074+.085*(y-.66)-2.15*x*x-z))
    plate(y-(.733+3.4*(x-.045)**2),forward*(1-smooth(x,.09,.121)),.023,.008)
    # Domed shoulders with a tapered leading lip over the biceps.
    for sign in [1,-1]:
        cap = np.hypot((x-.146)/.079,(y-.855+.13*(x-.14))/.052)
        plate((1-cap)*.05,smooth(sign*(z+.026),-.016,.028)*smooth(x,.066,.094),.019,.009)
        for k in range(2):
            slit = x-(.237+.061*k)-.61*(y-.789)+5.7*(y-.795)**2
            plate(-slit,smooth(sign*(z+.036),-.018,.019)*smooth(x,.172,.209)*smooth(y,.67,.734),.016,.0045)
    plate(.362-x-.26*(y-.80),smooth(x,.29,.315)*smooth(y,.67,.737),.021,.005)
    # Opposing scallops wrap around the quadriceps and calves.
    thigh = smooth(y,.34,.39)*(1-smooth(y,.536,.567))
    for k in range(3):
        curve = y-(.372+.061*k)+.72*(x-.099)-3.4*(x-.10)**2
        plate(curve,thigh*smooth(x,.012,.055),.016,.0065)
    knee = .037-np.hypot(x-.098,(y-.343)*.83)
    plate(knee,smooth(z,-.015,.026),.019,.006)
    lower = smooth(y,.111,.16)*(1-smooth(y,.277,.327))
    for k in range(3):
        curve = y-(.15+.053*k)-.82*np.sqrt((x-.122)**2+.00008)
        plate(curve,lower,.017,.0055)
    for k in range(4):
        plate(y-.605-k*.051-.42*x,(1-smooth(z,-.067,-.014))*(1-smooth(x,.086,.14)),.017,.006)
    # Keep eyelids, eye inserts, lips and ear tips outside the forehead mask.
    for k in range(2):
        plate(y-.949-.023*k-.41*x,forward*(1-smooth(x,.036,.061)),.01,.0036)
    return h, light*.84


# //#GPT: rasterize the pilot UVs in bind space. Evaluate curved seams per texel
# so the edge is continuous across texture islands and sparse thigh triangles.
def atlas(p,faces,uv,tex,reference):
    side=1536
    canvas=np.zeros((side,side,3),np.float32)
    coords=uv*side-.5
    for tri in faces:
        a,b,c=coords[tri]
        u,v=b-a,c-a
        det=u[0]*v[1]-u[1]*v[0]
        if abs(det)<.01:
            continue
        x0,y0=np.maximum(0,np.ceil(np.minimum(np.minimum(a,b),c)).astype(int))
        x1,y1=np.minimum(side-1,np.maximum(np.maximum(a,b),c).astype(int))
        if x1<x0 or y1<y0:continue
        xx=np.arange(x0,x1+1)[None,:]-a[0]
        yy=np.arange(y0,y1+1)[:,None]-a[1]
        f=(xx*v[1]-yy*v[0])/det
        g=(yy*u[0]-xx*u[1])/det
        i,j=np.where((f>=0)&(g>=0)&(f+g<=1))
        pa,pb,pc=p[tri]
        canvas[i+y0,j+x0]=pa+f[i,j,None]*(pb-pa)+g[i,j,None]*(pc-pa)
    valid=np.any(canvas!=0,axis=2)
    src=np.asarray(tex.resize((side,side))).astype(np.float32)
    baseline=np.asarray(reference)
    tone=np.median(baseline[baseline.max(2)>40],axis=0)*[1.29,1.30,1.36]
    pixels=canvas[valid]
    x,y,z=pixels.T
    _,shade=shell(pixels)
    skin=src[valid]
    luminance=np.clip(skin.mean(1)/127,.46,1.26)
    grain=np.random.default_rng(8).normal(0,.026,len(y))
    fibre=.032*np.sin(1040*x+741*y+140*np.sin(9*z))
    result=tone*((1+shade+grain+fibre)*luminance)[:,None]
    belt=smooth(y,.469,.487)*(1-smooth(y,.55,.573))*(1-smooth(abs(x),.104,.145))
    belt*=1-smooth(skin[:,1],80,109)
    out=np.zeros_like(src,dtype=np.uint8)
    out[valid]=np.clip(result*(1-belt[:,None])+skin*belt[:,None],0,255)
    for _ in range(8):
        out=np.where(valid[:,:,None],out,cv2.dilate(out,None))
        valid=out.max(2)>0
    return Image.fromarray(out)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ['giant','reference','out']:
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    p,faces,n=mesh(args.giant)
    ref=mesh(args.reference)[0]
    assert len(p)==28270 and 1.18<np.ptp(ref[:,0])<1.22
    tex,uv=albedo(args.giant)
    colour=atlas(p,faces,uv,tex,albedo(args.reference)[0])
    colour.save(args.out/'chitin.jpg',quality=92,optimize=True)
    # Use a welded surface normal for the displacement direction on UV borders.
    _,inv=np.unique(p.round(5),axis=0,return_inverse=True)
    inv=inv.reshape(-1)
    nn=np.zeros((inv.max()+1,3))
    np.add.at(nn,inv,n)
    height,_=shell(p)
    delta=unit(nn)[inv]*height[:,None]
    axes=np.eye(3)*.0009
    grad=np.stack([(shell(p+v)[0]-shell(p-v)[0])/.0018 for v in axes],axis=1)
    grad-=n*dot(n,grad)[:,None]
    shading=unit(n-.54*grad)-n
    def cross(pts):
        a,b,c=pts[faces].transpose(1,0,2)
        return np.cross(b-a,c-a)
    raw=cross(p)
    for _ in range(30):
        bad=dot(cross(p+delta),raw)<.18*dot(raw,raw)
        if not bad.any():break
        delta[np.isin(inv,inv[faces[bad]])]*=.72
    assert not bad.any()
    ids=np.where((np.linalg.norm(delta,axis=1)>.00001)|(np.linalg.norm(shading,axis=1)>.002))[0]
    data=np.column_stack([ids,np.rint(delta[ids]*500000),np.rint(shading[ids]*16000)])
    assert np.abs(data).max()<32768
    packed=base64.b64encode(data.astype('<i2').tobytes()).decode()
    (args.out/'chitin.json').write_text(json.dumps({'count':len(p),'samples':packed})+'\n',encoding='utf-8')
    print(len(ids),'plated vertices, target span at 300 cm',np.ptp(ref[:,0])*3)


if __name__=='__main__':
    main()

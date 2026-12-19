"""Build the adult male SF3D trial from pinned MakeHuman CC0 data. Run with --fetch once."""
import argparse
import json
from pathlib import Path
from urllib.request import urlopen
import numpy as np
from scipy.spatial.transform import Rotation
from body_morph import GLB, vnormals
from human_sculpt import refine, sculpt, validate

ROOT = Path(__file__).resolve().parents[1]/'work/body_morph/human'
SRC = ROOT/'source'
REV = 'a8bc2d54ff0ac92e78ff71431b1023eda42bf482'
ORIGIN = 'https://github.com/makehumancommunity/makehuman'
NAMES = ['lean','athletic','muscle','full','strong','wiry','regular']
LIMBS = ['upperarm','lowerarm','upperleg','lowerleg']


# //#GPT: vendor only the CC0 asset data used by this profile, never executable code.
def fetch():
    files = ['3dobjs/base.obj','eyes/low-poly/low-poly.obj','eyes/low-poly/low-poly.mhclo',
             'eyes/materials/brown_eye.png','rigs/default.mhskel','rigs/default_weights.mhw',
             'targets/macrodetails/caucasian-male-young.target','targets/head/head-fat-incr.target']
    for pair in ('min-min','max-average','max-max','min-max','max-min'):
        size,weight = pair.split('-')
        files.append(f'targets/macrodetails/universal-male-young-{size}muscle-{weight}weight.target')
    for side in ['l','r']:
        for name in LIMBS+['upperarm-shoulder']:
            files.append(f'targets/armslegs/{side}-{name}-muscle-incr.target')
    for name in ['muscle-pectoral','muscle-dorsi','vshape']:
        files.append(f'targets/torso/torso-{name}-incr.target')
    SRC.mkdir(exist_ok=True,parents=True)
    for path in ['LICENSE.ASSETS.md']+['makehuman/data/'+p for p in files]:
        dest = SRC/Path(path).name
        if not dest.exists():
            with urlopen(f'https://raw.githubusercontent.com/makehumancommunity/makehuman/{REV}/{path}',timeout=45) as f:
                dest.write_bytes(f.read())


# //#GPT: strip helper cages and resolve UV splits only after computing the morph normals.
def obj(name):
    verts,uv,faces = [],[],[]
    active = True
    for line in (SRC/name).read_text(encoding='utf-8').splitlines():
        if line.startswith('g '):
            active = line.strip()=='g body'
        elif line.startswith('v '):
            verts.append(line.split()[1:])
        elif line.startswith('vt '):
            uv.append(line.split()[1:3])
        elif active and line.startswith('f '):
            corners = [entry.split('/')[:2] for entry in line.split()[1:]]
            for j in range(2,len(corners)):
                faces.append([corners[0],corners[j-1],corners[j]])
    tex = np.array(uv,float)
    tex[:,1] = 1-tex[:,1]
    return np.array(verts,float), tex, np.array(faces,int)-1


# //#GPT: distinct lean/muscular and heavy/muscular endpoints retain their respective waist profiles.
def forms(base):
    def delta(name):
        values = np.loadtxt(SRC/(name+'.target'))
        d = np.zeros_like(base)
        d[values[:,0].astype(int)] = values[:,1:]
        return d
    def macro(size,weight):
        return delta('universal-male-young-'+size+'muscle-'+weight+'weight')
    plain = base+delta('caucasian-male-young')
    mass = macro('max','max')
    tone = macro('max','average')
    fat = macro('min','max')
    limbs = sum(delta(f'{s}-{part}-muscle-incr') for s in 'lr' for part in LIMBS+['upperarm-shoulder'])
    chest = delta('torso-muscle-pectoral-incr')
    back = delta('torso-muscle-dorsi-incr')+delta('torso-vshape-incr')
    head = delta('head-fat-incr')
    lean = .74*macro('min','min')+.21*macro('max','min')
    athlete = .75*tone+.25*mass+.25*limbs+.24*chest+.15*back
    builder = mass+.75*limbs+.41*chest+.42*back
    heavy = fat+.45*head
    strong = .57*fat+.76*mass+.58*limbs+.30*chest+.22*back+.20*head
    wiry = macro('max','min')+.25*limbs+.11*chest
    points = np.stack([plain,*(plain+d for d in (lean,athlete,builder,heavy,strong,wiry))])
    points[:,:,1] -= points[:,:13380,1].min(axis=1)[:,None]
    return points*.1


# //#GPT: preserve the default MakeHuman hierarchy and its vertex weights in a single neutral bind pose.
def skeleton(g,rest,ids):
    rig = json.loads((SRC/'default.mhskel').read_bytes())
    bones = rig['bones']
    names = []
    def visit(name):
        names.append(name)
        for child,bone in bones.items():
            if bone['parent']==name:
                visit(child)
    visit('root')
    assert len(names)==len(bones)
    transforms = {}
    nodes = g.j['nodes']
    for name in names:
        bone = bones[name]
        head,tail = (rest[rig['joints'][bone[k]]].mean(0) for k in ('head','tail'))
        y = (tail-head)/np.linalg.norm(tail-head)
        z = np.cross([1,0,0] if abs(y[0])<.98 else [0,0,1],y)
        z /= np.linalg.norm(z)
        mat = np.eye(4)
        mat[:3,:3] = np.stack([np.cross(y,z),y,z],axis=1)
        mat[:3,3] = head
        parent = bone['parent']
        local = np.linalg.inv(transforms[parent])@mat if parent else mat
        transforms[name] = mat
        if parent:
            nodes[names.index(parent)].setdefault('children',[]).append(len(nodes))
        nodes.append(dict(name=name,translation=local[:3,3].tolist(),
                          rotation=Rotation.from_matrix(local[:3,:3]).as_quat().tolist()))
    ibm = np.linalg.inv(np.array(list(transforms.values()))).transpose(0,2,1).astype('<f4')
    g.j['accessors'].append(dict(type='MAT4',componentType=5126,count=len(names),bufferView=g.add_buffer_view(ibm)))
    g.j['skins'] = [dict(joints=list(range(len(names))),skeleton=0,inverseBindMatrices=len(g.j['accessors'])-1)]
    weights = np.zeros((len(rest),len(names)))
    for name,rows in json.loads((SRC/'default_weights.mhw').read_bytes())['weights'].items():
        if rows:
            i,w = np.array(rows).T
            weights[i.astype(int),names.index(name)] = w
    for label,sign in [('L',1),('R',-1)]:
        eye = ids[sign*rest[ids,0]>0]
        weights[eye] = 0
        weights[eye,names.index('eye.'+label)] = 1
    joints = np.argsort(-weights,axis=1)[:,:4]
    amount = np.take_along_axis(weights,joints,axis=1)
    return joints,amount/np.maximum(amount.sum(1,keepdims=True),1e-8)

# //#GPT: keep a solid dark waistband. A skin-coloured stripe looks like a split during flexion.
def surface(g):
    import io
    from PIL import Image
    colors = np.full((1024,4,3),[201,151,117],dtype=np.uint8)
    colors[304:830] = [40,55,72]
    colors[304:316] = [24,36,49]
    colors[794:830] = [22,34,47]
    buf = io.BytesIO()
    Image.fromarray(colors).save(buf,format='PNG')
    mats = []
    for i,(name,data) in enumerate([('Training kit',buf.getvalue()),('Eyes',(SRC/'brown_eye.png').read_bytes())]):
        g.j.setdefault('images',[]).append(dict(bufferView=g.add_buffer_view(np.frombuffer(data,'u1')),mimeType='image/png'))
        g.j.setdefault('textures',[]).append(dict(source=i))
        mats.append(dict(name=name,pbrMetallicRoughness=dict(baseColorTexture=dict(index=i,texCoord=0),
                                                             roughnessFactor=.76 if not i else .32,metallicFactor=0)))
    g.j['materials'] = mats


# //#GPT: keep the original UVs available for future skin materials.
def primitive(g,points,uv,faces,rig,material):
    joints,weights = rig
    pairs,indices = np.unique(faces.reshape(-1,2),axis=0,return_inverse=True)
    ids,tex = pairs.T
    assert np.allclose(weights[ids].sum(1),1)
    def integers(data,kind,target):
        index = len(g.j['accessors'])
        g.j['accessors'].append(dict(type=kind,count=len(data),componentType=5123,
            bufferView=g.add_buffer_view(data.astype('<u2'),target)))
        return index
    pos = points[0,ids]
    normals = [vnormals(p,faces[:,:,0])[0][ids] for p in points]
    attrs = dict(POSITION=g.add_accessor(pos,True),NORMAL=g.add_accessor(normals[0]),
                 TEXCOORD_0=g.add_accessor(uv[tex]),JOINTS_0=integers(joints[ids],'VEC4',34962),
                 WEIGHTS_0=g.add_accessor(weights[ids]))
    if material==0:
        u = np.where(abs(pos[:,0])<.28,np.clip((pos[:,1]-.57)/.53,.03,.97),.97)
        attrs['TEXCOORD_1'] = attrs['TEXCOORD_0']
        attrs['TEXCOORD_0'] = g.add_accessor(np.stack([.5+pos[:,0]*.7,u],axis=1))
    targets = [dict(POSITION=g.add_accessor(p[ids]-pos,True),NORMAL=g.add_accessor(n-normals[0]))
               for p,n in zip(points[1:],normals[1:])]
    zero = np.zeros_like(pos)
    targets.append(dict(POSITION=g.add_accessor(zero,True),NORMAL=g.add_accessor(zero)))
    return dict(attributes=attrs,indices=integers(indices.ravel(),'SCALAR',34963),material=material,targets=targets)


# //#GPT: publish only after validation so the editor never fetches a partially written GLB.
def build():
    g = GLB.__new__(GLB)
    g.bin = bytearray()
    g.j = dict(asset=dict(version='2.0',generator='SF3D',copyright='MakeHuman core assets CC0 1.0, '+ORIGIN),
               nodes=[],buffers=[{}],accessors=[],bufferViews=[],scene=0)
    base,uv,faces = obj('base.obj')
    points = forms(base)
    rows = (SRC/'low-poly.mhclo').read_text(encoding='utf-8').split('verts 0')[1]
    eye_ids = np.fromstring(rows,sep=' ',dtype=int)
    rig = skeleton(g,points[0],eye_ids)
    surface(g)
    skin,tex,tri,weights = refine(points,uv,faces,rig)
    sculpt(skin)
    validate(skin,tri)
    body = primitive(g,skin,tex,tri,weights,0)
    _,eye_uv,eye_faces = obj('low-poly.obj')
    eye_faces[:,:,0] = eye_ids[eye_faces[:,:,0]]
    eyes = primitive(g,points,eye_uv,eye_faces,rig,1)
    g.j['meshes'] = [dict(name='Male',primitives=[body,eyes],weights=[0.]*len(NAMES),extras=dict(targetNames=NAMES))]
    g.j['scenes'] = [dict(nodes=[0,len(g.j['nodes'])])]
    g.j['nodes'].append(dict(name='Male',mesh=0,skin=0))
    assert np.isfinite(points).all()
    g.save(ROOT/'male.tmp')
    (ROOT/'male.tmp').replace(ROOT/'male.glb')
    print('male.glb',len(g.j['skins'][0]['joints']),'joints',NAMES)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fetch',action='store_true')
    if parser.parse_args().fetch:
        fetch()
    build()

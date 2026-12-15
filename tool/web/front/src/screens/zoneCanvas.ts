import * as T from 'three';
import { mirrorLookup, reliefLookup, type Brush } from './zoneSelection';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';

export const palette = ['#ffffff','#76aaff','#f0a24f','#48dcb5','#ff6397'];
export interface ZoneData {
  mesh: string; revision: string; stale: boolean; sizes: Record<string,number>;
  labels: Record<string,number[]>; error?: string;
}
type Surface = { key: string; mesh: T.Mesh; pos: T.BufferAttribute; edges: Set<number>[];
  colors: T.BufferAttribute; labels: Uint8Array };
type Edit = Map<Surface,Map<number,number>>;

//#GPT: traverse only connected triangles near the first visible face, including UV twins.
function adjacency(pos: T.BufferAttribute, index: T.BufferAttribute) {
  const edges = Array.from({length:pos.count},()=>new Set<number>());
  const twins = new Map<string,number>();
  const link=(a:number,b:number)=>{edges[a].add(b); edges[b].add(a);};
  for(let i=0;i<pos.count;i++){
    const key=[pos.getX(i),pos.getY(i),pos.getZ(i)].map(x=>Math.round(x*1e6)).join('/');
    const other=twins.get(key);
    if(other!==undefined) link(i,other); else twins.set(key,i);
  }
  for(let i=0;i<index.count;i+=3){
    const a=index.getX(i),b=index.getX(i+1),c=index.getX(i+2);
    link(a,b); link(b,c); link(c,a);
  }
  return edges;
}

//#GPT: paint the fitted item in rest space without changing its original materials or skeleton.
export function zoneCanvas(host: HTMLDivElement, url:string, data:ZoneData,
  brush:Brush, changed:(count:number,undo:boolean)=>void,
  ready:()=>void, failed:()=>void) {
  const scene=new T.Scene(), camera=new T.PerspectiveCamera(36,1,.001,100);
  const renderer=new T.WebGLRenderer({antialias:true});
  renderer.setPixelRatio(Math.min(window.devicePixelRatio,2));
  renderer.setClearColor(0x232933);
  const canvas=renderer.domElement;
  host.append(canvas);
  const controls=new OrbitControls(camera,canvas);
  controls.zoomToCursor=true;
  controls.mouseButtons={LEFT:null,MIDDLE:T.MOUSE.PAN,RIGHT:T.MOUSE.ROTATE};
  const light=new T.DirectionalLight(0xffffff,2);
  light.position.set(1,2,3);
  scene.add(light,new T.HemisphereLight(0xffffff,0xb7bdca,1.8));
  const surfaces=new Map<T.Object3D,Surface>(), resources=new Set<{dispose:()=>void}>();
  const history:Edit[]=[];
  let mirror: ReturnType<typeof mirrorLookup<Surface>>|undefined;
  const relief=new Map<Surface,ReturnType<typeof reliefLookup>>();
  const colors=palette.map(c=>new T.Color(c));
  let stroke:Edit|null=null, comparing=false, disposed=false, count=0;
  const draw=()=>{ if(!disposed) renderer.render(scene,camera); };
  controls.addEventListener('change',draw);
  const resize=new ResizeObserver(()=>{
    const w=host.clientWidth,h=host.clientHeight;
    if(!w||!h)return;
    renderer.setSize(w,h); camera.aspect=w/h; camera.updateProjectionMatrix(); draw();
  });
  resize.observe(host);
  const cursor=document.createElement('div');
  cursor.style.cssText='position:absolute;pointer-events:none;border:2px solid;border-radius:50%;display:none;transform:translate(-50%,-50%);box-shadow:0 0 2px #111';
  host.append(cursor);
  const update=()=>{changed(count,history.length>0);draw();};
  const disposeResources=()=>{resources.forEach(obj=>obj.dispose());resources.clear();};
  const reset=()=>{
    const bounds=new T.Box3();
    surfaces.forEach(s=>bounds.expandByObject(s.mesh));
    const radius=bounds.getBoundingSphere(new T.Sphere()).radius||1;
    bounds.getCenter(controls.target);
    camera.near=radius*.001;camera.far=radius*100;
    const size=bounds.getSize(new T.Vector3());
    const distance=size.z*.5+.56*Math.max(size.y,size.x/camera.aspect)/Math.tan(camera.fov*Math.PI/360);
    camera.position.copy(controls.target).add(new T.Vector3(0,0,distance));
    camera.updateProjectionMatrix();controls.update();draw();
  };
  new GLTFLoader().loadAsync(url).then(gltf=>{
    gltf.scene.updateMatrixWorld(true);
    gltf.scene.traverse(obj=>{
      if(!(obj instanceof T.Mesh))return;
      resources.add(obj.geometry);
      for(const m of [obj.material].flat()){
        resources.add(m);
        for(const v of Object.values(m))if(v instanceof T.Texture)resources.add(v);
      }
      if(disposed || !(obj instanceof T.SkinnedMesh))return;
      const ref=gltf.parser.associations.get(obj) as {meshes:number;primitives:number}|undefined;
      const key=ref?.meshes+':'+ref?.primitives;
      if(!data.sizes[key])return;
      const geo=new T.BufferGeometry();
      resources.add(geo);
      const pos=new T.BufferAttribute(new Float32Array(data.sizes[key]*3),3);
      if(obj.geometry.attributes.position.count!==pos.count || !obj.geometry.index)throw Error();
      const p=new T.Vector3();
      for(let i=0;i<pos.count;i++){
        p.fromBufferAttribute(obj.geometry.attributes.position,i).applyMatrix4(obj.matrixWorld);
        pos.setXYZ(i,p.x,p.y,p.z);
      }
      geo.setAttribute('position',pos);geo.setIndex(obj.geometry.index);
      if(obj.geometry.attributes.uv)geo.setAttribute('uv',obj.geometry.attributes.uv);
      geo.computeVertexNormals();
      const labels=new Uint8Array(data.labels[key]??pos.count);
      const tint=new T.BufferAttribute(new Float32Array(pos.count*3),3);
      for(let i=0;i<pos.count;i++){
        colors[labels[i]].toArray(tint.array,3*i);
        if(labels[i])count++;
      }
      geo.setAttribute('color',tint);
      const mat=new T.MeshStandardMaterial({map:obj.material.map??null,side:T.DoubleSide,vertexColors:true});
      mat.onBeforeCompile=shader=>{
        shader.fragmentShader=shader.fragmentShader.replace('#include <color_fragment>',
          'diffuseColor.rgb = mix(vColor.rgb, diffuseColor.rgb, smoothstep(0.0,0.12,min(vColor.r,min(vColor.g,vColor.b))-0.88));');
      };
      resources.add(mat);
      const mesh=new T.Mesh(geo,mat);
      scene.add(mesh);
      surfaces.set(mesh,{key,mesh,pos,edges:adjacency(pos,obj.geometry.index),colors:tint,labels});
    });
    if(disposed){disposeResources();return;}
    if(surfaces.size!==Object.keys(data.sizes).length)throw Error();
    camera.aspect=host.clientWidth/Math.max(1,host.clientHeight);
    reset();ready();update();
  }).catch(()=>{if(!disposed)failed();});
  const ray=new T.Raycaster(), point=new T.Vector3();
  const set=(s:Surface,i:number,value:number)=>{
    count+=Number(value!==0)-Number(s.labels[i]!==0);
    s.labels[i]=value;colors[value].toArray(s.colors.array,i*3);s.colors.needsUpdate=true;
  };
  //#GPT: record both sides in one edit so undo restores the exact former labels.
  const mark=(s:Surface,i:number)=>{
    if(!stroke||s.labels[i]===brush.role)return;
    if(!stroke.has(s))stroke.set(s,new Map());
    const edits=stroke.get(s)!;
    if(!edits.has(i))edits.set(i,s.labels[i]);
    set(s,i,brush.role);
  };
  const paint=(s:Surface,i:number)=>{
    mark(s,i);
    if(!brush.mirror)return;
    mirror??=mirrorLookup([...surfaces.values()]);
    const match=mirror(s,i);
    if(!match)return;
    const [other,j]=match;
    mark(other,j);
    const v=new T.Vector3().fromBufferAttribute(other.pos,j);
    for(const k of other.edges[j])if(point.fromBufferAttribute(other.pos,k).distanceToSquared(v)<1e-12)mark(other,k);
  };
  const stamp=(e:PointerEvent)=>{
    const rect=canvas.getBoundingClientRect(),x=e.clientX-rect.left,y=e.clientY-rect.top;
    const radius=brush.radius*(brush.relief?3:1);
    Object.assign(cursor.style,{display:'block',left:x+'px',top:y+'px',width:radius*2+'px',
      height:radius*2+'px',borderColor:palette[brush.role]});
    if(comparing){cursor.style.display='none';return;}
    if(!stroke||(brush.relief&&e.type!=='pointerdown'))return;
    ray.setFromCamera(new T.Vector2(x/rect.width*2-1,1-y/rect.height*2),camera);
    const hit=ray.intersectObjects([...surfaces.keys()],false)[0];
    if(!hit?.face)return;
    const s=surfaces.get(hit.object)!;
    const r=2*hit.distance*Math.tan(camera.fov*Math.PI/360)*radius/rect.height;
    if(brush.relief&&hit.faceIndex!=null){
      if(!relief.has(s))relief.set(s,reliefLookup(s));
      for(const i of relief.get(s)!(hit.faceIndex,hit.point,r,brush.angle))paint(s,i);
      draw();return;
    }
    const dist=(i:number)=>point.fromBufferAttribute(s.pos,i).distanceToSquared(hit.point);
    const seeds=[hit.face.a,hit.face.b,hit.face.c].sort((a,b)=>dist(a)-dist(b));
    const todo=seeds.filter(i=>dist(i)<=r*r);
    if(!todo.length)todo.push(seeds[0]);
    const seen=new Set(todo);
    while(todo.length){
      const i=todo.pop()!;
      paint(s,i);
      for(const j of s.edges[i])if(!seen.has(j)&&(dist(j)<=r*r ||
        point.fromBufferAttribute(s.pos,j).distanceToSquared(new T.Vector3().fromBufferAttribute(s.pos,i))<1e-12)){
        seen.add(j);todo.push(j);
      }
    }
    draw();
  };
  const finish=()=>{
    if(stroke?.size){history.push(stroke);if(history.length>50)history.shift();}
    stroke=null;update();
  };
  canvas.onpointerdown=e=>{
    if(e.button!==0||!surfaces.size)return;
    canvas.setPointerCapture(e.pointerId);stroke=new Map();stamp(e);
  };
  canvas.onpointermove=stamp;
  canvas.onpointerup=canvas.onpointercancel=canvas.onlostpointercapture=finish;
  canvas.onpointerleave=()=>{cursor.style.display='none';};
  return {
    reset,
    //#GPT: preview only previously unpainted vertices as one reversible edit.
    suggest(rows:Record<string,number[]>){
      stroke=new Map();
      let added=0;
      surfaces.forEach(s=>{
        const edits=new Map<number,number>();
        rows[s.key]?.forEach((value,i)=>{
          if(value&&!s.labels[i]){edits.set(i,0);set(s,i,value);added++;}
        });
        if(edits.size)stroke!.set(s,edits);
      });
      finish();return added;
    },
    original(show:boolean){
      comparing=show;
      surfaces.forEach(s=>{
        if(show)s.colors.array.fill(1);
        else s.labels.forEach((v,i)=>colors[v].toArray(s.colors.array,i*3));
        s.colors.needsUpdate=true;
      });
      draw();
    },
    undo(){history.pop()?.forEach((edits,s)=>edits.forEach((value,i)=>set(s,i,value)));update();},
    clear(){
      stroke=new Map();
      surfaces.forEach(s=>{
        const edits=new Map<number,number>();
        s.labels.forEach((v,i)=>{if(v){edits.set(i,v);set(s,i,0);}});
        if(edits.size)stroke!.set(s,edits);
      });
      finish();
    },
    labels(){return Object.fromEntries([...surfaces.values()].map(s=>[s.key,Array.from(s.labels)]));},
    dispose(){disposed=true;resize.disconnect();controls.dispose();disposeResources();renderer.dispose();canvas.remove();cursor.remove();}
  };
}

import {useEffect,useState} from 'react';
import {measureHandle,type Handle,type Weapon} from './weaponGrip';
import type {Fit} from './convert';

type Asset={handle:Handle;url:string;bytes:ArrayBuffer};
export type Held={asset:Asset;equipped?:{model:ArrayBuffer;actions:string[]};socket:{translation:number[];extras:{orientation:number[];units:number}};
  carry:{motion:string;id:number;times:Float32Array;values:Float32Array}[];
  tracks:{id:number;times:Float32Array;values:Float32Array}[]};

//#GPT: only refresh the finger overlay when the body or prop changes.
// Reuse the exact bytes that supplied the handle sections for rendering.
export function useWeapon(source?:ArrayBuffer,fit?:Fit,t=1,name?:Weapon,ik=false) {
  const [asset,setAsset]=useState<Asset>();
  const [failed,setFailed]=useState(false);
  const [pose,setPose]=useState<{held:Held;fit:Fit;t:number;ik:boolean}>();
  useEffect(()=>{
    setAsset(undefined);setFailed(false);
    if(!name) return;
    const controller=new AbortController();
    let url:string|undefined;
    void fetch('/grip/'+name+'.glb',{signal:controller.signal}).then(async r=>{
      if(!r.ok) throw Error(String(r.status));
      const bytes=await r.arrayBuffer();
      if(controller.signal.aborted) return;
      const handle=measureHandle(bytes,name);
      url=URL.createObjectURL(new Blob([bytes],{type:'model/gltf-binary'}));
      setAsset({handle,url,bytes});
    }).catch(e=>{if(!controller.signal.aborted) {console.warn('SF3D grip',e);setFailed(true);}});
    return ()=>{controller.abort();if(url)URL.revokeObjectURL(url);};
  },[name]);
  useEffect(()=>{
    setPose(undefined);
    if(!source || !fit || !name || asset?.handle.name!==name) return;
    setFailed(false);
    let worker:Worker|undefined;
    const timer=setTimeout(()=>{
      worker=new Worker(new URL('./grip.worker.ts',import.meta.url),{type:'module'});
      worker.onmessage=({data})=>{
        if(data.error) setFailed(true);
        else setPose({held:{...data,asset},fit,t,ik});
        worker?.terminate();
      };
      worker.onerror=()=>{setFailed(true);worker?.terminate();};
      worker.postMessage({source,fit,t,handle:asset.handle,prop:ik?asset.bytes:undefined});
    },80);
    return ()=>{clearTimeout(timer);worker?.terminate();};
  },[source,fit,asset,t,name,ik]);
  const held=pose && pose.fit===fit && pose.ik===ik && pose.t===t && pose.held.asset.handle.name===name?pose.held:undefined;
  return {held,failed};
}

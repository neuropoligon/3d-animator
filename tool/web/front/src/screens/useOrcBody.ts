import { useEffect, useState } from 'react';
import type { Proportions } from '../components/humanProportions';
import { fileUrl } from '../api';
import { fitOrcRig } from './orcThigh';
import { colourChitin } from '../components/chitinSkin';
import { exportFantasy } from './exportFantasy';
import { exportHuman } from './exportHuman';

//#GPT: share one loader/exporter for independent ready-to-edit GLBs.
export function useBuildAsset(workDir: string, kind:'orc'|'human', enabled=true) {
  const file = kind==='orc' ? 'orc/evolved.glb' : 'human/male.glb';
  const [failed,setFailed] = useState(false);
  const [asset, setAsset] = useState<{url:string, bytes:ArrayBuffer}>();
  useEffect(() => {
    setAsset(undefined);
    setFailed(false);
    if(!enabled) return;
    const controller = new AbortController();
    let url = '';
    fetch(fileUrl(workDir + '/body_morph/' + file), {signal:controller.signal})
      .then(async response => {
        if (!response.ok) throw Error(String(response.status));
        const bytes = await response.arrayBuffer();
        if (controller.signal.aborted) return;
        if (new DataView(bytes).getUint32(0,true) !== 0x46546c67) throw Error('Invalid GLB');
        if(kind==='orc') fitOrcRig(bytes);
        url = URL.createObjectURL(new Blob([bytes], {type:'model/gltf-binary'}));
        setAsset({url, bytes});
      }).catch(e => { if (!controller.signal.aborted) { setFailed(true); console.warn(file, e); } });
    return () => { controller.abort(); if (url) URL.revokeObjectURL(url); };
  }, [workDir,file,enabled]);
  return { failed, asset: !asset ? null : { url:asset.url, bytes:asset.bytes, save(weights:Record<string,number>, proportions:Proportions) {
    const data = kind==='human' ? exportHuman(asset.bytes,weights,proportions) : exportFantasy(asset.bytes,weights,proportions);
    download(data,kind+'_build.glb');
  }}};
}

//#GPT: release the file after the browser has taken ownership of the download.
export function download(data:ArrayBuffer, name:string, type='model/gltf-binary') {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([data], {type}));
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
}

//#GPT: use the same clips in the preview and in the animated GLB.
export function clipUrl(workDir:string,species?:Proportions['species']) {
  return fileUrl(workDir+'/body_morph/'+(species ? 'orc/'+species+'_clips.glb' : 'human/human_clips.glb'));
}

//#GPT: capture the constructor's current neutral mesh and clips for either export or registration.
export async function animatedBody(workDir:string,weights:Record<string,number>,proportions:Proportions,
  source?:()=>Promise<ArrayBuffer>) {
  if(proportions.species && source) {
    const result=await fetch(clipUrl(workDir,proportions.species));
    if(!result.ok) throw Error(String(result.status));
    const data=exportFantasy(await source(),weights,proportions,await result.arrayBuffer());
    return colourChitin(data,proportions.chitin);
  }
  const result=await fetch(fileUrl(workDir+'/body_morph/human/male_motion.glb'));
  if(!result.ok) throw Error(String(result.status));
  return exportHuman(await result.arrayBuffer(),weights,proportions);
}

//#GPT: the export and fitter now consume identical bytes.
export function useAnimatedSave(workDir:string) {
  const [loading,setLoading]=useState(false);
  const [failed,setFailed]=useState(false);
  return {loading,failed, async save(weights:Record<string,number>, proportions:Proportions, source?:()=>Promise<ArrayBuffer>) {
    setLoading(true);
    setFailed(false);
    try {
      download(await animatedBody(workDir,weights,proportions,source),(proportions.species??'human')+'_animated.glb');
    } catch(e) {
      console.warn('Character motion export',e);
      setFailed(true);
    } finally { setLoading(false); }
  }};
}

import {useEffect,useState} from 'react'
import {Popover,Text,Stack,Button} from '@mantine/core'
import type {Mesh,Object3D} from 'three'
import {useT} from '../i18n'
import type {ScanPart,MeshStats} from './meshCheck'

//#GPT: worker gets disposable copies, never the active GPU attributes.
// Track the actual loaded scene to discard stale results on rapid switching.
export function MeshCheck({scene}:{scene:Object3D}){
  const t=useT()
  const [report,setReport]=useState<MeshStats[]|null>()
  useEffect(()=>{
    setReport(undefined)
    if(!scene)return
    let worker:Worker|undefined
    const handle=window.setTimeout(()=>{
      try{
        const parts:ScanPart[]=[],transfer:ArrayBuffer[]=[]
        let total=0
        scene.traverse(obj=>{
          if(!(obj as Mesh).isMesh)return
          for(let node:Object3D|null=obj;node;node=node.parent)if(node.userData.collision)return
          const geometry=(obj as Mesh).geometry
          const p=geometry.getAttribute('position'),index=geometry.index
          if(!p?.count)return
          total+=p.count+(index?.count??0)
          if(total>4800000||parts.length>=512)throw Error('mesh_size')
          const points=new Float32Array(p.count*3)
          for(let i=0;i<p.count;i++){
            points[3*i]=p.getX(i);points[3*i+1]=p.getY(i);points[3*i+2]=p.getZ(i)
          }
          const indices=index?Uint32Array.from(index.array):undefined
          transfer.push(points.buffer)
          if(indices)transfer.push(indices.buffer)
          const material=(obj as Mesh).material
          parts.push({points,indices,name:(!Array.isArray(material)&&material.name)||obj.name||String(parts.length+1)})
        })
        if(!parts.length)throw Error('no_mesh')
        worker=new Worker(new URL('./meshCheck.worker.ts',import.meta.url),{type:'module'})
        worker.onmessage=({data})=>{setReport(data);worker?.terminate()}
        worker.onerror=()=>{setReport(null);worker?.terminate()}
        worker.postMessage(parts,transfer)
      }catch(e){console.warn('SF3D mesh check',e);setReport(null);worker?.terminate()}
    },250)
    return ()=>{window.clearTimeout(handle);worker?.terminate()}
  },[scene])
  const rows=['boundary','multiple','winding','duplicate','degenerate','crossings'] as const
  const issues=report?.filter(r=>rows.some(k=>r[k]!==0))
  function download(){
    const a=document.createElement('a')
    a.href=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}))
    a.download='mesh_check.json';a.click()
    window.setTimeout(()=>URL.revokeObjectURL(a.href),1000)
  }
  return <Popover position="top-start" width="min(340px, 90vw)" withinPortal shadow="md" withArrow>
    <Popover.Target>
      <button className="vt" type="button" style={{height:20,padding:0,color:issues?.length?'var(--mantine-color-orange-4)':undefined}}>
        {t('web.mesh_scan')}{report===undefined?'…':report?' · '+issues!.length+'/'+report.length:' !'}
      </button>
    </Popover.Target>
    <Popover.Dropdown>
      {report?<Stack gap={8}>
        <Text fw={600} size="sm">{t('web.mesh_parts',issues!.length,report.length)}</Text>
        <Text size="xs" c="dimmed">{t('web.mesh_note')}</Text>
        {!!issues?.length&&<div style={{maxHeight:'36vh',overflowY:'auto'}}>
          {issues.map((r,i)=><div key={i} style={{padding:'6px 0',borderTop:'1px solid var(--seam)'}}>
            <Text size="xs" fw={600} style={{overflowWrap:'anywhere'}}>{r.name}</Text>
            {rows.map(k=>r[k]!==0&&<Text size="xs" key={k}>{r[k]===null?t('web.mesh_limit'):t('web.mesh_'+k,r[k])}</Text>)}
          </div>)}
        </div>}
        <Button size="compact-xs" variant="light" onClick={download}>{t('web.mesh_export')}</Button>
      </Stack>:<Text size="xs">{t(report===null?'web.mesh_unavailable':'web.mesh_wait')}</Text>}
    </Popover.Dropdown>
  </Popover>
}

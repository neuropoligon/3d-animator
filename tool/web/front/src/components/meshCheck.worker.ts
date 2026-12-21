import {scanMesh,type ScanPart} from './meshCheck'

//#GPT: isolate heavy topology tests from the WebGL render and animation loop.
self.onmessage=({data}:{data:ScanPart[]})=>{
  try{self.postMessage(data.map(scanMesh))}
  catch(e){console.warn('SF3D mesh check',e);self.postMessage(null)}
}

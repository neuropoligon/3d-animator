import {convert} from './convert';

//#GPT: isolate expensive section sampling and mesh smoothing from the viewer.
self.onmessage=({data})=>{
  try {
    const fit=convert(data.source,data.target,data.transfer===true);
    self.postMessage({fit},{transfer:[fit.model]});
  } catch(e) {
    const error=e instanceof Error?e.message:'format';
    console.warn('Humanoid fit',error);
    self.postMessage({error});
  }
};

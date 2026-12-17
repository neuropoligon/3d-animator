//#GPT: Conservative editing hints, in slider units. Never clamp a saved item or its export.
globalThis.SF3DFitRules = (() => {
  const segments = {
    bracer:['forearm','hand','elbow','wrist'],rerebrace:['arm','forearm','shoulder','elbow'],
    cuisse:['thigh','shin','hip','knee'],greave:['shin','foot','knee','ankle']
  };
  const clamp=(n,a,b)=>Math.max(a,Math.min(b,n));
  function limits(map,{kind:k,p,ready,layers=[],sides}) {
    const b=map.bones, out={}, both=['L','R'].filter(s=>!sides?.length||sides.includes(s));
    const bend=j=>Math.max(0,...both.map(s=>map.peaks[j+'_'+s]||0))/Math.PI;
    const add=(id,min,max,why)=>{
      if(Number.isFinite(p[id]) && min<=max) out[id]={min,max,why};
    };
    const lower=layers.some(l=>['trousers','undercloth','hauberk','tunic','vest'].includes(l.kind));
    const gap=lower?5:2, part=segments[k];
    if(part) {
      const [a,z,start,end]=part;
      const ratios=both.map(s=>{
        const u=b[a+'_'+s],v=b[z+'_'+s];
        if(!u||!v)return 0;
        return u.radius/Math.max(1e-6,Math.hypot(...u.pos.map((x,i)=>x-v.pos[i])));
      });
      const r=clamp(Math.max(0,...ratios),.08,.38);
      const trim=j=>Math.round(100*r*(.28+.85*bend(j)));
      const lo=trim(start),hi=100-trim(end);
      if(ready) {
        // Scale along the bone includes both length and thickness in wearMatrices.
        const span=p.span;
        if(span>0){
          const width=(hi-lo)/100;
          const half=Math.min(width/2-.006,span*p.wLen*p.wThick/2);
          add('wPos',lo/100+half,hi/100-half,start);
          if(out.wPos)out.wPos.spanBounds=[lo/100,hi/100];
          const room=width/span;
          add('wLen',.5,Math.max(.5,room/clamp(p.wThick,.9,1.22)),end);
          add('wThick',.9,1.22,'layers');
        }
      } else {
        add('t0',lo,Math.min(65,p.t1-15),start);
        add('t1',Math.max(35,p.t0+15),hi,end);
        add('flare',0,1.15-.6*Math.max(bend(start),bend(end)),start);
      }
    }
    if(ready){
      add("wWall",.55,lower?1.15:1.35,"layers");
      if(!['ready','belt'].includes(k))add('wGap',gap/100,.18,'layers');
      return out;
    }
    if(part||['pauldron','cuirass'].includes(k)){
      add('gap',gap,17,'layers');
      add('thickness',2,Math.round(20-6*bend(part?.[2]||'shoulder')),'layers');
    }
    switch(k){
      case 'cuirass':
        add('t0',Math.round(4+15*bend('hip')),55,'hip');
        add('armhole',Math.round(15+28*bend('shoulder')),65,'shoulder');
        add('hem',0,Math.round(38-19*bend('hip')),'hip');
        add('sp_reach',10,Math.round(75-25*bend('shoulder')),'shoulder');
        add('neckline',Math.ceil(12*bend('neck')),25,'neck'); break;
      case 'pauldron':
        add('t0',Math.round(-48+20*bend('shoulder')),0,'neck');
        add('t1',15,Math.round(75-25*bend('shoulder')),'shoulder'); break;
      case 'helmet':add('head_gap',2,Math.round(17-6*bend('neck')),'neck');break;
      case 'trousers':case 'brayette':add('loose',0,.95-.35*bend('hip'),'hip');break;
      case 'tassets':case 'fauld':case 'culet':add('flare',.1,1.3-.45*bend('hip'),'hip');break;
      case 'gorget':add('gorget_high',10,110-40*bend('neck'),'neck');break;
      case 'pelerine':add('pel_len',4,28-9*bend('shoulder'),'shoulder');break;
      case 'coif':add('coif_cape',2,20-6*bend('shoulder'),'shoulder');break;
      case 'tunic':case 'vest':add('tn_ease',2,23,'layers');add('tn_hem',-10,140-50*bend('hip'),'hip');break;
      case 'footwear':add('foot_width',95,115,'ankle');add('foot_gap',2,12,'ankle');break;
      case 'belt':add('bl_at',Math.ceil(14*bend('hip')),43,'hip');add('bl_width',50,140,'hip');break;
      case 'hauberk':add('hb_hem',0,Math.round(106-48*bend('hip')),'hip');break;
      case 'glove':add('cuff',5,Math.round(45-24*bend('wrist')),'wrist');break;
      case 'poleyn':case 'elbow':add('limb_gap',gap,18,k==='poleyn'?'knee':'elbow');break;
    }
    return out;
  }
  //#GPT: Align the suggested interval to reachable steps, including fractional and negative ranges.
  function band(rule,input,value){
    const a=+input.min,b=+input.max,s=+input.step||1;
    const round=n=>+n.toFixed(5);
    const lo=round(a+s*Math.ceil((Math.max(a,rule.min)-a)/s-1e-6));
    const hi=round(a+s*Math.floor((Math.min(b,rule.max)-a)/s+1e-6));
    if(lo>hi||b<=a)return null;
    const delta=Math.abs(value-clamp(value,lo,hi));
    const margin=Math.max(s,.06*(b-a));
    return {lo,hi,why:rule.why,level:delta>margin?2:delta>0?1:0,target:clamp(value,lo,hi),margin};
  }
  //#GPT: Estimate the available length from the other rim, separately for each side.
  // Leave a small sliding overlap. Never infer a hard collision from this estimate.
  function seam(T,map,state,close){
    const spec={
      bracer:['glove','forearm','hand','wrist',false],
      glove:['bracer','forearm','hand','wrist',true],
      rerebrace:['pauldron','arm','forearm','shoulder',true],
      pauldron:['rerebrace','arm','forearm','shoulder',false],
      cuisse:['codpiece','thigh','shin','hip',true]
    }[state.kind];
    if(!spec)return null;
    const [other,start,end,joint,fromStart]=spec;
    let best=null;
    for(const layer of close){
      if(layer.kind!==other)continue;
      for(const side of ['L','R']){
        if(state.sides?.length&&!state.sides.includes(side))continue;
        const a=map.bones[start+'_'+side],b=map.bones[end+'_'+side];
        if(!a||!b)continue;
        const origin=new T.Vector3().fromArray(a.pos),axis=new T.Vector3().fromArray(b.pos).sub(origin);
        const len=axis.length();
        if(!(len>1e-6))continue;
        axis.normalize();
        const samples=[],q=new T.Vector3();
        for(const {v} of layer.points){
          q.copy(v).sub(origin);
          const t=q.dot(axis)/len;
          if(t<-.5||t>1.5||q.addScaledVector(axis,-t*len).length()>.65*len)continue;
          if(origin.x*v.x<0)continue;
          samples.push(t);
        }
        if(samples.length<8)continue;
        samples.sort((x,y)=>x-y);
        const edge=samples[Math.floor((samples.length-1)*(fromStart ? .97 : .03))];
        if(fromStart?edge<.05||edge>.65:edge<.08||edge>1.05)continue;
        const bend=clamp((map.peaks[joint+'_'+side]||0)/Math.PI,0,1);
        const allowance=(joint==='hip' ? .24 : .12)*(1-.5*bend);
        const limit=fromStart?edge-allowance:edge+allowance;
        if(!best||(fromStart?limit>best.limit:limit<best.limit))best={fromStart,limit,joint,id:layer.id};
      }
    }
    return best;
  }
  //#GPT: Tighten a range only if the existing and proposed settings can both be met.
  function paired(rules,state,edge){
    if(!edge)return false;
    const {p,ready,kind}=state;
    let impossible=false;
    function restrict(id,lo,hi){
      const r=rules[id];
      if(!r)return;
      const min=Math.max(lo,r.min),max=Math.min(hi,r.max);
      if(min>max){impossible=true;return}
      if(min>r.min||max<r.max)rules[id]={min,max,why:edge.joint,pair:edge.id};
    }
    if(ready){
      const span=p.span*p.wThick;
      if(span>0){
        const half=span*p.wLen/2;
        if(!Number.isFinite(half)||!Number.isFinite(p.wPos))return false;
        if(!rules.wPos||!rules.wLen)return false;
        // A long item can often be moved without shrinking it. Solve both
        // controls against the same available span, not the current centre.
        const [start,end]=rules.wPos.spanBounds;
        if(edge.fromStart?edge.limit<=start:edge.limit>=end)return false;
        const left=Math.max(start,edge.fromStart?edge.limit:0);
        const right=Math.min(end,edge.fromStart?1:edge.limit);
        const maxLen=Math.min(rules.wLen.max,(right-left-.01)/span);
        if(maxLen<rules.wLen.min)return true;
        const fittedHalf=span*clamp(p.wLen,rules.wLen.min,maxLen)/2;
        rules.wPos={min:left+fittedHalf,max:right-fittedHalf,why:edge.joint,pair:edge.id};
        restrict('wLen',0,maxLen);
      }
    }else if(kind==='glove')restrict('cuff',0,100*(1-edge.limit));
    else if(edge.fromStart)restrict('t0',100*edge.limit,Infinity);
    else restrict('t1',0,100*edge.limit);
    return impossible;
  }
  return {limits,band,seam,paired};
})();

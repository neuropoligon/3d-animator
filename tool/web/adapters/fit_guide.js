//#GPT: One non-blocking guide for both editors. No scene scans in the input handler.
globalThis.SF3DFitGuide={mount({THREE:T,scene,rigged,get,fix,setGap,setAxis,ready=false}){
  const msg={title:'{{js:web.guide_title}}',
    loading:'{{js:web.guide_loading}}',
    failed:'{{js:web.guide_failed}}',
    fix:'{{js:web.guide_fix}}',
    show:'{{js:web.guide_show}}',
    hide:'{{js:web.guide_hide}}',
    legend:'{{js:web.guide_legend}}',
    contact:'{{js:web.guide_contact}}',
    risk:'{{js:web.guide_risk}}',
    ok:'{{js:web.guide_ok}}',
    check:'{{js:web.guide_check}}',
    pair_shoulder:'{{js:web.guide_pair_shoulder}}',
    pair_wrist:'{{js:web.guide_pair_wrist}}',
    pair_hip:'{{js:web.guide_pair_hip}}',
    pair_conflict:'{{js:web.guide_pair_conflict}}',
    layers:'{{js:web.guide_layers}}',
    knee:'{{js:web.guide_knee}}',
    hip:'{{js:web.guide_hip}}',
    elbow:'{{js:web.guide_elbow}}',
    wrist:'{{js:web.guide_wrist}}',
    ankle:'{{js:web.guide_ankle}}',
    neck:'{{js:web.guide_neck}}',
    shoulder:'{{js:web.guide_shoulder}}',
    arm:'{{js:web.guide_arm}}',
    hand:'{{js:web.guide_hand}}',
    foot:'{{js:web.guide_foot}}',
    thigh:'{{js:web.guide_thigh}}',
    shin:'{{js:web.guide_shin}}',
    head:'{{js:web.guide_head}}',
    forearm:'{{js:web.guide_forearm}}',
    spine1:'{{js:web.guide_spine1}}',
    auto:'{{js:web.guide_auto}}',
    approx:'{{js:web.guide_approx}}',
    adjust:'{{js:web.guide_adjust}}',
    none:'{{js:web.guide_none}}'};
  const $=id=>document.getElementById(id);
  const panel=document.createElement('section'); panel.className='fitGuide';
  panel.innerHTML='<strong></strong><div role="status"></div><button type="button"></button> <button type="button"></button><small></small>';
  const [title,status,apply,toggle,legend]=panel.children;
  title.textContent=msg.title;legend.textContent=msg.legend;apply.textContent=msg.fix;
  const auto=document.createElement('input'),label=document.createElement('label');
  auto.type='checkbox';label.append(auto,' '+msg.auto);panel.append(label);
  //#GPT: One per-item switch for the limb profile in either editor.
  const gapRow=document.createElement('label'),gap=document.createElement('input');
  gap.type='checkbox';gapRow.title='{{js:web.gap_note}}';
  gapRow.append(gap,' {{js:web.gap_auto}}');panel.append(gapRow);
  const axisRow=document.createElement('label'),axis=document.createElement('input');
  axisRow.title='{{js:web.axis_note}}';
  axis.type='checkbox';axisRow.append(axis,' {{js:web.axis_auto}}');panel.append(axisRow);
  axis.onchange=()=>setAxis?.(axis.checked);
  gap.onchange=()=>setGap?.(gap.checked);
  const preference='sf3d.scan.'+rigged;
  try{auto.checked=localStorage.getItem(preference)==='1'}catch{}
  auto.onchange=()=>{try{localStorage.setItem(preference,auto.checked?'1':'0')}catch{}};
  function saved(item,under=[]){
    if(auto.checked&&!panel.hidden&&item)parent.postMessage({type:'sf3d-fit-saved',rigged,item,under:under||[]},location.origin);
  }
  if(ready)$('wearPanel').prepend(panel);else $('groups').before(panel);
  let map,timer,edge=null,error=false,hit,overlay,bands={},waiting=false;
  const clear=()=>{
    if(overlay){
      scene.remove(overlay);
      overlay.children.forEach(o=>{o.geometry.dispose();o.material.dispose()});
      overlay=null;
    }
    toggle.textContent=msg.show;
  };
  toggle.onclick=()=>{
    if(overlay||!hit)return clear();
    overlay=new T.Group();scene.add(overlay);
    // Keep the contact in view even when the clip includes large root motion.
    for(const {i} of hit.hits)overlay.position.add(hit.rest[i].v).sub(hit.moved[i]);
    overlay.position.divideScalar(hit.hits.length);
    // Dim the reference model without touching its materials or the visibility of individual parts.
    const shade=new T.Mesh(new T.PlaneGeometry(2,2),new T.ShaderMaterial({
      vertexShader:'void main(){gl_Position=vec4(position.xy,0.,1.);}',
      fragmentShader:'void main(){gl_FragColor=vec4(0.06,0.09,0.12,0.87);}',
      transparent:true,depthTest:false,depthWrite:false
    }));
    shade.frustumCulled=false;shade.renderOrder=980;overlay.add(shade);
    for(const g of hit.surface()){
      const shell=new T.Mesh(g,new T.MeshStandardMaterial({color:0x9bdafe,emissive:0x163754,
        roughness:.74,transparent:true,opacity:.85,depthWrite:false,depthTest:false}));
      shell.renderOrder=985;overlay.add(shell);
    }
    const pose=hit.sample.transforms;
    for(const side of ['_L','_R'])for(const chain of [
      ...(side==='_L'?[['hips','spine1','neck','head']]:[]),['neck','arm'+side,'forearm'+side,'hand'+side],
      ['hips','thigh'+side,'shin'+side,'foot'+side,'toe'+side]]){
      for(let i=1;i<chain.length;i++){
        const a=pose[chain[i-1]],b=pose[chain[i]];
        if(!a||!b)continue;
        const u=new T.Vector3().fromArray(a),v=new T.Vector3().fromArray(b);
        const r=map.bones[chain[i-1]].radius;
        if(!r||u.equals(v))continue;
        const limb=new T.Mesh(new T.CapsuleGeometry(.8*r,u.distanceTo(v),4,10),
          new T.MeshBasicMaterial({color:0x92d9fa,transparent:true,opacity:.28,depthTest:false,depthWrite:false}));
        limb.position.lerpVectors(u,v,.5);
        limb.quaternion.setFromUnitVectors(new T.Vector3(0,1,0),v.sub(u).normalize());
        limb.renderOrder=982;overlay.add(limb);
      }
    }
    const dots=(list,color,size,opacity)=>{
      if(!list.length)return;
      const o=new T.Points(new T.BufferGeometry().setFromPoints(list),new T.PointsMaterial({
        color,size,sizeAttenuation:false,transparent:true,opacity,depthTest:false,depthWrite:false
      }));
      o.renderOrder=990+size;overlay.add(o);
    };
    if(hit.layer)dots(hit.ghost,0xffcf80,3,.4);
    else{
      const {a,z,r}=hit.ghost;
      const o=new T.Mesh(new T.CapsuleGeometry(r,a.distanceTo(z),6,14),
        new T.MeshBasicMaterial({color:0x9beaff,opacity:.32,transparent:true,depthTest:false,depthWrite:false}));
      o.position.lerpVectors(a,z,.5);
      if(!a.equals(z))o.quaternion.setFromUnitVectors(new T.Vector3(0,1,0),z.clone().sub(a).normalize());
      o.renderOrder=988;overlay.add(o);
    }
    for(const level of [1,2])dots(hit.hits.filter(h=>h.level===level).map(h=>hit.moved[h.i]),level===1?0xffbe41:0xff3636,4,.9);
    toggle.textContent=msg.hide;
  };
  apply.onclick=()=>fix(Object.fromEntries(Object.entries(bands).filter(([,b])=>b.level).map(([id,b])=>[id,b.target])));
  //#GPT: Explain which neighbour drives the warning without forcing an edit.
  function paint(){
    const state=get(map?.items||{});
    panel.hidden=!state?.kind||['weapon','shield','hair','lashes','beard','brows','sheath'].includes(state.kind);
    for(const id of Object.keys(bands)){
      const el=$((ready?'':'i_')+id);
      if(el){el.style.removeProperty('--band');el.classList.remove('fitBand');el.removeAttribute('aria-description')}
    }
    bands={};apply.hidden=toggle.hidden=true;
    gapRow.hidden=!setGap||state?.autoGap==null;
    gap.checked=!!state?.autoGap;
    axisRow.hidden=gapRow.hidden||!gap.checked||!setAxis;
    axis.checked=!!state?.autoAxis;
    if(panel.hidden)return;
    if(!map){status.textContent=error?msg.failed:msg.loading;return}
    title.textContent=msg.title+' · '+msg.approx.replace('{0}',map.samples.length);
    const lines=[];
    const rules=SF3DFitRules.limits(map,state);
    let conflict=SF3DFitRules.paired(rules,state,edge),pairRisk=false;
    for(const [id,rule] of Object.entries(rules)){
      const el=$((ready?'':'i_')+id);
      if(!el||el.type!=='range'||(!ready&&$('r_'+id)?.hidden))continue;
      const b=SF3DFitRules.band(rule,el,state.p[id]);
      if(!b){if(rule.pair)conflict=true;continue}
      if(rule.pair&&b.level)pairRisk=true;
      bands[id]=b;
      const pct=v=>Math.min(100,Math.max(0,100*(v-el.min)/(el.max-el.min)))+'%';
      const stops=[b.lo-b.margin,b.lo,b.hi,b.hi+b.margin].map(pct);
      el.style.setProperty('--band','linear-gradient(to right,#dc6355 0 '+stops[0]+',#efb64d '+stops[0]+' '+stops[1]+',#56b985 '+stops[1]+' '+stops[2]+',#efb64d '+stops[2]+' '+stops[3]+',#dc6355 '+stops[3]+' 100%)');
      el.classList.add('fitBand');
      const name=(ready?el.closest('label')?.firstChild?.textContent:$('l_'+id)?.textContent)?.trim()||id;
      const info=(rule.pair?rule.pair+' · ':'')+msg[b.why]+' · '+name+' '+b.lo+'–'+b.hi;
      el.setAttribute('aria-description',info);
      if(b.level)lines.push(info+' → '+b.target);
    }
    apply.hidden=!lines.length||conflict||state.gapBlocked;toggle.hidden=!hit;
    if(state.gapBlocked)lines.unshift('{{js:web.gap_block}}');
    const contacts=hit?[...(hit.layer?[hit.label]:[]),...hit.nearby]:[];
    const joint={pauldron:['rerebrace','shoulder'],rerebrace:['pauldron','shoulder'],
      glove:['bracer','wrist'],bracer:['glove','wrist'],cuisse:['codpiece','hip'],codpiece:['cuisse','hip']}[state.kind];
    const close=joint&&state.layers.find(l=>l.kind===joint[0]&&contacts.includes(l.id));
    if(conflict)lines.unshift(msg.pair_conflict);
    if(joint&&(close||pairRisk||conflict))lines.unshift((close?.id||edge?.id)+' · '+msg['pair_'+joint[1]]);
    if(hit){
      const s=hit.sample;
      lines.push((hit.layer?msg.contact:msg.risk)+' · '+(hit.layer?hit.label:msg[hit.label.split('_')[0]])+' · '+(s.clip||s.category)+' #'+s.frame);
      if(hit.nearby.length)lines.push(msg.contact+' · '+hit.nearby.slice(0,3).join(', '));
      if(apply.hidden)lines.push(msg.adjust);
    }
    if(!lines.length)lines.push(waiting?msg.check:Object.keys(bands).length?msg.ok:msg.none);
    status.dataset.level=Math.max(conflict||state.gapBlocked?2:0,...Object.values(bands).map(b=>b.level),...(hit?.hits||[]).map(h=>h.level));
    status.textContent=lines.join('\n');
  }
  let revision=0;
  //#GPT: Drop stale asynchronous results after a change of sliders, layers or item.
  function live(){
    revision++;clearTimeout(timer);clear();hit=null;
    const state=get(map?.items||{});
    if(edge&&(edge.kind!==state?.kind||edge.sides!==String(state?.sides)||!state.layers.some(l=>l.id===edge.id)))edge=null;
    waiting=true;paint();
  }
  function schedule(){
    live();
    const version=revision,cancelled=()=>version!==revision;
    if(map&&!panel.hidden)timer=setTimeout(async()=>{
      const state=get(map.items||{});
      let result=null,measured=null;
      if(state)state.measure=value=>{if(value)measured={...value,kind:state.kind,sides:String(state.sides)}};
      if(state?.roots.length)try{result=await SF3DFitProbe(T,map,state,cancelled)}catch(e){console.warn('Fit probe',e)}
      if(cancelled())return;
      edge=measured;hit=result;waiting=false;
      paint();
    },280);
  }
  fetch('/api/equip/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'fit_map',rigged})})
    .then(r=>r.json()).then(data=>{
      if(!data.bones||!data.samples?.length)throw Error(data.detail||msg.failed);
      map=data;schedule();
    }).catch(e=>{console.warn('Fit map',e);error=true;paint()});
  return {live,schedule,saved,inspect:()=>({bands,waiting,poses:map?.samples.length,hit:hit&&[hit.label,hit.sample.clip,hit.sample.frame,hit.hits.length]})};
}};

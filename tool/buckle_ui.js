// Included by armour_gen_ui in the editor module.
//#GPT: adjust the rigid region on a top view without touching the imported mesh.
function editBuckle(w) {
  const b=w.buckle, previous=b.manual, dlg=document.createElement('dialog');
  let committed=false, pending=false;
  dlg.style.cssText='background:#20252b;color:#eee;border:1px solid #59616b;border-radius:12px;padding:18px;width:min(330px,80vw)';
  dlg.innerHTML=`<strong>{{ag.buckle}}</strong> · <span></span>
    <div style="text-align:center"><canvas width="268" height="166"></canvas>
    <div>{{ag.buckle_front}}</div></div>
    <p class="note">{{ag.buckle_help}}</p>
    <label>{{ag.buckle_angle}} <output></output><input style="width:100%" type="range" min="-180" max="180"></label>
    <label>{{ag.buckle_width}} <output></output><input style="width:100%" type="range" min="0" max="90"></label>
    <p role="status"></p><div class="row"><button>{{ag.buckle_auto}}</button>
    <button>{{ag.buckle_cancel}}</button><button>{{ag.buckle_apply}}</button></div>`;
  document.body.append(dlg);
  dlg.querySelector('span').textContent=w.item;
  const [angle,width]=dlg.querySelectorAll('input'), [reset,cancel,save]=dlg.querySelectorAll('button');
  const [aOut,wOut]=dlg.querySelectorAll('output'), status=dlg.querySelector('[role=status]');
  const ctx=dlg.querySelector('canvas').getContext('2d');
  function refresh() {
    const p=b.manual||b.auto;
    angle.value=p.angle; width.value=p.width;
    aOut.textContent=p.angle+'°'; wOut.textContent=p.width+'°';
    status.textContent=b.manual?'{{js:ag.buckle_manual}}':'{{js:ag.buckle_auto}}';
    ctx.clearRect(0,0,268,166);
    ctx.lineWidth=9; ctx.lineCap='round';
    for(let i=0;i<360;i++) {
      const t=(i+355)%360/10, j=Math.floor(t), r=b.auto.outline;
      const radius=(r[j]||.85)*(1-t+j)+(r[(j+1)%36]||.85)*(t-j);
      ctx.strokeStyle=Math.abs((i-p.angle+540)%360-180)<p.width/2?'#eabd76':'#77899b';
      ctx.beginPath();
      ctx.arc(134,83,74*radius,Math.PI*(.5-(i+1)/180),Math.PI*(.5-i/180));
      ctx.stroke();
    }
    if(WORN.get(w.item)?.on) { restPose(); hideBody(); applyPose(); }
  }
  angle.oninput=width.oninput=()=>{b.manual={angle:+angle.value,width:+width.value};refresh();};
  reset.onclick=()=>{b.manual=null;refresh();};
  cancel.onclick=()=>dlg.close();
  dlg.oncancel=e=>{if(pending)e.preventDefault();};
  dlg.onclose=()=>{
    if(!committed){b.manual=previous;refresh();}
    dlg.remove();
  };
  save.onclick=async()=>{
    pending=true;
    for(const el of [angle,width,save,reset,cancel])el.disabled=true;
    status.textContent='{{js:ag.buckle_wait}}';
    try {
      const result=await send('buckle_save',{item:w.item,buckle:b.manual},'{{js:ag.buckle_wait}}','_buckle_save');
      if(result?.ok){committed=true;dlg.close();return;}
    } finally {
      pending=false;
      for(const el of [angle,width,save,reset,cancel])el.disabled=false;
      if(!committed)status.textContent='{{js:ag.buckle_fail}}';
    }
  };
  dlg.showModal(); refresh();
}

$('worn').addEventListener('click',e=>{
  const i=e.target.dataset.buckle;
  if(i===undefined)return;
  e.preventDefault();
  editBuckle(DATA.worn[+i]);
});

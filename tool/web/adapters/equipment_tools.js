// Equipment-only adapter. Keep the original inputs and their listeners in place.
(() => {
  const id = key => document.getElementById(key);
  function button(label, action) {
    const b=document.createElement('button');
    b.type='button'; b.textContent=label; b.className='eqTool';
    b.onclick=action;
    return b;
  }

  //#GPT: group the placement tools without overriding part-specific visibility rules.
  function ready(panel) {
    const rows=[...panel.children];
    const rowOf=key=>rows.find(el=>el.contains(id(key)));
    const sections=[
      ['{{js:web.tune_source}}','wLibRow','wPart'],
      ['{{js:web.tune_place}}','wGloveK','wGap'],
      ['{{js:web.tune_fit}}','wGap','wAnchor'],
      ['{{js:web.tune_edit}}','wAnchor','wUnderBox'],
      ['{{js:web.tune_check}}','wUnderBox','wStatus']
    ];
    const autoFit=rowOf('wFit');
    rowOf('wPos').before(autoFit);
    const blocks=[];
    for(const [title,first,last] of sections){
      const start=rows.indexOf(rowOf(first)),end=rows.indexOf(rowOf(last));
      if(start<0||end<=start)continue;
      const group=rows.slice(start,end).filter(el=>el!==autoFit&&!el.contains(id('wSave')));
      if(first==='wGap')group.unshift(rows[start-1]);
      if(first==='wGloveK'){group.pop();group.push(autoFit);}
      const toggle=button(title,()=>show(!open));
      toggle.classList.add('eqSection');
      group[0].before(toggle);
      let open=false;
      function show(value){
        open=value;
        toggle.setAttribute('aria-expanded',String(open));
        for(const row of group)row.classList.toggle('eqFold',!open);
      }
      show(first==='wGloveK'||(first==='wLibRow'&&!new URLSearchParams(location.search).get('refit')));
      blocks.push({group,toggle,show});
    }
    const actions=rowOf('wSave');
    actions.classList.add('eqActions');
    id('wStatus').before(actions);
    const numbers=[];
    for(const slider of panel.querySelectorAll('input[type=range]')){
      const label=slider.closest('label');
      if(!label)continue;
      label.classList.add('eqRange');
      const value=document.createElement('input');
      value.type='number';value.className='eqValue';
      value.setAttribute('aria-label',label.textContent.trim()+' · {{js:web.tune_numeric}}');
      slider.setAttribute('aria-label',label.textContent.trim());
      // The number is a sibling of the label, so it cannot toggle another control.
      const wrap=document.createElement('div');
      wrap.className='eqPair';
      label.before(wrap);wrap.append(label,value);
      for(const block of blocks){
        const index=block.group.indexOf(label);
        if(index!==-1)block.group[index]=wrap;
      }
      wrap.classList.toggle('eqFold',label.classList.contains('eqFold'));
      label.classList.remove('eqFold');
      value.onchange=()=>{
        if(value.value!==''&&Number.isFinite(value.valueAsNumber)){
          slider.value=value.value;
          for(const name of ['input','change'])slider.dispatchEvent(new Event(name,{bubbles:true}));
        }
        value.value=slider.value;
      };
      value.onkeydown=e=>{
        if(e.key==='Enter'){e.preventDefault();value.blur();}
        e.stopPropagation();
      };
      slider.addEventListener('input',()=>{value.value=slider.value;});
      numbers.push({slider,value,label,wrap});
    }
    function sync(){
      if(panel.hidden)return;
      for(const {slider,value,label,wrap} of numbers){
        wrap.hidden=label.hidden||getComputedStyle(label).display==='none';
        if(document.activeElement!==value&&value.value!==slider.value)value.value=slider.value;
        for(const key of ['min','max','step','disabled'])if(value[key]!==slider[key])value[key]=slider[key];
      }
      for(const block of blocks){
        if(block.toggle.getAttribute('aria-expanded')==='true'){
          block.toggle.hidden=!block.group.some(el=>!el.hidden&&getComputedStyle(el).display!=='none');
        }else block.toggle.hidden=false;
      }
    }
    panel.addEventListener('click',e=>{
      if(!e.target.closest('.wdel')&&e.target.closest('#wSavedTiles .wtile,#wLibTiles .wtile,#wOpen'))blocks[0]?.show(false);
      requestAnimationFrame(sync);
    });
    panel.addEventListener('change',e=>{
      if(e.target===id('wFile')&&e.target.files?.length)blocks[0]?.show(false);
      requestAnimationFrame(sync);
    });
    setInterval(sync,350);sync();
  }

  //#GPT: preserve the first catalogue box and the native shape/fit/material tab filters.
  function generator(rail,groups){
    const tools=document.createElement('div');
    tools.className='eqTools';
    rail.firstElementChild.after(tools);
    const search=document.createElement('input');
    search.type='search'; search.placeholder='{{js:web.tune_search}}';
    search.setAttribute('aria-label',search.placeholder);
    const none=document.createElement('small');none.textContent='{{js:web.tune_none}}';
    let full=false, hints=false;
    const mode=button('',()=>{full=!full;refresh();});
    const help=button('{{js:web.tune_help}}',()=>{hints=!hints;refresh();});
    tools.append(search,mode,help,none);
    const expanded=new Set();
    function refresh(){
      const step=document.body.dataset.step;
      const active=['shape','fit','materials'].includes(step);
      tools.hidden=!active;
      const text=active?search.value.trim().toLowerCase():'';
      mode.textContent=full?'{{js:web.tune_basic}}':'{{js:web.tune_all}}';
      help.setAttribute('aria-pressed',String(hints));
      groups.classList.toggle('eqShort',active&&!hints);
      let matches=0;
      for(const box of groups.children){
        box.classList.remove('eqMiss');
        const sliders=[...box.querySelectorAll(':scope > .sl')];
        let more=box.querySelector('.eqMore');
        for(const row of sliders)row.classList.remove('eqFold');
        if(more)more.hidden=true;
        if(!active||box.hidden||!box.offsetHeight)continue;
        const visible=sliders.filter(row=>!row.hidden&&row.offsetHeight);
        const limit=box.id==='g_0'?4:3;
        const key=step+box.id;
        const open=expanded.has(key);
        if(text){
          const selected=visible.filter(row=>row.querySelector('.lab')?.textContent.toLowerCase().includes(text));
          for(const row of visible)row.classList.toggle('eqFold',!selected.includes(row));
          box.classList.toggle('eqMiss',!selected.length);
          matches+=selected.length;
        }else if(!full&&visible.length>limit){
          if(!more){
            more=button('',()=>{const k=document.body.dataset.step+box.id;
              if(expanded.has(k))expanded.delete(k);else expanded.add(k);refresh();});
            more.classList.add('eqMore');
            sliders.at(-1).after(more);
          }
          more.hidden=false;
          more.setAttribute('aria-expanded',String(open));
          more.textContent=open?'{{js:web.tune_less}}':'{{js:web.tune_more}} +'+(visible.length-limit);
          if(!open)for(const row of visible.slice(limit))row.classList.add('eqFold');
        }
        for(const row of visible){
          const name=row.querySelector('.lab')?.textContent;
          const input=row.querySelector('input');
          if(name&&input)input.setAttribute('aria-label',name);
          row.title=row.querySelector('.inf')?.textContent||'';
        }
      }
      none.hidden=!text||matches>0;
    }
    let frame=0;
    const schedule=()=>{if(!frame)frame=requestAnimationFrame(()=>{frame=0;refresh();});};
    search.oninput=()=>{refresh();rail.scrollTop=tools.offsetTop-rail.offsetTop;};
    search.onkeydown=e=>e.stopPropagation();
    new MutationObserver(()=>{search.value='';rail.scrollTop=0;schedule();})
      .observe(document.body,{attributes:true,attributeFilter:['data-step']});
    new MutationObserver(changes=>{
      if(changes.some(c=>c.target===groups||c.target.matches('.sl,.box')))schedule();
    }).observe(groups,{subtree:true,attributes:true,attributeFilter:['hidden'],childList:true});
    rail.addEventListener('change',schedule);
    //#GPT: The change listener refreshes groups on release without layout work on each drag step.
    rail.addEventListener('click',e=>{if(!e.target.closest('.eqTool'))schedule();});
    schedule();
  }
  if(id('wearPanel'))ready(id('wearPanel'));
  if(id('rail')&&id('groups'))generator(id('rail'),id('groups'));
})();

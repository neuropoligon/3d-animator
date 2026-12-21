// node tool/tests/report_ground.cjs <release> <baseline skin reports>
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const [dir,before]=process.argv.slice(2)
const read=(d,name)=>JSON.parse(fs.readFileSync(path.join(d,name),'utf8'))
const names=['Герой','Сильный','Гигант','Худой']
const matrix=read(dir,'matrix.json')
const all=[],groups=[]
const max=(rows,f)=>Math.max(...rows.map(f))
const sum=(rows,f)=>rows.reduce((s,v)=>s+f(v),0)
const mm=n=>(1000*n).toFixed(2)
const clips=['Walk','Run','Punch','Squat']

//#GPT: compare the same levels and clips, excluding raw base GLBs.
// Dense sole tests run independently of the 12-phase edge diagnostics.
for(let i=0;i<4;i++){
 const a=read(before,'skin'+i+'.json'),b=read(dir,'skin'+i+'.json')
 assert.equal(a.phases,b.phases)
 for(let j=0;j<4;j++)if(i!==j){
  const pair=i+'_'+j,group={pair,name:names[i]+' → '+names[j],rows:[]}
  assert.deepEqual(matrix.pairs[pair].checked,[25,50,75,100])
  for(const t of matrix.levels){
   const f=pair+'_'+t,aa=a.results[f],bb=b.results[f]
   assert.equal(aa.vertices,bb.vertices)
   assert.equal(aa.joints,bb.joints)
   for(const key of clips){
    const row={f,key,old:aa.clips[key],now:bb.clips[key],h:bb.height}
    all.push(row);group.rows.push(row)
   }
  }
  groups.push(group)
 }
}
const rows=all.map(r=>r.now)
for(let i=0;i<4;i++)rows.push(...Object.values(read(dir,'skin'+i+'.json').results['neutral'+i].clips))
const walk=rows.filter((_,k)=>k%4===0),run=rows.filter((_,k)=>k%4===1)
const step=max([...walk,...run],r=>Math.max(...r.toes.steps))
const count=sum(rows,r=>r.contact.frames)
const peak=max(rows,r=>-r.contact.min)
const hip=rows=>[sum(rows,r=>r.old.hipStretch),sum(rows,r=>r.now.hipStretch)]
const [old,now]=hip(all)
const flight=Math.min(...run.map(r=>r.contact.air))
const at=all.find(r=>r.f==='1_0_100'&&r.key==='Run').now.toes.pitch
const gap=max(walk,r=>r.contact.gap)
const peak12=max(all,r=>-r.now.ground*r.h)
const emit=r=>console.log(JSON.stringify(r))
emit({count,peak,peak12,old,now,flight,step,at,gap})
const body=groups.map(({pair,name,rows})=>{
 const [a,b]=hip(rows)
 return `<tr><th>${name}</th><td>${mm(max(rows,r=>-r.old.ground*r.h))}</td><td>${mm(max(rows,r=>-r.now.ground*r.h))}</td>
 <td>${mm(max(rows,r=>-r.now.contact.min))}</td><td>${a} → ${b}</td>
 <td>${matrix.levels.map(t=>`<a href="${pair}_${t}.glb">${t}%</a>`).join(' · ')}</td></tr>`
}).join('')
fs.writeFileSync(path.join(dir,'index.html'),`<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>SF3D · Опора стоп</title><style>
body{background:#121d2b;color:#e0eaf4;font:16px/1.5 system-ui;margin:3vw auto;padding:0 3vw;max-width:1180px}
a,strong{color:#ffb36b}p{color:#b4cadf;max-width:80ch}video{width:100%;border-radius:8px}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
td,th{padding:10px;border-bottom:1px solid #394858;text-align:left}td{white-space:nowrap}div{overflow:auto}summary{cursor:pointer;padding:12px 0}
</style><h1>SF3D · Перекат стопы</h1>
<p>Сверху показана опора без коррекции пальцев, снизу — с перекатом. Оранжевая линия совпадает с полом. Каждый фрагмент замедлен и показывает 36% цикла.</p>
<video controls muted loop preload="none" poster="toe0.jpg" src="toe_roll.mp4"></video>
<details><summary>Полные циклы и деформация таза · сравнение с исходным переносом анимаций</summary>
<video controls muted loop preload="none" poster="compare0.jpg" src="ground.mp4"></video></details>
<h2>12 направлений морфа</h2>
<p>Для четырёх исходных форм и 48 промежуточных и конечных форм проверены ходьба, бег, удар и приседание. На ${count.toLocaleString('ru-RU')} замерах максимальное погружение стопы составило <strong>${mm(peak)} мм</strong>. Во всех циклах бега есть фаза полёта.</p>
<div><table><thead><tr><th>Переход</th><th>До, мм<br>12 фаз</th><th>После, мм<br>12 фаз</th><th>После, мм<br>121 фаза</th><th>Растяжения у таза</th><th>Модели GLB</th></tr></thead><tbody>${body}</tbody></table></div>
<p>В таблице приведено максимальное погружение за четыре значения ползунка и четыре клипа. Отдельно подсчитаны случаи, когда ребро в полосе ±9% роста от сустава таза растягивалось больше чем в 1,5 раза на 12 фазах. Учитываются рёбра длиннее 0,1% роста. Одно ребро может учитываться в нескольких кадрах.</p>
<p>В моделях Mixamo на каждую стопу приходится одна кость пальцев. Опора рассчитана на горизонтальный пол. Проверка не измеряет продольное скольжение и пересечения одежды.</p></html>`)
assert.equal(rows.length,208)
for(const r of [...walk,...run])assert.equal(r.toes.steps.length,2)
assert.ok(peak<.003 && gap<.004 && flight>0,'support or flight regression')
assert.ok(now<old && Math.abs(at)<12 && step<20,'pelvis or toe regression')

"""Create a local HTML review page for the four SF3D samples."""
from pathlib import Path
import json
import sys
import csv
from statistics import mean

root=Path(sys.argv[1])
def read(name):
    return json.loads((root/(name+'.json')).read_text(encoding='utf-8'))

meta=read('matrix')
shapes=read('shape')
raw=read('unaligned')
stats={}
for i in range(4):
    result=read('skin'+str(i))
    stats.update(result['results'])
labels=['Герой','Сильный','Гигант','Худой']
rows=[]
for pair,record in sorted(meta['pairs'].items()):
    i,j=map(int,pair.split('_'))
    for k,amount in enumerate(meta['levels'],1):
        key=pair+'_'+str(amount)
        s=stats[key]
        peak=max(s['clips'],key=lambda x:s['clips'][x]['max'])
        worst=s['clips'][peak]
        score=shapes[pair][k]
        values=dict(variant=key,source=meta['files'][i],target=meta['files'][j],percent=amount,height_m=s['height'],
                    front_iou=score['front'],side_iou=score['side'],side_iou_raw=raw[pair][k]['side'],
                    p95_per_mille=score['p95'],bind_error=s['bind'],joints=s['joints'],vertices=s['vertices'],
                    peak_ratio=worst['max'],clip=peak,phase=worst['frame']/result['phases'],bone=worst['region'],
                    above_150_percent=100*sum(c['stretched'] for c in s['clips'].values())/(4*result['phases']*s['edges']),
                    below_50_percent=100*sum(c['squashed'] for c in s['clips'].values())/(4*result['phases']*s['edges']),
                    min_y_percent=100*min(c['ground'] for c in s['clips'].values()))
        rows.append(values)
with (root/'measurements.csv').open('w',newline='',encoding='utf-8') as file:
    writer=csv.DictWriter(file,fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)

def pct(v):
    return ('%.1f'%(v*100)).replace('.',',')+'%'
def row(pair):
    i,j=map(int,pair.split('_'))
    scores=shapes[pair]
    cells=''.join(f'<td><a href="{pair}_{k}.glb">{k}%</a></td>' for k in meta['levels'])
    old,new=scores[0],scores[-1]
    worst=max((r for r in rows if r['variant'].startswith(pair+'_')),key=lambda r:r['peak_ratio'])
    return (f'<tr data-id="{i}"><th><button onclick="choose({i},true)">{labels[i]} → {labels[j]}</button></th>'
        +f'<td>{pct(old["front"])} → <b>{pct(new["front"])}</b></td>'
        +f'<td>{pct(old["side"])} → <b>{pct(new["side"])}</b></td>'
        +f'<td>{worst["peak_ratio"]:.1f}×</td>'+cells+'</tr>')

html="""<!doctype html><html lang="ru"><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>SF3D · Морф по образцу</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#0c141f;color:#e3edf8;font:16px/1.53 "Segoe UI",sans-serif}main{max-width:1530px;margin:auto;padding:28px 3.5% 60px}
header,nav,.bar{display:flex;align-items:center;gap:12px;flex-wrap:wrap}header{justify-content:space-between}h1{font-size:clamp(23px,3vw,36px);line-height:1.15;margin:12px 0}h2{font-size:23px;margin:32px 0 10px}
h1 em{color:#ffb266;font-style:normal}a{color:#a6d9ff;text-decoration:none}a:hover{text-decoration:underline}p{color:#afc4db;max-width:1100px;margin:11px 0}b{color:#ecf4ff}
nav{margin:21px 0 12px}.bar{margin-bottom:15px;gap:6px}button{background:#1c2b40;color:#d9e8fb;border:1px solid #354860;font:inherit;border-radius:6px;padding:7px 15px;cursor:pointer}button.active{background:#ffb266;color:#142235;border-color:#ffb266}button:hover{border-color:#ffb266}
.bar button{font-size:14px;padding:6px 12px}nav b,.bar b{margin-right:4px}#clips{display:inline-flex;flex-wrap:wrap;gap:6px}.sep{width:15px}
figure{margin:0;background:#162333;border-radius:10px;overflow:hidden}img,video{display:block;width:100%;height:auto}[hidden]{display:none!important}.scroll{overflow:auto}table{width:100%;border-collapse:collapse;white-space:nowrap;font-variant-numeric:tabular-nums}th,td{text-align:left;padding:10px;border-bottom:1px solid #273952;font-size:15px}th{color:#91a9c5}
tr.chosen{background:#17283c}th button{border:0;background:transparent;color:#ffbe7b;padding:0}
details{margin-top:22px;border:1px solid #304762;border-radius:8px;padding:16px;background:#111e2e}summary{cursor:pointer;font-weight:600}details img{max-width:1190px}footer{margin-top:24px;color:#a8bcd1}small{color:#a6bad2}
</style><main><header><h1><em>SF3D</em> &nbsp; Морф по образцу</h1><div><a href="all_views.mp4">Все движения · 72 с</a>　<a href="measurements.csv">Замеры CSV</a></div></header>
<p><b>Среднее совпадение силуэта в Т-позе после подгонки — MEAN_FRONT спереди и MEAN_SIDE сбоку.</b> PROGRESSION В движении остаются проблемы с опорой стоп и растяжением сетки возле таза.</p>
<p>Четыре основы Mixamo, 12 направлений, 48 состояний. Серый персонаж слева — основа. Золотой — результат при 100%. Голубой справа — образец. Каждая строка показывает отдельное направление.</p>
<nav id="base"><b>Основа</b></nav>
<div class="bar"><div id="views"></div><span class="sep"></span><div id="clips"></div></div>
<figure id="viewer"><img id="still" alt="Сравнение силуэтов" src="frames/0_rest_0.jpg"><video id="film" hidden controls muted playsinline></video></figure>
<p id="info"></p>
<h2>Все 12 направлений</h2><p>В каждой строке показана одна основа. Голубая диагональ — четыре образца. Сравните с ними остальные фигуры в том же столбце.</p>
<nav><a href="matrix_0.jpg">Вид спереди</a><a href="matrix_1.jpg">Профиль</a><a href="matrix_2.jpg">Вид сзади</a></nav>
<a href="matrix_0.jpg"><img loading="lazy" src="matrix_0.jpg" alt="Все направления морфа в Т-позе"></a>
<h2>Сходство силуэтов и модели GLB</h2>
<p>В столбцах с процентами сходства показаны начальное и конечное значения. Нажмите на направление, чтобы открыть соответствующий лист. Ссылки справа открывают отдельные модели с анимациями.</p>
<div class="scroll"><table><thead><tr><th>Направление</th><th>Спереди</th><th>Сбоку</th><th>Пик растяжения</th><th colspan="4">GLB с фиксированной формой</th></tr></thead><tbody>ROWS</tbody></table></div>
<details open><summary>Что проверить в движении</summary>
<section id="hip"><p>На беге особенно уязвима зона соединения таза с бёдрами. В переходе от гиганта к сильному при 100% одно ребро у левого бедра выросло с 3,7 до 89 мм. У исходного гиганта то же ребро растягивается с 10,2 до 103 мм. Отношение выросло из-за сжатия ребра при морфе. Отдельный пик ещё не доказывает разрыв поверхности.</p>
<a href="hip.jpg"><img src="hip.jpg" loading="lazy" alt="Область таза в беге в одной фазе"></a></section>
<section id="feet"><p>Во время бега в фазе 2/3 левая стопа модели «Сильный» опускается ниже нулевой плоскости на BASE_DEPTH см. При 100% перехода в героя — на FIT_DEPTH см. Положение пола показано оранжевой линией. Эти значения измерены на экспортированных клипах без игровой коррекции опоры.</p>
<a href="feet.jpg"><img src="feet.jpg" loading="lazy" alt="Проверка опоры стоп в беге"></a></section></details>
<details><summary>Методика и ограничения</summary>
<p>Сравнение силуэтов — площадь пересечения, делённая на площадь объединения ортогональных проекций в Т-позе. Высота приведена к 1000 пикселям, стопы на одном уровне, глубина выровнена по талии. Вид сзади имеет тот же контур, что вид спереди, поэтому для него есть отдельная визуальная проверка. В CSV также есть результат без совмещения по глубине. Показатель не оценивает лицо, текстуру или рельеф мышц.</p>
<p>Максимальное отклонение роста от исходника — HEIGHT_DIFF мм. В сравнении нормализованы размер на экране и горизонтальное смещение таза. Во всех роликах на движение выделено 24 кадра и 1,5 секунды. Исходная длительность клипов в GLB сохранена.</p>
<p>Движение проверено на 12 фазах каждого из четырёх клипов. Пик — максимальное отношение длины ребра в позе к его длине в покое среди всех четырёх значений морфа. Учитываются рёбра длиннее 0,1% роста. Порог 1,5× для статистики в CSV служит ориентиром. Естественное сгибание суставов тоже меняет длины. Нулевое число перевёрнутых граней в тесте морфа не исключает пересечений в анимации.</p>
<p>Скелет каждой основы проверен отдельно. Количество костей после подготовки — 52. У гиганта полный скелет изначально, поэтому конструктор пропустил добавление костей и дополнительных клипов для пальцев.</p>
</details><footer>Исходные модели после подготовки　BASES</footer>
</main><script>
const $=s=>document.getElementById(s),film=$("film"),still=$("still"),labels=["Герой · 190","Сильный · 200","Гигант · 300","Худой · 175"];
let src=0,view=0,clip=0,stop=0;
function buttons(key,items,fn){
 items.forEach((v,i)=>{const b=document.createElement("button");b.textContent=v;b.onclick=()=>fn(i);$(key).append(b)})
}
function choose(i,scroll){src=i;refresh();if(scroll)$("base").scrollIntoView()}
function refresh(){
 for(const [id,v] of [["base",src],["views",view],["clips",clip]])$(id).querySelectorAll('button').forEach((b,j)=>b.classList.toggle('active',j===v));
 document.querySelectorAll('tr[data-id]').forEach(r=>r.classList.toggle('chosen',+r.dataset.id===src))
 film.pause();film.hidden=!clip;still.hidden=!!clip;
 $("info").textContent="Основа и её рост в сантиметрах — "+labels[src]+". Все фигуры показаны в едином масштабе по высоте.";
 if(!clip){still.src="frames/"+src+"_rest_"+view+".jpg";return}
 const start=view*6+(clip-1)*1.5;stop=start+1.5;
 const path="source"+src+".mp4";
 const play=()=>{film.currentTime=start;film.play().catch(()=>{})}
 film.onloadedmetadata=null;
 if(film.getAttribute("src")!==path||film.readyState===0){film.onloadedmetadata=play;film.src=path}else play();
}
function tick(){if(clip&&film.currentTime>=stop-.015&&!film.paused)film.currentTime=stop-1.5; requestAnimationFrame(tick)}
film.onended=()=>{if(clip){film.currentTime=stop-1.5;film.play()}}
buttons("base",labels,i=>choose(i,false));buttons("views",["Спереди","Сбоку","Сзади"],i=>{view=i;refresh()});
buttons("clips",["Т-поза","Ходьба","Бег","Удар","Приседание"],i=>{clip=i;refresh()});
refresh();tick();
</script></html>"""
# //#GPT: derive the summary from the run, not the names or descriptions of the samples.
for axis in ('front','side'):
    html=html.replace('MEAN_'+axis.upper(),pct(mean(v[-1][axis] for v in shapes.values())))
smooth=sum(all(v[k][axis]>v[k-1][axis] for axis in ['front','side'] for k in range(1,len(v))) for v in shapes.values())
html=html.replace('PROGRESSION',f'В {smooth} из 12 переходов оба показателя растут на каждом шаге.')
def mm(value):
    return ('%.1f'%value).replace('.',',')
for key,name in [('base1','BASE_DEPTH'),('1_0_100','FIT_DEPTH')]:
    html=html.replace(name,mm(-100*stats[key]['height']*stats[key]['clips']['Run']['ground']))
html=html.replace('HEIGHT_DIFF',mm(max(abs(r['height_m']-stats['base'+r['variant'][0]]['height']) for r in rows)*1000))
for key in ['feet','hip']:
    if not (root/(key+'.jpg')).exists():
        start=html.index('<section id="'+key+'">')
        html=html[:start]+html[html.index('</section>',start)+10:]
html=html.replace('ROWS',''.join(row(p) for p in sorted(meta['pairs'])))
html=html.replace('BASES','　'.join(f'<a href="base{i}.glb">{label}</a>' for i,label in enumerate(labels)))
(root/'index.html').write_text(html,encoding='utf-8')

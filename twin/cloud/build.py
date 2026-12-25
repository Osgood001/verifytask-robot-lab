"""Build only the allowlisted server tree. No credentials, workbench code or raw captures."""
from pathlib import Path
import json,tarfile,io
root=Path(__file__).resolve().parents[1]
def put(arc,name,content):
    data=content.encode() if isinstance(content,str) else content
    info=tarfile.TarInfo(name)
    info.mode=0o644
    info.size=len(data)
    arc.addfile(info,io.BytesIO(data))
template=(root/'ui/index.html').read_text()
field="""<section id="field">
<div class="viewport"><img id="photo" src="/scene.png" alt="现场工作台">
<div class="camera-label" id="camera-label">历史照片</div>
<button id="expandCam" aria-label="放大现场画面" title="放大现场画面">⛶</button></div>
<div class="source"><div><strong id="source">D455 · 台面局部</strong><span id="stamp">2026-12-24 20:53:36 · 北京时间</span></div>
<div class="camTools"><button id="switchCamera" type="button">深度</button><button id="watch" type="button">暂停</button></div></div>
<p id="health">正在连接 8765 预览</p>
</section>"""
page=template.replace('</head>','<link rel="stylesheet" href="/panel.css"></head>').replace('<main>','<main>'+field)
page=page.replace('CB3　·　MuJoCo 3.3.7　·　DICE V6','VERIFY TASK　/　UR5 CB3　·　MuJoCo').replace('本机运行　/　无真机指令出口','BOHR　/　仅仿真与只读观测')
page=page.replace('<script type="module" src="/app.js">','<script defer src="/feed.js"></script><script type="module" src="/app.js">')
page=page.replace('<aside>','<aside><div class="switchTip">物体和夹指位置尚未标定。<button id="toTrial">试验抓取策略 →</button></div>')
page=page.replace('<button id="sim" class="active">抓取仿真</button><button id="live">真机姿态 · 只读</button>','<button id="live">真机姿态 · 只读</button><button id="sim" class="active">抓取仿真</button>')
app=(root/'ui/app.js').read_text().replace("const $=id=>document.getElementById(id), get=async url=>(await fetch(url)).json();","const $=id=>document.getElementById(id), get=async url=>{let r=await fetch(url,{signal:AbortSignal.timeout(url==='/measured'?2500:30000)});if(!r.ok)throw Error('获取数据失败');return r.json()};")
app=app.replace("if(!live||syncing)return;", "if(document.hidden||!live||syncing)return;").replace("if(s.offline)throw","if(s.offline||!s.q)throw")
app=app.replace("cam.aspect=w/h;cam.updateProjectionMatrix();","const before=Math.max(1,1.32/cam.aspect);cam.aspect=w/h;const after=Math.max(1,1.32/cam.aspect);if(renderer.domElement.width>300&&before!==after){cam.position.sub(orbit.target).multiplyScalar(after/before).add(orbit.target)}cam.updateProjectionMatrix();")
app=app.replace("document.body.dataset.ready='yes';","""
if(!['#sim','#cycle'].includes(location.hash))switchMode(true);
$('toTrial').onclick=()=>$('sim').click();
for(const id of ['live','sim'])$(id).addEventListener('click',()=>history.replaceState(null,'','#'+id));
document.addEventListener('visibilitychange',()=>{if(live){observed=null;display();if(!document.hidden)sync()}});
document.body.dataset.ready='yes';""")
state=json.loads((root/'model/state.json').read_text())
app=app.replace("const s=await get('/measured');","const s=window.twinReading;").replace("if(s.offline||!s.q)","if(!s||s.offline||!s.q)")
app=app.replace("observed=s;metrics(s.metrics);","observed=s;$('errors').textContent='实时关节角来自 8765 工作台。未进行外部量具校验。';")
app=app.replace("控制器离线，显示起始关节快照","等待现场姿态，显示起始快照")
patterns=['output/scene.png','kin.py','make_model.py','simulate.py','rehearsal.py','site_server.py','serve.py','requirements.txt','cloud/about.md','model/info.json','model/dice.json','model/sub5.bin','model/scene.xml','ui/build/*.js','ui/examples/**/*.js','ui/board.html','ui/LICENSE','ui/style.css','ui/feed.js','ui/panel.css','assets/LICENSE','assets/*.dae','assets/*.stl','output/board.png','output/board.json','output/cycle*.json','output/perturbations.json','output/default.json','output/validation.json','output/simulation.mp4','output/view0.png']
with tarfile.open(root/'output/node.tgz','w:gz',compresslevel=5) as arc:
    for pattern in patterns:
        paths=[p for p in root.glob(pattern) if p.is_file() and not p.is_symlink() and (not pattern.endswith('.stl') or p.suffix=='.stl')]
        assert paths,pattern
        for p in paths:
            data=p.read_bytes()
            put(arc,p.relative_to(root).as_posix(),data)
    put(arc,'model/state.json',json.dumps({k:state[k] for k in ('joint_deg','pose','tcp_offset','received_at')}))
    put(arc,'ui/site.html',page)
    put(arc,'ui/app.js',app)
    print(len(arc.getnames()),'files')

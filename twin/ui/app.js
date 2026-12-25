import * as T from 'three';
import {OrbitControls} from '/ui/examples/jsm/controls/OrbitControls.js';
import {RoundedBoxGeometry} from '/ui/examples/jsm/RoundedBoxGeometry.js';
import {STLLoader} from '/ui/examples/jsm/loaders/STLLoader.js';

const $=id=>document.getElementById(id), get=async url=>(await fetch(url)).json();
const [info,base,check,sweep,cycles]=await Promise.all(['/info','/default','/validation','/sweep','/cycles'].map(get));
let run=base,time=base.frames.at(-1)[0],playing=false,live=false,working=false,observed=null;
const mat=(color,metalness=.15,roughness=.42)=>new T.MeshStandardMaterial({color,metalness,roughness});
const matrix=m=>new T.Matrix4().set(...m.flat());
T.Object3D.DEFAULT_UP.set(0,0,1);
const scene=new T.Scene(),cam=new T.PerspectiveCamera(39,1,.003,12);
let renderer;
try{renderer=new T.WebGLRenderer({alpha:true,antialias:true,preserveDrawingBuffer:true})}
catch(e){$('busy').innerHTML='<a href="/video.mp4">当前浏览器未启用 WebGL，查看仿真视频</a>';throw e}
renderer.setPixelRatio(Math.min(devicePixelRatio,1.8));renderer.shadowMap.enabled=true;
renderer.shadowMap.type=T.PCFSoftShadowMap;
$('view').append(renderer.domElement);
const orbit=new OrbitControls(cam,renderer.domElement);
orbit.minDistance=.10;orbit.maxDistance=3.5;orbit.maxPolarAngle=1.66;
let dirty=true;
orbit.addEventListener('change',()=>dirty=true);
const resize=()=>{const w=$('view').clientWidth,h=$('view').clientHeight;cam.aspect=w/h;cam.updateProjectionMatrix();renderer.setSize(w,h);dirty=true};
new ResizeObserver(resize).observe($('view'));resize();
scene.add(new T.HemisphereLight(0xf2f9ff,0xb5c9df,1.75));
function sun(x,y,z,color,pow,shadow=false){
  let s=new T.DirectionalLight(color,pow);s.position.set(x,y,z);scene.add(s);s.castShadow=shadow;
  if(shadow){s.shadow.mapSize.set(2048,2048);Object.assign(s.shadow.camera,{left:-1,right:1,top:1,bottom:-1,near:.1,far:5});s.shadow.camera.updateProjectionMatrix();s.shadow.bias=-.00014;s.shadow.normalBias=.0006}
}
sun(.5,-.8,1.8,0xfff5e4,2.05,true);sun(-1,1,.8,0xb0d6ff,1.8);
function mesh(group,geo,material,x=0,y=0,z=0){
  const o=new T.Mesh(geo,material);o.position.set(x,y,z);o.castShadow=o.receiveShadow=true;group.add(o);return o
}
const box=(group,x,y,z,a,b,c,m)=>mesh(group,new T.BoxGeometry(a,b,c),m,x,y,z);
function cyl(group,r,h,z,m){let o=mesh(group,new T.CylinderGeometry(r,r,h,64),m,0,0,z);o.rotation.x=Math.PI/2;return o}
function revolve(group,section,m){
  const g=new T.LatheGeometry(section.map(a=>new T.Vector2(...a)),128);
  g.rotateX(Math.PI/2);m.side=T.DoubleSide;return mesh(group,g,m)
}
const steel=mat(0x8c9499,.56,.34),alloy=mat(0xc0c4c9,.83,.29),aluminum=mat(0xdce1e5,.77,.24),skyBlue=mat(0x8abde0,.16,.29);
const dark=mat(0x14171c,.25,.28),seam=mat(0x25272d,.08,.41),ivory=mat(0xf9f8ef,.02,.25),paleWhite=mat(0xeeefeb,.05,.34);
const lidBlue=mat(0x1a56ae,.05,.18),ringBlue=mat(0x1a56ae,.05,.22),edgeBlue=mat(0x3275d6,.05,.19);
box(scene,.29,0,-.0125,1.29,.95,.025,mat(0x24262b,.29,.46));
box(scene,.29,0,-.045,1.31,.97,.038,mat(0x14161a,.19,.12));
box(scene,.29,0,-.075,1.29,.95,.022,paleWhite);
box(scene,.29,0,-.068,1.294,.954,.006,mat(0xff6826,.05,.4));
const holes=new T.InstancedMesh(new T.CircleGeometry(.0032,16),mat(0x08080a,0,.75),51*37);
let index=0;
for(let i=-25;i<=25;i++)for(let j=-18;j<=18;j++)holes.setMatrixAt(index++,new T.Matrix4().makeTranslation(.29+i*.025,j*.025,.00016));
scene.add(holes);
const lid=new T.Group(),tray=new T.Group(),die=new T.Group();scene.add(lid,tray,die);
const profile=info.profile;
revolve(lid,[[0,profile.at(-1)[3]],...profile.map(a=>a.slice(2)).reverse(),...profile.map(a=>a.slice(0,2)),[0,profile.at(-1)[1]]],lidBlue);
revolve(tray,[[0,0],[.051,0],[.053,.002],[.053,.022],[.052,.024],[.049,.024],[.049,.006],[0,.006]],ringBlue);
cyl(tray,.0489,.001,.0056,mat(0xc9d0d5,.2,.4));
const ringPart=tray.children[0];
const seatPart=revolve(tray,[[0,0],[.051,0],[.053,.002],[.053,.024],[.0505,.024],[.0505,.014],[.0445,.014],[.0445,.006],[0,.006]],ringBlue);
seatPart.visible=false;
const edge=info.die;
mesh(die,new RoundedBoxGeometry(edge,edge,edge,5,edge*info.params.corner_fraction),ivory);
const pipsets=[[[0,0]],[[-1,-1],[1,1]],[[-1,-1],[0,0],[1,1]],[[-1,-1],[1,1],[-1,1],[1,-1]],[[-1,-1],[1,1],[-1,1],[1,-1],[0,0]],[[-1,-1],[1,1],[-1,1],[1,-1],[1,0],[-1,0]]];
[[0,0],[0,1.57],[1.57,0],[-1.57,0],[0,-1.57],[Math.PI,0]].forEach(([a,b],i)=>{
 let g=new T.Group();die.add(g);g.rotation.set(a,b,0);
 for(let [x,y] of pipsets[i])mesh(g,new T.CircleGeometry(edge*(i===0?.125:.07),14),mat(i===0||i===3?0xce202a:0x13111b,0,.28),x*edge*.24,y*edge*.24,edge*.503)
});
const groups=info.links.map(()=>new T.Group());scene.add(...groups);
const tool=new T.Group(),fingers=[new T.Group(),new T.Group()];scene.add(tool,...fingers);
// Isaac Sim Candidate.usdc aligned EndEffector (black parallel gripper + 4-bar linkages + wrist camera + pale machined finger pads)
cyl(tool,.036,.057,.0285,dark);
cyl(tool,.0365,.003,.015,seam);
mesh(tool,new RoundedBoxGeometry(.057,.052,.036,3,.005),dark,0,0,.063);
for(const sign of [-1,1]){
 for(const yy of [-.017,.017]){
  for(const dz of [0,.016]){
   const z1=.057+dz,z2=.124+dz,x1=sign*.030,x2=sign*.044;
   const len=Math.hypot(z2-z1,x2-x1)+.012;
   const bar=mesh(tool,new RoundedBoxGeometry(.012,.009,len,2,.002),dark,(x1+x2)/2,yy,(z1+z2)/2);
   bar.rotation.y=Math.atan2(x2-x1,z2-z1);
   for(const [px,pz] of [[x1,z1],[x2,z2]]){
    let pin=cyl(tool,.0055,.012,0,seam);pin.rotation.x=0;pin.position.set(px,yy,pz);
    let cap=cyl(tool,.003,.013,0,alloy);cap.rotation.x=0;cap.position.set(px,yy,pz);
   }
  }
 }
}
// Wrist camera assembly (aligned to Isaac Sim EndEffector)
box(tool,0,-.042,.014,.035,.007,.071,alloy);
mesh(tool,new RoundedBoxGeometry(.039,.029,.054,2,.003),seam,0,-.059,.024);
cyl(tool,.015,.012,.057,dark).position.y=-.059;
cyl(tool,.013,.013,.0695,dark).position.y=-.059;
cyl(tool,.014,.014,.085,dark).position.y=-.059;
cyl(tool,.011,.002,.094,mat(0x112e49,.53,.08)).position.y=-.059;
box(tool,-.0196,-.057,.004,.002,.003,.003,mat(0x36dbff,0,.21));
// Parallel finger carriages + pale machined blades (aligned to Isaac Sim)
for(let j=0;j<2;j++){
 const s=j?-1:1,fg=fingers[j];
 mesh(fg,new RoundedBoxGeometry(.015,.033,.037,2,.002),dark,s*.048,0,-.072);
 mesh(fg,new RoundedBoxGeometry(.014,.026,.016,2,.0013),aluminum,s*.048,0,-.050);
 mesh(fg,new RoundedBoxGeometry(.007,.023,.060,2,.0013),paleWhite,s*.0435,0,-.015);
 box(fg,s*.0435,0,.015,.007,.023,.002,steel);
 for(let b=0;b<3;b++){
  let bolt=cyl(fg,.0026,.0015,0,steel);bolt.rotation.z=Math.PI/2;bolt.rotation.x=0;bolt.position.set(s*.0475,0,-.032+b*.010);
 }
}
const stl=new STLLoader();
const linkMat=i=>{const m=i===0?steel:i%2===1?skyBlue:alloy;m.side=T.DoubleSide;return m};
async function link(name,i){
  const geo=await stl.loadAsync('/assets/'+name+'.stl');
  geo.computeVertexNormals();
  const obj=new T.Mesh(geo,linkMat(i));
  obj.castShadow=obj.receiveShadow=true;
  obj.applyMatrix4(matrix(info.visual[i]));
  groups[i].add(obj);
}
await Promise.all(info.links.map(link));
function pose(obj,M){obj.matrixAutoUpdate=false;obj.matrix.copy(M);obj.matrixWorldNeedsUpdate=true}
function mechanism(q,opening){
 let M=new T.Matrix4();
 for(let i=0;i<6;i++){
  M.multiply(matrix(info.chain[i])).multiply(new T.Matrix4().makeRotationZ(q[i]));
  pose(groups[i+1],M)
 }
 M.multiply(matrix(info.flange));pose(tool,M);
 M.multiply(matrix(info.offset));
 for(let j=0;j<2;j++)pose(fingers[j],M.clone().multiply(new T.Matrix4().makeTranslation(opening[j]*(j?-1:1),0,0)));
}
function free(obj,f,i){obj.position.fromArray(f,i);obj.quaternion.set(f[i+4],f[i+5],f[i+6],f[i+3]).normalize()}
let trail;
function trajectory(){
 if(trail){scene.remove(trail);trail.geometry.dispose();trail.material.dispose()}
 const line=new T.BufferGeometry().setFromPoints(run.frames.map(f=>new T.Vector3(...f.slice(23,26))));
 trail=new T.Line(line,new T.LineDashedMaterial({color:0x63ebc1,dashSize:.008,gapSize:.005}));
 trail.computeLineDistances();scene.add(trail)
}
let view='orbit';
function viewpoint(id){
 view=id;
 const x=run.config.x/1000+(run.kind==="episode"?(run.spacing*.00079):0),y=run.config.y/1000;
 const widen=Math.max(1,1.32/cam.aspect);
 const [at,delta]=id==='detail'?[[x+.025,y,run.kind==='episode'?.105:.129],(run.kind==='episode'?[.414,-.242,.122]:[.323,-.193,.092])]:id==='top'?[[.266,-.08,.09],[0,-.001,1.17]]:[[.258,-.08,.26],[.413,-1.115,.426]];
 orbit.target.set(...at);cam.position.copy(orbit.target).addScaledVector(new T.Vector3(...delta),widen);
 orbit.update();for(const b of ['orbit','top','detail'])$(b).classList.toggle('active',b===id);dirty=true
}
for(const id of ['orbit','top','detail'])$(id).onclick=()=>{if(placing){endPlacement();display()}viewpoint(id)};
$('full').onclick=()=>document.fullscreenElement?document.exitFullscreen():$('view').requestFullscreen();
$('busy').hidden=true;
trajectory();viewpoint('orbit');
function frameNow(){return run.frames[Math.min(run.frames.length-1,Math.round(time*50))]}
function showResult(text,warn=false){$('result').textContent=text;$('result').classList.toggle('fail',warn)}
function badgeHtml(s){
 const maxF=s.maxSafeForceN ?? 12;
 const forceBadge=`<span class="badge ${s.crushRisk?'warn':''}">捏力安全 ${s.peakForce.toFixed(1)} / ${maxF.toFixed(1)} N${s.crushRisk?' · 超限':''}</span>`;
 const scatterBadge=`<span class="badge ${s.dieScattered?'warn':''}">防散落 ${s.dieScattered?'散落报警':'骰子留盘'}</span>`;
 const faceTxt=(s.initialFace!=null&&s.finalFace!=null)?`${s.initialFace} → ${s.finalFace} 点，翻滚 ${(s.dieSpinDeg??0).toFixed(0)}°`:'未检测';
 const openBadge=`<span class="badge ${s.opened?'info':'warn'}">开盖结果 ${faceTxt}</span>`;
 return forceBadge+scatterBadge+openBadge;
}
function stats(){
 const s=run.summary;
 $('seek').max=run.frames.at(-1)[0];$('saveCycle').disabled=run.kind!=='episode';
 if(run.kind==='episode'){
   const maxF=s.maxSafeForceN ?? 12;
   const faceInfo=(s.initialFace!=null&&s.finalFace!=null)?` · ${s.initialFace}→${s.finalFace}点 (${(s.dieSpinDeg??0).toFixed(0)}°)`:'';
   const head=s.success
     ? `全流程通过 · 捏力 ${s.peakForce.toFixed(1)}/${maxF.toFixed(1)} N${faceInfo}`
     : `未通过 · ${s.reason}${s.crushRisk?' · 捏力超限':''}${s.dieScattered?' · 骰子散落':''}`;
   showResult(head,!s.success);
   $('fresh').textContent='全流程仿真 · '+(run.guide?'定位槽':'原平口托盘')+' · 步长 '+s.dt*1000+' ms · 无真机输出';
   $('summary').textContent='上次为全流程回放，下方运行按钮只重算抓取试验。';
   $('cycleBadges').innerHTML=badgeHtml(s);
   $('cycleReport').textContent=
     '开盖高度 '+(s.openLift??s.peakLift).toFixed(1)+' mm　·　托盘行程 '+s.trayTravel.toFixed(1)+' mm　·　骰子相对盘位移 '+s.dieTravel.toFixed(1)+' mm　·　接触穿透 '+s.peakPen.toFixed(2)+' mm';
   return;
 }
 $('cycleBadges').innerHTML='';
 $('cycleReport').textContent='选择预设案例或点击上方按钮运行完整流程仿真。';
 showResult((s.success?'模拟成功　':'模拟未通过　')+(s.collisions.length?'出现碰撞':s.gate?'盖底终高 '+s.height.toFixed(1)+' mm':'试提未通过，停止提升'),!s.success);
 $('summary').textContent='试提 '+s.gateLift.toFixed(2)+' mm　·　峰值 '+s.peakForce+' N / 指　·　接触穿透 '+s.peakPen+' mm　·　'+s.collisions.length+' 组非预期接触。'+(s.collisions.length?s.collisions.map(p=>p.join(' × ')).join('，'):'');
 $('fresh').textContent='起始关节来自 '+info.time.slice(0,19).replace('T',' ')+'　·　仿真步长 '+(s.dt*1000)+' ms';
}
function display(){
 const f=frameNow(),q=live?(observed?.q||info.start):f.slice(1,7);
 const pose=live?observed?.pose?.slice(0,3):f.slice(23,26);
 mechanism(q,live?[.017,.017]:f.slice(7,9));
 lid.visible=die.visible=tray.visible=trail.visible=!live;
 fingers.forEach(o=>o.visible=!live);
 if(!live){free(lid,f,16);free(die,f,9);seatPart.visible=!!run.guide;ringPart.visible=!run.guide;
 if(run.kind==='episode'){free(tray,f,40)}else{tray.position.set(run.config.x*.001+.133,run.config.y*.001,0);tray.quaternion.identity()}}
 $('clock').textContent=time.toFixed(2)+' s';$('seek').value=time;
 let i=run.stages.findLastIndex(r=>r[0]<=time);
 $('phase').textContent=live?(observed?'控制器关节同步':'未连接 · 初始快照'):(time>=6.24&&!run.summary.gate?'停止提升':run.stages[i][1]);
 $('modeLabel').textContent=live?'READ ONLY　/　UR5':'SIM　/　'+(i+1<10?'0':'')+(i+1);
 $('legend').innerHTML=live?'夹爪开度和物体位置未知，已隐藏':'<span class="dot"></span> TCP 轨迹　<span class="amber">●</span> 盖子位置待实测';
 $('joints').innerHTML=q.map((v,j)=>'<span><i>J'+(j+1)+'</i>'+(v*180/Math.PI).toFixed(1)+'°</span>').join('');
 $('tcp').textContent='TCP　'+(pose?pose.map(v=>(v*1000).toFixed(1)).join('　')+' mm':'—');
 $('dz').innerHTML=live?'—':(f[18]*1000).toFixed(1)+'<i> mm</i>';
 $('gap').innerHTML=live?'—':(80+1000*(f[7]+f[8])).toFixed(1)+'<i> mm</i>';
 $('force').innerHTML=live?'—':f[26].toFixed(1)+' / '+f[27].toFixed(1)+'<i> N</i>';
 [...$('steps').children].forEach((b,j)=>b.classList.toggle('now',i===j));
 $('loads').textContent=live?'开度与夹持力无实测反馈':f.length>=40?'模拟驱动力矩 N·m　'+f.slice(28,34).map(v=>v.toFixed(1)).join('　'):'';
 if(!live)plot();dirty=true
}
function plot(){
 const c=$('plot'),g=c.getContext('2d'),w=c.width=c.clientWidth*2,h=c.height=132;
 const a=run.frames;g.lineWidth=2;
 for(let k of [18,26,27]){
   g.strokeStyle=k===18?'#6de6c5':k===26?'#f0b564':'#ffc77d';
   g.beginPath();a.forEach((f,i)=>{let x=w*i/(a.length-1),y=h-8-Math.max(0,f[k])*(k===18?660:5.4);g.lineTo(x,y)});g.stroke()
 }
 g.fillStyle='#d6eaf9';g.fillRect(w*time/a.at(-1)[0],0,2,h);
}
function pause(){playing=false;$('play').textContent='▶　播放'}
function jump(t){time=t;pause();display()}
$('play').onclick=()=>{if(playing){pause();return}if(time>=run.frames.at(-1)[0])time=0;playing=true;$('play').textContent='Ⅱ　暂停'};
$('reset').onclick=()=>jump(0);
$('seek').oninput=e=>jump(+e.target.value);
$('plot').onclick=e=>jump(e.offsetX/e.target.clientWidth*run.frames.at(-1)[0]);
function stages(){
 $('steps').replaceChildren(...run.stages.map(([t,n])=>{let b=document.createElement('button');b.textContent=n;b.onclick=()=>jump(t);return b}));
}
const inputs=[['x','目标 X · mm',385,568],['y','目标 Y · mm',-280,-85],['dx','位置误差 X · mm',-25,25],['dy','位置误差 Y · mm',-25,25],['height','夹持高度 · mm',18,60],['yaw','抓取偏航 · °',0,120],['close','闭合目标 · mm',60,105],['lift','提起行程 · mm',40,135],['mass','盖子质量 · g',15,95],['friction','夹指摩擦系数',.03,1.2,.01]];
for(const [k,n,min,max,step=1] of inputs){
 const label=document.createElement('label');label.textContent=n;
 let e=document.createElement('input');Object.assign(e,{type:'number',id:'p-'+k,name:k,min,max,step,required:true});
 label.append(e);$('params').append(label)
}
function fill(config){
 inputs.forEach(([k])=>{if(config[k]!=null)$('p-'+k).value=config[k]});
 if($('fc-guide')&&config.guide!=null)$('fc-guide').value=String(!!config.guide);
 if($('fc-axis')&&config.axis!=null)$('fc-axis').value=String(config.axis);
 for(const k of ['amp','hz','close','max_force','friction','mass','offset_mm']){
   const el=$('fc-'+k);if(el&&config[k]!=null)el.value=config[k];
 }
}
function tab(id){
 const ids=['paramTab','casesTab','calTab','cycleTab'];
 ids.forEach((k,i)=>{$(k).classList.toggle('active',k===id);$(['parameters','cases','cal','cyclesPanel'][i]).hidden=id!==k});
}
for(const id of ['paramTab','casesTab','calTab','cycleTab'])$(id).onclick=()=>tab(id);
function load(r){
 endPlacement();run=r;fill(r.config);trajectory();stages();stats();jump(0);viewpoint(view);$('play').click()
}
async function simulate(cfg){
 if(working||live)return;endPlacement();
 working=true;pause();showResult('MuJoCo 正在计算接触和关节运动…');$('run').disabled=$('runFull').disabled=$('restore').disabled=$('live').disabled=true;
 try{
   const r=await fetch('/simulate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(cfg)});
   const a=await r.json();if(!r.ok)throw Error(a.error||'仿真失败');load(a)
 }catch(e){showResult(e.message+'，保留上次结果',true)}
 finally{working=false;$('run').disabled=$('runFull').disabled=$('restore').disabled=$('live').disabled=false}
}
async function simulateFull(cfg){
 if(working||live)return;endPlacement();
 working=true;pause();showResult('MuJoCo 正在计算完整流程（抓→摇→放→开盖）…');$('run').disabled=$('runFull').disabled=$('restore').disabled=$('live').disabled=true;
 try{
   const r=await fetch('/simulate_full',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(cfg)});
   const a=await r.json();if(!r.ok)throw Error(a.error||'全流程仿真失败');
   load(a);tab('cycleTab');
   document.querySelectorAll('#episodeList button').forEach(b=>b.classList.remove('chosen'));
 }catch(e){showResult(e.message+'，保留上次结果',true)}
 finally{working=false;$('run').disabled=$('runFull').disabled=$('restore').disabled=$('live').disabled=false}
}
$('form').onsubmit=e=>{e.preventDefault();simulate(Object.fromEntries([...new FormData(e.currentTarget)].map(([k,v])=>[k,Number(v)])))};
$('fullForm').onsubmit=e=>{
 e.preventDefault();
 const fd=new FormData(e.currentTarget);
 simulateFull({
   guide:fd.get('guide')==='true',
   axis:Number(fd.get('axis')),
   amp:Number(fd.get('amp')),
   hz:Number(fd.get('hz')),
   close:Number(fd.get('close')),
   max_force:Number(fd.get('max_force')),
   friction:Number(fd.get('friction')),
   mass:Number(fd.get('mass')),
   offset_mm:Number(fd.get('offset_mm')),
 });
};
$('restore').onclick=()=>load(base);
$('export').onclick=()=>{
 let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify({...run,columns:'s, q1..6_rad, jaw_slides_m[2], die_xyz_m+wxyz, lid_xyz_m+wxyz, tcp_xyz_m, left_right_contact_N, compensated_actuator_Nm[6], qvel_rad_s[6]'+(run.kind==='episode'?', tray_xyz_m+wxyz':'')})],{type:'application/json'}));
 a.download='ur5-dice-simulation.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
};
const names={flat:'平口 · 原几何',seat:'定位槽 · 全流程通过',crush:'定位槽 · 捏力超限',fine:'定位槽 · 半步长',shift:'定位槽 · 偏心 4 mm',weak:'定位槽 · 低摩擦',nominal:'平口 · 无补偿',side:'定位槽 · 换方向',edge:'平口 · 减小振幅',seat2:'定位槽 · 间距 114 mm',bare2:'平口 · 间距 114 mm'};
$('saveCycle').onclick=()=>$('export').click();
$('seeThrough').onclick=()=>{
 lidBlue.transparent=!lidBlue.transparent;lidBlue.opacity=lidBlue.transparent?.21:1;
 lidBlue.depthWrite=!lidBlue.transparent;lidBlue.needsUpdate=true;dirty=true;
 $('seeThrough').textContent=lidBlue.transparent?'恢复不透明':'透视盖内';
};
async function openCycle(item){
 if(working||live)return;pause();working=true;
 try{
   const data=await get('/cycle_'+item.name);if(live)return;
   load(data);tab('cycleTab');viewpoint('orbit');
   document.querySelectorAll('#episodeList button').forEach(b=>b.classList.toggle('chosen',b.dataset.key===item.name));
 }finally{working=false}
}
for(const item of cycles){
 const b=document.createElement('button');b.className='case'+(item.success?'':' fail');b.dataset.key=item.name;
 b.innerHTML=(names[item.name]||item.name)+'<span>'+(item.success?'通过':'未通过')+'</span>';
 b.onclick=()=>openCycle(item);$('episodeList').append(b);
}
for(let c of check.runs){
 const b=document.createElement(c.dt===.001?'button':'div');b.className='case'+(c.success?'':' fail');
 b.innerHTML=c.name+'<span>'+(c.success?'通过':'未通过')+' · '+c.height.toFixed(2)+' mm</span>';if(c.dt===.001)b.onclick=()=>{fill(c.config);simulate(c.config)};$('caseList').append(b)
}
const sweepNote=document.createElement('p');sweepNote.className='hint';
sweepNote.textContent='另做 '+sweep.length+' 组摩擦、位置及质量组合试验，其中 '+sweep.filter(x=>x.success).length+' 组通过。仅用于场景比较，不代表真机成功率。';$('caseList').append(sweepNote);
function metrics(a){
 $('errors').textContent='标称残差 '+a.nominal[0].toFixed(3)+' mm / '+a.nominal[1].toFixed(3)+'°。出厂标定残差 '+(a.calibrated[0]<.001?'低于 0.001':a.calibrated[0].toFixed(3))+' mm。';
}
metrics(info.metrics);
$('dice').textContent='取 151 组拟合参数的中位数。参考半径 53 mm，内高 84.8 mm，壁厚假设 1.2 mm，骰子边长 '+(info.die*1000).toFixed(2)+' mm。';
$('inertia').textContent='薄壳重心高 '+(info.shellCOM*1000).toFixed(1)+' mm，按均匀壁厚积分。';
const marker=new T.Group();scene.add(marker);marker.visible=false;
const halo=mesh(marker,new T.RingGeometry(.047,.05,96),new T.MeshBasicMaterial({color:0x6af5c2,side:T.DoubleSide}),0,0,.001);
halo.castShadow=false;
const plate=mesh(marker,new T.PlaneGeometry(.183,.195),new T.MeshBasicMaterial({color:0x6af5c2,side:T.DoubleSide,transparent:true,opacity:.16,depthWrite:false}),.4765,-.1825,.0005);
plate.castShadow=false;
let placing=false;
const ray=new T.Raycaster(),plane=new T.Plane(new T.Vector3(0,0,1),0);
function endPlacement(){
 placing=false;marker.visible=false;orbit.enabled=true;$('place').classList.remove('active');renderer.domElement.style.cursor='';dirty=true;
}
function pointOnBench(e){
 const b=renderer.domElement.getBoundingClientRect();
 ray.setFromCamera(new T.Vector2((e.clientX-b.left)*2/b.width-1,1-(e.clientY-b.top)*2/b.height),cam);
 const p=ray.ray.intersectPlane(plane,new T.Vector3());
 if(!p||p.x<.385||p.x>.568||p.y<-.280||p.y>-.085)return null;
 return p
}
$('place').onclick=()=>{
 if(placing){endPlacement();display();return}
 if(live||working)return;
 pause();viewpoint('top');placing=true;orbit.enabled=false;renderer.domElement.style.cursor='crosshair';
 $('place').classList.add('active');marker.visible=true;halo.position.set(+$('p-x').value/1000,+$('p-y').value/1000,.001);
 $('phase').textContent='点选绿色区域 · Esc 取消';dirty=true
};
renderer.domElement.addEventListener('pointermove',e=>{
 if(!placing)return;const pos=pointOnBench(e);
 if(pos){halo.position.set(pos.x,pos.y,.001);dirty=true}
});
renderer.domElement.addEventListener('pointerdown',e=>{
 if(!placing||e.button!==0)return;const pos=pointOnBench(e);if(!pos)return;
 $('p-x').value=Math.round(pos.x*1000);$('p-y').value=Math.round(pos.y*1000);
 endPlacement();tab('paramTab');display();marker.visible=true;plate.visible=false;halo.position.set(pos.x,pos.y,.001);
 $('phase').textContent='已选新位置 · 待运行';showResult('绿色圆环为新位置，当前仍显示上轮结果',true)
});
addEventListener('keydown',e=>{if(e.key==='Escape'&&placing){endPlacement();display()}});
$('place').addEventListener('click',()=>{plate.visible=placing});
let syncing=false;
async function sync(){
 if(!live||syncing)return;syncing=true;
 try{
   const s=await get('/measured');if(!live)return;
   if(s.offline)throw Error('offline');
   observed=s;metrics(s.metrics);showResult('六轴关节同步 · 只读');$('fresh').textContent='控制器采样 '+s.time.slice(0,23).replace('T',' ');
 }catch{observed=null;if(live){showResult('控制器离线，显示起始关节快照',true);$('fresh').textContent='无最新状态'}}
 finally{syncing=false;if(live)display()}
}
function switchMode(val){
 if(working)return;endPlacement();live=val;pause();document.body.classList.toggle('mirror',val);
 $('live').classList.toggle('active',val);$('sim').classList.toggle('active',!val);
 if(val){observed=null;tab('calTab');viewpoint('orbit');sync()}
 else{metrics(info.metrics);stats();if(run.kind!=='episode'){const s=cycles.find(e=>e.name==='seat');if(s)openCycle(s);else tab('cycleTab')}else tab('cycleTab')}
 display()
}
$('sim').onclick=()=>switchMode(false);$('live').onclick=()=>switchMode(true);
setInterval(sync,300);
stages();fill(base.config);stats();display();
let last=performance.now();
function animate(now){
 const dt=Math.min(.1,(now-last)/1000);last=now;
 if(playing&&!live){let end=run.frames.at(-1)[0];time=Math.min(end,time+dt*Number($('speed').value));if(time>=end)pause();display()}
 if(dirty){renderer.render(scene,cam);dirty=false}
 requestAnimationFrame(animate)
}
requestAnimationFrame(animate);
if(location.hash==='#cycle'){
 await openCycle(cycles.find(e=>e.name==='seat'));jump(11.28);viewpoint('detail');
}
document.body.dataset.ready='yes';

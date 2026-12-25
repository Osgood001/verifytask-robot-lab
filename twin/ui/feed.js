(()=>{
'use strict';
const $=id=>document.getElementById(id),field=$('field'),photo=$('photo');
const clock=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false});
const historyPhoto='/scene.png';
let watching=true,depth=false,seen=0,arrived=0,lastPacket=0,ws,stopped=false;
function clear(why){
  if(!photo.src.endsWith(historyPhoto))photo.src=historyPhoto;
  seen=0;field.dataset.live='no';$('camera-label').textContent='历史照片';
  $('source').textContent='D455 · 台面局部';$('stamp').textContent='2026-12-25 11:55 · 北京时间';
  $('health').textContent=why;
}
const wanted=()=>document.hidden?'idle':watching?(depth?'depth':'video'):document.body.classList.contains('mirror')?'pose':'idle';
function request(){
 if(ws?.readyState===1)ws.send(wanted());
}
function receive(e){
 const d=JSON.parse(e.data),now=Date.now();
 if(document.hidden||d.mode!==wanted()||!Number.isFinite(d.at)||Math.abs(now-1000*d.at)>4800)return;
 lastPacket=performance.now();
 if(d.pose&&Math.abs(now-Date.parse(d.pose.time))<4800){
   const p=d.pose;
   window.twinReading={q:p.joints.map(a=>a*Math.PI/180),pose:p.tcp,offset:p.offset,time:p.time};
   arrived=lastPacket;
 }else window.twinReading=null;
 if(!watching)return;
 const ms=Math.round(d.captured*1000);
 if(!d.jpg||d.reason!=='visible'||!ms||Math.abs(now-ms)>4800){
   clear(d.reason==='black'?'视频全黑，恢复后自动切换':'等待 8765 工作台的有效画面');return
 }
 if(field.dataset.stamp===String(ms)&&seen)return;
 seen=lastPacket;field.dataset.stamp=String(ms);
 photo.src='data:image/jpeg;base64,'+d.jpg;
 field.dataset.live='yes';$('camera-label').textContent=depth?'对齐深度':'实时彩色';
 $('source').textContent='RealSense D455 · '+(depth?'深度':'RGB');
 $('stamp').textContent=clock.format(ms)+' · 北京时间';
 $('health').textContent=depth?'有效像素 '+d.valid+'% · 暖近蓝远，黑色无读数':'工作台 8765 · 深度有效像素 '+d.valid+'%';
}
async function connect(){
 if(stopped)return;
 try{
   const r=await fetch('/ticket',{cache:'no-store',signal:AbortSignal.timeout(11000)});
   if(!r.ok)throw Error();
   const {ticket}=await r.json();
   if(stopped)return;
   ws=new WebSocket('wss://'+location.host+'/stream',ticket);
   ws.onmessage=receive;
   ws.onopen=()=>{lastPacket=performance.now();request()};
   ws.onclose=()=>{
     window.twinReading=null;
     if(!stopped){if(watching)clear('现场连接中断，正在重连');setTimeout(connect,2100)}
   };
 }catch{if(watching)clear('正在重新连接现场');setTimeout(connect,2600)}
}
$('watch').onclick=()=>{watching=!watching;$('watch').textContent=watching?'暂停':'继续';clear(watching?'正在连接现场':'预览已暂停，正在显示历史照片');request()};
$('switchCamera').onclick=()=>{depth=!depth;$('switchCamera').textContent=depth?'彩色':'深度';watching=true;$('watch').textContent='暂停';clear('正在切换画面');request()};
$('expandCam').onclick=async()=>{
 if(document.fullscreenElement)return document.exitFullscreen();
 if(field.classList.contains('zoom')){field.classList.remove('zoom');return}
 try{await field.requestFullscreen()}catch{field.classList.add('zoom')}
};
new MutationObserver(request).observe(document.body,{attributes:true,attributeFilter:['class']});
document.addEventListener('visibilitychange',()=>{window.twinReading=null;if(document.hidden)clear('预览待机');lastPacket=performance.now();request()});
window.addEventListener('pagehide',()=>{stopped=true;ws?.close()});
window.addEventListener('pageshow',e=>{if(e.persisted){stopped=false;connect()}});
setInterval(()=>{
 const t=performance.now();
 if(seen&&t-seen>3400)clear('画面过期，等待新帧');
 if(arrived&&t-arrived>3300)window.twinReading=null;
 if(wanted()!=='idle'&&ws?.readyState===1&&t-lastPacket>14000){lastPacket=t;request();if(watching)clear('现场工作台离线，等待恢复')}
},250);
connect();
})();

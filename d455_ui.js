const pic=el('camera-frame'),dep=el('depth-frame');
let grid=null,pick=null,meta=null,blobURLs=[];
const area=el('video');
function showGap(msg){
  pic.hidden=dep.hidden=true;
  el('camera-empty').hidden=false;el('camera-empty').textContent=msg;
  el('camera-status').textContent=msg;
  el('range').textContent='等待有效深度帧';
  grid=meta=null;frameTime=frameStamp=0;
}
function range(){
  if(!meta||!grid)return;
  const value=pick?grid.getUint16((pick[1]*80+pick[0])*2):meta.center_mm;
  const where=pick?'像素 ('+(pick[0]*8+4)+', '+(pick[1]*8+4)+')':'画面中心';
  el('range').textContent=where+(value?' · 深度 '+value+' mm':' · 无有效深度')+'　/　有效像素 '+meta.valid_pct+'%';
  el('point').hidden=!pick;
  if(pick){
    el('point').style.left=(pick[0]+.5)/80*100+'%';el('point').style.top=(pick[1]+.5)/60*100+'%';
  }
}
el('watch').onclick=()=>{
  watching=!watching;el('watch').textContent=watching?'暂停预览':'继续预览';
  showGap(watching?'正在连接…':'已暂停预览');
};
el('expand').onclick=async()=>{try{await area.requestFullscreen()}catch{area.scrollIntoView({block:'center'})}};
el('depthMode').onclick=()=>{
  area.classList.toggle('depth');
  el('depthMode').textContent=area.classList.contains('depth')?'显示彩色':'显示深度';
};
area.onclick=e=>{
  if(!grid)return;
  const r=area.getBoundingClientRect(),w=Math.min(r.width,r.height*4/3),h=w*.75;
  const x=(e.clientX-r.left-(r.width-w)/2)/w,y=(e.clientY-r.top-(r.height-h)/2)/h;
  if(x<0||x>=1||y<0||y>=1)return;
  pick=[Math.floor(x*80),Math.floor(y*60)];range();
};
el('center').onclick=()=>{pick=null;range()};
document.addEventListener('visibilitychange',()=>{if(document.hidden)showGap('预览待机')});
async function updateCamera(){
  const c=s.camera||{};
  if(!watching||document.hidden)return;
  if(!c.live){showGap(c.status||'等待连接…');return}
  if(loading||c.received===frameStamp)return;
  loading=true;frameStamp=c.received;
  let urls=[];
  try{
    const res=await fetch('/rgbd',{cache:'no-store',signal:AbortSignal.timeout(2400)});
    if(!res.ok)throw Error();
    const bytes=await res.arrayBuffer(),head=new DataView(bytes);
    const i=12+head.getUint32(0),j=i+head.getUint32(4),k=j+head.getUint32(8);
    const data=JSON.parse(new TextDecoder().decode(bytes.slice(12,i)));
    if(k+9600!==bytes.byteLength||Math.abs(Date.now()-data.captured_at*1000)>3000)throw Error();
    urls=[bytes.slice(i,j),bytes.slice(j,k)].map(b=>URL.createObjectURL(new Blob([b],{type:'image/jpeg'})));
    const frames=urls.map(src=>{const img=new Image();img.src=src;return img});
    await Promise.all(frames.map(im=>im.decode()));
    if(!watching||document.hidden||!s.camera?.live||performance.now()-lastState>1700)return;
    pic.src=urls[0];dep.src=urls[1];
    blobURLs.forEach(v=>URL.revokeObjectURL(v));blobURLs=urls;urls=[];
    meta=data;grid=new DataView(bytes,k,9600);
    frameTime=performance.now();pic.hidden=dep.hidden=false;
    el('camera-empty').hidden=true;
    el('camera-status').textContent='RealSense D455 · 640 × 480 · 共享只读 · '+new Date(meta.captured_at*1000).toLocaleTimeString('zh-CN',{hour12:false});
    range();
  }catch{showGap('等待 D455 重新连接…')}
  finally{urls.forEach(v=>URL.revokeObjectURL(v));loading=false}
}
setInterval(()=>{if(frameTime&&performance.now()-frameTime>2200)showGap('画面过期，等待新帧')},250);

'use strict';
// Reads the visible pixels of UR5 Robot Lab only. Never accepts instructions or URLs from the server.
const {chromium}=require('playwright-core'),fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const key=require.main===module&&fs.readFileSync(path.join(os.homedir(),'.config/robot-verifytask/write'),'utf8').trim();
const base='http://127.0.0.1:8765/',sleep=n=>new Promise(r=>setTimeout(r,n));
let browser,page,previous='',lastAttempt=0,opened=0;
const log=s=>{if(previous!==s){console.log(new Date().toISOString(),s);previous=s}};
async function stop(){const b=browser;browser=page=null;if(b)await b.close().catch(()=>{})}
async function open(){
  if(!browser)browser=await chromium.launch({headless:true,timeout:12000});
  const p=await browser.newPage({viewport:{width:1512,height:1050},timezoneId:'Asia/Shanghai',serviceWorkers:'block'});
  await p.route('**/*',route=>{
    const req=route.request(),url=new URL(req.url());
    if(req.method()==='GET'&&url.origin+'/'===base&&['/','/state','/rgbd'].includes(url.pathname))return route.continue();
    return route.abort();
  });
  await p.goto(base,{waitUntil:'domcontentloaded',timeout:4000});
  await p.waitForSelector('#camera-status',{state:'attached',timeout:2500});
  page=p;opened=Date.now();
}
async function sample(mode='video'){
  if(!page||page.isClosed()){
    if(Date.now()-lastAttempt<4000)return {reason:'offline'};
    lastAttempt=Date.now();await open();
  }
  return await page.evaluate(readPreview,mode);
}
function readPreview(mode='video'){
    const out={reason:'waiting'},im=document.getElementById('camera-frame');
    if(typeof s==='undefined'||typeof lastState==='undefined'||performance.now()-lastState>1400)return {reason:'offline'};
    if(s.live&&s.pose&&s.joint_deg&&s.tcp_offset)
      out.pose={time:s.received_at,tcp:s.pose,joints:s.joint_deg,offset:s.tcp_offset};
    const msg=document.getElementById('camera-status').textContent;
    if(msg.includes('全黑'))out.reason='black';
    if(!s.camera?.live||document.hidden||im.hidden||!im.complete||!im.naturalWidth||!im.getClientRects().length||!msg.includes('共享只读'))return out;
    const active=typeof meta!=='undefined'&&meta?meta:s.camera;
    const captured=Number(active.captured_at);
    if(!captured||Math.abs(Date.now()-captured*1000)>2000||!frameTime||performance.now()-frameTime>1400)return out;
    const c=document.createElement('canvas');c.width=Math.min(448,im.naturalWidth);c.height=Math.round(im.naturalHeight*c.width/im.naturalWidth);
    const ctx=c.getContext('2d',{willReadFrequently:true});ctx.drawImage(im,0,0,c.width,c.height);
    const rgb=ctx.getImageData(0,0,c.width,c.height).data;
    let lit=0;for(let i=0;i<rgb.length;i+=64)if(rgb[i]+rgb[i+1]+rgb[i+2]>64)lit++;
    if(lit<rgb.length/6400){out.reason='black';return out}
    const packet={...out,reason:'visible',captured,valid:active.valid_pct};
    if(mode!=='depth')packet.jpeg=c.toDataURL('image/jpeg',.57).split(',')[1];
    if(mode==='depth'||mode==='both'){
      const depth=document.getElementById('depth-frame');
      if(depth?.complete&&depth.naturalWidth&&!depth.hidden){
        ctx.drawImage(depth,0,0,c.width,c.height);
        packet.depth=c.toDataURL('image/jpeg',.55).split(',')[1];
      }
    }
    return packet;
}
async function poseOnly(){
  const r=await fetch(base+'state',{redirect:'error',signal:AbortSignal.timeout(1100)});
  if(!r.ok)throw Error();
  const s=await r.json();
  if(!s.live||!s.pose||!s.joint_deg||!s.tcp_offset)return {reason:'idle'};
  return {reason:'idle',pose:{time:s.received_at,tcp:s.pose,joints:s.joint_deg,offset:s.tcp_offset}};
}
const {ws:WS}=require(path.join(path.dirname(require.resolve('playwright-core')),'lib/utilsBundle.js'));
async function startLink(host){
 const link=new WS('wss://'+host+'/publish',{headers:{Authorization:'Bearer '+key},perMessageDeflate:false,handshakeTimeout:12000});
 let mode='idle',active=true,lastRead=Date.now();
 link.on('error',()=>{active=false});
 link.on('close',()=>{active=false});
 link.on('pong',()=>{lastRead=Date.now()});
 link.on('message',msg=>{
   const val=msg.toString();
   if(['idle','pose','video','depth','both'].includes(val)){mode=val;lastRead=Date.now();log('request '+mode)}
 });
 const keep=setInterval(()=>{
   if(Date.now()-lastRead>50000){link.terminate();active=false}
   else if(link.readyState===WS.OPEN)link.ping();
 },16000);
 try{
   while(active){
     if(mode==='idle'||link.readyState!==WS.OPEN){if(browser)await stop();await sleep(220);continue}
     const start=Date.now();
     let data;
     try{
       if(mode==='pose'){if(browser)await stop();data=await poseOnly()}
       else {data=await sample(mode);if(data.reason==='offline'&&Date.now()-opened>7000)await stop()}
     }catch{data={reason:'offline'};await stop()}
     if(link.readyState===WS.OPEN&&link.bufferedAmount<22000){
       link.send(JSON.stringify({...data,at:Date.now()/1000}));
       log(mode+' '+data.reason+(data.pose?' | pose live':''));
     }
     await sleep(Math.max(70,(mode==='pose'?380:480)-(Date.now()-start)));
   }
 }finally{clearInterval(keep);link.terminate();await stop()}
}
async function run(){
 let i=0;
 for(;;){
   const host=['robot.verifytask.cn','robot-verifytask.pages.dev'][i++%2];
   try{await startLink(host)}catch{await stop()}
   log('link reconnecting');await sleep(2300);
 }
}
process.once('SIGTERM',()=>stop().finally(()=>process.exit(0)));
if(require.main===module)run().catch(()=>process.exit(1));
else module.exports={sample,stop,readPreview};

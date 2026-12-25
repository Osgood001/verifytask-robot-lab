const {chromium}=require('playwright-core'),fs=require('fs'),assert=require('node:assert/strict');
const {readPreview}=require('../cloud/relay.cjs');
const base='http://127.0.0.1:'+Number(process.argv[2]);
const send=async(data)=>{
 const r=await fetch(base+'/ingest',{method:'POST',redirect:'error',headers:{Authorization:process.env.DUMMY_KEY,'Content-Type':'application/json'},body:JSON.stringify({...data,at:Date.now()/1000})});
 assert.equal(r.status,200);return await r.json();
};
(async()=>{
 const b=await chromium.launch({headless:true});
 try{
 const source=await b.newPage();
 await source.setContent('<div id="camera-status">共享只读</div><img id="camera-frame" src="data:image/png;base64,'+fs.readFileSync('output/board.png').toString('base64')+'">');
 async function sample(black=false){
   await source.evaluate(black=>{
     window.lastState=window.frameTime=performance.now();
     window.s={camera:{live:true,captured_at:Date.now()/1000},live:false};
     document.getElementById('camera-status').textContent=black?'视频全黑':'共享只读';
     document.getElementById('camera-frame').hidden=black;
   },black);
   return source.evaluate(readPreview);
 }
 const viewer=await b.newPage();
 await viewer.route('**/*',r=>{
  if(r.request().url()===base+'/app.js')return r.fulfill({contentType:'text/javascript',body:''});
  if(r.request().url().startsWith(base+'/'))return r.continue();
  return r.abort();
 });
 await viewer.goto(base+'/');
 const isPhoto=async()=>viewer.waitForSelector('#field[data-live=no]',{timeout:5500});
 const isVideo=async()=>viewer.waitForSelector('#field[data-live=yes]',{timeout:3800});
 await isPhoto();const first=await sample();assert.equal(first.reason,'visible');
 const reply=await send(first);assert(reply.watch);
 await isVideo();assert.equal(await viewer.locator('#photo').evaluate(e=>e.naturalWidth),450);
 const next=await sample();assert(next.captured>first.captured);await send(next);
 await viewer.waitForTimeout(500);assert.equal(await viewer.innerText('#camera-label'),'现场视频');
 const gap=await sample(true);assert(!gap.jpeg);assert.equal(gap.reason,'black');await send(gap);
 await isPhoto();assert.match(await viewer.innerText('#health'),/全黑/);
 await send(await sample());await isVideo();await isPhoto();
 assert.match(await viewer.innerText('#camera-label'),/历史照片/);
 console.log('PASS: local archive -> JPEG stream -> black -> recovery -> stale -> archive');
 await viewer.click('#watch');await viewer.waitForTimeout(4400);
 const idle=await send({reason:'idle'});assert(!idle.watch);
 console.log('PASS: no camera demand after pause');
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

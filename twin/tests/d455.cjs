const {chromium}=require('playwright-core'),assert=require('assert');
(async()=>{
 const b=await chromium.launch();
 try{
 const p=await b.newPage({viewport:{width:1500,height:1140},deviceScaleFactor:1});
 const errors=[];
 p.on('pageerror',err=>{errors.push(err.message);console.log(err.message.slice(0,170))});
 p.on('request',r=>assert.equal(r.method(),'GET'));
 await p.goto('http://127.0.0.1:8765/');
 try{
 await p.waitForSelector('#camera-frame:visible',{timeout:27000});
 console.log('RGB',await p.innerText('#camera-status'),await p.innerText('#range'));
 const a=await p.evaluate(()=>[meta.color_frame,meta.depth_frame,meta.camera,meta.valid_pct]);
 await p.locator('#camera-frame').screenshot({path:'observation/d455-rgb.png'});
 await p.click('#depthMode');
 await p.waitForSelector('#depth-frame:visible');
 await p.locator('#depth-frame').screenshot({path:'observation/d455-depth.png'});
 await p.locator('#depth-frame').click({position:{x:205,y:285}});
 console.log('Depth',await p.innerText('#range'));
 await p.click('#depthMode');
 await p.waitForTimeout(900);
 const c=await p.evaluate(()=>[meta.color_frame,meta.depth_frame,meta.camera,meta.valid_pct]);
 console.log(a,c);
 assert(a[0]<c[0]&&a[1]<c[1]);assert(!errors.length);
 }catch(e){console.log(await p.innerText('#camera-status'));throw e}
 }finally{await b.close()}
})().catch(e=>{console.error(e.message.slice(0,340));process.exitCode=1})

// Read the image the workbench actually paints, after its normal live refresh.
// No device access, media download URLs, arm buttons, page reconfiguration or image cleanup.
const {chromium}=require('playwright-core'), fs=require('fs'), path=require('path');
(async()=>{
 const b=await chromium.launch({headless:true});
 try{
 const page=await b.newPage({viewport:{width:1760,height:1240},deviceScaleFactor:1});
 await page.goto('http://127.0.0.1:8765/',{waitUntil:'domcontentloaded'});
 const img=page.locator('#camera-frame');
 await img.waitFor({state:'visible',timeout:16000});
 await page.waitForFunction(()=>document.querySelector('#camera-frame').naturalWidth>0);
 await page.waitForTimeout(550);
 const frames=[];
 for(let i=0;i<5;i++){
 const frame=await page.evaluate(()=>{
  const im=document.querySelector('#camera-frame'), info=document.querySelector('#camera-status');
  if(!im.complete||im.hidden||!im.naturalWidth||!im.getClientRects().length||!document.hasFocus())return null;
  const canvas=document.createElement('canvas');canvas.width=im.naturalWidth;canvas.height=im.naturalHeight;
  canvas.getContext('2d').drawImage(im,0,0);
  return {at:new Date().toISOString(),status:info.textContent,width:im.naturalWidth,height:im.naturalHeight,buffer:canvas.toDataURL('image/png').split(',')[1]}
 });
 if(frame){const {buffer,...metadata}=frame;fs.writeFileSync('observation/page'+frames.length+'.png',Buffer.from(buffer,'base64'),{mode:0o600});frames.push(metadata)}
 await page.waitForTimeout(430);
 }
 if(frames.length<3)throw Error('Fewer than three visible preview frames');
 await page.locator('#video').screenshot({path:'observation/workbench.png',timeout:6000});
 fs.writeFileSync('observation/timing.json',JSON.stringify(frames,null,2));
 console.log(frames.length,frames[0],frames.at(-1));
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

const {chromium}=require('playwright-core'),fs=require('fs');
(async()=>{
 const b=await chromium.launch();
 try{
 const p=await b.newPage({viewport:{width:1500,height:1140},deviceScaleFactor:1});
 await p.goto('http://127.0.0.1:8765/');
 await p.waitForSelector('#camera-frame:visible',{timeout:30000});
 const samples=[];
 for(let i=0;i<14;i++){
   await p.waitForTimeout(350);
   const s=await p.evaluate(()=>{
    if(!grid||!meta)return null;
    const a={input:meta.depth_input||[640,480],at:meta.captured_at,id:meta.depth_frame,valid:meta.valid_pct};
    const c=document.createElement('canvas');c.width=640;c.height=480;
    const ctx=c.getContext('2d');ctx.drawImage(pic,0,0);
    const pixels=ctx.getImageData(0,0,640,480).data;
    for(const [name,x0,y0,x1,y1] of [['front',145,196,232,299],['rear',235,175,299,248]]){
      const points=[];
      for(let y=0;y<60;y++)for(let x=0;x<80;x++){
        const u=8*x+4,v=8*y+4,j=(640*v+u)*4;
        if(u<x0||v<y0||u>x1||v>y1||pixels[j+2]<pixels[j]+28)continue;
        points.push(grid.getUint16((y*80+x)*2));
      }
      const ok=points.filter(z=>z>0).sort((x,y)=>x-y);
      a[name]=[points.length,ok.length,ok.length?ok[Math.floor(ok.length/2)]:null];
    }
    return a
   });
   if(s&&samples.at(-1)?.id!==s.id)samples.push(s)
 }
 console.log('first',samples[0],'last',samples.at(-1));
 if(process.argv[2]==='archive'){
  const box=await p.locator('#camera-frame').boundingBox();
  const stamp=await p.evaluate(()=>meta.captured_at);
  await p.screenshot({clip:{x:box.x+box.width*.1375,y:box.y+box.height*.342,width:box.width*.49,height:box.height*.419},path:'observation/new-scene.png'});
  fs.writeFileSync('observation/new-scene.json',JSON.stringify({stamp,source:'UR5 Robot Lab / D455 8765',samples}));
 }
 fs.writeFileSync('observation/d455-'+samples[0].input[0]+'.json',JSON.stringify(samples));
 }finally{await b.close()}
})().catch(e=>{console.log(e.message);process.exitCode=1})

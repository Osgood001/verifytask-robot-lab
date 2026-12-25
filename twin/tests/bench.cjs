const {chromium}=require('playwright-core'),fs=require('fs');
(async()=>{
 const b=await chromium.launch();
 try{
 const p=await b.newPage({viewport:{width:1500,height:1140},deviceScaleFactor:1});
 await p.route('**/*',r=>r.request().method()==='GET'?r.continue():r.abort());
 await p.goto('http://127.0.0.1:8765/');
 await p.waitForSelector('#camera-frame:visible',{timeout:18000});
 const results=[];
 for(let i=0;i<16;i++){
   await p.waitForTimeout(365);
   const next=await p.evaluate(()=>{
    if(!grid||!meta||!pic.complete||pic.hidden||!pic.naturalWidth)return null;
    const row={at:meta.captured_at,id:meta.depth_frame,depth:meta.depth_input,valid:meta.valid_pct};
    const c=document.createElement('canvas');c.width=640;c.height=480;
    const ctx=c.getContext('2d');ctx.drawImage(pic,0,0);
    const pixels=ctx.getImageData(0,0,640,480).data;
    for(const [name,x0,y0,x1,y1] of [['left',293,169,356,243],['right',375,169,449,244]]){
      const all=[];
      for(let y=0;y<60;y++)for(let x=0;x<80;x++){
        const u=8*x+4,v=8*y+4,j=(640*v+u)*4;
        if(u<x0||v<y0||u>x1||v>y1||pixels[j+2]<pixels[j]+28)continue;
        all.push(grid.getUint16((y*80+x)*2));
      }
      const ok=all.filter(z=>z>0).sort((x,y)=>x-y);
      row[name]=[all.length,ok.length,ok.length?ok[Math.floor(ok.length/2)]:null];
    }
    const part=document.createElement('canvas');part.width=400;part.height=206;
    part.getContext('2d').drawImage(pic,156,134,400,206,0,0,400,206);
    return [row,part.toDataURL('image/png').split(',')[1]]
   });
   if(next&&results.at(-1)?.id!==next[0].id){results.push(next[0]);fs.writeFileSync('observation/bench.png',Buffer.from(next[1],'base64'),{mode:0o600})}
 }
 console.log('pairs',results.length,'first',results[0],'last',results.at(-1));
 fs.writeFileSync('observation/bench.json',JSON.stringify(results),{mode:0o600});
 for(const [name,u,v] of [['left',324,204],['right',412,204]]){
   const r=await p.locator('#camera-frame').boundingBox();
   await p.mouse.click(r.x+r.width*u/640,r.y+r.height*v/480);
   console.log(name,await p.innerText('#range'));
 }
 }finally{await b.close()}
})().catch(e=>{console.log(e.message);process.exitCode=1})

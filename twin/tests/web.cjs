const {chromium}=require('playwright-core');
(async()=>{
 const b=await chromium.launch({headless:true,args:['--enable-unsafe-swiftshader','--use-angle=swiftshader']});
 try{
 const p=await b.newPage({viewport:{width:1440,height:900}});
 p.on('pageerror',e=>console.log('ERR',e.message.slice(0,350)));
 p.on('response',r=>{if(!r.ok())console.log('HTTP',r.status(),r.url())});
 p.on('console',m=>{if(m.type()==='error')console.log(m.text().slice(0,140))});
 await p.goto('http://127.0.0.1:8766/');
 await p.waitForSelector('body[data-ready=yes]',{timeout:17000});
 await p.waitForTimeout(300);await p.screenshot({path:'output/ui.png'});
 await p.click('#detail');await p.click('#reset');await p.locator('#seek').evaluate(e=>{e.value=7.8;e.dispatchEvent(new Event('input'))});
 await p.waitForTimeout(300);await p.screenshot({path:'output/detail.png'});
 await p.click('#place');
 const target=await p.locator('#view>canvas').boundingBox();
 await p.mouse.click(target.x+target.width*.64,target.y+target.height*.69);
 console.log('point',await p.inputValue('#p-x'),await p.inputValue('#p-y'),await p.textContent('#phase'));
 await p.click('#live');await p.waitForTimeout(850);console.log('read only',await p.innerText('#result'));
 await p.click('#sim');await p.click('#top');await p.fill('#p-friction','0.08');
 let req=p.waitForResponse(r=>r.url().endsWith('/simulate'));await p.click('#run');console.log('trial',(await req).status());
 await p.waitForSelector('#run:enabled');console.log('case',await p.innerText('#result'));
 await p.click('#restore');await p.click('#play');await p.click('#calTab');console.log('metrics',await p.innerText('#errors'));
 await p.click('#casesTab');console.log('cases',await p.locator('.case').count());
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1})

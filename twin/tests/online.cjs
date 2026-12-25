const {chromium}=require('playwright-core'),fs=require('fs'),assert=require('assert'),os=require('os');
const base='https://robot.verifytask.cn';
const auth={username:'lab',password:fs.readFileSync(os.homedir()+'/.config/robot-verifytask/read','utf8').trim(),origin:base};
(async()=>{
 const b=await chromium.launch({args:['--enable-unsafe-swiftshader','--use-angle=swiftshader']});
 try{
 const p=await b.newPage({viewport:{width:1440,height:900},httpCredentials:auth});
 const errors=[];
 p.on('pageerror',e=>{errors.push(e.message);console.log('ERROR',e.message.slice(0,220))});
 p.on('response',r=>{if(!r.ok()&&r.status()!==401)console.log(r.status(),r.url().split('?')[0])});
 p.on('requestfailed',r=>console.log('failed',r.url().slice(0,100),r.failure()?.errorText));
 p.on('console',m=>{if(m.type()==='error')console.log('console',m.text().slice(0,120))});
 await p.goto(base+'/',{waitUntil:'domcontentloaded',timeout:45000});
 console.log('page',await p.title());
 try{
 await p.waitForSelector('body[data-ready=yes]',{timeout:65000});
 await p.locator('#phase').filter({hasText:'同步'}).waitFor({timeout:27000});
 await p.locator('#camera-label').filter({hasText:'实时彩色'}).waitFor({timeout:24000});
 const first=await p.getAttribute('#field','data-stamp');await p.waitForTimeout(2100);
 console.log('camera samples',first,await p.getAttribute('#field','data-stamp'));
 console.log('live',await p.innerText('#phase'),await p.innerText('#health'),await p.innerText('#fresh'),await p.innerText('#source'));
 await p.screenshot({path:'output/web-live.png'});
 await p.click('#switchCamera');
 await p.locator('#camera-label').filter({hasText:'对齐深度'}).waitFor({timeout:15000});
 console.log('depth',await p.innerText('#health'));await p.screenshot({path:'output/web-depth.png'});
 await p.setViewportSize({width:390,height:844});await p.waitForTimeout(450);
 await p.click('#watch');await p.waitForTimeout(5500);
 assert.match(await p.innerText('#phase'),/同步/);assert.match(await p.innerText('#health'),/已暂停/);
 await p.click('#switchCamera');
 await p.locator('#camera-label').filter({hasText:'实时彩色'}).waitFor({timeout:18000});
 console.log('mobile overflow',await p.evaluate(()=>document.documentElement.scrollWidth-innerWidth));
 await p.screenshot({path:'output/web-phone.png'});await p.setViewportSize({width:1440,height:900});
 await p.click('#sim');await p.waitForTimeout(350);
 await p.screenshot({path:'output/web-sim.png'});
 await p.fill('#p-lift','80');
 const confirm=p.waitForResponse(r=>r.url()===base+'/simulate'&&r.request().method()==='POST');
 await p.click('#run');const res=await confirm;assert.equal(res.status(),200);
 const result=await res.json();console.log('new simulation',result.config.lift,result.summary.height,result.summary.success);
 assert.equal(result.config.lift,80);assert(Math.abs(result.summary.height-80)<2);
 await p.click('#cycleTab');await p.click('[data-key=flat]');
 await p.locator('#result').filter({hasText:'失去对中'}).waitFor({timeout:10000});
 console.log('cycle',await p.innerText('#result'));
 await p.goto(base+'/board');await p.waitForSelector('#photo');
 await p.waitForTimeout(900);console.log('board',await p.title(),await p.evaluate(()=>document.querySelector('#photo').width));
 assert(!errors.length)
 }catch(e){console.log('body',(await p.innerText('body')).slice(0,280));await p.screenshot({path:'output/web-problem.png'});throw e}
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

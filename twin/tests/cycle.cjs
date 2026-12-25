const {chromium}=require('playwright-core'),assert=require('assert');
(async()=>{
const b=await chromium.launch({args:['--enable-unsafe-swiftshader','--use-angle=swiftshader']});
try{
const p=await b.newPage({viewport:{width:1420,height:900}}),errors=[];
p.on('pageerror',e=>errors.push(e.message));
p.on('response',r=>{if(!r.ok()) errors.push([r.status(),r.url()])});
await p.goto('http://127.0.0.1:8766/board');
await p.waitForSelector('body[data-ready=yes]',{timeout:5000});
console.log(await p.textContent('#frameTime'),await p.textContent('#error'));
await p.click('#useTray');await p.click('#tray');await p.locator('#photo').click({position:{x:302,y:230}});
console.log(await p.textContent('#calc'));await p.click('#reset');
await p.screenshot({path:'output/board-ui.png'});
await p.goto('http://127.0.0.1:8766/#cycle');
await p.waitForSelector('body[data-ready=yes]',{timeout:19000});await p.waitForTimeout(300);
console.log(await p.innerText('#cycleReport'),await p.innerText('#result'));
await p.screenshot({path:'output/cycle-ui.png'});
await p.click('#seeThrough');await p.click('[data-key=flat]');
await p.locator('#result').filter({hasText:'失去对中'}).waitFor({timeout:7500});
console.log(await p.innerText('#result'));
await p.click('#play');await p.click('[data-key=fine]');await p.waitForSelector('[data-key=fine].chosen',{timeout:7500});
await p.locator('#seek').evaluate(e=>{e.value=e.max;e.dispatchEvent(new Event('input'))});
console.log(await p.innerText('#phase'),await p.innerText('#clock'),await p.innerText('#result'));
await p.click('#paramTab');await p.click('#restore');
console.log('reset',await p.getAttribute('#seek','max'),errors);
assert(!errors.length);
}finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1})

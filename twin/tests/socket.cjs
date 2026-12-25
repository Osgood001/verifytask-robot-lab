const {ws:WS}=require('../node_modules/playwright-core/lib/utilsBundle.js');
const fs=require('fs'),os=require('os'),url=process.argv[2]||'robot.verifytask.cn',origin='https://'+url;
const auth='Basic '+Buffer.from('lab:'+fs.readFileSync(os.homedir()+'/.config/robot-verifytask/read','utf8').trim()).toString('base64');
(async()=>{
 const r=await fetch(origin+'/ticket',{headers:{Authorization:auth},signal:AbortSignal.timeout(12000)});
 console.log('ticket',r.status);if(!r.ok)throw Error('Cannot authenticate');
 const {ticket}=await r.json();const socket=new WS('wss://'+url+'/stream',ticket,{origin,handshakeTimeout:11000});
 const limit=setTimeout(()=>{console.log('timeout');socket.terminate();process.exitCode=1},32000);
 socket.on('open',()=>{console.log('viewer connected');socket.send('video')});
 let v=0,d=0;
 socket.on('message',raw=>{
  const x=JSON.parse(raw);
  if(x.jpg||!v)console.log(x.mode,x.reason,x.jpg?.length,x.valid,x.pose?.time,(Date.now()-x.at*1000).toFixed());
  if(x.mode==='video'&&x.jpg&&++v===3)socket.send('depth');
  if(x.mode==='depth'&&x.jpg&&++d===3)socket.send('pose');
  if(x.mode==='pose'&&x.pose){console.log('received pose only',!x.jpg);clearTimeout(limit);socket.close()}
 });
 socket.on('error',e=>{console.log(e.message);clearTimeout(limit);process.exitCode=1});
})().catch(e=>{console.log(e.message);process.exitCode=1})

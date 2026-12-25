// Demand for the read-only 8765 preview. Relay only to viewers holding a one-time ticket.
export function demand(room,skip){
  const modes=room.ctx.getWebSockets('view').filter(w=>w!==skip&&w.readyState===1).map(w=>w.deserializeAttachment()?.mode);
  const mode=['both','video','depth','pose'].find(m=>modes.includes(m))||'idle';
  const selected=modes.includes('video')&&modes.includes('depth')?'both':mode;
  for(const ws of room.ctx.getWebSockets('lab'))if(ws.readyState===1)ws.send(selected);
}
export function subscribe(room,path,req){
  if(path==='/ticket'){
    const ticket='s'+crypto.randomUUID().replaceAll('-','');
    room.tickets.set(ticket,Date.now()+30000);
    setTimeout(()=>room.tickets.delete(ticket),30050);
    return Response.json({ticket},{headers:{'Cache-Control':'no-store'}});
  }
  if(req.headers.get('Upgrade')!=='websocket')return new Response(null,{status:400});
  const role=path==='/publish'?'lab':'view',headers={};
  if(role==='view'){
    const ticket=req.headers.get('Sec-WebSocket-Protocol');
    if(!(room.tickets.get(ticket)>Date.now()))return new Response(null,{status:403});
    room.tickets.delete(ticket);headers['Sec-WebSocket-Protocol']=ticket;
  }else for(const old of room.ctx.getWebSockets('lab'))old.close(1000,'replace');
  const [outside,inside]=Object.values(new WebSocketPair());
  room.ctx.acceptWebSocket(inside,[role]);
  inside.serializeAttachment({role,mode:'idle'});
  demand(room);
  return new Response(null,{status:101,webSocket:outside,headers});
}
export function relay(room,ws,value){
  const state=ws.deserializeAttachment();
  if(!state)return false;
  if(state.role==='view'){
    if(!['video','pose','depth','idle'].includes(value))return true;
    ws.serializeAttachment({role:'view',mode:value});demand(room);return true;
  }
  if(state.role!=='lab'||typeof value!=='string'||value.length>420000)return true;
  const data=JSON.parse(value);
  if(!Number.isFinite(data.at)||Math.abs(Date.now()-1000*data.at)>4000)return true;
  for(const client of room.ctx.getWebSockets('view')){
    if(client.readyState!==1)continue;
    const mode=client.deserializeAttachment()?.mode;
    if(!mode||mode==='idle')continue;
    const jpg=mode==='video'?data.jpeg:mode==='depth'?data.depth:undefined;
    client.send(JSON.stringify({mode,reason:data.reason,pose:data.pose,at:data.at,captured:data.captured,valid:data.valid,jpg}));
  }
  return true;
}

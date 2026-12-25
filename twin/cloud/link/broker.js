import {relay,demand,subscribe} from './live.js';
// Private Pages binding. No public Worker route, no persisted media or commands.
import { DurableObject } from 'cloudflare:workers';

const jsonResp=(data,status=200)=>Response.json(data,{
  status,
  headers:{'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','X-Robots-Tag':'noindex,nofollow,noarchive'}
});
const failure=(status=503)=>jsonResp({offline:true,error:'仿真节点暂时离线，正在重连'},status);
const DEFAULT_LIMITS={
  workspace_geofence_mm:{x:[300,680],y:[-420,50],z:[40,450]},
  max_step_mm:30,
  max_velocity_m_s:0.03,
  max_accel_m_s2:0.08,
  default_lease_sec:600,
  safety_layers:['Cloudflare API Key + 10min Exclusive Lease','3D Workspace Geofence + Step/Speed Caps','UR5 is_within_safety_limits() + PolyScope Safety Planes + Physical E-Stop']
};

export class RobotRoom extends DurableObject {
  constructor(ctx,env){
    super(ctx,env);
    this.pending=new Map();
    this.controlPending=new Map();
    this.tickets=new Map();
    this.lease=null;
    this.usage=new Map();
    this.validations=new Map();
    ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair('ping','pong'));
  }

  todayKey(){
    return new Date().toISOString().slice(0,10);
  }

  getUsedSec(keyId){
    const day=this.todayKey();
    const rec=this.usage.get(keyId);
    if(!rec||rec.day!==day)return 0;
    return rec.usedSec;
  }

  addUsedSec(keyId,sec){
    const day=this.todayKey();
    const prev=this.getUsedSec(keyId);
    this.usage.set(keyId,{day,usedSec:prev+Math.max(0,Math.round(sec))});
  }

  checkLease(){
    if(this.lease&&Date.now()>=this.lease.expiresAt){
      const elapsed=(this.lease.expiresAt-this.lease.acquiredAt)/1000;
      this.addUsedSec(this.lease.keyId,elapsed);
      this.lease=null;
    }
    return this.lease;
  }

  leaseView(){
    const l=this.checkLease();
    if(!l)return {active:false,holder:null,remaining_sec:0,expires_at:null};
    return {
      active:true,
      key_id:l.keyId,
      holder:l.label,
      remaining_sec:Math.max(0,Math.ceil((l.expiresAt-Date.now())/1000)),
      acquired_at:new Date(l.acquiredAt).toISOString(),
      expires_at:new Date(l.expiresAt).toISOString(),
      lease_sec:l.leaseSec
    };
  }

  callControl(action,payload,holder,timeoutMs=10000){
    const ws=this.ctx.getWebSockets('control').find(s=>s.readyState===1);
    if(!ws)return Promise.resolve(jsonResp({offline:true,error:'本机控制网关离线（remote_gateway.py 未连接）'},503));
    if(this.controlPending.size>16)return Promise.resolve(jsonResp({error:'控制指令队列繁忙，请稍后重试'},429));
    const id=crypto.randomUUID();
    return new Promise(resolve=>{
      const timer=setTimeout(()=>{
        this.controlPending.delete(id);
        resolve(jsonResp({error:'本机控制网关响应超时'},504));
      },timeoutMs);
      this.controlPending.set(id,{ws,done:r=>{clearTimeout(timer);this.controlPending.delete(id);resolve(r)}});
      try{
        ws.send(JSON.stringify({id,action,payload,holder}));
      }catch{
        this.controlPending.get(id)?.done(jsonResp({offline:true,error:'本机控制网关连接中断'},503));
      }
    });
  }

  forwardToNode(path,method,data,frame=''){
    const ws=this.ctx.getWebSockets('node').find(s=>s.readyState===1);
    if(!ws||this.pending.size>70)return Promise.resolve(failure());
    const id=crypto.randomUUID();
    const timeout=path==='/simulate_full'||path==='/api/v1/sim/validate'?46000:(path==='/simulate'?32000:11000);
    const msg=JSON.stringify({id,path,method,data,frame});
    return new Promise(resolve=>{
      const timer=setTimeout(()=>{this.pending.delete(id);resolve(failure(504))},timeout);
      this.pending.set(id,{ws,done:r=>{clearTimeout(timer);this.pending.delete(id);resolve(r)}});
      try{ws.send(msg)}catch{this.pending.get(id)?.done(failure())}
    });
  }

  async handleApi(path,req){
    const keyId=req.headers.get('X-Api-Key-Id')||'';
    const label=req.headers.get('X-Api-Key-Label')||'';
    const role=req.headers.get('X-Api-Key-Role')||'';
    const leaseSec=Math.max(60,Math.min(1800,Number(req.headers.get('X-Api-Lease-Sec')||600)));
    const dailySec=Math.max(leaseSec,Number(req.headers.get('X-Api-Daily-Sec')||1800));
    const holder=keyId?{id:keyId,label,role}:null;

    if(path==='/api/v1/status'){
      const nodeUp=Boolean(this.ctx.getWebSockets('node').find(s=>s.readyState===1));
      const ctrlUp=Boolean(this.ctx.getWebSockets('control').find(s=>s.readyState===1));
      let hardware=null;
      if(ctrlUp){
        const r=await this.callControl('status',{},holder,5000);
        if(r.ok)try{hardware=await r.json()}catch{}
      }
      return jsonResp({ok:true,sim_node_online:nodeUp,control_gateway_online:ctrlUp,lease:this.leaseView(),hardware});
    }

    if(path==='/api/v1/robot/limits'){
      const ctrlUp=Boolean(this.ctx.getWebSockets('control').find(s=>s.readyState===1));
      if(ctrlUp)return this.callControl('limits',{},holder,5000);
      return jsonResp({ok:true,gateway_online:false,limits:DEFAULT_LIMITS});
    }

    if(path==='/api/v1/camera/frame'){
      const u=new URL(req.url);
      const include_depth=u.searchParams.get('depth')==='1';
      return this.callControl('camera_frame',{include_depth},holder,10000);
    }

    if(!keyId)return jsonResp({error:'缺少有效的 API Key'},401);

    if(path==='/api/v1/lease/acquire'){
      const cur=this.checkLease();
      if(cur){
        if(cur.keyId===keyId){
          return jsonResp({ok:true,already_held:true,lease:this.leaseView(),daily_used_sec:this.getUsedSec(keyId),daily_quota_sec:dailySec});
        }
        const rem=Math.max(1,Math.ceil((cur.expiresAt-Date.now())/1000));
        return jsonResp({ok:false,error:'实验台当前已被其他用户占用，请等待当前 10 分钟时段结束',holder:cur.label,remaining_sec:rem,retry_after_sec:rem},409);
      }
      const used=this.getUsedSec(keyId);
      const remainDaily=dailySec-used;
      if(remainDaily<60){
        return jsonResp({ok:false,error:'今日配额已用完，请明天再试或联系管理员调整额度',daily_used_sec:used,daily_quota_sec:dailySec},429);
      }
      const grant=Math.min(leaseSec,remainDaily);
      const now=Date.now();
      this.lease={keyId,label,role,acquiredAt:now,expiresAt:now+grant*1000,leaseSec:grant};
      return jsonResp({ok:true,already_held:false,lease:this.leaseView(),daily_used_sec:used,daily_quota_sec:dailySec});
    }

    if(path==='/api/v1/lease/heartbeat'){
      const cur=this.checkLease();
      if(!cur||cur.keyId!==keyId)return jsonResp({ok:false,active:false,error:'当前未持有有效租约',lease:this.leaseView()},403);
      return jsonResp({ok:true,active:true,lease:this.leaseView()});
    }

    if(path==='/api/v1/lease/release'){
      const cur=this.checkLease();
      if(!cur)return jsonResp({ok:true,released:false,message:'当前无占用租约'});
      if(cur.keyId!==keyId&&role!=='admin')return jsonResp({ok:false,error:'只能释放自己的租约'},403);
      const elapsed=Math.max(1,Math.round((Date.now()-cur.acquiredAt)/1000));
      this.addUsedSec(cur.keyId,elapsed);
      this.lease=null;
      return jsonResp({ok:true,released:true,used_sec:elapsed,daily_used_sec:this.getUsedSec(cur.keyId)});
    }

    if(path==='/api/v1/sim/validate'){
      const body=await req.text();
      if(body.length>32768)return jsonResp({error:'请求体过大'},413);
      const r=await this.forwardToNode('/api/v1/sim/validate','POST',body);
      if(!r.ok)return r;
      let parsed;
      try{parsed=await r.json()}catch{return r}
      if(parsed&&parsed.passed){
        const vid='val_'+crypto.randomUUID().replaceAll('-','').slice(0,20);
        let cfg={};
        try{cfg=JSON.parse(body)}catch{}
        this.validations.set(vid,{keyId,passed:true,safe:Boolean(parsed.safe),summary:parsed.summary||{},config:cfg,expiresAt:Date.now()+900000});
        for(const [k,v] of this.validations)if(v.expiresAt<Date.now())this.validations.delete(k);
        parsed.validation_id=vid;
        parsed.valid_for_sec=900;
      }
      return jsonResp(parsed,200);
    }

    if(path==='/api/v1/robot/stop'){
      return this.callControl('stop',{},holder,8000);
    }

    if(path==='/api/v1/robot/move'||path==='/api/v1/robot/gripper'||path==='/api/v1/robot/io'||path==='/api/v1/jobs/submit'){
      const cur=this.checkLease();
      if(!cur||cur.keyId!==keyId){
        return jsonResp({ok:false,error:'需要持有 10 分钟独占时段才能操作，请先调用 POST /api/v1/lease/acquire',lease:this.leaseView()},403);
      }
      let body={};
      try{body=JSON.parse(await req.text()||'{}')}catch{return jsonResp({error:'无效 JSON'},400)}
      if(path==='/api/v1/robot/gripper')return this.callControl('gripper',body,holder,16000);
      if(path==='/api/v1/robot/io')return this.callControl('io',body,holder,8000);
      if(path==='/api/v1/jobs/submit'){
        const vid=body.validation_id;
        const rec=vid&&this.validations.get(vid);
        if(!rec||rec.expiresAt<Date.now()||rec.keyId!==keyId||!rec.passed){
          return jsonResp({ok:false,error:'提交实机任务前必须先通过 POST /api/v1/sim/validate 仿真安全校验并传入有效 validation_id'},400);
        }
        return this.callControl('execute_job',{...body,validation:rec.summary},holder,35000);
      }
      return this.callControl('move',body,holder,35000);
    }

    return jsonResp({error:'未知 API 路径'},404);
  }

  async fetch(req){
    const path=new URL(req.url).pathname;
    if(['/ticket','/stream','/publish'].includes(path))return subscribe(this,path,req);
    if(path==='/bridge'||path==='/control'){
      if(req.headers.get('Upgrade')?.toLowerCase()!=='websocket')return failure(400);
      const tag=path==='/bridge'?'node':'control';
      for(const old of this.ctx.getWebSockets(tag))old.close(1000,'replace');
      const [outside,inside]=Object.values(new WebSocketPair());
      this.ctx.acceptWebSocket(inside,[tag]);
      if(tag==='control')inside.serializeAttachment({role:'control'});
      return new Response(null,{status:101,webSocket:outside});
    }
    if(path.startsWith('/api/v1/'))return this.handleApi(path,req);
    const data=req.method==='POST'?await req.text():'';
    if(data.length>490000)return failure(413);
    return this.forwardToNode(path,req.method,data,req.headers.get('X-Frame-Id')||'');
  }

  webSocketMessage(ws,value){
    const att=ws.deserializeAttachment();
    if(att?.role==='control'){
      try{
        const msg=JSON.parse(value);
        const job=this.controlPending.get(msg.id);
        if(job&&job.ws===ws)job.done(jsonResp(msg.data??{ok:true},msg.status||200));
      }catch{}
      return;
    }
    if(relay(this,ws,value))return;
    const msg=JSON.parse(value),job=this.pending.get(msg.id);
    if(!job||job.ws!==ws)return;
    try{
      const headers=new Headers(msg.headers);
      headers.set('X-Content-Type-Options','nosniff');
      headers.set('X-Frame-Options','DENY');
      const csp=headers.get('Content-Security-Policy');
      if(csp)headers.set('Content-Security-Policy',csp.replace("connect-src 'self'","connect-src 'self' wss://robot.verifytask.cn wss://robot-verifytask.pages.dev"));
      headers.set('Referrer-Policy','no-referrer');
      headers.set('X-Robots-Tag','noindex,nofollow,noarchive');
      headers.set('Permissions-Policy','camera=(), microphone=(), geolocation=()');
      if(!headers.has('Cache-Control'))headers.set('Cache-Control','no-store');
      const bin=Uint8Array.from(atob(msg.body),ch=>ch.charCodeAt(0));
      let body=bin.length?bin:null;
      if(msg.gzip)body=new Blob([bin]).stream().pipeThrough(new DecompressionStream('gzip'));
      job.done(new Response(body,{status:msg.status,headers}));
    }catch{job.done(failure(502))}
  }

  webSocketClose(ws){
    const att=ws.deserializeAttachment();
    if(att?.role==='view')demand(this,ws);
    for(const job of this.pending.values())if(job.ws===ws)job.done(failure());
    for(const job of this.controlPending.values())if(job.ws===ws)job.done(jsonResp({offline:true,error:'本机控制网关已断开'},503));
  }
  webSocketError(ws){this.webSocketClose(ws)}
}
export default {fetch:()=>new Response(null,{status:404})};

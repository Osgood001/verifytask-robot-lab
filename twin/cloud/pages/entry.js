// Ultra-lightweight edge-first Cloudflare Pages worker.
// Serves unified Isaac Sim 14s playback UI directly from Cloudflare Edge.
// Live camera/pose (/stream) and remote control (/api/v1/*) route through RobotRoom DO.
const fingerprints=__FINGERPRINTS__;
const apiKeys=__API_KEYS__;
const hosts=['robot.verifytask.cn','robot-verifytask.pages.dev'];
const CSP="default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self' wss://robot.verifytask.cn wss://robot-verifytask.pages.dev; object-src 'none'; frame-ancestors 'none'; form-action 'none'";

function error(status,body=null) {
 const headers={'Cache-Control':'no-store','X-Robots-Tag':'noindex, nofollow'};
 if(body!==null){headers['Content-Type']='application/json; charset=utf-8';body=JSON.stringify(body);}
 return new Response(body,{status,headers});
}
async function digest(s){
 const a=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(s));
 return [...new Uint8Array(a)].map(b=>b.toString(16).padStart(2,'0')).join('');
}
async function matchApiKey(request){
 const authHeader=request.headers.get('Authorization')||'';
 const xKey=(request.headers.get('X-API-Key')||'').trim();
 const token=authHeader.startsWith('Bearer ')?authHeader.slice(7).trim():xKey;
 if(!token)return null;
 const h=await digest(token);
 return apiKeys.find(k=>k.hash===h)||null;
}

const staticMap={
 '/':['/static/index.html','text/html; charset=utf-8','no-cache'],
 '/lab.css':['/static/lab.css','text/css; charset=utf-8','public,max-age=86400'],
 '/lab.js':['/static/lab.js','text/javascript; charset=utf-8','public,max-age=86400'],
 '/feed.js':['/static/feed.js','text/javascript; charset=utf-8','public,max-age=86400'],
 '/scene.png':['/static/scene.png','image/png','no-cache'],
 '/regrip_playback.json':['/static/regrip_playback.json','application/json; charset=utf-8','public,max-age=3600'],
 '/real_scene_layout.json':['/static/real_scene_layout.json','application/json; charset=utf-8','no-cache'],
 '/info.json':['/static/info.json','application/json; charset=utf-8','public,max-age=3600'],
};
const apiGetPaths=new Set(['/api/v1/status','/api/v1/robot/limits','/api/v1/camera/frame']);
const apiPostPaths=new Set(['/api/v1/sim/validate','/api/v1/lease/acquire','/api/v1/lease/heartbeat','/api/v1/lease/release','/api/v1/robot/move','/api/v1/robot/gripper','/api/v1/robot/io','/api/v1/robot/stop','/api/v1/jobs/submit']);

async function serveEdge(env,url,assetPath,contentType,cacheControl,isHtml=false){
 const r=await env.ASSETS.fetch(new Request(new URL(assetPath,url.origin)));
 if(!r.ok)return error(404);
 const out=new Response(r.body,r);
 out.headers.set('Content-Type',contentType);
 out.headers.set('Cache-Control',cacheControl);
 out.headers.set('X-Content-Type-Options','nosniff');
 out.headers.set('X-Frame-Options','DENY');
 out.headers.set('Referrer-Policy','no-referrer');
 if(isHtml)out.headers.set('Content-Security-Policy',CSP);
 return out;
}

export default {
 async fetch(request,env){
   const u=new URL(request.url),p=u.pathname,m=request.method;
   if(!hosts.includes(u.hostname))return error(404);
   if(u.protocol!=='https:')return Response.redirect('https://'+u.hostname+p,308);
   const auth=request.headers.get('Authorization')||'';
   let apiKey=null;

   if(m==='GET'||m==='HEAD'){
     if(staticMap[p]){
       const [ap,ct,cc]=staticMap[p];
       const res=await serveEdge(env,u,ap,ct,cc,ct.startsWith('text/html'));
       return m==='HEAD'?new Response(null,{status:res.status,headers:res.headers}):res;
     }
     if(/^\/ui\/[a-zA-Z0-9_./-]+\.js$/.test(p)){
       const res=await serveEdge(env,u,p,'text/javascript; charset=utf-8','public,max-age=86400');
       return m==='HEAD'?new Response(null,{status:res.status,headers:res.headers}):res;
     }
   }

   if(['/bridge','/publish','/control'].includes(p)){
     const role=p==='/bridge'?'bridge':p==='/publish'?'push':'control';
     if(!fingerprints[role]||await digest(auth)!==fingerprints[role])return error(403);
     if(m!=='GET'||request.headers.get('Upgrade')?.toLowerCase()!=='websocket')return error(400);
   }else if(p==='/stream'){
     if(request.headers.get('Origin')!==u.origin||!/^s[0-9a-f]{32}$/.test(request.headers.get('Sec-WebSocket-Protocol')||''))return error(403);
     if(m!=='GET'||request.headers.get('Upgrade')?.toLowerCase()!=='websocket')return error(400);
   }else if(p==='/ticket'){
     if(m!=='GET')return error(405);
   }else if(p.startsWith('/api/v1/')){
     if(apiGetPaths.has(p)){
       if(m!=='GET')return error(405,{error:'Method Not Allowed'});
       apiKey=await matchApiKey(request);
     }else if(apiPostPaths.has(p)){
       if(m!=='POST')return error(405,{error:'Method Not Allowed'});
       apiKey=await matchApiKey(request);
       if(!apiKey)return error(401,{error:'需要有效的 Authorization: Bearer <API_KEY> 或 X-API-Key'});
       if(Number(request.headers.get('Content-Length')||0)>32768)return error(413,{error:'请求体过大'});
     }else{
       return error(404,{error:'未知 API 路径'});
     }
   }else{
     return error(404);
   }

   const stub=env.LAB.get(env.LAB.idFromName('ur5-production'));
   const h=new Headers();
   if(['/bridge','/publish','/control','/stream'].includes(p))h.set('Upgrade','websocket');
   if(p==='/stream')h.set('Sec-WebSocket-Protocol',request.headers.get('Sec-WebSocket-Protocol'));
   const frame=request.headers.get('X-Frame-Id');
   if(frame&&/^\d{13}$/.test(frame))h.set('X-Frame-Id',frame);
   if(apiKey){
     h.set('X-Api-Key-Id',apiKey.id);
     h.set('X-Api-Key-Label',apiKey.label);
     h.set('X-Api-Key-Role',apiKey.role);
     h.set('X-Api-Lease-Sec',String(apiKey.lease_sec||600));
     h.set('X-Api-Daily-Sec',String(apiKey.daily_sec||1800));
   }
   const r=await stub.fetch('https://private.invalid'+p,{method:m==='POST'?m:'GET',headers:h,body:m==='POST'?request.body:undefined});
   if(m==='HEAD')return new Response(null,{status:r.status,headers:r.headers});
   return r;
 }
};

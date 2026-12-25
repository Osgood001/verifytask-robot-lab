"""Outbound-only BOHR connector. Fixed local URL, strict path/method set, no command channel."""
import asyncio,base64,gzip,json,re,time,sys
from pathlib import Path
from http.client import HTTPConnection
from websockets.asyncio.client import connect

root=Path(__file__).resolve().parent
edge=(root/'edge').read_text().strip()
bearer='Bearer '+(root/'bridge').read_text().strip()
origins=['robot-verifytask.pages.dev','robot.verifytask.cn']
read_paths=re.compile(r'/(?:|scene\.png|board(?:\.png|\.json)?|info|default|validation|report|cycles|cycle_[a-z0-9]+|sweep|model/scene\.xml|still\.png|video\.mp4|app\.js|style\.css|feed\.js|panel\.css|assets/[a-zA-Z0-9_-]+\.stl)')
allowed_headers={'content-type','content-security-policy','cache-control','x-frame-id'}
parallel=asyncio.Semaphore(16)

def serve_locally(cmd):
    path=cmd['path']
    method=cmd['method']
    headers={'X-Twin-Edge':edge}
    data=None
    if method=='POST' and path in ('/simulate','/simulate_full','/api/v1/sim/validate'):
        data=cmd['data'].encode()
        limit=1024 if path=='/simulate' else (4096 if path=='/simulate_full' else 32768)
        if len(data)>limit:raise ValueError
        headers['Content-Type']='application/json'
        headers['Origin']='https://robot.verifytask.cn'
    elif method=='GET' and read_paths.fullmatch(path):
        if re.fullmatch('[0-9]{13}',cmd.get('frame','')):headers['X-Frame-Id']=cmd['frame']
    else:raise ValueError
    timeout=45 if path in ('/simulate_full','/api/v1/sim/validate') else (30 if path=='/simulate' else 5)
    conn=HTTPConnection('127.0.0.1',8766,timeout=timeout)
    try:
        conn.request(method,path,body=data,headers=headers)
        r=conn.getresponse()
        content=r.read(2500000)
        h={k:v for k,v in r.getheaders() if k.lower() in allowed_headers}
        compress=len(content)>2000 and not path.endswith(('.png','.mp4')) and path!='/feed'
        if compress:content=gzip.compress(content,compresslevel=3)
        return dict(id=cmd['id'],status=r.status,headers=h,body=base64.b64encode(content).decode(),gzip=compress)
    finally:conn.close()

async def reply(ws,cmd):
    async with parallel:
        try:result=await asyncio.to_thread(serve_locally,cmd)
        except Exception:result=dict(id=cmd['id'],status=503,headers={},body='')
        try:await ws.send(json.dumps(result,separators=(',',':')))
        except Exception:pass

async def main():
    attempt=0
    while True:
        tasks=set()
        host=origins[attempt%2]
        try:
            async with connect('wss://'+host+'/bridge',additional_headers={'Authorization':bearer},proxy=None,
              open_timeout=10,close_timeout=3,ping_interval=20,ping_timeout=24,compression=None,max_size=1200000) as ws:
                print('Connected',host,flush=True)
                attempt=0
                async for value in ws:
                    if len(tasks)>75:continue
                    cmd=json.loads(value)
                    if not isinstance(cmd,dict) or not re.fullmatch('[0-9a-f-]{36}',cmd.get('id','')):continue
                    task=asyncio.create_task(reply(ws,cmd))
                    tasks.add(task)
                    task.add_done_callback(tasks.discard)
        except Exception as err:
            print('Unreachable',host,type(err).__name__,getattr(getattr(err,'response',None),'status_code',''),flush=True)
        for task in tasks:task.cancel()
        attempt+=1
        await asyncio.sleep(min(2*attempt,12))

if __name__=='__main__':asyncio.run(main())

"""Read-only RealSense D455 preview through the existing Windows SSH profile."""
import os,time,json,select,struct,threading,subprocess
import ur5
CAMERA='RealSense D455'
COMMAND=('C:/Users/Win11/AppData/Roaming/uv/python/cpython-3.11.18-windows-x86_64-none/python.exe -u '
         'C:/Users/Win11/RobotLab/camera-console/d455_preview.py')
lock=threading.Lock()
latest=dict(camera=CAMERA,status='预览待机')
picture=None
worker=None
active_until=0

def watch():
    global active_until,worker
    with lock:
        active_until=time.monotonic()+5
        if worker is None or not worker.is_alive():
            latest.update(status='正在连接 Windows RealSense D455…')
            worker=threading.Thread(target=run,daemon=True,name='d455')
            worker.start()

def snapshot():
    with lock:
        state=dict(latest)
        ok=picture is not None and time.monotonic()-state.get('received',0)<2 and abs(time.time()-state.get('captured_at',0))<3
        state['live']=ok
        if picture is not None and not ok:state['status']='画面过期，等待新帧'
        return state,picture if ok else None

def exact(stream,n):
    out=bytearray()
    deadline=time.monotonic()+13
    while len(out)<n:
        if time.monotonic()>deadline:raise TimeoutError
        if not select.select([stream],[],[],.4)[0]:continue
        part=os.read(stream.fileno(),n-len(out))
        if not part:raise EOFError
        out.extend(part)
    return bytes(out)

def readpair(p):
    p.stdin.write(b'R');p.stdin.flush()
    a,b,c,d=struct.unpack('>4I',exact(p.stdout,16))
    if not (0<a<4096 and 500<b<800000 and 500<c<800000 and d==9600):raise ValueError('frame size')
    info=json.loads(exact(p.stdout,a))
    images=tuple(exact(p.stdout,n) for n in (b,c,d))
    if info.get('camera')!=CAMERA or not all(i.startswith(b'\xff\xd8') and i.endswith(b'\xff\xd9') for i in images[:2]):raise ValueError('frame format')
    return info,images

def connect():
    return subprocess.Popen(ur5.SSH+['-T','win11',COMMAND],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)

def close(p):
    try:
        p.stdin.close()
        p.wait(timeout=2)
    except (OSError,subprocess.TimeoutExpired):pass
    ur5.close(p)

def run():
    global picture,worker
    while True:
        with lock:
            if time.monotonic()>=active_until:
                picture=worker=None
                latest.clear();latest.update(camera=CAMERA,status='预览已停止')
                return
        p=None
        try:
            p=connect()
            last=0
            while time.monotonic()<active_until:
                start=time.monotonic()
                data,pair=readpair(p)
                at=data['captured_at']
                if at>last and abs(time.time()-at)<3:
                    last=at
                    with lock:
                        latest.clear();latest.update(data,received=time.monotonic(),status='只读 · RGB-D')
                        picture=pair
                time.sleep(max(0,.19-(time.monotonic()-start)))
        except (OSError,EOFError,ValueError,KeyError,TypeError):
            with lock:
                latest.clear();latest.update(camera=CAMERA,status='D455 暂无有效帧，正在重连…')
                picture=None
        finally:
            if p is not None:close(p)
        if time.monotonic()<active_until:time.sleep(2)

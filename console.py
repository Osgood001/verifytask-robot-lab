import json
import math
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import move_z
import remote_d455 as camera_remote
import struct
import ur5

HOST = '127.0.0.1'
PORT = 8765
ORIGIN = f'http://{HOST}:{PORT}'
TOKEN = secrets.token_urlsafe(32)
LOCK = threading.Lock()
STATE = {}
CONTROL = dict(armed_until=0.0, remaining_mm=0, busy=False, message='操作未启用', result=None)
REQUESTS = set()

def is_live(state):
    return time.monotonic() - state.get('monotonic', 0) < 1.0

def can_move(state):
    return is_live(state) and bool(state.get('pose')) and move_z.ready(state)

def disarm_locked(message):
    CONTROL.update(armed_until=0.0, remaining_mm=0, message=message)

def control_snapshot():
    with LOCK:
        state = dict(STATE)
        if not is_live(state) or (state and (state['emergency'] or state['protective'] or state['safety_mode'] != 1)):
            if CONTROL['armed_until']:
                disarm_locked('状态异常或断开，已锁定')
        if CONTROL['armed_until'] and time.monotonic() >= CONTROL['armed_until']:
            disarm_locked('操作授权已超时，请核对现场后重新启用')
        data = dict(CONTROL)
        data['armed'] = data['armed_until'] > time.monotonic()
        data['ready'] = can_move(state)
        state['live'] = is_live(state)
        state['control'] = data
        state['camera'] = camera_remote.snapshot()[0]
        return state

def poll():
    while True:
        process = ur5.connect(30012)
        try:
            for frame in ur5.states(process, time.monotonic() + 3600):
                with LOCK:
                    STATE.clear()
                    STATE.update(frame)
                    if CONTROL['armed_until'] and (frame['emergency'] or frame['protective'] or frame['safety_mode'] != 1):
                        disarm_locked('安全状态变化，已锁定')
        except Exception as error:
            print(error, flush=True)
        finally:
            ur5.close(process)
            with LOCK:
                STATE.clear()
                disarm_locked('通信中断，已锁定')
        time.sleep(1)

def execute(distance, pose):
    try:
        result = move_z.move_down(distance, pose)
        with LOCK:
            CONTROL['result'] = result
            CONTROL['message'] = f"已完成，实际 ΔZ = {result['delta_xyz_mm'][2]:.3f} mm"
            if CONTROL['remaining_mm'] <= 0:
                CONTROL['armed_until'] = 0
    except Exception as error:
        with LOCK:
            disarm_locked(f'未确认完成，已锁定：{error}')
    finally:
        with LOCK:
            CONTROL['busy'] = False

class Handler(BaseHTTPRequestHandler):
    def send_body(self, body, typ, status=200):
        self.send_response(status)
        self.send_header('Content-Type', typ)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, value, status=200):
        self.send_body(json.dumps(value, ensure_ascii=False).encode(), 'application/json', status)

    def do_GET(self):
        if self.headers.get('Host') != f'{HOST}:{PORT}':
            self.send_error(403)
            return
        if self.path == '/state':
            if self.headers.get('X-RGBD-Preview') == '1' or self.headers.get('X-A320-Preview') == '1':
                camera_remote.watch()
            self.send_json(control_snapshot())
        elif self.path == '/rgbd':
            info, pair = camera_remote.snapshot()
            if pair is None:
                self.send_error(503, 'D455 unavailable')
                return
            meta = json.dumps(info).encode()
            rgb, depth, grid = pair
            packet = struct.pack('>III',len(meta),len(rgb),len(depth)) + meta + rgb + depth + grid
            self.send_body(packet,'application/octet-stream')
        elif self.path.startswith('/camera.jpg'):
            _, image = camera_remote.snapshot()
            if image is None:
                self.send_error(503, 'Camera unavailable')
            else:
                self.send_body(image[0], 'image/jpeg')
        elif self.path == '/':
            html = Path(__file__).with_name('index.html').read_text()
            self.send_body(html.replace('__CONTROL_TOKEN__', TOKEN).encode(), 'text/html; charset=utf-8')
        else:
            self.send_error(404)

    def do_POST(self):
        if (self.headers.get('Host') != f'{HOST}:{PORT}' or
                self.headers.get('Origin') != ORIGIN or
                not secrets.compare_digest(self.headers.get('X-Control-Token', ''), TOKEN)):
            self.send_json({'error': '无效的本地控制请求'}, 403)
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 4096:
                raise ValueError('invalid length')
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError('invalid object')
        except (ValueError, TypeError):
            self.send_json({'error': '无效请求'}, 400)
            return
        with LOCK:
            if self.path == '/arm':
                if CONTROL['busy'] or not can_move(STATE) or data.get('confirmed') is not True:
                    self.send_json({'error':'当前不能启用操作'}, 409)
                    return
                CONTROL.update(armed_until=time.monotonic()+120, remaining_mm=60, message='操作已启用（本次累计最多 60 mm）', result=None)
            elif self.path == '/disarm':
                disarm_locked('已锁定；正在执行的单次指令须由硬件急停处置紧急情况')
            elif self.path == '/move':
                distance = data.get('distance_mm')
                request_id = data.get('request_id')
                stamp = data.get('stamp_us')
                if type(distance) is not int or distance not in (5,10,30,60) or not isinstance(request_id,str) or len(request_id)>80:
                    self.send_json({'error':'无效步长'}, 400)
                    return
                if request_id in REQUESTS:
                    self.send_json({'error':'重复请求已拒绝'}, 409)
                    return
                age = STATE.get('stamp_us',0) - stamp if type(stamp) is int else math.inf
                if (CONTROL['busy'] or not can_move(STATE) or CONTROL['armed_until'] <= time.monotonic() or
                        distance > CONTROL['remaining_mm'] or not 0 <= age <= 1000000):
                    self.send_json({'error':'操作未启用、状态过期、正在运动或超出本次行程'}, 409)
                    return
                REQUESTS.add(request_id)
                CONTROL.update(busy=True, remaining_mm=CONTROL['remaining_mm']-distance,
                               message=f'执行下移 {distance} mm', result=None)
                pose = list(STATE['pose'])
                threading.Thread(target=execute, args=(distance,pose),daemon=True).start()
            else:
                self.send_error(404)
                return
        self.send_json({'ok':True})

    def log_message(self,*args):
        pass

if __name__ == '__main__':
    threading.Thread(target=poll,daemon=True).start()
    ThreadingHTTPServer((HOST,PORT),Handler).serve_forever()

"""Shared, video-only A320 preview. Keep frames in memory only while watched."""
import os
import select
import struct
import subprocess
import threading
import time

import ur5

COMMAND = 'C:/Users/Win11/RobotLab/camera-console/A320Preview.exe 0'
CAMERA = 'GoPro · A320'
IDLE = '预览已停止'
lock = threading.Lock()
latest = dict(camera=CAMERA, status=IDLE)
jpeg = None
active_until = 0
worker = None


def watch():
    global worker, active_until
    with lock:
        active_until = time.monotonic() + 5
        if worker is None or not worker.is_alive():
            latest.update(status='正在连接 Windows A320 采集卡…')
            worker = threading.Thread(target=run, daemon=True, name='a320')
            worker.start()


def snapshot():
    with lock:
        data = dict(latest)
        fresh = jpeg is not None and time.monotonic() - data.get('received', 0) < 1.5
        fresh = fresh and abs(time.time() - data.get('captured_at', 0)) < 2
        data['live'] = fresh
        if not fresh and jpeg is not None:
            data['status'] = '画面过期，等待新帧'
        return data, jpeg if fresh else None


def read_exact(stream, length):
    buf = bytearray()
    deadline = time.monotonic() + 10
    while len(buf) < length:
        if time.monotonic() >= deadline:
            raise TimeoutError
        if not select.select([stream], [], [], .4)[0]:
            continue
        data = os.read(stream.fileno(), length - len(buf))
        if not data:
            raise EOFError
        buf.extend(data)
    return bytes(buf)


def run():
    global worker, jpeg
    while True:
        with lock:
            if time.monotonic() >= active_until:
                latest.clear()
                latest.update(camera=CAMERA, status=IDLE)
                jpeg = worker = None
                return
        proc = None
        try:
            proc = subprocess.Popen(ur5.SSH + ['-T', 'win11', COMMAND], stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            last_ms = 0
            while time.monotonic() < active_until:
                size, ms = struct.unpack('>Iq', read_exact(proc.stdout, 12))
                if not (100 < size <= 4000000):
                    raise ValueError
                frame = read_exact(proc.stdout, size)
                if not frame.startswith(b'\xff\xd8') or not frame.endswith(b'\xff\xd9'):
                    raise ValueError
                if ms <= last_ms or abs(time.time() - ms / 1000) >= 2:
                    with lock:
                        jpeg = None
                        latest['status'] = '时间戳异常，等待最新画面'
                    continue
                last_ms = ms
                with lock:
                    latest.update(camera=CAMERA, captured_at=ms / 1000, received=time.monotonic(),
                                  status='共享只读预览')
                    jpeg = frame
        except (OSError, EOFError, ValueError):
            with lock:
                latest.clear()
                latest.update(camera=CAMERA, status='A320 视频未就绪，正在重连…')
                jpeg = None
        finally:
            if proc is not None:
                ur5.close(proc)
        if time.monotonic() < active_until:
            time.sleep(3)

import datetime
import math
import os
import select
import struct
import subprocess
import time

HOST = '192.168.5.2'
SSH = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=6']

def connect(port):
    return subprocess.Popen(SSH + ['-W', f'{HOST}:{port}', 'win11'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

def close(p):
    if p.poll() is None:
        p.terminate()
        try:
            p.wait(timeout=2)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
    for stream in (p.stdin, p.stdout, p.stderr):
        stream.close()

def decode(payload):
    subs = {}
    offset = 0
    while offset + 5 <= len(payload):
        size, kind = struct.unpack_from('>IB', payload, offset)
        if size < 5 or offset + size > len(payload):
            raise ValueError('invalid state subpackage')
        subs[kind] = payload[offset+5:offset+size]
        offset += size
    if offset != len(payload) or not all(k in subs for k in (0,1,3,4)):
        return None
    mode, joint, board, cart = [subs[k] for k in (0,1,3,4)]
    stamp, *flags, robotmode, controlmode = struct.unpack_from('>Q7?BB', mode)
    if len(joint) != 246 or len(board) < 63:
        raise ValueError('unexpected state format')
    joints = [struct.unpack_from('>dddffffB', joint, 41*i) for i in range(6)]
    pose = struct.unpack_from('>12d', cart)
    din, dout = struct.unpack_from('>II', board)
    return dict(stamp_us=stamp, connected=flags[0], enabled=flags[1], powered=flags[2],
                emergency=flags[3], protective=flags[4], running=flags[5], paused=flags[6],
                robot_mode=robotmode, control_mode=controlmode, safety_mode=board[60],
                speed_scaling=struct.unpack_from('>d', mode, 25)[0],
                joint_deg=[math.degrees(j[0]) for j in joints],
                joint_vel_deg=[math.degrees(j[2]) for j in joints], pose=list(pose[:6]),
                tcp_offset=list(pose[6:]), digital_in=din, digital_out=dout,
                received_at=datetime.datetime.now().astimezone().isoformat(),
                monotonic=time.monotonic())

def states(process, deadline):
    buffer = bytearray()
    while time.monotonic() < deadline:
        readable, _, _ = select.select([process.stdout], [], [], 0.25)
        if not readable:
            if process.poll() is not None:
                break
            continue
        data = os.read(process.stdout.fileno(), 65536)
        if not data:
            break
        buffer.extend(data)
        while len(buffer) >= 5:
            length, kind = struct.unpack_from('>IB', buffer)
            if length < 5 or length > 100000:
                raise ValueError('invalid state frame')
            if len(buffer) < length:
                break
            payload = bytes(buffer[5:length])
            del buffer[:length]
            if kind == 16:
                frame = decode(payload)
                if frame:
                    yield frame

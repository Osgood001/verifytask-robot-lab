"""Run on Win11. Stream aligned D435i RGB frames + depth metadata over SSH stdout."""
import io
import json
import os
from pathlib import Path
import struct
import sys
import time

sdk = Path.home() / 'Documents' / 'RealSense SDK 2.0' / 'bin' / 'x64'
sys.path.insert(0, str(sdk))
sys.path.insert(0, str(Path(__file__).with_name('deps')))
dll = os.add_dll_directory(str(sdk))
import pyrealsense2 as rs
import numpy as np
from PIL import Image

devices = [dev for dev in rs.context().query_devices()
           if 'D435I' in dev.get_info(rs.camera_info.name).upper()
           or '435I' in dev.get_info(rs.camera_info.name).upper()]
if len(devices) != 1:
    raise SystemExit(f'Expected one D435i, found {len(devices)}')
device = devices[0]
serial = device.get_info(rs.camera_info.serial_number)
pipe = rs.pipeline()
config = rs.config()
config.enable_device(serial)
config.enable_stream(rs.stream.depth,640,480,rs.format.z16,15)
config.enable_stream(rs.stream.color,640,480,rs.format.rgb8,15)
profile = pipe.start(config)
align = rs.align(rs.stream.color)
try:
    while True:
        frames = align.process(pipe.wait_for_frames(5000))
        color, depth = frames.get_color_frame(), frames.get_depth_frame()
        if not color or not depth:
            continue
        rgb = np.asanyarray(color.get_data())
        image = Image.fromarray(rgb)
        output = io.BytesIO()
        image.save(output, format='JPEG', quality=78)
        jpeg = output.getvalue()
        # A coarse color candidate only, not a verified grasp pose.
        hsv = np.asarray(image.convert('HSV'))
        hue, saturation, value = hsv[:,:,0], hsv[:,:,1], hsv[:,:,2]
        ys,xs = np.nonzero((hue>=130)&(hue<=185)&(saturation>=85)&(value>=65))
        candidate = None
        if len(xs)>100:
            u,v = int(np.median(xs)),int(np.median(ys))
            samples = np.asanyarray(depth.get_data())[max(0,v-4):v+5,max(0,u-4):u+5]
            samples = samples[samples>0]
            z = float(np.median(samples))*profile.get_device().first_depth_sensor().get_depth_scale() if len(samples) else None
            intr = depth.profile.as_video_stream_profile().intrinsics
            candidate = {'pixel':[u,v],'pixels':int(len(xs)), 'depth_m':z,
                         'camera_xyz_m':rs.rs2_deproject_pixel_to_point(intr,[u,v],z) if z else None}
        meta = json.dumps({'camera':'D435i','width':640,'height':480,
                           'captured_at':time.time(),'blue_candidate':candidate}).encode()
        sys.stdout.buffer.write(struct.pack('>II',len(meta),len(jpeg))+meta+jpeg)
        sys.stdout.buffer.flush()
        time.sleep(.06)
finally:
    pipe.stop()

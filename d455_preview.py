"""Respond to a single preview reader. D455 only, no device reset or settings changes."""
from pathlib import Path
import os,sys,time,json,io,struct,threading,queue,msvcrt
sdk=Path.home()/'Documents'/'RealSense SDK 2.0'/'bin'/'x64'
sys.path[:0]=[str(Path(__file__).with_name('deps')),str(sdk)]
dll=os.add_dll_directory(str(sdk))
import pyrealsense2 as rs
import numpy as np
from PIL import Image

def encode(im,quality):
    out=io.BytesIO()
    Image.fromarray(im).save(out,format='JPEG',quality=quality)
    return out.getvalue()

def stream():
    for f in (sys.stdin,sys.stdout):msvcrt.setmode(f.fileno(),os.O_BINARY)
    devs=[d for d in rs.context().query_devices() if d.get_info(rs.camera_info.product_id).upper()=='0B5C' and 'D455' in d.get_info(rs.camera_info.name)]
    if len(devs)!=1:raise RuntimeError('Expected one D455')
    dev=devs[0]
    cfg=rs.config()
    cfg.enable_device(dev.get_info(rs.camera_info.serial_number))
    size=(480,270) if Path(__file__).with_name('use480.flag').is_file() else (640,480)
    cfg.enable_stream(rs.stream.color,640,480,rs.format.rgb8,15)
    cfg.enable_stream(rs.stream.depth,*size,rs.format.z16,15)
    pipe=rs.pipeline()
    profile=pipe.start(cfg)
    try:
        scale=profile.get_device().first_depth_sensor().get_depth_scale()
        align=rs.align(rs.stream.color)
        intr=profile.get_stream(rs.stream.color).as_video_stream_profile().intrinsics
        x=np.arange(256)
        palette=np.stack([np.interp(x,[0,74,155,255],v) for v in ((251,82,21,29),(181,227,131,31),(64,184,206,89))],axis=1).astype(np.uint8)
        for _ in range(5):pipe.wait_for_frames(4500)
        requests=queue.Queue(maxsize=1)
        def accept():
            while True:
                data=os.read(sys.stdin.fileno(),1)
                requests.put(data)
                if not data:return
        threading.Thread(target=accept,daemon=True).start()
        while True:
            try:request=requests.get(timeout=10)
            except queue.Empty:break
            if request!=b'R':break
            pipe.poll_for_frames()
            pair=pipe.wait_for_frames(3500)
            at=time.time()
            pair=align.process(pair)
            c,d=pair.get_color_frame(),pair.get_depth_frame()
            if not c or not d:raise RuntimeError('No aligned frameset')
            rgb=np.asanyarray(c.get_data())
            z=np.asanyarray(d.get_data())
            meters=z.astype(np.float32)*scale
            depth=palette[np.interp(meters,[.2,.45,.8,3.],[0,115,185,255]).astype(np.uint8)]
            depth[z==0]=(7,11,17)
            center=meters[231:249,311:329]
            valid=center[center>0]
            # Sparse depth samples at the centers of 8x8 cells. Zero means no return.
            grid=np.rint(meters[4::8,4::8]*1000).astype('>u2').tobytes()
            meta=dict(camera='RealSense D455',width=640,height=480,captured_at=at,
                      depth_input=list(size),color_frame=int(c.get_frame_number()),depth_frame=int(d.get_frame_number()),
                      valid_pct=round(100*np.count_nonzero(z)/z.size,1),
                      center_mm=int(round(float(np.median(valid))*1000)) if valid.size>=25 else None,
                      usb=dev.get_info(rs.camera_info.usb_type_descriptor),depth_scale=scale,
                      intrinsics=dict(fx=intr.fx,fy=intr.fy,cx=intr.ppx,cy=intr.ppy,distortion=str(intr.model),coeffs=list(intr.coeffs)))
            bins=[json.dumps(meta).encode(),encode(rgb,80),encode(depth,59),grid]
            sys.stdout.buffer.write(struct.pack('>4I',*[len(b) for b in bins])+b''.join(bins))
            sys.stdout.buffer.flush()
    finally:pipe.stop()

if __name__=='__main__':stream()

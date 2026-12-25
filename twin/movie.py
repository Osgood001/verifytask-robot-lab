from simulate import *
import cv2
a=json.load(open(ROOT/'output/default.json'))
m=mj.MjModel.from_xml_path(str(ROOT/'model/scene.xml'));d=mj.MjData(m)
m.vis.global_.offwidth=1024;m.vis.global_.offheight=660
m.vis.headlight.ambient[:]=[.42,.42,.44]
m.vis.headlight.diffuse[:]=[.55,.55,.55]
c=mj.MjvCamera();mj.mjv_defaultCamera(c)
p=ROOT/'output'/'simulation.mp4'
writer=cv2.VideoWriter(str(p),cv2.VideoWriter_fourcc(*'avc1'),25,(1024,660))
if not writer.isOpened():writer=cv2.VideoWriter(str(p),cv2.VideoWriter_fourcc(*'mp4v'),25,(1024,660))
assert writer.isOpened()
with mj.Renderer(m,height=660,width=1024) as ren:
    for row in a['frames'][::2]:
        t=row[0]
        d.qpos[:]=row[1:23];mj.mj_forward(m,d)
        w=smooth((t-2.3)/2.2)
        c.lookat[:]=np.array([.26,-.08,.27])*(1-w)+np.array([.504,-.18,.124])*w
        c.distance=1.07-.60*w;c.azimuth=106+43*w;c.elevation=-22+6*w
        ren.update_scene(d,camera=c)
        img=cv2.cvtColor(ren.render(),cv2.COLOR_RGB2BGR)
        cv2.putText(img,'SIMULATION   /   UR5 + DICE V6     %.2f s'%t,(26,41),cv2.FONT_HERSHEY_DUPLEX,.66,(230,241,240),1,cv2.LINE_AA)
        cv2.putText(img,'Lid height  %5.1f mm     Jaw contact  %4.1f / %4.1f N'%(1000*row[18],row[26],row[27]),(26,632),cv2.FONT_HERSHEY_DUPLEX,.57,(205,250,211),1,cv2.LINE_AA)
        writer.write(img)
writer.release()
cap=cv2.VideoCapture(str(p));ok,_=cap.read()
print(ok,cap.get(cv2.CAP_PROP_FRAME_COUNT),p.stat().st_size)
assert ok and cap.get(cv2.CAP_PROP_FRAME_COUNT)>210
cap.release()

from simulate import *
from PIL import Image
a=json.load(open(ROOT/'output/default.json'))
m=mj.MjModel.from_xml_path(str(ROOT/'model/scene.xml'))
d=mj.MjData(m);m.vis.global_.offwidth=1280;m.vis.global_.offheight=780
m.vis.headlight.ambient[:]=[.38,.38,.4]
m.vis.headlight.diffuse[:]=[.55,.55,.55]
c=mj.MjvCamera();mj.mjv_defaultCamera(c)
with mj.Renderer(m,height=780,width=1280) as ren:
    for i,(t,dist,target) in enumerate([(8.4,1.14,[.26,-.08,.27]),(7.8,.42,[.49,-.18,.15])]):
        d.qpos[:]=a['frames'][round(t*50)][1:23];mj.mj_forward(m,d)
        c.lookat[:]=target;c.distance=dist;c.azimuth=106;c.elevation=-21
        ren.update_scene(d,camera=c)
        Image.fromarray(ren.render()).save(ROOT/f'output/view{i}.png')

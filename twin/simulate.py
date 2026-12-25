"""Offline contact trials. There are no robot/network clients in this module."""
import time, functools
import mujoco as mj
from scipy.interpolate import CubicSpline
from kin import *
from make_model import D
def smooth(v):
    a=np.clip(v,0,1)
    return a*a*a*(10+a*(-15+6*a))
@functools.lru_cache(12)
def path(x,y,z,angle):
    zs=np.linspace(.21,z,14)
    q=q0
    pts=[]
    for height in zs:
        q=ik([x,y,height],angle,q)
        pts.append(q)
    return CubicSpline(zs[::-1],pts[::-1])
defaults=dict(x=475,y=-180,height=37,dx=0,dy=0,friction=.67,mass=36,close=73,lift=100,yaw=90)
def trial(config=None,dt=.001,save=True):
    cfg=defaults| (config or {})
    x,y,z=[cfg[k]/1000 for k in ('x','y','height')]
    lift=cfg['lift']/1000
    qpath=path(x,y,z,np.deg2rad(cfg['yaw']))
    m=mj.MjModel.from_xml_path(str(ROOT/'model/scene.xml'))
    m.opt.timestep=dt
    m.body('tray').pos[:2]=[x+.133,y]
    m.body('lid').inertia[:]*=cfg['mass']/36
    m.body('lid').mass[0]=cfg['mass']*.001
    for n in ['plus','minus']:m.geom(n).friction[0]=cfg['friction']
    d=mj.MjData(m)
    mj.mj_setConst(m,d)
    mj.mj_resetDataKeyframe(m,d,0)
    d.qpos[8:10]=[x+.133,y]
    d.qpos[15:17]=[x+cfg['dx']*.001,y+cfg['dy']*.001]
    mj.mj_forward(m,d)
    stages=[(0,'实测起姿'),(0.25,'移至上方'),(2.65,'垂直接近'),(4.25,'双指合拢'),(5.20,'试提 15 mm'),(5.95,'保持检测'),(6.4,'继续提升'),(7.65,'悬停检查')]
    ts=np.arange(round(8.65/dt)+1)*dt
    approach=smooth((ts-.25)/2.4)
    heights=.21+(z-.21)*smooth((ts-2.65)/1.6)+.015*smooth((ts-5.2)/.75)+(lift-.015)*smooth((ts-6.4)/1.25)
    qs=q0+(qpath(heights)-q0)*approach[:,None]
    qs[:,4]-=.72*np.sin(pi*approach)**2
    js=.017+(cfg['close']*.0005-.04-.017)*smooth((ts-4.25)/.76)
    body=m.geom_bodyid
    lid=m.body('lid').id
    jaw=[m.body('plus').id,m.body('minus').id]
    arm={m.body(k).id for k in links[1:]+['tool','plus','minus']}
    torque=np.zeros(6);frames_out=[];collisions=set();force=np.zeros(6);peak=0.;max_pen=0.;recent=[];touches=0
    gate=None;gate_xyz=None;gate_q=None
    is_arm=np.isin(body,list(arm))
    for i,t in enumerate(ts):
        d.ctrl[:6]=qs[i] if gate_q is None else gate_q
        d.ctrl[6:]=js[i]
        mj.mj_step(m,d)
        torque=np.maximum(torque,np.abs(d.actuator_force[:6]))
        if d.ncon:
            ids=d.contact.geom
            for k in np.flatnonzero(is_arm[ids].any(axis=1)):
                a,b=map(int,body[ids[k]])
                if lid not in (a,b) or not (a in jaw or b in jaw):
                    collisions.add(tuple(m.geom(int(n)).name for n in ids[k]))
        if i%max(1,round(.004/dt))==0:
            forces=[0.,0.]
            for k,c in enumerate(d.contact):
                a,b=map(int,body[c.geom])
                if a not in arm and b not in arm:continue
                if lid in (a,b) and (a in jaw or b in jaw):
                    mj.mj_contactForce(m,d,k,force)
                    forces[jaw.index(a if a in jaw else b)]+=float(force[0])
                    max_pen=max(max_pen,-c.dist)
                else:
                    collisions.add((m.geom(c.geom1).name,m.geom(c.geom2).name))
            peak=max(peak,*forces)
            if min(forces)>.05:touches+=1
            if t>8.3:recent.append([d.qpos[17],min(forces)])
            if gate is None and t>=6.24:
                gate_xyz=d.qpos[15:18].copy()
                gate=bool(not collisions and gate_xyz[2]>.011 and min(forces)>.1)
                if not gate:gate_q=qs[i].copy()
        if save and i%max(1,round(.02/dt))==0:
            frames_out.append([round(float(n),7) for n in [t,*d.qpos,*d.site('tcp').xpos,*forces,*d.actuator_force[:6],*d.qvel[:6]]])
    vals=np.array(recent)
    assert np.isfinite(d.qpos).all() and d.time>8.6
    success=bool(gate and not collisions and np.min(vals[:,0])>lift-.005 and np.mean(vals[:,1]>.1)>.9)
    summary=dict(peakActuatorNm=torque.round(3).tolist(),success=success,gate=gate,gateLift=round(gate_xyz[2]*1000,3),height=round(d.qpos[17]*1000,3),peakForce=round(peak,2),peakPen=round(max_pen*1000,3),holdFraction=round(float(np.mean(vals[:,1]>.1)),3),collisions=sorted(collisions)[:10],dt=dt)
    return dict(config=cfg,summary=summary,frames=frames_out,stages=stages)
if __name__=='__main__':
    tic=time.perf_counter()
    res=trial()
    print('time',time.perf_counter()-tic,res['summary'])
    for row in res['frames'][::25]:print(row[0],np.round(np.array(row[23:26])*1000,1),np.round(np.array(row[16:19])*1000,1),np.round(row[26:],2))
    (ROOT/'output/default.json').write_text(json.dumps(res,separators=(',',':')) )

"""UR5 CB3 calibrated frames for offline simulation. Length in m, rotation in rad."""
from pathlib import Path
import json, struct
import numpy as np
from scipy.spatial.transform import Rotation as Rot
from scipy.optimize import least_squares
ROOT=Path(__file__).resolve().parent
state=json.loads((ROOT/'model/state.json').read_text())
q0=np.deg2rad(state['joint_deg'])
def T(pos=(0,0,0),rot=None):
    m=np.eye(4)
    m[:3,3]=pos
    if rot is not None:m[:3,:3]=rot
    return m
def rot(x,y,z):return Rot.from_euler('xyz',[x,y,z]).as_matrix()
pi=np.pi
def Z(q):
    c,s=np.cos(q),np.sin(q)
    return np.array([[c,-s,0,0],[s,c,0,0],[0,0,1,0],[0,0,0,1]])
def fmt(x):return ' '.join('%.14g'%v for v in x)
def quat(r):return np.roll(Rot.from_matrix(r[:3,:3]).as_quat(),1)
def attr(x):return f'pos="{fmt(x[:3,3])}" quat="{fmt(quat(x))}"'
p=struct.unpack('>6I24dI',(ROOT/'model/sub5.bin').read_bytes())
assert p[-1]==2
actual=np.array(p[6:30]).reshape(4,6).T
nominal=np.array([[0,0,.089159,pi/2],[0,-.425,0,0],[0,-.39225,0,0],[0,0,.10915,pi/2],[0,0,.09465,-pi/2],[0,0,.0823,0]])
offset=T(state['tcp_offset'][:3],Rot.from_rotvec(state['tcp_offset'][3:]).as_matrix())
def dh(param,q):
    a=np.eye(4)
    frames=[]
    for angle,(theta,x,d,alpha) in zip(q,param):
        frames.append(a.copy())
        a=a@Z(angle+theta)@T([x,0,d],rot(alpha,0,0))
    return frames,a
# Relocate DH origins along their axes. UR near-parallel axes imply very
# distant DH intersections. A frame shift along its Z commutes with Rz(q).
def reduce_dh():
    frames,end=dh(actual,np.zeros(6))
    ref,_=dh(nominal,np.zeros(6))
    offsets=[.089159,0,0,.10915,.09465,.0823]
    chain=[];last=np.eye(4)
    for f,r,d in zip(frames,ref,offsets):
        origin=r[:3,3]+r[:3,2]*d
        z=f[:3,2]
        pos=f[:3,3]+z*np.dot(z,origin-f[:3,3])
        y=np.cross(z,r[:3,0]);y/=np.linalg.norm(y)
        A=T(pos,np.column_stack([np.cross(y,z),y,z]))
        chain.append(np.linalg.inv(last)@A);last=A
    return chain,np.linalg.inv(last)@end
chain,flange=reduce_dh()
def frames(q):
    m=np.eye(4);arr=[m]
    for pre,ang in zip(chain,q):
        m=m@pre@Z(ang);arr.append(m)
    return arr+[m@flange,m@flange@offset]
links=['base','shoulder','upperarm','forearm','wrist1','wrist2','wrist3']
visual=[T(rot=rot(0,0,pi)),T(rot=rot(0,0,pi)),T([0,0,.13585],rot(pi/2,0,-pi/2)),T([0,0,.0165],rot(pi/2,0,-pi/2)),T([0,0,-.093],rot(pi/2,0,0)),T([0,0,-.095]),T([0,0,-.0818],rot(pi/2,0,0))]
def residual(m,pose):
    return [float(np.linalg.norm(m[:3,3]-pose[:3])*1000),float(np.degrees((Rot.from_matrix(m[:3,:3])*Rot.from_rotvec(pose[3:]).inv()).magnitude()))]
def check(q,pose):
    return dict(nominal=residual(dh(nominal,q)[1]@offset,pose),calibrated=residual(frames(q)[-1],pose))
def ik(xyz,angle,q):
    target=rot(pi,0,angle)
    def error(v):
        tcp=frames(v)[-1]
        return np.r_[tcp[:3,3]-xyz,.24*Rot.from_matrix(tcp[:3,:3]@target.T).as_rotvec()]
    s=least_squares(error,q,bounds=(-np.pi*2,np.pi*2),gtol=1e-10,max_nfev=120)
    if np.linalg.norm(s.fun)>1e-6:raise ValueError('IK unreachable')
    return s.x
if __name__=='__main__':
    print(check(q0,state['pose']))
    for x in chain+[flange]:print(x[:3,3].round(5),Rot.from_matrix(x[:3,:3]).as_euler('xyz').round(4))
    for yaw in [0,pi/2,-pi/2,pi]:
        try:
            q=ik([.47,-.18,.20],yaw,q0)
            print('yaw',yaw,np.degrees(q).round(1),np.degrees(ik([.47,-.18,.04],yaw,q)).round(1))
        except ValueError:print('no',yaw)

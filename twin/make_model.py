"""Generate a portable MJCF assembly. All masses except UR links are estimates."""
from kin import *
import trimesh
D=json.loads((ROOT/'model/dice.json').read_text())['median']
R=D['radius_m'];H=D['cup_height_R']*R;wall=.0012;edge=.38*R
def inner(z):
    h=min(z,H-edge)
    return R*D['wall_radius_R']-D['taper']*h-R*D['lip_R']/(1+(h/(.115*R))**2)
# Axial section (radius, height). Shared by the renderer and contact hulls.
profile=[(inner(z),z,inner(z)+wall,z) for z in (0,.006,.026,H-edge)]
for a in np.linspace(0,pi/2,7)[1:]:
    profile.append((inner(H-edge)-edge+edge*np.cos(a),H-edge+edge*np.sin(a),
                    inner(H-edge)-edge+(edge+wall)*np.cos(a),H-edge+(edge+wall)*np.sin(a)))
def shell_mass_properties():
    # Surface density is constant across the wall and cap. Integrate the thin
    # shell using ring strips between neighboring mid-surface vertices.
    r,h,area=[],[],[]
    pts=[((x+xx)/2,(y+yy)/2) for x,y,xx,yy in profile]+[(0,H+wall/2)]
    for (a,b),(c,d) in zip(pts,pts[1:]):
        f=(np.arange(128)+.5)/128
        x=a+(c-a)*f
        r.extend(x);h.extend(b+(d-b)*f)
        area.extend(2*pi*x*np.hypot(c-a,d-b)/128)
    area=np.array(area);r=np.array(r);h=np.array(h)
    dm=.036*area/area.sum()
    com=float(dm@h/dm.sum())
    ixy=float(dm@((h-com)**2+.5*r**2));izz=float(dm@r**2)
    return com,[ixy,ixy,izz]
def rounded_die(side):
    # Sample spherical octants of the V6 fillet and take a convex hull.
    radius=side*D["corner_fraction"]
    f=np.linspace(0,1,7)
    a=[]
    for k in range(3):
        for i in f:
            for j in f:
                normal=np.roll([1.,i,j],k);normal=normal/np.linalg.norm(normal)
                for signs in np.ndindex((2,2,2)):
                    a.append((side/2-radius+normal*radius)*(np.array(signs)*2-1))
    return np.unique(np.round(a,10),axis=0).flatten()
def prepare_cad():
    for name,pattern in [('plus','*left*STL'),('minus','*right*STL'),('coverMinus','*套-1.STL'),('coverPlus','*套-2.STL'),('bracket','*hub*STL')]:
        path=ROOT/'assets'/(name+'.stl')
        if path.exists():continue
        mesh=trimesh.load(next((ROOT/'assets').glob(pattern)))
        mesh.vertices=(mesh.vertices-[83.3572,35.2237,1013.5098])*[.001,-.001,-.001]
        mesh.export(path)
def generate():
    prepare_cad()
    assets=[];b=[];u=[]
    for name in links+['plus','minus','coverPlus','coverMinus']:
        assets.append(f'<mesh name="{name}" file="{name}.stl"/>')
    b.append('<geom name="bench" type="box" pos=".29 0 -.035" size=".645 .475 .035" rgba=".24 .29 .33 1"/>')
    b.append(f'<geom name="base" type="mesh" mesh="base" {attr(visual[0])}/>')
    masses=[3.7,8.393,2.33,1.219,1.219,.1879]
    inertias=[[.014972,.014972,.010406],[.015107,.13389,.13389],[.004095,.031217,.031217],[.002014,.002014,.002194],[.001831,.001831,.002194],[.0000806,.0000806,.0001321]]
    com=[[0,-.00193,-.02561],[-.2125,0,.11336],[-.24225,0,.0265],[0,-.01634,-.0018],[0,.01634,-.0018],[0,0,-.001159]]
    for i,(name,M,v) in enumerate(zip(links[1:],chain,visual[1:])):
        b.append(f'<body name="{name}" {attr(M)} gravcomp="1"><joint name="j{i+1}" type="hinge" axis="0 0 1" range="-6.283185307 6.283185307" armature="{[.32,.4,.3,.08,.08,.08][i]}"/>')
        b.append(f'<inertial pos="{fmt(com[i])}" mass="{masses[i]}" diaginertia="{fmt(inertias[i])}"/><geom name="{name}" type="mesh" mesh="{name}" {attr(v)}/>')
        u.append(f'<position name="q{i+1}" joint="j{i+1}" kp="{[8500,10000,8000,2000,1800,1600][i]}" kv="{[250,350,185,42,36,30][i]}" forcerange="{-150 if i<3 else -28} {150 if i<3 else 28}"/>')
    b.append(f'<body name="tool" {attr(flange)} gravcomp="1"><inertial pos="0 0 .088" mass=".75" diaginertia=".0024 .003 .002"/>')
    b.append('<geom name="adapter" type="cylinder" size=".038 .018" pos="0 0 .018"/><geom name="palm" type="box" size=".081 .029 .054" pos="0 0 .09" rgba=".12 .16 .22 1"/>')
    b.append(f'<site name="tcp" {attr(offset)} size=".002"/>')
    for name,cover,sign in [('plus','coverPlus',1),('minus','coverMinus',-1)]:
        b.append(f'<body name="{name}" {attr(offset)} gravcomp="1"><joint name="{name}" type="slide" axis="{sign} 0 0" range="-.015 .021" damping="1"/><inertial pos="{sign*.060} 0 -.023" mass=".095" diaginertia=".000064 .000065 .000030"/>')
        b.append(f'<geom name="{name}" type="mesh" mesh="{name}" rgba=".16 .2 .26 1" condim="4" friction=".67 .001 .0001" priority="2"/><geom name="{cover}" type="mesh" mesh="{cover}" rgba=".35 .38 .42 1"/></body>')
        u.append(f'<position name="drive_{name}" joint="{name}" kp="1200" kv="15" forcerange="-14 14"/>')
    b.extend(['</body>']*7)
    b.append('<body name="tray" pos=".608 -.18 0"><geom name="tray_floor" type="cylinder" size=".053 .003" pos="0 0 .003" rgba=".03 .14 .52 1"/>')
    for i in range(40):
        a=2*pi*i/40
        b.append(f'<geom name="rim{i}" type="box" size=".002 .00405 .009" {attr(T([.051*np.cos(a),.051*np.sin(a),.015],rot(0,0,a)))} rgba=".03 .14 .52 1"/>')
    b.append('</body>')
    side=D['die_side_R']*R
    comz,diag=shell_mass_properties()
    assets.append(f'<mesh name="die_rounded" vertex="{fmt(rounded_die(side))}"/>')
    b.append(f'<body name="die" pos=".608 -.18 {.006+side/2+.0001}"><freejoint/><geom name="die" type="mesh" mesh="die_rounded" mass=".0058" rgba=".95 .95 .9 1"/></body>')
    b.append(f'<body name="lid" pos=".475 -.18 .0001"><freejoint/><inertial mass=".036" pos="0 0 {comz}" diaginertia="{fmt(diag)}"/>')
    N=36
    for k,(lo,hi) in enumerate(zip(profile,profile[1:])):
        verts=[]
        for r,z in (lo[:2],lo[2:],hi[:2],hi[2:]):
            for a in [-pi/N,pi/N]:verts.extend([r*np.cos(a),r*np.sin(a),z])
        assets.append(f'<mesh name="shell{k}" vertex="{fmt(verts)}" inertia="convex"/>')
        for j in range(N):
            b.append(f'<geom name="shell{k}_{j}" type="mesh" mesh="shell{k}" quat="{fmt(quat(Z(2*pi*j/N)))}" rgba=".02 .14 .65 1"/>')
    b.append(f'<geom name="lid_top" type="cylinder" size="{profile[-1][0]} {wall/2}" pos="0 0 {H+wall/2}" rgba=".02 .14 .65 1"/></body>')
    xml=f'''<mujoco model="UR5_CB3_dice_lab">
<compiler angle="radian" meshdir="../assets" autolimits="true"/>
<option timestep="0.001" integrator="implicitfast" cone="elliptic" impratio="15" iterations="55" tolerance="1e-9" gravity="0 0 -9.81"/>
<default><geom friction="{D['table_static_mu']} .0008 .0001" solref=".004 1" solimp=".92 .99 .0008" rgba=".63 .73 .8 1"/></default>
<asset>{chr(10).join(assets)}</asset>
<worldbody><light pos="0 -.4 1.5" dir=".1 .2 -1"/>{chr(10).join(b)}</worldbody>
<contact><exclude body1="world" body2="shoulder"/></contact>
<actuator>{chr(10).join(u)}</actuator>
<keyframe><key name="observed_arm" qpos="{fmt(q0)} .017 .017 .608 -.18 {.006+side/2+.0001} 1 0 0 0 .475 -.18 .0001 1 0 0 0" ctrl="{fmt(q0)} .017 .017"/></keyframe>
</mujoco>'''
    (ROOT/'model/scene.xml').write_text(xml)
    info=dict(links=links,chain=[m.tolist() for m in chain],visual=[m.tolist() for m in visual],flange=flange.tolist(),offset=offset.tolist(),profile=profile,die=side,params=D,shellCOM=comz,shellInertia=diag,metrics=check(q0,state['pose']),start=q0.tolist(),time=state['received_at'])
    (ROOT/'model/info.json').write_text(json.dumps(info))
if __name__=='__main__':
    generate()
    import mujoco as mj
    m=mj.MjModel.from_xml_path(str(ROOT/'model/scene.xml'));d=mj.MjData(m);mj.mj_resetDataKeyframe(m,d,0);mj.mj_forward(m,d)
    print(m.ngeom,m.nq,d.site('tcp').xpos,'contacts',[(m.geom(c.geom1).name,m.geom(c.geom2).name) for c in d.contact][:8])

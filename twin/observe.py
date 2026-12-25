import numpy as np,cv2 as cv,json
from pathlib import Path
from scipy.optimize import least_squares
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation
def dots(image):
    g=cv.cvtColor(image,cv.COLOR_BGR2GRAY)
    bg=cv.morphologyEx(g,cv.MORPH_CLOSE,cv.getStructuringElement(cv.MORPH_ELLIPSE,(13,13)))
    a=((bg.astype(float)-g)/(bg.astype(float)+4)>.34).astype('uint8')
    n,lab,stats,centers=cv.connectedComponentsWithStats(a)
    return np.array([(x,y) for (l,t,w,h,m),(x,y) in zip(stats.tolist(),centers.tolist())
                     if 3<=w<=25 and 2<=h<=16 and .85*h<w<3.8*h and .33<m/w/h<.98 and 322<y<452 and 405<x<802
                     and not (x<593 and y>396 and x>450)
                     and not (509<x<610 and y<405)
                     and not (630<x<645 and 336<y<360)
                     and not (x>763 and y>433)
                     and g[int(round(y)),int(round(x))]<85])
def grid(image):
    xy=dots(image)
    if len(xy)<32:raise ValueError('Missing grid')
    tree=cKDTree(xy)
    seeds=np.array([[0,0,643,390],[1,0,666,401],[0,-1,622,398],[-1,0,622,381],[1,1,686,393],[2,0,692,412],[0,2,681,376],[0,-2,601,406],[2,2,730,394],[1,-1,645,409],[2,-2,647,431],[3,0,720,423],[-1,1,641,374],[2,1,712,403],[-1,-1,600,389],[0,3,698,370],[0,4,714,363]],float)
    d,k=tree.query(seeds[:,2:])
    keep=d<4
    if keep.sum()<6:raise ValueError('Viewpoint has changed')
    H=cv.findHomography(seeds[keep,:2],xy[k[keep]],0)[0]
    def warp(a,H):return cv.perspectiveTransform(np.ascontiguousarray(a[:,None,:],dtype=np.float64),H)[:,0,:]
    obj=seeds[keep,:2]
    pts=xy[k[keep]]
    # Use the same lens assumptions across all fits. Pixel axes are square.
    def project(points,p):
        f,k=p[6:]
        cam=points@Rotation.from_rotvec(p[:3]).as_matrix().T+p[3:6]
        rays=cam[:,:2]/cam[:,2:3]
        return f*rays*(1+k*(rays**2).sum(axis=1,keepdims=True))+[480,270]
    def xy3(a):
        return np.column_stack((a,np.zeros(len(a))))
    init=np.r_[1.625,.94,-.74,5.45,4.,16.4,490.,-.04]
    def solve(ob,pts,v,priors):
        return least_squares(lambda p:np.r_[(project(xy3(ob),p)-pts).ravel(),(p[6]-490.)*priors/60.,(p[7]+.04)*priors/.1],v,loss='soft_l1',f_scale=.45).x
    p=solve(obj,pts,init,1.)
    pool=np.mgrid[-24:16,-27:17].reshape(2,-1).T
    held=(pool[:,0]*3+pool[:,1]*7+3)%11<2
    for seed in obj:held[np.all(pool==seed,axis=1)]=False
    for radius in [4,5,6,7,8,10,11,13,15,17,18,21,24,28,28]:
        proj=project(xy3(pool),p)
        delta,idx=tree.query(proj)
        cam=xy3(pool)@Rotation.from_rotvec(p[:3]).as_matrix().T+p[3:6]
        keep=(cam[:,2]>8)&(np.linalg.norm(cam[:,:2],axis=1)<cam[:,2]*1.1)&(delta<3.0)&(np.abs(pool).max(1)<radius)&(np.linalg.norm(pool,axis=1)<radius+1)&(proj[:,1]<500)&(proj[:,1]>320)&(proj[:,0]>410)&(proj[:,0]<805)
        train=keep&~held
        p=solve(pool[train],xy[idx[train]],p,.4)
    points=xy[idx[keep]]
    assert len(set(map(tuple,points)))==len(points)
    delta=np.linalg.norm(project(xy3(pool[keep]),p)-points,axis=1)
    return p,pool[keep],points,delta,held[keep],project
def features(image):
    hsv=cv.cvtColor(image,cv.COLOR_BGR2HSV)
    mask=cv.inRange(hsv,(96,116,34),(138,255,255))
    clear=cv.morphologyEx(mask,cv.MORPH_OPEN,cv.getStructuringElement(cv.MORPH_ELLIPSE,(5,5)))
    def points(x0,x1,y0,y1):
        y,x=np.nonzero(clear[y0:y1,x0:x1])
        return np.c_[x+x0,y+y0]
    lid=points(507,612,309,397)
    tray=points(450,591,398,470)
    tray=tray[~((tray[:,0]>534)&(tray[:,1]<410))]
    return lid,tray
def outlines(image,p,proj):
    from make_model import profile
    lo,to=features(image)
    theta=np.linspace(0,2*np.pi,96,endpoint=False)
    disk=np.c_[np.cos(theta),np.sin(theta)]
    cloud=np.concatenate([np.c_[disk*r*1000,np.full(len(disk),z*1000)] for _,_,r,z in profile])
    def theoretical(a,part):
        x,y,pitch=a[:3];scale=a[3] if len(a)>3 else 1
        if part==0:
            v=cloud.copy();v[:,2]*=scale
        else:
            v=np.r_[np.c_[disk*53,np.zeros(len(disk))],np.c_[disk*53,np.full(len(disk),scale)]]
        return proj(v/pitch+[x,y,0],p)
    def fit(part):
        obj=[lo,to][part]
        angles=np.linspace(-np.pi-.06,.06,39) if part==0 else np.linspace(0,2*np.pi,60,endpoint=False)
        if part==1:angles=angles[(angles<4.82)|(angles>6.16)]
        angles=np.c_[np.cos(angles),np.sin(angles)]
        edge=np.percentile(obj@angles.T,99.8,axis=0)
        def loss(a):
            v=theoretical(a,part)
            d=(v@angles.T).max(axis=0)-edge
            if part==0:return np.r_[d,(a[3]-1)*30,(v[:,1].max()-412)*.75]
            return np.r_[d,(a[3]-18)*.4]
        init=[-1.45,-2.65,29.,1.] if part==0 else [-.1,-5.15,27.,18.]
        res=least_squares(loss,init,loss='soft_l1',bounds=([-8,-12,15,.75 if part==0 else 6],[10,8,42,1.25 if part==0 else 28]),max_nfev=60)
        return res.x, np.mean(np.abs(res.fun)), theoretical(res.x,part)
    return fit(0),fit(1)
def measure(image,plane=None):
    if image is None or image.shape[:2]!=(540,960) or image.std()<8:
        raise ValueError('Preview missing or blank')
    p,ij,xy,err,held,proj=grid(image) if plane is None else plane
    if len(xy)<55 or held.sum()<8:raise ValueError('Insufficient board coverage')
    (l,le,lp),(t,te,tp)=outlines(image,p,proj)
    def hull(a):
        return cv.convexHull(a.astype(np.float32))[:,0,:].round(2).tolist()
    if max(le,te)>3:raise ValueError('Contours changed, do not reuse initial placement')
    c=proj(np.array([[*l[:2],0],[*t[:2],0]]),p)
    R=Rotation.from_rotvec(p[:3]).as_matrix()
    return dict(count=len(err),held=int(held.sum()),heldMedian=float(np.median(err[held])),
       held95=float(np.percentile(err[held],95)),inlierP95=float(np.percentile(err[~held],95)),
       lidPitch=float(l[2]),trayPitch=float(t[2]),spacing=np.linalg.norm(l[:2]-t[:2]),center=c.round(2).tolist(),
       fit=np.round(p,8).tolist(),board=xy.round(2).tolist(),test=held.tolist(),lid=hull(lp),tray=hull(tp),
       cameraCenter=(-p[3:6]@R).tolist(),cameraToBoard=R.tolist(),lidResidual=le,trayResidual=te)
if __name__=='__main__':
    root=Path(__file__).resolve().parent
    timing=json.loads((root/'observation/visible.json').read_text())
    images=[cv.imread(str(root/f'observation/visible{i}.png')) for i in range(len(timing))]
    independent=[measure(im) for im in images]
    plane=grid(np.median(images,axis=0).astype(np.uint8))
    records=[measure(im,plane) for im in images]
    fs=['heldMedian','held95','lidPitch','trayPitch','spacing','count','held','lidResidual','trayResidual']
    stats={k:float(np.median([r[k] for r in records])) for k in fs}
    stats['span']=[float(fn([r['spacing'] for r in records])) for fn in (min,max)]
    stats['independent']=[float(fn([r['spacing'] for r in independent])) for fn in (min,max)]
    stats['variationPx']=np.ptp([r['center'] for r in records],axis=0).round(2).tolist()
    if np.max(stats['variationPx'])>3 or np.ptp([r['center'] for r in independent],axis=0).max()>8:raise ValueError('Scene moved')
    packet=dict(timing=timing,stats=stats,frame=records[-1],acceptedForRobot=False,roi=[380,304,450,207])
    print(stats)
    (root/'output/board.json').write_text(json.dumps(packet,ensure_ascii=False))


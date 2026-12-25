from rehearsal import *
import concurrent.futures
def case(row):
    name,kwargs=row
    r=run_episode(save=True,**kwargs)
    (ROOT/'output'/('cycle_'+name+'.json')).write_text(json.dumps(r,ensure_ascii=False,separators=(',',':')))
    print(name,r['summary'],flush=True)
    return dict(name=name,parameters=kwargs,**r['summary'])
if __name__=='__main__':
    options=[
        ('flat',dict(guide=False,comp=True)),
        ('seat',dict(guide=True,comp=True)),
        ('fine',dict(guide=True,comp=True,dt=.0005)),
        ('shift',dict(guide=True,comp=True,offset_mm=4)),
        ('weak',dict(guide=True,comp=True,mu=.08)),
        ('nominal',dict(guide=False,comp=False)),
        ('side',dict(guide=True,comp=True,axis=1)),
        ('edge',dict(guide=False,comp=True,amp=6,hz=3.4)),
        ('seat2',dict(guide=True,comp=True,spacing=114)),
        ('bare2',dict(guide=False,comp=True,spacing=114))]
    with concurrent.futures.ProcessPoolExecutor(2) as e:
        out=list(e.map(case,options))
    (ROOT/'output'/'cycles.json').write_text(json.dumps(out,indent=2,ensure_ascii=False))

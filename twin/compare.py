from rehearsal import *
import concurrent.futures
def study(case):
    i,(guide,amp,hz,axis,comp)=case
    a=run_episode(guide=guide,amp=amp,hz=hz,axis=axis,comp=comp,save=True)
    print(i,guide,amp,hz,axis,comp,a['summary'],flush=True)
    (ROOT/'output'/f'test{i}.json').write_text(json.dumps(a,separators=(',',':'),ensure_ascii=False))
if __name__=='__main__':
    params=[(True,9,3.6,0,True),(True,9,3.6,1,True),(False,9,3.6,1,True),(True,12,3.0,1,True),(True,15,2.2,1,False),(True,6,3,1,True)]
    with concurrent.futures.ProcessPoolExecutor(2) as ex:list(ex.map(study,enumerate(params)))

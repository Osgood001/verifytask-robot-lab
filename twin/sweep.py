"""Paired deterministic perturbations, no implied sample distribution."""
from simulate import *
def sweep():
    report=[]
    for close in [86,73]:
        for friction,dx,dy,weight in [(.67,0,0,36),(.2,0,0,36),(.35,0,0,65),(.2,8,4,65),(.35,-8,6,65),(.35,8,-6,65),(.67,0,18,36),(.67,0,-18,36),(.08,0,0,36)]:
            case=dict(close=close,friction=friction,dx=dx,dy=dy,mass=weight)
            a=trial(case,save=False)
            print(case,a['summary']['success'],a['summary']['height'],flush=True)
            report.append(dict(config=a['config'],**a['summary']))
    (ROOT/'output/perturbations.json').write_text(json.dumps(report,indent=2))
if __name__=='__main__':sweep()

from simulate import *
def verify():
    rng=np.random.default_rng(52)
    err=[]
    for q in rng.uniform(-2*pi,2*pi,(100,6)):
        err.append(np.max(np.abs(dh(actual,q)[1]@offset-frames(q)[-1])))
    assert max(err)<1e-10
    runs=[]
    for name,params,step in [
        ("基准",{},.001),("半步长",{},.0005),("偏移 4 mm",{'dy':4},.001),("偏移 12 mm",{'dy':12},.001),
        ("低摩擦",{'friction':.08},.001),("低预紧",{'close':94},.001),("质量 65 g",{'mass':65},.001),
        ("横移 18 mm",{'dx':18},.001),("高位夹取",{'height':56},.001),("降低预紧",{'close':86},.001)]:
        a=trial(params,step,not runs)
        if not runs:(ROOT/'output/default.json').write_text(json.dumps(a,separators=(',',':')))
        print(name,a['summary'],flush=True)
        runs.append(dict(name=name,config=a['config'],**a['summary']))
        (ROOT/'output/validation.json').write_text(json.dumps(dict(dhMax=max(err),runs=runs),ensure_ascii=False))
if __name__=='__main__':verify()

"""Compare generated traffic with the intended switching conditions (offline only)."""
from collections import defaultdict
from pathlib import Path
from statistics import fmean,pstdev
import sys
from .run import SWITCH, ROUTES, data, regime, BLOCK, write_csv

def inspect(out,src):
    rows=[]
    for s in SWITCH:
        for r in ROUTES:
            raw,tasks=data(src,'switch',s,0.,r)
            duration=int(raw.split(' ',1)[0])*50-1000
            spans=defaultdict(int)
            for i in range(0,duration,BLOCK):spans[regime(i,s,r)]+=min(BLOCK,duration-i)
            assert len(spans)==4
            samples=defaultdict(list)
            for task,line in zip(tasks,raw.splitlines()[-len(tasks):],strict=True):
                t,slo,nominal,work=map(float,line.split())
                assert task.generated_ms==t and task.slo_ms==slo and task.work_ms==nominal
                samples[regime(t,s,r)].append((nominal,work/nominal))
            for (load,cv),obs in samples.items():
                nominal,ratio=zip(*obs)
                dt=spans[load,cv]
                rows.append(dict(seed=s,route=r,load=load,cv=cv,ms=dt,n=len(obs),
                                 measured_load=sum(nominal)/(4*dt),measured_cv=pstdev(ratio)/fmean(ratio)))
    write_csv(out/'switch_inputs.csv',rows)
    for key in sorted(spans):
        sub=[t for t in rows if (t['load'],t['cv'])==key]
        assert len(sub)==len(SWITCH)*len(ROUTES)
        print(key,'observed',*[round(fmean(t[k] for t in sub),4) for k in ('measured_load','measured_cv')])
if __name__=='__main__':inspect(*map(Path,sys.argv[1:3]))

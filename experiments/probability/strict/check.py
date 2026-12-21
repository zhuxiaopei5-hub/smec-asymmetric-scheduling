"""Verify the extra control independently using downlink feedback events."""
from ..run import data, name
from .run import ARMS, SEEDS
from statistics import median
from collections import deque
from pathlib import Path
from math import inf
import gzip, sys

def audit(root,source,arm,seed):
    params='main',seed,1.10,1
    _,jobs,wire=data(source,*params)
    with gzip.open(root/'tasks'/name(*params,arm),'rt') as f:
        lines=f.read().splitlines()[1:]
    events=[]
    for idx,(j,line) in enumerate(zip(jobs,lines,strict=True)):
        result,*rest=line.split()
        d,c,edge,start,ready,left,free,comp,p1,p2=map(float,rest)
        if free:
            t=start if c else j.generated_ms+d
            events.append((round(t,6),1,idx,(c,left,free,comp,p1,p2)))
        if result in ('ok','late','dl_fail'):
            t=j.generated_ms+d
            events.append((round(t,6),0,idx,(wire+t-ready)/j.response_scale))
    down=deque(maxlen=10)
    n=0
    for t,k,i,val in sorted(events):
        if k==0:
            down.append(val)
            continue
        j=jobs[i]
        c,left,free,comp,p1,p2=val
        factor=1.12 if arm=='margin' and p1>=0 else 1.
        estimate=factor*j.work_ms/(1.6 if free>=2 else 1.)+(median(down) if down else 15)*j.response_scale
        drop=estimate>left
        if arm=='strict' and p1>=0:drop=(p2 if free>=2 else p1)<.70
        assert (c==0)==(left<=0 or (bool(comp) and drop)),(t,i,c,free,comp,left,estimate)
        n+=1
    return n
if __name__=='__main__':
    root,source=map(Path,sys.argv[1:3])
    for arm in ARMS:
        print(arm,sum(audit(root,source,arm,s) for s in SEEDS))

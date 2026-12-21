"""Offline CV tracking by time since the most recent variation change."""
from .run import data,SWITCH,ROUTES,BLOCK,name,regime,write_csv,WIRE
from .check import log
from collections import defaultdict
from statistics import mean
from pathlib import Path
import sys
def analyze(out,src):
    rows=[]
    for s in SWITCH:
        for r in ROUTES:
            key=('switch',s,0.,r)
            _,jobs=data(src,*key)
            groups=defaultdict(list)
            for j,line in zip(jobs,log(out,key+('adaptive',))[1:],strict=True):
                end,*fields=line.split()
                d,c,edge,start,ready,left,free,comp,cv,alpha,B,dl,high=map(float,fields)
                if cv<0:continue
                # Compare dispatch-time estimates to the currently active source regime.
                t=start if c else j.generated_ms+d
                now=int(t//BLOCK)
                if now<=0:continue
                target=regime(t,s,r)[1]
                if target==regime((now-1)*BLOCK,s,r)[1]:continue
                offset=t-now*BLOCK
                if offset<1000:groups[target,'first'].append(cv)
                if offset>=3000:groups[target,'last'].append(cv)
            for (target,period),values in groups.items():
                rows.append(dict(seed=s,route=r,target=target,period=period,n=len(values),estimated=mean(values)))
    write_csv(out/'lag.csv',rows)
    for target in (.1,.6):
        for period in ('first','last'):
            group=[v['estimated'] for v in rows if v['target']==target and v['period']==period]
            assert len(group)==len(SWITCH)*len(ROUTES)
            print(target,period,mean(group))
if __name__=='__main__':analyze(*map(Path,sys.argv[1:3]))

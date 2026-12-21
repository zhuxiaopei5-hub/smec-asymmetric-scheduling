"""Split expiry before downlink service by first stage with exhausted time."""
from .run import *
import sys
def split(src,out):
    records=[]
    for s,r,l in product(SEEDS,ROUTES,LOADS):
        _,jobs=inputs(src,r,l,s)
        for p in POLICIES:
            key=f'R{r}_load{l}_seed{s}_{p}'
            c=Counter()
            with gzip.open(out/'tasks'/(key+'.txt.gz'),'rt') as f:
                next(f)
                for t,line in zip(jobs,f,strict=True):
                    state,_,_,_,_,ready=line.split()
                    if state!='dl_expire':continue
                    rem=t.deadline_ms-float(ready)
                    c['by_cpu_end' if rem<=-8 else 'by_fixed_delay' if rem<=0 else 'in_radio_queue']+=1
            records.append(dict(seed=s,route=r,load=l,policy=p,n=len(jobs),total=sum(c.values()),
                                **{k:c[k] for k in ['by_cpu_end','by_fixed_delay','in_radio_queue']}))
    write_csv(out/'expiry.csv',records)
    for p in POLICIES:
        b=[row for row in records if row['policy']==p]
        print(p,[(k,sum(x[k] for x in b),mean(100*x[k]/x['n'] for x in b)) for k in ['total','by_cpu_end','by_fixed_delay','in_radio_queue']])
if __name__=='__main__':split(*map(Path,sys.argv[1:3]))

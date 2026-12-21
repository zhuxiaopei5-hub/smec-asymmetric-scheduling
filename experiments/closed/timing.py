"""Descriptive timing comparison on request IDs that started CPU under both policies."""
from pathlib import Path
from itertools import product
import gzip,sys
from .run import SEEDS,ROUTES,LOADS,write_csv
def read(root,key,policy):
    with gzip.open(root/'tasks'/(key+'_'+policy+'.txt.gz'),'rt') as f:
        next(f)
        return [s.split() for s in f]
def main(root):
    rows=[]
    for seed,r,l in product(SEEDS,ROUTES,LOADS):
        key=f'R{r}_load{l}_seed{seed}'
        x=read(root,key,'cross')
        y=read(root,key,'radio')
        assert len(x)==len(y)
        both=early=absorbed=ahead=slower=0
        for a,b in zip(x,y):
            if float(a[4])<0 or float(b[4])<0:continue
            both+=1
            advance=float(b[3])-float(a[3])
            if advance>=1:
                early+=1
                absorbed+=int(float(b[4])-float(a[4])<1)
                ahead+=int(a[0]=='ok' and b[0]!='ok')
                slower+=int(b[0]=='ok' and a[0]!='ok')
        rows.append(dict(seed=seed,route=r,load=l,both_cpu=both,arrive_earlier_1ms=early,
                         cpu_advance_under_1ms=absorbed,only_cross_ok_in_early=ahead,only_radio_ok_in_early=slower))
    write_csv(root/'timing.csv',rows)
    for l in [None,*LOADS]:
        part=[z for z in rows if not l or z['load']==l]
        print(l,{k:sum(row[k] for row in part) for k in rows[0] if k not in ('seed','route','load')})
if __name__=='__main__':main(Path(sys.argv[1]))

"""Secondary contrasts for edge choices and route-specific fixed-rate selection."""
from pathlib import Path
from itertools import product
from statistics import mean
import sys
import numpy as np
from .run import ROUTES, SEEDS, SPEEDS, MODES,write_csv
from .stats import read,LOADS

def main():
    out=Path(sys.argv[1])
    interim='--primary' in sys.argv
    speeds=[1.] if interim else SPEEDS
    rows=read(out/('x1.csv' if interim else 'runs.csv'))
    db={(float(r['speed']),r['arm'],int(r['route']),float(r['load']),int(r['seed']),int(r['mcs'])):float(r['slo_pct']) for r in rows}
    idx=np.random.default_rng(821).integers(0,len(SEEDS),(10000,len(SEEDS)))
    records=[]
    def record(v,comparison,d):
        lo,hi=np.percentile(d[idx].mean(axis=1),[2.5,97.5])
        records.append(dict(speed=v,comparison=comparison,pp=d.mean(),lower=lo,upper=hi,wins=(d>0).sum()))
    for v in speeds:
        def vals(a,m,r):
            return np.array([mean(db[v,a,r,l,s,m] for l in LOADS) for s in SEEDS])
        def macro(a,m):
            return np.mean([vals(a,m,r) for r in ROUTES],axis=0)
        # Ex-post static reference for each route, maximizing route-average SLO across all seeds.
        oracle=np.array([[vals('E',m,r) for m in (2,7)] for r in ROUTES])
        e=macro('E',0)
        gap=e.mean()-oracle.mean(axis=2).max(axis=1).mean()
        boot=e[idx].mean(axis=1)-oracle[:,:,idx].mean(axis=3).max(axis=1).mean(axis=0)
        lo,hi=np.percentile(boot,[2.5,97.5])
        records.append(dict(speed=v,comparison='dynamic E minus best fixed per route E',pp=gap,lower=lo,upper=hi,wins=''))
        for k in ('A','B'):
            record(v,'dynamic E minus dynamic '+k,e-macro(k,0))
        record(v,'dynamic E minus fixed2 A',e-macro('A',2))
        record(v,'dynamic B minus fixed2 A',macro('B',0)-macro('A',2))
        record(v,'interaction E-A x dynamic-fixed2',e-macro('A',0)-macro('E',2)+macro('A',2))
    write_csv(out/('contrasts_primary.csv' if interim else 'contrasts.csv'),records)
    for r in records:print(r['speed'],r['comparison'],*(round(r[k],5) for k in ['pp','lower','upper']))
if __name__=='__main__':main()

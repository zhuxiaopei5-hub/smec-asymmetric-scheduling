"""Slot-aligned link comparisons, excluding 1 s drain. Each direction assessed separately."""
from pathlib import Path
import sys
from itertools import product
from statistics import mean
from .run import filehash,ROUTES,MODES,SEEDS,SPEEDS,directory,write_csv

def main(radio,out):
    rows=[]
    for v,r,s in product(SPEEDS,ROUTES,SEEDS):
        runs={m:[list(map(float,ln.split())) for ln in (radio/directory(r,v,m)/f'{s}.txt').read_text().splitlines()[:-20]] for m in MODES}
        assert len({len(lines) for lines in runs.values()})==1
        for m,j in product((2,7),(0,1)):
            pairs=[(a[j],b[j]) for a,b in zip(runs[0],runs[m])]
            both=[x-y for x,y in pairs if x>0 and y>0]
            rows.append(dict(speed=v,route=r,seed=s,fixed=m,direction=['DL','UL'][j],n=len(pairs),
                             both_ok=len(both),dynamic_only=sum(x>0 and y<0 for x,y in pairs),
                             fixed_only=sum(x<0 and y>0 for x,y in pairs),
                             both_failed=sum(x<0 and y<0 for x,y in pairs),delay_delta_ms=mean(both)))
    write_csv(out/'slot_comparisons.csv',rows)
    for m,j in product((2,7),('UL','DL')):
        subset=[x for x in rows if x['speed']==1 and x['direction']==j and x['fixed']==m]
        print(m,j,*(sum(x[k] for x in subset) for k in ['n','both_ok','dynamic_only','fixed_only','both_failed']),mean(x['delay_delta_ms'] for x in subset))
if __name__=='__main__':main(*map(Path,sys.argv[1:3]))

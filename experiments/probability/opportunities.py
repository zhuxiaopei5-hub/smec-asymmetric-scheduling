"""How often would the probability rule want, and be able, to use two cores?"""
from collections import Counter
from pathlib import Path
from .run import name,write_csv
import csv,sys,gzip
def analyze(root):
    with (root/'runs.csv').open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
    observations=[]
    for row in rows:
        if row['case']!='main' or row['arm']!='base':continue
        key=('main',int(row['seed']),float(row['load']),int(row['route']),'base')
        counts=Counter()
        with gzip.open(root/'tasks'/name(*key),'rt') as f:
            next(f)
            for line in f:
                end,_,c,_,_,_,left,free,comp,a,b=line.split()
                if float(a)<0 or end=='drop':continue
                can=int(free)>=2
                benefit=float(b)-float(a)>=.20-1e-10
                old=c=='2'
                assert not old or can
                counts['executed']+=1
                counts['high_gain']+=benefit
                counts['blocked']+=benefit and not can
                counts['eligible']+=benefit and can
                counts['old_only']+=old and not benefit
                counts['new_only']+=not old and benefit and can
                counts['both']+=old and benefit
        assert counts['blocked']+counts['eligible']==counts['high_gain']
        assert counts['eligible']==counts['both']+counts['new_only']
        observations.append(dict(seed=key[1],load=key[2],route=key[3],**counts))
    assert len(observations)==90
    write_csv(root/'opportunities.csv',observations)
    for load in ['all',.55,.85,1.1]:
        group=[r for r in observations if load=='all' or r['load']==load]
        print(load,{k:sum(r[k] for r in group) for k in group[0] if k not in ('seed','load','route')})
if __name__=='__main__':analyze(Path(sys.argv[1]))

"""Equal-cell comparisons with paired cluster bootstrap over entire seeds."""
from .compute_robust import ARMS, SEEDS, CVS, CAPS, LOADS, Network, PRIMARY
from .__main__ import write_csv
from pathlib import Path
from itertools import product
from hashlib import sha256
import numpy as np
import sys,json,csv

out=Path(sys.argv[1])
for path,value in json.loads((out/'manifest.json').read_text())['source_sha256'].items():
    assert sha256(Path(path).read_bytes()).hexdigest()==value,path
runs=list(csv.DictReader((out/'runs.csv').open(encoding='utf-8-sig')))
db={}
for r in runs:
    key=(float(r['cv']),r['capacity'],r['scenario'],float(r['load']),int(r['seed']),r['policy'])
    assert key not in db
    db[key]=r
    assert int(r['arrived'])==sum(int(r[k]) for k in ('late','dropped','on_time'))
    assert 0<=int(r['locally_rescuable_drops'])<=int(r['dropped'])
cells=list(product(Network.SCENARIOS,LOADS))
assert len(db)==len(CVS)*len(CAPS)*len(cells)*len(SEEDS)*len(ARMS)
for (s,l),seed in product(cells,SEEDS):
    rows=[db[cv,cap,s,l,seed,a] for cv,cap,a in product(CVS,CAPS,ARMS)]
    for k in ('task_hash','probe_hash','arrived'):
        assert len({r[k] for r in rows})==1
    for cv in CVS:
        assert len({r['work_hash'] for r in rows if float(r['cv'])==cv})==1
    for cap in CAPS:
        assert len({r['capacity_hash'] for r in rows if r['capacity']==cap})==1
print(len(db),'runs checked',sum(int(r['cpp_calls']) for r in runs),'C++ calls')
fields=['on_time_rate','wasted_core_fraction','drop_rate','core_ms_per_request','short_on_time_rate',
        'long_on_time_rate','locally_rescuable_drop_rate','single_free_rate','work_ratio','realized_cv']
rng=np.random.default_rng(914)
idx=rng.integers(0,len(SEEDS),(10000,len(SEEDS)))
def summary(diffs):
    low,high=np.percentile(diffs[idx].mean(axis=1),[2.5,97.5])
    return dict(delta_pp=diffs.mean(),lower=low,upper=high,wins=(diffs>0).sum(),ties=(diffs==0).sum())
groups={'all':cells}
for s in Network.SCENARIOS:
    groups[s]=[c for c in cells if c[0]==s]
for l in LOADS:
    groups[f'load{l}']=[c for c in cells if c[1]==l]
for cell in cells: groups['%s/%s'%cell]=[cell]
summary_rows,paired,seeds,interactions=[],[],[],[]
effects={}
for cv,cap in product(CVS,CAPS):
    for group,subset in groups.items():
        label=dict(cv=cv,capacity=cap,group=group)
        scores={}
        for a in ARMS:
            batches=[[db[cv,cap,s,l,i,a] for s,l in subset] for i in SEEDS]
            val=np.array([[[float(r[f]) for f in fields] for r in b] for b in batches])
            val[:,:,:8]*=100
            val[:,:,3]/=100
            scores[a]=val[:,:,0].mean(axis=1)
            totals={k:sum(int(r[k]) for b in batches for r in b) for k in ('arrived','on_time','dropped','late')}
            summary_rows.append(dict(**label,arm=a,**dict(zip(fields,val.mean(axis=(0,1)))),**totals))
        for a,base in [('Available','History'),('PerCoreHistory','History'),('AlwaysTwo','History'),('Available','PerCoreHistory')]:
            diffs=scores[a]-scores[base]
            cmp=dict(**label,arm=a,baseline=base)
            paired.append(dict(**cmp,**summary(diffs)))
            if group=='all':
                for i,d in zip(SEEDS,diffs): seeds.append(dict(**cmp,seed=i,delta_pp=d))
                effects[cv,cap,a,base]=diffs
for cv in CVS:
    for a in ['Available','PerCoreHistory']:
        d=effects[cv,'dynamic',a,'History']-effects[cv,'fixed3',a,'History']
        interactions.append(dict(cv=cv,comparison='dynamic minus fixed3',arm=a,**summary(d)))
for name,rows in [('averages',summary_rows),('paired',paired),('seeds',seeds),('interactions',interactions)]:
    write_csv(out/(name+'.csv'),rows)
for row in summary_rows:
    if row['group']=='all' and (row['cv'],row['capacity'])==PRIMARY: print(row['arm'],*(round(row[k],4) for k in fields),row['on_time'],row['arrived'])
for row in paired:
    if (row['group']=='all' or ((row['cv'],row['capacity'])==PRIMARY and row['arm']=='Available')) and row['baseline']=='History':
        print(row['cv'],row['capacity'],row['group'],row['arm'],*(round(float(row[k]),4) for k in ('delta_pp','lower','upper','wins')))

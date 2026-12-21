"""Paired by seed, equal network and load weights. Generate primary and subgroup outputs."""
import numpy as np
import csv,sys,json
from pathlib import Path
from hashlib import sha256
from itertools import product
from .joint import ARMS,TEST,LOADS,CAPS,CVS,PRIMARY,Network
from .__main__ import write_csv

out=Path(sys.argv[1])
manifest=json.loads((out/'manifest.json').read_text())
for f,h in manifest['source_sha256'].items():
    assert sha256(Path(f).read_bytes()).hexdigest()==h
frozen=json.loads((out/'frozen.json').read_text())
assert frozen['dev_hash']==sha256((out/'development.csv').read_bytes()).hexdigest()
assert not set(manifest['development']).intersection(TEST)
rows=list(csv.DictReader((out/'runs.csv').open(encoding='utf-8-sig')))
data={}
for r in rows:
    k=(float(r['cv']),r['capacity'],r['scenario'],float(r['load']),int(r['seed']),r['policy'])
    assert k not in data and [int(r['b_low']),int(r['b_high'])]==frozen['frozen']
    data[k]=r
    assert int(r['arrived'])==sum(int(r[f]) for f in ('on_time','late','dropped'))
    r['late_rate']=int(r['late'])/int(r['arrived'])
assert len(data)==10800
cells=list(product(Network.SCENARIOS,LOADS))
for cv,cap,cell,seed in product(CVS,CAPS,cells,TEST):
    batch=[data[(cv,cap,*cell,seed,a)] for a in ARMS]
    for f in ('task_hash','arrived','work_hash','capacity_hash','probe_hash'):
        assert len({r[f] for r in batch})==1
    e=batch[4]
    assert int(e['gained_vs_B'])-int(e['lost_vs_B'])==int(e['on_time'])-int(batch[1]['on_time'])
groups={'all':cells}
for s in Network.SCENARIOS: groups[s]=[c for c in cells if c[0]==s]
for l in LOADS: groups[f'load{l}']=[c for c in cells if c[1]==l]
for s,l in cells: groups[f'{s}/{l}']=[(s,l)]
idx=np.random.default_rng(914).integers(0,len(TEST),(10000,len(TEST)))
def summary(d):
    lo,hi=np.percentile(d[idx].mean(axis=1),[2.5,97.5])
    return dict(delta_pp=d.mean(),lower=lo,upper=hi,wins=(d>0).sum(),ties=(d==0).sum())
means,paired,seeds=[],[],[]
fields=['on_time_rate','drop_rate','late_rate','wasted_core_fraction','locally_rescuable_drop_rate',
        'short_on_time_rate','long_on_time_rate','core_ms_per_request']
for cv,cap in product(CVS,CAPS):
    for group,subset in groups.items():
        labels=dict(cv=cv,capacity=cap,group=group)
        scores={}
        for a in ARMS:
            batch=[[data[cv,cap,s,l,i,a] for s,l in subset] for i in TEST]
            x=np.array([[[float(r[f]) for f in fields] for r in b] for b in batch])
            x[:,:,:-1]*=100
            scores[a]=x[:,:,0].mean(axis=1)
            totals={f:sum(int(r[f]) for b in batch for r in b) for f in ['arrived','on_time','dropped','late','alpha_low','alpha_mid','alpha_high']}
            if a=='E':
                for f in ('gained_vs_B','lost_vs_B'): totals[f]=sum(int(r[f]) for b in batch for r in b)
            means.append(dict(**labels,arm=a,**dict(zip(fields,x.mean(axis=(0,1)))),**totals))
        diffs={a+'-'+b:scores[a]-scores[b] for a,b in ['EA','EB','BA','CA','ED','DB','EC','DA']}
        diffs['interaction']=diffs['E-B']-diffs['C-A']
        for comparison,d in diffs.items():
            paired.append(dict(**labels,comparison=comparison,**summary(d)))
            if group=='all' or (cv,cap)==PRIMARY:
                seeds.extend(dict(**labels,comparison=comparison,seed=s,delta_pp=v) for s,v in zip(TEST,d))
for name,records in [('averages',means),('paired',paired),('seeds',seeds)]: write_csv(out/(name+'.csv'),records)
print('Checks passed',len(rows),sum(int(r['cpp_calls']) for r in rows),'C++ calls')
for r in means:
    if (r['cv'],r['capacity'])==PRIMARY and r['group'] in ['all','load0.55','load0.85','load1.1','congestion/0.55']:
        print(r['group'],r['arm'],*(round(r[k],4) for k in fields),r['on_time'],r['arrived'],r.get('gained_vs_B',''),r.get('lost_vs_B',''))
for r in paired:
    main=(r['cv'],r['capacity'])==PRIMARY
    if (r['group']=='all' and (main or r['comparison'] in ['E-A','E-B'])) or (main and r['comparison'] in ('E-B','E-A','B-A') and (r['group'].startswith('load') or r['group']=='congestion/0.55')):
        print(r['cv'],r['capacity'],r['group'],r['comparison'],*(round(float(r[f]),4) for f in ('delta_pp','lower','upper','wins')))

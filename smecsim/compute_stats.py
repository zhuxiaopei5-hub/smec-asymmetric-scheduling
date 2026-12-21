"""Paired seed-level summaries for the four compute estimators."""
import csv
from itertools import product
from pathlib import Path
from statistics import mean
import random
import sys

from .__main__ import write_csv
from .compute_study import ARMS, SEEDS, LOADS, Network
from .model import quantile

FIELDS = ('on_time_rate','wasted_core_fraction','drop_rate','locally_rescuable_drop_rate',
          'short_on_time_rate','long_on_time_rate','core_ms_per_request')


def analyze(out):
    with (out/'runs.csv').open(encoding='utf-8-sig') as f:
        data=list(csv.DictReader(f))
    by_key={}
    for r in data:
        k=(r['scenario'],float(r['load']),int(r['seed']),r['policy'])
        assert k not in by_key
        assert sum(int(r[i]) for i in ('on_time','late','dropped')) == int(r['arrived'])
        assert int(r['locally_rescuable_drops'])<=int(r['dropped'])
        r['core_ms_per_request']=float(r['core_ms'])/int(r['arrived'])
        by_key[k]=r
    all_cells=list(product(Network.SCENARIOS,LOADS))
    assert len(data)==len(all_cells)*len(SEEDS)*len(ARMS)
    for cell, seed in product(all_cells,SEEDS):
        samples=[by_key[*cell,seed,arm] for arm in ARMS]
        for field in ('arrived','task_hash','probe_hash'):
            assert len({r[field] for r in samples})==1
    groups={'all':all_cells}
    for load in LOADS:
        groups[f'load={load:g}']=[c for c in all_cells if c[1]==load]
    groups.update({f'{s}/{l:g}':[(s,l)] for s,l in all_cells})
    rng=random.Random(914)
    draws=[rng.choices(list(SEEDS),k=len(SEEDS)) for _ in range(5000)]
    means,paired,seed_rows=[],[],[]
    for group,cells in groups.items():
        scores={}
        for arm in ARMS:
            for seed in SEEDS:
                rows=[by_key[*c,seed,arm] for c in cells]
                scores[arm,seed]={key:mean(float(r[key]) for r in rows)*(1 if key=='core_ms_per_request' else 100) for key in FIELDS}
            means.append(dict(group=group,arm=arm,
                              **{k:mean(scores[arm,s][k] for s in SEEDS) for k in FIELDS}))
        for arm,base in [('Available','History'),('PerCoreHistory','History'),
                         ('Available','PerCoreHistory'),('Available','AlwaysTwo')]:
            diffs={s:scores[arm,s]['on_time_rate']-scores[base,s]['on_time_rate'] for s in SEEDS}
            dist=[sum(diffs[s] for s in draw)/len(draw) for draw in draws]
            summary=dict(group=group,arm=arm,baseline=base)
            for seed,diff in diffs.items():
                seed_rows.append(dict(**summary,seed=seed,delta_pp=diff))
            paired.append(dict(**summary,delta_pp=mean(diffs.values()),lower=quantile(dist,.025),
                               upper=quantile(dist,.975),wins=sum(d>0 for d in diffs.values()),
                               ties=sum(d==0 for d in diffs.values())))
    write_csv(out/'averages.csv',means)
    write_csv(out/'paired.csv',paired)
    write_csv(out/'seeds.csv',seed_rows)
    for m in means[:4]:
        print(m['arm'],*(round(m[k],4) for k in FIELDS))
    for r in paired:
        if r['group']=='all' or (r['arm']=='Available' and r['baseline']=='History'):
            print(r['group'],r['arm'],r['baseline'],*(round(r[k],4) for k in ('delta_pp','lower','upper','wins')))


if __name__=='__main__':
    analyze(Path(sys.argv[1]))

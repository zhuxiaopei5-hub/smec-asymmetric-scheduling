"""Aggregate by seed first, preserving paired inputs across network and load cells."""
from collections import defaultdict
from pathlib import Path
from statistics import mean
import argparse
import csv
import json
from hashlib import sha256
from .__main__ import bootstrap_ci, write_csv


def read(path):
    with path.open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def index(rows, policy, free=None):
    chosen = [r for r in rows if r['policy']==policy and (free is None or r['available_only']==str(free))]
    table = {(r['scenario'],float(r['load']),int(r['seed'])):r for r in chosen}
    assert len(table)==len(chosen)==120
    return table


def compare(a,b,name):
    assert a.keys()==b.keys()
    groups = defaultdict(list)
    for key in sorted(a):
        scenario, load, seed = key
        assert a[key]['arrived']==b[key]['arrived']
        for cell in ('all',f'{scenario}/{load:g}',f'load={load:g}'):
            groups[cell].append(key)
    output=[]
    for cell, keys in groups.items():
        byseed=defaultdict(list)
        for key in keys:
            byseed[key[2]].append(100*(float(a[key]['on_time_rate'])-float(b[key]['on_time_rate'])))
        effects=[mean(v) for v in byseed.values()]
        lo,hi=bootstrap_ci(effects,repetitions=5000)
        output.append(dict(contrast=name,cell=cell,delta_pp=mean(effects),lo=lo,hi=hi,
                           positive_seeds=sum(x>0 for x in effects),seeds=len(effects)))
    return output


def analyze(root):
    manifest=json.loads((root/'freeze.json').read_text())
    for f,digest in manifest['sources'].items():
        assert sha256(Path(__file__).with_name(f).read_bytes()).hexdigest()==digest
    main=read(root/'main/runs.csv')
    exploratory=read(root/'availability/runs.csv')
    sensitivity=read(root/'sensitivity/runs.csv')
    assert len(main)==600 and len(exploratory)==480 and len(sensitivity)==1200
    for r in main+exploratory+sensitivity:
        assert sum(int(r[k]) for k in ('on_time','late','dropped'))==int(r['arrived'])
        assert int(r['peak_busy_cores'])<=4 and float(r['core_utilization'])<=1.0000001
    point,adapt,low='High-Point','High-Adaptive','High-Low'
    pairs=compare(index(main,adapt),index(main,point),'adaptive-point')
    pairs+=compare(index(main,adapt),index(main,low),'adaptive-low')
    for p in (point,adapt):
        pairs+=compare(index(exploratory,p,True),index(exploratory,p,False),p+' available-original')
    pairs+=compare(index(exploratory,adapt,True),index(exploratory,point,True),'available adaptive-point')
    write_csv(root/'contrasts.csv',pairs)
    for r in pairs:
        if r['cell']=='all' or r['contrast']=='High-Point available-original':
            print(r['contrast'],r['cell'],*(round(r[k],3) for k in ('delta_pp','lo','hi')))
    groups=defaultdict(list)
    for study, rows in [('main',main),('availability',exploratory),('sensitivity',sensitivity)]:
        for r in rows:
            groups[study,r['policy'],r.get('available_only',''),r.get('speed','1.6'),
                   r.get('delay','20'),r.get('b_low','5'),r.get('b_high','30')].append(r)
    summary=[]
    for (study,policy,actual,speed,delay,low,high), rows in groups.items():
        assert len(rows)==120
        fields=('on_time_rate','drop_rate','wasted_core_fraction','core_utilization',
                'short_on_time_rate','long_on_time_rate','executed_interval_coverage')
        summary.append(dict(study=study,policy=policy,actual=actual,speed=speed,delay=delay,
                            low=low,high=high,**{k:100*mean(float(r[k]) for r in rows) for k in fields},
                            core_ms_per_request=mean(float(r['core_ms'])/int(r['arrived']) for r in rows)))
    write_csv(root/'aggregate.csv',summary)
    provenance={p.name:sha256(p.read_bytes()).hexdigest() for p in Path(__file__).parent.glob('*.py')}
    (root/'source_hashes.json').write_text(json.dumps(provenance,indent=2)+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=Path('results/v0.2'))
    analyze(parser.parse_args().output)

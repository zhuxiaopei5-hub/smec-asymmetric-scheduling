"""Audit paired raw logs, outcomes, per-decision exposure and observed calibration."""
from .run import (grid, name, CASES, SEEDS, LOADS, ROUTES, ARMS, OUTCOMES,
                  write_csv, filehash, digest)
from pathlib import Path
from collections import defaultdict, Counter
from statistics import mean
from itertools import product
import gzip, csv, json, sys

def trials(m):
    if 'margin' in m:
        return product(['main'],m['seeds'],LOADS,ROUTES,m['arms'])
    return grid()

def read(out):
    m=json.loads((out/'manifest.json').read_text())
    for src,h in m['code'].items():assert filehash(Path(src))==h
    with (out/'runs.csv').open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
    db={}
    calibration=defaultdict(Counter)
    for row in rows:
        case,s,l,r,p=key=(row['case'],int(row['seed']),float(row['load']),int(row['route']),row['arm'])
        assert key not in db and (float(row['cv']),int(row['wire']))==CASES[case]
        with gzip.open(out/'tasks'/name(*key),'rt') as f:text=f.read()
        assert digest(text)==row['output']
        lines=text.splitlines()
        obs=Counter()
        raw=[]
        for line in lines[1:]:
            end,latency,c,edge,start,ready,left,free,pressure,p1,p2=line.split()
            c=int(c)
            obs[end]+=1
            raw.append(end)
            assert end in OUTCOMES
            if free=='0':continue
            obs['decisions']+=1
            obs['two']+=c==2
            if c:
                cost=c*(float(ready)-int(row['wire'])-float(start))
                obs['core_ms']+=cost
                if end!='ok':obs['waste_ms']+=cost
            if float(p1)<0:continue
            obs['warm']+=1
            a,b=float(p1),float(p2)
            best=b if int(free)>=2 else a
            if p=='strict':
                assert (end=='drop')==(float(left)<=0 or (pressure=='1' and best<.70))
            if p in ('drop','both'):
                assert (end=='drop')==(float(left)<=0 or (pressure=='1' and best<.30))
            if int(free)>=2:obs['can_boost']+=1
            if c and p in ('boost','both'):
                assert (c==2)==(int(free)>=2 and b-a>=.20-1e-10)
            if c and case=='main':
                pr=b if c==2 else a
                bucket=min(9,int(10*pr))
                tab=calibration[p,bucket]
                tab['n']+=1
                tab['ok']+=end=='ok'
                tab['pred']+=pr
                tab['wasted']+=cost*(end!='ok')
        n=len(raw)
        assert n==int(row['generated'])
        for k in (*OUTCOMES,'two','warm','decisions','core_ms','waste_ms'):
            assert abs(obs[k]-float(row[k]))<1e-5
        assert abs(obs['ok']*100/n-float(row['slo']))<1e-6
        db[key]=dict(n=n,raw=raw,sha=row['inputs'],counts=obs)
    assert set(db)==set(trials(m)) and len(db)==m['n']
    cal=[]
    for (p,b),t in sorted(calibration.items()):
        cal.append(dict(arm=p,lower=b/10,upper=(b+1)/10,n=t['n'],ok=t['ok'],
                        predicted_pct=t['pred']*100/t['n'],actual_pct=t['ok']*100/t['n'],wasted_core_ms=t['wasted']))
    write_csv(out/'calibration.csv',cal)
    return db

def summarize(out,db):
    matched,results,paired,seedrows=[],[],[],[]
    m=json.loads((out/'manifest.json').read_text())
    extra='margin' in m
    for case,s,l,r,p in trials(m):
        if p=='base':continue
        base=db[case,s,l,r,'base']
        alt=db[case,s,l,r,p]
        assert base['sha']==alt['sha'] and base['n']==alt['n']
        c=Counter()
        for x,y in zip(base['raw'],alt['raw']):
            if x=='ok' and y!='ok':c['lost']+=1
            if x!='ok' and y=='ok':c['gained']+=1
            if x=='drop':c['ref_drop_to_'+y]+=1
            if y=='drop':c['alt_drop_from_'+x]+=1
        assert c['gained']-c['lost']==alt['counts']['ok']-base['counts']['ok']
        matched.append(dict(case=case,seed=s,load=l,route=r,arm=p,gained=c['gained'],lost=c['lost'],
                            net=c['gained']-c['lost'],**{prefix+k:c[prefix+k] for prefix in ('ref_drop_to_','alt_drop_from_') for k in OUTCOMES}))
    for case in (['main'] if extra else [*CASES,'matched_main']):
        scenario='main' if case=='matched_main' else case
        seeds=m['seeds'] if case=='main' else m['sensitivity_seeds']
        arms=m['arms'] if case=='main' else ('base','both')
        cells=list(product(LOADS,ROUTES))
        groups={'all':cells}
        for l in LOADS:groups[f'L{l}']=[v for v in cells if v[0]==l]
        for r in ROUTES:groups[f'R{r}']=[v for v in cells if v[1]==r]
        for group,subset in groups.items():
            scores={}
            for p in arms:
                data=[[db[scenario,s,l,r,p] for l,r in subset] for s in seeds]
                scores[p]=[mean(x['counts']['ok']*100/x['n'] for x in block) for block in data]
                flat=[x for block in data for x in block]
                stats={k:mean(x['counts'][k]*100/x['n'] for x in flat) for k in (*OUTCOMES,'two','can_boost')}
                stats.update({k:mean(x['counts'][k]/x['n'] for x in flat) for k in ('core_ms','waste_ms')})
                total=sum((x['counts'] for x in flat),Counter())
                results.append(dict(case=case,group=group,arm=p,**stats,n=sum(x['n'] for x in flat),
                                    **{'total_'+k:total[k] for k in (*OUTCOMES,'two','can_boost','warm','decisions','core_ms','waste_ms')}))
            comparisons=[(p,'base') for p in arms[1:]]
            if extra:comparisons.append(('strict','margin'))
            elif case=='main':comparisons.extend([('both','drop'),('both','boost')])
            for a,b in comparisons:
                diff=[x-y for x,y in zip(scores[a],scores[b])]
                key=dict(case=case,group=group,arm=a,ref=b)
                paired.append(dict(**key,pp=mean(diff),minimum=min(diff),maximum=max(diff),wins=sum(x>0 for x in diff),seeds=len(diff)))
                seedrows.extend(dict(**key,seed=s,pp=x) for s,x in zip(seeds,diff))
    for f,rows in [('means',results),('paired',paired),('seeds',seedrows),('matched',matched)]:
        write_csv(out/(f+'.csv'),rows)
    for row in paired:
        if row['group']=='all':print(row)
    print('Audited',len(db),'runs')
if __name__=='__main__':
    out=Path(sys.argv[1])
    summarize(out,read(out))

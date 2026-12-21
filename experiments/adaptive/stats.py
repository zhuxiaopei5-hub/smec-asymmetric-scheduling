"""Recheck every run, keep all paired differences and raw request transitions."""
import csv, json, gzip, sys
from pathlib import Path
from collections import Counter, defaultdict
from statistics import mean
from .run import (grid, data, ARMS, SEEDS, SWITCH, PHASES, WIRE, ROUTES, LOADS,
                  OUTCOMES, regime, name, digest, filehash, write_csv)

def metrics(row):
    n=row['generated']
    return {**{k:100*row[k]/n for k in (*OUTCOMES,'two')},
            'waste_ms':row['waste_ms']/n,'core_ms':row['core_ms']/n,
            'alpha_pct':100*row['alpha']/row['warm'],'mean_B':row['B']/row['warm']}

def audit(root,src,key,row,jobs):
    case,s,l,r,p=key
    with gzip.open(root/'tasks'/name(*key),'rt') as f:raw=f.read()
    assert digest(raw)==row['output']
    lines=raw.splitlines()
    groups=defaultdict(Counter)
    ends=[]
    for j,line in zip(jobs,lines[1:],strict=True):
        end,*fields=line.split()
        d,c,edge,start,ready,left,free,comp,cv,alpha,B,dl,high=map(float,fields)
        assert end in OUTCOMES
        ends.append(end)
        details=['all',j.task_class]
        if case=='switch':
            load,sigma=regime(j.generated_ms,s,r)
            details.append(f'L{load}_CV{sigma}')
        assert end!='ok' or d<=j.slo_ms+1e-6
        assert end!='late' or d>=j.slo_ms-1e-6
        if free:
            assert 1<=free<=4 and B>=0 and cv>=-1
            ratio=min(1,B/50)
            factor=min(.30,.8*cv)
            expected={'base':0,'margin':.12,'fixed24':.24,'queue':.24*ratio,
                      'variation':factor,'adaptive':ratio*factor}[p] if cv>=0 else 0.
            assert abs(alpha-expected)<1e-9
            limit=j.work_ms*(1+alpha)/(1.6 if free>=2 else 1)+dl*j.response_scale
            drop=left<=0 or (comp and limit>left)
            fast=free>=2 and left-j.work_ms-high*j.response_scale<.1*j.slo_ms
            assert c==(0 if drop else 2 if fast else 1)
            assert (end=='drop')==bool(drop)
        else:assert end in ('ul_expire','ul_fail') and not c
        cost=(ready-WIRE-start)*c
        assert cost>=0
        for label in details:
            z=groups[label]
            z['generated']+=1
            z[end]+=1
            z['core_ms']+=cost
            z['waste_ms']+=cost*(end!='ok')
            z['two']+=c==2
            z['decisions']+=free>0
            if cv>=0:
                z['warm']+=1
                z['alpha']+=alpha
                z['B']+=B
    total=groups['all']
    for k in ('generated',*OUTCOMES,'warm','decisions','two','core_ms','waste_ms'):
        assert abs(total[k]-float(row[k]))<1e-5,(key,k)
    assert abs(metrics(total)['ok']-float(row['slo']))<1e-8
    assert abs(metrics(total)['alpha_pct']-float(row['alpha_pct']))<1e-8
    return groups,ends

def study(out,src):
    cfg=json.loads((out/'manifest.json').read_text())
    assert filehash(src/'manifest.json')==cfg['input_manifest']
    for f,h in cfg['code'].items():assert filehash(Path(f))==h
    with (out/'runs.csv').open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
    assert len(rows)==cfg['n']==len(list(grid()))
    db=defaultdict(dict)
    matches=[]
    block={}
    for key,row in zip(grid(),rows,strict=True):
        case,s,l,r,p=key
        assert key==(row['case'],int(row['seed']),float(row['load']),int(row['route']),row['arm'])
        raw,jobs=data(src,case,s,l,r)
        assert digest(raw)==row['inputs']
        groups,ends=audit(out,src,key,row,jobs)
        for label,count in groups.items():
            dest=[label]
            if label=='all':
                dest.append(f'R{r}')
                if case=='main':dest.append(f'L{l}')
            for g in dest:db[case,g][s,l,r,p]=count
        block[p]=ends
        if p==ARMS[-1]:
            assert set(block)==set(ARMS)
            for ref in ARMS:
                if ref=='adaptive':continue
                transitions=Counter(zip(block[ref],block['adaptive'],strict=True))
                gain=sum(v for (a,b),v in transitions.items() if b=='ok' and a!='ok')
                loss=sum(v for (a,b),v in transitions.items() if a=='ok' and b!='ok')
                assert gain-loss==block['adaptive'].count('ok')-block[ref].count('ok')
                matches.append(dict(case=case,seed=s,route=r,load=l,ref=ref,gain=gain,loss=loss,
                                    net=gain-loss,ref_drop_adapt_ok=transitions['drop','ok'],
                                    ref_ok_adapt_drop=transitions['ok','drop']))
            block.clear()
    means=[];pairs=[];byseed=[]
    for (case,g),obs in db.items():
        seeds=SEEDS if case=='main' else SWITCH
        cells=sorted({(l,r) for s,l,r,p in obs})
        scores={}
        for p in ARMS:
            measurements={s:[obs[s,l,r,p] for l,r in cells] for s in seeds}
            scores[p]=[mean(metrics(c)['ok'] for c in measurements[s]) for s in seeds]
            flat=[c for values in measurements.values() for c in values]
            m=[metrics(c) for c in flat]
            agg={k:mean(v[k] for v in m) for k in m[0]}
            totals={'total_'+k:sum(c[k] for c in flat) for k in ('generated',*OUTCOMES,'warm','two','decisions')}
            means.append(dict(case=case,group=g,arm=p,**agg,**totals))
        for ref in ARMS:
            if ref=='adaptive':continue
            diffs=[a-b for a,b in zip(scores['adaptive'],scores[ref])]
            flags=[100*(obs[s,l,r,'adaptive']['ok']/obs[s,l,r,'adaptive']['generated']-
                       obs[s,l,r,ref]['ok']/obs[s,l,r,ref]['generated']) for s in seeds for l,r in cells]
            assert abs(mean(diffs)-mean(flags))<1e-9
            head=dict(case=case,group=g,ref=ref)
            pairs.append(dict(**head,pp=mean(diffs),min_pp=min(diffs),max_pp=max(diffs),
                              seed_wins=sum(d>0 for d in diffs),nseeds=len(seeds),
                              run_wins=sum(v>0 for v in flags),ties=flags.count(0),nruns=len(flags)))
            byseed.extend(dict(**head,seed=s,pp=d) for s,d in zip(seeds,diffs))
    for k,values in [('means',means),('paired',pairs),('seeds',byseed),('matched',matches)]:
        write_csv(out/(k+'.csv'),values)
    print('Checked',len(rows),'runs and',sum(int(x['generated']) for x in rows),'request outcomes.')
    for d in pairs:
        if d['group']=='all':print(d)
if __name__=='__main__':study(*map(Path,sys.argv[1:3]))

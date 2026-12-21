"""Closed-loop paired test. Keep the baseline predictor, EDF, boost and radio."""
from experiments.closed.run import (inputs, ROUTES, LOADS, OUTCOMES, write_csv,
                                    filehash, demands, digest)
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path
from collections import Counter
from dataclasses import replace
from functools import lru_cache
import argparse, json, subprocess, gzip, random

ARMS=('base','margin','adaptive','fixed24','queue','variation')
SEEDS=tuple(range(170,175))
SWITCH=tuple(range(180,185))
PHASES=((.55,.10),(1.10,.10),(.55,.60),(1.10,.60))
BLOCK=4000
WIRE=8

def grid():
    yield from product(['main'],SEEDS,LOADS,ROUTES,ARMS)
    yield from product(['switch'],SWITCH,[0.],ROUTES,ARMS)

def regime(t,s,r):
    return PHASES[(int(t//BLOCK)+s+r)%4]

@lru_cache(maxsize=12)
def data(source,case,s,l,r):
    if case=='main':
        return inputs(source,r,l,s)
    assert case=='switch' and l==0
    raw,full=inputs(source,r,1.10,s)
    # Poisson thinning preserves arrivals within each phase. The control labels
    # never enter the simulator, which only sees each request as it arrives.
    rng=random.Random(91873+s)
    keep=[j for j in full if rng.random()<regime(j.generated_ms,s,r)[0]/1.10]
    jobs=[replace(j,task_id=i) for i,j in enumerate(keep)]
    work={cv:demands(jobs,s,cv) for cv in (.10,.60)}
    head=raw.splitlines()[:-len(full)]
    head[0]=head[0].rsplit(' ',1)[0]+f' {len(jobs)}'
    for i,j in enumerate(jobs):
        cv=regime(j.generated_ms,s,r)[1]
        head.append(f'{j.generated_ms} {j.slo_ms} {j.work_ms} {work[cv][i]}')
    return '\n'.join(head)+'\n',jobs

def name(case,s,l,r,p):
    return f'{case}_R{r}_L{l}_S{s}_{p}.txt.gz'

def run(args,trial):
    case,s,l,r,p=trial
    raw,jobs=data(args.source,case,s,l,r)
    proc=subprocess.run([str(args.binary.resolve()),str(s),p,str(WIRE)],text=True,input=raw,capture_output=True,timeout=240)
    if proc.returncode:raise RuntimeError(trial,proc.stderr[-500:])
    lines=proc.stdout.splitlines()
    n=len(jobs)
    assert len(lines)==n+1
    top=list(map(float,lines[0].split()))
    assert top[0]==top[1]+top[2]
    counts=Counter()
    wasted=core=total_alpha=0.
    for j,line in zip(jobs,lines[1:]):
        end,*fields=line.split()
        d,c,edge,start,ready,left,free,comp,cv,alpha,B,dl,high=map(float,fields)
        assert end in OUTCOMES
        counts[end]+=1
        if end=='ok':assert d<=j.slo_ms+1e-6
        if end=='late':assert d>=j.slo_ms-1e-6
        if free>0:
            assert edge>j.generated_ms and c<=free<=4 and 0<=alpha<=.30 and B>=0 and high>=dl>0
            assert abs(j.generated_ms+j.slo_ms-left-(start if c else j.generated_ms+d))<1e-5
            counts['warm']+=cv>=0
            counts['decisions']+=1
            total_alpha+=alpha
        else:assert end.startswith('ul_')
        if c:
            assert end in ('ok','late','dl_fail','dl_expire') and c in (1,2) and edge<=start<ready-WIRE
            spent=c*(ready-WIRE-start)
            core+=spent
            if end!='ok':wasted+=spent
            counts['two']+=c==2
        else:assert end in ('drop','ul_fail','ul_expire') and start==ready==-1
    assert abs(core-top[-1])<.01
    assert top[3]==n-counts['ul_expire'] and top[4]==counts['ok']+counts['late']+counts['dl_fail']
    with gzip.open(args.output/'tasks'/name(*trial),'wt',compresslevel=3) as f:f.write(proc.stdout)
    return dict(case=case,seed=s,load=l,route=r,arm=p,inputs=digest(raw),output=digest(proc.stdout),
                generated=n,**{k:counts[k] for k in (*OUTCOMES,'two','warm','decisions')},
                slo=100*counts['ok']/n,core_ms=core,waste_ms=wasted,alpha_pct=100*total_alpha/counts['warm'])

def main():
    a=argparse.ArgumentParser()
    for k in ('source','binary','output'):a.add_argument('--'+k,type=Path,required=True)
    a.add_argument('--workers',type=int,default=16)
    args=a.parse_args()
    out=args.output
    out.mkdir(parents=True,exist_ok=False)
    (out/'tasks').mkdir()
    files=[Path('experiments/adaptive')/k for k in ('run.py','build.sh','decision.h','loop.patch')]
    files+=list(map(Path,['experiments/closed/run.py','experiments/closed/loop.cc','smecsim/vehicle.py',
                          'smecsim/model.py','smecsim/compute_robust.py']))
    trials=list(grid())
    config=dict(primary='main: adaptive minus base and margin, equal weights over paired routes, loads and seeds',
                secondary='switch: adaptive minus base and margin, equal weights over paired routes and seeds',
                seeds=SEEDS,switch_seeds=SWITCH,routes=ROUTES,loads=LOADS,arms=ARMS,main_cv=.30,
                block_ms=BLOCK,phases=PHASES,wire_ms=WIRE,radio='wide',n=len(trials),
                rule='min(0.30,0.8*completed_class_cv)*min(1,other_waiting_nominal_ms/capacity/50)',
                code={str(f):filehash(f) for f in files},binary=filehash(args.binary),
                input_manifest=filehash(args.source/'manifest.json'))
    (out/'manifest.json').write_text(json.dumps(config,indent=2)+'\n')
    rows=[]
    with ThreadPoolExecutor(args.workers) as pool:
        for row in pool.map(lambda trial:run(args,trial),trials):
            rows.append(row)
            if len(rows)%18==0:
                print(len(rows),'of',len(trials),flush=True)
                write_csv(out/'runs.csv',rows)
    write_csv(out/'runs.csv',rows)
if __name__=='__main__':main()

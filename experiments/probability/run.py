"""Closed-loop CPU ablation on previously unused seeds."""
from experiments.closed.run import (inputs, ROUTES, LOADS, OUTCOMES, write_csv, filehash,
                                    demands, digest)
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path
from collections import Counter
import argparse, json, subprocess, gzip

ARMS=('base','drop','boost','both')
SEEDS=tuple(range(150,155))
# Matched perturbations use a subset of the main seeds and all six routes.
CASES={'main':(.30,8),'steady':(0.,8),'noisy':(.60,8),'short':(.30,2),'long':(.30,14)}
def grid():
    for case in CASES:
        for s,l,r in product(SEEDS if case=='main' else SEEDS[:2],LOADS,ROUTES):
            for p in ARMS if case=='main' else ('base','both'):
                yield case,s,l,r,p

def data(source,case,s,l,r):
    raw,jobs=inputs(source,r,l,s)
    cv,wire=CASES[case]
    if cv!=.3:
        head=raw.splitlines()[:-len(jobs)]
        raw='\n'.join(head+[f'{j.generated_ms} {j.slo_ms} {j.work_ms} {w}'
                            for j,w in zip(jobs,demands(jobs,s,cv))])+'\n'
    return raw,jobs,wire

def name(case,s,l,r,p):
    return f'{case}_R{r}_L{l}_S{s}_{p}.txt.gz'

def run(args,trial):
    case,s,l,r,p=trial
    raw,jobs,wire=data(args.source,case,s,l,r)
    proc=subprocess.run([str(args.binary.resolve()),str(s),p,str(wire)],text=True,input=raw,capture_output=True,timeout=240)
    if proc.returncode:raise RuntimeError(trial,proc.stderr[-500:])
    lines=proc.stdout.splitlines()
    n=len(jobs)
    assert len(lines)==n+1
    top=list(map(float,lines[0].split()))
    assert top[0]==top[1]+top[2]
    counts=Counter()
    wasted=core=0.
    for j,line in zip(jobs,lines[1:]):
        end,d,c,edge,start,ready,left,free,comp,p1,p2=line.split()
        d,c,edge,start,ready,left,free,comp,p1,p2=map(float,(d,c,edge,start,ready,left,free,comp,p1,p2))
        assert end in OUTCOMES
        counts[end]+=1
        if end=='ok':assert d<=j.slo_ms+1e-6
        if end=='late':assert d>=j.slo_ms-1e-6
        if free>0:
            assert edge>j.generated_ms and c<=free<=4
            assert abs(j.generated_ms+j.slo_ms-left-(start if c else j.generated_ms+d))<1e-5
            assert (p1==p2==-1 or 0<=p1<=p2<=1)
            counts['warm']+=p1>=0
            counts['decisions']+=1
        else:assert end.startswith('ul_')
        if c:
            assert end in ('ok','late','dl_fail','dl_expire') and c in (1,2) and edge<=start<ready-wire
            spent=c*(ready-wire-start)
            core+=spent
            if end!='ok':wasted+=spent
            counts['two']+=c==2
        else:assert end in ('drop','ul_fail','ul_expire') and start==ready==-1
    assert abs(core-top[-1])<.01
    assert top[3]==n-counts['ul_expire'] and top[4]==counts['ok']+counts['late']+counts['dl_fail']
    with gzip.open(args.output/'tasks'/name(*trial),'wt',compresslevel=3) as f:f.write(proc.stdout)
    return dict(case=case,seed=s,load=l,route=r,arm=p,cv=CASES[case][0],wire=wire,inputs=digest(raw),output=digest(proc.stdout),
                generated=n,**{k:counts[k] for k in (*OUTCOMES,'two','warm','decisions')},
                slo=100*counts['ok']/n,core_ms=core,waste_ms=wasted)
def main():
    a=argparse.ArgumentParser()
    for k in ('source','binary','output'):a.add_argument('--'+k,type=Path,required=True)
    a.add_argument('--workers',type=int,default=16)
    args=a.parse_args()
    out=args.output
    out.mkdir(parents=True,exist_ok=False)
    (out/'tasks').mkdir()
    files=[Path('experiments/probability')/k for k in ('run.py','build.sh','decision.h','loop.patch')]
    files+=list(map(Path,['experiments/closed/run.py','experiments/closed/loop.cc','smecsim/vehicle.py','smecsim/model.py','smecsim/compute_robust.py']))
    trials=list(grid())
    config=dict(primary='main both minus base, equal routes and loads, paired by seed',
                seeds=SEEDS,routes=ROUTES,loads=LOADS,arms=ARMS,cases=CASES,sensitivity_seeds=SEEDS[:2],
                radio='wide',n=len(trials),code={str(f):filehash(f) for f in files},binary=filehash(args.binary),
                input_manifest=filehash(args.source/'manifest.json'))
    (out/'manifest.json').write_text(json.dumps(config,indent=2)+'\n')
    rows=[]
    with ThreadPoolExecutor(args.workers) as pool:
        for row in pool.map(lambda trial:run(args,trial),trials):
            rows.append(row)
            if len(rows)%24==0:
                print(len(rows),'of',len(trials),flush=True)
                write_csv(out/'runs.csv',rows)
    write_csv(out/'runs.csv',rows)
if __name__=='__main__':main()

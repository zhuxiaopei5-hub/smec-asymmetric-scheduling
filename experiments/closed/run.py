"""Paired per-request Wi-Fi / edge event simulation."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from dataclasses import replace
from itertools import product
from statistics import mean
from collections import Counter
import csv,subprocess,argparse,json,gzip,time
from smecsim.vehicle import capacity,demands,generate_tasks,CFG,write_csv,filehash,LOADS
from smecsim.compute_robust import digest
SEEDS=tuple(range(140,145))
ROUTES=tuple(range(1,7))
POLICIES=('radio','deadline','cross','wide','ideal')
OUTCOMES=('ok','ul_fail','ul_expire','drop','dl_fail','dl_expire','late')
def inputs(root,r,load,s):
    p=root/f'R{r}_x1.csv'
    manifest=json.loads((root/'manifest.json').read_text())
    assert manifest['inputs'][p.name]==filehash(p)
    with p.open(encoding='utf-8-sig') as f:links=list(csv.DictReader(f))
    duration=(manifest['sources'][str(r)]['frames']-1)*100
    assert len(links)*50==duration+1000
    cfg=replace(CFG,duration_ms=duration)
    jobs=generate_tasks(cfg,load,s)
    truth=demands(jobs,s,.3)
    caps=capacity(duration,s)
    raw=[f'{len(links)} {len(caps)} {len(jobs)}']
    raw += [f"{u['gain_db']} {u['distance_m']}" for u in links]
    raw += [f'{t} {k}' for t,k in caps]
    raw += [f'{j.generated_ms} {j.slo_ms} {j.work_ms} {w}' for j,w in zip(jobs,truth)]
    return '\n'.join(raw)+'\n',jobs

def run(params):
    root,exe,out,r,l,s,p=params
    raw,jobs=inputs(root,r,l,s)
    name=f'R{r}_load{l}_seed{s}_{p}'
    trace=r==5 and l==1.1 and s==SEEDS[0]
    args=[str(exe),str(s),p]+(['trace'] if trace else [])
    proc=subprocess.run(args,text=True,input=raw,capture_output=True,timeout=240)
    if proc.returncode:raise RuntimeError(name,proc.stderr[-450:])
    if trace:
        with gzip.open(out/(name+'.trace.gz'),'wt') as f:f.write(proc.stderr)
    lines=proc.stdout.splitlines()
    assert len(lines)==len(jobs)+1
    fields=['tx','tx2','tx7','ul_count','dl_count','choose7','urgent','wide_candidates','urgent_candidates','dl_candidates','core_ms']
    assert len(lines[0].split())==len(fields)
    data=dict(zip(fields,map(float,lines[0].split())))
    counts=Counter()
    elapsed=[]
    for t,line in zip(jobs,lines[1:]):
        end,d,k,edge,start,ready=line.split()
        assert end in OUTCOMES
        if end=='ok':
            assert float(d)<=t.slo_ms+1e-6
            elapsed.append(float(d))
        if end=='late': assert float(d)>=t.slo_ms-1e-6
        if end in ('ok','late','dl_fail','dl_expire'):
            assert t.generated_ms<float(edge)<=float(start)<float(ready) and int(k) in (1,2)
        counts[end]+=1
    n=len(jobs)
    assert sum(counts.values())==n and data['ul_count']==n-counts['ul_expire']
    assert data['dl_count']==counts['ok']+counts['late']+counts['dl_fail']
    assert p=='ideal' or data['tx']==data['tx7']+data['tx2']
    with gzip.open(out/'tasks'/(name+'.txt.gz'),'wt') as f:f.write(proc.stdout)
    return dict(route=r,load=l,seed=s,policy=p,inputs=digest(raw),output=digest(proc.stdout),generated=n,
                **{k:counts[k] for k in OUTCOMES},slo=100*counts['ok']/n,successful_ms=mean(elapsed),
                **data)
def main():
    a=argparse.ArgumentParser()
    for k in ('source','binary','output'):a.add_argument('--'+k,type=Path,required=True)
    a.add_argument('--workers',type=int,default=16)
    args=a.parse_args()
    out=args.output
    out.mkdir(parents=True,exist_ok=False)
    (out/'tasks').mkdir()
    files=[Path('experiments/closed')/k for k in ['run.py','build.sh','loop.cc']]+[Path('smecsim')/(k+'.py') for k in ['vehicle','model','compute_robust']]
    config=dict(primary='cross minus radio, equal weights across six routes and three loads',seeds=SEEDS,routes=ROUTES,loads=LOADS,
                policies=POLICIES,code={str(f):filehash(f) for f in files},binary=filehash(args.binary),input_manifest=filehash(args.source/'manifest.json'))
    (out/'manifest.json').write_text(json.dumps(config,indent=2)+'\n')
    # Interleave policies for every seed, route and load.
    trials=[(args.source,args.binary.resolve(),out,r,l,s,p) for s,l,r,p in product(SEEDS,LOADS,ROUTES,POLICIES)]
    rows=[]
    with ThreadPoolExecutor(args.workers) as pool:
        for row in pool.map(run,trials):
            rows.append(row)
            if len(rows)%30==0:
                print(len(rows),'of',len(trials),flush=True)
                write_csv(out/'runs.csv',rows)
    write_csv(out/'runs.csv',rows)
if __name__=='__main__':main()

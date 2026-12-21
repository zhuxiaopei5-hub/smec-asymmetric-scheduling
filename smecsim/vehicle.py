"""Offline two-way vehicle trace replay with the unchanged five-arm edge scheduler."""
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product
from pathlib import Path
from statistics import mean
import argparse,csv,json,math,multiprocessing,random,time
from experiments.mobility.radio import SEEDS,ROUTES,MODES,SPEEDS,filehash,directory
from .joint import ARMS,simulate,old,LOADS,parameters,CFG,generate_tasks,Predictor,demands,digest,write_csv
from .compute_robust import INTERVAL

FROZEN=(5,30)
PROFILES=[(x,m,8) for x,m in product(SPEEDS,MODES)]+[(1.,7,0),(1.,2,0)]
PRIMARY=(1.,7,8)
def capacity(duration,seed):
    rng=random.Random(seed+481061)
    return [(t+j*INTERVAL,k) for t in range(0,duration,3*INTERVAL)
            for j,k in enumerate(rng.sample([2,3,4],3)) if t+j*INTERVAL<duration]

class Vehicle:
    def __init__(self,path,fixed):
        self.fixed=fixed
        self.dl,self.ul=zip(*(tuple(map(float,l.split()[:2])) for l in path.read_text().splitlines()))
    def unit_delay(self,t):
        # Censored observation: feedback at 30 ms, including a possible 20 ms radio timeout.
        d=self.dl[int(t//50)]
        return self.fixed+(20. if d<0 else d)
    def downlink(self,t,scale):
        d=self.dl[int(t//50)]
        return 1000. if d<0 else (self.fixed+d)*scale

def execute(args):
    radio,r,v,m,fixed,seed=args
    path=radio/directory(r,v,m)/f'{seed}.txt'
    meta=json.loads((radio/'manifest.json').read_text())
    duration=math.ceil((meta['sources'][str(r)]['frames']-1)*100/v)
    cfg=replace(parameters(FROZEN),duration_ms=duration,warmup_ms=0,feedback_delay_ms=30)
    net=Vehicle(path,fixed)
    assert len(net.dl)==math.ceil((duration+1000)/50)
    pred=Predictor(net,cfg)
    assert all(p['sent_ms']+p['observed_ms']<=p['feedback_ms'] for p in pred.probe_log)
    cap=capacity(duration,seed)
    trace=list(csv.DictReader((radio/f'R{r}_x{v:g}.csv').open(encoding='utf-8-sig')))
    assert len(trace)==len(net.dl)
    nslot=math.ceil(duration/50)
    speeds=[float(row['speed_mps'])*3.6 for row in trace[:nslot]]
    attrs=dict(route=r,speed=v,mcs=m,fixed=fixed,seed=seed,duration_ms=duration,mean_kmh=mean(speeds),
               radio_hash=filehash(path),capacity_hash=digest(cap),feedback_hash=digest(pred.snapshots),
               site_changes=sum(a['site']!=b['site'] for a,b in zip(trace[:nslot-1],trace[1:nslot])),
               ul_timeout=mean(x<0 for x in net.ul[:nslot]),dl_timeout=mean(x<0 for x in net.dl[:nslot]))
    rows=[]
    for load in LOADS:
        orig=generate_tasks(cfg,load,seed)
        work=demands(orig,seed,.30)
        tasks,truth,ids=[],[],[]
        for t,w in zip(orig,work):
            up=net.ul[int(t.generated_ms//50)]
            if up<0:continue
            ids.append(t.task_id)
            tasks.append(replace(t,task_id=len(tasks),edge_arrival_ms=t.generated_ms+up+fixed))
            truth.append(w)
        total=len(orig)
        assert tasks and len(tasks)==len(set(ids))
        common=dict(**attrs,load=load,generated=total,ul_failed=total-len(tasks),
                    task_hash=digest((orig,work)),edge_hash=digest((tasks,truth,ids)))
        for arm in ARMS:
            log=[]
            status,a=simulate(arm,tasks,truth,cap,net,pred,cfg,log)
            assert len(log)==len(tasks)==a['arrived']
            failed=sum(t['outcome']=='late' and t['response_ms']-t['decision_ms']>=1000 for t in log)
            assert a['on_time']+a['late']+a['dropped']+common['ul_failed']==total
            if arm=='B': ref=status
            gained=lost=0
            if arm=='E':
                gained=sum(x==1 and y!=1 for x,y in zip(status,ref))
                lost=sum(x!=1 and y==1 for x,y in zip(status,ref))
                assert gained-lost==a['on_time']-ref.count(1)
            rows.append(dict(**common,arm=arm,on_time=a['on_time'],edge_dropped=a['dropped'],
                         dl_failed=failed,late_received=a['late']-failed,
                         slo_pct=100*a['on_time']/total,edge_drop_pct=100*a['dropped']/total,
                         ul_failed_pct=100*common['ul_failed']/total,dl_failed_pct=100*failed/total,
                         late_received_pct=100*(a['late']-failed)/total,waste_pct=100*a['wasted_core_fraction'],
                         core_ms_per_generated=a['core_ms']/total,cpp_calls=a['cpp_calls'],
                         gain_vs_B=gained,loss_vs_B=lost))
    return rows

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--radio',type=Path,required=True)
    p.add_argument('--library',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--workers',type=int,default=8)
    p.add_argument('--wait',action='store_true')
    a=p.parse_args()
    out=a.output
    out.mkdir(parents=True,exist_ok=False)
    lib=a.library.resolve(strict=True)
    files=[Path('smecsim')/(f+'.py') for f in ('vehicle','joint','compute_robust','compute_study','study','model')]
    meta=dict(profiles=PROFILES,primary=PRIMARY,seeds=SEEDS,arms=ARMS,bounds=FROZEN,
              radio_manifest=filehash(a.radio/'manifest.json'),library=filehash(lib),
              source={str(f):filehash(f) for f in files})
    (out/'manifest.json').write_text(json.dumps(meta,indent=2)+'\n')
    results=[]
    with ProcessPoolExecutor(max_workers=a.workers,mp_context=multiprocessing.get_context('fork'),
                             initializer=old.load_cpp,initargs=(lib,)) as pool:
        for v,m,fixed in PROFILES:
            jobs=[(a.radio,r,v,m,fixed,s) for s,r in product(SEEDS,ROUTES)]
            until=time.monotonic()+360
            while a.wait and not all((a.radio/directory(r,v,m)/f'{s}.txt').exists() for s,r in product(SEEDS,ROUTES)):
                if time.monotonic()>until:raise TimeoutError((v,m))
                time.sleep(2)
            batch=[row for block in pool.map(execute,jobs) for row in block]
            results.extend(batch)
            write_csv(out/f'x{v:g}_mcs{m}_{fixed}.csv',batch)
            print(v,m,fixed,len(results),[round(mean(row['slo_pct'] for row in batch if row['arm']==arm),3) for arm in ARMS],flush=True)
    assert len(results)==14400
    write_csv(out/'runs.csv',results)
if __name__=='__main__': main()

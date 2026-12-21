"""At each B decision, evaluate E at the very same state without changing the queue."""
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product
from pathlib import Path
from statistics import mean,median
import sys,csv,multiprocessing
from smecsim.vehicle import Vehicle,ROUTES,SEEDS,LOADS,capacity,parameters,FROZEN,generate_tasks,demands,Predictor,simulate,write_csv,directory
from smecsim.compute_study import budget_us
from smecsim.joint import forecast

def check(item):
    radio,r,seed,load,expected=item
    net=Vehicle(radio/directory(r,1.,7)/f'{seed}.txt',8)
    cfg=replace(parameters(FROZEN),duration_ms=int(expected['duration_ms']),warmup_ms=0,feedback_delay_ms=30)
    predictor=Predictor(net,cfg)
    orig=generate_tasks(cfg,load,seed)
    tasks,truth=[],[]
    for t,w in zip(orig,demands(orig,seed,.30)):
        u=net.ul[int(t.generated_ms//50)]
        if u>=0:
            tasks.append(replace(t,task_id=len(tasks),edge_arrival_ms=t.generated_ms+8+u))
            truth.append(w)
    log=[]
    _,res=simulate('B',tasks,truth,capacity(cfg.duration_ms,seed),net,predictor,cfg,log)
    assert res['on_time']==int(expected['on_time'])
    gaps=[]
    altered=0
    for row in log:
        if not row['pressure'] or row['outcome']=='expired': continue
        i=row['task_id']
        t=tasks[i]
        now=row['decision_ms']
        pred=predictor.at(now)
        adj,alpha=forecast(pred,'adaptive',cfg,row['backlog_ms'])
        gaps.append((pred.point-adj.point)*t.response_scale)
        point_drop=row['outcome']=='infeasible'
        slo,n,w=budget_us(t,now,adj)
        adrop=n+w+row['estimate_us']>slo
        assert not adrop or point_drop
        altered+=int(point_drop!=adrop)
    return dict(route=r,seed=seed,load=load,eligible=len(gaps),changes=altered,
                gap_under_one=sum(g<1. for g in gaps),mean_gap_ms=mean(gaps),median_gap_ms=median(gaps))
if __name__=='__main__':
    radio,out=map(Path,sys.argv[1:3])
    with (out/'x1_mcs7_8.csv').open(encoding='utf-8-sig') as f:
        jobs=[(radio,int(r['route']),int(r['seed']),float(r['load']),r) for r in csv.DictReader(f) if r['arm']=='B']
    with ProcessPoolExecutor(5,mp_context=multiprocessing.get_context("fork")) as pool: rows=list(pool.map(check,jobs))
    write_csv(out/'diagnostic.csv',rows)
    print(len(rows),*(sum(r[k] for r in rows) for k in ['eligible','changes','gap_under_one']))

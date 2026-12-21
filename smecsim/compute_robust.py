"""Robustness study: scheduler only sees class-level nominal work and completed measurements."""
from collections import defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from hashlib import sha256
from heapq import heappop, heappush
from itertools import product
from math import exp, log1p, sqrt
from pathlib import Path
from statistics import mean, median, pstdev
import argparse, json, multiprocessing, random, sys

from . import compute_study as old
from .compute_study import ARMS, CFG, LOADS, NO_DROP, budget_us
from .model import Network, Predictor, decide, generate_tasks
from .__main__ import write_csv

SEEDS = tuple(range(50,70))
CVS = (0., .30, .60)
CAPS = ('fixed4','dynamic','fixed3')
INTERVAL=250
PRIMARY=(.30,'dynamic')


def digest(obj):
    return sha256(repr(obj).encode()).hexdigest()


def demands(tasks, seed, cv):
    if not cv:
        return [t.work_ms for t in tasks]
    rng=random.Random(seed+311713)
    sigma=sqrt(log1p(cv**2))
    return [t.work_ms*exp(sigma*rng.gauss(0,1)-sigma**2/2) for t in tasks]


def limits(seed,mode):
    if mode=='fixed4': return [(0,4)]
    if mode=='fixed3': return [(0,3)]
    assert mode=='dynamic' and CFG.duration_ms%(3*INTERVAL)==0
    rng=random.Random(seed+481061)
    return [(time+j*INTERVAL,k) for time in range(0,int(CFG.duration_ms),3*INTERVAL)
            for j,k in enumerate(rng.sample([2,3,4],3))]


class Admission:
    """No access to the hidden service demands or future capacity trace."""
    def __init__(self,arm):
        self.arm=arm
        self.history=arm in ('History','PerCoreHistory')
        self.buf=defaultdict(lambda:deque(maxlen=10))
        self.calls=self.cold=0
        if self.history:
            old.LIB.reset_history()

    def observe(self,app,service_us,wait):
        if self.history:
            old.LIB.observe(app,service_us,wait)
            self.buf[app].append(service_us)

    def choose(self,t,now,pred,free,pressure):
        plan=decide(t,now,pred,NO_DROP,CFG,free,pressure)
        if plan.drop:
            return 'expired',0,None,None,None
        app=1 if t.task_class=='short' else 2
        if self.arm=='PerCoreHistory':
            app=10*app+plan.cores
        slo,net,wait=budget_us(t,now,pred)
        if self.history:
            estimate=old.LIB.history_median(app)
            buf=self.buf[app]
            assert estimate==(int(median(buf)) if len(buf)==10 else 0)
        else:
            speed=1 if self.arm=='Available' and free==1 else CFG.boost_speed
            estimate=round(t.work_ms/speed*1000)
        drop=False
        if pressure:
            drop=estimate>0 and net+wait+estimate>slo
            if self.history:
                self.calls+=1
                self.cold+=int(estimate==0)
                actual=old.LIB.admit_drop(app,t.task_id,slo,net,wait)
                assert actual==int(drop)
                drop=bool(actual)
        return 'infeasible' if drop else '',plan.cores,app,wait,estimate


def simulate(arm,tasks,truth,trace,net,predictor,log=None):
    gate=Admission(arm)
    # At equal times process completions in dispatch order before dispatching again.
    events=[(t.edge_arrival_ms,0,t.task_id,t) for t in tasks]
    events.extend((time,1,i,k) for i,(time,k) in enumerate(trace))
    events.sort()
    queue=[]
    busy=cap=seq=ok=late=drops=rescuable=expired=single=overhang=short_ok=long_ok=0
    core_ms=waste=0.
    while events:
        now=events[0][0]
        while events and events[0][0]==now:
            _,kind,_,payload=heappop(events)
            if kind==0:
                heappush(queue,(payload.deadline_ms,payload.task_id,payload))
            elif kind==1:
                cap=payload
                overhang+=int(busy>cap)
            else:
                t,n,start,app,service_us,wait,row=payload
                busy-=n
                assert busy>=0
                gate.observe(app,service_us,wait)
                end=now+net.downlink(now,t.response_scale)
                used=(now-start)*n
                core_ms+=used
                if end<=t.deadline_ms:
                    ok+=1
                    short_ok+=int(t.task_class=='short')
                    long_ok+=int(t.task_class=='long')
                else:
                    late+=1
                    waste+=used
                if row is not None:
                    row.update(response_ms=end,outcome='on_time' if end<=t.deadline_ms else 'late')
        # Existing jobs may drain after a reduction. Never start beyond the current cap.
        while queue and busy<cap:
            _,i,t=heappop(queue)
            free=cap-busy
            single+=int(free==1)
            pred=predictor.at(now)
            assert pred.available_ms<=now
            reason,n,app,wait,estimate=gate.choose(t,now,pred,free,busy>0 or bool(queue))
            row=None
            if log is not None:
                row=dict(policy=arm,task_id=i,task_class=t.task_class,decision_ms=now,
                         deadline_ms=t.deadline_ms,limit=cap,free=free,nominal_ms=t.work_ms,
                         actual_work_ms=truth[i],point_ms=pred.point*t.response_scale,
                         estimate_us=estimate,planned_cores=n,outcome=reason,response_ms=None)
                log.append(row)
            if reason:
                drops+=1
                expired+=int(reason=='expired')
                # Local diagnostic only. This value is never fed back.
                finish=now+truth[i]/(CFG.boost_speed if free>=2 else 1)
                rescuable+=int(finish+net.downlink(finish,t.response_scale)<=t.deadline_ms)
                continue
            busy+=n
            assert 1<=n<=2 and busy<=cap<=CFG.cores
            service=truth[i]/(CFG.boost_speed if n==2 else 1)
            seq+=1
            heappush(events,(now+service,2,seq,(t,n,now,app,round(1000*service),wait,row)))
    count=len(tasks)
    assert busy==0 and not queue and ok+late+drops==count and seq==ok+late
    short=sum(t.task_class=='short' for t in tasks)
    return dict(policy=arm,arrived=count,on_time=ok,late=late,dropped=drops,expired=expired,
                on_time_rate=ok/count,drop_rate=drops/count,core_ms=core_ms,wasted_core_ms=waste,
                wasted_core_fraction=waste/core_ms,core_ms_per_request=core_ms/count,
                short_on_time_rate=short_ok/max(short,1),long_on_time_rate=long_ok/max(count-short,1),
                locally_rescuable_drops=rescuable,locally_rescuable_drop_rate=rescuable/count,
                single_free_rate=single/count,cap_below_busy_events=overhang,
                cpp_calls=gate.calls,cold=gate.cold)


def experiment(key):
    scenario,load,seed=key
    tasks=generate_tasks(CFG,load,seed)
    net=Network(scenario,seed,CFG.duration_ms)
    predictor=Predictor(net,CFG)
    ids=dict(scenario=scenario,load=load,seed=seed,task_hash=digest(tasks),
             probe_hash=digest(predictor.snapshots))
    rows,log=[],[]
    for cv in CVS:
        truth=demands(tasks,seed,cv)
        factors=[w/t.work_ms for w,t in zip(truth,tasks)]
        stats=dict(cv=cv,work_hash=digest(truth),work_ratio=mean(factors),
                   realized_cv=pstdev(factors)/mean(factors))
        for mode in CAPS:
            trace=limits(seed,mode)
            trace_id=digest(trace)
            sample=log if (cv,mode)==PRIMARY and key==('switch',.85,50) else None
            for arm in ARMS:
                result=simulate(arm,tasks,truth,trace,net,predictor,sample)
                rows.append(dict(**ids,**stats,capacity=mode,capacity_hash=trace_id,**result))
    return rows,log


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--library',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--workers',type=int,default=12)
    args=p.parse_args()
    out=args.output
    out.mkdir(parents=True,exist_ok=False)
    lib=args.library.resolve(strict=True)
    src=Path('../smec-reproduction/edge-manager-main/src')
    paths=[Path('smecsim')/(s+'.py') for s in ('model','compute_study','compute_robust','study','__main__')]
    paths.extend([Path('experiments/compute/history.cpp'),Path('experiments/compute/build.sh'),
                  *src.glob('*.cpp'),*src.glob('*.h')])
    meta=dict(config=asdict(CFG),arms=ARMS,seeds=SEEDS,loads=LOADS,network=Network.SCENARIOS,
              cv=CVS,limits=CAPS,interval_ms=INTERVAL,python=sys.version,
              primary=['Available minus History',*PRIMARY,'equal weight by network and load'],
              compiled_sha256=sha256(lib.read_bytes()).hexdigest(),
              source_sha256={str(f):sha256(f.read_bytes()).hexdigest() for f in paths})
    (out/'manifest.json').write_text(json.dumps(meta,indent=2)+'\n')
    write_csv(out/'capacity.csv',[dict(seed=s,time_ms=t,target=k) for s in SEEDS for t,k in limits(s,'dynamic')])
    rows=[]
    with ProcessPoolExecutor(max_workers=args.workers,mp_context=multiprocessing.get_context('fork'),
                             initializer=old.load_cpp,initargs=(lib,)) as pool:
        for batch,log in pool.map(experiment,product(Network.SCENARIOS,LOADS,SEEDS)):
            rows.extend(batch)
            if log: write_csv(out/'example.csv',log)
            if len(rows)%720==0: print(len(rows),'runs complete',flush=True)
    write_csv(out/'runs.csv',rows)
    print('C++ calls:',sum(r['cpp_calls'] for r in rows))


if __name__=='__main__':
    main()

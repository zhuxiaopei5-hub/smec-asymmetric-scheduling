"""Frozen five-arm experiment, capacity-normalized queued work, no future information."""
import argparse, json, multiprocessing, sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from hashlib import sha256
from heapq import heappush, heappop
from itertools import product
from pathlib import Path
from statistics import mean
from . import compute_study as old
from .compute_robust import (Admission, limits, demands, digest, INTERVAL, PRIMARY,
                             CVS, CAPS, CFG, LOADS)
from .model import (Network, Predictor, Prediction, generate_tasks, ADAPTIVE, drop_estimate)
from .study import THRESHOLDS, parameters
from .__main__ import write_csv

DEV=tuple(range(70,80))
TEST=tuple(range(80,100))
ARMS={'A':('History','point'), 'B':('Available','point'),
      'C':('History','adaptive'), 'D':('Available','low'), 'E':('Available','adaptive')}


def forecast(pred,rule,config,backlog):
    if rule=='point':
        return pred,1.
    if rule=='low':
        alpha,value=0.,pred.low
    else:
        assert rule=='adaptive'
        alpha,value=drop_estimate(ADAPTIVE,pred,1.,config,backlog)
    # Only the drop-budget slot changes. NO_DROP's acceleration decision reads high.
    assert pred.low-1e-8<=value<=pred.point+1e-8
    return Prediction(value,pred.low,pred.high,pred.available_ms),alpha


# Same event ordering as compute_robust.simulate. Track nominal queued work and outcomes.
def simulate(arm,tasks,truth,trace,net,predictor,config,log=None):
    compute,rule=ARMS[arm]
    gate=Admission(compute)
    queued_ms=0
    statuses=bytearray(len(tasks))  # 0 dropped, 1 timely, 2 late
    low=mid=high=0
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
                queued_ms+=payload.work_ms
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
                    statuses[t.task_id]=1
                    short_ok+=int(t.task_class=='short')
                    long_ok+=int(t.task_class=='long')
                else:
                    late+=1
                    statuses[t.task_id]=2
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
            queued_ms-=t.work_ms
            assert queued_ms>=0
            backlog=queued_ms/cap
            adjusted,alpha=forecast(pred,rule,config,backlog)
            pressure=busy>0 or bool(queue)
            reason,n,app,wait,estimate=gate.choose(t,now,adjusted,free,pressure)
            if pressure and reason!='expired':
                low+=int(alpha==0)
                mid+=int(0<alpha<1)
                high+=int(alpha==1)
            row=None
            if log is not None:
                row=dict(policy=arm,task_id=i,task_class=t.task_class,decision_ms=now,
                         deadline_ms=t.deadline_ms,limit=cap,free=free,nominal_ms=t.work_ms,
                         actual_work_ms=truth[i],point_ms=pred.point*t.response_scale,
                         backlog_ms=backlog,alpha=alpha,pressure=pressure,low_ms=pred.low*t.response_scale,
                         drop_ms_est=adjusted.point*t.response_scale,estimate_us=estimate,planned_cores=n,outcome=reason,response_ms=None)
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
    assert not queued_ms and statuses.count(1)==ok and statuses.count(2)==late
    return statuses,dict(alpha_low=low,alpha_mid=mid,alpha_high=high,policy=arm,arrived=count,on_time=ok,late=late,dropped=drops,expired=expired,
                on_time_rate=ok/count,drop_rate=drops/count,core_ms=core_ms,wasted_core_ms=waste,
                wasted_core_fraction=waste/core_ms,core_ms_per_request=core_ms/count,
                short_on_time_rate=short_ok/max(short,1),long_on_time_rate=long_ok/max(count-short,1),
                locally_rescuable_drops=rescuable,locally_rescuable_drop_rate=rescuable/count,
                single_free_rate=single/count,cap_below_busy_events=overhang,
                cpp_calls=gate.calls,cold=gate.cold)


def experiment(args):
    scenario,load,seed,bounds=args
    dev=bounds is None
    tasks=generate_tasks(CFG,load,seed)
    net=Network(scenario,seed,CFG.duration_ms)
    predictor=Predictor(net,CFG)
    ids=dict(scenario=scenario,load=load,seed=seed,task_hash=digest(tasks),
             probe_hash=digest(predictor.snapshots))
    rows,log=[],[]
    for cv,mode in ([PRIMARY] if dev else product(CVS,CAPS)):
        truth=demands(tasks,seed,cv)
        trace=limits(seed,mode)
        trace_id=digest(trace)
        truth_id=digest(truth)
        sample=log if (cv,mode)==PRIMARY and seed==TEST[0] and (scenario,load) in [('congestion',.55),('switch',1.1)] else None
        for pair in (THRESHOLDS if dev else [bounds]):
            config=parameters(pair)
            ref=None
            for arm in (['E'] if dev else ARMS):
                states,result=simulate(arm,tasks,truth,trace,net,predictor,config,sample)
                if arm=='B': ref=states
                if arm=='E' and not dev:
                    gains=sum(x==1 and y!=1 for x,y in zip(states,ref))
                    losses=sum(x!=1 and y==1 for x,y in zip(states,ref))
                    assert gains-losses==states.count(1)-ref.count(1)
                    result.update(gained_vs_B=gains,lost_vs_B=losses)
                rows.append(dict(**ids,cv=cv,capacity=mode,capacity_hash=trace_id,
                                 work_hash=truth_id,b_low=pair[0],b_high=pair[1],**result))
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
    paths=[Path('smecsim')/(s+'.py') for s in ('model','compute_study','compute_robust','study','__main__','joint')]
    paths.extend([Path('experiments/compute/history.cpp'),Path('experiments/compute/build.sh'),
                  *src.glob('*.cpp'),*src.glob('*.h')])
    config=asdict(CFG)
    for f in ['backlog_low_ms','backlog_high_ms']: config.pop(f)
    meta=dict(config=config,arms=ARMS,development=DEV,test=TEST,loads=LOADS,network=Network.SCENARIOS,
              cv=CVS,limits=CAPS,interval_ms=INTERVAL,python=sys.version,
              threshold_grid=THRESHOLDS,selection='best macro SLO of E on development primary, first pair on tie',
              primary=['E-A and E-B',*PRIMARY,'equal weight by network and load'],
              subgroups=['congestion/0.55','load1.1'],backlog='other queued nominal work / current dispatch cap',
              compiled_sha256=sha256(lib.read_bytes()).hexdigest(),
              source_sha256={str(f):sha256(f.read_bytes()).hexdigest() for f in paths})
    (out/'manifest.json').write_text(json.dumps(meta,indent=2)+'\n')
    with ProcessPoolExecutor(max_workers=args.workers,mp_context=multiprocessing.get_context('fork'),
                             initializer=old.load_cpp,initargs=(lib,)) as pool:
        dev=[]
        for batch,_ in pool.map(experiment,product(Network.SCENARIOS,LOADS,DEV,[None])):
            dev.extend(batch)
        assert len(dev)==360 and not set(DEV).intersection(TEST)
        write_csv(out/'development.csv',dev)
        scores=[dict(pair=pair,score=mean(r['on_time_rate'] for r in dev
                                        if (r['b_low'],r['b_high'])==pair)) for pair in THRESHOLDS]
        chosen=max(scores,key=lambda x:x['score'])['pair']
        freeze=dict(frozen=chosen,development=scores,dev_hash=sha256((out/'development.csv').read_bytes()).hexdigest())
        (out/'frozen.json').write_text(json.dumps(freeze,indent=2)+'\n')
        print(freeze,flush=True)
        rows=[]
        for batch,log in pool.map(experiment,product(Network.SCENARIOS,LOADS,TEST,[chosen])):
            rows.extend(batch)
            if log: write_csv(out/('example_'+batch[0]['scenario']+'.csv'),log)
            if len(rows)%900==0: print(len(rows),'test runs complete',flush=True)
    assert len(rows)==10800
    write_csv(out/'runs.csv',rows)
    print('C++ calls:',sum(r['cpp_calls'] for r in rows))


if __name__=='__main__':
    main()

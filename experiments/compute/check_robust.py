from smecsim.compute_robust import *
import csv
from math import isclose

old.load_cpp(str(Path(sys.argv[1]).resolve()))
runs=list(csv.DictReader(open('results/compute-us/runs.csv',encoding='utf-8-sig')))
tested=0
for r in runs:
    seed=int(r['seed'])
    if seed!=40: continue
    tasks=generate_tasks(CFG,float(r['load']),seed)
    net=Network(r['scenario'],seed,CFG.duration_ms)
    test=simulate(r['policy'],tasks,demands(tasks,seed,0),limits(seed,'fixed4'),net,Predictor(net,CFG))
    for field in ('arrived','on_time','late','dropped','expired','core_ms','wasted_core_ms',
                  'locally_rescuable_drops','cpp_calls','cold'):
        assert isclose(test[field],float(r[field]),abs_tol=1e-6),(field,r,test)
    tested+=1
assert tested==48
print('48 previous runs matched')
from smecsim.model import Task
tasks=[Task(i,0,1,100,36,1,'short') for i in range(4)]
net=Network('stable',50,CFG.duration_ms)
for arm in ARMS:
    logs=[]
    for truth in ([36]*4,[72]*4):
        log=[]
        simulate(arm,tasks,truth,[(0,4),(10,2)],net,Predictor(net,CFG),log)
        logs.append([(r['planned_cores'],r['estimate_us'],r['decision_ms']) for r in log])
    assert logs[0]==logs[1]
    log=[]
    simulate(arm,tasks,[36]*4,[(0,2),(5,4)],net,Predictor(net,CFG),log)
    assert [r['decision_ms'] for r in log]==[1,1,5,5]
    log=[]
    simulate(arm,tasks,[36]*4,[(0,3),(2,2)],net,Predictor(net,CFG),log)
    assert [r['decision_ms'] for r in log]==[1,1,1,37]
print('Blind dispatch, capacity increase and nonpreemptive drain checks passed')

from smecsim.joint import *
import csv
from math import isclose
old.load_cpp(str(Path(sys.argv[1]).resolve()))
pred=Prediction(40,20,60,0)
for name,backlog,value in [('point',0,40),('low',60,20),('adaptive',5,20),
                           ('adaptive',10,20),('adaptive',30,30),('adaptive',50,40),('adaptive',70,40)]:
    adjusted,_=forecast(pred,name,parameters((10,50)),backlog)
    assert adjusted.point==value and adjusted.high==60
assert old.NO_DROP.acceleration=='high' and old.NO_DROP.dropping is None
rdr=csv.DictReader(open('results/compute-robust/runs.csv',encoding='utf-8-sig'))
rows=[r for r in rdr if r['seed']=='50' and r['policy'] in ('History','Available')
      and ((r['cv']=='0.3' and r['capacity']=='dynamic') or (r['scenario']=='switch' and r['load']=='0.85'))]
for row in rows:
    tasks=generate_tasks(CFG,float(row['load']),50)
    net=Network(row['scenario'],50,CFG.duration_ms)
    arm='A' if row['policy']=='History' else 'B'
    _,got=simulate(arm,tasks,demands(tasks,50,float(row['cv'])),limits(50,row['capacity']),net,Predictor(net,CFG),CFG)
    for k in ('arrived','on_time','late','dropped','expired','core_ms','wasted_core_ms','locally_rescuable_drops','cpp_calls'):
        assert isclose(got[k],float(row[k]),abs_tol=1e-6),(k,got,row)
print('Compared',len(rows),'previous runs, threshold and High checks passed')

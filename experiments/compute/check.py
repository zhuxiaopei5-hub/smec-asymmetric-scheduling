"""Run from the project root with python3 -m experiments.compute.check LIBRARY."""
import csv
from pathlib import Path
import sys
from smecsim.compute_study import HistoryRule, KnownWorkRule, CFG, POINT, load_cpp
from smecsim.model import Prediction, Task

load_cpp(Path(sys.argv[1]).resolve())
pred = Prediction(20,10,35,0)
task = Task(0,0,0,100,40,1,'short')
for split in (False,True):
    h = HistoryRule(split)
    for i in range(10):
        sample=Task(i,0,0,100,40,1,'short')
        h(sample,0,pred,POINT,CFG,1,True,0)
    h.publish(39)
    assert not any(h.buffers.values())
    h.publish(40)
    assert sum(map(len,h.buffers.values()))==10
    assert not h(task,40,pred,POINT,CFG,1,True,0).drop
    assert h(task,40.01,pred,POINT,CFG,1,True,0).drop
    assert h(task,41,pred,POINT,CFG,2,True,0).drop == (not split)
    other=Task(20,0,0,100,40,1,'long')
    assert not h(other,41,pred,POINT,CFG,1,True,0).drop
assert KnownWorkRule(True)(task,50,pred,POINT,CFG,1,True,0).drop
assert not KnownWorkRule(False)(task,50,pred,POINT,CFG,1,True,0).drop
assert not KnownWorkRule(True)(task,50,pred,POINT,CFG,2,True,0).drop
print('Passed history timing, cold start, per-class, per-core, equality and dispatch checks')

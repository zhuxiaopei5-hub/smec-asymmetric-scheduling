"""Four paired compute-time estimates, using the frozen v0.2 EDF event loop."""
import argparse
from collections import defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
import ctypes
from dataclasses import asdict
from hashlib import sha256
import heapq
from itertools import product
import json
import multiprocessing
import os
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from . import model
from .__main__ import write_csv
from .model import Decision, Network, Policy, Predictor, Simulator, decide, generate_tasks
from .study import parameters, LOADS, POINT

ARMS = ('History', 'AlwaysTwo', 'Available', 'PerCoreHistory')
SEEDS = range(40, 50)
CFG = parameters((5, 30))
NO_DROP = Policy('ComputeOnly', 'high', None)
LIB = None


def load_cpp(path):
    # The upstream logger opens scheduler.log on load. Use an isolated directory.
    global LIB
    cwd = Path.cwd()
    with TemporaryDirectory() as tmp:
        try:
            os.chdir(tmp)
            Path('scheduler.log').symlink_to('/dev/null')
            LIB = ctypes.CDLL(str(path))
        finally:
            os.chdir(cwd)
    uint, micros = ctypes.c_uint, ctypes.c_longlong
    for name, args, result in [
        ('reset_history', [], None), ('observe', [uint, micros, micros], None),
        ('history_median', [uint], micros),
        ('admit_drop', [uint, uint, micros, micros, micros], ctypes.c_int),
    ]:
        fn = getattr(LIB, name)
        fn.argtypes, fn.restype = args, result


def budget_us(task, now, prediction):
    network = task.edge_arrival_ms-task.generated_ms + prediction.point*task.response_scale
    return (round(1000*task.slo_ms), round(1000*network), round(1000*(now-task.edge_arrival_ms)))


class KnownWorkRule:
    def __init__(self, available):
        self.available = available

    def __call__(self, task, now, prediction, policy, cfg, free_cores, under_pressure, backlog_ms):
        plan = decide(task, now, prediction, NO_DROP, cfg, free_cores, under_pressure, backlog_ms)
        if plan.drop or not under_pressure:
            return plan
        slo, net, wait = budget_us(task,now,prediction)
        speed = 1 if self.available and free_cores==1 else cfg.boost_speed
        if net + wait + round(1000*task.work_ms/speed) > slo:
            return Decision(True,0,'predicted_infeasible')
        return plan


class HistoryRule:
    """One instance per policy run. Publish measurements only after CPU completion."""
    def __init__(self, split):
        self.split = split
        self.pending = []
        self.buffers = defaultdict(lambda: deque(maxlen=10))
        self.log = {}
        self.calls = 0
        self.warmup = 0
        self.rounding = 0
        LIB.reset_history()

    def publish(self, now):
        while self.pending and self.pending[0][0] <= now:
            _, _, app, service, wait = heapq.heappop(self.pending)
            LIB.observe(app, service, wait)
            self.buffers[app].append(service)

    def __call__(self, task, now, prediction, policy, cfg, free_cores, under_pressure, backlog_ms):
        self.publish(now)
        # Tentative allocation uses the common High rule, before committing cores.
        plan = decide(task, now, prediction, NO_DROP, cfg, free_cores, under_pressure, backlog_ms)
        if plan.drop:
            return plan
        app = 1 if task.task_class == 'short' else 2
        if self.split:
            app = 10 * app + plan.cores
        samples = self.buffers[app]
        estimate = LIB.history_median(app)
        assert estimate == (int(median(samples)) if len(samples)==10 else 0)
        self.log[task.task_id] = (estimate/1000 if estimate else None, len(samples), plan.cores)
        slo_us, net_us, wait = budget_us(task,now,prediction)
        if under_pressure:
            self.calls += 1
            self.warmup += int(estimate == 0)
            drop = LIB.admit_drop(app,task.task_id,slo_us,net_us,wait)
            assert drop == int(estimate>0 and net_us+wait+estimate>slo_us)
            floating = estimate>0 and now+estimate/1000+prediction.point*task.response_scale>task.deadline_ms
            self.rounding += int(drop != floating)
            if drop:
                return Decision(True,0,'predicted_infeasible')
        duration = task.work_ms / (cfg.boost_speed if plan.cores==2 else 1)
        heapq.heappush(self.pending, (now+duration,len(self.log),app,round(1000*duration),wait))
        return plan


def evaluate(job):
    scenario,load,seed = job
    tasks = generate_tasks(CFG,load,seed)
    net = Network(scenario,seed,CFG.duration_ms)
    pred = Predictor(net,CFG)
    ids = dict(scenario=scenario,load=load,seed=seed,
               task_hash=sha256(repr(tasks).encode()).hexdigest(),
               probe_hash=sha256(repr(pred.snapshots).encode()).hexdigest())
    results, examples = [], []
    for arm in ARMS:
        if arm=='AlwaysTwo':
            rule = KnownWorkRule(False)
        elif arm=='Available':
            rule = KnownWorkRule(True)
        else:
            rule = HistoryRule(arm=='PerCoreHistory')
        sim = Simulator(CFG,tasks,net,pred,POINT)
        # As in v0.2's availability ablation, scope the rule to this worker/run.
        with patch.object(model,'decide',rule):
            metrics, rows = sim.run()
        assert len(rows)==len(tasks)==metrics['arrived']
        assert metrics['peak_busy_cores']<=CFG.cores and metrics['core_utilization']<=1.0000001
        assert all(r['prediction_available_ms']<=r['decision_ms'] for r in rows)
        assert abs(sum(r['core_ms'] for r in rows)-metrics['core_ms'])<.001
        metrics['policy'] = arm
        metrics.update(cpp_calls=getattr(rule,'calls',0),cold=getattr(rule,'warmup',0),
                       us_disagreements=getattr(rule,'rounding',0),
                       expired=sum(r['drop_reason']=='expired' for r in rows))
        for cores in [1,2]:
            sub = [r for r in rows if min(r['free_cores'],2)==cores]
            metrics[f'decisions_{cores}']=len(sub)
            metrics[f'late_{cores}']=sum(r['outcome']=='late' for r in sub)
        if isinstance(rule, HistoryRule):
            rule.publish(float('inf'))
            assert len(rule.log)==len(tasks)-metrics['expired']
        results.append(dict(**ids,**metrics))
        if (scenario,load,seed)==('switch',1.1,40):
            for r in rows:
                if isinstance(rule, HistoryRule):
                    p,n,k = rule.log.get(r['task_id'],(None,None,None))
                else:
                    n,k=None,None
                    p=r['work_ms']/(1 if arm=='Available' and r['free_cores']==1 else CFG.boost_speed)
                examples.append(dict(arm=arm,compute_estimate_ms=p,history_count=n,
                                     history_plan_cores=k,**r))
    return results,examples


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--library',type=Path,required=True)
    parser.add_argument('--output',type=Path,default=Path('results/compute-us'))
    parser.add_argument('--workers',type=int,default=6)
    args=parser.parse_args()
    out=args.output
    out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):
        raise FileExistsError(out)
    library=args.library.resolve(strict=True)
    src=Path('../smec-reproduction/edge-manager-main/src')
    paths=[*Path('smecsim').glob('*.py'),*Path('experiments/compute').glob('*'),
           *src.glob('*.cpp'),*src.glob('*.h')]
    manifest=dict(arms=ARMS,seeds=list(SEEDS),loads=LOADS,scenarios=Network.SCENARIOS,
                  config=asdict(CFG),network_policy=asdict(POINT),python=sys.version,
                  primary='Available minus History, macro mean of within-seed paired differences',
                  compiled_sha256=sha256(library.read_bytes()).hexdigest(),
                  source_sha256={str(p):sha256(p.read_bytes()).hexdigest() for p in paths if p.is_file()})
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    raw=[]
    with ProcessPoolExecutor(max_workers=args.workers,mp_context=multiprocessing.get_context('fork'),
                             initializer=load_cpp,initargs=(library,)) as pool:
        for batch,example in pool.map(evaluate,product(Network.SCENARIOS,LOADS,SEEDS)):
            raw.extend(batch)
            if example:
                write_csv(out/'example.csv',example)
    write_csv(out/'runs.csv',raw)
    print(len(raw),'runs;',sum(r['cpp_calls'] for r in raw),'SMEC calls;',
          sum(r['us_disagreements'] for r in raw),'microsecond boundary discrepancies')


if __name__=='__main__':
    main()

"""Paired one-decision interventions on the frozen High-Point trajectory."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from collections import defaultdict
from functools import lru_cache
import heapq
import json
import multiprocessing
from itertools import product
from pathlib import Path
from statistics import mean

from .model import Network, Predictor, Simulator, decide, generate_tasks, ADAPTIVE
from .study import POINT, LOW, LOADS, TEST, parameters
from .__main__ import write_csv, bootstrap_ci


def group(b, lo, hi):
    if b < lo:
        return 'low'
    if b > hi:
        return 'high'
    return 'transition'


class Replay:
    """Downlinks are exogenous and nonblocking; only CPU completions affect dispatch."""
    def __init__(self, tasks, network, predictor, cfg):
        self.cfg, self.predictor = cfg, predictor
        self.tasks = tasks
        self.arrivals = sorted(tasks, key=lambda t:t.edge_arrival_ms)
        self.delay = lru_cache(maxsize=65536)(network.downlink)
        self.reference = {}
        self.snapshots = []

    def simulate(self, snapshot=None):
        if snapshot is None:
            now, cursor, queued, running = 0., 0, [], []
        else:
            now, cursor, ready, occupied = snapshot
            queued, running = list(ready), list(occupied)
        outcomes = {}
        while True:
            while running and running[0][0] <= now:
                heapq.heappop(running)
            while cursor < len(self.arrivals) and self.arrivals[cursor].edge_arrival_ms <= now:
                t = self.arrivals[cursor]
                heapq.heappush(queued, (t.deadline_ms, t.task_id))
                cursor += 1
            free = self.cfg.cores - sum(k for _,k in running)
            while queued and free:
                # Equal state and time imply an identical suffix under the same policy.
                key = (now, cursor, tuple(queued), tuple(running))
                if snapshot is not None and outcomes and key in self.reference:
                    return outcomes
                if snapshot is None:
                    self.reference[key] = True
                _, tid = heapq.heappop(queued)
                t = self.tasks[tid]
                pred = self.predictor.at(now)
                b = sum(self.tasks[j].work_ms for _,j in queued) / self.cfg.cores
                pressure = bool(queued or running)
                action = LOW if snapshot is not None and not outcomes else POINT
                result = decide(t, now, pred, action, self.cfg, free, pressure, b)
                if snapshot is None and result.drop and result.reason != 'expired':
                    if not decide(t,now,pred,LOW,self.cfg,free,pressure,b).drop:
                        adaptive = decide(t,now,pred,ADAPTIVE,self.cfg,free,pressure,b)
                        self.snapshots.append((key, tid, b, not adaptive.drop, free))
                if result.drop:
                    outcomes[tid] = False
                else:
                    end = now + t.work_ms / (self.cfg.boost_speed if result.cores==2 else 1)
                    heapq.heappush(running, (end,result.cores))
                    free -= result.cores
                    outcomes[tid] = end + self.delay(end,t.response_scale) <= t.deadline_ms
            if not queued and cursor == len(self.arrivals):
                return outcomes
            next_arrival = self.arrivals[cursor].edge_arrival_ms if cursor<len(self.arrivals) else float('inf')
            now = min(next_arrival, running[0][0] if running else float('inf'))


def analyze(job):
    scenario, load, seed, bounds = job
    cfg = parameters(bounds)
    tasks = generate_tasks(cfg, load, seed)
    network = Network(scenario, seed, cfg.duration_ms)
    pred = Predictor(network,cfg)
    baseline = Simulator(cfg,tasks,network,pred,POINT)
    _, records = baseline.run()
    replay = Replay(tasks,network,pred,cfg)
    reference = replay.simulate()
    assert reference == {r['task_id']:r['outcome']=='on_time' for r in records}
    rows = []
    for index,(state,tid,b,adaptive_keep,free) in enumerate(replay.snapshots):
        rec = records[tid]
        assert rec['drop_ms']==state[0] and rec['backlog_ms']==b
        kept = replay.simulate(state)
        if index==len(replay.snapshots)//2:
            # Verify the accelerated replay against a full rerun from time zero.
            _, check = baseline.run(keep_once=tid)
            assert all(kept.get(i,reference[i])==(r['outcome']=='on_time') for i,r in enumerate(check))
        rescued = int(kept[tid])
        losses = sum(reference[j] and not ok for j,ok in kept.items())
        other = sum(ok and not reference[j] for j,ok in kept.items() if j!=tid)
        rows.append(dict(scenario=scenario,load=load,seed=seed,task=tid,time_ms=state[0],
                         backlog_ms=b,free_cores=free,task_class=rec['task_class'],
                         frozen_group=group(b,*bounds),ppt_group=group(b,10,50),
                         adaptive_keep=int(adaptive_keep),rescued=rescued,other_gains=other,
                         lost=losses,net=rescued+other-losses))
    return rows


def summarize_cases(rows):
    results = []
    for field in ('frozen_group','ppt_group','adaptive_keep','free_cores','load','scenario'):
        groups = defaultdict(list)
        for r in rows:
            groups[r[field]].append(r)
        for label, cases in sorted(groups.items()):
            totals = {k:sum(r[k] for r in cases) for k in ('rescued','lost','other_gains','net')}
            byseed = defaultdict(list)
            for r in cases:
                byseed[r['seed']].append(r['net'])
            effects = [mean(x) for x in byseed.values()]
            lo, hi = bootstrap_ci(effects)
            results.append(dict(group=field,value=label,events=len(cases),**totals,
                                net_per_case=totals['net']/len(cases),seed_count=len(effects),
                                seed_mean=mean(effects),seed_lo=lo,seed_hi=hi))
    return results


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=Path('results/v0.2'))
    parser.add_argument('--workers',type=int,default=6)
    args = parser.parse_args()
    dest = args.output/'replay'
    dest.mkdir(parents=True,exist_ok=True)
    if any(dest.iterdir()):
        raise FileExistsError(dest)
    bounds = json.loads((args.output/'freeze.json').read_text())['selected']
    rows = []
    with ProcessPoolExecutor(max_workers=args.workers,mp_context=multiprocessing.get_context('fork')) as pool:
        for batch in pool.map(analyze, product(Network.SCENARIOS, LOADS, TEST, [bounds])):
            rows.extend(batch)
    write_csv(dest/'cases.csv',rows)
    write_csv(dest/'groups.csv',summarize_cases(rows))
    print(len(rows),'paired interventions')

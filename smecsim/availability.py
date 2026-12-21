"""Exploratory paired ablation on fresh seeds, after the v0.2 replay."""
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from itertools import product
import argparse
import json
import multiprocessing
from pathlib import Path
from unittest.mock import patch

from . import model
from .model import ADAPTIVE, Network, Predictor, Simulator, generate_tasks, decide, drop_estimate, Decision
from .study import LOADS, POINT, parameters
from .__main__ import write_csv


def dispatch(task, now, prediction, policy, cfg, free_cores, under_pressure, backlog_ms):
    # Nonpreemptive: a request dispatched on one core cannot acquire another later.
    if free_cores == 1 and under_pressure and now < task.deadline_ms:
        _, delay = drop_estimate(policy,prediction,task.response_scale,cfg,backlog_ms)
        if now + task.work_ms + delay > task.deadline_ms:
            return Decision(True,0,'single_core_infeasible')
    return decide(task,now,prediction,policy,cfg,free_cores,under_pressure,backlog_ms)


def evaluate(job):
    scenario, load, seed, bounds = job
    cfg = parameters(bounds)
    network = Network(scenario, seed, cfg.duration_ms)
    tasks = generate_tasks(cfg, load, seed)
    pred = Predictor(network, cfg)
    out = []
    for policy, rule in product((POINT, ADAPTIVE), (decide, dispatch)):
        sim = Simulator(cfg,tasks,network,pred,policy)
        with patch.object(model,'decide',rule):
            metrics, rows = sim.run()
        out.append(dict(scenario=scenario,load=load,seed=seed,
                        available_only=rule is dispatch,**metrics))
    return out


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=Path('results/v0.2'))
    args = parser.parse_args()
    folder = args.output/'availability'
    folder.mkdir(parents=True,exist_ok=True)
    if any(folder.iterdir()):
        raise FileExistsError(folder)
    bounds = json.loads((args.output/'freeze.json').read_text())['selected']
    jobs = product(Network.SCENARIOS, LOADS, range(30,40), [bounds])
    with ProcessPoolExecutor(max_workers=6,mp_context=multiprocessing.get_context('fork')) as pool:
        rows = [row for batch in pool.map(evaluate, jobs) for row in batch]
    print(len(rows),'availability runs')
    write_csv(folder/'runs.csv', rows)

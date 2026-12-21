"""Development, frozen evaluation and single-factor checks for the course model."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from hashlib import sha256
from itertools import product
import json
import multiprocessing
from pathlib import Path
from statistics import mean
import sys

from .model import Config, Network, Predictor, Simulator, generate_tasks, POLICIES, ADAPTIVE
from .__main__ import write_csv, summarize, bootstrap_ci

THRESHOLDS = ((5, 30), (10, 50), (20, 80))
LOADS = (.55, .85, 1.10)
MAIN = tuple(p for p in POLICIES if p.name in ('EDF','Point-Point','High-Point','High-Low')) + (ADAPTIVE,)
POINT = MAIN[2]
LOW = MAIN[3]
DEV = range(10, 15)
TEST = range(20, 30)


def parameters(bounds, seconds=60):
    return Config(duration_ms=seconds*1000, ordered_estimates=True,
                  backlog_low_ms=bounds[0], backlog_high_ms=bounds[1])


def trial(args):
    mode, scenario, load, seed, bounds = args
    cfg = parameters(bounds, 10 if mode == 'dev' else 60)
    tasks = generate_tasks(cfg, load, seed)
    network = Network(scenario, seed, cfg.duration_ms)
    base = dict(scenario=scenario, load=load, seed=seed,
                tasks_sha256=sha256(repr(tasks).encode()).hexdigest())
    if mode == 'dev':
        configurations = [(parameters(pair, 10), [ADAPTIVE]) for pair in THRESHOLDS]
    elif mode == 'main':
        configurations = [(cfg, MAIN)]
    else:
        configurations = [(replace(cfg, feedback_delay_ms=d), [POINT, ADAPTIVE]) for d in (0,50)]
        configurations += [(replace(cfg, boost_speed=v), [POINT, ADAPTIVE]) for v in (1.2,1.9)]
        configurations += [(parameters(pair), [ADAPTIVE]) for pair in THRESHOLDS if pair != bounds]
    raw, trace = [], []
    for conf, policies in configurations:
        predictor = Predictor(network, conf)
        for policy in policies:
            metrics, rows = Simulator(conf, tasks, network, predictor, policy).run()
            assert metrics['arrived'] == len(tasks)
            assert metrics['peak_busy_cores'] <= conf.cores
            assert all(r['prediction_available_ms'] <= r['decision_ms'] for r in rows)
            assert abs(sum(r['core_ms'] for r in rows) - metrics['core_ms']) < .001
            raw.append(dict(**base, b_low=conf.backlog_low_ms, b_high=conf.backlog_high_ms,
                            delay=conf.feedback_delay_ms, speed=conf.boost_speed,
                            expired=sum(r['drop_reason']=='expired' for r in rows), **metrics))
            if mode == 'main' and seed == TEST.start and load == .85 and scenario=='switch':
                trace.extend(dict(policy=policy.name, **r) for r in rows)
    return raw, trace


def paired(raw):
    index = {(r['scenario'], r['load'], r['seed'], r['policy']): r for r in raw}
    pairs = []
    for scenario, load, policy in product(Network.SCENARIOS, LOADS, MAIN[:-1]):
        changes = []
        for seed in TEST:
            a = index[scenario,load,seed,ADAPTIVE.name]
            b = index[scenario,load,seed,policy.name]
            assert a['tasks_sha256'] == b['tasks_sha256']
            changes.append((a['on_time_rate'] - b['on_time_rate'])*100)
        lo, hi = bootstrap_ci(changes)
        pairs.append(dict(scenario=scenario,load=load,baseline=policy.name,
                          delta_pp=mean(changes),lo_pp=lo,hi_pp=hi,
                          wins=sum(v>0 for v in changes),ties=changes.count(0)))
    return pairs


def run_batch(mode, out, workers):
    freeze = out/'freeze.json'
    sources = {p.name:sha256(p.read_bytes()).hexdigest()
               for p in Path(__file__).parent.glob('*.py') if p.name in ('study.py','__main__.py','model.py')}
    if mode=='dev':
        bounds = THRESHOLDS[1]
        seeds = DEV
    else:
        saved = json.loads(freeze.read_text())
        assert saved['sources'] == sources, 'Frozen experiment code has changed'
        bounds = tuple(saved['selected'])
        seeds = TEST
    dest = out/mode
    dest.mkdir(parents=True, exist_ok=True)
    if any(dest.iterdir()):
        raise FileExistsError(dest)
    jobs = list(product([mode], Network.SCENARIOS, LOADS, seeds, [bounds]))
    raw = []
    with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context('fork')) as pool:
        for batch, trace in pool.map(trial, jobs):
            raw.extend(batch)
            if trace:
                write_csv(dest/'task_trace.csv', trace)
    write_csv(dest/'runs.csv', raw)
    if mode=='dev':
        scores = []
        for pair in THRESHOLDS:
            values = [r['on_time_rate'] for r in raw if (r['b_low'],r['b_high'])==pair]
            scores.append((mean(values),pair))
        bounds = max(scores, key=lambda entry:entry[0])[1]
        with freeze.open('x') as stream:
            json.dump(dict(selected=bounds, dev_scores=scores, dev_seeds=list(DEV), test_seeds=list(TEST),
                           rule='Highest mean on-time rate across 60 paired development inputs, first on tie',
                           sources=sources, python=sys.version, config=asdict(parameters(bounds)),
                           loads=LOADS, scenarios=Network.SCENARIOS),stream,indent=2)
        print('Development:',scores,'freeze:',bounds)
    if mode=='main':
        write_csv(dest/'summary.csv',summarize(raw))
        write_csv(dest/'paired.csv',paired(raw))
    print(mode,len(raw),'runs',sum(r['arrived'] for r in raw),'requests with repetitions')


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=['dev','main','sensitivity'])
    parser.add_argument('--output',type=Path,default=Path('results/v0.2'))
    parser.add_argument('--workers',type=int,default=6)
    args = parser.parse_args()
    run_batch(args.mode, args.output, args.workers)

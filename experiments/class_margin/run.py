"""Class-specific margin test. Only the feasibility margin changes."""
from experiments.adaptive.run import (data, regime, name, run, ROUTES, LOADS, PHASES,
    BLOCK, WIRE, OUTCOMES, write_csv, filehash, digest)
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path
import argparse, json

ARMS=('base','margin','adaptive','split','class')
SEEDS=tuple(range(190,195))
SWITCH=tuple(range(200,208))

def grid():
    yield from product(['main'],SEEDS,LOADS,ROUTES,ARMS)
    yield from product(['switch'],SWITCH,[0.],ROUTES,ARMS)

def regime(t,s,r):
    return PHASES[(int(t//BLOCK)+s+r)%4]

def main():
    a=argparse.ArgumentParser()
    for k in ('source','binary','output'):a.add_argument('--'+k,type=Path,required=True)
    a.add_argument('--workers',type=int,default=16)
    args=a.parse_args()
    out=args.output
    out.mkdir(parents=True,exist_ok=False)
    (out/'tasks').mkdir()
    files=[Path('experiments/class_margin')/k for k in ('run.py','build.sh','decision.h','loop.patch')]
    files+=list(map(Path,['experiments/adaptive/run.py','experiments/closed/run.py','experiments/closed/loop.cc','smecsim/vehicle.py',
                          'smecsim/model.py','smecsim/compute_robust.py']))
    trials=list(grid())
    config=dict(primary='main: class exceeds both base and margin on mean SLO across equal-weight routes, loads and seeds',
                protection='class short SLO >= margin short SLO in main and switch separately',
                stability='switch: class beats base and margin on each of the 8 per-seed route means',
                
                secondary='check both task classes, each phase, per-run wins and fixed split 6%/18%',
                seeds=SEEDS,switch_seeds=SWITCH,routes=ROUTES,loads=LOADS,arms=ARMS,main_cv=.30,
                block_ms=BLOCK,phases=PHASES,wire_ms=WIRE,radio='wide',n=len(trials),
                rule='h=min(.15,.4*completed_class_cv)*min(1,other_waiting_nominal_ms/capacity/50); short=min(.12,h); long=.12+h',
                code={str(f):filehash(f) for f in files},binary=filehash(args.binary),
                input_manifest=filehash(args.source/'manifest.json'))
    (out/'manifest.json').write_text(json.dumps(config,indent=2)+'\n')
    rows=[]
    with ThreadPoolExecutor(args.workers) as pool:
        for row in pool.map(lambda trial:run(args,trial),trials):
            rows.append(row)
            if len(rows)%30==0:
                print(len(rows),'of',len(trials),flush=True)
                write_csv(out/'runs.csv',rows)
    write_csv(out/'runs.csv',rows)
if __name__=='__main__':main()

"""Exploratory hold-out comparison. Keep the baseline acceleration rule."""
from ..run import (run, ROUTES, LOADS, filehash, write_csv, product, ThreadPoolExecutor,
                   argparse, Path, json)
SEEDS=(160,161,162)
ARMS=('base','strict','margin')
def main():
    a=argparse.ArgumentParser()
    for k in ('source','binary','output'):a.add_argument('--'+k,type=Path,required=True)
    a.add_argument('--workers',type=int,default=12)
    args=a.parse_args()
    out=args.output
    out.mkdir(parents=True,exist_ok=False)
    (out/'tasks').mkdir()
    files=[Path('experiments/probability')/k for k in ('run.py','decision.h','loop.patch','strict/threshold.patch','strict/run.py','strict/build.sh')]
    files+=list(map(Path,['experiments/closed/run.py','experiments/closed/loop.cc','smecsim/vehicle.py','smecsim/model.py','smecsim/compute_robust.py']))
    trials=list(product(['main'],SEEDS,LOADS,ROUTES,ARMS))
    config=dict(primary='exploratory: strict vs base and margin, baseline boost, matched warm-up',
                seeds=SEEDS,routes=ROUTES,loads=LOADS,arms=ARMS,cases={'main':(.30,8)},probability=0.70,margin=1.12,
                radio='wide',n=len(trials),code={str(f):filehash(f) for f in files},binary=filehash(args.binary),
                input_manifest=filehash(args.source/'manifest.json'))
    (out/'manifest.json').write_text(json.dumps(config,indent=2)+'\n')
    rows=[]
    with ThreadPoolExecutor(args.workers) as pool:
        for row in pool.map(lambda trial:run(args,trial),trials):
            rows.append(row)
            if len(rows)%18==0:
                print(len(rows),'of',len(trials),flush=True)
                write_csv(out/'runs.csv',rows)
    write_csv(out/'runs.csv',rows)
if __name__=='__main__':main()

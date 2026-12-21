"""Paired online MCS selection. ns-3 run IDs are shared across all three policies."""
import argparse,csv,json,subprocess,shutil
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path
from experiments.mobility.radio import directory,filehash,ROUTES
from smecsim.__main__ import write_csv
SEEDS=tuple(range(120,140))
MODES=(2,7,0)
SPEEDS=(1.,.75,1.25)
def generate(args):
    root=args.output
    root.mkdir(parents=True,exist_ok=False)
    source=args.source
    prev=json.loads((source/'manifest.json').read_text())
    meta=dict(sources=prev['sources'],seeds=SEEDS,speeds=SPEEDS,mcs=MODES,ns3='3.47',binary=filehash(args.binary),
              code=filehash(Path(__file__).with_name('rate.cc')),script=filehash(Path(__file__)),
              dynamic='0 starts at 2. Both prior bursts must finish. Enter 7 at -63 dBm, hold until below -65 dBm.',
              primary='original speed, E, 8 ms extra each direction, route/load macro average, paired by seed')
    traces={}
    for v,r in product(SPEEDS,ROUTES):
        p=root/f'R{r}_x{v:g}.csv'
        shutil.copyfile(source/p.name,p)
        with p.open(encoding='utf-8-sig') as f:
            traces[r,v]=''.join(f"{row['gain_db']} {row['distance_m']}\n" for row in csv.DictReader(f))
        for m in MODES: (root/directory(r,v,m)).mkdir()
    meta['inputs']={f.name:filehash(f) for f in root.glob('*.csv')}
    (root/'manifest.json').write_text(json.dumps(meta,indent=2)+'\n')
    def run(job):
        v,s,r,m=job
        target=root/directory(r,v,m)/f'{s}.txt'
        raw=traces[r,v]
        result=subprocess.run([str(args.binary.resolve()),str(s),str(m)],input=raw,capture_output=True,text=True,check=True)
        lines=result.stdout.splitlines()
        assert len(lines)==raw.count('\n')
        for ln in lines:
            d,u,dn,un,rate,rssi,t2,t7=map(float,ln.split())
            assert (d>0)==(dn==24) and (u>0)==(un==36) and rate in [2,7]
            assert not m or rate==m
        part=target.with_suffix('.part')
        part.write_text(result.stdout)
        part.rename(target)
        return dict(file=str(target.relative_to(root)),digest=filehash(target),slots=len(lines))
    records=[]
    with ThreadPoolExecutor(args.workers) as pool:
        for row in pool.map(run,product(SPEEDS,SEEDS,ROUTES,MODES)):
            records.append(row)
            if len(records)%90==0: print(len(records),'of 1080',flush=True)
            if len(records)%360==0: write_csv(root/'checksums.csv',records)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for name in ['source','binary','output']: p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--workers',type=int,default=16)
    generate(p.parse_args())

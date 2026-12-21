"""Equal weights across routes and loads. Resample seeds jointly across settings."""
import csv,json,sys
from itertools import product
from pathlib import Path
import numpy as np
from .run import ROUTES,SEEDS,MODES,SPEEDS,filehash,directory,write_csv
from smecsim.vehicle import ARMS,LOADS
def read(p):
    with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def main():
    radio,out=map(Path,sys.argv[1:3])
    interim='--primary' in sys.argv
    speeds=[1.] if interim else SPEEDS
    manifest=json.loads((out/'manifest.json').read_text())
    assert filehash(radio/'manifest.json')==manifest['radio']
    for f,h in manifest['source'].items():assert filehash(Path(f))==h
    meta=json.loads((radio/'manifest.json').read_text())
    for f,h in meta['inputs'].items():assert filehash(radio/f)==h
    checks={r['file']:r['digest'] for r in read(radio/'checksums.csv')}
    for k,h in checks.items():assert filehash(radio/k)==h
    data={}
    for row in read(out/('x1.csv' if interim else 'runs.csv')):
        v,r,s,m,l,a=float(row['speed']),int(row['route']),int(row['seed']),int(row['mcs']),float(row['load']),row['arm']
        key=v,r,l,s,m,a
        assert key not in data
        assert checks[directory(r,v,m)+f'/{s}.txt']==row['radio_hash']
        assert int(row['generated'])==sum(int(row[k]) for k in ['on_time','ul_failed','dl_failed','late_received','edge_dropped'])
        data[key]=row
    cells=list(product(ROUTES,LOADS))
    assert len(data)==5400*len(speeds)
    for v,(r,l),s in product(speeds,cells,SEEDS):
        rows=[data[v,r,l,s,m,a] for m,a in product(MODES,ARMS)]
        for k in ('task_hash','generated','capacity_hash','duration_ms'):
            assert len({r[k] for r in rows})==1
    groups={'all':cells}
    for l in LOADS:groups[f'load{l}']=[c for c in cells if c[1]==l]
    for r in ROUTES:groups[f'R{r}']=[c for c in cells if c[0]==r]
    for r,l in cells:groups[f'R{r}/{l}']=[(r,l)]
    idx=np.random.default_rng(821).integers(0,len(SEEDS),(10000,len(SEEDS)))
    def ci(d):
        lower,upper=np.percentile(d[idx].mean(axis=1),[2.5,97.5])
        return dict(delta_pp=d.mean(),lower=lower,upper=upper,wins=int((d>0).sum()),ties=int((d==0).sum()))
    fields=['slo_pct','ul_failed_pct','edge_drop_pct','dl_failed_pct','late_received_pct','waste_pct',
            'core_ms_per_generated','ul_ok_ms','dl_ok_ms','desired7_pct','tx7_pct','switches','tx_frames_per_slot']
    means,paired,seeds=[],[],[]
    for v,a in product(speeds,ARMS):
        for g,subset in groups.items():
            desc=dict(speed=v,arm=a,group=g)
            bymode={}
            for m in MODES:
                blocks=[[data[v,r,l,s,m,a] for r,l in subset] for s in SEEDS]
                obs=np.array([[[float(row[k]) for k in fields] for row in b] for b in blocks])
                bymode[m]=obs[:,:,0].mean(axis=1)
                counts={k:sum(int(row[k]) for b in blocks for row in b) for k in ('generated','on_time','ul_failed','dl_failed','late_received','edge_dropped')}
                means.append(dict(**desc,mode=m,**dict(zip(fields,obs.mean(axis=(0,1)))),**counts))
            for m in (2,7):
                d=bymode[0]-bymode[m]
                paired.append(dict(**desc,baseline=m,**ci(d)))
                if g=='all':
                    seeds.extend(dict(**desc,baseline=m,seed=s,delta_pp=x) for s,x in zip(SEEDS,d))
    for name,records in [('averages',means),('paired',paired),('seeds',seeds)]:
        write_csv(out/(name+('_primary' if interim else '')+'.csv'),records)
    print('Checked',len(data),'runs')
    for r in means:
        if r['group']=='all' and r['arm']=='E':
            print(r['speed'],r['mode'],*(round(float(r[f]),4) for f in fields),r['generated'],r['on_time'])
    for r in paired:
        if r['group']=='all' and (r['arm']=='E' or r['speed']==1.) or (r['arm']=='E' and r['speed']==1. and '/' not in r['group']):
            print(r['speed'],r['arm'],r['group'],r['baseline'],*(round(float(r[f]),5) for f in ('delta_pp','lower','upper','wins')))
if __name__=='__main__':main()

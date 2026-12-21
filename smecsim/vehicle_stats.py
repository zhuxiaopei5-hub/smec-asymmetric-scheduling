"""Route-by-load macro averages, bootstrapping whole paired seeds."""
import numpy as np
from itertools import product
from pathlib import Path
import csv,json,sys
from .vehicle import (ROUTES,LOADS,SEEDS,PROFILES,PRIMARY,ARMS,filehash,write_csv,directory)

def read(path):
    with path.open(encoding='utf-8-sig') as f: return list(csv.DictReader(f))
def main():
    radio,out=map(Path,sys.argv[1:3])
    meta=json.loads((out/'manifest.json').read_text())
    assert meta['radio_manifest']==filehash(radio/'manifest.json')
    for f,h in meta['source'].items(): assert filehash(Path(f))==h
    hashes={r['file']:r['digest'] for r in read(radio/'checksums.csv')}
    assert len(hashes)==720
    for p,h in hashes.items():assert filehash(radio/p)==h
    db={}
    for row in read(out/'runs.csv'):
        v,m,fixed,r,l,i,a=float(row['speed']),int(row['mcs']),int(row['fixed']),int(row['route']),float(row['load']),int(row['seed']),row['arm']
        key=((v,m,fixed),r,l,i,a)
        assert key not in db
        db[key]=row
        assert hashes[directory(r,v,m)+f'/{i}.txt']==row['radio_hash']
        assert sum(int(row[k]) for k in ('on_time','ul_failed','edge_dropped','dl_failed','late_received'))==int(row['generated'])
    assert len(db)==14400
    cells=list(product(ROUTES,LOADS))
    for p,(r,l),i in product(PROFILES,cells,SEEDS):
        b=[db[p,r,l,i,a] for a in ARMS]
        for k in ['generated','edge_hash','task_hash','capacity_hash','feedback_hash','radio_hash','ul_failed']:
            assert len({row[k] for row in b})==1
        assert int(b[-1]['gain_vs_B'])-int(b[-1]['loss_vs_B'])==int(b[-1]['on_time'])-int(b[1]['on_time'])
    fields=['slo_pct','ul_failed_pct','edge_drop_pct','dl_failed_pct','late_received_pct',
            'waste_pct','core_ms_per_generated','mean_kmh','site_changes','ul_timeout','dl_timeout']
    draws=np.random.default_rng(762).integers(0,len(SEEDS),(10000,len(SEEDS)))
    def ci(d):
        lo,hi=np.percentile(d[draws].mean(axis=1),[2.5,97.5])
        return dict(pp=d.mean(),lower=lo,upper=hi,positive=(d>0).sum(),ties=(d==0).sum())
    groups={'all':cells}
    for l in LOADS:groups[f'load{l}']=[c for c in cells if c[1]==l]
    for r in ROUTES:groups[f'R{r}']=[c for c in cells if c[0]==r]
    for r,l in cells: groups[f'R{r}/{l}']=[(r,l)]
    means,paired,seeds,controls=[],[],[],[]
    overall={}
    for p in PROFILES:
        for g,cs in groups.items():
            lab=dict(speed=p[0],mcs=p[1],fixed=p[2],group=g)
            scores={}
            for a in ARMS:
                batches=[[db[p,r,l,i,a] for r,l in cs] for i in SEEDS]
                obs=np.array([[[float(row[f]) for f in fields] for row in b] for b in batches])
                scores[a]=obs[:,:,0].mean(axis=1)
                totals={k:sum(int(row[k]) for b in batches for row in b) for k in ['generated','on_time','gain_vs_B','loss_vs_B']}
                means.append(dict(**lab,arm=a,**dict(zip(fields,obs.mean(axis=(0,1)))),**totals))
            if g=='all':overall[p]=scores
            for a,b in ['EA','EB','BA','CA','ED','DB']:
                d=scores[a]-scores[b]
                paired.append(dict(**lab,comparison=a+'-'+b,**ci(d)))
                if g=='all':
                    seeds.extend(dict(**lab,comparison=a+'-'+b,seed=s,pp=v) for s,v in zip(SEEDS,d))
    ref=overall[PRIMARY]
    for p,sc in overall.items():
        for k in ('E','E-A','E-B'):
            def score(t): return t['E'] if k=='E' else t['E']-t[k[-1]]
            controls.append(dict(speed=p[0],mcs=p[1],fixed=p[2],vs_primary=k,**ci(score(sc)-score(ref))))
    for k,records in [('averages',means),('paired',paired),('seeds',seeds),('vs_primary',controls)]:
        write_csv(out/(k+'.csv'),records)
    print('checked',len(db),'runs, C++ calls',sum(int(r['cpp_calls']) for r in db.values()))
    for r in means:
        if (r['speed'],r['mcs'],r['fixed'])==PRIMARY and (r['group']=='all' or (r['arm']=='E' and '/' not in r['group'])):
            print(r['group'],r['arm'],*(round(r[f],4) for f in fields),r['generated'],r['on_time'],r['gain_vs_B'],r['loss_vs_B'])
    for r in paired:
        p=(r['speed'],r['mcs'],r['fixed'])
        if (r['comparison'] in ['E-A','E-B'] and (r['group']=='all' or (p==PRIMARY and '/' not in r['group']))) or (p==PRIMARY and r['group']=='all'):
            print(*p,r['group'],r['comparison'],*(round(float(r[f]),5) for f in ['pp','lower','upper','positive']))
if __name__=='__main__':main()

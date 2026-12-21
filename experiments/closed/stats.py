"""Compare whole policies on the same generated traffic. Signs and ranges over seeds."""
import gzip,sys,json,csv
from statistics import mean
from itertools import product
from pathlib import Path
from .run import POLICIES,LOADS,SEEDS,ROUTES,OUTCOMES,write_csv,digest,filehash

def analyze(out):
    manifest=json.loads((out/'manifest.json').read_text())
    for path,sha in manifest['code'].items():assert filehash(Path(path))==sha
    with (out/'runs.csv').open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
    assert len(rows)==len(SEEDS)*len(ROUTES)*len(LOADS)*len(POLICIES)
    db={}
    for row in rows:
        s,r,l,p=int(row['seed']),int(row['route']),float(row['load']),row['policy']
        key=(s,r,l,p)
        assert key not in db
        name=f'R{r}_load{l}_seed{s}_{p}.txt.gz'
        with gzip.open(out/'tasks'/name,'rt') as f: text=f.read()
        assert digest(text)==row['output']
        results=[x.split()[0] for x in text.splitlines()[1:]]
        for k in OUTCOMES:assert results.count(k)==int(row[k])
        n=len(results)
        assert int(row['generated'])==n
        assert abs(100*results.count('ok')/n-float(row['slo']))<1e-7
        obs={k:100*int(row[k])/n for k in OUTCOMES}
        obs.update(core_ms=float(row['core_ms'])/n,tx_per_req=float(row['tx'])/n,
                   via7=100*float(row['tx7'])/float(row['tx']),
                   air_loss=obs['ul_fail']+obs['dl_fail'],radio_expire=obs['ul_expire']+obs['dl_expire'],
                   requests=n,timely=results.count('ok'),raw=results,sha=row['inputs'])
        db[key]=obs
    matched=[]
    for s,r,l in product(SEEDS,ROUTES,LOADS):
        cross=db[s,r,l,'cross']
        for p in POLICIES:
            if p=='cross':continue
            cur=db[s,r,l,p]
            assert cur['sha']==cross['sha']
            wins=sum(a=='ok' and b!='ok' for a,b in zip(cross['raw'],cur['raw']))
            loss=sum(a!='ok' and b=='ok' for a,b in zip(cross['raw'],cur['raw']))
            assert wins-loss==cross['timely']-cur['timely']
            matched.append(dict(seed=s,route=r,load=l,baseline=p,cross_only=wins,other_only=loss,net=wins-loss))
    cells=list(product(ROUTES,LOADS))
    groups={'all':cells}
    for r in ROUTES:groups[f'R{r}']=[x for x in cells if x[0]==r]
    for l in LOADS:groups[f'load{l}']=[x for x in cells if x[1]==l]
    for r,l in cells:groups[f'R{r}/{l}']=[(r,l)]
    aggregates,paired,byseed=[],[],[]
    for label,subset in groups.items():
        scores={}
        for p in POLICIES:
            per=[[db[s,r,l,p] for r,l in subset] for s in SEEDS]
            scores[p]=[mean(q['ok'] for q in block) for block in per]
            flat=[q for block in per for q in block]
            metrics={k:mean(q[k] for q in flat) for k in flat[0] if k not in ('raw','sha','requests','timely')}
            aggregates.append(dict(group=label,policy=p,**metrics,requests=sum(q['requests'] for q in flat),timely=sum(q['timely'] for q in flat)))
        for a,b in [('cross','radio'),('cross','deadline'),('cross','wide'),('cross','ideal'),('wide','radio'),('ideal','radio')]:
            diff=[v-w for v,w in zip(scores[a],scores[b])]
            k=dict(group=label,policy=a,baseline=b)
            paired.append(dict(**k,pp=mean(diff),lowest=min(diff),highest=max(diff),wins=sum(d>0 for d in diff),ties=sum(d==0 for d in diff)))
            byseed.extend(dict(**k,seed=s,pp=d) for s,d in zip(SEEDS,diff))
    for name,x in [('means',aggregates),('paired',paired),('seeds',byseed),('matched',matched)]:write_csv(out/(name+'.csv'),x)
    print('Verified runs:',len(rows))
    for row in aggregates:
        if row['group']=='all':print(row)
    for row in paired:
        if row['group']=='all' or ('/' not in row['group'] and row['policy']=='cross' and row['baseline']=='radio'):print(row)
    focus=[r for r in rows if r['policy']=='cross']
    print('cross transmissions',*(int(sum(float(r[k]) for r in focus)) for k in ('ul_count','dl_count','wide_candidates','urgent_candidates','dl_candidates')))
    print('matched to radio',*(sum(r[k] for r in matched if r['baseline']=='radio') for k in ('cross_only','other_only','net')))

if __name__=='__main__':analyze(Path(sys.argv[1]))

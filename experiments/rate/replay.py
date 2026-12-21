"""Run unchanged edge scheduling arms under three separately generated traces."""
import argparse,json,time,multiprocessing,math
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from statistics import mean
from pathlib import Path
from .run import SEEDS,ROUTES,SPEEDS,MODES,directory,write_csv,filehash
from smecsim.vehicle import execute,old,ARMS,FROZEN

def audit(path,mode,n):
    prev=None
    modes=[]
    dl,ul=[],[]
    t2=t7=0
    for line in path.read_text().splitlines():
        d,u,dn,un,rate,rssi,x,y=map(float,line.split())
        assert (d>0)==(dn==24) and (u>0)==(un==36)
        choice=mode or 2
        if not mode and prev:
            pd,pu,pr,ps=prev
            if pd>0 and pu>0 and ps>=(-65 if pr==7 else -63): choice=7
        assert rate==choice,(path,len(modes),prev,choice,rate)
        prev=d,u,rate,rssi
        if len(modes)<n:
            if d>0: dl.append(d)
            if u>0: ul.append(u)
            t2+=int(x)
            t7+=int(y)
        modes.append(int(rate))
    assert len(modes)==n+20
    assert (mode!=2 or t7==0) and (mode!=7 or t2==0)
    modes=modes[:n]
    return dict(slots=n,desired7_pct=100*modes.count(7)/n,
                switches=sum(x!=y for x,y in zip(modes,modes[1:])),
                tx2=t2,tx7=t7,tx7_pct=100*t7/(t2+t7),tx_frames_per_slot=(t2+t7)/n,
                dl_ok_ms=mean(dl),ul_ok_ms=mean(ul))
def process(job):
    radio,r,v,m,seed=job
    path=radio/directory(r,v,m)/f'{seed}.txt'
    rows=execute((radio,r,v,m,8,seed))
    stats=audit(path,m,math.ceil(rows[0]['duration_ms']/50))
    for row in rows:row.update(stats)
    return rows

def main():
    p=argparse.ArgumentParser()
    for name in ['radio','library','output']:p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--workers',type=int,default=6)
    p.add_argument('--wait',action='store_true')
    a=p.parse_args()
    out=a.output
    out.mkdir(parents=True,exist_ok=False)
    lib=a.library.resolve(strict=True)
    files=[Path('smecsim')/(f+'.py') for f in ('vehicle','joint','compute_robust','compute_study','study','model')]
    files+=[Path(__file__).relative_to(Path.cwd()),Path('experiments/rate/run.py')]
    meta=dict(seeds=SEEDS,arms=ARMS,bounds=FROZEN,fixed_ms=8,primary='1x, E, dynamic minus each fixed',radio=filehash(a.radio/'manifest.json'),
              library=filehash(lib),source={str(f):filehash(f) for f in files})
    (out/'manifest.json').write_text(json.dumps(meta,indent=2)+'\n')
    results=[]
    with ProcessPoolExecutor(max_workers=a.workers,mp_context=multiprocessing.get_context('fork'),
                             initializer=old.load_cpp,initargs=(lib,)) as pool:
        for v in SPEEDS:
            batch=[]
            for j in range(0,len(SEEDS),2):
                jobs=[(a.radio,r,v,m,s) for s,r,m in product(SEEDS[j:j+2],ROUTES,MODES)]
                until=time.monotonic()+360
                while a.wait and not all((root/directory(r,v,m)/f'{s}.txt').exists() for root,r,v,m,s in jobs):
                    if time.monotonic()>until:raise TimeoutError(j)
                    time.sleep(1)
                batch.extend(row for block in pool.map(process,jobs) for row in block)
            results.extend(batch)
            write_csv(out/f'x{v:g}.csv',batch)
            print(v,len(results),[(m,round(mean(row['slo_pct'] for row in batch if row['arm']=='E' and row['mcs']==m),4)) for m in MODES],flush=True)
    assert len(results)==16200
    write_csv(out/'runs.csv',results)
if __name__=='__main__':main()

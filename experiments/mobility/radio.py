"""Validate local Bao'an SUMO/Sionna exports and measure service using ns-3."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from itertools import product
from pathlib import Path
import argparse, csv, json, math, subprocess
from smecsim.__main__ import write_csv

SEEDS=tuple(range(100,120))
ROUTES=tuple(range(1,7))
SPEEDS=(1.,.75,1.25)
MODES=(7,2)
def filehash(p):return sha256(p.read_bytes()).hexdigest()
def directory(r,v,m):return f'R{r}_x{v:g}_mcs{m}'
def prepare(src,out):
    meta=json.loads((src/'results/channels.json').read_text())
    assert meta['validation']==filehash(src/'results/validation.json')
    manifest={}
    lines={}
    for r in ROUTES:
        d=src/f'local/inputs/R{r}'
        item=meta['routes'][str(r)]
        for name,h in item['sha256'].items(): assert filehash(d/name)==h
        count=item['samples']
        with (d/'mobility.csv').open() as f:
            mobile=[row for row in csv.DictReader(f) if row['node']=='0'][:count]
        with (src/f'trajectories/R{r}.csv').open() as f: track=list(csv.DictReader(f))
        assert len(mobile)==len(track)==count
        for i,(a,b) in enumerate(zip(mobile,track)):
            assert abs(float(a['time_s'])-i/10)<1e-6
            assert all(abs(float(a[k])-float(b[j]))<1e-5 for k,j in [('x','x'),('y','y'),('speed_mps','speed')])
        links=[{} for _ in range(count)]
        with (d/'channels.csv').open() as f:
            for row in csv.DictReader(f):
                i=round(float(row['time_s'])*10)
                if row['radio']=='0' and row['rx']=='0' and i<count:
                    assert int(row['frequency_hz'])==5290000000 and int(row['bandwidth_hz'])==80000000
                    links[i][int(row['tx'])]=(float(row['gain_db']),float(row['distance_m']),int(row['los']))
        assert all(set(l)==set(range(2,7)) for l in links)
        manifest[r]=dict(input=item['sha256'],trajectory=filehash(src/f'trajectories/R{r}.csv'),frames=count)
        for v in SPEEDS:
            duration=math.ceil((count-1)*100/v)
            chosen=None
            frames=[]
            for ms in range(0,duration+1000,50):
                i=min(count-1,int(ms*v/100))
                l=links[i]
                best=max(l,key=lambda k:l[k][0])
                if chosen is None or l[best][0]>l[chosen][0]+3: chosen=best
                gain,dist,los=l[chosen]
                frames.append(dict(ms=ms,frame=i,speed_mps=float(mobile[i]['speed_mps'])*v,
                                   site=chosen,gain_db=gain,distance_m=dist,los=los))
            write_csv(out/f'R{r}_x{v:g}.csv',frames)
            lines[r,v]=''.join(f"{f['gain_db']} {f['distance_m']}\n" for f in frames)
    return manifest,lines

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--binary',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--workers',type=int,default=12)
    a=p.parse_args()
    out=a.output
    out.mkdir(parents=True,exist_ok=False)
    sources,lines=prepare(a.source,out)
    meta=dict(sources=sources,seeds=SEEDS,speeds=SPEEDS,mcs=MODES,ns3='3.47',
              binary=filehash(a.binary),code=filehash(Path(__file__).with_name('probes.cc')),
              prepare=filehash(Path(__file__)),primary='1x, HE MCS7, 8 ms per direction, dynamic CPU, CV=30%, A/B vs E')
    (out/'manifest.json').write_text(json.dumps(meta,indent=2)+'\n')
    for r,v,m in product(ROUTES,SPEEDS,MODES): (out/directory(r,v,m)).mkdir()
    def run(job):
        v,m,s,r=job
        raw=lines[r,v]
        ans=subprocess.run([str(a.binary.resolve()),str(s),str(m)],input=raw,text=True,check=True,capture_output=True)
        rows=ans.stdout.splitlines()
        assert len(rows)==raw.count('\n')
        for ln in rows:
            dl,ul,dn,un=map(float,ln.split())
            assert (dl>0)==(dn==24) and (ul>0)==(un==36) and dl<=20 and ul<=20
        dest=out/directory(r,v,m)/f'{s}.txt'
        dest.write_text(ans.stdout)
        return dict(file=str(dest.relative_to(out)),digest=filehash(dest),slots=len(rows))
    jobs=list(product(SPEEDS,MODES,SEEDS,ROUTES))
    checks=[]
    with ThreadPoolExecutor(a.workers) as pool:
        for row in pool.map(run,jobs):
            checks.append(row)
            if len(checks)%60==0:print(len(checks),'of',len(jobs),flush=True)
    write_csv(out/'checksums.csv',checks)
if __name__=='__main__': main()

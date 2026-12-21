"""Independent event reconstruction and parity with the untouched simulator."""
import sys, subprocess, gzip
from collections import deque,defaultdict
from pathlib import Path
from .run import data, name, SEEDS

def verify_history(raw,jobs,wire):
    work=defaultdict(lambda:deque(maxlen=40))
    dl=defaultdict(lambda:deque(maxlen=40))
    events=[]
    for idx,(j,line) in enumerate(zip(jobs,raw[1:],strict=True)):
        result,*rest=line.split()
        d,c,edge,start,ready,left,free,comp,p1,p2=map(float,rest)
        if not free:continue
        at=j.generated_ms
        t=start if c else at+d
        # Reconstruction is based only on observable times, never j's hidden work.
        events.append((round(t,6),2,idx,(c,left,free,comp,p1,p2)))
        if not c:continue
        finish=ready-wire
        events.append((round(finish,6),0,idx,(finish-start)*(1.6 if c==2 else 1.)))
        if result!='dl_expire':
            observed=float('inf') if result=='dl_fail' else at+d-finish
            events.append((round(at+d,6),1,idx,observed))
    n=0
    for time,k,idx,x in sorted(events):
        cls=jobs[idx].work_ms
        if k==0:work[cls].append(x);continue
        if k==1:dl[cls].append(x);continue
        c,left,free,comp,p1,p2=x
        if min(len(work[cls]),len(dl[cls]))<10:
            assert p1==p2==-1
            continue
        n+=1
        den=len(work[cls])*len(dl[cls])
        a=sum(w+y<=left for w in work[cls] for y in dl[cls])
        b=sum(w/1.6+y<=left for w in work[cls] for y in dl[cls])
        assert abs(a/den-p1)<1e-9 and abs(b/den-p2)<1e-9,(idx,a/den,b/den,p1,p2)
        expected=2 if free>=2 and (b-a)*5>=den else 1
        if left<=0 or (comp and (b if free>=2 else a)*10<3*den):expected=0
        assert c==expected,(idx,c,expected)
    assert n>500
    return n

def main():
    source,binary,original,out=map(Path,sys.argv[1:5])
    seed=SEEDS[0]
    params='main',seed,.85,1
    raw,jobs,wire=data(source,*params)
    def run(exe,args,text):
        return subprocess.run([str(exe.resolve()),str(seed),*args],text=True,input=text,capture_output=True,check=True).stdout.splitlines()
    def saved(arm):
        with gzip.open(out/'tasks'/name(*params,arm),'rt') as f:return f.read().splitlines()
    ref=run(original,['wide'],raw)
    base=saved('base')
    assert base[0]==ref[0]
    assert [line.split()[:6] for line in base[1:]]==[line.split() for line in ref[1:]]
    print('Unmodified wide matches base, tasks:',len(jobs),flush=True)
    repeat=run(binary,['both',str(wire)],raw)
    assert repeat==saved('both')
    print('Deterministic repeat, independently reconstructed warm decisions:',verify_history(repeat,jobs,wire),flush=True)
    # Modify the hidden demand of the last executed task, after warm-up.
    idx=max(i for i,q in enumerate(repeat[1:]) if int(q.split()[2])>0 and float(q.split()[-1])>=0)
    lines=raw.splitlines()
    i=len(lines)-len(jobs)+idx
    fields=lines[i].split()
    fields[-1]=str(float(fields[-1])+50)
    lines[i]=' '.join(fields)
    changed=run(binary,['both',str(wire)],'\n'.join(lines)+'\n')
    x,y=repeat[idx+1].split(),changed[idx+1].split()
    assert x[2:5]==y[2:5] and x[6:]==y[6:] and x[5]!=y[5]
    print('Hidden-demand perturbation preserved decision for task',idx)
if __name__=='__main__':main()

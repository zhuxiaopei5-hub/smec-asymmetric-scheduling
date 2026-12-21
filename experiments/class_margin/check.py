"""Regression against the frozen two baselines and independent event reconstruction."""
from collections import defaultdict, deque
from statistics import median, fmean, pstdev
import gzip, sys, subprocess
from pathlib import Path
from .run import data, WIRE, SEEDS, SWITCH, name, filehash
from smecsim.vehicle import capacity

def log(root,key):
    with gzip.open(root/'tasks'/name(*key),'rt') as f:
        return f.read().splitlines()

def reconstruct(out,source,key):
    raw,jobs=data(source,*key[:-1])
    duration=int(raw.split(' ',1)[0])*50-1000
    events=[(t,0,0,0,k) for t,k in capacity(duration,key[1])]
    for i,(j,line) in enumerate(zip(jobs,log(out,key)[1:],strict=True)):
        end,*fields=line.split()
        d,c,edge,start,ready,left,free,comp,cv,alpha,B,dl,high=map(float,fields)
        if not free:continue
        t=start if c else j.generated_ms+d
        events.append((round(edge,6),1,0,i,None))
        events.append((round(t,6),4,j.deadline_ms,i,(c,left,free,comp,cv,alpha,B,dl,high)))
        if c:
            events.append((round(ready-WIRE,6),2,0,i,(c,ready-WIRE-start)))
        if end in ('ok','late','dl_fail'):
            finish=j.generated_ms+d
            events.append((round(finish,6),3,0,i,(finish-ready+WIRE)/j.response_scale))
    waiting=set()
    cap=busy=n=0
    times=deque(maxlen=10)
    work=defaultdict(lambda:deque(maxlen=40))
    samples=defaultdict(int)
    for t,k,_,i,x in sorted(events):
        j=jobs[i]
        if k==0:cap=x
        elif k==1:waiting.add(i)
        elif k==2:
            c,elapsed=x
            busy-=c
            work[j.work_ms].append(elapsed*(1.6 if c==2 else 1.))
        elif k==3:
            times.append(x)
            samples[j.work_ms]+=1
        else:
            c,left,free,comp,cv,alpha,B,dl,high=x
            assert i==min(waiting,key=lambda u:jobs[u].deadline_ms)
            waiting.remove(i)
            assert cap-busy==free and bool(comp)==bool(busy or waiting)
            load=sum(jobs[u].work_ms for u in waiting)/cap
            assert abs(B-load)<1e-7
            assert abs(dl-(median(times) if times else 15))<1e-5
            obs=work[j.work_ms]
            if min(len(obs),samples[j.work_ms])>=10:
                expected=pstdev(obs)/fmean(obs)
                assert abs(expected-cv)<1e-7
                val=min(1,load/50)*min(.15,.40*expected)
                value=min(val,.12) if j.task_class=='short' else .12+val
                assert abs(value-alpha)<1e-7
                n+=1
            else:assert cv==-1 and alpha==0
            busy+=c
    assert not busy and not waiting and n>1000
    print('Queue, capacity, history, DL point and margin verified:',key,n,flush=True)

def main():
    src,binary,out,previous=map(Path,sys.argv[1:5])
    def execute(text,s,p):
        return subprocess.run([str(binary.resolve()),str(s),p,str(WIRE)],text=True,input=text,
                              capture_output=True,check=True).stdout.splitlines()
    for arm in ['base','margin','adaptive']:
        old=('main',170,.55,1,arm)
        raw,jobs=data(src,*old[:-1])
        r=execute(raw,old[1],arm)
        saved=log(previous,old)
        assert r[0]==saved[0] and len(r)==len(saved)==len(jobs)+1
        assert r==saved
        print('Matched previous results:',old,len(jobs),flush=True)
    if '--parity' in sys.argv:return
    key=('main',SEEDS[0],1.10,1,'class')
    raw,jobs=data(src,*key[:-1])
    a=execute(raw,key[1],key[-1])
    assert a==log(out,key)
    i=next(i for i,line in enumerate(a[1:]) if int(line.split()[2]) and float(line.split()[10])>.08)
    lines=raw.splitlines()
    pos=len(lines)-len(jobs)+i
    left,w=lines[pos].rsplit(' ',1)
    lines[pos]=f'{left} {float(w)+40}'
    b=execute('\n'.join(lines)+'\n',key[1],key[-1])
    x,y=a[i+1].split(),b[i+1].split()
    assert x[2:5]==y[2:5] and x[6:]==y[6:] and x[5]!=y[5]
    print('Repeat matched. Hidden service perturbation left decision unchanged for task',i,flush=True)
    reconstruct(out,src,key)
    if '--static' not in sys.argv:reconstruct(out,src,('switch',SWITCH[0],0.,1,'class'))

if __name__=='__main__':main()

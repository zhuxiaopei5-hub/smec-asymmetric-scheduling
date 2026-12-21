"""Validate causal inputs, edge dispatch and PHY observations in the coupled loop."""
from .run import *
import math,sys

def check_trace(events,policy):
    prev=2
    changed=0
    sample=None
    for line in events:
        tag,i,up,t,rem,snap,free,cap,queue,feedback,ok,rssi,slack,mode=line.split(',')
        assert tag=='D'
        up,t,rem,snap,free,cap,queue,feedback,ok,rssi,slack,mode=map(float,(up,t,rem,snap,free,cap,queue,feedback,ok,rssi,slack,mode))
        assert snap<=t-8+1e-5 and feedback<=t and 0<=free<=cap<=4 and queue>=0
        assert (up==1 or up==0) and (ok==1 or ok==0)
        def pick(wide):
            if not ok or t-feedback>100 or rssi<-200:return 2
            return 7 if rssi>=(-65 if prev==7 else -63)-(2 if wide else 0) else 2
        job=jobs[int(i)]
        assert abs(job.generated_ms+job.slo_ms-t-rem)<2e-5
        estimate=rem-3*job.response_scale
        if up:
            estimate-=20
            if policy=='deadline':estimate-=job.work_ms
            else:estimate-=job.work_ms/(1.6 if free>=2 else 1)+queue/cap+(10 if not free else 0)
        assert abs(estimate-slack)<1e-5
        choice=policy=='wide' or (policy in ('cross','deadline') and slack<=job.slo_ms*.10)
        assert mode==(0 if policy=='ideal' else pick(choice))
        if policy=='cross' and mode!=pick(False):
            changed+=1
            if not sample and up and queue>0:
                sample=dict(id=int(i),t=t,remaining=rem,free=free,cap=cap,queue=queue,rssi=rssi,slack=slack,mode=mode,
                            nominal=job.work_ms,slo=job.slo_ms,feedback=t-snap)
        prev=mode
    return changed,sample
if __name__=='__main__':
    source,exe,out=map(Path,sys.argv[1:4])
    raw,jobs=inputs(source,5,1.10,SEEDS[0])
    for p in POLICIES:
        name=f'R5_load1.1_seed{SEEDS[0]}_{p}'
        with gzip.open(out/(name+'.trace.gz'),'rt') as f:events=f.read().splitlines()
        count,sample=check_trace(events,p)
        with gzip.open(out/'tasks'/(name+'.txt.gz'),'rt') as f:text=f.read()
        first=text.splitlines()[0].split()
        assert len(events)==int(first[3])+int(first[4])
        if p=='cross':
            assert count==int(first[8])
            if sample:
                sample['outcome']=text.splitlines()[sample['id']+1]
                (out/'example.json').write_text(json.dumps(sample,indent=2)+'\n')
        print(p,len(events),count,sample,flush=True)
    def launch(data):
        return subprocess.run([str(exe.resolve()),str(SEEDS[0]),'cross','trace'],input=data,text=True,capture_output=True,check=True)
    repeat=launch(raw)
    name=f'R5_load1.1_seed{SEEDS[0]}_cross'
    for f,val in [(out/'tasks'/(name+'.txt.gz'),repeat.stdout),(out/(name+'.trace.gz'),repeat.stderr)]:
        with gzip.open(f,'rt') as saved:assert saved.read()==val
    # An artificial channel change at 100 ms cannot alter earlier decisions.
    short='20 1 5\n'+('-84 20\n'*20)+'0 2\n1 100 36 36\n15 100 36 36\n23 100 36 36\n33 100 36 36\n102 100 36 36\n'
    shift=short.replace('-84 20\n'*20,'-84 20\n'*2+'-103 100\n'*18)
    a,b=launch(short),launch(shift)
    def prefix(z):
        return [x for x in z.stderr.splitlines() if float(x.split(',')[3])<100]
    assert prefix(a)==prefix(b) and len(prefix(a))>=4
    # Alter only an unobserved service time. The first radio choice is unchanged.
    c=launch(short.replace('1 100 36 36','1 100 36 75'))
    assert prefix(a)[0]==prefix(c)[0]
    print('Matched repeat, delayed feedback and future isolation checks')
